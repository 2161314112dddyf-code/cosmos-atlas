"""Release-pinned, equal-solid-angle sky densities and RA/distance histograms."""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from collections import OrderedDict
from typing import Literal

import duckdb
import numpy as np
from fastapi import APIRouter, Query as Param, Response
from fastapi.responses import JSONResponse

from backend.app.query import APIError, Query, release

router = APIRouter(prefix='/api/v1/observatory', tags=['Exploration'])
COARSE_WIDTH, COARSE_HEIGHT = 100, 50
FINE_WIDTH, FINE_HEIGHT = 512, 256
WEDGE_BINS, WEDGE_WIDTH_MPC = 100, 10
DISTANCE_EDGES = (10, 100, 300, 1000)
LAYER_IDS = ('d0', 'd1', 'd2', 'd3', 'd4', 'unqualified')
LAYER_LABELS = ('0–10 Mpc', '10–100 Mpc', '100–300 Mpc', '300–1,000 Mpc', '≥1,000 Mpc', '无合格距离')
Layer = Literal['all', 'd0', 'd1', 'd2', 'd3', 'd4', 'unqualified']
ReleaseParam = Param(..., min_length=1, max_length=80)
_build_lock = threading.Lock()


@dataclass(frozen=True)
class DensityProducts:
    summary: dict
    raster: dict[str, bytes]
    totals: dict[str, int]


def _bin(values, size):
    """Map a unit interval onto bins, including the upper pole in the last cell."""
    return np.clip(np.floor(values * size).astype(np.int64), 0, size - 1)


def _accumulate(batches, snapshot_id):
    # All three products use the same rows, quality flags and interval boundaries.
    coarse = np.zeros((len(LAYER_IDS), COARSE_HEIGHT * COARSE_WIDTH), dtype=np.uint64)
    fine = np.zeros((len(LAYER_IDS), FINE_HEIGHT * FINE_WIDTH), dtype=np.uint64)
    wedge = np.zeros((WEDGE_BINS, COARSE_WIDTH), dtype=np.uint64)
    galaxy_count = 0
    for batch in batches:
        galaxy_count += batch.num_rows
        sky = batch['sky_eligible'].to_numpy(zero_copy_only=False).astype(bool)
        ra = batch['ra_deg'].to_numpy(zero_copy_only=False)[sky] / 360.0
        dec = batch['dec_deg'].to_numpy(zero_copy_only=False)[sky]
        sin_dec = (np.sin(np.deg2rad(dec)) + 1) / 2
        distance = batch['distance_mpc'].to_numpy(zero_copy_only=False)[sky]
        eligible = batch['distance_eligible'].to_numpy(zero_copy_only=False)[sky].astype(bool)
        shells = np.where(eligible, np.searchsorted(DISTANCE_EDGES, distance, side='right'), 5)
        coarse_x = _bin(ra, COARSE_WIDTH)
        coarse_index = _bin(sin_dec, COARSE_HEIGHT) * COARSE_WIDTH + coarse_x
        fine_index = _bin(sin_dec, FINE_HEIGHT) * FINE_WIDTH + _bin(ra, FINE_WIDTH)
        np.add.at(coarse, (shells, coarse_index), 1)
        np.add.at(fine, (shells, fine_index), 1)
        inside = eligible & (distance < WEDGE_WIDTH_MPC * WEDGE_BINS)
        radial_index = np.floor(distance[inside] / WEDGE_WIDTH_MPC).astype(np.int64)
        np.add.at(wedge, (radial_index, coarse_x[inside]), 1)

    layers = []
    rasters, totals = {}, {}
    boundaries = [0, *DISTANCE_EDGES, None]
    for index, name in enumerate(('all', *LAYER_IDS)):
        if name == 'all':
            counts, pixels = coarse.sum(axis=0), fine.sum(axis=0)
            label, low, high = '全部距离', None, None
        else:
            shell = index - 1
            counts, pixels = coarse[shell], fine[shell]
            label = LAYER_LABELS[shell]
            low, high = boundaries[shell:shell + 2] if name != 'unqualified' else (None, None)
        total = int(counts.sum())
        if int(pixels.sum()) != total or pixels.max() > np.iinfo(np.uint32).max:
            raise ValueError('Sky raster totals or encoding bounds failed validation')
        layers.append(dict(id=name, label=label, lower_mpc=low, upper_mpc=high,
                           total=total, counts=counts.tolist()))
        totals[name] = total
        rasters[name] = pixels.astype('<u4').tobytes()

    sky_count = totals['all']
    eligible_count = sky_count - totals['unqualified']
    wedge_total = int(wedge.sum())
    if wedge_total + totals['d4'] != eligible_count:
        raise ValueError('Distance histogram does not conserve eligible objects')
    summary = dict(snapshot_id=snapshot_id, n_ra=COARSE_WIDTH, n_sin_dec=COARSE_HEIGHT,
                   cell_area_deg2=4 * math.pi * (180 / math.pi)**2 / (COARSE_WIDTH * COARSE_HEIGHT),
                   coordinate_frame='Equatorial J2000', projection='RA × sin(Dec)',
                   density_unit='catalogued galaxies per square degree', distance_kind='catalog_luminosity_distance',
                   interval_rule='Positive eligible distances; interior bounds left-inclusive, right-exclusive',
                   galaxy_count=galaxy_count, sky_count=sky_count, sky_excluded_count=galaxy_count-sky_count,
                   distance_eligible_count=eligible_count, layers=layers,
                   wedge=dict(n_ra=COARSE_WIDTH, n_distance=WEDGE_BINS, min_mpc=0,
                              max_mpc=WEDGE_BINS*WEDGE_WIDTH_MPC, total=wedge_total,
                              counts=wedge.ravel().tolist(), overflow_count=totals['d4'],
                              distance_excluded_count=totals['unqualified']))
    return DensityProducts(summary, rasters, totals)


_cache: OrderedDict[str, DensityProducts] = OrderedDict()


def _build(state):
    query = Query(state)
    try:
        query.table('galaxies')
        batches = query.c.execute("""
            SELECT sky_eligible, distance_eligible, ra_deg, dec_deg, distance_mpc
            FROM galaxies WHERE object_type = 'G'
        """).fetch_record_batch(65536)
        return _accumulate(batches, state['datasets']['galaxies']['manifest']['snapshot_id'])
    finally:
        query.close()


def _products(release_id):
    # The first screen requests metadata and pixels concurrently. Scan once per immutable release.
    state = release(release_id)
    with _build_lock:
        if release_id not in _cache:
            _cache[release_id] = _build(state)
            if len(_cache) > 2:
                _cache.popitem(last=False)
        _cache.move_to_end(release_id)
        return _cache[release_id]


def _query_failure(error):
    if isinstance(error, APIError):
        return JSONResponse(status_code=error.status, content={'error': {'code': error.code, 'message': error.message}})
    return JSONResponse(status_code=422, content={'error': {'code': 'QUERY_BUDGET_EXCEEDED', 'message': '天区聚合超时，请稍后重试'}})


@router.get('/density')
def density(release_id: str = ReleaseParam):
    """Return exact full-sky counts by equal-area cell, distance shell and RA/distance bin."""
    started = time.perf_counter()
    try:
        products = _products(release_id)
    except (APIError, duckdb.InterruptException) as error:
        return _query_failure(error)
    return dict(data=products.summary,
                meta=dict(release_id=release_id, query_engine='silver', matched_count=products.summary['galaxy_count'],
                          eligible_count=products.totals['all'], returned_count=COARSE_WIDTH * COARSE_HEIGHT,
                          elapsed_ms=round((time.perf_counter() - started) * 1000, 2)))


@router.get('/density/raster', response_class=Response,
            responses={200: {'content': {'application/octet-stream': {'schema': {'type': 'string', 'format': 'binary'}}}}})
def density_raster(release_id: str = ReleaseParam, layer: Layer = 'all'):
    """512 × 256 counts, encoded as little-endian uint32. Pixel j*512+i, j=0 south, i=0 RA=0."""
    try:
        products = _products(release_id)
    except (APIError, duckdb.InterruptException) as error:
        return _query_failure(error)
    return Response(products.raster[layer], media_type='application/octet-stream', headers={
        'X-Raster-Width': str(FINE_WIDTH), 'X-Raster-Height': str(FINE_HEIGHT),
        'X-Count-Total': str(products.totals[layer]), 'X-Release-Id': release_id, 'X-Density-Layer': layer,
    })
