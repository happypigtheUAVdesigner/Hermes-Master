"""Made-up probability maps for developing and testing the planner.

Phase 3 (the drift model) will produce the real ``ProbabilityGrid``. Until then
these give the three shapes a drift model typically produces:

* ``single_blob_grid()``  one round blob: a good last-known position.
* ``two_blob_grid()``     two separate blobs: two possible scenarios
                          (for example "fell in here" or "fell in there").
* ``smear_grid()``        a long thin streak: uncertain time in the water, so the
                          person could be anywhere along the drift line.

All of them are sums of bell-shaped (Gaussian) bumps and are real
``ProbabilityGrid`` objects, so anything that accepts the fixture grids accepts these.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np

from talaria_sar.datatypes import GeoBounds, ProbabilityGrid
from talaria_sar.geo import LocalFrame

# Same reference point and start time as the simulator (talaria_sar.sim.config).
DEFAULT_ORIGIN_LAT_DEG = 1.2600
DEFAULT_ORIGIN_LON_DEG = 104.1200
DEFAULT_TIME_UTC = datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC)


@dataclass(frozen=True)
class Bump:
    """One bell-shaped bump of probability."""

    weight: float  # share of the total probability (the weights are scaled to add up to 1)
    east_m: float  # centre, metres east of the grid centre
    north_m: float  # centre, metres north of the grid centre
    sigma_major_m: float  # spread along the long axis (1 standard deviation)
    sigma_minor_m: float  # spread across it
    axis_heading_deg: float = 0.0  # compass direction of the long axis (0 = north-south)


def gaussian_mixture_grid(
    bumps: list[Bump],
    size_m: float = 2000.0,
    cell_size_m: float = 50.0,
    origin_lat_deg: float = DEFAULT_ORIGIN_LAT_DEG,
    origin_lon_deg: float = DEFAULT_ORIGIN_LON_DEG,
    timestamp_utc: datetime = DEFAULT_TIME_UTC,
) -> ProbabilityGrid:
    """Build a square ``ProbabilityGrid`` from a list of bumps.

    Whatever probability falls off the edge of the grid goes into ``prob_outside``.
    """
    if not bumps:
        raise ValueError("need at least one bump")
    n = int(round(size_m / cell_size_m))
    half = n * cell_size_m / 2.0
    centres = -half + cell_size_m * (np.arange(n) + 0.5)
    east, north = np.meshgrid(centres, centres)  # row 0 = south, column 0 = west

    total_weight = sum(b.weight for b in bumps)
    probs = np.zeros((n, n))
    for b in bumps:
        # Distance from the bump centre, measured along and across its long axis.
        heading = math.radians(b.axis_heading_deg)
        d_east, d_north = east - b.east_m, north - b.north_m
        along = d_east * math.sin(heading) + d_north * math.cos(heading)
        across = d_east * math.cos(heading) - d_north * math.sin(heading)
        density = np.exp(-0.5 * ((along / b.sigma_major_m) ** 2 + (across / b.sigma_minor_m) ** 2))
        density /= 2.0 * math.pi * b.sigma_major_m * b.sigma_minor_m
        # Probability in a cell = density at its centre x cell area.
        probs += (b.weight / total_weight) * density * cell_size_m**2

    # Sampling a bump at cell centres can add up to a hair over 1: scale that away.
    in_grid = float(probs.sum())
    if in_grid > 1.0:
        probs /= in_grid
        in_grid = 1.0

    frame = LocalFrame(origin_lat_deg, origin_lon_deg)
    south, west = frame.to_latlon(-half, -half)
    north_lat, east_lon = frame.to_latlon(half, half)
    return ProbabilityGrid(
        timestamp_utc=timestamp_utc,
        bounds=GeoBounds(south_deg=south, west_deg=west, north_deg=north_lat, east_deg=east_lon),
        cell_size_m=cell_size_m,
        probabilities=probs.tolist(),
        prob_outside=max(0.0, 1.0 - in_grid),
    )


def single_blob_grid() -> ProbabilityGrid:
    """One round blob, a little north-east of the grid centre."""
    return gaussian_mixture_grid([Bump(1.0, 150.0, 100.0, 160.0, 160.0)])


def two_blob_grid() -> ProbabilityGrid:
    """Two separate blobs: a bigger one in the west, a smaller one in the east."""
    return gaussian_mixture_grid(
        [
            Bump(0.6, -450.0, -250.0, 130.0, 130.0),
            Bump(0.4, 450.0, 350.0, 110.0, 110.0),
        ]
    )


def smear_grid() -> ProbabilityGrid:
    """A long thin streak running south-west to north-east (compass 060 / 240)."""
    return gaussian_mixture_grid([Bump(1.0, 0.0, 0.0, 480.0, 70.0, axis_heading_deg=60.0)])


SYNTHETIC_GRIDS = {
    "blob": single_blob_grid,
    "two-blobs": two_blob_grid,
    "smear": smear_grid,
}
