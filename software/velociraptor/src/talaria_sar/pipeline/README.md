# `talaria_sar.pipeline` — two-tier drone-to-ground pipeline (Phase 2)

**Status:** built and tested in simulation. The detectors are placeholders until Phase 1's models exist.

```
            ON THE DRONE                        RADIO                 ON THE GROUND
FramePacket ─▶ onboard detector ─▶ Candidate ══ weak link ══▶ ground detector ─▶ Verdict
               (small, fast)       crop + thumbnail            (large, accurate)     │
               geolocation         + lat/lon + error                                 │
                       ◀═══════════════════ Verdict ═══════════════════════════════──┘
```

Full video never leaves the drone. A 1080p frame is about 224 kB; a candidate is about 3 kB.

A CONFIRMED verdict means "the ground model agrees this looks like a person". It is the signal
to hold position and alert the operator. Nothing in this package acts on it.

## Setup (once)

```bash
uv sync
```

```bash
uv pip install -r requirements/phase-2.txt
```

Run the second command again after every `uv sync`: `uv sync` removes packages that are not in
`uv.lock`, and the Phase 2 extras (ZeroMQ, Ultralytics) are not merged into it yet.

## Run it

The demo (about 50 s; a full simulated search flight):

```bash
uv run python -m talaria_sar.pipeline.demo
```

The same over a weak radio:

```bash
uv run python -m talaria_sar.pipeline.demo --bandwidth-kbps 16 --latency-ms 300 --loss 0.02
```

Over real ZeroMQ sockets (drone and ground as two threads, real time):

```bash
uv run python -m talaria_sar.pipeline.demo --transport zmq --max-frames 170
```

Each run writes a new folder `out.nosync/phase2/run-<time>/` with `summary.md`, `events.jsonl`,
`crops/` and `map.html`.

The bandwidth report:

```bash
uv run python -m talaria_sar.pipeline.bandwidth
```

The geolocation error table:

```bash
uv run python -m talaria_sar.pipeline.geolocation
```

Drone and ground as two separate programs. Terminal 1:

```bash
uv run python -m talaria_sar.pipeline.ground_server --bind tcp://127.0.0.1:5555
```

Terminal 2:

```bash
uv run python -m talaria_sar.pipeline.onboard_agent --connect tcp://127.0.0.1:5555
```

Tests for this package only:

```bash
uv run pytest tests/pipeline
```

## Files

| File | What it does |
|---|---|
| `detector.py` | The `Detector` interface and three detectors (stock YOLO, colour-blob stand-in, scripted) |
| `geolocation.py` | Pixel box to lat/lon, with a 1-sigma error estimate |
| `onboard_agent.py` | Frames in, `Candidate`s out; repeat-sighting filter; score-ordered send queue; resends |
| `ground_server.py` | `Candidate`s in, `Verdict`s out; logs everything; saves crops |
| `wire.py` | Candidate/Verdict to bytes and back (`compact` and `json` formats) |
| `transport.py` | `Endpoint` interface; in-process link; ZeroMQ link |
| `link_sim.py` | Weak-radio simulator: bandwidth, latency, jitter, packet loss |
| `clock.py` | Real clock and virtual clock (so slow-radio tests do not really wait) |
| `eventlog.py` | JSON Lines event log |
| `runner.py` | Runs agent + server together on a virtual clock |
| `bandwidth.py` | The kB/s report |
| `demo.py` | The one-command demo |

## Dropping in a Phase 1 model

Subclass `Detector` and implement one method. Nothing else in the pipeline changes.

```python
from talaria_sar.datatypes import PixelBox
from talaria_sar.pipeline import Detection, Detector, OnboardAgent, GroundServer


class TalariaOnboardModel(Detector):
    name = "talaria-sar-nano-v1"  # written into Candidate.onboard_model

    def detect_image(self, image):  # RGB numpy array, shape (h, w, 3), uint8
        ...  # run your model
        return [Detection(box=PixelBox(x_min=..., y_min=..., x_max=..., y_max=...), score=0.83)]


agent = OnboardAgent(TalariaOnboardModel(), link)
server = GroundServer(TalariaGroundModel(), link)
```

- The onboard agent calls `detect(FramePacket)`. By default that decodes the JPEG and calls
  `detect_image`. Override `detect` if the model wants altitude or attitude (for example to
  choose a slice size for SAHI).
- The ground server calls `detect_image(crop)`. It only has the crop, not the frame.
- Boxes must lie inside the image (`clip_box` in `detector.py` helps). Scores are 0 to 1.
- For the command-line tools, add the model to `make_detector` in `detector.py`.

## The placeholder detectors, honestly

**Stock YOLO finds nothing on the simulator's frames. Measured, not guessed:** `yolo11n` and
`yolo11s`, at 640, 1280 and 1920 px, with the score threshold down at 0.05, on the full frames
and on upscaled crops of the swimmer, returned zero detections. The swimmer is a drawn 30 px
blob seen from above, and COCO "person" is people on land seen from the side. Expect stock YOLO
to do badly on real swimmers too. This is why Phase 1 exists.

So the demo defaults to `SimBlobDetector`: it flags patches whose colour is unlike the rest of
the picture. It is not a model and would be useless on a real sea (whitecaps, glint, boats).
Its job is to produce realistic traffic: real hits plus a stream of false alarms.

Speed on the M2 (measured): blob detector about 60 ms per 1080p frame; `yolo11n` at 1280 px
about 100 ms per frame; `yolo11s` on a crop at 640 px about 60 ms.

## Geolocation and its error

Position comes from `talaria_sar.geo` (Phase 0): a ray from the camera through the box centre,
intersected with a flat sea. `geolocation.py` adds a rough 1-sigma error by nudging each input
by its own uncertainty and combining the shifts (root-sum-of-squares).

With the default assumptions (GPS 2.5 m, altitude 3 m, sea height 0.5 m, pointing 1 degree,
compass 3 degrees, timing 0.05 s at 10 m/s), camera straight down, 73 degree field of view:

| altitude | where in image | off-nadir | total error | biggest sources |
|---|---|---|---|---|
| 20 m | centre | 0 deg | 2.6 m | gps 2.5 m, timing 0.5 m, pointing 0.5 m |
| 20 m | corner | 40 deg | 3.8 m | altitude 2.5 m, gps 2.5 m, yaw 0.9 m |
| 40 m | centre | 0 deg | 2.8 m | gps 2.5 m, pointing 1.0 m, timing 0.5 m |
| 40 m | corner | 40 deg | 4.3 m | altitude 2.5 m, gps 2.5 m, yaw 1.8 m |
| 80 m | centre | 0 deg | 3.3 m | gps 2.5 m, pointing 2.0 m, pixel 0.7 m |
| 80 m | corner | 40 deg | 5.8 m | yaw 3.6 m, pointing 2.8 m, altitude 2.5 m |
| 120 m | centre | 0 deg | 4.0 m | pointing 3.0 m, gps 2.5 m, pixel 1.0 m |
| 120 m | corner | 40 deg | 7.8 m | yaw 5.3 m, pointing 4.2 m, altitude 2.5 m |

**Every input sigma is an assumption.** There is no hardware to measure. In the simulator the
true error is about 0.1 m because the simulated pose is exact; the table is what to expect
from real sensors. Not modelled: lens distortion, rolling shutter, a tilted camera's
foreshortening (the box centre is used, which is right for a camera looking straight down).

## How much link is needed

`kB/s = frame rate x candidates per frame x candidate size`. Frame rate matters only through
the candidates it produces; the real driver is the onboard model's false-alarm rate.

Measured sizes (synthetic frames, default crop settings): candidate 3.1 kB in the compact wire
format (4.0 kB as JSON), verdict 0.17 kB, full 1080p JPEG frame 224 kB.

Uplink needed, kB/s:

| frame rate | 0.01 cand/frame | 0.1 cand/frame | 1 cand/frame | 3 cand/frame | full video (JPEG frames) |
|---|---|---|---|---|---|
| 1 fps | 0.03 | 0.31 | 3.1 | 9.3 | 224 |
| 2 fps | 0.06 | 0.62 | 6.2 | 18.6 | 447 |
| 5 fps | 0.16 | 1.6 | 15.5 | 46.5 | 1,118 |
| 10 fps | 0.31 | 3.1 | 31.0 | 93.1 | 2,235 |
| 15 fps | 0.47 | 4.7 | 46.5 | 140 | 3,353 |
| 30 fps | 0.93 | 9.3 | 93.1 | 279 | 6,706 |

A 64 kbps telemetry radio carries 8 kB/s at best, about 4 kB/s usable (assumption: half).
That is roughly one candidate per second. Run the bandwidth report for the radio table and a
simulated weak-link table. Redo the numbers once the fixtures hold real photos: real sea
compresses differently.

Units: radio datasheets use kilobits per second (kbps). 8 kbps = 1 kB/s. `--bandwidth-kbps`
is kilobits.

## Repeat sightings of the same object

The same person appears in several frames in a row. Without a filter that means several
candidates and several confirmations for one person. The onboard agent holds back a detection
that lands within `dedup_radius_m` (10 m) of one it sent in the last `dedup_window_s` (10 s),
with two exceptions that favour not missing a person:

- **Better look:** its score beats the sent one by `dedup_score_margin` (0.15).
- **Second look:** the ground rejected the earlier one. Then one more is sent
  (`dedup_max_looks`, 2 in total). A person is in view for only about 4 frames per pass, so
  one wrong rejection must not be final.

A confirmed sighting is not re-sent inside the window. After the window it is sent afresh,
which gives a position update every 10 s while the drone holds over the person.

Two detections in the same frame are never merged. A candidate that never reached the ground
(dropped from a full queue, or never answered) does not block the next sighting.

Trade-off to know about: two people within 10 m of each other, seen in different frames, are
treated as one object. The second is then reported only if both appear in one frame, or its
score is clearly better, or the window has passed. The first confirmation still brings the
drone and the operator to that spot. Set `dedup_radius_m=0` to switch the filter off.

## How the weak-link handling works

- **Score-ordered queue.** Candidates wait in the agent, not in the radio. The highest score
  goes next. Beyond `queue_limit` (20) the lowest score is dropped.
- **Verdict as receipt.** No verdict within `resend_after_s` (5 s): the candidate is sent
  again, up to `max_sends` (3) in total. The ground remembers its answers, so a repeat gets
  the same verdict without re-running the model.
- **Fragmentation.** In the simulator a message is cut into 250-byte packets and needs all
  of them. At 10 % packet loss a 13-packet candidate arrives whole only 25 % of the time.
  `--packet-retries` models a radio that re-sends lost packets itself.

Not modelled: per-packet headers, half-duplex radios, loss in bursts, loss growing with
range, out-of-order arrival. ZeroMQ over TCP never loses messages, so real loss behaviour can
only be tested through the simulator until there is a real radio.

## Rules for the next chat working here

- Only edit `src/talaria_sar/pipeline/`, `tests/pipeline/` and `requirements/phase-2.txt`.
- `talaria_sar.datatypes` and `schemas/` are frozen. Proposed changes are listed in
  the phase 2 notes.
- Tests must not depend on fixture pixels: use `ScriptedDetector` or draw an image in the test
  (`tests/pipeline/pipeline_helpers.py`).
- Pipeline code never reads `GroundTruth`. Only `demo.py` does, after the run, for scoring.
