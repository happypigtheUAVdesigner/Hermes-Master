# talaria-sar

Software for a maritime search-and-rescue drone: find a person in the water.
Everything runs in simulation first. There is no flight hardware yet.

**Status: Phases 0 to 5 are merged.** The whole search loop runs in simulation
with the real ArduCopter flight software (SITL): drift map, search planner,
two-tier detection, map updates after each search, and an operator dashboard.
Still missing: trained detection models (the training notebook is ready:
`train_detectors.ipynb`) and real-world data of any kind.

Safety rule built into the design: when a detection is confirmed, the drone
orbits the person, reports the GPS position and waits for a human decision. It
never acts on its own beyond that.

## Setup (once)

You need [uv](https://docs.astral.sh/uv/) (`brew install uv`). Then, in this folder:

```bash
uv sync
```

That creates the virtual environment and installs everything, including Python 3.12.

## Run the whole system

```bash
uv run sar-full-demo
```

Starts ArduPilot SITL, drifts the probability map, opens the operator
dashboard at <http://127.0.0.1:8765> and flies until the person is found and
you decide (Accept / Reject / Return home) or the battery reserve sends the
drone home. Needs ArduPilot SITL built once (see
[src/talaria_sar/integration/README.md](src/talaria_sar/integration/README.md));
without it, add `--vehicle fake`. For an unattended run add
`--operator reject-then-accept`.

## The demos of each part

| Command | Shows |
|---|---|
| `uv run sar-full-demo` | everything together (above) |
| `uv run sar-demo` | Phase 0: the simulated world and camera |
| `uv run sar-detection-demo` | Phase 1: the detectors (untrained until the notebook has been run) |
| `uv run sar-pipeline-demo` | Phase 2: drone-to-ground candidates and verdicts over a simulated radio |
| `uv run sar-drift-demo` | Phase 3: OpenDrift probability map with a time slider |
| `uv run sar-plan` | Phase 4: the planner's choices, round by round |

## The Phase 0 demo

```bash
uv run sar-demo
```

Takes about 30 seconds. A simulated drone flies a lawnmower search over a
400 m x 300 m box while a hidden person drifts with wind and current. Then open
`out.nosync/map.html` in a browser (needs internet for the map tiles). You get:

| File | What it is |
|---|---|
| `out.nosync/map.html` | Map: drone track, camera footprints (green = person was in view), the person's true drift in red |
| `out.nosync/person_in_view/` | The frames that contain the person, boxed in red |
| `out.nosync/frames/` | Every camera frame |
| `out.nosync/frames.jsonl` | Position, attitude and hidden truth for every frame |

Options: `uv run sar-demo --seed 4` for a different run, `--max-frames 50` to stop early.

## Run the tests and the linter

```bash
uv run pytest
```

```bash
uv run ruff check .
```

## How the system fits together

```
camera ──FramePacket──▶ onboard detector ──Candidate──▶ radio ──▶ ground model
                                                                      │ Verdict
drone ◀──SearchTask── search planner ◀──ProbabilityGrid── drift + Bayes map
```

| Message | Meaning | Made by |
|---|---|---|
| `FramePacket` | One camera image + drone position, attitude and camera details | camera / simulator |
| `Candidate` | "This might be a person": crop, thumbnail, score, pixel box, estimated GPS | onboard detector |
| `Verdict` | Confirmed or rejected, with the ground model's score | ground station |
| `ProbabilityGrid` | Probability the person is in each cell of a grid over the sea | drift + Bayes model |
| `SearchTask` | Pattern, waypoints, altitude, speed, sweep width (+ spacing, duration, chance of success, orbit radius) | search planner |
| `DroneStatus` | Telemetry: position, mode, mission phase, battery, endurance left | flight integration |
| `OperatorDecision` | The human's answer: accept, reject or return home | dashboard |

All seven are defined in [src/talaria_sar/datatypes/](src/talaria_sar/datatypes/)
and can be written to and read from JSON:

```python
from talaria_sar.datatypes import Verdict

text = verdict.to_json()
same_verdict = Verdict.from_json(text)
```

### Conventions

- Units are in the field name: `alt_m`, `yaw_deg`, `speed_mps`, `width_px`.
- Lat/lon are WGS-84 degrees. Altitude is metres above the sea surface.
- Timestamps are UTC and must include a timezone.
- Yaw 0 = north, 90 = east (same as MAVLink). Pitch up and right roll are positive.
- Images are JPEG bytes, written as URL-safe base64 in JSON.
- `ProbabilityGrid.probabilities[row][col]`: row 0 is the south edge, column 0 the west edge.
  All cells plus `prob_outside` add up to 1.

### The schemas are frozen

The JSON Schemas are in [schemas/](schemas/), with an example of each message in
`schemas/examples/`. They are at **schema version 1.1** (1.0 plus additions
only, made in Phase 5). `uv run pytest` fails if they change.
To change one on purpose: agree it with everyone using the type, bump
`SCHEMA_VERSION` in `datatypes/common.py`, run `uv run sar-schemas`, commit.

## Sample data for building a phase on its own

```python
from talaria_sar.testing import load_fixtures

fx = load_fixtures()
fx.frames_with_person, fx.frames_without_person, fx.ground_truth
fx.candidates, fx.verdicts, fx.probability_grids, fx.search_task
```

The files are in [tests/fixtures/](tests/fixtures/). For live frames use the simulator:

```python
from talaria_sar.sim import SimWorld

world = SimWorld(seed=1)
for packet, truth in world.fly(world.make_demo_task()):
    ...  # packet = what the drone sees, truth = the hidden answer (for scoring only)
```

## Folder map

```
src/talaria_sar/
  datatypes/     the shared messages (schema 1.1)
  geo.py         lat/lon <-> metres, camera pixel <-> point on the sea
  imaging.py     numpy image <-> JPEG bytes
  sim/           simulated sea, drifting person, drone, mock camera
  demo.py        the one-command demo
  testing.py     sample-data loader (and builder)
  assets/        sea photos and person cut-outs for the mock camera
  detection/     Phase 1: onboard (YOLO26n) and ground (YOLO26l + SAHI) detectors, training notebook
  pipeline/      Phase 2: onboard agent, ground server, radio link simulator
  drift/         Phase 3: OpenDrift Leeway drift -> probability map
  planner/       Phase 4: probability of detection, Bayes update, search patterns, mission files
  integration/   Phase 5: the search loop, ArduPilot SITL link, full demo
  dashboard/     Phase 5: operator web page
schemas/         JSON Schemas, examples, SCHEMA_LOCK.json
tests/           unit tests and fixtures/
requirements/    base.txt + one file per phase (for tools that want pip-style lists)
```

Two folders end in `.nosync` (`.venv.nosync`, `out.nosync`). This project lives in
iCloud Drive, and that suffix tells iCloud not to upload them.

## Assumptions and known limits

Read these before trusting any number that comes out of the simulator.

- **The detectors are untrained.** Until the Phase 1 notebook has been run,
  the demos use a colour-blob stand-in that only works on the drawn sea.
- **The sea and swimmer pictures are real aerial photos** (SeaDronesSee, CC0;
  see `src/talaria_sar/assets/ATTRIBUTION.md`), but each frame is still a
  person PASTED onto a sea. The demos use the old drawn placeholders while only
  the stand-in detector exists.
- **Pasted-person frames only test plumbing.** A detector scored on them will
  look better than it really is. Real accuracy needs a real dataset.
- **Camera and flight numbers are guesses:** 1920x1080, 73 degree field of view,
  40 m altitude, 10 m/s. At these numbers a person is roughly 35 pixels long.
  All are in `src/talaria_sar/sim/config.py`.
- **The simulated person's drift is a placeholder:** current + 2 % of wind
  speed + random wander. The search's map uses OpenDrift's Leeway model, so map
  and truth differ a little; real forecasts differ far more.
- **Phase 0's own demo drone is a point** flying straight lines. The full demo
  flies ArduCopter SITL instead.
- **Pixel-to-GPS assumes** a flat sea, a perfect lens, and exactly known drone
  position and attitude. On real hardware those errors dominate.
- **Sample scores are invented.** The candidates and verdicts in the fixtures
  carry plausible made-up scores, since no model exists yet.
