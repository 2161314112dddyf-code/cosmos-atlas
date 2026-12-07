"""Measure actual file growth; never estimate speed from percent animations."""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from pipelines.common import write_json,read_json


def downloaded():
    folder=ROOT/'data/raw/ned_lvs'
    part=folder/'catalog.fits.part'
    try:
        # A newly opened handle sees the current EOF on Windows while the writer
        # is still open; directory metadata can lag behind an active stream.
        with part.open('rb') as f:
            return f.seek(0,os.SEEK_END)
    except FileNotFoundError:
        latest=folder/'latest.json'
        if latest.exists():return read_json(latest)['source_size_bytes']
        files=list(folder.glob('*/catalog.fits'))
        return max((f.stat().st_size for f in files),default=0)


def main():
    p=argparse.ArgumentParser();p.add_argument('--interval',type=int,default=15);p.add_argument('--duration',type=int,default=90);args=p.parse_args()
    if not 1<=args.interval<=60 or args.duration<args.interval:raise ValueError('Invalid measurement window')
    metadata=read_json(ROOT/'data/raw/ned_lvs/download.json')
    total=int(metadata['content-range'].split('/')[-1]) if metadata.get('content-range') else int(metadata['content-length'])
    start=last=time.monotonic();initial=previous=downloaded()
    report=dict(started_at=datetime.now(timezone.utc).isoformat(),total_bytes=total,initial_bytes=initial,interval_seconds=args.interval,samples=[])
    print(json.dumps({'event':'measurement_started','downloaded_bytes':initial,'total_bytes':total}),flush=True)
    while time.monotonic()-start<args.duration:
        time.sleep(min(args.interval,max(0,args.duration-(time.monotonic()-start))))
        clock=time.monotonic();size=downloaded();delta=size-previous;seconds=clock-last
        speed=max(0,delta)/seconds;average=max(0,size-initial)/(clock-start)
        sample=dict(time=datetime.now().astimezone().isoformat(timespec='seconds'),elapsed_seconds=round(clock-start,1),
                    downloaded_bytes=size,progress_percent=round(size/total*100,2),
                    interval_kib_per_second=round(speed/1024,2),average_kib_per_second=round(average/1024,2),
                    eta_seconds=round((total-size)/average) if average>0 and size<total else None,
                    restarted_from_smaller_offset=delta<0)
        report['samples'].append(sample);write_json(ROOT/'reports/download-speed.json',report)
        print(json.dumps(sample),flush=True)
        previous,last=size,clock
        if size>=total:break


if __name__=='__main__':main()
