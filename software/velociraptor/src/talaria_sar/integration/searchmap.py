"""The live probability map: Phase 3's drifting particles plus Phase 4's search maths.

THE PROBLEM THIS SOLVES. Phase 3 predicts where the person drifts. Phase 4
says "we searched here and found nothing, so they are less likely to be here".
Earlier notes warned that the two must be joined carefully: if the search
result were stored in a grid, the next drift prediction would rebuild the grid
from scratch and forget the search.

THE ANSWER (the one both phases recommended). Keep ONE particle cloud for the
whole mission. Every particle is one "possible person" with a weight. After a
search leg, each particle that was inside the camera strip while the drone
passed has its weight multiplied by (1 - probability of detection). Because
the particles carry their own weights as they drift, every later map already
includes every earlier search. This is Bayes' rule applied particle by particle:

    new weight = old weight x P(not seen | person was at this particle)

The detection numbers are Phase 4's (``planner.pod``): one pass over a point
gives coverage = sweep width / strip width, and POD = 1 - exp(-coverage).

No new message type was needed for "we looked here": the drone's own track
(positions with times) is the record of where it looked.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np

from talaria_sar.datatypes import GeoBounds, ProbabilityGrid
from talaria_sar.drift.grid import bin_particles
from talaria_sar.drift.model import DriftResult
from talaria_sar.geo import LocalFrame
from talaria_sar.planner.config import PlannerConfig
from talaria_sar.planner.pod import pod_from_coverage, swath_width_m, sweep_width_m

#: Track pieces shorter than this are skipped (a hovering drone is not sweeping).
MIN_SEGMENT_M = 0.5


@dataclass(frozen=True)
class TrackPoint:
    """Where the drone was at one moment while its camera was searching."""

    time_utc: datetime
    lat_deg: float
    lon_deg: float
    alt_m: float


@dataclass(frozen=True)
class SearchUpdate:
    """What one ``apply_search`` call did."""

    probability_covered: float  # chance the person WOULD have been seen, had they been there
    track_length_m: float
    particles_touched: int


class SearchMap:
    """Phase 3's particle cloud, updated by searches. See the module docstring."""

    def __init__(
        self,
        drift: DriftResult,
        planner_config: PlannerConfig | None = None,
        bounds: GeoBounds | None = None,
    ) -> None:
        self.drift = drift
        self.config = planner_config or PlannerConfig()
        #: The grid area, fixed for the whole mission so that maps line up.
        self.bounds = bounds or drift.bounds()
        centre_lat = (self.bounds.south_deg + self.bounds.north_deg) / 2.0
        centre_lon = (self.bounds.west_deg + self.bounds.east_deg) / 2.0
        self._frame = LocalFrame(centre_lat, centre_lon)
        # Metres per degree at the grid centre (used by ``_particles_local``).
        self._m_per_deg_lat = self._frame.to_local(centre_lat + 0.001, centre_lon)[1] / 0.001
        self._m_per_deg_lon = self._frame.to_local(centre_lat, centre_lon + 0.001)[0] / 0.001
        self._t0 = drift.times_utc[0]
        self._times_s = np.array([(t - self._t0).total_seconds() for t in drift.times_utc])
        #: Running total: chance that the searches so far would have found the
        #: person if the map was right. 0 before any search.
        self.cumulative_pos = 0.0

    # -- reading the map ------------------------------------------------------

    @property
    def weights(self) -> np.ndarray:
        return self.drift.weights

    def particles_at(self, when_utc: datetime) -> tuple[np.ndarray, np.ndarray]:
        """(lat, lon) of every particle at ``when_utc``.

        The drift model stores positions every few minutes; in between they are
        joined by straight lines. Before the first step or after the last one
        the nearest stored position is used.
        """
        t = (when_utc - self._t0).total_seconds()
        t = float(np.clip(t, self._times_s[0], self._times_s[-1]))
        after = int(np.searchsorted(self._times_s, t, side="right"))
        after = min(max(after, 1), len(self._times_s) - 1)
        before = after - 1
        span = self._times_s[after] - self._times_s[before]
        share = 0.0 if span <= 0 else (t - self._times_s[before]) / span
        lat = self.drift.lat_deg[:, before] * (1 - share) + self.drift.lat_deg[:, after] * share
        lon = self.drift.lon_deg[:, before] * (1 - share) + self.drift.lon_deg[:, after] * share
        return lat, lon

    def grid_at(self, when_utc: datetime, smoothing_sigma_cells: float = 0.0) -> ProbabilityGrid:
        """The probability map at ``when_utc``, including every search so far.

        No blur by default: Phase 3 warned that its automatic blur is wider
        than a camera strip and would smear probability back into sea that has
        just been searched.
        """
        lat, lon = self.particles_at(when_utc)
        return bin_particles(
            lat,
            lon,
            bounds=self.bounds,
            cell_size_m=self.drift.inputs.cell_size_m,
            timestamp_utc=when_utc,
            weights=self.drift.weights,
            smoothing_sigma_cells=smoothing_sigma_cells,
        )

    def best_guess(self, when_utc: datetime) -> tuple[float, float]:
        """Weighted average position of the cloud: (lat, lon)."""
        lat, lon = self.particles_at(when_utc)
        w = self.drift.weights
        return float(np.sum(w * lat)), float(np.sum(w * lon))

    def mean_drift_m(self, from_utc: datetime, to_utc: datetime) -> tuple[float, float]:
        """How far the AVERAGE particle drifts between two moments, as (east, north) metres.

        Every particle counts equally here (search results are ignored): this is
        "how the water moves things", not "where the person probably is".
        """
        east_0, north_0 = self._particles_local(from_utc)
        east_1, north_1 = self._particles_local(to_utc)
        return float(np.mean(east_1 - east_0)), float(np.mean(north_1 - north_0))

    # -- updating it ----------------------------------------------------------

    def coverage_of_track(self, track: list[TrackPoint]) -> tuple[np.ndarray, float]:
        """Coverage collected by every particle from a flown track, and the track's length.

        For each short piece of track (between two neighbouring points) the
        camera sweeps a rectangle: as long as the piece, as wide as the camera
        strip. A particle inside that rectangle AT THAT MOMENT (particles drift
        while the drone flies) collects ``sweep width / strip width`` of
        coverage. Flying over the same particle twice collects twice as much.
        """
        coverage = np.zeros(self.drift.n_particles)
        length_m = 0.0
        for start, end in zip(track[:-1], track[1:], strict=True):
            a = np.array(self._frame.to_local(start.lat_deg, start.lon_deg))
            b = np.array(self._frame.to_local(end.lat_deg, end.lon_deg))
            piece = b - a
            piece_m = float(np.hypot(piece[0], piece[1]))
            if piece_m < MIN_SEGMENT_M:
                continue
            length_m += piece_m
            altitude = (start.alt_m + end.alt_m) / 2.0
            strip_m = swath_width_m(altitude, self.config.hfov_deg)
            sweep_m = sweep_width_m(self.config, altitude)

            middle = start.time_utc + (end.time_utc - start.time_utc) / 2
            east, north = self._particles_local(middle)
            direction = piece / piece_m
            along = (east - a[0]) * direction[0] + (north - a[1]) * direction[1]
            across = (east - a[0]) * direction[1] - (north - a[1]) * direction[0]
            inside = (along >= 0.0) & (along < piece_m) & (np.abs(across) <= strip_m / 2.0)
            coverage[inside] += sweep_m / strip_m
        return coverage, length_m

    def apply_search(self, track: list[TrackPoint]) -> SearchUpdate:
        """Update the map for a track that was flown WITHOUT finding the person."""
        if len(track) < 2:
            return SearchUpdate(0.0, 0.0, 0)
        coverage, length_m = self.coverage_of_track(track)
        pod = pod_from_coverage(coverage, self.config.detection_curve)
        old = self.drift.weights
        covered = float(np.sum(old * pod))  # P(seen), had the map been right
        survived = old * (1.0 - pod)
        if survived.sum() <= 0.0:
            # Every particle was searched with certainty. The detection model
            # never gives exactly 1, so this means the inputs are wrong.
            raise ValueError("the search removed all probability from the map")
        self.drift = self.drift.with_weights(survived)
        # Chance of having found the person by now, over all searches so far.
        self.cumulative_pos = 1.0 - (1.0 - self.cumulative_pos) * (1.0 - covered)
        return SearchUpdate(covered, length_m, int(np.count_nonzero(coverage)))

    def _particles_local(self, when_utc: datetime) -> tuple[np.ndarray, np.ndarray]:
        """Particle positions as (east, north) metres from the centre of the grid."""
        lat, lon = self.particles_at(when_utc)
        # Small-area shortcut: one degree of latitude is a fixed number of
        # metres, one degree of longitude shrinks with cos(latitude). Over the
        # few kilometres of a search area this is accurate to centimetres, and
        # far faster than converting 5000 points one by one.
        north = (lat - self._frame.origin_lat_deg) * self._m_per_deg_lat
        east = (lon - self._frame.origin_lon_deg) * self._m_per_deg_lon
        return east, north
