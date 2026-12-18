"""A very simple simulated drone, plus a lawnmower pattern for the demo.

The drone is a point that flies straight lines between waypoints at constant
speed and height. There is no wind, battery, inertia or turn radius. ArduPilot
SITL (a full flight-controller simulator) replaces this in the integration phase.
"""

from __future__ import annotations

import math
from datetime import datetime

from talaria_sar.datatypes import SearchPattern, SearchTask, Waypoint
from talaria_sar.geo import LocalFrame


class SimDrone:
    """Flies a list of (east_m, north_m) waypoints in order."""

    def __init__(self, waypoints: list[tuple[float, float]], altitude_m: float, speed_mps: float):
        if not waypoints:
            raise ValueError("the drone needs at least one waypoint")
        self.east_m, self.north_m = waypoints[0]
        self.altitude_m = altitude_m
        self.speed_mps = speed_mps
        self.yaw_deg = 0.0
        self.roll_deg = 0.0  # the simple drone always flies level
        self.pitch_deg = 0.0
        self._remaining = list(waypoints[1:])
        self._face_next_waypoint()

    @property
    def done(self) -> bool:
        """True once the last waypoint has been reached."""
        return not self._remaining

    def _face_next_waypoint(self) -> None:
        if self._remaining:
            target_e, target_n = self._remaining[0]
            d_east, d_north = target_e - self.east_m, target_n - self.north_m
            if d_east or d_north:
                # atan2(east, north) gives a compass heading: 0 = north, 90 = east.
                self.yaw_deg = math.degrees(math.atan2(d_east, d_north)) % 360.0

    def step(self, dt_s: float) -> None:
        """Fly for ``dt_s`` seconds, passing through waypoints as they are reached."""
        distance_left = self.speed_mps * dt_s
        while self._remaining and distance_left > 0:
            target_e, target_n = self._remaining[0]
            d_east, d_north = target_e - self.east_m, target_n - self.north_m
            leg = math.hypot(d_east, d_north)
            if leg <= distance_left:
                # Reach this waypoint and carry on towards the next with what is left.
                self.east_m, self.north_m = target_e, target_n
                distance_left -= leg
                self._remaining.pop(0)
                self._face_next_waypoint()
            else:
                self.east_m += d_east / leg * distance_left
                self.north_m += d_north / leg * distance_left
                distance_left = 0.0


def parallel_track_waypoints(
    center_east_m: float,
    center_north_m: float,
    width_m: float,
    height_m: float,
    sweep_width_m: float,
) -> list[tuple[float, float]]:
    """Lawnmower over a box: legs run east-west and step north by ``sweep_width_m``.

    The first and last legs sit half a sweep width inside the box edges, so the
    camera strip just covers the edge instead of wasting half its view outside.
    """
    west = center_east_m - width_m / 2.0
    east = center_east_m + width_m / 2.0
    south = center_north_m - height_m / 2.0
    n_legs = max(1, math.ceil(height_m / sweep_width_m))
    spacing = height_m / n_legs
    waypoints = []
    for i in range(n_legs):
        north = south + spacing * (i + 0.5)
        leg = [(west, north), (east, north)]
        if i % 2 == 1:
            leg.reverse()  # fly every second leg in the opposite direction
        waypoints.extend(leg)
    return waypoints


def parallel_track_task(
    frame: LocalFrame,
    center_east_m: float,
    center_north_m: float,
    width_m: float,
    height_m: float,
    sweep_width_m: float,
    altitude_m: float,
    speed_mps: float,
    created_utc: datetime,
    task_id: str = "task-0001",
) -> SearchTask:
    """Build a ready-to-fly ``SearchTask`` for a lawnmower search of a box.

    This is only a helper for the simulator and demo. The real planner
    (which chooses patterns from the probability map) is a later phase.
    """
    points = parallel_track_waypoints(
        center_east_m, center_north_m, width_m, height_m, sweep_width_m
    )
    waypoints = []
    for east, north in points:
        lat, lon = frame.to_latlon(east, north)
        waypoints.append(Waypoint(lat_deg=lat, lon_deg=lon, alt_m=altitude_m))
    return SearchTask(
        task_id=task_id,
        created_utc=created_utc,
        pattern=SearchPattern.PARALLEL_TRACK,
        waypoints=waypoints,
        altitude_m=altitude_m,
        speed_mps=speed_mps,
        sweep_width_m=sweep_width_m,
    )
