"""Cross-check the Python/HiGHS solver against prioritizr (R) on the same problems.

Scenarios without the boundary penalty are compared, because prioritizr's zone boundary
penalty is formulated differently from the buffer-weighted edge penalty used here. The R side
(`R/prioritizr_crosscheck.R`) needs R with prioritizr, highs and tibble. Rscript is found via
``ZX_RSCRIPT``, ``config/local.yaml`` (``rscript:``, ``r_libs:``; not committed) or PATH.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess

import numpy as np
import pandas as pd
import yaml

from . import config, problem, scenarios, solver
from .solver import ZONE_CODES

log = logging.getLogger(__name__)

SCENARIOS = [
    "b30_c30_central_k00",
    "b40_c75_low_k00",
    "b50_c60_central_k00",
    "b60_c45_high_k00",
    "b70_c60_central_k00",
    "b70_c90_low_k00",
]
OUT = config.RESULTS / "prioritizr_crosscheck.csv"
GAP = 0.001


def _local() -> dict:
    p = config.CONFIG_DIR / "local.yaml"
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def rscript() -> tuple[str, dict]:
    local = _local()
    exe = os.environ.get("ZX_RSCRIPT") or local.get("rscript") or shutil.which("Rscript")
    if not exe:
        raise RuntimeError("Rscript not found: set ZX_RSCRIPT or config/local.yaml `rscript:`")
    env = os.environ.copy()
    if local.get("r_libs"):
        env["R_LIBS_USER"] = str(local["r_libs"])
    return exe, env


def export(prob: problem.Problem, scs: list[solver.Scenario], out_dir) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    ids = [f["id"] for f in prob.features]
    # rescale large features (carbon, tC -> ktC) to keep prioritizr's presolve checks happy;
    # feature scaling does not change the optimisation problem
    totals = prob.amounts().sum(axis=0)
    scale = 10.0 ** -np.maximum(0, np.ceil(np.log10(totals)) - 5)
    pu = prob.pu[["cost_P", "cost_A", "lock", *ids]].copy()
    pu[ids] = pu[ids].to_numpy() * scale
    pu.to_csv(out_dir / "pu.csv", index=False, float_format="%.10g")
    pd.DataFrame(
        [{"id": f["id"], **{f"kappa_{k}": v for k, v in f["kappa"].items()}} for f in prob.features]
    ).to_csv(out_dir / "features.csv", index=False)
    pd.DataFrame([{"id": s.id, "compat": s.compat} for s in scs]).to_csv(
        out_dir / "scenarios.csv", index=False
    )
    rows = []
    for s in scs:
        t, _ = solver.targets_for(prob, s)
        rows += [
            {"scenario": s.id, "feature": f, "target": v}
            for f, v in zip(ids, t * scale, strict=True)
        ]
    pd.DataFrame(rows).to_csv(out_dir / "targets.csv", index=False, float_format="%.10g")


def run() -> pd.DataFrame:
    prob = problem.load()
    scs = [s for s in scenarios.grid() if s.id in SCENARIOS]
    work = config.INTERIM / "prioritizr"
    export(prob, scs, work)
    exe, env = rscript()
    script = config.ROOT / "R" / "prioritizr_crosscheck.R"
    subprocess.run([exe, str(script), str(work), str(GAP)], check=True, env=env)

    r_sum = pd.read_csv(work / "r_summary.csv").set_index("id")
    r_zones = pd.read_csv(work / "r_zones.csv", keep_default_na=False)
    rows = []
    for s in scs:
        py = solver.solve(prob, s, 0.0, gap=GAP)
        rz = r_zones[s.id].map(ZONE_CODES).to_numpy()
        r_obj = float(r_sum.loc[s.id, "objective"])
        rows.append(
            {
                "id": s.id,
                "objective_python": py.objective,
                "objective_prioritizr": r_obj,
                "rel_diff": abs(py.objective - r_obj) / max(abs(r_obj), 1e-9),
                "pu_zone_agreement": float(np.mean(py.zone == rz)),
                "status_python": py.status,
                "status_prioritizr": r_sum.loc[s.id, "status"],
                "runtime_python_s": round(py.runtime_s, 2),
                "runtime_prioritizr_s": round(float(r_sum.loc[s.id, "runtime_s"]), 2),
            }
        )
    df = pd.DataFrame(rows)
    df.to_csv(OUT, index=False, float_format="%.6g")
    versions = (work / "r_versions.txt").read_text(encoding="utf-8").splitlines()
    import highspy

    info = {
        "gap": GAP,
        "n_scenarios": len(df),
        "max_rel_diff": float(df["rel_diff"].max()),
        "min_pu_zone_agreement": float(df["pu_zone_agreement"].min()),
        "versions": versions + [f"highspy (Python) {highspy.Highs().version()}"],
    }
    OUT.with_suffix(".json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    log.info("prioritizr cross-check:\n%s\n%s", df.to_string(index=False), info)
    return df
