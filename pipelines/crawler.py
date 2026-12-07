"""Bounded, reproducible HTML crawler for official archive documentation.

This is separate from the FITS downloader and TAP collector. It follows discovered
HTML links, parses table rows, saves original responses and logs every request.
"""
from __future__ import annotations

import hashlib
import os
import re
import time
import uuid
from collections import deque
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from pipelines.common import ROOT, now, read_json, write_json

CRAWL_ROOT = ROOT / 'data/crawl'
HOST = 'exoplanetarchive.ipac.caltech.edu'
BASE = 'https://' + HOST
USER_AGENT = 'COSMOS-ATLAS-DocumentationCrawler/1.0'
SEEDS = [BASE + '/docs/pscp_about.html', BASE + '/docs/API_TD_columns.html']
MAX_PAGES = 5
MAX_BYTES = 3 * 1024 * 1024


def canonical(url, base=BASE):
    p = urlsplit(urljoin(base, url))
    if (p.scheme != 'https' or p.netloc != HOST or not p.path.startswith('/docs/')
            or not p.path.lower().endswith(('.html', '.htm')) or p.query):
        return None
    return urlunsplit(('https', HOST, p.path, '', ''))


def parse_html(html, url):
    soup = BeautifulSoup(html, 'html.parser')
    title = soup.title.get_text(' ', strip=True) if soup.title else urlsplit(url).path
    links = sorted({link for a in soup.select('a[href]') if (link := canonical(a['href'], url)) and link != url})
    fields = []
    for table_index, table in enumerate(soup.find_all('table')):
        header = None
        for row_index, tr in enumerate(table.find_all('tr')):
            cells = [' '.join(c.get_text(' ', strip=True).split()) for c in tr.find_all(['td', 'th'], recursive=False)]
            if any('database column name' in c.lower() for c in cells):
                header = [c.lower() for c in cells]
                continue
            if not header or len(cells) < 3:
                continue
            name_index = next(i for i, c in enumerate(header) if 'database column name' in c)
            if name_index >= len(cells):
                continue
            name = re.sub(r'[†‡*]', '', cells[name_index]).strip()
            if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', name):
                continue
            def column(term):
                idx = next((i for i,c in enumerate(header) if term in c), -1)
                return cells[idx] if 0 <= idx < len(cells) else None
            label = column('table label') or name
            unit = column('unit')
            if not unit:
                matches = re.findall(r'\(([^()]+)\)', label)
                unit = matches[-1] if matches else None
            fields.append(dict(name=name, label=label, description=column('description'),
                               unit=unit, unit_basis='HTML units column or label parentheses; not inferred physics',
                               in_pscomppars=column('in pscomppars'), source_url=url,
                               table_index=table_index, row_index=row_index))
    return dict(title=title[:250], links=links, fields=fields,
                heading_count=len(soup.find_all(['h1','h2','h3'])), table_count=len(soup.find_all('table')))


def latest_report():
    pointer = CRAWL_ROOT / 'latest.json'
    if not pointer.exists():
        return dict(state='not_started', pages=[], requests=[], fields=[], edges=[], seeds=SEEDS)
    report = read_json(CRAWL_ROOT / 'runs' / (read_json(pointer)['run_id'] + '.json'))
    if report['state'] == 'running' and report.get('process'):
        import psutil
        try:
            alive = psutil.Process(report['process']['pid']).create_time() == report['process']['created']
        except psutil.NoSuchProcess:
            alive = False
        except psutil.AccessDenied:
            alive = True  # Cannot establish interruption from an access error alone.
        if not alive:
            report['state']='interrupted'
            report['errors'].append('上一次采集进程已退出；保留已有证据，可以重新启动采集。')
    return report


def crawl(client=None, pause=time.sleep):
    # A shared OS file lock covers CLI and web-triggered runs, regardless of sample root.
    from pipelines.common import single_source
    @single_source('documentation_crawler')
    def execute():
        return _crawl(client, pause)
    return execute()


def _crawl(client=None, pause=time.sleep):
    import psutil
    run_id = 'crawl-' + uuid.uuid4().hex[:16]
    raw = CRAWL_ROOT / 'raw' / run_id
    raw.mkdir(parents=True, exist_ok=True)
    report_path = CRAWL_ROOT / 'runs' / (run_id + '.json')
    report = dict(run_id=run_id, state='running', started_at=now(), finished_at=None,
                  process={'pid':os.getpid(),'created':psutil.Process().create_time()},
                  seeds=SEEDS, max_pages=MAX_PAGES, max_depth=1, request_interval_seconds=1.1,
                  user_agent=USER_AGENT, pages=[], requests=[], fields=[], edges=[], errors=[],
                  bytes_received=0, duplicate_links_skipped=0, robots=None)
    def save():
        report['updated_at'] = now()
        write_json(report_path, report)
        write_json(CRAWL_ROOT / 'latest.json', {'run_id':run_id})
    save()
    owned = client is None
    c = client or httpx.Client(timeout=httpx.Timeout(35, connect=15), follow_redirects=False,
                               headers={'User-Agent':USER_AGENT, 'Accept':'text/html,text/plain'})
    interval = 1.1
    def request(url, kind):
        for attempt in range(1, 4):
            start = time.perf_counter()
            event = dict(url=url, kind=kind, attempt=attempt, started_at=now(), status_code=None,
                         elapsed_ms=None, bytes=0, error=None)
            response = None
            try:
                with c.stream('GET', url) as response:
                    event['status_code'] = response.status_code
                    parts = []
                    for chunk in response.iter_bytes():
                        event['bytes'] += len(chunk)
                        if event['bytes'] > MAX_BYTES:
                            raise ValueError('HTML response exceeds 3 MiB budget')
                        parts.append(chunk)
                    body = b''.join(parts)
                    event['sha256'] = hashlib.sha256(body).hexdigest()
                    event['content_type'] = response.headers.get('content-type','')
                    event['artifact'] = f'raw/{run_id}/{len(report["requests"]):03d}.html'
                    (CRAWL_ROOT / event['artifact']).write_bytes(body)
            except (httpx.HTTPError, ValueError) as e:
                event['error'] = str(e)[:300]
            event['elapsed_ms'] = round((time.perf_counter()-start)*1000,2)
            report['requests'].append(event)
            report['bytes_received'] += event['bytes']
            save()
            pause(interval)
            if event['error'] or event['status_code'] == 429 or (event['status_code'] or 0) >= 500:
                if attempt < 3:
                    retry = response.headers.get('retry-after','') if response is not None else ''
                    pause(min(60, float(retry) if retry.isdigit() else 2**attempt))
                    continue
                raise RuntimeError(event['error'] or f'HTTP {event["status_code"]}')
            return event, body
        raise RuntimeError('Request attempts exhausted')
    try:
        robot_url = BASE + '/robots.txt'
        event, body = request(robot_url, 'robots')
        robot = RobotFileParser()
        if event['status_code'] == 404:
            robot.parse(['User-agent: *', 'Disallow:'])
        elif event['status_code'] == 200:
            robot.parse(body.decode('utf-8',errors='replace').splitlines())
        else:
            raise RuntimeError('robots.txt unavailable; crawl stopped')
        interval = max(interval, robot.crawl_delay(USER_AGENT) or 0)
        report['robots'] = dict(url=robot_url, status_code=event['status_code'],sha256=event['sha256'])
        report['request_interval_seconds'] = interval
        queue = deque((url,0,None) for url in SEEDS)
        seen = set()
        while queue and len(report['pages']) < MAX_PAGES:
            url, depth, parent = queue.popleft()
            if url in seen:
                report['duplicate_links_skipped'] += 1
                continue
            seen.add(url)
            if not robot.can_fetch(USER_AGENT, url):
                report['pages'].append(dict(url=url,depth=depth,parent=parent,state='robots_blocked',title=urlsplit(url).path,fields_count=0,links_count=0))
                save()
                continue
            try:
                event, body = request(url, 'html')
                if event['status_code'] != 200 or 'html' not in event.get('content_type','').lower():
                    raise ValueError(f'Expected HTTP 200 HTML, received {event["status_code"]}')
                parsed = parse_html(body, url)
                report['pages'].append(dict(url=url,depth=depth,parent=parent,state='parsed',
                    title=parsed['title'],fields_count=len(parsed['fields']),links_count=len(parsed['links']),
                    tables_count=parsed['table_count'],sha256=event['sha256'],artifact=event['artifact']))
                report['fields'].extend(parsed['fields'])
                for link in parsed['links']:
                    report['edges'].append({'source':url,'target':link})
                if depth < 1:
                    # Follow real discovered links, prioritizing the table and TAP documentation.
                    links = sorted(parsed['links'], key=lambda u:(not any(s in u for s in ['pscp','ps_about','TAP/using','API_TD']),u))
                    queue.extend((link,depth+1,url) for link in links if link not in seen)
            except Exception as e:
                report['pages'].append(dict(url=url,depth=depth,parent=parent,state='failed',title=urlsplit(url).path,fields_count=0,links_count=0,error=str(e)[:300]))
                report['errors'].append(f'{url}: {e}')
            save()
        # Deduplicate fields by source and name while preserving every row's evidence.
        report['fields'] = list({(f['source_url'],f['name']):f for f in report['fields']}.values())
        report['state'] = 'succeeded' if report['fields'] and not report['errors'] else 'partial' if report['fields'] else 'failed'
    except Exception as e:
        report['state']='failed'
        report['errors'].append(str(e)[:500])
    finally:
        if owned:c.close()
        report['finished_at']=now()
        save()
    return report
