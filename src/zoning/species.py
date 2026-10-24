"""Biodiversity feature layers: forest ecosystem types and indicator-species habitat.

See ``config/features.yaml`` for the model and its (placeholder) parameters.
"""

from __future__ import annotations

import numpy as np


def elevation_suitability(elev: np.ndarray, lo: float, hi: float, margin: float) -> np.ndarray:
    """1 inside [lo, hi], declining linearly to 0 over ``margin`` metres outside it."""
    below = np.clip((elev - (lo - margin)) / margin, 0, 1) if margin > 0 else (elev >= lo)
    above = np.clip(((hi + margin) - elev) / margin, 0, 1) if margin > 0 else (elev <= hi)
    return (below * above).astype("float32")


def hunting_factor(travel_time_h: np.ndarray, sensitivity: float, tau_h: float) -> np.ndarray:
    """Multiplicative reduction of habitat value near settlements (1 = no hunting pressure)."""
    tt = np.nan_to_num(travel_time_h, nan=np.inf)
    return (1.0 - sensitivity * np.exp(-tt / tau_h)).astype("float32")


def species_habitat(L: dict[str, np.ndarray], sp: dict, settings: dict) -> np.ndarray:
    """Per-cell habitat suitability (0-1) for one species."""
    f = np.nan_to_num(L["forest2024"])
    s = np.clip(np.nan_to_num(L["agb"]) / settings["agb_ref"], 0, 1)
    mosaic = np.clip(np.nan_to_num(L["wc_crop"] + L["wc_grass"] + L["wc_shrub"]), 0, 1)
    w = sp["forest_structure_weight"]
    habitat = f * (1 - w + w * s) + mosaic * sp["mosaic_suitability"]
    elev = elevation_suitability(
        np.nan_to_num(L["elev"]),
        sp.get("elev_min", -100),
        sp["elev_max"],
        settings["elevation_soft_margin_m"],
    )
    conn = np.nan_to_num(L["connectivity"]) ** sp["connectivity_exponent"]
    hunt = hunting_factor(L["travel_time"], sp["hunting_sensitivity"], settings["hunting_tau_h"])
    return np.clip(habitat * elev * conn * hunt, 0, 1).astype("float32")


def ecosystem_extent(L: dict[str, np.ndarray], eco: dict) -> np.ndarray:
    """Condition-weighted extent of a forest ecosystem type (0-1 per cell)."""
    cond = np.nan_to_num(L["condition"])
    if "riparian_m" in eco:
        return (cond * (np.nan_to_num(L["river_dist"], nan=1e9) <= eco["riparian_m"])).astype(
            "float32"
        )
    lo, hi = eco["elev"]
    elev = np.nan_to_num(L["elev"])
    return (cond * ((elev >= lo) & (elev < hi))).astype("float32")


def feature_layers(L: dict[str, np.ndarray], fs: dict) -> dict[str, np.ndarray]:
    out = {e["id"]: ecosystem_extent(L, e) for e in fs["ecosystems"]}
    for sp in fs["species"]:
        out[sp["id"]] = species_habitat(L, sp, fs["settings"])
    return out
