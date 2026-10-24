"""Harmonise raw downloads onto the 100 m analysis grid and derive planning layers."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
from rasterio import features as rfeatures
from rasterio.warp import Resampling
from scipy import ndimage, signal
from shapely.geometry import LineString, Point

from . import accessibility, aoi, config, hydrology
from .grid import Grid, block_reduce, read, warp_into, write

log = logging.getLogger(__name__)

LAYER_DIR = config.INTERIM / "layers"

WORLDCOVER = {
    10: "tree",
    20: "shrub",
    30: "grass",
    40: "crop",
    50: "built",
    60: "bare",
    80: "water",
    90: "wetland",
    95: "mangrove",
}


def _raw(sub: str, pattern: str = "*.tif") -> list[Path]:
    return sorted((config.RAW / sub).glob(pattern))


def _fine(grid: Grid, res: float) -> Grid:
    f = int(round(grid.res / res))
    return Grid(grid.crs, grid.x0, grid.y0, grid.res / f, grid.width * f, grid.height * f)


def disk(radius_cells: int) -> np.ndarray:
    y, x = np.ogrid[-radius_cells : radius_cells + 1, -radius_cells : radius_cells + 1]
    return (x * x + y * y <= radius_cells * radius_cells).astype("float32")


def focal_mean(a: np.ndarray, kernel: np.ndarray, valid: np.ndarray | None = None) -> np.ndarray:
    """Moving-window mean that ignores cells outside ``valid`` (no edge shrinkage)."""
    valid = np.isfinite(a) if valid is None else valid & np.isfinite(a)
    num = signal.fftconvolve(np.where(valid, a, 0.0), kernel, mode="same")
    den = signal.fftconvolve(valid.astype("float32"), kernel, mode="same")
    with np.errstate(invalid="ignore", divide="ignore"):
        out = num / den
    return np.clip(np.where(den > 0.5, out, np.nan), 0, None).astype("float32")


def slope_deg(dem: np.ndarray, res: float) -> np.ndarray:
    gy, gx = np.gradient(dem, res)
    return np.degrees(np.arctan(np.hypot(gx, gy))).astype("float32")


def osm_lines(path: Path, crs: str, key: str):
    from .aoi import project

    els = json.loads(path.read_text(encoding="utf-8"))["elements"]
    for e in els:
        if "geometry" not in e or len(e["geometry"]) < 2:
            continue
        line = LineString([(p["lon"], p["lat"]) for p in e["geometry"]])
        yield project(line, "EPSG:4326", crs), e.get("tags", {}).get(key)


def osm_points(path: Path, crs: str, keep: set[str]):
    from .aoi import project

    for e in json.loads(path.read_text(encoding="utf-8"))["elements"]:
        tags = e.get("tags", {})
        if tags.get("place") not in keep:
            continue
        c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
        if c["lat"] is None:
            continue
        yield project(Point(c["lon"], c["lat"]), "EPSG:4326", crs), tags


def rasterize(shapes, grid: Grid, fill=0, dtype="float32", all_touched=True, merge="max"):
    shapes = list(shapes)
    if not shapes:
        return np.full(grid.shape, fill, dtype=dtype)
    if merge == "max":  # burn in ascending value order so the largest value wins
        shapes = sorted(shapes, key=lambda s: s[1])
    return rfeatures.rasterize(
        shapes,
        out_shape=grid.shape,
        transform=grid.transform,
        fill=fill,
        dtype=dtype,
        all_touched=all_touched,
    )


def build(force: bool = False) -> dict[str, Path]:
    meta = aoi.build()
    grid = Grid.from_json(meta["grid"])
    LAYER_DIR.mkdir(parents=True, exist_ok=True)
    done = LAYER_DIR / "_done.json"
    if done.exists() and not force:
        return {p.stem: p for p in LAYER_DIR.glob("*.tif")}
    fs = config.load("features")
    L: dict[str, np.ndarray] = {}

    # --- masks
    L["aoi"] = rasterize(
        [(aoi.load_geom("aoi", grid.crs), 1)], grid, dtype="uint8", all_touched=False
    )
    L["core"] = rasterize(
        [(aoi.load_geom("core", grid.crs), 1)], grid, dtype="uint8", all_touched=False
    )
    L["country"] = rasterize(
        [(aoi.load_geom("country", grid.crs), 1)], grid, dtype="uint8", all_touched=False
    )

    # --- ESA WorldCover 10 m -> class fractions at 100 m
    g10 = _fine(grid, 10)
    wc = warp_into(_raw("worldcover"), g10, Resampling.nearest, dtype="uint8", fill=0)
    f = int(grid.res // 10)
    for code, name in WORLDCOVER.items():
        L[f"wc_{name}"] = block_reduce((wc == code).astype("float32"), f)
    del wc

    # --- Hansen GFC 30 m -> forest fractions at 100 m (via a 25 m grid)
    g25 = _fine(grid, 25)
    tc = warp_into(_raw("hansen", "treecover2000_*.tif"), g25, Resampling.nearest, dtype="float32")
    ly = warp_into(_raw("hansen", "lossyear_*.tif"), g25, Resampling.nearest, dtype="float32")
    f2000 = (tc >= 30).astype("float32")
    loss = (ly >= 1) & (ly <= 24)
    f = int(grid.res // 25)
    L["treecover2000"] = block_reduce(np.nan_to_num(tc), f)
    L["forest2000"] = block_reduce(f2000, f)
    L["forest2024"] = block_reduce(f2000 * ~loss, f)
    L["loss_2001_2024"] = block_reduce(f2000 * loss, f)
    L["loss_2015_2024"] = block_reduce(f2000 * ((ly >= 15) & (ly <= 24)), f)
    lossyear = np.where(loss, ly, 0).astype("float32")
    L["lossyear_latest"] = block_reduce(lossyear, f, "max")
    del tc, ly, f2000, loss, lossyear

    # --- Copernicus DEM 30 m -> elevation & slope (slope computed at 25 m)
    dem25 = warp_into(_raw("dem"), g25, Resampling.bilinear)
    L["slope"] = block_reduce(slope_deg(dem25, g25.res), f)
    L["elev"] = block_reduce(dem25, f)
    del dem25

    # --- ESA CCI Biomass v7 (2024) 100 m
    L["agb"] = warp_into(_raw("cci_biomass", "AGB_2024_*.tif"), grid, Resampling.average)
    L["agb_sd"] = warp_into(_raw("cci_biomass", "AGB_SD_2024_*.tif"), grid, Resampling.average)
    L["agc"] = L["agb"] * fs["carbon"]["carbon_fraction"]

    # --- Biodiversity Intactness Index 2020
    L["bii"] = warp_into(_raw("bii"), grid, Resampling.bilinear)

    # --- OSM: roads (speed), rivers, settlements
    osm = config.RAW / "osm"
    roads = [
        (ln, accessibility.ROAD_KMH.get(h, accessibility.DEFAULT_ROAD_KMH))
        for ln, h in osm_lines(osm / "roads.json", grid.crs, "highway")
    ]
    L["road_kmh"] = rasterize(roads, grid)
    rivers = [(ln, 1) for ln, _ in osm_lines(osm / "waterways.json", grid.crs, "waterway")]
    min_cells = int(fs["settings"]["stream_min_km2"] * 1e6 / grid.res**2)
    L["stream"] = hydrology.streams(L["elev"], min_cells).astype("uint8")
    river = (L["stream"] > 0) | (rasterize(rivers, grid, dtype="uint8") > 0) | (L["wc_water"] > 0.3)
    L["river_dist"] = ndimage.distance_transform_edt(~river, sampling=grid.res).astype("float32")
    places = list(
        osm_points(
            osm / "places.json",
            grid.crs,
            {"city", "town", "village", "hamlet", "isolated_dwelling", "neighbourhood", "locality"},
        )
    )
    place_r = rasterize(
        [(p.buffer(grid.res / 2), 1) for p, t in places if t.get("place") != "locality"],
        grid,
        dtype="uint8",
    )

    # --- accessibility: travel time from settlements on the Indonesian side
    indo = L["country"] > 0
    settle = indo & ((L["wc_built"] >= 0.15) | (place_r > 0))
    speed = accessibility.speed_surface(L["slope"], L["road_kmh"], L["wc_water"], indo)
    L["settlement"] = settle.astype("uint8")
    L["travel_time"] = accessibility.travel_time_h(speed, settle, grid.res)

    # --- structural connectivity & condition
    radius = int(fs["settings"]["connectivity_radius_m"] / grid.res)
    L["connectivity"] = focal_mean(L["forest2024"], disk(radius))
    in_forest = (L["aoi"] > 0) & (L["forest2024"] > 0.8)
    bii_ref = float(np.nanpercentile(L["bii"][in_forest], 99)) if in_forest.any() else 1.0
    L["condition"] = np.clip(
        L["forest2024"] * np.sqrt(L["connectivity"]) * np.clip(L["bii"] / bii_ref, 0, 1), 0, 1
    )

    # --- livelihood opportunity (0-1 per ha)
    lv = fs["livelihood"]
    s_slope = np.clip(
        (lv["slope_zero_deg"] - L["slope"]) / (lv["slope_zero_deg"] - lv["slope_full_deg"]), 0, 1
    )
    s_elev = np.clip(
        (lv["elev_zero_m"] - L["elev"]) / (lv["elev_zero_m"] - lv["elev_full_m"]), 0, 1
    )
    access = np.exp(-np.nan_to_num(L["travel_time"], nan=99) / lv["access_tau_h"])
    cu = lv["current_use"]
    open_frac = L["wc_crop"] + L["wc_grass"] + L["wc_shrub"] + L["wc_bare"]
    low_bio = np.nan_to_num(L["agb"]) < cu["low_biomass_threshold"]
    tree_mult = np.where(low_bio, cu["low_biomass_tree"], cu["high_biomass_tree"])
    use = open_frac * cu["open"] + L["wc_tree"] * tree_mult
    L["livelihood"] = (s_slope * s_elev * access * use * indo).astype("float32")

    for name, a in L.items():
        a = np.asarray(a)
        write(
            LAYER_DIR / f"{name}.tif", a.astype("uint8" if a.dtype == np.uint8 else "float32"), grid
        )
    stats = {
        k: {
            "min": float(np.nanmin(v)),
            "max": float(np.nanmax(v)),
            "mean_aoi": float(np.nanmean(np.where(L["aoi"] > 0, v, np.nan))),
        }
        for k, v in L.items()
    }
    stats["_bii_ref"] = bii_ref
    stats["_n_settlement_cells"] = int(settle.sum())
    stats["_n_places"] = len(places)
    done.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    log.info("layers written: %s", ", ".join(sorted(L)))
    return {p.stem: p for p in LAYER_DIR.glob("*.tif")}


def load(names: list[str] | None = None) -> dict[str, np.ndarray]:
    paths = sorted(LAYER_DIR.glob("*.tif"))
    return {p.stem: read(p) for p in paths if names is None or p.stem in names}
