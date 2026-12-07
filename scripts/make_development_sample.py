"""Build an explicitly labelled prefix fixture from bytes already downloaded.

Never overwrites production data. This is not a representative statistical sample.
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astropy.io import fits
from pipelines.common import DATA, ROOT, digest, now, read_json, write_json
from pipelines.sources import validate_fits


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--rows', type=int, default=20000)
    args = parser.parse_args()
    if not 1 <= args.rows <= 50000:
        raise ValueError('Development prefix sample limited to 50,000 rows')
    source = DATA / 'raw/ned_lvs/catalog.fits.part'
    if not source.exists():
        source = DATA / read_json(DATA / 'raw/ned_lvs/latest.json')['path']
    dest_root = ROOT / '.runtime/sample-data'
    target = dest_root / 'sample.fits'
    dest_root.mkdir(parents=True, exist_ok=True)
    with source.open('rb') as src:
        primary = fits.Header.fromfile(src)
        table = fits.Header.fromfile(src)
        declared = table['NAXIS2']
        nbytes = args.rows * table['NAXIS1']
        data = src.read(nbytes)
        if len(data) != nbytes:
            raise ValueError('Downloaded prefix does not contain requested rows yet')
    table['NAXIS2'] = args.rows
    primary['ORIGROWS'] = declared
    primary['DEVSMPL'] = True
    for header in [primary, table]:
        for key in ['CHECKSUM', 'DATASUM']:
            if key in header:
                del header[key]
    with target.open('wb') as dst:
        dst.write(primary.tostring().encode('ascii'))
        dst.write(table.tostring().encode('ascii'))
        dst.write(data)
        dst.write(b'\0' * ((-len(data)) % 2880))
    info = validate_fits(target)
    sha = digest(target)
    path = dest_root / 'raw/ned_lvs' / sha[:20] / 'catalog.fits'
    path.parent.mkdir(parents=True, exist_ok=True)
    target.replace(path)
    m = dict(dataset='ned_lvs', snapshot_id=sha[:20], path=path.relative_to(dest_root).as_posix(), full_sha256=sha,
             source_size_bytes=path.stat().st_size, source_url='https://ned.ipac.caltech.edu/NED::LVS/fits/Current/',
             acquired_start_utc=now(), acquired_end_utc=now(), **info,
             source_table_declared_rows=declared, development_sample=True,
             coverage_notes=[f'DEVELOPMENT PREFIX SAMPLE: first {args.rows} rows, not representative; NOT the complete NED-LVS catalog.',
                             'SHA256 identifies locally derived sample FITS, NOT the full official download.'])
    write_json(path.parent / 'manifest.json', m)
    write_json(dest_root / 'raw/ned_lvs/latest.json', m)
    planet = read_json(DATA / 'raw/exoplanets/latest.json')
    dst = dest_root / planet['path']
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(DATA / planet['path'], dst)
    write_json(dst.parent / 'manifest.json', planet)
    write_json(dest_root / 'raw/exoplanets/latest.json', planet)
    print(f'DEVELOPMENT ONLY: {args.rows} prefix galaxies + {planet["source_row_count"]} full planets. {dest_root}')


if __name__ == '__main__':
    main()
