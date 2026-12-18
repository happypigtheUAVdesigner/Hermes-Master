# Phase 0 — behaviour changes relative to app 1.0 (schema v2)

Intentional (covered by `tests/regression_v2.test.js`; everything else reproduces v2 exactly):
1. **Neutral point**: the non-lifting-fuselage correction is now opt-in (Analysis settings). Default x_np = wing AC,
   labelled low-order. With the option on, v2's x_np is reproduced exactly.
2. **Forward CG limit**: derived at the evaluated CG itself (v2 measured the elevon arm from the target CG).
3. **Elevon pitch power Cm_δ**: about the active configuration CG (target CG only when the layout is incomplete).
4. **Mass**: `m` split into the MTOW requirement `m_mtow` and the analysis mass `m` chosen by the mass basis
   (MTOW by default = v2 behaviour). Battery/propulsion fractions are now relative to the configuration mass.
5. **Numerics**: V_max bisection stops at `SPEED_ABS` (1e-4 m/s) instead of a fixed iteration count.
6. **Angles** stored in radians (display unchanged in degrees).
7. **Validation**: impossible inputs are rejected at entry; stored invalid values are excluded and reported.
8. **Structured failures**: every failed equation reports a code, explanation and suggested correction.
