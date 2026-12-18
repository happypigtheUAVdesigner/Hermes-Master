"""ONNX export, and running the exported file through the onboard detector on this machine.

Uses an untrained YOLO26n saved to a temp folder (nothing is downloaded), at a
small input size so the test takes seconds.
"""

import platform

import pytest

from talaria_sar.detection import Detection, OnboardDetector, config
from talaria_sar.detection.benchmark import benchmark, resize_packet
from talaria_sar.detection.export import (
    ExportUnavailable,
    check_onnx,
    export_hailo,
    export_onnx,
    export_tensorrt,
)
from talaria_sar.testing import load_fixtures

FX = load_fixtures()
IMGSZ = 320


@pytest.fixture(scope="module")
def untrained_pt(tmp_path_factory):
    from ultralytics import YOLO

    path = tmp_path_factory.mktemp("weights") / "onboard.pt"
    YOLO("yolo26n.yaml").save(path)
    config.write_operating_point(path, 1e-5, {"threshold_rule": "test"})
    return path


@pytest.fixture(scope="module")
def onnx_path(untrained_pt):
    return export_onnx(untrained_pt, imgsz=IMGSZ)


def test_onnx_export_has_the_fixed_input_size(onnx_path):
    info = check_onnx(onnx_path)
    assert onnx_path.suffix == ".onnx" and onnx_path.is_file()
    assert info["input_shape"] == [1, 3, IMGSZ, IMGSZ]
    assert len(info["output_shapes"]) == 1 and info["output_shapes"][0][0] == 1
    assert info["size_mb"] > 0


def test_exported_onnx_runs_through_the_detector_interface(onnx_path):
    detector = OnboardDetector(onnx_path, target_labels=None)
    assert detector.conf == pytest.approx(1e-5)  # picked up from the sidecar next to the weights
    detections = detector.detect(FX.frames_with_person[0])
    assert isinstance(detections, list)
    assert all(isinstance(d, Detection) for d in detections)


def test_export_refuses_anything_but_trained_pytorch_weights(tmp_path):
    with pytest.raises(ValueError, match=r"\.pt"):
        export_onnx(tmp_path / "model.onnx")


def test_hailo_and_tensorrt_explain_themselves_where_they_cannot_run(untrained_pt, tmp_path):
    if platform.system() == "Linux" and platform.machine() == "x86_64":
        pytest.skip("this machine may really be able to build these")
    with pytest.raises(ExportUnavailable, match="Linux x86-64"):
        export_hailo(untrained_pt, tmp_path / "data.yaml")
    with pytest.raises(ExportUnavailable, match="Jetson"):
        export_tensorrt(untrained_pt)


def test_benchmark_row_has_speed_and_size(untrained_pt):
    detector = OnboardDetector(untrained_pt, imgsz=IMGSZ, device="cpu", target_labels=None)
    packets = [resize_packet(FX.frames[0], 640, 360)]
    assert packets[0].camera.width_px == 640
    row = benchmark(detector, packets)
    assert row["frame_px"] == "640x360"
    assert row["ms_per_frame_median"] > 0 and row["frames_per_second"] > 0
    assert row["size_mb"] > 0 and not row["size_is_estimate"]
    assert row["model_passes_per_frame"] == 1
