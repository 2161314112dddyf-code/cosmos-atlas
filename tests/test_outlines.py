import duckdb
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import outlines


class Fixture:
    def __init__(self):
        self.c = duckdb.connect()
        self.c.execute("""
            CREATE TABLE galaxies(object_name VARCHAR, object_type VARCHAR, Diam_ra DOUBLE,
            Diam_dec DOUBLE, angular_diameter_arcsec DOUBLE, Diam_ba DOUBLE, Diam_pa DOUBLE,
            Diam_survey VARCHAR, Diam_filt VARCHAR, Diam_refcode VARCHAR,
            source_row_index INTEGER, diameter_quality_flag BOOLEAN)
        """)
        sources = [
            ('west', 'G', 359.85, 0, 100, .2, 178, 'SGA', 'r', 'test', 2, False),
            ('east', 'G', .15, 0, 90, .8, 90, '2MASS', 'Ks', 'test', 1, False),
            ('outside', 'G', .18, .18, 200, .7, 0, 'SGA', 'r', 'test', 3, False),
            ('wrong type', 'QSO', 0, 0, 200, .7, 0, 'SGA', 'r', 'test', 4, False),
            ('unreliable', 'G', 0, 0, 200, .7, 0, 'SGA', 'r', 'test', 5, True),
            ('missing angle', 'G', 0, 0, 200, .7, None, 'SGA', 'r', 'test', 6, False),
            ('polar', 'G', 179.999, 89.99, 10, 1, 90, '2MASS', 'Ks', 'test', 7, False),
        ]
        self.c.executemany('INSERT INTO galaxies VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', sources)

    def rows(self, sql, args):
        result = self.c.execute(sql, args)
        fields = [item[0] for item in result.description]
        return [dict(zip(fields, row)) for row in result.fetchall()]


def test_cone_wraps_ra_and_limits_by_diameter_after_quality_cuts():
    query = Fixture()
    try:
        result = outlines.cone(query, 0, 0, .2, limit=1)
        assert result['matched'] == 2
        assert [g['name'] for g in result['objects']] == ['west']
        assert result['objects'][0]['major_arcsec'] == 100
        two_mass = outlines.cone(query, 360, 0, .2, '2MASS')['objects']
        assert len(two_mass) == 1 and two_mass[0]['pa'] == 90
        assert outlines.cone(query, 0, 89.99, .04)['objects'][0]['name'] == 'polar'
        assert outlines.cone(query, 150, 0, 1)['matched'] == 0
    finally:
        query.c.close()


def test_outlines_requires_a_release_and_bounded_region():
    app = FastAPI()
    app.include_router(outlines.router)
    client = TestClient(app)
    url = '/api/v1/observatory/outlines'
    assert client.get(url, params={'ra':1, 'dec':2}).status_code == 422
    for invalid in ({'ra':361}, {'dec':-91}, {'radius':20}, {'survey':'other'}):
        assert client.get(url, params={'ra':0, 'dec':0, 'release_id':'fixture', **invalid}).status_code == 422
