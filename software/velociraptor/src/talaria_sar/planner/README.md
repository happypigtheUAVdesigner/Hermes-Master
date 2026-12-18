# `talaria_sar.planner` — Search planner (Phase 4)

Turns the probability map into the next search for the drone, and updates the
map when a search finds nothing.

```
ProbabilityGrid ──▶ plan_next_task ──▶ SearchTask ──▶ mission file (.waypoints)
       ▲                                   │
       └──── update_after_search ◀── flown, nothing found
```

## Setup (once)

The planner needs three extra packages. From the repo root:

```bash
uv sync
```

```bash
uv pip install -r requirements/phase-4.txt
```

Do not use `uv add` (other phases are being built in parallel). Note that a later
`uv sync` removes these again until Phase 5 merges them into `pyproject.toml`:
just re-run the second command.

## Run the demo

```bash
uv run python -m talaria_sar.planner.demo
```

Other maps and settings:

```bash
uv run python -m talaria_sar.planner.demo --grid two-blobs --rounds 5
```

```bash
uv run python -m talaria_sar.planner.demo --grid smear --sea-state 2 --endurance-min 30
```

`--grid` is `blob`, `two-blobs`, `smear` or `fixture` (Phase 0's sample grid).
`--sea-state` is the Beaufort wind force. Each run plans a search, pretends it
found nothing, updates the map and plans again, until the rounds or the battery
run out. Output goes to `out.nosync/planner/<grid>/`:

| File | What it is |
|---|---|
| `round-01.png` | Three maps: probability before + planned track, detection chance, probability after |
| `round-01-task.json` | The `SearchTask` (the shared message for the drone) |
| `round-01.waypoints` | The same task as a MAVLink mission file (QGC WPL 110) |
| `summary.png`, `summary.json` | Chance of having found the person, by minutes flown |

## Run the tests

```bash
uv run pytest tests/planner
```

## Use it from code

```python
from talaria_sar.planner import DroneState, PlannerConfig, plan_next_task
from talaria_sar.planner.mission import write_mission_file

drone = DroneState(
    lat_deg=1.2520,
    lon_deg=104.1120,
    remaining_endurance_s=1200,
    home_lat_deg=1.2520,
    home_lon_deg=104.1120,
)
result = plan_next_task(grid, drone, PlannerConfig())  # grid = a ProbabilityGrid

result.task  # SearchTask to send to the drone
result.pos  # probability this search finds the person
result.grid_after  # the map if it is flown and nothing is found
print(result.summary())
write_mission_file(result.task, "next.waypoints", home_latlon=drone.home_latlon)
```

`plan_next_task` raises `NoFeasiblePlan` when nothing fits in the remaining
battery: the caller should send the drone home.

If the drone only flew part of a task (or flew something else), update the map
from the track it really flew:

```python
from talaria_sar.planner import pod_map_for_latlon_track, update_after_search

pod = pod_map_for_latlon_track(grid, [(lat, lon), ...], PlannerConfig())
grid = update_after_search(grid, pod)
```

After a CONFIRMED detection, `orbit_task(lat, lon)` makes the "hold over the
person and wait for a human" task.

## How it works

| File | Job |
|---|---|
| `config.py` | Every number, with the guesses marked `ASSUMPTION` |
| `gridmath.py` | Where the grid's cells are, in flat metres |
| `pod.py` | Probability of detection for a flown track |
| `bayes.py` | `P_new = P_old × (1 − POD)`, then renormalise |
| `patterns.py` | Expanding square, sector, parallel sweep (pure geometry) |
| `blobs.py` | Finds the blobs of probability and measures them |
| `chooser.py` | Builds candidate searches, fits them to the battery, picks the best |
| `mission.py` | `SearchTask` → MAVLink mission file |
| `synthetic.py` | Made-up test maps: one blob, two blobs, a long smear |
| `viz.py`, `demo.py` | Figures and the one-command demo |

### Probability of detection

1. Camera strip width = `2 × altitude × tan(HFOV / 2)`: 59 m at 40 m with the 73° lens.
2. The person is `1.1 m / (strip / 1920 px)` = 36 pixels long at 40 m.
3. Detector recall is an S-curve of pixels on the person (90 % at 36 px, half that at 12 px).
4. Sea state multiplies by 1.0 (calm) down to 0.2 (near gale).
5. **Sweep width** `W = strip × recall × sea-state factor`: 37 m by default.
6. **Coverage** of a cell = `W × track length over the cell / cell area`.
7. **POD** = `1 − exp(−coverage)`.

The exponential curve is the cautious choice: it under-claims, so the system
re-searches rather than writing an area off too early. `detection_curve="inverse_cube"`
switches to IAMSAR's ideal-conditions curve.

### Bayesian update

Every cell is multiplied by `(1 − POD)` and everything (including `prob_outside`)
is divided by the new total. Searched cells lose probability; everywhere else gains.

### Choosing

For each blob the chooser builds parallel sweeps (legs along the blob's long axis),
expanding squares and sector searches at 1, 1.5 and 2 sigmas of the blob. Each is
shrunk until

```
transit + pattern + flight home from its furthest point  ≤  remaining endurance − reserve
```

and scored as **probability of success ÷ minutes (transit + pattern)**. The best
score wins. Tasks under `min_task_s` (3 min) are only used if nothing longer
exists, because "per minute" alone always picks a tiny pass over the best cell.
A pattern the battery cuts down to under 3 min is dropped: then the answer is
"return to base".

### Mission file

`home`, `DO_CHANGE_SPEED`, one `NAV_WAYPOINT` per waypoint, then `NAV_LOITER_UNLIM`:
the drone **holds and waits to be re-tasked**, it does not fly home on its own
(`end_action="rtl"` changes that). Written with pymavlink, readable by Mission
Planner, QGroundControl and MAVProxy.

## Assumptions and limits

Read these before trusting any number the planner prints.

- **The recall curve and the sea-state table are placeholders.** They need
  Phase 1's measured recall and real footage. The sea-state numbers are a
  smoothed version of IAMSAR's person-in-water weather correction, quoted from
  memory: check against the manual.
- **Endurance (20 min), speed (10 m/s), reserve (4 min) and turn time (3 s) are guesses.**
- The camera is assumed to look straight down on a gimbal.
- The map is frozen while a task is flown. Drift between tasks is Phase 3's job.
- Altitude is fixed (40 m), not optimised.
- The candidate list is a sensible shortlist, not every possible search.
- Since schema 1.1 `SearchTask.track_spacing_m` holds the leg spacing and `sweep_width_m` the
  effective sweep width (they used to share one field). What follows describes schema 1.0:
  `SearchTask.sweep_width_m` held the **track spacing** for sweeps and squares
  and the camera strip width for sector searches (the shared type has one field
  for both ideas).
- Mission altitudes are written relative to home, which is only right for a
  sea-level launch. No take-off item is written. **No mission has been flown in
  ArduPilot SITL yet.**
- On a multicopter `NAV_LOITER_UNLIM` hovers and ignores the orbit radius.
