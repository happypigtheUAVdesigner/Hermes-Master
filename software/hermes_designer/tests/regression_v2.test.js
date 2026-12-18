// A migrated v2 project must give the same results as v2 except where an equation was intentionally changed.
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, DEG, near } = require('./helpers.js');
const { Schema, Engine, Model, Tolerances } = M;
const baseline = require('./fixtures/baseline_v2.json');
const NOW = '2026-09-19T00:00:00.000Z';

/** Values whose equations were deliberately changed in Phase 0 (see docs/CHANGES-phase0.md). */
const CHANGED_ROOTS = [
  'x_np',               // legacy non-lifting-body correction now opt-in (off by default)
  'x_cg_fwd', 'SM_fwd', // forward limit derived at the actual CG (v2 used the target CG)
  'Cm_de',              // elevon pitch power about the actual CG
  'f_batt', 'f_prop',   // mass fractions now relative to the configuration mass, not the MTOW
  // Phase 2: coupled, installed, electrically limited propulsion (voltage sag, current limits, installation factors)
  'V_pack_load', 'RPM_max', 'ua_max', 'ua_V', 'T_V', 'P_V', 'T_static', 'I_max', 'P_elec_max', 'P_elec_V', 'I_V', 'V_max', 'eta_p_V',
];
/** Variables removed on purpose (replaced by the battery model). */
const REMOVED = new Set(['V_cell_load']);
/** Everything downstream of a changed root, through the current equation graph. */
function downstream(roots) {
  const set = new Set(roots);
  let grew = true;
  while (grew) {
    grew = false;
    for (const r of Model.rules) if (!set.has(r.out) && r.inp.some(k => set.has(k))) { set.add(r.out); grew = true; }
  }
  return set;
}
const ANGLE_DEG = new Set([...Schema.V2_ANGLE_IDS, ...Schema.V2_RATE_IDS]);
/** Iteratively solved values: compared at their documented convergence tolerance, not to machine precision. */
const ITERATIVE = { V_max: Tolerances.T.SPEED_ABS };

test('migrated v2 baseline reproduces every unchanged v2 result', () => {
  const st = Schema.migrate(baseline.state, NOW).state;
  st.analysis.launchMode = 'catapult'; // v2 had catapult launch only
  const v = Engine.run(st).res.val;
  // Every rule that calls the coupled propulsion solver consumes the whole THR input set: its output changed in Phase 2.
  const thrustRules = Model.rules.filter(r => Model.THR.every(k => r.inp.includes(k))).map(r => r.out);
  const changed = downstream([...CHANGED_ROOTS, ...thrustRules]);
  let compared = 0;
  const diffs = [];
  for (const [k, old] of Object.entries(baseline.results)) {
    if (changed.has(k) || REMOVED.has(k)) continue;
    const expect = ANGLE_DEG.has(k) ? old * DEG : old;
    const got = k === 'm' ? v.m : v[k];
    if (typeof got !== 'number') { diffs.push(`${k}: missing in v3`); continue; }
    const absTol = ITERATIVE[k] || 1e-12;
    if (Tolerances.relDiff(got, expect) > 1e-9 && Math.abs(got - expect) > absTol) diffs.push(`${k}: v2 ${expect} v3 ${got}`);
    compared++;
  }
  assert.deepEqual(diffs, []);
  assert.ok(compared > 200, `compared ${compared} values`);
});

test('with the legacy body correction switched on, the v2 neutral point is reproduced exactly', () => {
  const st = Schema.migrate(baseline.state, NOW).state;
  st.analysis.npBodyCorrection = true;
  const v = Engine.run(st).res.val;
  near(v.x_np, baseline.results.x_np, 1e-12);
  near(v.SM, baseline.results.SM, 1e-12);
});

test('intentional change: forward CG limit now satisfies the trim equation at the limit itself', () => {
  const st = Schema.migrate(baseline.state, NOW).state;
  const v = Engine.run(st).res.val;
  const x = v.x_cg_fwd;
  const cm = v.Cm0_w - v.CLmax * (v.x_np - x) / v.MAC + v.CL_de * v.delta_up * (v.x_e - x) / v.MAC;
  near(cm, 0, 1e-12, 'Cm at CL_max with full up-elevon');
  near(v.SM_fwd, (v.x_np - x) / v.MAC, 1e-12);
});
