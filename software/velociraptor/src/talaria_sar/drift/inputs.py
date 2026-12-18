"""Everything the drift model needs to know, in one object: ``DriftInputs``.

These types belong to the drift package. They are NOT part of the frozen shared
schemas in ``talaria_sar.datatypes``: only the OUTPUT (``ProbabilityGrid``) is
shared. Like the shared types they are Pydantic models, so they check their
values and can be written to / read from JSON with ``.to_json()`` /
``.from_json()``.

CONVENTIONS (same as the rest of the project):
* Wind direction is where the wind blows FROM (weather-forecast style).
* Current direction is where the water flows TO (oceanography style).
* Compass degrees: 0 = north, 90 = east.
* Times are UTC and must carry a timezone.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, field_validator, model_validator

from talaria_sar.datatypes import GeoBounds
from talaria_sar.datatypes.common import Latitude, Longitude, SarModel
from talaria_sar.drift.categories import LeewayCategory

# ---------------------------------------------------------------------------
# Where the person was last known to be (the "datum" in SAR language)
# ---------------------------------------------------------------------------


class PointDatum(SarModel):
    """A single reported position, e.g. a GPS fix from a phone or a MAYDAY call."""

    kind: Literal["point"] = "point"
    lat_deg: Latitude
    lon_deg: Longitude
    radius_m: float = Field(
        default=100.0,
        ge=0,
        description=(
            "How uncertain the position is. Particles start in a bell-shaped cloud "
            "around the point; this is its 1-sigma radius (about 39 % of particles "
            "start inside it, 86 % inside twice it)."
        ),
    )


class LineDatum(SarModel):
    """Somewhere along a straight track, e.g. 'fell off the ferry between A and B'."""

    kind: Literal["line"] = "line"
    start_lat_deg: Latitude
    start_lon_deg: Longitude
    end_lat_deg: Latitude
    end_lon_deg: Longitude
    radius_m: float = Field(
        default=100.0, ge=0, description="1-sigma sideways uncertainty of the track, metres"
    )


class AreaDatum(SarModel):
    """Somewhere inside a polygon, e.g. 'was fishing in this bay'."""

    kind: Literal["area"] = "area"
    corners: list[tuple[Latitude, Longitude]] = Field(
        min_length=3, description="Polygon corners as (lat, lon), in order around the edge"
    )


Datum = Annotated[PointDatum | LineDatum | AreaDatum, Field(discriminator="kind")]

# ---------------------------------------------------------------------------
# Wind and current ("forcing": the things that push the object)
# ---------------------------------------------------------------------------


class ConstantWind(SarModel):
    """The same wind everywhere and for the whole run. For tests and quick looks."""

    kind: Literal["constant"] = "constant"
    speed_mps: float = Field(ge=0, description="Wind speed 10 m above the sea, m/s")
    from_deg: float = Field(description="Direction the wind blows FROM (0 = from the north)")


class ConstantCurrent(SarModel):
    """The same surface current everywhere and for the whole run."""

    kind: Literal["constant"] = "constant"
    speed_mps: float = Field(ge=0, description="Surface current speed, m/s")
    to_deg: float = Field(description="Direction the water flows TO (90 = towards the east)")


class ForecastFile(SarModel):
    """Wind or current read from a forecast file (NetCDF) or an OPeNDAP URL.

    The file must cover the search area and the whole time span of the run.
    Files that follow the CF naming convention (Copernicus Marine does) are
    understood automatically. If a file uses its own variable names (NOAA GFS
    does), give ``variable_names`` to translate them.
    """

    kind: Literal["file"] = "file"
    source: str = Field(min_length=1, description="Path to a .nc file, a glob, or an OPeNDAP URL")
    variable_names: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Translate file variable names to the names OpenDrift uses: x_wind, y_wind "
            "(wind towards east / north) and x_sea_water_velocity, y_sea_water_velocity "
            "(current towards east / north). Example for GFS: "
            '{"ugrd10m": "x_wind", "vgrd10m": "y_wind"}'
        ),
    )


Wind = Annotated[ConstantWind | ForecastFile, Field(discriminator="kind")]
Current = Annotated[ConstantCurrent | ForecastFile, Field(discriminator="kind")]

# ---------------------------------------------------------------------------
# The full request
# ---------------------------------------------------------------------------


class DriftInputs(SarModel):
    """One drift prediction request. Pass it to ``make_probability_grid``."""

    # --- What happened ---------------------------------------------------------
    datum: Datum = Field(description="Where the person was last known to be")
    last_known_time_utc: AwareDatetime = Field(description="When they were there (UTC)")
    map_time_utc: AwareDatetime = Field(
        description="The moment the probability map should describe (UTC). Must be later."
    )
    object_category: LeewayCategory | str = Field(
        default=LeewayCategory.PERSON_UNKNOWN,
        description=(
            "What is drifting. A LeewayCategory, or any OpenDrift object key such as "
            "'LIFE-RAFT-DB-14' (see drift/README.md)."
        ),
    )

    # --- What pushes it --------------------------------------------------------
    wind: Wind
    current: Current
    wind_uncertainty_mps: float = Field(
        default=0.0,
        ge=0,
        description=(
            "Random error added to the wind each time step (standard deviation, m/s), "
            "for when you do not trust the forecast. 0 = trust it fully."
        ),
    )
    current_uncertainty_mps: float = Field(
        default=0.0,
        ge=0,
        description="The same for the current. Forecast currents are often 0.1-0.3 m/s off.",
    )

    # --- How to run the model --------------------------------------------------
    n_particles: int = Field(
        default=5000,
        ge=10,
        le=200_000,
        description="How many simulated copies of the person. More = smoother map, slower.",
    )
    seed: int | None = Field(
        default=0,
        ge=0,
        description="Random seed. The same seed gives the same map. None = different every run.",
    )
    time_step_minutes: float = Field(
        default=10.0, gt=0, le=60, description="Longest step the model takes internally"
    )
    output_step_minutes: float = Field(
        default=30.0, gt=0, description="Spacing of the maps in a time series (the slider steps)"
    )
    use_landmask: bool = Field(
        default=True,
        description=(
            "True = particles stop when they reach land (OpenDrift's built-in world "
            "coastline). False = pretend there is no land (used in tests)."
        ),
    )

    # --- How to draw the grid --------------------------------------------------
    cell_size_m: float = Field(default=50.0, gt=0, description="Side of one grid cell, metres")
    bounds: GeoBounds | None = Field(
        default=None,
        description=(
            "The area the grid covers. None = fitted automatically around everywhere "
            "the particles go. If given, particles outside count as prob_outside."
        ),
    )
    smoothing_sigma_cells: float | Literal["auto"] = Field(
        default="auto",
        description=(
            "Blur applied after counting particles. A finite number of particles gives "
            "a speckled map; blurring removes the speckle. 'auto' picks the amount from "
            "how spread out the cloud is (more spread = more blur). A number is a fixed "
            "blur in cells. 0 = raw particle counts."
        ),
    )
    max_cells_per_side: int = Field(
        default=600,
        ge=1,
        description="Safety limit so a long run with small cells cannot build a giant grid",
    )

    @field_validator("object_category", mode="before")
    @classmethod
    def _friendly_name_to_category(cls, value: object) -> object:
        """Text that matches a friendly name (e.g. from JSON) becomes the LeewayCategory."""
        if isinstance(value, str) and not isinstance(value, LeewayCategory):
            try:
                return LeewayCategory(value)
            except ValueError:
                return value  # not one of ours: treat it as a raw OpenDrift key
        return value

    @field_validator("smoothing_sigma_cells")
    @classmethod
    def _smoothing_not_negative(cls, value: float | str) -> float | str:
        if not isinstance(value, str) and value < 0:
            raise ValueError("smoothing_sigma_cells cannot be negative")
        return value

    @model_validator(mode="after")
    def _check_times(self) -> DriftInputs:
        if self.map_time_utc <= self.last_known_time_utc:
            raise ValueError("map_time_utc must be later than last_known_time_utc")
        return self

    @property
    def duration_s(self) -> float:
        """How long the object drifts for, in seconds."""
        return (self.map_time_utc - self.last_known_time_utc).total_seconds()
