"""Stream network from the DEM (priority-flood filling + D8 flow accumulation).

OpenStreetMap maps only the larger rivers in interior Kalimantan, so riparian forest is
defined from a DEM-derived stream network instead.
"""

from __future__ import annotations

import heapq

import numpy as np

_NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def fill_depressions(dem: np.ndarray, eps: float = 1e-3) -> np.ndarray:
    """Priority-flood depression filling with an epsilon gradient (Barnes et al. 2014)."""
    h, w = dem.shape
    z = np.where(np.isfinite(dem), dem, -np.inf).astype("float64")
    filled = z.copy()
    closed = np.zeros(dem.shape, dtype=bool)
    pq: list[tuple[float, int, int]] = []
    for r in range(h):
        for c in (0, w - 1):
            heapq.heappush(pq, (z[r, c], r, c))
            closed[r, c] = True
    for c in range(1, w - 1):
        for r in (0, h - 1):
            heapq.heappush(pq, (z[r, c], r, c))
            closed[r, c] = True
    while pq:
        e, r, c = heapq.heappop(pq)
        for dr, dc in _NB:
            rr, cc = r + dr, c + dc
            if 0 <= rr < h and 0 <= cc < w and not closed[rr, cc]:
                closed[rr, cc] = True
                filled[rr, cc] = max(z[rr, cc], e + eps)
                heapq.heappush(pq, (filled[rr, cc], rr, cc))
    return filled


def flow_accumulation(filled: np.ndarray) -> np.ndarray:
    """D8 flow accumulation (number of upstream cells, including the cell itself)."""
    h, w = filled.shape
    pad = np.pad(filled, 1, constant_values=-np.inf)
    best = np.zeros(filled.shape)
    target = np.full(filled.shape, -1, dtype=np.int64)
    for dr, dc in _NB:
        nb = pad[1 + dr : 1 + dr + h, 1 + dc : 1 + dc + w]
        drop = (filled - nb) / (np.sqrt(2) if dr and dc else 1.0)
        rr = np.arange(h)[:, None] + dr
        cc = np.arange(w)[None, :] + dc
        inside = (rr >= 0) & (rr < h) & (cc >= 0) & (cc < w)
        tgt = np.where(inside, np.clip(rr, 0, h - 1) * w + np.clip(cc, 0, w - 1), -1)
        better = drop > best
        best = np.where(better, drop, best)
        target = np.where(better, tgt, target)
    # edge cells see -inf outside the grid, so they drain out (target -1)
    order = np.argsort(filled, axis=None)[::-1]
    acc = np.ones(h * w)
    tflat = target.ravel()
    for k in order:
        t = tflat[k]
        if t >= 0:
            acc[t] += acc[k]
    return acc.reshape(h, w)


def streams(dem: np.ndarray, min_area_cells: int) -> np.ndarray:
    return flow_accumulation(fill_depressions(dem)) >= min_area_cells
