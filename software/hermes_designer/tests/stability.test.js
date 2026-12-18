// Phase 4: trim, control authority, trim-map classification, operational checks, neutral-point sources.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { M, DEG, near, suggestedState, laidOutState } = require('./helpers.js');
const T = require(path.join(__dirname, '..', 'web', 'js', 'calc', 'trim.js'));
const Imp = require(path.join(__dirname, '..', 'web', 'js', 'calc', 'importers.js'));
const { Engine, Provenance } = M;

// Minimal hand-checkable design state (no propulsion needed for trim).
const V0 = { W: 30, S_ref: 0.05, CD0: 0.025, K: 0.12, tc: 0.09, sweep_c2: 0.2, rho: 1.2, a: 340, CLmax: 0.8, MAC: 0.14,
  x_np: 0.30, Cm0_w: 0.003, CL_de: 0.6, x_e: 0.40, delta_up: 20 * DEG, delta_down: 15 * DEG, SM_tgt: 0.05, f_trim_reserve: 0.2, x_cg_fwd: 0.24, x_cg_aft: 0.296, cf_loc: 0.24, S_fl: 0.016 };

test('trim: δ = (SM·CL − Cm₀)/Cm_δ with Cm_δ about the evaluated CG', () => {
  const r = T.at(V0, { V: 50, xcg: 0.29 });
  const q = 0.5 * 1.2 * 2500, CL = 30 / (q * 0.05), SM = (0.30 - 0.29) / 0.14, CmD = -0.6 * (0.40 - 0.29) / 0.14;
  near(r.CL, CL, 1e-12); near(r.SM, SM, 1e-12); near(r.CmD, CmD, 1e-12);
  near(r.CmReq, SM * CL - 0.003, 1e-12);
  near(r.delta, (SM * CL - 0.003) / CmD, 1e-12);
  near(r.remUp, 20 * DEG + r.delta, 1e-12); near(r.remDown, 15 * DEG - r.delta, 1e-12);
  assert.ok(r.delta < 0, 'positive SM at CL > Cm₀/SM needs trailing edge up');
  // the trim satisfies Cm = 0
  near(0.003 - SM * CL + CmD * r.delta, 0, 1e-14);
});

test('trim classification follows the documented priority', () => {
  assert.equal(T.at(V0, { V: 50, xcg: 0.31 }).cls, 'unstable');
  assert.equal(T.at(V0, { V: 20, xcg: 0.29 }).cls, 'belowStall');
  assert.equal(T.at(V0, { V: 300, xcg: 0.29 }).cls, 'invalid');
  assert.equal(T.at(Object.assign({}, V0, { delta_up: 2 * DEG }), { V: 40, xcg: 0.25 }).cls, 'untrimmable');
  assert.equal(T.at(Object.assign({}, V0, { x_cg_fwd: 0.27 }), { V: 60, xcg: 0.26 }).cls, 'outsideCG');
  assert.equal(T.at(V0, { V: 60, xcg: 0.295 }).cls, 'belowTarget');
  assert.equal(T.at(V0, { V: 60, xcg: 0.3 - 0.05 * 0.14 }).cls, 'ok', 'exactly on the SM target passes');
  assert.equal(T.at(V0, { V: 60, xcg: 0.28 }).cls, 'ok');
  const nearLim = T.at(Object.assign({}, V0, { delta_up: 5 * DEG }), { V: 40, xcg: 0.27 });
  assert.ok(['nearLimit', 'untrimmable'].includes(nearLim.cls));
  const u = T.at(Object.assign({}, V0, { Cm0_w: NaN }), { V: 50, xcg: 0.28 });
  assert.equal(u.cls, 'unknown'); assert.ok(u.missing.includes('Cm0_w'));
});

test('trim map covers the grid and counts every cell once', () => {
  const m = T.map(V0, { nV: 10, nX: 6 });
  assert.equal(m.cells.length, 6); assert.equal(m.cells[0].length, 10);
  assert.equal(Object.values(m.counts).reduce((a, b) => a + b, 0), 60);
});

test('operational checks: rotation is not applicable for a catapult; conditions evaluated at both CG extremes', () => {
  const r = Engine.run(laidOutState());
  const rot = r.trim.find(c => c.key === 'rotation');
  assert.equal(rot.status, 'na');
  const dash = r.trim.find(c => c.key === 'dash');
  assert.ok(dash.results.length >= 1);
  const dive = r.trim.find(c => c.key === 'dive');
  assert.equal(dive.n, r.res.val.n_lim, 'dive recovery at the limit load factor');
  assert.ok(['pass', 'warning', 'fail', 'unknown'].includes(dash.status));
});

test('neutral-point source: an entered/imported x_np overrides the low-order estimate and carries its confidence', () => {
  const st = laidOutState();
  const low = Engine.run(st);
  assert.equal(low.res.src.x_np.rule, 'S4b');
  st.inputs.x_np = Provenance.record(low.res.val.x_np + 0.01, { status: 'calculated', source: '[NP] AVL' });
  const r = Engine.run(st);
  near(r.res.val.x_np, low.res.val.x_np + 0.01, 0);
  assert.equal(r.res.src.x_np.type, 'input');
  near(r.res.val.x_cg_aft - low.res.val.x_cg_aft, 0.01, 1e-12, 'aft limit follows the neutral point');
  assert.equal(r.conf.SM_fwd.lowFidelity.includes('S4b'), false);
});

test('imported derivatives override estimates without being reported as conflicts', () => {
  const st = suggestedState();
  st.inputs.CLa = Provenance.record(3.0, { status: 'calculated', source: '[NP] AVL' });
  st.inputs.CL_de = Provenance.record(0.7, { status: 'calculated', source: '[NP] AVL' });
  const r = Engine.run(st).res;
  assert.equal(r.conflicts.filter(c => ['CLa', 'CL_de'].includes(c.out)).length, 0);
  assert.equal(r.val.CLa, 3.0);
});

test('AVL import: neutral point shifted to the nose datum, control derivatives per degree → per radian, x_e from Cm_δ', () => {
  const txt = ` Vortex Lattice Output -- Total Forces
 Sref = 0.05340  Cref = 0.14000  Bref = 0.40000
 Xref = 0.05000  Yref = 0.00000  Zref = 0.00000
 z' force CL |    CLa =   3.100000     CLb =   0.000000
 y  mom.  Cm |    Cma =  -0.200000     Cmb =   0.000000
 z' force CL |   CLd01 =   0.012000
 y  mom.  Cm |   Cmd01 =  -0.006000
 Neutral point  Xnp =   0.059000`;
  const r = Imp.stability(txt, { offset: 0.3, scale: 1 });
  assert.equal(r.ok, true); assert.equal(r.source, 'AVL');
  near(r.x_np, 0.359, 1e-12);
  near(r.CL_de, 0.012 * 180 / Math.PI, 1e-12);
  near(r.x_e, (0.05 - (-0.006) * 0.14 / 0.012) + 0.3, 1e-12);
  const mm = Imp.stability(txt.replace('0.059000', '59.0').replace('Xref = 0.05000', 'Xref = 50.0').replace('Cref = 0.14000', 'Cref = 140.0'), { offset: 0.3, scale: 0.001 });
  near(mm.x_np, 0.359, 1e-12);
});

test('XFLR5 import and malformed stability files', () => {
  const x = Imp.stability('XFLR5 v6 stability analysis\n Neutral Point position=   0.0620 m\n', { offset: 0.3, scale: 1 });
  assert.equal(x.ok, true); assert.equal(x.source, 'XFLR5'); near(x.x_np, 0.362, 1e-12);
  assert.equal(Imp.stability('', { offset: 0, scale: 1 }).ok, false);
  assert.match(Imp.stability('CLa = 3', { offset: 0, scale: 1 }).errors[0], /No neutral point/);
});
