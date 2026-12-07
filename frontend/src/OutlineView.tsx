import {useEffect, useMemo, useState} from 'react';
import {Link, useSearchParams} from 'react-router-dom';
import {Minus, Plus, Crosshair, ArrowUpRight} from 'lucide-react';
import {projectOutline, uncertainPA as dim} from './projectOutline';
import './outlines.css';

type Position = {ra:number; dec:number};
type Field = Position & {radius:number};
type Galaxy = Position & {name:string; major_arcsec:number; ratio:number; pa:number; survey:string; band:string; refcode:string|null; source_row:number};
type Slice = {objects:Galaxy[]; matched:number; available:boolean; limit:number};
const regions = [
  {name:'M81 · 大熊座',ra:148.93,dec:69.32,radius:.70},
  {name:'M51 · 猎犬座',ra:202.48,dec:47.22,radius:.22},
  {name:'M31 · 仙女座',ra:10.68,dec:41.27,radius:1.32},
  {name:'M87 · 室女座',ra:187.71,dec:12.39,radius:.69},
];
const degree = Math.PI/180;
const R = 220, CX = 300, CY = 244;
const palette = ['#f8c987','#8ee2db'];
const num = new Intl.NumberFormat('zh-CN',{maximumFractionDigits:2});
const clamp = (n:number,lo:number,hi:number)=>Math.max(lo,Math.min(n,hi));
const arc = (seconds:number)=>seconds>=60?num.format(seconds/60)+'′':num.format(seconds)+'″';
function alias(name:string) {
  return name.replace(/^MESSIER 0*(\d+)([ab]?)$/i,'M$1$2');
}

function bounds(ra:string|null,dec:string|null):Field {
  const x=Number(ra),y=Number(dec);
  return ra?.trim()&&dec?.trim()&&Number.isFinite(x)&&Number.isFinite(y)&&x>=0&&x<=360&&y>=-90&&y<=90
    ? {ra:x,dec:y,radius:.5}:regions[0];
}

function Footprint({galaxy,maximum,color}:{galaxy:Galaxy;maximum:number;color:string}) {
  const a=55*galaxy.major_arcsec/maximum;
  return <svg viewBox="0 0 130 124" role="img" aria-label={alias(galaxy.name)+'同角尺度轮廓'}>
    <path d="M65 3v118M5 62h120" stroke="#33474a" strokeDasharray="2 4"/>
    <ellipse cx="65" cy="62" rx={dim(galaxy)?a:a*galaxy.ratio} ry={a}
      transform={'rotate('+(-galaxy.pa)+' 65 62)'} stroke={color} strokeWidth="1.5" fill={color} fillOpacity=".12" strokeDasharray={dim(galaxy)?'4 4':undefined}/>
  </svg>;
}

export function OutlineView({releaseId}:{releaseId:string}) {
  const [params]=useSearchParams();
  const ra=params.get('ra'),dec=params.get('dec'),name=params.get('object')??'';
  return <OutlineAtlas key={JSON.stringify([releaseId,ra,dec,name])} releaseId={releaseId}
    initial={bounds(ra,dec)} name={name}/>;
}

function OutlineAtlas({releaseId,initial,name}:{releaseId:string;initial:Field;name:string}) {
  const [field,setField]=useState<Field>(initial);
  const [survey,setSurvey]=useState('all');
  const [data,setData]=useState<{key:string;slice:Slice}|null>(null);
  const [failure,setFailure]=useState('');
  const [retry,setRetry]=useState(0);
  const [a,setA]=useState<Galaxy|null>(null),[b,setB]=useState<Galaxy|null>(null);
  const [slot,setSlot]=useState<0|1>(0);
  const [custom,setCustom]=useState(false);
  const [raDraft,setRaDraft]=useState(String(field.ra)),[decDraft,setDecDraft]=useState(String(field.dec));
  const request=new URLSearchParams({release_id:releaseId,ra:String(field.ra),dec:String(field.dec),radius:String(field.radius),survey}).toString();
  useEffect(()=>{
    const controller=new AbortController();
    setFailure('');
    async function fetchSlice(){
      const response=await fetch('/api/v1/observatory/outlines?'+request,{signal:controller.signal});
      if(!response.ok)throw new Error('轮廓查询失败（HTTP '+response.status+'）');
      const body=await response.json();
      if(body.meta?.release_id!==releaseId || !Array.isArray(body.data?.objects))throw new Error('目录快照或数据格式不匹配');
      if(!controller.signal.aborted)setData({key:request,slice:body.data});
    }
    fetchSlice().catch((e:Error)=>{if(!controller.signal.aborted)setFailure(e.message);});
    return ()=>controller.abort();
  },[request,releaseId,retry]);
  const slice=data?.key===request?data.slice:null;
  const marks=useMemo(()=>{
    const frame={...field,cx:CX,cy:CY,scalePxPerRad:R/Math.tan(field.radius*degree)};
    return slice?.objects.map(g=>({g,p:projectOutline(g,frame)}))??[];
  },[slice,field]);
  const first=a??slice?.objects.find(g=>g.name===name)??slice?.objects[0]??null;
  const second=b??slice?.objects.find(g=>g.name!==first?.name)??null;
  const choices=[first,second];
  const maximum=Math.max(first?.major_arcsec??0,second?.major_arcsec??0,1);
  const scaleArcsec=[1,2,5,10,15,30,60,120,300,600,1800,3600,7200].filter(v=>
    R*Math.tan(v*degree/3600)/Math.tan(field.radius*degree)<=72).at(-1)??1;
  const scalePixels=R*Math.tan(scaleArcsec*degree/3600)/Math.tan(field.radius*degree);
  function pick(g:Galaxy,which:0|1=slot) {
    if(which===0){setA(g);setB(second?.name===g.name?first:second);}
    else{setB(g);setA(first?.name===g.name?second:first);}
    setSlot(which===0?1:0);
  }
  function changeField(f:Field) {
    setField(f);setA(null);setB(null);setSlot(0);setRaDraft(String(f.ra));setDecDraft(String(f.dec));setCustom(false);
  }
  function zoom(multiplier:number){setField(old=>({...old,radius:clamp(old.radius*multiplier,.04,12)}));}
  const region=regions.findIndex(r=>r.ra===field.ra&&r.dec===field.dec);
  return <section className="ot-atlas" aria-label="星系天区轮廓">
    <header className="ot-heading"><div><p>ANGULAR DIAMETERS</p><h1>星系轮廓</h1></div>
      <p>从地球望去，同一把角尺下的星系。</p></header>
    <div className="ot-controls">
      <label>天区<select aria-label="轮廓天区" value={custom?'custom':region<0?'center':region}
        onChange={e=>{if(e.target.value==='custom')setCustom(true);else changeField(regions[Number(e.target.value)]);}}>
        {regions.map((r,i)=><option key={r.name} value={i}>{r.name}</option>)}
        {region<0&&<option value="center">当前坐标</option>}<option value="custom">输入赤经、赤纬…</option></select></label>
      <label>测量来源<select aria-label="轮廓巡天" value={survey} onChange={e=>{setSurvey(e.target.value);setA(null);setB(null);}}>
        {['all','SGA','SDSS','2MASS','PLATE'].map(v=><option key={v} value={v}>{v==='all'?'全部巡天':v}</option>)}</select></label>
      {custom&&<form className="ot-form" onSubmit={e=>{e.preventDefault();changeField({ra:Number(raDraft),dec:Number(decDraft),radius:field.radius});}}>
        <input aria-label="中心赤经（度）" placeholder="RA °" required type="number" min="0" max="360" step="any" value={raDraft} onChange={e=>setRaDraft(e.target.value)}/>
        <input aria-label="中心赤纬（度）" placeholder="Dec °" required type="number" min="-90" max="90" step="any" value={decDraft} onChange={e=>setDecDraft(e.target.value)}/>
        <button>定位</button></form>}
    </div>
    <div className="ot-columns">
      <div className="ot-plate">
        <div className="ot-meta"><span>赤道坐标 · J2000</span><span>{num.format(field.ra)}° / {num.format(field.dec)}°</span></div>
        <svg className="ot-scope" viewBox="0 0 600 490" role="group" aria-label="北上东左的天区目录轮廓，可点击天体，或使用右侧列表选择">
          <defs><clipPath id="ot-aperture"><circle cx={CX} cy={CY} r={R}/></clipPath>
            <radialGradient id="ot-ambient"><stop stopColor="#183037"/><stop offset=".69" stopColor="#0c2028"/><stop offset="1" stopColor="#091820"/></radialGradient></defs>
          <circle cx={CX} cy={CY} r={R} fill="url(#ot-ambient)" stroke="#54666a"/>
          {Array.from({length:60},(_,i)=><path key={i} transform={'rotate('+i*6+' '+CX+' '+CY+')'} d={'M300 23v'+(i%5===0?'9':'3')} stroke={i%5===0?'#8ca2a1':'#51676a'} strokeWidth=".9"/>)}
          <text x="300" y="16" textAnchor="middle">N</text><text x="68" y="248" textAnchor="end">E</text><text x="532" y="248">W</text><text x="300" y="483" textAnchor="middle">S</text>
          <g clipPath="url(#ot-aperture)">
            {[.25,.5,.75].map(v=><circle key={v} cx={CX} cy={CY} r={R*v} fill="none" stroke="#55686a" strokeOpacity=".35" strokeDasharray="2 5"/>)}
            <path d="M80 244h440 M300 24v440" stroke="#536869" strokeOpacity=".47" strokeDasharray="2 5"/>
            {marks.slice().reverse().map(({g,p})=>{
              const which=choices.findIndex(item=>item?.name===g.name);
              const color=which>=0?palette[which]:'#a0c6c9';
              return <g key={g.source_row} className="ot-mark" onClick={()=>pick(g)}>
                <title>{g.name+' · '+arc(g.major_arcsec)}</title>
                {p.size<1.7?<circle cx={p.x} cy={p.y} r={1.25} fill={color}/>:<circle cx="0" cy="0" r="1" transform={p.transform} vectorEffect="non-scaling-stroke"
                  stroke={color} fill={color} fillOpacity={which>=0?.16:.08} strokeWidth={which>=0?1.7:.9} strokeDasharray={dim(g)?'3 3':undefined}/>}
                <circle cx={p.x} cy={p.y} r={Math.max(3,Math.min(p.size,7))} fill="transparent"/>
                {which>=0&&<g pointerEvents="none"><circle cx={p.x} cy={p.y} r="2" fill={color}/><text x={p.x+8} y={p.y-6} style={{fill:color}} className="ot-namelabel">{alias(g.name)}</text></g>}
              </g>;
            })}
          </g>
          <path d={'M28 453v5h'+scalePixels+'v-5'} stroke="#edcd93" fill="none"/><text x="28" y="447" className="ot-ruler">{arc(scaleArcsec)}</text>
        </svg>
        {(!slice||!slice.objects.length)&&<div className="ot-status" role={failure?'alert':'status'}>{failure||(!slice?'读取天区目录…':!slice.available?'本快照未收录角直径字段':'此天区没有符合筛选的测量')}
          {failure&&<button onClick={()=>setRetry(r=>r+1)}>重试</button>}</div>}
        <div className="ot-scale"><span>视场直径 <b>{num.format(field.radius*2)}°</b></span>
          <div><button type="button" aria-label="缩小天区轮廓" disabled={field.radius>=12} onClick={()=>zoom(1.7)}><Minus size={16}/></button>
          <button type="button" aria-label="重置轮廓视场" onClick={()=>zoom((regions[region]?.radius??.5)/field.radius)}><Crosshair size={15}/></button>
          <button type="button" aria-label="放大天区轮廓" disabled={field.radius<=.04} onClick={()=>zoom(1/1.7)}><Plus size={16}/></button></div></div>
      </div>
      <aside className="ot-comparator"><h2>同尺度比较</h2><p>选择 A 或 B，再点视场中的星系。</p>
        <div className="ot-pair">{choices.map((g,i)=><article key={i} style={{'--ink':palette[i]} as React.CSSProperties}>
          <button className="ot-slot" aria-label={'选择比较位置 '+(i?'B':'A')} aria-pressed={i===slot} onClick={()=>setSlot(i as 0|1)}>{i?'B':'A'}</button>
          {g?<><Footprint galaxy={g} maximum={maximum} color={palette[i]}/><h3 title={g.name}>{alias(g.name)}</h3>
            <dl>{[['长轴',arc(g.major_arcsec)],['轴比',num.format(g.ratio)],['位置角',dim(g)?'90° · 存疑':num.format(g.pa)+'°'],['巡天',g.survey+' / '+g.band]].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
            <button className="ot-recenter" type="button" onClick={()=>{
              changeField({ra:g.ra,dec:g.dec,radius:clamp(1.35*g.major_arcsec/3600,.04,12)});
              setA(g);
            }}>居中放大</button>
            <Link to={'/observatory?view=fingerprint&object='+encodeURIComponent(g.name)}>九波段指纹 <ArrowUpRight size={13}/></Link>
            {['M81','M51a'].includes(alias(g.name))&&<Link to={'/observatory?view=bands&target='+(alias(g.name)==='M81'?'M81':'M51')}>对照实拍 <ArrowUpRight size={13}/></Link>}
          </>:<p>等待选择</p>}</article>)}</div>
        <label className="ot-list">从当前天区选择 {slot?'B':'A'}
          <select aria-label="选择比较星系" disabled={!marks.length} value="" onChange={e=>{const g=slice?.objects.find(o=>o.source_row===Number(e.target.value));if(g)pick(g);}}>
            <option value="">选择目录对象…</option>{slice?.objects.map(g=><option key={g.source_row} value={g.source_row}>{g.name}</option>)}</select></label>
        <p className="ot-count">{slice&&'圈内符合条件 '+num.format(slice.matched)+' 座 · 绘出 '+num.format(slice.objects.length)+' 座'}
          {slice&&slice.matched>slice.limit?'（按视长轴降序）':''}</p>
      </aside>
    </div>
    <footer><p>按测量中心筛选。角直径、轴比与北向东量的位置角取自同一次巡天测量，只采用质量标记正常的完整记录。微小轮廓以点标示；两张比较图使用相同角尺度。2MASS 部分非圆对象的位置角记为 90°，以虚线外接圆表示方向存疑。</p>
      <a href="https://ned.ipac.caltech.edu/NED::LVS/" target="_blank" rel="noreferrer">NED-LVS 测量说明 ↗</a></footer>
  </section>;
}
