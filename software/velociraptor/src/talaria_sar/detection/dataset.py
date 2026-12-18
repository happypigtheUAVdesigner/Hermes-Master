"""Reading YOLO-format datasets, and cutting them into tiles for the ground model.

YOLO format: every image ``.../images/.../name.jpg`` has a text file
``.../labels/.../name.txt`` with one line per object:

    class_index  x_centre  y_centre  width  height      (all 0..1, relative to the image)

WHY TILES: the ground model is run with SAHI, which feeds it 1024 px tiles at
full resolution. So it must also be TRAINED on full-resolution tiles, otherwise
it learns swimmers at one size and is shown them at another.
"""

from __future__ import annotations

import random
import re
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}


@dataclass(frozen=True)
class LabelledImage:
    image_path: Path
    label_path: Path


def label_path_for(image_path: Path) -> Path:
    """Ultralytics' rule: swap the last ``/images/`` folder for ``/labels/``, suffix ``.txt``."""
    parts = list(image_path.parts)
    for i in range(len(parts) - 1, -1, -1):
        if parts[i] == "images":
            parts[i] = "labels"
            break
    else:
        raise ValueError(f"no 'images' folder in {image_path}")
    return Path(*parts).with_suffix(".txt")


def _natural_key(path: Path) -> list:
    """Sort '9.jpg' before '10.jpg' (plain sorting puts '10' first)."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", path.name)]


def list_images(folders: list[Path]) -> list[LabelledImage]:
    """Every image under the given folders, in a stable natural order."""
    paths: list[Path] = []
    for folder in folders:
        if not folder.is_dir():
            raise FileNotFoundError(f"image folder not found: {folder}")
        paths += [p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES]
    paths.sort(key=lambda p: (str(p.parent), _natural_key(p)))
    return [LabelledImage(p, label_path_for(p)) for p in paths]


def read_data_yaml(data_yaml: Path) -> dict:
    """Read an Ultralytics dataset file. Returns root, class names and split folders."""
    import yaml

    data = yaml.safe_load(Path(data_yaml).read_text())
    root = Path(data.get("path", "."))
    if not root.is_absolute():
        root = (Path(data_yaml).parent / root).resolve()
    names = data["names"]
    if isinstance(names, list):
        names = dict(enumerate(names))

    def folders(key: str) -> list[Path]:
        value = data.get(key) or []
        return [root / v for v in ([value] if isinstance(value, str) else value)]

    return {
        "root": root,
        "names": {int(k): str(v) for k, v in names.items()},
        "train": folders("train"),
        "val": folders("val"),
    }


def write_data_yaml(
    out_path: Path, root: Path, train: list[str], val: list[str], names: list[str]
) -> Path:
    """Write an Ultralytics dataset file with an absolute root (so it works from any folder)."""
    lines = [f"path: {Path(root).resolve()}", "train:"]
    lines += [f"  - {t}" for t in train]
    lines += ["val:"] + [f"  - {v}" for v in val]
    lines += [f"nc: {len(names)}", "names:"] + [f"  {i}: {n}" for i, n in enumerate(names)]
    out_path.write_text("\n".join(lines) + "\n")
    return out_path


def read_label_rows(label_path: Path) -> np.ndarray:
    """Rows of (class, x_centre, y_centre, width, height). Missing file = no objects."""
    if not label_path.is_file():
        return np.zeros((0, 5))
    rows = [line.split()[:5] for line in label_path.read_text().splitlines() if line.strip()]
    return np.asarray(rows, dtype=np.float64).reshape(-1, 5)


def rows_to_pixel_boxes(rows: np.ndarray, width: int, height: int) -> np.ndarray:
    """YOLO rows -> (N, 4) boxes as x_min, y_min, x_max, y_max in pixels."""
    cx, cy, w, h = rows[:, 1] * width, rows[:, 2] * height, rows[:, 3] * width, rows[:, 4] * height
    return np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)


# ---------------------------------------------------------------------------
# Tiling
# ---------------------------------------------------------------------------


def tile_origins(length: int, tile: int, overlap: float) -> list[int]:
    """Start positions of tiles along one axis, covering it fully.

    The last tile is pushed back so it ends exactly at the image edge.
    """
    if length <= tile:
        return [0]
    step = max(1, int(tile * (1.0 - overlap)))
    origins = list(range(0, length - tile + 1, step))
    if origins[-1] != length - tile:
        origins.append(length - tile)
    return origins


def boxes_in_tile(
    boxes: np.ndarray, left: int, top: int, tile_w: int, tile_h: int, min_visible: float
) -> tuple[np.ndarray, np.ndarray]:
    """Clip pixel boxes to a tile. Keeps a box if at least ``min_visible`` of it is inside.

    Returns (indices of the kept boxes, their clipped boxes in tile coordinates).
    """
    if len(boxes) == 0:
        return np.zeros(0, dtype=np.int64), np.zeros((0, 4))
    clipped = boxes.copy()
    clipped[:, [0, 2]] = (boxes[:, [0, 2]] - left).clip(0, tile_w)
    clipped[:, [1, 3]] = (boxes[:, [1, 3]] - top).clip(0, tile_h)
    area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    inside = (clipped[:, 2] - clipped[:, 0]) * (clipped[:, 3] - clipped[:, 1])
    keep = np.flatnonzero((area > 0) & (inside / np.maximum(area, 1e-9) >= min_visible))
    return keep, clipped[keep]


def _tile_one(job: tuple) -> tuple[int, int]:
    """Cut one image into tiles. Returns (tiles written, objects written)."""
    image_path, label_path, out_images, out_labels, tile, overlap, empty_keep, min_visible, seed = (
        job
    )
    rows = read_label_rows(label_path)
    # Seed from the file name, so the choice of empty tiles is repeatable and
    # does not depend on how many worker processes there are.
    rng = random.Random(zlib.crc32(f"{seed}:{image_path.name}".encode()))
    n_tiles = n_objects = 0
    with Image.open(image_path) as opened:
        image = opened.convert("RGB")
    width, height = image.size
    boxes = rows_to_pixel_boxes(rows, width, height)
    for top in tile_origins(height, tile, overlap):
        for left in tile_origins(width, tile, overlap):
            tile_w, tile_h = min(tile, width - left), min(tile, height - top)
            keep, clipped = boxes_in_tile(boxes, left, top, tile_w, tile_h, min_visible)
            if len(keep) == 0 and rng.random() >= empty_keep:
                continue  # most empty-sea tiles are skipped; a few stay as "nothing here" examples
            stem = f"{image_path.stem}_x{left}_y{top}"
            image.crop((left, top, left + tile_w, top + tile_h)).save(
                out_images / f"{stem}.jpg", quality=92
            )
            lines = [
                f"{int(rows[i, 0])} "
                f"{(b[0] + b[2]) / 2 / tile_w:.6f} {(b[1] + b[3]) / 2 / tile_h:.6f} "
                f"{(b[2] - b[0]) / tile_w:.6f} {(b[3] - b[1]) / tile_h:.6f}"
                for i, b in zip(keep, clipped, strict=True)
            ]
            (out_labels / f"{stem}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
            n_tiles += 1
            n_objects += len(keep)
    return n_tiles, n_objects


def tile_dataset(
    items: list[LabelledImage],
    out_root: Path,
    split: str,
    *,
    tile: int = 1024,
    overlap: float = 0.2,
    empty_keep: float = 0.1,
    min_visible: float = 0.4,
    seed: int = 0,
    workers: int = 2,
) -> dict[str, int]:
    """Cut labelled images into ``tile`` px tiles under ``out_root/images/<split>``.

    ``empty_keep`` is the share of object-free tiles to keep as negatives.
    ``min_visible``: an object cut by a tile edge is kept only if at least this
    share of its box is inside the tile.
    """
    out_images = Path(out_root) / "images" / split
    out_labels = Path(out_root) / "labels" / split
    out_images.mkdir(parents=True, exist_ok=True)
    out_labels.mkdir(parents=True, exist_ok=True)
    jobs = [
        (
            i.image_path,
            i.label_path,
            out_images,
            out_labels,
            tile,
            overlap,
            empty_keep,
            min_visible,
            seed,
        )
        for i in items
    ]
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_tile_one, jobs, chunksize=8))
    else:
        results = [_tile_one(job) for job in jobs]
    return {
        "source_images": len(items),
        "tiles": sum(r[0] for r in results),
        "objects": sum(r[1] for r in results),
    }


# ---------------------------------------------------------------------------
# Adding another dataset to the training set
# ---------------------------------------------------------------------------


def import_yolo_dataset(
    images_dir: Path, labels_dir: Path, out_root: Path, name: str, class_map: dict[int, int]
) -> dict[str, int]:
    """Bring another YOLO-format dataset into ours, translating its class numbers.

    ``class_map`` maps THEIR class index to OURS (e.g. their 0 'human' -> our 0
    'swimmer'). Objects of classes not in the map are dropped. Images are
    linked, not copied. Returns the relative train folder to add to the
    dataset file, as ``{"images": n, "objects": n}`` plus ``"train_folder"``.
    """
    out_images = Path(out_root) / "images" / "extra" / name
    out_labels = Path(out_root) / "labels" / "extra" / name
    out_images.mkdir(parents=True, exist_ok=True)
    out_labels.mkdir(parents=True, exist_ok=True)
    n_images = n_objects = 0
    for image_path in sorted(Path(images_dir).rglob("*")):
        if image_path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        rows = read_label_rows(Path(labels_dir) / f"{image_path.stem}.txt")
        kept = [r for r in rows if int(r[0]) in class_map]
        link = out_images / image_path.name
        if not link.exists():
            link.symlink_to(image_path.resolve())
        (out_labels / f"{image_path.stem}.txt").write_text(
            "".join(
                f"{class_map[int(r[0])]} {r[1]:.6f} {r[2]:.6f} {r[3]:.6f} {r[4]:.6f}\n"
                for r in kept
            )
        )
        n_images += 1
        n_objects += len(kept)
    return {"images": n_images, "objects": n_objects, "train_folder": f"images/extra/{name}"}
