import {useEffect, useId, useMemo, useRef, useState} from 'react';
import type {KeyboardEvent, PointerEvent} from 'react';
import './galaxy-wedge.css';

export interface RadialData {
  n_ra: number;
  n_distance: number;
  min_mpc: number;
  max_mpc: number;
  counts: number[];
  total: number;
  overflow_count: number;
  distance_excluded_count: number;
}

type DistanceRange = {min: number; max: number | null};
type WedgeProps = {data: RadialData; range?: DistanceRange};
const TWO_PI = Math.PI * 2;
const CENTER = 240;
const RADIUS = 182;
const VIEW = CENTER * 2;
const format = new Intl.NumberFormat('zh-CN', {maximumFractionDigits: 2});
const colors = ['#0b1223', '#28234b', '#4d3068', '#884377', '#ba576f', '#df8266', '#f5ba77', '#fff0b3'];
const lookupColors = Array.from({length: 256}, (_, index) => {
  const pos = index / 255 * (colors.length - 1);
  const left = Math.min(Math.floor(pos), colors.length - 2);
  const rgb = (hex: string, channel: number) => parseInt(hex.slice(1 + channel * 2, 3 + channel * 2), 16);
  const channels = [0, 1, 2].map(channel => {
    const low = rgb(colors[left], channel);
    const high = rgb(colors[left + 1], channel);
    return Math.round(low + (high - low) * (pos - left));
  });
  return 'rgb(' + channels.join(',') + ')';
});

function polar(radius: number, angle: number) {
  return [CENTER + radius * Math.sin(angle), CENTER - radius * Math.cos(angle)];
}

function WedgePlot({data, range}: WedgeProps) {
  const orderedMin = Math.max(data.min_mpc, range?.min ?? data.min_mpc);
  const orderedMax = Math.min(data.max_mpc, range?.max ?? data.max_mpc);
  const step = (data.max_mpc - data.min_mpc) / data.n_distance;
  const first = Math.max(0, Math.ceil((orderedMin - data.min_mpc) / step));
  const end = Math.min(data.n_distance, Math.floor((orderedMax - data.min_mpc) / step));
  const min = data.min_mpc + first * step;
  const max = data.min_mpc + end * step;
  const [log, setLog] = useState(true);
  const [selected, setSelected] = useState<number | null>(null);
  const [locked, setLocked] = useState(false);
  const plotRef = useRef<HTMLCanvasElement>(null);
  const unique = useId();
  const gradientId = 'wedge-histogram-' + unique.replace(/:/g, '');
  const guideId = 'wedge-guide-' + unique.replace(/:/g, '');
  const snapshot = useMemo(() => {
    const profile: number[] = [];
    let total = 0;
    let peak = 0;
    let peakIndex = first * data.n_ra;
    for (let ring = first; ring < end; ring++) {
      let shellCount = 0;
      for (let col = 0; col < data.n_ra; col++) {
        const idx = ring * data.n_ra + col;
        const count = data.counts[idx];
        shellCount += count;
        if (count > peak) {
          peak = count;
          peakIndex = idx;
        }
      }
      total += shellCount;
      profile.push(shellCount);
    }
    return {total, peak, peakIndex, profile};
  }, [data, first, end]);

  const active = selected ?? snapshot.peakIndex;
  const activeCol = active % data.n_ra;
  const activeRing = Math.floor(active / data.n_ra);
  const w = 360 / data.n_ra;
  const lower = data.min_mpc + activeRing * step;
  const upper = lower + step;
  const shown = first < end && snapshot.total > 0;
  const observerOnly = first >= data.n_distance;
  const angleStep = TWO_PI / data.n_ra;
  const toRadius = (distance: number) => RADIUS * distance / max;
  const startAngle = activeCol * angleStep;
  const endAngle = (activeCol + 1) * angleStep;

  useEffect(() => {
    const canvas = plotRef.current;
    if (!canvas || !shown) return;
    function draw() {
      if (!canvas) return;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      const width = Math.round(canvas.clientWidth * Math.min(window.devicePixelRatio || 1, 2));
      if (!width) return;
      canvas.width = width;
      canvas.height = width;
      ctx.setTransform(width / VIEW, 0, 0, width / VIEW, 0, 0);
      const upperScale = log ? Math.log1p(snapshot.peak) : snapshot.peak;
      for (let ring = first; ring < end; ring++) {
        const inner = (data.min_mpc + ring * step) / max * RADIUS;
        const outer = (data.min_mpc + (ring + 1) * step) / max * RADIUS;
        for (let col = 0; col < data.n_ra; col++) {
          const n = data.counts[ring * data.n_ra + col];
          if (!n) continue;
          const value = log ? Math.log1p(n) : n;
          const start = col * angleStep - Math.PI / 2;
          const finish = (col + 1) * angleStep - Math.PI / 2;
          ctx.fillStyle = lookupColors[Math.round(255 * value / upperScale)];
          ctx.beginPath();
          ctx.arc(CENTER, CENTER, outer, start, finish);
          if (inner > 0) ctx.arc(CENTER, CENTER, inner, finish, start, true);
          else ctx.lineTo(CENTER, CENTER);
          ctx.closePath();
          ctx.fill();
        }
      }
    }
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    draw();
    return () => observer.disconnect();
  }, [angleStep, data, end, first, log, max, shown, snapshot.peak, step]);

  function atPointer(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width * VIEW - CENTER;
    const y = (event.clientY - box.top) / box.height * VIEW - CENTER;
    const distance = Math.hypot(x, y) / RADIUS * max;
    if (distance < min || distance >= max) return null;
    const angle = (Math.atan2(x, -y) + TWO_PI) % TWO_PI;
    const col = Math.min(data.n_ra - 1, Math.floor(angle / angleStep));
    return Math.floor((distance - data.min_mpc) / step) * data.n_ra + col;
  }

  function onKey(event: KeyboardEvent<SVGSVGElement>) {
    let col = activeCol;
    let ring = activeRing;
    switch (event.key) {
      case 'ArrowLeft': col = (col + data.n_ra - 1) % data.n_ra; break;
      case 'ArrowRight': col = (col + 1) % data.n_ra; break;
      case 'ArrowDown': ring = Math.max(first, ring - 1); break;
      case 'ArrowUp': ring = Math.min(end - 1, ring + 1); break;
      case 'Escape': setSelected(null); setLocked(false); return;
      default: return;
    }
    event.preventDefault();
    setLocked(true);
    setSelected(ring * data.n_ra + col);
  }

  const innerStart = polar(toRadius(lower), startAngle);
  const outerStart = polar(toRadius(upper), startAngle);
  const outerEnd = polar(toRadius(upper), endAngle);
  const innerEnd = polar(toRadius(lower), endAngle);
  const marker = polar(toRadius((lower + upper) / 2), (startAngle + endAngle) / 2);
  const activeOutline = 'M ' + innerStart + ' L ' + outerStart + ' A ' + toRadius(upper) + ' ' + toRadius(upper)
    + ' 0 0 1 ' + outerEnd + ' L ' + innerEnd + (lower > 0 ? ' A ' + toRadius(lower) + ' ' + toRadius(lower)
    + ' 0 0 0 ' + innerStart : '') + ' Z';
  const profilePeak = Math.max(1, ...snapshot.profile);
  const histHeight = 68;
  const histWidth = 204;
  const barW = histWidth / Math.max(1, snapshot.profile.length);
  const distanceLabel = (distance: number) => format.format(distance);
  const ringFractions = [0.25, 0.5, 0.75, 1];
  return <section className="galaxy-wedge" aria-label="星系径向分布">
    <header className="gw-header">
      <div><span className="gw-kicker">RA × D<sub>L</sub></span><h2>星系径向分布</h2></div>
      {shown && <div className="gw-scales" role="group" aria-label="径向图计数色标">
        <button type="button" aria-pressed={log} onClick={() => setLog(true)}>对数</button>
        <button type="button" aria-pressed={!log} onClick={() => setLog(false)}>线性</button>
      </div>}
    </header>
    {!shown ? <div className="gw-empty">
      {observerOnly ? <><strong>{format.format(data.overflow_count)} <small>个星系</small></strong><p>这些星系的光度距离 ≥ {format.format(data.max_mpc)} Mpc，已计入远端汇总。径向分箱在 {format.format(data.max_mpc)} Mpc 处截止。</p></>
      : <p>当前距离层没有可绘制的星系。</p>}
    </div> : <>
      <div className="gw-content">
        <div className="gw-plate">
          <canvas ref={plotRef} className="gw-raster" aria-hidden="true" />
          <svg viewBox={'0 0 ' + VIEW + ' ' + VIEW} className="gw-graticule" role="group" tabIndex={0}
            aria-label="赤经与光度距离的极坐标图，左右方向键改变赤经，上下方向键改变距离"
            aria-describedby={guideId}
            onPointerMove={e => {if (!locked && e.pointerType !== 'touch') setSelected(atPointer(e));}}
            onPointerLeave={() => {if (!locked) setSelected(null);}}
            onPointerDown={e => {
              const index = atPointer(e);
              if (index === null) return;
              const release = locked && selected === index;
              setLocked(!release);
              setSelected(release ? null : index);
            }}
            onKeyDown={onKey}>
            {Array.from({length: 12}, (_, k) => {
              const angle = k * TWO_PI / 12;
              const [x, y] = polar(RADIUS, angle);
              const [tx, ty] = polar(RADIUS + 19, angle);
              return <g key={k} className="gw-angle-tick">
                <line x1={CENTER} y1={CENTER} x2={x} y2={y} />
                <text x={tx} y={ty} dy=".35em">{k * 30}°</text>
              </g>;
            })}
            {Array.from({length: 120}, (_, k) => {
              const angle = k * TWO_PI / 120;
              const [x1,y1] = polar(RADIUS + 2, angle);
              const [x2,y2] = polar(RADIUS + (k % 10 === 0 ? 8 : 4), angle);
              return <line key={k} className="gw-rim-tick" {...{x1,y1,x2,y2}} />;
            })}
            {ringFractions.map(fraction => {
              const [x,y] = polar(RADIUS * fraction, 70 * Math.PI / 180);
              return <g key={fraction} className="gw-distance-tick">
                <circle cx={CENTER} cy={CENTER} r={RADIUS * fraction} />
                <text x={x} y={y} dy="-3">{distanceLabel(max * fraction)}</text>
              </g>;
            })}
            <path d={activeOutline} className="gw-picked-bin" />
            <circle cx={marker[0]} cy={marker[1]} r={5} className="gw-reticle" />
            <path d={'M ' + (CENTER - 4) + ' ' + CENTER + ' h 8 M '+CENTER+' '+(CENTER-4)+' v 8'} className="gw-origin"/>
            <text x={CENTER} y={VIEW - 3} textAnchor="middle" className="gw-axis-label">赤经（°）· 径向距离（Mpc）</text>
          </svg>
        </div>
        <aside className="gw-inspector">
          <div className="gw-reading" aria-live={locked ? 'polite' : 'off'} aria-atomic="true">
            <span className="gw-label">{locked ? '已选分箱' : selected !== null ? '悬停分箱' : '计数最高的分箱'}</span>
            <strong>{format.format(data.counts[active])}<small> 个星系</small></strong>
            <dl><div><dt>赤经</dt><dd>{distanceLabel(activeCol*w)}–{distanceLabel((activeCol+1)*w)}°</dd></div>
              <div><dt>光度距离</dt><dd>{distanceLabel(lower)}–{distanceLabel(upper)} Mpc</dd></div></dl>
            {locked && <button type="button" className="gw-unlock" onClick={() => {setLocked(false);setSelected(null);}}>取消锁定</button>}
          </div>
          <div className="gw-marginal">
            <span className="gw-label">各距离箱的星系总数</span>
            <svg role="img" aria-label={'按每 '+distanceLabel(step)+' Mpc 汇总，最高 '+format.format(profilePeak)+' 个星系'}
              viewBox="0 0 246 95">
              <defs><linearGradient id={gradientId} x2="0" y2="1" gradientUnits="objectBoundingBox">
                <stop offset="0%" stopColor="#ecae88"/><stop offset="100%" stopColor="#664a75"/>
              </linearGradient></defs>
              {[0, 0.5, 1].map(f => <line key={f} x1="1" x2={histWidth + 1} y1={4 + f*histHeight} y2={4 + f*histHeight} className="gw-gridline" />)}
              {snapshot.profile.map((num, i) => <rect key={i} x={1+i*barW} y={4+histHeight*(1-num/profilePeak)}
                width={Math.max(0.5,barW*.92)} height={histHeight*num/profilePeak}
                fill={first+i===activeRing?'#fff0ba':'url(#'+gradientId+')'}/>)}
              <text x="1" y="90">{distanceLabel(min)}</text><text x={histWidth+1} y="90" textAnchor="end">{distanceLabel(max)} Mpc</text>
              <text x={histWidth+5} y="10">{Intl.NumberFormat('zh-CN',{notation:'compact'}).format(profilePeak)}</text>
            </svg>
          </div>
          <div className="gw-legend">
            <span className="gw-label">每格星系数 · {log?'log₁₀(1 + 计数)':'线性色标'}</span>
            <div className="gw-ramp"/><div className="gw-legend-labels">
              <span>0</span><span>{format.format(Math.round(log?Math.expm1(Math.log1p(snapshot.peak)/2):snapshot.peak/2))}</span><span>{format.format(snapshot.peak)}</span>
            </div>
          </div>
        </aside>
      </div>
      <p className="gw-instructions" id={guideId}>点击色格锁定读数，方向键逐格查看。当前图内共 <b>{format.format(snapshot.total)}</b> 个星系。</p>
    </>}
    <footer className="gw-caption">
      <p>顺时针方向表示赤经，半径表示目录光度距离。每个 {distanceLabel(w)}° × {distanceLabel(step)} Mpc 格汇总所有赤纬，仅计合格正距离，含下界、不含上界。颜色按该层最高格数定标。</p>
      <p>全天距离质量未通过或缺失 <b>{format.format(data.distance_excluded_count)}</b> 个，距离 ≥ {distanceLabel(data.max_mpc)} Mpc 另计 <b>{format.format(data.overflow_count)}</b> 个。</p>
    </footer>
  </section>;
}

export function GalaxyWedge({data, range}: WedgeProps) {
  const key = [data.n_ra, data.n_distance, data.total, range?.min, range?.max].join('/');
  return <WedgePlot key={key} data={data} range={range}/>;
}
