import {useEffect,useState} from 'react';
export type Row = Record<string, any>;
export type Envelope = {data:Row;meta:{release_id:string;matched_count:number|null;returned_count:number;eligible_count:number|null;excluded_count:number|null;elapsed_ms:number;query_engine:string;applied_filters:Row}};
export function useData(path:string|null,params:Row={}) {
  const key=JSON.stringify(params);
  const [state,setState]=useState<{value?:Envelope;error?:string;loading:boolean}>({loading:!!path});
  useEffect(()=>{
    if(!path){setState({loading:false});return;}
    const controller=new AbortController();
    setState(s=>({...s,error:undefined,loading:true}));
    const query=new URLSearchParams();
    Object.entries(JSON.parse(key)).forEach(([k,v])=>{if(v!==undefined&&v!==null&&v!=='')query.set(k,String(v));});
    const timer=setTimeout(()=>fetch('/api/v1/'+path+'?'+query,{signal:controller.signal}).then(async r=>{
      const body=await r.json();if(!r.ok)throw new Error(body.error?.message||'请求失败');return body;
    }).then(value=>{if(!controller.signal.aborted)setState({value,loading:false});}).catch(e=>{if(!controller.signal.aborted)setState({error:e.message,loading:false});}),120);
    return()=>{clearTimeout(timer);controller.abort();};
  },[path,key]);
  return state;
}
export const fmt=(n:unknown,digits=2)=>n===null||n===undefined?'—':typeof n==='number'?n.toLocaleString('zh-CN',{maximumFractionDigits:digits}):String(n);
