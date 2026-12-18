"""The ground server: the part of the pipeline that runs at the ground station.

For every ``Candidate`` that arrives over the link it:
1. runs the larger ground detector on the crop,
2. decides CONFIRMED (score at or above ``confirm_score``) or REJECTED,
3. sends a ``Verdict`` back to the drone,
4. logs everything and saves the crop as a .jpg for later review.

The ground model only sees the crop, not the whole frame. That is the point of
the two tiers: the crop is small enough for the radio, and the ground model can
blow it up and look much harder than the onboard model could.

DUPLICATES. The drone resends a candidate when no verdict came back (the
verdict may have been lost on the way down). The server remembers its answers,
so a repeat gets the same verdict again without re-running the model.

HUMAN IN THE LOOP. CONFIRMED here means "the ground model agrees this looks
like a person". It is a signal for the drone to hold position and for a human
operator to look. It is never a trigger for any action beyond that.

Use from Python:

    server = GroundServer(detector, link)
    server.step()          # call this often

Or run it as a program (then start the onboard agent in a second terminal):

    uv run python -m talaria_sar.pipeline.ground_server --bind tcp://127.0.0.1:5555
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from talaria_sar.datatypes import Candidate, Verdict, VerdictStatus
from talaria_sar.imaging import decode_jpeg
from talaria_sar.pipeline import wire
from talaria_sar.pipeline.clock import Clock, RealClock
from talaria_sar.pipeline.detector import Detector
from talaria_sar.pipeline.eventlog import OUTPUT_DIR, EventLog
from talaria_sar.pipeline.transport import Endpoint


@dataclass
class GroundConfig:
    """Settings for the ground server."""

    #: Ground score at or above this = CONFIRMED. ASSUMPTION: 0.5 is a
    #: placeholder. The right value comes from Phase 1's validation results
    #: (how many missed people are acceptable against how many false alarms).
    confirm_score: float = 0.5
    #: Folder for saved crops (``<crop_dir>/<candidate_id>_<status>.jpg``).
    #: None = do not save images.
    crop_dir: Path | None = None


@dataclass
class GroundStats:
    """Counters for one run."""

    received: int = 0  # candidate messages that arrived (including repeats)
    duplicates: int = 0  # repeats answered from memory
    bad_messages: int = 0  # arrived damaged or unreadable
    bytes_received: int = 0
    confirmed: int = 0
    rejected: int = 0


class GroundServer:
    """Runs the ground half of the pipeline. See the module docstring."""

    def __init__(
        self,
        detector: Detector,
        link: Endpoint,
        config: GroundConfig | None = None,
        clock: Clock | None = None,
        log: EventLog | None = None,
    ) -> None:
        self.detector = detector
        self.link = link
        self.config = config or GroundConfig()
        self.clock = clock or RealClock()
        self.log = log
        self.stats = GroundStats()
        #: Every distinct candidate with its verdict, in arrival order.
        self.results: list[tuple[Candidate, Verdict]] = []
        self._answers: dict[str, Verdict] = {}  # candidate_id -> verdict already given

    def _note(self, event: str, **details) -> None:
        if self.log is not None:
            self.log.write("ground", event, **details)

    def judge(self, candidate: Candidate) -> Verdict:
        """Run the ground model on one candidate's crop and decide. No network."""
        crop = decode_jpeg(candidate.crop_jpeg)
        detections = self.detector.detect_image(crop)
        # The crop was cut around one detection, so the strongest thing the
        # ground model finds anywhere in it is taken as its opinion.
        ground_score = max((d.score for d in detections), default=0.0)
        ground_score = min(max(ground_score, 0.0), 1.0)
        confirmed = ground_score >= self.config.confirm_score
        return Verdict(
            candidate_id=candidate.candidate_id,
            status=VerdictStatus.CONFIRMED if confirmed else VerdictStatus.REJECTED,
            ground_score=ground_score,
            model_name=self.detector.name,
            timestamp_utc=self.clock.utc_now(),
        )

    def handle(self, data: bytes) -> Verdict | None:
        """Deal with one message off the link. Returns the verdict sent, if any."""
        self.stats.bytes_received += len(data)
        try:
            message = wire.decode(data)
        except wire.WireError as exc:
            self.stats.bad_messages += 1
            self._note("bad_message", error=str(exc), message_bytes=len(data))
            return None
        if not isinstance(message, Candidate):
            self.stats.bad_messages += 1
            self._note("unexpected_message", kind=type(message).__name__)
            return None

        candidate = message
        self.stats.received += 1
        verdict = self._answers.get(candidate.candidate_id)
        if verdict is not None:
            # Seen before: our earlier verdict was probably lost. Say it again.
            self.stats.duplicates += 1
            self._note("candidate_repeat", candidate_id=candidate.candidate_id)
        else:
            self._note(
                "candidate_received",
                candidate_id=candidate.candidate_id,
                frame_id=candidate.frame_id,
                frame_utc=candidate.timestamp_utc.isoformat(),
                onboard_model=candidate.onboard_model,
                onboard_score=round(candidate.onboard_score, 4),
                pixel_box=candidate.pixel_box.model_dump(),
                est_lat_deg=candidate.est_lat_deg,
                est_lon_deg=candidate.est_lon_deg,
                est_position_error_m=candidate.est_position_error_m,
                message_bytes=len(data),
                crop_bytes=len(candidate.crop_jpeg),
                thumbnail_bytes=len(candidate.thumbnail_jpeg),
            )
            verdict = self.judge(candidate)
            self._answers[candidate.candidate_id] = verdict
            self.results.append((candidate, verdict))
            if verdict.status == VerdictStatus.CONFIRMED:
                self.stats.confirmed += 1
            else:
                self.stats.rejected += 1
            crop_file = self._save_crop(candidate, verdict)
            self._note(
                "verdict_made",
                candidate_id=verdict.candidate_id,
                status=verdict.status.value,
                ground_score=round(verdict.ground_score, 4),
                model_name=verdict.model_name,
                crop_file=crop_file,
            )

        self.link.send(wire.encode(verdict))
        return verdict

    def _save_crop(self, candidate: Candidate, verdict: Verdict) -> str | None:
        if self.config.crop_dir is None:
            return None
        self.config.crop_dir.mkdir(parents=True, exist_ok=True)
        path = self.config.crop_dir / f"{candidate.candidate_id}_{verdict.status.value}.jpg"
        path.write_bytes(candidate.crop_jpeg)
        return path.name

    def step(self) -> list[Verdict]:
        """Handle every message that has arrived. Call this often."""
        verdicts = []
        while (data := self.link.recv()) is not None:
            verdict = self.handle(data)
            if verdict is not None:
                verdicts.append(verdict)
        return verdicts


# ---------------------------------------------------------------------------
# Run as a program: wait for candidates on ZeroMQ
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    import time

    from talaria_sar.pipeline.detector import make_detector
    from talaria_sar.pipeline.link_sim import LinkConfig, SimulatedEndpoint
    from talaria_sar.pipeline.transport import ZmqEndpoint

    parser = argparse.ArgumentParser(
        description="Ground server: receive candidates over ZeroMQ, answer with verdicts. "
        "Stop with Ctrl+C."
    )
    parser.add_argument("--bind", default="tcp://127.0.0.1:5555", help="address to listen on")
    parser.add_argument("--detector", choices=["sim", "yolo"], default="sim")
    parser.add_argument("--confirm-score", type=float, default=GroundConfig.confirm_score)
    parser.add_argument("--out", type=Path, default=OUTPUT_DIR / "ground", help="log folder")
    parser.add_argument("--bandwidth-kbps", type=float, default=None, help="downlink limit")
    parser.add_argument("--latency-ms", type=float, default=0.0)
    parser.add_argument("--jitter-ms", type=float, default=0.0)
    parser.add_argument("--loss", type=float, default=0.0, help="packet loss rate, 0 to 1")
    args = parser.parse_args(argv)

    clock = RealClock()
    link: Endpoint = ZmqEndpoint(args.bind, bind=True)
    link = SimulatedEndpoint(
        link, LinkConfig(args.bandwidth_kbps, args.latency_ms, args.jitter_ms, args.loss), clock
    )
    log = EventLog(clock, args.out / "events.jsonl")
    server = GroundServer(
        make_detector(args.detector, "ground"),
        link,
        GroundConfig(confirm_score=args.confirm_score, crop_dir=args.out / "crops"),
        clock,
        log,
    )
    print(f"ground server: detector {server.detector.name}, listening on {args.bind}")
    print(f"logging to {args.out}  (Ctrl+C to stop)")
    try:
        while True:
            for verdict in server.step():
                print(
                    f"  {verdict.status.value.upper():9s} {verdict.candidate_id} "
                    f"ground score {verdict.ground_score:.2f}"
                )
            time.sleep(0.005)  # do not spin the CPU while idle
    except KeyboardInterrupt:
        pass
    finally:
        link.close()
        log.close()
    s = server.stats
    print(
        f"\nstopped: {s.received} candidates ({s.duplicates} repeats), "
        f"{s.confirmed} confirmed, {s.rejected} rejected"
    )


if __name__ == "__main__":
    main()
