"""POD model: sweep width, painting a track onto the grid, coverage -> POD."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest
from planner_helpers import make_grid

from talaria_sar.planner import GridGeometry, PlannerConfig, beaufort_from_wind
from talaria_sar.planner.config import SEA_STATE_FACTOR_BY_BEAUFORT
from talaria_sar.planner.pod import (
    coverage_map,
    detector_recall,
    pixels_on_target,
    pod_from_coverage,
    pod_map,
    pod_map_for_task,
    sea_state_factor,
    swath_width_m,
    sweep_width_m,
)
from talaria_sar.sim.config import SimConfig

CONFIG = PlannerConfig()


# --- sweep width ------------------------------------------------------------


def test_swath_hand_calculated():
    # 2 x 40 m x tan(36.5 deg) = 80 x 0.73996 = 59.197 m
    assert swath_width_m(40.0, 73.0) == pytest.approx(59.197, abs=0.01)
    # With a 90 degree lens the strip is exactly twice the altitude.
    assert swath_width_m(50.0, 90.0) == pytest.approx(100.0)


def test_swath_grows_in_proportion_to_altitude():
    assert swath_width_m(80.0, 73.0) == pytest.approx(2.0 * swath_width_m(40.0, 73.0))


def test_pixels_on_target_hand_calculated():
    # 59.197 m across 1920 px = 3.083 cm per pixel; 1.1 m person = 35.7 px.
    assert pixels_on_target(CONFIG, 40.0) == pytest.approx(35.68, abs=0.05)


def test_recall_falls_as_the_drone_climbs():
    recalls = [detector_recall(CONFIG, h) for h in (20, 40, 80, 120, 200)]
    assert all(a >= b for a, b in zip(recalls, recalls[1:], strict=False))
    assert recalls[0] <= CONFIG.recall_max
    assert recalls[-1] < 0.2  # at 200 m the person is about 7 px long: mostly missed


def test_recall_is_half_of_max_at_the_half_point():
    # Choose the altitude at which the person is exactly recall_half_px long.
    metres_per_pixel = CONFIG.target_length_m / CONFIG.recall_half_px
    altitude = metres_per_pixel * CONFIG.image_width_px / (2 * math.tan(math.radians(73.0 / 2)))
    assert detector_recall(CONFIG, altitude) == pytest.approx(CONFIG.recall_max / 2.0)


def test_sea_state_factor_never_improves_with_more_wind():
    factors = [sea_state_factor(b) for b in range(13)]
    assert factors[0] == 1.0
    assert all(a >= b for a, b in zip(factors, factors[1:], strict=False))
    assert all(0.0 < f <= 1.0 for f in factors)
    assert sea_state_factor(12) == SEA_STATE_FACTOR_BY_BEAUFORT[-1]  # clamps at the last entry
    with pytest.raises(ValueError):
        sea_state_factor(-1)


def test_beaufort_from_wind():
    assert beaufort_from_wind(0.0) == 0
    assert beaufort_from_wind(6.0) == 4  # the simulator's wind: a moderate breeze
    assert beaufort_from_wind(12.0) == 6
    assert beaufort_from_wind(40.0) == 8
    with pytest.raises(ValueError):
        beaufort_from_wind(-1.0)


def test_sweep_width_is_the_product_of_its_parts():
    expected = (
        swath_width_m(CONFIG.altitude_m, CONFIG.hfov_deg)
        * detector_recall(CONFIG)
        * sea_state_factor(CONFIG.sea_state_beaufort)
    )
    assert sweep_width_m(CONFIG) == pytest.approx(expected)
    assert 0.0 < sweep_width_m(CONFIG) < swath_width_m(CONFIG.altitude_m, CONFIG.hfov_deg)


def test_rougher_sea_gives_a_narrower_sweep_width():
    calm = replace(CONFIG, sea_state_beaufort=1)
    rough = replace(CONFIG, sea_state_beaufort=6)
    assert sweep_width_m(rough) < sweep_width_m(CONFIG) < sweep_width_m(calm)


def test_planner_defaults_describe_the_same_drone_as_the_simulator():
    sim = SimConfig()
    assert CONFIG.image_width_px == sim.image_width_px
    assert CONFIG.image_height_px == sim.image_height_px
    assert CONFIG.hfov_deg == sim.hfov_deg
    assert CONFIG.altitude_m == sim.altitude_m
    assert CONFIG.speed_mps == sim.speed_mps
    assert CONFIG.target_length_m == sim.person_length_m
    assert CONFIG.sea_state_beaufort == beaufort_from_wind(sim.wind_speed_mps)


def test_config_rejects_bad_values():
    with pytest.raises(ValueError):
        PlannerConfig(detection_curve="magic")
    with pytest.raises(ValueError):
        PlannerConfig(sea_state_beaufort=13)
    with pytest.raises(ValueError):
        PlannerConfig(size_sigmas=())


# --- painting a track onto the grid ------------------------------------------


@pytest.fixture
def geom():
    """A 20 x 20 grid of 50 m cells (1 km square), probabilities irrelevant."""
    return GridGeometry.from_grid(make_grid(np.full((20, 20), 1.0 / 400.0)))


def test_empty_or_single_point_track_covers_nothing(geom):
    assert coverage_map(geom, np.zeros((0, 2)), 60.0, 40.0).sum() == 0.0
    assert coverage_map(geom, np.array([[0.0, 0.0]]), 60.0, 40.0).sum() == 0.0


def test_effort_is_conserved(geom):
    # A track well inside the grid: all of its effort (W x length) must land in cells.
    track = np.array([[-300.0, -200.0], [250.0, -200.0], [250.0, 300.0]])
    coverage = coverage_map(geom, track, strip_width_m=60.0, sweep_m=40.0)
    length = 550.0 + 500.0
    assert coverage.sum() * geom.cell_area_m2 == pytest.approx(40.0 * length, rel=1e-9)


def test_evenly_spaced_legs_give_coverage_of_w_over_s(geom):
    # East-west legs right across the grid, spaced exactly one strip width apart.
    # Search theory says coverage = sweep width / track spacing everywhere.
    strip, sweep = 60.0, 40.0
    norths = np.arange(geom.south_m - 2 * strip + 7.0, geom.north_m + 2 * strip, strip)
    track = []
    for i, n in enumerate(norths):
        leg = [(geom.west_m - 100.0, n), (geom.east_m + 100.0, n)]
        track.extend(leg if i % 2 == 0 else leg[::-1])
    coverage = coverage_map(geom, np.array(track), strip, sweep)
    interior = coverage[2:-2, 1:-1]  # skip the cells where the end-of-leg turns add extra
    assert interior.mean() == pytest.approx(sweep / strip, rel=0.02)
    assert np.abs(interior / (sweep / strip) - 1.0).max() < 0.10  # and it is even


def test_pod_is_zero_away_from_the_track_and_positive_under_it(geom):
    track = np.array([[-400.0, 0.0], [400.0, 0.0]])  # one east-west leg through the middle
    pod = pod_map(geom, track, CONFIG)
    assert pod.shape == (geom.rows, geom.cols)
    assert pod.min() >= 0.0 and pod.max() <= 1.0
    row, col = geom.cell_index(np.array(0.0), np.array(10.0))
    assert pod[row, col] > 0.2  # under the track
    assert pod[0, :].max() == 0.0 and pod[-1, :].max() == 0.0  # 450 m away: never seen


def test_flying_a_leg_twice_helps_but_less_than_double(geom):
    once = np.array([[-400.0, 0.0], [400.0, 0.0]])
    twice = np.array([[-400.0, 0.0], [400.0, 0.0], [-400.0, 0.0]])
    row, col = geom.cell_index(np.array(0.0), np.array(10.0))
    pod_once = pod_map(geom, once, CONFIG)[row, col]
    pod_twice = pod_map(geom, twice, CONFIG)[row, col]
    assert pod_once < pod_twice < 2.0 * pod_once
    # Two independent looks: miss both with probability (1 - p)^2.
    assert pod_twice == pytest.approx(1.0 - (1.0 - pod_once) ** 2, rel=1e-6)


def test_flying_higher_than_the_detector_can_see_gives_low_pod(geom):
    track = np.array([[-400.0, 0.0], [400.0, 0.0]])
    assert pod_map(geom, track, CONFIG, altitude_m=250.0).max() < pod_map(geom, track, CONFIG).max()


# --- coverage -> POD ----------------------------------------------------------


def test_detection_curves_hand_calculated():
    coverage = np.array([0.0, 1.0, 50.0])
    exponential = pod_from_coverage(coverage, "exponential")
    assert exponential[0] == 0.0
    assert exponential[1] == pytest.approx(1.0 - math.exp(-1.0))  # 0.632
    assert exponential[2] == pytest.approx(1.0)
    inverse_cube = pod_from_coverage(coverage, "inverse_cube")
    assert inverse_cube[1] == pytest.approx(math.erf(math.sqrt(math.pi) / 2.0))  # 0.790
    # The exponential curve is the cautious one: it never claims more.
    assert np.all(exponential <= inverse_cube + 1e-12)
    with pytest.raises(ValueError):
        pod_from_coverage(coverage, "magic")


def test_pod_map_for_fixture_task(fixtures):
    grid = fixtures.probability_grids[0]
    pod = pod_map_for_task(grid, fixtures.search_task, CONFIG)
    assert pod.shape == grid.shape
    assert pod.max() > 0.0 and pod.max() <= 1.0
    # Counting a transit leg from far away can only add coverage.
    geom = GridGeometry.from_grid(grid)
    start = geom.to_latlon(geom.west_m + 50.0, geom.south_m + 50.0)
    with_transit = pod_map_for_task(grid, fixtures.search_task, CONFIG, start_latlon=start)
    assert np.all(with_transit >= pod - 1e-12)
    assert with_transit.sum() > pod.sum()
