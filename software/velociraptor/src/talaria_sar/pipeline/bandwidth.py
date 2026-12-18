"""Bandwidth report: how many kB/s does the drone-to-ground link need?

Run it:

    uv run python -m talaria_sar.pipeline.bandwidth

It prints three tables and writes them to ``out.nosync/phase2/bandwidth.md``.

1. LINK NEEDED AT DIFFERENT FRAME RATES. The link does not carry frames, it
   carries candidates, so the load is

       kB/s = frames per second x candidates per frame x kB per candidate

   Frame rate matters only through how many candidates it produces. The number
   that really drives the link is the detector's FALSE ALARM RATE, because real
   people are rare and false alarms are not. Sending full video is shown next
   to it for comparison.

2. WHAT A RADIO CAN CARRY. Turns a radio's bit rate into candidates per second.

3. A WEAK LINK, SIMULATED. Runs the real agent and server over the link
   simulator at several bandwidths, to show what happens when the load is
   bigger than the link: the queue fills and low-score candidates are dropped.

Message sizes are MEASURED by building real candidates from the sample frames
with the current ``OnboardConfig``, not typed in by hand. They will change when
the fixtures are rebuilt with real photos (real sea compresses differently).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import timedelta

import numpy as np

from talaria_sar.datatypes import PixelBox
from talaria_sar.imaging import decode_jpeg
from talaria_sar.pipeline import wire
from talaria_sar.pipeline.clock import VirtualClock
from talaria_sar.pipeline.detector import Detection, ScriptedDetector
from talaria_sar.pipeline.eventlog import OUTPUT_DIR
from talaria_sar.pipeline.ground_server import GroundServer
from talaria_sar.pipeline.link_sim import LinkConfig
from talaria_sar.pipeline.onboard_agent import OnboardAgent, OnboardConfig, build_candidate
from talaria_sar.pipeline.runner import make_simulated_pair, run_virtual
from talaria_sar.testing import Fixtures, load_fixtures

FRAME_RATES_FPS = (1, 2, 5, 10, 15, 30)
# Candidates per frame, averaged over a flight. ASSUMPTION: illustrative values.
# The real number is the onboard model's false-alarm rate, which Phase 1 measures.
CANDIDATES_PER_FRAME = (0.01, 0.1, 1.0, 3.0)

# Rough nominal bit rates, kilobits per second. ASSUMPTIONS: check the datasheet
# of whichever radio is chosen, and measure it at range over water.
RADIOS_KBPS = (
    ("Telemetry radio, slow long-range setting", 16.0),
    ("Telemetry radio (SiK default air rate)", 64.0),
    ("Telemetry radio, fast setting", 250.0),
    ("4G/LTE uplink, weak signal", 1000.0),
    ("Wi-Fi or digital video link", 10000.0),
)
# ASSUMPTION: only about half of a radio's nominal rate is usable for our data
# (packet headers, error correction, telemetry sharing the link, retries).
USABLE_FRACTION = 0.5


@dataclass(frozen=True)
class MessageSizes:
    """Average sizes in bytes, measured from the sample data."""

    candidate_compact: float  # one Candidate in the compact wire format
    candidate_json: float  # the same in plain JSON (base64 images)
    crop: float  # the crop JPEG alone
    thumbnail: float  # the thumbnail JPEG alone
    verdict: float  # one Verdict coming back down
    full_frame: float  # one whole camera frame as JPEG
    samples: int  # how many candidates were measured


def measure_message_sizes(
    fixtures: Fixtures | None = None, config: OnboardConfig | None = None
) -> MessageSizes:
    """Build candidates from the sample frames and measure them."""
    fx = fixtures or load_fixtures()
    config = config or OnboardConfig()
    frames = {f.frame_id: f for f in fx.frames}

    compact, as_json, crops, thumbs = [], [], [], []
    for sample in fx.candidates:
        packet = frames[sample.frame_id]
        # Re-cut the candidate with the CURRENT crop settings, using the box
        # recorded in the sample candidate.
        candidate = build_candidate(
            packet,
            decode_jpeg(packet.image_jpeg),
            Detection(box=sample.pixel_box, score=sample.onboard_score),
            0,
            "bandwidth-measurement",
            config,
        )
        if candidate is None:
            continue
        compact.append(len(wire.encode(candidate, "compact")))
        as_json.append(len(wire.encode(candidate, "json")))
        crops.append(len(candidate.crop_jpeg))
        thumbs.append(len(candidate.thumbnail_jpeg))
    if not compact:
        raise RuntimeError("no candidates could be built from the fixtures")

    return MessageSizes(
        candidate_compact=float(np.mean(compact)),
        candidate_json=float(np.mean(as_json)),
        crop=float(np.mean(crops)),
        thumbnail=float(np.mean(thumbs)),
        verdict=float(np.mean([len(wire.encode(v)) for v in fx.verdicts])),
        full_frame=float(np.mean([len(f.image_jpeg) for f in fx.frames])),
        samples=len(compact),
    )


def required_kB_per_s(fps: float, candidates_per_frame: float, message_bytes: float) -> float:
    """Link load in kilobytes per second (1 kB = 1000 bytes)."""
    return fps * candidates_per_frame * message_bytes / 1000.0


def _kB(value: float) -> str:
    """Format a kB/s number with sensible precision."""
    if value >= 100:
        return f"{value:,.0f}"
    if value >= 1:
        return f"{value:.1f}"
    return f"{value:.2f}"


def frame_rate_table(sizes: MessageSizes) -> str:
    """Table 1: uplink kB/s for each frame rate and candidate rate."""
    header = "| frame rate | " + " | ".join(f"{rate:g} cand/frame" for rate in CANDIDATES_PER_FRAME)
    lines = [
        header + " | full video (JPEG frames) |",
        "|---|" + "---|" * (len(CANDIDATES_PER_FRAME) + 1),
    ]
    for fps in FRAME_RATES_FPS:
        cells = [
            _kB(required_kB_per_s(fps, rate, sizes.candidate_compact))
            for rate in CANDIDATES_PER_FRAME
        ]
        video = _kB(fps * sizes.full_frame / 1000.0)
        lines.append(f"| {fps} fps | " + " | ".join(cells) + f" | {video} |")
    return "\n".join(lines)


def radio_table(sizes: MessageSizes) -> str:
    """Table 2: how many candidates per second each kind of radio can carry."""
    lines = [
        "| radio (nominal rate, ASSUMPTION) | usable kB/s | candidates per second "
        "| 1 fps full video? |",
        "|---|---|---|---|",
    ]
    for name, kbps in RADIOS_KBPS:
        usable_kB = kbps * USABLE_FRACTION / 8.0  # kilobits -> kilobytes
        per_second = usable_kB * 1000.0 / sizes.candidate_compact
        video = "yes" if usable_kB * 1000.0 >= sizes.full_frame else "no"
        lines.append(f"| {name}, {kbps:g} kbps | {_kB(usable_kB)} | {per_second:.1f} | {video} |")
    return "\n".join(lines)


@dataclass(frozen=True)
class TrialResult:
    """What happened in one simulated run over a weak link."""

    bandwidth_kbps: float
    offered_kB_per_s: float  # what the drone tried to send
    candidates: int
    answered: int
    dropped_queue_full: int
    gave_up: int
    resends: int
    mean_delay_s: float  # candidate made -> verdict back on the drone
    max_delay_s: float


def run_link_trial(
    bandwidth_kbps: float,
    fps: float = 2.0,
    candidates_per_frame: int = 1,
    duration_s: float = 30.0,
    loss_rate: float = 0.0,
    latency_ms: float = 100.0,
    fixtures: Fixtures | None = None,
    seed: int = 0,
) -> TrialResult:
    """Push a steady stream of candidates through a simulated link and count what survives.

    Uses the real ``OnboardAgent`` and ``GroundServer`` on a virtual clock. The
    detector is scripted: every frame "contains" ``candidates_per_frame``
    detections with random scores, so the score-ordered queue has work to do.
    """
    fx = fixtures or load_fixtures()
    template = fx.frames[0]
    width, height = template.camera.width_px, template.camera.height_px
    rng = np.random.default_rng(seed)

    # A fresh list of scripted detections for every frame.
    def detections_for_next_frame() -> list[Detection]:
        result = []
        for _ in range(candidates_per_frame):
            x = float(rng.uniform(0.1, 0.8) * width)
            y = float(rng.uniform(0.1, 0.8) * height)
            box = PixelBox(x_min=x, y_min=y, x_max=x + 30.0, y_max=y + 30.0)
            result.append(Detection(box=box, score=float(rng.uniform(0.3, 0.95))))
        return result

    onboard_detector = ScriptedDetector(lambda _image: detections_for_next_frame())
    # The ground "model" just says no: this trial measures the link, not accuracy.
    ground_detector = ScriptedDetector([])

    link = LinkConfig(bandwidth_kbps=bandwidth_kbps, latency_ms=latency_ms, loss_rate=loss_rate)
    clock = VirtualClock()
    drone_end, ground_end = make_simulated_pair(clock, link, link, seed=seed)
    agent = OnboardAgent(
        onboard_detector,
        drone_end,
        # De-duplication off: this trial measures the link, so every scripted
        # detection must become a message.
        OnboardConfig(max_candidates_per_frame=candidates_per_frame, dedup_radius_m=0.0),
        clock,
    )
    server = GroundServer(ground_detector, ground_end, clock=clock)

    interval_s = 1.0 / fps
    frames = [
        template.model_copy(
            update={
                "frame_id": f"frame-{i:06d}",
                "timestamp_utc": template.timestamp_utc + timedelta(seconds=i * interval_s),
            }
        )
        for i in range(round(duration_s * fps))
    ]

    run_virtual(frames, agent, server, clock, interval_s)

    s = agent.stats
    mean_message_bytes = s.bytes_sent / s.sends if s.sends else 0.0
    waits = agent.round_trips_s
    return TrialResult(
        bandwidth_kbps=bandwidth_kbps,
        offered_kB_per_s=s.candidates * mean_message_bytes / duration_s / 1000.0,
        candidates=s.candidates,
        answered=s.verdicts,
        dropped_queue_full=s.dropped_queue_full,
        gave_up=s.gave_up,
        resends=s.resends,
        mean_delay_s=float(np.mean(waits)) if waits else 0.0,
        max_delay_s=float(np.max(waits)) if waits else 0.0,
    )


def weak_link_table(
    bandwidths_kbps: tuple[float, ...] = (8.0, 16.0, 32.0, 64.0, 250.0),
    fps: float = 2.0,
    duration_s: float = 30.0,
    loss_rate: float = 0.0,
    fixtures: Fixtures | None = None,
) -> str:
    """Table 3: the same candidate stream pushed through links of different bandwidth."""
    lines = [
        "| link | usable kB/s | offered kB/s | answered | dropped (queue full) "
        "| mean wait | longest wait |",
        "|---|---|---|---|---|---|---|",
    ]
    for kbps in bandwidths_kbps:
        r = run_link_trial(
            kbps, fps=fps, duration_s=duration_s, loss_rate=loss_rate, fixtures=fixtures
        )
        lines.append(
            f"| {kbps:g} kbps | {_kB(kbps / 8.0)} | {_kB(r.offered_kB_per_s)} "
            f"| {r.answered} of {r.candidates} | {r.dropped_queue_full} "
            f"| {r.mean_delay_s:.1f} s | {r.max_delay_s:.1f} s |"
        )
    return "\n".join(lines)


def report(fixtures: Fixtures | None = None, with_simulation: bool = True) -> str:
    """The whole report as Markdown text."""
    fx = fixtures or load_fixtures()
    sizes = measure_message_sizes(fx)
    saving = 100.0 * (1.0 - sizes.candidate_compact / sizes.candidate_json)
    parts = [
        "# Phase 2 link bandwidth report",
        "",
        "Units: 1 kB = 1000 bytes. Radio datasheets use kilobits: 8 kbps = 1 kB/s.",
        "",
        "## Message sizes (measured from the sample frames)",
        "",
        "| message | bytes |",
        "|---|---|",
        f"| Candidate, compact wire format | {sizes.candidate_compact:,.0f} |",
        f"| Candidate, JSON wire format | {sizes.candidate_json:,.0f} |",
        f"| ...of which crop JPEG | {sizes.crop:,.0f} |",
        f"| ...of which thumbnail JPEG | {sizes.thumbnail:,.0f} |",
        f"| Verdict (downlink) | {sizes.verdict:,.0f} |",
        f"| One full 1080p frame, JPEG | {sizes.full_frame:,.0f} |",
        "",
        f"Measured on {sizes.samples} candidates. Compact saves {saving:.0f} % over JSON. "
        f"One full frame is as big as {sizes.full_frame / sizes.candidate_compact:.0f} candidates.",
        "The sample frames are synthetic: redo this when the fixtures have real photos.",
        "",
        "## 1. Uplink needed, kB/s",
        "",
        "kB/s = frame rate x candidates per frame x candidate size (compact format).",
        "",
        frame_rate_table(sizes),
        "",
        "- `cand/frame` is the average over a flight: 0.01 means one candidate every",
        "  100 frames. It is set by the onboard model's false-alarm rate (Phase 1).",
        "- The agent caps candidates at 3 per frame, so the last column is the worst case.",
        "- Full video here is one JPEG per frame. A real video codec (H.264/H.265) is",
        "  roughly 10 to 50 times smaller at high frame rates (ASSUMPTION, not measured),",
        "  which is still far more than candidates.",
        "- Resends on a lossy link add to these numbers.",
        f"- Downlink: one {sizes.verdict:,.0f}-byte Verdict per candidate, "
        f"about {100.0 * sizes.verdict / sizes.candidate_compact:.0f} % of the uplink.",
        "",
        "## 2. What a radio can carry",
        "",
        f"Assuming {USABLE_FRACTION:.0%} of the nominal rate is usable (ASSUMPTION).",
        "",
        radio_table(sizes),
    ]
    if with_simulation:
        parts += [
            "",
            "## 3. A weak link, simulated",
            "",
            "2 frames per second, 1 candidate per frame, for 30 s, 100 ms latency, no loss.",
            "Real agent and server over the link simulator.",
            "",
            weak_link_table(fixtures=fx),
            "",
            "- When offered kB/s is above the link's kB/s, the queue fills and the",
            "  lowest-score candidates are dropped. High scores still get through.",
            "- `wait` is from the candidate being made to its verdict reaching the drone.",
        ]
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Print the link bandwidth report.")
    parser.add_argument(
        "--no-sim", action="store_true", help="skip the simulated weak-link table (faster)"
    )
    args = parser.parse_args(argv)

    text = report(with_simulation=not args.no_sim)
    print(text)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / "bandwidth.md"
    path.write_text(text)
    print(f"written to {path}")


if __name__ == "__main__":
    main()
