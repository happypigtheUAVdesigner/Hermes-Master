"""One-command demo: run both detectors on the sample frames and draw what they find.

    uv run python -m talaria_sar.detection.demo

Writes annotated pictures to ``out.nosync/detection_demo/``. Yellow boxes are
the onboard model, green the ground model, red the simulator's hidden truth.

Until trained weights are installed (see README.md in this folder) the demo
falls back to UNTRAINED networks. It then proves the plumbing only: any box it
draws is noise.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw

from talaria_sar.detection.detectors import load_ground_detector, load_onboard_detector
from talaria_sar.detection.types import Detection
from talaria_sar.imaging import decode_jpeg
from talaria_sar.testing import load_fixtures

OUT_DIR = Path(__file__).resolve().parents[3] / "out.nosync" / "detection_demo"


def draw(image: Image.Image, detections: list[Detection], colour: str) -> None:
    pen = ImageDraw.Draw(image)
    for det in detections:
        box = det.box
        pen.rectangle([box.x_min, box.y_min, box.x_max, box.y_max], outline=colour, width=3)
        pen.text((box.x_min, max(box.y_min - 12, 0)), f"{det.label} {det.score:.2f}", fill=colour)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--onboard", help="onboard weights (default: installed, else untrained)")
    parser.add_argument("--ground", help="ground weights (default: installed, else untrained)")
    parser.add_argument("--out", default=str(OUT_DIR))
    args = parser.parse_args(argv)

    onboard = load_onboard_detector(args.onboard, allow_untrained=True)
    ground = load_ground_detector(args.ground, allow_untrained=True)
    for detector in (onboard, ground):
        state = (
            "UNTRAINED: boxes are noise" if detector.untrained else f"threshold {detector.conf:.2f}"
        )
        print(f"{detector.name}  [{state}]  device={detector.device}")

    fixtures = load_fixtures()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for packet in fixtures.frames:
        found_onboard = onboard.detect(packet)
        found_ground = ground.detect(packet)
        image = Image.fromarray(decode_jpeg(packet.image_jpeg))
        truth = fixtures.ground_truth[packet.frame_id]
        if truth.person_pixel_box is not None:
            box = truth.person_pixel_box
            ImageDraw.Draw(image).rectangle(
                [box.x_min - 6, box.y_min - 6, box.x_max + 6, box.y_max + 6], outline="red", width=2
            )
        draw(image, found_onboard, "yellow")
        draw(image, found_ground, "lime")
        image.save(out_dir / f"{packet.frame_id}.jpg", quality=90)
        print(
            f"{packet.frame_id}: person in view={truth.person_in_view}  "
            f"onboard={len(found_onboard)} boxes  ground={len(found_ground)} boxes"
        )
    print(f"pictures: {out_dir}")


if __name__ == "__main__":
    main()
