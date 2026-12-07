import duckdb
import numpy as np
import pyarrow as pa
from fastapi.testclient import TestClient

from backend.app import cloud
from backend.app.main import app


def test_cloud_keeps_occupied_strata_and_resolves_stable_geometry():
    source = pa.table({
        "source_row_index": list(range(9)),
        "object_type": ["G"] * 8 + ["QSO"],
        "ra_deg": [0., 1., 2., 3., 90., 180., 270., 30., 270.],
        "dec_deg": [0., 0., 0., 0., 0., 90., -90., -1., 0.],
        "distance_mpc": [1., 2., 3., 4., 12., 150., 400., 0., 50.],
        "sky_eligible": [True] * 9,
        "distance_eligible": [True] * 7 + [False, True],
    })
    with duckdb.connect() as connection:
        connection.register("galaxies", source)
        ordered = cloud._sample(connection, limit=5)
        connection.unregister("galaxies")
        connection.register("galaxies", source.take(list(reversed(range(9)))))
        reversed_order = cloud._sample(connection, limit=5)
    assert ordered.population == 7 and ordered.occupied_strata == 4
    assert {4, 5, 6} <= set(ordered.source_rows) <= set(range(7))
    assert len(ordered.source_rows) == 5 and ordered.coords == reversed_order.coords
    np.testing.assert_array_equal(ordered.source_rows, reversed_order.source_rows)
    vertices = np.frombuffer(ordered.coords, dtype="<f4").reshape(-1, 3)
    for row, xyz in zip(ordered.source_rows, vertices, strict=True):
        lon = np.deg2rad(source["ra_deg"][int(row)].as_py())
        lat = np.deg2rad(source["dec_deg"][int(row)].as_py())
        radius = source["distance_mpc"][int(row)].as_py()
        actual = [np.cos(lon)*np.cos(lat), np.sin(lon)*np.cos(lat), np.sin(lat)]
        np.testing.assert_allclose(xyz, np.multiply(radius, actual), atol=1e-5)


def test_empty_cloud_stays_empty_and_cannot_be_picked(monkeypatch):
    empty = cloud.Cloud(b"", np.array([], dtype=np.int64), 0, 0, 0.)
    state = {"datasets": {"galaxies": {"manifest": {"snapshot_id": "empty"}}}}
    monkeypatch.setattr(cloud, "_get_cloud", lambda rid: (state, empty))
    client = TestClient(app)
    response = client.get("/api/v1/observatory/cloud?release_id=fixture")
    assert response.status_code == 200 and not response.content
    assert response.headers["X-Point-Count"] == "0"
    result = client.get("/api/v1/observatory/cloud/points/0?release_id=fixture")
    assert result.status_code == 404 and result.json()["error"]["code"] == "POINT_NOT_FOUND"
