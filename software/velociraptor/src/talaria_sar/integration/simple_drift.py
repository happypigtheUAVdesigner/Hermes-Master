"""A straight-line drift model with the same output as Phase 3's OpenDrift run.

NOT a replacement for OpenDrift. Every particle here just moves in a straight
line (current + a fixed share of the wind + its own small random push). It
exists for two reasons:

* unit tests need a particle cloud in milliseconds, without importing OpenDrift;
* ``sar-full-demo --drift simple`` starts a few seconds sooner.

The real loop uses ``talaria_sar.drift.run_drift`` (OpenDrift's Leeway model).
Both return a ``DriftResult``, so nothing downstream can tell them apart.
"""

from __future__ import annotations

import math
from datetime import timedelta

import numpy as np

from talaria_sar.drift.inputs import ConstantCurrent, ConstantWind, DriftInputs, PointDatum
from talaria_sar.drift.model import DriftResult
from talaria_sar.geo import LocalFrame


def straight_line_drift(
    inputs: DriftInputs, leeway_fraction: float = 0.02, spread_mps: float = 0.05
) -> DriftResult:
    """Drift a particle cloud in straight lines. Point datum and constant weather only.

    ``leeway_fraction``: share of the wind speed the object is pushed downwind
    (ASSUMPTION: 2 %, the same placeholder as Phase 0's simulator).
    ``spread_mps``: 1-sigma random difference between particles' velocities.
    """
    if not isinstance(inputs.datum, PointDatum):
        raise ValueError("straight_line_drift only handles a point datum")
    if not isinstance(inputs.wind, ConstantWind) or not isinstance(inputs.current, ConstantCurrent):
        raise ValueError("straight_line_drift only handles constant wind and current")

    rng = np.random.default_rng(inputs.seed)
    n = inputs.n_particles
    # Steady velocity as (east, north). Wind direction is where it comes FROM.
    to_rad = math.radians(inputs.current.to_deg)
    downwind_rad = math.radians(inputs.wind.from_deg + 180.0)
    push = leeway_fraction * inputs.wind.speed_mps
    vel_east = inputs.current.speed_mps * math.sin(to_rad) + push * math.sin(downwind_rad)
    vel_north = inputs.current.speed_mps * math.cos(to_rad) + push * math.cos(downwind_rad)

    start_east = rng.normal(0.0, inputs.datum.radius_m, n)
    start_north = rng.normal(0.0, inputs.datum.radius_m, n)
    own_east = vel_east + rng.normal(0.0, spread_mps, n)
    own_north = vel_north + rng.normal(0.0, spread_mps, n)

    n_steps = max(1, math.ceil(inputs.duration_s / (inputs.time_step_minutes * 60.0)))
    step_s = inputs.duration_s / n_steps
    elapsed = np.arange(n_steps + 1) * step_s  # seconds since the last known time
    east = start_east[:, None] + own_east[:, None] * elapsed[None, :]
    north = start_north[:, None] + own_north[:, None] * elapsed[None, :]

    # Metres -> degrees with the small-area shortcut (fine over a few kilometres).
    frame = LocalFrame(inputs.datum.lat_deg, inputs.datum.lon_deg)
    lat_1km, lon_1km = frame.to_latlon(1000.0, 1000.0)
    deg_per_m_lat = (lat_1km - inputs.datum.lat_deg) / 1000.0
    deg_per_m_lon = (lon_1km - inputs.datum.lon_deg) / 1000.0

    return DriftResult(
        inputs=inputs,
        times_utc=[inputs.last_known_time_utc + timedelta(seconds=float(t)) for t in elapsed],
        lat_deg=inputs.datum.lat_deg + north * deg_per_m_lat,
        lon_deg=inputs.datum.lon_deg + east * deg_per_m_lon,
        stranded=np.zeros((n, n_steps + 1), dtype=bool),
        weights=np.full(n, 1.0 / n),
        object_key="STRAIGHT-LINE",
        object_description="Straight-line stand-in (not OpenDrift)",
    )
