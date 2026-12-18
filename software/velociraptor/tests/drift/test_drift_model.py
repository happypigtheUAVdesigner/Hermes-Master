"""Tests that run the real OpenDrift Leeway model.

They are skipped when OpenDrift is not installed (other phases' environments).
Each run takes a few seconds, so the common "baseline" run is shared.

The physics checks compare against OpenDrift's own coefficient table, read at
run time, rather than against numbers typed into this file.
"""

import json
import math
from datetime import UTC, datetime, timedelta

import jsonschema
import numpy as np
import pytest

pytest.importorskip("opendrift", reason="uv pip install -r requirements/phase-3.txt")

from talaria_sar.datatypes import GeoBounds, ProbabilityGrid  # noqa: E402
from talaria_sar.datatypes.export import SCHEMA_DIR  # noqa: E402
from talaria_sar.drift import (  # noqa: E402
    AreaDatum,
    ConstantCurrent,
    ConstantWind,
    DriftInputs,
    ForecastFile,
    LeewayCategory,
    LineDatum,
    PointDatum,
    grid_shape,
    make_probability_grid,
    make_probability_grid_series,
    run_drift,
)
from talaria_sar.drift.categories import (  # noqa: E402
    downwind_speed_mps,
    load_opendrift_table,
    opendrift_key,
)
from talaria_sar.geo import LocalFrame  # noqa: E402
from talaria_sar.testing import load_fixtures  # noqa: E402

T0 = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)
ORIGIN = (1.26, 104.12)  # open water, the same reference point the simulator uses
FRAME = LocalFrame(*ORIGIN)
NO_WIND = ConstantWind(speed_mps=0.0, from_deg=0.0)
NO_CURRENT = ConstantCurrent(speed_mps=0.0, to_deg=0.0)


def make_inputs(**changes) -> DriftInputs:
    """A small, quick run: 600 particles for two hours, no land."""
    values = {
        "datum": PointDatum(lat_deg=ORIGIN[0], lon_deg=ORIGIN[1], radius_m=50.0),
        "last_known_time_utc": T0,
        "map_time_utc": T0 + timedelta(hours=2),
        "wind": ConstantWind(speed_mps=6.0, from_deg=45.0),
        "current": ConstantCurrent(speed_mps=0.3, to_deg=250.0),
        "n_particles": 600,
        "seed": 1,
        "use_landmask": False,
    }
    values.update(changes)
    return DriftInputs(**values)


def mean_move_m(result) -> tuple[float, float]:
    """How far the centre of the cloud moved, as (east, north) metres."""
    start = FRAME.to_local(result.lat_deg[:, 0].mean(), result.lon_deg[:, 0].mean())
    end = FRAME.to_local(result.lat_deg[:, -1].mean(), result.lon_deg[:, -1].mean())
    return end[0] - start[0], end[1] - start[1]


@pytest.fixture(scope="module")
def baseline():
    return run_drift(make_inputs())


@pytest.fixture(scope="module")
def table():
    return load_opendrift_table()


# --- shape of the result -----------------------------------------------------


def test_result_holds_every_particle_at_every_step(baseline):
    inputs = baseline.inputs
    assert baseline.lat_deg.shape == baseline.lon_deg.shape == baseline.stranded.shape
    assert baseline.n_particles == inputs.n_particles
    assert baseline.n_times == len(baseline.times_utc)
    assert baseline.times_utc[0] == inputs.last_known_time_utc
    assert baseline.times_utc[-1] == inputs.map_time_utc
    assert all(a < b for a, b in zip(baseline.times_utc, baseline.times_utc[1:], strict=False))
    assert np.all(np.isfinite(baseline.lat_deg)) and np.all(np.isfinite(baseline.lon_deg))
    assert baseline.weights.sum() == pytest.approx(1.0)
    assert baseline.object_key == "PIW-1"
    assert not baseline.stranded.any()  # land is switched off in this run


def test_internal_steps_are_no_longer_than_asked(baseline):
    gaps = np.diff([t.timestamp() for t in baseline.times_utc])
    assert gaps.max() <= baseline.inputs.time_step_minutes * 60 + 1e-6


def test_particles_start_around_the_last_known_position(baseline):
    east, north = FRAME.to_local(baseline.lat_deg[:, 0].mean(), baseline.lon_deg[:, 0].mean())
    assert math.hypot(east, north) < 15.0  # centre of a 50 m cloud of 600 particles
    distances = [
        math.hypot(*FRAME.to_local(lat, lon))
        for lat, lon in zip(baseline.lat_deg[:, 0], baseline.lon_deg[:, 0], strict=True)
    ]
    assert 20.0 < np.median(distances) < 120.0


# --- the function Phase 4 calls ----------------------------------------------


def test_make_probability_grid_returns_a_valid_grid_for_the_requested_time():
    inputs = make_inputs()
    grid = make_probability_grid(inputs)
    assert isinstance(grid, ProbabilityGrid)
    assert grid.timestamp_utc == inputs.map_time_utc
    assert grid.cell_size_m == inputs.cell_size_m
    assert grid.shape == grid_shape(grid.bounds, grid.cell_size_m)
    assert grid.to_numpy().sum() + grid.prob_outside == pytest.approx(1.0, abs=1e-6)
    # The grid is fitted around the cloud, so (almost) nothing is outside it.
    assert grid.prob_outside < 1e-3
    schema = json.loads((SCHEMA_DIR / "ProbabilityGrid.schema.json").read_text())
    jsonschema.validate(json.loads(grid.to_json()), schema)


def test_output_has_the_same_fields_as_the_phase_0_fixture_grids(baseline):
    fixture_grid = load_fixtures().probability_grids[0]
    ours = baseline.grid_at(-1)
    assert set(ours.model_dump()) == set(fixture_grid.model_dump())
    assert ours.schema_version == fixture_grid.schema_version


def test_series_shares_one_grid_and_runs_from_start_to_map_time():
    inputs = make_inputs(output_step_minutes=30.0)
    grids = make_probability_grid_series(inputs)
    assert len(grids) == 5  # 0, 30, 60, 90 and 120 minutes
    assert grids[0].timestamp_utc == inputs.last_known_time_utc
    assert grids[-1].timestamp_utc == inputs.map_time_utc
    assert all(g.bounds == grids[0].bounds and g.shape == grids[0].shape for g in grids)
    assert all(a.timestamp_utc < b.timestamp_utc for a, b in zip(grids, grids[1:], strict=False))


def test_series_copes_with_a_duration_that_is_not_a_whole_number_of_steps():
    inputs = make_inputs(map_time_utc=T0 + timedelta(minutes=47), output_step_minutes=20.0)
    grids = make_probability_grid_series(inputs)
    assert grids[0].timestamp_utc == inputs.last_known_time_utc
    assert grids[-1].timestamp_utc == inputs.map_time_utc
    assert len(grids) >= 3


def test_uncertainty_grows_with_time(baseline):
    from talaria_sar.drift import containment_area_km2

    grids = baseline.grids()
    assert containment_area_km2(grids[-1]) > containment_area_km2(grids[0])


# --- repeatability -----------------------------------------------------------


def test_same_seed_same_map_and_different_seed_different_map(baseline):
    again = run_drift(make_inputs())
    assert again.grid_at(-1) == baseline.grid_at(-1)
    other = run_drift(make_inputs(seed=2))
    assert not np.array_equal(other.lat_deg, baseline.lat_deg)


def test_no_seed_gives_a_different_cloud_each_run():
    quick = {"seed": None, "n_particles": 50, "map_time_utc": T0 + timedelta(minutes=20)}
    assert not np.array_equal(
        run_drift(make_inputs(**quick)).lat_deg, run_drift(make_inputs(**quick)).lat_deg
    )


def test_running_the_model_does_not_disturb_other_random_numbers():
    np.random.seed(99)
    expected = np.random.rand()
    np.random.seed(99)
    run_drift(make_inputs(n_particles=50, map_time_utc=T0 + timedelta(minutes=20)))
    assert np.random.rand() == expected


# --- physics -----------------------------------------------------------------


def test_with_no_wind_a_buoy_moves_exactly_with_the_current():
    current = ConstantCurrent(speed_mps=0.4, to_deg=90.0)  # 0.4 m/s towards the east
    result = run_drift(
        make_inputs(wind=NO_WIND, current=current, object_category=LeewayCategory.DRIFT_BUOY)
    )
    east, north = mean_move_m(result)
    assert east == pytest.approx(0.4 * 2 * 3600, rel=0.01)  # 2880 m in two hours
    assert north == pytest.approx(0.0, abs=20.0)


def test_a_buoy_ignores_the_wind():
    current = ConstantCurrent(speed_mps=0.4, to_deg=90.0)
    windy = ConstantWind(speed_mps=15.0, from_deg=0.0)
    result = run_drift(
        make_inputs(wind=windy, current=current, object_category=LeewayCategory.DRIFT_BUOY)
    )
    east, north = mean_move_m(result)
    assert east == pytest.approx(0.4 * 2 * 3600, rel=0.01)
    assert north == pytest.approx(0.0, abs=20.0)


def test_wind_alone_pushes_a_raft_downwind_at_the_table_speed(table):
    category = LeewayCategory.LIFE_RAFT_NO_BALLAST
    wind = ConstantWind(speed_mps=8.0, from_deg=0.0)  # from the north, so it pushes south
    result = run_drift(make_inputs(wind=wind, current=NO_CURRENT, object_category=category))
    east, north = mean_move_m(result)
    expected_m = downwind_speed_mps(table[opendrift_key(category)], 8.0) * 2 * 3600
    assert -north == pytest.approx(expected_m, rel=0.15)
    # Left- and right-drifting particles balance out, so the centre stays near the wind line.
    assert abs(east) < 0.25 * expected_m


def test_wind_alone_pushes_a_person_downwind_a_little_faster_than_the_table_line(table):
    """'Person, state unknown' has a huge scatter compared with its small average.

    OpenDrift redraws any particle whose wind factor (the slope) would come
    out negative, which cuts off the slow end of the scatter. The average of
    what is left is therefore somewhat FASTER than the table's fitted line.
    (Individual particles can still creep upwind, through the scatter in the
    offset term: that is how the model expresses "we really are not sure".)
    """
    category = LeewayCategory.PERSON_UNKNOWN
    wind = ConstantWind(speed_mps=8.0, from_deg=0.0)
    result = run_drift(make_inputs(wind=wind, current=NO_CURRENT, object_category=category))
    east, north = mean_move_m(result)
    table_line_m = downwind_speed_mps(table[opendrift_key(category)], 8.0) * 2 * 3600
    assert 0.95 * table_line_m < -north < 1.5 * table_line_m
    assert abs(east) < 0.25 * table_line_m


def test_a_raft_is_blown_further_than_a_person():
    wind = ConstantWind(speed_mps=8.0, from_deg=0.0)
    person = run_drift(make_inputs(wind=wind, current=NO_CURRENT))
    raft = run_drift(
        make_inputs(
            wind=wind, current=NO_CURRENT, object_category=LeewayCategory.LIFE_RAFT_NO_BALLAST
        )
    )
    assert -mean_move_m(raft)[1] > 2 * -mean_move_m(person)[1]


def test_forcing_uncertainty_widens_the_cloud():
    buoy = {"wind": NO_WIND, "object_category": LeewayCategory.DRIFT_BUOY}
    sure = run_drift(make_inputs(**buoy))
    unsure = run_drift(make_inputs(current_uncertainty_mps=0.2, **buoy))
    assert unsure.lat_deg[:, -1].std() > 2 * sure.lat_deg[:, -1].std()


# --- other ways to say where the person was ----------------------------------


def test_line_datum_spreads_particles_along_the_track():
    start = FRAME.to_latlon(-1000.0, 0.0)
    end = FRAME.to_latlon(1000.0, 0.0)
    datum = LineDatum(
        start_lat_deg=start[0],
        start_lon_deg=start[1],
        end_lat_deg=end[0],
        end_lon_deg=end[1],
        radius_m=20.0,
    )
    result = run_drift(make_inputs(datum=datum, map_time_utc=T0 + timedelta(minutes=20)))
    east = np.array(
        [
            FRAME.to_local(lat, lon)[0]
            for lat, lon in zip(result.lat_deg[:, 0], result.lon_deg[:, 0], strict=True)
        ]
    )
    assert east.min() < -800.0 and east.max() > 800.0
    assert abs(east.mean()) < 150.0


def test_area_datum_starts_every_particle_inside_the_polygon():
    south_west = FRAME.to_latlon(-500.0, -500.0)
    north_east = FRAME.to_latlon(500.0, 500.0)
    datum = AreaDatum(
        corners=[
            (south_west[0], south_west[1]),
            (north_east[0], south_west[1]),
            (north_east[0], north_east[1]),
            (south_west[0], north_east[1]),
        ]
    )
    result = run_drift(make_inputs(datum=datum, map_time_utc=T0 + timedelta(minutes=20)))
    tolerance = 1e-4  # positions are stored as 32-bit numbers, about 1 m of rounding
    assert result.lat_deg[:, 0].min() >= south_west[0] - tolerance
    assert result.lat_deg[:, 0].max() <= north_east[0] + tolerance
    assert result.lon_deg[:, 0].min() >= south_west[1] - tolerance
    assert result.lon_deg[:, 0].max() <= north_east[1] + tolerance
    # ...and they fill it, rather than bunching in one spot.
    assert result.lat_deg[:, 0].std() > 0.2 * (north_east[0] - south_west[0])


# --- grid options ------------------------------------------------------------


def test_fixed_bounds_are_respected_and_escapees_are_reported(baseline):
    """A small box around the start: after two hours the cloud has left it."""
    south, west = FRAME.to_latlon(-250.0, -250.0)
    north, east = FRAME.to_latlon(250.0, 250.0)
    box = GeoBounds(south_deg=south, west_deg=west, north_deg=north, east_deg=east)
    first = baseline.grid_at(0, bounds=box)
    last = baseline.grid_at(-1, bounds=box)
    assert first.bounds == last.bounds == box
    assert first.shape == last.shape == (10, 10)
    assert first.prob_outside < 0.05
    assert last.prob_outside > 0.9


def test_bounds_given_in_the_inputs_are_used():
    south, west = FRAME.to_latlon(-250.0, -250.0)
    north, east = FRAME.to_latlon(250.0, 250.0)
    box = GeoBounds(south_deg=south, west_deg=west, north_deg=north, east_deg=east)
    grid = make_probability_grid(make_inputs(bounds=box, n_particles=100))
    assert grid.bounds == box


def test_reweighting_particles_moves_the_probability(baseline):
    """What the planner will do after an empty search: down-weight some particles."""
    final_lon = baseline.lon_deg[:, -1]
    in_east_half = final_lon > np.median(final_lon)
    searched = baseline.with_weights(np.where(in_east_half, 0.0, 1.0))
    assert searched.weights.sum() == pytest.approx(1.0)
    bounds = baseline.bounds()
    before = baseline.grid_at(-1, bounds=bounds).to_numpy()
    after = searched.grid_at(-1, bounds=bounds).to_numpy()
    n_cols = before.shape[1]
    columns = np.arange(n_cols)
    # The centre of mass moves west once the eastern particles are ruled out.
    assert (after.sum(axis=0) * columns).sum() < (before.sum(axis=0) * columns).sum()
    assert baseline.weights.std() == pytest.approx(0.0)  # the original is untouched
    with pytest.raises(ValueError):
        baseline.with_weights(np.ones(3))


def test_unknown_category_is_explained():
    with pytest.raises(ValueError, match="Unknown object category"):
        run_drift(make_inputs(object_category="FLYING-CARPET"))


# --- land --------------------------------------------------------------------


def test_particles_blown_ashore_stop_and_stay_put():
    """A raft about 20 km off the east coast of Malaysia in a strong easterly gale."""
    inputs = make_inputs(
        datum=PointDatum(lat_deg=4.0, lon_deg=103.60, radius_m=200.0),
        map_time_utc=T0 + timedelta(hours=20),
        wind=ConstantWind(speed_mps=20.0, from_deg=90.0),
        current=NO_CURRENT,
        object_category=LeewayCategory.LIFE_RAFT_NO_BALLAST,
        n_particles=200,
        time_step_minutes=30.0,
        cell_size_m=500.0,
        use_landmask=True,
    )
    result = run_drift(inputs)
    assert np.all(np.isfinite(result.lat_deg)) and np.all(np.isfinite(result.lon_deg))
    ashore = result.stranded[:, -1]
    assert ashore.mean() > 0.5
    # Once stranded, always stranded, and the position no longer changes.
    assert np.all(np.diff(result.stranded.astype(int), axis=1) >= 0)
    ashore_a_while = result.stranded[:, -2]
    assert np.array_equal(result.lon_deg[ashore_a_while, -1], result.lon_deg[ashore_a_while, -2])
    # Everything went west, towards the coast.
    assert result.lon_deg[:, -1].max() < 103.60
    grid = result.grid_at(-1)
    assert grid.to_numpy().sum() + grid.prob_outside == pytest.approx(1.0, abs=1e-6)


# --- forecast files ----------------------------------------------------------


@pytest.fixture(scope="module")
def forecast_file(tmp_path_factory):
    """A tiny made-up forecast: the same wind and current everywhere, for 8 hours.

    Written the way real files are (CF standard names), plus a second copy of
    the wind under GFS-style names with no labels, to test name translation.
    """
    import xarray as xr

    times = (np.datetime64("2026-01-01T00:00") + np.arange(8) * np.timedelta64(1, "h")).astype(
        "datetime64[ns]"
    )
    lat = np.linspace(0.8, 1.8, 11)
    lon = np.linspace(103.6, 104.6, 11)
    shape = (len(times), len(lat), len(lon))

    def field(value: float, standard_name: str | None = None):
        attrs = {"units": "m s-1"}
        if standard_name:
            attrs["standard_name"] = standard_name
        return xr.DataArray(
            np.full(shape, value, dtype="float32"), dims=("time", "lat", "lon"), attrs=attrs
        )

    dataset = xr.Dataset(
        {
            "u10": field(-4.0, "eastward_wind"),
            "v10": field(-3.0, "northward_wind"),
            "uo": field(0.2, "eastward_sea_water_velocity"),
            "vo": field(-0.1, "northward_sea_water_velocity"),
            "ugrd10m": field(-4.0),
            "vgrd10m": field(-3.0),
        },
        coords={
            "time": times,
            "lat": ("lat", lat, {"standard_name": "latitude", "units": "degrees_north"}),
            "lon": ("lon", lon, {"standard_name": "longitude", "units": "degrees_east"}),
        },
    )
    path = tmp_path_factory.mktemp("forecast") / "forecast.nc"
    dataset.to_netcdf(path)
    return str(path)


# The same weather as the file, written as constants:
# wind towards (-4, -3) m/s = 5 m/s FROM 53.13 degrees; current (0.2, -0.1) m/s.
SAME_WIND = ConstantWind(speed_mps=5.0, from_deg=math.degrees(math.atan2(4.0, 3.0)))
SAME_CURRENT = ConstantCurrent(
    speed_mps=math.hypot(0.2, 0.1), to_deg=math.degrees(math.atan2(0.2, -0.1))
)


def test_a_forecast_file_gives_the_same_drift_as_the_same_constant_weather(forecast_file):
    source = ForecastFile(source=forecast_file)
    from_file = run_drift(make_inputs(wind=source, current=source))
    from_constants = run_drift(make_inputs(wind=SAME_WIND, current=SAME_CURRENT))
    file_move, constant_move = mean_move_m(from_file), mean_move_m(from_constants)
    assert file_move[0] == pytest.approx(constant_move[0], abs=5.0)
    assert file_move[1] == pytest.approx(constant_move[1], abs=5.0)


def test_file_wind_can_be_mixed_with_a_constant_current_and_renamed(forecast_file):
    gfs_style = ForecastFile(
        source=forecast_file, variable_names={"ugrd10m": "x_wind", "vgrd10m": "y_wind"}
    )
    mixed = run_drift(make_inputs(wind=gfs_style, current=SAME_CURRENT))
    from_constants = run_drift(make_inputs(wind=SAME_WIND, current=SAME_CURRENT))
    assert mean_move_m(mixed)[0] == pytest.approx(mean_move_m(from_constants)[0], abs=5.0)
    assert mean_move_m(mixed)[1] == pytest.approx(mean_move_m(from_constants)[1], abs=5.0)


def test_a_file_that_ends_too_early_is_reported_clearly(forecast_file):
    source = ForecastFile(source=forecast_file)
    too_long = make_inputs(wind=source, current=source, map_time_utc=T0 + timedelta(hours=9))
    with pytest.raises(ValueError, match="covers"):
        run_drift(too_long)


def test_a_missing_file_is_reported_clearly(tmp_path):
    source = ForecastFile(source=str(tmp_path / "nothing_here.nc"))
    with pytest.raises(ValueError, match="Could not open"):
        run_drift(make_inputs(wind=source, current=SAME_CURRENT))
