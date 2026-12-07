"""Release-pinned angular measurements of galaxies in a cone on the sky."""
import math
from typing import Literal

import duckdb
from fastapi import APIRouter, Query as Param
from fastapi.responses import JSONResponse

from backend.app.query import APIError, Query, release


router = APIRouter(prefix="/api/v1/observatory", tags=["Exploration"])
MAX_OBJECTS = 700
MEASUREMENTS = {"diam_ra", "diam_dec", "diam_ba", "diam_pa", "diam_survey",
                "diam_filt", "diam_refcode", "angular_diameter_arcsec", "diameter_quality_flag"}


def cone(query, ra, dec, radius, survey="all", limit=MAX_OBJECTS):
    # Haversine naturally wraps at RA=0 and remains stable for narrow fields.
    # The declination bound keeps most rows out of the trigonometric calculation.
    args = [max(-90, dec - radius), min(90, dec + radius), dec, dec, ra,
            math.sin(math.radians(radius) / 2) ** 2]
    source_filter = ""
    if survey != "all":
        source_filter = " AND Diam_survey = ?"
        args.append(survey)
    rows = query.rows(f"""
        SELECT object_name AS name, Diam_ra AS ra, Diam_dec AS dec,
               angular_diameter_arcsec AS major_arcsec, Diam_ba AS ratio,
               Diam_pa AS pa, Diam_survey AS survey, Diam_filt AS band,
               Diam_refcode AS refcode, source_row_index AS source_row,
               count(*) OVER () AS matched
        FROM galaxies
        WHERE object_type = 'G' AND NOT diameter_quality_flag
          AND angular_diameter_arcsec > 0 AND Diam_ba > 0 AND Diam_ba <= 1
          AND Diam_pa BETWEEN 0 AND 180 AND Diam_ra BETWEEN 0 AND 360
          AND Diam_dec BETWEEN ? AND ?
          AND pow(sin(radians(Diam_dec - ?) / 2), 2)
              + cos(radians(Diam_dec)) * cos(radians(?))
                * pow(sin(radians(Diam_ra - ?) / 2), 2) <= ?
          {source_filter}
        ORDER BY angular_diameter_arcsec DESC, source_row_index LIMIT ?
        """, [*args, limit])
    matched = rows[0]["matched"] if rows else 0
    for row in rows:
        del row["matched"]
    return dict(objects=rows, matched=matched, limit=limit, available=True)


@router.get("/outlines")
def outlines(release_id: str = Param(..., min_length=1, max_length=80),
             ra: float = Param(..., ge=0, le=360), dec: float = Param(..., ge=-90, le=90),
             radius: float = Param(0.85, ge=0.04, le=12),
             survey: Literal["all", "SGA", "SDSS", "2MASS", "PLATE"] = "all"):
    """Radius is in degrees; only objects with measurement centres inside it are counted."""
    try:
        catalog = Query(release(release_id))
        try:
            catalog.table("galaxies")
            columns = {c[0].lower() for c in catalog.c.execute("DESCRIBE galaxies").fetchall()}
            if MEASUREMENTS <= columns:
                data = cone(catalog, ra, dec, radius, survey)
            else:
                data = dict(available=False, objects=[], matched=0, limit=MAX_OBJECTS)
        finally:
            catalog.close()
        return {"data": data, "meta": {"release_id": release_id, "radius_deg": radius,
                                      "ra_deg": ra, "dec_deg": dec, "survey": survey}}
    except APIError as exc:
        return JSONResponse({"error": {"message": exc.message, "code": exc.code}}, status_code=exc.status)
    except duckdb.InterruptException:
        return JSONResponse({"error": {"message": "天区查询超时，请重试", "code": "OUTLINES_TIMEOUT"}}, status_code=503)
