"""Bayesian update after an unsuccessful search."""

from __future__ import annotations

import numpy as np
import pytest
from planner_helpers import make_grid

from talaria_sar.datatypes import ProbabilityGrid
from talaria_sar.planner import probability_of_success, update_after_search


def test_worked_example_from_the_docstring():
    # Cells 0.6 and 0.4; the first is searched with POD 0.5.
    grid = make_grid([[0.6, 0.4]])
    after = update_after_search(grid, np.array([[0.5, 0.0]]))
    assert after.to_numpy()[0] == pytest.approx([0.30 / 0.70, 0.40 / 0.70])
    assert probability_of_success(grid, np.array([[0.5, 0.0]])) == pytest.approx(0.30)


def test_hand_calculated_with_probability_outside():
    # 0.5 + 0.3 in the grid, 0.2 outside. Search the first cell with POD 0.8.
    # Survivors: 0.5 x 0.2 = 0.10, 0.30, outside 0.20 -> total 0.60.
    grid = make_grid([[0.5, 0.3]], prob_outside=0.2)
    after = update_after_search(grid, np.array([[0.8, 0.0]]))
    assert after.to_numpy()[0] == pytest.approx([0.10 / 0.60, 0.30 / 0.60])
    assert after.prob_outside == pytest.approx(0.20 / 0.60)


def test_result_is_a_valid_grid_that_adds_up_to_one(fixtures):
    rng = np.random.default_rng(0)
    for grid in fixtures.probability_grids:
        pod = rng.uniform(0.0, 1.0, size=grid.shape)
        after = update_after_search(grid, pod)
        assert isinstance(after, ProbabilityGrid)
        assert after.shape == grid.shape
        assert after.to_numpy().sum() + after.prob_outside == pytest.approx(1.0, abs=1e-9)
        assert after.bounds == grid.bounds and after.cell_size_m == grid.cell_size_m
        # It must survive the same checks as any shared message.
        assert ProbabilityGrid.from_json(after.to_json()).shape == grid.shape


def test_searched_cells_lose_and_unsearched_cells_gain(fixtures):
    grid = fixtures.probability_grids[0]
    before = grid.to_numpy()
    pod = np.zeros(grid.shape)
    pod[: grid.shape[0] // 2, :] = 0.7  # search the southern half only
    after = update_after_search(grid, pod).to_numpy()
    searched = pod > 0
    has_probability = before > 0
    assert np.all(after[searched & has_probability] < before[searched & has_probability])
    assert np.all(after[~searched & has_probability] > before[~searched & has_probability])


def test_unsearched_cells_keep_their_ratios_and_outside_grows(fixtures):
    grid = fixtures.probability_grids[2]  # this one has some probability outside the grid
    assert grid.prob_outside > 0
    before = grid.to_numpy()
    pod = np.zeros(grid.shape)
    pod[10:20, 10:20] = 0.9
    after_grid = update_after_search(grid, pod)
    after = after_grid.to_numpy()
    # Every unsearched cell, and prob_outside, is scaled by the same factor (> 1).
    factor = after_grid.prob_outside / grid.prob_outside
    assert factor > 1.0
    unsearched = (pod == 0) & (before > 0)
    assert after[unsearched] == pytest.approx(before[unsearched] * factor)


def test_no_search_changes_nothing(fixtures):
    grid = fixtures.probability_grids[1]
    after = update_after_search(grid, np.zeros(grid.shape))
    assert after.to_numpy() == pytest.approx(grid.to_numpy())
    assert after.prob_outside == pytest.approx(grid.prob_outside)
    assert after.timestamp_utc == grid.timestamp_utc


def test_input_grid_is_not_modified(fixtures):
    grid = fixtures.probability_grids[0]
    snapshot = grid.to_numpy().copy()
    update_after_search(grid, np.full(grid.shape, 0.5))
    assert np.array_equal(grid.to_numpy(), snapshot)


def test_probability_of_success_is_what_the_update_removes(fixtures):
    grid = fixtures.probability_grids[0]
    rng = np.random.default_rng(1)
    pod = rng.uniform(0.0, 1.0, size=grid.shape)
    pos = probability_of_success(grid, pod)
    survived = (grid.to_numpy() * (1.0 - pod)).sum() + grid.prob_outside
    assert pos == pytest.approx(1.0 - survived, abs=1e-9)
    assert 0.0 < pos < 1.0


def test_two_searches_combine_like_one_search_with_both_pods(fixtures):
    # Updating twice must equal updating once with POD = 1 - (1-a)(1-b).
    grid = fixtures.probability_grids[0]
    rng = np.random.default_rng(2)
    a = rng.uniform(0.0, 0.9, size=grid.shape)
    b = rng.uniform(0.0, 0.9, size=grid.shape)
    one_by_one = update_after_search(update_after_search(grid, a), b)
    together = update_after_search(grid, 1.0 - (1.0 - a) * (1.0 - b))
    assert one_by_one.to_numpy() == pytest.approx(together.to_numpy(), abs=1e-12)


def test_bad_pod_maps_are_rejected():
    grid = make_grid([[0.6, 0.4]])
    with pytest.raises(ValueError, match="shape"):
        update_after_search(grid, np.zeros((2, 2)))
    with pytest.raises(ValueError, match="between 0 and 1"):
        update_after_search(grid, np.array([[1.2, 0.0]]))
    with pytest.raises(ValueError, match="between 0 and 1"):
        update_after_search(grid, np.array([[-0.1, 0.0]]))


def test_removing_all_probability_is_an_error():
    grid = make_grid([[0.6, 0.4]])
    with pytest.raises(ValueError, match="removed all probability"):
        update_after_search(grid, np.ones((1, 2)))
