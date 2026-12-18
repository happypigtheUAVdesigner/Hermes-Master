"""Write the JSON Schemas and one example JSON file for every message type.

Run it with:

    uv run sar-schemas

The files land in ``schemas/``. They are committed to git so that anything not
written in Python (a web dashboard, firmware, a teammate's tool) can read the
exact message format without running this code. A unit test fails if the
committed files drift out of date.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from talaria_sar.datatypes import (
    MESSAGE_TYPES,
    SCHEMA_VERSION,
    CameraIntrinsics,
    Candidate,
    DroneStatus,
    FramePacket,
    GeoBounds,
    MissionPhase,
    OperatorAction,
    OperatorDecision,
    PixelBox,
    ProbabilityGrid,
    SarModel,
    SearchPattern,
    SearchTask,
    Verdict,
    VerdictStatus,
    Waypoint,
)
from talaria_sar.imaging import encode_jpeg

# <repo>/schemas  (this file is <repo>/src/talaria_sar/datatypes/export.py)
SCHEMA_DIR = Path(__file__).resolve().parents[3] / "schemas"
LOCK_FILE = SCHEMA_DIR / "SCHEMA_LOCK.json"


def _tiny_jpeg(width: int, height: int) -> bytes:
    """A small flat blue image, so the example files stay short and readable."""
    image = np.full((height, width, 3), (30, 90, 140), dtype=np.uint8)
    return encode_jpeg(image, quality=50)


def build_examples() -> dict[str, SarModel]:
    """One hand-made, valid example of each message. Also used by the tests."""
    when = datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC)

    frame = FramePacket(
        frame_id="frame-000042",
        timestamp_utc=when,
        image_jpeg=_tiny_jpeg(16, 9),
        lat_deg=1.2600,
        lon_deg=104.1200,
        alt_m=40.0,
        roll_deg=0.0,
        pitch_deg=0.0,
        yaw_deg=90.0,
        vel_north_mps=0.0,
        vel_east_mps=10.0,
        camera=CameraIntrinsics.from_hfov(1920, 1080, 73.0),
    )
    candidate = Candidate(
        candidate_id="cand-000042-0",
        frame_id=frame.frame_id,
        timestamp_utc=when,
        crop_jpeg=_tiny_jpeg(8, 8),
        thumbnail_jpeg=_tiny_jpeg(4, 4),
        onboard_score=0.41,
        onboard_model="yolo-nano-placeholder",
        pixel_box=PixelBox(x_min=950, y_min=530, x_max=970, y_max=552),
        est_lat_deg=1.26001,
        est_lon_deg=104.12002,
        est_position_error_m=5.0,
    )
    verdict = Verdict(
        candidate_id=candidate.candidate_id,
        status=VerdictStatus.CONFIRMED,
        ground_score=0.93,
        model_name="ground-model-placeholder",
        timestamp_utc=when,
    )
    grid = ProbabilityGrid(
        timestamp_utc=when,
        bounds=GeoBounds(south_deg=1.2500, west_deg=104.1100, north_deg=1.2527, east_deg=104.1127),
        cell_size_m=100.0,
        # 3 x 3 cells, row 0 = south. The cells add up to 0.9; 0.1 is "outside the grid".
        probabilities=[
            [0.05, 0.10, 0.05],
            [0.10, 0.30, 0.10],
            [0.05, 0.10, 0.05],
        ],
        prob_outside=0.10,
    )
    task = SearchTask(
        task_id="task-0001",
        created_utc=when,
        pattern=SearchPattern.PARALLEL_TRACK,
        waypoints=[
            Waypoint(lat_deg=1.2500, lon_deg=104.1100, alt_m=40.0),
            Waypoint(lat_deg=1.2500, lon_deg=104.1136, alt_m=40.0),
            Waypoint(lat_deg=1.2504, lon_deg=104.1136, alt_m=40.0),
            Waypoint(lat_deg=1.2504, lon_deg=104.1100, alt_m=40.0),
        ],
        altitude_m=40.0,
        speed_mps=10.0,
        sweep_width_m=37.0,
        track_spacing_m=45.0,
        expected_duration_s=95.0,
        probability_of_success=0.12,
    )
    status = DroneStatus(
        timestamp_utc=when,
        lat_deg=1.2502,
        lon_deg=104.1118,
        alt_m=40.0,
        yaw_deg=90.0,
        vel_north_mps=0.0,
        vel_east_mps=10.0,
        armed=True,
        flight_mode="AUTO",
        phase=MissionPhase.SEARCHING,
        battery_remaining_pct=71.0,
        remaining_endurance_s=640.0,
        home_lat_deg=1.2600,
        home_lon_deg=104.1200,
        task_id=task.task_id,
    )
    decision = OperatorDecision(
        timestamp_utc=when,
        action=OperatorAction.REJECT,
        candidate_id=candidate.candidate_id,
        note="It is a buoy.",
    )
    return {
        "FramePacket": frame,
        "Candidate": candidate,
        "Verdict": verdict,
        "ProbabilityGrid": grid,
        "SearchTask": task,
        "DroneStatus": status,
        "OperatorDecision": decision,
    }


def render_schemas() -> dict[str, str]:
    """The JSON Schema text of every message type: {file name: content}."""
    return {
        f"{t.__name__}.schema.json": json.dumps(t.model_json_schema(), indent=2) + "\n"
        for t in MESSAGE_TYPES
    }


def render_lock(schemas: dict[str, str]) -> dict:
    """The lock: the schema version plus a fingerprint (SHA-256 hash) of each schema.

    If any schema changes by even one character its fingerprint changes, which
    is how the freeze test notices.
    """
    return {
        "schema_version": SCHEMA_VERSION,
        "sha256": {
            name: hashlib.sha256(text.encode()).hexdigest() for name, text in schemas.items()
        },
    }


def main() -> None:
    """Entry point for ``uv run sar-schemas``."""
    schemas = render_schemas()
    new_lock = render_lock(schemas)

    # Refuse to quietly overwrite frozen schemas: a change needs a version bump.
    if LOCK_FILE.exists():
        old_lock = json.loads(LOCK_FILE.read_text())
        changed = old_lock["sha256"] != new_lock["sha256"]
        if changed and old_lock["schema_version"] == SCHEMA_VERSION:
            raise SystemExit(
                "The message schemas changed but SCHEMA_VERSION is still "
                f"{SCHEMA_VERSION}.\nThey are frozen. If the change is agreed, bump "
                "SCHEMA_VERSION in src/talaria_sar/datatypes/common.py and run this again."
            )

    files = dict(schemas)
    files[LOCK_FILE.name] = json.dumps(new_lock, indent=2) + "\n"
    for name, example in build_examples().items():
        files[f"examples/{name}.json"] = example.to_json(indent=2) + "\n"
    for relative_path, content in files.items():
        path = SCHEMA_DIR / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        print(f"wrote {path.relative_to(SCHEMA_DIR.parent)}")


if __name__ == "__main__":
    main()
