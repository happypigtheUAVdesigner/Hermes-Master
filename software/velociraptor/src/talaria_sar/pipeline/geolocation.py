"""Geolocation: turn a pixel box in a frame into a lat/lon, with an error estimate.

The position itself comes from ``talaria_sar.geo`` (Phase 0): shoot a ray from
the camera through the pixel and see where it meets the sea.

    drone (lat, lon, alt, roll, pitch, yaw) + camera + pixel  ->  lat, lon

THE FLAT-SEA ASSUMPTION AND ITS ERROR
The maths assumes the sea is a flat plane exactly ``alt_m`` below the drone,
the lens is a perfect pinhole, and the drone's position and attitude are known
exactly. None of that is true on real hardware, so every position also gets a
rough 1-sigma error in metres (``est_position_error_m`` on the Candidate).

The error is built from independent sources, each nudged by its own 1-sigma
amount to see how far the answer moves. The pieces are then combined with
root-sum-of-squares (square, add, square-root: the usual way to combine
independent errors):

    source        what it is                          how it grows
    ------        ----------                          ------------
    gps           drone position error                constant
    altitude      height error (barometer drift)      with distance from below the drone
    sea_height    waves/swell/tide vs "flat at 0"     with distance from below the drone
    pointing      camera tilt error (gimbal/attitude) with altitude (worse when tilted)
    yaw           compass error                       with distance from below the drone
    timing        pose and photo not taken together   with ground speed
    pixel         box centre is not the person centre with altitude and box size

Directly below the drone only gps, pointing, timing and pixel matter. Towards
the edge of the picture altitude and yaw errors take over.

EVERY SIGMA IN ``GeoErrorModel`` IS AN ASSUMPTION. There is no flight hardware
yet. Replace them with measured values (GPS logs, gimbal spec, a calibration
flight over a buoy at a surveyed position).

NOT MODELLED: lens distortion (needs camera calibration), rolling shutter, and
the fact that errors in successive frames are correlated.

Run ``uv run python -m talaria_sar.pipeline.geolocation`` for an error table.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from talaria_sar.datatypes import CameraIntrinsics, CameraMount, FramePacket, PixelBox
from talaria_sar.geo import LocalFrame, packet_camera_to_ned, pixel_to_ground


@dataclass
class GeoErrorModel:
    """1-sigma size of each error source. ALL ASSUMPTIONS until real hardware exists."""

    gps_horizontal_m: float = 2.5  # ASSUMPTION: ordinary GPS
    altitude_m: float = 3.0  # ASSUMPTION: barometer drift over a flight
    sea_height_m: float = 0.5  # ASSUMPTION: waves and swell around the "flat" level
    pointing_deg: float = 1.0  # ASSUMPTION: gimbal / attitude error, per tilt axis
    yaw_deg: float = 3.0  # ASSUMPTION: compass error
    timing_s: float = 0.05  # ASSUMPTION: gap between the pose reading and the shutter
    # ASSUMPTION: used for the timing error only when a FramePacket carries no
    # velocity (schema 1.1 made vel_north_mps / vel_east_mps optional fields).
    ground_speed_mps: float = 10.0
    # The detector's box is not perfectly centred on the person. Assume the
    # centre is off by this fraction of the box size.
    box_centre_fraction: float = 0.25


@dataclass(frozen=True)
class GeoFix:
    """Where a detection is on the sea, and how sure we are."""

    lat_deg: float
    lon_deg: float
    #: Rough 1-sigma error, metres. None if it could not be worked out
    #: (the ray grazes the horizon, where a tiny tilt error moves it by km).
    error_m: float | None
    north_m: float  # metres north of the point directly below the drone
    east_m: float  # metres east of it
    off_nadir_deg: float  # angle between "straight down" and the ray to the target
    #: Each error source's own contribution in metres (for the error table).
    error_terms: dict[str, float] = field(default_factory=dict)


# Small rotation matrices (angle in radians), used to nudge the camera direction.
def _rot_x(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _rot_y(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _ground_speed_mps(packet: FramePacket, errors: GeoErrorModel) -> float:
    """The drone's speed over the sea: measured if the frame carries it, else assumed.

    Schema 1.1 added optional velocity to ``FramePacket``. Frames from older
    sources have none, and then the fixed ``errors.ground_speed_mps`` is used.
    """
    if packet.vel_north_mps is None or packet.vel_east_mps is None:
        return errors.ground_speed_mps
    return math.hypot(packet.vel_north_mps, packet.vel_east_mps)


def geolocate_pixel(
    packet: FramePacket,
    u: float,
    v: float,
    box_size_px: tuple[float, float] = (0.0, 0.0),
    errors: GeoErrorModel | None = None,
) -> GeoFix | None:
    """Locate the sea point shown at pixel (u, v) of a frame.

    Returns None if that pixel looks at or above the horizon (no sea there).
    ``box_size_px`` is the (width, height) of the detection box, used only for
    the "pixel" error term.
    """
    errors = errors or GeoErrorModel()
    camera = packet.camera
    camera_to_ned = packet_camera_to_ned(packet)

    def hit(rotation: np.ndarray, alt_m: float, uu: float, vv: float) -> np.ndarray:
        """(north, east) in metres where the ray meets the sea. NaN if it misses."""
        north, east = pixel_to_ground(uu, vv, camera, rotation, alt_m)
        return np.array([float(north), float(east)])

    here = hit(camera_to_ned, packet.alt_m, u, v)
    if np.isnan(here).any():
        return None

    def moved(rotation: np.ndarray, alt_m: float, uu: float, vv: float) -> float:
        """How many metres the answer shifts when one input is nudged."""
        return float(np.linalg.norm(hit(rotation, alt_m, uu, vv) - here))

    alt = packet.alt_m
    tilt = math.radians(errors.pointing_deg)
    terms = {
        "gps": errors.gps_horizontal_m,
        "altitude": moved(camera_to_ned, alt + errors.altitude_m, u, v),
        "sea_height": moved(camera_to_ned, alt + errors.sea_height_m, u, v),
        # Tilt error about the camera's two sideways axes, combined.
        "pointing": math.hypot(
            moved(camera_to_ned @ _rot_x(tilt), alt, u, v),
            moved(camera_to_ned @ _rot_y(tilt), alt, u, v),
        ),
        # A compass error spins everything about the vertical ("down") axis.
        "yaw": moved(_rot_z(math.radians(errors.yaw_deg)) @ camera_to_ned, alt, u, v),
        "timing": _ground_speed_mps(packet, errors) * errors.timing_s,
        "pixel": math.hypot(
            moved(camera_to_ned, alt, u + errors.box_centre_fraction * box_size_px[0], v),
            moved(camera_to_ned, alt, u, v + errors.box_centre_fraction * box_size_px[1]),
        ),
    }
    total = math.sqrt(sum(t * t for t in terms.values()))
    error_m = None if math.isnan(total) else total

    lat, lon = LocalFrame(packet.lat_deg, packet.lon_deg).to_latlon(float(here[1]), float(here[0]))
    return GeoFix(
        lat_deg=lat,
        lon_deg=lon,
        error_m=error_m,
        north_m=float(here[0]),
        east_m=float(here[1]),
        off_nadir_deg=math.degrees(math.atan2(float(np.linalg.norm(here)), alt)),
        error_terms=terms,
    )


def geolocate_box(
    packet: FramePacket, box: PixelBox, errors: GeoErrorModel | None = None
) -> GeoFix | None:
    """Locate a detection box. Uses the centre of the box.

    The centre is right for a person floating flat, seen from above. For a
    strongly tilted camera the waterline (bottom of the box) would be a better
    point; that is not handled here.
    """
    u, v = box.center
    return geolocate_pixel(packet, u, v, (box.width, box.height), errors)


# ---------------------------------------------------------------------------
# Error table (run this file to print it)
# ---------------------------------------------------------------------------


def error_table(
    altitudes_m: tuple[float, ...] = (20.0, 40.0, 80.0, 120.0),
    errors: GeoErrorModel | None = None,
) -> str:
    """A text table of the estimated error at a few altitudes and image positions.

    Uses the simulator's assumed camera (1920x1080, 73 degree field of view,
    straight down) and a 30 px detection box.
    """
    from datetime import UTC, datetime

    camera = CameraIntrinsics.from_hfov(1920, 1080, 73.0)
    spots = {
        "centre": (camera.cx_px, camera.cy_px),
        "side edge": (camera.width_px - 1.0, camera.cy_px),
        "corner": (camera.width_px - 1.0, camera.height_px - 1.0),
    }
    lines = [
        "| altitude | where in image | off-nadir | total error | biggest sources |",
        "|---|---|---|---|---|",
    ]
    for alt in altitudes_m:
        packet = FramePacket(
            frame_id="table",
            timestamp_utc=datetime(2026, 1, 1, tzinfo=UTC),
            image_jpeg=b"",
            lat_deg=1.26,
            lon_deg=104.12,
            alt_m=alt,
            roll_deg=0.0,
            pitch_deg=0.0,
            yaw_deg=0.0,
            camera=camera,
            mount=CameraMount(),
        )
        for label, (u, v) in spots.items():
            fix = geolocate_pixel(packet, u, v, (30.0, 30.0), errors)
            top = sorted(fix.error_terms.items(), key=lambda kv: kv[1], reverse=True)[:3]
            sources = ", ".join(f"{name} {value:.1f} m" for name, value in top)
            lines.append(
                f"| {alt:.0f} m | {label} | {fix.off_nadir_deg:.0f} deg "
                f"| {fix.error_m:.1f} m | {sources} |"
            )
    return "\n".join(lines)


if __name__ == "__main__":
    print("Estimated 1-sigma position error (every input sigma is an ASSUMPTION):\n")
    print(error_table())
