// @ts-check
'use strict';
/* Ties the saved design state to the calculations:
 *   validated inputs → geometry pass → weight & balance → analysis mass → full solve → confidence.
 * This is the single entry point every view uses, so all modules see one consistent design. */
var Engine = (function () {
  /** @typedef {import('./types').DesignStateV3} DesignStateV3 */
  /** @typedef {import('./types').ExtraValue} ExtraValue */
  /** @typedef {import('./types').MassProps} MassProps */
  /** @typedef {import('./types').Configurations} Configurations */
  /** @typedef {import('./types').Failure} Failure */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {import('./types').ModelApi} */
  const Model = req ? require('./model.js') : g.Model;
  /** @type {typeof import('./solver.js')} */
  const Solver = req ? require('./solver.js') : g.Solver;
  /** @type {typeof import('./cg.js')} */
  const CG = req ? require('./cg.js') : g.CG;
  /** @type {typeof import('./provenance.js')} */
  const Prov = req ? require('./provenance.js') : g.Provenance;
  /** @type {typeof import('./validation.js')} */
  const Validation = req ? require('./validation.js') : g.Validation;
  /** @type {typeof import('./calc/flight.js')} */
  const Flight = req ? require('./calc/flight.js') : g.FlightCalc;
  /** @type {typeof import('./calc/mission.js')} */
  const Mission = req ? require('./calc/mission.js') : g.MissionCalc;
  /** @type {typeof import('./packaging.js')} */
  const Pack = req ? require('./packaging.js') : g.Packaging;
  /** @type {typeof import('./calc/trim.js')} */
  const Trim = req ? require('./calc/trim.js') : g.TrimCalc;
  /** @type {typeof import('./planform.js')} */
  const Plan = req ? require('./planform.js') : g.Planform;
  /** @type {typeof import('./calc/sections.js')} */
  const Sections = req ? require('./calc/sections.js') : g.SectionCalc;
  /** @type {typeof import('./calc/structures.js')} */
  const Struct = req ? require('./calc/structures.js') : g.StructCalc;

  /**
   * Conceptual structural analysis; its headline values are added to the solve as engine values with the confidence
   * of the weakest of the structural inputs and the structure definition's own status.
   * @param {DesignStateV3} state @param {import('./types').SolveResult} res @param {Record<string, import('./types').ConfidenceSummary>} conf @param {MassProps} mp
   */
  function structureResults(state, res, conf, mp) {
    const v = res.val;
    const ap = Sections.stations(state, v);
    const pick = (/** @type {(c: import('./types').Component) => boolean} */ fn) => {
      const it = mp.items.filter(x => fn(x.c)).sort((a, b) => b.mass - a.mass)[0];
      return it ? { m: it.mass } : null;
    };
    const r = Struct.analyse({
      sd: state.structure, v, stations: ap ? ap.stations : null, lib: state.airfoils,
      edf: pick(c => c.cat === 'Propulsion' && !/ring|lip/i.test(c.name)), batt: pick(c => c.cat === 'Battery'),
    });
    if (!r.ok) {
      for (const k of Model.STRUCT_IDS) if (!res.fail[k]) res.fail[k] = { status: 'error', code: 'E_STRUCT_INPUTS', message: 'Structural analysis needs: ' + r.needs.join(', ') + '.', suggestion: 'Complete the inputs on the Structures page.' };
      return r;
    }
    /** @type {number | null} */ let rank = Prov.status(state.structure.status).rank;
    const low = new Set(['structures: conceptual beam model']);
    for (const k of ['W', 'n_design', 'V_D', 'FS_ult', 'rho']) {
      const c = conf[k]; if (!c) continue;
      c.lowFidelity.forEach(x => low.add(x));
      if (c.rank !== null && (rank === null || c.rank < rank)) rank = c.rank;
    }
    rank = rank === null ? 1 : Math.min(rank, 1); // conceptual model: never above "estimated"
    for (const [k, x] of Object.entries(r.values)) {
      if (typeof x === 'number' && isFinite(x)) {
        res.val[k] = x;
        res.src[k] = { type: 'engine', note: 'structural analysis (conceptual)' };
        conf[k] = { rank, weakest: [], lowFidelity: [...low] };
      } else if (!res.fail[k]) {
        res.fail[k] = { status: 'error', code: 'E_STRUCT_UNKNOWN', message: 'Not computable with the current structural data (material properties or elevon geometry missing).', suggestion: 'See the Structures page.' };
      }
    }
    return r;
  }

  /** Planform quantities the multi-panel definition determines; plain inputs for these are set aside while it is active. */
  /** Catapult-launch inputs, unused when the take-off mode is vertical. */
  const LAUNCH_IDS = ['kL', 'V_cat_max', 'a_cat', 'G_launch'];
  const PLAN_IDS = ['b', 'c_r', 'c_t', 'taper', 'sweep_LE', 'sweep_c4', 'x_apex', 'theta_w', 'S_w', 'S_cb', 'S_ref', 'AR', 'AR_w', 'MAC', 'y_MAC', 'x_LE_MAC'];

  /**
   * Multi-panel planform → engine values. Exact panel integrals replace the single-trapezoid formulas (G2, G6–G8, G10),
   * which are then shown only as comparisons. Λ_LE is the equivalent root-LE-to-tip-LE sweep; Λ_c/4 is area-weighted.
   * @param {DesignStateV3} state
   */
  function planformExtra(state) {
    const pf = state.planform;
    /** @type {Record<string, ExtraValue>} */
    const extra = {};
    if (!pf || !pf.enabled) return { active: false, errors: [], extra, geo: null, overridden: [] };
    const errors = Plan.validate(pf.stations);
    if (errors.length) return { active: false, errors, extra, geo: null, overridden: [] };
    const geo = Plan.geometry(pf.stations);
    const note = 'multi-panel planform';
    /** @param {number} x @param {boolean} [sup] @returns {ExtraValue} */
    const e = (x, sup) => ({ value: x, type: 'engine', note, supersedes: !!sup });
    const c4 = geo.panels.reduce((a, p) => a + p.area * p.sweepC4, 0) / geo.S;
    Object.assign(extra, {
      b: e(geo.b), c_r: e(geo.cRoot), c_t: e(geo.cTip), x_apex: e(geo.xApex), theta_w: e(geo.washout), sweep_LE: e(geo.sweepEq),
      S_ref: e(geo.S), S_cb: e(geo.bodyArea), S_w: e(geo.S - geo.bodyArea, true),
      MAC: e(geo.MAC, true), y_MAC: e(geo.yMAC, true), x_LE_MAC: e(geo.xLEMAC, true), sweep_c4: e(c4, true),
    });
    const overridden = PLAN_IDS.filter(id => state.inputs[id] && typeof state.inputs[id].value === 'number');
    return { active: true, errors, extra, geo, overridden };
  }

  /** Inputs that mission/flight results depend on (for confidence inheritance). */
  const MISSION_DEPS = ['W', 'S_ref', 'CD0', 'K', 'rho', 'CLmax', ...Model.THR, 'E_use', 'f_reserve', 'V_tgt', 'V_pack_full', 'V_pack_end', 'I_lim_burst', 't_burst'];

  /**
   * Flight-engine and mission results added to the solve as read-only engine values, with confidence
   * inherited from the weakest dependency.
   * @param {DesignStateV3} state @param {import('./types').SolveResult} res @param {Record<string, import('./types').ConfidenceSummary>} conf
   */
  function missionResults(state, res, conf) {
    const v = res.val;
    const lf = Flight.levelFlight(v);
    const mis = Mission.compute(v, state.mission.segments);
    /** @type {Record<string, number | null>} */
    const out = {
      V_max_level: lf.ok ? lf.vmax : null,
      V_min_level: lf.ok ? lf.vminLevel : null,
      V_best_end: mis.best ? mis.best.endurance.V : null,
      V_best_range: mis.best ? mis.best.range.V : null,
      E_mission: mis.totals.Emission, E_reserve: mis.totals.Ereserve, E_margin: mis.totals.margin,
      t_mission_seg: mis.totals.duration, d_mission: mis.totals.distance,
      P_mission_avg: mis.totals.Pavg, P_mission_peak: mis.totals.Ppeak,
      t_endurance: mis.totals.endurance, range_est: mis.totals.range,
    };
    /** @type {number | null} */ let rank = null;
    const weakest = new Set(), low = new Set();
    for (const k of MISSION_DEPS) {
      const c = conf[k];
      if (!c) continue;
      c.lowFidelity.forEach(x => low.add(x));
      if (c.rank === null) continue;
      if (rank === null || c.rank < rank) { rank = c.rank; weakest.clear(); }
      if (c.rank === rank) c.weakest.forEach(x => weakest.add(x));
    }
    for (const [k, x] of Object.entries(out)) {
      if (typeof x === 'number' && isFinite(x)) {
        res.val[k] = x;
        res.src[k] = { type: 'engine', note: k.startsWith('V_') && k.endsWith('level') ? 'flight engine' : 'mission integration' };
        conf[k] = { rank, weakest: [...weakest], lowFidelity: [...low] };
      } else if (k === 'V_max_level' && lf.ok && lf.message) {
        res.fail[k] = { status: 'error', code: 'E_NO_LEVEL_FLIGHT', message: lf.message, suggestion: 'Check drag, shaft power and nozzle; see the Mission & performance tab.' };
      } else if (!res.fail[k] && mis.needs.length) {
        res.fail[k] = { status: 'error', code: 'E_MISSION_INPUTS', message: 'Mission result needs: ' + mis.needs.join('; ') + '.', suggestion: 'Complete the inputs in Electrical & battery and the segment table.' };
      }
    }
    return { level: lf, mission: mis };
  }

  /** @param {MassProps} mp @param {Configurations} [cfg] @returns {Record<string, ExtraValue>} */
  function layoutExtra(mp, cfg) {
    /** @type {Record<string, ExtraValue>} */
    const e = {
      m_layout: { value: mp.m, note: 'mass table' },
      m_batt: { value: mp.mBatt, note: 'mass table' },
      m_prop: { value: mp.mProp, note: 'mass table' },
    };
    if (mp.complete) {
      /** @param {number | undefined} x @returns {ExtraValue} */
      const ev = x => ({ value: typeof x === 'number' ? x : NaN });
      Object.assign(e, {
        x_cg: ev(mp.x), y_cg: ev(mp.y), z_cg: ev(mp.z),
        Ixx: ev(mp.Ixx), Iyy: ev(mp.Iyy), Izz: ev(mp.Izz), Ixz: ev(mp.Ixz),
      });
      if (typeof mp.zThrust === 'number' && isFinite(mp.zThrust)) e.z_thrust = { value: mp.zThrust };
    }
    if (mp.env) {
      Object.assign(e, { l_body_lay: { value: mp.env.l }, w_body_lay: { value: mp.env.w }, h_body_lay: { value: mp.env.h } });
    }
    if (cfg && cfg.points.length) {
      const xs = cfg.points.map(p => p.x), ms = cfg.points.map(p => p.m);
      Object.assign(e, {
        x_env_fwd: { value: Math.min(...xs) }, x_env_aft: { value: Math.max(...xs) },
        m_env_min: { value: Math.min(...ms) }, m_env_max: { value: Math.max(...ms) },
        y_env_max: { value: Math.max(...cfg.points.map(p => Math.abs(p.y))) },
      });
    }
    return e;
  }

  /** Inputs that pass validation, and the reasons for the ones that do not. @param {DesignStateV3} state */
  function validInputs(state) {
    /** @type {Record<string, import('./types').InputRecord>} */
    const ok = {};
    /** @type {Record<string, Failure>} */
    const invalid = {};
    for (const [id, r] of Object.entries(state.inputs)) {
      const d = Model.byId[id];
      if (!d) continue;
      const f = Validation.input(id, r.value, d.dim, d.name);
      if (f) invalid[id] = f; else ok[id] = r;
    }
    return { ok, invalid };
  }

  /**
   * @param {DesignStateV3} state @param {string} [caseId]
   * @returns {import('./types').EngineRun}
   */
  function run(state, caseId) {
    const cid = caseId || state.activeCase;
    const pr = state.propulsion || { thrustData: null, useData: false };
    Model.CTX.thrustData = pr.useData && pr.thrustData && pr.thrustData.points.length >= 2 ? pr.thrustData : null;
    const { ok, invalid } = validInputs(state);
    const plan = planformExtra(state);
    // Vertical (tail-sitter) take-off: catapult inputs do not apply and are set aside (kept in the file).
    const vto = (state.analysis.launchMode || 'catapult') === 'vtol';
    if (vto) for (const id of LAUNCH_IDS) delete ok[id];
    if (plan.active) for (const id of PLAN_IDS) delete ok[id];
    const plain = Prov.values(ok);
    const preExtra = Object.assign({}, plan.extra, vto ? { vto_on: { value: 1, type: 'engine', note: 'vertical take-off' } } : {});
    const pre = Solver.solve(Model, plain, preExtra);
    const mp = CG.massProps(state.components, cid, pre.val, state.layout.clearance);
    const cfg = CG.configurations(state.components, cid, pre.val, state.cases.find(c => c.id === cid) || {});
    const extra = Object.assign(layoutExtra(mp, cfg), plan.extra);
    const body = state.packaging && state.packaging.body;
    if (body && body.stations.length >= 2) {
      const st = body.stations;
      extra.body_l = { value: st[st.length - 1].x, note: 'centre-body envelope' };
      extra.body_w = { value: Math.max(...st.map(x => x.w)), note: 'centre-body envelope' };
      extra.body_h = { value: Math.max(...st.map(x => x.h)), note: 'centre-body envelope' };
    }
    const pack = Pack.check(state.components, cid, c => CG.position(c, pre.val), body || null);
    extra.pack_errors = { value: pack.errors, type: 'engine', note: 'envelope check' };
    extra.pack_warnings = { value: pack.warnings, type: 'engine', note: 'envelope check' };
    extra.pack_unchecked = { value: pack.unchecked.length, type: 'engine', note: 'envelope check' };
    /** @type {Record<string, number | null>} */
    const extraRank = {};
    for (const k of Object.keys(extra)) extraRank[k] = mp.rank;
    const planRank = state.planform ? Prov.status(state.planform.status).rank : null;
    for (const k of Object.keys(plan.extra)) extraRank[k] = planRank;

    // Analysis mass: one explicit value used by performance, stall, launch and loads.
    const cname = (state.cases.find(c => c.id === cid) || { name: cid }).name;
    if (state.analysis.massBasis === 'configuration' || state.analysis.massBasis === 'configurationGrowth') {
      const growth = state.analysis.massBasis === 'configurationGrowth';
      const fg = ok.f_growth ? ok.f_growth.value : null;
      if (!mp.missingMass.length && mp.m > 0 && (!growth || fg !== null)) {
        extra.m = { value: mp.m * (growth ? 1 + /** @type {number} */ (fg) : 1), type: 'engine', note: growth ? `active configuration mass + ${(/** @type {number} */ (fg) * 100).toFixed(0)} % growth (${cname})` : `active configuration mass (${cname})` };
        extraRank.m = mp.rank;
      }
    } else if (typeof plain.m_mtow === 'number') {
      extra.m = { value: plain.m_mtow, type: 'engine', note: 'MTOW requirement (mass basis)' };
      extraRank.m = ok.m_mtow ? Prov.status(ok.m_mtow.status).rank : 0;
    }
    if (vto) extra.vto_on = { value: 1, type: 'engine', note: 'vertical take-off (tail-sitter)' };
    if (state.analysis.npBodyCorrection) extra.np_body_on = { value: 1, type: 'engine', note: 'legacy body correction enabled' };

    const res = Solver.solve(Model, plain, extra);
    if (state.analysis.massBasis !== 'mtow' && res.val.m === undefined) {
      res.fail.m = {
        status: 'error', code: 'E_CONFIG_MASS_INCOMPLETE',
        message: mp.missingMass.length ? `Mass basis is "active configuration" but ${mp.missingMass.length} item(s) have no mass.` : 'Mass basis includes growth but the growth allowance f_growth is not set.',
        suggestion: 'Enter every mass in the Mass & Packaging table (0 if not fitted), or switch the mass basis to MTOW.',
      };
    }
    const conf = Prov.confidence(Model, res, ok, extraRank);
    const perf = missionResults(state, res, conf);
    const trim = Trim.conditions(res.val, perf.mission.rows, vto);
    const structure = structureResults(state, res, conf, mp);
    return { res, mp, cfg, extra, conf, invalid, level: perf.level, mission: perf.mission, packaging: pack, trim, planform: plan, structure };
  }

  /** Every user-defined loading case, for the CG envelope. @param {DesignStateV3} state */
  function cases(state) {
    return state.cases.map(c => {
      const r = run(state, c.id);
      return { c, mp: r.mp, cfg: r.cfg, SM: r.res.val.SM, xcg_pct: r.res.val.xcg_pct };
    });
  }

  return { run, cases, layoutExtra, validInputs, planformExtra, PLAN_IDS };
})();
if (typeof module === 'object' && module.exports) module.exports = Engine;
