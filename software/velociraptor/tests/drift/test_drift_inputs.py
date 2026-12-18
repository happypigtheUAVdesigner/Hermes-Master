"""Tests for the DriftInputs request type. No OpenDrift needed."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from talaria_sar.drift import (
    AreaDatum,
    ConstantCurrent,
    ConstantWind,
    DriftInputs,
    ForecastFile,
    LeewayCategory,
    LineDatum,
    PointDatum,
)
from talaria_sar.drift.forcing import current_components, wind_components

T0 = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)


def make_inputs(**changes) -> DriftInputs:
    values = {
        "datum": PointDatum(lat_deg=1.26, lon_deg=104.12),
        "last_known_time_utc": T0,
        "map_time_utc": T0 + timedelta(hours=2),
        "wind": ConstantWind(speed_mps=6.0, from_deg=45.0),
        "current": ConstantCurrent(speed_mps=0.3, to_deg=250.0),
    }
    values.update(changes)
    return DriftInputs(**values)


def test_defaults():
    inputs = make_inputs()
    assert inputs.object_category is LeewayCategory.PERSON_UNKNOWN
    assert inputs.n_particles >= 1000  # the brief asks for "thousands"
    assert inputs.bounds is None
    assert inputs.duration_s == 2 * 3600


def test_smoothing_is_automatic_unless_a_sensible_number_is_given():
    assert make_inputs().smoothing_sigma_cells == "auto"
    assert make_inputs(smoothing_sigma_cells=0).smoothing_sigma_cells == 0
    assert DriftInputs.from_json(make_inputs().to_json()).smoothing_sigma_cells == "auto"
    with pytest.raises(ValidationError):
        make_inputs(smoothing_sigma_cells=-1.0)
    with pytest.raises(ValidationError):
        make_inputs(smoothing_sigma_cells="lots")


def test_map_time_must_be_after_the_last_known_time():
    with pytest.raises(ValidationError, match="later"):
        make_inputs(map_time_utc=T0)
    with pytest.raises(ValidationError, match="later"):
        make_inputs(map_time_utc=T0 - timedelta(minutes=1))


def test_times_must_carry_a_timezone():
    with pytest.raises(ValidationError):
        make_inputs(last_known_time_utc=datetime(2026, 1, 1, 2, 0))


def test_misspelt_fields_are_rejected():
    with pytest.raises(ValidationError):
        make_inputs(n_particels=100)


@pytest.mark.parametrize(
    "datum",
    [
        PointDatum(lat_deg=1.26, lon_deg=104.12, radius_m=75.0),
        LineDatum(start_lat_deg=1.25, start_lon_deg=104.10, end_lat_deg=1.27, end_lon_deg=104.14),
        AreaDatum(corners=[(1.25, 104.10), (1.27, 104.10), (1.27, 104.14)]),
    ],
)
def test_every_datum_kind_survives_json(datum):
    inputs = make_inputs(datum=datum)
    restored = DriftInputs.from_json(inputs.to_json())
    assert restored == inputs
    assert type(restored.datum) is type(datum)


def test_file_and_constant_forcing_survive_json():
    inputs = make_inputs(
        wind=ForecastFile(source="gfs.nc", variable_names={"ugrd10m": "x_wind"}),
        current=ConstantCurrent(speed_mps=0.2, to_deg=90.0),
    )
    restored = DriftInputs.from_json(inputs.to_json())
    assert isinstance(restored.wind, ForecastFile)
    assert isinstance(restored.current, ConstantCurrent)
    assert restored == inputs


def test_an_area_needs_three_corners():
    with pytest.raises(ValidationError):
        AreaDatum(corners=[(1.25, 104.10), (1.27, 104.10)])


def test_category_accepts_friendly_names_and_raw_opendrift_keys():
    assert make_inputs(object_category="life_raft_no_ballast").object_category is (
        LeewayCategory.LIFE_RAFT_NO_BALLAST
    )
    assert make_inputs(object_category="LIFE-RAFT-DB-14").object_category == "LIFE-RAFT-DB-14"


@pytest.mark.parametrize(
    ("from_deg", "east", "north"),
    [(0.0, 0.0, -5.0), (90.0, -5.0, 0.0), (180.0, 0.0, 5.0), (270.0, 5.0, 0.0)],
)
def test_wind_blows_away_from_the_direction_it_is_named_after(from_deg, east, north):
    x_wind, y_wind = wind_components(ConstantWind(speed_mps=5.0, from_deg=from_deg))
    assert x_wind == pytest.approx(east, abs=1e-9)
    assert y_wind == pytest.approx(north, abs=1e-9)


@pytest.mark.parametrize(
    ("to_deg", "east", "north"),
    [(0.0, 0.0, 0.5), (90.0, 0.5, 0.0), (180.0, 0.0, -0.5), (270.0, -0.5, 0.0)],
)
def test_current_flows_towards_the_direction_it_is_named_after(to_deg, east, north):
    x_cur, y_cur = current_components(ConstantCurrent(speed_mps=0.5, to_deg=to_deg))
    assert x_cur == pytest.approx(east, abs=1e-9)
    assert y_cur == pytest.approx(north, abs=1e-9)
