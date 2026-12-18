"""The fake vehicle: it must obey the same commands the real autopilot gets."""

import math
from datetime import UTC, datetime

import pytest
from integration_helpers import FRAME, HOME

from talaria_sar.datatypes import SearchPattern, SearchTask, Waypoint
from talaria_sar.integration.vehicle import FakeVehicle


def task(points_en, speed_mps=10.0) -> SearchTask:
    waypoints = []
    for east, north in points_en:
        lat, lon = FRAME.to_latlon(east, north)
        waypoints.append(Waypoint(lat_deg=lat, lon_deg=lon, alt_m=40.0))
    return SearchTask(
        task_id="test-task",
        created_utc=datetime(2026, 1, 1, tzinfo=UTC),
        pattern=SearchPattern.PARALLEL_TRACK,
        waypoints=waypoints,
        altitude_m=40.0,
        speed_mps=speed_mps,
        sweep_width_m=37.0,
    )


def position(vehicle) -> tuple[float, float]:
    state = vehicle.state
    return FRAME.to_local(state.lat_deg, state.lon_deg)


def flying(vehicle) -> FakeVehicle:
    vehicle.start_takeoff(40.0)
    while vehicle.advance(1.0).alt_m < 40.0:
        pass
    return vehicle


def test_it_sits_on_the_ground_until_told_to_take_off():
    vehicle = FakeVehicle(*HOME)
    state = vehicle.advance(10.0)
    assert (state.armed, state.alt_m, state.time_s) == (False, 0.0, 10.0)


def test_takeoff_climbs_at_the_set_rate():
    vehicle = FakeVehicle(*HOME, climb_mps=2.0)
    vehicle.start_takeoff(40.0)
    assert vehicle.advance(5.0).alt_m == pytest.approx(10.0)
    assert vehicle.advance(100.0).alt_m == 40.0
    assert vehicle.state.armed


def test_a_mission_is_flown_in_order_at_the_task_speed():
    vehicle = flying(FakeVehicle(*HOME))
    vehicle.fly_mission(task([(100.0, 0.0), (100.0, 50.0)], speed_mps=10.0))
    vehicle.advance(5.0)
    assert position(vehicle) == pytest.approx((50.0, 0.0), abs=0.01)
    assert vehicle.state.yaw_deg == pytest.approx(90.0)  # flying east, facing east
    assert not vehicle.mission_complete()
    vehicle.advance(7.0)  # 5 s to the corner, then 2 s north
    assert position(vehicle) == pytest.approx((100.0, 20.0), abs=0.01)
    vehicle.advance(10.0)
    assert vehicle.mission_complete()
    assert position(vehicle) == pytest.approx((100.0, 50.0), abs=0.01)


def test_a_new_mission_replaces_the_old_one():
    vehicle = flying(FakeVehicle(*HOME))
    vehicle.fly_mission(task([(1000.0, 0.0)]))
    vehicle.advance(5.0)
    vehicle.fly_mission(task([(50.0, 100.0)]))
    vehicle.advance(60.0)
    assert vehicle.mission_complete()
    assert position(vehicle) == pytest.approx((50.0, 100.0), abs=0.01)


def test_guided_target_and_hold():
    vehicle = flying(FakeVehicle(*HOME, guided_speed_mps=10.0))
    lat, lon = FRAME.to_latlon(0.0, 200.0)
    vehicle.guided_target(lat, lon, 40.0)
    vehicle.advance(5.0)
    assert position(vehicle) == pytest.approx((0.0, 50.0), abs=0.01)
    assert vehicle.state.mode == "GUIDED"
    vehicle.hold()
    vehicle.advance(30.0)
    assert position(vehicle) == pytest.approx((0.0, 50.0), abs=0.01)


def test_return_home_flies_back_lands_and_disarms():
    vehicle = flying(FakeVehicle(*HOME))
    lat, lon = FRAME.to_latlon(300.0, 400.0)  # 500 m away
    vehicle.teleport(lat, lon, 40.0)
    vehicle.return_home()
    vehicle.advance(49.0)
    assert math.hypot(*position(vehicle)) == pytest.approx(10.0, abs=0.01)
    assert vehicle.state.armed
    vehicle.advance(100.0)
    state = vehicle.state
    assert (state.armed, state.alt_m) == (False, 0.0)
    assert position(vehicle) == pytest.approx((0.0, 0.0), abs=0.01)


def test_the_pretend_battery_runs_down_only_in_flight():
    vehicle = FakeVehicle(*HOME, battery_life_s=1000.0)
    vehicle.advance(500.0)  # on the ground
    assert vehicle.state.battery_pct == 100.0
    vehicle.start_takeoff(40.0)
    vehicle.advance(250.0)
    assert vehicle.state.battery_pct == pytest.approx(75.0)
    assert FakeVehicle(*HOME).state.battery_pct is None  # no battery report unless asked for
