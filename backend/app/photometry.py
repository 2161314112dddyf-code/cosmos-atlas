"""NED-LVS broad-band photometry with a stellar-mass matched reference sample."""
import math
import re
from functools import lru_cache

import duckdb
from fastapi import APIRouter, Query as Param
from fastapi.responses import JSONResponse

from backend.app.query import APIError, Query, release

router = APIRouter(prefix="/api/v1/observatory", tags=["Exploration"])
# Nominal observed-frame filter wavelengths in micrometres, not spectral bins.
BANDS = [
    ("FUV", 0.153, "GALEX"), ("NUV", 0.231, "GALEX"),
    ("J", 1.235, "2MASS"), ("H", 1.662, "2MASS"), ("Ks", 2.159, "2MASS"),
    ("W1", 3.4, "WISE"), ("W2", 4.6, "WISE"), ("W3", 12., "WISE"), ("W4", 22., "WISE"),
]
RELEASE = Param(..., min_length=1, max_length=80)


def _catalog_name(text):
    match = re.fullmatch(r'(?:M|MESSIER)\s*0*(\d{1,3})([a-z]?)', text.strip(), re.I)
    if match:
        return f'MESSIER {int(match[1]):03}{match[2].lower()}'
    return text.strip()


def _number(value, minimum=0):
    return value if value is not None and math.isfinite(value) and value >= minimum else None


def _record(row):
    reference = _number(row["Lum_W1"])
    ref_err = _number(row["m_W1_unc"])
    measurements = []
    for code, _, _ in BANDS:
        value = _number(row[f"Lum_{code}"])
        if not value:
            value = None
        error = _number(row[f"Lum_{code}_unc"]) if value is not None else None
        ratio = value / reference if value and reference else None
        mag_err = _number(row[f"m_{code}_unc"])
        ratio_error = None
        if ratio is not None and code == "W1":
            ratio_error = 0.
        elif ratio is not None and ref_err is not None and mag_err is not None:
            # Ratio cancels distance. First-order independent photometric errors only.
            ratio_error = ratio * (.4 * math.log(10)) * math.hypot(mag_err, ref_err)
        measurements.append(dict(value=value, error=error, ratio=ratio, ratio_error=ratio_error))
    return dict(name=row["object_name"], row=row["source_row_index"], mass=_number(row["stellar_mass_msun"]),
                distance=_number(row["distance_mpc"]), distance_ok=row["distance_eligible"],
                sfr_caution=row["sfr_caution_flag"], measurements=measurements,
                catalogs={"GALEX": row["GALEXphot"], "2MASS": row["tMASSphot"], "WISE": row["WISEphot"]})


@lru_cache(maxsize=96)
def _peers(release_id, bin_index):
    lo, hi = bin_index / 4, (bin_index + 1) / 4
    query = Query(release(release_id))
    try:
        query.table("galaxies")
        aggs = ["count(*) AS members"]
        for code, _, _ in BANDS:
            col = f"Lum_{code}"
            good = f"isfinite({col}) AND {col}>0"
            ref_good = f"{good} AND isfinite(Lum_W1) AND Lum_W1>0"
            for mode, expr, usable in [("absolute", col, good), ("ratio", f"{col}/nullif(Lum_W1,0)", ref_good)]:
                key = f"{code}_{mode}"
                aggs.append(f"count(*) FILTER (WHERE {usable}) AS {key}_n")
                aggs.append(f"quantile_cont({expr},[0.16,0.84]) FILTER (WHERE {usable}) AS {key}")
        stats = query.rows("SELECT " + ",".join(aggs) + """
            FROM galaxies WHERE object_type='G' AND distance_eligible
              AND stellar_mass_msun >= ? AND stellar_mass_msun < ?
        """, [10**lo, 10**hi])[0]
    finally:
        query.close()
    def interval(key):
        count = stats[key + "_n"]
        return {"count": count, "bounds": stats[key] if count >= 10 else None}
    return dict(log_min=lo, log_max=hi, members=stats["members"],
                bands=[{mode: interval(f"{code}_{mode}") for mode in ("absolute", "ratio")} for code, _, _ in BANDS])


def _failure(exc):
    if isinstance(exc, APIError):
        return JSONResponse({"error": {"message": exc.message}}, status_code=exc.status)
    return JSONResponse({"error": {"message": "测光查询超时，请重试"}}, status_code=503)


@router.get("/photometry/search")
def search(release_id: str = RELEASE, q: str = Param(..., min_length=1, max_length=160)):
    try:
        query = Query(release(release_id))
        try:
            query.table("galaxies")
            term = _catalog_name(q).lower()
            names = [] if not term else query.rows("""
                SELECT object_name FROM galaxies WHERE object_type='G' AND contains(lower(object_name),?)
                ORDER BY lower(object_name)=? DESC, starts_with(lower(object_name),?) DESC,
                         length(object_name), object_name LIMIT 12
            """, [term, term, term])
            return {"data": [r["object_name"] for r in names], "meta": {"release_id": release_id}}
        finally:
            query.close()
    except (APIError, duckdb.InterruptException) as exc:
        return _failure(exc)


@router.get("/photometry")
def compare(release_id: str = RELEASE, first: str = Param(..., min_length=1, max_length=160),
            second: str = Param(..., min_length=1, max_length=160)):
    try:
        query = Query(release(release_id))
        try:
            query.table("galaxies")
            names = [_catalog_name(name).lower() for name in (first, second)]
            fields = ["object_name", "source_row_index", "stellar_mass_msun", "distance_mpc", "distance_eligible",
                      "sfr_caution_flag", "GALEXphot", "tMASSphot", "WISEphot"]
            for code, _, _ in BANDS:
                fields.extend((f"Lum_{code}", f"Lum_{code}_unc", f"m_{code}_unc"))
            records = query.rows("SELECT " + ",".join(fields) +
                                 " FROM galaxies WHERE object_type='G' AND lower(object_name) IN (?,?)", names)
        finally:
            query.close()
        by_name = {row["object_name"].lower(): _record(row) for row in records}
        pair = [by_name.get(name) for name in names]
        first_row = pair[0]
        peers = None
        if first_row and first_row["distance_ok"] and first_row["mass"]:
            peers = _peers(release_id, math.floor(math.log10(first_row["mass"]) * 4))
        data = dict(objects=pair, peers=peers,
                    bands=[dict(code=code, micron=wave, survey=survey) for code, wave, survey in BANDS])
        return {"data": data, "meta": {"release_id": release_id}}
    except (APIError, duckdb.InterruptException) as exc:
        return _failure(exc)
