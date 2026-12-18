"""The ``Vehicle`` interface: everything the search loop is allowed to ask of a drone.

Two things implement it:

* ``FakeVehicle`` (this file)        a point that moves in straight lines. No
                                     autopilot, no physics. For unit tests and
                                     for trying the loop without ArduPilot.
* ``SitlVehicle`` (``sitl.py``)      ArduPilot's own flight software running in
                                     its simulator (SITL), driven over MAVLink.
                                     The same code would talk to a real
                                     flight controller.

The search loop only ever uses the methods below, so it cannot tell the two
apart. That is the point: the loop is tested fast against the fake, then flown
against the real autopilot software.

THE VEHICLE OWNS THE CLOCK. ``advance(dt_s)`` means "let ``dt_s`` seconds of
flight time pass". The fake just adds to a counter. SITL waits for the
simulator's own clock, which can run faster than real time.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass

from talaria_sar.datatypes import SearchPattern, SearchTask
from talaria_sar.geo import LocalFrame


class VehicleError(RuntimeError):
    """The drone refused a command or stopped answering."""


@dataclass(frozen=True)
class VehicleState:
    """One snapshot of the drone. Angles in degrees, distances in metres."""

    time_s: float  # the vehicle's own clock: seconds since it was connected
    lat_deg: float
    lon_deg: float
    alt_m: float  # height above home (home is at sea level in the simulation)
    yaw_deg: float = 0.0  # 0 = north, 90 = east
    roll_deg: float = 0.0
    pitch_deg: float = 0.0
    vel_north_mps: float = 0.0
    vel_east_mps: float = 0.0
    armed: bool = False  # True = motors live
    mode: str = "UNKNOWN"  # autopilot mode name: GUIDED, AUTO, RTL, ...
    battery_pct: float | None = None  # None = the autopilot does not report it
    home_lat_deg: float | None = None
    home_lon_deg: float | None = None


class Vehicle(ABC):
    """What the search loop can ask a drone to do. See the module docstring."""

    @abstractmethod
    def connect(self) -> None:
        """Open the link and wait until the drone reports its position."""

    @property
    @abstractmethod
    def state(self) -> VehicleState:
        """The latest snapshot (does not wait for anything)."""

    @abstractmethod
    def advance(self, dt_s: float) -> VehicleState:
        """Let ``dt_s`` seconds of flight time pass and return the new snapshot."""

    @abstractmethod
    def start_takeoff(self, alt_m: float) -> None:
        """Arm and start climbing straight up to ``alt_m``. Returns once the climb has begun."""

    @abstractmethod
    def fly_mission(self, task: SearchTask) -> None:
        """Upload a search task and start flying it. Replaces any earlier task."""

    @abstractmethod
    def mission_complete(self) -> bool:
        """True once the last waypoint of the uploaded task has been reached."""

    @abstractmethod
    def guided_target(
        self,
        lat_deg: float,
        lon_deg: float,
        alt_m: float,
        vel_north_mps: float = 0.0,
        vel_east_mps: float = 0.0,
    ) -> None:
        """Fly towards this point now. Call it repeatedly with a moving point to orbit.

        The velocity is "the speed the point itself is moving at": it lets the
        autopilot follow a moving target smoothly instead of chasing it.
        """

    @abstractmethod
    def return_home(self) -> None:
        """Fly back to the launch point and land."""

    def hold(self) -> None:
        """Stop and hover where the drone is now."""
        s = self.state
        self.guided_target(s.lat_deg, s.lon_deg, s.alt_m)

    def close(self) -> None:  # noqa: B027 - optional hook, not abstract
        """Close the link. Nothing to do by default."""


# ---------------------------------------------------------------------------
# The fake
# ---------------------------------------------------------------------------


class FakeVehicle(Vehicle):
    """A drone that is just a moving point. NOT a flight simulation.

    It flies straight lines at constant speed, turns instantly and never drifts
    in wind. Use it to test logic (what the loop decides), never to judge
    timing or how a real drone would fly a pattern.
    """

    def __init__(
        self,
        home_lat_deg: float,
        home_lon_deg: float,
        climb_mps: float = 2.5,
        descend_mps: float = 1.5,
        guided_speed_mps: float = 10.0,
        battery_life_s: float | None = None,
    ) -> None:
        self._frame = LocalFrame(home_lat_deg, home_lon_deg)
        self._home = (home_lat_deg, home_lon_deg)
        self._climb, self._descend = climb_mps, descend_mps
        self._guided_speed = guided_speed_mps
        #: Pretend battery: 100 % at take-off, 0 % after this many seconds in the air.
        #: None = report no battery level at all.
        self._battery_life_s = battery_life_s
        self._time_s = 0.0
        self._flight_s = 0.0
        self._east = self._north = self._alt = 0.0
        self._yaw = 0.0
        self._vel = (0.0, 0.0)  # (north, east)
        self._armed = False
        self._mode = "STABILIZE"
        self._takeoff_alt: float | None = None
        self._waypoints: list[tuple[float, float, float]] = []  # (east, north, alt)
        self._next_wp = 0
        self._speed = guided_speed_mps
        self._target: tuple[float, float, float] | None = None
        #: Every command received, in order. Tests read this.
        self.commands: list[str] = []

    # -- Vehicle interface ----------------------------------------------------

    def connect(self) -> None:
        self.commands.append("connect")

    @property
    def state(self) -> VehicleState:
        lat, lon = self._frame.to_latlon(self._east, self._north)
        battery = None
        if self._battery_life_s is not None:
            battery = max(0.0, 100.0 * (1.0 - self._flight_s / self._battery_life_s))
        return VehicleState(
            time_s=self._time_s,
            lat_deg=lat,
            lon_deg=lon,
            alt_m=self._alt,
            yaw_deg=self._yaw % 360.0,
            vel_north_mps=self._vel[0],
            vel_east_mps=self._vel[1],
            armed=self._armed,
            mode=self._mode,
            battery_pct=battery,
            home_lat_deg=self._home[0],
            home_lon_deg=self._home[1],
        )

    def start_takeoff(self, alt_m: float) -> None:
        self.commands.append(f"takeoff {alt_m:g}")
        self._armed, self._mode, self._takeoff_alt = True, "GUIDED", alt_m

    def fly_mission(self, task: SearchTask) -> None:
        self.commands.append(f"mission {task.task_id}")
        self._waypoints = [
            (*self._frame.to_local(w.lat_deg, w.lon_deg), w.alt_m) for w in task.waypoints
        ]
        if task.pattern is SearchPattern.ORBIT:
            self._waypoints = self._waypoints[:1]
        self._next_wp, self._speed, self._mode = 0, task.speed_mps, "AUTO"

    def mission_complete(self) -> bool:
        return self._mode == "AUTO" and self._next_wp >= len(self._waypoints)

    def guided_target(
        self,
        lat_deg: float,
        lon_deg: float,
        alt_m: float,
        vel_north_mps: float = 0.0,
        vel_east_mps: float = 0.0,
    ) -> None:
        if self._mode != "GUIDED":
            self.commands.append("guided")
        self._mode = "GUIDED"
        self._target = (*self._frame.to_local(lat_deg, lon_deg), alt_m)

    def return_home(self) -> None:
        self.commands.append("return_home")
        self._mode = "RTL"

    def advance(self, dt_s: float) -> VehicleState:
        if dt_s < 0:
            raise ValueError("time cannot go backwards")
        self._time_s += dt_s
        if not self._armed:
            return self.state
        self._flight_s += dt_s
        self._vel = (0.0, 0.0)

        if self._takeoff_alt is not None:  # climbing straight up
            self._alt = min(self._takeoff_alt, self._alt + self._climb * dt_s)
            if self._alt >= self._takeoff_alt:
                self._takeoff_alt = None
        elif self._mode == "AUTO":
            budget = self._speed * dt_s  # metres that can be flown in this step
            while budget > 1e-9 and self._next_wp < len(self._waypoints):
                east, north, alt = self._waypoints[self._next_wp]
                budget = self._move_towards(east, north, budget, dt_s)
                self._alt = alt
                if (self._east, self._north) == (east, north):
                    self._next_wp += 1
        elif self._mode == "GUIDED" and self._target is not None:
            east, north, alt = self._target
            self._move_towards(east, north, self._guided_speed * dt_s, dt_s)
            self._alt = alt
        elif self._mode == "RTL":
            # Fly home first; whatever time is left in this step is spent descending.
            unused_m = self._move_towards(0.0, 0.0, self._guided_speed * dt_s, dt_s)
            if (self._east, self._north) == (0.0, 0.0):
                descend_s = unused_m / self._guided_speed
                self._alt = max(0.0, self._alt - self._descend * descend_s)
                if self._alt == 0.0:
                    self._armed, self._mode = False, "LAND"
        return self.state

    # -- helpers --------------------------------------------------------------

    def _move_towards(self, east: float, north: float, budget_m: float, dt_s: float) -> float:
        """Move up to ``budget_m`` towards a point. Returns the unused distance."""
        d_east, d_north = east - self._east, north - self._north
        distance = math.hypot(d_east, d_north)
        if distance <= budget_m:
            self._east, self._north = east, north
            moved = distance
        else:
            self._east += d_east / distance * budget_m
            self._north += d_north / distance * budget_m
            moved = budget_m
        if moved > 1e-6:
            self._yaw = math.degrees(math.atan2(d_east, d_north))  # face the way it flies
            if dt_s > 0:
                self._vel = (d_north / distance * moved / dt_s, d_east / distance * moved / dt_s)
        return budget_m - moved

    def teleport(self, lat_deg: float, lon_deg: float, alt_m: float) -> None:
        """TEST HELPER: put the drone somewhere instantly, already flying."""
        self._east, self._north = self._frame.to_local(lat_deg, lon_deg)
        self._alt, self._armed, self._mode, self._takeoff_alt = alt_m, True, "GUIDED", None
