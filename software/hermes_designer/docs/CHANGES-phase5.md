# Phase 5 — multi-panel planform and airfoil library (model 0.8.0)

- New core modules `planform.js`, `airfoils.js`, `calc/sections.js`; new page **Geometry & airfoils**
  (station editor, derived planform and per-panel table, top view with nose datum, centreline, MAC, CG and CG limits,
  neutral point, aerodynamic centre, EDF, battery, inlet/exhaust reservations and elevons; Reynolds and Mach number
  by station; Schrenk span loading with stall-onset check; airfoil library with polar import, Cl(α) chart and
  "apply section data").
- Schema: `planform` (disabled by default) and `airfoils` (NACA 64A009 geometry, no polars) added by `normalize` for
  projects older than 0.8.0; the change is listed in the load banner. Existing single-trapezoid projects give identical
  results (tested).
- Solver: engine values may carry `supersedes`; rules producing them are reported as comparisons instead of conflicts.
- Tests: `tests/geometry_airfoil.test.js` (13): single-panel equivalence with G2/G6–G8, two-panel hand values and numerical
  integration, validation, Schrenk lift integral, polar parsing/derivation/rejection, log-Re interpolation and
  out-of-range warnings, apply values and low-AR warning, stall-onset flag, supersedes behaviour, engine equivalence,
  body-panel S_cb, invalid-table fallback, 0.7.0 → 0.8.0 upgrade.
