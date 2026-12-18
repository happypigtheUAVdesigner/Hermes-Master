"""The shared detector interface: what Phase 2 codes against.

    from talaria_sar.detection import Detector, Detection

    def run(detector: Detector, packet: FramePacket) -> None:
        for det in detector.detect(packet):
            print(det.label, det.score, det.box)

``Detection`` is a LOCAL type. The frozen schemas (v1.0) have no "one box from
a detector" message, only ``Candidate`` (which also needs crops and a GPS
estimate, the pipeline's job). It is listed under "Proposed schema changes" in
the phase 1 notes.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Protocol, runtime_checkable

import numpy as np
from pydantic import Field

from talaria_sar.datatypes import FramePacket, PixelBox
from talaria_sar.datatypes.common import SarModel, Score
from talaria_sar.imaging import decode_jpeg


class Detection(SarModel):
    """One box found by a detector in one frame."""

    frame_id: str = Field(min_length=1, description="The FramePacket this came from")
    box: PixelBox = Field(description="Where it is in the full frame, in pixels")
    score: Score
    label: str = Field(min_length=1, description="Class name, e.g. 'swimmer'")
    model_name: str = Field(min_length=1, description="Which detector produced it")


@runtime_checkable
class Detector(Protocol):
    """Anything with a name and ``detect(FramePacket) -> list[Detection]``.

    Detections come back sorted by score, highest first. An empty list means
    "nothing found". Implementations must not raise on an empty sea.
    """

    @property
    def name(self) -> str: ...

    def detect(self, packet: FramePacket) -> list[Detection]: ...


class RawDetections:
    """Detector output for one image as plain arrays (used for scoring and timing).

    ``boxes`` is (N, 4) float as x_min, y_min, x_max, y_max in pixels;
    ``scores`` is (N,) float; ``labels`` is a list of N class names.
    """

    __slots__ = ("boxes", "labels", "scores")

    def __init__(self, boxes: np.ndarray, scores: np.ndarray, labels: list[str]) -> None:
        self.boxes = np.asarray(boxes, dtype=np.float64).reshape(-1, 4)
        self.scores = np.asarray(scores, dtype=np.float64).reshape(-1)
        self.labels = list(labels)
        if not (len(self.boxes) == len(self.scores) == len(self.labels)):
            raise ValueError("boxes, scores and labels must have the same length")

    def __len__(self) -> int:
        return len(self.scores)


class BaseDetector(ABC):
    """Shared plumbing: JPEG decoding, class filtering, clipping, sorting.

    A subclass only implements ``_predict(image_rgb)``.
    """

    def __init__(self, name: str, conf: float, target_labels: tuple[str, ...] | None) -> None:
        self._name = name
        self._conf = float(conf)
        # None = keep every class the model knows.
        self.target_labels = tuple(target_labels) if target_labels else None

    @property
    def name(self) -> str:
        return self._name

    @property
    def conf(self) -> float:
        """Score threshold: boxes scoring below this are dropped."""
        return self._conf

    @conf.setter
    def conf(self, value: float) -> None:
        if not 0.0 <= value <= 1.0:
            raise ValueError("conf must be between 0 and 1")
        self._conf = float(value)
        self._on_conf_changed()

    def _on_conf_changed(self) -> None:  # noqa: B027 - optional hook, not abstract
        """Hook for subclasses that keep the threshold inside a wrapped model."""

    @abstractmethod
    def _predict(self, image_rgb: np.ndarray) -> RawDetections:
        """Run the model on one RGB image of shape (height, width, 3)."""

    def detect_image(self, image_rgb: np.ndarray) -> RawDetections:
        """Detect on a numpy RGB image. Boxes are clipped to the image and sorted by score."""
        if image_rgb.ndim != 3 or image_rgb.shape[2] != 3:
            raise ValueError(f"expected an RGB image (H, W, 3), got shape {image_rgb.shape}")
        raw = self._predict(image_rgb)
        height, width = image_rgb.shape[:2]

        keep = raw.scores >= self._conf
        if self.target_labels is not None:
            keep &= np.array([label in self.target_labels for label in raw.labels], dtype=bool)
        boxes = raw.boxes[keep].copy()
        boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, width)
        boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, height)
        scores = raw.scores[keep].clip(0.0, 1.0)
        labels = [label for label, k in zip(raw.labels, keep, strict=True) if k]

        # Drop boxes that clipping squashed to nothing, then sort best first.
        solid = (boxes[:, 2] > boxes[:, 0]) & (boxes[:, 3] > boxes[:, 1])
        order = np.argsort(-scores[solid], kind="stable")
        return RawDetections(
            boxes[solid][order],
            scores[solid][order],
            [labels[i] for i in np.flatnonzero(solid)[order]],
        )

    def detect(self, packet: FramePacket) -> list[Detection]:
        """The shared interface: one camera frame in, a list of detections out."""
        raw = self.detect_image(decode_jpeg(packet.image_jpeg))
        return [
            Detection(
                frame_id=packet.frame_id,
                box=PixelBox(x_min=box[0], y_min=box[1], x_max=box[2], y_max=box[3]),
                score=float(score),
                label=label,
                model_name=self._name,
            )
            for box, score, label in zip(raw.boxes, raw.scores, raw.labels, strict=True)
        ]
