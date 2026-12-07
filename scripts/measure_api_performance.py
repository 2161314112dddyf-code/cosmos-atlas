"""HTTP measurements against the actual local service after the pipeline finishes."""
import sys,time,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx,numpy as np
from pipelines.common import ROOT,now,write_json

with httpx.Client(base_url='http://127.0.0.1:8000',timeout=30,trust_env=False) as c:
    state=c.get('/api/v1/catalogs').json()['data'];rid=state['active_release_id']
    first=c.get('/api/v1/galaxies',params={'release_id':rid,'page_size':1});first.raise_for_status()
    oid=first.json()['data']['items'][0]['object_id']
    report={'executed_at':now(),'release_id':rid,'scope':'Actual loopback HTTP; one warmup + 30 sequential requests per case; OS cache not cleared; no parallel workload intentionally launched by this probe','results':[]}
    cases=[('overview',{},1500),('galaxies/sky',{'view':'cells','level':'L0'},2000),('galaxies',{'page_size':20},1000),('galaxies/'+oid,{},1000),('observatory',{},None)]
    for route,filters,target in cases:
        timings=[];sizes=[]
        for i in range(31):
            start=time.perf_counter();r=c.get('/api/v1/'+route,params={'release_id':rid,**filters});r.raise_for_status()
            body=r.json()
            assert body['meta']['release_id']==rid
            if i:timings.append((time.perf_counter()-start)*1000);sizes.append(len(r.content))
        result={'route':route,'parameters':filters,'repetitions':30,'median_ms':round(statistics.median(timings),2),'p95_ms':round(float(np.percentile(timings,95)),2),'target_p95_ms':target,'maximum_decoded_response_bytes':max(sizes)}
        result['target_passed']=result['p95_ms']<=target if target else None
        report['results'].append(result);write_json(ROOT/'reports/acceptance/http-performance.json',report);print(result,flush=True)
