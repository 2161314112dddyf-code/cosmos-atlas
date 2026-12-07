from __future__ import annotations

import math
import re
import threading
from contextlib import contextmanager
from functools import lru_cache
from urllib.parse import urlparse

import duckdb
from bs4 import BeautifulSoup

from pipelines.common import DATA, ROOT, config, read_json
from pipelines.sources import PARAMETERS


class APIError(Exception):
    def __init__(self, status, code, message, suggestion=None):
        self.status, self.code, self.message, self.suggestion = status, code, message, suggestion


def release(release_id=None):
    active = DATA / 'active_release.json'
    if not active.exists():
        raise APIError(503, 'DATA_NOT_READY', '尚未发布数据快照', '运行采集、解析、transform、aggregate、validate、publish')
    rid = release_id or read_json(active)['release_id']
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', rid):
        raise APIError(409, 'VERSION_UNAVAILABLE', '请求的数据版本不可用')
    path = DATA / 'manifests' / (rid + '.json')
    if not path.exists():
        raise APIError(409, 'VERSION_UNAVAILABLE', '请求的数据版本不可用', '刷新整页取得当前版本')
    return read_json(path)


class Query:
    def __init__(self, state):
        self.state = state
        cfg = config()['duckdb']
        self.c = duckdb.connect(config={'threads': cfg['threads'], 'memory_limit': cfg['memory_limit']})
        self.timer = threading.Timer(cfg['query_timeout_ms'] / 1000, self.c.interrupt)
        self.timer.start()

    def close(self):
        self.timer.cancel()
        self.timer.join()
        self.c.close()

    def table(self, dataset):
        path = DATA / self.state['datasets'][dataset]['silver_path']
        self.c.read_parquet([str(p) for p in path.rglob('*.parquet')], hive_partitioning=False).create_view(dataset, replace=True)
        return dataset

    def gold(self, name):
        path = DATA / self.state['gold'][name]
        self.c.read_parquet([str(p) for p in path.glob('*.parquet')]).create_view('gold', replace=True)
        return 'gold'

    def rows(self, sql, args=None):
        result = self.c.execute(sql, args or [])
        names = [x[0] for x in result.description]
        return [dict(zip(names, r)) for r in result.fetchall()]

    def scalar(self, sql, args=None):
        return self.c.execute(sql, args or []).fetchone()[0]


def filters(p, dataset):
    parts, args = ['true'], []
    def add(sql, *values):
        parts.append(sql)
        args.extend(values)
    if dataset == 'galaxies':
        if p.get('object_type', 'G') != 'all':
            add('object_type=?', p.get('object_type', 'G'))
        r0, r1 = p.get('ra_min', 0), p.get('ra_max', 360)
        if (r0, r1) != (0, 360):
            add('(ra_deg>=? OR ra_deg<=?)' if r0 > r1 else 'ra_deg BETWEEN ? AND ?', r0, r1)
        if (p.get('dec_min', -90), p.get('dec_max', 90)) != (-90, 90):
            add('dec_deg BETWEEN ? AND ?', p.get('dec_min', -90), p.get('dec_max', 90))
        if p.get('distance_method', 'all') != 'all':
            add('distance_method=?', p['distance_method'])
        for field, lower, upper, eligible in [('distance_mpc', 'distance_min_mpc', 'distance_max_mpc', 'distance_eligible'), ('redshift', 'redshift_min', 'redshift_max', 'redshift_eligible'), ('stellar_mass_msun', 'stellar_mass_min_msun', 'stellar_mass_max_msun', 'distance_eligible')]:
            if lower in p or upper in p:
                if p.get('quality_mode', 'reliable') == 'reliable':
                    add(eligible)
                if lower in p:
                    add(field + '>=?', p[lower])
                if upper in p:
                    add(field + '<=?', p[upper])
        if p.get('q'):
            add('contains(lower(object_name), lower(?))', p['q'])
    else:
        if p.get('q'):
            add('(contains(lower(pl_name), lower(?)) OR contains(lower(hostname), lower(?)))', p['q'], p['q'])
        if p.get('discoverymethod'):
            add('discoverymethod=?', p['discoverymethod'])
        for param, op in [('disc_year_min', '>='), ('disc_year_max', '<=')]:
            if param in p:
                add('disc_year' + op + '?', p[param])
    return ' AND '.join(parts), args


def lineage(row):
    return dict(snapshot_id=row['source_snapshot_id'], source_file_sha256=row['source_file_sha256'], source_row_index=row['source_row_index'], schema_version='1')


@lru_cache(maxsize=1)
def galaxy_fields():
    import yaml
    return yaml.safe_load((ROOT / 'configs/API_CONTRACT.yaml').read_text(encoding='utf-8'))['components']['schemas']['GalaxyRecord']['properties']


def galaxy_record(row):
    obj = {k: row.get(k) for k in galaxy_fields()}
    obj['lineage'] = lineage(row)
    obj['quality_flags'] = [k + ':excluded' for k in ['sky_eligible', 'distance_eligible', 'redshift_eligible', 'mass_sfr_eligible'] if not row.get(k)]
    if row.get('ra_boundary_normalized'):
        obj['quality_flags'].append('ra_360_normalized_to_0')
    return obj


def reference(value):
    soup = BeautifulSoup(value or '', 'html.parser')
    text = soup.get_text(' ', strip=True) or None
    anchor = soup.find('a', href=True)
    url = anchor['href'] if anchor else None
    if url:
        parsed = urlparse(url)
        if parsed.scheme not in ['https', 'http'] or parsed.hostname not in ['ui.adsabs.harvard.edu', 'adsabs.harvard.edu', 'doi.org', 'exoplanetarchive.ipac.caltech.edu'] or parsed.username:
            url = None
    return text, url


def planet_record(row):
    base = ['planet_id', 'pl_name', 'hostname', 'system_id', 'discoverymethod', 'disc_year', 'pl_controv_flag', 'sy_pnum', 'sy_snum', 'cb_flag', 'ra_deg', 'dec_deg']
    result = {k: row.get(k) for k in base}
    result['parameters'] = {}
    for name, unit in PARAMETERS.items():
        text, url = reference(row.get(name + '_reflink'))
        flag = row.get(name + 'lim')
        result['parameters'][name] = dict(value=row.get(name), unit=unit, error_upper=row.get(name + 'err1'), error_lower=row.get(name + 'err2'), limit_flag=flag,
                                          limit_kind={0: 'measurement', 1: 'upper', -1: 'lower'}.get(flag, 'unknown'),
                                          origin=row.get(name + '_origin', 'unknown'), reference_text=text, reference_url=url,
                                          provenance=row.get('pl_bmassprov') if name == 'pl_bmasse' else None)
    result['quality_flags'] = [x + ':excluded' for x in ['planet_radius_period_eligible', 'planet_mass_radius_eligible'] if not row.get(x)]
    result['lineage'] = lineage(row)
    return result


def sky(q, p):
    q.table('galaxies')
    where, args = filters(p, 'galaxies')
    matched = q.scalar('SELECT count(*) FROM galaxies WHERE ' + where, args)
    where += ' AND sky_eligible'
    eligible = q.scalar('SELECT count(*) FROM galaxies WHERE ' + where, args)
    data = dict(representation='cells', grid_level=None, n_ra=None, n_sin_dec=None, coordinate_frame='Equatorial J2000', projection='ra_sin_dec_equal_area', cells=[], points=[])
    if p.get('view') == 'points' or (p.get('view') == 'auto' and eligible <= 20000):
        if eligible > 20000:
            raise APIError(422, 'QUERY_BUDGET_EXCEEDED', '点图最多 20,000 个对象', '选择聚合视图或缩小天区')
        data['representation'] = 'points'
        data['points'] = q.rows('SELECT object_id,ra_deg,dec_deg,distance_mpc FROM galaxies WHERE ' + where + ' ORDER BY object_id', args)
        return data, matched, eligible, 'silver'
    engine = 'silver'
    spatial = any(p.get(k, d) != d for k, d in [('ra_min', 0), ('ra_max', 360), ('dec_min', -90), ('dec_max', 90)])
    compatible = not spatial and p.get('object_type', 'G') == 'G' and p.get('distance_method', 'all') == 'all' and not any(k in p for k in ['distance_min_mpc', 'distance_max_mpc', 'redshift_min', 'redshift_max', 'stellar_mass_min_msun', 'stellar_mass_max_msun'])
    level = p.get('level', 'auto')
    levels = ['L2', 'L1', 'L0'] if level == 'auto' else ['L0', 'L1', 'L2'][:int(level[1]) + 1][::-1]
    for level in levels:
        dims = config()['analysis']['sky_grids'][level]
        nr, nd = dims['n_ra'], dims['n_sin_dec']
        if compatible:
            q.gold('sky_' + level)
            rows = q.rows('SELECT * FROM gold ORDER BY ra_bin,dec_bin LIMIT 5001')
            engine = 'gold'
        else:
            rows = q.rows(f'SELECT least({nr-1},floor(ra_deg/360*{nr}))::INTEGER AS ra_bin,least({nd-1},floor((sin(radians(dec_deg))+1)/2*{nd}))::INTEGER AS dec_bin,count(*) AS count FROM galaxies WHERE {where} GROUP BY 1,2 ORDER BY 1,2 LIMIT 5001', args)
        if len(rows) <= 5000:
            break
    area = 4 * math.pi / nr / nd * (180 / math.pi) ** 2
    for row in rows:
        lo, hi = row['ra_bin'] * 360 / nr, (row['ra_bin'] + 1) * 360 / nr
        dl = math.degrees(math.asin(max(-1, row['dec_bin'] * 2 / nd - 1)))
        dh = math.degrees(math.asin(min(1, (row['dec_bin'] + 1) * 2 / nd - 1)))
        r0, r1 = p.get('ra_min', 0), p.get('ra_max', 360)
        ra_full = lo >= r0 and hi <= r1 if r0 < r1 else lo >= r0 or hi <= r1
        clipped = not (ra_full and dl >= p.get('dec_min', -90) and dh <= p.get('dec_max', 90))
        data['cells'].append(dict(**row, ra_left_deg=lo, ra_right_deg=hi, dec_low_deg=dl, dec_high_deg=dh, solid_angle_deg2=area, density_deg2=None if clipped else row['count'] / area, clipped=clipped))
    data.update(grid_level=level, n_ra=nr, n_sin_dec=nd)
    return data, matched, eligible, engine


UNITS = dict(distance_mpc='Mpc', redshift='dimensionless', stellar_mass_msun='solar_mass', sfr_hybrid_msun_per_yr='solar_mass_per_year', pl_rade='earth_radius', pl_orbper='day', pl_bmasse='earth_mass')


def histogram(q, p):
    dataset, field = p.get('dataset', 'galaxies'), p['field']
    if field not in UNITS or (field.startswith('pl_') != (dataset == 'planets')):
        raise APIError(422, 'INVALID_FILTER', '字段不属于所选目录')
    q.table(dataset)
    where, args = filters(p, dataset)
    matched = q.scalar(f'SELECT count(*) FROM {dataset} WHERE {where}', args)
    if dataset == 'galaxies':
        rules = {'distance_mpc': 'distance_eligible', 'redshift': 'redshift_eligible', 'stellar_mass_msun': 'distance_eligible AND stellar_mass_msun>0', 'sfr_hybrid_msun_per_yr': 'distance_eligible AND sfr_caution_flag=false AND sfr_hybrid_msun_per_yr>0'}
        rule = rules[field] if p.get('quality_mode', 'reliable') == 'reliable' else f'{field} IS NOT NULL' + (f' AND {field}>0' if field != 'redshift' else '')
    else:
        rule = f'{field}>0 AND {field}lim=0 AND {field}_origin=\'literature\''
        if field == 'pl_bmasse':
            rule += " AND mass_provenance='true_mass'"
    where += ' AND (' + rule + ')'
    scale, bins = p.get('scale', 'linear'), p.get('bins', 40)
    if scale == 'log10':
        where += f' AND {field}>0'
    stats = q.rows(f'SELECT count(*) AS n,min({field}) AS lo,max({field}) AS hi,median({field}) AS median FROM {dataset} WHERE {where}', args)[0]
    n, lo, hi = stats['n'], stats['lo'], stats['hi']
    data = dict(dataset=dataset, field=field, unit=UNITS[field], scale=scale, buckets=[], eligible_count=n, minimum=lo, maximum=hi, median=stats['median'])
    if n:
        low, high = (math.log10(lo), math.log10(hi)) if scale == 'log10' else (lo, hi)
        if high == low:
            data['buckets'] = [dict(left=lo, right=hi, right_inclusive=True, count=n)]
        else:
            expr = f'log10({field})' if scale == 'log10' else field
            width = (high - low) / bins
            counts = q.rows(f'SELECT least({bins-1},floor(({expr}-?)/?))::INTEGER AS bin,count(*) AS n FROM {dataset} WHERE {where} GROUP BY 1', [low, width] + args)
            by = {r['bin']: r['n'] for r in counts}
            for i in range(bins):
                l, r = low + i * width, low + (i + 1) * width
                data['buckets'].append(dict(left=10 ** l if scale == 'log10' else l, right=hi if i == bins - 1 else 10 ** r if scale == 'log10' else r, right_inclusive=i == bins - 1, count=by.get(i, 0)))
    return data, matched, n


def mass_sfr(q, p):
    q.table('galaxies')
    where, args = filters(p, 'galaxies')
    matched = q.scalar('SELECT count(*) FROM galaxies WHERE ' + where, args)
    rule = 'mass_sfr_eligible' if p.get('quality_mode', 'reliable') == 'reliable' else 'stellar_mass_msun>0 AND sfr_hybrid_msun_per_yr>0 AND distance_mpc>0'
    where += ' AND ' + rule
    stats = q.rows(f'SELECT count(*) n,min(log10(stellar_mass_msun)) xl,max(log10(stellar_mass_msun)) xh,min(log10(sfr_hybrid_msun_per_yr)) yl,max(log10(sfr_hybrid_msun_per_yr)) yh FROM galaxies WHERE {where}', args)[0]
    n, bins = stats['n'], p.get('bins', 40)
    cells = []
    if n:
        xl, yl = stats['xl'], stats['yl']
        wx, wy = (stats['xh'] - xl) / bins or 1, (stats['yh'] - yl) / bins or 1
        rows = q.rows(f'SELECT least({bins-1},floor((log10(stellar_mass_msun)-?)/?))::INT x,least({bins-1},floor((log10(sfr_hybrid_msun_per_yr)-?)/?))::INT y,count(*) count FROM galaxies WHERE {where} GROUP BY 1,2 ORDER BY 1,2', [xl, wx, yl, wy] + args)
        cells = [dict(x_log10_left=xl+r['x']*wx, x_log10_right=xl+(r['x']+1)*wx, y_log10_left=yl+r['y']*wy, y_log10_right=yl+(r['y']+1)*wy, count=r['count']) for r in rows]
    return dict(x_field='stellar_mass_msun', y_field='sfr_hybrid_msun_per_yr', x_unit='solar_mass', y_unit='solar_mass_per_year', axis_scale='log10', cells=cells, eligible_count=n), matched, n
