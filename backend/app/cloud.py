"""Release-pinned galaxy point clouds in equatorial Cartesian coordinates (Mpc)."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from threading import Lock
from urllib.parse import quote

import duckdb
import numpy as np
from fastapi import APIRouter, Path, Query as Param, Response
from fastapi.responses import JSONResponse

from backend.app.query import APIError, Query, galaxy_record, release

router = APIRouter(prefix="/api/v1/observatory", tags=["Exploration"])
POINT_LIMIT = 200_000
RELEASE = Param(..., min_length=1, max_length=80)
ELIGIBLE = "object_type = 'G' AND sky_eligible AND distance_eligible AND distance_mpc > 0"
SAMPLE_METHOD = "equal-area-shell-anchors-then-md5-source-row-v1"
_lock = Lock()


@dataclass(frozen=True)
class Cloud:
    coords: bytes
    source_rows: np.ndarray
    population: int
    occupied_strata: int
    max_distance: float


def _sample(connection, limit=POINT_LIMIT):
    """Reserve one point per occupied angular/distance stratum, then fill by fixed rank."""
    population = connection.execute(f"SELECT count(*) FROM galaxies WHERE {ELIGIBLE}").fetchone()[0]
    # At most 24 × 12 × 5 anchors. Equal steps in sin(dec) give equal solid angles.
    # Ranking compact source-row integers avoids sorting 64-character object IDs.
    selected = connection.execute(f"""
        WITH eligible AS (
            SELECT source_row_index, ra_deg, dec_deg, distance_mpc,
                   least(23, floor(ra_deg / 15)::INTEGER) AS lon,
                   least(11, floor((sin(radians(dec_deg)) + 1) * 6)::INTEGER) AS lat,
                   CASE WHEN distance_mpc < 10 THEN 0 WHEN distance_mpc < 100 THEN 1
                        WHEN distance_mpc < 300 THEN 2 WHEN distance_mpc < 1000 THEN 3
                        ELSE 4 END AS shell,
                   md5_number_lower(source_row_index::VARCHAR) AS priority
            FROM galaxies WHERE {ELIGIBLE}
        ), ranked AS (
            SELECT *, row_number() OVER (
                PARTITION BY lon, lat, shell ORDER BY priority, source_row_index
            ) = 1 AS anchor
            FROM eligible
        )
        SELECT source_row_index, ra_deg, dec_deg, distance_mpc, anchor
        FROM ranked ORDER BY anchor DESC, priority, source_row_index LIMIT ?
    """, [limit]).fetchnumpy()
    ra = np.radians(selected["ra_deg"])
    dec = np.radians(selected["dec_deg"])
    radius = selected["distance_mpc"]
    equatorial_radius = radius * np.cos(dec)
    coords = np.empty((len(radius), 3), dtype="<f4")
    coords[:, 0] = equatorial_radius * np.cos(ra)
    coords[:, 1] = equatorial_radius * np.sin(ra)
    coords[:, 2] = radius * np.sin(dec)
    return Cloud(coords.tobytes(), selected["source_row_index"], population,
                 int(np.count_nonzero(selected["anchor"])), float(radius.max()) if len(radius) else 0.)


@lru_cache(maxsize=2)
def _build(release_id):
    query = Query(release(release_id))
    try:
        query.table("galaxies")
        return _sample(query.c)
    finally:
        query.close()


def _get_cloud(release_id):
    state = release(release_id)
    with _lock:
        return state, _build(release_id)


def _error(exc):
    if isinstance(exc, APIError):
        return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})
    return JSONResponse(status_code=503, content={"error": {"code": "CLOUD_TIMEOUT", "message": "点云查询超时，请重试"}})


@router.get("/cloud", response_class=Response, responses={200: {"content": {
    "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
}}})
def points(release_id: str = RELEASE):
    """Interleaved float32 little-endian XYZ in Mpc using catalog luminosity distances.

    X points at RA=0, Dec=0; Y at RA=90, Dec=0; Z at Dec=+90.
    The point index is stable for a given release and sampling algorithm.
    """
    try:
        state, cloud = _get_cloud(release_id)
    except (APIError, duckdb.InterruptException) as exc:
        return _error(exc)
    manifest = state["datasets"]["galaxies"]["manifest"]
    return Response(cloud.coords, media_type="application/octet-stream", headers={
        "X-Point-Count": str(len(cloud.source_rows)), "X-Eligible-Count": str(cloud.population),
        "X-Release-Id": release_id, "X-Snapshot-Id": manifest["snapshot_id"],
        "X-Radius-Max-Mpc": str(cloud.max_distance), "X-Occupied-Strata": str(cloud.occupied_strata),
        "X-Sampling-Method": SAMPLE_METHOD,
    })


@router.get("/cloud/points/{index}")
def point(index: int = Path(..., ge=0), release_id: str = RELEASE):
    """Resolve a rendered point to its full Silver record, lineage and official source."""
    try:
        state, cloud = _get_cloud(release_id)
        if index >= len(cloud.source_rows):
            raise APIError(404, "POINT_NOT_FOUND", "本版本点云中没有该编号")
        source_row = int(cloud.source_rows[index])
        query = Query(state)
        try:
            query.table("galaxies")
            records = query.rows("SELECT * FROM galaxies WHERE source_row_index = ?", [source_row])
        finally:
            query.close()
        if len(records) != 1:
            raise APIError(409, "LINEAGE_MISMATCH", "无法唯一定位所选点的来源记录")
        record = galaxy_record(records[0])
        record["source_url"] = state["datasets"]["galaxies"]["manifest"]["source_url"]
        record["object_url"] = "https://ned.ipac.caltech.edu/byname?objname=" + quote(record["object_name"], safe="")
        record["point_index"] = index
        return {"data": record, "meta": {"release_id": release_id, "sampling_method": SAMPLE_METHOD}}
    except (APIError, duckdb.InterruptException) as exc:
        return _error(exc)
