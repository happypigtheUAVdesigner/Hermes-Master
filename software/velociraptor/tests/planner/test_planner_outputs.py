"""Mission files, figures and the demo.

Nothing here checks pixel values or image contents: only that files are
written, have the right structure and round-trip.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from planner_helpers import drone_at_south_west
from pymavlink import mavutil

from talaria_sar.datatypes import SearchTask
from talaria_sar.planner import PlannerConfig, orbit_task, plan_next_task
from talaria_sar.planner import demo as planner_demo
from talaria_sar.planner.mission import read_mission_file, task_to_mission, write_mission_file
from talaria_sar.planner.synthetic import single_blob_grid
from talaria_sar.planner.viz import plot_round, plot_summary

MAV = mavutil.mavlink
NOW = datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"  # the first 8 bytes of every PNG file


@pytest.fixture(scope="module")
def result():
    grid = single_blob_grid()
    return plan_next_task(grid, drone_at_south_west(grid), PlannerConfig(), now_utc=NOW)


# --- mission file -----------------------------------------------------------------


def test_mission_file_structure(fixtures, tmp_path):
    task = fixtures.search_task
    home = (1.2500, 104.1100)
    path = write_mission_file(task, tmp_path / "sub" / "m.waypoints", home_latlon=home)
    assert path.read_text().splitlines()[0] == "QGC WPL 110"

    items = read_mission_file(path)
    # home + speed + one per waypoint + final loiter
    assert len(items) == len(task.waypoints) + 3
    assert [i["seq"] for i in items] == list(range(len(items)))

    assert items[0]["command"] == MAV.MAV_CMD_NAV_WAYPOINT
    assert items[0]["frame"] == MAV.MAV_FRAME_GLOBAL
    assert (items[0]["lat_deg"], items[0]["lon_deg"]) == pytest.approx(home, abs=1e-6)

    assert items[1]["command"] == MAV.MAV_CMD_DO_CHANGE_SPEED
    assert items[1]["param2"] == pytest.approx(task.speed_mps)

    for item, waypoint in zip(items[2:-1], task.waypoints, strict=True):
        assert item["command"] == MAV.MAV_CMD_NAV_WAYPOINT
        assert item["frame"] == MAV.MAV_FRAME_GLOBAL_RELATIVE_ALT
        # The file keeps 6 decimal places of a degree: about 0.1 m.
        assert item["lat_deg"] == pytest.approx(waypoint.lat_deg, abs=1e-6)
        assert item["lon_deg"] == pytest.approx(waypoint.lon_deg, abs=1e-6)
        assert item["alt_m"] == pytest.approx(waypoint.alt_m)

    last = items[-1]
    assert last["command"] == MAV.MAV_CMD_NAV_LOITER_UNLIM  # hold and wait, not fly home
    assert last["lat_deg"] == pytest.approx(task.waypoints[-1].lat_deg, abs=1e-6)


def test_mission_home_defaults_to_first_waypoint(fixtures):
    mission = task_to_mission(fixtures.search_task)
    first = fixtures.search_task.waypoints[0]
    assert (mission.wp(0).x, mission.wp(0).y) == (first.lat_deg, first.lon_deg)


def test_mission_can_end_with_return_to_launch(fixtures, tmp_path):
    path = write_mission_file(fixtures.search_task, tmp_path / "rtl.waypoints", end_action="rtl")
    assert read_mission_file(path)[-1]["command"] == MAV.MAV_CMD_NAV_RETURN_TO_LAUNCH
    with pytest.raises(ValueError, match="end_action"):
        task_to_mission(fixtures.search_task, end_action="land-on-the-person")


def test_orbit_mission_is_a_single_loiter_with_radius(tmp_path):
    task = orbit_task(1.2611, 104.1222, now_utc=NOW)
    items = read_mission_file(write_mission_file(task, tmp_path / "o.waypoints", orbit_radius_m=25))
    assert [i["command"] for i in items] == [
        MAV.MAV_CMD_NAV_WAYPOINT,  # home
        MAV.MAV_CMD_DO_CHANGE_SPEED,
        MAV.MAV_CMD_NAV_LOITER_UNLIM,
    ]
    assert items[2]["param3"] == pytest.approx(25.0)
    assert items[2]["lat_deg"] == pytest.approx(1.2611, abs=1e-6)
    assert items[2]["alt_m"] == pytest.approx(task.altitude_m)


def test_planned_task_writes_a_mission(result, tmp_path):
    items = read_mission_file(write_mission_file(result.task, tmp_path / "p.waypoints"))
    assert len(items) == len(result.task.waypoints) + 3


# --- figures ------------------------------------------------------------------------


def test_plot_round_writes_a_png(result, tmp_path):
    path = plot_round(result, tmp_path / "figs" / "round.png", round_number=1)
    assert path.exists()
    assert path.read_bytes()[:8] == PNG_SIGNATURE
    assert path.stat().st_size > 10_000  # a real picture, not an empty file


def test_plot_summary_writes_a_png(tmp_path):
    path = plot_summary([4.0, 9.5], [0.2, 0.35], tmp_path / "summary.png")
    assert path.read_bytes()[:8] == PNG_SIGNATURE
    with pytest.raises(ValueError):
        plot_summary([1.0, 2.0], [0.1], tmp_path / "bad.png")


# --- demo ---------------------------------------------------------------------------


def test_demo_runs_and_writes_every_output(tmp_path, capsys):
    exit_code = planner_demo.main(["--grid", "two-blobs", "--rounds", "2", "--out", str(tmp_path)])
    assert exit_code == 0
    out_dir = tmp_path / "two-blobs"
    for number in (1, 2):
        assert (out_dir / f"round-{number:02d}.png").exists()
        assert (out_dir / f"round-{number:02d}.waypoints").exists()
        task = SearchTask.from_json((out_dir / f"round-{number:02d}-task.json").read_text())
        assert task.task_id == f"task-{number:04d}"
    assert (out_dir / "summary.png").exists()

    summary = json.loads((out_dir / "summary.json").read_text())
    assert [row["round"] for row in summary] == [1, 2]
    found = [row["cumulative_probability_of_success"] for row in summary]
    assert 0.0 < found[0] < found[1] < 1.0  # every round adds to the chance of success
    assert "Round 2" in capsys.readouterr().out


def test_demo_stops_when_the_battery_runs_out(tmp_path):
    grid = planner_demo.load_grid("blob")
    records = planner_demo.run_rounds(grid, tmp_path, rounds=50, endurance_s=1200.0, verbose=False)
    assert 1 <= len(records) < 50
    minutes = [r.minutes_flown_total for r in records]
    assert minutes == sorted(minutes)
    assert minutes[-1] * 60.0 <= 1200.0 - PlannerConfig().reserve_s


def test_demo_accepts_the_fixture_grid_and_sea_state(tmp_path):
    assert (
        planner_demo.main(
            ["--grid", "fixture", "--rounds", "1", "--sea-state", "2", "--out", str(tmp_path)]
        )
        == 0
    )
    assert (tmp_path / "fixture" / "round-01.png").exists()
