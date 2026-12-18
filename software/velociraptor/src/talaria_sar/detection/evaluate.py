"""Score a detector on a labelled dataset and choose its score threshold.

    python -m talaria_sar.detection.evaluate --role onboard --weights onboard.pt
        --data seadronessee.yaml --save-operating-point      (one line)

It runs the detector through the same code Phase 2 will call (so the ground
model is scored WITH its SAHI tiling), then reports recall and precision on all
objects and on small ones, AP50, speed and size.

HONESTY NOTES
* The threshold is chosen on the first part of the split ("tune") and the
  numbers are reported on the rest ("report"), so the threshold is not marked on
  its own homework. Images are taken in file order, not shuffled, because
  neighbouring frames of one video are near-copies and shuffling would leak.
* SeaDronesSee's test labels are not public, so everything here is validation
  data from the same flights as the training data. Expect worse on new seas.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from talaria_sar.detection import config
from talaria_sar.detection.dataset import (
    LabelledImage,
    list_images,
    read_data_yaml,
    read_label_rows,
    rows_to_pixel_boxes,
)
from talaria_sar.detection.metrics import SMALL_AREA_PX, Tally
from talaria_sar.detection.types import BaseDetector

EVAL_CONF = 0.02  # run far below any sensible threshold so the whole PR curve is seen


def weights_size_mb(weights: str | Path) -> float | None:
    """Size on disk of a weights file (or folder), in megabytes."""
    path = Path(weights)
    if path.is_file():
        return path.stat().st_size / 1e6
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6
    return None


def split_tune_report(
    items: list[LabelledImage], tune_fraction: float
) -> tuple[list[LabelledImage], list[LabelledImage]]:
    """First ``tune_fraction`` of the images (file order) picks the threshold, the rest is scored.

    ``tune_fraction`` 0 means "use everything for both" (the report then says so).
    """
    if not 0.0 <= tune_fraction < 1.0:
        raise ValueError("tune_fraction must be in [0, 1)")
    if tune_fraction == 0.0:
        return items, items
    cut = int(round(len(items) * tune_fraction))
    cut = min(max(cut, 1), len(items) - 1)
    return items[:cut], items[cut:]


def run_on_images(
    detector: BaseDetector,
    items: list[LabelledImage],
    person_class_ids: set[int],
    iou_threshold: float = 0.5,
    progress_every: int = 0,
) -> tuple[Tally, list[float]]:
    """Run the detector over labelled images. Returns the tally and seconds per image."""
    tally = Tally(iou_threshold=iou_threshold)
    seconds: list[float] = []
    for n, item in enumerate(items, start=1):
        with Image.open(item.image_path) as opened:
            image = np.asarray(opened.convert("RGB"))
        height, width = image.shape[:2]
        rows = read_label_rows(item.label_path)
        rows = rows[np.isin(rows[:, 0].astype(int), list(person_class_ids))]
        start = time.perf_counter()
        raw = detector.detect_image(image)
        seconds.append(time.perf_counter() - start)
        tally.add_image(raw.boxes, raw.scores, rows_to_pixel_boxes(rows, width, height))
        if progress_every and n % progress_every == 0:
            print(f"  {n}/{len(items)} images", flush=True)
    return tally, seconds


def evaluate_detector(
    detector: BaseDetector,
    data_yaml: str | Path,
    *,
    mode: str,
    target: float,
    split: str = "val",
    person_labels: tuple[str, ...] = config.PERSON_LABELS,
    tune_fraction: float = 0.5,
    limit: int | None = None,
    iou_threshold: float = 0.5,
    progress_every: int = 0,
) -> dict:
    """Score ``detector`` and choose its threshold.

    ``mode`` is 'recall' (onboard: highest threshold that reaches ``target``
    recall) or 'precision' (ground: lowest threshold that reaches ``target``
    precision).
    """
    if mode not in {"recall", "precision"}:
        raise ValueError("mode must be 'recall' or 'precision'")
    data = read_data_yaml(Path(data_yaml))
    person_ids = {i for i, name in data["names"].items() if name in person_labels}
    if not person_ids:
        raise ValueError(f"dataset has no class in {person_labels}: {data['names']}")
    items = list_images(data[split])
    if limit:
        # Evenly spaced, so a small sample still covers the whole split.
        items = [
            items[i] for i in np.linspace(0, len(items) - 1, min(limit, len(items)), dtype=int)
        ]
    tune_items, report_items = split_tune_report(items, tune_fraction)

    working_conf = detector.conf
    detector.conf = EVAL_CONF
    try:
        tune_tally, tune_seconds = run_on_images(
            detector, tune_items, person_ids, iou_threshold, progress_every
        )
        if tune_fraction == 0.0:
            report_tally, seconds = tune_tally, tune_seconds
        else:
            report_tally, seconds = run_on_images(
                detector, report_items, person_ids, iou_threshold, progress_every
            )
    finally:
        detector.conf = working_conf

    if mode == "recall":
        conf, reached = tune_tally.conf_for_recall(target)
    else:
        conf, reached = tune_tally.conf_for_precision(target)
    conf = max(conf, EVAL_CONF)

    weights = getattr(detector, "weights", None)
    return {
        "model": detector.name,
        "weights": str(weights) if weights else None,
        "untrained": bool(getattr(detector, "untrained", False)),
        "size_mb": weights_size_mb(weights) if weights else None,
        "parameters": getattr(detector, "parameters", None),
        "dataset": str(data_yaml),
        "split": split,
        "person_labels": list(person_labels),
        "iou_threshold": iou_threshold,
        "small_object_area_px": SMALL_AREA_PX,
        "threshold_rule": f"{mode} >= {target}",
        "threshold_target_reached_on_tune": reached,
        "threshold_tuned_on_report_images": tune_fraction == 0.0,
        "images_tune": len(tune_items),
        "images_report": len(report_items),
        "labels_report": report_tally.n_labels,
        "small_labels_report": report_tally.n_small_labels,
        "ap50": report_tally.ap50(),
        "at_threshold": report_tally.at(conf),
        "eval_seconds_per_image_median": float(np.median(seconds)) if seconds else None,
        "eval_device": getattr(detector, "device", None),
    }


def _fmt(value: float | None, digits: int = 3) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def format_report_table(reports: list[dict]) -> str:
    """A markdown table, one row per model."""
    head = (
        "| Model | Threshold | Recall (small) | Precision (small) | Recall (all) | "
        "Precision (all) | AP50 | Size MB | s/image |\n|---|---|---|---|---|---|---|---|---|"
    )
    rows = []
    for r in reports:
        at = r["at_threshold"]
        rows.append(
            f"| {r['model']}{' (UNTRAINED)' if r['untrained'] else ''} | {_fmt(at['conf'])} | "
            f"{_fmt(at['recall_small'])} | {_fmt(at['precision_small'])} | {_fmt(at['recall'])} | "
            f"{_fmt(at['precision'])} | {_fmt(r['ap50'])} | {_fmt(r['size_mb'], 1)} | "
            f"{_fmt(r['eval_seconds_per_image_median'])} |"
        )
    return "\n".join([head, *rows])


def main(argv: list[str] | None = None) -> None:
    from talaria_sar.detection.detectors import GroundDetector, OnboardDetector

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--role", choices=["onboard", "ground"], required=True)
    parser.add_argument("--weights", required=True)
    parser.add_argument("--data", required=True, help="Ultralytics dataset .yaml (full images)")
    parser.add_argument("--split", default="val")
    parser.add_argument(
        "--target", type=float, help="recall (onboard) or precision (ground) target"
    )
    parser.add_argument("--tune-fraction", type=float, default=0.5)
    parser.add_argument("--limit", type=int, help="score only this many images (evenly spaced)")
    parser.add_argument("--iou", type=float, default=0.5)
    parser.add_argument("--save-operating-point", action="store_true")
    parser.add_argument("--out", help="write the report as JSON here")
    args = parser.parse_args(argv)

    if args.role == "onboard":
        detector, mode = OnboardDetector(args.weights), "recall"
        target = args.target or config.ONBOARD.recall_target
    else:
        detector, mode = GroundDetector(args.weights), "precision"
        target = args.target or config.GROUND.precision_target
    report = evaluate_detector(
        detector,
        args.data,
        mode=mode,
        target=target,
        split=args.split,
        tune_fraction=args.tune_fraction,
        limit=args.limit,
        iou_threshold=args.iou,
        progress_every=50,
    )
    print(format_report_table([report]))
    if not report["threshold_target_reached_on_tune"]:
        print(f"WARNING: no threshold reached {mode} >= {target} on the tune images.")
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=1) + "\n")
    if args.save_operating_point:
        path = config.write_operating_point(
            args.weights,
            report["at_threshold"]["conf"],
            {
                k: report[k]
                for k in ("threshold_rule", "threshold_target_reached_on_tune", "dataset")
            },
        )
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
