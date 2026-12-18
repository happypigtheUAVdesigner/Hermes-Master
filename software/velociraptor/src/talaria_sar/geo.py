"""Geometry: lat/lon <-> metres, and camera pixel <-> point on the sea.

Two jobs live here:

1. ``LocalFrame`` converts GPS coordinates to a flat "metres east / metres north"
   grid around an origin, and back. Search areas are a few km across, so a flat
   grid is accurate to well under a metre.

2. The camera functions answer "which bit of sea does pixel (u, v) look at?" and
   the reverse. The mock camera uses them to draw frames, and later phases use
   the very same functions to turn a detection box into a GPS position.

ASSUMPTIONS (true in simulation, only roughly true in real life):
* The sea is a flat plane at height 0. Waves and swell are ignored.
* The lens is a perfect pinhole: no distortion.
* The drone's position, altitude and attitude are known exactly.
  On real hardware these errors dominate: at 40 m altitude, 1 degree of
  attitude error moves the estimated position about 0.7 m when looking straight
  down, and far more when the camera is tilted towards the horizon.

FRAMES used in the maths:
* NED   = (north, east, down) metres. The standard aerospace world frame.
* body  = (forward, right, down) of the drone.
* camera = (x right in the image, y down in the image, z out of the lens).
"""

from __future__ import annotations

import math

import numpy as np
import pymap3d

from talaria_sar.datatypes import CameraIntrinsics, CameraMount, FramePacket

# ---------------------------------------------------------------------------
# lat/lon <-> local metres
# ---------------------------------------------------------------------------


class LocalFrame:
    """A flat east/north grid in metres, centred on an origin lat/lon."""

    def __init__(self, origin_lat_deg: float, origin_lon_deg: float) -> None:
        self.origin_lat_deg = origin_lat_deg
        self.origin_lon_deg = origin_lon_deg

    def to_local(self, lat_deg: float, lon_deg: float) -> tuple[float, float]:
        """GPS position -> (metres east, metres north) of the origin."""
        east, north, _up = pymap3d.geodetic2enu(
            lat_deg, lon_deg, 0.0, self.origin_lat_deg, self.origin_lon_deg, 0.0
        )
        return float(east), float(north)

    def to_latlon(self, east_m: float, north_m: float) -> tuple[float, float]:
        """(metres east, metres north) of the origin -> GPS (lat, lon)."""
        lat, lon, _alt = pymap3d.enu2geodetic(
            east_m, north_m, 0.0, self.origin_lat_deg, self.origin_lon_deg, 0.0
        )
        return float(lat), float(lon)


# ---------------------------------------------------------------------------
# Rotations
# ---------------------------------------------------------------------------


def _rot_x(angle_rad: float) -> np.ndarray:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _rot_y(angle_rad: float) -> np.ndarray:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _rot_z(angle_rad: float) -> np.ndarray:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def rotation_body_to_ned(roll_deg: float, pitch_deg: float, yaw_deg: float) -> np.ndarray:
    """3x3 matrix that turns a direction in the drone's body frame into NED.

    Standard aerospace order: yaw first, then pitch, then roll.
    """
    return (
        _rot_z(math.radians(yaw_deg))
        @ _rot_y(math.radians(pitch_deg))
        @ _rot_x(math.radians(roll_deg))
    )


# With the camera looking straight ahead (tilt 0): image-right is body-right,
# image-down is body-down, and the lens axis is body-forward.
# Columns = where the camera's x, y, z axes point, written in body coordinates.
_CAMERA_TO_BODY_LEVEL = np.array(
    [
        [0.0, 0.0, 1.0],
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
    ]
)


def rotation_camera_to_ned(
    roll_deg: float, pitch_deg: float, yaw_deg: float, mount: CameraMount
) -> np.ndarray:
    """3x3 matrix that turns a direction in the camera frame into NED.

    If the mount is gimbal-stabilised, the drone's roll and pitch are cancelled
    and only its yaw (heading) turns the camera.
    """
    if mount.stabilised:
        roll_deg, pitch_deg = 0.0, 0.0
    body_to_ned = rotation_body_to_ned(roll_deg, pitch_deg, yaw_deg)
    # Tilting the camera down is a nose-down (negative) pitch of the camera.
    camera_to_body = _rot_y(math.radians(-mount.tilt_down_deg)) @ _CAMERA_TO_BODY_LEVEL
    return body_to_ned @ camera_to_body


# ---------------------------------------------------------------------------
# Pixel <-> sea surface (positions are metres relative to the point under the drone)
# ---------------------------------------------------------------------------


def pixel_to_ground(
    u: np.ndarray | float,
    v: np.ndarray | float,
    camera: CameraIntrinsics,
    camera_to_ned: np.ndarray,
    alt_m: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Where on the sea does pixel (u, v) look?

    Returns (north_m, east_m) measured from the point directly below the drone.
    Works on single numbers or whole arrays of pixels at once. Pixels that look
    at or above the horizon never hit the sea and come back as NaN.
    """
    u = np.asarray(u, dtype=float)
    v = np.asarray(v, dtype=float)
    # Direction of the light ray for each pixel, in the camera frame.
    ray_camera = np.stack(
        [(u - camera.cx_px) / camera.fx_px, (v - camera.cy_px) / camera.fy_px, np.ones_like(u)],
        axis=-1,
    )
    # Same rays in the world (NED) frame.
    ray_ned = ray_camera @ camera_to_ned.T
    down = ray_ned[..., 2]
    # The ray starts alt_m above the sea. It reaches the sea after travelling
    # (alt_m / down) "ray lengths". If down <= 0 the ray points up: no hit.
    with np.errstate(divide="ignore", invalid="ignore"):
        scale = np.where(down > 1e-9, alt_m / down, np.nan)
    return ray_ned[..., 0] * scale, ray_ned[..., 1] * scale


def ground_to_pixel(
    north_m: float,
    east_m: float,
    camera: CameraIntrinsics,
    camera_to_ned: np.ndarray,
    alt_m: float,
) -> tuple[float, float] | None:
    """Which pixel shows the sea point (north_m, east_m)? (Measured from below the drone.)

    Returns (u, v), which may be outside the image, or None if the point is
    behind the camera. Use ``in_image`` to test whether it is actually visible.
    """
    point_ned = np.array([north_m, east_m, alt_m])  # the sea is alt_m BELOW the drone
    point_camera = camera_to_ned.T @ point_ned
    depth = point_camera[2]
    if depth <= 1e-9:
        return None
    u = camera.fx_px * point_camera[0] / depth + camera.cx_px
    v = camera.fy_px * point_camera[1] / depth + camera.cy_px
    return float(u), float(v)


def in_image(u: float, v: float, camera: CameraIntrinsics) -> bool:
    """True if pixel (u, v) lies inside the picture."""
    return -0.5 <= u <= camera.width_px - 0.5 and -0.5 <= v <= camera.height_px - 0.5


def footprint_corners(
    camera: CameraIntrinsics, camera_to_ned: np.ndarray, alt_m: float
) -> list[tuple[float, float]]:
    """The four corners of the patch of sea the camera sees, as (north_m, east_m).

    Order: top-left, top-right, bottom-right, bottom-left of the image.
    Values are NaN if a corner looks above the horizon.
    """
    w, h = camera.width_px - 1, camera.height_px - 1
    u = np.array([0.0, w, w, 0.0])
    v = np.array([0.0, 0.0, h, h])
    north, east = pixel_to_ground(u, v, camera, camera_to_ned, alt_m)
    return [(float(n), float(e)) for n, e in zip(north, east, strict=True)]


# ---------------------------------------------------------------------------
# Convenience wrappers that work directly on a FramePacket (GPS in, GPS out)
# ---------------------------------------------------------------------------


def packet_camera_to_ned(packet: FramePacket) -> np.ndarray:
    """Camera orientation for the instant a FramePacket was taken."""
    return rotation_camera_to_ned(packet.roll_deg, packet.pitch_deg, packet.yaw_deg, packet.mount)


def pixel_to_latlon(packet: FramePacket, u: float, v: float) -> tuple[float, float] | None:
    """GPS position of the sea point shown at pixel (u, v) of a frame.

    Returns (lat, lon), or None if that pixel looks above the horizon.
    This is what turns a detection box into "the person is HERE".
    """
    north, east = pixel_to_ground(u, v, packet.camera, packet_camera_to_ned(packet), packet.alt_m)
    if np.isnan(north) or np.isnan(east):
        return None
    return LocalFrame(packet.lat_deg, packet.lon_deg).to_latlon(float(east), float(north))


def latlon_to_pixel(
    packet: FramePacket, lat_deg: float, lon_deg: float
) -> tuple[float, float] | None:
    """Pixel in a frame that shows a given GPS point on the sea (None if behind the camera)."""
    east, north = LocalFrame(packet.lat_deg, packet.lon_deg).to_local(lat_deg, lon_deg)
    return ground_to_pixel(north, east, packet.camera, packet_camera_to_ned(packet), packet.alt_m)


def packet_footprint_latlon(packet: FramePacket) -> list[tuple[float, float]]:
    """The four corners of sea visible in a frame, as (lat, lon). Handy for maps."""
    frame = LocalFrame(packet.lat_deg, packet.lon_deg)
    corners = footprint_corners(packet.camera, packet_camera_to_ned(packet), packet.alt_m)
    return [frame.to_latlon(east, north) for north, east in corners]
