// Phase 6: conceptual structural loads and sizing.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { M, DEG, near, laidOutState } = require('./helpers.js');
const S = require(path.join(__dirname, '..', 'web', 'js', 'calc', 'structures.js'));
const P = require(path.join(__dirname, '..', 'web', 'js', 'planform.js'));
const Vn = require(path.join(__dirname, '..', 'web', 'js', 'calc', 'vn.js'));
const { Engine, Schema } = M;

const RECT = [{ y: 0, xLE: 0, c: 0.2, z: 0, twist: 0, airfoil: 'x', body: false }, { y: 0.5, xLE: 0, c: 0.2, z: 0, twist: 0, airfoil: 'x', body: false }];
const V0 = { W: 40, rho: 1.2, V_D: 100, FS_ult: 1.5, n_lim: 4, n_design: 4, tc: 0.1, Cm_r: 0, Cm_t: 0 };
const sd = (o) => Object.assign(S.defaults(), o || {});

test('elliptic loading: root shear nW/2 and root moment nWb/(3π) (= rule ST11 at limit)', () => {
  const r = S.beam({ st: RECT, lib: [], v: V0, sd: sd({ distribution: 'elliptic' }), n: 4, q: 5000, N: 4000 });
  near(r.root.V, 4 * 40 / 2, 0.02);
  near(r.root.M, 4 * 40 * 1.0 / (3 * Math.PI), 1e-3);
  near(r.tip.V, 0, 1e-12); near(r.tip.M, 0, 1e-12);
});

test('Schrenk loading carries the same total lift', () => {
  const r = S.beam({ st: RECT, lib: [], v: V0, sd: sd({ distribution: 'schrenk' }), n: 2, q: 5000, N: 2000 });
  near(r.root.V, 2 * 40 / 2, 0.05);
});

test('tube spar: σ = M·(D/2)/I and tip deflection matches ∫∫M/EI for constant EI', () => {
  const s = sd({ distribution: 'elliptic' });
  const r = S.beam({ st: RECT, lib: [], v: V0, sd: s, n: 4, q: 5000, N: 2000 });
  const D = 0.012, d = 0.010, I = Math.PI * (D ** 4 - d ** 4) / 64;
  near(r.root.sigma, r.root.M * (D / 2) / I, 1e-6 * Math.abs(r.root.sigma));
  // independent: δ_tip = ∫₀^L M(y)·(L − y) dy / EI (unit-load method)
  const EI = 120e9 * I; let dl = 0;
  for (let i = 1; i < r.pts.length; i++) { const a = r.pts[i - 1], b = r.pts[i]; dl += (b.y - a.y) * (a.M * (0.5 - a.y) + b.M * (0.5 - b.y)) / 2; }
  near(r.deflTip, dl / EI, 1e-3 * Math.abs(dl / EI));
});

test('cap spar: I = 2[w t³/12 + w t ((h − t)/2)²] with h = k·(t/c)·c; web shear V/(h·t_w)', () => {
  const s = sd({ spar: { type: 'caps', xc: 0.3, D: 0, t: 0, capW: 0.012, capT: 0.001, webT: 0.0006, depthFrac: 0.85 } });
  const r = S.beam({ st: RECT, lib: [], v: V0, sd: s, n: 4, q: 5000, N: 200 });
  const h = 0.85 * 0.1 * 0.2, I = 2 * (0.012 * 1e-9 / 12 + 0.012 * 0.001 * ((h - 0.001) / 2) ** 2);
  near(r.root.sigma, r.root.M * (h / 2) / I, 1e-6 * Math.abs(r.root.sigma));
  near(r.root.tau, r.root.V / (h * 0.0006), 1e-9 * r.root.tau);
});

test('torsion: Bredt–Batho skin shear and positive twist when lift is ahead of the spar', () => {
  const r = S.beam({ st: RECT, lib: [], v: V0, sd: sd(), n: 4, q: 5000, N: 400 });
  const A = 0.68 * 0.1 * 0.04;
  near(r.root.tauSkin, r.root.T / (2 * A * 0.0003), 1e-9 * Math.abs(r.root.tauSkin));
  assert.ok(r.root.T > 0 && r.twistTip > 0, 'spar at 30 % behind the c/4 lift → nose-up torque and twist');
  // Cm₀ < 0 at high q adds nose-down torque
  const r2 = S.beam({ st: RECT, lib: [], v: Object.assign({}, V0, { Cm_r: -0.05, Cm_t: -0.05 }), sd: sd(), n: 4, q: 20000, N: 400 });
  assert.ok(r2.root.T < r.root.T);
});

test('margins: FS = allowable/limit, MS = allowable/ultimate − 1; unknown when the allowable is missing', () => {
  const m = S.margin(100, 300, 1.5);
  near(m.fs, 3, 1e-12); near(m.ms, 300 / 150 - 1, 1e-12); assert.equal(m.status, 'pass');
  assert.equal(S.margin(100, 140, 1.5).status, 'fail');
  assert.equal(S.margin(100, 160, 1.5).status, 'warning');
  assert.equal(S.margin(100, null, 1.5).status, 'unknown');
});

test('analysis: limit vs ultimate distinguished; flutter status text; unchecked items listed', () => {
  const r = S.analyse({ sd: sd(), v: Object.assign({}, V0, { V_A: 40, M_D: 0.3 }), stations: RECT, lib: [], edf: { m: 0.6 }, batt: null });
  assert.equal(r.ok, true);
  if (!r.ok) return;
  near(r.values.M_root_calc, 1.5 * r.cases[0].r.root.M, 1e-12);
  assert.equal(r.flutter.required, true);
  assert.equal(r.flutter.text, 'Dedicated aeroelastic analysis and ground/flight flutter testing required.');
  for (const u of ['Joints', 'Fasteners', 'Adhesive bonds', 'Skin buckling', 'Panel buckling', 'Fatigue']) assert.ok(r.unchecked.some(x => x.startsWith(u)), u);
  assert.ok(r.warnings.some(w => /Unchecked: Fatigue/.test(w)));
  assert.ok(r.checks.some(c => /EDF mount/.test(c.item) && c.status === 'unknown'), 'no allowable entered → unknown');
  assert.ok(r.mounts.some(m => m.name === 'Battery' && m.status === 'unknown'));
});

test('analysis: missing material → unknown checks and a warning; weak spar → negative margin warning', () => {
  const noMat = sd({ sparMat: 'nope' });
  const r = S.analyse({ sd: noMat, v: V0, stations: RECT, lib: [] });
  assert.ok(r.ok && r.checks.filter(c => /Spar bending/.test(c.item)).every(c => c.status === 'unknown'));
  assert.ok(r.ok && r.warnings.some(w => /Missing material properties: spar/.test(w)));
  const weak = sd({ spar: { type: 'tube', xc: 0.3, D: 0.003, t: 0.0003, capW: 0, capT: 0, webT: 0, depthFrac: 0.85 } });
  const r2 = S.analyse({ sd: weak, v: V0, stations: RECT, lib: [] });
  assert.ok(r2.ok && r2.checks.some(c => c.status === 'fail'));
  assert.ok(r2.ok && r2.warnings.some(w => /Negative margin/.test(w)));
  assert.ok(r2.ok && r2.warnings.some(w => /Excessive deflection/.test(w)));
});

test('control reversal: thin-airfoil flap coefficients and q_R formula', () => {
  const v = Object.assign({}, V0, { y_e: 0.35, b_e: 0.2, cf_loc: 0.25, c_loc_e: 0.2, eta_a: 1 });
  const r = S.analyse({ sd: sd(), v, stations: RECT, lib: [] });
  assert.ok(r.ok && r.reversal);
  if (!r.ok || !r.reversal) return;
  const th = Math.acos(-0.5);
  near(r.reversal.cld, 2 * (Math.PI - th + Math.sin(th)), 1e-12);
  near(r.reversal.cmd, -0.5 * Math.sin(th) * 1.5, 1e-12);
  const GJ = S.beamAt(r.cases[1].r, 0.35).GJ;
  near(r.reversal.qR, (GJ / 0.35) * r.reversal.cld / (0.04 * 0.2 * 2 * Math.PI * Math.abs(r.reversal.cmd)), 1e-9 * r.reversal.qR);
});

test('V–n uses n_neg when given', () => {
  const c = Vn.compute({ rho: 1.2, WS: 600, CLmax: 0.9, n_lim: 6, V_D: 180, V_tgt: 144, n_neg: -3 });
  assert.equal(c.ok, true);
  if (c.ok) near(c.nneg, -3, 1e-12);
});

test('engine: structural results injected with confidence capped at estimated; n_ult uses FS_ult', () => {
  const st = laidOutState();
  const r = Engine.run(st);
  assert.ok(r.structure.ok);
  near(r.res.val.n_ult, 1.5 * r.res.val.n_design, 1e-12);
  assert.ok(Number.isFinite(r.res.val.M_root_calc) && r.res.src.M_root_calc.type === 'engine');
  assert.ok(r.conf.M_root_calc.rank !== null && r.conf.M_root_calc.rank <= 1);
  // Schrenk vs elliptic root moment within a few percent for this planform
  assert.ok(Math.abs(r.res.val.M_root_calc / r.res.val.M_root - 1) < 0.1);
  st.inputs.FS_ult.value = 2;
  const r2 = Engine.run(st);
  near(r2.res.val.n_ult, 2 * r2.res.val.n_design, 1e-12);
  near(r2.res.val.M_root_calc, r.res.val.M_root_calc * 2 / 1.5, 1e-9);
});

test('migration: 0.8.0 project gains FS_ult and the structure block', () => {
  const st = /** @type {any} */ (laidOutState());
  delete st.structure; delete st.inputs.FS_ult; st.modelVersion = '0.8.0';
  const r = Schema.migrate(st);
  assert.equal(r.state.inputs.FS_ult.value, 1.5);
  assert.ok(r.state.structure && r.state.structure.materials.length);
  assert.ok(r.changes.some(c => /FS_ult/.test(c)) && r.changes.some(c => /Structural/.test(c)));
});
