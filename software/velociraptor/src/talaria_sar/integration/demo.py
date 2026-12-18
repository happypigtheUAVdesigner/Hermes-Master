"""One-command demo of the whole system: ``uv run sar-full-demo``.

THE STORY. A person went into the sea near the simulator's origin in the
Singapore Strait. A rescue boat launches the drone some minutes later from a
few hundred metres away. Then, with no further help:

  1. Phase 3 drifts thousands of "possible persons" forward (OpenDrift Leeway).
  2. Phase 4 picks the search with the best chance of success per minute.
  3. ArduPilot (SITL) takes off and flies it as a real MAVLink mission.
  4. The simulated camera renders what the drone sees, with the drifting person.
  5. Phase 2's onboard agent flags candidates; the ground server confirms or rejects.
  6. Nothing found -> the searched sea is taken out of the map -> re-plan.
  7. CONFIRMED -> circle the person, alert the operator on the dashboard, WAIT.
  8. Accept / Reject / Return home are the operator's buttons. Low battery -> home.

The dashboard opens in your browser at http://127.0.0.1:8765.

    uv run sar-full-demo                          # you are the operator
    uv run sar-full-demo --operator reject-then-accept   # unattended run, scripted operator
    uv run sar-full-demo --vehicle fake           # no ArduPilot needed (a moving point)
    uv run sar-full-demo --help                   # everything else

WHAT IS REAL AND WHAT IS NOT (also printed at the start of every run):
real ArduCopter flight code, real MAVLink, real OpenDrift drift model, the real
planner and pipeline code. NOT real: the sea pictures and swimmer (drawn
placeholders unless real photos are in the asset folders), the detectors
(colour-blob stand-in unless trained Phase 1 weights are present), the radio
link (simulated), the weather (constant wind and current).
"""

from __future__ import annotations

import argparse
import json
import math
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from talaria_sar.datatypes import (
    Candidate,
    DroneStatus,
    OperatorAction,
    OperatorDecision,
    Verdict,
    VerdictStatus,
)
from talaria_sar.drift.inputs import ConstantCurrent, ConstantWind, DriftInputs, PointDatum
from talaria_sar.geo import LocalFrame
from talaria_sar.integration.controller import (
    Alert,
    MissionConfig,
    MissionController,
    MissionSummary,
    Observer,
)
from talaria_sar.integration.searchmap import SearchMap
from talaria_sar.integration.sim_camera import SimCamera
from talaria_sar.integration.vehicle import FakeVehicle, Vehicle
from talaria_sar.pipeline.detector import assets_for, make_detector
from talaria_sar.pipeline.ground_server import GroundConfig
from talaria_sar.pipeline.onboard_agent import OnboardConfig
from talaria_sar.planner import PlannerConfig
from talaria_sar.sim.config import SimConfig
from talaria_sar.sim.world import SimWorld

OUTPUT_DIR = Path(__file__).resolve().parents[3] / "out.nosync" / "integration"

#: A confirmed fix further than this from the true person counts as a false confirmation.
SCORING_RADIUS_M = 25.0


# ---------------------------------------------------------------------------
# Small observers used by the demo
# ---------------------------------------------------------------------------


class FanOut(Observer):
    """Passes every report on to several observers."""

    def __init__(self, *observers: Observer) -> None:
        self.observers = observers

    def on_status(self, status):
        for o in self.observers:
            o.on_status(status)

    def on_grid(self, grid):
        for o in self.observers:
            o.on_grid(grid)

    def on_task(self, task):
        for o in self.observers:
            o.on_task(task)

    def on_detection(self, candidate, verdict):
        for o in self.observers:
            o.on_detection(candidate, verdict)

    def on_alert(self, alert):
        for o in self.observers:
            o.on_alert(alert)

    def on_event(self, text, level="info"):
        for o in self.observers:
            o.on_event(text, level)


class ConsolePrinter(Observer):
    """Prints the mission's notes in the terminal, with simulated time."""

    def __init__(self) -> None:
        self._utc: datetime | None = None

    def on_status(self, status: DroneStatus) -> None:
        self._utc = status.timestamp_utc

    def on_event(self, text: str, level: str = "info") -> None:
        stamp = f"{self._utc:%H:%M:%S}" if self._utc else "--:--:--"
        marker = {"alert": "!!", "warning": " !", "operator": ">>"}.get(level, "  ")
        print(f"  [{stamp} UTC] {marker} {text}", flush=True)


class ScriptedOperator(Observer):
    """Stands in for the human, for unattended runs. NEVER part of the real system.

    ``accept``              accept every confirmed detection after ``delay_s``.
    ``reject-then-accept``  reject the first one (to exercise the Reject path),
                            accept the next.
    After accepting, it orders the drone home ``hold_s`` later, which ends the run.
    """

    def __init__(self, mode: str, submit, delay_s: float = 15.0, hold_s: float = 60.0) -> None:
        self.mode, self.submit = mode, submit
        self.delay_s, self.hold_s = delay_s, hold_s
        self._pending: list[tuple[datetime, OperatorAction, str | None]] = []
        self._answered: set[str] = set()
        self._rejected_once = False

    def on_alert(self, alert: Alert) -> None:
        if alert.state != "awaiting" or alert.candidate_id in self._answered:
            return
        self._answered.add(alert.candidate_id)
        reject = self.mode == "reject-then-accept" and not self._rejected_once
        self._rejected_once = self._rejected_once or reject
        action = OperatorAction.REJECT if reject else OperatorAction.ACCEPT
        when = alert.raised_utc + timedelta(seconds=self.delay_s)
        self._pending.append((when, action, alert.candidate_id))
        if action is OperatorAction.ACCEPT:
            when_home = when + timedelta(seconds=self.hold_s)
            self._pending.append((when_home, OperatorAction.RETURN_HOME, None))

    def on_status(self, status: DroneStatus) -> None:
        due = [p for p in self._pending if p[0] <= status.timestamp_utc]
        self._pending = [p for p in self._pending if p[0] > status.timestamp_utc]
        for _when, action, candidate_id in due:
            self.submit(
                OperatorDecision(
                    timestamp_utc=status.timestamp_utc,
                    action=action,
                    candidate_id=candidate_id,
                    note="scripted operator (demo only)",
                )
            )


@dataclass
class Scorekeeper(Observer):
    """Collects what is needed to score the run against the simulator's truth afterwards."""

    detections: list[tuple[Candidate, Verdict]] = field(default_factory=list)
    alerts_raised: list[Alert] = field(default_factory=list)
    first_status_utc: datetime | None = None

    def on_status(self, status):
        self.first_status_utc = self.first_status_utc or status.timestamp_utc

    def on_detection(self, candidate, verdict):
        self.detections.append((candidate, verdict))

    def on_alert(self, alert):
        if alert.state == "awaiting":
            self.alerts_raised.append(alert)


# ---------------------------------------------------------------------------
# Building the scenario
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="sar-full-demo",
        description="Whole SAR loop: drift map -> plan -> ArduPilot SITL flight -> "
        "onboard + ground detection -> map update -> re-plan, with the operator dashboard.",
    )
    p.add_argument("--vehicle", choices=["auto", "sitl", "fake"], default="auto",
                   help="sitl = ArduPilot SITL; fake = a moving point (no ArduPilot). "
                   "auto = sitl if it is built, else fake")  # fmt: skip
    p.add_argument("--speedup", type=float, default=3.0,
                   help="SITL runs this many times faster than real time (default 3)")  # fmt: skip
    p.add_argument("--detector", choices=["auto", "phase1", "sim"], default="auto",
                   help="auto = trained Phase 1 models if present, "
                   "else the colour-blob stand-in")  # fmt: skip
    p.add_argument("--assets", choices=["auto", "drawn", "real"], default=None,
                   help="sea pictures: default 'drawn' with the stand-in detector, 'auto' "
                   "with trained models")  # fmt: skip
    p.add_argument("--drift", choices=["opendrift", "simple"], default="opendrift",
                   help="simple = straight-line stand-in (quicker, less realistic)")  # fmt: skip
    p.add_argument("--operator", choices=["human", "accept", "reject-then-accept"],
                   default="human",
                   help="human = you press the buttons on the dashboard")  # fmt: skip
    p.add_argument("--seed", type=int, default=7, help="where the person really starts, etc.")
    p.add_argument("--launch-delay-min", type=float, default=15.0,
                   help="minutes between the person going in and the drone launching")  # fmt: skip
    p.add_argument("--home-offset-m", type=float, nargs=2, default=(-150.0, -350.0),
                   metavar=("EAST", "NORTH"),
                   help="launch point relative to the last known position, metres")  # fmt: skip
    p.add_argument("--endurance-min", type=float, default=20.0, help="battery, minutes")
    p.add_argument("--particles", type=int, default=4000)
    p.add_argument("--port", type=int, default=8765, help="dashboard port")
    p.add_argument("--no-browser", action="store_true", help="do not open the dashboard")
    p.add_argument("--no-dashboard", action="store_true", help="terminal only")
    p.add_argument("--hide-truth", action="store_true",
                   help="do not show the simulated person's true position on the map")  # fmt: skip
    p.add_argument("--max-minutes", type=float, default=40.0,
                   help="stop after this much simulated time, whatever happens")  # fmt: skip
    p.add_argument("--keep-open", action="store_true",
                   help="keep the dashboard running after landing (until Ctrl-C)")  # fmt: skip
    return p.parse_args(argv)


def build_drift(args, config: SimConfig, launch_utc: datetime):
    """Phase 3's particle cloud from the last known position to the end of the mission."""
    end_utc = launch_utc + timedelta(minutes=args.endurance_min + 10.0)
    inputs = DriftInputs(
        datum=PointDatum(
            lat_deg=config.origin_lat_deg,
            lon_deg=config.origin_lon_deg,
            radius_m=config.last_known_error_m,
        ),
        last_known_time_utc=config.start_time_utc,
        map_time_utc=end_utc,
        # The forecast the search uses. ASSUMPTION: the same constant weather the
        # simulated person really drifts in. The person, however, drifts with
        # Phase 0's simple 2 % leeway rule while the map uses OpenDrift's
        # measured person-in-water coefficients, so map and truth do differ.
        wind=ConstantWind(speed_mps=config.wind_speed_mps, from_deg=config.wind_from_deg),
        current=ConstantCurrent(speed_mps=config.current_speed_mps, to_deg=config.current_to_deg),
        # ASSUMPTION: a little forecast distrust, so the cloud widens over time.
        current_uncertainty_mps=0.05,
        wind_uncertainty_mps=1.0,
        n_particles=args.particles,
        seed=args.seed,
        time_step_minutes=2.0,
        cell_size_m=25.0,
        use_landmask=False,  # open water; skipping the coastline saves several seconds
    )
    if args.drift == "simple":
        from talaria_sar.integration.simple_drift import straight_line_drift

        return straight_line_drift(inputs, leeway_fraction=config.leeway_fraction)
    from talaria_sar.drift.model import run_drift

    return run_drift(inputs)


def build_vehicle(args, home: tuple[float, float], run_dir: Path):
    """(vehicle, the SITL process or None)."""
    from talaria_sar.integration.sitl import SitlProcess, SitlVehicle, find_sitl_binary

    choice = args.vehicle
    if choice == "auto":
        choice = "sitl" if find_sitl_binary() else "fake"
        if choice == "fake":
            print("  ArduPilot SITL is not built, so the FAKE vehicle is used (a moving point).")
            print("  To fly the real autopilot code, see integration/README.md.")
    if choice == "fake":
        return FakeVehicle(*home), None
    sitl = SitlProcess(*home, run_dir=run_dir / "sitl", speedup=args.speedup)
    sitl.start()
    vehicle = SitlVehicle(sitl.address)
    vehicle.connect()
    return vehicle, sitl


def start_dashboard(state, submit, port: int):
    """Run the web server in a background thread. Returns the server (call .should_exit)."""
    import uvicorn

    from talaria_sar.dashboard import create_app

    server = uvicorn.Server(
        uvicorn.Config(create_app(state, submit), host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True, name="dashboard").start()
    for _ in range(50):  # wait up to 5 s for it to start listening
        if server.started:
            break
        time.sleep(0.1)
    return server


# ---------------------------------------------------------------------------
# Scoring and the report
# ---------------------------------------------------------------------------


def score(summary: MissionSummary, keeper: Scorekeeper, camera: SimCamera, launch_utc: datetime):
    """Compare what the system concluded with the simulator's hidden truth."""
    truth_by_frame = {t.frame_id: t for t in camera.truths}
    confirmed = []
    for candidate, verdict in keeper.detections:
        if verdict.status is not VerdictStatus.CONFIRMED:
            continue
        truth = truth_by_frame.get(candidate.frame_id)
        if truth is None:
            continue
        east, north = LocalFrame(truth.person_lat_deg, truth.person_lon_deg).to_local(
            candidate.est_lat_deg, candidate.est_lon_deg
        )
        confirmed.append((candidate, math.hypot(east, north)))
    true_hits = [(c, d) for c, d in confirmed if d <= SCORING_RADIUS_M]
    first = min(true_hits, key=lambda cd: cd[0].timestamp_utc, default=None)
    frames_with_person = sum(t.person_in_view for t in camera.truths)
    return {
        "person_confirmed": first is not None,
        "minutes_to_first_true_confirmation": (
            None
            if first is None
            else round((first[0].timestamp_utc - launch_utc).total_seconds() / 60, 1)
        ),
        "first_fix_error_m": None if first is None else round(first[1], 1),
        "true_confirmations": len(true_hits),
        "false_confirmations": len(confirmed) - len(true_hits),
        "frames": summary.frames,
        "frames_with_person_in_view": frames_with_person,
        "candidates_sent": summary.candidates,
        "tasks_completed_without_interruption": summary.tasks_flown,
        "flight_minutes": round(summary.flight_s / 60, 1),
        # The camera is off during take-off and landing, so a little under 60 is
        # normal. Well below 50 means the laptop is falling behind: lower --speedup.
        "frames_per_flight_minute": round(summary.frames / max(summary.flight_s / 60, 1e-9), 1),
        "chance_searches_would_have_found_them": round(summary.cumulative_pos, 3),
        "final_phase": summary.phase.value,
        "alerts": [(a.candidate_id, a.state) for a in summary.alerts],
    }


def write_report(run_dir: Path, args, scores: dict, wall_s: float, notes: list[str]) -> Path:
    lines = [
        "# Full-loop demo run",
        "",
        f"Run at {datetime.now():%Y-%m-%d %H:%M}. Wall-clock time {wall_s / 60:.1f} min.",
        "",
        "## Settings",
        "",
        *(f"- `{k}`: {v}" for k, v in sorted(vars(args).items())),
        "",
        "## Result (scored against the simulator's hidden truth)",
        "",
        *(f"- {k.replace('_', ' ')}: **{v}**" for k, v in scores.items()),
        "",
        "## What was real in this run",
        "",
        *(f"- {n}" for n in notes),
        "",
        "Mission log (one JSON object per line): `events.jsonl`.",
    ]
    path = run_dir / "summary.md"
    path.write_text("\n".join(lines) + "\n")
    return path


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    run_dir = OUTPUT_DIR / f"run-{datetime.now():%Y%m%d-%H%M%S}"
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"\nTalaria SAR full-loop demo. Output: {run_dir}\n")

    # --- detectors (and therefore which pictures make sense) ----------------
    onboard = make_detector(args.detector, "onboard")
    ground = make_detector(args.detector, "ground")
    stand_in = onboard.name.startswith("sim-blob")
    assets = args.assets or assets_for(onboard)
    if stand_in and assets != "drawn":
        print("  WARNING: the colour-blob stand-in fires on every whitecap of a real sea photo.")
    if stand_in:
        # Same settings as the Phase 2 demo: a jumpy onboard tier, a strict ground tier.
        onboard_config, ground_config = OnboardConfig(min_score=0.045), GroundConfig()
    else:
        # The trained models carry their own measured thresholds (operating points).
        onboard_config = OnboardConfig(min_score=0.0)
        ground_config = GroundConfig(confirm_score=getattr(ground, "inner", ground).conf)

    # --- the world and the timeline -----------------------------------------
    config = SimConfig()
    world = SimWorld(config, seed=args.seed, assets=assets)
    launch_utc = config.start_time_utc + timedelta(minutes=args.launch_delay_min)
    world.advance(args.launch_delay_min * 60.0)  # the person drifts until the drone launches
    camera = SimCamera(world)
    home = LocalFrame(config.origin_lat_deg, config.origin_lon_deg).to_latlon(*args.home_offset_m)

    notes = [
        "Flight: " + ("ArduCopter SITL (real flight code)" if args.vehicle != "fake" else "FAKE"),
        f"Detectors: onboard `{onboard.name}`, ground `{ground.name}`"
        + (" (STAND-IN, not a trained model)" if stand_in else ""),
        "Sea pictures: " + ("real photos" if world.using_real_sea else "DRAWN placeholder"),
        "Swimmer: " + ("real cut-out" if world.using_real_person else "DRAWN placeholder"),
        "Drift map: "
        + ("OpenDrift Leeway" if args.drift == "opendrift" else "straight-line stand-in")
        + "; the simulated person drifts with Phase 0's simpler 2 % leeway rule",
        "Radio link: simulated, perfect (no loss or delay)",
        "Weather: constant wind and current (ASSUMPTIONS in sim/config.py)",
    ]
    for line in notes:
        print("  " + line)
    print()

    print("  Running the drift model..." if args.drift == "opendrift" else "  Drifting...")
    started = time.perf_counter()
    drift = build_drift(args, config, launch_utc)
    print(f"  {drift.n_particles} particles, {drift.object_description}, "
          f"{time.perf_counter() - started:.1f} s.")  # fmt: skip
    search_map = SearchMap(drift, PlannerConfig())

    vehicle: Vehicle | None = None
    sitl = server = None
    try:
        if args.vehicle in ("auto", "sitl"):
            print("  Starting ArduPilot SITL...")
        vehicle, sitl = build_vehicle(args, home, run_dir)
        notes[0] = "Flight: " + ("ArduCopter SITL (real flight code)" if sitl else "FAKE vehicle")

        keeper, printer = Scorekeeper(), ConsolePrinter()
        observers: list[Observer] = [keeper, printer]
        controller = MissionController(
            vehicle=vehicle,
            frames=camera,
            search_map=search_map,
            onboard_detector=onboard,
            ground_detector=ground,
            start_utc=launch_utc,
            config=MissionConfig(endurance_s=args.endurance_min * 60.0),
            onboard_config=onboard_config,
            ground_config=ground_config,
            log_path=run_dir / "events.jsonl",
        )
        if not args.no_dashboard:
            from talaria_sar.dashboard import DashboardState

            truth = None if args.hide_truth else (lambda: camera.person_latlon)
            state = DashboardState(title="Talaria SAR · full-loop demo", truth=truth)
            observers.append(state)
            server = start_dashboard(state, controller.submit_decision, args.port)
            url = f"http://127.0.0.1:{args.port}"
            print(f"\n  Dashboard: {url}")
            if not args.no_browser:
                webbrowser.open(url)
        if args.operator != "human":
            print(f"  Operator: SCRIPTED ({args.operator}). Not part of the real system.")
            observers.append(ScriptedOperator(args.operator, controller.submit_decision))
        elif args.no_dashboard:
            print("  WARNING: no dashboard and no scripted operator: nobody can answer an alert.")
        controller.observer = FanOut(*observers)

        print("\n  Mission log:")
        wall_start = time.perf_counter()
        try:
            summary = controller.run(max_elapsed_s=args.max_minutes * 60.0)
        except KeyboardInterrupt:
            print("\n  Stopped by Ctrl-C.")
            summary = controller.summary()
        wall_s = time.perf_counter() - wall_start

        scores = score(summary, keeper, camera, launch_utc)
        report = write_report(run_dir, args, scores, wall_s, notes)
        (run_dir / "scores.json").write_text(json.dumps(scores, indent=2))
        print("\n  Result (against the simulator's hidden truth):")
        for key, value in scores.items():
            print(f"    {key.replace('_', ' ')}: {value}")
        print(f"\n  Report: {report}")

        if server is not None and args.keep_open:
            print("  Dashboard still running. Ctrl-C to quit.")
            try:
                while True:
                    time.sleep(1.0)
            except KeyboardInterrupt:
                pass
        return 0
    finally:
        if server is not None:
            server.should_exit = True
        if vehicle is not None:
            vehicle.close()
        if sitl is not None:
            sitl.stop()


if __name__ == "__main__":
    raise SystemExit(main())
