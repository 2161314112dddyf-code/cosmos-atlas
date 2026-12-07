import {useEffect, useId, useRef, useState} from 'react';
import {useSearchParams} from 'react-router-dom';
import {ArrowLeftRight, ChevronDown, Search} from 'lucide-react';
import './fingerprint.css';

type Mode = 'absolute' | 'ratio';
type Measure = { value:number|null; error:number|null; ratio:number|null; ratio_error:number|null };
type Band = {code:string; micron:number; survey:string};
type ObjectData = {
  name:string; row:number; mass:number|null; distance:number|null; distance_ok:boolean;
  sfr_caution:boolean|null; catalogs:Record<string,string|null>; measurements:Measure[];
};
type Bounds = {count:number; bounds:[number,number]|null};
type Peers = {log_min:number;log_max:number;members:number;bands:Record<Mode,Bounds>[]};
type Dataset = {bands:Band[]; objects:(ObjectData|null)[]; peers:Peers|null};
const presets = ['MESSIER 051a','MESSIER 051b','MESSIER 031','MESSIER 087','MESSIER 101'];
const swatches = ['#7ce8dc','#ffb586'];
const nf = new Intl.NumberFormat('zh-CN');
const compact = (value:number|null|undefined) => {
  if(value == null || !Number.isFinite(value)) return '—';
  return value===0?'0':value>=1e4||Math.abs(value)<.001?value.toExponential(2):Number(value.toPrecision(3)).toString();
};
const label = (name:string) => name.replace(/^MESSIER 0*(\d+)/,'M$1');
async function read<T>(path:string,release:string,params:Record<string,string>,signal:AbortSignal):Promise<T> {
  const url = '/api/v1/observatory/photometry'+path+'?'+new URLSearchParams({...params,release_id:release});
  const response = await fetch(url,{signal});
  if(!response.ok) throw Error('读取测光档案失败（HTTP '+response.status+'）');
  const json = await response.json();
  if(json.meta?.release_id!==release) throw Error('测光数据版本不一致');
  return json.data;
}
function axisValue(o:ObjectData|null,i:number,mode:Mode) {
  const m = o?.measurements[i];
  return mode==='absolute'?[m?.value??null,m?.error??null]:[m?.ratio??null,m?.ratio_error??null];
}

function Target({slot,name,record,release,onSelect,loading}:{slot:number;name:string;record:ObjectData|null;release:string;onSelect:(name:string)=>void;loading:boolean}) {
  const [editing,setEditing] = useState(false);
  const [query,setQuery] = useState('');
  const [items,setItems] = useState<string[]>([]);
  const [status,setStatus] = useState('');
  const term = query.trim();
  const letter = slot===0?'A':'B';
  const box = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  useEffect(()=>{
    if(!editing) return;
    function outside(event:PointerEvent) {if(!box.current?.contains(event.target as Node))setEditing(false);}
    document.addEventListener('pointerdown',outside);
    return ()=>document.removeEventListener('pointerdown',outside);
  },[editing]);
  useEffect(()=>{
    if(!editing||!term)return;
    const ctl=new AbortController();setItems([]);setStatus('正在查找…');
    const timer=window.setTimeout(()=>{
      read<string[]>('/search',release,{q:term},ctl.signal).then(values=>{
        if(ctl.signal.aborted)return;setItems(values);setStatus(values.length?'':'目录中未匹配名称');
      }).catch(e=>{if(!ctl.signal.aborted)setStatus(e.message);});
    },235);
    return ()=>{clearTimeout(timer);ctl.abort();};
  },[editing,term,release]);
  function select(value:string){onSelect(value);setEditing(false);setQuery('');opener.current?.focus();}
  return <div ref={box} className={'fp-target fp-target-'+letter} onKeyDown={e=>{
    if(e.key==='Escape'&&editing){e.preventDefault();setEditing(false);opener.current?.focus();}
  }} onDragOver={e=>{if(e.dataTransfer.types.includes('application/x-cosmos-object'))e.preventDefault();}} onDrop={e=>{
    const value=e.dataTransfer.getData('application/x-cosmos-object');if(value){e.preventDefault();select(value);}
  }}>
    <button type="button" ref={opener} className="fp-target-open" aria-label={'选择星系 '+letter} aria-expanded={editing}
      onClick={()=>{setEditing(!editing);setQuery('');setStatus('');}}>
      <span className="fp-letter">{letter}</span><span className="fp-target-text"><b>{label(record?.name??name)}</b><small>
        {loading?'读取中…':record?(record.distance==null?'距离未收录':compact(record.distance)+' Mpc')+' · '+record.measurements.filter(m=>m.value!==null).length+'/9 波段':'当前目录未匹配'}
      </small></span><ChevronDown size={16}/>
    </button>
    {editing&&<div className="fp-picker">
      <label><Search size={15}/><input aria-label={'查找星系 '+letter} autoFocus placeholder="输入 NED 名称或 M 编号" value={query}
        onChange={e=>{setItems([]);setStatus('正在查找…');setQuery(e.target.value);}}
        onKeyDown={e=>{if(e.key==='Enter'&&term&&items.length){e.preventDefault();select(items[0]);}}}/></label>
      <div className="fp-results">{(term?items:presets).map(value=><button key={value} type="button" onClick={()=>select(value)}>{value}</button>)}</div>
      {term&&status&&<small role="status">{status}</small>}
    </div>}
  </div>;
}

function FingerprintPlot({data,mode,band,setBand,showPeers}:{data:Dataset;mode:Mode;band:number;setBand:(n:number)=>void;showPeers:boolean}) {
  const host=useRef<HTMLDivElement>(null);
  const [width,setWidth]=useState(860);
  const gradient=useId().replace(/:/g,'');
  useEffect(()=>{
    if(!host.current)return;
    const observer=new ResizeObserver(entries=>setWidth(Math.max(220,Math.floor(entries[0].contentRect.width))));
    observer.observe(host.current);return ()=>observer.disconnect();
  },[]);
  const h=width<540?305:346, left=width<540?42:63, right=width<540?15:33, top=61, bottom=h-54;
  const x=(micron:number)=>left+(Math.log10(micron)-Math.log10(.12))/Math.log10(30/.12)*(width-left-right);
  const values:number[]=[];
  const peerBounds=data.bands.map((_,i)=>showPeers?data.peers?.bands[i][mode].bounds:null);
  const curves=data.objects.map(obj=>data.bands.map((_,i)=>axisValue(obj,i,mode)));
  for(const b of peerBounds)if(b)values.push(...b);
  for(const curve of curves)for(const [v,e] of curve)if(v!==null&&v>0){values.push(v);if(e&&e<v)values.push(v-e);if(e)values.push(v+e);}
  if(!values.length)return <div className="fp-plot-empty">当前对象在此模式没有可绘制的数据。{mode==='ratio'?'归一化需要有效的 W1 测光。':''}</div>;
  const lo=Math.floor(Math.log10(Math.min(...values))), hi=Math.max(lo+1,Math.ceil(Math.log10(Math.max(...values))));
  const y=(v:number)=>bottom-(Math.log10(v)-lo)/(hi-lo)*(bottom-top);
  const xs=data.bands.map(b=>x(b.micron));
  const ticks=Array.from({length:hi-lo+1},(_,i)=>i+lo).filter((v,i)=>i%Math.ceil((hi-lo+1)/6)===0||v===hi);
  const superDigits = (n:number)=>String(n).split('').map(c=>c==='-'?'⁻':'⁰¹²³⁴⁵⁶⁷⁸⁹'[Number(c)]).join('');
  const groups=[{name:'GALEX',a:0,b:1,c:'#b5a0ff'},{name:'2MASS',a:2,b:4,c:'#81c9ef'},{name:'WISE',a:5,b:8,c:'#eeb788'}];
  return <div ref={host} className="fp-plot"><svg viewBox={'0 0 '+width+' '+h} role="img" aria-label="九波段测光比较，横轴为观测波长，纵轴为对数刻度">
    <defs><linearGradient id={gradient} x1="0" x2="1" y1="0" y2=".1"><stop stopColor="#8d75d7" stopOpacity=".32"/><stop offset=".45" stopColor="#719dc7" stopOpacity=".22"/><stop offset="1" stopColor="#e6af78" stopOpacity=".25"/></linearGradient></defs>
    {groups.map(g=><g key={g.name}><line x1={xs[g.a]} x2={xs[g.b]} y1="29" y2="29" stroke={g.c} opacity=".4"/>
      <text x={(xs[g.a]+xs[g.b])/2} y="21" textAnchor="middle" fill={g.c} className="fp-survey">{g.name}</text></g>)}
    {ticks.map(t=><g key={t}><line x1={left} x2={width-right} y1={y(10**t)} y2={y(10**t)} stroke="#303642" strokeDasharray="2 5"/>
      <text x={left-7} y={y(10**t)+4} textAnchor="end" fill="#a3b1bc">{'10'+superDigits(t)}</text></g>)}
    {peerBounds.map((b,i)=>{const prev=peerBounds[i-1];return i&&b&&prev?<path key={i} d={`M ${xs[i-1]} ${y(prev[0])} L ${xs[i]} ${y(b[0])} L ${xs[i]} ${y(b[1])} L ${xs[i-1]} ${y(prev[1])} Z`} fill={'url(#'+gradient+')'}/>:null;})}
    <line x1={xs[band]} x2={xs[band]} y1="37" y2={bottom} stroke="#c6d3d7" opacity=".52" strokeDasharray="3 4"/>
    {curves.map((curve,k)=><g key={k} stroke={swatches[k]}>{curve.map(([v,err],i)=>{
      if(v===null||v<=0)return null;
      const xx=xs[i], yy=y(v), prev=curve[i-1]?.[0];
      const ylow=err&&err<v?y(v-err):bottom;
      return <g key={i}>{prev!=null&&prev>0&&<line x1={xs[i-1]} x2={xx} y1={y(prev)} y2={yy} strokeWidth="2.3" strokeDasharray={k?'6 4':undefined}/>}
        {err!==null&&err>0&&<path d={`M ${xx} ${ylow} V ${y(v+err)} m -3 0 h 6`+(err<v?` M ${xx-3} ${ylow} h 6`:'')} fill="none" opacity=".83" strokeWidth="1.1"/>}
        {k===0?<circle cx={xx} cy={yy} r={band===i?5:3.8} fill="#10282b" strokeWidth="2"/>:
          <path d={`M ${xx} ${yy-4.8} l 4.8 4.8 -4.8 4.8 -4.8 -4.8 Z`} fill="#342623" strokeWidth="1.7"/>}
      </g>;
    })}</g>)}
    {[.2,1,3,10,20].map(v=><text key={v} x={x(v)} y={bottom+20} fill="#aab9c5" textAnchor="middle">{v}</text>)}
    <text x={(width+left-right)/2} y={h-5} textAnchor="middle" fill="#b6c5cb">观测波长（μm，对数刻度）</text>
    {xs.map((xpos,i)=>{const l=i?(xpos+xs[i-1])/2:left,r=i<xs.length-1?(xpos+xs[i+1])/2:width-right;
      return <rect key={i} x={l} width={r-l} y="31" height={bottom-31} fill="transparent" onPointerEnter={e=>{if(e.pointerType==='mouse')setBand(i);}} onClick={()=>setBand(i)}/>;})}
  </svg></div>;
}

export function FingerprintView({releaseId}:{releaseId:string}) {
  const [params]=useSearchParams();
  const first=params.get('object')?.trim()||presets[0];
  return <FingerprintSession key={releaseId+'|'+first} release={releaseId} initial={first}/>;
}

function FingerprintSession({release,initial}:{release:string;initial:string}) {
  const [names,setNames]=useState<[string,string]>([initial,initial.toLowerCase()===presets[1].toLowerCase()?presets[0]:presets[1]]);
  const [mode,setMode]=useState<Mode>('absolute');
  const [band,setBand]=useState(0);
  const [showPeers,setShowPeers]=useState(true);
  const [dataset,setDataset]=useState<{key:string;data:Dataset}|null>(null);
  const [failure,setFailure]=useState('');
  const [retry,setRetry]=useState(0);
  const key=JSON.stringify(names);
  useEffect(()=>{
    const ctl=new AbortController();setFailure('');
    read<Dataset>('',release,{first:names[0],second:names[1]},ctl.signal).then(data=>{
      if(!ctl.signal.aborted)setDataset({key,data});
    }).catch(e=>{if(!ctl.signal.aborted)setFailure(e.message);});
    return ()=>ctl.abort();
  },[key,release,retry,names]);
  const data=dataset?.key===key?dataset.data:null;
  const chosen=data?.bands[band];
  const pop=data?.peers?.bands[band][mode];
  return <section className="fp-view" aria-label="九波段测光指纹">
    <header className="fp-head"><div><p className="fp-kicker">GALEX <i/> 2MASS <i/> WISE</p><h1>九波段测光指纹</h1></div>
      <p>从远紫外到中红外，对比两座星系在哪些波段更亮。</p></header>
    <div className="fp-targets">
      {[0,1].map((k)=><Target key={k} slot={k} name={names[k]} record={data?.objects[k]??null} release={release} loading={!data&&!failure}
        onSelect={v=>setNames(n=>k===0?[v,n[1]]:[n[0],v])}/>)}
      <button type="button" className="fp-swap" aria-label="交换比较对象" title="交换比较对象" onClick={()=>setNames(n=>[n[1],n[0]])}><ArrowLeftRight size={18}/></button>
    </div>
    <div className="fp-shortcuts"><span>可拖入上方框内</span>{presets.map(v=><button type="button" draggable key={v} title={'拖入比较框，或点击设为 A：'+v}
      onDragStart={e=>{e.dataTransfer.setData('application/x-cosmos-object',v);e.dataTransfer.effectAllowed='copy';}} onClick={()=>setNames([v,names[1]])}>{label(v)}</button>)}</div>
    {failure?<div className="fp-status" role="alert">{failure} <button onClick={()=>setRetry(n=>n+1)}>重试</button></div>:!data?
      <div className="fp-status" role="status">正在读取九波段测光与同质量样本…</div>:
    <><article className="fp-chart">
      <div className="fp-chart-head"><div className="fp-quantity">{mode==='absolute'?'波段光度':'相对 W1 光度'} <small>{mode==='absolute'?'erg / s':'W1 = 1'}</small></div>
        <div className="fp-tabs">{(['absolute','ratio'] as const).map(m=><button type="button" key={m} aria-pressed={m===mode} onClick={()=>setMode(m)}>{m==='absolute'?'绝对光度':'W1 归一化'}</button>)}</div></div>
      <div className="fp-legend"><span><i/>{label(names[0])}</span><span><i/>{label(names[1])}</span><label><input type="checkbox" checked={showPeers} onChange={e=>setShowPeers(e.target.checked)}/>同质量样本 P16–P84</label></div>
      <FingerprintPlot data={data} mode={mode} band={band} setBand={setBand} showPeers={showPeers}/>
      <div className="fp-bands">{data.bands.map((b,i)=><button key={b.code} type="button" onClick={()=>setBand(i)} aria-label={'查看 '+b.code+' 波段'} aria-pressed={i===band}>{b.code}</button>)}</div>
      {chosen&&<section className="fp-readout" aria-label="当前波段读数"><div className="fp-readout-band"><b>{chosen.code}</b><small>{chosen.survey} · {chosen.micron} μm</small></div>
        {data.objects.map((obj,i)=>{const [value,error]=axisValue(obj,band,mode);return <div key={i}><small>{label(names[i])}</small><b className={'fp-reading-'+i}>{compact(value)}</b>
          <small>{!obj?'目录未匹配':value==null?(mode==='ratio'&&!obj.measurements[5].value?'缺少 W1 基准':'无有效测光'):error==null?'误差未收录':mode==='ratio'&&band===5?'归一化基准':'± '+compact(error)}</small></div>;})}
        <div><small>逐波段参考样本</small><b>{pop?nf.format(pop.count):'—'}</b><small>{pop?.bounds?compact(pop.bounds[0])+' 至 '+compact(pop.bounds[1]):'无可用分位区间'}</small></div></section>}
    </article>
    <div className="fp-provenance">
      <p>{data.peers?`参照 A 的质量区间为 log₁₀(M★/M☉) ∈ [${data.peers.log_min.toFixed(2)}, ${data.peers.log_max.toFixed(2)})，共 ${nf.format(data.peers.members)} 个距离合格的 G 类星系。各波段取有值样本的第 16 至 84 百分位，少于 10 个不绘制。`:'对象 A 缺少合格距离或恒星质量，无法建立同质量参照。'}</p>
      <details><summary>测量口径与来源</summary>
        <p>亮点代表滤镜中心附近的宽带测光，连线辅助比较。W1 比值使用每个对象自己的 3.4 μm 波段。绝对误差取目录光度不确定度。比值误差由两个波段的星等误差按独立近似传播，共同距离项抵消。缺测处留空。</p>
        <p>质量估计本身使用 W1，因此质量匹配与 W1 有关。三套巡天的孔径和分辨率可能不同。未统一做 K 校正或信噪比筛选。</p>
        {data.objects.map((obj,i)=>obj&&<p key={i}><b>{label(obj.name)}</b> · 目录行 {nf.format(obj.row)} ·
          {Object.entries(obj.catalogs).map(([survey,v])=>' '+survey+' '+(v||'未收录')).join(' / ')}
          {!obj.distance_ok&&' · 目录距离未通过质量筛选'}{obj.sfr_caution&&' · SFR 估值带谨慎标记'}</p>)}
        <a href="https://ned.ipac.caltech.edu/NED%3A%3ALVS/" target="_blank" rel="noreferrer">NASA/IPAC NED-LVS 字段说明 ↗</a>
      </details>
    </div></>}
  </section>;
}
