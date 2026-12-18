# Aeronautical Study Softwares

Small utilities used while studying aeronautical engineering — starting with
common unit conversions used in flight performance calculations.

## Contents

- `unit_conversions.py` — conversions between units commonly used in
  aeronautics (airspeed, altitude).

## Running tests

```bash
python3 -m unittest discover tests
```

## Hermes Designer (`hermes_designer/`)

macOS app for conceptual/preliminary design of the Hermes 520 km/h EDF blended-wing-body UAV. One shared design
state and equation solver (≈280 equation forms, ≈300 variables, provenance and confidence on every value) feed 13 pages:
Requirements · Geometry (multi-panel planform, airfoil polars, span loading) · Aerodynamics (drag polar) · Constraint
diagram · Propulsion & electrical (coupled EDF–motor–ESC–battery) · Mass & packaging · CG envelope · Stability & trim
(speed × CG trim map) · Structures (conceptual loads, V–n, flutter status) · Mission performance (segments, energy vs
power) · Trade studies (sweeps, heat maps, tornado, Pareto, uncertainty cases, design variants) · Verification
dashboard · Reports & export (HTML design report). Every chart element is clickable for an explanation.

- Datum: nose plane, x = 0, for every station. CG = Σm·x/Σm; configurations cover lightest/heaviest
  battery at fully forward/aft bay stations and every payload on/off/released state.
- Web UI in `hermes_designer/web/`, native wrapper in `hermes_designer/macos/`.

```bash
hermes_designer/build_app.sh        # build and install /Applications/Hermes Designer.app
cd hermes_designer && npm install   # once: TypeScript (dev dependency, type checking only)
npm run verify                      # format check, tsc, Node tests, Python tests
```

Architecture, units, sign conventions, file format and model limitations: `hermes_designer/docs/ARCHITECTURE.md`.

Designs autosave to `~/Library/Application Support/Hermes Designer/state.json`.
