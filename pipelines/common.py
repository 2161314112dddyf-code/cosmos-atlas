from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from functools import wraps
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('COSMOS_DATA_ROOT', ROOT / 'data')).resolve()
REPORTS = Path(os.environ.get('COSMOS_REPORTS_ROOT', ROOT / 'reports')).resolve()


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    os.replace(tmp, path)


def digest(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def config():
    import yaml
    return yaml.safe_load((ROOT / 'configs/project.yaml').read_text(encoding='utf-8'))


def jobs_db():
    DATA.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DATA / 'jobs.sqlite', timeout=30)
    c.execute('CREATE TABLE IF NOT EXISTS jobs (job_id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
    return c


class Job:
    def __init__(self, source, stage):
        self.value = dict(job_id=uuid.uuid4().hex, source=source, stage=stage,
                          started_at=now(), finished_at=None, downloaded_bytes=0,
                          expected_bytes=None, processed_rows=0, expected_rows=None,
                          attempt_count=0, error_summary=None, release_id=None)
        self.update()

    def update(self, **kwargs):
        self.value.update(kwargs)
        with jobs_db() as c:
            c.execute('INSERT OR REPLACE INTO jobs VALUES (?,?)',
                      (self.value['job_id'], json.dumps(self.value)))


@contextmanager
def job(source, stage):
    j = Job(source, stage)
    try:
        yield j
    except BaseException as e:
        j.update(stage='cancelled' if isinstance(e, KeyboardInterrupt) else 'failed',
                 error_summary=str(e)[:500], finished_at=now())
        raise
    else:
        j.update(stage='succeeded', finished_at=now())


def latest(source):
    p = DATA / 'raw' / source / 'latest.json'
    if not p.exists():
        raise RuntimeError(f'Fetch {source} first')
    return read_json(p)


def single_source(name):
    """OS advisory lock, released on process exit; prevents concurrent NED requests."""
    def decorate(fn):
        @wraps(fn)
        def locked(*args, **kwargs):
            # Also recognize a collector launched before this process's lock was
            # established (the initial bootstrap download), without sending signals.
            import psutil
            marker = ROOT / '.runtime' / (name + '-running.json')
            if marker.exists():
                owner = read_json(marker)
                try:
                    process = psutil.Process(owner['pid'])
                    if process.pid != os.getpid() and process.create_time() == owner['created']:
                        raise RuntimeError(f'{name} collector is already running (PID {process.pid})')
                except psutil.NoSuchProcess:
                    pass
            path = ROOT / '.runtime/locks' / (name + '.lock')
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a+b') as f:
                if f.tell() == 0:
                    f.write(b'0'); f.flush()
                f.seek(0)
                try:
                    if os.name == 'nt':
                        import msvcrt
                        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    raise RuntimeError(f'{name} collector is already running; wait for it to finish')
                try:
                    return fn(*args, **kwargs)
                finally:
                    f.seek(0)
                    if os.name == 'nt':
                        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        return locked
    return decorate
