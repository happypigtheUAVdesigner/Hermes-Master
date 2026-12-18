"""The onboard agent: the part of the pipeline that runs on the drone.

For every camera frame it:
1. runs the small onboard detector,
2. keeps the best few detections above a minimum score,
3. works out where each one is on the sea (lat/lon + error),
4. cuts a small crop and a tiny thumbnail around it,
5. packs those into a ``Candidate`` and queues it for the radio.

FULL VIDEO IS NEVER SENT. A 1080p frame is about 220 kB; a candidate is about
4 kB. The frame stays on the drone.

THE SEND QUEUE. The radio may be much slower than the detector, so candidates
wait in a queue ordered by score: the most promising goes first. If the queue
overflows, the LOWEST score is thrown away, never the highest.

REPEAT SIGHTINGS. The same person shows up in several frames in a row. Sending
every one wastes the radio and floods the operator with copies. So a detection
that lands within ``dedup_radius_m`` of one already sent in the last
``dedup_window_s`` is held back, with two exceptions that favour not missing
a person:

* its score is clearly better than the one sent (a better look), or
* the ground REJECTED the earlier one: then one more is sent as a second
  look (``dedup_max_looks`` in total), because a person is only in view for a
  few frames per pass and one wrong rejection must not be the end of it.

A sighting the ground CONFIRMED is not re-sent inside the window: the operator
already has it. After the window it is sent afresh, which gives a position
update every ``dedup_window_s`` while the drone holds over the person.

RESENDS. The radio can lose messages. The ground's ``Verdict`` doubles as the
receipt: if none comes back within ``resend_after_s``, the candidate goes back
in the queue, up to ``max_sends`` attempts in total.

HUMAN IN THE LOOP. This agent only reports. On a confirmed verdict it calls
``on_verdict`` (so a later phase can start the orbit and alert the operator)
and does nothing else by itself.

Use from Python:

    agent = OnboardAgent(detector, link)
    for packet in frames:
        agent.process_frame(packet)   # detect and queue
        agent.step()                  # talk to the radio; call this often

Or run it as a program against a ground server on ZeroMQ:

    uv run python -m talaria_sar.pipeline.onboard_agent --connect tcp://127.0.0.1:5555
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from talaria_sar.datatypes import Candidate, FramePacket, Verdict, VerdictStatus
from talaria_sar.geo import LocalFrame
from talaria_sar.imaging import decode_jpeg, encode_jpeg, make_thumbnail
from talaria_sar.pipeline import wire
from talaria_sar.pipeline.clock import Clock, RealClock
from talaria_sar.pipeline.detector import Detection, Detector
from talaria_sar.pipeline.eventlog import EventLog
from talaria_sar.pipeline.geolocation import GeoErrorModel, geolocate_box
from talaria_sar.pipeline.transport import Endpoint


@dataclass
class OnboardConfig:
    """Settings for the onboard agent."""

    #: Detections scoring below this are ignored.
    min_score: float = 0.25
    #: At most this many candidates per frame (the highest scores).
    max_candidates_per_frame: int = 3

    # --- the crop sent to the ground model ---
    #: Crop side = this many times the larger side of the detection box, so
    #: the ground model sees some sea around the person for context.
    crop_pad_factor: float = 3.0
    crop_min_px: int = 96  # never smaller than this (if the frame allows)
    crop_max_px: int = 256  # never larger than this: keeps the message small
    crop_jpeg_quality: int = 85

    # --- the thumbnail for the operator's screen ---
    thumbnail_px: int = 48
    thumbnail_jpeg_quality: int = 70

    # --- repeat sightings of the same object (see the module docstring) ---
    #: Detections closer than this to an earlier sighting count as the same
    #: object. 0 switches de-duplication off. ASSUMPTION: 10 m is about 2.5x
    #: the estimated position error at 40 m altitude. Too small and repeats
    #: slip through; too large and two people close together are merged.
    dedup_radius_m: float = 10.0
    #: Seconds after a sighting was sent during which repeats are held back.
    dedup_window_s: float = 10.0
    #: A repeat is sent anyway if its score beats the sent one by this much.
    dedup_score_margin: float = 0.15
    #: Candidates the ground may be sent for one object inside one window while
    #: it keeps rejecting them: the first, plus second looks. 1 = no second look.
    dedup_max_looks: int = 2

    # --- the radio ---
    wire_format: str = "compact"  # see wire.py
    queue_limit: int = 20  # candidates waiting to be sent; lowest score dropped beyond this
    resend_after_s: float = 5.0  # no verdict this long after sending -> send again
    max_sends: int = 3  # total attempts per candidate (first send + resends)


@dataclass
class OnboardStats:
    """Counters for one run."""

    frames: int = 0
    detections: int = 0  # everything the detector returned
    candidates: int = 0  # detections that became candidates
    no_position: int = 0  # detections skipped: pixel looked above the horizon
    repeats_held_back: int = 0  # detections skipped: same object as a recent candidate
    sends: int = 0  # messages handed to the radio (including resends)
    resends: int = 0
    bytes_sent: int = 0
    dropped_queue_full: int = 0
    gave_up: int = 0  # candidates never answered after max_sends
    verdicts: int = 0
    confirmed: int = 0
    rejected: int = 0


@dataclass
class _Outgoing:
    """A candidate that is queued or waiting for its verdict."""

    candidate: Candidate
    data: bytes  # already encoded for the radio
    sends: int = 0
    deadline_s: float = 0.0  # when to give up waiting for the verdict
    queued: bool = True
    made_s: float = 0.0  # when it was created (for round-trip timing)


@dataclass
class _Sighting:
    """Something we recently sent a candidate for, remembered to spot repeats."""

    candidate_id: str  # the candidate that was sent for it
    lat_deg: float  # latest estimated position (follows the object as it drifts)
    lon_deg: float
    sent_frame_utc: datetime  # time of the frame the sent candidate came from
    sent_score: float
    looks: int = 1  # candidates sent for this object in the current window
    verdict: VerdictStatus | None = None  # the ground's answer to the last one (None = not yet)


def crop_around(
    image: np.ndarray, center_u: float, center_v: float, side_px: int
) -> tuple[np.ndarray, int, int]:
    """Cut a square of ``side_px`` centred on a pixel, shifted to stay inside the image.

    Returns (crop, left, top) where (left, top) is the crop's corner in the image.
    """
    h, w = image.shape[:2]
    side = int(min(side_px, h, w))
    left = int(min(max(round(center_u - side / 2), 0), w - side))
    top = int(min(max(round(center_v - side / 2), 0), h - side))
    return image[top : top + side, left : left + side], left, top


def build_candidate(
    packet: FramePacket,
    image: np.ndarray,
    detection: Detection,
    index: int,
    model_name: str,
    config: OnboardConfig | None = None,
    geo_errors: GeoErrorModel | None = None,
) -> Candidate | None:
    """Turn one detection in a frame into a ``Candidate``.

    ``image`` is the decoded frame (passed in so it is decoded once per frame).
    Returns None if the detection cannot be placed on the sea (it looks at or
    above the horizon), since a candidate without a position is no use to the
    search map.
    """
    config = config or OnboardConfig()
    fix = geolocate_box(packet, detection.box, geo_errors)
    if fix is None:
        return None

    box = detection.box
    side = round(config.crop_pad_factor * max(box.width, box.height))
    side = min(max(side, config.crop_min_px), config.crop_max_px)
    crop, _left, _top = crop_around(image, *box.center, side)
    crop = np.ascontiguousarray(crop)
    thumbnail = make_thumbnail(crop, config.thumbnail_px)

    return Candidate(
        # Same naming as the Phase 0 fixtures: cand-<frame number>-<index in frame>.
        candidate_id=f"cand-{packet.frame_id.removeprefix('frame-')}-{index}",
        frame_id=packet.frame_id,
        timestamp_utc=packet.timestamp_utc,
        crop_jpeg=encode_jpeg(crop, config.crop_jpeg_quality),
        thumbnail_jpeg=encode_jpeg(thumbnail, config.thumbnail_jpeg_quality),
        onboard_score=min(max(detection.score, 0.0), 1.0),
        onboard_model=model_name,
        pixel_box=box,
        est_lat_deg=fix.lat_deg,
        est_lon_deg=fix.lon_deg,
        est_position_error_m=fix.error_m,
    )


class OnboardAgent:
    """Runs the onboard half of the pipeline. See the module docstring."""

    def __init__(
        self,
        detector: Detector,
        link: Endpoint,
        config: OnboardConfig | None = None,
        clock: Clock | None = None,
        log: EventLog | None = None,
        geo_errors: GeoErrorModel | None = None,
        on_verdict: Callable[[Candidate, Verdict], None] | None = None,
    ) -> None:
        self.detector = detector
        self.link = link
        self.config = config or OnboardConfig()
        self.clock = clock or RealClock()
        self.log = log
        self.geo_errors = geo_errors
        self.on_verdict = on_verdict
        self.stats = OnboardStats()
        #: Every answered candidate with its verdict, in the order answers arrived.
        self.results: list[tuple[Candidate, Verdict]] = []
        #: Seconds from each candidate being made to its verdict arriving (same order).
        self.round_trips_s: list[float] = []
        # Every candidate still queued or awaiting a verdict, by candidate_id.
        self._outgoing: dict[str, _Outgoing] = {}
        # Objects seen recently, for spotting repeat sightings.
        self._sightings: list[_Sighting] = []

    # -- logging helper -------------------------------------------------------

    def _note(self, event: str, **details) -> None:
        if self.log is not None:
            self.log.write("onboard", event, **details)

    # -- frames in ------------------------------------------------------------

    def process_frame(self, packet: FramePacket) -> list[Candidate]:
        """Detect in one frame and queue the resulting candidates. Returns them."""
        cfg = self.config
        self.stats.frames += 1
        detections = self.detector.detect(packet)
        self.stats.detections += len(detections)

        keep = sorted(
            (d for d in detections if d.score >= cfg.min_score),
            key=lambda d: d.score,
            reverse=True,
        )[: cfg.max_candidates_per_frame]
        if not keep:
            return []

        image = decode_jpeg(packet.image_jpeg)
        candidates = []
        # Forget sightings older than the window (measured in frame time).
        self._sightings = [
            s
            for s in self._sightings
            if (packet.timestamp_utc - s.sent_frame_utc).total_seconds() < cfg.dedup_window_s
        ]
        # Sightings from THIS frame are added only after the loop: two
        # detections in one picture are two different things, however close.
        new_sightings = []
        for index, detection in enumerate(keep):
            fix = geolocate_box(packet, detection.box, self.geo_errors)
            if fix is None:
                self.stats.no_position += 1
                self._note("detection_without_position", frame_id=packet.frame_id)
                continue

            sighting = self._nearest_sighting(fix.lat_deg, fix.lon_deg)
            if sighting is not None:
                sighting.lat_deg, sighting.lon_deg = fix.lat_deg, fix.lon_deg  # follow it
                better_look = detection.score > sighting.sent_score + cfg.dedup_score_margin
                second_look = (
                    sighting.verdict == VerdictStatus.REJECTED
                    and sighting.looks < cfg.dedup_max_looks
                )
                if not (better_look or second_look):
                    self.stats.repeats_held_back += 1
                    self._note(
                        "repeat_held_back",
                        frame_id=packet.frame_id,
                        same_as=sighting.candidate_id,
                        onboard_score=round(detection.score, 4),
                        est_lat_deg=fix.lat_deg,
                        est_lon_deg=fix.lon_deg,
                    )
                    continue

            candidate = build_candidate(
                packet, image, detection, index, self.detector.name, cfg, self.geo_errors
            )
            if candidate is None:  # cannot happen after the check above; kept for safety
                continue
            if sighting is not None:
                # A better look or a second look at something already sent: send
                # this one too, and measure future repeats against it.
                sighting.candidate_id = candidate.candidate_id
                sighting.sent_frame_utc = packet.timestamp_utc
                sighting.sent_score = candidate.onboard_score
                sighting.looks += 1
                sighting.verdict = None  # waiting for the ground again
            elif cfg.dedup_radius_m > 0:
                new_sightings.append(
                    _Sighting(
                        candidate.candidate_id,
                        fix.lat_deg,
                        fix.lon_deg,
                        packet.timestamp_utc,
                        candidate.onboard_score,
                    )
                )
            data = wire.encode(candidate, cfg.wire_format)
            self._outgoing[candidate.candidate_id] = _Outgoing(
                candidate, data, made_s=self.clock.now_s()
            )
            self.stats.candidates += 1
            candidates.append(candidate)
            self._note(
                "candidate_made",
                candidate_id=candidate.candidate_id,
                frame_id=candidate.frame_id,
                onboard_score=round(candidate.onboard_score, 4),
                est_lat_deg=candidate.est_lat_deg,
                est_lon_deg=candidate.est_lon_deg,
                est_position_error_m=candidate.est_position_error_m,
                message_bytes=len(data),
                crop_bytes=len(candidate.crop_jpeg),
                thumbnail_bytes=len(candidate.thumbnail_jpeg),
            )
        self._sightings += new_sightings
        self._trim_queue()
        return candidates

    def _nearest_sighting(self, lat_deg: float, lon_deg: float) -> _Sighting | None:
        """The closest remembered sighting within ``dedup_radius_m``, if any."""
        if self.config.dedup_radius_m <= 0 or not self._sightings:
            return None
        here = LocalFrame(lat_deg, lon_deg)
        best, best_distance = None, self.config.dedup_radius_m
        for sighting in self._sightings:
            east, north = here.to_local(sighting.lat_deg, sighting.lon_deg)
            distance = math.hypot(east, north)
            if distance <= best_distance:
                best, best_distance = sighting, distance
        return best

    def _forget_sighting(self, candidate_id: str) -> None:
        """A candidate never reached the ground: let the next sighting be sent."""
        self._sightings = [s for s in self._sightings if s.candidate_id != candidate_id]

    def _queued(self) -> list[_Outgoing]:
        return [o for o in self._outgoing.values() if o.queued]

    def _trim_queue(self) -> None:
        """If too many candidates are waiting, drop the lowest scores."""
        queued = sorted(self._queued(), key=lambda o: o.candidate.onboard_score, reverse=True)
        for item in queued[self.config.queue_limit :]:
            del self._outgoing[item.candidate.candidate_id]
            self._forget_sighting(item.candidate.candidate_id)
            self.stats.dropped_queue_full += 1
            self._note("candidate_dropped_queue_full", candidate_id=item.candidate.candidate_id)

    # -- radio ----------------------------------------------------------------

    def step(self) -> list[Verdict]:
        """Do one round of radio work. Call this often (every frame, or faster).

        Reads verdicts, re-queues unanswered candidates, and sends as many
        queued candidates as the link will take. Returns the verdicts that
        arrived during this call.
        """
        now = self.clock.now_s()
        cfg = self.config

        # 1. Read every verdict that has arrived.
        arrived = []
        while (data := self.link.recv()) is not None:
            try:
                message = wire.decode(data)
            except wire.WireError as exc:
                self._note("bad_message", error=str(exc))
                continue
            if isinstance(message, Verdict):
                arrived.append(message)
                self._handle_verdict(message)

        # 2. Anything sent long ago with no answer goes back in the queue.
        for item in list(self._outgoing.values()):
            if item.queued or now < item.deadline_s:
                continue
            if item.sends >= cfg.max_sends:
                del self._outgoing[item.candidate.candidate_id]
                self._forget_sighting(item.candidate.candidate_id)
                self.stats.gave_up += 1
                self._note("candidate_gave_up", candidate_id=item.candidate.candidate_id)
            else:
                item.queued = True

        # 3. Send, best score first, while the radio is free.
        queue = sorted(self._queued(), key=lambda o: o.candidate.onboard_score, reverse=True)
        for item in queue:
            if self.link.backlog_s() > 0.0:
                break  # radio still busy: keep the rest here, where we can re-order them
            self.link.send(item.data)
            item.sends += 1
            item.queued = False
            # Start the "no answer yet" timer when the message has left the radio.
            item.deadline_s = now + self.link.backlog_s() + cfg.resend_after_s
            self.stats.sends += 1
            self.stats.bytes_sent += len(item.data)
            if item.sends > 1:
                self.stats.resends += 1
            self._note(
                "candidate_sent",
                candidate_id=item.candidate.candidate_id,
                attempt=item.sends,
                message_bytes=len(item.data),
            )
        return arrived

    def _handle_verdict(self, verdict: Verdict) -> None:
        item = self._outgoing.pop(verdict.candidate_id, None)
        if item is None:
            return  # a second answer to a resend, or one we gave up on: ignore
        self.stats.verdicts += 1
        if verdict.status == VerdictStatus.CONFIRMED:
            self.stats.confirmed += 1
        else:
            self.stats.rejected += 1
        for sighting in self._sightings:
            if sighting.candidate_id == verdict.candidate_id:
                sighting.verdict = verdict.status  # decides whether a second look is sent
        round_trip_s = self.clock.now_s() - item.made_s
        self.results.append((item.candidate, verdict))
        self.round_trips_s.append(round_trip_s)
        self._note(
            "verdict_received",
            candidate_id=verdict.candidate_id,
            status=verdict.status.value,
            ground_score=round(verdict.ground_score, 4),
            round_trip_s=round(round_trip_s, 4),
        )
        if self.on_verdict is not None:
            self.on_verdict(item.candidate, verdict)

    @property
    def pending(self) -> int:
        """Candidates still queued or waiting for a verdict."""
        return len(self._outgoing)


# ---------------------------------------------------------------------------
# Run as a program: simulated drone -> ZeroMQ -> ground server
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    import time

    from talaria_sar.pipeline.detector import assets_for, make_detector
    from talaria_sar.pipeline.link_sim import LinkConfig, SimulatedEndpoint
    from talaria_sar.pipeline.transport import ZmqEndpoint
    from talaria_sar.sim import SimWorld

    parser = argparse.ArgumentParser(
        description="Onboard agent: fly the simulated drone and send candidates to a ground "
        "server over ZeroMQ. Start the ground server first."
    )
    parser.add_argument("--connect", default="tcp://127.0.0.1:5555", help="ground server address")
    parser.add_argument("--detector", choices=["sim", "yolo"], default="sim")
    parser.add_argument("--min-score", type=float, default=OnboardConfig.min_score)
    parser.add_argument("--seed", type=int, default=1, help="simulated world seed")
    parser.add_argument("--max-frames", type=int, default=None)
    parser.add_argument("--bandwidth-kbps", type=float, default=None, help="uplink limit")
    parser.add_argument("--latency-ms", type=float, default=0.0)
    parser.add_argument("--jitter-ms", type=float, default=0.0)
    parser.add_argument("--loss", type=float, default=0.0, help="packet loss rate, 0 to 1")
    args = parser.parse_args(argv)

    clock = RealClock()
    link: Endpoint = ZmqEndpoint(args.connect, bind=False)
    link = SimulatedEndpoint(
        link,
        LinkConfig(args.bandwidth_kbps, args.latency_ms, args.jitter_ms, args.loss),
        clock,
        seed=args.seed,
    )

    def announce(candidate: Candidate, verdict: Verdict) -> None:
        print(
            f"  {verdict.status.value.upper():9s} {candidate.candidate_id} "
            f"ground score {verdict.ground_score:.2f} at "
            f"{candidate.est_lat_deg:.6f}, {candidate.est_lon_deg:.6f}"
        )

    agent = OnboardAgent(
        make_detector(args.detector, "onboard"),
        link,
        OnboardConfig(min_score=args.min_score),
        clock,
        on_verdict=announce,
    )
    world = SimWorld(seed=args.seed, assets=assets_for(agent.detector))
    print(f"onboard agent: detector {agent.detector.name}, sending to {args.connect}")
    # GroundTruth (the second item) is deliberately ignored: the pipeline must not see it.
    for packet, _truth in world.fly(world.make_demo_task(), max_frames=args.max_frames):
        agent.process_frame(packet)
        agent.step()
    # Frames are finished. Keep the radio going until every candidate is answered.
    give_up_at = clock.now_s() + 60.0
    while agent.pending and clock.now_s() < give_up_at:
        agent.step()
        time.sleep(0.01)
    link.close()
    s = agent.stats
    print(
        f"done: {s.frames} frames, {s.candidates} candidates, {s.sends} sends "
        f"({s.resends} resends), {s.confirmed} confirmed, {s.rejected} rejected, "
        f"{s.gave_up} unanswered"
    )


if __name__ == "__main__":
    main()
