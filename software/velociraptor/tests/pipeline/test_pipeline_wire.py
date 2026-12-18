"""Tests for the wire format: messages must survive the trip unchanged."""

import pytest

from talaria_sar.datatypes import Candidate, Verdict
from talaria_sar.pipeline import wire


@pytest.mark.parametrize("wire_format", wire.WIRE_FORMATS)
def test_candidate_round_trip(fx, wire_format):
    for candidate in fx.candidates:
        data = wire.encode(candidate, wire_format)
        assert isinstance(data, bytes)
        back = wire.decode(data)
        assert isinstance(back, Candidate)
        assert back == candidate  # every field, including both images


@pytest.mark.parametrize("wire_format", wire.WIRE_FORMATS)
def test_verdict_round_trip(fx, wire_format):
    for verdict in fx.verdicts:
        back = wire.decode(wire.encode(verdict, wire_format))
        assert isinstance(back, Verdict)
        assert back == verdict


def test_compact_is_smaller_than_json(fx):
    for candidate in fx.candidates:
        assert len(wire.encode(candidate, "compact")) < len(wire.encode(candidate, "json"))


def test_compact_costs_little_more_than_the_images(fx):
    candidate = fx.candidates[0]
    images = len(candidate.crop_jpeg) + len(candidate.thumbnail_jpeg)
    assert len(wire.encode(candidate, "compact")) - images < 600  # header + framing


def test_unknown_format_is_refused(fx):
    with pytest.raises(ValueError):
        wire.encode(fx.candidates[0], "morse")


def test_only_candidates_and_verdicts_can_be_sent(fx):
    with pytest.raises(TypeError):
        wire.encode(fx.frames[0])  # a full FramePacket must never go over the link


@pytest.mark.parametrize(
    "garbage", [b"", b"X", b"hello there", b"Jc{not json", b"Cc\x00\x00", b"Zz123", b"Jq{}"]
)
def test_garbage_raises_wire_error(garbage):
    with pytest.raises(wire.WireError):
        wire.decode(garbage)


def test_cut_short_message_raises_wire_error(fx):
    data = wire.encode(fx.candidates[0], "compact")
    header_only = data[:60]
    with pytest.raises(wire.WireError):
        wire.decode(header_only)
    # Cut inside the crop: the crop length says more bytes than are present.
    crop_len = len(fx.candidates[0].crop_jpeg)
    thumb_len = len(fx.candidates[0].thumbnail_jpeg)
    with pytest.raises(wire.WireError):
        wire.decode(data[: len(data) - thumb_len - crop_len // 2])
