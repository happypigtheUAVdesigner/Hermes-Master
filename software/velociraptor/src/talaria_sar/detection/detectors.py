"""The two detectors. Both follow the ``Detector`` interface in ``types.py``.

* ``OnboardDetector``: YOLO26n, one pass over the whole frame, low score
  threshold. The filter on the drone: it must not miss, false alarms are fine.
* ``GroundDetector``: a larger model run with SAHI: the frame is cut into
  overlapping tiles at full resolution so a head that is 10 pixels wide is still
  10 pixels wide when the model sees it. High score threshold: when it says
  "person", it should be right.

Both accept trained weights (``.pt``, ``.onnx``, a TensorRT ``.engine`` or a
``*_hailo_model`` folder) or an architecture name ending in ``.yaml`` (untrained,
for tests and timing only).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

from talaria_sar.detection import config
from talaria_sar.detection.types import BaseDetector, RawDetections

log = logging.getLogger(__name__)

UNTRAINED_NOTE = "UNTRAINED network (random weights): its detections mean nothing"


def pick_device(weights: str | Path) -> str | None:
    """Fastest device for PyTorch weights on this machine; None = let the runtime decide."""
    if Path(str(weights)).suffix not in {".pt", ".yaml"}:
        return "cpu" if str(weights).endswith(".onnx") else None
    import torch

    if torch.cuda.is_available():
        return "cuda:0"
    if torch.backends.mps.is_available():  # Apple Silicon GPU
        return "mps"
    return "cpu"


def load_ultralytics_model(weights: str | Path) -> Any:
    """Load YOLO or RT-DETR weights (or build an untrained network from a ``.yaml`` name)."""
    from ultralytics import RTDETR, YOLO

    weights = str(weights)
    is_file_like = not weights.endswith(".yaml")
    if is_file_like and not Path(weights).exists():
        # Without this check Ultralytics would try to download a file of that name.
        raise FileNotFoundError(f"weights not found: {weights}")
    if weights.endswith(".yaml") and "rtdetr" in Path(weights).name.lower():
        return RTDETR(weights)
    # For a trained file YOLO() inspects the checkpoint and returns an RT-DETR model if it is one.
    return YOLO(weights, task="detect")


def count_parameters(model: Any) -> int | None:
    """Number of weights in a PyTorch model (None for exported formats)."""
    module = getattr(model, "model", None)
    if module is None or not hasattr(module, "parameters"):
        return None
    return int(sum(p.numel() for p in module.parameters()))


def _resolve_target_labels(
    model: Any, target_labels: tuple[str, ...] | None, weights: str | Path
) -> tuple[str, ...] | None:
    """Check the model actually knows the classes we want to report."""
    if target_labels is None:
        return None
    known = set(model.names.values())
    missing = [label for label in target_labels if label not in known]
    if missing:
        raise ValueError(
            f"{weights} has no class named {missing}. Its classes are {sorted(known)}. "
            "Pass target_labels=None to keep every class (e.g. for an untrained .yaml model)."
        )
    return tuple(target_labels)


def _boxes_to_raw(data: np.ndarray, names: dict[int, str]) -> RawDetections:
    """Ultralytics box rows are x1, y1, x2, y2, score, class index."""
    return RawDetections(data[:, :4], data[:, 4], [names[int(c)] for c in data[:, 5]])


class OnboardDetector(BaseDetector):
    """Small single-pass detector for the drone. Recall first."""

    def __init__(
        self,
        weights: str | Path,
        *,
        conf: float | None = None,
        imgsz: int | None = None,
        device: str | None = None,
        target_labels: tuple[str, ...] | None = config.PERSON_LABELS,
        name: str | None = None,
    ) -> None:
        self.weights = str(weights)
        self._model = load_ultralytics_model(weights)
        self.is_pytorch = Path(self.weights).suffix in {".pt", ".yaml"}
        self.untrained = self.weights.endswith(".yaml")
        self.device = device or pick_device(weights)
        # An exported model has a fixed input size baked in; only PyTorch weights can change it.
        self.imgsz = (imgsz or config.ONBOARD.imgsz) if self.is_pytorch else imgsz
        if conf is None:
            conf = config.read_operating_conf(weights) if not self.untrained else None
        super().__init__(
            name=name or f"onboard:{Path(self.weights).stem}",
            conf=config.ONBOARD.default_conf if conf is None else conf,
            target_labels=_resolve_target_labels(self._model, target_labels, weights),
        )
        if self.untrained:
            log.warning("%s: %s", self.name, UNTRAINED_NOTE)

    @property
    def parameters(self) -> int | None:
        return count_parameters(self._model)

    def _predict(self, image_rgb: np.ndarray) -> RawDetections:
        kwargs: dict[str, Any] = {
            "conf": self._conf,
            "iou": config.ONBOARD.nms_iou,
            "max_det": config.ONBOARD.max_det,
            "verbose": False,
        }
        if self.imgsz is not None:
            kwargs["imgsz"] = self.imgsz
        if self.device is not None:
            kwargs["device"] = self.device
        # Ultralytics expects numpy images in BGR order (the OpenCV convention).
        bgr = np.ascontiguousarray(image_rgb[:, :, ::-1])
        result = self._model.predict(bgr, **kwargs)[0]
        return _boxes_to_raw(result.boxes.data.cpu().numpy(), result.names)


class GroundDetector(BaseDetector):
    """Large detector with SAHI tiled inference for the ground station. Precision first."""

    def __init__(
        self,
        weights: str | Path,
        *,
        conf: float | None = None,
        slice_px: int | None = None,
        overlap: float | None = None,
        full_frame_pass: bool | None = None,
        device: str | None = None,
        target_labels: tuple[str, ...] | None = config.PERSON_LABELS,
        name: str | None = None,
    ) -> None:
        from sahi import AutoDetectionModel

        logging.getLogger("sahi").setLevel(logging.ERROR)  # SAHI warns on every low-threshold call

        settings = config.GROUND
        self.weights = str(weights)
        self.untrained = self.weights.endswith(".yaml")
        self.slice_px = slice_px or settings.slice_px
        self.overlap = settings.overlap if overlap is None else overlap
        self.full_frame_pass = (
            settings.full_frame_pass if full_frame_pass is None else full_frame_pass
        )
        self.device = device or pick_device(weights) or "cpu"
        model = load_ultralytics_model(weights)
        if conf is None:
            conf = config.read_operating_conf(weights) if not self.untrained else None
        super().__init__(
            name=name or f"ground:{Path(self.weights).stem}+sahi{self.slice_px}",
            conf=settings.default_conf if conf is None else conf,
            target_labels=_resolve_target_labels(model, target_labels, weights),
        )
        self._model = model
        self._sahi = AutoDetectionModel.from_pretrained(
            # Ultralytics returns its RTDETR class for RT-DETR checkpoints, whatever the file name.
            model_type="rtdetr" if type(model).__name__ == "RTDETR" else "ultralytics",
            model=model,
            confidence_threshold=self._conf,
            device=self.device,
            image_size=self.slice_px,  # each tile is fed to the model at its native size
        )
        if self.untrained:
            log.warning("%s: %s", self.name, UNTRAINED_NOTE)

    @property
    def parameters(self) -> int | None:
        return count_parameters(self._model)

    def _on_conf_changed(self) -> None:
        if hasattr(self, "_sahi"):
            self._sahi.confidence_threshold = self._conf

    def tiles_for(self, width_px: int, height_px: int) -> int:
        """How many model passes one frame of this size costs (tiles + the full-frame pass)."""
        from sahi.slicing import get_slice_bboxes

        tiles = get_slice_bboxes(
            image_height=height_px,
            image_width=width_px,
            slice_height=self.slice_px,
            slice_width=self.slice_px,
            overlap_height_ratio=self.overlap,
            overlap_width_ratio=self.overlap,
        )
        return len(tiles) + (1 if self.full_frame_pass else 0)

    def _predict(self, image_rgb: np.ndarray) -> RawDetections:
        from sahi.predict import get_sliced_prediction

        settings = config.GROUND
        result = get_sliced_prediction(
            image_rgb,
            self._sahi,
            slice_height=self.slice_px,
            slice_width=self.slice_px,
            overlap_height_ratio=self.overlap,
            overlap_width_ratio=self.overlap,
            perform_standard_pred=self.full_frame_pass,
            postprocess_type="NMS",
            postprocess_match_metric=settings.merge_metric,
            postprocess_match_threshold=settings.merge_threshold,
            postprocess_class_agnostic=False,
            verbose=0,
        )
        predictions = result.object_prediction_list
        boxes = np.array([p.bbox.to_xyxy() for p in predictions], dtype=np.float64).reshape(-1, 4)
        scores = np.array([p.score.value for p in predictions], dtype=np.float64)
        return RawDetections(boxes, scores, [p.category.name for p in predictions])


# ---------------------------------------------------------------------------
# Loading by role: what Phase 2 should call
# ---------------------------------------------------------------------------

_MISSING = (
    "No trained {role} weights found. Train them with the notebook in "
    "src/talaria_sar/detection/notebooks/, then put {role}.pt (and its "
    ".operating_point.json) into src/talaria_sar/detection/weights.nosync/ or set {env}. "
    "For plumbing tests only, pass allow_untrained=True."
)


def load_onboard_detector(
    weights: str | Path | None = None, *, allow_untrained: bool = False, **kwargs: Any
) -> OnboardDetector:
    """The onboard detector with trained weights (or untrained, if explicitly allowed)."""
    weights = weights or config.find_weights("onboard")
    if weights is None:
        if not allow_untrained:
            raise FileNotFoundError(_MISSING.format(role="onboard", env=config.ONBOARD_ENV))
        kwargs.setdefault("target_labels", None)
        weights = f"{config.ONBOARD_ARCH}.yaml"
    return OnboardDetector(weights, **kwargs)


def load_ground_detector(
    weights: str | Path | None = None, *, allow_untrained: bool = False, **kwargs: Any
) -> GroundDetector:
    """The ground detector with trained weights (or untrained, if explicitly allowed)."""
    weights = weights or config.find_weights("ground")
    if weights is None:
        if not allow_untrained:
            raise FileNotFoundError(_MISSING.format(role="ground", env=config.GROUND_ENV))
        kwargs.setdefault("target_labels", None)
        weights = f"{config.GROUND_ARCH}.yaml"
    return GroundDetector(weights, **kwargs)
