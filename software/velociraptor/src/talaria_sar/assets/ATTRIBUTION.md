# Where the pictures in this folder come from

All pictures were cut from frames of the **SeaDronesSee Object Detection v2**
dataset (University of Tübingen), validation split.

- **Licence: CC0 1.0 Universal (public domain).** Free to use, change and ship,
  including commercially, with no attribution required. Credit is given here anyway.
  Source of the licence statement: the official SeaDronesSee repository README
  ("dataset is Creative Commons CC0 1.0 Universal"), as read by the Phase 1 chat,
  and the `license:cc0-1.0` tag on the mirror below.
- **Downloaded from:** the unofficial Hugging Face mirror `dronefreak/SeaDronesSee`
  (YOLO format), path `data/images/val/shard_000/` and `data/labels/val/shard_000/`,
  on 2026-11-21. The official download page did not load when Phase 1 tried it.
- **Paper:** Varga, Kiefer, Messmer, Zell, "SeaDronesSee: A Maritime Benchmark for
  Detecting Humans in Open Water", WACV 2022.

| File | Source frame | What was done |
|---|---|---|
| `sea/sds_1771.jpg` | `1771.jpg` (5456 x 3632) | largest area with no labelled object, scaled to 2048 px |
| `sea/sds_3157.jpg` | `3157.jpg` (3632 x 5456) | same |
| `sea/sds_1436.jpg` | `1436.jpg` (5456 x 3632) | same |
| `person/sds_15410_*.png` (3) | `15410.jpg` (1920 x 1080) | swimmer label boxes + 18 % margin, person-shaped transparency |
| `person/sds_16744_0.png` | `16744.jpg` (3840 x 2160) | same |
| `person/sds_10443_*.png` (5) | `10443.jpg` (3840 x 2160) | same; one swimmer skipped (next to a black privacy block) |

Rebuild with `uv run python -m talaria_sar.sim.build_assets --raw <folder>` after
downloading the same frames and their label files (see `sim/build_assets.py`).

Frames looked at and NOT used: `12040.jpg` (oblique view, black privacy blocks),
`3502.jpg` (oblique view with shoreline).

## Important: these are also Phase 1 validation frames

The pictures come from SeaDronesSee's **validation** split, which Phase 1's
notebook uses to tune and score the detectors. A detector judged on simulator
frames built from these pictures has, in effect, seen them during tuning. Do
not use simulator frames to report detector accuracy; use Phase 1's own report.
