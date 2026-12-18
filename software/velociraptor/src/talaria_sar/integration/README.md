# `talaria_sar.integration`: the full search loop with ArduPilot

This package joins every phase into one mission and flies it with the real
ArduCopter flight software (SITL) over MAVLink.

```
probability map -> plan -> upload mission -> fly -> onboard detections -> ground verdicts
      ^                                                                        |
      +---------------- nothing found: take the searched sea out --------------+
                                                                               |
                                                CONFIRMED: circle, alert the operator, WAIT
```

## Run it

```bash
uv run sar-full-demo
```

This starts ArduPilot SITL, runs the drift model, opens the dashboard at
<http://127.0.0.1:8765> and flies until the person is found and you decide,
or until the battery reserve sends the drone home. You are the operator: the
dashboard's **Accept**, **Reject** and **Return home** buttons are the only
way the mission moves on from a confirmed detection.

Useful options (`--help` lists all):

| Option | What it does |
|---|---|
| `--operator reject-then-accept` | unattended run: a scripted "operator" rejects the first confirmation and accepts the next. Demo only |
| `--vehicle fake` | no ArduPilot: the drone is a point moving in straight lines |
| `--drift simple` | straight-line drift instead of OpenDrift (starts a few seconds faster) |
| `--speedup 3` | how much faster than real time SITL runs |
| `--detector phase1` | insist on the trained Phase 1 models (fails if the weights are missing) |
| `--hide-truth` | hide the "sim truth" marker (where the simulated person really is) |

Every run writes `out.nosync/integration/run-<time>/` with `summary.md`
(scored against the simulator's hidden truth), `scores.json`, `events.jsonl`
and the SITL log.

## What the drone may do on its own

The whole list is the table in `statemachine.py`, and
`tests/integration/test_integration_statemachine.py` fails if it changes:

- search;
- on a CONFIRMED verdict: circle the position (10 m radius, 3 m/s, following
  new sightings as the person drifts) and wait;
- fly home only on low battery (the 20-minute estimate, the planner's 4-minute
  reserve and the flight home, or the autopilot's own battery report below 20 %).

Everything else is the operator's decision: Accept (keep holding and
reporting), Reject (back to searching), Return home.

After a Reject, confirmed detections within 25 m of that object (moved along
with the drift model) are not circled for 3 minutes. After that the operator
is asked again, so a mistaken Reject of the real person is not final.

## Files

| File | Job |
|---|---|
| `controller.py` | `MissionController`: the loop. One `step()` = 0.2 s of flight |
| `statemachine.py` | every phase and every allowed change |
| `searchmap.py` | Phase 3's particles, down-weighted along the track actually flown (Phase 4's POD) |
| `vehicle.py` | `Vehicle` interface + `FakeVehicle` (tests) |
| `sitl.py` | starts `arducopter`; `SitlVehicle` speaks MAVLink with pymavlink |
| `sitl_params.parm` | our parameter overrides for the simulated quad |
| `sim_camera.py` | Phase 0's mock camera, posed from the autopilot's telemetry |
| `simple_drift.py` | straight-line stand-in for OpenDrift (tests, `--drift simple`) |
| `demo.py` | `sar-full-demo` |

## How the map and the planner fit together

Earlier notes warned that a search result kept in a grid would be lost
when the drift model rebuilds the grid. So the mission keeps **one particle
cloud** from Phase 3. After each task, every particle that was inside the
camera strip when the drone passed (particles drift while it flies) has its
weight multiplied by `1 - POD`, with Phase 4's POD numbers. Every later map is
binned from those weights, so it already includes every earlier search. No
"we looked here" message was needed: the drone's own track is that record.

## Installing ArduPilot SITL (once)

Done on this Mac on 2026-11-16 (ArduCopter 4.7.2, about 1.5 GB in `~/ardupilot`).
To redo it:

```bash
git clone --depth 1 --branch Copter-4.7.2 https://github.com/ArduPilot/ardupilot.git ~/ardupilot
```

```bash
cd ~/ardupilot && git submodule update --init --recursive --depth 1
```

```bash
cd ~/ardupilot && uv venv --python 3.12 .venv-sitl && uv pip install --python .venv-sitl/bin/python setuptools "empy==3.3.4" pexpect pymavlink dronecan lxml future
```

```bash
cd ~/ardupilot && source .venv-sitl/bin/activate && LDFLAGS="-Wl,-no_fixup_chains" ./waf configure --board sitl && ./waf copter
```

The `LDFLAGS` part works around a link error with the current Xcode tools
("pointer not aligned in AP_FWVersion"). ArduPilot's own
`install-prereqs-mac.sh` was **not** used, because it edits your shell profile.
The program ends up at `~/ardupilot/build/sitl/bin/arducopter`; set
`TALARIA_SITL_BIN` to use one somewhere else.

## Measured in SITL

- Phase 4's mission file was accepted by ArduCopter unchanged (home, speed,
  waypoints, `NAV_LOITER_UNLIM`), which Phase 4 could not check.
- Orbit with `SET_POSITION_TARGET_GLOBAL_INT` (position + velocity), 10 m
  radius at 3 m/s: radius error about 0.6 m once settled.
- Battery: the simulated quad drew roughly 24 A, so `BATT_CAPACITY 8000`
  gives about 20 minutes, matching the planner's assumption.

## Assumptions and limits

- **No sensor noise in the simulation.** SITL's pose goes straight into the
  mock camera, so position fixes are almost perfect. Real GPS, compass and
  gimbal errors are modelled only in the reported error estimate.
- **The camera frame rate depends on the laptop.** Frames are taken at most once
  per loop tick; if rendering and detection are slower than the simulator,
  fewer than 1 frame per second of flight are searched. The planner still
  assumes full coverage. Lower `--speedup` if the laptop falls behind.
- **The simulated person drifts with Phase 0's simple 2 % leeway rule**, while
  the map uses OpenDrift's measured coefficients. That difference is the only
  forecast error in the demo; real forecasts are far worse.
- **Constant wind and current**, open water, no coastline, no traffic.
- **The radio link is perfect** in the demo (Phase 2's simulator supports loss
  and delay; `MissionController` accepts `uplink=` / `downlink=` settings).
- **Not tested on a real flight controller.** `SitlVehicle` uses only standard
  MAVLink messages, but arming checks, failsafes and RC override on a real
  airframe need their own work.
- Orbit radius 10 m, orbit speed 3 m/s, reject radius 25 m, reject memory 3 min,
  battery threshold 20 %: all `ASSUMPTION` in `MissionConfig`.
