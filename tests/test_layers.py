import numpy as np
import pytest

from zoning import accessibility, hydrology, layers, species
from zoning.grid import Grid, block_reduce


def test_grid_snapping_and_coarsening():
    g = Grid.from_bounds((1234, 5678, 9876, 15432), 100, "EPSG:32649", snap=500)
    assert g.x0 % 500 == 0 and g.y0 % 500 == 0
    left, bottom, right, top = g.bounds
    assert left <= 1234 and bottom <= 5678 and right >= 9876 and top >= 15432
    c = g.coarsen(5)
    assert c.res == 500 and c.bounds == g.bounds


def test_block_reduce_preserves_totals():
    a = np.random.default_rng(0).uniform(size=(20, 30))
    assert block_reduce(a, 5, "sum").sum() == pytest.approx(a.sum())
    assert block_reduce(a, 5, "mean").mean() == pytest.approx(a.mean())


def test_travel_time_flat_terrain():
    n, res = 41, 100.0
    speed = np.full((n, n), 5.0)  # km/h
    src = np.zeros((n, n), bool)
    src[20, 20] = True
    tt = accessibility.travel_time_h(speed, src, res)
    assert tt[20, 20] == 0
    # 20 cells east = 2 km at 5 km/h = 0.4 h; diagonal uses sqrt(2) step lengths
    assert tt[20, 40] == pytest.approx(0.4, rel=1e-6)
    assert tt[0, 0] == pytest.approx(0.4 * np.sqrt(2), rel=1e-6)


def test_roads_speed_up_and_barriers_block():
    slope = np.zeros((5, 50))
    roads = np.zeros_like(slope)
    roads[2, :] = 40.0
    water = np.zeros_like(slope)
    passable = np.ones_like(slope, bool)
    passable[:, 25] = False
    passable[2, 25] = True  # a bridge
    v = accessibility.speed_surface(slope, roads, water, passable)
    assert v[2, 10] == 40.0 and v[0, 10] < 6.0 and v[0, 25] == 0.0
    src = np.zeros_like(passable)
    src[2, 0] = True
    tt = accessibility.travel_time_h(v, src, 100.0)
    assert np.isnan(tt[0, 25])  # impassable cell
    assert tt[2, 49] < tt[0, 49]  # road corridor is faster
    assert tt[2, 49] == pytest.approx(4.9 / 40, rel=1e-6)


def test_tobler_peaks_on_slight_downhill():
    s = np.array([0.0, 10.0, 30.0])
    v = accessibility.tobler_kmh(s, off_path=1.0)
    assert v[0] == pytest.approx(6 * np.exp(-3.5 * 0.05))
    assert v[0] > v[1] > v[2]


def test_elevation_and_hunting_factors():
    e = species.elevation_suitability(
        np.array([0, 1000, 1500, 1600, 1700, 2000.0]), -100, 1500, 200
    )
    np.testing.assert_allclose(e, [1, 1, 1, 0.5, 0, 0])
    h = species.hunting_factor(np.array([0.0, 1.5, 100.0, np.nan]), 0.8, 1.5)
    assert h[0] == pytest.approx(0.2) and h[1] > h[0] and h[2] == pytest.approx(1.0)
    assert h[3] == pytest.approx(1.0)  # unreachable = no hunting pressure


def test_species_habitat_bounds():
    rng = np.random.default_rng(1)
    shape = (30, 30)
    L = {
        "forest2024": rng.uniform(0, 1, shape),
        "agb": rng.uniform(0, 400, shape),
        "wc_crop": rng.uniform(0, 0.2, shape),
        "wc_grass": rng.uniform(0, 0.2, shape),
        "wc_shrub": np.zeros(shape),
        "elev": rng.uniform(0, 2500, shape),
        "connectivity": rng.uniform(0, 1, shape),
        "travel_time": rng.uniform(0, 8, shape),
    }
    sp = {
        "elev_max": 1500,
        "forest_structure_weight": 0.8,
        "mosaic_suitability": 0.0,
        "connectivity_exponent": 1.0,
        "hunting_sensitivity": 0.8,
    }
    st = {"agb_ref": 250, "hunting_tau_h": 1.5, "elevation_soft_margin_m": 200}
    h = species.species_habitat(L, sp, st)
    assert h.min() >= 0 and h.max() <= 1
    assert np.all(h[L["elev"] > 1700] == 0)
    L["forest2024"][:] = 0
    assert species.species_habitat(L, sp, st).max() == 0  # forest species, no forest


def test_focal_mean_has_no_edge_shrinkage():
    a = np.ones((20, 20), dtype="float32")
    out = layers.focal_mean(a, layers.disk(3))
    np.testing.assert_allclose(out, 1.0, atol=1e-5)


def test_streams_follow_valley():
    # V-shaped valley draining south: the centre column should carry all the flow
    h, w = 30, 21
    y, x = np.mgrid[0:h, 0:w]
    dem = np.abs(x - w // 2) * 10.0 + (h - y) * 1.0
    acc = hydrology.flow_accumulation(hydrology.fill_depressions(dem))
    centre = acc[:, w // 2]
    assert np.all(np.diff(centre) > 0)
    assert centre[-1] >= h  # at least the whole centre column
    assert acc.max() == centre[-1]
