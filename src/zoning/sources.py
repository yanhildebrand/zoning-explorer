"""Download open datasets, clipped to the study region on read.

Every remote raster is read with HTTP range requests (GDAL /vsicurl/), so only the window
covering the study region is transferred. Raw clips are cached under ``data/raw`` and each
download is recorded in ``data/manifest.json``.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import time
from pathlib import Path

import numpy as np
import rasterio
import requests
from rasterio.warp import transform_bounds
from rasterio.windows import Window, from_bounds

from . import config

log = logging.getLogger(__name__)

USER_AGENT = "zoning-explorer/0.1 (+https://github.com/yanhildebrand/zoning-explorer)"

GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff",
    "GDAL_HTTP_MAX_RETRY": "5",
    "GDAL_HTTP_RETRY_DELAY": "3",
    "GDAL_HTTP_USERAGENT": USER_AGENT,
    "VSI_CACHE": "TRUE",
}

HANSEN = (
    "https://storage.googleapis.com/earthenginepartners-hansen/GFC-2024-v1.12/"
    "Hansen_GFC-2024-v1.12_{layer}_{tile}.tif"
)
WORLDCOVER = (
    "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
    "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
)
CCI_AGB = (
    "https://dap.ceda.ac.uk/neodc/esacci/biomass/data/agb/maps/v7.0/geotiff/{year}/"
    "{tile}_ESACCI-BIOMASS-L4-{var}-MERGED-100m-{year}-fv7.0.tif"
)
COP_DEM = "https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"
PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
GEOBOUNDARIES = "https://www.geoboundaries.org/api/current/gbOpen/{iso3}/{level}/"
OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
GBIF = "https://api.gbif.org/v1/occurrence/search"


# --------------------------------------------------------------------------- bookkeeping
def _manifest_path() -> Path:
    return config.DATA / "manifest.json"


def record(name: str, url: str, path: Path, **extra) -> None:
    mp = _manifest_path()
    m = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
    m[name] = {
        "url": url.split("?")[0],  # drop signing tokens (Planetary Computer SAS)
        "path": str(path.relative_to(config.ROOT)).replace("\\", "/"),
        "bytes": path.stat().st_size,
        "retrieved": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **extra,
    }
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(m, indent=2, sort_keys=True), encoding="utf-8")


def http_get(url: str, path: Path, retries: int = 5, **kw) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(retries):
        try:
            with requests.get(
                url, stream=True, timeout=120, headers={"User-Agent": USER_AGENT}, **kw
            ) as r:
                r.raise_for_status()
                tmp = path.with_suffix(path.suffix + ".part")
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
                tmp.replace(path)
                return path
        except requests.RequestException as e:
            wait = 5 * 2**attempt
            log.warning("GET %s failed (%s); retry in %ss", url, e, wait)
            time.sleep(wait)
    raise RuntimeError(f"failed to download {url}")


# --------------------------------------------------------------------------- tile names
def _floor(v: float, step: int) -> int:
    return int(math.floor(v / step) * step)


def hansen_tiles(b) -> list[str]:
    """Hansen/CCI 10-degree tiles are named by their top-left corner."""
    tiles = []
    for top in range(_floor(b[1], 10) + 10, _floor(b[3], 10) + 11, 10):
        for left in range(_floor(b[0], 10), _floor(b[2], 10) + 1, 10):
            ns = f"{abs(top):02d}{'N' if top >= 0 else 'S'}"
            ew = f"{abs(left):03d}{'E' if left >= 0 else 'W'}"
            tiles.append((ns, ew))
    return tiles


def worldcover_tiles(b) -> list[str]:
    out = []
    for lat in range(_floor(b[1], 3), _floor(b[3], 3) + 1, 3):
        for lon in range(_floor(b[0], 3), _floor(b[2], 3) + 1, 3):
            out.append(
                f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}"
            )
    return out


def dem_tiles(b) -> list[str]:
    out = []
    for lat in range(_floor(b[1], 1), _floor(b[3], 1) + 1):
        for lon in range(_floor(b[0], 1), _floor(b[2], 1) + 1):
            ns = f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00"
            ew = f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00"
            out.append(f"Copernicus_DSM_COG_10_{ns}_{ew}_DEM")
    return out


# --------------------------------------------------------------------------- rasters
def clip_remote(url: str, bounds_ll, out: Path, name: str) -> Path | None:
    """Read the window of a remote GeoTIFF covering ``bounds_ll`` (lon/lat) into ``out``."""
    if out.exists():
        return out
    t = time.time()
    with rasterio.Env(**GDAL_ENV), rasterio.open("/vsicurl/" + url) as ds:
        b = transform_bounds("EPSG:4326", ds.crs, *bounds_ll, densify_pts=21)
        win = from_bounds(*b, transform=ds.transform).round_offsets().round_lengths()
        win = win.intersection(Window(0, 0, ds.width, ds.height))
        if win.width <= 0 or win.height <= 0:
            return None
        data = ds.read(1, window=win)
        prof = ds.profile.copy()
        prof.update(
            driver="GTiff",
            width=win.width,
            height=win.height,
            transform=ds.window_transform(win),
            compress="deflate",
            tiled=True,
            blockxsize=256,
            blockysize=256,
            BIGTIFF="IF_SAFER",
        )
        prof.pop("photometric", None)
    out.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(out, "w", **prof) as dst:
        dst.write(data, 1)
    log.info("%s: %s px in %.1fs", name, data.shape, time.time() - t)
    record(
        name, url, out, window=[int(win.col_off), int(win.row_off), int(win.width), int(win.height)]
    )
    return out


def fetch_hansen(bounds_ll) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    for layer in ("treecover2000", "lossyear", "datamask"):
        for ns, ew in hansen_tiles(bounds_ll):
            tile = f"{ns}_{ew}"
            p = clip_remote(
                HANSEN.format(layer=layer, tile=tile),
                bounds_ll,
                config.RAW / "hansen" / f"{layer}_{tile}.tif",
                f"hansen_{layer}_{tile}",
            )
            if p:
                out.setdefault(layer, []).append(p)
    return out


def fetch_worldcover(bounds_ll) -> list[Path]:
    paths = []
    for tile in worldcover_tiles(bounds_ll):
        p = clip_remote(
            WORLDCOVER.format(tile=tile),
            bounds_ll,
            config.RAW / "worldcover" / f"worldcover_{tile}.tif",
            f"worldcover_{tile}",
        )
        if p:
            paths.append(p)
    return paths


def fetch_biomass(bounds_ll, year: int = 2024) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    for var in ("AGB", "AGB_SD"):
        for ns, ew in hansen_tiles(bounds_ll):
            tile = f"{ns[-1]}{ns[:-1]}{ew[-1]}{ew[:-1]}"  # e.g. N10E100
            p = clip_remote(
                CCI_AGB.format(year=year, tile=tile, var=var),
                bounds_ll,
                config.RAW / "cci_biomass" / f"{var}_{year}_{tile}.tif",
                f"cci_{var}_{year}_{tile}",
            )
            if p:
                out.setdefault(var, []).append(p)
    return out


def fetch_dem(bounds_ll) -> list[Path]:
    paths = []
    for name in dem_tiles(bounds_ll):
        p = clip_remote(
            COP_DEM.format(name=name), bounds_ll, config.RAW / "dem" / f"{name}.tif", f"dem_{name}"
        )
        if p:
            paths.append(p)
    return paths


def fetch_bii(bounds_ll, year: int = 2020) -> list[Path]:
    """Biodiversity Intactness Index (Impact Observatory/Vizzuality) via Planetary Computer."""
    import planetary_computer as pc
    import pystac_client

    cat = pystac_client.Client.open(PC_STAC, modifier=pc.sign_inplace)
    items = cat.search(
        collections=["io-biodiversity"], bbox=list(bounds_ll), datetime=f"{year}-01-01/{year}-12-31"
    ).item_collection()
    paths = []
    for it in items:
        href = it.assets["data"].href
        p = clip_remote(href, bounds_ll, config.RAW / "bii" / f"{it.id}.tif", f"bii_{it.id}")
        if p:
            paths.append(p)
    if not paths:
        raise RuntimeError("no BII items found")
    return paths


# --------------------------------------------------------------------------- vectors
def fetch_geoboundaries(iso3: str, level: str) -> Path:
    out = config.RAW / "geoboundaries" / f"{iso3}_{level}.geojson"
    if out.exists():
        return out
    meta = requests.get(
        GEOBOUNDARIES.format(iso3=iso3, level=level), timeout=60, headers={"User-Agent": USER_AGENT}
    ).json()
    url = meta["simplifiedGeometryGeoJSON"]
    http_get(url, out)
    record(
        f"geoboundaries_{iso3}_{level}",
        url,
        out,
        source=meta.get("boundarySource"),
        year=meta.get("boundaryYearRepresented"),
    )
    return out


def overpass(query: str, out: Path, name: str, attempts: int = 8) -> Path:
    """Run an Overpass query with mirror rotation and exponential backoff."""
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    for i in range(attempts):
        url = OVERPASS[i % len(OVERPASS)]
        try:
            r = requests.post(
                url, data={"data": query}, timeout=300, headers={"User-Agent": USER_AGENT}
            )
            if r.status_code == 200 and r.text.lstrip().startswith("{"):
                out.write_text(r.text, encoding="utf-8")
                record(name, url, out, query=query)
                return out
            log.warning("overpass %s -> HTTP %s", url, r.status_code)
        except requests.RequestException as e:
            log.warning("overpass %s failed: %s", url, e)
        time.sleep(min(10 * 2**i, 180))
    raise RuntimeError(f"Overpass query {name} failed after {attempts} attempts")


def fetch_osm_core(core: dict) -> Path:
    return overpass(
        f"[out:json][timeout:120];{core['type']}({core['id']});out geom tags;",
        config.RAW / "osm" / "core_area.json",
        "osm_core_area",
    )


def fetch_osm(bounds_ll) -> dict[str, Path]:
    s, w, n, e = bounds_ll[1], bounds_ll[0], bounds_ll[3], bounds_ll[2]
    bbox = f"{s:.5f},{w:.5f},{n:.5f},{e:.5f}"
    d = config.RAW / "osm"
    return {
        "roads": overpass(
            f'[out:json][timeout:180][bbox:{bbox}];way["highway"];out geom tags;',
            d / "roads.json",
            "osm_roads",
        ),
        "places": overpass(
            f'[out:json][timeout:120][bbox:{bbox}];(node["place"];way["place"];);out center tags;',
            d / "places.json",
            "osm_places",
        ),
        "water": overpass(
            f"[out:json][timeout:180][bbox:{bbox}];"
            f'way["waterway"~"^(river|stream|canal)$"];out geom tags;',
            d / "waterways.json",
            "osm_waterways",
        ),
    }


def fetch_gbif(species: list[dict], bbox=(108.5, -4.5, 119.5, 7.5), limit: int = 20000) -> Path:
    """Occurrences for the indicator species on Borneo (open API, no account needed)."""
    out = config.RAW / "gbif" / "occurrences.json"
    if out.exists():
        return out
    res = {}
    for sp in species:
        recs, offset, count = [], 0, None
        while offset < limit:
            r = requests.get(
                GBIF,
                timeout=60,
                headers={"User-Agent": USER_AGENT},
                params={
                    "scientificName": sp["scientific"],
                    "hasCoordinate": "true",
                    "hasGeospatialIssue": "false",
                    "occurrenceStatus": "PRESENT",
                    "decimalLongitude": f"{bbox[0]},{bbox[2]}",
                    "decimalLatitude": f"{bbox[1]},{bbox[3]}",
                    "limit": 300,
                    "offset": offset,
                },
            )
            r.raise_for_status()
            j = r.json()
            count = j["count"]
            recs += [
                {
                    k: o.get(k)
                    for k in (
                        "key",
                        "decimalLatitude",
                        "decimalLongitude",
                        "year",
                        "basisOfRecord",
                        "elevation",
                        "coordinateUncertaintyInMeters",
                        "datasetKey",
                        "countryCode",
                    )
                }
                for o in j["results"]
            ]
            if j["endOfRecords"]:
                break
            offset += 300
        res[sp["id"]] = {"scientific": sp["scientific"], "count": count, "records": recs}
        log.info("gbif %s: %s records (%s fetched)", sp["scientific"], count, len(recs))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res), encoding="utf-8")
    record("gbif_occurrences", GBIF, out, bbox=list(bbox))
    return out


def raster_nbytes(paths) -> int:
    return int(np.sum([Path(p).stat().st_size for p in paths]))
