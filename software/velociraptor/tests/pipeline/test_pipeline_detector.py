"""Tests for the Detector interface and the placeholder detectors."""

import numpy as np
import pytest
from pipeline_helpers import make_packet, make_sea_image

from talaria_sar.datatypes import PixelBox
from talaria_sar.pipeline.detector import (
    WEIGHTS_DIR,
    Detection,
    Detector,
    ScriptedDetector,
    SimBlobDetector,
    clip_box,
    make_detector,
)


def test_detector_cannot_be_used_without_detect_image():
    with pytest.raises(TypeError):
        Detector()  # abstract: a real detector must implement detect_image


def test_a_phase1_style_model_only_needs_detect_image(fx):
    """The promise to Phase 1: implement one method and the pipeline can use it."""
    seen_shapes = []

    class TinyModel(Detector):
        name = "tiny"

        def detect_image(self, image):
            seen_shapes.append(image.shape)
            return [Detection(box=PixelBox(x_min=1, y_min=2, x_max=3, y_max=4), score=0.5)]

    packet = fx.frames[0]
    detections = TinyModel().detect(packet)
    # detect() decoded the JPEG and handed over an RGB array of the camera's size.
    assert seen_shapes == [(packet.camera.height_px, packet.camera.width_px, 3)]
    assert isinstance(detections, list)
    assert isinstance(detections[0], Detection)
    assert isinstance(detections[0].box, PixelBox)
    assert detections[0].label == "person"


def test_clip_box_keeps_boxes_inside_the_image():
    box = clip_box(-3.5, -1.0, 700.0, 500.0, w=640, h=480)
    assert (box.x_min, box.y_min, box.x_max, box.y_max) == (0.0, 0.0, 639.0, 479.0)


def test_scripted_detector_returns_what_it_is_given():
    fixed = [Detection(box=PixelBox(x_min=0, y_min=0, x_max=5, y_max=5), score=0.9)]
    detector = ScriptedDetector(fixed)
    assert detector.detect_image(np.zeros((10, 10, 3), np.uint8)) == fixed
    assert detector.detect(make_packet()) == fixed
    assert detector.calls == 2


def test_scripted_detector_can_use_a_function():
    detector = ScriptedDetector(
        lambda image: [
            Detection(box=PixelBox(x_min=0, y_min=0, x_max=image.shape[1] - 1, y_max=1), score=1.0)
        ]
    )
    (detection,) = detector.detect(make_packet(make_sea_image(320, 200)))
    assert detection.box.x_max == 319


def test_blob_detector_finds_a_drawn_blob():
    image = make_sea_image(blob_center=(400, 150), blob_size=24)
    detections = SimBlobDetector.onboard().detect_image(image)
    assert detections, "the orange square should be found"
    best = detections[0]
    assert detections == sorted(detections, key=lambda d: d.score, reverse=True)
    u, v = best.box.center
    assert abs(u - 400) < 4 and abs(v - 150) < 4
    assert 16 <= best.box.width <= 32 and 16 <= best.box.height <= 32
    assert 0.5 < best.score <= 1.0


def test_strict_blob_detector_is_quiet_on_empty_sea():
    assert SimBlobDetector.ground().detect_image(make_sea_image()) == []


def test_blob_detector_ignores_things_too_big_to_be_a_person():
    image = make_sea_image(blob_center=(320, 240), blob_size=400)  # covers most of the frame
    assert SimBlobDetector(max_side_fraction=0.5).detect_image(image) == []


def test_blob_detector_scores_stay_between_0_and_1():
    image = make_sea_image(blob_center=(100, 100))
    for detection in SimBlobDetector(sigma_threshold=3.0, min_area_px=2).detect_image(image):
        assert 0.0 <= detection.score <= 1.0


def test_blob_detector_handles_odd_image_sizes():
    # 101 x 77 is not a multiple of the 4 px cell size.
    image = make_sea_image(width=101, height=77, blob_center=(90, 66), blob_size=12)
    detections = SimBlobDetector.onboard().detect_image(image)
    assert detections
    assert detections[0].box.x_max <= 100 and detections[0].box.y_max <= 76


def test_make_detector():
    assert make_detector("sim", "onboard").name == "sim-blob-onboard"
    assert make_detector("sim", "ground").name == "sim-blob-ground"
    with pytest.raises(ValueError):
        make_detector("sim", "satellite")
    with pytest.raises(ValueError):
        make_detector("magic", "onboard")


@pytest.mark.skipif(
    not (WEIGHTS_DIR / "yolo11n.pt").exists(),
    reason="YOLO weights not downloaded (run the demo with --detector yolo once)",
)
def test_yolo_detector_follows_the_interface(fx):
    """Only checks types and shapes: what stock YOLO finds on these frames is not our business."""
    pytest.importorskip("ultralytics")
    from talaria_sar.pipeline.detector import YoloDetector

    detector = YoloDetector("yolo11n.pt", image_size_px=640)
    packet = fx.frames[0]
    detections = detector.detect(packet)
    assert isinstance(detections, list)
    assert "yolo11n" in detector.name
    for detection in detections:
        assert isinstance(detection, Detection)
        assert 0.0 <= detection.score <= 1.0
        assert detection.box.x_max <= packet.camera.width_px
        assert detection.box.y_max <= packet.camera.height_px
