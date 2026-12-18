# CAD

Everything is in aircraft coordinates unless a README says otherwise: X aft from the nose tip, Y to starboard, Z up, mm.

## `airframe/`: one folder per version

| Folder | What it is | Files |
|---|---|---|
| `hermes-0.0/` | First single-fan layout. Blended body, side inlets | STL |
| `hermes-b-manta/` | Tailless flying wing on a Ø105 nacelle, 400 mm span | STL (from my website model) |
| `spearhead-1.0/` | First Spearhead, out of the concept study | STL |
| `spearhead-2.0/` | Cropped 55° chined delta | STL |
| `spearhead-3.0/` | Ogee wing, rev T1 | STL |
| `spearhead-5.0/` | The airframe I built. Parametric Fusion script + drawings | STEP, STL, PDF, `.py` |
| `spearhead-5.3/` | 5.0 developed for printing: every printed part as its own STEP | STEP, 3MF |
| `spearhead-5.4-tw1/` | Removable outer panels + TW1 low-speed test wing. Has its own [README](airframe/spearhead-5.4-tw1/README.md) | STEP, STL, scripts |
| `spearhead-6.0/` | Later concept model | STL |

Versions in my history with no export here yet: **Spearhead 4.0, 5.1, 5.2A/B, 5.5 EB1**. Their CAD lives in Fusion 360 and I'll add exports.

The native Fusion files (`.f3d`) aren't in this repo yet. The STEP files open in any CAD package, and GitHub previews the STLs in the browser.

## `print-plates/`
Bambu H2S plates ready to slice. Every part is ≤ 240 mm.
- `1.0/`: first set.
- `2.0/`: CF-PLA, CF-PETG and PETG plates, one material per plate.

## `spearhead-mini-desk-model/`
Small display model and stand.
