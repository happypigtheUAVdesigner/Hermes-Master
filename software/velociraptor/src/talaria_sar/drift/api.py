"""The public entry points of the drift package.

Phase 4 (the search planner) needs only this:

    from talaria_sar.drift import DriftInputs, make_probability_grid

    grid = make_probability_grid(inputs)   # -> talaria_sar.datatypes.ProbabilityGrid
"""

from __future__ import annotations

from talaria_sar.datatypes import ProbabilityGrid
from talaria_sar.drift.inputs import DriftInputs
from talaria_sar.drift.model import run_drift


def make_probability_grid(inputs: DriftInputs) -> ProbabilityGrid:
    """Where is the person likely to be at ``inputs.map_time_utc``?

    Runs the Leeway drift model from the last known position and returns one
    probability map for the requested moment.
    """
    return run_drift(inputs).grid_at(-1)


def make_probability_grid_series(inputs: DriftInputs) -> list[ProbabilityGrid]:
    """The same run as a time series: one map every ``inputs.output_step_minutes``.

    The first map is at the last known time, the last one at ``map_time_utc``.
    All maps share the same bounds and cell size, so they can be compared cell
    by cell or shown with a time slider (see ``render_probability_map``).
    """
    return run_drift(inputs).grids()
