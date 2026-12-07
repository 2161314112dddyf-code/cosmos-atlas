"""One local continuation job, not a scheduler. Wait for the current download,
then run the verified full pipeline once, stopping on any failure.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from pipelines.common import write_json,read_json,now,single_source


def collector_running():
    marker=ROOT/'.runtime/ned_lvs-running.json'
    if not marker.exists():return False
    info=read_json(marker)
    try:return psutil.Process(info['pid']).create_time()==info['created']
    except psutil.NoSuchProcess:return False


def progress(stage,**extra):
    part=ROOT/'data/raw/ned_lvs/catalog.fits.part'
    obj=dict(stage=stage,updated_at=now(),pid=os.getpid(),downloaded_bytes=part.stat().st_size if part.exists() else None,**extra)
    write_json(ROOT/'reports/full-run-status.json',obj)
    print(json.dumps(obj),flush=True)


@single_source('full_pipeline_worker')
def run():
    env=os.environ.copy()
    env.pop('COSMOS_DATA_ROOT',None)
    env.pop('COSMOS_REPORTS_ROOT',None)
    deadline=time.monotonic()+6*3600
    while collector_running():
        progress('waiting_for_existing_download')
        if time.monotonic()>deadline:
            raise RuntimeError('Download still running after six hours; continuation stopped, resume manually after it completes')
        time.sleep(30)
    commands=[['fetch','--source','all'],['parse','--source','all'],['transform'],['aggregate'],['validate'],['publish'],['benchmark'],['package-demo']]
    for command in commands:
        progress(command[0])
        subprocess.run([sys.executable,'-m','pipelines.cli',*command],cwd=ROOT,env=env,check=True)
    progress('succeeded',release=read_json(ROOT/'data/active_release.json')['release_id'])


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--check',action='store_true');args=p.parse_args()
    if args.check:
        print(json.dumps({'collector_running':collector_running(),'production_release_exists':(ROOT/'data/active_release.json').exists()}))
    else:
        try:run()
        except Exception as e:
            progress('failed',error=str(e));raise
