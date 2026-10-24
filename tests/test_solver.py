import itertools

import numpy as np
import pytest

from zoning import metrics, solver
from zoning.solver import ZONE_CODES, Scenario

from .conftest import make_problem

P, A, C = ZONE_CODES["P"], ZONE_CODES["A"], ZONE_CODES["C"]


def brute_force(prob, sc, beta_ref):
    """Exhaustive search over all 3^n zonings (tiny problems only)."""
    n = prob.n
    a = prob.amounts()
    kappa = prob.kappa(sc.compat)
    targets, _ = solver.targets_for(prob, sc)
    cP, cA = prob.pu["cost_P"].to_numpy(), prob.pu["cost_A"].to_numpy()
    lock = prob.pu["lock"].to_numpy()
    e = prob.edges
    i, j, ln = e["i"].to_numpy(), e["j"].to_numpy(), e["length_km"].to_numpy()
    bw = prob.zones["boundary"]
    beta = sc.connectivity * beta_ref
    best, best_z = np.inf, None
    for combo in itertools.product((C, A, P), repeat=n):
        z = np.array(combo)
        if np.any((lock == "P") & (z != P)) or np.any((lock == "C") & (z != C)):
            continue
        sec = a[z == P].sum(0) + kappa * a[z == A].sum(0)
        if np.any(sec < targets * (1 - 1e-9)):
            continue
        s = (z != C).astype(float)
        p = (z == P).astype(float)
        obj = (
            (cP * (z == P)).sum()
            + (cA * (z == A)).sum()
            + beta
            * (
                ln * (bw["P_edge"] * np.abs(p[i] - p[j]) + bw["secured_edge"] * np.abs(s[i] - s[j]))
            ).sum()
        )
        if obj < best:
            best, best_z = obj, z
    return best, best_z


@pytest.mark.parametrize("conn", [0.0, 1.0])
@pytest.mark.parametrize("compat", ["low", "high"])
def test_matches_brute_force(conn, compat):
    prob = make_problem(shape=(2, 4), seed=3)
    sc = Scenario(0.5, 0.4, compat, conn)
    beta_ref = 1.0
    sol = solver.solve(prob, sc, beta_ref, gap=0.0)
    best, _ = brute_force(prob, sc, beta_ref)
    assert sol.status == "Optimal"
    assert sol.objective == pytest.approx(best, rel=1e-6, abs=1e-6)


def test_targets_met_and_locks_respected():
    prob = make_problem(shape=(4, 4), seed=1, locks={0: "P", 5: "P", 15: "C"})
    sc = Scenario(0.6, 0.6, "central", 1.0)
    sol = solver.solve(prob, sc, solver.reference_beta(prob), gap=0.0)
    z = sol.zone
    assert z[0] == P and z[5] == P and z[15] == C
    secured = metrics.secured_amounts(prob, z, "central")
    assert np.all(secured >= sol.targets * (1 - 1e-6))
    assert set(np.unique(z)) <= {P, A, C}


def test_higher_targets_never_cheaper():
    prob = make_problem(shape=(4, 4), seed=2)
    objs = [
        solver.solve(prob, Scenario(t, 0.3, "central", 0.0), 0.0, gap=0.0).objective
        for t in (0.2, 0.4, 0.6, 0.8)
    ]
    assert all(b >= a - 1e-9 for a, b in zip(objs, objs[1:], strict=False))


def test_infeasible_target_is_capped():
    # f2 is zero in column 0; lock everything else to community use -> f2 unattainable
    locks = {i: "C" for i in range(16) if i % 4 != 0}
    prob = make_problem(shape=(4, 4), seed=0, locks=locks)
    sc = Scenario(0.5, 0.3, "central", 0.0)
    _, capped = solver.targets_for(prob, sc)
    assert capped[[f["id"] for f in prob.features].index("f2")]
    sol = solver.solve(prob, sc, 0.0)
    assert sol.status == "Optimal"


def test_boundary_penalty_reduces_edge_length():
    prob = make_problem(shape=(6, 6), seed=5)
    loose = solver.solve(prob, Scenario(0.5, 0.5, "central", 0.0), 1.0, gap=0.0)
    tight = solver.solve(prob, Scenario(0.5, 0.5, "central", 4.0), 1.0, gap=0.0)
    e_loose = metrics.connectivity(prob, loose.zone)["secured_edge_km"]
    e_tight = metrics.connectivity(prob, tight.zone)["secured_edge_km"]
    assert e_tight <= e_loose


def test_scenario_id_format():
    # the web app rebuilds this id from its sliders (app.js: scenarioId)
    assert Scenario(0.3, 0.45, "central", 1.0).id == "b30_c45_central_k10"
    assert Scenario(0.7, 0.9, "low", 0.0).id == "b70_c90_low_k00"
