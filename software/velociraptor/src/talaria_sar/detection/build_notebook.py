# ruff: noqa: E501  (this file is mostly notebook text; long lines are fine there)
"""Builds ``notebooks/train_detectors.ipynb``: the Colab / Kaggle training notebook.

    uv run python -m talaria_sar.detection.build_notebook

The notebook is GENERATED, do not edit it by hand: edit the cells below and
rebuild. It carries a copy of this package's code inside itself (a small zip in
one cell), so it is a single file to upload and it trains, scores and exports
with exactly the code the Mac runs. A test fails if the notebook is out of date.
"""

from __future__ import annotations

import base64
import io
import json
import zipfile
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]  # .../src/talaria_sar
NOTEBOOK_PATH = Path(__file__).resolve().parent / "notebooks" / "train_detectors.ipynb"

# The parts of talaria_sar the notebook needs. Not the simulator, not the tests.
BUNDLED_FILES = [
    "__init__.py",
    "imaging.py",
    "datatypes/__init__.py",
    "datatypes/common.py",
    "datatypes/messages.py",
    "datatypes/export.py",
    "detection/__init__.py",
    "detection/types.py",
    "detection/config.py",
    "detection/detectors.py",
    "detection/metrics.py",
    "detection/dataset.py",
    "detection/evaluate.py",
    "detection/export.py",
]

SETTINGS_MARKER = "# === SETTINGS: the only cell you normally need to edit ==="


def bundle_base64() -> str:
    """The bundled source files as a zip, base64-encoded. Same input -> same text."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in BUNDLED_FILES:
            info = zipfile.ZipInfo(f"talaria_sar/{name}", date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, (PACKAGE_ROOT / name).read_bytes())
    return base64.b64encode(buffer.getvalue()).decode("ascii")


INTRO = """\
# Talaria SAR, Phase 1: train the two person-in-water detectors

Runs on **Google Colab** or **Kaggle** with a GPU. Produces:

| | Model | Tuned for | Runs on |
|---|---|---|---|
| A. ONBOARD | YOLO26n (smallest current Ultralytics YOLO) | **recall**: a filter, false alarms are fine | Raspberry Pi 5 + Hailo-8L, Jetson Orin Nano |
| B. GROUND | YOLO26l trained on full-resolution tiles, run with SAHI tiling | **precision** | the ground-station computer |

**How to run on Colab**

1. `Runtime > Change runtime type > T4 GPU`.
2. Look at the SETTINGS cell. The defaults are sensible.
3. `Run all`. If the session dies, `Run all` again: finished steps are skipped and training resumes from the last saved epoch
   (results are kept on Google Drive).
4. At the end download `talaria_phase1_models.zip` and unzip it into `src/talaria_sar/detection/weights.nosync/` on the Mac.

**How to run on Kaggle** (a run is cut off after 12 hours, and each saved version starts with an empty `/kaggle/working`)

1. Session options: Accelerator `GPU T4 x2`, Internet on. In SETTINGS set `WORKERS = TILE_WORKERS = 4`.
2. `Save Version > Save & Run All (Commit)`. Training pauses by itself before the 12 hours run out (`TIME_BUDGET_HOURS`)
   and saves where it got to in the version's output.
3. When a version ends with `NOT FINISHED`, attach its output (`Add Input > Your Work >` this notebook) and
   `Save & Run All` again. The notebook finds that output, copies it back and carries on. Repeat until it finishes.
4. Download `talaria_out/talaria_phase1_models.zip` from the last version's Output tab.

Each run downloads the dataset again, and runs that train the ground model cut the tiles again: plan on roughly
30-60 minutes of each run going to that.

**Time.** Not measured (this notebook was written on a Mac without the dataset). Expect several hours per model on a T4.
To try the whole notebook quickly first, set `TRAIN_FRACTION = 0.1`, both `..._EPOCHS = 3` and `EVAL_LIMIT = 200`.

**Data and licences**

| Dataset | Licence | Used here |
|---|---|---|
| SeaDronesSee Object Detection v2 (Univ. of Tuebingen) | **CC0 1.0** (public domain), per the official repository README | yes, by default |
| AFO, Aerial dataset of Floating Objects (Kaggle) | CC BY-NC-SA 3.0 IGO: **non-commercial**, share-alike | no. Opt in with `EXTRA_YOLO_DATASETS` |
| MOBDrone (Zenodo) | CC BY 4.0, but about 249 GB | no. Opt in with `EXTRA_YOLO_DATASETS` |

The dataset is downloaded from `dronefreak/SeaDronesSee` on Hugging Face (7.4 GB): an **unofficial** mirror of the
official release, already converted to YOLO format. Official source: https://seadronessee.cs.uni-tuebingen.de/dataset

Software: Ultralytics is **AGPL-3.0** (free to use; if you distribute a product built on it you must open-source it
or buy their licence). SAHI is MIT.
"""

SETTINGS = (
    SETTINGS_MARKER
    + """

# --- A. ONBOARD model: small, tuned for recall ---
ONBOARD_MODEL = "yolo26n.pt"   # smallest current Ultralytics YOLO (pretrained on COCO)
ONBOARD_IMGSZ = 1280           # swimmers are tiny: 640 would lose most of them
ONBOARD_EPOCHS = 60
ONBOARD_BATCH = -1             # -1 = let Ultralytics pick what fits in GPU memory
ONBOARD_EXPORT_IMGSZ = 1280    # exported models have a FIXED input size. For a 16:9 camera use [736, 1280]
RECALL_TARGET = 0.95           # threshold = the highest one that still finds this share of people

# --- B. GROUND model: large, tuned for precision, trained on tiles ---
GROUND_MODEL = "yolo26l.pt"    # or "yolo26x.pt" (slower, a little better) or "rtdetr-l.pt"
GROUND_TILE = 1024             # tile side in pixels, for training AND for SAHI at inference
GROUND_EPOCHS = 40
GROUND_BATCH = -1
PRECISION_TARGET = 0.95        # threshold = the lowest one where this share of its boxes are real

# --- Both ---
PERSON_LABELS = ("swimmer",)   # the class that means "person in the water"
TRAIN_FRACTION = 1.0           # 0.1 = train on a tenth of the images (quick trial run)
EVAL_LIMIT = None              # e.g. 200 to score only 200 validation images (quick trial run)
PATIENCE = 20                  # stop early if validation has not improved for this many epochs
DEVICE = 0                     # GPU number. "cpu" works but is hopeless for real training
WORKERS = 2                    # data-loading processes (Colab has 2 CPU cores, Kaggle 4)
TILE_WORKERS = 2               # processes used to cut the tiles
PLOTS = True                   # save training curves and example pictures
INSTALL_PACKAGES = True
SAVE_TO_GOOGLE_DRIVE = True    # Colab only: keeps checkpoints if the session dies
WORK_ROOT = None               # None = pick automatically (see next cell)

# --- Sessions with a time limit (Kaggle cuts a run off after 12 hours) ---
TIME_BUDGET_HOURS = "auto"     # "auto" = 11 on Kaggle, no limit elsewhere. Training pauses between epochs in time
FINISH_RESERVE_HOURS = 1.0     # kept free at the end of the budget for scoring, export and saving the output
RESTORE_FROM = "auto"          # "auto" = on Kaggle, carry on from a previous version's output attached as input.
                               # Or the path of an earlier talaria_out folder. None = never restore

# --- Data ---
DATASET_DIR = None             # None = download SeaDronesSee. Or a folder that already has data.yaml
# More training data, already in YOLO format. class_map is THEIR class number -> OURS
# (ours: 0 swimmer, 1 boat, 2 jetski, 3 life_saving_appliances, 4 buoy). Example:
# EXTRA_YOLO_DATASETS = [{"name": "afo", "images": "/content/afo/images", "labels": "/content/afo/labels",
#                         "class_map": {0: 0}}]
EXTRA_YOLO_DATASETS = []

# --- Hailo (Raspberry Pi 5 + Hailo-8L) ---
# Path to Hailo's Dataflow Compiler wheel (DFC 3.x) that you uploaded here. "" = skip the .hef.
HAILO_DFC_WHEEL = ""
"""
)

PATHS = """\
import json, os, shutil, subprocess, sys, time
from pathlib import Path

ON_KAGGLE = os.path.isdir("/kaggle/working")
ON_COLAB = not ON_KAGGLE and os.path.isdir("/content")

# The session's clock starts when the Python kernel started, so "Run all" late in a session still counts right.
try:
    import psutil
    SESSION_START = psutil.Process().create_time()
except Exception:
    SESSION_START = time.time()
TIME_BUDGET = (11.0 if ON_KAGGLE else None) if TIME_BUDGET_HOURS == "auto" else TIME_BUDGET_HOURS

# DATA_ROOT: big scratch space (dataset + tiles, about 25 GB). OUT: results worth keeping.
if WORK_ROOT is not None:
    DATA_ROOT, OUT = Path(WORK_ROOT) / "data", Path(WORK_ROOT) / "out"
elif ON_KAGGLE:
    DATA_ROOT, OUT = Path("/kaggle/tmp/talaria_data"), Path("/kaggle/working/talaria_out")
elif ON_COLAB:
    DATA_ROOT, OUT = Path("/content/talaria_data"), Path("/content/talaria_out")
    if SAVE_TO_GOOGLE_DRIVE:
        from google.colab import drive
        drive.mount("/content/drive")
        OUT = Path("/content/drive/MyDrive/talaria_phase1")
else:
    DATA_ROOT, OUT = Path("talaria_data").resolve(), Path("talaria_out").resolve()

RUNS, DELIVER = OUT / "runs", OUT / "deliver"


def find_previous_output():
    \"\"\"An earlier run's talaria_out folder to carry on from, or None.\"\"\"
    if RESTORE_FROM is None or RESTORE_FROM == "":
        return None
    if RESTORE_FROM != "auto":
        return Path(RESTORE_FROM)
    if not ON_KAGGLE:
        return None
    # A notebook's output attached as input appears somewhere under /kaggle/input.
    found = [p for depth in range(1, 6)
             for p in Path("/kaggle/input").glob("/".join(["*"] * depth) + "/talaria_out")
             if (p / "runs").is_dir()]
    if len(found) > 1:
        print("several earlier outputs attached, using the first:", *found, sep="\\n  ")
    return found[0] if found else None


previous = find_previous_output()
if previous is not None and not any(RUNS.glob("*/weights/last.pt")):
    print("carrying on from", previous)
    shutil.copytree(previous, OUT, dirs_exist_ok=True)
elif ON_KAGGLE and previous is None:
    print("no earlier output attached: starting from scratch")

for folder in (DATA_ROOT, RUNS, DELIVER):
    folder.mkdir(parents=True, exist_ok=True)
print("scratch data:", DATA_ROOT)
print("results:     ", OUT)
print("time budget: ", "none" if TIME_BUDGET is None else f"{TIME_BUDGET} hours, {FINISH_RESERVE_HOURS} kept for the end")

if INSTALL_PACKAGES:
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q", "ultralytics>=8.4.200", "sahi>=0.14.0",
         "onnx", "onnxruntime", "onnxslim", "huggingface_hub"],
        check=True,
    )
"""

UNPACK = """\
# The project's own detector / scoring / export code, carried inside this notebook.
# (Generated by `python -m talaria_sar.detection.build_notebook`. Do not edit.)
import base64, io, zipfile

BUNDLE = (
{bundle_lines}
)
SRC = DATA_ROOT / "talaria_src"
if SRC.exists():
    shutil.rmtree(SRC)
zipfile.ZipFile(io.BytesIO(base64.b64decode(BUNDLE))).extractall(SRC)
sys.path.insert(0, str(SRC))

from talaria_sar.detection import GroundDetector, OnboardDetector, config
from talaria_sar.detection import dataset as ds
from talaria_sar.detection import export as ex
from talaria_sar.detection.evaluate import evaluate_detector, format_report_table
print("talaria_sar.detection loaded from", SRC)
"""

DATA = """\
# Get SeaDronesSee (7.4 GB, about 21,000 files: this takes a while) and describe it for Ultralytics.
if DATASET_DIR is None:
    download_dir = DATA_ROOT / "seadronessee"
    if not (download_dir / "DOWNLOADED").exists():
        from huggingface_hub import snapshot_download
        snapshot_download(repo_id="dronefreak/SeaDronesSee", repo_type="dataset",
                          local_dir=str(download_dir), allow_patterns=["data/*"])
        (download_dir / "DOWNLOADED").write_text(time.ctime())
    DATASET_DIR = download_dir / "data"
DATASET_DIR = Path(DATASET_DIR)

source = ds.read_data_yaml(DATASET_DIR / "data.yaml")
CLASS_NAMES = [source["names"][i] for i in sorted(source["names"])]
assert all(label in CLASS_NAMES for label in PERSON_LABELS), (PERSON_LABELS, CLASS_NAMES)
train_folders = [str(p.relative_to(source["root"])) for p in source["train"]]
val_folders = [str(p.relative_to(source["root"])) for p in source["val"]]

for extra in EXTRA_YOLO_DATASETS:
    added = ds.import_yolo_dataset(Path(extra["images"]), Path(extra["labels"]), source["root"],
                                   extra["name"], {int(k): int(v) for k, v in extra["class_map"].items()})
    train_folders.append(added["train_folder"])
    print("added", extra["name"], added)

FULL_YAML = ds.write_data_yaml(DATA_ROOT / "full_images.yaml", source["root"],
                               train_folders, val_folders, CLASS_NAMES)
full = ds.read_data_yaml(FULL_YAML)
print("classes:", CLASS_NAMES)
print("train images:", len(ds.list_images(full["train"])), " val images:", len(ds.list_images(full["val"])))
"""

TRAIN_HELPER = """\
from ultralytics import RTDETR, YOLO


def hours_left():
    \"\"\"Hours this session can still spend on training (TIME_BUDGET minus the reserve).\"\"\"
    if TIME_BUDGET is None:
        return float("inf")
    return TIME_BUDGET - FINISH_RESERVE_HOURS - (time.time() - SESSION_START) / 3600


def enough_time_for(epoch_seconds):
    \"\"\"Is there time for one more epoch? 0 = length not known yet: then ask for an hour.\"\"\"
    return hours_left() > 1.25 * (epoch_seconds or 3600) / 3600   # 25% spare: epochs vary in length


def longest_epoch_seconds(run_name):
    \"\"\"The longest epoch this run has had so far, in any session (0 if none yet).\"\"\"
    timing = RUNS / run_name / "epoch_seconds.json"
    return json.loads(timing.read_text())["longest"] if timing.exists() else 0.0


def train_or_resume(start_weights, run_name, **settings):
    \"\"\"Train, carry on from the last saved epoch, or skip if already finished.

    Returns best.pt once the run has finished. Returns None if it has not: it paused because the
    session's time is running out (TIME_BUDGET_HOURS). Run the notebook again to carry on.
    \"\"\"
    run_dir = RUNS / run_name
    weights = run_dir / "weights"
    best, last, paused = weights / "best.pt", weights / "last.pt", weights / "paused.pt"
    done, timing = run_dir / "DONE", run_dir / "epoch_seconds.json"
    if done.exists() and best.exists():
        print(run_name, "already trained:", best)
        return best
    if paused.exists():  # a session ended between pausing and tidying up
        shutil.move(paused, last)
    epoch_seconds = longest_epoch_seconds(run_name)
    if not enough_time_for(epoch_seconds):
        print(f"{run_name}: not enough session time left for another epoch. It carries on next run.")
        return None

    state = {"epoch_seconds": epoch_seconds, "paused": False}

    def pause_if_out_of_time(trainer):
        # Runs after every epoch, once last.pt is saved. trainer.stop already set means training is
        # ending anyway (last epoch, early stop, or the final validation of best.pt).
        if trainer.stop:
            return
        state["epoch_seconds"] = max(state["epoch_seconds"], trainer.epoch_time)
        timing.write_text(json.dumps({"longest": state["epoch_seconds"]}))
        if not enough_time_for(state["epoch_seconds"]):
            # When training ends, Ultralytics strips the optimizer out of last.pt, and a stripped
            # last.pt cannot be resumed. Keep a full copy and put it back afterwards.
            shutil.copyfile(trainer.last, paused)
            trainer.stop = state["paused"] = True
            print(f"\\n{run_name}: pausing after epoch {trainer.epoch + 1}: session time is running out.")

    model_class = RTDETR if "rtdetr" in str(start_weights).lower() else YOLO
    if last.exists():
        print(run_name, "resuming from", last)
        model = model_class(str(last))
        model.add_callback("on_fit_epoch_end", pause_if_out_of_time)
        model.train(resume=True)
    else:
        model = model_class(start_weights)
        model.add_callback("on_fit_epoch_end", pause_if_out_of_time)
        model.train(project=str(RUNS), name=run_name, exist_ok=True, device=DEVICE, workers=WORKERS,
                    plots=PLOTS, patience=PATIENCE, fraction=TRAIN_FRACTION, **settings)
    if state["paused"]:
        shutil.move(paused, last)
        return None
    done.write_text(time.ctime())
    return best
"""

TRAIN_ONBOARD = """\
# A. ONBOARD: whole images, shrunk to ONBOARD_IMGSZ. All five classes are trained, so the
# model learns that a buoy is a buoy and not a head.
onboard_best = train_or_resume(ONBOARD_MODEL, "onboard", data=str(FULL_YAML),
                               imgsz=ONBOARD_IMGSZ, epochs=ONBOARD_EPOCHS, batch=ONBOARD_BATCH)
"""

TRAIN_GROUND = """\
# B. GROUND: cut every image into full-resolution tiles first, then train on the tiles.
ground_best = None
if (RUNS / "ground" / "DONE").exists():
    ground_best = RUNS / "ground" / "weights" / "best.pt"
    print("ground already trained:", ground_best)
elif onboard_best is None:
    print("ground: waits until the onboard model has finished.")
elif not enough_time_for(longest_epoch_seconds("ground")):
    print("ground: not enough session time left for an epoch. It carries on next run.")
else:
    TILES = DATA_ROOT / f"tiles_{GROUND_TILE}"
    if not (TILES / "DONE").exists():
        for split in ("train", "val"):
            stats = ds.tile_dataset(ds.list_images(full[split]), TILES, split, tile=GROUND_TILE,
                                    overlap=config.GROUND.overlap, empty_keep=0.1, workers=TILE_WORKERS)
            print(split, stats)
        (TILES / "DONE").write_text(time.ctime())
    TILE_YAML = ds.write_data_yaml(DATA_ROOT / "tiles.yaml", TILES, ["images/train"], ["images/val"], CLASS_NAMES)
    ground_best = train_or_resume(GROUND_MODEL, "ground", data=str(TILE_YAML),
                                  imgsz=GROUND_TILE, epochs=GROUND_EPOCHS, batch=GROUND_BATCH)

ALL_TRAINED = onboard_best is not None and ground_best is not None
if not ALL_TRAINED:
    print("\\nNOT FINISHED: training has paused for this session. Scoring and export are skipped.")
"""

EVALUATE = """\
# Score both models on validation images THROUGH the detector interface the drone software uses
# (so the ground model is scored with its SAHI tiling), and choose each model's score threshold.
# The threshold is chosen on the first half of the validation images and the numbers below come
# from the second half. Skipped until both models have finished training.
if ALL_TRAINED:
    onboard_pt, ground_pt = DELIVER / "onboard.pt", DELIVER / "ground.pt"
    shutil.copyfile(onboard_best, onboard_pt)
    shutil.copyfile(ground_best, ground_pt)

    onboard = OnboardDetector(onboard_pt, imgsz=ONBOARD_IMGSZ, target_labels=PERSON_LABELS)
    ground = GroundDetector(ground_pt, slice_px=GROUND_TILE, target_labels=PERSON_LABELS)

    reports = []
    for detector, weights, mode, target in ((onboard, onboard_pt, "recall", RECALL_TARGET),
                                            (ground, ground_pt, "precision", PRECISION_TARGET)):
        print("scoring", detector.name, "...")
        report = evaluate_detector(detector, FULL_YAML, mode=mode, target=target,
                                   person_labels=PERSON_LABELS, limit=EVAL_LIMIT, progress_every=100)
        config.write_operating_point(weights, report["at_threshold"]["conf"], {
            "threshold_rule": report["threshold_rule"],
            "threshold_target_reached_on_tune": report["threshold_target_reached_on_tune"],
            "imgsz": ONBOARD_IMGSZ if mode == "recall" else GROUND_TILE,
        })
        if not report["threshold_target_reached_on_tune"]:
            print(f"WARNING: {detector.name} cannot reach {mode} >= {target} at any threshold.")
        reports.append(report)

    # Ultralytics' own validation of the onboard model, for the all-classes mAP50.
    native = YOLO(str(onboard_pt)).val(data=str(FULL_YAML), imgsz=ONBOARD_IMGSZ, device=DEVICE,
                                       plots=False, verbose=False)
    reports[0]["ultralytics_val_all_classes"] = {"map50": float(native.box.map50), "map50_95": float(native.box.map)}

    table = format_report_table(reports)
    (DELIVER / "report.json").write_text(json.dumps(reports, indent=1) + "\\n")
    (DELIVER / "report.md").write_text(table + "\\n")
    print(table)
    print("onboard, all five classes, Ultralytics val mAP50:", round(native.box.map50, 3))
else:
    print("scoring skipped: training is not finished.")
"""

EXPORT = """\
# Export the ONBOARD model for the drone computers. Skipped until training has finished.
if ALL_TRAINED:
    onnx_path = ex.export_onnx(onboard_pt, ONBOARD_EXPORT_IMGSZ)
    print("ONNX:", onnx_path, ex.check_onnx(onnx_path))

    if HAILO_DFC_WHEEL:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", HAILO_DFC_WHEEL], check=True)
        try:
            print("Hailo-8L HEF:", ex.export_hailo(onboard_pt, FULL_YAML, ONBOARD_EXPORT_IMGSZ))
        except ex.ExportUnavailable as reason:
            print("Hailo HEF NOT built:", reason)
    else:
        print("Hailo HEF skipped (HAILO_DFC_WHEEL is empty). See the note below.")
    print("TensorRT: build on the Jetson itself (see the note below).")
else:
    print("export skipped: training is not finished.")
"""

EXPORT_NOTE = """\
### The two formats this notebook cannot finish by itself

**Hailo-8L (`.hef`) for the Raspberry Pi 5.** Needs Hailo's Dataflow Compiler, which is a free download but only
after registering at the Hailo Developer Zone, and only runs on Linux x86-64. Download the **DFC 3.x** wheel
(Hailo-8/8L use 3.x, not 5.x), upload it here, put its path in `HAILO_DFC_WHEEL` and re-run the export cell.
Not tested: the wheel may not support the Python version Colab is running. If it does not install, the alternatives
are an Ubuntu x86 PC, or Ultralytics Platform's managed Hailo export. The command, anywhere the compiler is installed:

```
yolo export model=onboard.pt format=hailo name=hailo8l imgsz=1280 data=full_images.yaml
```

The HEF is 8-bit. Re-check recall on the Pi after converting: 8-bit models usually lose a little.

**TensorRT (`.engine`) for the Jetson Orin Nano.** An engine only works on the GPU type and TensorRT version that
built it, so build it on the Jetson. Copy `onboard.pt` there and run:

```
yolo export model=onboard.pt format=engine quantize=16 imgsz=1280
```
"""

PACKAGE = """\
# Zip everything the Mac needs, or say how to carry on.
if ALL_TRAINED:
    archive = shutil.make_archive(str(OUT / "talaria_phase1_models"), "zip", DELIVER)
    print("download this:", archive)
    for path in sorted(DELIVER.iterdir()):
        size = path.stat().st_size / 1e6 if path.is_file() else float("nan")
        print(f"  {path.name:40s} {size:8.1f} MB")
else:
    print("NOT FINISHED. Where training got to is saved in", OUT)
    if ON_KAGGLE:
        print("To carry on: attach this version's output (Add Input > Your Work > this notebook) and Save & Run All again.")
    else:
        print("To carry on: Run all again in a new session.")
"""

OUTRO = """\
### Back on the Mac

1. Unzip `talaria_phase1_models.zip` into `src/talaria_sar/detection/weights.nosync/`.
2. `uv run python -m talaria_sar.detection.demo` runs both models on the sample frames.
3. `uv run python -m talaria_sar.detection.benchmark` measures speed and size on the Mac.
4. Paste `report.md` and the benchmark table into the phase 1 notes.

The numbers in `report.md` are from SeaDronesSee validation images, which come from the same flights as the
training images (the real test labels are not public). Expect lower numbers over a different sea.
"""


def _cell(kind: str, text: str) -> dict:
    cell: dict = {"cell_type": kind, "metadata": {}, "source": text.splitlines(keepends=True)}
    if kind == "code":
        cell.update({"execution_count": None, "outputs": []})
    return cell


def code_cells() -> list[str]:
    """The source of every code cell, in order."""
    encoded = bundle_base64()
    lines = "\n".join(f'    "{encoded[i : i + 96]}"' for i in range(0, len(encoded), 96))
    return [
        SETTINGS,
        PATHS,
        UNPACK.replace("{bundle_lines}", lines),
        DATA,
        TRAIN_HELPER,
        TRAIN_ONBOARD,
        TRAIN_GROUND,
        EVALUATE,
        EXPORT,
        PACKAGE,
    ]


def build() -> str:
    """The notebook file's exact text."""
    code = code_cells()
    cells = [
        _cell("markdown", INTRO),
        *[_cell("code", c) for c in code[:8]],
        _cell("code", code[8]),
        _cell("markdown", EXPORT_NOTE),
        _cell("code", code[9]),
        _cell("markdown", OUTRO),
    ]
    notebook = {
        "cells": cells,
        "metadata": {
            "accelerator": "GPU",
            "colab": {"provenance": [], "gpuType": "T4"},
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
        },
        "nbformat": 4,
        "nbformat_minor": 4,
    }
    return json.dumps(notebook, indent=1, ensure_ascii=False) + "\n"


def main() -> None:
    NOTEBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    NOTEBOOK_PATH.write_text(build())
    print(f"wrote {NOTEBOOK_PATH} ({NOTEBOOK_PATH.stat().st_size / 1e3:.0f} kB)")


if __name__ == "__main__":
    main()
