# Pictures for the mock camera

Since Phase 5 the folders hold **real aerial photos**: 3 sea textures and 9
swimmer cut-outs from the SeaDronesSee dataset (CC0). Sources and how they were
cut: [ATTRIBUTION.md](ATTRIBUTION.md). The script that made them:
`src/talaria_sar/sim/build_assets.py`.

Which pictures the simulator uses is a switch (`SimWorld(assets=...)`,
`sar-full-demo --assets ...`): `auto` (photos if present, the default),
`real` (photos, error if missing) or `drawn` (the old placeholders). The
full demo picks `drawn` when only the colour-blob stand-in detector is
available, because that stand-in fires on every whitecap of a real sea.

Known limits of the cut-outs: the photos carry no altitude, so each swimmer is
assumed to be 1.1 m long and the sea textures 3 cm per pixel; a faint tint of
the source photo's sea remains under each swimmer's torso; and a pasted person
never matches the lighting, ripples or blur of the sea it is pasted onto.

| Folder | Put here | Format |
|---|---|---|
| `sea/` | Photos of open sea taken looking straight down (no boats, land or horizon) | `.jpg` or `.png`, ideally 1500 px wide or more |
| `person/` | Cut-outs of a person in the water seen from above, with a transparent background | `.png` with transparency |

The simulator picks them up automatically the next time it runs. After adding
pictures, rebuild the sample data with `uv run python -m talaria_sar.testing`.

Optional: `person/sprites.json` gives the real-world length of each cut-out, e.g.
`{"swimmer_01.png": {"length_m": 1.3}}`. Without it, 1.1 m is assumed.

## Licences

Record every picture added here in `ATTRIBUTION.md` (source, author, licence).
Talaria may be used commercially, so avoid pictures and datasets that are licensed for
non-commercial use only unless that has been checked.
