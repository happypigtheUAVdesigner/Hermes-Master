// Phase 5: multi-panel planform, airfoil/polar import and interpolation, span loading, engine integration.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { M, DEG, near, suggestedState } = require('./helpers.js');
const js = f => path.join(__dirname, '..', 'web', 'js', f);
const P = require(js('planform.js'));
const AF = require(js('airfoils.js'));
const SC = require(js('calc/sections.js'));
const { Engine, Solver, Model, Schema, Provenance } = M;

const TWO = [
  { y: 0, xLE: 0.10, c: 0.60, z: 0, twist: 0, airfoil: 'naca64a009', body: true },
  { y: 0.10, xLE: 0.20, c: 0.40, z: 0.00, twist: 0, airfoil: 'naca64a009', body: false },
  { y: 0.50, xLE: 0.50, c: 0.20, z: 0.02, twist: -3 * DEG, airfoil: 'naca64a009', body: false },
];

/** Independent numerical integration (midpoint rule) of the planform integrals. */
function numeric(st, N) {
  const half = st[st.length - 1].y;
  let S = 0, c2 = 0, cy = 0, cx = 0;
  for (let k = 0; k < N; k++) {
    const y = (k + 0.5) * half / N, dy = half / N, s = P.at(st, y);
    S += s.c * dy; c2 += s.c * s.c * dy; cy += s.c * y * dy; cx += s.c * s.xLE * dy;
  }
  return { S: 2 * S, MAC: 2 * c2 / (2 * S), yMAC: 2 * cy / (2 * S), xLEMAC: 2 * cx / (2 * S) };
}

test('planform: single panel reproduces the trapezoid formulas G2, G6–G8', () => {
  const t = { b: 1.2, c_r: 0.3, c_t: 0.12, sweep_LE: 30 * DEG, x_apex: 0.05, theta_w: 2 * DEG };
  const g = P.geometry(P.fromTrapezoid(t)), lam = t.c_t / t.c_r;
  near(g.S, t.b * (t.c_r + t.c_t) / 2, 1e-12, 'S');
  near(g.MAC, 2 / 3 * t.c_r * (1 + lam + lam * lam) / (1 + lam), 1e-12, 'MAC');
  near(g.yMAC, t.b / 6 * (1 + 2 * lam) / (1 + lam), 1e-12, 'y_MAC');
  near(g.xLEMAC, t.x_apex + g.yMAC * Math.tan(t.sweep_LE), 1e-12, 'x_LE,MAC');
  near(g.sweepEq, t.sweep_LE, 1e-12); near(g.washout, t.theta_w, 1e-12);
});

test('planform: two-panel exact integrals match hand values and numerical integration', () => {
  const g = P.geometry(TWO);
  // hand: half areas 0.1·0.5 + 0.4·0.3 = 0.17 → S = 0.34; ∫c² = 0.1/3·0.76 + 0.4/3·0.28
  near(g.S, 0.34, 1e-12);
  near(g.MAC, 2 * (0.1 / 3 * 0.76 + 0.4 / 3 * 0.28) / 0.34, 1e-12);
  near(g.bodyArea, 0.10, 1e-12, 'body panel area (both sides)');
  const n = numeric(TWO, 20000);
  near(g.S, n.S, 1e-7); near(g.MAC, n.MAC, 1e-7); near(g.yMAC, n.yMAC, 1e-7); near(g.xLEMAC, n.xLEMAC, 1e-7);
  near(g.panels[1].dihedral, Math.atan2(0.02, 0.4), 1e-12);
  near(g.panels[0].sweepLE, Math.atan2(0.1, 0.1), 1e-12);
});

test('planform: validation reports bad stations', () => {
  assert.ok(P.validate([TWO[0]]).length);
  const bad = TWO.map(s => Object.assign({}, s)); bad[2].y = 0.05;
  assert.ok(P.validate(bad).some(e => /increase/.test(e)));
  const bad2 = TWO.map(s => Object.assign({}, s)); bad2[1].c = 0;
  assert.ok(P.validate(bad2).some(e => /chord/.test(e)));
  const bad3 = TWO.map(s => Object.assign({}, s)); bad3[0].y = 0.01;
  assert.ok(P.validate(bad3).some(e => /centreline/.test(e)));
  assert.deepEqual(P.validate(TWO), []);
});

test('Schrenk loading integrates to the wing lift: 2∫c·cl dy = CL·S', () => {
  const CL = 0.8, L = P.schrenk(TWO, CL, 2000);
  let I = 0;
  for (let k = 1; k < L.points.length; k++) I += (L.points[k].y - L.points[k - 1].y) * (L.points[k].ccl + L.points[k - 1].ccl) / 2;
  near(2 * I, CL * L.S, 2e-3 * CL * L.S);
});

const polarCSV = (slopePerDeg, clmax, cm0, Re) => {
  const rows = ['# Re: ' + Re, 'alpha,Cl,Cd,Cm'];
  for (let a = -6; a <= 16; a += 1) rows.push(`${a},${Math.min(slopePerDeg * (a + 1), clmax - 0.02 * Math.max(0, a - 12))},${(0.006 + 0.0004 * a * a).toFixed(5)},${cm0}`);
  return rows.join('\n');
};

test('polar import: parses metadata and derives Clα, α₀, Cl_max, Cm₀, Cd_min', () => {
  const r = AF.parsePolar(polarCSV(0.1, 1.2, -0.02, 500000), { kind: 'solver', source: 'XFOIL' });
  assert.equal(r.ok, true);
  if (!r.ok) return;
  assert.equal(r.polar.Re, 500000); assert.equal(r.polar.Mach, 0);
  assert.match(r.polar.raw, /alpha,Cl/);
  const d = AF.derive(r.polar);
  near(d.Cla, 0.1 / DEG, 1e-9, 'Clα per rad');
  near(d.alpha0, -1 * DEG, 1e-9, 'α₀');
  near(d.Clmax, 1.2, 1e-12); near(d.Cm0, -0.02, 1e-12); near(d.Cdmin, 0.006, 1e-12);
});

test('polar import: rejects missing Re, unordered alpha, bad numbers', () => {
  assert.equal(AF.parsePolar('alpha,Cl\n0,0\n1,0.1\n2,0.2').ok, false);
  const r = AF.parsePolar('alpha,Cl\n0,0\n2,0.2\n1,0.1', { Re: 1e5 });
  assert.equal(r.ok, false); if (!r.ok) assert.ok(r.errors.some(e => /increase/.test(e)));
  const r2 = AF.parsePolar('alpha,Cl\n0,0\n1,x\n2,0.2', { Re: 1e5 });
  assert.equal(r2.ok, false); if (!r2.ok) assert.ok(r2.errors.some(e => /Line 3/.test(e)));
  const r3 = AF.parsePolar('a,b\n0,0', { Re: 1e5 });
  assert.equal(r3.ok, false);
});

function lib() {
  const a = AF.defaults()[0];
  for (const [Re, cl] of [[2e5, 1.0], [8e5, 1.2]]) { const r = AF.parsePolar(polarCSV(0.1, cl, 0, Re), {}); if (r.ok) a.polars.push(r.polar); }
  return [a];
}

test('interpolation: linear in log(Re) inside the range, nearest + warning outside', () => {
  const [a] = lib();
  const mid = AF.interpolate(a, 4e5, 0);
  assert.equal(mid.ok, true);
  if (mid.ok) { near(mid.props.Clmax, 1.1, 1e-9); assert.equal(mid.warnings.length, 0); }
  const lo = AF.interpolate(a, 5e4, 0);
  if (lo.ok) { near(lo.props.Clmax, 1.0, 1e-12); assert.ok(lo.warnings.some(w => /outside the imported range/.test(w))); }
  const hiM = AF.interpolate(a, 4e5, 0.4);
  assert.ok(hiM.warnings.some(w => /Mach/.test(w)));
  assert.equal(AF.interpolate(AF.defaults()[0], 4e5, 0).ok, false);
});

test('section apply: gives Cl_max2D/eta_a/Cm and warns on low aspect ratio', () => {
  const v = { nu: 1.5e-5, Vs: 30, V_tgt: 144, MAC: 0.2, a: 340, y_MAC: 0.2 };
  const r = SC.apply(TWO, v, lib());
  assert.equal(r.ok, true);
  const Re = 30 * 0.2 / 1.5e-5; // 4e5 → Cl_max 1.1
  near(Re, 4e5, 1e-6);
  near(r.values.Cl_max2D, 1.1, 1e-9);
  near(r.values.eta_a, 0.1 / DEG / (2 * Math.PI), 1e-9);
  near(r.values.Cm_r, 0, 1e-12);
  assert.ok(r.warnings.some(w => /high-aspect-ratio/.test(w)), 'AR ' + P.geometry(TWO).AR);
});

test('span loading flags local cl above section Cl_max', () => {
  const v = { nu: 1.5e-5, Vs: 30, a: 340 };
  const L = SC.loading(TWO, 1.3, v, lib());
  assert.ok(L.firstExceed !== null);
  const ok = SC.loading(TWO, 0.5, v, lib());
  assert.equal(ok.firstExceed, null);
});

test('solver: superseding engine values are compared, not conflicted', () => {
  const r = Solver.solve(Model, { c_r: 0.3, taper: 0.4 }, { MAC: { value: 0.25, type: 'engine', supersedes: true } });
  assert.equal(r.conflicts.filter(c => c.out === 'MAC').length, 0);
  assert.ok(r.comparisons.some(c => c.out === 'MAC' && c.rule === 'G6'));
  const r2 = Solver.solve(Model, { c_r: 0.3, taper: 0.4 }, { MAC: { value: 0.25, type: 'engine' } });
  assert.ok(r2.conflicts.some(c => c.out === 'MAC'));
});

test('engine: planform from the trapezoid reproduces trapezoid-mode results', () => {
  const st = suggestedState();
  const a = Engine.run(st);
  const v = a.res.val;
  st.planform.stations = P.fromTrapezoid({ b: v.b, c_r: v.c_r, c_t: v.c_t, sweep_LE: v.sweep_LE, x_apex: v.x_apex, theta_w: v.theta_w });
  st.planform.enabled = true;
  const b = Engine.run(st);
  assert.equal(b.planform.active, true);
  assert.ok(b.planform.overridden.includes('b'));
  for (const id of ['S_ref', 'MAC', 'x_LE_MAC', 'y_MAC', 'AR', 'CL_V', 'x_np', 'Cm0_w', 'CD0']) near(b.res.val[id], a.res.val[id], 1e-9 * Math.max(1, Math.abs(a.res.val[id])), id);
  assert.equal(b.res.conflicts.length, a.res.conflicts.length);
  assert.equal(b.res.src.MAC.type, 'engine');
});

test('engine: two-panel planform with a body panel sets S_cb and the exact MAC', () => {
  const st = suggestedState();
  st.planform = { enabled: true, stations: TWO, status: 'cad', source: 'test' };
  const r = Engine.run(st), g = P.geometry(TWO);
  near(r.res.val.S_ref, g.S, 1e-12); near(r.res.val.S_cb, g.bodyArea, 1e-12); near(r.res.val.MAC, g.MAC, 1e-12);
  near(r.res.val.x_ac, g.xLEMAC + r.res.val.h_ac * g.MAC, 1e-12);
  assert.equal(r.res.conflicts.filter(c => ['MAC', 'S_w', 'y_MAC', 'x_LE_MAC'].includes(c.out)).length, 0);
  // an invalid table falls back to the trapezoid inputs and says why
  st.planform.stations = [TWO[0]];
  const bad = Engine.run(st);
  assert.equal(bad.planform.active, false); assert.ok(bad.planform.errors.length);
  assert.equal(bad.res.src.b.type, 'input');
});

test('migration: 0.7.0 project gains a disabled planform and the airfoil library', () => {
  const st = /** @type {any} */ (suggestedState());
  delete st.planform; delete st.airfoils; st.modelVersion = '0.7.0';
  const r = Schema.migrate(st);
  assert.equal(r.state.planform.enabled, false);
  assert.ok(r.state.airfoils.length >= 1);
  assert.ok(r.changes.some(c => /planform/i.test(c)));
  assert.equal(r.state.modelVersion, Schema.MODEL_VERSION);
});
