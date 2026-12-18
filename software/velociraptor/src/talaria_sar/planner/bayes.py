"""Bayesian update of the probability map after an unsuccessful search.

"We looked there and did not see them" is evidence. For every cell:

    P_new = P_old x (1 - POD)          then divide everything by the new total

A cell searched thoroughly (POD near 1) loses almost all its probability. Cells
that were not searched (POD = 0) keep theirs, and after dividing by the total
they GAIN: the probability taken out of the searched cells is shared among
everywhere the person could still be.

``prob_outside`` (the chance the person has left the grid) is treated as one
more unsearched cell, so it grows too. If it becomes large, the grid is in the
wrong place and Phase 3 should make a bigger or shifted one.

WORKED EXAMPLE (used in the unit tests). Two cells with probabilities 0.6 and
0.4. The first is searched with POD 0.5 and nothing is found:

    unnormalised: 0.6 x 0.5 = 0.30   and   0.4 x 1.0 = 0.40      total 0.70
    after:        0.30 / 0.70 = 0.429     0.40 / 0.70 = 0.571

The chance that search would have found the person ("probability of success")
was 0.6 x 0.5 = 0.30, which is exactly what was removed before renormalising.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np

from talaria_sar.datatypes import ProbabilityGrid


def _check_pod(grid: ProbabilityGrid, pod: np.ndarray) -> np.ndarray:
    pod = np.asarray(pod, dtype=float)
    if pod.shape != grid.shape:
        raise ValueError(f"POD map has shape {pod.shape} but the grid has shape {grid.shape}")
    if np.any(pod < 0.0) or np.any(pod > 1.0):
        raise ValueError("POD values must be between 0 and 1")
    return pod


def probability_of_success(grid: ProbabilityGrid, pod: np.ndarray) -> float:
    """Chance that a search with this POD map finds the person: sum of P x POD."""
    pod = _check_pod(grid, pod)
    return float((grid.to_numpy() * pod).sum())


def update_after_search(
    grid: ProbabilityGrid,
    pod: np.ndarray,
    timestamp_utc: datetime | None = None,
) -> ProbabilityGrid:
    """The new probability map after searching with ``pod`` and finding nothing.

    ``pod`` has the same shape as the grid (row 0 = south, column 0 = west).
    Returns a new ``ProbabilityGrid``; the input is not changed.
    ``timestamp_utc`` defaults to the old grid's time (this update does not
    move the person: drifting the map forward is Phase 3's job).
    """
    pod = _check_pod(grid, pod)
    survived = grid.to_numpy() * (1.0 - pod)  # P_old x (1 - POD)
    total = float(survived.sum()) + grid.prob_outside
    if total <= 0.0:
        # Only possible if every cell with probability was searched with POD = 1
        # and prob_outside is 0: the map says the person cannot be anywhere.
        raise ValueError(
            "the search removed all probability from the map; "
            "the POD model or the grid must be wrong"
        )
    new_cells = survived / total
    # Tiny rounding errors must not push prob_outside outside [0, 1].
    new_outside = min(1.0, max(0.0, 1.0 - float(new_cells.sum())))
    return ProbabilityGrid(
        timestamp_utc=grid.timestamp_utc if timestamp_utc is None else timestamp_utc,
        bounds=grid.bounds,
        cell_size_m=grid.cell_size_m,
        probabilities=new_cells.tolist(),
        prob_outside=new_outside,
    )
