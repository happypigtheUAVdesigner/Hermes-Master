"""Tests for the simulated world: drift, drone, camera and the demo."""

import json
import math

import numpy as np
import pytest

from talaria_sar.datatypes import CameraIntrinsics, CameraMount, SearchPattern
from talaria_sar.demo import run_demo
from talaria_sar.geo import pixel_to_latlon, rotation_camera_to_ned
from talaria_sar.imaging import decode_jpeg, encode_jpeg, make_thumbnail
from talaria_sar.sim import SimConfig, SimWorld
from talaria_sar.sim.assets import placeholder_person, placeholder_sea
from talaria_sar.sim.camera import MockCamera
from talaria_sar.sim.drift import DriftingPerson, direction_to_vector, steady_drift_velocity
from talaria_sar.sim.drone import SimDrone, parallel_track_waypoints


def small_config(**changes) -> SimConfig:
    """A low-resolution, small-area config so the tests run fast."""
    values = dict(
        image_width_px=320, image_height_px=180, search_width_m=120.0, search_height_m=90.0
    )
    values.update(changes)
    return SimConfig(**values)


# -- images -------------------------------------------------------------------


def test_jpeg_round_trip_keeps_shape():
    image = placeholder_sea(size_px=64)
    assert decode_jpeg(encode_jpeg(image)).shape == (64, 64, 3)


def test_thumbnail_is_small():
    assert max(make_thumbnail(placeholder_sea(size_px=200), 48).shape[:2]) == 48


# -- drift --------------------------------------------------------------------


def test_direction_to_vector():
    east, north = direction_to_vector(2.0, 90.0)  # heading east
    assert (east, north) == (pytest.approx(2.0), pytest.approx(0.0, abs=1e-12))


def test_wind_pushes_downwind():
    """A wind FROM the north, with no current, must push the person SOUTH."""
    config = SimConfig(
        wind_speed_mps=10.0, wind_from_deg=0.0, current_speed_mps=0.0, leeway_fraction=0.03
    )
    east, north = steady_drift_velocity(config)
    assert east == pytest.approx(0.0, abs=1e-9)
    assert north == pytest.approx(-0.3)


def test_drift_without_jitter_is_a_straight_line():
    config = SimConfig(drift_jitter_m_per_sqrt_s=0.0)
    person = DriftingPerson(0.0, 0.0, config, np.random.default_rng(0))
    for _ in range(100):
        person.step(1.0)
    v_east, v_north = steady_drift_velocity(config)
    assert person.east_m == pytest.approx(v_east * 100)
    assert person.north_m == pytest.approx(v_north * 100)


def test_same_seed_same_drift():
    def end_position(seed):
        person = DriftingPerson(0.0, 0.0, SimConfig(), np.random.default_rng(seed))
        for _ in range(50):
            person.step(1.0)
        return person.east_m, person.north_m

    assert end_position(7) == end_position(7)
    assert end_position(7) != end_position(8)


# -- drone --------------------------------------------------------------------


def test_drone_flies_at_set_speed_and_heading():
    drone = SimDrone([(0.0, 0.0), (100.0, 0.0)], altitude_m=40.0, speed_mps=10.0)
    assert drone.yaw_deg == pytest.approx(90.0)  # flying east
    drone.step(3.0)
    assert (drone.east_m, drone.north_m) == (pytest.approx(30.0), pytest.approx(0.0))
    assert not drone.done


def test_drone_turns_corners_and_finishes():
    drone = SimDrone([(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)], altitude_m=40.0, speed_mps=10.0)
    drone.step(1.5)  # 15 m: 10 m east, then 5 m north
    assert (drone.east_m, drone.north_m) == (pytest.approx(10.0), pytest.approx(5.0))
    assert drone.yaw_deg == pytest.approx(0.0)  # now flying north
    drone.step(10.0)
    assert drone.done
    assert (drone.east_m, drone.north_m) == (pytest.approx(10.0), pytest.approx(10.0))


def test_lawnmower_covers_the_box():
    points = parallel_track_waypoints(0.0, 0.0, width_m=400.0, height_m=300.0, sweep_width_m=45.0)
    norths = sorted({n for _e, n in points})
    assert len(norths) == math.ceil(300 / 45)  # 7 legs
    assert max(b - a for a, b in zip(norths, norths[1:], strict=False)) <= 45.0  # no gaps
    assert {e for e, _n in points} == {-200.0, 200.0}
    assert all(-150 < n < 150 for n in norths)


# -- camera -------------------------------------------------------------------


def make_camera() -> tuple[MockCamera, CameraIntrinsics, np.ndarray]:
    cam = CameraIntrinsics.from_hfov(320, 180, 73.0)
    camera = MockCamera(cam, placeholder_sea(size_px=256), placeholder_person(), 0.2)
    return camera, cam, rotation_camera_to_ned(0, 0, 0, CameraMount())


def test_camera_frame_has_the_right_shape():
    camera, cam, r = make_camera()
    image, box = camera.capture(0.0, 0.0, 40.0, 0.0, r)
    assert image.shape == (cam.height_px, cam.width_px, 3)
    assert image.dtype == np.uint8
    assert box is None  # no person given


def test_person_below_drone_appears_at_image_centre():
    camera, cam, r = make_camera()
    _image, box = camera.capture(50.0, 20.0, 40.0, 0.0, r, person_east_m=50.0, person_north_m=20.0)
    assert box is not None
    u, v = box.center
    assert u == pytest.approx(cam.cx_px, abs=2.0)
    assert v == pytest.approx(cam.cy_px, abs=2.0)


def test_person_changes_the_picture_only_inside_the_box():
    camera, _cam, r = make_camera()
    empty, _ = camera.capture(0.0, 0.0, 40.0, 0.0, r)
    with_person, box = camera.capture(0.0, 0.0, 40.0, 0.0, r, person_east_m=5.0, person_north_m=3.0)
    changed = np.argwhere(np.any(empty != with_person, axis=-1))
    assert len(changed) > 0
    margin = 3  # the sprite has soft, nearly transparent edges just outside its box
    assert changed[:, 0].min() >= box.y_min - margin and changed[:, 0].max() <= box.y_max + margin
    assert changed[:, 1].min() >= box.x_min - margin and changed[:, 1].max() <= box.x_max + margin


def test_person_outside_the_view_is_not_drawn():
    camera, _cam, r = make_camera()
    empty, _ = camera.capture(0.0, 0.0, 40.0, 0.0, r)
    image, box = camera.capture(0.0, 0.0, 40.0, 0.0, r, person_east_m=500.0, person_north_m=0.0)
    assert box is None
    assert np.array_equal(image, empty)


def test_person_looks_smaller_from_higher_up():
    camera, _cam, r = make_camera()
    _img, low = camera.capture(0.0, 0.0, 20.0, 0.0, r, person_east_m=0.0, person_north_m=0.0)
    _img, high = camera.capture(0.0, 0.0, 80.0, 0.0, r, person_east_m=0.0, person_north_m=0.0)
    assert low.width > 2 * high.width


def test_sea_slides_as_the_drone_moves():
    """Flying north by exactly 10 texture pixels shifts the picture down by 10 pixels."""
    cam = CameraIntrinsics.from_hfov(320, 180, 90.0)  # fx = 160 px
    alt = 32.0  # 160 px per 32 m -> one image pixel covers 0.2 m, same as the texture
    camera = MockCamera(cam, placeholder_sea(size_px=256), placeholder_person(), 0.2)
    r = rotation_camera_to_ned(0, 0, 0, CameraMount())
    first, _ = camera.capture(0.0, 0.0, alt, 0.0, r)
    second, _ = camera.capture(0.0, 2.0, alt, 0.0, r)  # 2 m north = 10 px
    assert np.array_equal(first[:-10], second[10:])


# -- world --------------------------------------------------------------------


def test_world_is_repeatable():
    def run(seed):
        world = SimWorld(small_config(), seed=seed)
        return [(p.to_json(), t.to_json()) for p, t in world.fly(world.make_demo_task(), 5)]

    assert run(3) == run(3)
    assert run(3) != run(4)


def test_world_packets_are_consistent():
    world = SimWorld(small_config(), seed=0)
    task = world.make_demo_task()
    assert task.pattern == SearchPattern.PARALLEL_TRACK
    run = list(world.fly(task, max_frames=8))
    assert len(run) == 8
    packets = [p for p, _t in run]
    assert [p.frame_id for p in packets] == [f"frame-{i:06d}" for i in range(8)]
    gaps = {
        (b.timestamp_utc - a.timestamp_utc).total_seconds()
        for a, b in zip(packets, packets[1:], strict=False)
    }
    assert gaps == {world.config.frame_interval_s}
    assert decode_jpeg(packets[0].image_jpeg).shape == (180, 320, 3)
    # The first packet is at the first waypoint of the task.
    assert packets[0].lat_deg == pytest.approx(task.waypoints[0].lat_deg, abs=1e-9)


def test_truth_box_points_at_the_true_person_position():
    """Whenever the person is in view, turning the box centre back into GPS
    must land on the person's true position (within the size of a body)."""
    config = small_config(last_known_error_m=10.0)
    world = SimWorld(config, seed=2)
    seen = [(p, t) for p, t in world.fly(world.make_demo_task()) if t.person_in_view]
    assert seen, "the person should be seen at least once in this small search"
    for packet, truth in seen:
        lat, lon = pixel_to_latlon(packet, *truth.person_pixel_box.center)
        east, north = world.frame.to_local(lat, lon)
        true_east, true_north = world.frame.to_local(truth.person_lat_deg, truth.person_lon_deg)
        assert math.hypot(east - true_east, north - true_north) < 1.0


# -- demo ---------------------------------------------------------------------


def test_demo_writes_its_outputs(tmp_path):
    summary = run_demo(tmp_path, seed=1, max_frames=6, config=small_config())
    assert summary["frames"] == 6
    assert len(list((tmp_path / "frames").glob("*.jpg"))) == 6
    assert (tmp_path / "map.html").stat().st_size > 1000
    lines = (tmp_path / "frames.jsonl").read_text().splitlines()
    assert len(lines) == 6
    assert json.loads(lines[0])["truth"]["frame_id"] == "frame-000000"
