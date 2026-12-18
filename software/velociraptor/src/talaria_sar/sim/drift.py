"""The hidden person, drifting with wind and current.

This is a deliberately simple stand-in:

    velocity = current + leeway_fraction x wind + random wander

The drift phase replaces it with OpenDrift's Leeway model, which uses measured
coefficients for each object type (person in water, life raft, ...).
"""

from __future__ import annotations

import math

import numpy as np

from talaria_sar.sim.config import SimConfig


def direction_to_vector(speed: float, heading_to_deg: float) -> tuple[float, float]:
    """Speed + compass direction of travel -> (east, north) components."""
    angle = math.radians(heading_to_deg)
    return speed * math.sin(angle), speed * math.cos(angle)


def steady_drift_velocity(config: SimConfig) -> tuple[float, float]:
    """The non-random part of the drift, as (east, north) metres per second."""
    current_e, current_n = direction_to_vector(config.current_speed_mps, config.current_to_deg)
    # Wind direction is where it comes FROM, so it pushes things the opposite way.
    wind_e, wind_n = direction_to_vector(config.wind_speed_mps, config.wind_from_deg + 180.0)
    return (
        current_e + config.leeway_fraction * wind_e,
        current_n + config.leeway_fraction * wind_n,
    )


class DriftingPerson:
    """A person in the water. Position is (east_m, north_m) in the local frame."""

    def __init__(
        self, east_m: float, north_m: float, config: SimConfig, rng: np.random.Generator
    ) -> None:
        self.east_m = east_m
        self.north_m = north_m
        self._velocity = steady_drift_velocity(config)
        self._jitter = config.drift_jitter_m_per_sqrt_s
        self._rng = rng
        # Which way the body points (compass degrees). Fixed for the whole run.
        self.heading_deg = float(rng.uniform(0.0, 360.0))

    def step(self, dt_s: float) -> None:
        """Move the person forward in time by ``dt_s`` seconds."""
        wander_e, wander_n = self._rng.normal(0.0, self._jitter * math.sqrt(dt_s), size=2)
        self.east_m += self._velocity[0] * dt_s + float(wander_e)
        self.north_m += self._velocity[1] * dt_s + float(wander_n)
