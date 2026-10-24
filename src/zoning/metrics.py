"""Scenario summary metrics."""

from __future__ import annotations

import numpy as np
from scipy import ndimage

from .problem import Problem
from .solver import ZONE_CODES, Scenario, Solution

P, A, C = ZONE_CODES["P"], ZONE_CODES["A"], ZONE_CODES["C"]


def zone_raster(prob: Problem, zone: np.ndarray, fill: int = 255) -> np.ndarray:
    g = prob.meta["pu_grid"]
    r = np.full((g["height"], g["width"]), fill, dtype="uint8")
    r[prob.pu["row"].to_numpy(), prob.pu["col"].to_numpy()] = zone
    return r


def secured_amounts(prob: Problem, zone: np.ndarray, compat: str) -> np.ndarray:
    a = prob.amounts()
    return a[zone == P].sum(axis=0) + prob.kappa(compat) * a[zone == A].sum(axis=0)


def connectivity(prob: Problem, zone: np.ndarray) -> dict:
    """Structural connectivity of the secured network (P and A) on the PU grid (rook)."""
    r = zone_raster(prob, zone)
    out = {}
    for name, mask in (("secured", (r == P) | (r == A)), ("protected", r == P)):
        lab, n = ndimage.label(mask)
        sizes = np.bincount(lab.ravel())[1:] if n else np.array([0])
        out[f"{name}_patches"] = int(n)
        out[f"{name}_largest_patch_share"] = float(sizes.max() / max(sizes.sum(), 1))
    e = prob.edges
    i, j = e["i"].to_numpy(), e["j"].to_numpy()
    s = (zone == P) | (zone == A)
    out["secured_edge_km"] = float((e["length_km"].to_numpy() * (s[i] != s[j])).sum())
    out["protected_edge_km"] = float(
        (e["length_km"].to_numpy() * ((zone[i] == P) != (zone[j] == P))).sum()
    )
    return out


def evaluate(prob: Problem, sc: Scenario, sol: Solution) -> dict:
    zone = sol.zone
    pu = prob.pu
    total = prob.amounts().sum(axis=0)
    sec = secured_amounts(prob, zone, sc.compat)
    share = sec / total
    tshare = sol.targets / total
    ids = [f["id"] for f in prob.features]
    bio = np.array([f["group"] != "carbon" for f in prob.features])
    kept = {ZONE_CODES[z]: spec["livelihood_kept"] for z, spec in prob.zones["zones"].items()}
    keep = np.vectorize(kept.get)(zone)
    m = {
        "id": sc.id,
        "biodiversity_target": sc.biodiversity_target,
        "carbon_target": sc.carbon_target,
        "compat": sc.compat,
        "connectivity": sc.connectivity,
        "status": sol.status,
        "objective": sol.objective,
        "gap": sol.gap,
        "runtime_s": round(sol.runtime_s, 2),
        "targets_capped": int(sol.capped.sum()),
        "area_P_ha": float(pu["area_ha"][zone == P].sum()),
        "area_A_ha": float(pu["area_ha"][zone == A].sum()),
        "area_C_ha": float(pu["area_ha"][zone == C].sum()),
        "biodiversity_secured_mean": float(share[bio].mean()),
        "biodiversity_secured_min": float(share[bio].min()),
        "target_attainment_min": float(
            np.min(np.minimum(sec / np.maximum(sol.targets, 1e-9), 1.0))
        ),
        "carbon_secured_tC": float(sec[~bio][0]),
        "carbon_secured_share": float(share[~bio][0]),
        "livelihood_retained_share": float(
            (pu["livelihood"] * keep).sum() / pu["livelihood"].sum()
        ),
        **connectivity(prob, zone),
    }
    m.update({f"secured_{k}": float(v) for k, v in zip(ids, share, strict=True)})
    m.update({f"target_{k}": float(v) for k, v in zip(ids, tshare, strict=True)})
    return m
