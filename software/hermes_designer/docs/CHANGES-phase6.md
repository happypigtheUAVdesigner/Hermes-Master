# Phase 6 — preliminary structural sizing (model 0.9.0)

- New `calc/structures.js` and the **Structures & V–n** page (replaces the V–n tab; the V–n chart is on the same page).
- New inputs: `FS_ult` (ultimate factor of safety, default 1.5 — added to older projects on load and listed in the
  banner), `n_neg` (negative limit load factor; default −0.4·n_lim by a fallback rule). `n_ult` = FS_ult·n_des.
- New engine values: M_root_calc, V_root_calc, sigma_spar, MS_struct, delta_tip, theta_tip, q_rev.
- `state.structure`: span-loading choice, spar (tube or caps), materials library (typical handbook values marked
  estimated), skin, mount allowables, servo linkage ratio, provenance.
- V–n: negative limit uses n_neg; the ultimate factor text uses FS_ult.
- Tests: `tests/structures.test.js` (12) — elliptic root shear/moment vs closed form (= ST11), Schrenk total lift,
  tube stress and unit-load deflection, cap-spar I and web shear, Bredt–Batho shear and twist sign, margin
  definitions, flutter text and unchecked list, missing material, negative margin, reversal formula, V–n n_neg,
  engine injection/confidence/FS scaling, 0.8.0 → 0.9.0 upgrade.
