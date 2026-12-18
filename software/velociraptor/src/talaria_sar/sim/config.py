"""Every number the simulated world depends on, in one place.

Lines marked ASSUMPTION are guesses made because there is no hardware or
real-world data yet. Replace them when you have real values.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass
class SimConfig:
    # --- Where the sea area is -------------------------------------------------
    # Open water in the Singapore Strait, east of Changi. Only a reference point
    # for the simulation; nothing here uses real charts, tides or traffic.
    origin_lat_deg: float = 1.2600
    origin_lon_deg: float = 104.1200
    area_size_m: float = 2000.0  # the sea area is a square this wide, centred on the origin
    start_time_utc: datetime = datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC)  # 10:00 Singapore time

    # --- Weather and drift -----------------------------------------------------
    # Wind uses the weather-forecast convention: the direction it blows FROM.
    # Current uses the oceanography convention: the direction it flows TO.
    wind_speed_mps: float = 6.0  # ASSUMPTION: moderate breeze
    wind_from_deg: float = 45.0  # ASSUMPTION: north-east wind
    current_speed_mps: float = 0.3  # ASSUMPTION
    current_to_deg: float = 250.0  # ASSUMPTION
    # A floating person is pushed downwind at a small fraction of the wind speed
    # ("leeway"). ASSUMPTION: 2 % is a placeholder. OpenDrift's Leeway model has
    # measured coefficients per object type and replaces this in the drift phase.
    leeway_fraction: float = 0.02
    drift_jitter_m_per_sqrt_s: float = 0.15  # random wander on top of the steady drift

    # --- The person ------------------------------------------------------------
    last_known_error_m: float = 60.0  # how far the person may start from the reported position
    person_length_m: float = 1.1  # ASSUMPTION: visible part of a person in the water, top-down

    # --- The drone -------------------------------------------------------------
    altitude_m: float = 40.0  # ASSUMPTION
    speed_mps: float = 10.0  # ASSUMPTION
    frame_interval_s: float = 1.0  # one saved frame per second

    # --- The camera ------------------------------------------------------------
    image_width_px: int = 1920  # ASSUMPTION: a 1080p camera
    image_height_px: int = 1080
    hfov_deg: float = 73.0  # ASSUMPTION: horizontal field of view
    camera_tilt_down_deg: float = 90.0  # straight down
    camera_stabilised: bool = True  # on a gimbal
    jpeg_quality: int = 85

    # --- The sea pictures ------------------------------------------------------
    # How many metres of real sea one pixel of a background photo covers.
    # ASSUMPTION: the source photos carry no scale, so this is set to roughly
    # match the camera at 40 m (about 3 cm per pixel).
    texture_gsd_m_per_px: float = 0.03

    # --- The demo search -------------------------------------------------------
    search_width_m: float = 400.0  # east-west size of the demo search box
    search_height_m: float = 300.0  # north-south size
    sweep_width_m: float = 45.0  # spacing between search legs
