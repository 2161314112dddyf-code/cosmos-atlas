"""Observe the existing pipeline process tree without restarting its work."""
import sys,time,psutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pipelines.common import ROOT,now,read_json,write_json

state=read_json(ROOT/'reports/full-run-status.json')
owner=psutil.Process(state['pid']);created=owner.create_time()
report={'started_at':now(),'worker_pid':owner.pid,'sample_interval_seconds':.25,
        'scope':'Sum of RSS over worker and descendants; shared pages can be double-counted. Initial phase observation starts mid-phase.',
        'phases':{},'finished_at':None}
last_stage=None;last_save=0
while owner.is_running() and owner.create_time()==created:
    state=read_json(ROOT/'reports/full-run-status.json');stage=state['stage']
    if stage in ['succeeded','failed']:break
    if stage!=last_stage:
        if last_stage:report['phases'][last_stage]['observed_end_at']=now()
        report['phases'].setdefault(stage,{'observed_start_at':now(),'observed_from_phase_start':last_stage is not None,'observed_end_at':None,'peak_rss_bytes':0,'peak_process_count':0})
        last_stage=stage
    processes=[owner,*owner.children(recursive=True)];rss=0;count=0
    for p in processes:
        try:rss+=p.memory_info().rss;count+=1
        except (psutil.NoSuchProcess,psutil.AccessDenied):pass
    record=report['phases'][stage]
    if rss>record['peak_rss_bytes']:record.update(peak_rss_bytes=rss,peak_at=now(),peak_process_count=count)
    if time.monotonic()-last_save>3:
        write_json(ROOT/'reports/full-pipeline-resources.json',report);last_save=time.monotonic()
    time.sleep(.25)
if last_stage:report['phases'][last_stage]['observed_end_at']=now()
report['finished_at']=now();write_json(ROOT/'reports/full-pipeline-resources.json',report)
