"""Dataset reading and tiling, on small made-up images written to a temp folder."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from talaria_sar.detection.dataset import (
    boxes_in_tile,
    label_path_for,
    list_images,
    read_data_yaml,
    read_label_rows,
    rows_to_pixel_boxes,
    tile_dataset,
    tile_origins,
    write_data_yaml,
)


def test_label_path_follows_the_ultralytics_rule():
    image = Path("/data/images/train/shard_000/12.jpg")
    assert label_path_for(image) == Path("/data/labels/train/shard_000/12.txt")
    with pytest.raises(ValueError):
        label_path_for(Path("/data/pictures/12.jpg"))


@pytest.mark.parametrize(
    ("length", "tile", "overlap"),
    [(1080, 1024, 0.2), (1920, 1024, 0.2), (3840, 1024, 0.2), (5456, 640, 0.25), (1024, 1024, 0.2)],
)
def test_tiles_cover_the_whole_axis_and_stay_inside(length, tile, overlap):
    origins = tile_origins(length, tile, overlap)
    assert origins[0] == 0
    assert origins[-1] + tile == length  # last tile ends exactly at the edge
    assert all(b - a <= tile for a, b in zip(origins, origins[1:], strict=False))  # no gaps
    assert origins == sorted(set(origins))


def test_image_smaller_than_a_tile_is_one_tile():
    assert tile_origins(600, 1024, 0.2) == [0]


def test_boxes_in_tile_clips_and_drops_slivers():
    boxes = np.array(
        [
            [10.0, 10.0, 30.0, 30.0],  # fully inside
            [90.0, 10.0, 110.0, 30.0],  # half inside (cut by the right edge at 100)
            [98.0, 10.0, 118.0, 30.0],  # only a 10 % sliver inside
            [300.0, 300.0, 320.0, 320.0],  # elsewhere
        ]
    )
    keep, clipped = boxes_in_tile(boxes, left=0, top=0, tile_w=100, tile_h=100, min_visible=0.4)
    assert keep.tolist() == [0, 1]
    assert clipped[1].tolist() == [90.0, 10.0, 100.0, 30.0]


def _make_dataset(root: Path, size: tuple[int, int] = (300, 200)) -> None:
    """Two images: one with two objects, one empty. Names chosen to test natural sorting."""
    for split in ("train", "val"):
        (root / "images" / split).mkdir(parents=True)
        (root / "labels" / split).mkdir(parents=True)
    rng = np.random.default_rng(0)
    for name in ("2", "10"):
        pixels = rng.integers(0, 255, (size[1], size[0], 3), dtype=np.uint8)
        Image.fromarray(pixels).save(root / "images" / "train" / f"{name}.jpg")
    # class x_centre y_centre width height, relative to a 300 x 200 image
    (root / "labels" / "train" / "2.txt").write_text("0 0.1 0.1 0.1 0.1\n4 0.9 0.9 0.1 0.2\n")
    (root / "labels" / "train" / "10.txt").write_text("")


def test_yaml_round_trip_and_natural_order(tmp_path):
    _make_dataset(tmp_path)
    yaml_path = write_data_yaml(
        tmp_path / "d.yaml", tmp_path, ["images/train"], ["images/val"], ["swimmer", "boat"]
    )
    data = read_data_yaml(yaml_path)
    assert data["names"] == {0: "swimmer", 1: "boat"}
    assert data["train"] == [tmp_path.resolve() / "images/train"]
    items = list_images(data["train"])
    assert [i.image_path.stem for i in items] == ["2", "10"]  # 2 before 10, not "10" < "2"
    assert items[0].label_path.is_file()


def test_reading_labels_as_pixel_boxes(tmp_path):
    _make_dataset(tmp_path)
    rows = read_label_rows(tmp_path / "labels/train/2.txt")
    assert rows.shape == (2, 5)
    boxes = rows_to_pixel_boxes(rows, width=300, height=200)
    assert boxes[0] == pytest.approx([15, 10, 45, 30])
    assert read_label_rows(tmp_path / "labels/train/missing.txt").shape == (0, 5)


def test_tiling_keeps_objects_and_writes_valid_labels(tmp_path):
    _make_dataset(tmp_path)
    items = list_images([tmp_path / "images/train"])
    out = tmp_path / "tiles"
    stats = tile_dataset(items, out, "train", tile=128, overlap=0.25, empty_keep=0.0, workers=1)
    tiles = sorted((out / "images/train").glob("*.jpg"))
    labels = sorted((out / "labels/train").glob("*.txt"))
    assert stats["source_images"] == 2
    assert stats["tiles"] == len(tiles) == len(labels) > 0
    # empty_keep=0: every kept tile has at least one object, and the empty image gives none.
    assert all(t.stem.startswith("2_") for t in tiles)
    assert stats["objects"] >= 2  # both objects survive (objects in overlaps are counted twice)
    for tile_path, label_path in zip(tiles, labels, strict=True):
        with Image.open(tile_path) as tile:
            assert tile.size[0] <= 128 and tile.size[1] <= 128
        rows = read_label_rows(label_path)
        assert len(rows) >= 1
        assert set(rows[:, 0].astype(int)) <= {0, 4}  # class ids are carried through unchanged
        assert rows[:, 1:].min() >= 0.0 and rows[:, 1:].max() <= 1.0


def test_tiling_is_repeatable_and_keeps_some_empty_tiles(tmp_path):
    _make_dataset(tmp_path)
    items = list_images([tmp_path / "images/train"])
    runs = []
    for attempt in ("a", "b"):
        out = tmp_path / attempt
        tile_dataset(items, out, "train", tile=64, overlap=0.0, empty_keep=0.5, seed=3, workers=1)
        runs.append(sorted(p.name for p in (out / "images/train").glob("*.jpg")))
    assert runs[0] == runs[1]
    assert any(name.startswith("10_") for name in runs[0])  # tiles from the object-free image


def test_importing_another_dataset_translates_and_drops_classes(tmp_path):
    from talaria_sar.detection.dataset import import_yolo_dataset

    theirs = tmp_path / "theirs"
    (theirs / "pics").mkdir(parents=True)
    (theirs / "txt").mkdir()
    Image.fromarray(np.zeros((40, 60, 3), dtype=np.uint8)).save(theirs / "pics" / "a.jpg")
    # Their class 2 = human (ours: 0 swimmer); their class 7 = something we do not train on.
    (theirs / "txt" / "a.txt").write_text("2 0.5 0.5 0.2 0.2\n7 0.1 0.1 0.1 0.1\n")

    ours = tmp_path / "ours"
    added = import_yolo_dataset(theirs / "pics", theirs / "txt", ours, "theirs", {2: 0})
    assert added == {"images": 1, "objects": 1, "train_folder": "images/extra/theirs"}
    items = list_images([ours / added["train_folder"]])
    assert len(items) == 1
    rows = read_label_rows(items[0].label_path)
    assert rows.shape == (1, 5) and rows[0, 0] == 0
    with Image.open(items[0].image_path) as linked:  # the link resolves to the real picture
        assert linked.size == (60, 40)
