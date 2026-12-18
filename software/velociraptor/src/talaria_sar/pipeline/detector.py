"""The ``Detector`` interface, plus three detectors that implement it.

THE INTERFACE. Anything that can look at a picture and return boxes is a
``Detector``. The onboard agent and the ground server only ever talk to this
interface, so a Phase 1 model drops in without touching the pipeline:

    class MyPhase1Model(Detector):
        name = "talaria-sar-v1"

        def detect_image(self, image):          # image: RGB array (h, w, 3) uint8
            ...run the model...
            return [Detection(box=PixelBox(...), score=0.8)]

``detect(FramePacket)`` is what the onboard agent calls. By default it decodes
the JPEG and calls ``detect_image``. Override ``detect`` too if your model wants
the altitude or attitude (for example to pick a slice size).
The ground server has no FramePacket, only a crop, so it calls ``detect_image``.

THE THREE DETECTORS HERE
* ``YoloDetector``     stock pretrained Ultralytics YOLO, COCO class "person".
                       The placeholder asked for in the Phase 2 brief.
* ``SimBlobDetector``  NOT a model. Finds patches whose colour is unlike the
                       rest of the picture. It exists because stock YOLO finds
                       nothing on the simulator's drawn swimmer (measured), and
                       the demo needs something that produces traffic.
* ``ScriptedDetector`` returns boxes you give it. For tests.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from talaria_sar.datatypes import FramePacket, PixelBox
from talaria_sar.imaging import decode_jpeg

# Where downloaded YOLO weight files are kept: <repo>/out.nosync/weights/.
# ".nosync" keeps them out of iCloud, and the folder is ignored by git.
WEIGHTS_DIR = Path(__file__).resolve().parents[3] / "out.nosync" / "weights"


@dataclass(frozen=True)
class Detection:
    """One box found by a detector. Local to the pipeline: never sent over the radio."""

    box: PixelBox  # where it is, in pixels of the image that was given to the detector
    score: float  # confidence from 0 (no) to 1 (sure)
    label: str = "person"


class Detector(ABC):
    """Base class for every detector (onboard or ground, placeholder or real)."""

    #: Short name written into ``Candidate.onboard_model`` / ``Verdict.model_name``.
    name: str = "unnamed-detector"

    @abstractmethod
    def detect_image(self, image: np.ndarray) -> list[Detection]:
        """Find people in an RGB image array of shape (height, width, 3), uint8."""

    def detect(self, packet: FramePacket) -> list[Detection]:
        """Find people in a camera frame. Boxes are in full-frame pixels."""
        return self.detect_image(decode_jpeg(packet.image_jpeg))


def clip_box(x_min: float, y_min: float, x_max: float, y_max: float, w: int, h: int) -> PixelBox:
    """Build a PixelBox that is guaranteed to lie inside a w x h image.

    Models sometimes return boxes a fraction of a pixel outside the picture, and
    ``PixelBox`` (correctly) refuses negative numbers.
    """
    return PixelBox(
        x_min=float(min(max(x_min, 0.0), w - 1)),
        y_min=float(min(max(y_min, 0.0), h - 1)),
        x_max=float(min(max(x_max, 0.0), w - 1)),
        y_max=float(min(max(y_max, 0.0), h - 1)),
    )


# ---------------------------------------------------------------------------
# 1. Stock YOLO (the placeholder for the Phase 1 models)
# ---------------------------------------------------------------------------


class YoloDetector(Detector):
    """Stock pretrained Ultralytics YOLO, keeping only the COCO "person" class.

    PLACEHOLDER. COCO people are mostly photographed from the side on land. A
    person in the sea seen from above looks nothing like that, so expect this
    model to miss real swimmers. Phase 1 replaces it with a model trained on
    aerial sea data.

    The weight file is downloaded on first use (needs internet) into
    ``out.nosync/weights/``.
    """

    def __init__(
        self,
        weights: str = "yolo11n.pt",
        image_size_px: int = 1280,
        min_score: float = 0.05,
        device: str | None = None,
        name: str | None = None,
    ) -> None:
        try:
            from ultralytics import YOLO  # imported here so the pipeline runs without it
        except ImportError as exc:
            raise ImportError(
                "YoloDetector needs Ultralytics. Install the Phase 2 extras with:\n"
                "    uv pip install -r requirements/phase-2.txt"
            ) from exc

        path = Path(weights)
        if not path.is_absolute() and path.parent == Path("."):
            # A bare file name such as "yolo11n.pt": keep it in the weights folder.
            WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)
            path = WEIGHTS_DIR / path.name
        self._model = YOLO(str(path))
        self.image_size_px = image_size_px
        self.min_score = min_score
        self.device = device  # None = let Ultralytics choose (Apple GPU "mps" or CPU)
        self.name = name or f"stock-{path.stem}-coco-person@{image_size_px}"

    def detect_image(self, image: np.ndarray) -> list[Detection]:
        h, w = image.shape[:2]
        # Ultralytics expects numpy images in BGR colour order (OpenCV's habit),
        # so reverse the last axis of our RGB array.
        result = self._model.predict(
            np.ascontiguousarray(image[..., ::-1]),
            imgsz=self.image_size_px,
            conf=self.min_score,
            classes=[0],  # COCO class 0 = person
            device=self.device,
            verbose=False,
        )[0]
        boxes = result.boxes.xyxy.cpu().numpy()
        scores = result.boxes.conf.cpu().numpy()
        return [
            Detection(box=clip_box(*map(float, box), w, h), score=float(score))
            for box, score in zip(boxes, scores, strict=True)
        ]


# ---------------------------------------------------------------------------
# 2. Colour-blob detector (simulation stand-in, not a model)
# ---------------------------------------------------------------------------


class SimBlobDetector(Detector):
    """Finds patches whose colour is unlike most of the picture.

    How it works:
    1. The "normal" colour is the median of the picture (the sea), and the
       normal spread is measured around it.
    2. Each pixel gets a number: how many spreads away from normal it is.
    3. Pixels above ``sigma_threshold`` are "odd". Touching odd pixels are
       grouped into blobs, and each blob becomes one box.

    SIMULATION ONLY. On a real sea this fires on whitecaps, sun glint, boats and
    birds. That is useful for exercising the pipeline with false alarms, and
    useless as a real detector.

    Use the ``onboard()`` and ``ground()`` presets: the onboard one is jumpy
    (catches more, raises more false alarms) and the ground one is strict,
    which mimics a small model backed up by a bigger one.
    """

    def __init__(
        self,
        sigma_threshold: float = 6.0,
        min_area_px: int = 12,
        max_side_fraction: float = 0.5,
        cell_px: int = 4,
        name: str = "sim-blob",
    ) -> None:
        self.sigma_threshold = sigma_threshold
        self.min_area_px = min_area_px
        self.max_side_fraction = max_side_fraction  # bigger than this is not a person
        self.cell_px = cell_px
        self.name = name

    @classmethod
    def onboard(cls) -> SimBlobDetector:
        """Sensitive preset: stands in for the small onboard model.

        Tuned on the placeholder sea: about two weak false alarms per frame
        (scores under 0.1), while the drawn swimmer scores about 0.85.
        """
        return cls(sigma_threshold=4.5, min_area_px=8, name="sim-blob-onboard")

    @classmethod
    def ground(cls) -> SimBlobDetector:
        """Strict preset: stands in for the large ground model."""
        return cls(sigma_threshold=8.0, min_area_px=40, name="sim-blob-ground")

    def detect_image(self, image: np.ndarray) -> list[Detection]:
        h, w = image.shape[:2]
        pixels = image.astype(np.float32)

        # Steps 1 and 2: how unusual is each pixel? Use every 4th pixel to
        # measure "normal" (plenty, and 16x faster). The median and the "median
        # absolute deviation" ignore outliers, so the person does not spoil the
        # measurement of the sea. 1.4826 turns that deviation into a standard
        # deviation; + 1.0 stops a perfectly flat picture dividing by zero.
        sample = pixels[::4, ::4].reshape(-1, 3)
        normal = np.median(sample, axis=0)
        spread = np.median(np.abs(sample - normal), axis=0) * 1.4826 + 1.0
        oddness = (np.abs(pixels - normal) / spread).max(axis=2)
        odd = oddness > self.sigma_threshold

        # Step 3: group odd pixels into blobs. Doing that pixel by pixel in
        # Python would be slow, so first shrink the picture into cells of
        # cell_px x cell_px and group the cells instead.
        c = self.cell_px
        rows, cols = math.ceil(h / c), math.ceil(w / c)
        padded = np.zeros((rows * c, cols * c), dtype=bool)
        padded[:h, :w] = odd
        odd_per_cell = padded.reshape(rows, c, cols, c).sum(axis=(1, 3))
        hot_cells = odd_per_cell >= max(2, (c * c) // 4)

        detections = []
        for cells in _connected_groups(hot_cells):
            cell_rows = [r for r, _ in cells]
            cell_cols = [col for _, col in cells]
            top, bottom = min(cell_rows) * c, min((max(cell_rows) + 1) * c, h)
            left, right = min(cell_cols) * c, min((max(cell_cols) + 1) * c, w)
            patch = odd[top:bottom, left:right]
            area = int(patch.sum())
            if area < self.min_area_px:
                continue
            # Shrink the box to the odd pixels actually inside it.
            ys, xs = np.nonzero(patch)
            box = clip_box(
                left + xs.min(), top + ys.min(), left + xs.max() + 1, top + ys.max() + 1, w, h
            )
            if max(box.width / w, box.height / h) > self.max_side_fraction:
                continue  # far too big to be a person: a boat, the shore, glare...
            # Score: 0 when the blob is only just odd, towards 1 as it gets
            # stronger. A made-up but sensible curve, not a probability.
            strength = float(oddness[top:bottom, left:right][patch].mean())
            score = 1.0 - math.exp(-(strength - self.sigma_threshold) / 10.0)
            detections.append(Detection(box=box, score=float(min(max(score, 0.0), 1.0))))

        detections.sort(key=lambda d: d.score, reverse=True)
        return detections


def _connected_groups(mask: np.ndarray) -> list[list[tuple[int, int]]]:
    """Group the True cells of a 2-D grid into touching clumps (diagonals count)."""
    remaining = {(int(r), int(c)) for r, c in zip(*np.nonzero(mask), strict=True)}
    groups = []
    while remaining:
        start = remaining.pop()
        group, to_visit = [start], [start]
        while to_visit:
            r, c = to_visit.pop()
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    neighbour = (r + dr, c + dc)
                    if neighbour in remaining:
                        remaining.remove(neighbour)
                        group.append(neighbour)
                        to_visit.append(neighbour)
        groups.append(group)
    return groups


# ---------------------------------------------------------------------------
# 3. Scripted detector (for tests)
# ---------------------------------------------------------------------------


class ScriptedDetector(Detector):
    """Returns whatever you tell it to. Never looks at the pixels.

    Give it either a fixed list of detections, or a function
    ``(image) -> list[Detection]`` if the answer should depend on the image size.
    """

    def __init__(
        self,
        detections: list[Detection] | Callable[[np.ndarray], list[Detection]],
        name: str = "scripted",
    ) -> None:
        self._detections = detections
        self.name = name
        self.calls = 0  # how many images it has been shown (handy in tests)

    def detect_image(self, image: np.ndarray) -> list[Detection]:
        self.calls += 1
        if callable(self._detections):
            return self._detections(image)
        return list(self._detections)

    def detect(self, packet: FramePacket) -> list[Detection]:
        if callable(self._detections):
            return super().detect(packet)  # the function wants to see the image
        self.calls += 1
        return list(self._detections)  # fixed answer: no need to decode the JPEG


# ---------------------------------------------------------------------------
# Picking a detector by name (used by the command-line tools)
# ---------------------------------------------------------------------------


def make_detector(kind: str, role: str) -> Detector:
    """Build a detector from a short name.

    ``kind`` is one of:

    * "phase1"  the trained Phase 1 models (``talaria_sar.detection``). Fails
                with instructions if the weight files are missing.
    * "auto"    "phase1" when its weights are present, otherwise "sim".
    * "sim"     the colour-blob stand-in. Simulation only.
    * "yolo"    stock pretrained YOLO (the old placeholder; finds nothing at sea).

    ``role`` is "onboard" (small and fast) or "ground" (larger and stricter).
    """
    if role not in ("onboard", "ground"):
        raise ValueError(f"role must be 'onboard' or 'ground', not {role!r}")
    if kind in ("phase1", "auto"):
        from talaria_sar.pipeline import phase1  # imported late: pulls in Phase 1's config

        if kind == "phase1" or phase1.phase1_weights_available():
            return phase1.load_phase1_detector(role)
        kind = "sim"  # "auto" with no trained weights: fall back to the stand-in
    if kind == "sim":
        return SimBlobDetector.onboard() if role == "onboard" else SimBlobDetector.ground()
    if kind == "yolo":
        if role == "onboard":
            # Nano model on the full frame. 1280 px keeps a 30 px swimmer at 20 px.
            return YoloDetector("yolo11n.pt", image_size_px=1280)
        # Small model on the crop, which gets blown up to 640 px: the ground
        # model sees the person several times larger than the onboard one did.
        return YoloDetector("yolo11s.pt", image_size_px=640)
    raise ValueError(f"unknown detector kind {kind!r} (use 'auto', 'phase1', 'sim' or 'yolo')")


def assets_for(detector: Detector) -> str:
    """Which simulator pictures suit this detector: "drawn" for the stand-in, else "auto".

    The colour-blob stand-in only works on the drawn placeholder sea: on a real
    sea photo it fires on every whitecap. Real models get the real photos.
    """
    return "drawn" if isinstance(detector, SimBlobDetector) else "auto"
