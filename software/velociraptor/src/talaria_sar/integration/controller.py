"""The search loop: joins every phase into one mission.

    probability map -> plan -> upload mission -> fly -> onboard detections
          ^                                                    |
          |                                                    v
       update map <---- nothing found ---- ground verdicts ----+
                                                |
                                            CONFIRMED
                                                v
                              circle the position, alert the operator, WAIT

``MissionController`` owns the loop. It is given the parts and only talks to
them through small interfaces, so each can be swapped:

    vehicle       ``Vehicle``      FakeVehicle (tests) or SitlVehicle (ArduPilot)
    frames        ``FrameSource``  the simulated camera today, a real one later
    search_map    ``SearchMap``    Phase 3 particles + Phase 4 search maths
    detectors     pipeline ``Detector``  stand-in or the Phase 1 models
    observer      ``Observer``     the dashboard (or nothing)

WHAT THE DRONE MAY DO ON ITS OWN is fixed by ``statemachine.TRANSITIONS``:
search, and on a CONFIRMED verdict circle and wait. Accept, reject and "come
home" are human decisions that arrive through ``submit_decision``. The only
thing that overrides the wait is a low battery.

One call to ``step()`` is one tick (0.2 s of flight time by default). ``run()``
just calls ``step()`` until the drone has landed.
"""

from __future__ import annotations

import math
import queue
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from talaria_sar.datatypes import (
    Candidate,
    DroneStatus,
    FramePacket,
    MissionPhase,
    OperatorAction,
    OperatorDecision,
    ProbabilityGrid,
    SearchTask,
    Verdict,
    VerdictStatus,
)
from talaria_sar.geo import LocalFrame
from talaria_sar.integration.searchmap import SearchMap, TrackPoint
from talaria_sar.integration.statemachine import (
    AIRBORNE_PHASES,
    ORBIT_PHASES,
    Event,
    next_phase,
)
from talaria_sar.integration.vehicle import Vehicle, VehicleState
from talaria_sar.pipeline.clock import Clock
from talaria_sar.pipeline.detector import Detector
from talaria_sar.pipeline.eventlog import EventLog
from talaria_sar.pipeline.ground_server import GroundConfig, GroundServer
from talaria_sar.pipeline.link_sim import LinkConfig
from talaria_sar.pipeline.onboard_agent import OnboardAgent, OnboardConfig
from talaria_sar.pipeline.runner import make_simulated_pair
from talaria_sar.planner import DroneState, NoFeasiblePlan, orbit_task, plan_next_task

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MissionConfig:
    """Settings for the search loop. Lines marked ASSUMPTION need real data."""

    # --- Battery ---------------------------------------------------------------
    # The planner's own reserve (PlannerConfig.reserve_s) is kept on top of these.
    endurance_s: float = 1200.0  # ASSUMPTION: 20 minutes of flight per battery
    min_battery_pct: float = 20.0  # ASSUMPTION: fly home below this, if the autopilot reports %
    home_margin_s: float = 15.0  # spare seconds added to the estimated flight home
    descent_mps: float = 1.5  # ASSUMPTION: landing descent speed, for that estimate

    # --- Timing ----------------------------------------------------------------
    tick_s: float = 0.2  # one step of the loop, in flight time
    frame_interval_s: float = 1.0  # one camera frame per second
    status_interval_s: float = 0.5  # telemetry reports to the dashboard

    # --- Circling a confirmed detection ------------------------------------------
    # ASSUMPTION: 10 m keeps the person inside a straight-down camera's picture
    # from 40 m (the picture reaches about 16 m either side on its short side).
    orbit_radius_m: float = 10.0
    orbit_speed_mps: float = 3.0  # ASSUMPTION
    # New confirmed sightings while circling pull the circle's centre towards
    # them (the person drifts). 0.5 = move half way to each new fix.
    orbit_follow_gain: float = 0.5
    orbit_follow_max_m: float = 30.0  # fixes further away than this are another object

    # --- After a human says "not a person" ---------------------------------------
    # Confirmed detections this close to a rejected one are not circled again,
    # otherwise the drone would return to the same buoy for ever.
    # Each rejected position is moved with the drift model's average drift, so a
    # buoy is still recognised after it has floated on. ASSUMPTION: 25 m, and the
    # object drifts like the average person in the map (debris with a different
    # windage will slowly separate from that estimate).
    reject_radius_m: float = 25.0
    # A rejection is forgotten after this long, and the next confirmed detection
    # there alerts the operator again. WHY: a human can reject the real person by
    # mistake, and in SAR a missed person is the worst outcome. A buoy then costs
    # the operator one extra click every few minutes. ASSUMPTION: 3 minutes.
    # None = never forget (one wrong click hides that spot for the whole mission).
    reject_memory_s: float | None = 180.0

    # --- Planning --------------------------------------------------------------
    # If less than this share of the probability is still inside the map, there
    # is nothing sensible to plan: hover and tell the operator.
    min_map_mass: float = 0.02
    # A task that takes this many times its expected duration is abandoned.
    task_timeout_factor: float = 1.6


@dataclass
class Alert:
    """A CONFIRMED detection the operator must decide about."""

    candidate_id: str
    lat_deg: float
    lon_deg: float
    position_error_m: float | None
    ground_score: float
    raised_utc: datetime
    #: awaiting = circling, waiting for the human. accepted / rejected = the
    #: human's answer. left = the drone had to fly home. not_held = seen on the
    #: way home, reported but not circled.
    state: str = "awaiting"
    fixes: int = 1  # confirmed sightings folded into this position so far


@dataclass
class MissionSummary:
    """How a mission went. Returned by ``MissionController.run``."""

    phase: MissionPhase
    elapsed_s: float
    flight_s: float
    tasks_flown: int
    frames: int
    candidates: int
    confirmed: int
    cumulative_pos: float  # chance the searches flown would have found the person
    alerts: list[Alert] = field(default_factory=list)
    events: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Interfaces to the outside
# ---------------------------------------------------------------------------


class FrameSource(Protocol):
    """Where camera frames come from. ``sim_camera.SimCamera`` implements it."""

    def advance(self, dt_s: float) -> None:
        """Let ``dt_s`` seconds pass in the world the camera looks at."""

    def capture(self, state: VehicleState) -> FramePacket:
        """Take one picture from the drone's current pose."""


class Observer:
    """Receives everything worth showing a human. The dashboard subclasses this.

    Every method does nothing by default, so a subclass overrides only what it
    needs and the loop can run with no observer at all.
    """

    def on_status(self, status: DroneStatus) -> None: ...
    def on_grid(self, grid: ProbabilityGrid) -> None: ...
    def on_task(self, task: SearchTask | None) -> None: ...
    def on_detection(self, candidate: Candidate, verdict: Verdict) -> None: ...
    def on_alert(self, alert: Alert) -> None: ...
    def on_event(self, text: str, level: str = "info") -> None: ...


class _MissionClock(Clock):
    """The pipeline's clock, driven by the vehicle's own flight time."""

    def __init__(self, start_utc: datetime) -> None:
        self.elapsed_s = 0.0
        self._start_utc = start_utc

    def now_s(self) -> float:
        return self.elapsed_s

    def utc_now(self) -> datetime:
        return self._start_utc + timedelta(seconds=self.elapsed_s)


#: Phases in which frames are taken and searched for people.
_CAMERA_PHASES = frozenset(
    {
        MissionPhase.SEARCHING,
        MissionPhase.ORBIT_WAIT,
        MissionPhase.ORBIT_HOLD,
        MissionPhase.RETURNING,  # still looking on the way home; it reports but cannot stay
    }
)


@dataclass
class _Orbit:
    """The circle being flown around a confirmed detection."""

    centre_lat_deg: float
    centre_lon_deg: float
    angle_rad: float  # where on the circle the drone should be (0 = north of the centre)


# ---------------------------------------------------------------------------
# The loop
# ---------------------------------------------------------------------------


class MissionController:
    """Runs one search mission. See the module docstring."""

    def __init__(
        self,
        vehicle: Vehicle,
        frames: FrameSource,
        search_map: SearchMap,
        onboard_detector: Detector,
        ground_detector: Detector,
        start_utc: datetime,
        config: MissionConfig | None = None,
        onboard_config: OnboardConfig | None = None,
        ground_config: GroundConfig | None = None,
        uplink: LinkConfig | None = None,
        downlink: LinkConfig | None = None,
        observer: Observer | None = None,
        log_path: Path | None = None,
    ) -> None:
        self.vehicle = vehicle
        self.frames = frames
        self.map = search_map
        self.planner_config = search_map.config
        self.config = config or MissionConfig()
        self.observer = observer or Observer()

        self.clock = _MissionClock(start_utc)
        self.log = EventLog(self.clock, log_path)
        # The two-tier pipeline from Phase 2, on a simulated radio link.
        drone_end, ground_end = make_simulated_pair(self.clock, uplink, downlink)
        self.agent = OnboardAgent(
            onboard_detector,
            drone_end,
            onboard_config,
            self.clock,
            self.log,
            on_verdict=lambda candidate, verdict: self._verdicts.append((candidate, verdict)),
        )
        self.server = GroundServer(ground_detector, ground_end, ground_config, self.clock, self.log)

        self.phase = MissionPhase.IDLE
        self.flight_s = 0.0  # seconds in the air: what the battery estimate uses
        self.tasks_flown = 0
        self.alerts: list[Alert] = []
        self.events: list[str] = []
        #: Operator decisions wait here until the next tick (thread-safe).
        self._decisions: queue.SimpleQueue[OperatorDecision] = queue.SimpleQueue()
        self._verdicts: list[tuple[Candidate, Verdict]] = []
        # Positions the human said "not a person" to: (lat, lon, when).
        self._rejected: list[tuple[float, float, datetime]] = []
        self._task: SearchTask | None = None
        self._task_started_s = 0.0
        self._track: list[TrackPoint] = []  # flown since the map was last updated
        self._orbit: _Orbit | None = None
        self._alert: Alert | None = None  # the one being circled, if any
        self._takeoff_sent = False
        self._hovering_no_plan = False
        self._last_vehicle_s: float | None = None
        self._last_frame_s = -math.inf
        self._last_status_s = -math.inf
        self._home: tuple[float, float] | None = None

    # -- public ---------------------------------------------------------------

    def submit_decision(self, decision: OperatorDecision) -> None:
        """Hand in what the operator pressed. Safe to call from another thread."""
        self._decisions.put(decision)

    def start(self) -> None:
        """Launch: IDLE -> TAKEOFF."""
        if self._fire(Event.START, "mission started"):
            self._say("Mission started: taking off.")

    def run(
        self, max_elapsed_s: float | None = None, stop: threading.Event | None = None
    ) -> MissionSummary:
        """Fly until landed (or until ``max_elapsed_s`` of flight time, or ``stop`` is set)."""
        self.start()
        while self.phase is not MissionPhase.LANDED:
            self.step()
            if stop is not None and stop.is_set():
                break
            if max_elapsed_s is not None and self.clock.elapsed_s >= max_elapsed_s:
                break
        return self.summary()

    def summary(self) -> MissionSummary:
        return MissionSummary(
            phase=self.phase,
            elapsed_s=self.clock.elapsed_s,
            flight_s=self.flight_s,
            tasks_flown=self.tasks_flown,
            frames=self.agent.stats.frames,
            candidates=self.agent.stats.candidates,
            confirmed=self.agent.stats.confirmed,
            cumulative_pos=self.map.cumulative_pos,
            alerts=list(self.alerts),
            events=list(self.events),
        )

    @property
    def remaining_endurance_s(self) -> float:
        """Flight time left in the battery by the simple "20 minutes per pack" estimate."""
        return max(0.0, self.config.endurance_s - self.flight_s)

    # -- one tick -------------------------------------------------------------

    def step(self) -> MissionPhase:
        """Advance the mission by one tick. Returns the phase afterwards."""
        state = self.vehicle.advance(self.config.tick_s)
        dt = 0.0 if self._last_vehicle_s is None else max(0.0, state.time_s - self._last_vehicle_s)
        self._last_vehicle_s = state.time_s
        self.clock.elapsed_s += dt
        self.frames.advance(dt)
        if state.armed:
            self.flight_s += dt
        if self._home is None:
            self._home = (
                (state.home_lat_deg, state.home_lon_deg)
                if state.home_lat_deg is not None and state.home_lon_deg is not None
                else (state.lat_deg, state.lon_deg)
            )

        self._camera(state)
        self.agent.step()  # radio work: send candidates, receive verdicts
        self.server.step()  # ground station: judge candidates, send verdicts
        self._handle_verdicts(state)
        self._handle_decisions(state)
        self._check_battery(state)

        if self.phase is MissionPhase.TAKEOFF:
            self._do_takeoff(state)
        elif self.phase is MissionPhase.SEARCHING:
            self._do_search(state)
        elif self.phase in ORBIT_PHASES:
            self._do_orbit(state, dt)
        elif self.phase is MissionPhase.RETURNING:
            self._do_return(state)

        if self.clock.elapsed_s - self._last_status_s >= self.config.status_interval_s:
            self._last_status_s = self.clock.elapsed_s
            self.observer.on_status(self._status(state))
        return self.phase

    # -- camera and detections --------------------------------------------------

    def _camera(self, state: VehicleState) -> None:
        """Take a frame when one is due and run the onboard detector on it."""
        camera_on = self.phase in _CAMERA_PHASES
        high_enough = state.alt_m >= 0.5 * self.planner_config.altitude_m
        due = self.clock.elapsed_s - self._last_frame_s >= self.config.frame_interval_s
        if not (camera_on and high_enough and due):
            return
        # Keep to the schedule (1.0, 2.0, 3.0 s...) rather than restarting the
        # timer at each tick, which would add up to one tick of delay per frame.
        # After a gap (camera off, or the laptop fell behind) start afresh.
        scheduled = self._last_frame_s + self.config.frame_interval_s
        late_s = self.clock.elapsed_s - scheduled
        self._last_frame_s = (
            scheduled if late_s < self.config.frame_interval_s else self.clock.elapsed_s
        )
        packet = self.frames.capture(state)
        self.agent.process_frame(packet)
        if self.phase is MissionPhase.SEARCHING:
            # The record of where the camera has looked: used to update the map.
            self._track.append(
                TrackPoint(self.clock.utc_now(), state.lat_deg, state.lon_deg, state.alt_m)
            )

    def _handle_verdicts(self, state: VehicleState) -> None:
        verdicts, self._verdicts = self._verdicts, []
        for candidate, verdict in verdicts:
            self.observer.on_detection(candidate, verdict)
            if verdict.status is not VerdictStatus.CONFIRMED:
                continue
            if self.phase is MissionPhase.SEARCHING:
                if self._near_rejected(candidate):
                    self._say(
                        f"Confirmed detection {candidate.candidate_id} not circled: it is within "
                        f"{self.config.reject_radius_m:g} m of one the operator rejected recently."
                    )
                else:
                    self._begin_orbit(candidate, verdict, state)
            elif self.phase in ORBIT_PHASES:
                self._refine_orbit(candidate)
            elif self.phase is MissionPhase.RETURNING:
                alert = self._make_alert(candidate, verdict, state="not_held")
                self.alerts.append(alert)
                self.observer.on_alert(alert)
                self._say(
                    "Confirmed detection on the way home at "
                    f"{alert.lat_deg:.6f}, {alert.lon_deg:.6f}. Reported, but the drone "
                    "cannot stay (battery or operator command).",
                    "warning",
                )

    def _make_alert(self, candidate: Candidate, verdict: Verdict, state: str) -> Alert:
        return Alert(
            candidate_id=candidate.candidate_id,
            lat_deg=candidate.est_lat_deg,
            lon_deg=candidate.est_lon_deg,
            position_error_m=candidate.est_position_error_m,
            ground_score=verdict.ground_score,
            raised_utc=self.clock.utc_now(),
            state=state,
        )

    def _near_rejected(self, candidate: Candidate) -> bool:
        """True if this detection is (probably) an object the operator recently rejected."""
        now = self.clock.utc_now()
        memory_s = self.config.reject_memory_s
        if memory_s is not None:
            self._rejected = [r for r in self._rejected if (now - r[2]).total_seconds() < memory_s]
        for lat, lon, when in self._rejected:
            # Where that object has drifted to since it was rejected.
            drift_east, drift_north = self.map.mean_drift_m(when, now)
            east, north = LocalFrame(lat, lon).to_local(
                candidate.est_lat_deg, candidate.est_lon_deg
            )
            if math.hypot(east - drift_east, north - drift_north) <= self.config.reject_radius_m:
                return True
        return False

    # -- circling a confirmed detection ------------------------------------------

    def _begin_orbit(self, candidate: Candidate, verdict: Verdict, state: VehicleState) -> None:
        if not self._fire(Event.CONFIRMED, f"candidate {candidate.candidate_id} confirmed"):
            return
        centre = (candidate.est_lat_deg, candidate.est_lon_deg)
        east, north = LocalFrame(*centre).to_local(state.lat_deg, state.lon_deg)
        # Join the circle at the point nearest to where the drone already is.
        self._orbit = _Orbit(*centre, angle_rad=math.atan2(east, north))
        self._alert = self._make_alert(candidate, verdict, state="awaiting")
        self.alerts.append(self._alert)
        self._task = None
        self.observer.on_task(
            orbit_task(
                *centre,
                self.planner_config,
                now_utc=self.clock.utc_now(),
                radius_m=self.config.orbit_radius_m,
            )
        )
        self.observer.on_alert(self._alert)
        self._say(
            f"CONFIRMED detection at {centre[0]:.6f}, {centre[1]:.6f} "
            f"(ground score {verdict.ground_score:.2f}). Circling and waiting for the operator.",
            "alert",
        )

    def _refine_orbit(self, candidate: Candidate) -> None:
        """A new confirmed sighting while circling: nudge the circle towards it."""
        orbit, alert = self._orbit, self._alert
        if orbit is None or alert is None:
            return
        frame = LocalFrame(orbit.centre_lat_deg, orbit.centre_lon_deg)
        east, north = frame.to_local(candidate.est_lat_deg, candidate.est_lon_deg)
        if math.hypot(east, north) > self.config.orbit_follow_max_m:
            return  # too far away to be the same object
        gain = self.config.orbit_follow_gain
        orbit.centre_lat_deg, orbit.centre_lon_deg = frame.to_latlon(gain * east, gain * north)
        alert.lat_deg, alert.lon_deg = orbit.centre_lat_deg, orbit.centre_lon_deg
        alert.fixes += 1
        self.observer.on_alert(alert)

    def _do_orbit(self, state: VehicleState, dt: float) -> None:
        orbit = self._orbit
        if orbit is None:
            return
        radius, speed = self.config.orbit_radius_m, self.config.orbit_speed_mps
        orbit.angle_rad += speed / radius * dt  # clockwise seen from above
        east = radius * math.sin(orbit.angle_rad)
        north = radius * math.cos(orbit.angle_rad)
        lat, lon = LocalFrame(orbit.centre_lat_deg, orbit.centre_lon_deg).to_latlon(east, north)
        self.vehicle.guided_target(
            lat,
            lon,
            self.planner_config.altitude_m,
            # The target point's own velocity: along the circle.
            vel_north_mps=-speed * math.sin(orbit.angle_rad),
            vel_east_mps=speed * math.cos(orbit.angle_rad),
        )

    # -- the operator -----------------------------------------------------------

    def _handle_decisions(self, state: VehicleState) -> None:
        while True:
            try:
                decision = self._decisions.get_nowait()
            except queue.Empty:
                return
            self.log.write("mission", "operator_decision", action=decision.action.value,
                           candidate_id=decision.candidate_id)  # fmt: skip
            if decision.action is OperatorAction.RETURN_HOME:
                if self._fire(Event.OPERATOR_RETURN_HOME, "operator command"):
                    self._begin_return("the operator ordered it")
                continue

            alert = self._alert
            if alert is None or decision.candidate_id != alert.candidate_id:
                self._say(
                    f"Operator decision '{decision.action.value}' ignored: it does not match "
                    "the detection being circled.",
                    "warning",
                )
                continue
            if decision.action is OperatorAction.ACCEPT:
                if self._fire(Event.OPERATOR_ACCEPT, "operator accepted"):
                    alert.state = "accepted"
                    self.observer.on_alert(alert)
                    self._say(
                        "Operator ACCEPTED the detection. Holding over the position and "
                        "reporting it until told otherwise or the battery runs low.",
                        "alert",
                    )
            elif decision.action is OperatorAction.REJECT and self._fire(
                Event.OPERATOR_REJECT, "operator rejected"
            ):
                alert.state = "rejected"
                self.observer.on_alert(alert)
                self._rejected.append((alert.lat_deg, alert.lon_deg, self.clock.utc_now()))
                self._alert = self._orbit = None
                # The sea flown over before the false alarm was searched: count it.
                self._apply_track("the operator rejected the detection")
                self._say("Operator REJECTED the detection. Back to searching.")

    # -- battery and going home ---------------------------------------------------

    def _check_battery(self, state: VehicleState) -> None:
        if self.phase not in AIRBORNE_PHASES or self._home is None:
            return
        east, north = LocalFrame(*self._home).to_local(state.lat_deg, state.lon_deg)
        time_home_s = (
            math.hypot(east, north) / self.planner_config.speed_mps
            + max(0.0, state.alt_m) / self.config.descent_mps
            + self.config.home_margin_s
        )
        spare_s = self.remaining_endurance_s - self.planner_config.reserve_s - time_home_s
        reason = None
        if spare_s <= 0.0:
            reason = (
                f"{self.remaining_endurance_s:.0f} s of battery left, {time_home_s:.0f} s "
                f"needed to get home, {self.planner_config.reserve_s:.0f} s reserve"
            )
        elif state.battery_pct is not None and state.battery_pct <= self.config.min_battery_pct:
            reason = f"the autopilot reports {state.battery_pct:.0f} % battery"
        if reason and self._fire(Event.LOW_BATTERY, reason):
            self._begin_return(f"low battery ({reason})")

    def _begin_return(self, why: str) -> None:
        if self._alert is not None and self._alert.state in ("awaiting", "accepted"):
            self._alert.state = "left"
            self.observer.on_alert(self._alert)
            self._say(
                f"LEAVING the detection at {self._alert.lat_deg:.6f}, "
                f"{self._alert.lon_deg:.6f}: {why}. Last known position kept on the map.",
                "alert",
            )
        self._alert = self._orbit = None
        self._apply_track("the drone is returning home")
        self._task = None
        self.observer.on_task(None)
        self.vehicle.return_home()
        self._say(f"Returning home: {why}.", "warning")

    def _do_return(self, state: VehicleState) -> None:
        if not state.armed and state.alt_m < 1.0 and self._fire(Event.LANDED, "on the ground"):
            self._say("Landed. Mission over.")

    # -- taking off and searching -------------------------------------------------

    def _do_takeoff(self, state: VehicleState) -> None:
        altitude = self.planner_config.altitude_m
        if not self._takeoff_sent:
            self._takeoff_sent = True
            self.vehicle.start_takeoff(altitude)
        elif state.alt_m >= altitude - 2.0 and self._fire(Event.AIRBORNE, "at search altitude"):
            self._say(f"At {altitude:g} m. Starting the search.")

    def _do_search(self, state: VehicleState) -> None:
        if self._task is None:
            self._plan(state)
            return
        expected_s = self._task.expected_duration_s or 0.0
        timed_out = expected_s > 0 and (
            self.clock.elapsed_s - self._task_started_s
            > self.config.task_timeout_factor * expected_s + 60.0
        )
        if timed_out:
            self._say(f"Task {self._task.task_id} is taking too long: re-planning.", "warning")
        if timed_out or self.vehicle.mission_complete():
            self.tasks_flown += 1
            self._apply_track(f"task {self._task.task_id} finished with nothing found")
            self._task = None
            self._plan(state)

    def _apply_track(self, why: str) -> None:
        """Tell the map about the sea flown over since the last update, then forget the track."""
        if len(self._track) >= 2:
            update = self.map.apply_search(self._track)
            self.log.write(
                "mission",
                "map_updated",
                why=why,
                probability_covered=round(update.probability_covered, 4),
                track_m=round(update.track_length_m, 1),
                cumulative_pos=round(self.map.cumulative_pos, 4),
            )
            self._say(
                f"Map updated ({why}): that search had a {update.probability_covered:.0%} chance "
                f"of seeing the person; {self.map.cumulative_pos:.0%} over all searches so far."
            )
        self._track = []

    def _plan(self, state: VehicleState) -> None:
        """Ask Phase 4 for the next task on the current map and send it to the drone."""
        now = self.clock.utc_now()
        grid = self.map.grid_at(now)
        self.observer.on_grid(grid)
        if 1.0 - grid.prob_outside < self.config.min_map_mass:
            if not self._hovering_no_plan:
                self._hovering_no_plan = True
                self.vehicle.hold()
                self._say(
                    "Nothing left to plan: almost all of the probability is outside the map. "
                    "Hovering. Operator: order a return, or widen the search area.",
                    "alert",
                )
            return
        home = self._home or (state.lat_deg, state.lon_deg)
        drone = DroneState(
            lat_deg=state.lat_deg,
            lon_deg=state.lon_deg,
            remaining_endurance_s=self.remaining_endurance_s,
            home_lat_deg=home[0],
            home_lon_deg=home[1],
        )
        try:
            result = plan_next_task(grid, drone, self.planner_config, now_utc=now)
        except NoFeasiblePlan as reason:
            # No search fits in what is left of the battery: that IS the low-battery case.
            if self._fire(Event.LOW_BATTERY, f"no search fits: {reason}"):
                self._begin_return("no further search fits in the remaining battery")
            return
        self._hovering_no_plan = False
        task = result.task
        self.vehicle.fly_mission(task)
        self._task, self._task_started_s = task, self.clock.elapsed_s
        self._track = [TrackPoint(now, state.lat_deg, state.lon_deg, state.alt_m)]
        self.observer.on_task(task)
        self.log.write(
            "mission",
            "task_started",
            task_id=task.task_id,
            pattern=task.pattern.value,
            waypoints=len(task.waypoints),
            expected_s=round(task.expected_duration_s or 0.0, 1),
            pos=round(task.probability_of_success or 0.0, 4),
        )
        self._say(
            f"New task: {task.pattern.value}, {len(task.waypoints)} waypoints, about "
            f"{(task.expected_duration_s or 0) / 60:.1f} min, "
            f"{task.probability_of_success or 0:.0%} chance of success."
        )

    # -- small helpers ----------------------------------------------------------

    def _fire(self, event: Event, why: str) -> bool:
        """Apply an event to the state machine. Returns True if the phase changed."""
        new_phase = next_phase(self.phase, event)
        if new_phase is None:
            return False
        self.log.write(
            "mission",
            "phase",
            trigger=event.value,
            old=self.phase.value,
            new=new_phase.value,
            why=why,
        )
        self.phase = new_phase
        self._last_status_s = -math.inf  # report the new phase at the end of this tick
        return True

    def _say(self, text: str, level: str = "info") -> None:
        self.events.append(text)
        self.log.write("mission", "note", level=level, text=text)
        self.observer.on_event(text, level)

    def _status(self, state: VehicleState) -> DroneStatus:
        home = self._home or (None, None)
        return DroneStatus(
            timestamp_utc=self.clock.utc_now(),
            lat_deg=state.lat_deg,
            lon_deg=state.lon_deg,
            alt_m=state.alt_m,
            yaw_deg=state.yaw_deg % 360.0,
            vel_north_mps=state.vel_north_mps,
            vel_east_mps=state.vel_east_mps,
            armed=state.armed,
            flight_mode=state.mode,
            phase=self.phase,
            battery_remaining_pct=(
                None if state.battery_pct is None else min(100.0, max(0.0, state.battery_pct))
            ),
            remaining_endurance_s=self.remaining_endurance_s,
            home_lat_deg=home[0],
            home_lon_deg=home[1],
            task_id=self._task.task_id if self._task else None,
        )
