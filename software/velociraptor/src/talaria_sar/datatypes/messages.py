"""The messages that every phase of the system passes around.

Flow (who makes what):

    camera ──FramePacket──▶ onboard detector ──Candidate──▶ radio ──▶ ground model
                                                                         │
    drone ◀──SearchTask── search planner ◀──ProbabilityGrid── drift/Bayes ◀──Verdict

    drone ──DroneStatus──▶ ground station ──▶ dashboard ──OperatorDecision──▶ ground station

All of them can be written to JSON with ``.to_json()`` and read back with
``.from_json()``. Their JSON Schemas live in the ``schemas/`` folder.
"""

from __future__ import annotations

from enum import StrEnum

import numpy as np
from pydantic import AwareDatetime, Field, model_validator

from talaria_sar.datatypes.common import (
    SCHEMA_VERSION,
    CameraIntrinsics,
    CameraMount,
    GeoBounds,
    Latitude,
    Longitude,
    PixelBox,
    SarModel,
    Score,
    Waypoint,
)

# ---------------------------------------------------------------------------
# 1. FramePacket: one camera image plus where the drone was when it was taken
# ---------------------------------------------------------------------------


class FramePacket(SarModel):
    """One camera frame with the drone's position and attitude at that instant.

    Made onboard by the camera driver (or the simulator). It stays on the drone:
    full frames are too big for the radio link, so only ``Candidate`` crops are sent.
    """

    schema_version: str = SCHEMA_VERSION
    frame_id: str = Field(min_length=1, description="Unique name for this frame")
    timestamp_utc: AwareDatetime = Field(description="When the shutter fired (UTC)")
    image_jpeg: bytes = Field(description="The full image, JPEG-compressed")

    # Where the drone was
    lat_deg: Latitude
    lon_deg: Longitude
    alt_m: float = Field(gt=0, description="Height above the sea surface, metres")

    # Which way the drone was pointing (see conventions in common.py)
    roll_deg: float = Field(ge=-180, le=180)
    pitch_deg: float = Field(ge=-90, le=90)
    yaw_deg: float = Field(ge=0, lt=360, description="Heading: 0 = north, 90 = east")

    # How fast the drone was moving over the sea (added in 1.1, optional).
    # Used for the timing part of the position error. None = not known.
    vel_north_mps: float | None = Field(default=None, description="Ground speed northwards, m/s")
    vel_east_mps: float | None = Field(default=None, description="Ground speed eastwards, m/s")

    camera: CameraIntrinsics
    mount: CameraMount = Field(default_factory=CameraMount)


# ---------------------------------------------------------------------------
# 2. Candidate: "the onboard detector thinks this might be a person"
# ---------------------------------------------------------------------------


class Candidate(SarModel):
    """A possible person flagged by the small onboard detector.

    This is what goes over the radio to the ground station, so it is kept small:
    a tight crop for the big model and a tiny thumbnail for the operator's screen.
    """

    schema_version: str = SCHEMA_VERSION
    candidate_id: str = Field(min_length=1)
    frame_id: str = Field(min_length=1, description="The FramePacket this came from")
    timestamp_utc: AwareDatetime = Field(description="Time of the source frame (UTC)")

    crop_jpeg: bytes = Field(description="Image crop around the detection, JPEG")
    thumbnail_jpeg: bytes = Field(description="Small preview of the crop, JPEG")

    onboard_score: Score
    onboard_model: str = Field(default="unknown", description="Name of the onboard model")
    pixel_box: PixelBox = Field(description="Where the detection is in the full frame")

    # Where on the sea the detection is, worked out from the drone pose and the pixel.
    est_lat_deg: Latitude
    est_lon_deg: Longitude
    est_position_error_m: float | None = Field(
        default=None,
        ge=0,
        description="Rough 1-sigma error of the estimated position, metres (None = unknown)",
    )


# ---------------------------------------------------------------------------
# 3. Verdict: the ground station's answer about one candidate
# ---------------------------------------------------------------------------


class VerdictStatus(StrEnum):
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class Verdict(SarModel):
    """The large ground model's decision about one ``Candidate``."""

    schema_version: str = SCHEMA_VERSION
    candidate_id: str = Field(min_length=1, description="Which Candidate this answers")
    status: VerdictStatus
    ground_score: Score
    model_name: str = Field(min_length=1, description="Name of the ground model")
    timestamp_utc: AwareDatetime = Field(description="When the decision was made (UTC)")


# ---------------------------------------------------------------------------
# 4. ProbabilityGrid: the colour map of where the person probably is
# ---------------------------------------------------------------------------


class ProbabilityGrid(SarModel):
    """Probability that the person is in each cell of a grid laid over the sea.

    LAYOUT: ``probabilities[row][col]``. Row 0 is the SOUTHERN edge and rows go
    north; column 0 is the WESTERN edge and columns go east. (So to draw it as a
    picture with north at the top you must flip it upside down.)

    All cells plus ``prob_outside`` add up to 1. ``prob_outside`` is the chance
    that the person has drifted out of the grid completely.
    """

    schema_version: str = SCHEMA_VERSION
    timestamp_utc: AwareDatetime = Field(description="The moment this map describes (UTC)")
    bounds: GeoBounds
    cell_size_m: float = Field(gt=0, description="Side length of one square cell, metres")
    probabilities: list[list[float]] = Field(
        min_length=1, description="2-D grid, row 0 = south, column 0 = west"
    )
    prob_outside: float = Field(default=0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_grid(self) -> ProbabilityGrid:
        n_cols = len(self.probabilities[0])
        if n_cols == 0:
            raise ValueError("grid rows must not be empty")
        total = self.prob_outside
        for row in self.probabilities:
            if len(row) != n_cols:
                raise ValueError("every row of the grid must have the same number of cells")
            for p in row:
                if p < 0:
                    raise ValueError("probabilities cannot be negative")
                total += p
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"cells + prob_outside must add up to 1, got {total:.6f}")
        return self

    @property
    def shape(self) -> tuple[int, int]:
        """(number of rows, number of columns)."""
        return (len(self.probabilities), len(self.probabilities[0]))

    def to_numpy(self) -> np.ndarray:
        """The grid as a numpy array of shape (rows, cols)."""
        return np.asarray(self.probabilities, dtype=float)


# ---------------------------------------------------------------------------
# 5. SearchTask: what the drone is told to fly next
# ---------------------------------------------------------------------------


class SearchPattern(StrEnum):
    """Search patterns, named as in the IAMSAR manual, plus ORBIT.

    ORBIT is not a search: it is the "hold over the person and wait for a human
    decision" behaviour used after a confirmed detection.
    """

    PARALLEL_TRACK = "parallel_track"  # the classic lawnmower
    CREEPING_LINE = "creeping_line"  # lawnmower with short legs, advancing along the long axis
    EXPANDING_SQUARE = "expanding_square"  # spiral out from the best-guess position
    SECTOR = "sector"  # pie slices through one datum point
    ORBIT = "orbit"  # circle one point and wait


class SearchTask(SarModel):
    """One job for the drone: fly these waypoints in this pattern."""

    schema_version: str = SCHEMA_VERSION
    task_id: str = Field(min_length=1)
    created_utc: AwareDatetime
    pattern: SearchPattern
    waypoints: list[Waypoint] = Field(min_length=1, description="Flown in order")
    altitude_m: float = Field(gt=0, description="Planned height above the sea, metres")
    speed_mps: float = Field(gt=0, description="Planned ground speed, metres per second")
    sweep_width_m: float = Field(
        gt=0,
        description=(
            "Width of sea effectively searched in one pass. In 1.0 this also had to stand in "
            "for the distance between legs; since 1.1 that is track_spacing_m"
        ),
    )

    # --- added in 1.1, all optional (None = the sender did not say) ---
    track_spacing_m: float | None = Field(
        default=None,
        gt=0,
        description="Distance between neighbouring legs, metres (None = same as sweep_width_m)",
    )
    expected_duration_s: float | None = Field(
        default=None, ge=0, description="How long the planner expects the task to take, seconds"
    )
    probability_of_success: Score | None = Field(
        default=None, description="Planner's estimate of the chance this task finds the person"
    )
    orbit_radius_m: float | None = Field(
        default=None, gt=0, description="Circle radius for an ORBIT task, metres"
    )


# ---------------------------------------------------------------------------
# 6. DroneStatus: telemetry, "where is the drone and what is it doing" (added in 1.1)
# ---------------------------------------------------------------------------


class MissionPhase(StrEnum):
    """What the drone is doing right now, in the search loop's own words."""

    IDLE = "idle"  # on the ground / waiting for the first task
    TAKEOFF = "takeoff"
    SEARCHING = "searching"  # flying a SearchTask
    ORBIT_WAIT = "orbit_wait"  # circling a CONFIRMED detection, waiting for the human
    ORBIT_HOLD = "orbit_hold"  # human accepted: keep circling and reporting the position
    RETURNING = "returning"  # flying home (low battery or operator command)
    LANDED = "landed"


class DroneStatus(SarModel):
    """One telemetry report from the drone. Sent a few times per second."""

    schema_version: str = SCHEMA_VERSION
    timestamp_utc: AwareDatetime

    lat_deg: Latitude
    lon_deg: Longitude
    alt_m: float = Field(description="Height above the sea surface, metres (about 0 on the pad)")
    yaw_deg: float = Field(ge=0, lt=360, description="Heading: 0 = north, 90 = east")
    vel_north_mps: float = 0.0
    vel_east_mps: float = 0.0

    armed: bool = Field(default=False, description="True = motors are live")
    flight_mode: str = Field(default="UNKNOWN", description="Autopilot mode name, e.g. AUTO, RTL")
    phase: MissionPhase = MissionPhase.IDLE

    battery_remaining_pct: float | None = Field(default=None, ge=0, le=100)
    remaining_endurance_s: float | None = Field(
        default=None, ge=0, description="Flight time left before the reserve is touched, seconds"
    )

    home_lat_deg: Latitude | None = None
    home_lon_deg: Longitude | None = None
    task_id: str | None = Field(default=None, description="The SearchTask being flown, if any")


# ---------------------------------------------------------------------------
# 7. OperatorDecision: the human's answer (added in 1.1)
# ---------------------------------------------------------------------------


class OperatorAction(StrEnum):
    ACCEPT = "accept"  # "yes, that is the person": keep circling and reporting
    REJECT = "reject"  # "no, that is not a person": go back to searching
    RETURN_HOME = "return_home"  # fly home now


class OperatorDecision(SarModel):
    """What the operator pressed on the dashboard.

    The drone never does more than circle-and-wait on its own. Everything after
    a CONFIRMED verdict is decided by a person and arrives as one of these.
    """

    schema_version: str = SCHEMA_VERSION
    timestamp_utc: AwareDatetime
    action: OperatorAction
    candidate_id: str | None = Field(
        default=None, description="Which detection is being answered (needed for accept/reject)"
    )
    note: str | None = Field(default=None, description="Free text from the operator")

    @model_validator(mode="after")
    def _check_target(self) -> OperatorDecision:
        if self.action is not OperatorAction.RETURN_HOME and not self.candidate_id:
            raise ValueError("accept and reject must name the candidate_id they answer")
        return self
