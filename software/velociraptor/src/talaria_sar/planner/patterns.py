"""The three IAMSAR search patterns, as lists of points in local metres.

Every function returns a numpy array of shape (N, 2): (east, north) metres,
flown in straight lines in order. Nothing here knows about probability, GPS or
endurance: this file is pure geometry. ``chooser.py`` decides where to put a
pattern, how big to make it and converts it to latitude / longitude.

Directions are compass headings: 0 = north, 90 = east, clockwise.

    EXPANDING SQUARE (IAMSAR "SS")      SECTOR (IAMSAR "VS")       PARALLEL SWEEP ("PS")

        +-----------+                      \\      |                 +---------------->
        |  +-----+  |                       \\     |                                  |
        |  |  +  |  |                 -------+-----+-------          <---------------+
        |  +--+  |  |                        |      \\               |
        +--------+  v                        |       \\              +---------------->

    best guess is one point,          best guess is one point,     the person could be
    small uncertainty: spiral         very small uncertainty:      anywhere in a box:
    outwards from it                  cross it again and again     mow the lawn
"""

from __future__ import annotations

import math

import numpy as np


def heading_vector(heading_deg: float) -> np.ndarray:
    """Unit vector (east, north) pointing along a compass heading."""
    angle = math.radians(heading_deg)
    return np.array([math.sin(angle), math.cos(angle)])


def _fly_legs(start: np.ndarray, legs: list[tuple[float, float]]) -> np.ndarray:
    """Start at ``start`` and fly each (length_m, heading_deg) leg in turn."""
    points = [np.asarray(start, dtype=float)]
    for length_m, heading_deg in legs:
        points.append(points[-1] + length_m * heading_vector(heading_deg))
    return np.array(points)


# ---------------------------------------------------------------------------
# Expanding square
# ---------------------------------------------------------------------------


def expanding_square(
    center_en: tuple[float, float],
    spacing_m: float,
    n_legs: int,
    first_heading_deg: float = 0.0,
) -> np.ndarray:
    """Square spiral outwards from ``center_en``.

    Leg lengths go S, S, 2S, 2S, 3S, 3S, ... (S = ``spacing_m``) and every turn
    is 90 degrees to the right, exactly as in the IAMSAR manual. After every
    4 legs the spiral has grown by one more ring, ``spacing_m`` wider all round.
    """
    if spacing_m <= 0:
        raise ValueError("spacing_m must be positive")
    if n_legs < 1:
        raise ValueError("an expanding square needs at least one leg")
    legs = [((k // 2 + 1) * spacing_m, first_heading_deg + 90.0 * k) for k in range(n_legs)]
    return _fly_legs(np.asarray(center_en, dtype=float), legs)


def expanding_square_legs_for_radius(radius_m: float, spacing_m: float) -> int:
    """How many legs it takes for the spiral to reach ``radius_m`` from the centre.

    Never fewer than 4 (one full ring): less than that is not a search pattern.
    """
    return max(4, round(4.0 * radius_m / spacing_m))


# ---------------------------------------------------------------------------
# Sector search
# ---------------------------------------------------------------------------


def sector_search(
    center_en: tuple[float, float],
    radius_m: float,
    first_heading_deg: float = 0.0,
    n_rounds: int = 1,
) -> np.ndarray:
    """Three passes through ``center_en`` (the datum), 60 degrees apart.

    One round, with R = ``radius_m``: fly out R, then turn right 120 degrees
    six times, flying R, 2R, R, 2R, R, R. Each 2R leg goes straight through the
    datum. The pattern ends back on the datum and is 9R long.

    ``n_rounds=2`` flies it a second time rotated 30 degrees to the right, which
    fills the gaps between the first round's legs (the standard IAMSAR repeat).

    The middle is covered many times and the rim only thinly, so this suits a
    tight, confident datum.
    """
    if radius_m <= 0:
        raise ValueError("radius_m must be positive")
    if n_rounds < 1:
        raise ValueError("n_rounds must be at least 1")
    center = np.asarray(center_en, dtype=float)
    rounds = []
    for i in range(n_rounds):
        h = first_heading_deg + 30.0 * i
        legs = [
            (radius_m, h),
            (radius_m, h + 120.0),
            (2.0 * radius_m, h + 240.0),
            (radius_m, h + 360.0),
            (2.0 * radius_m, h + 480.0),
            (radius_m, h + 600.0),
            (radius_m, h + 720.0),
        ]
        points = _fly_legs(center, legs)
        points[-1] = center  # remove rounding drift: the round ends exactly on the datum
        # Later rounds start where the last one ended (the datum): do not repeat it.
        rounds.append(points if i == 0 else points[1:])
    return np.vstack(rounds)


# ---------------------------------------------------------------------------
# Parallel sweep
# ---------------------------------------------------------------------------


def parallel_sweep(
    center_en: tuple[float, float],
    length_m: float,
    width_m: float,
    axis_heading_deg: float,
    spacing_m: float,
    flip_along: bool = False,
    flip_across: bool = False,
) -> np.ndarray:
    """Lawnmower over a rectangle, with the legs running along ``axis_heading_deg``.

    The rectangle is ``length_m`` long (along the legs) and ``width_m`` wide. The
    number of legs is rounded up so the spacing is never wider than ``spacing_m``,
    and the outer legs sit half a spacing inside the long edges, so the camera
    strip just reaches the edge instead of looking outside the box.

    ``flip_along`` / ``flip_across`` mirror the pattern, which chooses which of
    the four corners it starts from (the chooser picks the one nearest the drone).
    """
    if length_m <= 0 or width_m <= 0 or spacing_m <= 0:
        raise ValueError("length_m, width_m and spacing_m must be positive")
    n_legs = max(1, math.ceil(width_m / spacing_m - 1e-9))
    actual_spacing = width_m / n_legs

    # Build it in the rectangle's own coordinates: u along the legs, v across.
    local = []
    for i in range(n_legs):
        v = -width_m / 2.0 + actual_spacing * (i + 0.5)
        leg = [(-length_m / 2.0, v), (length_m / 2.0, v)]
        if i % 2 == 1:
            leg.reverse()  # every second leg is flown the other way
        local.extend(leg)
    local = np.array(local)
    if flip_along:
        local[:, 0] *= -1.0
    if flip_across:
        local[:, 1] *= -1.0

    along = heading_vector(axis_heading_deg)
    across = heading_vector(axis_heading_deg + 90.0)
    return np.asarray(center_en, dtype=float) + local[:, :1] * along + local[:, 1:] * across


# ---------------------------------------------------------------------------
# Measuring a path
# ---------------------------------------------------------------------------


def path_length_m(points: np.ndarray) -> float:
    """Total length of a path flown in straight lines through ``points``."""
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    if len(points) < 2:
        return 0.0
    steps = np.diff(points, axis=0)
    return float(np.hypot(steps[:, 0], steps[:, 1]).sum())


def flight_time_s(points: np.ndarray, speed_mps: float, turn_time_s: float = 0.0) -> float:
    """Time to fly a path: distance / speed, plus ``turn_time_s`` at every corner."""
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    n_turns = max(0, len(points) - 2)  # every point except the first and last
    return path_length_m(points) / speed_mps + turn_time_s * n_turns


def max_distance_from(points: np.ndarray, origin_en: tuple[float, float]) -> float:
    """Furthest any point of the path gets from ``origin_en``, in metres."""
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    offsets = points - np.asarray(origin_en, dtype=float)
    return float(np.hypot(offsets[:, 0], offsets[:, 1]).max())
