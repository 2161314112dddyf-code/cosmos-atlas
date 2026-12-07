import {useEffect, useMemo, useRef, useState} from 'react';
import {ArrowRight, ChevronDown, CircleHelp, Compass, Crosshair, ExternalLink, Maximize, Minimize, Pause, Play, RotateCcw, X} from 'lucide-react';
import {FlightCanvas, type FlightTelemetry} from './FlightCanvas';
import {nearestInCloud} from './flightNeighbours';
import './flight-deck.css';

type Camera = 'survey'|'orbit'|'dive';
type Cloud = {points: Float32Array; count:number; eligible:number; nearest:number};
type Galaxy = {object_id:string;object_name:string;ra_deg:number;dec_deg:number;distance_mpc:number;redshift:number|null;object_url:string;lineage:{source_row_index:number}};
const modes: {id:Camera;name:string}[]=[{id:'survey',name:'全景'},{id:'orbit',name:'环绕'},{id:'dive',name:'穿行'}];
const format=new Intl.NumberFormat('zh-CN');
const smallNumber=new Intl.NumberFormat('zh-CN',{maximumFractionDigits:2});

async function readCloud(id:string,signal:AbortSignal):Promise<Cloud> {
  const query=new URLSearchParams({release_id:id});
  const response=await fetch('/api/v1/observatory/cloud?'+query,{signal});
  if(!response.ok) throw new Error('读取失败（HTTP '+response.status+'）');
  const count=Number(response.headers.get('X-Point-Count'));
  const eligible=Number(response.headers.get('X-Eligible-Count'));
  const bytes=await response.arrayBuffer();
  if(response.headers.get('X-Release-Id')!==id || !Number.isSafeInteger(count) || count<0 ||
    !Number.isSafeInteger(eligible) || eligible<count || bytes.byteLength!==count*12) throw new Error('星系坐标与版本信息不匹配');
  const points=new Float32Array(bytes);
  let nearest=0;
  let minRadius=Infinity;
  for(let i=0;i<count;i++) {
    const x=points[i*3],y=points[i*3+1],z=points[i*3+2];
    const squared=x*x+y*y+z*z;
    if(!Number.isFinite(squared)) throw new Error('坐标包含非有限数值');
    if(squared<minRadius){minRadius=squared;nearest=i;}
  }
  return {points,count,eligible,nearest};
}

export function FlightDeck({releaseId}:{releaseId:string}){
  return <FlightSession key={releaseId} releaseId={releaseId}/>;
}

function FlightSession({releaseId}:{releaseId:string}){
  const stage=useRef<HTMLElement>(null);
  const archive=useRef<HTMLElement>(null);
  const previousFocus=useRef<HTMLElement|null>(null);
  const [cloud,setCloud]=useState<Cloud|null>(null);
  const [cloudError,setCloudError]=useState('');
  const [attempt,setAttempt]=useState(0);
  const [playing,setPlaying]=useState(()=>!window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [preset,setPreset]=useState<Camera>('survey');
  const [resetKey,setResetKey]=useState(0);
  const [telemetry,setTelemetry]=useState<FlightTelemetry|null>(null);
  const [selection,setSelection]=useState<number|null>(null);
  const [focusIndex,setFocusIndex]=useState<number|null>(null);
  const [visited,setVisited]=useState<number[]>([]);
  const [record,setRecord]=useState<{index:number;galaxy:Galaxy}|null>(null);
  const [recordError,setRecordError]=useState('');
  const [recordAttempt,setRecordAttempt]=useState(0);
  const [info,setInfo]=useState(false);
  const [theatre,setTheatre]=useState(false);
  const [nativeFull,setNativeFull]=useState(false);

  useEffect(()=>{
    const controller=new AbortController();
    setCloudError('');
    readCloud(releaseId,controller.signal).then(result=>{if(!controller.signal.aborted)setCloud(result);})
      .catch((error:Error)=>{if(!controller.signal.aborted)setCloudError(error.message);});
    return ()=>controller.abort();
  },[releaseId,attempt]);
  useEffect(()=>{
    if(selection===null)return;
    const controller=new AbortController();
    const query=new URLSearchParams({release_id:releaseId});
    setRecordError('');
    async function loadRecord(){
      const r=await fetch('/api/v1/observatory/cloud/points/'+selection+'?'+query,{signal:controller.signal});
      if(!r.ok)throw new Error('档案暂时无法读取（HTTP '+r.status+'）');
      const envelope=await r.json();
      if(envelope.meta?.release_id!==releaseId || envelope.data?.point_index!==selection || !envelope.data?.object_id) throw new Error('档案版本校验失败');
      if(!controller.signal.aborted)setRecord({index:selection!,galaxy:envelope.data});
    }
    loadRecord().catch((e:Error)=>{if(!controller.signal.aborted)setRecordError(e.message);});
    return ()=>controller.abort();
  },[releaseId,selection,recordAttempt]);
  useEffect(()=>{
    function fullChange(){setNativeFull(document.fullscreenElement===stage.current);}
    document.addEventListener('fullscreenchange',fullChange);
    return ()=>document.removeEventListener('fullscreenchange',fullChange);
  },[]);
  useEffect(()=>{
    if(!theatre)return;
    const previous=document.body.style.overflow;
    document.body.style.overflow='hidden';
    return ()=>{document.body.style.overflow=previous;};
  },[theatre]);

  const neighbours=useMemo(()=>selection!==null&&cloud?nearestInCloud(cloud.points,selection,12):[],[selection,cloud]);
  const neighbour=neighbours.find(item=>!visited.includes(item.index))??neighbours[0];
  const selectedGalaxy=selection!==null&&record?.index===selection?record.galaxy:null;
  function pick(index:number,fly=false){
    if(!cloud||index<0||index>=cloud.count)return;
    if(selection===null)previousFocus.current=document.activeElement instanceof HTMLElement?document.activeElement:null;
    setPlaying(false);setInfo(false);setRecordError('');setSelection(index);
    setVisited(history=>[...history.slice(-7),index]);
    setFocusIndex(fly?index:null);
  }
  function clearPick(){
    setSelection(null);setFocusIndex(null);setVisited([]);setRecord(null);setRecordError('');
    if(previousFocus.current?.isConnected)previousFocus.current.focus({preventScroll:true});
  }
  useEffect(()=>{
    if(selection!==null)archive.current?.focus({preventScroll:true});
  },[selection]);
  useEffect(()=>{
    function onKey(e:globalThis.KeyboardEvent){
      if(e.key!=='Escape')return;
      if(selection!==null){clearPick();return;}
      if(info)setInfo(false);
      else if(theatre)setTheatre(false);
    }
    document.addEventListener('keydown',onKey);
    return ()=>document.removeEventListener('keydown',onKey);
  },[info,selection,theatre]);
  async function fullscreen(){
    if(nativeFull){await document.exitFullscreen();return;}
    if(theatre){setTheatre(false);return;}
    try {if(stage.current?.requestFullscreen)await stage.current.requestFullscreen();else setTheatre(true);}
    catch {setTheatre(true);}
  }
  function reset(){
    clearPick();setPlaying(false);setResetKey(n=>n+1);setPreset('survey');
  }
  const canFly=!!cloud?.count;
  const expanded=theatre||nativeFull;
  return <section ref={stage} className={'flight-deck'+(theatre?' fd-theatre':'')+(selection!==null?' fd-inspecting':'')} aria-label="三维星系漫游">
    <div className="fd-stage">
      {canFly&&<FlightCanvas points={cloud!.points} playing={playing} preset={preset} resetKey={resetKey}
        selectedIndex={selection} focusIndex={focusIndex} onPick={index=>pick(index)} onCamera={setTelemetry}/>}
    </div>
    <div className="fd-shade" aria-hidden="true"/>
    <div className="fd-mast">
      <header className="fd-identity">
        <div className="fd-catalog"><i aria-hidden="true"/> NED-LVS <span>/</span> 3D</div>
        <h1>星海漫游</h1>
        <p>点击一个光点，读一座星系。</p>
      </header>
      <div className="fd-utilities">
        <button type="button" onClick={()=>{setInfo(!info);if(selection!==null)clearPick();}} className="fd-icon" aria-expanded={info} aria-label="图例与数据说明" title="图例与数据说明"><CircleHelp size={17}/></button>
        <button type="button" className="fd-icon" onClick={fullscreen} aria-label={expanded?'退出剧场':'剧场全屏'} title={expanded?'退出剧场':'剧场全屏'}>{expanded?<Minimize size={16}/>:<Maximize size={16}/>}</button>
      </div>
    </div>
    {info&&<aside className="fd-info">
      <div className="fd-cardhead"><h2>数据与图例</h2><button type="button" className="fd-icon" onClick={()=>setInfo(false)} aria-label="关闭数据说明"><X size={15}/></button></div>
      <p>每个核心光点对应一个 NED-LVS 星系。视图按赤经、赤纬和目录光度距离构建，色彩由近端暖金过渡到远端冰蓝。点径与辉光用于增强空间层次。</p>
      {cloud&&<p>{format.format(cloud.eligible)} 个具备合格坐标和距离的星系中，按固定规则取样 {format.format(cloud.count)} 个。三维距离采用目录光度距离作径向尺度。</p>}
      <div className="fd-spectrum" aria-label="颜色由近端暖金到远端冰蓝"/><div className="fd-spectrum-label"><span>0 Mpc</span><span>≥900 Mpc</span></div>
      <small>快照 {releaseId}</small>
    </aside>}
    {!canFly&&<div className="fd-status" role={cloudError?'alert':'status'}>
      {!cloudError&&!cloud?<span className="fd-loader" aria-hidden="true"/>:<Crosshair size={27}/>}
      <strong>{cloudError?'无法载入星系坐标':cloud?'当前快照没有可绘制星系':'正在展开三维星系场'}</strong>
      {cloudError&&<><span>{cloudError}</span><button type="button" onClick={()=>setAttempt(a=>a+1)}>重新载入</button></>}
    </div>}
    {selection!==null&&<aside className="fd-record" ref={archive} tabIndex={-1} aria-label="选中星系档案">
      <div className="fd-cardhead"><span><Crosshair size={13}/> 星系档案</span><button type="button" className="fd-icon" aria-label="关闭星系档案" onClick={clearPick}><X size={16}/></button></div>
      {selectedGalaxy?<><h2>{selectedGalaxy.object_name}</h2>
        <dl>{[['光度距离',smallNumber.format(selectedGalaxy.distance_mpc)+' Mpc'],['赤经 / 赤纬',smallNumber.format(selectedGalaxy.ra_deg)+'° / '+smallNumber.format(selectedGalaxy.dec_deg)+'°'],['红移',selectedGalaxy.redshift==null?'未收录':selectedGalaxy.redshift.toFixed(5)]].map(([key,value])=><div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
        <div className="fd-object-views">
          <a href={'/observatory?'+new URLSearchParams({view:'outlines',ra:String(selectedGalaxy.ra_deg),dec:String(selectedGalaxy.dec_deg),object:selectedGalaxy.object_name})}>观测这片天区 ↗</a>
          <a href={'/observatory?'+new URLSearchParams({view:'fingerprint',object:selectedGalaxy.object_name})}>查看九波段指纹 ↗</a>
        </div>
        <div className="fd-sources">
          <a href={'/galaxies?q='+encodeURIComponent(selectedGalaxy.object_name)} className="fd-record-source">目录行 {format.format(selectedGalaxy.lineage.source_row_index)}</a>
          <a href={selectedGalaxy.object_url} target="_blank" rel="noreferrer" className="fd-record-source">NASA/IPAC NED <ExternalLink size={12}/></a>
        </div>
      </>:recordError?<div className="fd-record-status" role="alert">{recordError} <button type="button" onClick={()=>setRecordAttempt(a=>a+1)}>重试</button></div>:<p className="fd-record-status" role="status">读取目录记录…</p>}
      {neighbour&&<div className="fd-neighbour"><i aria-hidden="true"/><span>样本展示坐标近邻</span><b>{smallNumber.format(neighbour.separation)} Mpc</b></div>}
      <div className="fd-actions">
        <button type="button" className="fd-focus" onClick={()=>setFocusIndex(focusIndex===selection?null:selection)}>{focusIndex===selection?'返回远景':'飞近目标'}</button>
        {neighbour&&<button type="button" onClick={()=>pick(neighbour.index,true)}>前往近邻 <ArrowRight size={13}/></button>}
      </div>
    </aside>}
    <div className="fd-bottom">
      <div className="fd-readings">
        <div className="fd-tally"><span>视野样本</span><strong>{cloud?format.format(cloud.count):'—'}</strong><small>个星系</small></div>
        <div className="fd-distance"><span>视点距原点</span><strong>{telemetry?format.format(Math.round(telemetry.distance)):'—'}</strong><small>Mpc</small></div>
      </div>
      <div className="fd-console">
        <div className="fd-controlgroup">
          <button type="button" className="fd-play" disabled={!canFly} onClick={()=>{if(!playing&&selection!==null)clearPick();setPlaying(!playing);}} aria-label={playing?'暂停漫游':'开始漫游'}>{playing?<Pause size={14} fill="currentColor"/>:<Play size={14} fill="currentColor"/>}{playing?'暂停':'启航'}</button>
          <label className="fd-mode"><span>镜头</span><select aria-label="漫游镜头" value={preset} onChange={e=>{clearPick();setPreset(e.target.value as Camera);setPlaying(true);}} disabled={!canFly}>
            {modes.map(mode=><option key={mode.id} value={mode.id}>{mode.name}</option>)}</select><ChevronDown size={12}/></label>
          <button type="button" className="fd-reset" onClick={reset} disabled={!canFly} aria-label="复位镜头" title="复位镜头"><RotateCcw size={15}/></button>
        </div>
        <button type="button" className="fd-locate" onClick={()=>cloud&&pick(cloud.nearest,true)} disabled={!canFly}><Compass size={15}/> 最近的样本</button>
      </div>
    </div>
  </section>;
}
