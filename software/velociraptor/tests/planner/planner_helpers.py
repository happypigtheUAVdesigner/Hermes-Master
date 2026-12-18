"""Shared helpers for the planner tests (imported by name, so the file name is unique)."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np

from talaria_sar.datatypes import GeoBounds, ProbabilityGrid
from talaria_sar.geo import LocalFrame
from talaria_sar.planner import DroneState, GridGeometry


def make_grid(probabilities, cell_size_m: float = 50.0, prob_outside: float | None = None):
    """A ``ProbabilityGrid`` from a nested list / array, centred on the sim origin."""
    probs = np.asarray(probabilities, dtype=float)
    rows, cols = probs.shape
    frame = LocalFrame(1.26, 104.12)
    south, west = frame.to_latlon(-cols * cell_size_m / 2.0, -rows * cell_size_m / 2.0)
    north, east = frame.to_latlon(cols * cell_size_m / 2.0, rows * cell_size_m / 2.0)
    if prob_outside is None:
        prob_outside = max(0.0, 1.0 - float(probs.sum()))
    return ProbabilityGrid(
        timestamp_utc=datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC),
        bounds=GeoBounds(south_deg=south, west_deg=west, north_deg=north, east_deg=east),
        cell_size_m=cell_size_m,
        probabilities=probs.tolist(),
        prob_outside=prob_outside,
    )


def drone_at_south_west(grid: ProbabilityGrid, endurance_s: float = 1200.0) -> DroneState:
    """A drone (and its home) 100 m inside the grid's south-west corner."""
    geom = GridGeometry.from_grid(grid)
    lat, lon = geom.to_latlon(geom.west_m + 100.0, geom.south_m + 100.0)
    return DroneState(lat, lon, endurance_s, lat, lon)
