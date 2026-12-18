"""ArduPilot SITL: the real ArduCopter flight software, flying a simulated quadcopter.

SITL ("software in the loop") is ArduPilot compiled to run on the laptop. It
is the same code that runs on a flight controller, attached to a physics
simulation instead of real motors and sensors. We talk to it over MAVLink with
pymavlink, exactly as a ground station talks to a real drone.

Two classes:

* ``SitlProcess``  starts and stops the ``arducopter`` program.
* ``SitlVehicle``  the ``Vehicle`` interface on top of a MAVLink connection.
                   Point it at a real flight controller's address and the same
                   code would fly a real drone (NOT tested on hardware).

WHERE THE PROGRAM COMES FROM. ArduPilot is not a Python package: it is built
from source once (see ``integration/README.md``). This file looks for it at
``$TALARIA_SITL_BIN``, then ``~/ardupilot/build/sitl/bin/arducopter``.
"""

from __future__ import annotations

import math
import os
import subprocess
import time
from pathlib import Path

from talaria_sar.datatypes import SearchTask
from talaria_sar.integration.vehicle import Vehicle, VehicleError, VehicleState

SITL_BIN_ENV = "TALARIA_SITL_BIN"
ARDUPILOT_DIR_ENV = "TALARIA_ARDUPILOT_DIR"
DEFAULT_ARDUPILOT_DIR = Path.home() / "ardupilot"
#: Our own parameter overrides, loaded on top of ArduPilot's copter defaults.
PARAM_FILE = Path(__file__).resolve().parent / "sitl_params.parm"
DEFAULT_ADDRESS = "tcp:127.0.0.1:5760"

HOW_TO_BUILD = (
    "ArduPilot SITL was not found. Build it once (about 10 minutes):\n"
    "    see src/talaria_sar/integration/README.md, section 'Installing ArduPilot SITL'\n"
    f"or point {SITL_BIN_ENV} at an existing arducopter program."
)


def ardupilot_dir() -> Path:
    return Path(os.environ.get(ARDUPILOT_DIR_ENV, DEFAULT_ARDUPILOT_DIR)).expanduser()


def find_sitl_binary() -> Path | None:
    """Path of the ``arducopter`` SITL program, or None if it has not been built."""
    candidates = []
    if os.environ.get(SITL_BIN_ENV):
        candidates.append(Path(os.environ[SITL_BIN_ENV]).expanduser())
    candidates.append(ardupilot_dir() / "build" / "sitl" / "bin" / "arducopter")
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return path
    return None


class SitlProcess:
    """Runs the ``arducopter`` simulator as a child program.

        with SitlProcess(home_lat, home_lon, run_dir=Path("out.nosync/sitl")) as sitl:
            vehicle = SitlVehicle(sitl.address)
            ...

    ``speedup`` makes simulated time run faster than real time (5 = five times).
    SITL keeps its settings and logs in ``run_dir``; each start wipes the
    settings so every run begins from the same parameters.
    """

    def __init__(
        self,
        home_lat_deg: float,
        home_lon_deg: float,
        run_dir: Path,
        speedup: float = 5.0,
        binary: Path | None = None,
    ) -> None:
        self.home = (home_lat_deg, home_lon_deg)
        self.run_dir = Path(run_dir)
        self.speedup = speedup
        self.binary = binary or find_sitl_binary()
        self.address = DEFAULT_ADDRESS
        self._process: subprocess.Popen | None = None
        self._log = None

    def start(self) -> None:
        if self.binary is None:
            raise FileNotFoundError(HOW_TO_BUILD)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        defaults = [ardupilot_dir() / "Tools" / "autotest" / "default_params" / "copter.parm"]
        defaults = [str(p) for p in [*defaults, PARAM_FILE] if p.is_file()]
        command = [
            str(self.binary),
            "--model", "quad",
            "--speedup", f"{self.speedup:g}",
            # home = latitude, longitude, altitude above sea level, heading
            "--home", f"{self.home[0]:.7f},{self.home[1]:.7f},0,0",
            "--defaults", ",".join(defaults),
            "--wipe",  # forget parameters saved by an earlier run
            "-I0",
        ]  # fmt: skip
        self._log = (self.run_dir / "arducopter.log").open("w")
        self._process = subprocess.Popen(  # noqa: S603 - our own built program
            command, cwd=self.run_dir, stdout=self._log, stderr=subprocess.STDOUT
        )
        time.sleep(1.0)  # give it a moment to open its network port
        if self._process.poll() is not None:
            raise VehicleError(
                f"arducopter stopped straight away. See {self.run_dir / 'arducopter.log'}"
            )

    def stop(self) -> None:
        if self._process is not None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
            self._process = None
        if self._log is not None:
            self._log.close()
            self._log = None

    def __enter__(self) -> SitlProcess:
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.stop()


class SitlVehicle(Vehicle):
    """The ``Vehicle`` interface over MAVLink (ArduCopter, in SITL or for real)."""

    #: Give up if the autopilot sends nothing for this many REAL seconds.
    SILENCE_LIMIT_S = 20.0

    def __init__(self, address: str = DEFAULT_ADDRESS, stream_hz: int = 10) -> None:
        self.address = address
        self.stream_hz = stream_hz
        self._link = None
        self._mav = None  # pymavlink's module of MAVLink constants
        self._boot_s0: float | None = None  # autopilot clock at connect
        self._s: dict = {"time_s": 0.0, "mode": "UNKNOWN", "armed": False}
        self._have_position = False
        self._mission_items = 0
        self._mission_seq = 0
        self._mission_reached = -1
        self._last_heartbeat_wall = 0.0
        #: Text messages from the autopilot ("PreArm: ...", "Mission: 3 WP"). Newest last.
        self.status_texts: list[str] = []

    # -- connecting -----------------------------------------------------------

    def connect(self, timeout_s: float = 60.0) -> None:
        from pymavlink import mavutil

        self._mav = mavutil.mavlink
        deadline = time.monotonic() + timeout_s
        last_error: Exception | None = None
        # SITL can drop the very first connection while it starts up, so retry.
        while time.monotonic() < deadline:
            try:
                self._link = mavutil.mavlink_connection(self.address, source_system=255)
                if self._link.wait_heartbeat(timeout=10) is None:
                    raise VehicleError("no heartbeat from the autopilot")
                self._ask_for_telemetry()
                self._pump_until(lambda: self._have_position, 20.0, "a position report")
                return
            except (OSError, VehicleError) as error:
                last_error = error
                time.sleep(1.0)
        raise VehicleError(f"could not connect to {self.address}: {last_error}")

    def _ask_for_telemetry(self) -> None:
        """Ask the autopilot to send position, attitude, battery... ``stream_hz`` times a second."""
        self._link.mav.request_data_stream_send(
            self._link.target_system,
            self._link.target_component,
            self._mav.MAV_DATA_STREAM_ALL,
            self.stream_hz,
            1,
        )

    def close(self) -> None:
        if self._link is not None:
            self._link.close()
            self._link = None

    # -- reading telemetry ----------------------------------------------------

    @property
    def state(self) -> VehicleState:
        s = self._s
        return VehicleState(
            time_s=s["time_s"],
            lat_deg=s.get("lat", 0.0),
            lon_deg=s.get("lon", 0.0),
            alt_m=s.get("alt", 0.0),
            yaw_deg=s.get("yaw", 0.0),
            roll_deg=s.get("roll", 0.0),
            pitch_deg=s.get("pitch", 0.0),
            vel_north_mps=s.get("vn", 0.0),
            vel_east_mps=s.get("ve", 0.0),
            armed=s["armed"],
            mode=s["mode"],
            battery_pct=s.get("battery"),
            home_lat_deg=s.get("home_lat"),
            home_lon_deg=s.get("home_lon"),
        )

    def _handle(self, msg) -> None:
        """Fold one MAVLink message into the latest-known state."""
        kind = msg.get_type()
        s = self._s
        if kind == "GLOBAL_POSITION_INT":
            boot_s = msg.time_boot_ms / 1000.0
            if self._boot_s0 is None:
                self._boot_s0 = boot_s
            s["time_s"] = boot_s - self._boot_s0
            s["lat"], s["lon"] = msg.lat / 1e7, msg.lon / 1e7
            s["alt"] = msg.relative_alt / 1000.0  # millimetres above home
            s["vn"], s["ve"] = msg.vx / 100.0, msg.vy / 100.0  # cm/s north, east
            # Before the GPS has a fix the autopilot reports latitude 0, longitude 0.
            self._have_position = self._have_position or (msg.lat != 0 or msg.lon != 0)
        elif kind == "ATTITUDE":
            s["roll"], s["pitch"] = math.degrees(msg.roll), math.degrees(msg.pitch)
            s["yaw"] = math.degrees(msg.yaw) % 360.0
        elif kind == "HEARTBEAT":
            if msg.type != self._mav.MAV_TYPE_GCS:  # ignore ground stations' own heartbeats
                s["armed"] = bool(msg.base_mode & self._mav.MAV_MODE_FLAG_SAFETY_ARMED)
                s["mode"] = self._link.flightmode
        elif kind == "SYS_STATUS":
            s["battery"] = float(msg.battery_remaining) if msg.battery_remaining >= 0 else None
        elif kind == "HOME_POSITION":
            s["home_lat"], s["home_lon"] = msg.latitude / 1e7, msg.longitude / 1e7
        elif kind == "MISSION_CURRENT":
            self._mission_seq = msg.seq
        elif kind == "MISSION_ITEM_REACHED":
            self._mission_reached = max(self._mission_reached, msg.seq)
        elif kind == "STATUSTEXT":
            self.status_texts.append(msg.text)
            del self.status_texts[:-200]

    def _send_heartbeat(self) -> None:
        """Tell the autopilot a ground station is alive (once per real second)."""
        now = time.monotonic()
        if now - self._last_heartbeat_wall >= 1.0:
            self._last_heartbeat_wall = now
            self._link.mav.heartbeat_send(
                self._mav.MAV_TYPE_GCS, self._mav.MAV_AUTOPILOT_INVALID, 0, 0, 0
            )

    def _read(self, wait_s: float) -> object | None:
        """Read one message (waiting up to ``wait_s`` real seconds) and handle it."""
        self._send_heartbeat()
        msg = self._link.recv_match(blocking=wait_s > 0, timeout=wait_s or None)
        if msg is not None:
            self._handle(msg)
        return msg

    def _drain(self) -> None:
        """Handle everything already waiting in the socket, without waiting for more."""
        while self._read(0.0) is not None:
            pass

    def _pump_until(self, done, sim_timeout_s: float, what: str, on_message=None) -> None:
        """Keep reading until ``done()`` is true. Times out in simulated seconds.

        ``on_message`` is called with every message read while waiting, for
        callers that are looking for a particular reply.
        """
        start_s = self._s["time_s"]
        last_message_wall = time.monotonic()
        while not done():
            msg = self._read(0.5)
            if msg is not None:
                last_message_wall = time.monotonic()
                if on_message is not None:
                    on_message(msg)
            elif time.monotonic() - last_message_wall > self.SILENCE_LIMIT_S:
                raise VehicleError(f"the autopilot went silent while waiting for {what}")
            if self._have_position and self._s["time_s"] - start_s > sim_timeout_s:
                raise VehicleError(f"timed out waiting for {what}. Last messages: {self.recent()}")

    def recent(self, n: int = 4) -> str:
        return " | ".join(self.status_texts[-n:]) or "(none)"

    def advance(self, dt_s: float) -> VehicleState:
        self._drain()  # catch up first: we may already be late
        target_s = self._s["time_s"] + dt_s
        last_message_wall = time.monotonic()
        while self._s["time_s"] < target_s:
            if self._read(0.5) is not None:
                last_message_wall = time.monotonic()
            elif time.monotonic() - last_message_wall > self.SILENCE_LIMIT_S:
                raise VehicleError("the autopilot stopped sending telemetry")
        return self.state

    # -- commands -------------------------------------------------------------

    def _command(self, command: int, *params: float, what: str) -> None:
        """Send a MAVLink command and wait for the autopilot to accept it."""
        padded = [*params, *([0.0] * (7 - len(params)))]
        link = self._link
        for _attempt in range(3):
            link.mav.command_long_send(
                link.target_system, link.target_component, command, 0, *padded
            )
            answer: dict = {}

            def look_for_ack(msg, answer=answer) -> None:
                if msg.get_type() == "COMMAND_ACK" and msg.command == command:
                    answer["result"] = msg.result

            try:
                self._pump_until(
                    lambda answer=answer: "result" in answer,
                    5.0,
                    f"an answer to '{what}'",
                    on_message=look_for_ack,
                )
            except VehicleError:
                continue  # no answer: send it again
            if answer["result"] == self._mav.MAV_RESULT_ACCEPTED:
                return
            raise VehicleError(f"the autopilot refused '{what}'. Last messages: {self.recent()}")
        raise VehicleError(f"no answer to '{what}' after 3 tries")

    def _set_mode(self, mode: str, wait: bool = True) -> None:
        if mode not in self._link.mode_mapping():
            raise VehicleError(f"this autopilot has no mode called {mode}")
        self._link.set_mode(mode)
        if wait:
            self._pump_until(lambda: self._s["mode"] == mode, 10.0, f"mode {mode}")

    def start_takeoff(self, alt_m: float) -> None:
        self._set_mode("GUIDED")
        # Arming is refused until the autopilot's position estimate has settled
        # (about 20 to 30 simulated seconds after start). Keep asking.
        start_s = self._s["time_s"]
        while not self._s["armed"]:
            try:
                self._command(self._mav.MAV_CMD_COMPONENT_ARM_DISARM, 1, what="arm")
                self._pump_until(lambda: self._s["armed"], 5.0, "the motors to arm")
            except VehicleError:
                if self._s["time_s"] - start_s > 120.0:
                    raise VehicleError(
                        f"could not arm within 2 minutes. Last messages: {self.recent()}"
                    ) from None
                self.advance(2.0)
        self._command(
            self._mav.MAV_CMD_NAV_TAKEOFF, 0, 0, 0, 0, 0, 0, alt_m, what=f"take off to {alt_m} m"
        )

    def fly_mission(self, task: SearchTask) -> None:
        # Phase 4 already knows how to turn a SearchTask into MAVLink mission
        # items (home, speed, waypoints, then "loiter here and wait").
        from talaria_sar.planner.mission import task_to_mission

        s = self._s
        home = (s["home_lat"], s["home_lon"]) if "home_lat" in s else None
        items = task_to_mission(task, home_latlon=home, orbit_radius_m=task.orbit_radius_m or 10.0)
        self._upload(items)
        self._mission_items = items.count()
        self._mission_seq, self._mission_reached = 0, -1
        # Start from item 1 (item 0 is the home position, not a place to fly to).
        self._link.mav.mission_set_current_send(
            self._link.target_system, self._link.target_component, 1
        )
        self._set_mode("AUTO")

    def _upload(self, items) -> None:
        """The MAVLink mission upload conversation: we say how many, it asks for each."""
        link, mav = self._link, self._mav
        count = items.count()
        link.mav.mission_count_send(link.target_system, link.target_component, count)
        finished: dict = {}

        def conversation(msg) -> None:
            kind = msg.get_type()
            if kind in ("MISSION_REQUEST_INT", "MISSION_REQUEST"):
                item = items.wp(msg.seq)
                link.mav.mission_item_int_send(
                    link.target_system,
                    link.target_component,
                    msg.seq,
                    item.frame,
                    item.command,
                    0,  # current
                    1,  # autocontinue
                    item.param1,
                    item.param2,
                    item.param3,
                    item.param4,
                    int(round(item.x * 1e7)),  # latitude in 1e-7 degrees
                    int(round(item.y * 1e7)),  # longitude
                    item.z,
                )
            elif kind == "MISSION_ACK":
                finished["result"] = msg.type

        self._pump_until(
            lambda: "result" in finished,
            20.0,
            "the mission upload to finish",
            on_message=conversation,
        )
        if finished["result"] != mav.MAV_MISSION_ACCEPTED:
            raise VehicleError(
                f"the autopilot rejected the mission (code {finished['result']}). "
                f"Last messages: {self.recent()}"
            )

    def mission_complete(self) -> bool:
        # The last item is "loiter and wait". The mission is complete when the
        # autopilot has moved on to it, i.e. the last real waypoint was reached.
        if self._mission_items < 2 or self._s["mode"] != "AUTO":
            return False
        last = self._mission_items - 1
        return self._mission_seq >= last or self._mission_reached >= last - 1

    def guided_target(
        self,
        lat_deg: float,
        lon_deg: float,
        alt_m: float,
        vel_north_mps: float = 0.0,
        vel_east_mps: float = 0.0,
    ) -> None:
        if self._s["mode"] != "GUIDED":
            self._set_mode("GUIDED", wait=False)
        mav = self._mav
        # "Use position and velocity; ignore the acceleration and yaw fields."
        type_mask = (
            mav.POSITION_TARGET_TYPEMASK_AX_IGNORE
            | mav.POSITION_TARGET_TYPEMASK_AY_IGNORE
            | mav.POSITION_TARGET_TYPEMASK_AZ_IGNORE
            | mav.POSITION_TARGET_TYPEMASK_YAW_IGNORE
            | mav.POSITION_TARGET_TYPEMASK_YAW_RATE_IGNORE
        )
        self._link.mav.set_position_target_global_int_send(
            0,
            self._link.target_system,
            self._link.target_component,
            mav.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,
            type_mask,
            int(round(lat_deg * 1e7)),
            int(round(lon_deg * 1e7)),
            alt_m,
            vel_north_mps,
            vel_east_mps,
            0.0,  # no vertical speed
            0.0, 0.0, 0.0,  # acceleration (ignored)
            0.0, 0.0,  # yaw, yaw rate (ignored)
        )  # fmt: skip

    def return_home(self) -> None:
        self._set_mode("RTL")
