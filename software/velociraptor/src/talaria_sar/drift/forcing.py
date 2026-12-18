"""Wind and current for the drift model: constant values or forecast files.

OpenDrift gets its environment from "readers". A reader answers the question
"what is the wind / current at this place and time?". This file builds the
right readers from our ``DriftInputs`` and attaches them to the model.

OpenDrift's names for the four things the Leeway model needs:

    x_wind, y_wind                              wind TOWARDS east / north, m/s
    x_sea_water_velocity, y_sea_water_velocity  current TOWARDS east / north, m/s
"""

from __future__ import annotations

from datetime import UTC, datetime

from talaria_sar.drift.inputs import ConstantCurrent, ConstantWind, DriftInputs, ForecastFile
from talaria_sar.sim.drift import direction_to_vector

WIND_VARIABLES = ["x_wind", "y_wind"]
CURRENT_VARIABLES = ["x_sea_water_velocity", "y_sea_water_velocity"]


def wind_components(wind: ConstantWind) -> tuple[float, float]:
    """Constant wind -> (towards east, towards north) in m/s.

    The wind direction says where it comes FROM, so the air itself moves the
    opposite way: add 180 degrees.
    """
    return direction_to_vector(wind.speed_mps, wind.from_deg + 180.0)


def current_components(current: ConstantCurrent) -> tuple[float, float]:
    """Constant current -> (towards east, towards north) in m/s."""
    return direction_to_vector(current.speed_mps, current.to_deg)


def _open_file_reader(forecast: ForecastFile, needed: list[str], inputs: DriftInputs):
    """Open a forecast file and check it can actually serve this run."""
    from opendrift.readers import reader_netCDF_CF_generic

    try:
        reader = reader_netCDF_CF_generic.Reader(
            forecast.source, standard_name_mapping=dict(forecast.variable_names)
        )
    except Exception as exc:  # OpenDrift raises many different types here
        raise ValueError(f"Could not open forecast file {forecast.source!r}: {exc}") from exc

    missing = [name for name in needed if name not in reader.variables]
    if missing:
        raise ValueError(
            f"Forecast file {forecast.source!r} does not provide {missing}. It provides "
            f"{sorted(reader.variables)}. If the data is there under another name, set "
            "ForecastFile.variable_names to translate it."
        )

    # OpenDrift works in UTC without a timezone label; ours carry one.
    start = inputs.last_known_time_utc.astimezone(UTC).replace(tzinfo=None)
    end = inputs.map_time_utc.astimezone(UTC).replace(tzinfo=None)
    file_start: datetime | None = reader.start_time
    file_end: datetime | None = reader.end_time
    if file_start is not None and file_end is not None and (start < file_start or end > file_end):
        raise ValueError(
            f"Forecast file {forecast.source!r} covers {file_start} to {file_end} UTC, but "
            f"the run needs {start} to {end} UTC."
        )
    return reader


def add_forcing(model, inputs: DriftInputs) -> None:
    """Attach wind and current readers to an OpenDrift model."""
    from opendrift.readers import reader_constant

    # Constant values first. Each reader is limited to the variables it was
    # asked for, so a wind file that happens to contain currents is never used
    # for the current by accident.
    if isinstance(inputs.wind, ConstantWind):
        x_wind, y_wind = wind_components(inputs.wind)
        model.add_reader(reader_constant.Reader({"x_wind": x_wind, "y_wind": y_wind}))
    if isinstance(inputs.current, ConstantCurrent):
        x_cur, y_cur = current_components(inputs.current)
        model.add_reader(
            reader_constant.Reader({"x_sea_water_velocity": x_cur, "y_sea_water_velocity": y_cur})
        )

    wind_file = inputs.wind if isinstance(inputs.wind, ForecastFile) else None
    current_file = inputs.current if isinstance(inputs.current, ForecastFile) else None
    if wind_file is not None and wind_file == current_file:
        # One file holds both: open it once.
        both = WIND_VARIABLES + CURRENT_VARIABLES
        model.add_reader(_open_file_reader(wind_file, both, inputs), variables=both)
        return
    if wind_file is not None:
        reader = _open_file_reader(wind_file, WIND_VARIABLES, inputs)
        model.add_reader(reader, variables=WIND_VARIABLES)
    if current_file is not None:
        reader = _open_file_reader(current_file, CURRENT_VARIABLES, inputs)
        model.add_reader(reader, variables=CURRENT_VARIABLES)
