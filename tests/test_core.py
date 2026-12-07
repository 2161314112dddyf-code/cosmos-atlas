import io
import math
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
from astropy.io import fits
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from pipelines.parsers import fits_batches
from pipelines.sources import validate_fits


def test_fits_endian_null_logical_and_zero_preserved(tmp_path):
    path=tmp_path/'edge.fits'
    cols=[fits.Column(name='objname',format='8A',array=['alpha','beta']),fits.Column(name='ra',format='D',array=[360,12]),
          fits.Column(name='dec',format='D',array=[90,-90]),fits.Column(name='z',format='E',array=[-.001,np.nan]),
          fits.Column(name='flag',format='L',array=[True,False]),fits.Column(name='integer',format='J',null=-999,array=[4,-999])]
    fits.BinTableHDU.from_columns(cols).writeto(path)
    with fits.open(path) as hdus:
        offset=hdus[1].fileinfo()['datLoc']
        row_width=hdus[1].header['NAXIS1']
    # Explicit undefined FITS logical byte in second row, not a false boolean.
    with path.open('r+b') as f:
        f.seek(offset+row_width+8+8+8+4);f.write(b'\x00')
    rows=[r for batch in fits_batches(path,1) for r in batch.to_pylist()]
    assert rows[0]['ra']==360 and rows[0]['dec']==90 and rows[0]['z']<0
    assert rows[1]['z'] is None and rows[1]['integer'] is None
    assert rows[0]['flag'] is True and rows[1]['flag'] is None
    assert [r['source_row_index'] for r in rows]==[0,1]
    assert rows[0]['nul_padding_removed']>0


def test_corrupt_fits_rejected(tmp_path):
    p=tmp_path/'bad.fits';p.write_text('<html>temporarily unavailable</html>')
    with pytest.raises(Exception):validate_fits(p)


def test_api_validation_and_empty_state(tmp_path,monkeypatch):
    import backend.app.query as query
    import backend.app.main as main
    monkeypatch.setattr(query,'DATA',tmp_path)
    client=TestClient(main.app)
    assert client.get('/api/v1/health').json()['data']['data_ready'] is False
    assert client.get('/api/v1/overview?release_id=missing').status_code==503
    invalid=['page_size=201','page=501','ra_min=10&ra_max=10','ra_min=nan','distance_min_mpc=5&distance_max_mpc=2','page=1%20OR%201=1','x=bad','ra_min=1&ra_min=2']
    for text in invalid:
        r=client.get('/api/v1/galaxies?release_id=missing&'+text)
        assert r.status_code==422,(text,r.text)


def test_silver_queries_boundaries(tmp_path,monkeypatch):
    import backend.app.query as query
    import pyarrow as pa
    rows=[dict(object_id=str(i),object_type='G',ra_deg=ra,dec_deg=dec,distance_mpc=d,sky_eligible=True,distance_eligible=True,redshift_eligible=True,redshift=0.1,stellar_mass_msun=5,sfr_hybrid_msun_per_yr=1,sfr_caution_flag=False,distance_method='zIndependent') for i,(ra,dec,d) in enumerate([(0,90,10),(359,-90,20),(5,0,30),(180,45,40)])]
    folder=tmp_path/'silver';folder.mkdir();pq.write_table(pa.Table.from_pylist(rows),folder/'part.parquet')
    monkeypatch.setattr(query,'DATA',tmp_path)
    state={'datasets':{'galaxies':{'silver_path':'silver'}}}
    q=query.Query(state)
    try:
        data,matched,eligible,_=query.sky(q,dict(ra_min=350,ra_max=10,view='cells',level='L0'))
        assert matched==eligible==3 and sum(c['count'] for c in data['cells'])==3
        assert any(c['dec_bin']==35 for c in data['cells'])
        for c in data['cells']:
            if c['clipped']:assert c['density_deg2'] is None
        hist,m,n=query.histogram(q,dict(dataset='galaxies',field='distance_mpc',bins=20))
        assert m==n==4 and sum(b['count'] for b in hist['buckets'])==4
        assert hist['buckets'][-1]['right_inclusive'] and hist['buckets'][-1]['count']==1
    finally:q.close()


def test_reflink_is_plain_and_allowlisted():
    from backend.app.query import reference
    assert reference('<a href="javascript:alert(1)">unsafe</a>')==('unsafe',None)
    assert reference('<a href="https://ui.adsabs.harvard.edu/abs/2023abc">paper</a>')==('paper','https://ui.adsabs.harvard.edu/abs/2023abc')


def test_system_counts_members_not_repeated_catalog_total(tmp_path,monkeypatch):
    import backend.app.query as query
    import backend.app.main as main
    import pyarrow as pa
    folder=tmp_path/'planets';folder.mkdir()
    rows=[dict(planet_id='a',pl_name='Host b',hostname='Host',system_id='host',sy_pnum=3,sy_snum=2,
               pl_orbsmax=None,pl_orbper=10.0,pl_rade=1.2,pl_radelim=1,pl_radeerr1=.3,pl_radeerr2=-.2,pl_orbeccen=None),
          dict(planet_id='b',pl_name='Host c',hostname='Host',system_id='host',sy_pnum=3,sy_snum=2,
               pl_orbsmax=None,pl_orbper=20.0,pl_rade=None,pl_radelim=None,pl_radeerr1=None,pl_radeerr2=None,pl_orbeccen=None)]
    for i,row in enumerate(rows):row.update(system_id='c'*64,source_snapshot_id='fixture',source_file_sha256='0'*64,source_row_index=i)
    pq.write_table(pa.Table.from_pylist(rows),folder/'part.parquet')
    monkeypatch.setattr(query,'DATA',tmp_path)
    monkeypatch.setattr(main,'release',lambda _:dict(datasets={'planets':{'silver_path':'planets'}}))
    response=TestClient(main.app).get('/api/v1/systems/'+'c'*64,params={'release_id':'fixture'})
    assert response.status_code==200,response.text
    d=response.json()['data']
    assert d['known_member_count']==2 and d['multiple_star_system'] is True
    assert d['orbit_layout_kind']=='membership_only'
    radius=d['members'][0]['parameters']['pl_rade']
    assert radius['limit_kind']=='upper' and radius['error_upper']==.3 and radius['error_lower']==-.2
    assert d['members'][0]['parameters']['pl_orbeccen']['value'] is None


def test_published_api_contract_if_available():
    import backend.app.main as main
    from backend.app.query import release,APIError
    try:state=release()
    except APIError:pytest.skip('No published release in selected data root')
    client=TestClient(main.app);rid=state['release_id']
    base={'release_id':rid}
    galaxy=client.get('/api/v1/galaxies',params=base).json()['data']['items'][0]['object_id']
    planet=client.get('/api/v1/planets',params=base).json()['data']['items'][0]
    for path,info in main.SPEC['paths'].items():
        url=path.replace('{object_id}',galaxy).replace('{planet_id}',planet['planet_id']).replace('{system_id}',planet['system_id'])
        params={p['name']:p['schema'].get('default',base.get(p['name'])) for p in info['get']['parameters'] if p['in']=='query'}
        params={k:v for k,v in params.items() if v is not None}
        if path.endswith('/histogram'):params.update(dataset='galaxies',field='distance_mpc')
        if path.endswith('/distributions'):params['field']='distance_mpc'
        r=client.get(url,params=params)
        assert r.status_code==200,(path,r.text[:1000])
        ref=info['get']['responses']['200']['content']['application/json']['schema']['$ref']
        schema={'$ref':ref,'components':main.SPEC['components']}
        errors=list(Draft202012Validator(schema).iter_errors(r.json()))
        assert not errors,(path,[e.message for e in errors][:3])
    assert client.get('/api/v1/overview?release_id=missing').status_code==409
    if state['overview']['default_galaxy_count']>20000:
        assert client.get('/api/v1/galaxies/sky',params={**base,'view':'points'}).status_code==422


def test_failed_publication_preserves_active_release(tmp_path,monkeypatch):
    import pipelines.publish as pub
    import pipelines.common as common
    artifact=tmp_path/'silver/part.parquet';artifact.parent.mkdir();artifact.write_bytes(b'changed after validation')
    common.write_json(tmp_path/'active_release.json',{'release_id':'previous'})
    common.write_json(tmp_path/'staging.json',{'release_id':'candidate','validated_at':'fixture','artifacts_sha256':{'silver/part.parquet':'0'*64}})
    monkeypatch.setattr(pub,'DATA',tmp_path);monkeypatch.setattr(common,'DATA',tmp_path)
    with pytest.raises(ValueError,match='artifact changed'):pub.publish()
    assert common.read_json(tmp_path/'active_release.json')=={'release_id':'previous'}
