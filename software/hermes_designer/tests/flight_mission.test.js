// Phase 1: shared flight-condition engine, level-flight solutions and mission energy integration.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { M, DEG, near, suggestedState } = require('./helpers.js');
const F = require(path.join(__dirname, '..', 'web', 'js', 'calc', 'flight.js'));
const MC = require(path.join(__dirname, '..', 'web', 'js', 'calc', 'mission.js'));
const { Engine, EDF, Aero: A } = M;

const solvedV = extra => Engine.run(suggestedState(extra)).res.val;

test('flight engine: q, CL, drag split and power at a hand-checked condition', () => {
  const v = { W: 30, S_ref: 0.05, CD0: 0.025, K: 0.12, tc: 0.09, sweep_c2: 0.2, rho: 1.2, a: 340, CLmax: 0.8 };
  const p = F.evaluate(v, { V: 50 });
  near(p.q, 0.5 * 1.2 * 2500, 1e-9);
  near(p.CL, 30 / (1500 * 0.05), 1e-12);
  near(p.D0, 1500 * 0.05 * 0.025, 1e-12);
  near(p.Di, 1500 * 0.05 * 0.12 * 0.4 ** 2, 1e-12);
  near(p.D, p.D0 + p.Di, 1e-12);
  near(p.Paero, p.D * 50, 1e-9);
  assert.equal(p.Tavail, null, 'no propulsion model → null, not zero');
  assert.ok(p.flags.some(f => f.code === 'NO_PROPULSION'));
  assert.equal(p.belowStall, false);
});

test('flight engine: climb and acceleration add W·sinγ and m·a to the thrust required', () => {
  const v = { W: 30, S_ref: 0.05, CD0: 0.025, K: 0.12, tc: 0.09, sweep_c2: 0.2, rho: 1.2, a: 340 };
  const lvl = F.evaluate(v, { V: 50 });
  const g = 0.1, acc = 2;
  const clb = F.evaluate(v, { V: 50, gamma: g, accel: acc });
  const m = 30 / A.G;
  // drag in the climb uses the lift W·cosγ
  const Dclimb = clb.D0 + 0.5 * 1.2 * 2500 * 0.05 * 0.12 * (30 * Math.cos(g) / (1500 * 0.05)) ** 2;
  near(clb.D, Dclimb, 1e-9);
  near(clb.Treq, Dclimb + 30 * Math.sin(g) + m * acc, 1e-9);
  assert.ok(clb.Treq > lvl.Treq);
});

test('flight engine: below stall and outside the Mach range are flagged, not silently computed', () => {
  const v = { W: 30, S_ref: 0.05, CD0: 0.025, K: 0.12, tc: 0.09, sweep_c2: 0.2, rho: 1.2, a: 340, CLmax: 0.8 };
  assert.equal(F.evaluate(v, { V: 20 }).belowStall, true);
  const hi = F.evaluate(v, { V: 300 });
  assert.equal(hi.machInvalid, true);
  assert.ok(hi.flags.some(f => f.code === 'MACH_RANGE'));
});

test('part-throttle fan point delivers exactly the requested thrust with less power than full throttle', () => {
  const o = { V: 100, rho: 1.2, FSA: 0.0051, A: 0.00296, Pmax: 5000, uaMax: 190 };
  const full = EDF.operatingPoint(o);
  const part = EDF.pointForThrust(Object.assign({ T: 10 }, o));
  near(part.T, 10, 1e-4);
  assert.ok(part.P < full.P && part.ua < full.ua);
  assert.equal(EDF.pointForThrust(Object.assign({ T: full.T * 1.01 }, o)), null, 'more than available → null');
  assert.equal(EDF.pointForThrust(Object.assign({ T: 0 }, o)).P, 0);
});

test('cruise electrical power comes from the part-throttle point, never from maximum power', () => {
  const v = solvedV();
  const p = F.evaluate(v, { V: 60 });
  assert.ok(p.PshaftReq < 0.5 * p.PshaftMax, `${p.PshaftReq} vs ${p.PshaftMax}`);
  near(p.Pelec, p.PshaftReq / (v.eta_m * v.eta_esc) + v.P_avionics + v.P_servo + v.P_payload, 1e-9);
  near(p.fanPart.T, p.Treq, 1e-3);
});

test('level flight: intersections are classified; V_max is the highest valid upper limit above stall', () => {
  const v = solvedV();
  const lf = F.levelFlight(v);
  assert.ok(lf.crossings.length >= 1);
  const tops = lf.crossings.filter(c => c.type === 'max');
  near(lf.vmax, tops[tops.length - 1].V, 0);
  near(lf.vmax, v.V_max, 1e-9, 'same engine as the solver V_max');
  near(v.V_max_level, lf.vmax, 0);
  assert.ok(lf.vmax > lf.Vs);
  const mins = lf.crossings.filter(c => c.type === 'min');
  for (const c of mins) assert.ok(c.V < lf.Vs || c.V === lf.vminThrust, 'low-speed crossing below stall is ignored');
});

test('level flight: no intersection → explicit statement; thrust exceeding drag to the top of range → reported', () => {
  const none = F.levelFlight(Object.assign({}, solvedV(), { CD0: 2 })); // any crossing lies below stall
  assert.equal(none.vmax, null);
  assert.equal(none.message, 'Sustained level flight is not predicted for this configuration within the analysed range.');
  const top = F.levelFlight(Object.assign({}, solvedV(), { CD0: 0.001, K: 0.01, P_shaft_max: 1e6, Kv: 1e5, I_lim: 1e6, I_esc: 1e6, I_batt_max: 1e6, R_pack: 1e-6, V_min_pack: 1 }));
  assert.equal(top.vmax, null);
  assert.match(top.message, /outside the valid range of the aerodynamic model/);
  assert.equal(top.beyondValidity, true);
});

test('electric best speeds: endurance = minimum electrical power, range = minimum energy per metre', () => {
  const v = solvedV();
  const b = F.bestSpeeds(v);
  const S = F.sweep(v, { n: 240 }).points.filter(p => p.Pelec !== null && !p.belowStall);
  near(b.endurance.Pelec, Math.min(...S.map(p => p.Pelec)), 1e-9);
  near(b.range.Pelec / b.range.V, Math.min(...S.map(p => p.Pelec / p.V)), 1e-12);
  assert.ok(b.range.V >= b.endurance.V);
});

const seg = (o) => Object.assign({ id: 'x', name: 'x', kind: 'cruise', speedMode: 'value', V: 60, k: null, h: null, duration: null, distance: null, dh: null, roc: null, n: null }, o);

test('mission: a cruise segment integrates E = (P_elec,prop + P_aux)·t exactly', () => {
  const v = solvedV();
  const r = MC.compute(v, [seg({ duration: 100 })]);
  const p = F.evaluate(v, { V: 60 });
  near(r.rows[0].E, (p.PelecProp + p.Paux) * 100, r.rows[0].E * 1e-6);
  near(r.totals.Emission, r.rows[0].E, 0);
  near(r.totals.Eavionics, v.P_avionics * 100, 1e-9);
  near(r.totals.Ereserve, v.E_use * v.f_reserve, 1e-9);
  near(r.totals.margin, v.E_use - r.totals.Emission - r.totals.Ereserve, 1e-6);
  near(r.totals.Pavg, r.totals.Emission / 100, 1e-9);
});

test('mission: distance mode, climb Δh/ROC duration, reserve segments and idle descent', () => {
  const v = solvedV();
  const r = MC.compute(v, [
    seg({ id: 'a', kind: 'dash', distance: 6000, V: 120 }),
    seg({ id: 'b', kind: 'climb', V: 50, dh: 100, roc: 5 }),
    seg({ id: 'c', kind: 'descent', V: 40, dh: 100, roc: 8 }),
    seg({ id: 'd', kind: 'reserve', V: 45, duration: 120 }),
  ]);
  near(r.rows[0].duration, 50, 1e-12);
  near(r.rows[1].duration, 20, 1e-12);
  assert.ok(r.rows[1].Treq > F.evaluate(v, { V: 50 }).Treq, 'climb needs more thrust');
  assert.equal(r.rows[2].PelecProp, 0, 'steep descent: idle');
  assert.ok(r.rows[2].issues.some(i => /Idle descent/.test(i)));
  near(r.totals.EreserveSeg, r.rows[3].E, 0);
  near(r.totals.Emission, r.rows[0].E + r.rows[1].E + r.rows[2].E, 1e-6, 'reserve segment not counted as mission');
  near(r.totals.duration, 50 + 20 + 100 / 8, 1e-9);
});

test('mission: acceleration uses the previous speed; an impossible acceleration is infeasible, not zero-energy', () => {
  const v = solvedV();
  const ok = MC.compute(v, [seg({ id: 'a', V: 60, duration: 10 }), seg({ id: 'b', kind: 'accel', V: 100, duration: 30 })]);
  const p = F.evaluate(v, { V: 80, accel: 40 / 30 });
  near(ok.rows[1].Treq, p.Treq, 1e-9);
  const bad = MC.compute(v, [seg({ id: 'a', V: 60, duration: 10 }), seg({ id: 'b', kind: 'accel', speedMode: 'target', duration: 1 })]);
  assert.equal(bad.rows[1].feasible, false);
  assert.equal(bad.rows[1].E, null);
  assert.equal(bad.totals.Emission, null, 'mission energy unknown, never silently low');
  assert.equal(bad.powerPass, false, 'an unflyable segment is an explicit failure');
  assert.equal(bad.pass, false);
});

test('mission: missing auxiliary loads make mission energy unknown and are named', () => {
  const st = suggestedState();
  delete st.inputs.P_servo;
  const r = Engine.run(st);
  assert.equal(r.res.val.E_mission, undefined);
  assert.equal(r.res.fail.E_mission.code, 'E_MISSION_INPUTS');
  assert.ok(r.mission.needs.some(n => /auxiliary/.test(n)));
});

test('mission: energy capacity and power capability are separate verdicts', () => {
  // Default pack: enough current but not enough energy.
  const a = Engine.run(suggestedState()).mission;
  assert.equal(a.powerPass, true);
  assert.equal(a.energyPass, false);
  assert.equal(a.pass, false);
  // Big, low-C pack: plenty of energy but cannot supply the current → power failure despite the watt-hours.
  const b = Engine.run(suggestedState({ C_Ah: 10, C_rate: 5, C_burst: 6 }));
  assert.equal(b.mission.powerPass, false);
  assert.ok(b.mission.rows.some(r => r.issues.some(i => /current limit/.test(i))));
  // Big, high-C pack: both pass.
  const c = Engine.run(suggestedState({ C_Ah: 10 })).mission;
  assert.equal(c.energyPass, true);
  assert.equal(c.powerPass, true);
  assert.equal(c.pass, true);
});

test('integration: nozzle and altitude changes propagate to V_max, mission energy and density-dependent results', () => {
  const a = solvedV(), b = solvedV({ A_noz: 0.00375 }), c = solvedV({ h: 2000 });
  assert.ok(b.V_max_level < a.V_max_level);
  assert.notEqual(b.E_mission, a.E_mission);
  assert.ok(c.rho < a.rho && c.V_best_end > a.V_best_end);
});

test('integration: changing the analysis mass changes stall, best-endurance speed and mission energy', () => {
  const a = solvedV({ C_Ah: 10 }), b = solvedV({ C_Ah: 10, m_mtow: 3.8 });
  assert.ok(b.Vs > a.Vs && b.V_best_end > a.V_best_end && b.E_mission > a.E_mission);
});

test('confidence: mission results inherit the weakest dependency (assumed suggestions → assumed)', () => {
  const r = Engine.run(suggestedState());
  assert.equal(r.conf.E_mission.rank, 0);
  assert.ok(r.conf.E_mission.lowFidelity.includes('L3'), 'CL_max legacy model carried through');
});

test('single source: the solver V_max and the flight engine agree, including the model-validity cut-off', () => {
  const base = Object.assign({}, solvedV(), { CD0: 0.001, K: 0.01, P_shaft_max: 1e6, Kv: 1e5, I_lim: 1e6, I_esc: 1e6, I_batt_max: 1e6, R_pack: 1e-6, V_min_pack: 1 });
  const s = Object.assign(M.Model.drag(base), M.Model.thr(base));
  assert.ok(Number.isNaN(A.vmax(s)), 'solver V_max also refuses a limit beyond M 0.8');
  const v = solvedV();
  near(A.vmax(Object.assign(M.Model.drag(v), M.Model.thr(v))), F.levelFlight(v).vmax, 0);
});
