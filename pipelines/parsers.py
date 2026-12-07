from __future__ import annotations

import csv
import math
import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.io import fits

from pipelines.common import DATA, config, digest, job, latest, write_json


def fits_batches(path: Path, batch_rows=50000):
    """Slice the FITS record array BEFORE field conversion, including logical bytes."""
    with fits.open(path, memmap=True, character_as_bytes=True) as hdus:
        hdu = hdus[1]
        for start in range(0, hdu.header['NAXIS2'], batch_rows):
            chunk = hdu.data[start:start + batch_rows]
            arrays = {}
            nul_counts = np.zeros(len(chunk), dtype=np.int32)
            for col in hdu.columns:
                values = chunk[col.name]
                if col.format == 'L':
                    # Astropy maps undefined FITS logical bytes to False: inspect raw bytes instead.
                    raw = np.recarray.field(chunk.view(np.recarray), col.name)
                    arrays[col.name] = pa.array([True if int(x) == 84 else False if int(x) == 70 else None for x in raw], type=pa.bool_())
                elif values.dtype.kind in 'SU':
                    raw = np.recarray.field(chunk.view(np.recarray), col.name)
                    # numpy.bytes_ scalar conversion drops terminal NULs. Inspect
                    # fixed-width storage to audit the padding actually removed.
                    packed = raw.tobytes()
                    width = raw.dtype.itemsize
                    raw_strings = [packed[i * width:(i + 1) * width] for i in range(len(raw))]
                    nul_counts += np.array([x[len(x.rstrip(b' \x00')):].count(b'\x00') for x in raw_strings], dtype=np.int32)
                    arrays[col.name] = pa.array([bytes(x).decode('ascii').rstrip(' \x00') or None if isinstance(x, bytes) else str(x).rstrip(' \x00') or None for x in values], type=pa.string())
                else:
                    native = np.asarray(values, dtype=values.dtype.newbyteorder('='))
                    mask = ~np.isfinite(native) if native.dtype.kind in 'fc' else np.zeros(len(native), dtype=bool)
                    if col.null is not None:
                        mask |= native == col.null
                    arrays[col.name] = pa.array(native, mask=mask)
            arrays['source_row_index'] = pa.array(np.arange(start, start + len(chunk), dtype=np.int64))
            arrays['nul_padding_removed'] = pa.array(nul_counts)
            yield pa.table(arrays)


def parse_source(source):
    m = latest(source)
    raw = DATA / m['path']
    if digest(raw) != m['full_sha256']:
        raise ValueError('Raw input SHA256 changed')
    output = DATA / 'bronze' / source / m['snapshot_id']
    marker = output / '_manifest.json'
    signature = hashlib.sha256(Path(__file__).read_bytes() + json.dumps(config()['parser'], sort_keys=True).encode()).hexdigest()
    if marker.exists():
        from pipelines.common import read_json
        if read_json(marker).get('parser_signature') == signature:
            return str(marker)
        raise RuntimeError('Parser or configuration changed. Preserve the old Bronze directory, then rebuild it before transforming a new release.')
    output.mkdir(parents=True, exist_ok=True)
    with job(source, 'parsing') as j:
        j.update(expected_rows=m['source_row_count'])
        count = 0
        if source == 'ned_lvs':
            batches = fits_batches(raw, config()['parser']['fits_batch_rows'])
        else:
            types = {s['column_name']: s['datatype'] for s in m['schema']}
            rows = list(csv.DictReader(raw.open(encoding='utf-8', newline='')))
            arrays = {}
            for key in rows[0]:
                kind = types[key].lower()
                string = 'char' in kind
                integer = kind in ['int', 'integer', 'long', 'short']
                typ = pa.string() if string else pa.int64() if integer else pa.float64()
                def decode(v):
                    if not v:
                        return None
                    if string:
                        return v.rstrip(' \x00') or None
                    x = float(v)
                    return (int(x) if integer else x) if math.isfinite(x) else None
                arrays[key] = pa.array([decode(r[key]) for r in rows], type=typ)
            arrays['source_row_index'] = pa.array(range(len(rows)), type=pa.int64())
            batches = [pa.table(arrays)]
        for index, table in enumerate(batches):
            for name, value in [('source_file_sha256', m['full_sha256']), ('source_snapshot_id', m['snapshot_id']), ('ingested_at', m['acquired_end_utc'])]:
                table = table.append_column(name, pa.array([value] * len(table)))
            pq.write_table(table, output / f'part-{index:05}.parquet', compression='snappy')
            count += len(table)
            j.update(processed_rows=count)
            print(f'{source}: parsed {count:,}', flush=True)
        if count != m['source_row_count']:
            raise ValueError('Bronze count mismatch')
        write_json(marker, {'rows': count, 'raw': m, 'parser_signature': signature, 'columns': table.schema.names, 'schema': str(table.schema)})
        return str(marker)
