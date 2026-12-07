"""Build registered SINGS display images. Run with the project's Python environment.

    .venv/Scripts/python.exe scripts/prepare_sings.py

Original FITS and index pages are cached in .runtime/sings; delete that cache
to refresh upstream files. No photometric comparisons should use the PNGs.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import time
from urllib.parse import urljoin, urlsplit
import zlib

from astropy.io import fits
from astropy.wcs import WCS
from bs4 import BeautifulSoup
import httpx
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".runtime/sings"
OUT = ROOT / "frontend/public/observations"
BASE = "https://irsa.ipac.caltech.edu/data/SPITZER/SINGS/galaxies/"
# M51 is centered between its nucleus and companion; M81 is centered on its nucleus.
TARGETS = {"M51": ("ngc5194", 202.474, 47.207, 1.00), "M81": ("ngc3031", 148.8882, 69.0653, 1.72)}
WIDTH, HEIGHT = 1040, 840
BANDS = {
    "optical": (r"_R_dr4\.fits$", [(3, 7, 16), (43, 75, 102), (158, 192, 212), (249, 244, 224)]),
    "irac1": (r"_v\d+\.phot\.1\.fits$", [(3, 7, 17), (54, 71, 115), (180, 168, 193), (255, 238, 207)]),
    "irac4": (r"_v\d+\.phot\.4\.fits$", [(9, 5, 16), (101, 42, 72), (223, 117, 83), (255, 237, 185)]),
    "mips24": (r"_mips24_crop_v[\d-]+\.fits$", [(9, 4, 13), (90, 26, 65), (228, 83, 73), (255, 220, 138)]),
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def ranged_fits(url, dest):
    # Keep ranges from different upstream revisions in separate caches.
    with httpx.Client(timeout=httpx.Timeout(45, connect=20), follow_redirects=True) as client:
        with client.stream("GET", url, headers={"Range":"bytes=0-0", "Accept-Encoding":"identity"}) as probe:
            probe.raise_for_status()
            match = re.fullmatch(r"bytes 0-0/(\d+)", probe.headers.get("content-range", ""))
            validator = probe.headers.get("etag", "")
            if validator.startswith("W/") or not validator:
                validator = probe.headers.get("last-modified")
            if probe.status_code != 206 or not match or not validator:
                raise OSError("IRSA did not confirm a versioned FITS byte range")
            size = int(match[1])
        revision = hashlib.sha256(f"{url}\n{size}\n{validator}".encode()).hexdigest()[:16]
        chunks = CACHE / ("chunks-" + dest.name + "-" + revision)
        chunks.mkdir(exist_ok=True)
        chunk_bytes = 1024**2
        def segment(start):
            end = min(size, start + chunk_bytes) - 1
            path = chunks / str(start)
            if path.is_file() and path.stat().st_size == end - start + 1:
                return path
            part = path.with_suffix(".part")
            for attempt in range(8):
                try:
                    copied = part.stat().st_size if part.exists() else 0
                    if copied == end - start + 1:
                        part.replace(path)
                        return path
                    if copied > end - start + 1:
                        part.unlink()
                        copied = 0
                    headers = {"Range":f"bytes={start+copied}-{end}", "If-Range":validator, "Accept-Encoding":"identity"}
                    with client.stream("GET", url, headers=headers) as r:
                        r.raise_for_status()
                        if r.status_code != 206 or r.headers.get("content-range") != f"bytes {start+copied}-{end}/{size}":
                            raise OSError("IRSA FITS version or byte range changed")
                        with part.open("ab") as f:
                            for block in r.iter_bytes():
                                f.write(block)
                    if part.stat().st_size != end - start + 1:
                        raise OSError("Incomplete FITS segment")
                    part.replace(path)
                    return path
                except (httpx.HTTPError, OSError):
                    if attempt == 7:
                        raise
                    time.sleep(min(8, 2 ** attempt))
        with ThreadPoolExecutor(4) as pool:
            segments = list(pool.map(segment, range(0, size, chunk_bytes)))
    part = dest.with_suffix(".assembling")
    with part.open("wb") as f:
        for segment in segments:
            f.write(segment.read_bytes())
    with fits.open(part) as hdus:
        info = hdus[0].fileinfo()
        if hdus[0].data.ndim != 2 or size < info["datLoc"] + info["datSpan"]:
            raise OSError("Incomplete FITS image")
    os.replace(part, dest)
    for segment in segments:
        segment.unlink()
    chunks.rmdir()
    print("Fetched", dest.name, size, flush=True)
    return dest


def cached(url):
    dest = CACHE / urlsplit(url).path.rsplit("/", 1)[-1]
    if dest.exists():
        return dest
    if dest.suffix == ".fits":
        return ranged_fits(url, dest)
    part = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(3):
        try:
            with httpx.stream("GET", url, timeout=httpx.Timeout(45, connect=18), follow_redirects=True) as r:
                r.raise_for_status()
                if r.status_code != 200:
                    raise OSError("Requested complete file, received HTTP " + str(r.status_code))
                with part.open("wb") as f:
                    for chunk in r.iter_bytes(262144):
                        f.write(chunk)
            part.replace(dest)
            print("Fetched", dest.name, dest.stat().st_size, flush=True)
            return dest
        except (httpx.HTTPError, OSError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def png(path, array, stops):
    # Reserve zero for a transparent no-data mask; colored indices are 1..255.
    valid = np.isfinite(array)
    lo, hi = np.percentile(array[valid], [12, 99.86])
    if hi <= lo:
        raise ValueError("Insufficient dynamic range")
    norm = np.clip((np.nan_to_num(array, nan=lo) - lo) / (hi - lo), 0, 1)
    values = np.where(valid, 1 + np.round(254 * np.arcsinh(16 * norm) / np.arcsinh(16)), 0).astype("u1")
    scale = [0, 0.29, 0.72, 1]
    palette = np.stack([np.interp(np.linspace(0, 1, 255), scale, np.array(stops)[:, c]) for c in range(3)], axis=1)
    def chunk(kind, body):
        enc = kind + body
        return struct.pack(">I", len(body)) + enc + struct.pack(">I", zlib.crc32(enc))
    raw = np.pad(values, ((0, 0), (1, 0)), constant_values=0).tobytes()
    header = struct.pack(">2I5B", WIDTH, HEIGHT, 8, 3, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"PLTE", b"\x00\x00\x00" + np.rint(palette).astype("u1").tobytes())
                     + chunk(b"tRNS", b"\x00") + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    return {"low": float(lo), "high": float(hi), "coverage": float(valid.mean())}


def project(original, lon, lat):
    with fits.open(original) as hdus:
        data = hdus[0].data
        header = hdus[0].header.copy()
        # SINGS IRAC mosaics are distortion-corrected before drizzling. Their
        # TAN headers retain the detector's SIP cards from the input exposures.
        # Applying those terms a second time bends the mosaic at its edges.
        if re.search(r"_v\d+\.phot\.[14]\.fits$", original.name) and header.get("CTYPE1") == "RA---TAN":
            for key in list(header):
                if re.fullmatch(r"(A|B|AP|BP)_(ORDER|DMAX|\d+_\d+)", key):
                    del header[key]
        wcs = WCS(header).celestial
        x, y = wcs.world_to_pixel_values(lon, lat)
        mask = np.isfinite(x) & np.isfinite(y) & (x >= 0) & (y >= 0) & (x < data.shape[1]-1) & (y < data.shape[0]-1)
        x = np.where(mask, x, 0)
        y = np.where(mask, y, 0)
        ix, iy = np.floor(x).astype(int), np.floor(y).astype(int)
        dx, dy = x - ix, y - iy
        result = ((1-dx)*(1-dy)*data[iy,ix] + dx*(1-dy)*data[iy,ix+1]
                  + (1-dx)*dy*data[iy+1,ix] + dx*dy*data[iy+1,ix+1])
        result[~mask] = np.nan
        return result, hdus[0].header.get("BUNIT")


def prepare(target):
    catalog, ra, dec, pixel = TARGETS[target]
    index_url = BASE + catalog + ".html"
    index = cached(index_url)
    soup = BeautifulSoup(index.read_bytes(), "html.parser")
    links = [urljoin(index_url, a["href"]) for a in soup.find_all("a", href=True) if a.get_text(strip=True) == "FITS"]
    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    wcs.wcs.crval, wcs.wcs.crpix = [ra, dec], [(WIDTH+1)/2, (HEIGHT+1)/2]
    wcs.wcs.cdelt = [-pixel/3600, -pixel/3600]  # screen x east-left, screen y north-up
    y, x = np.indices((HEIGHT, WIDTH))
    lon, lat = wcs.pixel_to_world_values(x, y)
    sources = {}
    for band, (pattern, _) in BANDS.items():
        matched = [link for link in links if re.search(pattern, link, flags=re.I)]
        if len(matched) != 1:
            raise ValueError(f"{catalog} does not have one unambiguous {band} image")
        sources[band] = matched[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        files = list(pool.map(cached, sources.values()))
    band_meta = {}
    for (band, url), original in zip(sources.items(), files):
        raster, unit = project(original, lon, lat)
        path = OUT / f"{target.lower()}-{band}.png"
        limits = png(path, raster, BANDS[band][1])
        band_meta[band] = dict(source=url, bytes=original.stat().st_size, sha256=digest(original), native_unit=unit,
                               asset=path.name, asset_sha256=digest(path), **limits)
        print(target, band, limits, flush=True)
    return dict(catalog=catalog.upper(), source_page=index_url, page_sha256=digest(index),
                center_deg=[ra, dec], pixel_arcsec=pixel, bands=band_meta)


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    metadata = {"survey":"SINGS", "credit":"NASA/JPL-Caltech · SINGS Team · NASA/IPAC Infrared Science Archive",
                "overview":"https://irsa.ipac.caltech.edu/data/SPITZER/SINGS/overview.html",
                "doi":"10.26131/IRSA424","width":WIDTH,"height":HEIGHT,
                "processing_reference":"https://irsa.ipac.caltech.edu/data/SPITZER/SINGS/doc/sings_third_delivery_v2.pdf",
                "method":"TAN WCS, north up, east left, bilinear interpolation. For distortion-corrected SINGS IRAC mosaics, use the published mosaic TAN projection and omit inherited detector SIP coefficients. Each single band uses its own 12–99.86 percentile asinh(16x) display stretch and an assigned color. Invalid pixels are transparent. Native PSFs retained; images are for morphological comparison only."}
    with ThreadPoolExecutor(max_workers=2) as pool:
        metadata["targets"] = dict(zip(TARGETS, pool.map(prepare, TARGETS)))
    manifest = OUT/"sings.json"
    staged = manifest.with_suffix(".part")
    staged.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    staged.replace(manifest)
