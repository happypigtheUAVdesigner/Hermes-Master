# `talaria_sar.detection`: person-in-water detectors

**Status:** code, tests, export scripts and the training notebook are done.
**The models are not trained yet.** Training needs a GPU: run the notebook on
Colab or Kaggle (see below). Until then everything runs with untrained
networks, which proves the plumbing and gives real speed and size numbers, but
finds nobody.

## The two models

| | ONBOARD | GROUND |
|---|---|---|
| Job | Filter on the drone. Must not miss. False alarms are fine. | Check at the ground station. When it says "person", it should be right. |
| Network | YOLO26n: the smallest current Ultralytics YOLO | YOLO26l (RT-DETR-L also works) |
| How it looks at a frame | Once, whole frame shrunk to 1280 px | SAHI: 1024 px tiles at full resolution, 20 % overlap, plus one whole-frame pass |
| Trained on | Whole images | The same images cut into 1024 px tiles |
| Score threshold | The highest one that still reaches 95 % recall | The lowest one that still reaches 95 % precision |
| Class reported | `swimmer` | `swimmer` |

Both are trained on all five SeaDronesSee classes (swimmer, boat, jetski,
life-saving appliances, buoy) so they learn what is *not* a person. Only
`swimmer` is reported.

The threshold is not a guess: the notebook measures it on validation images and
writes it to a small file next to the weights (`onboard.operating_point.json`).
The detector reads that file when it loads.

## Using a detector (what Phase 2 needs)

```python
from talaria_sar.detection import Detector, Detection, load_onboard_detector, load_ground_detector

onboard: Detector = load_onboard_detector()
for det in onboard.detect(frame_packet):  # list[Detection], best score first
    det.box  # PixelBox in the full frame
    det.score  # 0..1
    det.label  # "swimmer"
    det.frame_id, det.model_name
```

- `Detector` is the shared interface: a `name` and `detect(FramePacket) -> list[Detection]`.
  Both detectors implement it; write Phase 2 against `Detector`, not the classes.
- `Detection` is a local type in `types.py`, not part of the frozen schemas.
  Turning a `Detection` into a `Candidate` (crop, thumbnail, GPS estimate) is the pipeline's job.
- `load_*_detector()` raises `FileNotFoundError` until trained weights are installed.
  For plumbing tests use `load_onboard_detector(allow_untrained=True)`.
- Importing the package is cheap. PyTorch loads only when a detector is built.

## Setup

```bash
uv sync
```

```bash
uv pip install -r requirements/phase-1.txt
```

## Training (Colab or Kaggle)

Upload [notebooks/train_detectors.ipynb](notebooks/train_detectors.ipynb), pick a
T4 GPU, `Run all`. It downloads SeaDronesSee, trains both models, scores them,
chooses the thresholds, exports ONNX and makes `talaria_phase1_models.zip`.
Unzip that into `weights.nosync/` in this folder (git and iCloud both ignore it).

On Kaggle, run it as `Save & Run All (Commit)`. A run is cut off after 12 hours,
so training pauses between epochs before that (`TIME_BUDGET_HOURS`, 11 hours by
default on Kaggle) and the version ends with `NOT FINISHED`. Attach that
version's output as input and `Save & Run All` again: the notebook copies the
output back and resumes. Repeat until the zip appears.

The notebook is a single file: it carries a copy of this package's code inside
it. It is generated, so do not edit it by hand:

```bash
uv run python -m talaria_sar.detection.build_notebook
```

A test fails if the notebook is older than the code it carries.

## Commands on the Mac

```bash
uv run python -m talaria_sar.detection.demo
```

```bash
uv run python -m talaria_sar.detection.benchmark
```

```bash
uv run python -m talaria_sar.detection.export --weights src/talaria_sar/detection/weights.nosync/onboard.pt --format onnx
```

```bash
uv run python -m talaria_sar.detection.evaluate --role onboard --weights src/talaria_sar/detection/weights.nosync/onboard.pt --data path/to/full_images.yaml --limit 200
```

```bash
uv run pytest tests/detection
```

```bash
TALARIA_SLOW=1 uv run pytest tests/detection/test_detection_notebook.py
```

The last one runs every notebook cell on a toy dataset (about 1 minute, no downloads).

## Export formats for the onboard model

| Target | Format | Built where | Command |
|---|---|---|---|
| Anything | ONNX | Mac, Colab, anywhere | `python -m talaria_sar.detection.export --format onnx` (the notebook does this) |
| Raspberry Pi 5 + Hailo-8L | `.hef`, 8-bit | Linux x86-64 with Hailo's Dataflow Compiler 3.x | `--format hailo --data full_images.yaml` |
| Jetson Orin Nano | TensorRT `.engine`, FP16 | On the Jetson itself | `--format engine` |

- Hailo's compiler is a free download but needs a Hailo Developer Zone account,
  and does not exist for macOS. Ultralytics calls it for you (`format=hailo`).
- A TensorRT engine only loads on the GPU type and TensorRT version that built it.
- An exported model has a fixed input size. The default is 1280 x 1280. For a
  16:9 camera `--imgsz 736 1280` has about 40 % fewer pixels to process (speed-up not measured).
- `OnboardDetector` loads `.pt`, `.onnx`, `.engine` and `*_hailo_model/` the same way.

## Files

| File | What it is |
|---|---|
| `types.py` | `Detector` interface, `Detection`, shared plumbing (`BaseDetector`) |
| `detectors.py` | `OnboardDetector`, `GroundDetector`, `load_*_detector()` |
| `config.py` | Settings and assumptions, where weights live, threshold files |
| `metrics.py` | Recall, precision, small-object versions, AP50, threshold picking (pure numpy) |
| `dataset.py` | YOLO-format reading, tiling, merging in extra datasets |
| `evaluate.py` | Score a detector on a dataset through the real interface |
| `benchmark.py` | Speed and size on this machine |
| `export.py` | ONNX / Hailo / TensorRT |
| `demo.py` | One-command demo on the fixture frames |
| `build_notebook.py` | Generates the notebook |

## How the scores are defined

- **Hit:** a predicted box overlapping a labelled person with IoU >= 0.5.
- **Small object:** labelled box under 32 x 32 px in the original image (the COCO definition).
- **Recall (small):** share of small labelled people that were found.
- **Precision (small):** small correct boxes / (small correct boxes + small false alarms).
- **AP50:** area under the precision-recall curve at IoU 0.5 for `swimmer`. With one class this is mAP50.
- The threshold is chosen on the first half of the validation images; the numbers are reported on the second half.

## Things to try if small-object recall is too low

1. `ONBOARD_MODEL = "yolo26n-p2.yaml"`: adds a detection head for the smallest
   objects. Measured about 25 % slower on the Mac. Not checked with the Hailo compiler.
2. `ONBOARD_IMGSZ = 1600` or higher: more pixels per swimmer, more work per frame.
3. `yolo26s.pt` onboard: about 4 times the weights, measured about 1.7 times slower on the Mac.
4. Fly lower. Halving altitude doubles the swimmer's size in pixels.
