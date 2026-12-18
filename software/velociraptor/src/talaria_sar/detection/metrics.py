"""Scoring a detector against hand-labelled boxes. Pure numpy, no model code.

Definitions (the same ones COCO and Ultralytics use):

* A prediction is a HIT (true positive) if it overlaps a not-yet-claimed label
  with IoU >= ``iou_threshold`` (0.5 by default, as in mAP50). Predictions claim
  labels in order of score, best first.
* recall    = labels found / labels that exist        ("how few did we miss?")
* precision = correct predictions / all predictions   ("how few false alarms?")
* AP50      = area under the precision-recall curve at IoU 0.5. With one class
  of interest, this IS mAP50.
* SMALL object = label box area under 32 x 32 px, measured in the original image
  (the COCO definition).
    - small recall: of the small labels, the share that were found.
    - small precision: small predictions that hit a small label, over those plus
      small predictions that hit nothing. A prediction that correctly finds a
      large label is neither.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

SMALL_AREA_PX = 32.0 * 32.0


def box_area(boxes: np.ndarray) -> np.ndarray:
    boxes = np.asarray(boxes, dtype=np.float64).reshape(-1, 4)
    return (boxes[:, 2] - boxes[:, 0]).clip(0) * (boxes[:, 3] - boxes[:, 1]).clip(0)


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """IoU of every box in ``a`` (N, 4) with every box in ``b`` (M, 4) -> (N, M)."""
    a = np.asarray(a, dtype=np.float64).reshape(-1, 4)
    b = np.asarray(b, dtype=np.float64).reshape(-1, 4)
    left_top = np.maximum(a[:, None, :2], b[None, :, :2])
    right_bottom = np.minimum(a[:, None, 2:], b[None, :, 2:])
    inter = (right_bottom - left_top).clip(0).prod(axis=2)
    union = box_area(a)[:, None] + box_area(b)[None, :] - inter
    return np.where(union > 0, inter / np.maximum(union, 1e-12), 0.0)


def match_predictions(
    pred_boxes: np.ndarray, pred_scores: np.ndarray, gt_boxes: np.ndarray, iou_threshold: float
) -> np.ndarray:
    """For each prediction, the index of the label it claims, or -1.

    Greedy, best score first, each label claimed at most once. Because of that
    order, dropping low-score predictions never changes the matches of the rest,
    so one pass serves every score threshold.
    """
    n_pred = len(pred_scores)
    matched = np.full(n_pred, -1, dtype=np.int64)
    if n_pred == 0 or len(gt_boxes) == 0:
        return matched
    ious = iou_matrix(pred_boxes, gt_boxes)
    taken = np.zeros(len(gt_boxes), dtype=bool)
    for i in np.argsort(-np.asarray(pred_scores), kind="stable"):
        candidates = np.where(taken, -1.0, ious[i])
        best = int(np.argmax(candidates))
        if candidates[best] >= iou_threshold:
            matched[i] = best
            taken[best] = True
    return matched


@dataclass
class Tally:
    """Every prediction and label seen so far, flattened across images."""

    iou_threshold: float = 0.5
    small_area_px: float = SMALL_AREA_PX
    scores: list[float] = field(default_factory=list)
    is_hit: list[bool] = field(default_factory=list)
    # Size bucket used for the small-object numbers: for a hit, the size of the
    # label it found; for a false alarm, the size of the predicted box itself.
    is_small: list[bool] = field(default_factory=list)
    n_labels: int = 0
    n_small_labels: int = 0
    n_images: int = 0

    def add_image(
        self, pred_boxes: np.ndarray, pred_scores: np.ndarray, gt_boxes: np.ndarray
    ) -> None:
        pred_boxes = np.asarray(pred_boxes, dtype=np.float64).reshape(-1, 4)
        gt_boxes = np.asarray(gt_boxes, dtype=np.float64).reshape(-1, 4)
        gt_small = box_area(gt_boxes) < self.small_area_px
        pred_small = box_area(pred_boxes) < self.small_area_px
        matched = match_predictions(pred_boxes, pred_scores, gt_boxes, self.iou_threshold)
        for i, gt_index in enumerate(matched):
            hit = gt_index >= 0
            self.scores.append(float(pred_scores[i]))
            self.is_hit.append(bool(hit))
            self.is_small.append(bool(gt_small[gt_index] if hit else pred_small[i]))
        self.n_labels += len(gt_boxes)
        self.n_small_labels += int(gt_small.sum())
        self.n_images += 1

    # -- numbers ---------------------------------------------------------

    def _arrays(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return (
            np.asarray(self.scores, dtype=np.float64),
            np.asarray(self.is_hit, dtype=bool),
            np.asarray(self.is_small, dtype=bool),
        )

    def at(self, conf: float) -> dict[str, float | int | None]:
        """Recall and precision (all sizes and small only) at one score threshold.

        A value is None when it is undefined (e.g. precision with zero predictions).
        """
        scores, hit, small = self._arrays()
        keep = scores >= conf
        tp, fp = int((keep & hit).sum()), int((keep & ~hit).sum())
        tp_s, fp_s = int((keep & hit & small).sum()), int((keep & ~hit & small).sum())

        def ratio(top: int, bottom: int) -> float | None:
            return top / bottom if bottom else None

        return {
            "conf": float(conf),
            "recall": ratio(tp, self.n_labels),
            "precision": ratio(tp, tp + fp),
            "recall_small": ratio(tp_s, self.n_small_labels),
            "precision_small": ratio(tp_s, tp_s + fp_s),
            "true_positives": tp,
            "false_positives": fp,
            "false_alarms_per_image": ratio(fp, self.n_images),
        }

    def pr_curve(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(score thresholds descending, recall, precision): one point per prediction."""
        scores, hit, _ = self._arrays()
        order = np.argsort(-scores, kind="stable")
        tp = np.cumsum(hit[order])
        fp = np.cumsum(~hit[order])
        recall = tp / max(self.n_labels, 1)
        precision = tp / np.maximum(tp + fp, 1)
        return scores[order], recall, precision

    def ap50(self) -> float | None:
        """Area under the precision-recall curve (all-points interpolation).

        Only meaningful if the detector was run with a very low score threshold,
        so the low-precision tail of the curve is present. Ultralytics' ``val``
        uses a 101-point version; expect differences in the third decimal.
        """
        if self.n_labels == 0:
            return None
        _, recall, precision = self.pr_curve()
        recall = np.concatenate([[0.0], recall, [recall[-1] if len(recall) else 0.0]])
        precision = np.concatenate([[1.0], precision, [0.0]])
        # Make precision non-increasing from right to left (the "envelope").
        precision = np.maximum.accumulate(precision[::-1])[::-1]
        return float(np.sum(np.diff(recall) * precision[1:]))

    # -- choosing the operating point -----------------------------------

    def conf_for_recall(self, target: float) -> tuple[float, bool]:
        """Highest score threshold that still reaches ``target`` recall.

        Highest, because among thresholds that reach the recall it gives the
        fewest false alarms. Returns (threshold, target_reached). If the target
        cannot be reached, returns the lowest score seen (maximum recall).
        """
        thresholds, recall, _ = self.pr_curve()
        if len(thresholds) == 0:
            return 0.0, False
        reached = np.flatnonzero(recall >= target)
        if len(reached) == 0:
            return float(thresholds[-1]), False
        return float(thresholds[reached[0]]), True

    def conf_for_precision(self, target: float) -> tuple[float, bool]:
        """Lowest score threshold whose precision is still at least ``target``.

        Lowest, because that keeps the most real people. Returns
        (threshold, target_reached). If no threshold reaches it, returns the
        threshold with the best precision that keeps at least one hit.
        """
        thresholds, _, precision = self.pr_curve()
        if len(thresholds) == 0:
            return 1.0, False
        # Scores can tie: a threshold keeps the whole tied group, so only the
        # last index of each group is a real, usable point on the curve.
        usable = np.append(thresholds[1:] != thresholds[:-1], True)
        good = np.flatnonzero(usable & (precision >= target))
        if len(good):
            return float(thresholds[good[-1]]), True
        best = np.flatnonzero(usable)[np.argmax(precision[usable])]
        return float(thresholds[best]), False
