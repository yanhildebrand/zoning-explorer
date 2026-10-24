"""Consistency checks on the committed web-app data (``app/data``)."""

import json
import math

import numpy as np
import pytest

from zoning import config
from zoning.export import pack2

DATA = config.APP_DATA
pytestmark = pytest.mark.skipif(not (DATA / "meta.json").exists(), reason="app data not built")


@pytest.fixture(scope="module")
def meta():
    return json.loads((DATA / "meta.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def scen():
    return json.loads((DATA / "scenarios.json").read_text(encoding="utf-8"))


def test_pack2_roundtrip():
    z = np.random.default_rng(0).integers(0, 3, 1001).astype(np.uint8)
    b = np.frombuffer(pack2(z), dtype=np.uint8)
    i = np.arange(len(z))
    back = (b[i >> 2] >> ((i & 3) * 2)) & 3
    np.testing.assert_array_equal(back, z)


def test_binary_sizes(meta, scen):
    n = meta["pu"]["n"]
    assert (DATA / "zones.bin").stat().st_size == len(scen) * math.ceil(n / 4)
    idx = np.frombuffer((DATA / "pu_index.bin").read_bytes(), dtype=np.uint32)
    assert len(idx) == n
    assert idx.max() < meta["pu"]["width"] * meta["pu"]["height"]
    assert len(np.unique(idx)) == n


def test_scenarios_cover_full_grid(meta, scen):
    ax = meta["axes"]
    expected = (
        len(ax["biodiversity_target"])
        * len(ax["carbon_target"])
        * len(ax["compat"])
        * len(ax["connectivity"])
    )
    assert len(scen) == expected == len(meta["scenario_order"])
    assert [s["id"] for s in scen] == meta["scenario_order"]


def test_targets_met_in_every_scenario(meta, scen):
    for s in scen:
        for f in meta["features"]:
            assert s[f"secured_{f['id']}"] >= s[f"target_{f['id']}"] - 1e-3, (s["id"], f["id"])
        assert 0 < s["livelihood_retained_share"] <= 1


def test_zone_areas_add_up(meta, scen):
    total = meta["study_area"]["region_area_ha"]
    for s in scen:
        area = s["area_P_ha"] + s["area_A_ha"] + s["area_C_ha"]
        assert area == pytest.approx(total, rel=0.02)


def test_layer_files_exist(meta):
    for layer in meta["layers"]:
        assert (DATA / f"layer_{layer['id']}.png").exists(), layer["id"]
    for name in ("aoi", "core", "roads", "places"):
        assert (DATA / f"{name}.geojson").exists()
