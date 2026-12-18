"""Sample data for every shared type, so each phase can be built and tested alone.

LOADING (what most code needs):

    from talaria_sar.testing import load_fixtures

    fx = load_fixtures()
    fx.frames_with_person      # list[FramePacket]
    fx.frames_without_person   # list[FramePacket]
    fx.ground_truth            # dict: frame_id -> GroundTruth
    fx.candidates              # list[Candidate]  (2 real, 1 false alarm)
    fx.verdicts                # list[Verdict]    (answers to the candidates, same order)
    fx.probability_grids       # list[ProbabilityGrid]  (a blob drifting over 3 time steps)
    fx.search_task             # SearchTask

The files live in ``tests/fixtures/`` and are committed to git.

REBUILDING (only needed if the simulator or its pictures change):

    uv run python -m talaria_sar.testing

Everything comes from the simulator with a fixed seed, so it is repeatable.
The scores on the candidates and verdicts are made-up but plausible numbers:
there is no detector yet.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import numpy as np
from pydantic import TypeAdapter

from talaria_sar.datatypes import (
    Candidate,
    FramePacket,
    GeoBounds,
    PixelBox,
    ProbabilityGrid,
    SearchTask,
    Verdict,
    VerdictStatus,
)
from talaria_sar.geo import pixel_to_latlon
from talaria_sar.imaging import decode_jpeg, encode_jpeg, make_thumbnail
from talaria_sar.sim import GroundTruth, SimConfig, SimWorld
from talaria_sar.sim.drift import steady_drift_velocity

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
FIXTURE_SEED = 1


@dataclass
class Fixtures:
    frames_with_person: list[FramePacket]
    frames_without_person: list[FramePacket]
    ground_truth: dict[str, GroundTruth]
    candidates: list[Candidate]
    verdicts: list[Verdict]
    probability_grids: list[ProbabilityGrid]
    search_task: SearchTask

    @property
    def frames(self) -> list[FramePacket]:
        """All sample frames, in time order."""
        return sorted(
            self.frames_with_person + self.frames_without_person, key=lambda f: f.timestamp_utc
        )


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def _read_list(name: str, item_type: type) -> list:
    return TypeAdapter(list[item_type]).validate_json((FIXTURE_DIR / name).read_bytes())


def load_fixtures() -> Fixtures:
    """Read all the sample data from ``tests/fixtures/`` (validated against the types)."""
    truths = _read_list("ground_truth.json", GroundTruth)
    return Fixtures(
        frames_with_person=_read_list("frames_with_person.json", FramePacket),
        frames_without_person=_read_list("frames_without_person.json", FramePacket),
        ground_truth={t.frame_id: t for t in truths},
        candidates=_read_list("candidates.json", Candidate),
        verdicts=_read_list("verdicts.json", Verdict),
        probability_grids=_read_list("probability_grids.json", ProbabilityGrid),
        search_task=SearchTask.from_json((FIXTURE_DIR / "search_task.json").read_bytes()),
    )


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------


def _crop(image: np.ndarray, center_u: float, center_v: float, size_px: int = 96) -> np.ndarray:
    """Cut a square of ``size_px`` around a pixel, kept inside the image."""
    h, w = image.shape[:2]
    left = int(min(max(center_u - size_px / 2, 0), w - size_px))
    top = int(min(max(center_v - size_px / 2, 0), h - size_px))
    return image[top : top + size_px, left : left + size_px]


def _make_candidate(
    packet: FramePacket, box: PixelBox, score: float, index: int, error_m: float
) -> Candidate:
    image = decode_jpeg(packet.image_jpeg)
    crop = _crop(image, *box.center)
    lat, lon = pixel_to_latlon(packet, *box.center)
    return Candidate(
        candidate_id=f"cand-{packet.frame_id.removeprefix('frame-')}-{index}",
        frame_id=packet.frame_id,
        timestamp_utc=packet.timestamp_utc,
        crop_jpeg=encode_jpeg(crop, quality=90),
        thumbnail_jpeg=encode_jpeg(make_thumbnail(crop, 48), quality=80),
        onboard_score=score,
        onboard_model="fixture-onboard-detector",
        pixel_box=box,
        est_lat_deg=lat,
        est_lon_deg=lon,
        est_position_error_m=error_m,
    )


def _drifting_blob_grids(world: SimWorld) -> list[ProbabilityGrid]:
    """Three probability maps: a blob that drifts downstream and spreads out."""
    config = world.config
    cell = 50.0
    half = config.area_size_m / 2.0
    n = int(config.area_size_m / cell)  # 40 x 40 cells over the 2 km sea area
    # Cell-centre coordinates in local metres. Row 0 = south, column 0 = west.
    centres = -half + cell * (np.arange(n) + 0.5)
    east, north = np.meshgrid(centres, centres)
    south, west = world.frame.to_latlon(-half, -half)
    north_lat, east_lon = world.frame.to_latlon(half, half)
    bounds = GeoBounds(south_deg=south, west_deg=west, north_deg=north_lat, east_deg=east_lon)

    drift_e, drift_n = steady_drift_velocity(config)
    grids = []
    for step in range(3):
        elapsed_s = step * 600.0  # 0, 10 and 20 minutes after the report
        centre_e, centre_n = drift_e * elapsed_s, drift_n * elapsed_s
        sigma = 100.0 + 60.0 * step  # uncertainty grows with time
        density = np.exp(-((east - centre_e) ** 2 + (north - centre_n) ** 2) / (2 * sigma**2))
        # Probability in a cell = density x cell area. What is left over is the
        # chance that the person is outside the grid.
        probs = density / (2 * math.pi * sigma**2) * cell * cell
        probs = np.round(probs, 8)
        grids.append(
            ProbabilityGrid(
                timestamp_utc=config.start_time_utc + timedelta(seconds=elapsed_s),
                bounds=bounds,
                cell_size_m=cell,
                probabilities=probs.tolist(),
                prob_outside=max(0.0, 1.0 - float(probs.sum())),
            )
        )
    return grids


def build_fixtures() -> None:
    """Regenerate every file in ``tests/fixtures/`` from the simulator."""
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    world = SimWorld(SimConfig(), seed=FIXTURE_SEED)
    task = world.make_demo_task()
    run = list(world.fly(task))

    with_person = [(p, t) for p, t in run if t.person_in_view][:2]
    # Two empty frames from different parts of the flight.
    without_person = [(p, t) for p, t in run if not t.person_in_view][10:211:200]
    if len(with_person) < 2:
        raise RuntimeError("the fixture seed no longer shows the person in 2 frames")

    # Two real detections (lower score on the second, as a detector might give)
    # and one false alarm on empty sea.
    candidates = [
        _make_candidate(with_person[0][0], with_person[0][1].person_pixel_box, 0.62, 0, 4.0),
        _make_candidate(with_person[1][0], with_person[1][1].person_pixel_box, 0.47, 0, 4.0),
        _make_candidate(
            without_person[0][0],
            PixelBox(x_min=1200, y_min=300, x_max=1228, y_max=326),
            0.31,
            0,
            4.0,
        ),
    ]
    verdicts = [
        Verdict(
            candidate_id=c.candidate_id,
            status=status,
            ground_score=score,
            model_name="fixture-ground-model",
            timestamp_utc=c.timestamp_utc + timedelta(seconds=2),  # radio + thinking time
        )
        for c, status, score in zip(
            candidates,
            [VerdictStatus.CONFIRMED, VerdictStatus.CONFIRMED, VerdictStatus.REJECTED],
            [0.94, 0.88, 0.06],
            strict=True,
        )
    ]

    def dump(name: str, items: list) -> None:
        data = [json.loads(i.to_json()) for i in items]
        (FIXTURE_DIR / name).write_text(json.dumps(data, indent=1) + "\n")
        print(f"wrote tests/fixtures/{name} ({len(items)} items)")

    dump("frames_with_person.json", [p for p, _ in with_person])
    dump("frames_without_person.json", [p for p, _ in without_person])
    dump("ground_truth.json", [t for _, t in with_person + without_person])
    dump("candidates.json", candidates)
    dump("verdicts.json", verdicts)
    dump("probability_grids.json", _drifting_blob_grids(world))
    (FIXTURE_DIR / "search_task.json").write_text(task.to_json(indent=1) + "\n")
    print("wrote tests/fixtures/search_task.json")
    (FIXTURE_DIR / "fixture_info.json").write_text(
        json.dumps(
            {
                "seed": FIXTURE_SEED,
                "real_sea_photos": world.using_real_sea,
                "real_person_cutouts": world.using_real_person,
                "note": "Scores are invented. Images are simulator output, not real footage.",
            },
            indent=1,
        )
        + "\n"
    )


if __name__ == "__main__":
    build_fixtures()
