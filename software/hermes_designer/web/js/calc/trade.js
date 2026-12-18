// @ts-check
'use strict';
/* Trade studies and sensitivity. Every design point is a deep copy of the project with the chosen variables changed,
 * evaluated by the SAME Engine.run and Requirements.evaluate used by the normal workflow — no separate formulas.
 * The baseline project is never modified.
 *
 * Variables are applied through adapters: plain inputs (overriding the equation that would otherwise produce the value),
 * geometric scalings that keep the planform consistent (wing area at fixed AR and taper; span at fixed area), component
 * edits (battery station, payload mass) and derived settings (static margin → CG station).
 * Point flags: "invalid" (value rejected by input validation, or the solve failed for a selected output),
 * "extrapolated" (outside the model-validity limits listed in VALIDITY, or low-fidelity rules on the output path). */
var TradeCalc = (function () {
  /** @typedef {import('../types').DesignStateV3} DesignStateV3 */
  /** @typedef {import('../types').EngineRun} EngineRun */
  /** @typedef {import('../types').Values} Values */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('../engine.js')} */
  const Engine = req ? require('../engine.js') : g.Engine;
  /** @type {typeof import('./requirements.js')} */
  const Rq = req ? require('./requirements.js') : g.Requirements;
  /** @type {typeof import('../validation.js')} */
  const Validation = req ? require('../validation.js') : g.Validation;
  /** @type {typeof import('../provenance.js')} */
  const Prov = req ? require('../provenance.js') : g.Provenance;
  /** @type {import('../types').ModelApi} */
  const Model = req ? require('../model.js') : g.Model;
  /** @type {typeof import('../units.js')} */
  const Units = req ? require('../units.js') : g.Units;
  /** Value in an output's display unit, for messages. @param {{ dim: string, unit: string }} d @param {number} x */
  const show = (d, x) => (d.dim === 'frac' ? `${Units.fmt(x * 100, 4)} %` : `${Units.fmt(Units.toDisplay(x, d.dim, d.unit), 4)} ${d.unit}`);

  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);
  /** @param {DesignStateV3} s @returns {DesignStateV3} */
  const clone = s => JSON.parse(JSON.stringify(s));

  /** Model-validity ranges beyond which a result is flagged "extrapolated" (not rejected). */
  /** @type {Readonly<Record<string, [number, number, string]>>} */
  const VALIDITY = Object.freeze({
    AR: [1.5, 12, 'planform relations (Helmbold/DATCOM, Oswald fits)'],
    taper: [0.15, 1, 'trapezoid planform relations'],
    sweep_LE: [0, 50 * Math.PI / 180, 'swept-wing lift/drag relations'],
    M: [0, 0.75, 'subsonic compressibility corrections'],
    CLmax: [0.3, 1.6, 'clean-wing CL_max'],
  });

  /** @param {DesignStateV3} s @param {string} id @param {number} x */
  function setInput(s, id, x) {
    const r = s.inputs[id];
    if (r) r.value = x;
    else s.inputs[id] = Prov.record(x, { status: 'assumed', source: 'Trade-study value' });
  }
  /** Scale the planform lengths (stations or trapezoid inputs). @param {DesignStateV3} s @param {Values} b @param {number} ky spanwise @param {number} kc chordwise */
  function scalePlan(s, b, ky, kc) {
    if (s.planform && s.planform.enabled && s.planform.stations.length >= 2) {
      const x0 = s.planform.stations[0].xLE;
      for (const st of s.planform.stations) { st.y *= ky; st.c *= kc; st.xLE = x0 + (st.xLE - x0) * ky; }
      return;
    }
    setInput(s, 'b', b.b * ky); setInput(s, 'c_r', b.c_r * kc); setInput(s, 'c_t', b.c_t * kc);
    if (s.inputs.S_cb && fin(s.inputs.S_cb.value)) s.inputs.S_cb.value *= ky * kc;
  }
  const trapOnly = (/** @type {DesignStateV3} */ s) => !(s.planform && s.planform.enabled);
  const GEOMETRY = ['S_ref', 'b', 'AR', 'c_r', 'c_t', 'taper', 'sweep_LE', 'theta_w'];

  /**
   * @typedef {{ id: string, label: string, dim: string, unit: string, base: (v: Values, s: DesignStateV3) => number | null, apply: (s: DesignStateV3, x: number, b: Values) => string | null, validate?: string }} VarDef
   */
  /** @type {VarDef[]} */
  const VARIABLES = [];
  /** @param {string} id @param {string} label @param {string} dim @param {string} unit @param {Partial<VarDef>} [o] */
  const inputVar = (id, label, dim, unit, o) => VARIABLES.push(Object.assign({ id, label, dim, unit, base: (/** @type {Values} */ v) => (fin(v[id]) ? v[id] : null), apply: (/** @type {DesignStateV3} */ s, /** @type {number} */ x) => { setInput(s, id, x); return null; }, validate: id }, o || {}));
  inputVar('m_mtow', 'Aircraft mass (MTOW, mass basis MTOW)', 'mass', 'kg');
  VARIABLES.push({ id: 'payload', label: 'Payload mass (all payload items, scaled)', dim: 'mass', unit: 'g',
    base: (_v, s) => { const p = s.components.filter(c => c.cat === 'Payload' && fin(c.mass)); return p.length ? p.reduce((a, c) => a + /** @type {number} */ (c.mass) * (c.qty || 1), 0) : null; },
    apply: (s, x) => { const p = s.components.filter(c => c.cat === 'Payload' && fin(c.mass)); const tot = p.reduce((a, c) => a + /** @type {number} */ (c.mass) * (c.qty || 1), 0); if (!p.length || !(tot > 0)) return 'no payload components with mass'; p.forEach(c => { c.mass = /** @type {number} */ (c.mass) * x / tot; }); return null; } });
  VARIABLES.push({ id: 'S_ref', label: 'Wing area (fixed AR and taper)', dim: 'area', unit: 'dm²', base: v => (fin(v.S_ref) ? v.S_ref : null),
    apply: (s, x, b) => { if (!fin(b.S_ref)) return 'baseline area unknown'; const k = Math.sqrt(x / b.S_ref); scalePlan(s, b, k, k); return null; } });
  VARIABLES.push({ id: 'b', label: 'Wingspan (fixed area)', dim: 'len', unit: 'mm', base: v => (fin(v.b) ? v.b : null),
    apply: (s, x, b) => { if (!fin(b.b)) return 'baseline span unknown'; const k = x / b.b; scalePlan(s, b, k, 1 / k); return null; } });
  VARIABLES.push({ id: 'AR', label: 'Aspect ratio (fixed area)', dim: 'none', unit: '–', base: v => (fin(v.AR) ? v.AR : null),
    apply: (s, x, b) => { if (!fin(b.AR)) return 'baseline AR unknown'; const k = Math.sqrt(x / b.AR); scalePlan(s, b, k, 1 / k); return null; } });
  inputVar('c_r', 'Root chord', 'len', 'mm', { apply: (s, x) => (trapOnly(s) ? (setInput(s, 'c_r', x), null) : 'edit stations in multi-panel mode') });
  inputVar('c_t', 'Tip chord', 'len', 'mm', { apply: (s, x) => (trapOnly(s) ? (setInput(s, 'c_t', x), null) : 'edit stations in multi-panel mode') });
  VARIABLES.push({ id: 'taper', label: 'Taper ratio (root chord fixed)', dim: 'none', unit: '–', base: v => (fin(v.taper) ? v.taper : null), validate: 'taper',
    apply: (s, x, b) => (trapOnly(s) ? (setInput(s, 'c_t', b.c_r * x), null) : 'edit stations in multi-panel mode') });
  inputVar('sweep_LE', 'Leading-edge sweep', 'angle', 'deg', { apply: (s, x) => (trapOnly(s) ? (setInput(s, 'sweep_LE', x), null) : 'edit stations in multi-panel mode') });
  inputVar('theta_w', 'Washout (twist)', 'angle', 'deg', { apply: (s, x) => (trapOnly(s) ? (setInput(s, 'theta_w', x), null) : 'edit stations in multi-panel mode') });
  inputVar('CD0', 'Zero-lift drag coefficient CD₀', 'none', '–');
  inputVar('K', 'Induced-drag factor k', 'none', '–');
  inputVar('e', 'Oswald efficiency e (when the e model is in use)', 'none', '–');
  inputVar('CLmax', 'Maximum lift coefficient CL_max', 'none', '–');
  inputVar('k_inst', 'Installed thrust factor (product)', 'none', '–');
  inputVar('k_duct', 'Duct-loss thrust factor', 'none', '–');
  inputVar('k_inlet', 'Inlet pressure-recovery thrust factor', 'none', '–');
  inputVar('eta_m', 'Motor efficiency', 'frac', '%');
  inputVar('C_Ah', 'Battery capacity', 'charge', 'mAh');
  inputVar('R_cell', 'Cell internal resistance', 'resist', 'mΩ');
  inputVar('f_use', 'Usable battery fraction', 'frac', '%');
  VARIABLES.push({ id: 'x_batt', label: 'Battery station (moves all battery items)', dim: 'len', unit: 'mm',
    base: (_v, s) => { const b = s.components.find(c => c.cat === 'Battery' && fin(c.x)); return b ? /** @type {number} */ (b.x) : null; },
    apply: (s, x) => { const bs = s.components.filter(c => c.cat === 'Battery' && fin(c.x)); if (!bs.length) return 'no placed battery'; const d = x - /** @type {number} */ (bs[0].x); bs.forEach(c => { c.x = /** @type {number} */ (c.x) + d; }); return null; } });
  inputVar('x_cg', 'CG station (override)', 'len', 'mm');
  inputVar('x_np', 'Neutral-point station (override)', 'len', 'mm');
  VARIABLES.push({ id: 'SM', label: 'Static margin (sets the CG station)', dim: 'frac', unit: '%', base: v => (fin(v.SM) ? v.SM : null),
    apply: (s, x, b) => { if (!fin(b.x_np) || !fin(b.MAC)) return 'x_np or MAC unknown'; setInput(s, 'x_cg', b.x_np - x * b.MAC); return null; } });
  inputVar('tau_e', 'Elevon effectiveness τ', 'none', '–');
  inputVar('f_growth', 'Structural/mass-growth allowance (growth mass basis)', 'frac', '%');
  inputVar('FS_ult', 'Ultimate factor of safety', 'none', '–');

  /**
   * @typedef {{ id: string, label: string, dim: string, unit: string, get: (r: EngineRun) => number | null, sense?: 'max' | 'min' }} OutDef
   */
  /** @type {OutDef[]} */
  const OUTPUTS = [];
  /** @param {string} id @param {string} label @param {string} [dim] @param {string} [unit] @param {'max' | 'min'} [sense] */
  const vOut = (id, label, dim, unit, sense) => { const d = Model.byId[id]; OUTPUTS.push({ id, label, dim: dim || (d ? d.dim : 'none'), unit: unit || (d ? d.unit : '–'), get: r => (fin(r.res.val[id]) ? r.res.val[id] : null), sense }); };
  vOut('V_max_level', 'Maximum level-flight speed', 'speed', 'km/h', 'max');
  vOut('Vs', 'Stall speed', 'speed', 'm/s', 'min');
  OUTPUTS.push({ id: 'D_cruise', label: 'Drag at best-range (cruise) speed', dim: 'force', unit: 'N', sense: 'min', get: r => { const b = r.mission && r.mission.best; return b && b.range && fin(b.range.D) ? b.range.D : null; } });
  OUTPUTS.push({ id: 'P_cruise', label: 'Electrical power at best-range speed', dim: 'power', unit: 'W', sense: 'min', get: r => { const b = r.mission && r.mission.best; return b && b.range && fin(b.range.Pelec) ? b.range.Pelec : null; } });
  vOut('t_endurance', 'Endurance', 'time', 'min', 'max');
  vOut('range_est', 'Range', 'dist', 'km', 'max');
  vOut('E_mission', 'Mission energy', 'energy', 'Wh', 'min');
  vOut('ROC_climb', 'Climb rate', 'speed', 'm/s', 'max');
  vOut('gamma_climb', 'Climb angle', 'angle', 'deg', 'max');
  vOut('T_margin', 'Thrust margin at V_tgt', 'force', 'N', 'max');
  vOut('E_margin', 'Energy margin', 'energy', 'Wh', 'max');
  OUTPUTS.push({ id: 'I_peak', label: 'Peak mission current', dim: 'current', unit: 'A', sense: 'min', get: r => (r.mission && r.mission.electrical && fin(r.mission.electrical.Ipeak) ? r.mission.electrical.Ipeak : null) });
  OUTPUTS.push({ id: 'V_load_min', label: 'Minimum loaded battery voltage', dim: 'voltage', unit: 'V', sense: 'max', get: r => (r.mission && r.mission.electrical && fin(r.mission.electrical.VloadMin) ? r.mission.electrical.VloadMin : null) });
  OUTPUTS.push({ id: 'I_margin', label: 'ESC/pack current margin (limit − peak)/limit', dim: 'frac', unit: '%', sense: 'max', get: r => { const e = r.mission && r.mission.electrical; return e && fin(e.Ipeak) && fin(e.Icont) && e.Icont > 0 ? (e.Icont - e.Ipeak) / e.Icont : null; } });
  vOut('x_cg', 'CG station', 'len', 'mm');
  vOut('SM', 'Static margin', 'frac', '%', 'max');
  OUTPUTS.push({ id: 'delta_dash', label: 'Elevon deflection to trim at dash (aft-most CG)', dim: 'angle', unit: 'deg', sense: 'min', get: r => { const c = (r.trim || []).find((/** @type {any} */ k) => k.key === 'dash'); const x = c && c.results && c.results.length ? c.results[c.results.length - 1] : null; return x && fin(x.delta) ? Math.abs(x.delta) : null; } });
  OUTPUTS.push({ id: 'auth_min', label: 'Smallest remaining elevon authority (all conditions)', dim: 'angle', unit: 'deg', sense: 'max', get: r => { let m = Infinity; for (const c of r.trim || []) for (const x of c.results || []) { if (fin(x.remUp)) m = Math.min(m, x.remUp); if (fin(x.remDown)) m = Math.min(m, x.remDown); } return fin(m) ? m : null; } });
  vOut('M_root_calc', 'Root bending moment (ultimate)', 'moment', 'N·m', 'min');
  vOut('MS_struct', 'Minimum structural margin of safety', 'frac', '%', 'max');
  vOut('m', 'Analysis (take-off) mass', 'mass', 'kg', 'min');
  vOut('m_env_max', 'Heaviest configuration mass', 'mass', 'g', 'min');
  vOut('b', 'Wingspan', 'len', 'mm', 'min');
  vOut('S_ref', 'Wing area', 'area', 'dm²');
  vOut('C_Ah', 'Battery capacity', 'charge', 'mAh', 'min');
  const outById = Object.fromEntries(OUTPUTS.map(o => [o.id, o]));
  const varById = Object.fromEntries(VARIABLES.map(o => [o.id, o]));

  /**
   * Evaluate one design point.
   * @param {DesignStateV3} base @param {Values} bv baseline solved values @param {{ id: string, x: number }[]} set
   * @param {string[]} outs @param {{ op: '<=' | '>=', out: string, value: number }[]} [cons]
   */
  function point(base, bv, set, outs, cons) {
    const s = clone(base);
    /** @type {string[]} */ const invalid = [];
    /** @type {string[]} */ const extrap = [];
    /** @type {string[]} */ const notes = [];
    // A single-point drag input (D_V) belongs to the baseline geometry: for geometry changes, hold the baseline CD₀ instead.
    if (set.some(a => GEOMETRY.includes(a.id)) && s.inputs.D_V && !set.some(a => a.id === 'CD0') && fin(bv.CD0)) {
      delete s.inputs.D_V; setInput(s, 'CD0', bv.CD0);
      notes.push('Drag input D_V replaced by the baseline CD₀ (drag scales with wing area; body drag scaling not modelled).');
    }
    if (set.some(a => a.id === 'CD0' || a.id === 'K') && s.inputs.D_V) {
      delete s.inputs.D_V;
      if (!set.some(a => a.id === 'CD0') && fin(bv.CD0)) setInput(s, 'CD0', bv.CD0);
      notes.push('Drag input D_V set aside while the drag polar is varied (it would otherwise pin the drag at V_tgt).');
    }
    for (const a of set) {
      const d = varById[a.id];
      if (!d) { invalid.push(`unknown variable ${a.id}`); continue; }
      if (d.validate && Model.byId[d.validate]) { const f = Validation.input(d.validate, a.x, Model.byId[d.validate].dim, Model.byId[d.validate].name); if (f) invalid.push(f.message); }
      const err = d.apply(s, a.x, bv);
      if (err) invalid.push(`${d.label}: ${err}`);
    }
    const run = Engine.run(s);
    const v = run.res.val;
    for (const [k, lim] of Object.entries(VALIDITY)) if (fin(v[k]) && (v[k] < lim[0] || v[k] > lim[1])) extrap.push(`${k} = ${v[k].toPrecision(3)} outside ${lim[2]} range`);
    /** @type {Record<string, number | null>} */ const val = {};
    /** @type {Record<string, string[]>} */ const low = {};
    for (const o of outs) {
      const od = outById[o];
      val[o] = od ? od.get(run) : null;
      const cf = run.conf[o];
      if (cf && cf.lowFidelity.length) low[o] = cf.lowFidelity;
    }
    const rq = Rq.evaluate(s, run);
    /** @type {string[]} */ const limiting = [];
    let unknownC = false;
    for (const c of cons || []) {
      const od = outById[c.out], x = od ? od.get(run) : null;
      if (!fin(x)) { unknownC = true; limiting.push(`${od ? od.label : c.out}: unknown`); continue; }
      if (c.op === '<=' ? x > c.value : x < c.value) limiting.push(`${od.label} ${c.op} ${show(od, c.value)}`);
    }
    const failedSafety = rq.rows.filter(r => r.safety && r.status === 'fail').map(r => `${r.id} ${r.name}`);
    const status = invalid.length ? 'invalid' : limiting.some(l => !/unknown$/.test(l)) ? 'infeasible' : unknownC ? 'unknown' : 'feasible';
    return { set, val, status, limiting, failedSafety, invalid, notes, extrapolated: extrap, lowFidelity: low, reqOverall: rq.overall, reqCount: rq.count, conflicts: run.res.conflicts.length };
  }

  /** Evenly spaced values. @param {number} a @param {number} b @param {number} n */
  const lin = (a, b, n) => Array.from({ length: Math.max(2, n) }, (_, i) => a + (b - a) * i / (Math.max(2, n) - 1));

  /**
   * The list of assignments a study needs (so the UI can evaluate them in chunks).
   * @param {import('../types').TradeDef} def
   */
  function plan(def) {
    const [a, b] = def.vars;
    if (def.type === 'sweep') return lin(a.min, a.max, a.n).map(x => [{ id: a.id, x }]);
    if (def.type === 'map') return lin(b.min, b.max, b.n).flatMap(y => lin(a.min, a.max, a.n).map(x => [{ id: a.id, x }, { id: b.id, x: y }]));
    if (def.type === 'tornado') return def.vars.flatMap(k => [[{ id: k.id, x: k.min }], [{ id: k.id, x: k.max }]]);
    return [];
  }

  /**
   * Run a whole study synchronously (tests, small studies).
   * @param {DesignStateV3} base @param {import('../types').TradeDef} def
   */
  function run(base, def) {
    const bRun = Engine.run(base);
    const outs = [...new Set([...def.outputs, ...def.constraints.map(c => c.out), ...def.objectives.map(o => o.out)])];
    const pts = plan(def).map(set => point(base, bRun.res.val, set, outs, def.constraints));
    const baseline = point(base, bRun.res.val, [], outs, def.constraints);
    return { def, points: pts, baseline, outs };
  }

  /**
   * Tornado ranking from evaluated low/high points (plan order).
   * @param {import('../types').TradeDef} def @param {any[]} pts @param {any} baseline @param {string} out
   */
  function tornado(def, pts, baseline, out) {
    const b = baseline.val[out];
    const rows = def.vars.map((k, i) => {
      const lo = pts[2 * i] ? pts[2 * i].val[out] : null, hi = pts[2 * i + 1] ? pts[2 * i + 1].val[out] : null;
      const dl = fin(lo) && fin(b) ? lo - b : null, dh = fin(hi) && fin(b) ? hi - b : null;
      const span = fin(dl) && fin(dh) ? Math.abs(dh - dl) : fin(dl) ? Math.abs(dl) : fin(dh) ? Math.abs(dh) : null;
      return { id: k.id, label: varById[k.id] ? varById[k.id].label : k.id, min: k.min, max: k.max, lo, hi, dl, dh, span, flags: [...(pts[2 * i] ? pts[2 * i].invalid : []), ...(pts[2 * i + 1] ? pts[2 * i + 1].invalid : [])] };
    });
    return rows.sort((x, y) => (y.span || 0) - (x.span || 0));
  }

  /**
   * Non-dominated feasible points for two objectives.
   * @param {any[]} pts @param {{ out: string, sense: 'max' | 'min' }} A @param {{ out: string, sense: 'max' | 'min' }} B
   */
  function pareto(pts, A, B) {
    const sA = A.sense === 'max' ? 1 : -1, sB = B.sense === 'max' ? 1 : -1;
    const ok = pts.filter(p => p.status === 'feasible' && fin(p.val[A.out]) && fin(p.val[B.out]));
    return ok.filter(p => !ok.some(q => q !== p && sA * q.val[A.out] >= sA * p.val[A.out] && sB * q.val[B.out] >= sB * p.val[B.out] && (sA * q.val[A.out] > sA * p.val[A.out] || sB * q.val[B.out] > sB * p.val[B.out])));
  }

  /** CSV of evaluated points (SI values). @param {any[]} pts @param {string[]} outs */
  function csv(pts, outs) {
    /** @type {string[]} */
    const vars = pts.length ? pts[0].set.map((/** @type {any} */ a) => a.id) : [];
    const q = (/** @type {string} */ s) => `"${String(s).replace(/"/g, '""')}"`;
    const head = [...vars.map(v => `${v} (SI)`), ...outs.map(o => `${o} (SI)`), 'status', 'limiting', 'failed safety requirements', 'invalid', 'extrapolated', 'low-fidelity outputs', 'notes', 'requirements overall'];
    const lines = pts.map(p => [...p.set.map((/** @type {any} */ a) => a.x), ...outs.map(o => (fin(p.val[o]) ? p.val[o] : '')), p.status, q(p.limiting.join('; ')), q(p.failedSafety.join('; ')), q(p.invalid.join('; ')), q(p.extrapolated.join('; ')), q(Object.keys(p.lowFidelity).join(' ')), q(p.notes.join(' ')), p.reqOverall].join(','));
    return [head.join(','), ...lines].join('\n');
  }

  /** Starting study around the baseline: wing area ±40 %, constrained by the stall and speed requirements.
   * @param {Values} [v] @param {string} [id] @returns {import('../types').TradeDef} */
  function defaultDef(v, id) {
    const S = v && fin(v.S_ref) ? v.S_ref : 0.06;
    /** @type {import('../types').TradeDef['constraints']} */
    const cons = [];
    if (v && fin(v.Vs_req)) cons.push({ out: 'Vs', op: '<=', value: v.Vs_req });
    if (v && fin(v.V_tgt)) cons.push({ out: 'V_max_level', op: '>=', value: v.V_tgt });
    return { id: id || 'td1', name: 'Wing area sweep', type: 'sweep', vars: [{ id: 'S_ref', min: S * 0.6, max: S * 1.4, n: 11 }, { id: 'C_Ah', min: 3, max: 5, n: 5 }],
      outputs: ['V_max_level', 'Vs', 'E_margin', 'SM', 'MS_struct'], objectives: [{ out: 'V_max_level', sense: 'max' }, { out: 'Vs', sense: 'min' }], constraints: cons };
  }

  return { VARIABLES, OUTPUTS, VALIDITY, GEOMETRY, varById, outById, point, plan, run, tornado, pareto, csv, defaultDef, lin };
})();
if (typeof module === 'object' && module.exports) module.exports = TradeCalc;
