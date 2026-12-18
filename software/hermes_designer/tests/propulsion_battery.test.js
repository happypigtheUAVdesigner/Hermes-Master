// Phase 2: battery internal-resistance model, coupled propulsion limits, installation losses, data import.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { M, near, suggestedState } = require('./helpers.js');
const js = f => path.join(__dirname, '..', 'web', 'js', f);
const Battery = require(js('battery.js'));
const Prop = require(js('propulsion.js'));
const Imp = require(js('calc/importers.js'));
const F = require(js('calc/flight.js'));
const MC = require(js('calc/mission.js'));
const { Engine, Model } = M;

test('battery: physical root of P = V_oc·I − I²R, loaded voltage and power balance', () => {
  const Voc = 44.4, R = 0.044, P = 4000;
  const r = Battery.current(P, Voc, R);
  const Ihand = (Voc - Math.sqrt(Voc * Voc - 4 * R * P)) / (2 * R);
  near(r.I, Ihand, 1e-9);
  near(r.V, Voc - Ihand * R, 1e-9);
  near(r.V * r.I, P, 1e-6, 'terminal power equals request');
  assert.ok(r.V > Voc / 2, 'smaller root: above half the open-circuit voltage');
});

test('battery: impossible power request is a structured failure with the deliverable maximum', () => {
  const r = Battery.current(20000, 44.4, 0.044);
  assert.equal(r.ok, false);
  assert.equal(r.code, 'E_POWER_UNDELIVERABLE');
  near(r.Pmax, 44.4 ** 2 / (4 * 0.044), 1e-9);
  const edge = Battery.current(44.4 ** 2 / (4 * 0.044), 44.4, 0.044);
  near(edge.I, 44.4 / (2 * 0.044), 1e-4, 'exactly at P_max: I = V_oc/2R (√ of ≈0 limits precision)');
  assert.deepEqual(Battery.current(0, 44.4, 0.044), { ok: true, I: 0, V: 44.4 });
  near(Battery.current(1000, 50, 0).I, 20, 0, 'R = 0 → I = P/V');
  assert.equal(Battery.current(-1, 44.4, 0.04).code, 'E_BAD_INPUT');
  assert.equal(Battery.current(100, 0, 0.04).code, 'E_BAD_INPUT');
  assert.equal(Battery.current(NaN, 44.4, 0.04).code, 'E_BAD_INPUT');
});

test('battery: open-circuit voltage falls linearly with used energy and clamps at the window ends', () => {
  near(Battery.ocv(12, 4.2, 3.6, 0), 50.4, 1e-12);
  near(Battery.ocv(12, 4.2, 3.6, 1), 43.2, 1e-12);
  near(Battery.ocv(12, 4.2, 3.6, 0.5), 46.8, 1e-12);
  near(Battery.ocv(12, 4.2, 3.6, 1.5), 43.2, 1e-12);
});

const BASE = { rho: 1.2, FSA: 0.0051, A: 0.00296, Pmax: 1e6, D: 0.09, Kv: 1e5, etaKv: 1, Voc: 44.4, R: 0.01, Ilim: 1e6, IlimBy: 'x', Vmin: 1, etaDrive: 0.87, kInst: 1, Paux: 0, data: null };
const S = o => Object.assign({}, BASE, o);

test('coupled solve: each limit can be the binding one and is named', () => {
  const pw = Prop.full(S({ Pmax: 3000 }), 100);
  assert.equal(pw.limitedBy, 'power'); near(pw.P, 3000, 0.05);
  const cur = Prop.full(S({ Ilim: 80 }), 100);
  assert.equal(cur.limitedBy, 'current'); near(cur.I, 80, 1e-3);
  const rpm = Prop.full(S({ Kv: 900, etaKv: 0.9 }), 100);
  assert.equal(rpm.limitedBy, 'rpm'); near(rpm.rpm, rpm.rpmLim, 0.5);
  const vol = Prop.full(S({ Vmin: 42, R: 0.04 }), 100);
  assert.equal(vol.limitedBy, 'voltage'); near(vol.Vload, 42, 1e-3);
  const bp = Prop.full(S({ R: 0.5 }), 100);
  assert.equal(bp.limitedBy, 'battpower'); near(bp.Pelec, 44.4 ** 2 / 2, 1);
});

test('coupled solve: voltage sag lowers the attainable RPM and therefore thrust', () => {
  const lo = Prop.full(S({ Kv: 1050, etaKv: 0.9, R: 0.01 }), 100);
  const hi = Prop.full(S({ Kv: 1050, etaKv: 0.9, R: 0.06 }), 100);
  assert.equal(lo.limitedBy, 'rpm');
  assert.ok(hi.Vload < lo.Vload && hi.rpm < lo.rpm && hi.T < lo.T);
});

test('installation factor scales thrust at the same tip speed and shaft power', () => {
  const a = Prop.at(S({ kInst: 1 }), 100, 180), b = Prop.at(S({ kInst: 0.9 }), 100, 180);
  near(b.T, 0.9 * a.T, 1e-9);
  near(b.P, a.P, 0);
  near(b.eta, 0.9 * a.eta, 1e-12);
});

test('part throttle gives the requested installed thrust; more than available → null', () => {
  const s = S({ Kv: 1050, etaKv: 0.9 });
  const full = Prop.full(s, 120);
  const p = Prop.forThrust(s, 120, 0.5 * full.T);
  near(p.T, 0.5 * full.T, 1e-4);
  assert.ok(p.I < full.I && p.Vload > full.Vload);
  assert.equal(Prop.forThrust(s, 120, full.T * 1.01), null);
});

test('imported thrust data: interpolated, installation factor handling and extrapolation flag', () => {
  const data = { name: 't', source: '', date: '', notes: '', installed: false, points: [[0, 40], [100, 30], [150, 20]] };
  const s = S({ Kv: 1050, etaKv: 0.9, kInst: 0.9, data });
  const a = Prop.full(s, 50);
  near(a.T, 35 * 0.9, 1e-9); assert.equal(a.source, 'data'); assert.equal(a.extrapolated, false);
  const b = Prop.full(Object.assign({}, s, { data: Object.assign({}, data, { installed: true }) }), 50);
  near(b.T, 35, 1e-9);
  assert.equal(Prop.full(s, 170).extrapolated, true);
});

test('importer: parses units, rejects malformed files with line numbers', () => {
  const ok = Imp.thrustCSV('# test\nV_kmh,T_kgf,P_elec_W,I_A\n0,4,5000,120\n360,2,4800,110\n', { name: 'x' });
  assert.equal(ok.ok, true);
  near(ok.data.points[1][0], 100, 1e-12);
  near(ok.data.points[0][1], 4 * 9.80665, 1e-12);
  assert.equal(ok.data.points[0][3], 120);
  assert.equal(Imp.thrustCSV('').ok, false);
  assert.match(Imp.thrustCSV('speed,thrust\n1,2\n2,3').errors[0], /speed column/);
  assert.match(Imp.thrustCSV('V_mps,T_N\n0,5\nabc,4').errors[0], /Line 3/);
  assert.match(Imp.thrustCSV('V_mps,T_N\n10,5\n5,4').errors[0], /increase/);
  assert.match(Imp.thrustCSV('V_mps,T_N\n0,5\n10,-1').errors[0], /negative thrust/);
  assert.match(Imp.thrustCSV('V_mps,T_N\n0,5').errors[0], /two data rows/);
  const w = Imp.thrustCSV('V_mps,T_N\n10,5\n20,4');
  assert.ok(w.warnings[0].includes('No static'));
});

test('engine: imported data replaces full-throttle thrust everywhere (single source)', () => {
  const st = suggestedState();
  const base = Engine.run(st).res.val;
  st.propulsion = { useData: true, thrustData: { name: 'x', source: 'test', date: '', notes: '', installed: true, points: [[0, 30], [200, 10]] } };
  const r = Engine.run(st);
  near(r.res.val.T_static, 30, 1e-9);
  assert.ok(r.res.val.V_max < base.V_max);
  near(r.res.val.V_max, r.level.vmax, 0);
  st.propulsion.useData = false;
  near(Engine.run(st).res.val.T_static, base.T_static, 1e-9, 'disabled data → model again');
});

test('mission: short high-current segment uses the burst rating; a long one fails the thermal-duration check', () => {
  const v = Engine.run(suggestedState({ C_Ah: 3.3, C_rate: 25, C_burst: 60, t_burst: 10 })).res.val;
  const seg = o => Object.assign({ id: 'x', name: 'x', kind: 'dash', speedMode: 'target', V: null, k: null, h: null, duration: null, distance: null, dh: null, roc: null, n: null }, o);
  const short = MC.compute(v, [seg({ duration: 8 })]);
  assert.equal(short.rows[0].burst, true);
  assert.equal(short.rows[0].feasible, true);
  const long = MC.compute(v, [seg({ duration: 60 })]);
  assert.equal(long.rows[0].feasible, false);
  assert.ok(long.rows[0].issues.some(i => /thermal-duration failure/.test(i)));
  assert.equal(long.powerPass, false);
});

test('mission: open-circuit voltage falls from segment to segment as energy is used', () => {
  const r = Engine.run(suggestedState({ C_Ah: 10 })).mission;
  const voc = r.rows.filter(x => x.kind !== 'reserve').map(x => x.Voc);
  for (let i = 1; i < voc.length; i++) assert.ok(voc[i] <= voc[i - 1] + 1e-9);
  assert.ok(voc[0] > r.rows[0].Vload, 'sag present');
});

test('integration: changing the EDF nozzle updates thrust, current, endurance and maximum speed', () => {
  const a = Engine.run(suggestedState({ C_Ah: 10 })), b = Engine.run(suggestedState({ C_Ah: 10, A_noz: 0.0051 }));
  assert.notEqual(a.res.val.T_static, b.res.val.T_static);
  assert.notEqual(a.res.val.I_V, b.res.val.I_V);
  assert.notEqual(a.res.val.V_max_level, b.res.val.V_max_level);
  assert.notEqual(a.res.val.t_endurance, b.res.val.t_endurance);
});

test('flight engine reports current, loaded voltage and the limiting component at every speed', () => {
  const v = Engine.run(suggestedState()).res.val;
  const p = F.evaluate(v, { V: 100 });
  assert.ok(p.I > 0 && p.Vload < v.V_pack_nom && p.Imax >= p.I);
  assert.equal(typeof p.limitText, 'string');
  assert.ok(Model.THR.every(k => Number.isFinite(v[k])));
});
