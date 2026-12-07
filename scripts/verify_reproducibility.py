"""Repeat full Spark transform/aggregate and compare immutable outputs exactly.

The currently published release stays active throughout this acceptance run.
"""
import json,os,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import duckdb,psutil
from pipelines.common import ROOT,DATA,now,read_json,write_json

def main():
    reference=read_json(DATA/'active_release.json')['release_id']
    before=read_json(DATA/'manifests'/(reference+'.json'))
    report={'started_at':now(),'reference_release':reference,'state':'running','phases':[],
            'memory_scope':'Peak sum of process-tree RSS sampled every 250 ms from launch; shared pages may be double-counted',
            'checks':[]}
    output=ROOT/'reports/acceptance/reproducibility.json'
    write_json(output,report)
    try:
        for stage in ['transform','aggregate','validate']:
            start=time.perf_counter();peak=0
            with open(ROOT/f'reports/acceptance/repeat-{stage}.log','w',encoding='utf-8') as log:
                p=subprocess.Popen([sys.executable,'-m','pipelines.cli',stage],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
                process=psutil.Process(p.pid)
                while p.poll() is None:
                    try:family=[process,*process.children(recursive=True)]
                    except psutil.NoSuchProcess:family=[]
                    rss=0
                    for member in family:
                        try:rss+=member.memory_info().rss
                        except (psutil.NoSuchProcess,psutil.AccessDenied):pass
                    peak=max(peak,rss);time.sleep(.25)
                if p.returncode:raise RuntimeError(f'{stage} failed: see repeat-{stage}.log')
            report['phases'].append({'stage':stage,'elapsed_seconds':round(time.perf_counter()-start,2),'peak_process_tree_rss_bytes':peak})
            write_json(output,report);print(report['phases'][-1],flush=True)
        after=read_json(DATA/'staging.json');report['candidate_release']=after['release_id']
        assert after['release_id']!=reference
        with duckdb.connect(config={'threads':2,'memory_limit':'2GB'}) as c:
            def equal(left,right,label):
                c.read_parquet([str(p) for p in left],hive_partitioning=False).create_view('a',replace=True)
                c.read_parquet([str(p) for p in right],hive_partitioning=False).create_view('b',replace=True)
                n=c.execute('SELECT count(*) FROM ((SELECT * FROM a EXCEPT ALL SELECT * FROM b) UNION ALL (SELECT * FROM b EXCEPT ALL SELECT * FROM a))').fetchone()[0]
                if n:raise ValueError(f'{label}: {n} differing rows')
                report['checks'].append({'artifact':label,'different_rows':n})
            for dataset in ['galaxies','planets']:
                a=DATA/before['datasets'][dataset]['silver_path'];b=DATA/after['datasets'][dataset]['silver_path']
                partitions=sorted(p.name for p in a.iterdir() if p.is_dir())
                if partitions:
                    assert partitions==sorted(p.name for p in b.iterdir() if p.is_dir())
                    for part in partitions:equal((a/part).glob('*.parquet'),(b/part).glob('*.parquet'),dataset+'/'+part)
                else:equal(a.glob('*.parquet'),b.glob('*.parquet'),dataset)
            assert set(before['gold'])==set(after['gold'])
            for key in before['gold']:
                equal((DATA/before['gold'][key]).glob('*.parquet'),(DATA/after['gold'][key]).glob('*.parquet'),'gold/'+key)
        assert before['quality']==after['quality']
        assert read_json(DATA/'active_release.json')['release_id']==reference
        report.update(state='passed',finished_at=now(),published_release_unchanged=True)
    except Exception as e:
        report.update(state='failed',error=str(e),finished_at=now());raise
    finally:write_json(output,report)
    print(json.dumps(report,indent=2),flush=True)

if __name__=='__main__':main()
