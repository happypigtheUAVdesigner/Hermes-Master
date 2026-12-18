"""Whole-pipeline tests: frames -> onboard agent -> link -> ground server -> verdicts."""

import math
import time

import pytest
from pipeline_helpers import detection_at, make_packet, make_sea_image

from talaria_sar.datatypes import VerdictStatus
from talaria_sar.geo import LocalFrame
from talaria_sar.pipeline.clock import RealClock, VirtualClock
from talaria_sar.pipeline.detector import ScriptedDetector, SimBlobDetector
from talaria_sar.pipeline.eventlog import EventLog
from talaria_sar.pipeline.ground_server import GroundServer
from talaria_sar.pipeline.link_sim import LinkConfig
from talaria_sar.pipeline.onboard_agent import OnboardAgent, OnboardConfig
from talaria_sar.pipeline.runner import make_simulated_pair, run_virtual


def scripted_pipeline(fx, uplink=None, downlink=None, seed=0, onboard_config=None):
    """Agent + server joined by a simulated link, with detectors that ignore pixels.

    Onboard "finds" two things in every frame. The ground "model" gives every
    crop a score of 0.8, so everything is confirmed. De-duplication is off
    unless a test passes its own config: these tests are about the link.
    """
    onboard_config = onboard_config or OnboardConfig(dedup_radius_m=0.0)
    clock = VirtualClock()
    log = EventLog(clock)
    drone_end, ground_end = make_simulated_pair(clock, uplink, downlink, seed=seed)
    template = fx.frames[0]
    onboard = ScriptedDetector(
        [detection_at(template, 0.3, 0.4, 0.9), detection_at(template, 0.6, 0.6, 0.5)]
    )
    ground = ScriptedDetector([detection_at(template, 0.0, 0.0, 0.8)])  # always "0.8"
    agent = OnboardAgent(onboard, drone_end, onboard_config, clock, log)
    server = GroundServer(ground, ground_end, clock=clock, log=log)
    return agent, server, clock, log, drone_end, ground_end


def test_perfect_link_every_candidate_gets_a_verdict(fx):
    agent, server, clock, log, *_ = scripted_pipeline(fx)
    run_virtual(fx.frames, agent, server, clock, frame_interval_s=1.0)

    expected = 2 * len(fx.frames)
    assert agent.stats.candidates == expected
    assert agent.stats.verdicts == expected
    assert agent.stats.confirmed == expected  # the scripted ground model says 0.8 to all
    assert agent.stats.resends == 0 and agent.pending == 0
    assert server.stats.received == expected

    # Both ends agree on which candidates exist and what was decided.
    onboard_view = {c.candidate_id: v.status for c, v in agent.results}
    ground_view = {c.candidate_id: v.status for c, v in server.results}
    assert onboard_view == ground_view
    assert set(onboard_view.values()) == {VerdictStatus.CONFIRMED}
    # Every candidate points back at a real frame.
    assert {c.frame_id for c, _ in agent.results} == {f.frame_id for f in fx.frames}
    # The story of each candidate is in the log, in order.
    for candidate, _verdict in agent.results:
        story = [e["event"] for e in log.events if e.get("candidate_id") == candidate.candidate_id]
        assert story == [
            "candidate_made",
            "candidate_sent",
            "candidate_received",
            "verdict_made",
            "verdict_received",
        ]


def test_lossy_link_is_survived_by_resending(fx):
    # packet_bytes is set huge so every message is ONE packet: then 40 % of
    # messages are lost whatever their size (sizes change when fixtures are rebuilt).
    lossy = LinkConfig(loss_rate=0.4, latency_ms=100.0, packet_bytes=1_000_000)
    config = OnboardConfig(resend_after_s=2.0, max_sends=30, dedup_radius_m=0.0)
    agent, server, clock, _log, drone_end, _ = scripted_pipeline(
        fx, uplink=lossy, downlink=lossy, seed=4, onboard_config=config
    )
    run_virtual(fx.frames, agent, server, clock, frame_interval_s=1.0)

    assert drone_end.stats.lost > 0, "the test link should actually lose something"
    assert agent.stats.resends > 0
    assert agent.stats.verdicts == agent.stats.candidates  # all answered in the end
    assert len(server.results) == agent.stats.candidates  # each judged exactly once


@pytest.mark.parametrize("seed", range(5))
def test_every_candidate_is_accounted_for_on_a_terrible_link(fx, seed):
    terrible = LinkConfig(bandwidth_kbps=4.0, latency_ms=500.0, jitter_ms=200.0, loss_rate=0.1)
    config = OnboardConfig(resend_after_s=3.0, max_sends=2, queue_limit=3, dedup_radius_m=0.0)
    agent, server, clock, *_ = scripted_pipeline(
        fx, uplink=terrible, downlink=terrible, seed=seed, onboard_config=config
    )
    run_virtual(fx.frames, agent, server, clock, frame_interval_s=1.0, drain_s=300.0)

    s = agent.stats
    # Nothing vanishes silently: answered + gave up + dropped + still waiting = made.
    assert s.verdicts + s.gave_up + s.dropped_queue_full + agent.pending == s.candidates
    assert s.confirmed + s.rejected == s.verdicts
    assert server.stats.confirmed + server.stats.rejected == len(server.results)


def test_slow_link_delays_verdicts_by_at_least_the_transmit_time(fx):
    slow = LinkConfig(bandwidth_kbps=16.0, latency_ms=200.0)  # 2 kB/s
    agent, server, clock, _log, drone_end, _ = scripted_pipeline(fx, uplink=slow, downlink=slow)
    run_virtual(fx.frames, agent, server, clock, frame_interval_s=1.0)

    assert agent.stats.verdicts == agent.stats.candidates
    smallest_message = agent.stats.bytes_sent / agent.stats.sends * 0.5
    quickest_possible = smallest_message / 2000.0 + 0.2 + 0.2  # transmit + latency each way
    assert min(agent.round_trips_s) >= quickest_possible
    assert drone_end.stats.mean_delay_s > 0.2


def test_same_seed_gives_exactly_the_same_run(fx):
    def run():
        bad = LinkConfig(bandwidth_kbps=32.0, jitter_ms=100.0, loss_rate=0.05)
        agent, server, clock, log, *_ = scripted_pipeline(fx, uplink=bad, downlink=bad, seed=11)
        run_virtual(fx.frames, agent, server, clock, frame_interval_s=1.0)
        return [(e["t_s"], e["source"], e["event"], e.get("candidate_id")) for e in log.events]

    assert run() == run()


def test_real_blob_detectors_find_and_locate_a_drawn_person():
    """Uses a picture drawn here (not a fixture), so the detectors really run.

    640 px wide, 90 degree field of view -> focal length 320 px. The orange
    square is 160 px right of centre, which at 40 m altitude is 20 m east when
    the drone heads north.
    """
    picture = make_sea_image(blob_center=(480, 240), seed=1)
    with_person = make_packet(picture, frame_id="frame-000001")
    empty = make_packet(make_sea_image(seed=2), frame_id="frame-000002")

    clock = VirtualClock()
    drone_end, ground_end = make_simulated_pair(clock)
    agent = OnboardAgent(SimBlobDetector.onboard(), drone_end, clock=clock)
    server = GroundServer(SimBlobDetector.ground(), ground_end, clock=clock)
    run_virtual([with_person, empty], agent, server, clock, frame_interval_s=1.0)

    confirmed = [(c, v) for c, v in agent.results if v.status == VerdictStatus.CONFIRMED]
    assert len(confirmed) == 1
    candidate, verdict = confirmed[0]
    assert candidate.frame_id == "frame-000001"
    assert candidate.onboard_model == "sim-blob-onboard"
    assert verdict.model_name == "sim-blob-ground"

    east, north = LocalFrame(with_person.lat_deg, with_person.lon_deg).to_local(
        candidate.est_lat_deg, candidate.est_lon_deg
    )
    assert east == pytest.approx(20.0, abs=0.5)
    assert north == pytest.approx(0.0, abs=0.5)
    assert math.isfinite(candidate.est_position_error_m)


def test_whole_pipeline_over_real_zeromq_sockets(fx):
    pytest.importorskip("zmq")
    from talaria_sar.pipeline.transport import ZmqEndpoint

    ground_link = ZmqEndpoint("tcp://127.0.0.1:*", bind=True)
    drone_link = ZmqEndpoint(ground_link.address, bind=False)
    try:
        clock = RealClock()
        template = fx.frames[0]
        agent = OnboardAgent(
            ScriptedDetector([detection_at(template, 0.4, 0.4, 0.9)]), drone_link, clock=clock
        )
        server = GroundServer(
            ScriptedDetector([detection_at(template, 0.0, 0.0, 0.2)]), ground_link, clock=clock
        )
        for packet in fx.frames:
            agent.process_frame(packet)

        deadline = time.monotonic() + 10.0
        while agent.pending and time.monotonic() < deadline:
            agent.step()
            server.step()
            time.sleep(0.005)

        assert agent.pending == 0, "verdicts did not come back over ZeroMQ in time"
        assert agent.stats.verdicts == len(fx.frames)
        assert agent.stats.rejected == len(fx.frames)  # the scripted ground model says 0.2
    finally:
        drone_link.close()
        ground_link.close()


def test_public_names_can_all_be_imported():
    import talaria_sar.pipeline as pipeline

    for name in pipeline.__all__:
        assert getattr(pipeline, name) is not None
    from talaria_sar.pipeline import Detector, GroundServer, OnboardAgent  # noqa: F401

    with pytest.raises(AttributeError):
        _ = pipeline.no_such_thing
