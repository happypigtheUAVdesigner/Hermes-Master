// Phase 7: requirements/verification, trade studies, uncertainty cases, variants, report, and cross-module integration.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { M, DEG, near, suggestedState, laidOutState } = require('./helpers.js');
const js = f => path.join(__dirname, '..', 'web', 'js', f);
const Rq = require(js('calc/requirements.js'));
const T = require(js('calc/trade.js'));
const UC = require(js('calc/uncertainty.js'));
const V = require(js('calc/variants.js'));
const Rp = require(js('calc/report.js'));
const Cons = require(js('calc/constraint.js'));
const { Engine, Provenance, Schema } = M;

const evalReq = st => { const r = Engine.run(st); return { r, q: Rq.evaluate(st, r) }; };
const row = (q, id) => q.rows.find(x => x.id === id);

test('requirement comparisons: exact boundary passes, beyond fails, missing → unknown', () => {
  assert.equal(Rq.atLeast(10, 10).status, 'pass');
  assert.equal(Rq.atLeast(10 * (1 - 1e-12), 10).status, 'pass');
  assert.equal(Rq.atLeast(9.99, 10).status, 'fail');
  assert.equal(Rq.atMost(10, 10).status, 'pass');
  assert.equal(Rq.atMost(10.01, 10).status, 'fail');
  assert.equal(Rq.atLeast(null, 10).status, 'unknown');
  assert.equal(Rq.atLeast(10, undefined).status, 'unknown');
  assert.equal(Rq.atLeast(10.5, 10, { warnBand: 0.1 }).status, 'warning');
  near(Rq.atLeast(12, 10).margin, 0.2, 1e-12); near(Rq.atMost(8, 10).margin, 0.2, 1e-12);
});

test('overall status: never pass with a safety-critical unknown; fail dominates', () => {
  const st = /** @type {any} */ ({ cases: [{ id: 'a', name: 'A' }], activeCase: 'a', analysis: { massBasis: 'mtow' }, planform: { enabled: false }, modelVersion: 'x' });
  const R = (status, safety) => ({ status, safety, margin: null });
  assert.equal(Rq.summarise([R('pass', true), R('pass', false)], st).overall, 'pass');
  assert.equal(Rq.summarise([R('pass', true), R('unknown', false)], st).overall, 'warning');
  assert.equal(Rq.summarise([R('unknown', true), R('warning', false)], st).overall, 'unknown');
  assert.equal(Rq.summarise([R('unknown', true), R('fail', false)], st).overall, 'fail');
  const s = Rq.summarise([R('warning', false), R('fail', true), R('fail', false)], st);
  assert.equal(s.issues[0].safety, true, 'safety failures ranked first');
});

test('default design: flutter clearance is unknown so the design cannot pass; energy failure identified', () => {
  const { q } = evalReq(laidOutState());
  assert.equal(row(q, 'STR-04').status, 'unknown');
  assert.match(row(q, 'STR-04').limiting, /Dedicated aeroelastic analysis and ground\/flight flutter testing required/);
  assert.notEqual(q.overall, 'pass');
  assert.equal(row(q, 'MIS-03').status, 'fail');
  assert.ok(q.issues.length <= 5 && q.next.length > 0);
  for (const c of Rq.CATEGORIES) assert.ok(q.rows.some(r => r.cat === c), c);
});

test('manual verification evidence can clear a manual requirement', () => {
  const st = laidOutState();
  st.requirements.manual['STR-04'] = { status: 'pass', evidence: 'GVT report GVT-01', date: '2026-09-19' };
  const { q } = evalReq(st);
  assert.equal(row(q, 'STR-04').status, 'pass');
  assert.match(row(q, 'STR-04').note, /GVT-01/);
});

test('missing critical data changes the requirement to unknown (not pass)', () => {
  const st = laidOutState();
  delete st.inputs.SM_min;
  const { q } = evalReq(st);
  assert.equal(row(q, 'STB-01').status, 'unknown');
});

test('constraint diagram requirements use the testable curve function', () => {
  const st = laidOutState();
  const { r, q } = evalReq(st);
  const c = Cons.compute(r.res.val);
  assert.ok(c.ok);
  if (!c.ok || !c.design) return;
  const need = c.curveAt('speed', c.design.ws);
  assert.equal(row(q, 'CON-speed').status, c.design.tw >= need ? 'pass' : 'fail');
  near(row(q, 'CON-speed').required, need, 1e-12);
});

test('trade study: baseline untouched; baseline-valued point reproduces the baseline', () => {
  const st = laidOutState(), before = JSON.stringify(st);
  const base = Engine.run(st);
  const p = T.point(st, base.res.val, [{ id: 'S_ref', x: base.res.val.S_ref }], ['V_max_level', 'Vs']);
  near(p.val.Vs, base.res.val.Vs, 1e-9 * base.res.val.Vs);
  near(p.val.V_max_level, base.res.val.V_max_level, 1e-3);
  assert.equal(JSON.stringify(st), before);
});

test('trade study: wing area sweep — stall speed falls, constraints name the limiting requirement', () => {
  const st = laidOutState();
  const v = Engine.run(st).res.val;
  const R = T.run(st, { id: 't', name: 't', type: 'sweep', vars: [{ id: 'S_ref', min: v.S_ref * 0.7, max: v.S_ref * 1.5, n: 5 }], outputs: ['Vs', 'V_max_level'], objectives: [], constraints: [{ out: 'Vs', op: '<=', value: v.Vs_req }] });
  assert.equal(R.points.length, 5);
  for (let i = 1; i < 5; i++) assert.ok(R.points[i].val.Vs < R.points[i - 1].val.Vs);
  for (let i = 1; i < 5; i++) assert.ok(R.points[i].val.V_max_level < R.points[i - 1].val.V_max_level, 'more area → more drag → lower V_max');
  const bad = R.points.filter(p => p.status === 'infeasible');
  assert.ok(bad.length && bad.every(p => p.limiting.some(l => /Stall speed/.test(l))));
  const csv = T.csv(R.points, R.outs).split('\n');
  assert.equal(csv.length, 6); assert.match(csv[0], /S_ref \(SI\).*status.*limiting/);
});

test('trade study: invalid values are flagged, not silently used', () => {
  const st = laidOutState(), v = Engine.run(st).res.val;
  const p = T.point(st, v, [{ id: 'f_use', x: 1.5 }], ['E_margin']);
  assert.equal(p.status, 'invalid');
  assert.ok(p.invalid.length);
  const q = T.point(st, v, [{ id: 'AR', x: 20 }], ['V_max_level']);
  assert.ok(q.extrapolated.some(e => /AR/.test(e)), 'AR 20 outside the planform-relation validity');
});

test('pareto: non-dominated feasible set', () => {
  const P = (a, b, s) => ({ status: s || 'feasible', val: { a, b } });
  const pts = [P(1, 5), P(2, 4), P(3, 3), P(2, 2), P(1, 1), P(4, 6, 'infeasible')];
  const f = T.pareto(pts, { out: 'a', sense: 'max' }, { out: 'b', sense: 'max' });
  assert.deepEqual(f.map(p => [p.val.a, p.val.b]).sort(), [[1, 5], [2, 4], [3, 3]]);
});

test('tornado: ranked by the size of the output swing', () => {
  const st = laidOutState();
  const def = { id: 't', name: 't', type: 'tornado', vars: [{ id: 'CD0', min: 0.9 * 0.02, max: 1.1 * 0.02, n: 2 }, { id: 'C_Ah', min: 3, max: 5, n: 2 }], outputs: ['E_margin'], objectives: [], constraints: [] };
  const R = T.run(st, /** @type {any} */ (def));
  const rows = T.tornado(R.def, R.points, R.baseline, 'E_margin');
  assert.equal(rows[0].id, 'C_Ah');
  assert.ok(rows[0].span >= rows[1].span);
});

test('uncertainty: bounds from the table or the input record; pessimistic ≤ nominal ≤ optimistic', () => {
  const st = laidOutState(), v = Engine.run(st).res.val;
  const b = UC.bounds({ var: 'CD0', kind: 'model', mode: 'rel', low: -0.1, high: 0.2, basis: '', on: true }, st, v);
  assert.ok(b); if (!b) return;
  near(b.low, v.CD0 * 0.9, 1e-15); near(b.high, v.CD0 * 1.2, 1e-15);
  const bm = UC.bounds({ var: 'x_np', kind: 'model', mode: 'mac', low: -0.05, high: 0.05, basis: '', on: true }, st, v);
  if (bm) near(bm.high - bm.low, 0.1 * v.MAC, 1e-12);
  st.inputs.C_Ah.uncertainty = { low: 3.0, high: 3.4 };
  const bc = UC.bounds({ var: 'C_Ah', kind: 'measurement', mode: 'rel', low: -0.5, high: 0.5, basis: '', on: true }, st, v);
  assert.ok(bc && bc.low === 3.0 && bc.basis === 'input record uncertainty');
  const u = UC.run(laidOutState(), { items: UC.defaults().filter(k => ['CD0', 'k_inst', 'm_mtow'].includes(k.var)), outs: ['V_max_level', 'Vs'] });
  const vm = u.combined.find(c => c.out === 'V_max_level');
  assert.ok(vm.pessimistic <= vm.nominal && vm.nominal <= vm.optimistic);
  const vs = u.combined.find(c => c.out === 'Vs');
  assert.ok(vs.pessimistic >= vs.nominal, 'stall speed: pessimistic is higher');
  assert.ok(u.margins.safetyFactor === 1.5);
});

test('variants: snapshot → materialize reproduces results; diff and comparison see the change', () => {
  const st = laidOutState(); st.variants = []; st.analysis.launchMode = 'catapult';
  const a = V.snapshot(st, 'copy');
  const m = V.materialize(st, a);
  near(Engine.run(m.state).res.val.SM, Engine.run(st).res.val.SM, 1e-12);
  assert.deepEqual(V.diff(st, m.state), { inputs: [], components: [], sections: [] });
  const b = V.snapshot(st, 'big pack'); b.design.inputs.C_Ah.value = 6; st.variants.push(b);
  const c = V.compare(st, [b.id]);
  assert.deepEqual(c.cols[0].diff.inputs.map(k => k.id), ['C_Ah']);
  assert.ok(c.cols[0].val.E_margin > c.base.val.E_margin);
  assert.ok(c.reqDiff[0].some(d => d.id === 'MIS-03' && d.to === 'pass'));
});

test('variants: an older-model variant is upgraded explicitly with a change log', () => {
  const st = laidOutState();
  const a = V.snapshot(st, 'old');
  a.modelVersion = '0.8.0'; delete a.design.structure; delete a.design.inputs.FS_ult;
  const m = V.materialize(st, a);
  assert.equal(m.state.modelVersion, Schema.MODEL_VERSION);
  assert.ok(m.state.structure && m.state.inputs.FS_ult);
  assert.ok(m.changes.length >= 2);
});

test('report: required sections, evidence label, statement; never "validated"', () => {
  const st = laidOutState();
  const { r, q } = evalReq(st);
  const html = Rp.build(st, r, q, { date: '2026-09-19' });
  for (const s of ['Mission requirements', 'Aircraft geometry', 'Aerodynamic assumptions', 'Drag polar', 'Constraint diagram', 'Propulsion system', 'Battery and ESC', 'Mission energy', 'Mass statement', 'Packaging results', 'CG envelope', 'Stability and trim', 'Structural checks', 'Performance predictions', 'Requirement verification matrix', 'Warnings', 'Failures', 'Unknowns', 'Data sources', 'Confidence and validation status', 'Known limitations']) assert.ok(html.includes(s), s);
  assert.match(html, /Evidence level: Conceptual/);
  assert.match(html, /do not replace detailed CFD, structural analysis, aeroelastic analysis, ground testing or flight testing/);
  assert.match(html, /schema 3 · calculation model/);
  const head = html.slice(0, html.indexOf('<h2>Contents'));
  assert.ok(!/\bvalidated\b/i.test(head), 'title/banner never call the design validated');
  assert.ok(!Rp.LEVELS.some(l => /validated/i.test(l)));
  assert.equal(Rp.evidence(r).label, 'Conceptual');
});

/* ───── integration (spec §20) ───── */
test('integration: aircraft mass updates performance and structural loads', () => {
  const st = laidOutState(), a = Engine.run(st).res.val;
  st.inputs.m_mtow.value = a.m_mtow * 1.2;
  const b = Engine.run(st).res.val;
  assert.ok(b.Vs > a.Vs && b.M_root_calc > a.M_root_calc && b.WS > a.WS);
  near(b.M_root_calc / a.M_root_calc, b.n_design * b.W / (a.n_design * a.W), 1e-9);
});

test('integration: battery position updates CG, static margin and trim', () => {
  const st = laidOutState(), a = Engine.run(st);
  st.components.filter(c => c.cat === 'Battery').forEach(c => { c.x += 0.03; });
  const b = Engine.run(st);
  assert.ok(b.res.val.x_cg > a.res.val.x_cg && b.res.val.SM < a.res.val.SM);
  const Trim = require(js('calc/trim.js'));
  const V = a.res.val.V_best_range;
  const ta = Trim.at(a.res.val, { V, xcg: a.res.val.x_cg }), tb = Trim.at(b.res.val, { V, xcg: b.res.val.x_cg });
  assert.ok(Number.isFinite(ta.delta) && Math.abs(tb.delta - ta.delta) > 1e-6, 'trim deflection at the active CG changes');
});

test('integration: wing area updates the constraint diagram, stall, drag and wing loading', () => {
  const st = laidOutState(), a = Engine.run(st).res.val;
  const s2 = JSON.parse(JSON.stringify(st));
  s2.inputs.c_r.value *= 1.2; s2.inputs.c_t.value *= 1.2;
  const b = Engine.run(s2).res.val;
  assert.ok(b.S_ref > a.S_ref && b.Vs < a.Vs && b.WS < a.WS);
  const ca = Cons.compute(a), cb = Cons.compute(b);
  assert.ok(ca.ok && cb.ok && ca.design && cb.design && cb.design.ws < ca.design.ws);
});

test('integration: EDF motor change (Kv) updates thrust, current, endurance and maximum speed', () => {
  const st = laidOutState(), a = Engine.run(st).res.val;
  st.inputs.Kv.value = 900;
  const b = Engine.run(st).res.val;
  assert.notEqual(b.T_static, a.T_static); assert.notEqual(b.I_max, a.I_max); assert.notEqual(b.V_max_level, a.V_max_level); assert.notEqual(b.t_endurance, a.t_endurance);
});

test('integration: altitude updates density-dependent results', () => {
  const st = laidOutState(), a = Engine.run(st).res.val;
  st.inputs.h.value = 2000;
  const b = Engine.run(st).res.val;
  assert.ok(b.rho < a.rho && b.Vs > a.Vs && b.q < a.q);
});

test('integration: geometry updates MAC and the %MAC CG reference', () => {
  const st = laidOutState(), a = Engine.run(st).res.val;
  st.inputs.sweep_LE.value += 5 * DEG;
  const b = Engine.run(st).res.val;
  assert.ok(b.x_LE_MAC > a.x_LE_MAC);
  assert.notEqual(b.xcg_pct, a.xcg_pct);
});

test('integration: a component envelope change updates packaging conflicts', () => {
  const st = laidOutState(), a = Engine.run(st).res.val;
  const c = st.components.find(k => k.cat === 'Avionics' && k.L);
  c.L *= 6; c.W *= 3;
  const b = Engine.run(st).res.val;
  assert.ok(b.pack_errors + b.pack_warnings > a.pack_errors + a.pack_warnings);
});

/* ───── vertical (tail-sitter) take-off ───── */
test('VTOL: T/W requirement, constraint line, vertical mission segment, hover control unknown', () => {
  const st = laidOutState();
  st.analysis.launchMode = 'vtol';
  const { r, q } = evalReq(st);
  const v = r.res.val;
  assert.equal(v.vto_on, 1);
  assert.equal(v.V_launch, undefined, 'catapult quantities are not computed');
  near(v.TW_margin_vto, v.TW_static - v.TW_vto, 1e-12);
  assert.equal(row(q, 'MIS-08').status, v.TW_static >= v.TW_vto ? 'pass' : 'fail');
  assert.equal(row(q, 'CTL-03').status, 'unknown');
  assert.match(row(q, 'MIS-06').note, /Not applicable/);
  const c = Cons.compute(v);
  assert.ok(c.ok && c.curves.some(k => k.key === 'vto') && !c.curves.some(k => k.key === 'launch'));
  if (c.ok) near(c.curveAt('vto', 300), v.TW_vto, 1e-12);
  near(v.WS_max, v.WS_stall, 1e-12);
  const seg = r.mission.rows.find(k => k.kind === 'launch');
  near(seg.V, v.Vz_vto, 1e-12);
  assert.equal(seg.distance, 0);
  assert.ok(seg.Treq > v.W, 'vertical climb: thrust exceeds weight');
  assert.equal(r.trim.find(k => k.key === 'launch').status, 'unknown');
});

test('VTOL: raising the required T/W above the available T/W fails the requirement', () => {
  const st = laidOutState(); st.analysis.launchMode = 'vtol';
  const v0 = Engine.run(st).res.val;
  st.inputs.TW_vto.value = v0.TW_static * 1.01;
  assert.equal(row(evalReq(st).q, 'MIS-08').status, 'fail');
  st.inputs.TW_vto.value = v0.TW_static;
  assert.equal(row(evalReq(st).q, 'MIS-08').status, 'pass', 'exactly on the boundary passes');
});
