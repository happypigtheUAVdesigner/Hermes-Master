"""Tests for the onboard agent: frames in, small candidates out, sensible radio use."""

import json
from datetime import timedelta
from pathlib import Path

import jsonschema
import numpy as np
import pytest
from pipeline_helpers import box_at, detection_at, make_packet

from talaria_sar.datatypes import Candidate, PixelBox, Verdict, VerdictStatus
from talaria_sar.geo import LocalFrame, latlon_to_pixel
from talaria_sar.imaging import decode_jpeg
from talaria_sar.pipeline import wire
from talaria_sar.pipeline.clock import VirtualClock
from talaria_sar.pipeline.detector import Detection, ScriptedDetector
from talaria_sar.pipeline.eventlog import EventLog
from talaria_sar.pipeline.geolocation import geolocate_pixel
from talaria_sar.pipeline.link_sim import LinkConfig, SimulatedEndpoint
from talaria_sar.pipeline.onboard_agent import (
    OnboardAgent,
    OnboardConfig,
    build_candidate,
    crop_around,
)
from talaria_sar.pipeline.transport import make_queue_pair

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas"


def box_around(u, v, size=24.0):
    """A box centred on pixel (u, v)."""
    half = size / 2
    return PixelBox(x_min=u - half, y_min=v - half, x_max=u + half, y_max=v + half)


def drain(endpoint):
    """Every message waiting on an endpoint, decoded."""
    messages = []
    while (data := endpoint.recv()) is not None:
        messages.append(wire.decode(data))
    return messages


def verdict_for(candidate, clock, confirmed=True):
    return Verdict(
        candidate_id=candidate.candidate_id,
        status=VerdictStatus.CONFIRMED if confirmed else VerdictStatus.REJECTED,
        ground_score=0.9 if confirmed else 0.1,
        model_name="test-ground",
        timestamp_utc=clock.utc_now(),
    )


# -- cropping -----------------------------------------------------------------


def test_crop_is_centred_and_square():
    image = np.zeros((480, 640, 3), np.uint8)
    crop, left, top = crop_around(image, 300.0, 200.0, 96)
    assert crop.shape == (96, 96, 3)
    assert (left, top) == (252, 152)


def test_crop_is_pushed_back_inside_the_image():
    image = np.zeros((480, 640, 3), np.uint8)
    for u, v in [(0, 0), (639, 0), (0, 479), (639, 479)]:
        crop, left, top = crop_around(image, u, v, 96)
        assert crop.shape == (96, 96, 3)
        assert 0 <= left <= 640 - 96 and 0 <= top <= 480 - 96


def test_crop_shrinks_if_the_image_is_tiny():
    crop, _left, _top = crop_around(np.zeros((50, 80, 3), np.uint8), 40, 25, 96)
    assert crop.shape == (50, 50, 3)


# -- building one candidate -----------------------------------------------------


def test_candidate_has_every_field_and_fits_the_frozen_schema(fx):
    packet = fx.frames[0]
    detection = detection_at(packet, 0.4, 0.6, score=0.7)
    config = OnboardConfig()
    candidate = build_candidate(
        packet, decode_jpeg(packet.image_jpeg), detection, 0, "my-model", config
    )
    assert isinstance(candidate, Candidate)
    assert candidate.frame_id == packet.frame_id
    assert candidate.candidate_id == f"cand-{packet.frame_id.removeprefix('frame-')}-0"
    assert candidate.timestamp_utc == packet.timestamp_utc
    assert candidate.onboard_score == 0.7
    assert candidate.onboard_model == "my-model"
    assert candidate.pixel_box == detection.box
    assert -90 <= candidate.est_lat_deg <= 90 and -180 <= candidate.est_lon_deg <= 180
    assert candidate.est_position_error_m > 0

    crop = decode_jpeg(candidate.crop_jpeg)
    assert crop.shape[0] == crop.shape[1]  # square
    assert config.crop_min_px <= crop.shape[0] <= config.crop_max_px
    thumbnail = decode_jpeg(candidate.thumbnail_jpeg)
    assert max(thumbnail.shape[:2]) == config.thumbnail_px

    schema = json.loads((SCHEMA_DIR / "Candidate.schema.json").read_text())
    jsonschema.validate(json.loads(candidate.to_json()), schema)


def test_crop_size_follows_the_box_within_limits(fx):
    packet = fx.frames[0]
    image = decode_jpeg(packet.image_jpeg)
    config = OnboardConfig(crop_pad_factor=3.0, crop_min_px=96, crop_max_px=256)

    def crop_side(box_size):
        box = box_at(packet, 0.4, 0.4, size=box_size)
        candidate = build_candidate(packet, image, Detection(box=box, score=0.5), 0, "m", config)
        return decode_jpeg(candidate.crop_jpeg).shape[0]

    assert crop_side(10) == 96  # 3 x 10 = 30, raised to the minimum
    assert crop_side(50) == 150  # 3 x 50
    assert crop_side(200) == 256  # 3 x 200 = 600, capped at the maximum


def test_detection_above_the_horizon_gives_no_candidate():
    packet = make_packet(tilt_down_deg=0.0)  # camera looks forward: top half is sky
    sky = Detection(box=box_at(packet, 0.5, 0.05), score=0.9)
    assert build_candidate(packet, decode_jpeg(packet.image_jpeg), sky, 0, "m") is None

    drone_end, _ground_end = make_queue_pair()
    agent = OnboardAgent(ScriptedDetector([sky]), drone_end, clock=VirtualClock())
    assert agent.process_frame(packet) == []
    assert agent.stats.no_position == 1
    assert agent.pending == 0


# -- choosing what to send --------------------------------------------------------


def test_low_scores_are_ignored_and_only_the_best_few_are_kept(fx):
    packet = fx.frames[0]
    scores = [0.10, 0.90, 0.30, 0.60, 0.80, 0.24]
    detections = [detection_at(packet, 0.1 + 0.1 * i, 0.5, s) for i, s in enumerate(scores)]
    drone_end, _ = make_queue_pair()
    config = OnboardConfig(min_score=0.25, max_candidates_per_frame=3)
    agent = OnboardAgent(ScriptedDetector(detections), drone_end, config, VirtualClock())

    candidates = agent.process_frame(packet)
    assert [c.onboard_score for c in candidates] == [0.90, 0.80, 0.60]
    assert len({c.candidate_id for c in candidates}) == 3  # ids are unique
    assert agent.stats.frames == 1
    assert agent.stats.detections == 6
    assert agent.stats.candidates == 3


def test_frame_with_no_detections_sends_nothing(fx):
    drone_end, ground_end = make_queue_pair()
    agent = OnboardAgent(ScriptedDetector([]), drone_end, clock=VirtualClock())
    assert agent.process_frame(fx.frames[0]) == []
    agent.step()
    assert ground_end.recv() is None


def test_full_frames_never_go_over_the_link(fx):
    """Every message is a Candidate, and far smaller than the frame it came from."""
    drone_end, ground_end = make_queue_pair()
    for packet in fx.frames:
        detector = ScriptedDetector(
            [detection_at(packet, 0.3, 0.3, 0.9), detection_at(packet, 0.6, 0.6, 0.8)]
        )
        agent = OnboardAgent(detector, drone_end, clock=VirtualClock())
        agent.process_frame(packet)
        agent.step()
        sent = []
        while (data := ground_end.recv()) is not None:
            sent.append(data)
        assert len(sent) == 2
        for data in sent:
            assert isinstance(wire.decode(data), Candidate)
            assert len(data) < len(packet.image_jpeg) / 4


# -- the radio ----------------------------------------------------------------------


def test_best_score_is_sent_first_on_a_slow_link(fx):
    packet = fx.frames[0]
    detections = [
        detection_at(packet, 0.2, 0.5, 0.30),
        detection_at(packet, 0.4, 0.5, 0.90),
        detection_at(packet, 0.6, 0.5, 0.60),
    ]
    clock = VirtualClock()
    near, ground_end = make_queue_pair()
    slow = SimulatedEndpoint(near, LinkConfig(bandwidth_kbps=8.0), clock)  # 1 kB/s
    # Nobody answers in this test, so switch resends off (a very long wait).
    config = OnboardConfig(resend_after_s=1e9)
    agent = OnboardAgent(ScriptedDetector(detections), slow, config, clock)
    agent.process_frame(packet)

    agent.step()
    assert agent.stats.sends == 1  # radio busy: the other two wait in the agent's queue

    arrived = []
    for _ in range(600):  # one minute of pretend time
        clock.advance(0.1)
        agent.step()
        arrived += drain(ground_end)
    assert [c.onboard_score for c in arrived] == [0.90, 0.60, 0.30]


def test_full_queue_drops_the_lowest_scores(fx):
    packet = fx.frames[0]
    scores = [0.5, 0.9, 0.3, 0.7, 0.4]
    detections = [detection_at(packet, 0.1 + 0.15 * i, 0.5, s) for i, s in enumerate(scores)]
    drone_end, ground_end = make_queue_pair()
    config = OnboardConfig(max_candidates_per_frame=5, queue_limit=2)
    agent = OnboardAgent(ScriptedDetector(detections), drone_end, config, VirtualClock())
    agent.process_frame(packet)
    assert agent.pending == 2
    assert agent.stats.dropped_queue_full == 3
    agent.step()
    assert sorted(c.onboard_score for c in drain(ground_end)) == [0.7, 0.9]


def test_unanswered_candidate_is_resent_then_given_up(fx):
    packet = fx.frames[0]
    clock = VirtualClock()
    near, ground_end = make_queue_pair()
    dead_link = SimulatedEndpoint(near, LinkConfig(loss_rate=1.0), clock)  # loses everything
    config = OnboardConfig(resend_after_s=1.0, max_sends=3)
    log = EventLog(clock)
    agent = OnboardAgent(
        ScriptedDetector([detection_at(packet, 0.5, 0.5, 0.8)]), dead_link, config, clock, log
    )
    agent.process_frame(packet)
    for _ in range(100):  # 10 s of pretend time
        agent.step()
        clock.advance(0.1)

    assert ground_end.recv() is None
    assert agent.stats.sends == 3
    assert agent.stats.resends == 2
    assert agent.stats.gave_up == 1
    assert agent.pending == 0
    assert [e["attempt"] for e in log.of_kind("candidate_sent")] == [1, 2, 3]
    assert len(log.of_kind("candidate_gave_up")) == 1


def test_no_resend_once_the_verdict_arrives(fx):
    packet = fx.frames[0]
    clock = VirtualClock()
    drone_end, ground_end = make_queue_pair()
    config = OnboardConfig(resend_after_s=1.0)
    agent = OnboardAgent(
        ScriptedDetector([detection_at(packet, 0.5, 0.5, 0.8)]), drone_end, config, clock
    )
    (candidate,) = agent.process_frame(packet)
    agent.step()
    ground_end.send(wire.encode(verdict_for(candidate, clock)))
    for _ in range(50):
        clock.advance(0.1)
        agent.step()
    assert agent.stats.sends == 1 and agent.stats.resends == 0


def test_verdicts_are_matched_counted_and_reported(fx):
    packet = fx.frames[0]
    clock = VirtualClock()
    drone_end, ground_end = make_queue_pair()
    heard = []
    detections = [detection_at(packet, 0.3, 0.5, 0.8), detection_at(packet, 0.6, 0.5, 0.7)]
    agent = OnboardAgent(
        ScriptedDetector(detections),
        drone_end,
        clock=clock,
        on_verdict=lambda candidate, verdict: heard.append((candidate, verdict)),
    )
    first, second = agent.process_frame(packet)
    agent.step()
    assert agent.pending == 2

    clock.advance(2.0)
    ground_end.send(wire.encode(verdict_for(first, clock, confirmed=True)))
    ground_end.send(wire.encode(verdict_for(second, clock, confirmed=False)))
    arrived = agent.step()

    assert [v.candidate_id for v in arrived] == [first.candidate_id, second.candidate_id]
    assert agent.pending == 0
    assert (agent.stats.verdicts, agent.stats.confirmed, agent.stats.rejected) == (2, 1, 1)
    assert [(c.candidate_id, v.status) for c, v in heard] == [
        (first.candidate_id, VerdictStatus.CONFIRMED),
        (second.candidate_id, VerdictStatus.REJECTED),
    ]
    assert agent.results == heard
    assert agent.round_trips_s == pytest.approx([2.0, 2.0])

    # A repeated verdict (answer to a resend) is ignored, not counted twice.
    ground_end.send(wire.encode(verdict_for(first, clock)))
    agent.step()
    assert agent.stats.verdicts == 2 and len(heard) == 2


def test_damaged_message_does_not_crash_the_agent(fx):
    clock = VirtualClock()
    drone_end, ground_end = make_queue_pair()
    log = EventLog(clock)
    agent = OnboardAgent(ScriptedDetector([]), drone_end, clock=clock, log=log)
    ground_end.send(b"\x00\x01 static on the line")
    assert agent.step() == []
    assert len(log.of_kind("bad_message")) == 1


# -- repeat sightings (de-duplication) ------------------------------------------------
#
# These use a packet built in the test: 640 px wide, 90 degree field of view,
# 40 m altitude, so one pixel is 0.125 m on the sea below the drone.


def later(packet, seconds, number):
    """The same frame, taken ``seconds`` later, with a new frame id."""
    return packet.model_copy(
        update={
            "frame_id": f"frame-{number:06d}",
            "timestamp_utc": packet.timestamp_utc + timedelta(seconds=seconds),
        }
    )


def dedup_agent(detections, config=None, link=None, clock=None, log=None):
    """An agent whose detector returns whatever is currently in ``detections``."""
    if link is None:
        link, _ = make_queue_pair()
    detector = ScriptedDetector(lambda _image: list(detections))
    return OnboardAgent(detector, link, config, clock or VirtualClock(), log)


def test_same_object_in_following_frames_is_sent_once():
    packet = make_packet()
    log = EventLog(VirtualClock())
    agent = dedup_agent([detection_at(packet, 0.5, 0.5, 0.8)], log=log)

    sent = [agent.process_frame(later(packet, i, i)) for i in range(4)]  # 4 frames, 1 s apart

    assert [len(candidates) for candidates in sent] == [1, 0, 0, 0]
    assert agent.stats.candidates == 1
    assert agent.stats.repeats_held_back == 3
    held = log.of_kind("repeat_held_back")
    assert len(held) == 3
    assert {e["same_as"] for e in held} == {sent[0][0].candidate_id}
    assert [e["frame_id"] for e in held] == ["frame-000001", "frame-000002", "frame-000003"]


def test_object_is_sent_again_after_the_window():
    packet = make_packet()
    agent = dedup_agent([detection_at(packet, 0.5, 0.5, 0.8)], OnboardConfig(dedup_window_s=10.0))
    assert len(agent.process_frame(later(packet, 0, 0))) == 1
    assert len(agent.process_frame(later(packet, 9, 1))) == 0  # inside the window
    assert len(agent.process_frame(later(packet, 11, 2))) == 1  # a fresh look
    assert len(agent.process_frame(later(packet, 12, 3))) == 0  # window restarted at 11 s


def test_clearly_better_look_is_sent_anyway():
    packet = make_packet()
    detections = [detection_at(packet, 0.5, 0.5, 0.50)]
    agent = dedup_agent(detections, OnboardConfig(dedup_score_margin=0.15))
    assert len(agent.process_frame(later(packet, 0, 0))) == 1

    detections[0] = detection_at(packet, 0.5, 0.5, 0.60)  # only a little better
    assert len(agent.process_frame(later(packet, 1, 1))) == 0

    detections[0] = detection_at(packet, 0.5, 0.5, 0.70)  # 0.20 better than what was sent
    assert [c.onboard_score for c in agent.process_frame(later(packet, 2, 2))] == [0.70]

    detections[0] = detection_at(packet, 0.5, 0.5, 0.75)  # now measured against 0.70
    assert len(agent.process_frame(later(packet, 3, 3))) == 0


def test_something_far_away_is_not_a_repeat():
    packet = make_packet()
    detections = [detection_at(packet, 0.2, 0.5, 0.8)]
    agent = dedup_agent(detections, OnboardConfig(dedup_radius_m=10.0))
    agent.process_frame(later(packet, 0, 0))

    # 0.4 of 640 px = 256 px = 32 m away: a different object.
    detections[0] = detection_at(packet, 0.6, 0.5, 0.8)
    assert len(agent.process_frame(later(packet, 1, 1))) == 1

    # 0.05 of 640 px = 32 px = 4 m from the second one: the same object.
    detections[0] = detection_at(packet, 0.65, 0.5, 0.8)
    assert len(agent.process_frame(later(packet, 2, 2))) == 0
    assert agent.stats.candidates == 2


def test_two_detections_in_one_frame_are_never_merged():
    packet = make_packet()
    close_pair = [detection_at(packet, 0.50, 0.5, 0.8), detection_at(packet, 0.53, 0.5, 0.7)]
    agent = dedup_agent(close_pair)
    assert len(agent.process_frame(later(packet, 0, 0))) == 2  # 2.4 m apart, both sent
    assert len(agent.process_frame(later(packet, 1, 1))) == 0  # next frame: both are repeats
    assert agent.stats.repeats_held_back == 2


def test_repeat_is_recognised_after_the_drone_has_moved():
    """Same spot on the sea, seen from a different drone position and pixel."""
    first = make_packet()
    fix = geolocate_pixel(first, 400.0, 300.0)

    # Move the drone 6 m north-east and work out which pixel now shows that spot.
    lat, lon = LocalFrame(first.lat_deg, first.lon_deg).to_latlon(4.0, 4.5)
    second = later(first, 1, 1).model_copy(update={"lat_deg": lat, "lon_deg": lon})
    u, v = latlon_to_pixel(second, fix.lat_deg, fix.lon_deg)
    assert (round(u), round(v)) != (400, 300)  # it really is a different pixel

    detections = [Detection(box=box_around(400.0, 300.0), score=0.8)]
    agent = dedup_agent(detections)
    assert len(agent.process_frame(first)) == 1
    detections[0] = Detection(box=box_around(u, v), score=0.8)
    assert len(agent.process_frame(second)) == 0


def test_dedup_can_be_switched_off():
    packet = make_packet()
    agent = dedup_agent([detection_at(packet, 0.5, 0.5, 0.8)], OnboardConfig(dedup_radius_m=0.0))
    for i in range(3):
        assert len(agent.process_frame(later(packet, i, i))) == 1
    assert agent.stats.repeats_held_back == 0


def test_candidate_that_never_got_through_does_not_block_the_next_sighting():
    packet = make_packet()
    clock = VirtualClock()
    near, _ = make_queue_pair()
    dead_link = SimulatedEndpoint(near, LinkConfig(loss_rate=1.0), clock)
    config = OnboardConfig(resend_after_s=1.0, max_sends=1, dedup_window_s=60.0)
    agent = dedup_agent([detection_at(packet, 0.5, 0.5, 0.8)], config, dead_link, clock)

    assert len(agent.process_frame(later(packet, 0, 0))) == 1
    for _ in range(30):  # 3 s: sent once, never answered, given up
        agent.step()
        clock.advance(0.1)
    assert agent.stats.gave_up == 1
    # Still inside the 60 s window, but the ground never heard of it: send again.
    assert len(agent.process_frame(later(packet, 5, 1))) == 1


def test_candidate_dropped_from_a_full_queue_does_not_block_the_next_sighting():
    packet = make_packet()
    detections = [detection_at(packet, 0.2, 0.5, 0.9), detection_at(packet, 0.7, 0.5, 0.4)]
    config = OnboardConfig(queue_limit=1, dedup_window_s=60.0)
    agent = dedup_agent(detections, config)
    agent.process_frame(later(packet, 0, 0))
    assert agent.stats.dropped_queue_full == 1  # the 0.4 one was thrown away unsent

    sent = agent.process_frame(later(packet, 1, 1))
    # The 0.9 one is a repeat. The 0.4 one was never sent, so it is tried again
    # (and dropped again, because the queue is still full of the better one).
    assert [c.onboard_score for c in sent] == [0.4]
    assert agent.stats.repeats_held_back == 1


def test_rejected_sighting_gets_one_second_look():
    packet = make_packet()
    clock = VirtualClock()
    drone_end, ground_end = make_queue_pair()
    agent = dedup_agent(
        [detection_at(packet, 0.5, 0.5, 0.8)],
        OnboardConfig(dedup_max_looks=2),
        drone_end,
        clock,
    )

    def answer(candidate, confirmed):
        agent.step()  # send it
        ground_end.send(wire.encode(verdict_for(candidate, clock, confirmed)))
        agent.step()  # read the verdict

    (first,) = agent.process_frame(later(packet, 0, 0))
    assert agent.process_frame(later(packet, 1, 1)) == []  # no verdict yet: hold back
    answer(first, confirmed=False)

    (second,) = agent.process_frame(later(packet, 2, 2))  # rejected: second look goes
    assert second.candidate_id != first.candidate_id
    answer(second, confirmed=False)

    # Rejected twice: that is the limit, no third look inside the window.
    assert agent.process_frame(later(packet, 3, 3)) == []
    assert agent.process_frame(later(packet, 4, 4)) == []
    assert agent.stats.candidates == 2
    assert agent.stats.repeats_held_back == 3


def test_confirmed_sighting_is_not_sent_again_inside_the_window():
    packet = make_packet()
    clock = VirtualClock()
    drone_end, ground_end = make_queue_pair()
    agent = dedup_agent(
        [detection_at(packet, 0.5, 0.5, 0.8)], OnboardConfig(dedup_window_s=10.0), drone_end, clock
    )
    (first,) = agent.process_frame(later(packet, 0, 0))
    agent.step()
    ground_end.send(wire.encode(verdict_for(first, clock, confirmed=True)))
    agent.step()

    for i in range(1, 10):  # the operator already has it: no copies
        assert agent.process_frame(later(packet, i, i)) == []
    assert agent.stats.confirmed == 1
    # After the window: one fresh candidate, i.e. a position update.
    assert len(agent.process_frame(later(packet, 10, 10))) == 1


def test_second_looks_can_be_switched_off():
    packet = make_packet()
    clock = VirtualClock()
    drone_end, ground_end = make_queue_pair()
    agent = dedup_agent(
        [detection_at(packet, 0.5, 0.5, 0.8)], OnboardConfig(dedup_max_looks=1), drone_end, clock
    )
    (first,) = agent.process_frame(later(packet, 0, 0))
    agent.step()
    ground_end.send(wire.encode(verdict_for(first, clock, confirmed=False)))
    agent.step()
    assert agent.process_frame(later(packet, 1, 1)) == []
