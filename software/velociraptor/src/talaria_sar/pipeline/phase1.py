"""Adapter: lets the Phase 1 models (``talaria_sar.detection``) run inside the pipeline.

WHY AN ADAPTER. Phase 1 and Phase 2 were built at the same time and each
defined its own ``Detector``:

* Phase 1's ``detect_image`` returns ``RawDetections`` (numpy arrays).
* Phase 2's ``detect_image`` returns ``list[Detection]`` (small objects).

Neither type ever leaves its process, so neither belongs in the shared
schemas. This file translates one into the other, which keeps both packages
unchanged.

THE GROUND MODEL AND SMALL CROPS (read this before trusting ground scores).
Phase 1 trained the ground model on 1024 px tiles cut from full-resolution
frames, so it learned what a swimmer looks like at the camera's own scale. The
pipeline only sends the ground a small crop (96 to 256 px). Handing that crop
straight to the model would blow it up about four times, and the swimmer would
look four times bigger than anything in training. So ``Phase1Detector`` can
PAD the crop onto a tile-sized canvas (filled with the crop's own median sea
colour) so that the swimmer keeps its true size.
ASSUMPTION: padding with a flat colour is harmless. Not measured, because no
trained weights existed when this was written. The better fix is to train or
validate the ground model on crops like the ones the pipeline sends.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from talaria_sar.pipeline.detector import Detection, Detector, clip_box


def pad_to_canvas(image: np.ndarray, side_px: int) -> tuple[np.ndarray, int, int]:
    """Centre ``image`` on a square canvas of ``side_px``, without resizing it.

    Returns (canvas, x_offset, y_offset). The offsets say where the image's
    top-left corner landed, so boxes found on the canvas can be moved back.
    An image already as large as the canvas is returned unchanged.
    """
    height, width = image.shape[:2]
    if height >= side_px and width >= side_px:
        return image, 0, 0
    canvas_h, canvas_w = max(height, side_px), max(width, side_px)
    # The median colour of the crop is "typical sea" for this picture.
    fill = np.median(image.reshape(-1, 3), axis=0).astype(np.uint8)
    canvas = np.empty((canvas_h, canvas_w, 3), dtype=np.uint8)
    canvas[:] = fill
    y0, x0 = (canvas_h - height) // 2, (canvas_w - width) // 2
    canvas[y0 : y0 + height, x0 : x0 + width] = image
    return canvas, x0, y0


class Phase1Detector(Detector):
    """Wraps a Phase 1 detector so the onboard agent or ground server can use it.

    ``inner`` is anything with Phase 1's ``detect_image(rgb) -> RawDetections``
    and a ``name``: an ``OnboardDetector`` or a ``GroundDetector``.
    ``pad_to_px`` (ground role): pad small crops to this size first. None = off.
    """

    def __init__(self, inner: Any, pad_to_px: int | None = None) -> None:
        self.inner = inner
        self.pad_to_px = pad_to_px
        self.name = inner.name

    def detect_image(self, image: np.ndarray) -> list[Detection]:
        height, width = image.shape[:2]
        x0 = y0 = 0
        if self.pad_to_px is not None:
            image, x0, y0 = pad_to_canvas(image, self.pad_to_px)
        raw = self.inner.detect_image(image)

        found = []
        for box, score, label in zip(raw.boxes, raw.scores, raw.labels, strict=True):
            # Move the box back from canvas pixels to the original image's pixels.
            x_min, y_min, x_max, y_max = box[0] - x0, box[1] - y0, box[2] - x0, box[3] - y0
            centre_x, centre_y = (x_min + x_max) / 2.0, (y_min + y_max) / 2.0
            if not (0 <= centre_x < width and 0 <= centre_y < height):
                continue  # the model "found" something in the padding: not real
            found.append(
                Detection(
                    box=clip_box(x_min, y_min, x_max, y_max, width, height),
                    score=float(score),
                    label=str(label),
                )
            )
        return found


def phase1_weights_available() -> bool:
    """True if trained weights for BOTH Phase 1 models can be found."""
    from talaria_sar.detection import config

    return config.find_weights("onboard") is not None and config.find_weights("ground") is not None


def load_phase1_detector(role: str, allow_untrained: bool = False) -> Phase1Detector:
    """Load the Phase 1 model for ``role`` ("onboard" or "ground"), wrapped for the pipeline.

    Raises ``FileNotFoundError`` with instructions if the weights are missing,
    unless ``allow_untrained`` is True (random weights: plumbing tests only).
    """
    from talaria_sar import detection

    if role == "onboard":
        return Phase1Detector(detection.load_onboard_detector(allow_untrained=allow_untrained))
    if role == "ground":
        inner = detection.load_ground_detector(allow_untrained=allow_untrained)
        return Phase1Detector(inner, pad_to_px=inner.slice_px)
    raise ValueError(f"role must be 'onboard' or 'ground', not {role!r}")
