import {lazy,Suspense,useEffect,useRef,useState,ReactNode} from 'react';
import {NavLink,useSearchParams} from 'react-router-dom';
import {AtlasDensity,type DensityAtlasData} from './AtlasDensity';
import {GalaxyWedge} from './GalaxyWedge';
import type {ComponentProps} from 'react';
import {Globe2,Layers3,Orbit,Map as MapIcon,Blend,Scan,ChartNoAxesCombined} from 'lucide-react';
import './survey.css';
import {Radar,ScanLine,ArrowUpRight,Pause,Play,RotateCcw,Maximize2,Network,Download,ExternalLink,Search,RefreshCw,ChevronLeft,ChevronRight,AlertCircle} from 'lucide-react';
import {Chart} from './charts';
import {Row,fmt,useData} from './api';
import './exploration.css';

const colors=['#62dcf2','#a89aef','#f2bf77','#74d3b5','#f18fae','#7399e8'];
const axis={axisLabel:{color:'#93a6c3',fontSize:11,hideOverlap:true},axisLine:{lineStyle:{color:'#304361'}},splitLine:{lineStyle:{color:'#1a2a43'}},nameTextStyle:{color:'#93a6c3'}};
function Section({title,tag,action,children,className=''}:{title:string;tag:string;action?:ReactNode;children:ReactNode;className?:string}){return <section className={'panel '+className}><div className="panel-heading"><div><span className="eyebrow">{tag}</span><h2>{title}</h2></div>{action}</div>{children}</section>;}
function Load({query,children}:{query:ReturnType<typeof useData>;children:(data:Row)=>ReactNode}){if(query.error)return <div className="error" role="alert"><AlertCircle size={20}/><span>读取失败：{query.error}</span></div>;if(!query.value)return query.loading?<div className="skeleton"/>:<p className="empty">尚未发布数据</p>;return <>{children(query.value.data)}</>;}

function SkyGlobe({points}:{points:Row[]}){
  const canvas=useRef<HTMLCanvasElement>(null),angle=useRef({x:.35,y:1.5}),drag=useRef<{x:number;y:number}|null>(null);
  const [running,setRunning]=useState(false),[selected,setSelected]=useState<Row|null>(null);
  const projected=useRef<{x:number;y:number;p:Row}[]>([]);
  useEffect(()=>{
    const el=canvas.current;if(!el)return;const ctx=el.getContext('2d');if(!ctx)return;
    let raf=0,last=0,w=600,h=460,dirty=true;
    const vertices=points.map(p=>{const ra=p.ra_deg*Math.PI/180,dec=p.dec_deg*Math.PI/180;return {p,v:[Math.cos(dec)*Math.cos(ra),Math.sin(dec),Math.cos(dec)*Math.sin(ra)]};});
    const ro=new ResizeObserver(()=>{w=el.clientWidth;h=el.clientHeight;const dpr=Math.min(window.devicePixelRatio||1,1.5);el.width=w*dpr;el.height=h*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);dirty=true;});ro.observe(el);
    const project=(v:number[])=>{const a=angle.current;const z=v[2]*Math.cos(a.y)-v[0]*Math.sin(a.y),x=v[0]*Math.cos(a.y)+v[2]*Math.sin(a.y);return [x,v[1]*Math.cos(a.x)-z*Math.sin(a.x),v[1]*Math.sin(a.x)+z*Math.cos(a.x)];};
    let prev='';
    const draw=(time:number)=>{raf=requestAnimationFrame(draw);if(time-last<33)return;const delta=Math.min(50,time-last);last=time;
      if(running&&!drag.current&&!document.hidden)angle.current.y+=delta*.00008;
      const sig=angle.current.x+','+angle.current.y;if(!dirty&&prev===sig)return;prev=sig;dirty=false;
      ctx.clearRect(0,0,w,h);const radius=Math.min(w*.40,h*.39),cx=w/2,cy=h/2;
      const halo=ctx.createRadialGradient(cx,cy,radius*.65,cx,cy,radius*1.2);halo.addColorStop(0,'#17345918');halo.addColorStop(.8,'#24628e18');halo.addColorStop(1,'#10234000');ctx.fillStyle=halo;ctx.fillRect(0,0,w,h);
      const path=(vs:number[][])=>{ctx.beginPath();vs.forEach((v,i)=>{const p=project(v);const x=cx+p[0]*radius,y=cy-p[1]*radius;i?ctx.lineTo(x,y):ctx.moveTo(x,y);});ctx.stroke();};
      ctx.lineWidth=.7;ctx.strokeStyle='#426a8b38';
      for(let lat=-60;lat<=60;lat+=30){const d=lat*Math.PI/180;path(Array.from({length:121},(_,i)=>{const r=i*Math.PI/60;return [Math.cos(d)*Math.cos(r),Math.sin(d),Math.cos(d)*Math.sin(r)];}));}
      for(let lon=0;lon<180;lon+=30){const r=lon*Math.PI/180;path(Array.from({length:121},(_,i)=>{const d=i*Math.PI/60;return [Math.cos(d)*Math.cos(r),Math.sin(d),Math.cos(d)*Math.sin(r)];}));}
      ctx.strokeStyle='#65bfd659';ctx.beginPath();ctx.arc(cx,cy,radius,0,Math.PI*2);ctx.stroke();
      const projectedPoints=vertices.map(({v,p})=>({v:project(v),p})).sort((a,b)=>a.v[2]-b.v[2]);projected.current=[];
      for(const {v,p} of projectedPoints){const x=cx+v[0]*radius,y=cy-v[1]*radius;ctx.fillStyle=v[2]<0?'rgba(104,134,189,.22)':`rgba(${v[2]>.6?'114,225,244':'178,160,239'},${.4+v[2]*.5})`;ctx.beginPath();ctx.arc(x,y,v[2]<0?.8:1.1+v[2]*.7,0,Math.PI*2);ctx.fill();if(v[2]>=0)projected.current.push({x,y,p});}
      ctx.font='10px Consolas';
      for (const pole of [-1,1]) {
        const [px,py,pz]=project([0,pole,0]);
        const x=cx+px*radius, y=cy-py*radius;
        ctx.fillStyle=pz>=0?'#c9e9ec':'#879fb0';
        ctx.fillText(pole===1?'N +90°':'S −90°',x+5,y+(pole===1?-7:14));
      }
    };raf=requestAnimationFrame(draw);return()=>{cancelAnimationFrame(raf);ro.disconnect();};
  },[points,running]);
  function pick(e:React.PointerEvent<HTMLCanvasElement>){if(drag.current)return;const box=e.currentTarget.getBoundingClientRect(),x=e.clientX-box.left,y=e.clientY-box.top;let nearest:{x:number;y:number;p:Row}|undefined,best=100;for(const p of projected.current){const d=(p.x-x)**2+(p.y-y)**2;if(d<best){best=d;nearest=p;}}setSelected(nearest?.p||null);}
  return <div className="globe-shell"><div className="globe-hud"><span><i/> EQUATORIAL / J2000</span><span>DIRECTION FIELD</span></div><canvas ref={canvas} className="sky-globe" role="img" aria-label="真实星系方向球面，拖动或方向键旋转，不表示三维距离" tabIndex={0}
    onKeyDown={e=>{if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home'].includes(e.key)){e.preventDefault();if(e.key==='Home')angle.current={x:.35,y:1.5};else if(e.key==='ArrowLeft')angle.current.y-=.1;else if(e.key==='ArrowRight')angle.current.y+=.1;else angle.current.x+=e.key==='ArrowUp'?.1:-.1;}}}
    onPointerDown={e=>{drag.current={x:e.clientX,y:e.clientY};e.currentTarget.setPointerCapture(e.pointerId);setSelected(null);}}
    onPointerMove={e=>{if(drag.current){angle.current.y+=(e.clientX-drag.current.x)*.007;angle.current.x=Math.max(-1.5,Math.min(1.5,angle.current.x+(e.clientY-drag.current.y)*.007));drag.current={x:e.clientX,y:e.clientY};}else pick(e);}}
    onPointerUp={e=>{drag.current=null;e.currentTarget.releasePointerCapture(e.pointerId);pick(e);}} onPointerCancel={()=>{drag.current=null;}} onPointerLeave={()=>setSelected(null)}/>
    {selected&&<div className="globe-object"><b>{selected.object_name}</b><span>RA {fmt(selected.ra_deg)}° · Dec {fmt(selected.dec_deg)}°</span><NavLink to={'/galaxies?q='+encodeURIComponent(selected.object_name)}>查看目录记录 ↗</NavLink></div>}
    <div className="globe-controls"><span>拖动旋转 · 悬停识别</span><button onClick={()=>setRunning(!running)} aria-label={running?'暂停旋转':'开始旋转'}>{running?<Pause size={14}/>:<Play size={14}/>} {running?'暂停':'旋转'}</button><button aria-label="重置天球方向" onClick={()=>{angle.current={x:.35,y:1.5};}}><RotateCcw size={14}/></button></div></div>;
}

function DiscoveryHistory({groups}:{groups:Row[]}){
  const allYears=groups.map(g=>g.year).filter(y=>Number.isFinite(y));const min=Math.min(...allYears),max=Math.max(...allYears);
  const [from,setFrom]=useState<number|null>(null),[method,setMethod]=useState('all');
  const methods=[...new Set(groups.map(g=>g.method||'未提供'))] as string[];
  const start=Math.max(min,Math.min(max,from??min));const years=Array.from({length:max-start+1},(_,i)=>start+i);
  const selected=method==='all'?methods:[method];
  const cells=groups.filter(g=>g.year>=start&&g.year<=max&&selected.includes(g.method||'未提供')).map(g=>[g.year-start,selected.indexOf(g.method||'未提供'),Math.log10(g.planet_count+1),g.planet_count]);
  const totals=years.map(y=>groups.filter(g=>g.year===y&&(method==='all'||(g.method||'未提供')===method)).reduce((n,g)=>n+g.planet_count,0));let sum=0;const cumulative=totals.map(n=>sum+=n);
  return <><Section title="发现的时间纹理" tag="DISCOVERY / YEAR × METHOD" action={<span className="tag">点击热格查看该年行星</span>}><div className="discovery-controls"><label>起始年份 <input aria-label="发现起始年份" type="range" min={min} max={max} value={start} onChange={e=>setFrom(+e.target.value)}/><b>{start}</b></label><select aria-label="时间图发现方法" value={method} onChange={e=>setMethod(e.target.value)}><option value="all">所有发现方法</option>{methods.map(m=><option key={m}>{m}</option>)}</select></div><div className="heatmap-scroll"><div className="heatmap-wide"><Chart height={Math.max(280,selected.length*23+110)} label="发现年份与方法热力图" onClick={p=>{if(Array.isArray(p.data))location.href=`/planets?disc_year_min=${years[p.data[0]]}&disc_year_max=${years[p.data[0]]}&discoverymethod=${encodeURIComponent(selected[p.data[1]])}`;}} option={{grid:{left:160,right:22,top:12,bottom:72},xAxis:{...axis,type:'category',data:years,axisLabel:{...axis.axisLabel,interval:Math.max(0,Math.floor(years.length/8))}},yAxis:{...axis,type:'category',data:selected,axisLabel:{...axis.axisLabel,width:140,overflow:'truncate'}},visualMap:{min:0,max:Math.max(1,...cells.map(c=>c[2])),dimension:2,orient:'horizontal',left:'center',bottom:0,itemWidth:8,itemHeight:160,text:['较多','较少'],textStyle:{color:'#94a9c5'},inRange:{color:['#152640','#306382','#72d4e3','#f2d197']}},series:[{type:'heatmap',data:cells,itemStyle:{borderWidth:2,borderColor:'#0d1729'},tooltip:{formatter:(p:Row)=>`${years[p.data[0]]} · ${selected[p.data[1]]}\n${fmt(p.data[3],0)} 颗`}}]}}/></div></div><p className="footnote">窄屏可横向滚动。色阶为 log₁₀(数量 + 1)，悬停查看原始计数。空格表示该组合无记录。年份指人类发现年份。</p></Section><Section title="我们如何逐渐认识这些世界" tag="ANNUAL COUNTS / CUMULATIVE COUNTS"><Chart label="当前目录的年度发现数和所选区间累计数" option={{grid:{left:55,right:62,top:60,bottom:40},legend:{data:['年度发现','区间累计'],textStyle:{color:'#94a9c5'},top:0},tooltip:{trigger:'axis'},xAxis:{...axis,type:'category',data:years},yAxis:[{...axis,type:'value',name:'当年 / 颗'},{...axis,type:'value',name:'累计 / 颗',splitLine:{show:false}}],series:[{name:'年度发现',type:'bar',data:totals,itemStyle:{color:'#688bbe',borderRadius:[3,3,0,0]}},{name:'区间累计',type:'line',data:cumulative,yAxisIndex:1,symbol:'none',lineStyle:{color:'#72e0e9',width:2},itemStyle:{color:'#72e0e9'},areaStyle:{color:'#52bed715'}}]}}/><p className="footnote">累计值仅汇总当前快照在所选年份、方法下的记录，不是各历史年份发布时的档案总数。缺失年份 {fmt(groups.filter(g=>g.year==null).reduce((n,g)=>n+g.planet_count,0),0)} 条。</p></Section></>;
}

function Completeness({datasets}:{datasets:Row[]}){const [dataset,setDataset]=useState('galaxies');const d=datasets.find(d=>d.dataset===dataset);if(!d)return null;const fields=d.field_quality;return <Section title="数据的完整与留白" tag="COMPLETENESS / ALL SILVER ROWS" action={<select aria-label="完整度目录" value={dataset} onChange={e=>setDataset(e.target.value)}><option value="galaxies">星系</option><option value="planets">行星</option></select>}><Chart height={Math.max(300,fields.length*26+70)} label="字段非空与缺失比例堆叠条形图" option={{grid:{left:150,right:30,top:30,bottom:30},legend:{data:['非空','缺失'],textStyle:{color:'#94a9c5'},top:0},tooltip:{trigger:'axis',axisPointer:{type:'shadow'}},xAxis:{...axis,type:'value',min:0,max:100,axisLabel:{...axis.axisLabel,formatter:'{value}%'}},yAxis:{...axis,type:'category',inverse:true,data:fields.map((f:Row)=>f.field),axisLabel:{...axis.axisLabel,width:136,overflow:'truncate'}},series:[{name:'非空',type:'bar',stack:'all',data:fields.map((f:Row)=>(d.silver_rows-f.missing_count)/Math.max(1,d.silver_rows)*100),itemStyle:{color:'#65cfcc'}},{name:'缺失',type:'bar',stack:'all',data:fields.map((f:Row)=>f.missing_count/Math.max(1,d.silver_rows)*100),itemStyle:{color:'#354361'}}]}}/><p className="footnote">分母为该目录全部 {fmt(d.silver_rows,0)} 条 Silver 记录。非空不等于科学质量合格；质量标志与限值另行判断。</p></Section>;}

const FlightDeck = lazy(() => import('./FlightDeck').then(module => ({default:module.FlightDeck})));
const BandViewer = lazy(() => import('./BandViewer').then(module => ({default:module.BandViewer})));
const OutlineView = lazy(() => import('./OutlineView').then(module => ({default:module.OutlineView})));
const FingerprintView = lazy(() => import('./FingerprintView').then(module => ({default:module.FingerprintView})));

const projections = [
  {id: 'flight', label: '星海漫游', Icon: Orbit},
  {id: 'bands', label: '多波段影像', Icon: Blend},
  {id: 'outlines', label: '天区轮廓', Icon: Scan},
  {id: 'fingerprint', label: '测光指纹', Icon: ChartNoAxesCombined},
  {id: 'sky', label: '全天密度', Icon: MapIcon},
  {id: 'radial', label: '径向剖面', Icon: Layers3},
  {id: 'globe', label: '方向天球', Icon: Globe2},
] as const;

type SurveyPayload = DensityAtlasData & {wedge: ComponentProps<typeof GalaxyWedge>['data']};

function DirectionView({data}: {data: Row}) {
  return <section className="obs-direction">
    <div className="obs-direction-notes">
      <span className="survey-kicker">EQUATORIAL COORDINATES</span>
      <h2>星系方向天球</h2>
      <p>赤经和赤纬决定点的位置。拖动天球改变视角，悬停读取对象名称与坐标。</p>
      <div className="direction-count">{fmt(data.points.length,0)} <small>个目录对象</small></div>
      <p>从 {fmt(data.sky_eligible_count,0)} 条有效方向记录中按固定哈希排序选取。所有点放在单位球面上，不表示三维空间距离。</p>
      <NavLink className="survey-textlink" to="/galaxies">打开星系目录</NavLink>
    </div>
    <SkyGlobe points={data.points}/>
  </section>;
}

function SystemCounts({data}: {data: Row}) {
  return <Section title="恒星系统收录了几颗行星" tag="SYSTEM MULTIPLICITY">
    <Chart label="宿主系统已收录行星成员数分布" option={{
      grid:{left:65,right:22,top:40,bottom:55}, tooltip:{trigger:'axis'},
      xAxis:{...axis,type:'category',name:'收录成员数',nameLocation:'middle',nameGap:30,data:data.system_multiplicity.map((r:Row)=>r.members)},
      yAxis:{...axis,type:'value',name:'系统数'},
      series:[{name:'系统数',type:'bar',data:data.system_multiplicity.map((r:Row)=>r.systems),barMaxWidth:34,itemStyle:{color:'#b7a3ee',borderRadius:[3,3,0,0]}}]
    }}/>
    <p className="footnote">按非空宿主名称分组。缺少宿主信息的 {fmt(data.planets_without_system,0)} 颗行星未计入。</p>
  </Section>;
}

export function Observatory({release}:{release:string|null}) {
  return <SurveyWorkspace key={release} release={release}/>;
}

function SurveyWorkspace({release}:{release:string|null}) {
  const [search,setSearch]=useSearchParams();
  const view=projections.find(p=>p.id===search.get('view'))?.id??'flight';
  const [layerId,setLayerId]=useState('all');
  const [fullError,setFullError]=useState('');
  const [section,setSection]=useState('discoveries');
  const root=useRef<HTMLDivElement>(null);
  const parameters={release_id:release};
  const analysisRelease=(view==='sky'||view==='radial'||view==='globe')?release:null;
  const density=useData(analysisRelease?'observatory/density':null,parameters);
  const overview=useData(analysisRelease?'overview':null,parameters);
  const needObjects=view==='globe'||section==='systems';
  const objects=useData(analysisRelease&&needObjects?'observatory':null,parameters);
  const discovery=useData(analysisRelease&&section==='discoveries'?'planets/discoveries':null,parameters);
  const quality=useData(analysisRelease&&section==='quality'?'quality':null,parameters);
  const population=density.value?.data.sky_count;
  const sourceCount=overview.value?.data.ned_source_record_count;

  async function fullscreen() {
    try {
      if(document.fullscreenElement) await document.exitFullscreen();
      else await root.current?.requestFullscreen();
      setFullError('');
    } catch {setFullError('浏览器未能切换全屏，可使用 F11。');}
  }

  const viewSwitch = (
      <nav aria-label="星系观测视图">
        {projections.map(({id,label,Icon})=><button key={id} aria-pressed={view===id}
          onClick={()=>setSearch(prev=>{const next=new URLSearchParams(prev);next.set('view',id);return next;})}>
          <Icon size={17} aria-hidden="true"/>{label}
        </button>)}
      </nav>
  );
  if(!['sky','radial','globe'].includes(view)) {
    return <div className="flight-entry">
      <div className="flight-view-switch">{viewSwitch}</div>
      <Suspense fallback={<div className="flight-loading" role="status">正在载入观测视图…</div>}>
        {view==='bands'?<BandViewer releaseId={release??undefined}/>:
          !release?<div className="flight-loading" role="status">此视图需读取已发布的本地目录快照</div>:
          view==='outlines'?<OutlineView releaseId={release}/>:
          view==='fingerprint'?<FingerprintView releaseId={release}/>:
          <FlightDeck releaseId={release}/>}
      </Suspense>
    </div>;
  }
  return <div className="observatory survey-workspace" ref={root}>
    <header className="survey-masthead">
      <div className="survey-heading">
        <span className="survey-kicker"><Orbit size={17} aria-hidden="true"/> NED LOCAL VOLUME SAMPLE</span>
        <h1>星系巡天图谱</h1>
        <p>按天球方向与光度距离，探索近邻宇宙的星系分布。</p>
      </div>
      <div className="survey-tally">
        <span>可定位星系 <b>G</b></span>
        <strong>{fmt(population,0)}</strong>
        <small>来自 {fmt(sourceCount,0)} 条 NED 源记录</small>
      </div>
    </header>
    <div className="projection-switch">
      {viewSwitch}
      <button className="survey-full" aria-label="切换观测台全屏" onClick={fullscreen}><Maximize2 size={15}/> <span>全屏</span></button>
    </div>
    {fullError&&<p role="status">{fullError}</p>}
    {view==='globe'?<Load query={objects}>{d=><DirectionView data={d}/>}</Load>:
      <Load query={density}>{raw=>{
        const d=raw as SurveyPayload;
        if(view==='sky')return <AtlasDensity data={d} releaseId={release!} layerId={layerId} onLayerChange={setLayerId}/>;
        const selected=d.layers.find(l=>l.id===layerId);
        return <div className="survey-radial">
          <label className="radial-filter">光度距离层
            <select value={layerId} onChange={e=>setLayerId(e.target.value)}>{d.layers.map(l=><option key={l.id} value={l.id}>{l.label}</option>)}</select>
          </label>
          {layerId==='unqualified'?<div className="survey-no-distance"><Layers3 size={28}/><h2>该层缺少合格距离</h2><p>{fmt(selected?.total,0)} 个星系有天球位置，无法分配径向坐标。</p></div>:
            <GalaxyWedge data={d.wedge} range={{min:selected?.lower_mpc??0,max:selected?.upper_mpc??null}}/>}
        </div>;
      }}</Load>}
    <div className="survey-secondary-head">
      <h2>目录统计</h2>
      <nav aria-label="目录统计视图">{[['discoveries','行星发现史'],['systems','系统成员'],['quality','参数完整度']].map(([id,label])=>
        <button key={id} aria-pressed={section===id} onClick={()=>setSection(id)}>{label}</button>)}</nav>
    </div>
    {section==='discoveries'&&<Load query={discovery}>{d=>d.groups.some((g:Row)=>g.year!=null)?<DiscoveryHistory groups={d.groups}/>:<p className="empty">该快照没有发现年份记录</p>}</Load>}
    {section==='systems'&&<Load query={objects}>{d=><SystemCounts data={d}/>}</Load>}
    {section==='quality'&&<Load query={quality}>{d=><Completeness datasets={d.datasets}/>}</Load>}
    <div className="survey-provenance"><span>NED-LVS · NASA Exoplanet Archive</span><NavLink to="/methods">数据来源与统计方法</NavLink></div>
  </div>;
}

function CrawlGraph({pages,edges}:{pages:Row[];edges:Row[]}){
  const nodes=pages.map((p,i)=>({id:p.url,name:({'API_TD_columns.html':'字段定义','pscp_about.html':'综合参数说明','usingTAP.html':'TAP 指南','ps-pscp_release_notes.html':'发布记录','pscp_calc.html':'计算值说明'} as Row)[p.url.split('/').pop()!]||p.url.split('/').pop(),symbolSize:p.fields_count?60:36,value:p.fields_count,itemStyle:{color:p.state==='parsed'?(p.fields_count?'#64d9e4':'#9e9de0'):'#ed98a6'},x:Math.cos(i/pages.length*Math.PI*2)*150,y:Math.sin(i/pages.length*Math.PI*2)*100}));const urls=new Set(pages.map(p=>p.url));
  return <Chart height={300} label="实际抓取页面之间的链接关系" option={{series:[{type:'graph',layout:'none',left:65,right:65,top:35,bottom:55,roam:false,edgeSymbol:['none','arrow'],edgeSymbolSize:6,label:{show:true,position:'bottom',color:'#a9bdd8',fontSize:10},data:nodes,links:edges.filter(e=>urls.has(e.source)&&urls.has(e.target)),lineStyle:{color:'#66b7cc',opacity:.45,curveness:.12},emphasis:{focus:'adjacency'},tooltip:{formatter:(p:Row)=>p.dataType==='node'?`${p.name}\n提取 ${p.value} 个字段`:'页面内真实链接'}}]}}/>;
}

export function CrawlerView(){
  const [runId,setRunId]=useState('');const [tick,setTick]=useState(0),[q,setQ]=useState(''),[page,setPage]=useState(1),[submitting,setSubmitting]=useState(false),[error,setError]=useState('');
  // Poll locally stored evidence; GET never triggers upstream HTTP requests.
  const query=useData('crawler/status',{q,page,run_id:runId,_:tick});
  useEffect(()=>{const id=setInterval(()=>setTick(t=>t+1),3000);return()=>clearInterval(id);},[]);
  async function start(){setError('');setRunId('');setSubmitting(true);try{const r=await fetch('/api/v1/crawler/runs',{method:'POST',headers:{'X-Cosmos-Action':'crawl'}});const body=await r.json();if(!r.ok)throw new Error(body.error?.message||'无法启动');setTick(t=>t+1);}catch(e){setError(String(e));}finally{setSubmitting(false);}}
  const state=query.value?.data.current_state||query.value?.data.state;const active=state==='running'||submitting;
  return <><div className="observatory-heading"><div><span className="eyebrow">PYTHON WEB CRAWLER / EVIDENCE DESK</span><h1>让采集过程，看得见<span className="title-dot">.</span></h1><p>HTTP 请求 → 链接发现 → HTML 解析 → 结构化存储，每一步都留下真实证据。</p></div><button className="primary" disabled={active} onClick={start}>{active?<RefreshCw size={16}/>:<Radar size={16}/>} {active?'正在抓取…':'启动网页爬虫'}</button></div><div className="crawler-scope"><Network size={21}/><p><b>真正的 HTML 爬取</b> · 从 NASA 官方说明页出发，跟随页面内链接；最多 5 页、深度 1、串行限速，遵守 robots.txt。与 FITS 批量下载、TAP 接口采集分别记录。</p><NavLink to="/pipeline">查看目录下载 ↗</NavLink></div>{error&&<p className="error" role="alert">{error}</p>}<Load query={query}>{d=><>{d.history?.length>0&&<div className="crawl-history"><label>查看采集运行 <select aria-label="采集历史运行" value={runId} onChange={e=>{setRunId(e.target.value);setPage(1);}}><option value="">最新运行</option>{d.history.map((r:Row)=><option key={r.run_id} value={r.run_id}>{new Date(r.started_at).toLocaleString('zh-CN')} · {r.state}</option>)}</select></label><span>{runId?'正在查看历史证据，未发起新网络请求':'最新运行可能失败或中断，历史成功证据会保留'}</span></div>}{d.state==='not_started'?<div className="empty"><Radar size={40}/><strong>等待第一次抓取</strong><p>点击上方按钮执行真实请求；这里不会预填演示结果。</p></div>:<><div className="crawl-metrics">{[['抓取页面',d.pages.filter((p:Row)=>p.state==='parsed').length,'HTML 页面解析成功'],['结构化字段',d.field_count,'从表格提取 · 去重后'],['HTTP 请求',d.requests.length,'含 robots 与重试'],['接收数据',fmt(d.bytes_received/1024,1)+' KB','本次请求实际字节']].map(([label,value,note])=><div className="metric" key={String(label)}><span className="metric-top">{label}</span><strong>{value}</strong><small>{note}</small></div>)}</div><div className="crawl-status"><span className={'tag '+(d.state==='succeeded'?'success':d.state==='failed'?'danger':'')}>{({succeeded:'抓取完成',running:'正在抓取',partial:'部分完成',failed:'抓取失败',interrupted:'运行已中断'} as Row)[d.state]||d.state}</span><code>{d.run_id}</code><span>启动 {new Date(d.started_at).toLocaleString('zh-CN')}</span><span>页面只读取本地记录，每 3 秒刷新</span></div>{(d.errors?.length>0||d.controller_error)&&<div role="alert" className="error">{d.errors?.join('；')||d.controller_error}</div>}<div className="two-col"><Section title="页面之间的真实连接" tag="DISCOVERED LINK GRAPH"><CrawlGraph pages={d.pages} edges={d.edges}/><p className="footnote">仅展示本次访问页面之间已解析到的链接。节点大小区分是否提取到字段，不表示网站流量。</p></Section><Section title="请求时间线" tag="REQUEST LATENCY / ACTUAL HTTP"><Chart height={300} label="每次真实 HTTP 请求耗时" option={{grid:{left:48,right:18,top:28,bottom:46},xAxis:{...axis,type:'category',data:d.requests.map((r:Row,i:number)=>`${i+1} · ${r.status_code??'ERR'}`)},yAxis:{...axis,type:'value',name:'毫秒'},series:[{type:'bar',barMaxWidth:32,data:d.requests.map((r:Row)=>({value:r.elapsed_ms,itemStyle:{color:r.status_code===200?'#68d6da':'#f2bf77'}}))}]}}/><p className="footnote">耗时覆盖请求与响应读取，不含限速等待。重试单独计数；间隔 {d.request_interval_seconds} 秒。</p></Section></div><Section title="采集凭证" tag="SAVED HTML / HASH / PARSER RESULT"><div className="crawl-pages">{d.pages.map((p:Row,i:number)=><article key={p.url}><div className="page-number">0{i+1}</div><div><a href={p.url} target="_blank" rel="noreferrer">{p.title}<ExternalLink size={13}/></a><p>{p.url}</p><div className="page-evidence"><span>深度 {p.depth}</span><span>{p.state==='parsed'?'解析成功':p.state}</span><span>字段 {p.fields_count}</span><span>链接 {p.links_count}</span></div>{p.parent&&<small>发现于 {p.parent.split('/').pop()}</small>}{p.sha256&&<code className="wrap">SHA256 {p.sha256}</code>}{p.error&&<span className="error-text">{p.error}</span>}</div></article>)}</div></Section><Section title="从网页表格，提取数据字典" tag="EXTRACTED TABLE ROWS" action={<label className="dictionary-search"><Search size={15}/><input aria-label="搜索抓取字段" maxLength={80} value={q} onChange={e=>{setQ(e.target.value);setPage(1);}} placeholder="搜索字段，如 pl_rade"/></label>}><div className="table-scroll"><table className="dictionary-table"><thead><tr><th>字段 / 原表行号</th><th>名称与单位</th><th>网页中的说明</th><th>来源</th></tr></thead><tbody>{d.fields.map((f:Row)=><tr key={f.source_url+f.name}><td><code>{f.name}</code><small className="table-sub">table {f.table_index} · row {f.row_index}</small></td><td>{f.label}<small className="table-sub">{f.unit||'网页未单列单位'}</small></td><td>{f.description||'未提供'}</td><td><a className="text-link" href={f.source_url} target="_blank" rel="noreferrer">官方页面 ↗</a></td></tr>)}</tbody></table>{!d.fields.length&&<p className="empty">没有匹配字段</p>}</div><div className="pagination"><span>匹配 {d.field_pagination.total} 个字段 · 第 {page} 页</span><div><button aria-label="字段上一页" disabled={page<=1} onClick={()=>setPage(page-1)}><ChevronLeft size={15}/></button><button aria-label="字段下一页" disabled={!d.field_pagination.has_next} onClick={()=>setPage(page+1)}><ChevronRight size={15}/></button></div></div><p className="footnote">名称、说明直接来自 HTML；单位仅取单位列或标签括号，没有物理推断。当前服务的字段规范仍以经过验证的目录契约为准。</p></Section><Section title="逐次请求日志" tag="REPRODUCIBLE CRAWL LOG"><div className="table-scroll"><table><thead><tr><th>请求</th><th>HTTP</th><th>尝试</th><th>耗时</th><th>字节</th><th>时间</th></tr></thead><tbody>{d.requests.map((r:Row,i:number)=><tr key={i}><td>{r.kind} · {r.url.split('/').pop()}{r.error&&<small className="error-text">{r.error}</small>}</td><td>{r.status_code??'网络错误'}</td><td>{r.attempt}</td><td>{fmt(r.elapsed_ms)} ms</td><td>{fmt(r.bytes,0)}</td><td>{new Date(r.started_at).toLocaleTimeString('zh-CN')}</td></tr>)}</tbody></table></div><p className="footnote"><Download size={12}/> 原始 HTML、SHA256 与完整 JSON 存在 data/crawl/。运行命令：python -m pipelines.cli crawl。此处为网页采集记录，不随科学数据 release 变更。</p></Section></>}</>}</Load></>;
}
