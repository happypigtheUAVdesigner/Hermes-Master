"""Run OpenDrift's Leeway model and keep the particle cloud.

HOW THE MODEL WORKS, in one paragraph. We do not know exactly where the person
was, or exactly how this particular person drifts. So we simulate thousands of
"possible persons" (particles). Each starts at a slightly different place and
gets slightly different leeway coefficients, drawn from the scatter seen in the
real experiments. Every time step each particle moves with the current, plus
its own wind push: mostly downwind, and a little to the left or right (objects
do not drift exactly downwind, and occasionally flip sides, which OpenDrift
calls jibing). Where the particles end up thick, the person is likely to be.

``run_drift`` returns a ``DriftResult``: the positions of every particle at
every time step. ``make_probability_grid`` (in api.py) is a thin wrapper that
bins those positions into a grid.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import numpy as np

from talaria_sar.datatypes import GeoBounds, ProbabilityGrid
from talaria_sar.drift.categories import opendrift_key
from talaria_sar.drift.forcing import add_forcing
from talaria_sar.drift.grid import auto_smoothing_sigma_cells, bin_particles, fit_bounds
from talaria_sar.drift.inputs import AreaDatum, DriftInputs, LineDatum, PointDatum

INSTALL_HINT = (
    "OpenDrift is not installed in this environment. Install the phase 3 packages with:\n"
    "    uv pip install -r requirements/phase-3.txt"
)


@dataclass(frozen=True)
class DriftResult:
    """Where every particle is at every time step.

    Arrays are indexed ``[particle, time]``. A particle that reaches land stays
    at the spot where it stranded (a person washed ashore is still there).

    ``weights`` holds one number per particle: how much of the total
    probability it carries. They start equal. The search planner can lower the
    weight of particles in an area that was searched without finding anyone
    (Bayes' rule) and call ``with_weights``; every later map then reflects that
    search automatically, because the particles keep drifting.
    """

    inputs: DriftInputs
    times_utc: list[datetime]  # one per time step, first = last known time
    lat_deg: np.ndarray  # shape (n_particles, n_times)
    lon_deg: np.ndarray  # shape (n_particles, n_times)
    stranded: np.ndarray  # bool, shape (n_particles, n_times): True once on land
    weights: np.ndarray  # shape (n_particles,), adds up to 1
    object_key: str  # OpenDrift's key for the object type, e.g. "PIW-1"
    object_description: str  # OpenDrift's own description of that type

    @property
    def n_particles(self) -> int:
        return self.lat_deg.shape[0]

    @property
    def n_times(self) -> int:
        return self.lat_deg.shape[1]

    def with_weights(self, weights: np.ndarray) -> DriftResult:
        """A copy of this result with new particle weights (rescaled to add up to 1)."""
        w = np.asarray(weights, dtype=float)
        if w.shape != (self.n_particles,):
            raise ValueError(f"need {self.n_particles} weights, one per particle")
        if np.any(w < 0) or w.sum() <= 0:
            raise ValueError("weights must be non-negative and not all zero")
        return replace(self, weights=w / w.sum())

    def bounds(self) -> GeoBounds:
        """The grid area: the one asked for in the inputs, or fitted to the whole run.

        The fitted box covers the particles at ALL time steps, so every map in
        a time series shares the same grid and cells line up from one step to
        the next.
        """
        if self.inputs.bounds is not None:
            return self.inputs.bounds
        # Leave room for the blur so it does not leak probability off the edge.
        cell = self.inputs.cell_size_m
        sigma = self.inputs.smoothing_sigma_cells
        if sigma == "auto":
            # The blur depends on the cloud, so take the widest of the first and last steps.
            sigma = max(
                max(
                    auto_smoothing_sigma_cells(
                        self.lat_deg[:, i], self.lon_deg[:, i], self.weights, cell
                    )
                )
                for i in (0, -1)
            )
        margin = max(4, math.ceil(4 * sigma))
        return fit_bounds(
            self.lat_deg,
            self.lon_deg,
            self.inputs.cell_size_m,
            margin_cells=margin,
            max_cells_per_side=self.inputs.max_cells_per_side,
        )

    def grid_at(self, index: int = -1, bounds: GeoBounds | None = None) -> ProbabilityGrid:
        """The probability map at one time step (default: the last one)."""
        return bin_particles(
            self.lat_deg[:, index],
            self.lon_deg[:, index],
            bounds=bounds or self.bounds(),
            cell_size_m=self.inputs.cell_size_m,
            timestamp_utc=self.times_utc[index],
            weights=self.weights,
            smoothing_sigma_cells=self.inputs.smoothing_sigma_cells,
        )

    def series_indices(self) -> list[int]:
        """Which time steps to show in a series: one every ``output_step_minutes``.

        Always includes the first and the last step. The model's own steps are
        used as they are (no interpolation), so a slider step can be a few
        minutes off the nominal spacing; each map carries its true timestamp.
        """
        start = self.times_utc[0]
        elapsed = np.array([(t - start).total_seconds() for t in self.times_utc])
        step_s = self.inputs.output_step_minutes * 60.0
        wanted = np.arange(0.0, elapsed[-1] + step_s / 2.0, step_s)
        indices = {int(np.argmin(np.abs(elapsed - target))) for target in wanted}
        indices.update({0, self.n_times - 1})
        return sorted(indices)

    def grids(self) -> list[ProbabilityGrid]:
        """One map per output step, all on the same grid."""
        bounds = self.bounds()
        return [self.grid_at(i, bounds=bounds) for i in self.series_indices()]

    def mean_track(self) -> list[tuple[float, float]]:
        """(lat, lon) of the weighted average position at each series step."""
        return [
            (
                float(np.sum(self.weights * self.lat_deg[:, i])),
                float(np.sum(self.weights * self.lon_deg[:, i])),
            )
            for i in self.series_indices()
        ]


# ---------------------------------------------------------------------------
# Running OpenDrift
# ---------------------------------------------------------------------------


def _naive_utc(moment: datetime) -> datetime:
    """OpenDrift wants UTC times WITHOUT a timezone label."""
    return moment.astimezone(UTC).replace(tzinfo=None)


def _seed_particles(model, inputs: DriftInputs, object_number: int) -> None:
    """Place the particles at the last known position / line / area."""
    start = _naive_utc(inputs.last_known_time_utc)
    datum = inputs.datum
    if isinstance(datum, PointDatum):
        model.seed_elements(
            lon=datum.lon_deg,
            lat=datum.lat_deg,
            radius=datum.radius_m,
            number=inputs.n_particles,
            time=start,
            object_type=object_number,
        )
    elif isinstance(datum, LineDatum):
        # "Cone" is OpenDrift's name for seeding along a line between two points.
        model.seed_cone(
            lon=[datum.start_lon_deg, datum.end_lon_deg],
            lat=[datum.start_lat_deg, datum.end_lat_deg],
            radius=[datum.radius_m, datum.radius_m],
            number=inputs.n_particles,
            time=[start, start],
            object_type=object_number,
        )
    elif isinstance(datum, AreaDatum):
        model.seed_within_polygon(
            lons=[lon for _lat, lon in datum.corners],
            lats=[lat for lat, _lon in datum.corners],
            number=inputs.n_particles,
            time=start,
            object_type=object_number,
        )
    else:  # pragma: no cover - the DriftInputs type makes this impossible
        raise TypeError(f"unknown datum type: {type(datum).__name__}")


def _forward_fill(values: np.ndarray) -> np.ndarray:
    """Replace each NaN with the last real value before it, along the time axis.

    OpenDrift stops updating a particle once it strands and writes NaN from
    then on. We want it to stay where it stopped.
    """
    known = np.isfinite(values)
    # For every slot: the column index of the most recent real value.
    last_known = np.where(known, np.arange(values.shape[1]), 0)
    np.maximum.accumulate(last_known, axis=1, out=last_known)
    return np.take_along_axis(values, last_known, axis=1)


def run_drift(inputs: DriftInputs, loglevel: int = 50) -> DriftResult:
    """Simulate the drift and return the whole particle cloud over time.

    ``loglevel`` is OpenDrift's chattiness: 50 = silent, 20 = progress
    messages, 0 = everything (useful when a forecast file misbehaves).
    """
    try:
        from opendrift.models.leeway import Leeway  # slow import (several seconds)
    except ImportError as exc:
        raise ImportError(INSTALL_HINT) from exc

    # OpenDrift draws its random numbers from numpy's global generator, and
    # re-seeds that generator itself when a model is created (seed=None means
    # "different every run"). Remember the old state and put it back
    # afterwards, so we do not disturb anyone else's random numbers.
    saved_random_state = np.random.get_state()
    try:
        model = Leeway(seed=inputs.seed, loglevel=loglevel)

        # Look the object type up by its key, not its number: keys are stable
        # between OpenDrift versions, row numbers might not be.
        key = opendrift_key(inputs.object_category)
        numbers = {props["OBJKEY"]: number for number, props in model.leewayprop.items()}
        if key not in numbers:
            raise ValueError(
                f"Unknown object category {inputs.object_category!r}. Use a LeewayCategory "
                "or an OpenDrift key such as 'PIW-1' (list them with "
                "`uv run python -m talaria_sar.drift.demo --list-categories`)."
            )
        object_number = numbers[key]

        add_forcing(model, inputs)
        if not inputs.use_landmask:
            model.set_config("general:use_auto_landmask", False)
            model.set_config("environment:constant:land_binary_mask", 0)
        model.set_config("drift:wind_uncertainty", inputs.wind_uncertainty_mps)
        model.set_config("drift:current_uncertainty", inputs.current_uncertainty_mps)

        _seed_particles(model, inputs, object_number)

        # Split the run into equal steps no longer than time_step_minutes, so
        # the last step lands exactly on map_time_utc.
        n_steps = max(1, math.ceil(inputs.duration_s / (inputs.time_step_minutes * 60.0)))
        step = timedelta(seconds=inputs.duration_s) / n_steps
        model.run(
            time_step=step,
            time_step_output=step,
            steps=n_steps,
            export_variables=["lon", "lat", "status"],
        )
    finally:
        np.random.set_state(saved_random_state)

    result = model.result  # an xarray Dataset with dimensions (trajectory, time)
    lon = _forward_fill(result["lon"].values.astype(float))
    lat = _forward_fill(result["lat"].values.astype(float))
    status = _forward_fill(result["status"].values.astype(float))
    # OpenDrift numbers its status values as they first occur, so "stranded"
    # only exists in the list if at least one particle reached land.
    categories = list(model.status_categories)
    stranded_code = categories.index("stranded") if "stranded" in categories else -1

    # Stamp the times from our own inputs rather than OpenDrift's clock, so the
    # last map is at exactly map_time_utc.
    n_times = lon.shape[1]
    times = [inputs.last_known_time_utc + step * i for i in range(n_times - 1)]
    times.append(inputs.map_time_utc)

    return DriftResult(
        inputs=inputs,
        times_utc=times,
        lat_deg=lat,
        lon_deg=lon,
        stranded=status == stranded_code,
        weights=np.full(lon.shape[0], 1.0 / lon.shape[0]),
        object_key=key,
        object_description=model.leewayprop[object_number]["Description"].lstrip(">"),
    )
