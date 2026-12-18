"""The asset builder (sim/build_assets.py), on a frame drawn inside the test.

No downloaded pictures are used, so this runs anywhere. It checks the cuts,
not how good they look (the real outputs were checked by eye).
"""

import json

import numpy as np
import pytest
from PIL import Image

from talaria_sar.sim import build_assets
from talaria_sar.sim.assets import load_person_sprites, load_sea_textures

W, H = 1200, 800
# A dark "swimmer" in the lower right quarter: label box 900-960 x 600-640 px.
SWIMMER = (900, 600, 960, 640)


def make_raw(tmp_path, name="42", black_block=False):
    rng = np.random.default_rng(0)
    sea = np.clip(rng.normal((30, 90, 100), 6, (H, W, 3)), 0, 255).astype(np.uint8)
    x0, y0, x1, y1 = SWIMMER
    sea[y0 + 8 : y1 - 8, x0 + 10 : x1 - 10] = (20, 20, 25)  # wetsuit
    sea[y0 + 12 : y0 + 22, x0 + 25 : x0 + 35] = (230, 60, 40)  # red cap
    if black_block:
        sea[y1 + 2 : y1 + 12, x0 : x0 + 20] = 0  # a privacy block right next to the swimmer
    (tmp_path / "images").mkdir(parents=True)
    (tmp_path / "labels").mkdir(parents=True)
    Image.fromarray(sea).save(tmp_path / "images" / f"{name}.jpg", quality=95)
    cx, cy = (x0 + x1) / 2 / W, (y0 + y1) / 2 / H
    (tmp_path / "labels" / f"{name}.txt").write_text(
        f"0 {cx} {cy} {(x1 - x0) / W} {(y1 - y0) / H}\n"
    )
    return tmp_path


def test_sea_crop_keeps_clear_of_every_labelled_object(tmp_path):
    raw = make_raw(tmp_path / "raw")
    out = tmp_path / "out"
    out.mkdir()
    path = build_assets.make_sea(raw, "42", out)
    with Image.open(path) as im:
        crop_w, crop_h = im.size
    # The biggest clear strip is everything left of the swimmer (minus a 3 % margin).
    assert crop_w / crop_h == pytest.approx((900 - 0.03 * W) / H, rel=0.02)


def test_swimmer_cut_out_is_transparent_at_the_edge_and_solid_on_the_body(tmp_path):
    raw = make_raw(tmp_path / "raw")
    out = tmp_path / "out"
    out.mkdir()
    sizes = build_assets.make_swimmers(raw, "42", out)
    assert list(sizes) == ["sds_42_0.png"]
    rgba = np.asarray(Image.open(out / "sds_42_0.png"))
    assert rgba.shape[2] == 4
    alpha = rgba[..., 3]
    h, w = alpha.shape
    assert alpha[0, 0] < 20 and alpha[-1, -1] < 20  # corners: the photo's own sea is gone
    assert alpha[h // 2, w // 2] > 230  # middle of the body: solid
    # Longest side = box (60 px) + 18 % each side, and the box is taken as 1.1 m.
    assert sizes["sds_42_0.png"]["length_m"] == pytest.approx(1.1 * 1.36, rel=0.03)


def test_a_swimmer_next_to_a_privacy_block_is_skipped(tmp_path):
    raw = make_raw(tmp_path / "raw", black_block=True)
    out = tmp_path / "out"
    out.mkdir()
    assert build_assets.make_swimmers(raw, "42", out) == {}


def test_the_simulator_loads_what_the_builder_writes(tmp_path, monkeypatch):
    raw = make_raw(tmp_path / "raw")
    out = tmp_path / "assets"
    monkeypatch.setattr(build_assets, "SEA_FRAMES", ("42",))
    monkeypatch.setattr(build_assets, "SWIMMER_FRAMES", ("42",))
    build_assets.main(["--raw", str(raw), "--out", str(out)])

    textures, real_sea = load_sea_textures(out / "sea")
    sprites, real_person = load_person_sprites(out / "person")
    assert real_sea and real_person
    assert textures[0].ndim == 3 and sprites[0].rgba.shape[2] == 4
    expected = json.loads((out / "person" / "sprites.json").read_text())
    assert sprites[0].length_m == expected[sprites[0].name]["length_m"]
    # The "drawn" switch still ignores them.
    assert load_sea_textures(out / "sea", mode="drawn")[1] is False
