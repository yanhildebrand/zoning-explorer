"""Multi-zone minimum-set conservation planning problem, solved with HiGHS.

The formulation mirrors a prioritizr problem built with ``problem(pu, features, zones)``,
``add_min_set_objective()``, ``add_manual_targets()`` (zone-weighted contributions),
``add_mandatory_allocation_constraints()``, ``add_locked_in/out_constraints()`` and
``add_boundary_penalties()``:

    minimise   sum_i (cP_i xP_i + cA_i xA_i)
             + beta * sum_(i,j) len_ij * (wP |xP_i - xP_j| + wS |s_i - s_j|),  s_i = xP_i + xA_i
    s.t.       sum_i a_if (xP_i + kappa_f xA_i) >= T_f      for every feature f
               xP_i + xA_i <= 1   (community use C is the remainder, xC_i = 1 - s_i)
               locked planning units fixed to their zone
               xP, xA binary

Absolute values are linearised with one auxiliary continuous variable per edge and term.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import highspy
import numpy as np
from scipy import sparse

from .problem import Problem

ZONE_CODES = {"C": 0, "A": 1, "P": 2}


@dataclass(frozen=True)
class Scenario:
    biodiversity_target: float
    carbon_target: float
    compat: str
    connectivity: float  # multiplier of the reference boundary penalty

    @property
    def id(self) -> str:
        b, c = round(self.biodiversity_target * 100), round(self.carbon_target * 100)
        return f"b{b:02d}_c{c:02d}_{self.compat}_k{round(self.connectivity * 10):02d}"


@dataclass
class Solution:
    zone: np.ndarray  # uint8 per PU, see ZONE_CODES
    objective: float
    gap: float
    status: str
    runtime_s: float
    targets: np.ndarray  # absolute targets used (after capping)
    capped: np.ndarray  # bool per feature: target reduced to the feasible maximum


def reference_beta(prob: Problem) -> float:
    """Boundary penalty per km at which isolating a typical PU costs about its own P cost.

    Using the median protection cost of unlocked planning units keeps the penalty on the same
    scale as the objective, whatever the units of livelihood opportunity.
    """
    free = prob.pu["lock"] == ""
    cost = prob.pu.loc[free, "cost_P"]
    perimeter_km = 4 * float(prob.edges["length_km"].iloc[0]) if len(prob.edges) else 2.0
    return float(np.median(cost[cost > 0])) / perimeter_km if (cost > 0).any() else 0.0


def targets_for(prob: Problem, sc: Scenario) -> tuple[np.ndarray, np.ndarray]:
    a = prob.amounts()
    total = a.sum(axis=0)
    rel = np.array(
        [
            sc.carbon_target if f["group"] == "carbon" else sc.biodiversity_target
            for f in prob.features
        ]
    )
    t = rel * total
    attainable = a[(prob.pu["lock"] != "C").to_numpy()].sum(axis=0)
    capped = t > 0.999 * attainable
    return np.where(capped, 0.999 * attainable, t), capped


def solve(
    prob: Problem,
    sc: Scenario,
    beta_ref: float,
    gap: float = 0.01,
    time_limit: float = 300,
    threads: int = 0,
    seed: int = 42,
) -> Solution:
    n = prob.n
    pu = prob.pu
    a = prob.amounts()
    kappa = prob.kappa(sc.compat)
    T, capped = targets_for(prob, sc)
    keep = T > 0
    a, kappa, Tk = a[:, keep], kappa[keep], T[keep]

    beta = sc.connectivity * beta_ref
    use_edges = beta > 0 and len(prob.edges) > 0
    E = prob.edges if use_edges else prob.edges.iloc[:0]
    m = len(E)
    bw = prob.zones["boundary"]
    nv = 2 * n + 2 * m

    # --- objective and bounds
    c = np.concatenate(
        [
            pu["cost_P"].to_numpy(),
            pu["cost_A"].to_numpy(),
            beta * bw["P_edge"] * E["length_km"].to_numpy(),
            beta * bw["secured_edge"] * E["length_km"].to_numpy(),
        ]
    )
    lb = np.zeros(nv)
    ub = np.concatenate([np.ones(2 * n), np.full(2 * m, np.inf)])
    lock = pu["lock"].to_numpy()
    lb[:n][lock == "P"] = 1  # xP = 1
    ub[n : 2 * n][lock == "P"] = 0  # xA = 0
    ub[: 2 * n][np.concatenate([lock == "C", lock == "C"])] = 0
    integrality = np.concatenate([np.ones(2 * n), np.zeros(2 * m)]).astype(int)

    # --- constraints
    blocks, lo, hi = [], [], []
    eye = sparse.identity(n, format="csr")
    # one zone at most (C is the remainder)
    blocks.append(sparse.hstack([eye, eye, sparse.csr_matrix((n, 2 * m))]))
    lo.append(np.full(n, -np.inf))
    hi.append(np.ones(n))
    # feature targets, each row scaled by its target
    fa = (a / Tk).T
    blocks.append(
        sparse.hstack(
            [
                sparse.csr_matrix(fa),
                sparse.csr_matrix(fa * kappa[:, None]),
                sparse.csr_matrix((len(Tk), 2 * m)),
            ]
        )
    )
    lo.append(np.ones(len(Tk)))
    hi.append(np.full(len(Tk), np.inf))
    if m:
        i, j = E["i"].to_numpy(), E["j"].to_numpy()
        r = np.arange(m)
        one = np.ones(m)

        def diff(cols_i, cols_j, sign):
            """Rows  e - sign*(x_i - x_j) >= 0  for the given variable blocks."""
            rr = np.concatenate([r] * (len(cols_i) + len(cols_j)))
            cc = np.concatenate([*cols_i, *cols_j])
            vv = np.concatenate([-sign * one] * len(cols_i) + [sign * one] * len(cols_j))
            return sparse.csr_matrix((vv, (rr, cc)), shape=(m, nv))

        eP = sparse.csr_matrix((one, (r, 2 * n + r)), shape=(m, nv))
        eS = sparse.csr_matrix((one, (r, 2 * n + m + r)), shape=(m, nv))
        for sign in (1, -1):
            blocks.append(eP + diff([i], [j], sign))
            blocks.append(eS + diff([i, n + i], [j, n + j], sign))
            lo += [np.zeros(m), np.zeros(m)]
            hi += [np.full(m, np.inf), np.full(m, np.inf)]
    A = sparse.vstack(blocks, format="csc")
    row_lo, row_hi = np.concatenate(lo), np.concatenate(hi)

    # --- HiGHS
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("mip_rel_gap", gap)
    h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("random_seed", seed)
    if threads:
        h.setOptionValue("threads", threads)
    lp = highspy.HighsLp()
    lp.num_col_, lp.num_row_ = nv, A.shape[0]
    lp.col_cost_, lp.col_lower_, lp.col_upper_ = c, lb, ub
    lp.row_lower_, lp.row_upper_ = row_lo, row_hi
    lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
    lp.a_matrix_.start_ = A.indptr
    lp.a_matrix_.index_ = A.indices
    lp.a_matrix_.value_ = A.data
    lp.integrality_ = [highspy.HighsVarType(int(v)) for v in integrality]
    h.passModel(lp)
    t0 = time.perf_counter()
    h.run()
    runtime = time.perf_counter() - t0
    status = h.modelStatusToString(h.getModelStatus())
    info = h.getInfo()
    if info.primal_solution_status < 2:  # no feasible solution
        return Solution(np.full(n, 255, dtype="uint8"), np.nan, np.nan, status, runtime, T, capped)
    x = np.asarray(h.getSolution().col_value)
    xp, xa = x[:n] > 0.5, x[n : 2 * n] > 0.5
    zone = np.where(xp, ZONE_CODES["P"], np.where(xa, ZONE_CODES["A"], ZONE_CODES["C"]))
    return Solution(
        zone.astype("uint8"),
        float(info.objective_function_value),
        float(info.mip_gap),
        status,
        runtime,
        T,
        capped,
    )
