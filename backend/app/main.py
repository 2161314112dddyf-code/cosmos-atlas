from __future__ import annotations

import gzip
import hashlib
import json
import logging
import math
import time
import uuid
from pathlib import Path

import duckdb
import jsonschema
import yaml
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.query import APIError, Query, filters, galaxy_record, histogram, mass_sfr, planet_record, release, sky
from pipelines.common import DATA, REPORTS, ROOT, jobs_db, read_json

SPEC = yaml.safe_load((ROOT / 'configs/API_CONTRACT.yaml').read_text(encoding='utf-8'))
app = FastAPI(title='COSMOS ATLAS', version='1.4.0')
def combined_openapi():
    from fastapi.openapi.utils import get_openapi
    additional = get_openapi(title=app.title, version=app.version, routes=app.routes)
    additional['paths'].update(SPEC['paths'])
    additional.setdefault('components',{}).setdefault('schemas',{}).update(SPEC['components']['schemas'])
    return additional
app.openapi = combined_openapi
app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'], allow_methods=['GET'])
app.add_middleware(GZipMiddleware, minimum_size=1000)


def validate_params(request, path):
    params = SPEC['paths'][path]['get']['parameters']
    definitions = {p['name']: p for p in params}
    if set(request.query_params) - {p['name'] for p in params if p['in'] == 'query'}:
        raise APIError(422, 'INVALID_FILTER', '未知查询参数')
    out = {}
    for name, definition in definitions.items():
        schema = definition['schema']
        value = request.path_params.get(name) if definition['in'] == 'path' else request.query_params.get(name)
        if definition['in'] == 'query' and len(request.query_params.getlist(name)) > 1:
            raise APIError(422, 'INVALID_FILTER', '参数不能重复')
        if value is None:
            if definition.get('required'):
                raise APIError(422, 'INVALID_FILTER', f'缺少 {name}')
            if 'default' in schema:
                value = schema['default']
            else:
                continue
        try:
            if schema.get('type') == 'integer':
                value = int(value)
            elif schema.get('type') == 'number':
                value = float(value)
                if not math.isfinite(value):
                    raise ValueError()
            jsonschema.validate(value, schema)
        except (ValueError, TypeError, jsonschema.ValidationError):
            raise APIError(422, 'INVALID_FILTER', f'{name} 不符合接口约束')
        out[name] = value
    if out.get('ra_min', 0) == out.get('ra_max', 360):
        raise APIError(422, 'INVALID_FILTER', 'RA 起止不能相同')
    for low, high in [('dec_min', 'dec_max'), ('distance_min_mpc', 'distance_max_mpc'), ('redshift_min', 'redshift_max'), ('stellar_mass_min_msun', 'stellar_mass_max_msun'), ('disc_year_min', 'disc_year_max')]:
        if low in out and high in out and out[low] > out[high]:
            raise APIError(422, 'INVALID_FILTER', f'{low} 不能大于 {high}')
    return out


def handle(path, p):
    started = time.perf_counter()
    rid = p.get('release_id')
    matched = eligible = None
    returned = 1
    engine = 'metadata'
    warnings = []
    suffix = path.removeprefix('/api/v1/')
    if suffix in ['health', 'catalogs']:
        try:
            state = release()
        except APIError as e:
            if e.status != 503:
                raise
            state = None
        rid = state['release_id'] if state else None
        if suffix == 'health':
            data = dict(status='ok' if state else 'degraded', data_ready=bool(state), active_release_id=rid)
        else:
            keys = SPEC['components']['schemas']['CatalogSnapshot']['properties']
            snapshots = [{k: item['manifest'].get(k) for k in keys} for item in state['datasets'].values()] if state else []
            data = dict(active_release_id=rid, data_ready=bool(state), snapshots=snapshots)
    elif suffix == 'pipeline/jobs':
        with jobs_db() as c:
            items = [json.loads(r[0]) for r in c.execute('SELECT payload FROM jobs').fetchall()]
        items.sort(key=lambda x: x['started_at'], reverse=True)
        matched = len(items)
        start = (p['page'] - 1) * p['page_size']
        rows = items[start:start + p['page_size']]
        data = dict(items=rows, pagination=dict(page=p['page'], page_size=p['page_size'], total_items=matched, has_next=p['page'] * p['page_size'] < matched))
        returned = len(rows)
    else:
        state = release(rid)
        if suffix == 'overview':
            data, engine = state['overview'], 'gold'
        elif suffix == 'quality':
            data = state['quality']
        elif suffix == 'benchmarks':
            data = {'runs': [v for file in (REPORTS / 'benchmarks').glob('*.json') if (v := read_json(file)).get('release_id') == rid]}
            returned = len(data['runs'])
        else:
            q = Query(state)
            engine = 'silver'
            try:
                if suffix == 'galaxies/sky':
                    data, matched, eligible, engine = sky(q, p)
                    returned = len(data[data['representation']])
                elif suffix in ['galaxies/distributions', 'lab/histogram']:
                    data, matched, eligible = histogram(q, p)
                    returned = len(data['buckets'])
                elif suffix == 'lab/mass-sfr':
                    data, matched, eligible = mass_sfr(q, p)
                    returned = len(data['cells'])
                elif suffix in ['galaxies', 'planets']:
                    q.table(suffix)
                    where, args = filters(p, suffix)
                    matched = q.scalar(f'SELECT count(*) FROM {suffix} WHERE {where}', args)
                    key = 'object_id' if suffix == 'galaxies' else 'planet_id'
                    rows = q.rows(f'SELECT * FROM {suffix} WHERE {where} ORDER BY {key} LIMIT ? OFFSET ?', args + [p['page_size'], (p['page'] - 1) * p['page_size']])
                    data = dict(items=[(galaxy_record if suffix == 'galaxies' else planet_record)(r) for r in rows], pagination=dict(page=p['page'], page_size=p['page_size'], total_items=matched, has_next=p['page'] * p['page_size'] < matched))
                    returned = len(rows)
                elif suffix in ['galaxies/{object_id}', 'planets/{planet_id}']:
                    dataset = suffix.split('/')[0]
                    key = 'object_id' if dataset == 'galaxies' else 'planet_id'
                    q.table(dataset)
                    rows = q.rows(f'SELECT * FROM {dataset} WHERE {key}=?', [p[key]])
                    if not rows:
                        raise APIError(404, 'NOT_FOUND', '目录未收录该对象')
                    data = (galaxy_record if dataset == 'galaxies' else planet_record)(rows[0])
                    matched = 1
                elif suffix == 'planets/scatter':
                    q.table('planets')
                    where, args = filters(p, 'planets')
                    matched = q.scalar('SELECT count(*) FROM planets WHERE ' + where, args)
                    mode = p['mode']
                    x, unit = ('pl_orbper', 'day') if mode == 'radius_period' else ('pl_bmasse', 'earth_mass')
                    where += ' AND planet_' + mode + '_eligible'
                    eligible = q.scalar('SELECT count(*) FROM planets WHERE ' + where, args)
                    if eligible > 20000:
                        raise APIError(422, 'QUERY_BUDGET_EXCEEDED', '散点超过 20,000 点预算', '缩小发现年份或方法范围')
                    rows = q.rows(f'SELECT planet_id,pl_name,system_id,{x} AS x,pl_rade AS y,discoverymethod,{x}_origin AS x_origin,pl_rade_origin AS y_origin FROM planets WHERE {where} ORDER BY planet_id', args)
                    data = dict(mode=mode, x_field=x, y_field='pl_rade', x_unit=unit, y_unit='earth_radius', axis_scale='log10', points=rows)
                    returned = len(rows)
                elif suffix == 'planets/discoveries':
                    q.table('planets')
                    where, args = filters(p, 'planets')
                    matched = q.scalar('SELECT count(*) FROM planets WHERE ' + where, args)
                    rows = q.rows('SELECT disc_year AS year,discoverymethod AS method,count(*) AS planet_count FROM planets WHERE ' + where + ' GROUP BY 1,2 ORDER BY 1,2', args)
                    data = dict(groups=rows, year_meaning='human_discovery_year')
                    returned = len(rows)
                elif suffix == 'systems/{system_id}':
                    q.table('planets')
                    rows = q.rows('SELECT * FROM planets WHERE system_id=? ORDER BY pl_orbsmax NULLS LAST,pl_orbper NULLS LAST,planet_id', [p['system_id']])
                    if not rows:
                        raise APIError(404, 'NOT_FOUND', '目录未收录该系统')
                    multi = True if any((r['sy_snum'] or 0) > 1 for r in rows) else False if all(r['sy_snum'] == 1 for r in rows) else None
                    data = dict(system_id=p['system_id'], hostname=rows[0]['hostname'], index_basis='archive_hostname', known_member_count=len(rows), multiple_star_system=multi,
                                orbit_layout_kind='schematic' if multi is False else 'membership_only',
                                layout_disclaimer='不代表当前相位；大小与轨道间距未按同一真实比例。半长轴缺失时按周期排序。', members=[planet_record(r) for r in rows])
                    matched = returned = len(rows)
                else:
                    raise APIError(404, 'NOT_FOUND', '接口不存在')
            except duckdb.InterruptException:
                raise APIError(422, 'QUERY_BUDGET_EXCEEDED', '查询超过时间预算', '缩小筛选范围')
            finally:
                q.close()
    meta = dict(release_id=rid, query_hash=hashlib.sha256(json.dumps([path, p], sort_keys=True).encode()).hexdigest(), applied_filters=p,
                matched_count=matched, returned_count=returned, eligible_count=eligible,
                excluded_count=matched - eligible if matched is not None and eligible is not None else None,
                exclusion_reasons={'fails_chart_eligibility': matched - eligible} if matched is not None and eligible is not None else {},
                query_engine=engine, elapsed_ms=round((time.perf_counter() - started) * 1000, 3), sampling=None, warnings=warnings)
    result = dict(data=data, meta=meta)
    if len(gzip.compress(json.dumps(result, ensure_ascii=False, allow_nan=False).encode())) > 3145728:
        raise APIError(422, 'QUERY_BUDGET_EXCEEDED', '响应超过压缩后 3 MB 预算', '缩小筛选范围')
    return result


def endpoint(path):
    def get(request: Request):
        try:
            return handle(path, validate_params(request, path))
        except APIError as e:
            return JSONResponse(status_code=e.status, content={'error': dict(code=e.code, message=e.message, suggestion=e.suggestion, request_id=uuid.uuid4().hex)})
        except Exception:
            request_id = uuid.uuid4().hex
            logging.exception('request_id=%s', request_id)
            return JSONResponse(status_code=500, content={'error': dict(code='INTERNAL_ERROR', message='查询失败，请查看本地日志', suggestion=None, request_id=request_id)})
    return get


for path in sorted(SPEC['paths'], key=lambda p: ('{' in p, p)):
    app.add_api_route(path, endpoint(path), methods=['GET'], name=SPEC['paths'][path]['get']['operationId'])

from backend.app.exploration import router as exploration_router
app.include_router(exploration_router)
from backend.app.density import router as density_router
app.include_router(density_router)
from backend.app.cloud import router as cloud_router
app.include_router(cloud_router)
from backend.app.outlines import router as outlines_router
from backend.app.photometry import router as photometry_router
app.include_router(outlines_router)
app.include_router(photometry_router)

DIST = ROOT / 'frontend/dist'
if DIST.exists():
    app.mount('/assets', StaticFiles(directory=DIST / 'assets'), name='assets')
    if (DIST / 'observations').is_dir():
        app.mount('/observations', StaticFiles(directory=DIST / 'observations'), name='observations')
    @app.get('/{path:path}', include_in_schema=False)
    def frontend(path: str):
        if path.startswith('api/'):
            return JSONResponse(status_code=404, content={'error': 'Not found'})
        return FileResponse(DIST / 'index.html')

