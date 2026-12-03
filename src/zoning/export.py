"""Export compact, static data for the web explorer (``app/data``)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
from PIL import Image
from shapely.geometry import mapping

from . import aoi, config, layers, problem, scenarios
from .aoi import project
from .grid import Grid

log = logging.getLogger(__name__)
matplotlib.use("Agg")

ZONE_ORDER = ["C", "A", "P"]  # codes 0, 1, 2 (see solver.ZONE_CODES)


def corners_ll(g: Grid) -> list[list[float]]:
    """Image corners [TL, TR, BR, BL] as lon/lat for a MapLibre image source."""
    left, bottom, right, top = g.bounds
    from pyproj import Transformer

    tr = Transformer.from_crs(g.crs, "EPSG:4326", always_xy=True)
    return [
        list(map(lambda v: round(v, 6), tr.transform(x, y)))
        for x, y in ((left, top), (right, top), (right, bottom), (left, bottom))
    ]


def pack2(z: np.ndarray) -> bytes:
    """Pack values 0..3 four to a byte (little end first)."""
    z = np.asarray(z, dtype=np.uint8)
    pad = (-len(z)) % 4
    z = np.concatenate([z, np.zeros(pad, dtype=np.uint8)]).reshape(-1, 4)
    return (z[:, 0] | (z[:, 1] << 2) | (z[:, 2] << 4) | (z[:, 3] << 6)).astype(np.uint8).tobytes()


def colorize(
    a: np.ndarray, mask: np.ndarray, cmap: str, vmin: float, vmax: float, alpha: float = 1.0
) -> np.ndarray:
    cm = matplotlib.colormaps[cmap]
    v = np.clip((np.nan_to_num(a, nan=vmin) - vmin) / (vmax - vmin), 0, 1)
    rgba = (cm(v) * 255).astype(np.uint8)
    rgba[..., 3] = np.where(mask & np.isfinite(a), int(alpha * 255), 0)
    return rgba


def legend_stops(cmap: str, vmin: float, vmax: float, n: int = 6) -> list[list]:
    cm = matplotlib.colormaps[cmap]
    return [
        [round(vmin + (vmax - vmin) * t, 3), matplotlib.colors.to_hex(cm(t))]
        for t in np.linspace(0, 1, n)
    ]


def hillshade(elev: np.ndarray, res: float, az: float = 315, alt: float = 45) -> np.ndarray:
    gy, gx = np.gradient(elev, res)
    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    az, alt = np.deg2rad(az), np.deg2rad(alt)
    hs = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    return np.clip(hs, 0, 1)


def forest_change_rgba(L: dict, mask: np.ndarray) -> np.ndarray:
    """Dominant class per cell: forest 2024 / lost 2001-14 / lost 2015-24 / non-forest 2000."""
    f24 = np.nan_to_num(L["forest2024"])
    old = np.nan_to_num(L["loss_2001_2024"] - L["loss_2015_2024"])
    new = np.nan_to_num(L["loss_2015_2024"])
    non = np.clip(1 - np.nan_to_num(L["forest2000"]), 0, 1)
    stack = np.stack([f24, old, new, non])
    cls = stack.argmax(axis=0)
    cols = np.array([[34, 110, 52], [240, 160, 60], [214, 39, 40], [230, 220, 190]], np.uint8)
    rgba = np.zeros((*cls.shape, 4), np.uint8)
    rgba[..., :3] = cols[cls]
    rgba[..., 3] = np.where(mask, 255, 0)
    return rgba


def _save_png(rgba: np.ndarray, path: Path, colors: int = 64) -> None:
    """Save as a palette PNG (continuous ramps quantised to ``colors`` levels, alpha kept)."""
    img = Image.fromarray(rgba, "RGBA")
    if len(np.unique(rgba.reshape(-1, 4), axis=0)) > colors:
        img = img.quantize(colors=colors, method=Image.Quantize.FASTOCTREE)
    img.save(path, optimize=True)


def _geojson(geom, path: Path, props=None, precision: int = 5) -> None:
    def rnd(o):
        if isinstance(o, float):
            return round(o, precision)
        if isinstance(o, list | tuple):
            return [rnd(v) for v in o]
        if isinstance(o, dict):
            return {k: rnd(v) for k, v in o.items()}
        return o

    fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": props or {}, "geometry": rnd(mapping(geom))}
        ],
    }
    path.write_text(json.dumps(fc, separators=(",", ":")), encoding="utf-8")


def _osm_overlays(out: Path, grid: Grid, aoi_geom) -> None:
    """Roads and settlements inside the planning region (simplified)."""
    roads = []
    for line, hw in layers.osm_lines(config.RAW / "osm" / "roads.json", grid.crs, "highway"):
        if hw in {"footway", "steps", "cycleway", "service"}:
            continue
        clipped = line.intersection(aoi_geom.buffer(2000))
        if clipped.is_empty:
            continue
        g = project(clipped.simplify(20), grid.crs, "EPSG:4326")
        roads.append(
            {
                "type": "Feature",
                "properties": {"highway": hw},
                "geometry": json.loads(json.dumps(mapping(g))),
            }
        )
    places = []
    for pt, tags in layers.osm_points(
        config.RAW / "osm" / "places.json", grid.crs, {"town", "village", "hamlet"}
    ):
        if pt.within(aoi_geom.buffer(2000)):
            g = project(pt, grid.crs, "EPSG:4326")
            places.append(
                {
                    "type": "Feature",
                    "properties": {"name": tags.get("name", ""), "place": tags["place"]},
                    "geometry": {"type": "Point", "coordinates": [round(g.x, 5), round(g.y, 5)]},
                }
            )

    def rnd(c):
        return [rnd(v) for v in c] if isinstance(c[0], list | tuple) else [round(v, 5) for v in c]

    for f in roads:
        f["geometry"]["coordinates"] = rnd(f["geometry"]["coordinates"])
    for name, feats in (("roads", roads), ("places", places)):
        (out / f"{name}.geojson").write_text(
            json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")),
            encoding="utf-8",
        )


def build(force: bool = False) -> None:
    out = config.APP_DATA
    out.mkdir(parents=True, exist_ok=True)
    prob = problem.load()
    meta_aoi = aoi.build()
    grid = Grid.from_json(meta_aoi["grid"])
    pug = Grid.from_json(prob.meta["pu_grid"])
    summary = pd.read_csv(scenarios.SUMMARY)
    zones = pd.read_parquet(scenarios.ZONES)
    run_info = json.loads(scenarios.RUN_INFO.read_text(encoding="utf-8"))
    fs, zc, sc_cfg = config.load("features"), config.load("zones"), config.load("scenarios")

    # --- zonings: 2-bit packed, one block per scenario in summary order
    ids = summary["id"].tolist()
    blob = b"".join(pack2(zones[i].to_numpy()) for i in ids)
    (out / "zones.bin").write_bytes(blob)
    pu = prob.pu
    idx = (pu["row"].to_numpy() * pug.width + pu["col"].to_numpy()).astype("uint32")
    (out / "pu_index.bin").write_bytes(idx.tobytes())

    # --- per-PU attributes for the popup (columnar, rounded)
    attrs = {
        "area_ha": pu["area_ha"].astype(float).round(1).tolist(),
        "forest2024": pu["forest2024"].astype(float).round(2).tolist(),
        "carbon_tC_ha": (pu["carbon"] / pu["area_ha"]).round(0).astype(int).tolist(),
        "livelihood": (pu["livelihood"] / pu["area_ha"]).astype(float).round(2).tolist(),
        "travel_time_h": pu["travel_time"].astype(float).round(1).tolist(),
        "elev": pu["elev"].round(0).astype(int).tolist(),
        "lock": pu["lock"].tolist(),
    }
    (out / "pu_attrs.json").write_text(json.dumps(attrs, separators=(",", ":")), encoding="utf-8")

    # --- scenario table (rounded) and app metadata
    keep_cols = [c for c in summary.columns if c not in ("status", "objective")]
    recs = json.loads(summary[keep_cols].round(6).to_json(orient="records"))  # rounded on display
    (out / "scenarios.json").write_text(json.dumps(recs, separators=(",", ":")), encoding="utf-8")

    # --- raster layers (100 m grid, transparent outside the planning region)
    L = layers.load()
    mask = L["aoi"] > 0
    lay = []

    def add(key, title, rgba, legend, group="Context", unit="", note=""):
        _save_png(rgba, out / f"layer_{key}.png")
        lay.append(
            {
                "id": key,
                "title": title,
                "group": group,
                "legend": legend,
                "unit": unit,
                "note": note,
            }
        )

    hs = hillshade(L["elev"], grid.res)
    terrain = colorize(L["elev"], mask, "gist_earth", 0, 1700)
    terrain[..., :3] = (terrain[..., :3] * (0.45 + 0.55 * hs[..., None])).astype(np.uint8)
    add(
        "terrain",
        "Terrain (Copernicus DEM)",
        terrain,
        legend_stops("gist_earth", 0, 1700),
        unit="m",
    )
    add(
        "forest_change",
        "Forest change (Hansen GFC 2000-2024)",
        forest_change_rgba(L, mask),
        [
            ["Forest 2024", "#226e34"],
            ["Lost 2001-14", "#f0a03c"],
            ["Lost 2015-24", "#d62728"],
            ["Non-forest 2000", "#e6dcbe"],
        ],
        note="categorical",
    )
    add(
        "carbon",
        "Above-ground carbon (ESA CCI Biomass 2024)",
        colorize(L["agc"], mask, "YlGn", 0, 200),
        legend_stops("YlGn", 0, 200),
        unit="tC/ha",
    )
    add(
        "condition",
        "Habitat condition (forest x connectivity x BII)",
        colorize(L["condition"], mask, "viridis", 0, 1),
        legend_stops("viridis", 0, 1),
    )
    add(
        "connectivity",
        "Structural connectivity (forest within 2 km)",
        colorize(L["connectivity"], mask, "cividis", 0, 1),
        legend_stops("cividis", 0, 1),
    )
    add(
        "travel_time",
        "Travel time from settlements",
        colorize(L["travel_time"], mask, "magma_r", 0, 8),
        legend_stops("magma_r", 0, 8),
        unit="h",
    )
    add(
        "livelihood",
        "Livelihood opportunity index",
        colorize(L["livelihood"], mask, "YlOrBr", 0, 0.8),
        legend_stops("YlOrBr", 0, 0.8),
    )
    for f in prob.features:
        if f["group"] == "carbon":
            continue
        a = layers.read(layers.LAYER_DIR / f"feat_{f['id']}.tif")
        add(
            f"feat_{f['id']}",
            f["name"] + (f" ({f['scientific']})" if "scientific" in f else ""),
            colorize(a, mask, "PuBuGn", 0, 1),
            legend_stops("PuBuGn", 0, 1),
            group="Biodiversity features",
        )

    # --- vector overlays
    _geojson(aoi.load_geom("aoi"), out / "aoi.geojson", {"name": "Planning region"})
    _geojson(aoi.load_geom("core"), out / "core.geojson", {"name": meta_aoi["core_label"]})
    _osm_overlays(out, grid, aoi.load_geom("aoi", grid.crs))

    pmeta = json.loads((config.PROCESSED / "problem.json").read_text(encoding="utf-8"))
    baseline = {}
    zone0 = np.where(pu["lock"] == "P", 2, 0).astype("uint8")
    from . import metrics

    base_sec = metrics.secured_amounts(prob, zone0, "central") / prob.amounts().sum(axis=0)
    for f, v in zip(prob.features, base_sec, strict=True):
        baseline[f["id"]] = round(float(v), 6)
    kept = {z: s["livelihood_kept"] for z, s in zc["zones"].items()}
    base_liv = float(
        (pu["livelihood"] * np.where(pu["lock"] == "P", kept["P"], 1.0)).sum()
        / pu["livelihood"].sum()
    )

    meta = {
        "title": "Gunung Nyiut zoning explorer",
        "study_area": {
            k: meta_aoi[k]
            for k in (
                "name",
                "core_label",
                "core_area_ha",
                "region_area_ha",
                "regencies",
                "bounds_ll",
            )
        },
        "pu": {
            "width": pug.width,
            "height": pug.height,
            "n": int(prob.n),
            "size_m": pug.res,
            "corners": corners_ll(pug),
        },
        "raster_corners": corners_ll(grid),
        "zones": [
            {
                "code": k,
                "id": z,
                **{
                    kk: zc["zones"][z][kk]
                    for kk in ("name", "description", "color", "livelihood_kept")
                },
            }
            for k, z in enumerate(ZONE_ORDER)
        ],
        "features": [
            {
                **{k: f[k] for k in ("id", "name", "group")},
                **({"scientific": f["scientific"], "iucn": f["iucn"]} if "scientific" in f else {}),
                "kappa": f["kappa"],
                "total": round(pmeta["totals"][f["id"]], 1),
            }
            for f in prob.features
        ],
        "axes": {
            "biodiversity_target": sc_cfg["biodiversity_target"],
            "carbon_target": sc_cfg["carbon_target"],
            "compat": sc_cfg["agroforestry_compatibility"],
            "connectivity": list(sc_cfg["connectivity"].values()),
        },
        "scenario_order": ids,
        "baseline": {"features": baseline, "livelihood_retained_share": round(base_liv, 6)},
        "layers": lay,
        "run": run_info,
        "livelihood_total": round(pmeta["livelihood_total"], 1),
        "species_settings": fs["settings"],
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    log.info(
        "app data written to %s (%.1f MB)", out, sum(p.stat().st_size for p in out.iterdir()) / 1e6
    )
