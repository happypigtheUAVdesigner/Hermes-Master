"""Tests for pixel -> lat/lon and its error estimate.

Expected numbers are worked out by hand. The test camera has a 90 degree field
of view on a 640 px wide image, so its focal length is 320 px, and one pixel at
40 m altitude covers 40 / 320 = 0.125 m directly below the drone.
"""

import math

import pytest
from pipeline_helpers import make_packet

from talaria_sar.datatypes import PixelBox
from talaria_sar.geo import LocalFrame
from talaria_sar.pipeline.geolocation import (
    GeoErrorModel,
    error_table,
    geolocate_box,
    geolocate_pixel,
)

CX, CY = 319.5, 239.5  # centre pixel of a 640 x 480 image


def metres_from_drone(packet, fix):
    """(east, north) of a fix relative to the drone, recomputed from its lat/lon."""
    return LocalFrame(packet.lat_deg, packet.lon_deg).to_local(fix.lat_deg, fix.lon_deg)


def test_centre_pixel_is_directly_below_the_drone():
    packet = make_packet()
    fix = geolocate_pixel(packet, CX, CY)
    east, north = metres_from_drone(packet, fix)
    assert east == pytest.approx(0.0, abs=1e-3)
    assert north == pytest.approx(0.0, abs=1e-3)
    assert fix.off_nadir_deg == pytest.approx(0.0, abs=1e-6)


def test_pixel_to_the_right_when_heading_north_is_east():
    # 320 px right of centre with a 320 px focal length = a 45 degree ray,
    # which meets the sea 40 m out when flying at 40 m.
    packet = make_packet(yaw_deg=0.0)
    fix = geolocate_pixel(packet, CX + 320, CY)
    east, north = metres_from_drone(packet, fix)
    assert east == pytest.approx(40.0, abs=0.01)
    assert north == pytest.approx(0.0, abs=0.01)
    assert (fix.east_m, fix.north_m) == pytest.approx((40.0, 0.0), abs=1e-6)
    assert fix.off_nadir_deg == pytest.approx(45.0, abs=1e-6)


def test_heading_east_turns_image_right_into_south():
    packet = make_packet(yaw_deg=90.0)
    fix = geolocate_pixel(packet, CX + 320, CY)
    assert (fix.east_m, fix.north_m) == pytest.approx((0.0, -40.0), abs=1e-6)


def test_position_scales_with_altitude():
    low = geolocate_pixel(make_packet(alt_m=20.0), CX + 160, CY)
    high = geolocate_pixel(make_packet(alt_m=80.0), CX + 160, CY)
    assert low.east_m == pytest.approx(10.0, abs=1e-6)
    assert high.east_m == pytest.approx(40.0, abs=1e-6)


def test_box_uses_its_centre():
    packet = make_packet()
    box = PixelBox(x_min=CX + 150, y_min=CY - 10, x_max=CX + 170, y_max=CY + 10)
    from_box = geolocate_box(packet, box)
    from_pixel = geolocate_pixel(packet, CX + 160, CY)
    assert (from_box.lat_deg, from_box.lon_deg) == (from_pixel.lat_deg, from_pixel.lon_deg)


def test_pixel_above_the_horizon_has_no_position():
    # Camera looking straight ahead: the top half of the picture is sky.
    packet = make_packet(tilt_down_deg=0.0)
    assert geolocate_pixel(packet, CX, 10.0) is None
    assert geolocate_box(packet, PixelBox(x_min=0, y_min=0, x_max=20, y_max=20)) is None
    # The bottom half does hit the sea.
    assert geolocate_pixel(packet, CX, 470.0) is not None


def test_error_terms_at_the_centre_match_hand_calculation():
    fix = geolocate_pixel(make_packet(), CX, CY, errors=GeoErrorModel())
    terms = fix.error_terms
    assert terms["gps"] == 2.5
    assert terms["timing"] == pytest.approx(10.0 * 0.05)
    # Directly below the drone, height and compass errors move nothing.
    assert terms["altitude"] == pytest.approx(0.0, abs=1e-9)
    assert terms["sea_height"] == pytest.approx(0.0, abs=1e-9)
    assert terms["yaw"] == pytest.approx(0.0, abs=1e-9)
    # 1 degree of tilt at 40 m shifts the spot 40 * tan(1 deg) = 0.698 m,
    # on each of two axes: combined 0.698 * sqrt(2).
    one_axis = 40.0 * math.tan(math.radians(1.0))
    assert terms["pointing"] == pytest.approx(one_axis * math.sqrt(2), rel=1e-3)
    assert terms["pixel"] == 0.0  # no box size given
    expected_total = math.sqrt(2.5**2 + 0.5**2 + 2 * one_axis**2)
    assert fix.error_m == pytest.approx(expected_total, rel=1e-3)


def test_error_terms_off_centre_match_hand_calculation():
    # Target 40 m east of the drone, flying at 40 m.
    terms = geolocate_pixel(make_packet(), CX + 320, CY).error_terms
    # Height wrong by 3 m in 40 m -> position wrong by 3/40 of the 40 m offset.
    assert terms["altitude"] == pytest.approx(3.0, rel=1e-6)
    assert terms["sea_height"] == pytest.approx(0.5, rel=1e-6)
    # Compass wrong by 3 degrees swings a 40 m arm through a chord of 2*40*sin(1.5 deg).
    assert terms["yaw"] == pytest.approx(2 * 40.0 * math.sin(math.radians(1.5)), rel=1e-6)


def test_pixel_term_uses_box_size():
    # Quarter of a 40 px box = 10 px = 1.25 m at 0.125 m per pixel, on each axis.
    fix = geolocate_pixel(make_packet(), CX, CY, box_size_px=(40.0, 40.0))
    assert fix.error_terms["pixel"] == pytest.approx(1.25 * math.sqrt(2), rel=1e-3)


def test_error_grows_towards_the_edge_and_with_altitude():
    centre = geolocate_pixel(make_packet(), CX, CY).error_m
    edge = geolocate_pixel(make_packet(), 639.0, 479.0).error_m
    high = geolocate_pixel(make_packet(alt_m=120.0), CX, CY).error_m
    assert edge > centre
    assert high > centre


def test_zero_error_model_gives_zero_error():
    perfect = GeoErrorModel(
        gps_horizontal_m=0, altitude_m=0, sea_height_m=0, pointing_deg=0, yaw_deg=0, timing_s=0
    )
    assert geolocate_pixel(make_packet(), CX + 100, CY - 50, errors=perfect).error_m == 0.0


def test_agrees_with_the_fixture_candidates(fx):
    """The sample candidates were located with the Phase 0 maths: we must agree."""
    frames = {f.frame_id: f for f in fx.frames}
    for candidate in fx.candidates:
        fix = geolocate_box(frames[candidate.frame_id], candidate.pixel_box)
        east, north = LocalFrame(candidate.est_lat_deg, candidate.est_lon_deg).to_local(
            fix.lat_deg, fix.lon_deg
        )
        assert math.hypot(east, north) < 0.01
        assert fix.error_m > 0


def test_error_table_has_a_row_per_altitude_and_spot():
    table = error_table(altitudes_m=(20.0, 40.0))
    rows = [line for line in table.splitlines() if line.startswith("| ") and " m | " in line]
    assert len(rows) == 2 * 3
