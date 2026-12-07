import { useEffect, useState, type CSSProperties } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowUpRight, ChevronsLeftRight, MoveHorizontal, RefreshCw } from 'lucide-react';
import { useData } from './api';
import { projectOutline, uncertainPA } from './projectOutline';
import './band-viewer.css';

const bands = {
  optical: {name:'可见光 R', instrument:'地面光学成像', tone:'#a9d8ef', help:'恒星的可见光勾勒出星盘和旋臂，前景尘埃会遮蔽部分星光。'},
  irac1: {name:'3.6 μm', instrument:'Spitzer / IRAC', tone:'#dbc9ee', help:'近红外图像突出恒星光较强的区域，适合观察核球与星盘的轮廓。'},
  irac4: {name:'8 μm', instrument:'Spitzer / IRAC', tone:'#f9a279', help:'旋臂中富含尘埃的细长结构在此波段醒目。图像也包含恒星与其他辐射成分。'},
  mips24: {name:'24 μm', instrument:'Spitzer / MIPS', tone:'#ff807c', help:'中红外突出较暖的尘埃。明亮结点常出现在有年轻恒星加热周围尘埃的位置。'},
};
type Band = keyof typeof bands;
const targets = {
  M81:{name:'波德星系', catalog:'NGC 3031', ned:'MESSIER 081', prompt:'从中央核球移向星盘，哪个波段更容易看清两侧的旋臂？'},
  M51:{name:'涡状星系', catalog:'NGC 5194', ned:'MESSIER 051a', prompt:'沿着旋臂向外看，哪些尘埃条带也能在可见光里找到？'},
};
type Target = keyof typeof targets;
type Asset = {asset:string;source:string;coverage:number};
type Manifest = {width:number;height:number;targets: Record<Target, {source_page:string;center_deg:[number,number];pixel_arcsec:number;bands:Record<Band, Asset>}>};
type Outline = {name:string;ra:number;dec:number;major_arcsec:number;ratio:number;pa:number;survey:string;band:string};

export function BandViewer({releaseId}:{releaseId?:string}={}){
  const [query,setQuery] = useSearchParams();
  const target:Target = query.get('target')?.toUpperCase()==='M51'?'M51':'M81';
  const [manifest,setManifest] = useState<Manifest|null>(null);
  const [fetchError,setFetchError] = useState(false);
  const [retry,setRetry] = useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    setFetchError(false);
    fetch('/observations/sings.json',{signal:controller.signal})
      .then(async r=>{
        if(!r.ok)throw Error('Missing manifest');
        const body=await r.json() as Manifest;
        if(!body.targets.M51?.bands?.optical || !body.targets.M81?.bands?.optical)throw Error('Invalid manifest');
        if(!controller.signal.aborted)setManifest(body);
      }).catch(()=>{if(!controller.signal.aborted)setFetchError(true);});
    return ()=>controller.abort();
  },[retry]);
  function changeTarget(next:Target){
    const copy=new URLSearchParams(query);copy.set('target',next);setQuery(copy,{preventScrollReset:true});
  }
  return <section className="bv-page">
    <div className="bv-heading"><div><span className="bv-kicker">SPITZER · SINGS</span><h1>多波段观测</h1></div>
      <div className="bv-targets" aria-label="观测目标">{(Object.keys(targets) as Target[]).map(id=><button key={id} onClick={()=>changeTarget(id)} type="button" aria-pressed={target===id}><b>{id}</b><span>{targets[id].name}</span></button>)}</div>
    </div>
    {manifest ? <BandComparison key={target} manifest={manifest} target={target} releaseId={releaseId}/> : fetchError ?
      <div className="bv-unavailable" role="alert">无法读取观测影像清单。<button onClick={()=>setRetry(n=>n+1)}>重试</button></div> :
      <p className="bv-unavailable" role="status">正在读取巡天影像…</p>}
  </section>;
}

function BandComparison({manifest,target,releaseId}:{manifest:Manifest;target:Target;releaseId?:string}){
  const [left,setLeft] = useState<Band>('optical');
  const [right,setRight] = useState<Band>('irac4');
  const [split,setSplit] = useState(50);
  const [attempt,setAttempt]=useState(0);
  const [failed,setFailed]=useState<Set<string>>(()=>new Set());
  const [loaded,setLoaded]=useState<Set<string>>(()=>new Set());
  const record=manifest.targets[target];
  const current=targets[target];
  const [showOutline,setShowOutline]=useState(false);
  const [ra,dec]=record.center_deg;
  const shapeResponse=useData(releaseId?'observatory/outlines':null,{release_id:releaseId,ra,dec,radius:.45});
  const shape:Outline|undefined=shapeResponse.value?.meta.release_id===releaseId
    ? shapeResponse.value?.data.objects.find((row:Outline)=>row.name===current.ned) : undefined;
  const projected=shape && projectOutline(shape,{ra,dec,cx:manifest.width/2,cy:manifest.height/2,scalePxPerRad:180*3600/(Math.PI*record.pixel_arcsec)});
  const catalogueLink=(view:string)=>'/observatory?'+new URLSearchParams({view,object:current.ned,...(view==='outlines'?{ra:String(ra),dec:String(dec)}:{})});
  const bandId=(band:Band)=>attempt+'-'+band;
  const error=[left,right].some(b=>failed.has(bandId(b)));
  const ready=[left,right].every(b=>loaded.has(bandId(b)));
  const scaleArcmin=target==='M51'?2:4;
  const scalePercent=100 * scaleArcmin * 60 / (record.pixel_arcsec*manifest.width);
  function choose(side:'left'|'right',band:Band){
    if(side==='left'){if(band===right)setRight(left);setLeft(band);}
    else {if(band===left)setLeft(right);setRight(band);}
  }
  const setImageState=(band:Band,success:boolean)=>{
    const key=bandId(band);
    (success?setLoaded:setFailed)(previous=>new Set(previous).add(key));
  };
  return <div className="bv-body"><div className="bv-observation">
    <div className="bv-plane" style={{'--split':split+'%',aspectRatio:manifest.width+'/'+manifest.height} as CSSProperties}>
      {[right,left].map((band,index)=><img key={bandId(band)} style={{clipPath:index?'inset(0 '+(100-split)+'% 0 0)':'inset(0 0 0 '+split+'%)'}}
        src={'/observations/'+record.bands[band].asset+(attempt?'?retry='+attempt:'')} alt={target+' '+bands[band].name+' 波段观测'}
        draggable={false} onLoad={()=>setImageState(band,true)} onError={()=>setImageState(band,false)}/>)}
      {showOutline&&shape&&projected&&<svg className="bv-contour" viewBox={'0 0 '+manifest.width+' '+manifest.height} role="img" aria-label={'目录角直径轮廓 '+shape.survey+' '+shape.band}>
        <circle r="1" cx="0" cy="0" transform={projected.transform} fill="none" stroke="#a1ffed" strokeWidth="1.6" vectorEffect="non-scaling-stroke" strokeDasharray={uncertainPA(shape)?'4 5':undefined}/>
      </svg>}
      <div className="bv-label bv-l"><i style={{background:bands[left].tone}}/>{bands[left].name}</div>
      <div className="bv-label bv-r"><i style={{background:bands[right].tone}}/>{bands[right].name}</div>
      <div className="bv-scale" style={{width:scalePercent+'%'}}><span>{scaleArcmin}′</span></div>
      <span className="bv-orientation">↑ 北 · 东 ←</span>
      {!error&&ready&&<><div className="bv-line"><span><ChevronsLeftRight size={19}/></span></div>
        <input className="bv-drag" type="range" aria-label="左右波段比较分界" min={0} max={100} value={split}
          aria-valuetext={'左侧 '+bands[left].name+' 占 '+split+'%，右侧 '+bands[right].name+' 占 '+(100-split)+'%'}
          onChange={event=>setSplit(Number(event.target.value))}/></>}
      {(error||!ready)&&<div className="bv-overlay" role={error?'alert':'status'}>{error?<><span>观测影像加载失败</span><button onClick={()=>setAttempt(i=>i+1)}><RefreshCw size={14}/>重新读取影像</button></>:'正在载入观测影像…'}</div>}
    </div>
    <div className="bv-caption"><span><MoveHorizontal size={15}/> 拖动分界线比较同一处天空</span><span>角尺度 · {record.pixel_arcsec}″/px</span></div>
    <div className="bv-outline-controls">
      <label><input type="checkbox" disabled={!shape} checked={showOutline&&!!shape} onChange={e=>setShowOutline(e.target.checked)}/>叠加目录轮廓</label>
      <span>{shape ? shape.survey+' · '+shape.band+' · 长轴 '+(shape.major_arcsec/60).toFixed(2)+'′' : shapeResponse.loading?'正在读取目录轮廓':shapeResponse.error?'目录轮廓读取失败':'当前快照无可用轮廓'}</span>
    </div>
  </div><aside className="bv-instrument">
    <div className="bv-plate-title"><span>{current.catalog}</span><h2>{current.name}</h2><p>{current.prompt}</p></div>
    {(['left','right'] as const).map((side)=>{
      const band=side==='left'?left:right;
      return <div className="bv-band" key={side} style={{'--tone':bands[band].tone} as CSSProperties}>
        <label><span>{side==='left'?'左侧影像':'右侧影像'}</span><select value={band} aria-label={side==='left'?'左侧波段':'右侧波段'} onChange={e=>choose(side,e.target.value as Band)}>
          {(Object.entries(bands) as [Band,typeof bands.optical][]).map(([key,b])=><option value={key} key={key}>{b.name}</option>)}</select></label>
        <div className="bv-instr-name"><i/>{bands[band].instrument}</div><p>{bands[band].help}</p>
        <a href={record.bands[band].source} target="_blank" rel="noreferrer">原始 FITS <ArrowUpRight size={12}/></a>
      </div>;
    })}
    <div className="bv-crosslinks"><Link to={catalogueLink('outlines')}>比较视场轮廓 <ArrowUpRight size={13}/></Link><Link to={catalogueLink('fingerprint')}>查看测光指纹 <ArrowUpRight size={13}/></Link></div>
  </aside>
  <details className="bv-method"><summary>图像配准、颜色与来源</summary><p>两侧采用同一天球坐标网格，北向上、东向左。伪彩色和亮度拉伸按波段独立设置，用于比较形态。各波段保留原始角分辨率，亮度对比与测光请使用已匹配分辨率的原始数据。</p>
    <p>影像来自 SINGS 巡天（Kennicutt 等，2003）及 NASA/IPAC 红外科学档案。<a href={record.source_page} target="_blank" rel="noreferrer">查看 {current.catalog} 官方数据页 <ArrowUpRight size={12}/></a></p></details>
  </div>;
}
