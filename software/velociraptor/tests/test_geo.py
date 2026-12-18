"""Tests for the geometry: lat/lon conversion and camera projection.

The expected numbers are worked out by hand from simple trigonometry, so these
tests check the maths itself rather than comparing the code with itself.
"""

import math

import numpy as np
import pytest

from talaria_sar.datatypes import CameraIntrinsics, CameraMount
from talaria_sar.datatypes.export import build_examples
from talaria_sar.geo import (
    LocalFrame,
    footprint_corners,
    ground_to_pixel,
    latlon_to_pixel,
    pixel_to_ground,
    pixel_to_latlon,
    rotation_camera_to_ned,
)

CAM = CameraIntrinsics.from_hfov(1920, 1080, 90.0)  # fx = 960 px
NADIR = CameraMount(tilt_down_deg=90.0, stabilised=True)
ALT = 40.0


def test_local_frame_round_trip():
    frame = LocalFrame(1.26, 104.12)
    lat, lon = frame.to_latlon(350.0, -420.0)
    east, north = frame.to_local(lat, lon)
    # Agreement to a tenth of a millimetre is plenty (floating-point rounding limits it).
    assert east == pytest.approx(350.0, abs=1e-4)
    assert north == pytest.approx(-420.0, abs=1e-4)


def test_local_frame_scale():
    """One degree of latitude is about 110.6 km near the equator."""
    _east, north = LocalFrame(1.0, 104.0).to_local(1.001, 104.0)
    assert north == pytest.approx(110.57, abs=0.1)


def test_nadir_centre_pixel_is_straight_below():
    r = rotation_camera_to_ned(0, 0, 0, NADIR)
    north, east = pixel_to_ground(CAM.cx_px, CAM.cy_px, CAM, r, ALT)
    assert north == pytest.approx(0.0, abs=1e-9)
    assert east == pytest.approx(0.0, abs=1e-9)


def test_nadir_facing_north_image_axes():
    """Heading north: the right of the image is east, the top is north."""
    r = rotation_camera_to_ned(0, 0, 0, NADIR)
    # 960 px right of centre with fx = 960 is a 45 degree ray: lands ALT metres away.
    north, east = pixel_to_ground(CAM.cx_px + 960, CAM.cy_px, CAM, r, ALT)
    assert (north, east) == (pytest.approx(0.0, abs=1e-9), pytest.approx(ALT))
    north, east = pixel_to_ground(CAM.cx_px, CAM.cy_px - 480, CAM, r, ALT)
    assert (north, east) == (pytest.approx(ALT / 2), pytest.approx(0.0, abs=1e-9))


def test_nadir_facing_east_image_axes():
    """Heading east: the top of the image is east, the right of the image is south."""
    r = rotation_camera_to_ned(0, 0, 90, NADIR)
    north, east = pixel_to_ground(CAM.cx_px, CAM.cy_px - 480, CAM, r, ALT)
    assert (north, east) == (pytest.approx(0.0, abs=1e-9), pytest.approx(ALT / 2))
    north, east = pixel_to_ground(CAM.cx_px + 960, CAM.cy_px, CAM, r, ALT)
    assert (north, east) == (pytest.approx(-ALT), pytest.approx(0.0, abs=1e-9))


def test_stabilised_gimbal_ignores_roll_and_pitch():
    level = rotation_camera_to_ned(0, 0, 30, NADIR)
    tilted = rotation_camera_to_ned(15, -10, 30, NADIR)
    assert np.allclose(level, tilted)


def test_fixed_camera_moves_with_roll():
    """Bolted-on nadir camera, drone rolled 10 degrees right, heading north:
    the centre of the view swings to the LEFT (west) by ALT x tan(10 deg)."""
    fixed = CameraMount(tilt_down_deg=90.0, stabilised=False)
    r = rotation_camera_to_ned(10, 0, 0, fixed)
    north, east = pixel_to_ground(CAM.cx_px, CAM.cy_px, CAM, r, ALT)
    assert north == pytest.approx(0.0, abs=1e-9)
    assert east == pytest.approx(-ALT * math.tan(math.radians(10)))


def test_tilted_camera_looks_ahead():
    """Camera tilted 45 degrees down, heading north: centre pixel lands ALT metres ahead."""
    r = rotation_camera_to_ned(0, 0, 0, CameraMount(tilt_down_deg=45.0))
    north, east = pixel_to_ground(CAM.cx_px, CAM.cy_px, CAM, r, ALT)
    assert (north, east) == (pytest.approx(ALT), pytest.approx(0.0, abs=1e-9))


def test_pixel_above_horizon_is_nan():
    r = rotation_camera_to_ned(0, 0, 0, CameraMount(tilt_down_deg=10.0))
    north, _east = pixel_to_ground(CAM.cx_px, 0.0, CAM, r, ALT)  # top row looks at the sky
    assert np.isnan(north)


@pytest.mark.parametrize("yaw", [0, 37, 180, 271])
@pytest.mark.parametrize("tilt", [90, 60])
def test_ground_to_pixel_is_the_inverse(yaw, tilt):
    r = rotation_camera_to_ned(0, 0, yaw, CameraMount(tilt_down_deg=tilt))
    u, v = 1234.0, 321.0
    north, east = pixel_to_ground(u, v, CAM, r, ALT)
    back = ground_to_pixel(float(north), float(east), CAM, r, ALT)
    assert back == (pytest.approx(u, abs=1e-6), pytest.approx(v, abs=1e-6))


def test_point_behind_camera_returns_none():
    r = rotation_camera_to_ned(0, 0, 0, CameraMount(tilt_down_deg=0.0))  # looking at the horizon
    assert ground_to_pixel(-100.0, 0.0, CAM, r, ALT) is None  # 100 m behind


def test_footprint_size_at_nadir():
    """90 degree lens at 40 m: the footprint is 2 x 40 = 80 m wide (minus one pixel)."""
    corners = footprint_corners(CAM, rotation_camera_to_ned(0, 0, 0, NADIR), ALT)
    easts = [e for _n, e in corners]
    assert max(easts) - min(easts) == pytest.approx(80.0, abs=0.1)


def test_packet_pixel_latlon_round_trip():
    packet = build_examples()["FramePacket"]
    lat, lon = pixel_to_latlon(packet, 400.0, 900.0)
    assert latlon_to_pixel(packet, lat, lon) == (
        pytest.approx(400.0, abs=1e-3),
        pytest.approx(900.0, abs=1e-3),
    )
