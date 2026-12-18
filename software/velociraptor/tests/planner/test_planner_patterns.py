"""Pattern geometry: expanding square, sector, parallel sweep."""

from __future__ import annotations

import math

import numpy as np
import pytest

from talaria_sar.planner.patterns import (
    expanding_square,
    expanding_square_legs_for_radius,
    flight_time_s,
    heading_vector,
    max_distance_from,
    parallel_sweep,
    path_length_m,
    sector_search,
)


def leg_lengths(points: np.ndarray) -> np.ndarray:
    steps = np.diff(points, axis=0)
    return np.hypot(steps[:, 0], steps[:, 1])


def leg_headings(points: np.ndarray) -> np.ndarray:
    """Compass heading of each leg, degrees 0-360."""
    steps = np.diff(points, axis=0)
    return np.degrees(np.arctan2(steps[:, 0], steps[:, 1])) % 360.0


def test_heading_vector_compass_convention():
    assert heading_vector(0.0) == pytest.approx([0.0, 1.0])  # north
    assert heading_vector(90.0) == pytest.approx([1.0, 0.0])  # east
    assert heading_vector(180.0) == pytest.approx([0.0, -1.0], abs=1e-12)


# --- expanding square ---------------------------------------------------------


def test_expanding_square_leg_lengths_follow_the_iamsar_rule():
    points = expanding_square((10.0, -20.0), spacing_m=50.0, n_legs=8)
    assert points[0] == pytest.approx([10.0, -20.0])  # starts on the datum
    assert leg_lengths(points) == pytest.approx([50, 50, 100, 100, 150, 150, 200, 200])


def test_expanding_square_turns_right_by_90_degrees():
    points = expanding_square((0.0, 0.0), 40.0, n_legs=7, first_heading_deg=30.0)
    headings = leg_headings(points)
    assert headings[0] == pytest.approx(30.0)
    turns = np.diff(headings) % 360.0
    assert turns == pytest.approx([90.0] * 6)


def test_expanding_square_first_points_hand_calculated():
    # Heading north, S = 10: north 10, east 10, south 20, west 20.
    points = expanding_square((0.0, 0.0), 10.0, n_legs=4)
    expected = [(0, 0), (0, 10), (10, 10), (10, -10), (-10, -10)]
    assert points == pytest.approx(np.array(expected, dtype=float), abs=1e-9)


def test_expanding_square_tracks_are_one_spacing_apart():
    # Parallel legs of neighbouring rings are exactly one spacing apart.
    points = expanding_square((0.0, 0.0), 25.0, n_legs=12)
    north_going = [points[i][0] for i in range(0, 12, 4)]  # east-coordinate of legs 0, 4, 8
    assert np.diff(north_going) == pytest.approx([-25.0, -25.0])


def test_expanding_square_legs_for_radius():
    assert expanding_square_legs_for_radius(10.0, 50.0) == 4  # never less than one ring
    assert expanding_square_legs_for_radius(100.0, 50.0) == 8
    points = expanding_square((0.0, 0.0), 50.0, expanding_square_legs_for_radius(200.0, 50.0))
    assert max_distance_from(points, (0.0, 0.0)) >= 200.0


def test_expanding_square_rejects_bad_input():
    with pytest.raises(ValueError):
        expanding_square((0, 0), 0.0, 4)
    with pytest.raises(ValueError):
        expanding_square((0, 0), 10.0, 0)


# --- sector ---------------------------------------------------------------------


def test_sector_is_nine_radii_long_and_returns_to_the_datum():
    points = sector_search((100.0, 50.0), radius_m=200.0)
    assert path_length_m(points) == pytest.approx(9 * 200.0)
    assert points[0] == pytest.approx([100.0, 50.0])
    assert points[-1] == pytest.approx([100.0, 50.0])
    assert leg_lengths(points) == pytest.approx([200, 200, 400, 200, 400, 200, 200])


def test_sector_stays_inside_its_circle_and_touches_the_rim_six_times():
    centre = np.array([0.0, 0.0])
    points = sector_search(tuple(centre), 150.0, first_heading_deg=20.0)
    distances = np.hypot(*(points - centre).T)
    assert distances.max() == pytest.approx(150.0)
    assert int(np.sum(np.isclose(distances, 150.0))) == 6
    # The six rim points are 60 degrees apart all the way round.
    rim = points[np.isclose(distances, 150.0)]
    bearings = np.sort(np.degrees(np.arctan2(rim[:, 0], rim[:, 1])) % 360.0)
    assert np.diff(bearings) == pytest.approx([60.0] * 5)


def test_sector_long_legs_pass_through_the_datum():
    points = sector_search((0.0, 0.0), 100.0)
    for i in (2, 4):  # the two 2R legs
        midpoint = (points[i] + points[i + 1]) / 2.0
        assert midpoint == pytest.approx([0.0, 0.0], abs=1e-9)


def test_sector_turns_right_by_120_degrees():
    turns = np.diff(leg_headings(sector_search((0.0, 0.0), 100.0, 45.0))) % 360.0
    assert turns == pytest.approx([120.0] * 6)


def test_second_sector_round_is_rotated_30_degrees():
    one = sector_search((0.0, 0.0), 100.0, n_rounds=1)
    two = sector_search((0.0, 0.0), 100.0, n_rounds=2)
    assert path_length_m(two) == pytest.approx(18 * 100.0)
    assert len(two) == 2 * len(one) - 1  # the shared datum point is not repeated
    assert leg_headings(two)[len(one) - 1] == pytest.approx(30.0)
    with pytest.raises(ValueError):
        sector_search((0, 0), -5.0)
    with pytest.raises(ValueError):
        sector_search((0, 0), 100.0, n_rounds=0)


# --- parallel sweep ---------------------------------------------------------------


def test_parallel_sweep_hand_calculated_east_west_legs():
    # 400 m long (east-west), 100 m wide, spacing 50 -> 2 legs at north = -25 and +25.
    points = parallel_sweep((0.0, 0.0), 400.0, 100.0, axis_heading_deg=90.0, spacing_m=50.0)
    assert len(points) == 4
    assert sorted({round(float(n), 6) for n in points[:, 1]}) == [-25.0, 25.0]
    assert sorted({round(float(e), 6) for e in points[:, 0]}) == [-200.0, 200.0]


def test_parallel_sweep_leg_count_and_spacing():
    for width, spacing in [(300.0, 59.0), (100.0, 100.0), (30.0, 59.0), (1000.0, 45.0)]:
        points = parallel_sweep((0.0, 0.0), 500.0, width, 0.0, spacing)
        n_legs = len(points) // 2
        assert n_legs == max(1, math.ceil(width / spacing))
        assert width / n_legs <= spacing + 1e-9  # never wider than asked for
        # The long legs are the full length; the short hops between them are the spacing.
        lengths = leg_lengths(points)
        assert lengths[0::2] == pytest.approx([500.0] * n_legs)
        if n_legs > 1:
            assert lengths[1::2] == pytest.approx([width / n_legs] * (n_legs - 1))


def test_parallel_sweep_legs_follow_the_axis_and_stay_in_the_box():
    heading = 60.0
    centre = np.array([120.0, -80.0])
    points = parallel_sweep(tuple(centre), 800.0, 240.0, heading, 59.0)
    long_leg_headings = leg_headings(points)[0::2] % 180.0
    assert long_leg_headings == pytest.approx([heading] * len(long_leg_headings))
    # Measure every point along and across the axis: it must be inside the rectangle.
    offsets = points - centre
    along = offsets @ heading_vector(heading)
    across = offsets @ heading_vector(heading + 90.0)
    assert np.abs(along).max() == pytest.approx(400.0)
    assert np.abs(across).max() < 120.0


def test_parallel_sweep_flips_give_four_different_start_corners():
    starts = {
        tuple(np.round(parallel_sweep((0, 0), 400.0, 200.0, 0.0, 50.0, a, b)[0], 6))
        for a in (False, True)
        for b in (False, True)
    }
    assert len(starts) == 4
    # Whatever the start corner, the path is the same length.
    lengths = {
        round(path_length_m(parallel_sweep((0, 0), 400.0, 200.0, 0.0, 50.0, a, b)), 6)
        for a in (False, True)
        for b in (False, True)
    }
    assert len(lengths) == 1


def test_parallel_sweep_rejects_bad_input():
    with pytest.raises(ValueError):
        parallel_sweep((0, 0), 0.0, 100.0, 0.0, 50.0)
    with pytest.raises(ValueError):
        parallel_sweep((0, 0), 100.0, 100.0, 0.0, 0.0)


# --- measuring paths ----------------------------------------------------------------


def test_path_length_and_flight_time():
    path = np.array([[0.0, 0.0], [300.0, 0.0], [300.0, 400.0]])
    assert path_length_m(path) == pytest.approx(700.0)
    assert path_length_m(path[:1]) == 0.0
    # 700 m at 10 m/s = 70 s, plus one corner at 3 s.
    assert flight_time_s(path, 10.0, turn_time_s=3.0) == pytest.approx(73.0)
    assert flight_time_s(path, 10.0) == pytest.approx(70.0)
    assert max_distance_from(path, (0.0, 0.0)) == pytest.approx(500.0)
