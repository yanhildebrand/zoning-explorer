"""Re-solve committed scenarios from the committed planning-unit table."""

import pandas as pd
import pytest

from zoning import config, metrics, problem, scenarios, solver

pytestmark = pytest.mark.skipif(
    not (config.PROCESSED / "planning_units.parquet").exists() or not scenarios.SUMMARY.exists(),
    reason="processed data or results not available",
)


@pytest.mark.parametrize("sid", ["b50_c60_central_k00", "b60_c75_high_k10"])
def test_resolve_matches_committed_results(sid):
    prob = problem.load()
    stored = pd.read_csv(scenarios.SUMMARY).set_index("id").loc[sid]
    sc = next(s for s in scenarios.grid() if s.id == sid)
    opts = config.load("scenarios")["solver"]
    sol = solver.solve(
        prob,
        sc,
        solver.reference_beta(prob),
        gap=opts["mip_rel_gap"],
        time_limit=opts["time_limit_s"],
    )
    # both runs are within the 1 % MIP gap of the optimum, so they agree to about 2 %
    assert sol.objective == pytest.approx(stored["objective"], rel=0.02)
    m = metrics.evaluate(prob, sc, sol)
    for f in prob.features:
        assert m[f"secured_{f['id']}"] >= m[f"target_{f['id']}"] - 1e-6
