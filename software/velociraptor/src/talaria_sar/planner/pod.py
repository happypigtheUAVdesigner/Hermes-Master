"""Probability of detection (POD): if the person is in this cell, how likely is
it that flying this track finds them?

The model, step by step (every step is a function below):

1. CAMERA STRIP. Looking straight down from altitude h with a horizontal field
   of view HFOV, the camera sees a strip of sea of width

       strip = 2 x h x tan(HFOV / 2)            (59 m at 40 m with a 73 degree lens)

2. PIXELS ON THE PERSON. The strip is ``image_width_px`` pixels wide, so a person
   of length L covers ``L / (strip / image_width_px)`` pixels. Higher = wider
   strip but a smaller person.

3. DETECTOR RECALL. The chance the onboard detector flags the person on one pass,
   as an S-shaped curve of pixels on the person (few pixels -> it misses).

4. SEA STATE. Whitecaps and spray hide people. A factor from 1.0 (calm) down to
   0.2 (near gale), from the Beaufort wind force.

5. SWEEP WIDTH. The standard search-theory number that rolls all of that into
   one width:

       W = strip x recall x sea_state_factor

   Read it as: "an imperfect sensor that sees a 59 m strip is worth a perfect
   sensor that sees a W-metre strip".

6. COVERAGE. For one grid cell: coverage = W x (track length over the cell) / cell area.
   With evenly spaced legs this equals W / track spacing, the IAMSAR "coverage factor".

7. POD. ``POD = 1 - exp(-coverage)`` by default (see ``PlannerConfig.detection_curve``).

ASSUMPTIONS (documented, not hidden):
* The camera looks straight down and is on a gimbal. A tilted camera sees a
  trapezium, not a strip; this model does not handle that.
* Detection chance is the same everywhere across the strip (no fall-off at the edges).
* Several frames see the same patch of sea during a pass (about 3 at 10 m/s and
  1 frame per second). Their combined effect is folded into ``recall_max``
  rather than modelled frame by frame.
* The person does not move during the task. Phase 3's drift model moves the map
  between tasks.
* The recall curve and the sea-state table are placeholders (see config.py).
"""

from __future__ import annotations

import math

import numpy as np
from scipy.special import erf

from talaria_sar.datatypes import ProbabilityGrid, SearchTask
from talaria_sar.planner.config import SEA_STATE_FACTOR_BY_BEAUFORT, PlannerConfig
from talaria_sar.planner.gridmath import GridGeometry

# ---------------------------------------------------------------------------
# Steps 1-5: from altitude, camera and sea state to a sweep width
# ---------------------------------------------------------------------------


def swath_width_m(altitude_m: float, hfov_deg: float) -> float:
    """Width of the strip of sea a straight-down camera sees (step 1)."""
    return 2.0 * altitude_m * math.tan(math.radians(hfov_deg) / 2.0)


def pixels_on_target(config: PlannerConfig, altitude_m: float | None = None) -> float:
    """How many pixels long the person is in the image (step 2)."""
    altitude = config.altitude_m if altitude_m is None else altitude_m
    metres_per_pixel = swath_width_m(altitude, config.hfov_deg) / config.image_width_px
    return config.target_length_m / metres_per_pixel


def detector_recall(config: PlannerConfig, altitude_m: float | None = None) -> float:
    """Chance the onboard detector flags a person who is in the strip (step 3)."""
    pixels = pixels_on_target(config, altitude_m)
    return config.recall_max / (
        1.0 + math.exp(-(pixels - config.recall_half_px) / config.recall_slope_px)
    )


def sea_state_factor(beaufort: int) -> float:
    """How much of the detector's performance survives this sea state (step 4)."""
    if beaufort < 0:
        raise ValueError("Beaufort force cannot be negative")
    return SEA_STATE_FACTOR_BY_BEAUFORT[min(beaufort, len(SEA_STATE_FACTOR_BY_BEAUFORT) - 1)]


def sweep_width_m(config: PlannerConfig, altitude_m: float | None = None) -> float:
    """Effective sweep width W in metres (step 5)."""
    altitude = config.altitude_m if altitude_m is None else altitude_m
    return (
        swath_width_m(altitude, config.hfov_deg)
        * detector_recall(config, altitude)
        * sea_state_factor(config.sea_state_beaufort)
    )


# ---------------------------------------------------------------------------
# Step 6: paint a flown track onto the grid as coverage
# ---------------------------------------------------------------------------


def coverage_map(
    geom: GridGeometry,
    track_en: np.ndarray,
    strip_width_m: float,
    sweep_m: float,
    sample_m: float = 5.0,
) -> np.ndarray:
    """Coverage of every grid cell by a flown track.

    ``track_en`` is the track as an array of shape (N, 2): (east, north) metres
    in the grid's local frame, flown in straight lines in order.

    How it works: walk along the track in ``sample_m`` steps. Each step sweeps an
    area of ``sweep_m x step`` (the "search effort"). That effort is shared out
    evenly across the camera strip and added to whichever cells it lands in.
    Coverage of a cell = effort landed in it / its area. Cells crossed twice
    (overlapping legs, the centre of a sector search) simply collect more.
    """
    track = np.asarray(track_en, dtype=float).reshape(-1, 2)
    n_cells = geom.rows * geom.cols
    effort = np.zeros(n_cells)  # one number per cell, flattened: index = row x cols + col
    if len(track) < 2:
        return effort.reshape(geom.rows, geom.cols)

    # Points across the strip. About 20 per cell width, so that a cell the strip
    # only partly covers gets close to the right share (error of a few per cent).
    n_across = max(8, math.ceil(strip_width_m / (geom.cell_size_m / 20.0)))
    offsets = ((np.arange(n_across) + 0.5) / n_across - 0.5) * strip_width_m

    for start, end in zip(track[:-1], track[1:], strict=True):
        leg = end - start
        length = float(np.hypot(leg[0], leg[1]))
        if length < 1e-9:
            continue
        n_steps = max(1, math.ceil(length / sample_m))
        step = length / n_steps
        along = (np.arange(n_steps) + 0.5) / n_steps
        mids = start + along[:, None] * leg  # centre of each step, shape (n_steps, 2)
        direction = leg / length
        right = np.array([direction[1], -direction[0]])  # 90 degrees right of the track
        points = mids[:, None, :] + offsets[None, :, None] * right  # (n_steps, n_across, 2)

        row, col = geom.cell_index(points[..., 0], points[..., 1])
        inside = (row >= 0) & (row < geom.rows) & (col >= 0) & (col < geom.cols)
        # Count how many points landed in each cell (bincount), and give every
        # point the same small share of the effort.
        cell_number = row[inside] * geom.cols + col[inside]
        effort += np.bincount(cell_number, minlength=n_cells) * (sweep_m * step / n_across)

    return effort.reshape(geom.rows, geom.cols) / geom.cell_area_m2


# ---------------------------------------------------------------------------
# Step 7: coverage -> probability of detection
# ---------------------------------------------------------------------------


def pod_from_coverage(coverage: np.ndarray, curve: str = "exponential") -> np.ndarray:
    """Turn coverage into probability of detection (0 to 1) with the chosen curve."""
    coverage = np.asarray(coverage, dtype=float)
    if curve == "exponential":
        return 1.0 - np.exp(-coverage)
    if curve == "inverse_cube":
        return erf(math.sqrt(math.pi) / 2.0 * coverage)
    raise ValueError(f"unknown detection curve {curve!r}")


def pod_map(
    geom: GridGeometry,
    track_en: np.ndarray,
    config: PlannerConfig,
    altitude_m: float | None = None,
) -> np.ndarray:
    """POD for every cell after flying ``track_en`` (local metres). Shape (rows, cols)."""
    altitude = config.altitude_m if altitude_m is None else altitude_m
    coverage = coverage_map(
        geom,
        track_en,
        strip_width_m=swath_width_m(altitude, config.hfov_deg),
        sweep_m=sweep_width_m(config, altitude),
        sample_m=config.track_sample_m,
    )
    return pod_from_coverage(coverage, config.detection_curve)


def pod_map_for_latlon_track(
    grid: ProbabilityGrid,
    latlon_track: list[tuple[float, float]],
    config: PlannerConfig,
    altitude_m: float | None = None,
) -> np.ndarray:
    """POD map for a track given as (lat, lon) points.

    Use this with the track the drone ACTUALLY flew (for example the positions
    of its frames), which may be only part of the planned task.
    """
    geom = GridGeometry.from_grid(grid)
    return pod_map(geom, geom.points_to_local(latlon_track), config, altitude_m)


def pod_map_for_task(
    grid: ProbabilityGrid,
    task: SearchTask,
    config: PlannerConfig,
    start_latlon: tuple[float, float] | None = None,
) -> np.ndarray:
    """POD map for flying a whole ``SearchTask``.

    If ``start_latlon`` (where the drone is before the task) is given, the
    transit leg to the first waypoint is counted too: the camera is on then as well.
    """
    track = [(w.lat_deg, w.lon_deg) for w in task.waypoints]
    if start_latlon is not None:
        track.insert(0, start_latlon)
    return pod_map_for_latlon_track(grid, track, config, altitude_m=task.altitude_m)
