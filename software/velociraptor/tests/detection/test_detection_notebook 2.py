"""The Colab / Kaggle training notebook.

Fast tests: the notebook on disk matches its generator, and every cell is valid Python.

Slow test (opt in with ``TALARIA_SLOW=1``): run every cell of the notebook for real on a
toy dataset, with untrained nano networks, one epoch, on the CPU. It downloads nothing.
It cannot say anything about accuracy; it proves the cells run in order and produce the
files the Mac expects.
"""

import json
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

from talaria_sar.detection import build_notebook
from talaria_sar.detection.dataset import write_data_yaml


def test_notebook_on_disk_is_up_to_date():
    assert build_notebook.NOTEBOOK_PATH.is_file(), (
        "run: python -m talaria_sar.detection.build_notebook"
    )
    assert build_notebook.NOTEBOOK_PATH.read_text() == build_notebook.build(), (
        "the notebook is stale (the code it carries has changed). "
        "Rebuild it: uv run python -m talaria_sar.detection.build_notebook"
    )


def test_notebook_is_valid_and_every_code_cell_compiles():
    notebook = json.loads(build_notebook.build())
    assert notebook["nbformat"] == 4
    kinds = [c["cell_type"] for c in notebook["cells"]]
    assert kinds[0] == "markdown" and kinds.count("code") == len(build_notebook.code_cells())
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            compile("".join(cell["source"]), "<notebook cell>", "exec")


def test_bundle_is_repeatable_and_contains_the_detector_code():
    assert build_notebook.bundle_base64() == build_notebook.bundle_base64()
    assert "detection/detectors.py" in build_notebook.BUNDLED_FILES
    for name in build_notebook.BUNDLED_FILES:
        assert (build_notebook.PACKAGE_ROOT / name).is_file(), name


def _make_toy_dataset(root, n_train: int = 12, n_val: int = 6):
    """Grey 'sea' with one small dark square per image, in the mirror's folder layout."""
    rng = np.random.default_rng(0)
    for split, count in (("train", n_train), ("val", n_val)):
        (root / "images" / split).mkdir(parents=True)
        (root / "labels" / split).mkdir(parents=True)
        for i in range(count):
            pixels = rng.integers(110, 150, (384, 512, 3), dtype=np.uint8)
            left, top, side = int(rng.integers(20, 470)), int(rng.integers(20, 340)), 16
            pixels[top : top + side, left : left + side] = 10
            Image.fromarray(pixels).save(root / "images" / split / f"{i}.jpg", quality=95)
            (root / "labels" / split / f"{i}.txt").write_text(
                f"0 {(left + side / 2) / 512:.6f} {(top + side / 2) / 384:.6f} "
                f"{side / 512:.6f} {side / 384:.6f}\n"
            )
    write_data_yaml(root / "data.yaml", root, ["images/train"], ["images/val"], ["swimmer", "boat"])


TOY_SETTINGS = """
ONBOARD_MODEL = GROUND_MODEL = "yolo26n.yaml"   # untrained nano: nothing to download
ONBOARD_IMGSZ = ONBOARD_EXPORT_IMGSZ = 320
GROUND_TILE = 256
ONBOARD_EPOCHS = GROUND_EPOCHS = 1
ONBOARD_BATCH = GROUND_BATCH = 4
DEVICE, WORKERS, TILE_WORKERS, PLOTS = "cpu", 0, 1, False
INSTALL_PACKAGES = SAVE_TO_GOOGLE_DRIVE = False
WORK_ROOT = {work!r}
DATASET_DIR = {data!r}
"""


@pytest.mark.skipif(os.environ.get("TALARIA_SLOW") != "1", reason="slow: set TALARIA_SLOW=1")
def test_notebook_runs_end_to_end_on_a_toy_dataset(tmp_path):
    data = tmp_path / "toy"
    _make_toy_dataset(data)
    cells = build_notebook.code_cells()
    assert cells[0].startswith(build_notebook.SETTINGS_MARKER)
    cells.insert(1, TOY_SETTINGS.format(work=str(tmp_path / "work"), data=str(data)))
    script = tmp_path / "notebook_as_script.py"
    script.write_text("\n\n".join(cells))

    result = subprocess.run(
        [sys.executable, str(script)], capture_output=True, text=True, timeout=1500, cwd=tmp_path
    )
    assert result.returncode == 0, result.stdout[-3000:] + "\n" + result.stderr[-6000:]

    deliver = tmp_path / "work" / "out" / "deliver"
    for name in (
        "onboard.pt",
        "onboard.onnx",
        "onboard.operating_point.json",
        "ground.pt",
        "ground.operating_point.json",
        "report.json",
        "report.md",
    ):
        assert (deliver / name).is_file(), f"missing {name}\n{result.stdout[-2000:]}"
    assert (tmp_path / "work" / "out" / "talaria_phase1_models.zip").is_file()

    reports = json.loads((deliver / "report.json").read_text())
    assert [r["threshold_rule"] for r in reports] == ["recall >= 0.95", "precision >= 0.95"]
    for report in reports:
        assert report["images_tune"] + report["images_report"] == 6
        assert report["size_mb"] > 0
        assert set(report["at_threshold"]) >= {"conf", "recall", "precision", "recall_small"}
    assert "map50" in reports[0]["ultralytics_val_all_classes"]
    # The bundled copy of the code was the one that ran, not the installed package.
    assert "talaria_src" in result.stdout


# Pretend the session clock runs out right after the first epoch: the first question (may the
# onboard model start?) gets an hour and a half, every later one gets nothing.
OUT_OF_TIME_AFTER_ONE_EPOCH = """
_answers = iter([1.5])
hours_left = lambda: next(_answers, 0.0)
"""


@pytest.mark.skipif(os.environ.get("TALARIA_SLOW") != "1", reason="slow: set TALARIA_SLOW=1")
def test_notebook_pauses_when_out_of_time_and_carries_on_in_a_new_session(tmp_path):
    """Kaggle: each version starts with empty disks, apart from the earlier output attached."""
    data = tmp_path / "toy"
    _make_toy_dataset(data)
    work, attached = tmp_path / "work", tmp_path / "attached_output"
    settings = TOY_SETTINGS.format(work=str(work), data=str(data)) + "ONBOARD_EPOCHS = 2\n"

    def run_session(name, cells):
        script = tmp_path / f"{name}.py"
        script.write_text("\n\n".join(cells))
        command = [sys.executable, str(script)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=1500, cwd=tmp_path)
        assert result.returncode == 0, result.stdout[-3000:] + "\n" + result.stderr[-6000:]
        return result.stdout

    # Session 1 runs out of time after the onboard model's first epoch (of two).
    cells = build_notebook.code_cells()
    helper = next(i for i, c in enumerate(cells) if "def train_or_resume" in c)
    cells.insert(helper + 1, OUT_OF_TIME_AFTER_ONE_EPOCH)
    cells.insert(1, settings)
    stdout = run_session("session_1", cells)
    assert "onboard: pausing after epoch 1" in stdout, stdout[-3000:]
    assert "NOT FINISHED" in stdout
    onboard = work / "out" / "runs" / "onboard"
    assert not (onboard / "DONE").exists() and not (work / "out" / "runs" / "ground").exists()
    assert not (onboard / "weights" / "paused.pt").exists()
    assert not (work / "out" / "talaria_phase1_models.zip").exists()
    # last.pt must still be resumable: Ultralytics strips the optimizer when training ends.
    import torch

    checkpoint = torch.load(onboard / "weights" / "last.pt", map_location="cpu", weights_only=False)
    assert checkpoint["epoch"] == 0 and checkpoint["optimizer"] is not None

    # Session 2: fresh disks (no dataset copy, no tiles, no output) and session 1's output attached.
    shutil.move(work / "out", attached)
    shutil.rmtree(work)
    cells = build_notebook.code_cells()
    cells.insert(1, settings + f"RESTORE_FROM = {str(attached)!r}\n")
    stdout = run_session("session_2", cells)
    assert "carrying on from" in stdout and "onboard resuming from" in stdout, stdout[-3000:]
    assert "NOT FINISHED" not in stdout
    results = (work / "out" / "runs" / "onboard" / "results.csv").read_text().strip().splitlines()
    assert len(results) == 1 + 2, results  # header, epoch 1 (session 1), epoch 2 (session 2)
    for name in ("onboard.pt", "onboard.onnx", "ground.pt", "report.json", "report.md"):
        assert (work / "out" / "deliver" / name).is_file(), name
    assert (work / "out" / "talaria_phase1_models.zip").is_file()
