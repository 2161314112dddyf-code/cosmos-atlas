"""Additional crawler evidence and bounded observatory views."""
from __future__ import annotations

import threading
import time

import duckdb
from fastapi import APIRouter, Query as Param, Request
from fastapi.responses import JSONResponse

from backend.app.query import APIError, Query, release
from pipelines import crawler

router = APIRouter(prefix='/api/v1', tags=['Exploration'])
_start_lock = threading.Lock()
_thread = None
_start_error = None


def envelope(data, rid=None, elapsed=0, **meta):
    return {'data':data,'meta':dict(release_id=rid,query_engine='metadata',elapsed_ms=elapsed,
        matched_count=None,returned_count=1,eligible_count=None,excluded_count=None,applied_filters={},**meta)}


@router.get('/crawler/status')
def crawler_status(q: str = Param('', max_length=80), page: int = Param(1, ge=1, le=1000),
                   run_id: str | None = Param(None, pattern=r'^crawl-[0-9a-f]{16}$')):
    from pipelines.common import read_json
    current = crawler.latest_report()
    report = current
    if run_id and run_id != current.get('run_id'):
        path = crawler.CRAWL_ROOT / 'runs' / (run_id + '.json')
        if not path.exists():
            return JSONResponse(status_code=404,content={'error':{'message':'采集运行不存在'}})
        report = read_json(path)
    history=[]
    for path in sorted((crawler.CRAWL_ROOT/'runs').glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:10]:
        item = current if path.stem == current.get('run_id') else read_json(path)
        history.append({k:item.get(k) for k in ['run_id','state','started_at','finished_at']})
    # No raw HTML is ever served or injected into the browser.
    all_fields = report.pop('fields', [])
    found = [f for f in all_fields if q.lower() in (f['name']+' '+f['label']).lower()]
    report.update(field_count=len(all_fields), fields=found[(page-1)*20:page*20],
                  field_pagination={'page':page,'total':len(found),'has_next':page*20<len(found)},
                  controller_error=_start_error,history=history,current_state=current['state'])
    return envelope(report)


@router.post('/crawler/runs', status_code=202)
def start_crawl(request: Request):
    global _thread, _start_error
    # Fixed official seeds only; custom header prevents cross-origin form triggers.
    if request.headers.get('x-cosmos-action') != 'crawl':
        return JSONResponse(status_code=403, content={'error':{'message':'需要本地采集操作标识'}})
    with _start_lock:
        if _thread and _thread.is_alive():
            return JSONResponse(status_code=409, content={'error':{'message':'爬虫正在运行，请等待当前任务完成'}})
        _start_error = None
        def run():
            global _start_error
            try:crawler.crawl()
            except Exception as e:_start_error=str(e)[:300]
        _thread=threading.Thread(target=run, name='cosmos-documentation-crawler', daemon=True)
        _thread.start()
    return envelope({'state':'accepted'})


@router.get('/observatory')
def observatory(release_id: str = Param(..., min_length=1, max_length=80)):
    started=time.perf_counter()
    query=None
    try:
        state=release(release_id)
        query=Query(state)
        query.table('galaxies')
        total=query.scalar("SELECT count(*) FROM galaxies WHERE object_type='G' AND sky_eligible")
        points=query.rows("""SELECT object_id,object_name,ra_deg,dec_deg,distance_mpc
            FROM galaxies WHERE object_type='G' AND sky_eligible
            ORDER BY sha256(object_id || '20261026') LIMIT 4000""")
        shells=query.rows("""SELECT CASE WHEN distance_mpc<10 THEN 0 WHEN distance_mpc<100 THEN 1
            WHEN distance_mpc<300 THEN 2 WHEN distance_mpc<1000 THEN 3 ELSE 4 END AS shell,
            count(*) AS count FROM galaxies WHERE object_type='G' AND distance_eligible GROUP BY 1 ORDER BY 1""")
        types=query.rows("SELECT coalesce(object_type,'未提供') AS name,count(*) AS count FROM galaxies GROUP BY 1 ORDER BY 2 DESC LIMIT 12")
        query.table('planets')
        systems=query.rows("""SELECT members,count(*) AS systems FROM
            (SELECT system_id,count(*) AS members FROM planets WHERE system_id IS NOT NULL GROUP BY 1)
            GROUP BY 1 ORDER BY 1""")
        missing_hosts=query.scalar('SELECT count(*) FROM planets WHERE system_id IS NULL')
        data=dict(points=points,sky_eligible_count=total,distance_shells=shells,object_types=types,
                  development_sample=any('DEVELOPMENT PREFIX SAMPLE' in note for note in state['datasets']['galaxies']['manifest'].get('coverage_notes',[])),
                  system_multiplicity=systems,planets_without_system=missing_hosts,
                  coordinate_model='Equatorial J2000 unit sphere; direction only, no radial distances',
                  sampling=dict(method='deterministic_sha256_rank',seed=20261026,population=total,
                                shown=len(points),is_sample=len(points)<total),
                  statistics_scope='All records in this release; statistics are not calculated from rendered points')
        result=envelope(data,release_id,round((time.perf_counter()-started)*1000,2))
        result['meta'].update(query_engine='silver',matched_count=total,eligible_count=total,returned_count=len(points))
        return result
    except APIError as e:
        return JSONResponse(status_code=e.status,content={'error':{'code':e.code,'message':e.message}})
    except duckdb.InterruptException:
        return JSONResponse(status_code=422,content={'error':{'code':'QUERY_BUDGET_EXCEEDED','message':'查询超时，请稍后重试'}})
    finally:
        if query:query.close()
