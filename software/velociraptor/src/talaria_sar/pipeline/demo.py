"""One-command demo of the two-tier pipeline.

    uv run python -m talaria_sar.pipeline.demo

A simulated drone flies a search. Every frame goes through the onboard
detector; candidates cross a simulated radio link; the ground detector
confirms or rejects each one; verdicts come back. At the end you get a summary,
a log, the saved crops and a map.

Try a weak radio:

    uv run python -m talaria_sar.pipeline.demo --bandwidth-kbps 16 --latency-ms 300 --loss 0.02

Try real ZeroMQ sockets (drone and ground as two threads, in real time):

    uv run python -m talaria_sar.pipeline.demo --transport zmq --max-frames 60

Try the stock YOLO placeholder (finds nothing on the drawn swimmer: see README):

    uv run python -m talaria_sar.pipeline.demo --detector yolo --max-frames 20

Output goes to a new folder per run: ``out.nosync/phase2/run-<time>/``.

NOTE ON GROUND TRUTH: the simulator knows where the person really is. The
pipeline never sees that. This demo uses it only AFTER the run, to score the
results and draw the true track on the map.
"""

from __future__ import annotations

import argparse
import math
import threading
import time
from datetime import datetime
from pathlib import Path

import folium

from talaria_sar.datatypes import Candidate, FramePacket, Verdict, VerdictStatus
from talaria_sar.geo import LocalFrame
from talaria_sar.pipeline.clock import Clock, RealClock, VirtualClock
from talaria_sar.pipeline.detector import assets_for, make_detector
from talaria_sar.pipeline.eventlog import OUTPUT_DIR, EventLog
from talaria_sar.pipeline.ground_server import GroundConfig, GroundServer
from talaria_sar.pipeline.link_sim import LinkConfig, LinkStats, SimulatedEndpoint
from talaria_sar.pipeline.onboard_agent import OnboardAgent, OnboardConfig
from talaria_sar.pipeline.runner import make_simulated_pair, run_virtual
from talaria_sar.pipeline.transport import ZmqEndpoint
from talaria_sar.sim import GroundTruth, SimConfig, SimWorld


def _is_real_person(candidate: Candidate, truth: GroundTruth) -> bool:
    """SCORING ONLY: does this candidate's box sit on the true person?"""
    box = truth.person_pixel_box
    if not truth.person_in_view or box is None:
        return False
    u, v = candidate.pixel_box.center
    return box.x_min <= u <= box.x_max and box.y_min <= v <= box.y_max


def _true_error_m(candidate: Candidate, truth: GroundTruth) -> float:
    """SCORING ONLY: metres between the estimated and the true position."""
    frame = LocalFrame(truth.person_lat_deg, truth.person_lon_deg)
    east, north = frame.to_local(candidate.est_lat_deg, candidate.est_lon_deg)
    return math.hypot(east, north)


def _link_line(name: str, stats: LinkStats, duration_s: float) -> str:
    rate = stats.airtime_bytes / duration_s / 1000.0 if duration_s > 0 else 0.0
    return (
        f"| {name} | {stats.messages} | {stats.lost} | {stats.airtime_bytes / 1000.0:.1f} kB "
        f"| {rate:.2f} kB/s | {stats.mean_delay_s:.2f} s | {stats.max_delay_s:.2f} s |"
    )


def _write_map(
    path: Path,
    drone_track: list[tuple[float, float]],
    person_track: list[tuple[float, float]],
    results: list[tuple[Candidate, Verdict]],
) -> None:
    """Leaflet map: drone track, true person track, and every answered candidate."""
    fmap = folium.Map(location=drone_track[0], zoom_start=17, control_scale=True)
    folium.PolyLine(drone_track, color="#3366cc", weight=2, tooltip="drone track").add_to(fmap)
    folium.PolyLine(
        person_track, color="#cc0000", weight=3, tooltip="TRUE person drift (hidden from pipeline)"
    ).add_to(fmap)
    for candidate, verdict in results:
        confirmed = verdict.status == VerdictStatus.CONFIRMED
        folium.CircleMarker(
            (candidate.est_lat_deg, candidate.est_lon_deg),
            radius=7 if confirmed else 3,
            color="#00aa00" if confirmed else "#888888",
            fill=True,
            fill_opacity=0.8 if confirmed else 0.4,
            tooltip=(
                f"{candidate.candidate_id}: {verdict.status.value}, "
                f"onboard {candidate.onboard_score:.2f}, ground {verdict.ground_score:.2f}"
            ),
        ).add_to(fmap)
        if confirmed and candidate.est_position_error_m is not None:
            # Circle showing the estimated 1-sigma position error.
            folium.Circle(
                (candidate.est_lat_deg, candidate.est_lon_deg),
                radius=candidate.est_position_error_m,
                color="#00aa00",
                weight=1,
                fill=False,
            ).add_to(fmap)
    fmap.save(str(path))


def _run_zmq(
    frames,
    agent_factory,
    server_factory,
    link_config: LinkConfig,
    clock: Clock,
    seed: int,
    on_frame,
) -> tuple[OnboardAgent, GroundServer, SimulatedEndpoint, SimulatedEndpoint, float]:
    """Run drone and ground as two threads joined by real ZeroMQ sockets."""
    ready = threading.Event()
    stop = threading.Event()
    box: dict = {}

    def ground_thread() -> None:
        # A ZeroMQ socket must be created and used in the same thread.
        raw = ZmqEndpoint("tcp://127.0.0.1:*", bind=True)  # * = any free port
        link = SimulatedEndpoint(raw, link_config, clock, seed=seed + 1)
        box["address"], box["link"] = raw.address, link
        box["server"] = server = server_factory(link)
        ready.set()
        while not stop.is_set():
            server.step()
            time.sleep(0.002)
        link.close()

    thread = threading.Thread(target=ground_thread, daemon=True)
    thread.start()
    ready.wait(timeout=10)
    print(f"ground server listening on {box['address']} (ZeroMQ)")

    drone_link = SimulatedEndpoint(
        ZmqEndpoint(box["address"], bind=False), link_config, clock, seed=seed
    )
    agent = agent_factory(drone_link)
    start = clock.now_s()
    for packet in frames:
        agent.process_frame(packet)
        on_frame(packet)
        agent.step()
    deadline = clock.now_s() + 60.0
    while agent.pending and clock.now_s() < deadline:
        agent.step()
        time.sleep(0.005)
    duration = clock.now_s() - start
    stop.set()
    thread.join(timeout=5)
    drone_link.close()
    return agent, box["server"], drone_link, box["link"], duration


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Two-tier SAR pipeline demo: simulated drone -> onboard detector -> "
        "simulated radio -> ground detector -> verdicts."
    )
    parser.add_argument("--seed", type=int, default=1, help="simulated world seed")
    parser.add_argument("--max-frames", type=int, default=None, help="stop the flight early")
    parser.add_argument(
        "--fps", type=float, default=1.0, help="camera frames per second (each takes ~0.2 s to run)"
    )
    parser.add_argument(
        "--detector",
        choices=["auto", "phase1", "sim", "yolo"],
        default="auto",
        help="auto = the trained Phase 1 models if their weights are present, otherwise the "
        "stand-in (default). phase1 = Phase 1 models (fails if untrained). "
        "sim = colour-blob stand-in. yolo = stock pretrained YOLO",
    )
    parser.add_argument(
        "--onboard-min-score",
        type=float,
        default=0.045,
        help="onboard score needed to send a candidate. The default is set very low ON "
        "PURPOSE so the stand-in detector raises false alarms for the ground model to reject.",
    )
    parser.add_argument("--confirm-score", type=float, default=GroundConfig.confirm_score)
    parser.add_argument("--transport", choices=["inproc", "zmq"], default="inproc")
    parser.add_argument(
        "--bandwidth-kbps", type=float, default=None, help="radio limit in kilobits/s (both ways)"
    )
    parser.add_argument("--latency-ms", type=float, default=0.0)
    parser.add_argument("--jitter-ms", type=float, default=0.0)
    parser.add_argument("--loss", type=float, default=0.0, help="packet loss rate, 0 to 1")
    parser.add_argument("--packet-retries", type=int, default=0, help="radio retries per packet")
    args = parser.parse_args(argv)

    run_dir = OUTPUT_DIR / f"run-{datetime.now():%Y%m%d-%H%M%S}"
    run_dir.mkdir(parents=True, exist_ok=True)

    # Detectors first: which pictures the simulator uses depends on them.
    onboard_detector = make_detector(args.detector, "onboard")
    ground_detector = make_detector(args.detector, "ground")
    world = SimWorld(
        SimConfig(frame_interval_s=1.0 / args.fps),
        seed=args.seed,
        assets=assets_for(onboard_detector),
    )
    link_config = LinkConfig(
        bandwidth_kbps=args.bandwidth_kbps,
        latency_ms=args.latency_ms,
        jitter_ms=args.jitter_ms,
        loss_rate=args.loss,
        packet_retries=args.packet_retries,
    )
    virtual = args.transport == "inproc"
    clock: Clock = VirtualClock(world.config.start_time_utc) if virtual else RealClock()
    log = EventLog(clock, run_dir / "events.jsonl")

    def agent_factory(link) -> OnboardAgent:
        return OnboardAgent(
            onboard_detector, link, OnboardConfig(min_score=args.onboard_min_score), clock, log
        )

    def server_factory(link) -> GroundServer:
        config = GroundConfig(confirm_score=args.confirm_score, crop_dir=run_dir / "crops")
        return GroundServer(ground_detector, link, config, clock, log)

    # While flying, remember the truth and the drone track FOR SCORING AND THE MAP.
    truths: dict[str, GroundTruth] = {}
    drone_track: list[tuple[float, float]] = []
    person_track: list[tuple[float, float]] = []

    def frames():
        for packet, truth in world.fly(world.make_demo_task(), max_frames=args.max_frames):
            truths[packet.frame_id] = truth
            person_track.append((truth.person_lat_deg, truth.person_lon_deg))
            yield packet  # only the packet goes into the pipeline

    frame_bytes = [0]  # total size of every camera frame, to compare with what was sent

    def on_frame(packet: FramePacket) -> None:
        drone_track.append((packet.lat_deg, packet.lon_deg))
        frame_bytes[0] += len(packet.image_jpeg)
        if len(drone_track) % 50 == 0:
            print(f"  ...{len(drone_track)} frames")

    print(
        f"flying: seed {args.seed}, {args.fps:g} fps, detector '{args.detector}', "
        f"transport {args.transport}"
    )
    print(
        f"link: {args.bandwidth_kbps or 'unlimited'} kbps, {args.latency_ms:g} ms latency, "
        f"{args.loss:.0%} packet loss"
    )
    started = time.perf_counter()
    if virtual:
        drone_link, ground_link = make_simulated_pair(
            clock, link_config, link_config, seed=args.seed
        )
        agent, server = agent_factory(drone_link), server_factory(ground_link)
        duration_s = run_virtual(
            frames(), agent, server, clock, world.config.frame_interval_s, on_frame=on_frame
        )
    else:
        agent, server, drone_link, ground_link, duration_s = _run_zmq(
            frames(), agent_factory, server_factory, link_config, clock, args.seed, on_frame
        )
    wall_s = time.perf_counter() - started
    log.close()

    # ---- Score against the truth (after the run) and write the summary ----
    a, g = agent.stats, server.stats
    outcome = {(real, status): 0 for real in (True, False) for status in VerdictStatus}
    confirmed_lines = []
    for candidate, verdict in server.results:
        truth = truths[candidate.frame_id]
        real = _is_real_person(candidate, truth)
        outcome[(real, verdict.status)] += 1
        if verdict.status == VerdictStatus.CONFIRMED:
            est = candidate.est_position_error_m
            confirmed_lines.append(
                f"| {candidate.candidate_id} | {candidate.onboard_score:.2f} "
                f"| {verdict.ground_score:.2f} | {candidate.est_lat_deg:.6f}, "
                f"{candidate.est_lon_deg:.6f} | {'?' if est is None else f'{est:.1f} m'} "
                f"| {_true_error_m(candidate, truth):.1f} m | {'yes' if real else 'NO'} |"
            )
    frames_with_person = sum(t.person_in_view for t in truths.values())
    clock_kind = "pretend time" if virtual else "real time"

    summary = [
        "# Phase 2 pipeline demo",
        "",
        f"Seed {args.seed}, {args.fps:g} fps, detector `{args.detector}` "
        f"(onboard `{agent.detector.name}`, ground `{server.detector.name}`), "
        f"transport `{args.transport}`.",
        f"Link: {args.bandwidth_kbps or 'unlimited'} kbps, {args.latency_ms:g} ms latency, "
        f"{args.jitter_ms:g} ms jitter, {args.loss:.0%} packet loss, "
        f"{args.packet_retries} packet retries (same both ways).",
        f"Flight: {a.frames} frames in {duration_s:.0f} s of {clock_kind} "
        f"(ran in {wall_s:.0f} s). The person was in view in {frames_with_person} frames.",
        "",
        "## Onboard",
        "",
        f"- {a.detections} detections, {a.candidates} became candidates "
        f"(score at least {agent.config.min_score:g}, best {agent.config.max_candidates_per_frame}"
        " per frame)",
        f"- {a.repeats_held_back} repeat sightings of the same object held back "
        f"(within {agent.config.dedup_radius_m:g} m and {agent.config.dedup_window_s:g} s)",
        f"- {a.sends} sends ({a.resends} resends), {a.dropped_queue_full} dropped (queue full), "
        f"{a.gave_up} never answered",
        f"- {a.bytes_sent / 1000.0:.1f} kB handed to the radio. Full video would have been "
        f"about {frame_bytes[0] / 1e6:.1f} MB.",
        "",
        "## Link",
        "",
        "| direction | messages | lost | on air | average rate | mean delay | longest delay |",
        "|---|---|---|---|---|---|---|",
        _link_line("uplink (candidates)", drone_link.stats, duration_s),
        _link_line("downlink (verdicts)", ground_link.stats, duration_s),
        "",
        "## Ground",
        "",
        f"- {g.received} candidate messages received ({g.duplicates} repeats), "
        f"{g.confirmed} confirmed, {g.rejected} rejected",
        "",
        "Scored against the simulator's hidden truth:",
        "",
        "| | confirmed | rejected |",
        "|---|---|---|",
        f"| really the person | {outcome[(True, VerdictStatus.CONFIRMED)]} "
        f"| {outcome[(True, VerdictStatus.REJECTED)]} |",
        f"| false alarm | {outcome[(False, VerdictStatus.CONFIRMED)]} "
        f"| {outcome[(False, VerdictStatus.REJECTED)]} |",
        "",
        "## Confirmed detections",
        "",
    ]
    if confirmed_lines:
        summary += [
            "| candidate | onboard | ground | estimated position | estimated error "
            "| true error | real? |",
            "|---|---|---|---|---|---|---|",
            *confirmed_lines,
            "",
            "`true error` is small here because the simulator's drone pose is exact. "
            "`estimated error` is what to expect with real sensors (see geolocation.py).",
        ]
    else:
        summary.append("None.")
    summary += [
        "",
        "A CONFIRMED verdict only means: hold position, tell the operator, wait for a human.",
    ]
    text = "\n".join(summary) + "\n"
    (run_dir / "summary.md").write_text(text)
    if drone_track:
        _write_map(run_dir / "map.html", drone_track, person_track, server.results)

    print()
    print(text)
    print(f"output folder: {run_dir}")
    print("  summary.md    this summary")
    print("  events.jsonl  every event, one JSON object per line")
    print("  crops/        the crop of every candidate, named <id>_<verdict>.jpg")
    print("  map.html      open in a browser (needs internet for the map tiles)")


if __name__ == "__main__":
    main()
