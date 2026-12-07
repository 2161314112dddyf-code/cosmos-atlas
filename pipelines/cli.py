from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys

from pipelines.common import DATA, REPORTS, ROOT, write_json


def setup_java():
    # Project-local selection overrides a stale system JAVA_HOME; no global mutation.
    local = ROOT / '.runtime/java_home.txt'
    if local.exists():
        os.environ['JAVA_HOME'] = local.read_text(encoding='utf-8-sig').strip()
    os.environ.setdefault('SPARK_LOCAL_IP', '127.0.0.1')
    os.environ.setdefault('PYSPARK_PYTHON', sys.executable)


def doctor():
    import psutil
    setup_java()
    java = str(__import__('pathlib').Path(os.environ['JAVA_HOME']) / 'bin/java.exe') if os.environ.get('JAVA_HOME') and os.name == 'nt' else shutil.which('java')
    result = dict(python=sys.version, platform=platform.platform(), cpu_count=os.cpu_count(),
                  memory_bytes=psutil.virtual_memory().total, free_disk_bytes=shutil.disk_usage(ROOT).free,
                  java=subprocess.run([java, '-version'], capture_output=True, text=True).stderr if java else None,
                  versions={})
    for line in (ROOT / 'requirements.txt').read_text().splitlines():
        name = line.split('==')[0]
        try:
            result['versions'][name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            result['versions'][name] = 'MISSING'
    write_json(REPORTS / 'environment.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description='COSMOS ATLAS real-data pipeline')
    parser.add_argument('command', choices=['doctor', 'crawl', 'verify-sources', 'fetch', 'parse', 'transform', 'aggregate', 'validate', 'publish', 'benchmark', 'package-demo', 'spark-smoke'])
    parser.add_argument('--source', choices=['ned_lvs', 'exoplanets', 'all'], default='all')
    parser.add_argument('--profile', choices=['course'], default='course')
    parser.add_argument('--suite', choices=['course'], default='course')
    parser.add_argument('--refresh', action='store_true')
    args = parser.parse_args()
    setup_java()
    if args.command == 'doctor':
        result = doctor()
    elif args.command == 'crawl':
        from pipelines.crawler import crawl
        report = crawl()
        result = {k:report[k] for k in ['run_id','state','started_at','finished_at','errors']}
        result.update(pages=len(report['pages']),fields=len(report['fields']),requests=len(report['requests']))
    elif args.command == 'verify-sources':
        from pipelines.sources import verify_sources
        result = verify_sources()
    elif args.command == 'fetch':
        from pipelines.sources import fetch_ned, fetch_planets
        result = []
        for source in ['ned_lvs', 'exoplanets'] if args.source == 'all' else [args.source]:
            result.append((fetch_ned if source == 'ned_lvs' else fetch_planets)(args.refresh))
    elif args.command == 'parse':
        from pipelines.parsers import parse_source
        result = [parse_source(s) for s in (['ned_lvs', 'exoplanets'] if args.source == 'all' else [args.source])]
    elif args.command in ['spark-smoke', 'transform', 'aggregate']:
        from pipelines.processing import execute
        result = execute(args.command)
    elif args.command in ['validate', 'publish']:
        from pipelines.publish import validate, publish
        result = (validate if args.command == 'validate' else publish)()
    else:
        from pipelines.delivery import benchmark, package_demo
        result = (benchmark if args.command == 'benchmark' else package_demo)()
    if args.command in ['transform', 'aggregate']:
        result = {k: result[k] for k in ['release_id', 'elapsed_seconds'] if k in result} | {'data_root': str(DATA)}
    elif args.command == 'fetch':
        result = [{k: m[k] for k in ['dataset', 'snapshot_id', 'source_row_count', 'source_size_bytes', 'full_sha256', 'path']} for m in result]
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
