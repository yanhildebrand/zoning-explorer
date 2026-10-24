import numpy as np
import pandas as pd
import pytest

from zoning.problem import Problem, grid_edges

ZONES = {
    "zones": {
        "P": {"name": "Protection", "livelihood_kept": 0.05, "management_cost": 0.02},
        "A": {"name": "Agroforestry", "livelihood_kept": 0.5, "management_cost": 0.01},
        "C": {"name": "Community use", "livelihood_kept": 1.0, "management_cost": 0.0},
    },
    "boundary": {"P_edge": 0.5, "secured_edge": 0.5},
}


def make_problem(shape=(3, 3), seed=0, locks=None) -> Problem:
    """Small random planning problem on a regular grid (rook adjacency)."""
    rng = np.random.default_rng(seed)
    rows, cols = np.indices(shape)
    rows, cols = rows.ravel(), cols.ravel()
    n = rows.size
    pu = pd.DataFrame({"row": rows, "col": cols, "area_ha": np.full(n, 25.0)})
    pu["livelihood"] = rng.uniform(0, 10, n)
    pu["f1"] = rng.uniform(0, 1, n)
    pu["f2"] = rng.uniform(0, 1, n) * (cols >= 1)
    pu["carbon"] = rng.uniform(50, 200, n)
    for z, spec in ZONES["zones"].items():
        pu[f"cost_{z}"] = (
            pu["livelihood"] * (1 - spec["livelihood_kept"])
            + spec["management_cost"] * pu["area_ha"]
        )
    pu["lock"] = ""
    for i, z in (locks or {}).items():
        pu.loc[i, "lock"] = z
    features = [
        {
            "id": "f1",
            "name": "Feature 1",
            "group": "ecosystem",
            "kappa": {"low": 0.2, "central": 0.5, "high": 0.8},
        },
        {
            "id": "f2",
            "name": "Feature 2",
            "group": "species",
            "kappa": {"low": 0.1, "central": 0.3, "high": 0.6},
        },
        {
            "id": "carbon",
            "name": "Carbon",
            "group": "carbon",
            "kappa": {"low": 0.6, "central": 0.75, "high": 0.9},
        },
    ]
    meta = {
        "pu_grid": {
            "crs": "EPSG:32649",
            "x0": 0,
            "y0": 0,
            "res": 500,
            "width": shape[1],
            "height": shape[0],
        }
    }
    return Problem(
        pu=pu, edges=grid_edges(rows, cols, 0.5), features=features, zones=ZONES, meta=meta
    )


@pytest.fixture
def small_problem():
    return make_problem()
