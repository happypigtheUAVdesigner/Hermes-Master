"""Loads the pictures the mock camera uses: sea backgrounds and person cut-outs.

Real photos live in ``src/talaria_sar/assets/sea`` (JPEG/PNG sea surface seen
from above) and ``src/talaria_sar/assets/person`` (PNG cut-outs with a
transparent background). If a folder is empty, a drawn placeholder is used so
that the simulator and the tests still run. Placeholders are clearly NOT
realistic: never judge a detector on them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ASSET_DIR = Path(__file__).resolve().parents[1] / "assets"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}

# Which pictures the simulator uses:
#   "auto"   real photos if the asset folders have any, otherwise drawn placeholders
#   "real"   real photos, and an error if there are none
#   "drawn"  always the drawn placeholders, even when photos exist
# WHY "drawn" EXISTS: the colour-blob stand-in detector only works on the drawn
# sea (on a real sea it fires on every whitecap), so runs without trained
# Phase 1 models need a way to keep the drawn pictures.
ASSET_MODES = ("auto", "real", "drawn")


def _check_mode(mode: str) -> None:
    if mode not in ASSET_MODES:
        raise ValueError(f"asset mode must be one of {ASSET_MODES}, not {mode!r}")


@dataclass
class PersonSprite:
    """A person cut-out: RGBA pixels plus how long it is in real life."""

    rgba: np.ndarray  # shape (h, w, 4), uint8; channel 4 is transparency
    length_m: float  # real-world length of the sprite's longest side
    name: str


def _image_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)


# ---------------------------------------------------------------------------
# Sea backgrounds
# ---------------------------------------------------------------------------


def placeholder_sea(seed: int = 0, size_px: int = 1024) -> np.ndarray:
    """Draw a fake sea texture: blue-green noise smeared into wave streaks."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 1.0, (size_px, size_px)).astype(np.float32)
    # Blur more along x than y so the noise looks like wave crests.
    coarse = Image.fromarray(((noise * 40) + 128).clip(0, 255).astype(np.uint8))
    waves = np.asarray(coarse.filter(ImageFilter.GaussianBlur(6)), dtype=np.float32)
    ripples = np.asarray(coarse.filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float32)
    shade = (waves - 128) * 2.5 + (ripples - 128) * 0.6
    base = np.array([18.0, 78.0, 112.0])  # deep blue-green
    image = base + shade[..., None] * np.array([0.5, 0.9, 1.0])
    return image.clip(0, 255).astype(np.uint8)


def load_sea_textures(
    folder: Path | None = None, mode: str = "auto"
) -> tuple[list[np.ndarray], bool]:
    """Return (list of RGB sea images, True if they are real photos)."""
    _check_mode(mode)
    folder = folder if folder is not None else ASSET_DIR / "sea"
    files = [] if mode == "drawn" else _image_files(folder)
    if not files:
        if mode == "real":
            raise FileNotFoundError(f"asset mode 'real' but there are no sea photos in {folder}")
        return [placeholder_sea()], False
    return [np.asarray(Image.open(f).convert("RGB")) for f in files], True


# ---------------------------------------------------------------------------
# Person cut-outs
# ---------------------------------------------------------------------------


def placeholder_person(length_m: float = 1.1) -> PersonSprite:
    """Draw a simple top-down swimmer: head, shoulders, orange lifejacket, foam."""
    size = 96
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((14, 6, 82, 90), fill=(225, 235, 240, 110))  # foam around the body
    draw.ellipse((30, 36, 66, 84), fill=(235, 110, 30, 255))  # lifejacket / torso
    draw.ellipse((22, 40, 34, 70), fill=(205, 160, 130, 255))  # left arm
    draw.ellipse((62, 40, 74, 70), fill=(205, 160, 130, 255))  # right arm
    draw.ellipse((36, 14, 60, 40), fill=(60, 45, 35, 255))  # head (dark hair from above)
    img = img.filter(ImageFilter.GaussianBlur(1.2))  # soften the hard drawn edges
    return PersonSprite(rgba=np.asarray(img), length_m=length_m, name="placeholder")


def load_person_sprites(
    folder: Path | None = None, default_length_m: float = 1.1, mode: str = "auto"
) -> tuple[list[PersonSprite], bool]:
    """Return (list of person sprites, True if they are real cut-outs).

    An optional ``sprites.json`` in the folder gives real-world sizes:
    ``{"swimmer_01.png": {"length_m": 1.3}}``.
    """
    _check_mode(mode)
    folder = folder if folder is not None else ASSET_DIR / "person"
    files = [] if mode == "drawn" else [f for f in _image_files(folder) if f.suffix == ".png"]
    if not files:
        if mode == "real":
            raise FileNotFoundError(f"asset mode 'real' but there are no cut-outs in {folder}")
        return [placeholder_person(default_length_m)], False
    sizes_file = folder / "sprites.json"
    sizes = json.loads(sizes_file.read_text()) if sizes_file.exists() else {}
    sprites = []
    for f in files:
        length = sizes.get(f.name, {}).get("length_m", default_length_m)
        sprites.append(
            PersonSprite(
                rgba=np.asarray(Image.open(f).convert("RGBA")), length_m=length, name=f.name
            )
        )
    return sprites, True
