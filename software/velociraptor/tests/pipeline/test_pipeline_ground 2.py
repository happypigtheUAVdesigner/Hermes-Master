"""Tests for the ground server: candidates in, verdicts out, everything logged."""

import json
from pathlib import Path

import jsonschema
import pytest

from talaria_sar.datatypes import PixelBox, Verdict, VerdictStatus
from talaria_sar.imaging import decode_jpeg
from talaria_sar.pipeline import wire
from talaria_sar.pipeline.clock import VirtualClock
from talaria_sar.pipeline.detector import Detection, ScriptedDetector
from talaria_sar.pipeline.eventlog import EventLog
from talaria_sar.pipeline.ground_server import GroundConfig, GroundServer
from talaria_sar.pipeline.transport import make_queue_pair

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas"
ANY_BOX = PixelBox(x_min=1, y_min=1, x_max=20, y_max=20)


def scoring(*scores):
    """A ground 'model' that finds one box per given score."""
    return ScriptedDetector(
        [Detection(box=ANY_BOX, score=s) for s in scores], name="test-ground-model"
    )


def make_server(detector, **kwargs):
    drone_end, ground_end = make_queue_pair()
    clock = VirtualClock()
    server = GroundServer(detector, ground_end, clock=clock, **kwargs)
    return server, drone_end, clock


def test_high_score_confirms_and_low_score_rejects(fx):
    candidate = fx.candidates[0]
    server, _, _ = make_server(scoring(0.9))
    verdict = server.judge(candidate)
    assert isinstance(verdict, Verdict)
    assert verdict.status == VerdictStatus.CONFIRMED
    assert verdict.ground_score == 0.9
    assert verdict.candidate_id == candidate.candidate_id
    assert verdict.model_name == "test-ground-model"
    assert verdict.timestamp_utc.tzinfo is not None

    server, _, _ = make_server(scoring(0.2))
    assert server.judge(candidate).status == VerdictStatus.REJECTED


def test_nothing_found_means_rejected_with_score_zero(fx):
    server, _, _ = make_server(scoring())
    verdict = server.judge(fx.candidates[0])
    assert verdict.status == VerdictStatus.REJECTED
    assert verdict.ground_score == 0.0


def test_strongest_detection_in_the_crop_decides(fx):
    server, _, _ = make_server(scoring(0.1, 0.8, 0.3))
    assert server.judge(fx.candidates[0]).ground_score == 0.8


def test_threshold_is_configurable_and_inclusive(fx):
    candidate = fx.candidates[0]
    server, _, _ = make_server(scoring(0.6), config=GroundConfig(confirm_score=0.6))
    assert server.judge(candidate).status == VerdictStatus.CONFIRMED
    server, _, _ = make_server(scoring(0.6), config=GroundConfig(confirm_score=0.7))
    assert server.judge(candidate).status == VerdictStatus.REJECTED


def test_ground_model_sees_the_crop_not_a_full_frame(fx):
    seen = []

    def look(image):
        seen.append(image.shape)
        return []

    server, _, _ = make_server(ScriptedDetector(look))
    candidate = fx.candidates[0]
    server.judge(candidate)
    assert seen == [decode_jpeg(candidate.crop_jpeg).shape]


def test_verdict_goes_back_over_the_link_and_fits_the_frozen_schema(fx):
    server, drone_end, _ = make_server(scoring(0.9))
    for candidate in fx.candidates:
        drone_end.send(wire.encode(candidate))
    verdicts = server.step()

    assert [v.candidate_id for v in verdicts] == [c.candidate_id for c in fx.candidates]
    schema = json.loads((SCHEMA_DIR / "Verdict.schema.json").read_text())
    for expected in verdicts:
        received = wire.decode(drone_end.recv())
        assert received == expected
        jsonschema.validate(json.loads(received.to_json()), schema)
    assert drone_end.recv() is None
    assert server.stats.received == len(fx.candidates)
    assert server.stats.confirmed == len(fx.candidates)
    assert [c.candidate_id for c, _ in server.results] == [c.candidate_id for c in fx.candidates]


@pytest.mark.parametrize("wire_format", wire.WIRE_FORMATS)
def test_both_wire_formats_are_accepted(fx, wire_format):
    server, drone_end, _ = make_server(scoring(0.9))
    drone_end.send(wire.encode(fx.candidates[0], wire_format))
    assert len(server.step()) == 1


def test_repeat_candidate_gets_the_same_verdict_without_rerunning_the_model(fx):
    detector = scoring(0.9)
    server, drone_end, clock = make_server(detector)
    data = wire.encode(fx.candidates[0])

    drone_end.send(data)
    (first,) = server.step()
    clock.advance(5.0)
    drone_end.send(data)  # the drone resends: our first verdict got lost
    (second,) = server.step()

    assert second == first
    assert detector.calls == 1
    assert server.stats.received == 2 and server.stats.duplicates == 1
    assert server.stats.confirmed == 1  # counted once
    assert len(server.results) == 1
    assert wire.decode(drone_end.recv()) == wire.decode(drone_end.recv())  # sent twice


def test_damaged_and_unexpected_messages_are_survived(fx):
    clock = VirtualClock()
    drone_end, ground_end = make_queue_pair()
    log = EventLog(clock)
    server = GroundServer(scoring(0.9), ground_end, clock=clock, log=log)

    drone_end.send(b"\xff\xfe static")
    drone_end.send(wire.encode(fx.verdicts[0]))  # a Verdict has no business going up
    drone_end.send(wire.encode(fx.candidates[0]))  # a good one after the bad ones
    verdicts = server.step()

    assert len(verdicts) == 1  # the good candidate was still answered
    assert server.stats.bad_messages == 2
    assert len(log.of_kind("bad_message")) == 1
    assert len(log.of_kind("unexpected_message")) == 1


def test_everything_is_logged_and_crops_are_saved(fx, tmp_path):
    clock = VirtualClock()
    drone_end, ground_end = make_queue_pair()
    log = EventLog(clock, tmp_path / "events.jsonl")
    config = GroundConfig(crop_dir=tmp_path / "crops")
    server = GroundServer(scoring(0.9), ground_end, config, clock, log)
    candidate = fx.candidates[0]
    drone_end.send(wire.encode(candidate))
    server.step()
    log.close()

    # The crop is on disk, byte for byte, named after the candidate and the verdict.
    crop_file = tmp_path / "crops" / f"{candidate.candidate_id}_confirmed.jpg"
    assert crop_file.read_bytes() == candidate.crop_jpeg

    # The log file is JSON Lines: every line parses by itself.
    lines = (tmp_path / "events.jsonl").read_text().splitlines()
    events = [json.loads(line) for line in lines]
    assert [e["event"] for e in events] == ["candidate_received", "verdict_made"]
    received, made = events
    for event in events:
        assert event["source"] == "ground"
        assert {"t_s", "utc", "candidate_id"} <= set(event)
    assert received["candidate_id"] == candidate.candidate_id
    assert received["frame_id"] == candidate.frame_id
    assert received["onboard_score"] == pytest.approx(candidate.onboard_score)
    assert received["est_lat_deg"] == candidate.est_lat_deg
    assert received["crop_bytes"] == len(candidate.crop_jpeg)
    assert made["status"] == "confirmed"
    assert made["crop_file"] == crop_file.name
    # Image bytes never go into the log.
    assert not any("jpeg" in key for event in events for key in event)


def test_event_log_appends_and_keeps_events_in_memory(tmp_path):
    clock = VirtualClock()
    path = tmp_path / "deep" / "folder" / "log.jsonl"  # folders are created as needed
    log = EventLog(clock, path)
    log.write("ground", "one", value=1)
    clock.advance(1.5)
    log.write("onboard", "two")
    log.close()
    log.close()  # closing twice is allowed
    again = EventLog(clock, path)
    again.write("ground", "three")
    again.close()

    events = [json.loads(line) for line in path.read_text().splitlines()]
    assert [e["event"] for e in events] == ["one", "two", "three"]
    assert events[0]["value"] == 1
    assert events[1]["t_s"] == 1.5
    assert [e["event"] for e in log.of_kind("two")] == ["two"]
