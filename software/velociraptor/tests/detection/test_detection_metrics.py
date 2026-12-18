"""Scoring maths, checked against cases worked out by hand."""

import numpy as np
import pytest

from talaria_sar.detection.metrics import Tally, box_area, iou_matrix, match_predictions


def test_iou_by_hand():
    a = np.array([[0, 0, 10, 10]])
    b = np.array([[0, 0, 10, 10], [5, 0, 15, 10], [20, 20, 30, 30]])
    # identical = 1; half overlap = 50 / (100 + 100 - 50) = 1/3; apart = 0
    assert iou_matrix(a, b) == pytest.approx(np.array([[1.0, 1 / 3, 0.0]]))


def test_iou_handles_no_boxes():
    assert iou_matrix(np.zeros((0, 4)), np.array([[0, 0, 1, 1]])).shape == (0, 1)
    assert box_area(np.zeros((0, 4))).shape == (0,)


def test_each_label_is_claimed_once_by_the_best_scoring_prediction():
    gt = np.array([[0, 0, 10, 10]])
    preds = np.array([[0, 0, 10, 10], [1, 0, 11, 10]])  # both overlap the one label
    matched = match_predictions(preds, np.array([0.6, 0.9]), gt, iou_threshold=0.5)
    assert matched.tolist() == [-1, 0]  # the 0.9 one wins, the 0.6 one is a false alarm


def test_no_predictions_or_no_labels():
    box = np.array([[0, 0, 10, 10]])
    assert match_predictions(np.zeros((0, 4)), np.zeros(0), box, 0.5).tolist() == []
    assert match_predictions(box, np.array([0.5]), np.zeros((0, 4)), 0.5).tolist() == [-1]


def _tally_two_images() -> Tally:
    """Image 1: a small person (found, 0.9) and a large boat-sized one (found, 0.8),
    plus a small false alarm (0.7). Image 2: a small person that is missed, and a
    large false alarm (0.3)."""
    tally = Tally()
    tally.add_image(
        pred_boxes=np.array([[0, 0, 20, 20], [100, 100, 200, 200], [400, 400, 410, 410]]),
        pred_scores=np.array([0.9, 0.8, 0.7]),
        gt_boxes=np.array([[0, 0, 20, 20], [100, 100, 200, 200]]),
    )
    tally.add_image(
        pred_boxes=np.array([[0, 0, 300, 300]]),
        pred_scores=np.array([0.3]),
        gt_boxes=np.array([[500, 500, 515, 515]]),
    )
    return tally


def test_counts_and_small_objects():
    tally = _tally_two_images()
    assert (tally.n_images, tally.n_labels, tally.n_small_labels) == (2, 3, 2)

    low = tally.at(0.1)  # keeps all four predictions
    assert low["recall"] == pytest.approx(2 / 3)
    assert low["precision"] == pytest.approx(2 / 4)
    assert low["recall_small"] == pytest.approx(1 / 2)  # one of two small people found
    assert low["precision_small"] == pytest.approx(1 / 2)  # 1 small hit, 1 small false alarm
    assert low["false_alarms_per_image"] == pytest.approx(1.0)

    high = tally.at(0.75)  # keeps only the 0.9 and 0.8 hits
    assert high["precision"] == pytest.approx(1.0)
    assert high["precision_small"] == pytest.approx(1.0)
    assert high["recall"] == pytest.approx(2 / 3)


def test_undefined_values_are_none_not_zero():
    tally = Tally()
    tally.add_image(np.zeros((0, 4)), np.zeros(0), np.zeros((0, 4)))
    result = tally.at(0.5)
    assert result["recall"] is None and result["precision"] is None
    assert tally.ap50() is None


def test_ap50_perfect_and_by_hand():
    perfect = Tally()
    perfect.add_image(np.array([[0, 0, 10, 10]]), np.array([0.9]), np.array([[0, 0, 10, 10]]))
    assert perfect.ap50() == pytest.approx(1.0)

    # Two labels. Ranked predictions: hit, miss, hit.
    # Curve points (recall, precision): (0.5, 1), (0.5, 0.5), (1, 2/3).
    # Envelope: precision 1 up to recall 0.5, then 2/3 up to recall 1 -> 0.5 + 0.5 * 2/3.
    tally = Tally()
    tally.add_image(
        pred_boxes=np.array([[0, 0, 10, 10], [50, 50, 60, 60], [20, 20, 30, 30]]),
        pred_scores=np.array([0.9, 0.8, 0.7]),
        gt_boxes=np.array([[0, 0, 10, 10], [20, 20, 30, 30]]),
    )
    assert tally.ap50() == pytest.approx(0.5 + 0.5 * 2 / 3)


def test_threshold_for_recall_is_the_highest_that_reaches_it():
    tally = _tally_two_images()
    conf, reached = tally.conf_for_recall(0.6)
    assert reached and conf == pytest.approx(0.8)  # recall hits 2/3 once the 0.8 hit is kept
    assert tally.at(conf)["recall"] >= 0.6

    conf, reached = tally.conf_for_recall(0.99)  # impossible: one person is never found
    assert not reached and conf == pytest.approx(0.3)  # falls back to "keep everything"


def test_threshold_for_precision_is_the_lowest_that_keeps_it():
    tally = _tally_two_images()
    conf, reached = tally.conf_for_precision(0.95)
    assert reached and conf == pytest.approx(0.8)  # below 0.8 the false alarm at 0.7 comes in
    assert tally.at(conf)["precision"] >= 0.95

    conf, reached = tally.conf_for_precision(0.6)
    assert reached and conf == pytest.approx(0.7)  # 2 hits + 1 false alarm = 0.667


def test_threshold_for_precision_respects_tied_scores():
    # A hit and a false alarm share the score 0.5: a threshold cannot separate
    # them, so precision at 0.5 is 1/2, not 1.
    tally = Tally()
    tally.add_image(
        pred_boxes=np.array([[0, 0, 10, 10], [50, 50, 60, 60]]),
        pred_scores=np.array([0.5, 0.5]),
        gt_boxes=np.array([[0, 0, 10, 10]]),
    )
    conf, reached = tally.conf_for_precision(0.9)
    assert not reached
    assert tally.at(conf)["precision"] == pytest.approx(0.5)


def test_thresholds_with_no_predictions():
    tally = Tally()
    tally.add_image(np.zeros((0, 4)), np.zeros(0), np.array([[0, 0, 10, 10]]))
    assert tally.conf_for_recall(0.9) == (0.0, False)
    assert tally.conf_for_precision(0.9) == (1.0, False)
    assert tally.ap50() == pytest.approx(0.0)
