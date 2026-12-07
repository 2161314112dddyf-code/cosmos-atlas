import { useEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent, PointerEvent } from 'react';
import { Crosshair, Download, Layers3, Pin, Pause, Play, ScanLine } from 'lucide-react';
import './atlas-density.css';

export interface DensityLayer {
  id: string;
  label: string;
  lower_mpc: number | null;
  upper_mpc: number | null;
  total: number;
  counts: number[];
}
export interface DensityAtlasData {
  n_ra: number;
  n_sin_dec: number;
  cell_area_deg2: number;
  galaxy_count: number;
  sky_count: number;
  sky_excluded_count: number;
  distance_eligible_count: number;
  snapshot_id: string;
  layers: DensityLayer[];
}
interface AtlasProps {
  data: DensityAtlasData;
  releaseId: string;
  layerId?: string;
  onLayerChange?: (id: string) => void;
}
interface SkyRaster {
  width: number;
  height: number;
  counts: Uint32Array;
  total: number;
  peak: number;
  area: number;
}
const RAD = Math.PI / 180;
const COLORS = ['#0a1222', '#182445', '#303668', '#554481', '#875891', '#bb718f', '#df967c', '#f4c687', '#fff2cc'];
const SOFTENING = 12;
const MAX_DENSITY = 400;
const NUM = new Intl.NumberFormat('zh-CN');
const COLORS_RGB = COLORS.map(hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)));
const CX = 500, CY = 251, RX = 446, RY = RX / 2;
const VIEW_W = 1000, VIEW_H = 502;
const rasterCache = new Map<string, SkyRaster>();
const bound = (x: number, a: number, b: number) => Math.max(a, Math.min(b, x));
const colorLevel = (n: number) => Math.min(1, Math.asinh(n / SOFTENING) / Math.asinh(MAX_DENSITY / SOFTENING));

function colorAt(level: number): number[] {
  const position = level * (COLORS_RGB.length - 1);
  const i = Math.min(COLORS_RGB.length - 2, Math.floor(position));
  return COLORS_RGB[i].map((start, channel) => Math.round(start + (COLORS_RGB[i + 1][channel] - start) * (position - i)));
}
const palette = Array.from({ length: 1025 }, (_, i) => colorAt(i / 1024));

// Longitude increases leftward on the sky. The map is centered at RA 180°.
function project(ra: number, dec: number): [number, number] {
  const halfLon = (180 - ra) * RAD / 2;
  const lat = dec * RAD;
  const divisor = Math.sqrt(1 + Math.cos(lat) * Math.cos(halfLon));
  return [CX + RX * Math.cos(lat) * Math.sin(halfLon) / divisor, CY - RY * Math.sin(lat) / divisor];
}
function invert(x: number, y: number): [number, number] | null {
  const u = (x - CX) / RX, v = (CY - y) / RY;
  const radius = u * u + v * v;
  if (radius > 1) return null;
  const z = Math.sqrt(1 - radius / 2);
  const lon = 2 * Math.atan2(Math.SQRT2 * z * u, 2 * z * z - 1);
  return [bound(180 - lon / RAD, 0, 360), bound(Math.SQRT2 * z * v, -1, 1)];
}
function binAt(ra: number, sinDec: number, width: number, height: number) {
  return bound(Math.floor((sinDec + 1) * height / 2), 0, height - 1) * width
    + bound(Math.floor(ra * width / 360), 0, width - 1);
}
function boundsAt(index: number, raster: SkyRaster) {
  const i = index % raster.width, j = Math.floor(index / raster.width);
  const lat = (row: number) => Math.asin(bound(2 * row / raster.height - 1, -1, 1)) / RAD;
  return { ra: 360 * (i + .5) / raster.width, dec: lat(j + .5), raMin: 360 * i / raster.width,
    raMax: 360 * (i + 1) / raster.width, decMin: lat(j), decMax: lat(j + 1) };
}
const polyline = (positions: [number, number][]) => positions.map(([x, y], i) => (i ? 'L' : 'M') + x.toFixed(2) + ',' + y.toFixed(2)).join('');
const meridians = Array.from({ length: 11 }, (_, i) => polyline(Array.from({ length: 91 }, (_, j) => project(30 * (i + 1), -90 + j * 2))));
const parallels = [-60, -30, 0, 30, 60].map(d => polyline(Array.from({ length: 181 }, (_, j) => project(j * 2, d))));
// ICRS Galactic north pole, used only to draw the b=0 reference great circle.
const galacticPlane = polyline(Array.from({ length: 361 }, (_, ra) => {
  const pole = 27.12825 * RAD;
  const dec = Math.atan2(-Math.cos(pole) * Math.cos((ra - 192.85948) * RAD), Math.sin(pole)) / RAD;
  return project(ra, dec);
}));

async function readRaster(releaseId: string, layer: DensityLayer, signal: AbortSignal): Promise<SkyRaster> {
  const query = new URLSearchParams({ release_id: releaseId, layer: layer.id });
  const response = await fetch('/api/v1/observatory/density/raster?' + query, { signal });
  if (!response.ok) throw new Error('读取天区栅格失败（HTTP ' + response.status + '）');
  const width = Number(response.headers.get('X-Raster-Width')), height = Number(response.headers.get('X-Raster-Height'));
  if (response.headers.get('X-Release-Id') !== releaseId || response.headers.get('X-Density-Layer') !== layer.id || width !== 512 || height !== 256) throw new Error('天区栅格版本或尺寸与当前快照不一致');
  const bytes = await response.arrayBuffer();
  if (bytes.byteLength !== width * height * 4) throw new Error('天区栅格不完整');
  const values = new DataView(bytes);
  const counts = new Uint32Array(width * height);
  let total = 0, peak = 0;
  for (let i = 0; i < counts.length; i++) {
    counts[i] = values.getUint32(i * 4, true);
    total += counts[i];
    if (counts[i] > counts[peak]) peak = i;
  }
  if (total !== layer.total || total !== Number(response.headers.get('X-Count-Total'))) throw new Error('天区计数与当前距离层总数不符');
  return { counts, width, height, total, peak, area: 4 * Math.PI / (RAD * RAD * counts.length) };
}

let projectionCache: Int32Array | undefined;
const BITMAP_W = 1536, BITMAP_H = BITMAP_W / 2;
function projectionLookup(width: number, height: number) {
  if (projectionCache) return projectionCache;
  const lookup = new Int32Array(BITMAP_W * BITMAP_H).fill(-1);
  for (let y = 0; y < BITMAP_H; y++) {
    for (let x = 0; x < BITMAP_W; x++) {
      const coord = invert(CX - RX + 2 * RX * (x + .5) / BITMAP_W, CY - RY + 2 * RY * (y + .5) / BITMAP_H);
      if (coord) lookup[y * BITMAP_W + x] = binAt(coord[0], coord[1], width, height);
    }
  }
  projectionCache = lookup;
  return lookup;
}
function paint(canvas: HTMLCanvasElement, raster: SkyRaster) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const image = ctx.createImageData(BITMAP_W, BITMAP_H);
  const colors = Uint16Array.from(raster.counts, value => Math.round(colorLevel(value / raster.area) * 1024));
  const lookup = projectionLookup(raster.width, raster.height);
  for (let i = 0; i < lookup.length; i++) {
    if (lookup[i] < 0) continue;
    const [r, g, b] = palette[colors[lookup[i]]];
    const pixel = i * 4;
    image.data[pixel] = r;
    image.data[pixel + 1] = g;
    image.data[pixel + 2] = b;
    image.data[pixel + 3] = 255;
  }
  ctx.putImageData(image, 0, 0);
}

function exportCells(raster: SkyRaster, releaseId: string, layer: DensityLayer) {
  const lines = ['release_id,layer_id,ra_min_deg,ra_max_deg,dec_min_deg,dec_max_deg,count,area_deg2,density_per_deg2'];
  for (let i = 0; i < raster.counts.length; i++) {
    const sky = boundsAt(i, raster);
    lines.push([releaseId, layer.id, sky.raMin.toFixed(6), sky.raMax.toFixed(6), sky.decMin.toFixed(6), sky.decMax.toFixed(6),
      raster.counts[i], raster.area.toFixed(8), (raster.counts[i] / raster.area).toFixed(6)].join(','));
  }
  const href = URL.createObjectURL(new Blob([lines.join('\r\n')], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = href;
  link.download = 'NED-LVS_' + releaseId + '_' + layer.id + '_512x256.csv';
  link.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

interface SkyFigureProps {
  raster: SkyRaster;
  layer: DensityLayer;
  releaseId: string;
  pinned: number | null;
  setPinned: (cell: number | null) => void;
  showPlane: boolean;
  setShowPlane: (show: boolean) => void;
}
function SkyFigure({ raster, layer, releaseId, pinned, setPinned, showPlane, setShowPlane }: SkyFigureProps) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const index = pinned ?? hover ?? raster.peak;
  const selected = boundsAt(index, raster);
  const selectedPos = project(selected.ra, selected.dec);
  const count = raster.counts[index];
  useEffect(() => { if (canvas.current) paint(canvas.current, raster); }, [raster]);

  function pointerIndex(e: PointerEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const sky = invert((e.clientX - box.left) / box.width * VIEW_W, (e.clientY - box.top) / box.height * VIEW_H);
    return sky ? binAt(sky[0], sky[1], raster.width, raster.height) : null;
  }
  function navigate(e: KeyboardEvent<SVGSVGElement>) {
    const i = index % raster.width, j = Math.floor(index / raster.width);
    if (e.key === 'Escape') { setPinned(null); setHover(null); return; }
    const directions: Record<string, [number, number]> = { ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };
    const delta = directions[e.key];
    if (!delta) return;
    e.preventDefault();
    setPinned(bound(j + delta[1], 0, raster.height - 1) * raster.width + (i + delta[0] + raster.width) % raster.width);
  }
  const tiles = useMemo(() => {
    const i0 = index % raster.width, j0 = Math.floor(index / raster.width);
    return Array.from({ length: 17 * 9 }, (_, k) => {
      const j = j0 + 4 - Math.floor(k / 17);
      const i = (i0 + 8 - k % 17 + raster.width) % raster.width;
      if (j < 0 || j >= raster.height) return 'transparent';
      return 'rgb(' + palette[Math.round(colorLevel(raster.counts[j * raster.width + i] / raster.area) * 1024)].join(',') + ')';
    });
  }, [index, raster]);
  return <>
    <div className="ad-map">
      <div className="ad-map-id"><i/> NED-LVS <span>/</span> J2000</div>
      <div className="ad-map-north">DEC +90°</div>
      <div className="ad-overlay-button"><button type="button" aria-pressed={showPlane} onClick={() => setShowPlane(!showPlane)}><i/>银道面</button></div>
      <canvas className="ad-raster" ref={canvas} width={BITMAP_W} height={BITMAP_H} aria-hidden="true"/>
      <svg className="ad-overlay" viewBox={'0 0 ' + VIEW_W + ' ' + VIEW_H} tabIndex={0} role="group" aria-label="全天星系密度投影。点击锁定天区，方向键逐格查看，Escape 取消锁定。"
        onPointerMove={e => { if (e.pointerType !== 'touch' && pinned === null) setHover(pointerIndex(e)); }} onPointerLeave={() => setHover(null)}
        onPointerDown={e => {const next = pointerIndex(e); setPinned(next === pinned ? null : next); setHover(next);}} onKeyDown={navigate}>
        <g className="ad-grid">{meridians.map((path, i) => <path d={path} key={'m'+i}/>)}{parallels.map((path,i) => <path d={path} key={'p'+i}/>)}</g>
        <ellipse cx={CX} cy={CY} rx={RX} ry={RY} className="ad-map-edge"/>
        {showPlane && <path className="ad-galactic" d={galacticPlane}/>}
        <g className="ad-scale-type">{[-60,-30,0,30,60].map(d => {const [x,y]=project(360,d);return <text key={d} x={x-6} y={y+3} textAnchor="end">{d>0?'+':''}{d}°</text>;})}</g>
        <g className="ad-meridian-tags">{[60,120,180,240,300].map(ra => {const [x,y]=project(ra,0);return <text key={ra} x={x+5} y={y-5}>{ra/15}h</text>;})}</g>
        <g className="ad-aim" transform={'translate('+selectedPos[0]+' '+selectedPos[1]+')'}><circle r="8"/><path d="M-15 0h5m20 0h5M0 -15v5m0 20v5"/></g>
      </svg>
      {raster.total===0 && <div className="ad-empty">当前距离层收录 0 个星系</div>}
      <span className="ad-map-south">DEC −90°</span>
      <span className="ad-map-projection">HAMMER <b> / </b> 等面积</span>
      <span className="ad-map-ruler">512 × 256</span>
    </div>
    <div className="ad-legend">
      <div className="ad-legend-title">面密度 <span>个 / deg²</span></div>
      <div className="ad-scale"><div className="ad-ramp" style={{background:'linear-gradient(90deg,'+COLORS.join(',')+')'}}/>
        <div className="ad-ticks">{[0,10,40,120,400].map(t => <span key={t} style={{left:colorLevel(t)*100+'%'}}>{t===400?'≥400':t}</span>)}</div>
      </div>
      <button type="button" className="ad-export" onClick={() => exportCells(raster, releaseId, layer)} title="导出当前距离层的全部 131,072 个天区及密度"><Download size={14}/> 导出 CSV</button>
    </div>
    <div className="ad-readout" aria-label="天区读数">
      <span className="survey-inset-label">邻域放大 · 17 × 9 格</span>
      <svg className="ad-inset" viewBox="0 0 85 45" role="img" aria-label="所选天区周围 17 列、9 行等面积网格">
        {tiles.map((fill,k)=><rect key={k} x={(k%17)*5} y={Math.floor(k/17)*5} width="5" height="5" fill={fill}/>)}
        <rect x="40" y="20" width="5" height="5" fill="none" stroke="#fff0bb" strokeWidth="1.2"/>
      </svg>
      <div className="ad-picked"><span><Crosshair size={12}/>{pinned!==null?'已锁定天区':hover!==null?'指向天区':'峰值天区'}</span><strong>{NUM.format(count)} <small>个星系</small></strong></div>
      <div className="ad-coords"><span>RA <b>{selected.ra.toFixed(2)}°</b></span><span>Dec <b>{selected.dec>0?'+':''}{selected.dec.toFixed(2)}°</b></span></div>
      <div className="ad-read-density"><span>每平方度</span><strong>{NUM.format(Number((count/raster.area).toFixed(1)))} <small>个</small></strong></div>
      <div className="ad-read-action">{pinned!==null?<button type="button" onClick={()=>{setPinned(null);setHover(null);}}><Pin size={13}/>解除锁定</button>:<span>点击天区锁定<br/>方向键逐格查看</span>}</div>
    </div>
  </>;
}

export function AtlasDensity({ data, releaseId, layerId, onLayerChange }: AtlasProps) {
  const [localLayer, setLocalLayer] = useState('all');
  const [tour, setTour] = useState(false);
  const [pinned, setPinned] = useState<number | null>(null);
  const [showPlane, setShowPlane] = useState(true);
  const layer = data.layers.find(item => item.id === (layerId ?? localLayer)) ?? data.layers[0];
  const [attempt, setAttempt] = useState(0);
  const key = releaseId + '/' + layer.id;
  const [result, setResult] = useState<{key:string;raster?:SkyRaster;error?:string}>({ key:'' });
  useEffect(() => {
    if (rasterCache.has(key)) return;
    const controller = new AbortController();
    readRaster(releaseId, layer, controller.signal).then(raster => {
      if (controller.signal.aborted) return;
      if (rasterCache.size >= 14) rasterCache.delete(rasterCache.keys().next().value!);
      rasterCache.set(key,raster);
      setResult({key,raster});
    }).catch((err: Error) => { if (!controller.signal.aborted) setResult({ key, error:err.message }); });
    return () => controller.abort();
  }, [key, layer, releaseId, attempt]);
  const raster = rasterCache.get(key) ?? (result.key === key ? result.raster : undefined);
  const error = result.key === key && result.error;
  const tourLayers = data.layers.filter(item => /^d[0-4]$/.test(item.id));
  const nextLayer = tourLayers[tourLayers.findIndex(item => item.id === layer.id) + 1];
  useEffect(() => {
    if (!tour || !raster) return;
    const controller = new AbortController();
    const nextKey = nextLayer && releaseId + '/' + nextLayer.id;
    if (nextLayer && !rasterCache.has(nextKey)) {
      readRaster(releaseId, nextLayer, controller.signal).then(result => {
        if (!controller.signal.aborted) rasterCache.set(nextKey, result);
      }).catch(() => { /* Foreground loading reports any request error. */ });
    }
    const timer = window.setTimeout(() => {
      if (!nextLayer) { setTour(false); return; }
      setLocalLayer(nextLayer.id);
      onLayerChange?.(nextLayer.id);
    }, 2700);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [tour, raster, nextLayer, releaseId, onLayerChange]);
  useEffect(() => { if (error) setTour(false); }, [error]);
  function toggleTour() {
    if (!tour && tourLayers.length) {
      setLocalLayer(tourLayers[0].id);
      onLayerChange?.(tourLayers[0].id);
    }
    setTour(!tour);
  }
  return <section className="atlas-density" aria-label="全目录全天密度图">
    <div className="ad-toolbar">
      <div className="ad-layer-select"><Layers3 size={15}/><label>距离层<select aria-label="全天密度距离层" value={layer.id} onChange={e=>{setTour(false);setLocalLayer(e.target.value);onLayerChange?.(e.target.value);}}>{data.layers.map(s=><option key={s.id} value={s.id}>{s.label}</option>)}</select></label></div>
      <button type="button" className="ad-tour" aria-pressed={tour} onClick={toggleTour}>{tour?<Pause size={12}/>:<Play size={12}/>} {tour?'暂停巡游':'距离巡游'}</button>
      <div className="ad-total"><b>{NUM.format(layer.total)}</b> 个星系</div>
    </div>
    {raster ? <SkyFigure raster={raster} releaseId={releaseId} layer={layer} pinned={pinned} setPinned={setPinned} showPlane={showPlane} setShowPlane={setShowPlane}/> :
      <div className="ad-state" role={error?'alert':'status'}><ScanLine size={23}/><span>{error || '正在读取全天等面积网格…'}</span>{error&&<button onClick={()=>{setResult({key:''});setAttempt(a=>a+1);}}>重新读取</button>}</div>}
    <p className="ad-note">每格约 0.315 平方度，赤经向左递增。各距离层共用反双曲正弦色标。亮度表示目录收录密度，受巡天覆盖和选择效应影响。</p>
  </section>;
}
