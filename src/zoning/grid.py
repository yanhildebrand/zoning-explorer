"""Analysis grid definition and raster I/O helpers."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from rasterio.warp import Resampling, reproject


@dataclass(frozen=True)
class Grid:
    """A north-up raster grid in a projected CRS."""

    crs: str
    x0: float  # left edge
    y0: float  # top edge
    res: float
    width: int
    height: int

    @classmethod
    def from_bounds(cls, bounds, res: float, crs: str, snap: float | None = None) -> Grid:
        """Grid covering ``bounds`` (left, bottom, right, top), edges snapped to ``snap``."""
        snap = snap or res
        left = math.floor(bounds[0] / snap) * snap
        bottom = math.floor(bounds[1] / snap) * snap
        right = math.ceil(bounds[2] / snap) * snap
        top = math.ceil(bounds[3] / snap) * snap
        return cls(crs, left, top, res, round((right - left) / res), round((top - bottom) / res))

    @property
    def transform(self) -> Affine:
        return Affine(self.res, 0.0, self.x0, 0.0, -self.res, self.y0)

    @property
    def shape(self) -> tuple[int, int]:
        return (self.height, self.width)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0 - self.height * self.res, self.x0 + self.width * self.res, self.y0)

    @property
    def cell_area_ha(self) -> float:
        return self.res * self.res / 1e4

    def coarsen(self, factor: int) -> Grid:
        if self.width % factor or self.height % factor:
            raise ValueError(f"grid {self.shape} not divisible by {factor}")
        return Grid(
            self.crs,
            self.x0,
            self.y0,
            self.res * factor,
            self.width // factor,
            self.height // factor,
        )

    def centers(self) -> tuple[np.ndarray, np.ndarray]:
        """Cell-centre coordinates as 2-D arrays (x, y)."""
        xs = self.x0 + (np.arange(self.width) + 0.5) * self.res
        ys = self.y0 - (np.arange(self.height) + 0.5) * self.res
        return np.meshgrid(xs, ys)

    def profile(self, dtype="float32", nodata=None, count: int = 1) -> dict:
        return {
            "driver": "GTiff",
            "dtype": dtype,
            "count": count,
            "crs": self.crs,
            "transform": self.transform,
            "width": self.width,
            "height": self.height,
            "nodata": nodata,
            "compress": "deflate",
            "tiled": True,
            "blockxsize": 256,
            "blockysize": 256,
        }

    def to_json(self) -> dict:
        return {
            "crs": self.crs,
            "x0": self.x0,
            "y0": self.y0,
            "res": self.res,
            "width": self.width,
            "height": self.height,
        }

    @classmethod
    def from_json(cls, d: dict) -> Grid:
        return cls(d["crs"], d["x0"], d["y0"], d["res"], d["width"], d["height"])

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_json(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Grid:
        return cls.from_json(json.loads(path.read_text(encoding="utf-8")))


def block_reduce(a: np.ndarray, factor: int, how: str = "mean") -> np.ndarray:
    """Aggregate a 2-D array by an integer factor (shape must be divisible)."""
    h, w = a.shape
    b = a.reshape(h // factor, factor, w // factor, factor)
    if how == "mean":
        return b.mean(axis=(1, 3))
    if how == "sum":
        return b.sum(axis=(1, 3))
    if how == "max":
        return b.max(axis=(1, 3))
    raise ValueError(how)


def warp_into(
    srcs: list[Path],
    grid: Grid,
    resampling: Resampling,
    dtype="float32",
    src_nodata=None,
    fill=np.nan,
) -> np.ndarray:
    """Reproject one or more source rasters (tiles of a mosaic) into ``grid``.

    Later sources only fill cells that are still empty, so overlapping tiles are handled.
    """
    out = np.full(grid.shape, fill, dtype=dtype)
    for src in srcs:
        with rasterio.open(src) as ds:
            tmp = np.full(grid.shape, fill, dtype=dtype)
            reproject(
                rasterio.band(ds, 1),
                tmp,
                src_nodata=src_nodata if src_nodata is not None else ds.nodata,
                dst_transform=grid.transform,
                dst_crs=grid.crs,
                dst_nodata=fill,
                resampling=resampling,
            )
        empty = np.isnan(out) if np.isnan(fill) else out == fill
        out[empty] = tmp[empty]
    return out


def write(path: Path, a: np.ndarray, grid: Grid, nodata=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", **grid.profile(dtype=str(a.dtype), nodata=nodata)) as ds:
        ds.write(a, 1)


def read(path: Path) -> np.ndarray:
    with rasterio.open(path) as ds:
        return ds.read(1)
