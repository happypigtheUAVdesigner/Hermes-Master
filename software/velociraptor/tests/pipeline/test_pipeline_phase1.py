"""The adapter that lets Phase 1 models run inside the pipeline (pipeline/phase1.py).

No real model is loaded here: a tiny fake stands in for the Phase 1 detector,
so these tests are fast and do not need PyTorch.
"""

import numpy as np
import pytest

from talaria_sar.detection import RawDetections
from talaria_sar.pipeline import Detection, make_detector
from talaria_sar.pipeline.phase1 import Phase1Detector, pad_to_canvas, phase1_weights_available


class FakePhase1Model:
    """Looks like a Phase 1 detector: has a name and returns RawDetections."""

    name = "fake-phase1"

    def __init__(self, boxes, scores):
        self.boxes, self.scores = boxes, scores
        self.seen_shape = None

    def detect_image(self, image_rgb):
        self.seen_shape = image_rgb.shape
        labels = ["swimmer"] * len(self.scores)
        return RawDetections(np.array(self.boxes), np.array(self.scores), labels)


def sea(height, width):
    return np.full((height, width, 3), (20, 80, 110), dtype=np.uint8)


def test_adapter_turns_raw_detections_into_pipeline_detections():
    inner = FakePhase1Model([[10, 20, 30, 50]], [0.8])
    found = Phase1Detector(inner).detect_image(sea(100, 200))
    assert len(found) == 1 and isinstance(found[0], Detection)
    assert found[0].score == pytest.approx(0.8)
    assert found[0].label == "swimmer"
    assert (found[0].box.x_min, found[0].box.y_max) == (10, 50)
    assert inner.seen_shape == (100, 200, 3)  # no padding unless asked for


def test_pad_to_canvas_keeps_the_picture_the_same_size_in_the_middle():
    crop = sea(100, 60)
    crop[40:60, 20:40] = (240, 120, 30)  # an orange "swimmer"
    canvas, x0, y0 = pad_to_canvas(crop, 256)
    assert canvas.shape == (256, 256, 3)
    assert (x0, y0) == (98, 78)
    assert np.array_equal(canvas[y0 : y0 + 100, x0 : x0 + 60], crop)
    assert tuple(canvas[0, 0]) == (20, 80, 110)  # filled with the sea colour, not black


def test_pad_to_canvas_leaves_a_big_picture_alone():
    frame = sea(300, 400)
    canvas, x0, y0 = pad_to_canvas(frame, 256)
    assert canvas is frame and (x0, y0) == (0, 0)


def test_ground_adapter_pads_then_moves_boxes_back():
    # The fake "finds" a box in canvas pixels; the crop sits at offset (78, 78).
    inner = FakePhase1Model([[88, 98, 108, 128]], [0.6])
    found = Phase1Detector(inner, pad_to_px=256).detect_image(sea(100, 100))
    assert inner.seen_shape == (256, 256, 3)
    box = found[0].box
    assert (box.x_min, box.y_min, box.x_max, box.y_max) == (10, 20, 30, 50)


def test_ground_adapter_drops_boxes_found_in_the_padding():
    inner = FakePhase1Model([[5, 5, 25, 25]], [0.9])  # top-left corner of the canvas
    assert Phase1Detector(inner, pad_to_px=256).detect_image(sea(100, 100)) == []


def test_auto_falls_back_to_the_stand_in_without_trained_weights(monkeypatch):
    monkeypatch.setattr("talaria_sar.pipeline.phase1.phase1_weights_available", lambda: False)
    assert make_detector("auto", "onboard").name.startswith("sim-blob")


def test_phase1_without_weights_fails_with_instructions(monkeypatch, tmp_path):
    from talaria_sar.detection import config

    monkeypatch.setattr(config, "WEIGHTS_DIR", tmp_path)  # an empty folder
    monkeypatch.delenv(config.ONBOARD_ENV, raising=False)
    monkeypatch.delenv(config.GROUND_ENV, raising=False)
    assert not phase1_weights_available()
    with pytest.raises(FileNotFoundError, match="notebook"):
        make_detector("phase1", "onboard")


def test_unknown_kind_is_refused():
    with pytest.raises(ValueError, match="unknown detector kind"):
        make_detector("magic", "onboard")


def test_the_stand_in_gets_the_drawn_sea_and_real_models_get_the_photos():
    from talaria_sar.pipeline.detector import SimBlobDetector, assets_for

    assert assets_for(SimBlobDetector.onboard()) == "drawn"
    assert assets_for(Phase1Detector(FakePhase1Model([], []))) == "auto"
