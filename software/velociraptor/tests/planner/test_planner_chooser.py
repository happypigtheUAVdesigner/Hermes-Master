"""Blob finding and the chooser (pattern + area with the best probability per minute)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import jsonschema
import numpy as np
import pytest
from planner_helpers import drone_at_south_west, make_grid

from talaria_sar.datatypes import SearchPattern, SearchTask
from talaria_sar.planner import (
    DroneState,
    GridGeometry,
    NoFeasiblePlan,
    PlannerConfig,
    find_blobs,
    orbit_task,
    plan_next_task,
    probability_of_success,
    update_after_search,
)
from talaria_sar.planner.synthetic import (
    SYNTHETIC_GRIDS,
    Bump,
    gaussian_mixture_grid,
    single_blob_grid,
    smear_grid,
    two_blob_grid,
)

CONFIG = PlannerConfig()
NOW = datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC)
SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas"

# Where synthetic.py puts its bumps (east, north), for checking the planner goes there.
SINGLE_BLOB_CENTRE = (150.0, 100.0)
TWO_BLOB_CENTRES = [(-450.0, -250.0), (450.0, 350.0)]


def mean_position(result) -> np.ndarray:
    """Average position of the chosen pattern's waypoints, local metres."""
    return result.chosen.points_en.mean(axis=0)


# --- synthetic grids ------------------------------------------------------------


@pytest.mark.parametrize("name", list(SYNTHETIC_GRIDS))
def test_synthetic_grids_are_valid(name):
    grid = SYNTHETIC_GRIDS[name]()
    assert grid.shape == (40, 40)
    assert grid.to_numpy().sum() + grid.prob_outside == pytest.approx(1.0, abs=1e-6)
    assert grid.to_numpy().min() >= 0.0


def test_gaussian_mixture_puts_the_peak_where_asked():
    grid = gaussian_mixture_grid([Bump(1.0, 300.0, -200.0, 80.0, 80.0)])
    geom = GridGeometry.from_grid(grid)
    east, north = geom.cell_centres()
    row, col = np.unravel_index(np.argmax(grid.to_numpy()), grid.shape)
    assert abs(east[row, col] - 300.0) <= grid.cell_size_m
    assert abs(north[row, col] + 200.0) <= grid.cell_size_m
    with pytest.raises(ValueError):
        gaussian_mixture_grid([])


def test_grid_geometry_matches_the_fixture_grid(fixtures):
    grid = fixtures.probability_grids[0]
    geom = GridGeometry.from_grid(grid)
    rows, cols = grid.shape
    # The grid is centred on its own middle, so its edges are half its size away.
    assert geom.west_m == pytest.approx(-cols * grid.cell_size_m / 2.0, abs=1.0)
    assert geom.south_m == pytest.approx(-rows * grid.cell_size_m / 2.0, abs=1.0)
    east, north = geom.cell_centres()
    assert east.shape == north.shape == grid.shape
    assert east[0, 0] < east[0, -1] and north[0, 0] < north[-1, 0]  # col 0 west, row 0 south
    row, col = geom.cell_index(east, north)
    assert np.array_equal(row, np.arange(rows)[:, None] * np.ones((1, cols), dtype=int))
    assert np.array_equal(col, np.ones((rows, 1), dtype=int) * np.arange(cols)[None, :])
    # Local metres <-> lat/lon round trip.
    lat, lon = geom.to_latlon(123.0, -456.0)
    assert geom.to_local(lat, lon) == pytest.approx((123.0, -456.0), abs=1e-4)  # 0.1 mm


# --- blobs ----------------------------------------------------------------------


def test_single_blob_is_found_and_measured():
    blobs = find_blobs(single_blob_grid(), CONFIG)
    assert [b.name for b in blobs] == ["blob-1"]
    blob = blobs[0]
    assert blob.center_en == pytest.approx(SINGLE_BLOB_CENTRE, abs=25.0)
    assert blob.peak_en == pytest.approx(SINGLE_BLOB_CENTRE, abs=50.0)
    # The true spread is 160 m; measuring inside the 90 % outline reads a little low.
    assert 110.0 < blob.sigma_minor_m <= blob.sigma_major_m < 180.0
    assert blob.mass > 0.85


def test_two_blobs_are_separated_heaviest_first_plus_the_whole_map():
    blobs = find_blobs(two_blob_grid(), CONFIG)
    assert [b.name for b in blobs] == ["blob-1", "blob-2", "all"]
    assert blobs[0].mass > blobs[1].mass
    assert blobs[0].center_en == pytest.approx(TWO_BLOB_CENTRES[0], abs=30.0)
    assert blobs[1].center_en == pytest.approx(TWO_BLOB_CENTRES[1], abs=30.0)
    assert blobs[2].mass == pytest.approx(two_blob_grid().to_numpy().sum())


def test_smear_long_axis_direction_is_measured():
    blob = find_blobs(smear_grid(), CONFIG)[0]
    assert blob.axis_heading_deg == pytest.approx(60.0, abs=3.0)
    assert blob.sigma_major_m > 4.0 * blob.sigma_minor_m


def test_empty_grid_has_no_blobs():
    assert find_blobs(make_grid(np.zeros((10, 10)), prob_outside=1.0), CONFIG) == []


# --- the chooser ------------------------------------------------------------------


def test_single_blob_plan_is_a_valid_task_over_the_blob():
    grid = single_blob_grid()
    result = plan_next_task(grid, drone_at_south_west(grid), CONFIG, now_utc=NOW)
    task = result.task
    assert isinstance(task, SearchTask)
    assert task.pattern in (
        SearchPattern.PARALLEL_TRACK,
        SearchPattern.EXPANDING_SQUARE,
        SearchPattern.SECTOR,
    )
    assert task.created_utc == NOW
    assert task.altitude_m == CONFIG.altitude_m and task.speed_mps == CONFIG.speed_mps
    assert all(w.alt_m == CONFIG.altitude_m for w in task.waypoints)
    assert len(task.waypoints) == len(result.chosen.points_en) >= 2
    assert np.hypot(*(mean_position(result) - SINGLE_BLOB_CENTRE)) < 160.0
    assert 0.0 < result.pos < 1.0
    assert "Chosen:" in result.summary()


def test_task_matches_the_frozen_json_schema():
    grid = single_blob_grid()
    task = plan_next_task(grid, drone_at_south_west(grid), CONFIG, now_utc=NOW).task
    schema = json.loads((SCHEMA_DIR / "SearchTask.schema.json").read_text())
    jsonschema.validate(json.loads(task.to_json()), schema)
    assert SearchTask.from_json(task.to_json()) == task


def test_waypoints_are_the_local_points_converted_to_latlon():
    grid = single_blob_grid()
    result = plan_next_task(grid, drone_at_south_west(grid), CONFIG, now_utc=NOW)
    geom = GridGeometry.from_grid(grid)
    back = geom.points_to_local([(w.lat_deg, w.lon_deg) for w in result.task.waypoints])
    assert back == pytest.approx(result.chosen.points_en, abs=1e-5)


def test_smear_gets_a_parallel_sweep_along_its_long_axis():
    grid = smear_grid()
    result = plan_next_task(grid, drone_at_south_west(grid), CONFIG, now_utc=NOW)
    assert result.task.pattern is SearchPattern.PARALLEL_TRACK
    first_leg = result.chosen.points_en[1] - result.chosen.points_en[0]
    heading = np.degrees(np.arctan2(first_leg[0], first_leg[1])) % 180.0
    assert heading == pytest.approx(60.0, abs=3.0)


def test_two_blobs_are_both_searched_within_three_rounds():
    grid = two_blob_grid()
    drone = drone_at_south_west(grid, endurance_s=3600.0)
    visited = set()
    for _ in range(3):
        result = plan_next_task(grid, drone, CONFIG, now_utc=NOW)
        distances = [np.hypot(*(mean_position(result) - c)) for c in TWO_BLOB_CENTRES]
        assert min(distances) < 200.0  # every task is over one of the blobs
        visited.add(int(np.argmin(distances)))
        last = result.task.waypoints[-1]
        drone = replace(
            drone,
            lat_deg=last.lat_deg,
            lon_deg=last.lon_deg,
            remaining_endurance_s=drone.remaining_endurance_s - result.expected_duration_s,
        )
        grid = result.grid_after
    assert visited == {0, 1}


def test_chosen_candidate_has_the_best_rate_among_those_long_enough():
    grid = two_blob_grid()
    result = plan_next_task(grid, drone_at_south_west(grid), CONFIG, now_utc=NOW)
    rates = [c.pos_per_min for c in result.candidates]
    assert rates == sorted(rates, reverse=True)  # listed best first
    long_enough = [c for c in result.candidates if not c.too_short]
    assert long_enough, "this grid should offer at least one task of normal length"
    assert result.chosen is max(long_enough, key=lambda c: c.pos_per_min)
    assert result.chosen.search_s >= CONFIG.min_task_s


def test_scores_agree_with_the_pod_and_bayes_modules():
    grid = single_blob_grid()
    result = plan_next_task(grid, drone_at_south_west(grid), CONFIG, now_utc=NOW)
    c = result.chosen
    assert c.pos == pytest.approx(probability_of_success(grid, c.pod))
    assert c.pos_per_min == pytest.approx(c.pos / ((c.transit_s + c.search_s) / 60.0))
    expected_after = update_after_search(grid, c.pod)
    assert result.grid_after.to_numpy() == pytest.approx(expected_after.to_numpy())
    assert result.grid_before is grid


@pytest.mark.parametrize("endurance_s", [500.0, 700.0, 1200.0, 3600.0])
def test_every_candidate_fits_inside_the_endurance(endurance_s):
    grid = single_blob_grid()
    drone = drone_at_south_west(grid, endurance_s)
    try:
        result = plan_next_task(grid, drone, CONFIG, now_utc=NOW)
    except NoFeasiblePlan:
        return  # an honest "go home" is also a correct answer for a small battery
    usable = endurance_s - CONFIG.reserve_s
    for c in result.candidates:
        assert c.transit_s + c.search_s + c.return_s <= usable + 1e-6


def test_return_leg_reserve_is_measured_from_the_furthest_point():
    grid = single_blob_grid()
    drone = drone_at_south_west(grid)
    result = plan_next_task(grid, drone, CONFIG, now_utc=NOW)
    geom = GridGeometry.from_grid(grid)
    home = np.array(geom.to_local(*drone.home_latlon))
    furthest = np.hypot(*(result.chosen.points_en - home).T).max()
    assert result.chosen.return_s == pytest.approx(furthest / CONFIG.speed_mps)


def test_less_endurance_never_gives_a_longer_task():
    grid = smear_grid()
    long_flight = plan_next_task(grid, drone_at_south_west(grid, 3600.0), CONFIG, now_utc=NOW)
    short_flight = plan_next_task(grid, drone_at_south_west(grid, 900.0), CONFIG, now_utc=NOW)
    best_long = max(c.search_s for c in long_flight.candidates)
    best_short = max(c.search_s for c in short_flight.candidates)
    assert best_short <= best_long
    assert any(c.scale < 1.0 for c in short_flight.candidates)  # something had to shrink


def test_no_plan_when_the_battery_is_nearly_empty():
    grid = single_blob_grid()
    with pytest.raises(NoFeasiblePlan, match="Return to base"):
        plan_next_task(grid, drone_at_south_west(grid, CONFIG.reserve_s + 30.0), CONFIG)
    with pytest.raises(NoFeasiblePlan):
        plan_next_task(grid, drone_at_south_west(grid, 0.0), CONFIG)


def test_no_plan_for_an_empty_grid():
    grid = make_grid(np.zeros((10, 10)), prob_outside=1.0)
    with pytest.raises(NoFeasiblePlan, match="empty"):
        plan_next_task(grid, drone_at_south_west(grid), CONFIG)


def test_short_tasks_are_only_chosen_when_nothing_longer_exists():
    # A very tight blob: every pattern over it is short. The planner must still
    # return a task (flagged too_short) rather than refuse.
    grid = gaussian_mixture_grid([Bump(1.0, 0.0, 0.0, 30.0, 30.0)])
    result = plan_next_task(grid, drone_at_south_west(grid), CONFIG, now_utc=NOW)
    assert all(c.too_short for c in result.candidates)
    assert result.chosen.too_short and result.chosen.scale == 1.0


def test_rougher_sea_lowers_the_probability_of_success():
    grid = single_blob_grid()
    drone = drone_at_south_west(grid)
    calm = plan_next_task(grid, drone, replace(CONFIG, sea_state_beaufort=1), now_utc=NOW)
    rough = plan_next_task(grid, drone, replace(CONFIG, sea_state_beaufort=6), now_utc=NOW)
    assert rough.chosen.pos_per_min < calm.chosen.pos_per_min


def test_planning_is_repeatable():
    grid = two_blob_grid()
    drone = drone_at_south_west(grid)
    a = plan_next_task(grid, drone, CONFIG, now_utc=NOW, task_id="t")
    b = plan_next_task(grid, drone, CONFIG, now_utc=NOW, task_id="t")
    assert a.task == b.task


def test_home_defaults_to_the_current_position():
    drone = DroneState(1.26, 104.12, 900.0)
    assert drone.home_latlon == (1.26, 104.12)
    assert DroneState(1.26, 104.12, 900.0, 1.25, 104.11).home_latlon == (1.25, 104.11)


def test_fixture_grids_all_produce_tasks(fixtures):
    for grid in fixtures.probability_grids:
        result = plan_next_task(grid, drone_at_south_west(grid), CONFIG, now_utc=NOW)
        assert result.grid_after.shape == grid.shape
        assert result.pos > 0.05
        # Searching must reduce the probability under the track, not add to it.
        assert result.grid_after.to_numpy().max() <= grid.to_numpy().max() + 1e-12


def test_extra_spacing_factors_add_candidates():
    grid = single_blob_grid()
    drone = drone_at_south_west(grid, 3600.0)
    one = plan_next_task(grid, drone, CONFIG, now_utc=NOW)
    two = plan_next_task(grid, drone, replace(CONFIG, spacing_factors=(1.0, 0.75)), now_utc=NOW)
    assert len(two.candidates) > len(one.candidates)


def test_orbit_task_is_one_waypoint_over_the_person():
    task = orbit_task(1.2611, 104.1222, CONFIG, now_utc=NOW)
    assert task.pattern is SearchPattern.ORBIT
    assert len(task.waypoints) == 1
    assert (task.waypoints[0].lat_deg, task.waypoints[0].lon_deg) == (1.2611, 104.1222)
    assert SearchTask.from_json(task.to_json()) == task
