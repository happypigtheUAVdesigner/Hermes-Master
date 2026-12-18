# Calcs

| What | Where |
|---|---|
| Concept study: ten layouts scored on NP, drag, top speed and stall | [`concept-study/concepts_dataset.csv`](concept-study/concepts_dataset.csv) |
| Constraint analysis, mass budget, CG envelope, propulsion/battery, stability and trim, V–n | [Hermes Designer](../software/hermes_designer/) (one solver behind all of these) |
| TW1 mass, trim and VLM scripts | [`cad/airframe/spearhead-5.4-tw1/source/`](../cad/airframe/spearhead-5.4-tw1/source/) |
| Spearhead 5.0 drag build-up (extra-drag terms for XFLR5) | [`xflr5/spearhead-5.0/README.md`](../xflr5/spearhead-5.0/README.md) |
| Launcher budget and BOM | [`launcher/`](../launcher/) |

My design spreadsheet (with the Constraint Analysis tab) isn't in here yet. I'll add an export.

## Concept study columns
`clmax` max lift coefficient · `sm` static margin (fraction of MAC) · `xcg` / `xnp` CG and neutral point (mm from nose) · `S_m2` wing area · `WS` wing loading (kg/m²) · `vmax_kmh` predicted top speed · `vs` stall speed (m/s) · `span`, `length` (mm).

C3 Spearhead won: ≈ 522 km/h with a 19.4 m/s stall.
