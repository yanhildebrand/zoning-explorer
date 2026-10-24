"""Travel-time surface from settlements (walking off-road, faster on roads)."""

from __future__ import annotations

import numpy as np
from skimage.graph import MCP_Geometric

# Typical speeds (km/h) by OSM highway class, for motorbike/truck travel on rural roads in
# interior Kalimantan. Unlisted classes fall back to DEFAULT_ROAD_KMH.
ROAD_KMH = {
    "motorway": 50,
    "trunk": 50,
    "primary": 50,
    "secondary": 40,
    "tertiary": 30,
    "unclassified": 20,
    "residential": 20,
    "road": 20,
    "service": 15,
    "track": 12,
    "path": 5,
    "footway": 5,
    "bridleway": 5,
    "steps": 3,
    "cycleway": 8,
}
DEFAULT_ROAD_KMH = 15


def tobler_kmh(slope_deg: np.ndarray, off_path: float = 0.6) -> np.ndarray:
    """Tobler's hiking function; ``off_path`` = 3/5 is Tobler's own off-trail factor."""
    return 6.0 * np.exp(-3.5 * np.abs(np.tan(np.deg2rad(slope_deg)) + 0.05)) * off_path


def speed_surface(
    slope_deg: np.ndarray,
    road_kmh: np.ndarray,
    water_frac: np.ndarray,
    passable: np.ndarray,
    water_kmh: float = 1.0,
) -> np.ndarray:
    """Travel speed per cell (km/h); 0 where impassable."""
    v = tobler_kmh(slope_deg)
    v = np.where(water_frac > 0.5, np.minimum(v, water_kmh), v)
    v = np.maximum(v, np.nan_to_num(road_kmh))
    return np.where(passable, v, 0.0)


def travel_time_h(speed_kmh: np.ndarray, sources: np.ndarray, res_m: float) -> np.ndarray:
    """Least-cost travel time (hours) from the nearest source cell, 8-connected."""
    with np.errstate(divide="ignore"):
        cost = np.where(speed_kmh > 0, 1.0 / (speed_kmh * 1000.0), np.inf)  # hours per metre
    starts = np.argwhere(sources & np.isfinite(cost))
    if len(starts) == 0:
        raise ValueError("no source cells")
    mcp = MCP_Geometric(cost, fully_connected=True, sampling=(res_m, res_m))
    tt, _ = mcp.find_costs(starts)
    return np.where(np.isfinite(cost), tt, np.nan).astype("float32")
