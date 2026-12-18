"""Turn a ``SearchTask`` into a MAVLink mission file.

The file format is "QGC WPL 110": a plain-text waypoint list that ArduPilot's
tools all read (Mission Planner, QGroundControl, MAVProxy's ``wp load``, and so
ArduPilot SITL). It is written with pymavlink's own ``MAVWPLoader`` rather than
by hand, so the format is whatever ArduPilot's tooling expects.

What goes in the file, one line per item:

    0  home position                  (ArduPilot always treats item 0 as home)
    1  DO_CHANGE_SPEED                set the search ground speed
    2+ NAV_WAYPOINT                   one per waypoint of the task
    last  NAV_LOITER_UNLIM            hold at the last waypoint and wait

For an ORBIT task (confirmed detection) the waypoints are replaced by a single
NAV_LOITER_UNLIM at the person's position with the orbit radius.

SAFETY BEHAVIOUR: by default the mission ends by HOLDING POSITION, not by
flying home, so the drone waits for the ground station to re-task it. Low
battery and lost link must be handled by the autopilot's own failsafes
(ArduPilot ``BATT_FS_*`` and ``FS_GCS_*`` parameters), which are outside this file.

ASSUMPTIONS / NOT YET CHECKED:
* Altitudes are written "relative to home" (MAV_FRAME_GLOBAL_RELATIVE_ALT). The
  shared types define altitude as height above the SEA, so this is only right
  if the drone takes off from sea level. Launching from a ship's deck or a
  cliff needs an offset.
* No take-off item is written: the planner re-tasks a drone that is already
  flying. A mission flown from the ground needs a NAV_TAKEOFF item first.
* On a multicopter NAV_LOITER_UNLIM holds a hover and ignores the radius; on a
  fixed-wing it circles at the radius. A true circling orbit on a multicopter
  needs a different command. None of this has been flown in SITL yet: that is
  the integration phase's job.
"""

from __future__ import annotations

from pathlib import Path

from pymavlink import mavutil, mavwp

from talaria_sar.datatypes import SearchPattern, SearchTask

_MAV = mavutil.mavlink
END_ACTIONS = ("loiter", "rtl")


def _item(command: int, frame: int, lat: float, lon: float, alt: float, params=(0, 0, 0, 0)):
    """One mission line. pymavlink fills in the sequence number when it is added."""
    return _MAV.MAVLink_mission_item_message(
        target_system=1,
        target_component=1,
        seq=0,
        frame=frame,
        command=command,
        current=0,
        autocontinue=1,
        param1=params[0],
        param2=params[1],
        param3=params[2],
        param4=params[3],
        x=lat,
        y=lon,
        z=alt,
    )


def task_to_mission(
    task: SearchTask,
    home_latlon: tuple[float, float] | None = None,
    end_action: str = "loiter",
    orbit_radius_m: float = 30.0,
) -> mavwp.MAVWPLoader:
    """Build the mission for a task as a pymavlink ``MAVWPLoader`` (a list of items).

    ``home_latlon`` defaults to the task's first waypoint.
    ``end_action`` is "loiter" (hold and wait, the default) or "rtl" (fly home).
    """
    if end_action not in END_ACTIONS:
        raise ValueError(f"end_action must be one of {END_ACTIONS}, got {end_action!r}")
    relative = _MAV.MAV_FRAME_GLOBAL_RELATIVE_ALT
    first = task.waypoints[0]
    home_lat, home_lon = home_latlon or (first.lat_deg, first.lon_deg)

    mission = mavwp.MAVWPLoader()
    # Item 0: home. Absolute frame, altitude 0. ArduPilot overwrites it with the
    # real home position when the mission is uploaded.
    home = _item(_MAV.MAV_CMD_NAV_WAYPOINT, _MAV.MAV_FRAME_GLOBAL, home_lat, home_lon, 0.0)
    home.current = 1
    mission.add(home)
    # Speed: param1 = 1 means "ground speed", param2 = metres per second,
    # param3 = -1 means "leave the throttle alone".
    mission.add(
        _item(_MAV.MAV_CMD_DO_CHANGE_SPEED, relative, 0.0, 0.0, 0.0, (1, task.speed_mps, -1, 0))
    )

    if task.pattern is SearchPattern.ORBIT:
        # Hold over the confirmed position and wait for the human. param3 = radius.
        mission.add(
            _item(
                _MAV.MAV_CMD_NAV_LOITER_UNLIM,
                relative,
                first.lat_deg,
                first.lon_deg,
                first.alt_m,
                (0, 0, orbit_radius_m, 0),
            )
        )
        return mission

    for w in task.waypoints:
        mission.add(_item(_MAV.MAV_CMD_NAV_WAYPOINT, relative, w.lat_deg, w.lon_deg, w.alt_m))
    last = task.waypoints[-1]
    if end_action == "loiter":
        mission.add(
            _item(_MAV.MAV_CMD_NAV_LOITER_UNLIM, relative, last.lat_deg, last.lon_deg, last.alt_m)
        )
    else:
        mission.add(_item(_MAV.MAV_CMD_NAV_RETURN_TO_LAUNCH, relative, 0.0, 0.0, 0.0))
    return mission


def write_mission_file(
    task: SearchTask,
    path: str | Path,
    home_latlon: tuple[float, float] | None = None,
    end_action: str = "loiter",
    orbit_radius_m: float = 30.0,
) -> Path:
    """Write the task as a QGC WPL 110 mission file. Returns the path written."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    task_to_mission(task, home_latlon, end_action, orbit_radius_m).save(str(path))
    return path


def read_mission_file(path: str | Path) -> list[dict]:
    """Read a mission file back as a list of plain dictionaries (handy for checks).

    Keys: seq, frame, command, lat_deg, lon_deg, alt_m, param1..param4.
    """
    mission = mavwp.MAVWPLoader()
    mission.load(str(path))
    return [
        {
            "seq": w.seq,
            "frame": w.frame,
            "command": w.command,
            "lat_deg": w.x,
            "lon_deg": w.y,
            "alt_m": w.z,
            "param1": w.param1,
            "param2": w.param2,
            "param3": w.param3,
            "param4": w.param4,
        }
        for w in (mission.wp(i) for i in range(mission.count()))
    ]
