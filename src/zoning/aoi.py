"""Study-area geometry: core protected area, planning region and analysis grid."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pyproj import Geod, Transformer
from shapely import ops
from shapely.geometry import LineString, MultiPolygon, Polygon, mapping, shape
from shapely.geometry.base import BaseGeometry

from . import config, sources
from .grid import Grid

log = logging.getLogger(__name__)


def osm_polygon(osm_json: Path) -> BaseGeometry:
    """Polygon from an Overpass ``out geom`` response for a closed way or a multipolygon."""
    els = json.loads(osm_json.read_text(encoding="utf-8"))["elements"]
    if not els:
        raise ValueError(f"empty Overpass response: {osm_json}")
    el = els[0]
    if el["type"] == "way":
        return Polygon([(p["lon"], p["lat"]) for p in el["geometry"]])
    lines = [
        LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
        for m in el["members"]
        if m.get("role") == "outer" and "geometry" in m
    ]
    polys = list(ops.polygonize(ops.linemerge(lines)))
    return MultiPolygon(polys) if len(polys) > 1 else polys[0]


def project(geom: BaseGeometry, src: str, dst: str) -> BaseGeometry:
    tr = Transformer.from_crs(src, dst, always_xy=True)
    return ops.transform(tr.transform, geom)


def geodesic_area_ha(geom_ll: BaseGeometry) -> float:
    a, _ = Geod(ellps="WGS84").geometry_area_perimeter(geom_ll)
    return abs(a) / 1e4


def build(force: bool = False) -> dict:
    """Create ``aoi.geojson``, ``core.geojson`` and ``grid.json`` under ``data/interim``."""
    sa = config.load("study_area")
    out_dir = config.INTERIM
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "aoi_meta.json"
    if meta_path.exists() and not force:
        return json.loads(meta_path.read_text(encoding="utf-8"))

    crs = sa["crs"]
    core_ll = osm_polygon(sources.fetch_osm_core(sa["core_area"]["osm"])).buffer(0)
    core = project(core_ll, "EPSG:4326", crs)

    gb = json.loads(
        sources.fetch_geoboundaries(
            sa["clip_country"]["iso3"], sa["clip_country"]["level"]
        ).read_text(encoding="utf-8")
    )
    probe = core_ll.buffer(0.5)
    units = [
        (f["properties"].get("shapeName"), shape(f["geometry"]).buffer(0)) for f in gb["features"]
    ]
    units = [(n, g) for n, g in units if g.intersects(probe)]
    country = project(ops.unary_union([g for _, g in units]), "EPSG:4326", crs)

    region = core.buffer(sa["buffer_m"]).intersection(country)
    core = core.intersection(region)
    region_ll = project(region, crs, "EPSG:4326")
    core_ll = project(core, crs, "EPSG:4326")
    regencies = sorted(n for n, g in units if g.intersects(region_ll))

    grid = Grid.from_bounds(
        region.buffer(sa["context_margin_m"]).bounds,
        sa["analysis_res_m"],
        crs,
        snap=sa["pu_size_m"],
    )
    grid.save(out_dir / "grid.json")

    context = Polygon.from_bounds(*grid.bounds).buffer(2 * grid.res)
    country_ll = project(country.intersection(context), crs, "EPSG:4326")
    for name, g in (("aoi", region_ll), ("core", core_ll), ("country", country_ll)):
        (out_dir / f"{name}.geojson").write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {"type": "Feature", "properties": {"name": name}, "geometry": mapping(g)}
                    ],
                }
            ),
            encoding="utf-8",
        )

    meta = {
        "name": sa["name"],
        "core_label": sa["core_area"]["label"],
        "core_area_ha": round(geodesic_area_ha(core_ll)),
        "region_area_ha": round(geodesic_area_ha(region_ll)),
        "regencies": regencies,
        "bounds_ll": list(region_ll.bounds),
        "context_bounds_ll": list(
            project(Polygon.from_bounds(*grid.bounds), crs, "EPSG:4326").bounds
        ),
        "grid": grid.to_json(),
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log.info(
        "AOI %.0f ha (core %.0f ha), regencies %s",
        meta["region_area_ha"],
        meta["core_area_ha"],
        regencies,
    )
    return meta


def load_geom(name: str, crs: str | None = None) -> BaseGeometry:
    gj = json.loads((config.INTERIM / f"{name}.geojson").read_text(encoding="utf-8"))
    g = shape(gj["features"][0]["geometry"])
    return project(g, "EPSG:4326", crs) if crs else g
