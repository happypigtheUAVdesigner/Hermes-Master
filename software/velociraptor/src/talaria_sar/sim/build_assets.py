"""Cut sea textures and swimmer cut-outs for the mock camera from SeaDronesSee frames.

    uv run python -m talaria_sar.sim.build_assets --raw out.nosync/seadronessee_raw

``--raw`` is a folder with ``images/<n>.jpg`` and ``labels/<n>.txt`` (YOLO
format: class, centre x, centre y, width, height, all as fractions of the
picture). Download them from the SeaDronesSee dataset (CC0); see
``assets/ATTRIBUTION.md`` for the exact frames used.

What it makes, in ``src/talaria_sar/assets/``:

* ``sea/sds_<n>.jpg``     the largest stretch of each frame with no labelled
                          object in it, at most 2048 px on its longest side.
* ``person/sds_<n>_<k>.png`` one cut-out per chosen swimmer: the label box
                          with a little sea around it, transparent wherever the
                          pixel looks like that photo's own sea (see ``person_mask``).
* ``person/sprites.json`` the real-world size of every cut-out.

WHY THE FRAMES ARE HAND-PICKED. Labels do not say whether a frame shows land, a
horizon or a black privacy block (SeaDronesSee blanks some areas out). The
frames below were looked at by eye first. Every cut is also checked for black
blocks and refused if it contains one.

ASSUMPTIONS (the photos carry no altitude in this version of the dataset):
* the longest side of a swimmer's label box is 1.1 m in real life, the same
  "visible person" length the simulator already uses;
* the sea textures keep ``SimConfig.texture_gsd_m_per_px`` (3 cm per pixel), so
  the size of the ripples in the simulated sea is a guess.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ASSET_DIR = Path(__file__).resolve().parents[1] / "assets"

#: Frames used for sea textures (looked at by eye: top-down, open water, no land).
SEA_FRAMES = ("1771", "3157", "1436")
#: Frames used for swimmer cut-outs (looked at by eye: roughly top-down).
SWIMMER_FRAMES = ("15410", "16744", "10443")

SWIMMER_CLASS = 0
PERSON_LENGTH_M = 1.1  # ASSUMPTION: see the module docstring
MAX_SEA_SIDE_PX = 2048
OBJECT_MARGIN = 0.03  # keep this share of the frame clear around every labelled object
SPRITE_PAD = 0.18  # sea kept around a swimmer, as a share of the box size on each side
MIN_SWIMMER_PX = 24  # smaller boxes make muddy cut-outs
BLACK_LIMIT = 0.002  # refuse a cut if more than 0.2 % of it is pure black (a privacy block)


@dataclass(frozen=True)
class Box:
    """A labelled object in pixels: x0, y0 (top left) to x1, y1."""

    cls: int
    x0: float
    y0: float
    x1: float
    y1: float


def read_labels(path: Path, width: int, height: int) -> list[Box]:
    boxes = []
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) != 5:
            continue
        cls, cx, cy, w, h = int(parts[0]), *map(float, parts[1:])
        boxes.append(
            Box(cls, (cx - w / 2) * width, (cy - h / 2) * height,
                (cx + w / 2) * width, (cy + h / 2) * height)
        )  # fmt: skip
    return boxes


def black_share(rgb: np.ndarray) -> float:
    """Share of pixels that are (almost) pure black."""
    return float(np.mean(rgb.max(axis=2) < 6))


def largest_clear_rectangle(width: int, height: int, boxes: list[Box]) -> tuple[int, int, int, int]:
    """The largest of the strips left, right, above or below all labelled objects.

    Simple, not optimal: it treats all the objects as one block (they are few
    and small in the chosen frames). Returns (x0, y0, x1, y1).
    """
    if not boxes:
        return 0, 0, width, height
    mx, my = OBJECT_MARGIN * width, OBJECT_MARGIN * height
    x0 = max(0, int(min(b.x0 for b in boxes) - mx))
    y0 = max(0, int(min(b.y0 for b in boxes) - my))
    x1 = min(width, int(max(b.x1 for b in boxes) + mx))
    y1 = min(height, int(max(b.y1 for b in boxes) + my))
    strips = [(0, 0, x0, height), (x1, 0, width, height), (0, 0, width, y0), (0, y1, width, height)]
    return max(strips, key=lambda s: (s[2] - s[0]) * (s[3] - s[1]))


def make_sea(raw: Path, name: str, out_dir: Path) -> Path:
    image = Image.open(raw / "images" / f"{name}.jpg").convert("RGB")
    boxes = read_labels(raw / "labels" / f"{name}.txt", *image.size)
    crop = image.crop(largest_clear_rectangle(*image.size, boxes))
    if black_share(np.asarray(crop)) > BLACK_LIMIT:
        raise ValueError(f"frame {name}: the clear area contains a black privacy block")
    crop.thumbnail((MAX_SEA_SIDE_PX, MAX_SEA_SIDE_PX), Image.Resampling.LANCZOS)
    path = out_dir / f"sds_{name}.jpg"
    crop.save(path, quality=88)
    return path


def person_mask(crop: Image.Image, pad_x: float, pad_y: float) -> Image.Image:
    """Transparency that follows the person (and their splash), not the whole box.

    The sea colour is measured on the crop's border, which is all sea. A pixel
    is opaque in proportion to how different it is from that colour, so the
    source photo's own sea mostly disappears and does not leave a coloured halo
    on a different sea. Limited to an oval over the label box, so waves further
    out are not picked up, then softened by a pixel or two.
    """
    rgb = np.asarray(crop, dtype=np.float32)
    height, width = rgb.shape[:2]
    bx, by = max(1, int(pad_x / 2)), max(1, int(pad_y / 2))
    border = np.concatenate(
        [rgb[:by].reshape(-1, 3), rgb[-by:].reshape(-1, 3),
         rgb[:, :bx].reshape(-1, 3), rgb[:, -bx:].reshape(-1, 3)]
    )  # fmt: skip
    sea = np.median(border, axis=0)
    diff = np.linalg.norm(rgb - sea, axis=2)
    border_diff = np.linalg.norm(border - sea, axis=1)
    low = float(np.percentile(border_diff, 95))  # how much plain sea varies
    high = max(low * 2.5, low + 20.0)
    alpha = np.clip((diff - low) / (high - low), 0.0, 1.0)

    oval = Image.new("L", (width, height), 0)
    ImageDraw.Draw(oval).ellipse(
        (pad_x * 0.5, pad_y * 0.5, width - pad_x * 0.5, height - pad_y * 0.5), fill=255
    )
    alpha *= (
        np.asarray(oval.filter(ImageFilter.GaussianBlur(max(1.0, pad_x / 3))), np.float32) / 255
    )

    # A dark wetsuit can be the same colour as dark water, and the colour test
    # alone then makes the body see-through. So the middle of the label box (an
    # oval 75 % of its size, where the torso is) is always fully opaque.
    box_w, box_h = width - 2 * pad_x, height - 2 * pad_y
    core = Image.new("L", (width, height), 0)
    ImageDraw.Draw(core).ellipse(
        (width / 2 - 0.375 * box_w, height / 2 - 0.375 * box_h,
         width / 2 + 0.375 * box_w, height / 2 + 0.375 * box_h),
        fill=255,
    )  # fmt: skip
    core_blur = max(1.0, min(box_w, box_h) / 12)
    core_alpha = np.asarray(core.filter(ImageFilter.GaussianBlur(core_blur)), np.float32) / 255
    alpha = np.maximum(alpha, core_alpha)
    mask = Image.fromarray((alpha * 255).astype(np.uint8), mode="L")
    # Close small holes in the person (a dark wetsuit can match dark water), then soften.
    mask = mask.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    return mask.filter(ImageFilter.GaussianBlur(radius=1.2))


def make_swimmers(raw: Path, name: str, out_dir: Path) -> dict[str, dict]:
    image = Image.open(raw / "images" / f"{name}.jpg").convert("RGB")
    width, height = image.size
    sizes = {}
    swimmers = [b for b in read_labels(raw / "labels" / f"{name}.txt", width, height)
                if b.cls == SWIMMER_CLASS]  # fmt: skip
    for k, box in enumerate(swimmers):
        box_w, box_h = box.x1 - box.x0, box.y1 - box.y0
        if max(box_w, box_h) < MIN_SWIMMER_PX:
            continue
        pad_x, pad_y = SPRITE_PAD * box_w, SPRITE_PAD * box_h
        area = (int(box.x0 - pad_x), int(box.y0 - pad_y), int(box.x1 + pad_x), int(box.y1 + pad_y))
        if area[0] < 0 or area[1] < 0 or area[2] > width or area[3] > height:
            continue  # touches the edge of the frame: the person may be cut off
        crop = image.crop(area)
        if black_share(np.asarray(crop)) > BLACK_LIMIT:
            continue  # a privacy block next to the swimmer
        rgba = crop.copy()
        rgba.putalpha(person_mask(crop, pad_x, pad_y))
        file_name = f"sds_{name}_{k}.png"
        rgba.save(out_dir / file_name)
        # The sprite's longest side covers the box's longest side plus padding.
        scale = max(crop.width, crop.height) / max(box_w, box_h)
        sizes[file_name] = {"length_m": round(PERSON_LENGTH_M * scale, 3)}
    return sizes


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--raw", type=Path, required=True, help="folder with images/ and labels/")
    parser.add_argument("--out", type=Path, default=ASSET_DIR, help="assets folder to write into")
    args = parser.parse_args(argv)

    sea_dir, person_dir = args.out / "sea", args.out / "person"
    sea_dir.mkdir(parents=True, exist_ok=True)
    person_dir.mkdir(parents=True, exist_ok=True)
    for name in SEA_FRAMES:
        path = make_sea(args.raw, name, sea_dir)
        with Image.open(path) as im:
            print(f"sea      {path.name}: {im.size[0]} x {im.size[1]} px")
    sizes: dict[str, dict] = {}
    for name in SWIMMER_FRAMES:
        made = make_swimmers(args.raw, name, person_dir)
        sizes.update(made)
        print(f"swimmers frame {name}: {len(made)} cut-out(s)")
    (person_dir / "sprites.json").write_text(json.dumps(sizes, indent=2) + "\n")
    print(f"{len(sizes)} cut-outs in total; sizes in {person_dir / 'sprites.json'}")


if __name__ == "__main__":
    main()
