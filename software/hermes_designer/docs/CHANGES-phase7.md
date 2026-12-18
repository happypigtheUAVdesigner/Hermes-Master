# Phase 7 — decision support (model 1.0.0, app 2.0.0)

- 13-page navigation (Requirements … Reports & export); old tab links redirect (Missing & checks → Verification,
  Equations → Reports & export, optimiser → Trade studies). Each page shows the requirements tied to it.
- `calc/requirements.js` + Requirements page and Verification dashboard (overall status, counts, top-5 issues,
  next action, category summary). Manual verification evidence for flutter, unchecked structure and manufacturing review.
- `ConstraintCalc.compute` exposes `curveAt(key, W/S)`; the constraint curves feed requirements CON-*.
- `calc/trade.js` + Trade studies page: saved definitions, 1-D sweep charts with constraint regions, 2-D heat map,
  tornado ranking, Pareto front, CSV export, limiting-requirement reporting, invalid/extrapolated flags.
- `calc/uncertainty.js`: low/nominal/high one-at-a-time and combined bounding cases; margins, safety factor, reserves,
  measurement and model uncertainty reported separately.
- `calc/variants.js`: named design variants, explicit upgrade of older variants, comparison view and chart.
- `calc/report.js`: exportable HTML design report with evidence label, verification matrix, sources and limitations.
- Aerodynamics page lists the aerodynamic assumptions in use; fixed "[object Object]" in unsolved-value reasons.
- Tests: `tests/decision.test.js` (22) including the §20 integration cases (mass, battery position, wing area, motor,
  altitude, geometry/MAC reference, component envelope, missing data → unknown).
