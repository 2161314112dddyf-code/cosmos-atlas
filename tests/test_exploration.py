from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from pipelines import crawler


HTML='''<html><title>Fields</title><body>
<a href="/docs/API_TD_columns.html#x">fields</a><a href="/docs/API_TD_columns.html#y">again</a>
<a href="https://evil.example/docs/x.html">external</a><a href="/TAP/sync">API</a>
<a href="/docs/test.html?secret=abc">query</a><a href="javascript:alert(1)">script</a>
<table><tr><th>Database Column Name</th><th>Table Label</th><th>Description</th><th>In PSCompPars Table</th></tr>
<tr><td>pl_rade†</td><td>Radius (Earth Radius)</td><td><b>Radius</b> with a source</td><td>X</td></tr>
<tr><td>not a field</td><td>Bad</td><td>Skip this row</td><td></td></tr></table></body></html>'''


def test_crawl_parser_allowlist_and_evidence_rows():
    parsed=crawler.parse_html(HTML,crawler.SEEDS[0])
    assert parsed['links']==[crawler.SEEDS[1]]
    assert len(parsed['fields'])==1
    f=parsed['fields'][0]
    assert f['name']=='pl_rade' and f['description']=='Radius with a source'
    assert f['unit']=='Earth Radius' and f['table_index']==0 and f['row_index']==1
    for url in ['http://exoplanetarchive.ipac.caltech.edu/docs/test.html',
                'https://exoplanetarchive.ipac.caltech.edu.evil.test/docs/x.html',
                'https://user@exoplanetarchive.ipac.caltech.edu/docs/x.html','/docs/file.fits']:
        assert crawler.canonical(url) is None


def test_real_crawl_workflow_retry_dedup_and_saved_html(tmp_path,monkeypatch):
    monkeypatch.setattr(crawler,'CRAWL_ROOT',tmp_path)
    attempts={}
    def respond(request):
        url=str(request.url);attempts[url]=attempts.get(url,0)+1
        if url.endswith('robots.txt'):
            return httpx.Response(200,text='User-agent: *\nDisallow:',headers={'content-type':'text/plain'})
        if url==crawler.SEEDS[0] and attempts[url]==1:
            return httpx.Response(503,text='busy',headers={'retry-after':'1'})
        return httpx.Response(200,text=HTML,headers={'content-type':'text/html'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result=crawler._crawl(client=client,pause=lambda _:None)
    assert result['state']=='succeeded'
    assert len(result['pages'])==2 and len(result['requests'])==4
    assert result['requests'][1]['status_code']==503 and result['requests'][2]['attempt']==2
    assert len(result['fields'])==2
    for event in result['requests']:
        body=(tmp_path/event['artifact']).read_bytes()
        assert crawler.hashlib.sha256(body).hexdigest()==event['sha256']
    assert crawler.latest_report()['run_id']==result['run_id']


def test_robots_block_is_not_reported_as_success(tmp_path,monkeypatch):
    monkeypatch.setattr(crawler,'CRAWL_ROOT',tmp_path)
    requests=[]
    def respond(request):
        requests.append(str(request.url))
        return httpx.Response(200,text='User-agent: *\nDisallow: /docs/',headers={'content-type':'text/plain'})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        report=crawler._crawl(client,pause=lambda _:None)
    assert len(requests)==1 and not report['fields']
    assert report['state']=='failed' and all(p['state']=='robots_blocked' for p in report['pages'])


def test_crawler_read_endpoint_has_no_network_side_effects(tmp_path,monkeypatch):
    from backend.app.main import app
    monkeypatch.setattr(crawler,'CRAWL_ROOT',tmp_path)
    monkeypatch.setattr(crawler,'crawl',lambda:pytest.fail('GET must not crawl'))
    c=TestClient(app)
    assert c.get('/api/v1/crawler/status').json()['data']['state']=='not_started'
    assert c.get('/api/v1/crawler/status?page=0').status_code==422
    assert c.post('/api/v1/crawler/runs').status_code==403


def test_observatory_full_statistics_and_bounded_sample():
    from backend.app.main import app
    from backend.app.query import release,Query,APIError
    try:state=release()
    except APIError:pytest.skip('No local published snapshot')
    client=TestClient(app);params={'release_id':state['release_id']}
    response=client.get('/api/v1/observatory',params=params)
    assert response.status_code==200,response.text
    data=response.json()['data']
    q=Query(state)
    try:
        q.table('galaxies')
        count=q.scalar("SELECT count(*) FROM galaxies WHERE object_type='G' AND sky_eligible")
        assert data['sky_eligible_count']==count
        assert len(data['points'])==min(4000,count)
        assert len({p['object_id'] for p in data['points']})==len(data['points'])
        assert sum(s['count'] for s in data['distance_shells'])==q.scalar("SELECT count(*) FROM galaxies WHERE object_type='G' AND distance_eligible")
        q.table('planets')
        assert sum(s['systems']*s['members'] for s in data['system_multiplicity'])+data['planets_without_system']==q.scalar('SELECT count(*) FROM planets')
        again=client.get('/api/v1/observatory',params=params).json()['data']['points']
        assert [p['object_id'] for p in again]==[p['object_id'] for p in data['points']]
    finally:q.close()
    assert client.get('/api/v1/observatory?release_id=unavailable').status_code==409


def test_interrupted_crawl_can_be_restarted(tmp_path,monkeypatch):
    monkeypatch.setattr(crawler,'CRAWL_ROOT',tmp_path)
    crawler.write_json(tmp_path/'latest.json',{'run_id':'stopped'})
    crawler.write_json(tmp_path/'runs/stopped.json',{'state':'running','errors':[],
        'process':{'pid':99999999,'created':1}})
    assert crawler.latest_report()['state']=='interrupted'
