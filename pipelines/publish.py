import hashlib
import json
from pathlib import Path

import duckdb

from pipelines.common import DATA, REPORTS, ROOT, digest, job, now, read_json, write_json


def validate():
    state = read_json(DATA / 'staging.json')
    if not state.get('gold') or not state.get('overview'):
        raise ValueError('Run aggregate before validate')
    checks = []
    with job('pipeline', 'validating') as j, duckdb.connect() as c:
        for dataset, item in state['datasets'].items():
            files = [str(p) for p in (DATA / item['silver_path']).rglob('*.parquet')]
            key = 'object_id' if dataset == 'galaxies' else 'planet_id'
            c.read_parquet(files, hive_partitioning=False).create_view('records', replace=True)
            n, unique = c.execute(f'SELECT count(*),count(DISTINCT {key}) FROM records').fetchone()
            q = next(x for x in state['quality']['datasets'] if x['dataset'] == dataset)
            if not q['row_conservation_passed'] or q['key_conflicts_quarantined'] or n != unique or n != q['silver_rows']:
                raise ValueError(f'{dataset}: conservation / uniqueness failed')
            if digest(DATA / item['manifest']['path']) != item['manifest']['full_sha256']:
                raise ValueError('Raw identity changed')
            checks.append({'dataset': dataset, 'rows': n, 'unique_keys': unique})
            if dataset == 'galaxies':
                eligible = c.execute("SELECT count(*) FROM records WHERE object_type='G' AND sky_eligible").fetchone()[0]
                for level in ['L0', 'L1', 'L2']:
                    count = c.read_parquet(str(DATA / state['gold']['sky_' + level] / '*.parquet')).aggregate('sum(count)').fetchone()[0] or 0
                    if count != eligible:
                        raise ValueError('Gold sky count mismatch')
            j.update(release_id=state['release_id'])
    # Publish only the exact validated artifact set. Hashes prevent changes after validation.
    files = {}
    for folder in [x['silver_path'] for x in state['datasets'].values()] + list(state['gold'].values()):
        for p in (DATA / folder).rglob('*.parquet'):
            files[p.relative_to(DATA).as_posix()] = digest(p)
    state['artifacts_sha256'] = files
    state['validated_at'] = now()
    state['validation_checks'] = checks
    write_json(DATA / 'staging.json', state)
    return {'release_id': state['release_id'], 'checks': checks, 'artifact_count': len(files)}


def publish():
    state = read_json(DATA / 'staging.json')
    if not state.get('validated_at') or not state.get('artifacts_sha256'):
        raise ValueError('Validate before publish')
    with job('pipeline', 'publishing') as j:
        for relative, expected in state['artifacts_sha256'].items():
            if digest(DATA / relative) != expected:
                raise ValueError('Validated artifact changed; publish rejected')
        if hashlib.sha256((ROOT / 'configs/project.yaml').read_bytes()).hexdigest() != state['config_sha256']:
            raise ValueError('Configuration changed after transform')
        state['published_at'] = now()
        state['code_sha256'] = hashlib.sha256(b''.join(p.read_bytes() for p in sorted((ROOT / 'pipelines').glob('*.py')))).hexdigest()
        path = DATA / 'manifests' / (state['release_id'] + '.json')
        if path.exists():
            # Idempotent pointer publication, immutable manifest.
            state = read_json(path)
        else:
            write_json(path, state)
        write_json(DATA / 'active_release.json', {'release_id': state['release_id']})
        j.update(release_id=state['release_id'])
    return {'release_id': state['release_id'], 'published_at': state['published_at']}
