// Engine (shared state, mass basis, NP model selection) and the extracted calculation modules.
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, DEG, near, suggestedState, laidOutState } = require('./helpers.js');
const { Engine, ConstraintCalc, PolarCalc, VnCalc, SensitivityCalc, Aero: A } = M;

test('mass basis MTOW: analysis mass is the MTOW requirement, not the component total', () => {
  const r = Engine.run(laidOutState());
  near(r.res.val.m, 3.5, 0);
  assert.match(r.res.src.m.note, /MTOW/);
  assert.ok(Math.abs(r.res.val.m_layout - 3.5) > 0.1);
});

test('mass basis configuration: analysis mass follows the active configuration and updates stall speed', () => {
  const st = laidOutState();
  st.analysis.massBasis = 'configuration';
  const r = Engine.run(st);
  near(r.res.val.m, r.mp.m, 1e-12);
  const st2 = laidOutState();
  const Vs_mtow = Engine.run(st2).res.val.Vs;
  near(r.res.val.Vs / Vs_mtow, Math.sqrt(r.mp.m / 3.5), 1e-9, 'V_s ∝ √m');
});

test('mass basis configuration with a missing mass: analysis mass unknown with a structured reason', () => {
  const st = suggestedState();
  st.analysis.massBasis = 'configuration';
  const r = Engine.run(st);
  assert.equal(r.res.val.m, undefined);
  assert.equal(r.res.fail.m.code, 'E_CONFIG_MASS_INCOMPLETE');
  assert.equal(r.res.val.Vs, undefined, 'stall speed unknown rather than silently using MTOW');
});

test('neutral point: legacy body correction is off by default and labelled when on', () => {
  const st = laidOutState();
  let r = Engine.run(st);
  assert.equal(r.res.src.x_np.rule, 'S4b');
  near(r.res.val.x_np, r.res.val.x_ac, 0);
  assert.ok(r.conf.x_np.lowFidelity.includes('S4b'));
  st.analysis.npBodyCorrection = true;
  r = Engine.run(st);
  assert.equal(r.res.src.x_np.rule, 'S4');
  assert.ok(r.res.val.x_np < r.res.val.x_ac, 'destabilising (forward) shift');
});

test('forward limit uses the evaluated CG: moving the CG does not move the limit', () => {
  const st = laidOutState();
  const a = Engine.run(st).res.val;
  for (const c of st.components) if (c.cat === 'Battery') c.x += 0.02;
  const b = Engine.run(st).res.val;
  assert.notEqual(a.x_cg, b.x_cg);
  near(a.x_cg_fwd, b.x_cg_fwd, 1e-12);
  assert.notEqual(a.Cm_de, b.Cm_de, 'elevon power is about the actual CG');
});

test('constraint module: hand-checkable max-speed curve and limits', () => {
  const v = Engine.run(suggestedState()).res.val;
  const C = ConstraintCalc.compute(v);
  assert.equal(C.ok, true);
  const sp = C.curves.find(c => c.key === 'speed');
  const i = 100, w = C.ws[i];
  const installed = v.q * (v.CD0 + v.CD_wave) / w + v.K * w / v.q;
  near(sp.tw[i] * sp.lapse, installed, 1e-12);
  near(C.limits.find(l => l.key === 'stall').ws, 0.5 * v.rho * 30 ** 2 * v.CLmax, 1e-9);
  near(C.recommended.ws, Math.min(v.WS_opt, v.WS_max), 1e-9);
  near(C.required(v.WS), v.TW_req_max, 1e-9, 'same answer as the solver');
  assert.equal(ConstraintCalc.compute({}).ok, false);
});

test('polar module: parabolic polar landmarks', () => {
  const v = { CD0: 0.025, K: 0.12, CLmax: 0.85 };
  const P = PolarCalc.polar(v);
  near(P.ldmax.CL, Math.sqrt(0.025 / 0.12), 1e-12);
  near(P.ldmax.LD, 1 / (2 * Math.sqrt(0.025 * 0.12)), 1e-12);
  near(P.minPower.CD, 0.1, 1e-12);
  assert.equal(PolarCalc.polar({ CD0: 0.02 }).ok, false);
});

test('polar sweep: q, CL, drag split and power at a hand-checked speed', () => {
  const v = Engine.run(suggestedState()).res.val;
  const S = PolarCalc.sweep(v, { Vlo: 50, Vhi: 150, n: 3 });
  const r = S.rows[1]; // V = 100 m/s
  near(r.V, 100, 1e-12);
  near(r.q, 0.5 * v.rho * 1e4, 1e-9);
  near(r.CL, v.W / (r.q * v.S_ref), 1e-12);
  near(r.D0, r.q * v.S_ref * v.CD0, 1e-9);
  near(r.Di, r.q * v.S_ref * v.K * r.CL ** 2, 1e-9);
  near(r.Preq, r.D * 100, 1e-9);
  assert.equal(S.hasThrust, true);
});

test('V–n module: stall line, manoeuvring speed and gust lines', () => {
  const v = { rho: 1.2, WS: 600, CLmax: 0.8, n_lim: 6, V_D: 180, V_tgt: 144, K_g: 0.85, U_de: 15, CLa: 3.4 };
  const C = VnCalc.compute(v);
  near(C.VA, Math.sqrt(2 * 6 * 600 / (1.2 * 0.8)), 1e-9);
  const up = C.gust.find(g => g.sign === 1 && g.Vend === 144);
  near(up.n, 1 + 0.85 * 1.2 * 15 * 144 * 3.4 / 1200, 1e-12);
  near(C.nneg, -2.4, 1e-12);
  assert.equal(VnCalc.compute({}).ok, false);
});

test('sensitivity module uses the same V_max solution as the solver', () => {
  const v = Engine.run(suggestedState()).res.val;
  const S = SensitivityCalc.vmaxDeltas(v);
  near(S.base, v.V_max, 1e-9);
  assert.ok(S.items.find(i => i.key === 'CD0').dV > 0, 'less drag → faster');
  const N = SensitivityCalc.nozzles(v, [0, 100]);
  assert.equal(N.rows.length, 3);
  near(N.rows[0].T0, A.thrustAt(Object.assign(M.Model.thr(v), { A: 0.00296 }), 0).T, 1e-12);
});

test('integration: changing wing area updates stall speed, drag, wing loading and the constraint limits together', () => {
  const a = Engine.run(suggestedState()).res.val;
  const b = Engine.run(suggestedState({ S_cb: 0.02 })).res.val;
  assert.ok(b.S_ref > a.S_ref && b.WS < a.WS && b.Vs < a.Vs);
  near(b.WS, b.W / b.S_ref, 1e-9);
  assert.ok(b.CL_V < a.CL_V);
  assert.notEqual(ConstraintCalc.compute(b).design.ws, ConstraintCalc.compute(a).design.ws);
});

test('integration: changing altitude updates density-dependent results', () => {
  const a = Engine.run(suggestedState()).res.val;
  const b = Engine.run(suggestedState({ h: 2000 })).res.val;
  assert.ok(b.rho < a.rho && b.q < a.q && b.Vs > a.Vs && b.Re_MAC < a.Re_MAC);
});

test('integration: moving the battery changes CG, static margin and trim', () => {
  const st = laidOutState();
  const a = Engine.run(st).res.val;
  for (const c of st.components) if (c.cat === 'Battery') c.x -= 0.03;
  const b = Engine.run(st).res.val;
  assert.ok(b.x_cg < a.x_cg && b.SM > a.SM);
  assert.notEqual(b.delta_trim_V, a.delta_trim_V);
});
