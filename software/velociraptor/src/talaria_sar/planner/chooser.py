"""Choose the next search: which pattern, where, and how big.

The rule is simple to state:

    Fly the candidate that gives the most PROBABILITY OF SUCCESS PER MINUTE.

    probability of success (POS) = sum over cells of  P(person in cell) x POD(cell)
    minutes                      = flying to the pattern + flying the pattern

How the chooser gets there:

1. Describe the probability map as a few blobs (``blobs.py``).
2. For every blob, build CANDIDATES: parallel sweeps, expanding squares and
   sector searches of several sizes (1, 1.5 and 2 "sigmas" of the blob).
3. SHRINK each candidate until it fits the drone's remaining endurance:

       transit to the start + the pattern + flying home from its furthest point
       must fit inside (remaining endurance - reserve)

4. SCORE each candidate by painting its track onto the grid (``pod.py``).
5. Pick the best POS per minute, ignoring candidates shorter than
   ``min_task_s`` unless nothing longer fits. Without that rule "per minute"
   always wins with one tiny pass over the single best cell. A pattern that the
   battery cuts down to less than ``min_task_s`` is dropped completely: when
   only fragments fit, the answer is "return to base" (``NoFeasiblePlan``).

Why "per minute" and not "biggest POS": the drone is re-tasked after every
search, and search theory (Stone, "Theory of Optimal Search") shows that always
doing the most valuable thing next is the optimal plan for a target that is not
moving, when POD follows the exponential law used here.

LIMITS (stated, not hidden):
* The candidates are a sensible shortlist, not every possible search. The
  scoring of each one is exact for the POD model; the shortlist is a heuristic.
* The map is treated as frozen while the task is flown.
* Altitude and speed are fixed (from ``PlannerConfig``), not optimised.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np

from talaria_sar.datatypes import ProbabilityGrid, SearchPattern, SearchTask, Waypoint
from talaria_sar.planner.bayes import update_after_search
from talaria_sar.planner.blobs import Blob, find_blobs
from talaria_sar.planner.config import PlannerConfig
from talaria_sar.planner.gridmath import GridGeometry
from talaria_sar.planner.patterns import (
    expanding_square,
    expanding_square_legs_for_radius,
    flight_time_s,
    max_distance_from,
    parallel_sweep,
    sector_search,
)
from talaria_sar.planner.pod import pod_map, swath_width_m
from talaria_sar.planner.pod import sweep_width_m as effective_sweep_width_m

# The smallest a candidate may be shrunk to (as a fraction of its wanted size)
# before the planner gives up on it.
_MIN_SCALE = 0.05


class NoFeasiblePlan(RuntimeError):
    """No search fits in the remaining endurance. The drone should return home."""


# ---------------------------------------------------------------------------
# Inputs and outputs
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DroneState:
    """What the planner needs to know about the drone right now.

    This is a planner-local type, NOT one of the frozen shared messages.
    (See "Proposed schema changes" in the phase 4 notes.)
    """

    lat_deg: float
    lon_deg: float
    remaining_endurance_s: float  # flight time left in the battery, seconds
    home_lat_deg: float | None = None  # where it must be able to return to
    home_lon_deg: float | None = None  # (None = its current position)

    @property
    def home_latlon(self) -> tuple[float, float]:
        if self.home_lat_deg is None or self.home_lon_deg is None:
            return (self.lat_deg, self.lon_deg)
        return (self.home_lat_deg, self.home_lon_deg)


@dataclass
class CandidatePlan:
    """One possible search, with its score."""

    label: str  # e.g. "parallel_track on blob-1, 1.5 sigma"
    pattern: SearchPattern
    points_en: np.ndarray  # the pattern's waypoints, local (east, north) metres
    spacing_m: float  # track spacing (camera strip width for a sector search)
    scale: float  # 1.0 = the size asked for; below 1 = shrunk to fit the endurance
    transit_s: float  # flying from the drone's position to the first waypoint
    search_s: float  # flying the pattern itself
    return_s: float  # flying home from the pattern's furthest point (reserved, not scored)
    pos: float  # probability of success if this is flown
    pod: np.ndarray = field(repr=False)  # POD map, shape (rows, cols)
    too_short: bool = False  # shorter than PlannerConfig.min_task_s

    @property
    def task_s(self) -> float:
        """Time the score is divided by: transit + search."""
        return self.transit_s + self.search_s

    @property
    def pos_per_min(self) -> float:
        return self.pos / (self.task_s / 60.0)


@dataclass
class PlanResult:
    """Everything ``plan_next_task`` decided, for the caller, the figures and the notes."""

    task: SearchTask  # the shared message: send this to the drone
    chosen: CandidatePlan
    candidates: list[CandidatePlan]  # every candidate that fits, best score first
    blobs: list[Blob]
    grid_before: ProbabilityGrid
    grid_after: ProbabilityGrid  # the map if this task is flown and nothing is found
    drone: DroneState

    @property
    def pos(self) -> float:
        return self.chosen.pos

    @property
    def expected_duration_s(self) -> float:
        return self.chosen.task_s

    def summary(self) -> str:
        """A few lines of plain text describing the decision."""
        c = self.chosen
        lines = [
            f"Chosen: {c.label}",
            f"  probability of success {c.pos:.1%} in {c.task_s / 60:.1f} min "
            f"({c.pos_per_min:.1%} per minute)",
            f"  transit {c.transit_s:.0f} s, search {c.search_s:.0f} s, "
            f"{len(c.points_en)} waypoints, "
            + (
                f"camera strip {c.spacing_m:.0f} m"
                if c.pattern is SearchPattern.SECTOR
                else f"track spacing {c.spacing_m:.0f} m"
            ),
        ]
        if c.scale < 1.0:
            lines.append(f"  shrunk to {c.scale:.0%} of the wanted size to fit the endurance")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Building candidates
# ---------------------------------------------------------------------------

# A "recipe" builds a pattern at a given scale (1.0 = full size) and reports its
# track spacing: recipe(scale) -> (points, spacing).
Recipe = Callable[[float], tuple[np.ndarray, float]]


def _sweep_recipe(blob: Blob, k_sigma: float, spacing_m: float, drone_en: np.ndarray) -> Recipe:
    """Parallel sweep over the blob's +/- k-sigma box, legs along its long axis."""

    def build(scale: float) -> tuple[np.ndarray, float]:
        length = max(2.0 * k_sigma * blob.sigma_major_m * scale, 1.0)
        width = max(2.0 * k_sigma * blob.sigma_minor_m * scale, 1.0)
        # Four mirror images = four possible starting corners. Start at the nearest.
        variants = [
            parallel_sweep(
                blob.center_en, length, width, blob.axis_heading_deg, spacing_m, along, across
            )
            for along in (False, True)
            for across in (False, True)
        ]
        best = min(variants, key=lambda pts: float(np.hypot(*(pts[0] - drone_en))))
        actual_spacing = width / max(1, math.ceil(width / spacing_m - 1e-9))
        return best, actual_spacing

    return build


def _square_recipe(blob: Blob, k_sigma: float, spacing_m: float) -> Recipe:
    """Expanding square from the blob's peak out to k sigma."""
    radius = k_sigma * math.sqrt(blob.sigma_major_m * blob.sigma_minor_m)

    def build(scale: float) -> tuple[np.ndarray, float]:
        n_legs = expanding_square_legs_for_radius(radius * scale, spacing_m)
        return expanding_square(blob.peak_en, spacing_m, n_legs, blob.axis_heading_deg), spacing_m

    return build


def _sector_recipe(blob: Blob, k_sigma: float, strip_m: float, n_rounds: int) -> Recipe:
    """Sector search centred on the blob's peak, radius k sigma."""
    radius = max(k_sigma * math.sqrt(blob.sigma_major_m * blob.sigma_minor_m), strip_m)

    def build(scale: float) -> tuple[np.ndarray, float]:
        points = sector_search(blob.peak_en, radius * scale, blob.axis_heading_deg, n_rounds)
        return points, strip_m

    return build


def _candidate_recipes(
    blobs: list[Blob], config: PlannerConfig, drone_en: np.ndarray
) -> list[tuple[str, SearchPattern, Recipe]]:
    strip_m = swath_width_m(config.altitude_m, config.hfov_deg)
    recipes: list[tuple[str, SearchPattern, Recipe]] = []
    for blob in blobs:
        for k in config.size_sigmas:
            for factor in config.spacing_factors:
                spacing = factor * strip_m
                note = f"{blob.name}, {k:g} sigma" + ("" if factor == 1.0 else f", x{factor:g}")
                recipes.append(
                    (
                        f"parallel_track on {note}",
                        SearchPattern.PARALLEL_TRACK,
                        _sweep_recipe(blob, k, spacing, drone_en),
                    )
                )
                recipes.append(
                    (
                        f"expanding_square on {note}",
                        SearchPattern.EXPANDING_SQUARE,
                        _square_recipe(blob, k, spacing),
                    )
                )
            if blob.name != "all":  # a sector search over the whole map makes no sense
                recipes.append(
                    (
                        f"sector on {blob.name}, {k:g} sigma",
                        SearchPattern.SECTOR,
                        _sector_recipe(blob, k, strip_m, config.sector_rounds),
                    )
                )
    return recipes


# ---------------------------------------------------------------------------
# Fitting a candidate into the endurance, and scoring it
# ---------------------------------------------------------------------------


def _times(
    points: np.ndarray, drone_en: np.ndarray, home_en: np.ndarray, config: PlannerConfig
) -> tuple[float, float, float]:
    """(transit, search, return) times in seconds for a pattern."""
    transit_s = float(np.hypot(*(points[0] - drone_en))) / config.speed_mps
    # The first waypoint is a corner too (the drone arrives from its transit leg).
    search_s = flight_time_s(points, config.speed_mps, config.turn_time_s) + config.turn_time_s
    # Conservative: enough to get home from the FURTHEST point of the pattern,
    # so the drone can break off at any moment and still make it back.
    return_s = max_distance_from(points, tuple(home_en)) / config.speed_mps
    return transit_s, search_s, return_s


def _fit_to_endurance(
    recipe: Recipe,
    drone_en: np.ndarray,
    home_en: np.ndarray,
    usable_s: float,
    config: PlannerConfig,
) -> tuple[np.ndarray, float, float] | None:
    """Largest version of a pattern that fits. Returns (points, spacing, scale) or None."""

    def fits(scale: float) -> tuple[np.ndarray, float] | None:
        points, spacing = recipe(scale)
        total_s = sum(_times(points, drone_en, home_en, config))
        return (points, spacing) if total_s <= usable_s else None

    full = fits(1.0)
    if full is not None:
        return full[0], full[1], 1.0
    best = fits(_MIN_SCALE)
    if best is None:
        return None  # even the smallest version is too much
    # Bisection: keep halving the gap between a size that fits and one that does not.
    low, high = _MIN_SCALE, 1.0
    for _ in range(12):
        middle = (low + high) / 2.0
        attempt = fits(middle)
        if attempt is None:
            high = middle
        else:
            low, best = middle, attempt
    return best[0], best[1], low


def _usable_endurance_s(drone: DroneState, config: PlannerConfig) -> float:
    return drone.remaining_endurance_s - config.reserve_s


# ---------------------------------------------------------------------------
# The main entry point
# ---------------------------------------------------------------------------


def plan_next_task(
    grid: ProbabilityGrid,
    drone: DroneState,
    config: PlannerConfig | None = None,
    now_utc: datetime | None = None,
    task_id: str | None = None,
) -> PlanResult:
    """Choose the next search for this probability map and drone state.

    Raises ``NoFeasiblePlan`` if nothing fits in the remaining endurance (the
    drone should fly home) or if the grid holds no probability to search for.
    """
    config = config or PlannerConfig()
    now_utc = now_utc or datetime.now(UTC)
    geom = GridGeometry.from_grid(grid)
    probs = grid.to_numpy()

    drone_en = np.array(geom.to_local(drone.lat_deg, drone.lon_deg))
    home_en = np.array(geom.to_local(*drone.home_latlon))
    usable_s = _usable_endurance_s(drone, config)

    blobs = find_blobs(grid, config)
    if not blobs:
        raise NoFeasiblePlan("the probability grid is empty: there is nothing to search for")

    candidates: list[CandidatePlan] = []
    for label, pattern, recipe in _candidate_recipes(blobs, config, drone_en):
        fitted = _fit_to_endurance(recipe, drone_en, home_en, usable_s, config)
        if fitted is None:
            continue
        points, spacing, scale = fitted
        transit_s, search_s, return_s = _times(points, drone_en, home_en, config)
        if scale < 1.0 and search_s < config.min_task_s:
            # The battery only allows a fragment of this pattern. Flying out for
            # a few seconds of searching is not worth it: better to go home.
            continue
        # Score the whole flown track, including the transit leg (the camera is on).
        pod = pod_map(geom, np.vstack([drone_en, points]), config)
        candidates.append(
            CandidatePlan(
                label=label,
                pattern=pattern,
                points_en=points,
                spacing_m=spacing,
                scale=scale,
                transit_s=transit_s,
                search_s=search_s,
                return_s=return_s,
                pos=float((probs * pod).sum()),
                pod=pod,
                too_short=search_s < config.min_task_s,
            )
        )

    if not candidates:
        raise NoFeasiblePlan(
            f"no search pattern fits: {drone.remaining_endurance_s:.0f} s of endurance left, "
            f"{config.reserve_s:.0f} s of it is reserve. Return to base."
        )

    candidates.sort(key=lambda c: c.pos_per_min, reverse=True)
    long_enough = [c for c in candidates if not c.too_short]
    chosen = (long_enough or candidates)[0]

    created = now_utc
    waypoints = []
    for east, north in chosen.points_en:
        lat, lon = geom.to_latlon(float(east), float(north))
        waypoints.append(Waypoint(lat_deg=lat, lon_deg=lon, alt_m=config.altitude_m))
    task = SearchTask(
        task_id=task_id or f"task-{created:%Y%m%dT%H%M%S}-{chosen.pattern.value}",
        created_utc=created,
        pattern=chosen.pattern,
        waypoints=waypoints,
        altitude_m=config.altitude_m,
        speed_mps=config.speed_mps,
        # Schema 1.1 keeps the two widths apart: how much sea one pass really
        # searches (sweep width) and how far apart the legs are (track spacing).
        sweep_width_m=effective_sweep_width_m(config),
        track_spacing_m=chosen.spacing_m,
        expected_duration_s=chosen.task_s,
        probability_of_success=min(1.0, max(0.0, chosen.pos)),
    )
    return PlanResult(
        task=task,
        chosen=chosen,
        candidates=candidates,
        blobs=blobs,
        grid_before=grid,
        grid_after=update_after_search(grid, chosen.pod),
        drone=drone,
    )


def orbit_task(
    lat_deg: float,
    lon_deg: float,
    config: PlannerConfig | None = None,
    now_utc: datetime | None = None,
    task_id: str | None = None,
    radius_m: float = 10.0,
) -> SearchTask:
    """The "hold over the person and wait for a human" task for a CONFIRMED detection.

    One waypoint: the confirmed position. The drone does nothing else on its own.
    ``radius_m`` is the circle radius. ASSUMPTION: 10 m keeps the person inside
    a straight-down 73 degree camera's picture from 40 m (the picture reaches
    about 16 m either side of the drone on its short side).
    """
    config = config or PlannerConfig()
    created = now_utc or datetime.now(UTC)
    return SearchTask(
        task_id=task_id or f"task-{created:%Y%m%dT%H%M%S}-orbit",
        created_utc=created,
        pattern=SearchPattern.ORBIT,
        waypoints=[Waypoint(lat_deg=lat_deg, lon_deg=lon_deg, alt_m=config.altitude_m)],
        altitude_m=config.altitude_m,
        speed_mps=config.speed_mps,
        sweep_width_m=swath_width_m(config.altitude_m, config.hfov_deg),
        orbit_radius_m=radius_m,
    )
