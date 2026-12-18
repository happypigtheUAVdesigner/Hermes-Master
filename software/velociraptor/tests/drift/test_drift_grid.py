"""Tests for turning particles into a ProbabilityGrid. No OpenDrift needed."""

import json
from datetime import UTC, datetime

import jsonschema
import numpy as np
import pytest

from talaria_sar.datatypes import GeoBounds, ProbabilityGrid
from talaria_sar.datatypes.export import SCHEMA_DIR
from talaria_sar.drift.grid import (
    auto_smoothing_sigma_cells,
    bin_particles,
    bounds_size_m,
    cell_centres,
    containment_area_km2,
    fit_bounds,
    grid_shape,
    most_likely_cell,
)
from talaria_sar.geo import LocalFrame
from talaria_sar.testing import load_fixtures

WHEN = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)
CELL = 50.0


def make_bounds(n_rows: int = 10, n_cols: int = 20) -> GeoBounds:
    """A box of exactly n_rows x n_cols cells of 50 m, built like the Phase 0 fixtures."""
    frame = LocalFrame(1.26, 104.12)
    half_w, half_h = n_cols * CELL / 2, n_rows * CELL / 2
    south, west = frame.to_latlon(-half_w, -half_h)
    north, east = frame.to_latlon(half_w, half_h)
    return GeoBounds(south_deg=south, west_deg=west, north_deg=north, east_deg=east)


def corner_point(bounds: GeoBounds, north: bool, east: bool) -> tuple[float, float]:
    """A point just inside one corner of the box."""
    dlat = (bounds.north_deg - bounds.south_deg) * 0.01
    dlon = (bounds.east_deg - bounds.west_deg) * 0.01
    lat = bounds.north_deg - dlat if north else bounds.south_deg + dlat
    lon = bounds.east_deg - dlon if east else bounds.west_deg + dlon
    return lat, lon


def random_cloud(bounds: GeoBounds, n: int = 500, seed: int = 0):
    rng = np.random.default_rng(seed)
    lat = rng.uniform(bounds.south_deg, bounds.north_deg, n)
    lon = rng.uniform(bounds.west_deg, bounds.east_deg, n)
    return lat, lon


# --- geometry ----------------------------------------------------------------


def test_shape_agrees_with_the_phase_0_fixture_grids():
    """Our reading of bounds + cell size gives the same shape Phase 0 built."""
    for grid in load_fixtures().probability_grids:
        assert grid_shape(grid.bounds, grid.cell_size_m) == grid.shape


def test_grid_shape_counts_rows_north_south_and_columns_east_west():
    assert grid_shape(make_bounds(n_rows=10, n_cols=20), CELL) == (10, 20)


def test_fit_bounds_holds_every_point_in_a_whole_number_of_cells():
    lat, lon = random_cloud(make_bounds(30, 40))
    bounds = fit_bounds(lat, lon, CELL, margin_cells=2)
    assert bounds.south_deg < lat.min() and bounds.north_deg > lat.max()
    assert bounds.west_deg < lon.min() and bounds.east_deg > lon.max()
    width_m, height_m = bounds_size_m(bounds)
    assert width_m / CELL == pytest.approx(round(width_m / CELL), abs=1e-3)
    assert height_m / CELL == pytest.approx(round(height_m / CELL), abs=1e-3)


def test_fit_bounds_ignores_missing_positions():
    lat, lon = random_cloud(make_bounds())
    lat_with_gap = np.append(lat, np.nan)
    lon_with_gap = np.append(lon, np.nan)
    assert fit_bounds(lat_with_gap, lon_with_gap, CELL) == fit_bounds(lat, lon, CELL)


def test_fit_bounds_refuses_a_giant_grid():
    lat, lon = random_cloud(make_bounds(100, 100))
    with pytest.raises(ValueError, match="cell_size_m"):
        fit_bounds(lat, lon, CELL, max_cells_per_side=20)


def test_cell_centres_run_south_to_north_and_west_to_east():
    bounds = make_bounds()
    lat, lon = random_cloud(bounds)
    grid = bin_particles(lat, lon, bounds, CELL, WHEN)
    lats, lons = cell_centres(grid)
    assert lats.shape == (grid.shape[0],) and lons.shape == (grid.shape[1],)
    assert np.all(np.diff(lats) > 0) and np.all(np.diff(lons) > 0)
    assert bounds.south_deg < lats[0] and lats[-1] < bounds.north_deg
    assert bounds.west_deg < lons[0] and lons[-1] < bounds.east_deg


# --- binning -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("north", "east", "row", "col"),
    [(False, False, 0, 0), (False, True, 0, -1), (True, False, -1, 0), (True, True, -1, -1)],
)
def test_row_0_is_south_and_column_0_is_west(north, east, row, col):
    bounds = make_bounds()
    lat, lon = corner_point(bounds, north, east)
    probs = bin_particles([lat], [lon], bounds, CELL, WHEN).to_numpy()
    assert probs[row, col] == pytest.approx(1.0)
    assert probs.sum() == pytest.approx(1.0)


def test_output_is_a_valid_probability_grid_that_adds_up_to_one():
    bounds = make_bounds()
    lat, lon = random_cloud(bounds)
    grid = bin_particles(lat, lon, bounds, CELL, WHEN)
    assert isinstance(grid, ProbabilityGrid)
    assert grid.shape == (10, 20)
    assert grid.timestamp_utc == WHEN
    assert grid.cell_size_m == CELL
    assert grid.to_numpy().sum() + grid.prob_outside == pytest.approx(1.0, abs=1e-6)
    assert grid.prob_outside == pytest.approx(0.0, abs=1e-6)


def test_output_obeys_the_frozen_json_schema_and_survives_a_round_trip():
    bounds = make_bounds()
    grid = bin_particles(*random_cloud(bounds), bounds, CELL, WHEN)
    schema = json.loads((SCHEMA_DIR / "ProbabilityGrid.schema.json").read_text())
    jsonschema.validate(json.loads(grid.to_json()), schema)
    assert ProbabilityGrid.from_json(grid.to_json()) == grid


def test_particles_outside_the_box_count_as_prob_outside():
    bounds = make_bounds()
    inside = corner_point(bounds, north=False, east=False)
    far_north = (bounds.north_deg + 0.01, inside[1])
    lat = [inside[0], inside[0], inside[0], far_north[0]]
    lon = [inside[1], inside[1], inside[1], far_north[1]]
    grid = bin_particles(lat, lon, bounds, CELL, WHEN)
    assert grid.prob_outside == pytest.approx(0.25)
    assert grid.to_numpy().sum() == pytest.approx(0.75)


def test_weights_set_each_particles_share():
    bounds = make_bounds()
    south_west = corner_point(bounds, north=False, east=False)
    north_east = corner_point(bounds, north=True, east=True)
    grid = bin_particles(
        [south_west[0], north_east[0]],
        [south_west[1], north_east[1]],
        bounds,
        CELL,
        WHEN,
        weights=[3.0, 1.0],  # do not need to add up to 1
    )
    probs = grid.to_numpy()
    assert probs[0, 0] == pytest.approx(0.75)
    assert probs[-1, -1] == pytest.approx(0.25)


def test_particles_without_a_position_are_dropped():
    bounds = make_bounds()
    lat, lon = corner_point(bounds, north=False, east=False)
    grid = bin_particles([lat, np.nan], [lon, np.nan], bounds, CELL, WHEN)
    assert grid.to_numpy()[0, 0] == pytest.approx(1.0)


def test_bad_inputs_are_rejected():
    bounds = make_bounds()
    with pytest.raises(ValueError, match="same number"):
        bin_particles([1.26, 1.26], [104.12], bounds, CELL, WHEN)
    with pytest.raises(ValueError, match="one value per particle"):
        bin_particles([1.26], [104.12], bounds, CELL, WHEN, weights=[1.0, 1.0])
    with pytest.raises(ValueError, match="negative"):
        bin_particles([1.26], [104.12], bounds, CELL, WHEN, weights=[-1.0])
    with pytest.raises(ValueError, match="no particles"):
        bin_particles([np.nan], [np.nan], bounds, CELL, WHEN)


# --- smoothing ---------------------------------------------------------------
# The blur uses scipy, which arrives with the phase 3 packages (OpenDrift needs it).

NEEDS_SCIPY = "uv pip install -r requirements/phase-3.txt"


def test_smoothing_spreads_a_particle_to_its_neighbours_but_keeps_the_total():
    pytest.importorskip("scipy", reason=NEEDS_SCIPY)
    bounds = make_bounds(n_rows=21, n_cols=21)
    raw = bin_particles([1.26], [104.12], bounds, CELL, WHEN).to_numpy()
    smooth_grid = bin_particles([1.26], [104.12], bounds, CELL, WHEN, smoothing_sigma_cells=1.0)
    smooth = smooth_grid.to_numpy()
    assert np.count_nonzero(raw) == 1
    assert np.count_nonzero(smooth) > 1
    assert smooth.max() < raw.max()
    # The peak stays where the particle is.
    assert np.argmax(smooth) == np.argmax(raw)
    assert smooth.sum() + smooth_grid.prob_outside == pytest.approx(1.0, abs=1e-6)
    assert smooth_grid.prob_outside < 1e-6


def test_smoothing_at_the_edge_leaks_into_prob_outside():
    pytest.importorskip("scipy", reason=NEEDS_SCIPY)
    bounds = make_bounds()
    lat, lon = corner_point(bounds, north=False, east=False)
    grid = bin_particles([lat], [lon], bounds, CELL, WHEN, smoothing_sigma_cells=2.0)
    assert grid.prob_outside > 0.1
    assert grid.to_numpy().sum() + grid.prob_outside == pytest.approx(1.0, abs=1e-6)


def gaussian_cloud(spread_m: float, n: int, seed: int = 0):
    """n particles in a round blob of the given width around the test origin."""
    frame = LocalFrame(1.26, 104.12)
    offsets = np.random.default_rng(seed).normal(0.0, spread_m, size=(n, 2))
    points = [frame.to_latlon(east, north) for east, north in offsets]
    lat, lon = zip(*points, strict=True)
    return np.array(lat), np.array(lon)


def test_automatic_blur_grows_with_the_cloud_and_shrinks_with_more_particles():
    tight = auto_smoothing_sigma_cells(*gaussian_cloud(100.0, 1000), None, CELL)
    wide = auto_smoothing_sigma_cells(*gaussian_cloud(1000.0, 1000), None, CELL)
    wide_many = auto_smoothing_sigma_cells(*gaussian_cloud(1000.0, 8000), None, CELL)
    assert all(value > 0 for value in tight)
    # Ten times wider cloud, ten times more blur.
    assert wide[0] == pytest.approx(10 * tight[0], rel=0.01)
    assert wide[1] == pytest.approx(10 * tight[1], rel=0.01)
    # A round cloud is blurred about equally north-south and east-west.
    assert wide[0] == pytest.approx(wide[1], rel=0.15)
    assert wide_many[0] < wide[0] and wide_many[1] < wide[1]


def test_automatic_blur_is_zero_when_there_is_nothing_to_measure():
    assert auto_smoothing_sigma_cells([1.26], [104.12], None, CELL) == (0.0, 0.0)
    assert auto_smoothing_sigma_cells([1.26, 1.26], [104.12, 104.12], None, CELL) == (0.0, 0.0)


def test_unequal_weights_count_as_fewer_particles_and_get_more_blur():
    lat, lon = gaussian_cloud(1000.0, 1000)
    equal = auto_smoothing_sigma_cells(lat, lon, None, CELL)
    lopsided = np.where(np.arange(1000) < 50, 1.0, 0.0)  # only 50 particles really count
    assert max(auto_smoothing_sigma_cells(lat, lon, lopsided, CELL)) > max(equal) * 1.2


def test_automatic_blur_removes_speckle_but_keeps_the_total():
    pytest.importorskip("scipy", reason=NEEDS_SCIPY)
    bounds = make_bounds(n_rows=80, n_cols=80)
    lat, lon = gaussian_cloud(600.0, 2000)
    raw = bin_particles(lat, lon, bounds, CELL, WHEN)
    smooth = bin_particles(lat, lon, bounds, CELL, WHEN, smoothing_sigma_cells="auto")
    # Speckle = lots of empty cells sitting between occupied ones.
    assert np.count_nonzero(smooth.to_numpy()) > 2 * np.count_nonzero(raw.to_numpy())
    assert smooth.to_numpy().max() < raw.to_numpy().max()
    assert smooth.to_numpy().sum() + smooth.prob_outside == pytest.approx(1.0, abs=1e-6)
    with pytest.raises(ValueError, match="auto"):
        bin_particles(lat, lon, bounds, CELL, WHEN, smoothing_sigma_cells="heavy")


# --- reading a grid ----------------------------------------------------------


def test_containment_area_of_an_even_spread():
    """Probability spread evenly over 200 cells: half of it needs half the cells."""
    bounds = make_bounds(n_rows=10, n_cols=20)
    grid = ProbabilityGrid(
        timestamp_utc=WHEN,
        bounds=bounds,
        cell_size_m=CELL,
        probabilities=np.full((10, 20), 1 / 200).tolist(),
    )
    one_cell_km2 = CELL * CELL / 1e6
    assert containment_area_km2(grid, 0.5) == pytest.approx(100 * one_cell_km2, rel=0.02)
    assert containment_area_km2(grid, 0.999) == pytest.approx(200 * one_cell_km2, rel=0.02)


def test_containment_area_is_nan_when_most_of_the_probability_left_the_grid():
    bounds = make_bounds()
    lat, lon = corner_point(bounds, north=False, east=False)
    grid = bin_particles([lat, 80.0, 80.0, 80.0], [lon, 0.0, 0.0, 0.0], bounds, CELL, WHEN)
    assert np.isnan(containment_area_km2(grid, 0.9))


def test_most_likely_cell_is_where_the_particles_are():
    bounds = make_bounds()
    lat, lon = corner_point(bounds, north=True, east=False)
    best_lat, best_lon = most_likely_cell(bin_particles([lat] * 5, [lon] * 5, bounds, CELL, WHEN))
    frame = LocalFrame(lat, lon)
    east_m, north_m = frame.to_local(best_lat, best_lon)
    assert abs(east_m) < CELL and abs(north_m) < CELL
