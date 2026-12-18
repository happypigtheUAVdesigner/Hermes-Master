# `talaria_sar.dashboard`: the operator dashboard

A web page for the person supervising the search. Built in Phase 5 because
the planned Phase 5a dashboard branch never existed.

```bash
uv run sar-full-demo        # starts the mission and the dashboard at http://127.0.0.1:8765
```

## What it shows

- the live probability map (same colours as the Phase 3 drift map: darkest = the most likely 25 %);
- the drone (arrow, pointing the way it faces), its track, the task it is flying, the launch point;
- every detection the ground model judged: grey dots = rejected by the ground model;
- telemetry: phase, autopilot mode, battery, flight time left, chance of success of the current task;
- the event log;
- in simulation only, a dashed purple ring at the simulated person's TRUE position
  (`--hide-truth` turns it off). The search never sees this.

## The operator's buttons

When the ground model confirms a person, a red panel appears with the GPS
position (with its error estimate), the crop the camera saw and the ground
score, and the page title changes to "PERSON CONFIRMED". The drone is circling
and waiting. The buttons:

| Button | Effect |
|---|---|
| **Accept** | keep holding over the person and reporting the position |
| **Reject** | back to searching; that object is not circled again for 3 minutes |
| **Return home** | fly home and land now (asks for confirmation) |

The drone does nothing beyond circle-and-wait without one of these, except
fly home on low battery.

## How it works

| File | Job |
|---|---|
| `state.py` | `DashboardState`: an `Observer` of the mission controller; keeps the latest state behind a lock |
| `app.py` | FastAPI: `GET /`, `GET /api/state`, `POST /api/decision` |
| `static/index.html` | the page: Leaflet map, polls `/api/state` once a second |

`POST /api/decision` takes an `OperatorDecision` (schema 1.1) and hands it to
`MissionController.submit_decision`, which applies it on the next 0.2 s tick.
Accept and Reject must name the `candidate_id` they answer; a decision about
any other detection is ignored and logged.

## Limits

- **Local only, no login.** The server listens on 127.0.0.1. Anyone who can
  reach the port can press the buttons. A field deployment needs
  authentication and an encrypted connection.
- **The background map needs internet** (OpenStreetMap tiles, Leaflet from
  cdnjs). Offline tiles are not set up.
- **Polling, not push.** One request a second; fine for one operator on one laptop.
- Not tested with more than one browser open at a time.
