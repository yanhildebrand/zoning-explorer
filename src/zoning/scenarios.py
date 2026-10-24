"""Run the scenario grid and store zonings and summary metrics."""

from __future__ import annotations

import hashlib
import itertools
import json
import logging
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from . import config, metrics, problem, solver
from .solver import Scenario

log = logging.getLogger(__name__)

SUMMARY = config.RESULTS / "scenarios.csv"
ZONES = config.RESULTS / "zones.parquet"
RUN_INFO = config.RESULTS / "run_info.json"


def grid(cfg: dict | None = None) -> list[Scenario]:
    cfg = cfg or config.load("scenarios")
    return [
        Scenario(b, c, k, v)
        for b, c, k, v in itertools.product(
            cfg["biodiversity_target"],
            cfg["carbon_target"],
            cfg["agroforestry_compatibility"],
            cfg["connectivity"].values(),
        )
    ]


def _fingerprint(prob: problem.Problem, cfg: dict) -> str:
    h = hashlib.sha256()
    h.update(pd.util.hash_pandas_object(prob.pu, index=False).values.tobytes())
    h.update(json.dumps([cfg, prob.zones, prob.features], sort_keys=True).encode())
    return h.hexdigest()[:16]


def _solve_one(args):
    sc, beta_ref, opts = args
    prob = problem.load()
    sol = solver.solve(
        prob, sc, beta_ref, gap=opts["mip_rel_gap"], time_limit=opts["time_limit_s"], threads=1
    )
    return sc, sol.zone, metrics.evaluate(prob, sc, sol)


def run(force: bool = False, workers: int | None = None) -> pd.DataFrame:
    cfg = config.load("scenarios")
    prob = problem.load()
    fp = _fingerprint(prob, cfg)
    if not force and SUMMARY.exists() and RUN_INFO.exists():
        if json.loads(RUN_INFO.read_text(encoding="utf-8")).get("fingerprint") == fp:
            log.info("scenario results up to date (%s)", fp)
            return pd.read_csv(SUMMARY)
    beta_ref = solver.reference_beta(prob)
    scs = grid(cfg)
    workers = workers or max(1, min(6, (os.cpu_count() or 2) // 2))
    log.info("solving %d scenarios on %d workers (beta_ref=%.3f)", len(scs), workers, beta_ref)
    rows, zones = [], {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for k, (sc, zone, m) in enumerate(
            ex.map(_solve_one, [(s, beta_ref, cfg["solver"]) for s in scs])
        ):
            rows.append(m)
            zones[sc.id] = zone
            log.info(
                "[%3d/%d] %s %s gap=%.4f %.1fs",
                k + 1,
                len(scs),
                sc.id,
                m["status"],
                m["gap"],
                m["runtime_s"],
            )
    df = pd.DataFrame(rows)
    config.RESULTS.mkdir(parents=True, exist_ok=True)
    df.to_csv(SUMMARY, index=False, float_format="%.6g")
    zdf = pd.DataFrame({"pu": np.arange(prob.n, dtype="int32"), **zones})
    zdf.to_parquet(ZONES, index=False)
    import highspy

    RUN_INFO.write_text(
        json.dumps(
            {
                "fingerprint": fp,
                "n_scenarios": len(scs),
                "beta_ref": beta_ref,
                "highs_version": highspy.Highs().version(),
                "max_gap": float(df["gap"].max()),
                "total_runtime_s": float(df["runtime_s"].sum()),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return df
