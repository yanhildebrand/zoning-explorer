"""Aggregate 100 m layers to 500 m planning units and assemble the zoning problem inputs."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import aoi, config, layers, species
from .grid import Grid, block_reduce

log = logging.getLogger(__name__)

PU_FILE = config.PROCESSED / "planning_units.parquet"
EDGE_FILE = config.PROCESSED / "edges.parquet"
META_FILE = config.PROCESSED / "problem.json"


@dataclass
class Problem:
    """Inputs for the zoning optimisation (one row per planning unit)."""

    pu: pd.DataFrame  # per-PU attributes, incl. feature amounts and costs
    edges: pd.DataFrame  # i, j, length_km (shared boundaries between PUs)
    features: list[dict]  # id, name, group ('ecosystem'|'species'|'carbon'), kappa
    zones: dict  # zone config
    meta: dict

    @property
    def n(self) -> int:
        return len(self.pu)

    def amounts(self) -> np.ndarray:
        return self.pu[[f["id"] for f in self.features]].to_numpy(dtype=float)

    def kappa(self, compat: str) -> np.ndarray:
        return np.array([f["kappa"][compat] for f in self.features])


def feature_specs(fs: dict) -> list[dict]:
    specs = [
        {"id": e["id"], "name": e["name"], "group": "ecosystem", "kappa": fs["ecosystem_kappa"]}
        for e in fs["ecosystems"]
    ]
    specs += [
        {
            "id": s["id"],
            "name": s["name"],
            "group": "species",
            "kappa": s["kappa"],
            "scientific": s["scientific"],
            "iucn": s["iucn"],
        }
        for s in fs["species"]
    ]
    specs.append(
        {
            "id": "carbon",
            "name": "Above-ground carbon",
            "group": "carbon",
            "kappa": fs["carbon"]["kappa"],
            "unit": "tC",
        }
    )
    return specs


def grid_edges(rows: np.ndarray, cols: np.ndarray, length_km: float) -> pd.DataFrame:
    """Rook-adjacency edges between planning units given their (row, col) positions."""
    index = {(r, c): k for k, (r, c) in enumerate(zip(rows, cols, strict=True))}
    ii, jj = [], []
    for k, (r, c) in enumerate(zip(rows, cols, strict=True)):
        for dr, dc in ((0, 1), (1, 0)):
            j = index.get((r + dr, c + dc))
            if j is not None:
                ii.append(k)
                jj.append(j)
    return pd.DataFrame(
        {
            "i": np.array(ii, dtype="int32"),
            "j": np.array(jj, dtype="int32"),
            "length_km": np.full(len(ii), length_km),
        }
    )


def build(force: bool = False) -> Problem:
    if PU_FILE.exists() and not force:
        return load()
    sa, fs, zc = config.load("study_area"), config.load("features"), config.load("zones")
    meta = aoi.build()
    grid = Grid.from_json(meta["grid"])
    factor = int(sa["pu_size_m"] // grid.res)
    pug = grid.coarsen(factor)
    L = layers.load()
    feats = species.feature_layers(L, fs)
    for k, v in feats.items():  # keep feature rasters for the app / figures
        from .grid import write

        write(layers.LAYER_DIR / f"feat_{k}.tif", v, grid)

    in_aoi = (L["aoi"] > 0).astype("float32")
    ha = grid.cell_area_ha

    def total(a):  # sum over the AOI part of each PU (units x ha)
        return block_reduce(np.nan_to_num(a) * in_aoi * ha, factor, "sum")

    def mean(a):
        num = block_reduce(np.nan_to_num(a) * in_aoi, factor, "sum")
        den = block_reduce(in_aoi * np.isfinite(a), factor, "sum")
        with np.errstate(invalid="ignore", divide="ignore"):
            return num / den

    aoi_frac = block_reduce(in_aoi, factor)
    keep = aoi_frac >= 0.5
    rows, cols = np.nonzero(keep)
    cx, cy = pug.centers()

    def col(a):
        return a[rows, cols]

    df = pd.DataFrame(
        {
            "row": rows.astype("int32"),
            "col": cols.astype("int32"),
            "x": col(cx),
            "y": col(cy),
            "area_ha": col(aoi_frac) * pug.cell_area_ha,
            "core_frac": col(block_reduce(L["core"].astype("float32") * in_aoi, factor))
            / col(aoi_frac),
            "built_frac": col(mean(L["wc_built"])),
            "forest2024": col(mean(L["forest2024"])),
            "loss_2015_2024": col(mean(L["loss_2015_2024"])),
            "elev": col(mean(L["elev"])),
            "slope": col(mean(L["slope"])),
            "travel_time": col(mean(L["travel_time"])),
            "condition": col(mean(L["condition"])),
            "agb": col(mean(L["agb"])),
            "livelihood": col(total(L["livelihood"])),
            "carbon": col(total(L["agc"])),
            "carbon_sd": col(total(L["agb_sd"] * fs["carbon"]["carbon_fraction"])),
        }
    )
    for k, v in feats.items():
        df[k] = col(total(v))

    # zone costs: forgone livelihood opportunity + small management cost (tie-breaker)
    for z, spec in zc["zones"].items():
        df[f"cost_{z}"] = (
            df["livelihood"] * (1 - spec["livelihood_kept"])
            + spec["management_cost"] * df["area_ha"]
        )
    df["lock"] = ""
    df.loc[df["core_frac"] >= 0.5, "lock"] = sa["core_area"]["lock_to_zone"]
    df.loc[
        (df["built_frac"] >= zc["locks"]["built_up_fraction_to_C"]) & (df["lock"] == ""), "lock"
    ] = "C"

    edges = grid_edges(df["row"].to_numpy(), df["col"].to_numpy(), sa["pu_size_m"] / 1000)
    pmeta = {
        "pu_grid": pug.to_json(),
        "n_pu": len(df),
        "n_edges": len(edges),
        "features": feature_specs(fs),
        "totals": {f["id"]: float(df[f["id"]].sum()) for f in feature_specs(fs)},
        "livelihood_total": float(df["livelihood"].sum()),
        "locks": df["lock"].value_counts().to_dict(),
    }
    PU_FILE.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(PU_FILE, index=False)
    edges.to_parquet(EDGE_FILE, index=False)
    META_FILE.write_text(json.dumps(pmeta, indent=2), encoding="utf-8")
    log.info("%d planning units, %d edges, locks %s", len(df), len(edges), pmeta["locks"])
    return load()


def load(path: Path = config.PROCESSED) -> Problem:
    meta = json.loads((path / META_FILE.name).read_text(encoding="utf-8"))
    return Problem(
        pu=pd.read_parquet(path / PU_FILE.name),
        edges=pd.read_parquet(path / EDGE_FILE.name),
        features=meta["features"],
        zones=config.load("zones"),
        meta=meta,
    )
