// Run: npm test  (or: node --test hermes_designer/tests)
// Original v1.0 test cases, adapted to schema v3 (input records, angles in radians). Intent unchanged.
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, DEG, near, suggestedState } = require('./helpers.js');
const { Model, Solver, Engine, Defaults, CG, Aero: A, EDF, Provenance } = M;

function solved(extra) {
  const st = suggestedState(extra);
  st.analysis.launchMode = 'catapult'; // the original tests exercise the catapult launch model
  return { st, ...Engine.run(st) };
}

test('ISA at 100 m', () => {
  const a = A.isa(100, 0);
  near(a.T, 287.5, 0.01); near(a.p, 100129, 5); near(a.rho, 1.2133, 1e-3); near(a.a, 339.91, 0.05);
});

test('planform: MAC and area from the spreadsheet chords', () => {
  const v = solved().res.val;
  near(v.S_w, 0.0534, 1e-6); near(v.MAC * 1000, 139.87, 0.05, 'MAC mm'); near(v.AR, 2.996, 1e-3);
  near(v.V_tgt * 3.6, 520, 1e-9); near(v.M, 0.425, 1e-3);
});

test('17 N drag back-solves CD0 and matches the component build-up', () => {
  const v = solved().res.val;
  near(v.CL_V, 0.0508, 1e-3); near(v.CD0, 0.0248, 3e-4);
  assert.ok(Math.abs(v.CD0_build / v.CD0 - 1) < 0.1);
});

test('EDF chart: η = KF·λ/KP reproduces the published efficiency peaks', () => {
  near(EDF.coeffs(0.41, 0.0051).eta, 0.50, 0.03, '51 cm²');
  near(EDF.coeffs(0.87, 0.00375).eta, 0.51, 0.03, '37.5 cm²');
  near(EDF.coeffs(0.87, 0.00296).eta, 0.665, 0.04, '29.6 cm²');
});

test('smallest nozzle is fastest at 520 km/h', () => {
  const v = solved().res.val;
  const ds = Model.drag(v), ts = Model.thr(v);
  const vm = EDF.CURVES.map(c => A.vmax(Object.assign({}, ds, ts, { A: c.A })));
  assert.ok(vm[0] > vm[1] && vm[1] > vm[2], vm.join(','));
});

test('Panknin: 2° washout trims at CL≈0.05 with SM 5 % (zero elevon at 520 km/h)', () => {
  const v = solved().res.val;
  near(v.theta_w_opt, 2.0 * DEG, 0.05 * DEG); near(v.CL_trim0, v.CL_V, 0.002);
});

test('solver reports what is missing and flags over-constrained inputs', () => {
  const st = Defaults.state();
  const plain = Provenance.values(st.inputs);
  const r = Solver.solve(Model, plain);
  assert.equal(r.val.V_max, undefined);
  const miss = Solver.missingFor(Model, r, 'CLmax')[0].missing;
  assert.ok(miss.includes('Cl_max2D'));
  const r2 = Solver.solve(Model, Object.assign({}, plain, { S_ref: 0.07 }));
  assert.ok(r2.conflicts.some(c => c.out === 'S_ref' || c.out === 'S_cb'));
});

test('weight & balance: CG = Σm·x/Σm from the nose datum', () => {
  const comps = [
    { id: 'a', name: 'a', cat: 'Other', mass: 1, x: 0.1, y: 0, z: 0, cases: { k: true } },
    { id: 'b', name: 'b', cat: 'Other', mass: 3, x: 0.5, y: 0.01, z: 0.02, cases: { k: true } },
  ];
  const mp = CG.massProps(comps, 'k', {}, 0);
  near(mp.x, 0.4, 1e-12); near(mp.moment, 1.6, 1e-12); near(mp.y, 0.0075, 1e-12);
});

test('configurations: lightest/heaviest battery × fwd/aft × payload states', () => {
  const comps = [
    { id: 'f', name: 'frame', cat: 'Structure', mass: 2, x: 0.3, y: 0, z: 0, cases: { k: true } },
    { id: 'b', name: 'batt', cat: 'Battery', mass: 0.5, x: 0.2, y: 0, z: 0, cases: { k: true } },
    { id: 'p', name: 'drop', cat: 'Payload', mass: 0.2, x: 0.35, y: 0, z: 0, releasable: true, cases: { k: true } },
  ];
  const cfg = CG.configurations(comps, 'k', {}, { battMin: 0.4, battMax: 0.6, bayFwd: 0.15, bayAft: 0.25 });
  assert.equal(cfg.points.length, 8);
  const fwd = cfg.points.reduce((a, b) => (b.x < a.x ? b : a));
  assert.match(fwd.name, /heaviest batt fwd · payload released/);
  near(fwd.x, (2 * 0.3 + 0.6 * 0.15) / 2.6, 1e-12);
  assert.ok(cfg.points.some(p => /payload released/.test(p.name)));
});

test('missing masses block the CG instead of being assumed', () => {
  const { mp, res } = solved();
  assert.ok(mp.missingMass.length >= 3);
  assert.equal(res.val.x_cg, undefined);
});

test('lateral offset produces roll trim; thrust line offset produces pitch trim change', () => {
  const st = suggestedState();
  st.analysis.launchMode = 'catapult';
  let r = Engine.run(st);
  CG.seed(st.components, 'final', r.res.val, st.cases[0]);
  for (const c of st.components) if (c.mass == null) c.mass = 0;
  st.cases[0].battMin = 0.44;
  st.components.find(c => /EDF|DS-51/.test(c.name) && c.cat === 'Propulsion').z = 0.02;
  st.components.find(c => /#2/.test(c.name) && c.cat === 'Battery').y = 0.04;
  r = Engine.run(st);
  const v = r.res.val;
  assert.ok(v.y_cg > 0 && v.da_trim_L > 0 && v.da_trim_L > v.da_trim_V);
  assert.ok(v.dz_T > 0 && Number.isFinite(v.ddelta_T_L));
});

test('every rule references known variables and every variable is reachable', () => {
  assert.ok(Model.rules.length > 200);
  const v = solved().res.val;
  const unknown = Model.VARS.filter(d => v[d.id] === undefined).map(d => d.id);
  // only layout-dependent quantities (no stations yet) and the launcher limit may remain
  for (const id of unknown) assert.ok(/cg|SM|Ixx|Iyy|Izz|Ixz|eps|dx_|env|trim|dz_T|dCm_T|ddelta|y_|z_|V_cat|WS_launch|TW_margin_vto|I_esc_burst|cg_margin/.test(id), id);
});
