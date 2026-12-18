"""Person-in-water detection: a small onboard model and a large ground model.

    from talaria_sar.detection import load_onboard_detector, load_ground_detector

    detector = load_onboard_detector()          # or load_ground_detector()
    detections = detector.detect(frame_packet)  # list[Detection], best score first

Both follow the ``Detector`` interface. See README.md in this folder.

Importing this package is cheap: PyTorch, Ultralytics and SAHI are only loaded
when a detector is actually built.
"""

from talaria_sar.detection.types import BaseDetector, Detection, Detector, RawDetections

__all__ = [
    "BaseDetector",
    "Detection",
    "Detector",
    "GroundDetector",
    "OnboardDetector",
    "RawDetections",
    "load_ground_detector",
    "load_onboard_detector",
]

_LAZY = {"GroundDetector", "OnboardDetector", "load_ground_detector", "load_onboard_detector"}


def __getattr__(name: str):
    # Loaded on first use, so `import talaria_sar.detection` does not pull in PyTorch.
    if name in _LAZY:
        from talaria_sar.detection import detectors

        return getattr(detectors, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
