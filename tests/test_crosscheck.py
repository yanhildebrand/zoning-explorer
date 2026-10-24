import numpy as np
import pandas as pd

from zoning import crosscheck, scenarios
from zoning.solver import Scenario

from .conftest import make_problem


def test_crosscheck_scenarios_are_connectivity_off_grid_members():
    ids = {s.id for s in scenarios.grid()}
    assert set(crosscheck.SCENARIOS) <= ids
    assert all(sid.endswith("_k00") for sid in crosscheck.SCENARIOS)


def test_export_rescales_features_and_targets_consistently(tmp_path):
    prob = make_problem(shape=(3, 3), seed=4)
    prob.pu["carbon"] *= 1e5  # force rescaling of a large feature
    sc = Scenario(0.5, 0.6, "central", 0.0)
    crosscheck.export(prob, [sc], tmp_path)
    pu = pd.read_csv(tmp_path / "pu.csv", keep_default_na=False)
    t = pd.read_csv(tmp_path / "targets.csv").set_index("feature")["target"]
    for f, share in (("f1", 0.5), ("f2", 0.5), ("carbon", 0.6)):
        # the share of the total that the target asks for is unchanged by rescaling
        assert np.isclose(t[f] / pu[f].sum(), share)
    assert pu["carbon"].sum() < 1e6
    assert list(pd.read_csv(tmp_path / "features.csv")["id"]) == ["f1", "f2", "carbon"]
