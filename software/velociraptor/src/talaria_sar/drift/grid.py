"""Turn a cloud of particles into a ``ProbabilityGrid``.

This file has no OpenDrift in it: it is plain numpy, so it is easy to test and
other phases can use the helpers (for example the planner, to find the lat/lon
of a cell).

GRID GEOMETRY (how a cell maps to the sea). ``ProbabilityGrid`` only stores the
four edges (``bounds``) and ``cell_size_m``. This package reads that as:

* The number of rows is the north-south size divided by the cell size, rounded.
  Columns the same, east-west.
* Rows split the latitude range evenly, columns split the longitude range
  evenly. Row 0 is the southern edge, column 0 the western edge.

Over a search area a few tens of km across, cells made this way are square to
within a fraction of a percent. (Near the poles or over hundreds of km they
would not be, and a proper map projection would be needed.)
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Literal

import numpy as np
import pymap3d

from talaria_sar.datatypes import GeoBounds, ProbabilityGrid
from talaria_sar.geo import LocalFrame

# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def bounds_size_m(bounds: GeoBounds) -> tuple[float, float]:
    """(width east-west, height north-south) of a lat/lon box, in metres."""
    frame = LocalFrame(
        (bounds.south_deg + bounds.north_deg) / 2.0, (bounds.west_deg + bounds.east_deg) / 2.0
    )
    west_e, south_n = frame.to_local(bounds.south_deg, bounds.west_deg)
    east_e, north_n = frame.to_local(bounds.north_deg, bounds.east_deg)
    return east_e - west_e, north_n - south_n


def grid_shape(bounds: GeoBounds, cell_size_m: float) -> tuple[int, int]:
    """(rows, columns) of the grid that covers ``bounds`` with cells of this size."""
    width_m, height_m = bounds_size_m(bounds)
    return max(1, round(height_m / cell_size_m)), max(1, round(width_m / cell_size_m))


def cell_centres(grid: ProbabilityGrid) -> tuple[np.ndarray, np.ndarray]:
    """Latitudes of the row centres and longitudes of the column centres.

    ``lats[r]`` is the latitude of the middle of row r, ``lons[c]`` the
    longitude of the middle of column c.
    """
    n_rows, n_cols = grid.shape
    b = grid.bounds
    lats = b.south_deg + (np.arange(n_rows) + 0.5) * (b.north_deg - b.south_deg) / n_rows
    lons = b.west_deg + (np.arange(n_cols) + 0.5) * (b.east_deg - b.west_deg) / n_cols
    return lats, lons


def fit_bounds(
    lat_deg: np.ndarray,
    lon_deg: np.ndarray,
    cell_size_m: float,
    margin_cells: int = 4,
    max_cells_per_side: int = 600,
) -> GeoBounds:
    """The smallest whole-number-of-cells box that holds every position, plus a margin.

    ``lat_deg`` / ``lon_deg`` can be any shape (for example particles x times).
    NaN values are ignored.
    """
    south, north = float(np.nanmin(lat_deg)), float(np.nanmax(lat_deg))
    west, east = float(np.nanmin(lon_deg)), float(np.nanmax(lon_deg))
    frame = LocalFrame((south + north) / 2.0, (west + east) / 2.0)
    west_e, south_n = frame.to_local(south, west)
    east_e, north_n = frame.to_local(north, east)

    # Whole number of cells that covers the cloud, plus the margin on both sides.
    n_cols = math.ceil((east_e - west_e) / cell_size_m) + 2 * margin_cells
    n_rows = math.ceil((north_n - south_n) / cell_size_m) + 2 * margin_cells
    if max(n_rows, n_cols) > max_cells_per_side:
        raise ValueError(
            f"The particles spread over {n_rows} x {n_cols} cells of {cell_size_m:g} m, more "
            f"than the limit of {max_cells_per_side} per side. Use a bigger cell_size_m, a "
            "shorter run, or raise max_cells_per_side."
        )
    half_w, half_h = n_cols * cell_size_m / 2.0, n_rows * cell_size_m / 2.0
    south_lat, west_lon = frame.to_latlon(-half_w, -half_h)
    north_lat, east_lon = frame.to_latlon(half_w, half_h)
    return GeoBounds(south_deg=south_lat, west_deg=west_lon, north_deg=north_lat, east_deg=east_lon)


# ---------------------------------------------------------------------------
# Particles -> grid
# ---------------------------------------------------------------------------

# ASSUMPTION / tuning knob for the automatic blur. 1.0 would be the textbook
# amount ("Scott's rule"), which is right for a single smooth blob but smears
# out fine detail. 0.5 keeps more detail at the cost of a little more speckle.
AUTO_SMOOTHING_FACTOR = 0.5


def auto_smoothing_sigma_cells(
    lat_deg: np.ndarray,
    lon_deg: np.ndarray,
    weights: np.ndarray | None,
    cell_size_m: float,
) -> tuple[float, float]:
    """How much blur a particle cloud needs: (north-south, east-west), in cells.

    WHY BLUR AT ALL. A few thousand particles spread over tens of thousands of
    cells leave most cells with zero or one particle: the map looks like
    static, and the differences between neighbouring cells are pure chance.
    Blurring trades that fake detail for a smooth estimate.

    HOW MUCH. Statisticians have a standard answer (kernel density estimation,
    "Scott's rule"): blur by the width of the cloud divided by the sixth root
    of the number of particles. A tight cloud gets almost no blur, a wide one
    gets more, and more particles always mean less blur.
    """
    lat = np.asarray(lat_deg, dtype=float).ravel()
    lon = np.asarray(lon_deg, dtype=float).ravel()
    w = np.ones_like(lat) if weights is None else np.asarray(weights, dtype=float).ravel()
    known = np.isfinite(lat) & np.isfinite(lon) & (w > 0)
    lat, lon, w = lat[known], lon[known], w[known]
    if lat.size < 2:
        return 0.0, 0.0
    w = w / w.sum()

    # Positions in metres east / north of the cloud's centre.
    centre_lat, centre_lon = float(np.sum(w * lat)), float(np.sum(w * lon))
    east, north, _up = pymap3d.geodetic2enu(lat, lon, 0.0, centre_lat, centre_lon, 0.0)
    spread_east = math.sqrt(float(np.sum(w * east**2)))
    spread_north = math.sqrt(float(np.sum(w * north**2)))

    # Unequal weights make the cloud act like a smaller number of particles.
    effective_count = 1.0 / float(np.sum(w**2))
    shrink = AUTO_SMOOTHING_FACTOR * effective_count ** (-1.0 / 6.0)
    return spread_north * shrink / cell_size_m, spread_east * shrink / cell_size_m


def bin_particles(
    lat_deg: np.ndarray,
    lon_deg: np.ndarray,
    bounds: GeoBounds,
    cell_size_m: float,
    timestamp_utc: datetime,
    weights: np.ndarray | None = None,
    smoothing_sigma_cells: float | tuple[float, float] | Literal["auto"] = 0.0,
) -> ProbabilityGrid:
    """Count particles per cell and turn the counts into probabilities.

    Each particle is one equally likely "possible person" (or carries its own
    ``weights`` value if given). The probability of a cell is the share of the
    total weight that sits inside it. Whatever falls outside ``bounds`` is
    reported as ``prob_outside``.

    ``smoothing_sigma_cells`` blurs the counts: 0 = raw counts, a number = that
    many cells, ``"auto"`` = chosen from the cloud (see
    ``auto_smoothing_sigma_cells``).
    """
    lat = np.asarray(lat_deg, dtype=float).ravel()
    lon = np.asarray(lon_deg, dtype=float).ravel()
    if lat.shape != lon.shape:
        raise ValueError("lat_deg and lon_deg must have the same number of particles")
    w = np.ones_like(lat) if weights is None else np.asarray(weights, dtype=float).ravel()
    if w.shape != lat.shape:
        raise ValueError("weights must have one value per particle")
    if np.any(w < 0):
        raise ValueError("weights cannot be negative")

    # A particle without a position cannot be placed. Drop it and share its
    # weight among the others (run_drift never produces these).
    known = np.isfinite(lat) & np.isfinite(lon)
    lat, lon, w = lat[known], lon[known], w[known]
    if w.sum() <= 0:
        raise ValueError("no particles with a position and a positive weight")
    w = w / w.sum()

    n_rows, n_cols = grid_shape(bounds, cell_size_m)
    # histogram2d counts weight per box. First axis = latitude, so row 0 is the
    # southern edge; second axis = longitude, so column 0 is the western edge.
    probs, _, _ = np.histogram2d(
        lat,
        lon,
        bins=[n_rows, n_cols],
        range=[[bounds.south_deg, bounds.north_deg], [bounds.west_deg, bounds.east_deg]],
        weights=w,
    )

    if isinstance(smoothing_sigma_cells, str):
        if smoothing_sigma_cells != "auto":
            raise ValueError("smoothing_sigma_cells must be a number or 'auto'")
        sigma = auto_smoothing_sigma_cells(lat, lon, w, cell_size_m)
    else:
        sigma = smoothing_sigma_cells
    if np.max(sigma) > 0:
        from scipy.ndimage import gaussian_filter  # only needed for smoothing

        # mode="constant": weight blurred past the edge is lost from the grid,
        # and is picked up below as prob_outside.
        probs = gaussian_filter(probs, sigma=sigma, mode="constant", cval=0.0)

    # Tidy up floating-point dust so the grid passes ProbabilityGrid's
    # "everything adds up to 1" check and the JSON stays compact.
    probs = np.round(np.clip(probs, 0.0, None), 10)
    total = float(probs.sum())
    if total > 1.0:
        probs = probs / total
        total = 1.0
    return ProbabilityGrid(
        timestamp_utc=timestamp_utc,
        bounds=bounds,
        cell_size_m=cell_size_m,
        probabilities=probs.tolist(),
        prob_outside=min(1.0, max(0.0, 1.0 - total)),
    )


# ---------------------------------------------------------------------------
# Reading a grid
# ---------------------------------------------------------------------------


def containment_area_km2(grid: ProbabilityGrid, fraction: float = 0.9) -> float:
    """Area of the smallest set of cells that holds ``fraction`` of the probability.

    A handy single number for "how big is the search problem right now".
    Returns NaN if the grid holds less than that fraction in total.
    """
    probs = np.sort(grid.to_numpy().ravel())[::-1]  # biggest cells first
    running = np.cumsum(probs)
    if running[-1] < fraction:
        return float("nan")
    n_cells = int(np.searchsorted(running, fraction) + 1)
    return n_cells * grid.cell_size_m**2 / 1e6


def most_likely_cell(grid: ProbabilityGrid) -> tuple[float, float]:
    """(lat, lon) of the centre of the highest-probability cell."""
    probs = grid.to_numpy()
    row, col = np.unravel_index(int(np.argmax(probs)), probs.shape)
    lats, lons = cell_centres(grid)
    return float(lats[row]), float(lons[col])
