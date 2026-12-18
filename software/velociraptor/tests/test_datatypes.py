"""Tests for the shared data types: JSON round trips and validation rules."""

from datetime import datetime

import pytest
from pydantic import ValidationError

from talaria_sar.datatypes import (
    MESSAGE_TYPES,
    SCHEMA_VERSION,
    CameraIntrinsics,
    GeoBounds,
    ProbabilityGrid,
    Verdict,
)
from talaria_sar.datatypes.export import build_examples

EXAMPLES = build_examples()


@pytest.mark.parametrize("name", EXAMPLES)
def test_json_round_trip(name):
    """Object -> JSON -> object gives back exactly the same thing."""
    original = EXAMPLES[name]
    assert type(original).from_json(original.to_json()) == original


def test_every_message_type_has_an_example():
    assert {t.__name__ for t in MESSAGE_TYPES} == set(EXAMPLES)


@pytest.mark.parametrize("name", EXAMPLES)
def test_messages_carry_the_schema_version(name):
    assert EXAMPLES[name].schema_version == SCHEMA_VERSION


def test_unknown_field_is_rejected():
    """A misspelt field must be an error, not silently dropped."""
    data = EXAMPLES["Verdict"].model_dump()
    data["grond_score"] = 0.5
    with pytest.raises(ValidationError):
        Verdict(**data)


def test_score_must_be_between_0_and_1():
    data = EXAMPLES["Verdict"].model_dump()
    data["ground_score"] = 1.2
    with pytest.raises(ValidationError):
        Verdict(**data)


def test_timestamp_without_timezone_is_rejected():
    data = EXAMPLES["Verdict"].model_dump()
    data["timestamp_utc"] = datetime(2026, 1, 1, 2, 0, 0)  # no tzinfo
    with pytest.raises(ValidationError):
        Verdict(**data)


def test_latitude_out_of_range_is_rejected():
    data = EXAMPLES["FramePacket"].model_dump()
    data["lat_deg"] = 123.0
    with pytest.raises(ValidationError):
        type(EXAMPLES["FramePacket"])(**data)


def _grid(probabilities, prob_outside=0.0):
    return ProbabilityGrid(
        timestamp_utc=EXAMPLES["Verdict"].timestamp_utc,
        bounds=GeoBounds(south_deg=1.0, west_deg=104.0, north_deg=1.01, east_deg=104.01),
        cell_size_m=100.0,
        probabilities=probabilities,
        prob_outside=prob_outside,
    )


def test_grid_must_sum_to_one():
    _grid([[0.25, 0.25], [0.25, 0.25]])  # fine
    _grid([[0.2, 0.2], [0.2, 0.2]], prob_outside=0.2)  # fine
    with pytest.raises(ValidationError):
        _grid([[0.2, 0.2], [0.2, 0.2]])  # adds up to 0.8


def test_grid_rejects_ragged_rows_and_negatives():
    with pytest.raises(ValidationError):
        _grid([[0.5, 0.5], [0.0]])
    with pytest.raises(ValidationError):
        _grid([[1.5, -0.5]])


def test_grid_to_numpy_shape():
    grid = EXAMPLES["ProbabilityGrid"]
    assert grid.to_numpy().shape == grid.shape == (3, 3)


def test_intrinsics_from_hfov():
    cam = CameraIntrinsics.from_hfov(1920, 1080, 90.0)
    # With a 90 degree field of view the focal length equals half the width.
    assert cam.fx_px == pytest.approx(960.0)
    assert cam.cx_px == pytest.approx(959.5)
