import math

import duckdb
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import photometry
from pipelines.common import DATA, read_json


def test_missing_bands_and_ratio_errors():
    row = dict(object_name="example", source_row_index=123, stellar_mass_msun=None,
               distance_mpc=20., distance_eligible=True, sfr_caution_flag=True,
               GALEXphot="ASC", tMASSphot=None, WISEphot="APER")
    for code, _, _ in photometry.BANDS:
        row.update({f"Lum_{code}": None, f"Lum_{code}_unc": None, f"m_{code}_unc": None})
    row.update(Lum_FUV=80., Lum_FUV_unc=15., m_FUV_unc=.1, Lum_W1=40., Lum_W1_unc=4., m_W1_unc=.2)
    record = photometry._record(row)
    flux = record["measurements"]
    assert record["sfr_caution"] and flux[0]["ratio"] == 2
    assert flux[0]["ratio_error"] == pytest.approx(2*.4*math.log(10)*math.hypot(.1,.2))
    assert flux[5]["ratio"] == 1 and flux[5]["ratio_error"] == 0
    assert all(value is None for value in flux[1].values())
    row["Lum_W1"] = 0
    assert photometry._record(row)["measurements"][0]["ratio"] is None


def test_peer_band_uses_each_galaxys_own_w1_and_suppresses_sparse_bands(monkeypatch):
    class Catalog:
        def __init__(self, _):
            self.connection = duckdb.connect()
        def table(self, _):
            # Half of the FUV detections have weak W1; their ratios differ from
            # what dividing a population luminosity percentile by mean W1 gives.
            fields = {code: '10.0' for code, _, _ in photometry.BANDS}
            fields.update(W1='case when i<5 then 1.0 when i<11 then 10.0 end',
                          NUV='case when i<4 then 12.0 end')
            cols = ', '.join(expr+' as Lum_'+key for key, expr in fields.items())
            self.connection.execute("create view galaxies as select 'G' object_type, true distance_eligible, "
                                    f"1.25e10 stellar_mass_msun, {cols} from range(12) t(i)")
        def rows(self, sql, args):
            result = self.connection.execute(sql, args)
            return [dict(zip([item[0] for item in result.description], result.fetchone()))]
        def close(self):
            self.connection.close()
    monkeypatch.setattr(photometry, 'Query', Catalog)
    monkeypatch.setattr(photometry, 'release', lambda rid: {})
    group = photometry._peers('test-peers-0', 40)
    assert group["members"] == 12
    assert group["bands"][0]["ratio"] == {"count": 11, "bounds": [1., 10.]}
    assert group["bands"][1]["absolute"] == {"count": 4, "bounds": None}
    assert photometry._peers('test-peers-0', 20)["members"] == 0
    photometry._peers.cache_clear()


def test_live_m51_comparison_is_versioned_and_projects_own_reference_ratios():
    active = DATA / 'active_release.json'
    if not active.exists():
        pytest.skip("Published catalog not installed")
    rid = read_json(active)['release_id']
    app = FastAPI()
    app.include_router(photometry.router)
    client = TestClient(app)
    result = client.get('/api/v1/observatory/photometry', params={"release_id":rid, "first":"M51a","second":"M51b"})
    assert result.status_code == 200
    envelope = result.json()
    assert envelope["meta"]["release_id"] == rid
    data = envelope["data"]
    if any(obj is None for obj in data["objects"]):
        pytest.skip("Current snapshot omits M51")
    assert [obj['name'] for obj in data['objects']] == ["MESSIER 051a", "MESSIER 051b"]
    assert len(data["bands"]) == len(data["objects"][0]["measurements"]) == 9
    peers = data["peers"]
    assert peers["log_min"] <= math.log10(data["objects"][0]["mass"]) < peers["log_max"]
    assert peers["bands"][5]["ratio"]["bounds"] == [1., 1.]
    assert peers["bands"][0]["absolute"]["count"] <= peers["members"]
    missing = client.get('/api/v1/observatory/photometry', params={"release_id":rid,"first":"NoSuchGalaxyForTest","second":"M51b"}).json()["data"]
    assert missing["objects"][0] is None and missing["peers"] is None
    assert missing["objects"][1]["name"] == "MESSIER 051b"
    suggestions = client.get('/api/v1/observatory/photometry/search',params={"release_id":rid,"q":"m51"}).json()["data"]
    assert "MESSIER 051a" in suggestions and "MESSIER 051b" in suggestions
