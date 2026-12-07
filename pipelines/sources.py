"""Official sources only; one request at a time per collector."""
from __future__ import annotations

import csv
import io
import re
import time
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from pipelines.common import DATA, REPORTS, config, digest, job, now, read_json, write_json, single_source

NED = 'https://ned.ipac.caltech.edu/NED::LVS/fits/Current/'
TAP = 'https://exoplanetarchive.ipac.caltech.edu/TAP/sync'


def client():
    return httpx.Client(timeout=httpx.Timeout(120, connect=20), follow_redirects=False,
                        headers={'User-Agent': 'COSMOS-ATLAS-Course-Collector/1.0', 'Accept-Encoding': 'identity'})


def get(c, url, **kwargs):
    for attempt in range(6):
        try:
            r = c.get(url, **kwargs)
            time.sleep(1.1)
            if r.status_code == 429 or r.status_code >= 500:
                delay = float(r.headers.get('retry-after', 2 ** (attempt + 1)))
                if attempt < 5:
                    time.sleep(min(delay, 60))
                    continue
            r.raise_for_status()
            return r
        except httpx.TransportError:
            if attempt == 5:
                raise
            time.sleep(2 ** (attempt + 1))


def tap(c, query):
    r = get(c, TAP, params={'query': query, 'format': 'csv'})
    if r.text.lstrip().startswith('<'):
        raise ValueError('TAP returned XML/error instead of CSV: ' + r.text[:300])
    return r, list(csv.DictReader(io.StringIO(r.text)))


def discover(c):
    url = config()['sources']['ned_lvs']['metadata_url']
    try:
        r = get(c, url)
        p = DATA / 'sources/ned_page.html'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(r.text, encoding='utf-8')
        for a in BeautifulSoup(r.text, 'html.parser').select('a[href]'):
            link = urljoin(url, a['href'])
            if urlparse(link).scheme == 'https' and urlparse(link).hostname in config()['sources']['ned_lvs']['allowed_hosts'] and ('/fits/Current' in link or link.endswith('.fits')):
                return link, 'html_link'
    except (httpx.HTTPError, ValueError, AttributeError):
        pass
    return NED, 'configured_official_fallback'


@single_source('ned_lvs')
def verify_sources():
    from astropy.io import fits
    import hashlib
    with job('pipeline', 'validating'), client() as c:
        url, method = discover(c)
        r = get(c, url, headers={'Range': 'bytes=0-65535'})
        if r.status_code != 206 or not r.content.startswith(b'SIMPLE'):
            raise ValueError('Official prefix must be a bounded FITS range')
        p = REPORTS / 'sources/ned_prefix.bin'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(r.content)
        with fits.open(io.BytesIO(r.content), ignore_missing_end=True) as hdus:
            h = hdus[1].header
            columns = [{'name': x.name, 'unit': x.unit, 'format': x.format} for x in hdus[1].columns]
            evidence = dict(verified_at=now(), source_url=url, discovery_method=method,
                            headers=dict(r.headers), prefix_bytes=len(r.content),
                            prefix_sha256_not_full_file_hash=hashlib.sha256(r.content).hexdigest(),
                            source_version=hdus[0].header.get('VERSION'), source_rows=h['NAXIS2'], columns=columns)
        write_json(REPORTS / 'sources/ned_verification.json', evidence)
        _, schema = tap(c, "SELECT column_name, datatype, unit FROM TAP_SCHEMA.columns WHERE table_name='pscomppars'")
        _, count = tap(c, 'SELECT COUNT(*) AS n FROM pscomppars')
        _, sample = tap(c, 'SELECT TOP 5 pl_name,hostname,pl_orbper,pl_rade,pl_rade_reflink FROM pscomppars ORDER BY pl_name')
        write_json(REPORTS / 'sources/tap_verification.json', dict(verified_at=now(), source_url=TAP, schema=schema, count=count, sample=sample))
        return {'ned': evidence['source_rows'], 'tap': count, 'schema_columns': len(schema)}


def validate_fits(path):
    from astropy.io import fits
    with fits.open(path, memmap=True, checksum=True) as hdus:
        hdus.verify('exception')
        table = hdus[1]
        required = {'objname', 'objtype', 'ra', 'dec', 'z', 'z_qual', 'DistMpc', 'DistMpc_method', 'Mstar', 'SFR_hybrid'}
        if not required.issubset(table.columns.names):
            raise ValueError('FITS missing mandatory columns')
        end = table.fileinfo()['datLoc'] + table.fileinfo()['datSpan']
        if path.stat().st_size < end:
            raise ValueError('Truncated FITS file')
        for hdu in hdus:
            if 'CHECKSUM' in hdu.header and hdu.verify_checksum() != 1:
                raise ValueError('FITS CHECKSUM mismatch')
            if 'DATASUM' in hdu.header and hdu.verify_datasum() != 1:
                raise ValueError('FITS DATASUM mismatch')
        return dict(source_version=hdus[0].header.get('VERSION'), source_row_count=table.header['NAXIS2'],
                    fields=[dict(name=x.name, unit=x.unit, available=True) for x in table.columns])


@single_source('ned_lvs')
def fetch_ned(refresh=False):
    root = DATA / 'raw/ned_lvs'
    root.mkdir(parents=True, exist_ok=True)
    with job('ned_lvs', 'discovering') as j, client() as c:
        if (root / 'latest.json').exists() and not refresh:
            existing = read_json(root / 'latest.json')
            if digest(DATA / existing['path']) == existing['full_sha256']:
                return existing
        url, method = discover(c)
        part = root / 'catalog.fits.part'
        state_path = root / 'download.json'
        start = now()
        for attempt in range(6):
            old = read_json(state_path) if state_path.exists() else {}
            offset = part.stat().st_size if part.exists() else 0
            etag = old.get('etag')
            validator = (etag if etag and not etag.startswith('W/') else None) or old.get('last-modified')
            headers = {'Range': f'bytes={offset}-', 'If-Range': validator} if offset and validator and old.get('url') == url else {}
            try:
                with c.stream('GET', url, headers=headers) as r:
                    r.raise_for_status()
                    same = validator and validator == (r.headers.get('etag') or r.headers.get('last-modified'))
                    append = bool(headers and r.status_code == 206 and same and re.match(rf'bytes {offset}-\d+/\d+', r.headers.get('content-range', '')))
                    if r.status_code == 206 and not append:
                        part.write_bytes(b'')
                        write_json(state_path, {})
                        continue
                    expected = int(r.headers['content-range'].split('/')[-1]) if append else int(r.headers['content-length'])
                    write_json(state_path, {'url': url, **dict(r.headers)})
                    size = offset if append else 0
                    j.update(stage='downloading', expected_bytes=expected, downloaded_bytes=size, attempt_count=attempt + 1)
                    last_update = time.monotonic()
                    with part.open('ab' if append else 'wb') as f:
                        for chunk in r.iter_bytes(1024 * 1024):
                            f.write(chunk)
                            size += len(chunk)
                            if time.monotonic() - last_update > 2:
                                j.update(downloaded_bytes=size)
                                print(f'NED {size:,} / {expected:,} bytes', flush=True)
                                last_update = time.monotonic()
                    if size != expected:
                        raise ValueError(f'Download length mismatch: {size} != {expected}')
                    response_headers = dict(r.headers)
                time.sleep(1.1)
                break
            except (httpx.TransportError, httpx.HTTPStatusError) as e:
                time.sleep(1.1)
                if isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500 and e.response.status_code != 429:
                    raise
                if attempt == 5:
                    raise
                time.sleep(2 ** (attempt + 1))
        else:
            raise RuntimeError('Resume validation repeatedly failed')
        j.update(stage='validating', downloaded_bytes=size)
        info = validate_fits(part)
        sha = digest(part)
        snapshot = sha[:20]
        dest = root / snapshot / 'catalog.fits'
        dest.parent.mkdir(exist_ok=True)
        if dest.exists():
            part.unlink()
        else:
            part.rename(dest)
        result = dict(dataset='ned_lvs', snapshot_id=snapshot, path=dest.relative_to(DATA).as_posix(), full_sha256=sha,
                      acquired_start_utc=start, acquired_end_utc=now(), source_size_bytes=size, source_url=url,
                      discovery_method=method, http_headers=response_headers, **info,
                      coverage_notes=['Catalog sample, not a complete census of the universe.'])
        write_json(dest.parent / 'manifest.json', result)
        write_json(root / 'latest.json', result)
        return result


PARAMETERS = {'pl_rade': 'earth_radius', 'pl_bmasse': 'earth_mass', 'pl_orbper': 'day', 'pl_orbsmax': 'AU',
              'pl_orbeccen': 'dimensionless', 'pl_eqt': 'K', 'sy_dist': 'pc',
              'st_teff': 'K', 'st_rad': 'solar_radius', 'st_mass': 'solar_mass'}


def fetch_planets(refresh=False):
    root = DATA / 'raw/exoplanets'
    root.mkdir(parents=True, exist_ok=True)
    with job('exoplanets', 'downloading') as j, client() as c:
        if (root / 'latest.json').exists() and not refresh:
            m = read_json(root / 'latest.json')
            if digest(DATA / m['path']) == m['full_sha256']:
                return m
        start = now()
        _, schema = tap(c, "SELECT column_name, datatype, unit FROM TAP_SCHEMA.columns WHERE table_name='pscomppars'")
        available = {s['column_name'] for s in schema}
        mandatory = ['pl_name', 'hostname', 'discoverymethod', 'disc_year', 'pl_bmassprov', 'sy_pnum', 'sy_snum', 'cb_flag', 'pl_controv_flag', 'ra', 'dec']
        desired = mandatory + [p + suffix for p in PARAMETERS for suffix in ['', 'err1', 'err2', 'lim', '_reflink']]
        if not set(mandatory + list(PARAMETERS)).issubset(available):
            raise ValueError('TAP schema lacks required fields')
        columns = [x for x in desired if x in available]
        query = 'SELECT ' + ','.join(columns) + ' FROM pscomppars ORDER BY pl_name'
        for attempt in range(3):
            _, before = tap(c, 'SELECT COUNT(*) AS n FROM pscomppars')
            r, rows = tap(c, query)
            _, after = tap(c, 'SELECT COUNT(*) AS n FROM pscomppars')
            names = [row.get('pl_name') for row in rows]
            if int(before[0]['n']) == len(rows) == int(after[0]['n']) and len(set(names)) == len(names) and all(names) and list(rows[0]) == columns:
                break
        else:
            raise ValueError('TAP count / uniqueness / column validation failed')
        import hashlib
        sha = hashlib.sha256(r.content).hexdigest()
        snapshot = sha[:20]
        dest = root / snapshot / 'pscomppars.csv'
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(r.content)
        result = dict(dataset='exoplanets', snapshot_id=snapshot, path=dest.relative_to(DATA).as_posix(), full_sha256=sha,
                      acquired_start_utc=start, acquired_end_utc=now(), source_size_bytes=len(r.content), source_url=TAP,
                      source_version=None, source_row_count=len(rows), query=query, http_headers=dict(r.headers),
                      count_before=int(before[0]['n']), count_after=int(after[0]['n']), schema=schema,
                      fields=[dict(name=x, unit=next((s['unit'] or None for s in schema if s['column_name'] == x), None), available=x in available) for x in desired],
                      coverage_notes=['CSV verified by exact columns, unique keys, COUNT before/after; not a transactional database snapshot.'])
        write_json(dest.parent / 'manifest.json', result)
        write_json(root / 'latest.json', result)
        j.update(downloaded_bytes=len(r.content), expected_bytes=len(r.content), processed_rows=len(rows), expected_rows=len(rows))
        return result
