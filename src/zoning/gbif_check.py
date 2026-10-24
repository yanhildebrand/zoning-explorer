"""Plausibility check of the indicator-species habitat rules against GBIF occurrences.

GBIF records for these species are sparse and spatially biased (most come from Sabah and
Sarawak), so they cannot calibrate the models. They are used only to check that each species
is recorded in western Borneo and that reported elevations fall inside the modelled range.
"""

from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd
from pyproj import Geod

from . import aoi, config

log = logging.getLogger(__name__)
OUT = config.RESULTS / "gbif_check.csv"


def run() -> pd.DataFrame:
    occ = json.loads((config.RAW / "gbif" / "occurrences.json").read_text(encoding="utf-8"))
    fs = config.load("features")
    centre = aoi.load_geom("aoi").centroid
    geod = Geod(ellps="WGS84")
    rows = []
    for sp in fs["species"]:
        rec = pd.DataFrame(occ[sp["id"]]["records"])
        n = len(rec)
        if n:
            lon, lat = rec["decimalLongitude"].to_numpy(), rec["decimalLatitude"].to_numpy()
            _, _, d = geod.inv(np.full(n, centre.x), np.full(n, centre.y), lon, lat)
            dist_km = d / 1000
            west = rec["decimalLongitude"] < 113.0
            elev = pd.to_numeric(rec.get("elevation"), errors="coerce")
            in_range = elev <= sp["elev_max"] + fs["settings"]["elevation_soft_margin_m"]
        else:
            dist_km, west, elev, in_range = (
                np.array([]),
                pd.Series(dtype=bool),
                pd.Series(dtype=float),
                pd.Series(dtype=bool),
            )
        rows.append(
            {
                "species": sp["name"],
                "scientific": sp["scientific"],
                "iucn": sp["iucn"],
                "gbif_records_borneo": occ[sp["id"]]["count"],
                "records_fetched": n,
                "records_west_of_113E": int(west.sum()),
                "records_within_100km": int((dist_km <= 100).sum()),
                "nearest_record_km": round(float(dist_km.min()), 1) if n else None,
                "records_with_elevation": int(elev.notna().sum()),
                "share_elev_within_model": round(float(in_range[elev.notna()].mean()), 2)
                if elev.notna().any()
                else None,
                "model_elev_max_m": sp["elev_max"],
            }
        )
    df = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    log.info("GBIF check:\n%s", df.to_string(index=False))
    return df
