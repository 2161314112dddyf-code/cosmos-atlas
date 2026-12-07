from __future__ import annotations

import json
import math
import platform
import statistics
import time
import uuid
import zipfile

import duckdb
import numpy as np
import psutil

from pipelines.common import DATA, REPORTS, ROOT, now, read_json, write_json


def benchmark():
    from pipelines.metrics import PeakRSS
    from astropy.io import fits
    from backend.app.main import app
    from fastapi.testclient import TestClient
    rid = read_json(DATA / 'active_release.json')['release_id']
    state = read_json(DATA / 'manifests' / (rid + '.json'))
    raw = DATA / state['datasets']['galaxies']['manifest']['path']
    def raw_count():
        result = np.zeros((72, 36), dtype=np.int64)
        # Compare projected scans on both storage paths: only the three fields
        # needed by this query, not the cost of normalizing all 84 FITS columns.
        with fits.open(raw, memmap=True, character_as_bytes=True) as hdus:
            for start in range(0,hdus[1].header['NAXIS2'],50000):
                batch=hdus[1].data[start:start+50000]
                ra=np.asarray(batch['ra']);dec=np.asarray(batch['dec'])
                names=np.char.strip(np.asarray(batch['objtype']).astype('U'))
                use = ((names == 'G') & np.isfinite(ra) & np.isfinite(dec) & (ra >= 0) & (ra <= 360) & (dec >= -90) & (dec <= 90))
                x = np.minimum(71, np.floor(np.where(ra[use] == 360, 0, ra[use]) / 360 * 72).astype(int))
                y = np.minimum(35, np.floor((np.sin(np.radians(dec[use])) + 1) / 2 * 36).astype(int))
                np.add.at(result, (x, y), 1)
        return {(i,j):int(result[i,j]) for i in range(72) for j in range(36) if result[i,j]}
    def parquet_count(gold=False):
        with duckdb.connect(config={'threads':2,'memory_limit':'2GB'}) as c:
            if gold:
                c.read_parquet(str(DATA / state['gold']['sky_L0'] / '*.parquet')).create_view('records')
                rows = c.execute('SELECT ra_bin,dec_bin,count FROM records').fetchall()
            else:
                c.read_parquet([str(p) for p in (DATA / state['datasets']['galaxies']['silver_path']).rglob('*.parquet')], hive_partitioning=False).create_view('records')
                rows = c.execute("SELECT least(71,floor(ra_deg/360*72))::INT,least(35,floor((sin(radians(dec_deg))+1)/2*36))::INT,count(*) FROM records WHERE object_type='G' AND sky_eligible GROUP BY 1,2").fetchall()
            return {(int(x),int(y)):n for x,y,n in rows}
    measurements, outputs = [], []
    for engine, fn in [('raw_fits',raw_count),('silver_parquet',lambda:parquet_count(False)),('gold_parquet',lambda:parquet_count(True))]:
        times=[]
        with PeakRSS() as memory:
            for iteration in range(5):
                start=time.perf_counter(); result=fn(); times.append((time.perf_counter()-start)*1000)
                print(f'benchmark {engine} {iteration+1}/5: {times[-1]:.2f} ms',flush=True)
        outputs.append(result)
        measurements.append(dict(engine=engine,repetitions=5,median_ms=statistics.median(times),p95_ms=None,peak_memory_bytes=memory.peak))
    with TestClient(app) as client, PeakRSS() as memory:
        times=[]
        for i in range(31):
            start=time.perf_counter(); r=client.get('/api/v1/galaxies/sky',params=dict(release_id=rid,view='cells',level='L0')); r.raise_for_status()
            if i: times.append((time.perf_counter()-start)*1000)
        cells=r.json()['data']['cells']
        outputs.append({(x['ra_bin'],x['dec_bin']):x['count'] for x in cells})
    measurements.append(dict(engine='api',repetitions=30,median_ms=statistics.median(times),p95_ms=float(np.percentile(times,95)),peak_memory_bytes=memory.peak))
    if not all(x == outputs[0] for x in outputs):
        raise ValueError('Benchmark result mismatch: no speed comparison published')
    import importlib.metadata
    report=dict(run_id=uuid.uuid4().hex,executed_at=now(),release_id=rid,hardware=f'{platform.platform()}; {psutil.cpu_count()} logical CPUs; {psutil.virtual_memory().total} bytes RAM',
                software={n:importlib.metadata.version(n) for n in ['duckdb','pyarrow','astropy','pyspark']},record_count=state['overview']['ned_source_record_count'],
                query_definition="G and valid sky; RA x sin(Dec) L0 counts; Raw FITS projects only objtype/ra/dec in 50,000-row batches, Silver uses predicate/projection pushdown; API TestClient in-process, no browser/network timing",
                results_equal=True,cache_label='OS cache not cleared; 5 sequential runs per storage path; API 1 warmup + 30; peak memory is process RSS sampled every 50 ms, includes baseline/imports and retained allocator memory, not incremental allocation',measurements=measurements)
    write_json(REPORTS / 'benchmarks' / (report['run_id']+'.json'),report)
    return report


def package_demo(output_path=None):
    pointer=read_json(DATA / 'active_release.json')
    rid=pointer['release_id']
    state=read_json(DATA / 'manifests' / (rid+'.json'))
    out=output_path or ROOT / 'artifacts' / f'cosmos-atlas-{rid}-offline.zip'
    out.parent.mkdir(exist_ok=True)
    if not (ROOT / 'frontend/dist/index.html').exists():
        raise ValueError('Build frontend before packaging')
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for folder in ['backend','pipelines','configs','scripts','tests','frontend/src','frontend/public','frontend/tests','frontend/dist']:
            for p in (ROOT/folder).rglob('*'):
                if p.is_file() and '__pycache__' not in p.parts:
                    z.write(p,p.relative_to(ROOT).as_posix())
        for name in ['README.md','requirements.txt','requirements.lock.txt','docs/IMPLEMENTATION_STATUS.md','docs/ACCEPTANCE_REPORT.md','docs/DEMO.md','docs/CRAWLER_AND_VISUALIZATION.md','frontend/package.json','frontend/package-lock.json','frontend/tsconfig.json','frontend/vite.config.ts','frontend/playwright.config.ts','frontend/index.html']:
            z.write(ROOT/name,name)
        # Documentation crawl evidence is separate from the scientific release.
        # Freeze the latest completed run into the offline package.
        from pipelines.crawler import CRAWL_ROOT, latest_report
        current_crawl = latest_report()
        crawl_reports = sorted((CRAWL_ROOT/'runs').glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:10]
        first = True
        for report_path in crawl_reports:
            crawl = current_crawl if report_path.stem == current_crawl.get('run_id') else read_json(report_path)
            if crawl['state'] == 'running':continue
            run = crawl['run_id']
            if first:
                z.writestr('data/crawl/latest.json', json.dumps({'run_id':run}))
                first = False
            z.writestr('data/crawl/runs/'+run+'.json', json.dumps(crawl,ensure_ascii=False))
            for event in crawl['requests']:
                if event.get('artifact'):
                    z.write(CRAWL_ROOT/event['artifact'],'data/crawl/'+event['artifact'])
        for relative in state['artifacts_sha256']:
            z.write(DATA/relative,'data/'+relative)
        z.write(DATA/'active_release.json','data/active_release.json')
        z.write(DATA/'manifests'/(rid+'.json'),'data/manifests/'+rid+'.json')
        if (DATA/'jobs.sqlite').exists():
            # A consistent SQLite backup, safe even with running collectors.
            import sqlite3,tempfile
            from contextlib import closing
            with tempfile.NamedTemporaryFile(suffix='.sqlite',delete=False) as f: backup=f.name
            try:
                with closing(sqlite3.connect(DATA/'jobs.sqlite')) as source,closing(sqlite3.connect(backup)) as target:
                    source.backup(target)
                z.write(backup,'data/jobs.sqlite')
            finally:
                __import__('pathlib').Path(backup).unlink()
        for folder in ['quality','benchmarks','acceptance','spark-events','browser']:
            for p in (REPORTS/folder).glob('*'):
                if p.is_file() and p.suffix in ['.json','.jsonl','.xml','.log']:
                    z.write(p,'reports/'+folder+'/'+p.name)
        for width in [1440,1920,390]:
            for page in ['overview','observatory','galaxies','planets','lab','crawler','pipeline','methods']:
                p=REPORTS/'screenshots'/f'{page}-{width}.png'
                if p.exists():z.write(p,'reports/screenshots/'+p.name)
        for view in ['bands', 'outlines', 'fingerprint']:
            image = REPORTS / 'screenshots' / f'v14-{view}.png'
            if image.is_file():
                z.write(image, 'reports/screenshots/' + image.name)
        z.write(ROOT/'使用说明.md','使用说明.md')
        z.writestr('OFFLINE_README.txt','See 使用说明.md for installation and the three observation views. Install requirements.lock.txt on a prepared machine; run python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000. Raw source catalogs and dependencies are not bundled.')
    return {'archive':str(out),'bytes':out.stat().st_size,'release_id':rid}
