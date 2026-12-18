"""Measure detector speed and size on THIS machine.

    python -m talaria_sar.detection.benchmark

With no arguments it times the trained weights if they are installed, and
otherwise the untrained architectures. Speed depends on the network's shape and
the input size, not on what the weights have learned, so an untrained network
gives a fair timing. (The size on disk of real trained weights can differ a
little; the table says which one was measured.)

What is timed is the real interface, ``detector.detect(FramePacket)``: JPEG
decode + model + box clean-up. Frames come from ``tests/fixtures`` (1920x1080).
"""

from __future__ import annotations

import argparse
import io
import json
import platform
import time
from pathlib import Path

import numpy as np

from talaria_sar.datatypes import FramePacket
from talaria_sar.detection import config
from talaria_sar.detection.detectors import GroundDetector, OnboardDetector
from talaria_sar.detection.evaluate import weights_size_mb
from talaria_sar.detection.types import BaseDetector
from talaria_sar.imaging import decode_jpeg, encode_jpeg


def state_dict_size_mb(detector: BaseDetector) -> float | None:
    """Megabytes the weights take when saved in half precision (how Ultralytics saves best.pt).

    Used when there is no weights file to weigh (an untrained ``.yaml`` network).
    """
    import torch

    module = getattr(getattr(detector, "_model", None), "model", None)
    if module is None or not hasattr(module, "state_dict"):
        return None
    buffer = io.BytesIO()
    torch.save(
        {k: v.half() if v.is_floating_point() else v for k, v in module.state_dict().items()},
        buffer,
    )
    return buffer.getbuffer().nbytes / 1e6


def resize_packet(packet: FramePacket, width: int, height: int) -> FramePacket:
    """A copy of ``packet`` with its image scaled (to time other camera resolutions)."""
    from PIL import Image

    image = Image.fromarray(decode_jpeg(packet.image_jpeg)).resize((width, height), Image.BICUBIC)
    camera = packet.camera.model_copy(
        update={
            "width_px": width,
            "height_px": height,
            "fx_px": packet.camera.fx_px * width / packet.camera.width_px,
            "fy_px": packet.camera.fy_px * height / packet.camera.height_px,
            "cx_px": (width - 1) / 2.0,
            "cy_px": (height - 1) / 2.0,
        }
    )
    return packet.model_copy(
        update={"image_jpeg": encode_jpeg(np.asarray(image), 90), "camera": camera}
    )


def time_detector(
    detector: BaseDetector, packets: list[FramePacket], warmup: int = 2, rounds: int = 3
) -> dict:
    """Median milliseconds per ``detect(packet)`` call, after warm-up calls."""
    for packet in packets[:warmup] or packets:
        detector.detect(packet)  # first calls are slow (the GPU compiles its kernels)
    times = []
    for _ in range(rounds):
        for packet in packets:
            start = time.perf_counter()
            detector.detect(packet)
            times.append((time.perf_counter() - start) * 1000.0)
    median = float(np.median(times))
    return {
        "ms_per_frame_median": median,
        "ms_per_frame_p90": float(np.percentile(times, 90)),
        "frames_per_second": 1000.0 / median,
        "timed_calls": len(times),
    }


def benchmark(detector: BaseDetector, packets: list[FramePacket]) -> dict:
    weights = getattr(detector, "weights", "")
    width, height = packets[0].camera.width_px, packets[0].camera.height_px
    file_mb = weights_size_mb(weights) if not str(weights).endswith(".yaml") else None
    row = {
        "model": detector.name,
        "untrained": bool(getattr(detector, "untrained", False)),
        "device": getattr(detector, "device", None),
        "frame_px": f"{width}x{height}",
        "model_passes_per_frame": detector.tiles_for(width, height)
        if isinstance(detector, GroundDetector)
        else 1,
        "parameters_millions": (detector.parameters or 0) / 1e6 or None,
        "size_mb": file_mb if file_mb is not None else state_dict_size_mb(detector),
        "size_is_estimate": file_mb is None,
    }
    row.update(time_detector(detector, packets))
    return row


def format_table(rows: list[dict]) -> str:
    head = (
        "| Model | Device | Frame | Passes/frame | ms/frame (median) | Frames/s | "
        "Params (M) | Size MB |\n|---|---|---|---|---|---|---|---|"
    )
    lines = []
    for r in rows:
        size = (
            "n/a"
            if r["size_mb"] is None
            else f"{r['size_mb']:.1f}{'*' if r['size_is_estimate'] else ''}"
        )
        params = "n/a" if not r["parameters_millions"] else f"{r['parameters_millions']:.1f}"
        lines.append(
            f"| {r['model']}{' (untrained)' if r['untrained'] else ''} | {r['device']} | "
            f"{r['frame_px']} | {r['model_passes_per_frame']} | {r['ms_per_frame_median']:.0f} | "
            f"{r['frames_per_second']:.1f} | {params} | {size} |"
        )
    note = "\n\n\\* estimated: untrained weights saved in half precision (as `best.pt` is)."
    return "\n".join([head, *lines]) + (note if any(r["size_is_estimate"] for r in rows) else "")


def main(argv: list[str] | None = None) -> None:
    from talaria_sar.testing import load_fixtures

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--onboard", help="weights or architecture .yaml (default: installed or untrained)"
    )
    parser.add_argument(
        "--ground", help="weights or architecture .yaml (default: installed or untrained)"
    )
    parser.add_argument("--device", help="cpu, mps or cuda:0 (default: fastest available)")
    parser.add_argument("--frame", nargs=2, type=int, metavar=("W", "H"), help="resize test frames")
    parser.add_argument("--skip", choices=["onboard", "ground"], help="time only the other one")
    parser.add_argument("--out", help="write the rows as JSON here")
    args = parser.parse_args(argv)

    packets = load_fixtures().frames
    if args.frame:
        packets = [resize_packet(p, *args.frame) for p in packets]

    rows = []
    if args.skip != "onboard":
        weights = args.onboard or config.find_weights("onboard") or f"{config.ONBOARD_ARCH}.yaml"
        labels = None if str(weights).endswith(".yaml") else config.PERSON_LABELS
        rows.append(
            benchmark(OnboardDetector(weights, device=args.device, target_labels=labels), packets)
        )
    if args.skip != "ground":
        weights = args.ground or config.find_weights("ground") or f"{config.GROUND_ARCH}.yaml"
        labels = None if str(weights).endswith(".yaml") else config.PERSON_LABELS
        rows.append(
            benchmark(GroundDetector(weights, device=args.device, target_labels=labels), packets)
        )

    print(f"Machine: {platform.machine()} {platform.processor()} / {platform.platform()}")
    print(format_table(rows))
    if args.out:
        Path(args.out).write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    main()
