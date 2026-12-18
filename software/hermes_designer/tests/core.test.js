// Units, tolerances, provenance, validation and structured solver failures.
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, DEG, near, suggestedState } = require('./helpers.js');
const { Units: U, Tolerances: Tol, Provenance: Prov, Validation: Val, Solver, Model, Engine } = M;

test('units: explicit display↔SI conversion, including angles stored in radians', () => {
  near(U.fromDisplay(520, 'speed', 'km/h'), 144.4444444, 1e-6);
  near(U.toDisplay(144.4444444444, 'speed', 'km/h'), 520, 1e-8);
  near(U.fromDisplay(25, 'angle', 'deg'), 25 * DEG, 1e-15);
  near(U.toDisplay(Math.PI, 'angle', 'deg'), 180, 1e-12);
  near(U.fromDisplay(90, 'rate', 'deg/s'), Math.PI / 2, 1e-15);
  near(U.toDisplay(1, 'perrad', '/deg'), DEG, 1e-15);
  near(U.fromDisplay(20, 'temp', '°C'), 293.15, 1e-12);
  near(U.toDisplay(3600, 'energy', 'Wh'), 1, 0);
  near(U.fromDisplay(5, 'frac', '%'), 0.05, 1e-15);
  near(U.fromDisplay(13.1, 'wl', 'lb/ft²'), 627.23, 0.01);
  assert.equal(U.toDisplay(NaN, 'len', 'mm'), NaN);
});

test('units: parse accepts engineering notation and rejects junk without guessing', () => {
  assert.deepEqual(U.parse(' 1,234.5 '), { empty: false, value: 1234.5 });
  assert.equal(U.parse('1.3e6').value, 1.3e6);
  assert.equal(U.parse('1.3×10^6').value, 1.3e6);
  assert.equal(U.parse('1.3×10⁶').value, 1.3e6);
  assert.deepEqual(U.parse(''), { empty: true });
  assert.ok(U.parse('abc').error);
  assert.ok(U.parse('1/0').error);
});

test('units: fmt honours significant figures and never prints NaN', () => {
  assert.equal(U.fmt(575.3, 2), '580');
  assert.equal(U.fmt(575.3, 3), '575');
  assert.equal(U.fmt(0.050783, 2), '0.051');
  assert.equal(U.fmt(1.372e6, 3), '1.37×10⁶');
  assert.equal(U.fmt(NaN), '—');
  assert.equal(U.fmt(undefined), '—');
});

test('tolerances: relDiff and boundary comparisons', () => {
  near(Tol.relDiff(100, 101), 0.0099, 1e-4);
  assert.equal(Tol.relDiff(0, 0), 0);
  assert.equal(Tol.leq(30, 30), true, 'exactly on the boundary passes');
  assert.equal(Tol.leq(30.0000001, 30), false);
  assert.equal(Tol.geq(4, 4), true);
  assert.equal(Tol.T.CONFLICT_REL, 0.01);
});

test('provenance: statuses, records and sig-fig policy', () => {
  assert.equal(Prov.status('assumed').rank, 0);
  assert.equal(Prov.status('flight').rank, 7);
  assert.equal(Prov.status('specified').rank, null);
  const r = Prov.record(3);
  assert.equal(r.status, 'assumed', 'new inputs are never treated as evidence');
  assert.deepEqual(Prov.values({ a: r, b: Prov.record(NaN) }), { a: 3 });
  assert.equal(Prov.sigFigs(0), 2); assert.equal(Prov.sigFigs(3), 3); assert.equal(Prov.sigFigs(4), 4); assert.equal(Prov.sigFigs(null), 4);
});

test('provenance: results inherit the weakest input and are capped by low-fidelity models', () => {
  const st = suggestedState();
  const { conf, res } = Engine.run(st);
  // q depends only on specified requirement values → exact
  assert.equal(conf.q.rank, null);
  // V_max depends on the assumed shaft power → assumed
  assert.equal(conf.V_max.rank, 0);
  assert.ok(conf.V_max.weakest.includes('P_shaft_max'));
  // CLmax via the legacy high-AR relation is capped at "estimated" and names the rule
  assert.equal(res.src.CLmax.rule, 'L3');
  assert.ok(conf.CLmax.lowFidelity.includes('L3'));
  assert.ok(conf.Vs.lowFidelity.includes('L3'), 'propagates downstream');
  // Upgrading every input to "flight" cannot make a low-fidelity result better than "estimated"
  for (const k of Object.keys(st.inputs)) if (st.inputs[k].status !== 'specified') st.inputs[k].status = 'flight';
  const c2 = Engine.run(st).conf;
  assert.equal(c2.Vs.rank, Prov.LOW_FIDELITY_CAP);
  // Installed thrust uses the low-order installation factor (E4b) → capped too, and says why.
  assert.equal(c2.T_static.rank, Prov.LOW_FIDELITY_CAP);
  assert.ok(c2.T_static.lowFidelity.includes('E4b'));
  assert.equal(c2.E_bat.rank, 7, 'no low-fidelity model on the pack-energy path');
});

test('validation rejects physically impossible or unsupported inputs with explanations', () => {
  const cases = [
    ['m_mtow', -1, 'E_BELOW_MIN'], ['b', 0, 'E_BELOW_MIN'], ['S_ref', -0.1, 'E_BELOW_MIN'],
    ['taper', 1.2, 'E_ABOVE_MAX'], ['taper', 0, 'E_BELOW_MIN'],
    ['eta_m', 1.05, 'E_ABOVE_MAX'], ['eta_esc', 0, 'E_BELOW_MIN'],
    ['N_s', 12.5, 'E_NOT_INTEGER'], ['N_s', 0, 'E_BELOW_MIN'], ['C_Ah', -2, 'E_BELOW_MIN'],
    ['M', 0.85, 'E_ABOVE_MAX'], ['sweep_LE', 80 * DEG, 'E_ABOVE_MAX'], ['delta_up', 0, 'E_BELOW_MIN'],
    ['h', 20000, 'E_ABOVE_MAX'], ['V_tgt', NaN, 'E_NOT_NUMBER'],
  ];
  for (const [id, v, code] of cases) {
    const d = Model.byId[id];
    const f = Val.input(id, v, d.dim, d.name);
    assert.ok(f, `${id}=${v} should be rejected`);
    assert.equal(f.code, code, `${id}=${v}`);
    assert.ok(f.message.length > 10 && f.suggestion, 'has explanation and suggestion');
  }
  assert.equal(Val.input('taper', 1, 'none'), null, 'boundary value 1 accepted');
  assert.equal(Val.input('m_unalloc', -0.2, 'mass'), null, 'signed quantities allowed');
  assert.equal(Val.input('S_cb', 0, 'area'), null);
});

test('validation of component fields', () => {
  assert.equal(Val.componentField('mass', -0.01).code, 'E_NEG_MASS');
  assert.equal(Val.componentField('mass', 0), null);
  assert.equal(Val.componentField('mass', null), null, 'unknown is allowed (and blocks CG elsewhere)');
  assert.equal(Val.componentField('L', 0).code, 'E_BAD_DIM');
  assert.equal(Val.componentField('x', 7).code, 'E_POS_RANGE');
});

test('invalid stored inputs are excluded from the solve and reported, not propagated', () => {
  const st = suggestedState({ taper: 1.5 });
  delete st.inputs.c_t; // make taper the only route
  const r = Engine.run(st);
  assert.equal(r.invalid.taper.code, 'E_ABOVE_MAX');
  assert.equal(r.res.val.taper, undefined);
  assert.equal(r.res.val.MAC, undefined, 'nothing downstream of an invalid input');
});

test('solver: guards and non-finite results produce structured failures, never NaN values', () => {
  const st = suggestedState({ w_body: 0.3, h_body: 0.3, l_body: 0.5 }); // fineness < 2
  const r = Engine.run(st).res;
  assert.equal(r.val.S_wet_b, undefined);
  assert.equal(r.fail.S_wet_b.code, 'E_FINENESS');
  for (const [k, x] of Object.entries(r.val)) assert.ok(Number.isFinite(x), `${k} finite`);
  const r2 = Solver.solve({ rules: [{ id: 'X', out: 'y', inp: ['x'], f: v => Math.sqrt(v.x), eq: 'y = √x' }] }, { x: -1 });
  assert.equal(r2.val.y, undefined);
  assert.equal(r2.fail.y.code, 'E_NONFINITE');
});

test('solver: conflict threshold is the named tolerance', () => {
  const model = { rules: [{ id: 'A', out: 'y', inp: ['x'], f: v => 2 * v.x, eq: 'y = 2x' }] };
  assert.equal(Solver.solve(model, { x: 1, y: 2 * (1 + Tol.T.CONFLICT_REL * 0.5) }).conflicts.length, 0);
  assert.equal(Solver.solve(model, { x: 1, y: 2 * (1 + Tol.T.CONFLICT_REL * 2) }).conflicts.length, 1);
});
