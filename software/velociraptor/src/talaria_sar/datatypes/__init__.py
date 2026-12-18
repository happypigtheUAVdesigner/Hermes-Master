"""Shared data types. Import everything from here:

from talaria_sar.datatypes import FramePacket, Candidate, Verdict
"""

from talaria_sar.datatypes.common import (
    SCHEMA_VERSION,
    CameraIntrinsics,
    CameraMount,
    GeoBounds,
    PixelBox,
    SarModel,
    Waypoint,
)
from talaria_sar.datatypes.messages import (
    Candidate,
    DroneStatus,
    FramePacket,
    MissionPhase,
    OperatorAction,
    OperatorDecision,
    ProbabilityGrid,
    SearchPattern,
    SearchTask,
    Verdict,
    VerdictStatus,
)

# The top-level messages, in pipeline order. Used to export the schemas.
MESSAGE_TYPES = (
    FramePacket,
    Candidate,
    Verdict,
    ProbabilityGrid,
    SearchTask,
    DroneStatus,
    OperatorDecision,
)

__all__ = [
    "MESSAGE_TYPES",
    "SCHEMA_VERSION",
    "CameraIntrinsics",
    "CameraMount",
    "Candidate",
    "DroneStatus",
    "FramePacket",
    "GeoBounds",
    "MissionPhase",
    "OperatorAction",
    "OperatorDecision",
    "PixelBox",
    "ProbabilityGrid",
    "SarModel",
    "SearchPattern",
    "SearchTask",
    "Verdict",
    "VerdictStatus",
    "Waypoint",
]
