import {useEffect,useRef} from 'react';
import * as echarts from 'echarts/core';
import {BarChart,ScatterChart,PieChart,CustomChart,LineChart,HeatmapChart,GraphChart,SankeyChart} from 'echarts/charts';
import {GridComponent,TooltipComponent,LegendComponent,LegendScrollComponent,VisualMapComponent,BrushComponent,ToolboxComponent} from 'echarts/components';
import {CanvasRenderer} from 'echarts/renderers';
import type {Envelope,Row} from './api';
import {fmt} from './api';
echarts.use([BarChart,ScatterChart,PieChart,CustomChart,LineChart,HeatmapChart,GraphChart,SankeyChart,GridComponent,TooltipComponent,LegendComponent,LegendScrollComponent,VisualMapComponent,BrushComponent,ToolboxComponent,CanvasRenderer]);

const palette=['#74c9f5','#b4a6ef','#f2bf77','#71c5ae','#ea7c8e','#7a8cca'];
const logLabel=(v:number)=>v>=10000||v<0.01?v.toExponential(0).replace('+',''):fmt(v);
const axis={axisLabel:{color:'#9caac2',fontSize:12},axisLine:{lineStyle:{color:'#344159'}},splitLine:{lineStyle:{color:'#1e2b42'}},nameTextStyle:{color:'#a3b2ca',fontSize:12}};
export function Chart({option,label,onClick,onBrush,height=340}:{option:any;label:string;onClick?:(p:any)=>void;onBrush?:(p:any)=>void;height?:number}){
  const el=useRef<HTMLDivElement>(null);const instance=useRef<echarts.ECharts|null>(null);
  useEffect(()=>{if(!el.current)return;const chart=echarts.init(el.current,undefined,{renderer:'canvas'});instance.current=chart;const ro=new ResizeObserver(()=>chart.resize());ro.observe(el.current);return()=>{ro.disconnect();chart.dispose();};},[]);
  useEffect(()=>{const c=instance.current;if(!c)return;c.setOption({backgroundColor:'transparent',animation:false,textStyle:{fontFamily:'Inter, Microsoft YaHei, sans-serif'},color:palette,tooltip:{trigger:'item',renderMode:'richText',backgroundColor:'#15213a',borderColor:'#344159',textStyle:{color:'#e8eef9'}},grid:{left:64,right:30,top:40,bottom:64},...option},true);c.off('click');c.off('brushEnd');if(onClick)c.on('click',onClick);if(onBrush)c.on('brushEnd',onBrush);},[option,onClick,onBrush]);
  return <div ref={el} className="chart" style={{height}} role="img" aria-label={label}/>;
}
export function Summary({response}:{response?:Envelope}){if(!response)return null;const m=response.meta;return <div className="chart-summary"><span>匹配 {fmt(m.matched_count,0)} · 可绘制 {fmt(m.eligible_count??m.returned_count,0)}{m.excluded_count?` · 排除 ${fmt(m.excluded_count,0)}`:''}</span><span>{m.query_engine.toUpperCase()} · {fmt(m.elapsed_ms,0)} ms</span></div>;}
export function Sky({response,onBrush,onPoint}:{response:Envelope;onBrush?:(v:Row)=>void;onPoint?:(id:string)=>void}){
  const d=response.data;const cells=d.representation==='cells';
  const values=cells?d.cells.map((c:Row)=>[(c.ra_left_deg+c.ra_right_deg)/2,(Math.sin(c.dec_low_deg*Math.PI/180)+Math.sin(c.dec_high_deg*Math.PI/180))/2,c.count,c]):d.points.map((p:Row)=>[p.ra_deg,Math.sin(p.dec_deg*Math.PI/180),1,p]);
  const max=cells?Math.max(1,...d.cells.map((c:Row)=>c.count)):1;
  return <><Chart label="星系天球分布，赤经从右向左增加，纵轴为 sin 赤纬等面积投影"
    onClick={e=>{if(!cells&&e.data?.[3]?.object_id)onPoint?.(e.data[3].object_id);}}
    onBrush={onBrush?e=>{const r=e.areas?.[0]?.coordRange;if(r)onBrush({ra_min:Math.min(...r[0]),ra_max:Math.max(...r[0]),dec_min:Math.asin(Math.max(-1,Math.min(...r[1])))*180/Math.PI,dec_max:Math.asin(Math.min(1,Math.max(...r[1])))*180/Math.PI});}:undefined}
    option={{grid:{left:64,right:30,top:32,bottom:90},xAxis:{...axis,type:'value',min:0,max:360,inverse:true,name:'赤经 RA (°)',nameLocation:'middle',nameGap:30,axisLabel:{...axis.axisLabel,hideOverlap:true}},yAxis:{...axis,type:'value',min:-1,max:1,name:'赤纬 Dec',axisLabel:{...axis.axisLabel,formatter:(v:number)=>Math.round(Math.asin(v)*180/Math.PI)+'°'}},
      brush:onBrush?{toolbox:['rect','clear'],xAxisIndex:0,yAxisIndex:0,brushMode:'single',brushStyle:{borderColor:'#74c9f5',color:'rgba(116,201,245,.12)'}}:undefined,
      visualMap:cells?{min:0,max,dimension:2,orient:'horizontal',left:'center',bottom:0,itemHeight:150,itemWidth:8,text:['记录较多','较少'],textStyle:{color:'#9caac2'},inRange:{color:['#16223d','#485398','#9293d8','#e1def6']}}:undefined,
      series:[cells?{type:'custom',data:values,renderItem:(params:any,api:any)=>{const c=values[params.dataIndex][3];const a=api.coord([c.ra_left_deg,Math.sin(c.dec_low_deg*Math.PI/180)]),b=api.coord([c.ra_right_deg,Math.sin(c.dec_high_deg*Math.PI/180)]);return {type:'rect',shape:echarts.graphic.clipRectByRect({x:Math.min(a[0],b[0]),y:Math.min(a[1],b[1]),width:Math.abs(b[0]-a[0])+0.5,height:Math.abs(b[1]-a[1])+0.5},params.coordSys),style:{fill:api.visual('color')}};},tooltip:{formatter:(p:any)=>`RA ${fmt(p.data[3].ra_left_deg)}–${fmt(p.data[3].ra_right_deg)}°\n目录记录 ${fmt(p.data[2],0)}${p.data[3].clipped?'\n边缘裁剪格：不计算密度':''}`}}:{type:'scatter',data:values,symbolSize:3,itemStyle:{color:'#a5a3e4',opacity:.7}}]}}/>
    <Summary response={response}/></>;
}
export function Scatter({response,onSelect}:{response:Envelope;onSelect?:(id:string)=>void}){
  const d=response.data;const methods=[...new Set(d.points.map((p:Row)=>p.discoverymethod||'未提供'))] as string[];
  return <><Chart label="行星参数对数散点图，点击可查看行星及系统" onClick={e=>onSelect?.(e.data[3])} option={{grid:{left:65,right:28,top:58,bottom:64},legend:{data:methods,textStyle:{color:'#a3b2ca',fontSize:11},type:'scroll',top:0,left:0,right:0,pageTextStyle:{color:'#a3b2ca'},pageIconColor:'#8cccea'},xAxis:{...axis,type:'log',axisLabel:{...axis.axisLabel,hideOverlap:true,formatter:logLabel},name:`${d.x_field==='pl_orbper'?'轨道周期 (天)':'质量 (M⊕)'}`,nameLocation:'middle',nameGap:35},yAxis:{...axis,type:'log',name:'半径 (R⊕)',nameLocation:'middle',nameGap:43,axisLabel:{...axis.axisLabel,formatter:logLabel}},series:methods.map(method=>({type:'scatter',name:method,symbolSize:5,itemStyle:{opacity:.65},data:d.points.filter((p:Row)=>(p.discoverymethod||'未提供')===method).map((p:Row)=>[p.x,p.y,p.pl_name,p.planet_id]),tooltip:{formatter:(p:any)=>`${p.data[2]}\n周期 / 质量：${fmt(p.data[0])}\n半径：${fmt(p.data[1])} R⊕`}}))}}/><Summary response={response}/></>;
}
export function Histogram({response}:{response:Envelope}){const d=response.data;return <><Chart height={300} label={`${d.field} 分布，单位 ${d.unit}`} option={{xAxis:{...axis,type:'category',name:d.unit,nameLocation:'middle',nameGap:34,data:d.buckets.map((b:Row)=>fmt(b.left)),axisLabel:{...axis.axisLabel,interval:Math.max(0,Math.floor(d.buckets.length/6)-1)}},yAxis:{...axis,type:'value',name:'目录记录数'},series:[{type:'bar',data:d.buckets.map((b:Row)=>b.count),barCategoryGap:'12%',itemStyle:{color:'#8c8bd1',borderRadius:[3,3,0,0]}}]}}/><Summary response={response}/></>;}
export function MassSfr({response}:{response:Envelope}){const d=response.data;return <><Chart label="恒星质量与恒星形成率二维分箱" option={{xAxis:{...axis,type:'value',name:'log₁₀ 恒星质量 (M☉)',nameLocation:'middle',nameGap:32,scale:true},yAxis:{...axis,type:'value',name:'log₁₀ SFR (M☉/年)',scale:true},visualMap:{min:0,max:Math.max(1,...d.cells.map((c:Row)=>c.count)),dimension:2,show:false,inRange:{color:['#354578','#aaa0e0','#f2bf77']}},series:[{type:'scatter',symbol:'rect',symbolSize:9,data:d.cells.map((c:Row)=>[(c.x_log10_left+c.x_log10_right)/2,(c.y_log10_left+c.y_log10_right)/2,c.count])}]}}/><Summary response={response}/></>;}
