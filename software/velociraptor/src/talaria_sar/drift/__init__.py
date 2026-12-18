"""Drift and probability map (Phase 3). See README.md in this folder.

    from talaria_sar.drift import (
        DriftInputs, PointDatum, ConstantWind, ConstantCurrent, LeewayCategory,
        make_probability_grid,
    )

Importing this package is fast and works even without OpenDrift installed.
OpenDrift itself is only loaded when a drift run actually starts.
"""

from talaria_sar.drift.api import make_probability_grid, make_probability_grid_series
from talaria_sar.drift.categories import CATEGORIES, CategoryInfo, LeewayCategory
from talaria_sar.drift.grid import (
    bin_particles,
    cell_centres,
    containment_area_km2,
    fit_bounds,
    grid_shape,
    most_likely_cell,
)
from talaria_sar.drift.inputs import (
    AreaDatum,
    ConstantCurrent,
    ConstantWind,
    DriftInputs,
    ForecastFile,
    LineDatum,
    PointDatum,
)
from talaria_sar.drift.map import render_probability_map
from talaria_sar.drift.model import DriftResult, run_drift

__all__ = [
    "CATEGORIES",
    "AreaDatum",
    "CategoryInfo",
    "ConstantCurrent",
    "ConstantWind",
    "DriftInputs",
    "DriftResult",
    "ForecastFile",
    "LeewayCategory",
    "LineDatum",
    "PointDatum",
    "bin_particles",
    "cell_centres",
    "containment_area_km2",
    "fit_bounds",
    "grid_shape",
    "make_probability_grid",
    "make_probability_grid_series",
    "most_likely_cell",
    "render_probability_map",
    "run_drift",
]
