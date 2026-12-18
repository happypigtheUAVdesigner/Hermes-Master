"""The shared Detector interface, for both detectors.

The networks here are UNTRAINED (built from an architecture name, random
weights, nothing downloaded) and run small on the CPU so the tests stay fast.
So these tests check shapes, types and schema fields only: never what was
detected. The fixture frames are synthetic and will be rebuilt with real photos.
"""

import numpy as np
import pytest
from PIL import Image

from talaria_sar.datatypes import PixelBox
from talaria_sar.detection import (
    BaseDetector,
    Detection,
    Detector,
    GroundDetector,
    OnboardDetector,
    RawDetections,
    config,
    load_ground_detector,
    load_onboard_detector,
)
from talaria_sar.detection.dataset import write_data_yaml
from talaria_sar.detection.evaluate import (
    evaluate_detector,
    format_report_table,
    split_tune_report,
)
from talaria_sar.testing import load_fixtures

FX = load_fixtures()

# A threshold this low makes the random networks emit boxes, so the output path is exercised.
TINY_CONF = 1e-5


@pytest.fixture(scope="module")
def onboard() -> OnboardDetector:
    return OnboardDetector(
        "yolo26n.yaml", conf=TINY_CONF, imgsz=320, device="cpu", target_labels=None
    )


@pytest.fixture(scope="module")
def ground() -> GroundDetector:
    # The nano architecture stands in for the large one: same code path, a fraction of the time.
    return GroundDetector(
        "yolo26n.yaml", conf=TINY_CONF, slice_px=640, device="cpu", target_labels=None
    )


@pytest.fixture(params=["onboard", "ground"])
def detector(request, onboard, ground) -> BaseDetector:
    return {"onboard": onboard, "ground": ground}[request.param]


def test_both_detectors_follow_the_shared_interface(detector):
    assert isinstance(detector, Detector)
    assert isinstance(detector.name, str) and detector.name
    assert detector.untrained


def test_detect_returns_valid_detections_inside_the_frame(detector):
    packet = FX.frames_with_person[0]
    detections = detector.detect(packet)
    assert isinstance(detections, list)
    assert len(detections) > 0, "a random network at a near-zero threshold should emit boxes"
    for det in detections:
        assert isinstance(det, Detection)
        assert isinstance(det.box, PixelBox)
        assert det.frame_id == packet.frame_id
        assert det.model_name == detector.name
        assert 0.0 <= det.score <= 1.0
        assert 0 <= det.box.x_min < det.box.x_max <= packet.camera.width_px
        assert 0 <= det.box.y_min < det.box.y_max <= packet.camera.height_px
    scores = [d.score for d in detections]
    assert scores == sorted(scores, reverse=True)


def test_detection_survives_a_json_round_trip(detector):
    detections = detector.detect(FX.frames_without_person[0])
    assert Detection.from_json(detections[0].to_json()) == detections[0]


def test_threshold_of_one_gives_an_empty_list_not_an_error(detector):
    old = detector.conf
    detector.conf = 1.0
    try:
        assert detector.detect(FX.frames_without_person[0]) == []
    finally:
        detector.conf = old


def test_threshold_must_be_a_probability(onboard):
    with pytest.raises(ValueError):
        onboard.conf = 1.5


def test_ground_detector_counts_its_tiles(ground):
    # 640 px tiles with 20 % overlap over 1920 x 1080: 4 across, 3 down... plus the full frame.
    assert ground.tiles_for(1920, 1080) > ground.tiles_for(640, 640) == 2


def test_asking_for_a_class_the_model_lacks_is_a_clear_error():
    with pytest.raises(ValueError, match="swimmer"):
        OnboardDetector("yolo26n.yaml", device="cpu")  # default target is 'swimmer'


def test_missing_weights_fail_loudly_instead_of_downloading(tmp_path, monkeypatch):
    with pytest.raises(FileNotFoundError):
        OnboardDetector(tmp_path / "not_there.pt")
    monkeypatch.setattr(config, "WEIGHTS_DIR", tmp_path)
    monkeypatch.delenv(config.ONBOARD_ENV, raising=False)
    monkeypatch.delenv(config.GROUND_ENV, raising=False)
    with pytest.raises(FileNotFoundError, match="notebook"):
        load_onboard_detector()
    with pytest.raises(FileNotFoundError, match="notebook"):
        load_ground_detector()


def test_operating_point_sidecar_round_trip(tmp_path):
    weights = tmp_path / "onboard.pt"
    assert config.read_operating_conf(weights) is None
    path = config.write_operating_point(weights, 0.07, {"threshold_rule": "recall >= 0.95"})
    assert path.name == "onboard.operating_point.json"
    assert config.read_operating_conf(weights) == pytest.approx(0.07)
    # An exported file with the same stem shares the sidecar.
    assert config.read_operating_conf(tmp_path / "onboard.onnx") == pytest.approx(0.07)


# ---------------------------------------------------------------------------
# The shared plumbing, with a fake model so the expected answer is known exactly
# ---------------------------------------------------------------------------


class FakeDetector(BaseDetector):
    """Returns whatever boxes it is given, as if a model had predicted them."""

    def __init__(self, raw: RawDetections, conf: float = 0.25, target_labels=("swimmer",)):
        super().__init__(name="fake", conf=conf, target_labels=target_labels)
        self.raw = raw

    def _predict(self, image_rgb: np.ndarray) -> RawDetections:
        return self.raw


def test_base_detector_filters_clips_and_sorts():
    raw = RawDetections(
        boxes=np.array(
            [
                [10, 10, 30, 30],  # swimmer, low score -> dropped by the threshold
                [50, 50, 70, 70],  # boat -> dropped by the class filter
                [-20, 40, 15, 60],  # swimmer hanging off the left edge -> clipped to x_min 0
                [80, 80, 95, 95],  # swimmer, best score -> first
                [300, 300, 320, 320],  # swimmer wholly outside a 100 x 100 image -> dropped
            ]
        ),
        scores=np.array([0.1, 0.9, 0.5, 0.8, 0.7]),
        labels=["swimmer", "boat", "swimmer", "swimmer", "swimmer"],
    )
    out = FakeDetector(raw).detect_image(np.zeros((100, 100, 3), dtype=np.uint8))
    assert out.scores.tolist() == [0.8, 0.5]
    assert out.labels == ["swimmer", "swimmer"]
    assert out.boxes.tolist() == [[80, 80, 95, 95], [0, 40, 15, 60]]


def test_base_detector_rejects_non_rgb_input():
    fake = FakeDetector(RawDetections(np.zeros((0, 4)), np.zeros(0), []))
    with pytest.raises(ValueError):
        fake.detect_image(np.zeros((10, 10), dtype=np.uint8))


# ---------------------------------------------------------------------------
# Evaluation end to end, on a made-up dataset with a detector that reads the answers
# ---------------------------------------------------------------------------


class AnswerKeyDetector(BaseDetector):
    """Finds the single dark square drawn in each test image (so the right score is known)."""

    weights = None

    def __init__(self) -> None:
        super().__init__(name="answer-key", conf=0.5, target_labels=("swimmer",))

    def _predict(self, image_rgb: np.ndarray) -> RawDetections:
        dark = np.argwhere(image_rgb[:, :, 0] < 50)
        if len(dark) == 0:
            return RawDetections(np.zeros((0, 4)), np.zeros(0), [])
        (top, left), (bottom, right) = dark.min(axis=0), dark.max(axis=0) + 1
        return RawDetections(np.array([[left, top, right, bottom]]), np.array([0.9]), ["swimmer"])


def _make_square_dataset(root, n_images: int = 6):
    (root / "images/val").mkdir(parents=True)
    (root / "labels/val").mkdir(parents=True)
    for i in range(n_images):
        pixels = np.full((200, 300, 3), 255, dtype=np.uint8)
        left, top, side = 20 + 30 * i, 40, 20  # a 20 px square = a "small" object
        pixels[top : top + side, left : left + side] = 0
        Image.fromarray(pixels).save(root / "images/val" / f"{i}.png")  # PNG: no JPEG blur
        (root / "labels/val" / f"{i}.txt").write_text(
            f"0 {(left + side / 2) / 300} {(top + side / 2) / 200} {side / 300} {side / 200}\n"
        )
    return write_data_yaml(root / "d.yaml", root, ["images/val"], ["images/val"], ["swimmer"])


def test_evaluation_report_for_a_perfect_detector(tmp_path):
    data_yaml = _make_square_dataset(tmp_path)
    detector = AnswerKeyDetector()
    report = evaluate_detector(detector, data_yaml, mode="recall", target=0.95)
    assert (report["images_tune"], report["images_report"]) == (3, 3)
    assert report["labels_report"] == report["small_labels_report"] == 3
    assert report["threshold_target_reached_on_tune"]
    assert report["ap50"] == pytest.approx(1.0)
    at = report["at_threshold"]
    assert at["recall"] == at["precision"] == at["recall_small"] == at["precision_small"] == 1.0
    assert detector.conf == 0.5  # the detector's own threshold is put back afterwards
    assert "answer-key" in format_report_table([report])


def test_tune_and_report_images_do_not_overlap():
    items = list(range(10))
    tune, report = split_tune_report(items, 0.5)
    assert tune == [0, 1, 2, 3, 4] and report == [5, 6, 7, 8, 9]
    assert split_tune_report(items, 0.0) == (items, items)
    with pytest.raises(ValueError):
        split_tune_report(items, 1.0)
