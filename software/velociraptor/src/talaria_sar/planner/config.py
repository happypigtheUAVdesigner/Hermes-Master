"""Every number the search planner depends on, in one place.

Lines marked ASSUMPTION are guesses made because there is no flight hardware,
no trained detector and no real sea footage yet. Replace them when real values
exist. The camera and flight defaults deliberately match ``talaria_sar.sim.config``
(a unit test checks that), so the planner and the simulator describe the same drone.
"""

from __future__ import annotations

from dataclasses import dataclass

# How much of the camera strip still "works" at each Beaufort wind force.
# Whitecaps, spray and glare hide a swimmer and give the detector false alarms.
#
# ASSUMPTION: these numbers are a smoothed version of the IAMSAR weather
# correction factors for a person in the water (1.0 up to 15 knots of wind,
# 0.5 for 15-25 knots, 0.25 above 25 knots). The IAMSAR bands are quoted from
# memory and were written for human lookouts, not a camera + neural network.
# Check them against the IAMSAR manual (Volume II) and, better, measure them
# with the real detector on real footage.
SEA_STATE_FACTOR_BY_BEAUFORT: tuple[float, ...] = (
    1.00,  # 0  calm, mirror sea
    1.00,  # 1  light air, ripples
    1.00,  # 2  light breeze, small wavelets, no whitecaps
    0.90,  # 3  gentle breeze, a few whitecaps
    0.70,  # 4  moderate breeze (11-16 kn), frequent whitecaps
    0.50,  # 5  fresh breeze (17-21 kn), many whitecaps, some spray
    0.30,  # 6  strong breeze (22-27 kn), foam crests everywhere
    0.20,  # 7+ near gale. A small quadcopter should not be flying in this at all.
)

# Upper edge of each Beaufort force in metres per second (force 0 ends at 0.5 m/s, ...).
_BEAUFORT_UPPER_MPS: tuple[float, ...] = (0.5, 1.5, 3.3, 5.5, 7.9, 10.7, 13.8, 17.1)


def beaufort_from_wind(wind_speed_mps: float) -> int:
    """Wind speed in metres per second -> Beaufort force (0 to 8; 8 means "8 or more")."""
    if wind_speed_mps < 0:
        raise ValueError("wind speed cannot be negative")
    for force, upper in enumerate(_BEAUFORT_UPPER_MPS):
        if wind_speed_mps < upper:
            return force
    return len(_BEAUFORT_UPPER_MPS)


@dataclass(frozen=True)
class PlannerConfig:
    """Settings for the planner. Make a changed copy with ``dataclasses.replace``."""

    # --- The camera (same as the simulator) ------------------------------------
    image_width_px: int = 1920  # ASSUMPTION: a 1080p camera
    image_height_px: int = 1080
    hfov_deg: float = 73.0  # ASSUMPTION: horizontal field of view, looking straight down

    # --- How the drone flies a search ------------------------------------------
    altitude_m: float = 40.0  # ASSUMPTION: search height above the sea
    speed_mps: float = 10.0  # ASSUMPTION: search ground speed
    # A quadcopter slows down, turns and speeds up again at every corner.
    turn_time_s: float = 3.0  # ASSUMPTION: time lost per waypoint turn

    # --- Endurance --------------------------------------------------------------
    # The drone's REMAINING endurance is passed in with its state (DroneState).
    # This is the part of the battery the planner must never plan to use.
    reserve_s: float = 240.0  # ASSUMPTION: 20 % of a 20-minute flight

    # --- The target and the onboard detector ------------------------------------
    target_length_m: float = 1.1  # ASSUMPTION: visible part of a person in the water
    # Detector recall (chance of flagging the person in one pass when they are in
    # the camera strip) as a function of how many pixels long the person is:
    #     recall = recall_max / (1 + exp(-(pixels - recall_half_px) / recall_slope_px))
    # ASSUMPTION: all three numbers are placeholders until Phase 1 has measured
    # recall against object size for the real onboard model.
    recall_max: float = 0.90  # best recall with plenty of pixels on the person
    recall_half_px: float = 12.0  # pixels on the person at which recall is half of recall_max
    recall_slope_px: float = 3.0  # how sharply recall falls off around that size

    # --- The sea ----------------------------------------------------------------
    sea_state_beaufort: int = 4  # matches the simulator's 6 m/s wind

    # --- Probability of detection ----------------------------------------------
    # How coverage turns into probability of detection (see pod.py):
    #   "exponential"  POD = 1 - exp(-coverage). Koopman's random-search law.
    #                  Conservative: it under-claims, so the system re-searches
    #                  an area rather than writing it off too early.
    #   "inverse_cube" POD = erf(sqrt(pi)/2 x coverage). IAMSAR's ideal-conditions curve.
    detection_curve: str = "exponential"
    track_sample_m: float = 5.0  # step used when painting a track onto the grid

    # --- Pattern sizing ---------------------------------------------------------
    # Track spacing as a multiple of the camera strip width. 1.0 = strips touch
    # edge to edge. Below 1.0 = overlap. Each value gives extra candidates.
    spacing_factors: tuple[float, ...] = (1.0,)
    # How big to make patterns, in standard deviations of each probability blob.
    # A box of +/-1, 1.5 and 2 sigma holds about 47 %, 75 % and 91 % of a
    # bell-shaped blob.
    size_sigmas: tuple[float, ...] = (1.0, 1.5, 2.0)
    sector_rounds: int = 1  # 2 = fly the sector pattern again, rotated by 30 degrees

    # --- Choosing ---------------------------------------------------------------
    # "Most probability per minute" on its own always picks a tiny pass over the
    # single best cell. Tasks shorter than this are only used if nothing longer fits.
    min_task_s: float = 180.0
    # Blobs: the planner outlines the smallest region holding this share of the
    # probability, then treats each separate island as one blob.
    blob_mass_fraction: float = 0.90
    blob_min_mass: float = 0.05  # ignore islands holding less than 5 % of the probability
    max_blobs: int = 3
    blob_smooth_cells: float = 1.0  # blur (in cells) applied before outlining blobs

    def __post_init__(self) -> None:
        if self.detection_curve not in ("exponential", "inverse_cube"):
            raise ValueError(f"unknown detection_curve {self.detection_curve!r}")
        if not 0 <= self.sea_state_beaufort <= 12:
            raise ValueError("sea_state_beaufort must be a Beaufort force from 0 to 12")
        if self.altitude_m <= 0 or self.speed_mps <= 0:
            raise ValueError("altitude_m and speed_mps must be positive")
        if not self.spacing_factors or min(self.spacing_factors) <= 0:
            raise ValueError("spacing_factors needs at least one positive number")
        if not self.size_sigmas or min(self.size_sigmas) <= 0:
            raise ValueError("size_sigmas needs at least one positive number")
