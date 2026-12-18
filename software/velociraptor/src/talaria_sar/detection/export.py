"""Convert trained onboard weights into the formats the drone computers need.

    python -m talaria_sar.detection.export --weights onboard.pt --format onnx

| Format | For | Where it can be built |
|---|---|---|
| ``onnx``   | anything (also the input to the other two) | any machine, including the Mac |
| ``hailo``  | Raspberry Pi 5 + Hailo-8L (``.hef`` file)   | Linux x86-64 + Hailo's compiler |
| ``engine`` | Jetson Orin Nano (TensorRT)                 | ON the Jetson itself |

Why the limits: Hailo's compiler only exists for Linux x86-64 (free download
from the Hailo Developer Zone after registering; the Hailo-8L needs DFC 3.x).
A TensorRT engine is tied to the exact GPU and TensorRT version that built it,
so one built elsewhere will not load on the Jetson.

An exported model has a FIXED input size. Export at the size you will run at.
"""

from __future__ import annotations

import argparse
import importlib.util
import platform
import shutil
import sys
from pathlib import Path

from talaria_sar.detection import config

HAILO_ARCH = "hailo8l"  # the chip on the Raspberry Pi AI Kit / AI HAT+ (13 TOPS)


class ExportUnavailable(RuntimeError):
    """This format cannot be built on this machine. The message says what to do."""


def _load(weights: str | Path):
    from talaria_sar.detection.detectors import load_ultralytics_model

    if Path(weights).suffix != ".pt":
        raise ValueError("export needs trained PyTorch weights (.pt)")
    return load_ultralytics_model(weights)


def _carry_operating_point(weights: Path, exported: Path) -> None:
    """Copy the measured threshold next to the exported file, so it is picked up there too."""
    source = config.operating_point_path(weights)
    if not source.is_file():
        return
    target = config.operating_point_path(exported)
    if target.resolve() != source.resolve():
        shutil.copyfile(source, target)


def export_onnx(weights: str | Path, imgsz: int | list[int] = config.ONBOARD.imgsz) -> Path:
    """ONNX with the standard YOLO output (boxes + class scores; NMS is done by the caller).

    The standard (one-to-many) head is kept rather than YOLO26's NMS-free head,
    because it scores slightly higher and the onboard model is tuned for recall.
    """
    model = _load(weights)
    exported = Path(model.export(format="onnx", imgsz=imgsz, simplify=True, dynamic=False))
    _carry_operating_point(Path(weights), exported)
    return exported


def check_onnx(onnx_path: str | Path) -> dict:
    """Load the file with ONNX Runtime and push one blank image through it."""
    import numpy as np
    import onnxruntime as ort

    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    inp = session.get_inputs()[0]
    outputs = session.run(None, {inp.name: np.zeros(inp.shape, dtype=np.float32)})
    return {
        "input_shape": list(inp.shape),
        "output_shapes": [list(o.shape) for o in outputs],
        "size_mb": Path(onnx_path).stat().st_size / 1e6,
    }


def export_hailo(
    weights: str | Path, data_yaml: str | Path, imgsz: int | list[int] = config.ONBOARD.imgsz
) -> Path:
    """Hailo ``.hef`` for the Hailo-8L, quantised to 8 bits.

    ``data_yaml`` supplies calibration images: the compiler needs to see real
    sea pictures to choose the 8-bit ranges. Hailo recommends 1024 or more.
    """
    if platform.system() != "Linux" or platform.machine() not in {"x86_64", "AMD64"}:
        raise ExportUnavailable(
            "Hailo export only runs on Linux x86-64 (Google Colab and Kaggle both qualify). "
            "This machine is " + f"{platform.system()} {platform.machine()}."
        )
    if importlib.util.find_spec("hailo_sdk_client") is None:
        raise ExportUnavailable(
            "Hailo's Dataflow Compiler is not installed. Register at hailo.ai/developer-zone "
            "(free), download the DFC 3.x wheel for Python 3.x Linux, then: "
            "pip install hailo_dataflow_compiler-*.whl"
        )
    model = _load(weights)
    out_dir = Path(model.export(format="hailo", name=HAILO_ARCH, imgsz=imgsz, data=str(data_yaml)))
    return out_dir


def export_tensorrt(weights: str | Path, imgsz: int | list[int] = config.ONBOARD.imgsz) -> Path:
    """TensorRT engine in 16-bit floats (FP16). Run this ON the Jetson Orin Nano."""
    import torch

    if not torch.cuda.is_available() or importlib.util.find_spec("tensorrt") is None:
        raise ExportUnavailable(
            "TensorRT export needs an NVIDIA GPU with TensorRT, and the engine only works on the "
            "machine type that built it. Copy the .pt (or .onnx) to the Jetson Orin Nano and run "
            "this same command there."
        )
    model = _load(weights)
    exported = Path(model.export(format="engine", imgsz=imgsz, quantize=16, device=0))
    _carry_operating_point(Path(weights), exported)
    return exported


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--weights", required=True, help="trained .pt file")
    parser.add_argument("--format", choices=["onnx", "hailo", "engine", "all"], default="onnx")
    parser.add_argument(
        "--imgsz",
        nargs="+",
        type=int,
        default=[config.ONBOARD.imgsz],
        help="input size: one number (square) or 'height width', e.g. 736 1280 for a 16:9 camera",
    )
    parser.add_argument("--data", help="dataset .yaml with calibration images (needed for hailo)")
    args = parser.parse_args(argv)
    imgsz = args.imgsz[0] if len(args.imgsz) == 1 else args.imgsz

    failed = False
    for fmt in ["onnx", "hailo", "engine"] if args.format == "all" else [args.format]:
        try:
            if fmt == "onnx":
                path = export_onnx(args.weights, imgsz)
                print(f"onnx:   {path}  {check_onnx(path)}")
            elif fmt == "hailo":
                if not args.data:
                    raise ExportUnavailable(
                        "hailo export needs --data <dataset.yaml> for calibration"
                    )
                print(f"hailo:  {export_hailo(args.weights, args.data, imgsz)}")
            else:
                print(f"engine: {export_tensorrt(args.weights, imgsz)}")
        except ExportUnavailable as reason:
            print(f"{fmt}: NOT BUILT. {reason}")
            failed = failed or args.format != "all"
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
