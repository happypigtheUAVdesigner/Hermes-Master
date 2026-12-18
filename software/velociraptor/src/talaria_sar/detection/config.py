"""Settings for the two detectors, and where their trained weights live.

Every number here that is a judgement call is marked ASSUMPTION.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

# SeaDronesSee Object Detection v2 class order (as in the dataset's data.yaml).
SEADRONESSEE_CLASSES = ("swimmer", "boat", "jetski", "life_saving_appliances", "buoy")

# The class that means "a person in the water". Both detectors report only this
# by default; the other classes are trained so the model learns what is NOT a person
# (buoys are the classic false alarm).
PERSON_LABELS = ("swimmer",)

# Trained weights are large and must not go into git or iCloud, so they live in a
# ".nosync" folder inside this package (git-ignored by the .gitignore next to it).
WEIGHTS_DIR = Path(__file__).resolve().parent / "weights.nosync"

ONBOARD_ENV = "TALARIA_ONBOARD_WEIGHTS"
GROUND_ENV = "TALARIA_GROUND_WEIGHTS"

# Architectures. The ".yaml" names build an UNTRAINED network (random weights):
# good for tests, timing and size, useless for finding people.
ONBOARD_ARCH = "yolo26n"  # smallest current Ultralytics YOLO (YOLO26, released January 2026)
GROUND_ARCH = "yolo26l"  # ASSUMPTION: large YOLO26. "rtdetr-l" also works (see README).


@dataclass(frozen=True)
class OnboardSettings:
    """ONBOARD = the filter on the drone. Tuned for recall: false alarms are fine."""

    # ASSUMPTION: a 1.1 m swimmer seen from 40 m is ~35 px in a 1080p frame; 640 would halve that.
    imgsz: int = 1280
    default_conf: float = 0.10  # used only until a measured operating point exists
    nms_iou: float = 0.6
    max_det: int = 300
    recall_target: float = 0.95  # ASSUMPTION: the threshold is set to reach this recall on val


@dataclass(frozen=True)
class GroundSettings:
    """GROUND = the accurate model at the ground station. Tuned for precision."""

    slice_px: int = 1024  # tile side; the ground model is trained on tiles of this size
    overlap: float = 0.2  # neighbouring tiles share 20 %, so nobody is cut in half unseen
    full_frame_pass: bool = True  # also run the whole frame once (catches large/near objects)
    default_conf: float = 0.50  # used only until a measured operating point exists
    merge_metric: str = "IOS"  # duplicate boxes from overlapping tiles: intersection over smaller
    merge_threshold: float = 0.5
    precision_target: float = 0.95  # ASSUMPTION: threshold is set to reach this on val


ONBOARD = OnboardSettings()
GROUND = GroundSettings()


def operating_point_path(weights: str | Path) -> Path:
    """Sidecar file that stores the measured score threshold for a weights file."""
    weights = Path(weights)
    return weights.with_name(weights.stem + ".operating_point.json")


def read_operating_conf(weights: str | Path) -> float | None:
    """The score threshold chosen on validation data, or None if not measured yet."""
    path = operating_point_path(weights)
    if not path.is_file():
        return None
    return float(json.loads(path.read_text())["conf"])


def write_operating_point(weights: str | Path, conf: float, details: dict) -> Path:
    path = operating_point_path(weights)
    path.write_text(json.dumps({"conf": float(conf), **details}, indent=1) + "\n")
    return path


def find_weights(role: str) -> Path | None:
    """Look for trained weights for ``role`` ('onboard' or 'ground').

    Order: the environment variable, then ``weights.nosync/<role>.*`` preferring
    the PyTorch file (works everywhere), then ONNX.
    """
    env = os.environ.get(ONBOARD_ENV if role == "onboard" else GROUND_ENV)
    if env:
        path = Path(env).expanduser()
        if not path.exists():
            raise FileNotFoundError(f"{path} (from the environment variable) does not exist")
        return path
    for suffix in (".pt", ".onnx"):
        path = WEIGHTS_DIR / f"{role}{suffix}"
        if path.is_file():
            return path
    return None
