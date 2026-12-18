// @ts-check
'use strict';
/* Shared flight-condition engine: the single source of speed-dependent results.
 *
 * evaluate(v, condition) returns everything known at one condition (speed, altitude/atmosphere, mass,
 * flight-path angle, acceleration, load factor, CG). Drag and power charts, mission segments, the trim map
 * and the verification dashboard all call this, so no view recalculates a flight condition on its own.
 *
 *   q = ½ρV², CL = n·W·cosγ/(qS), CD = CD₀ + K·CL² + CD_wave, D = qS·CD, P_aero = D·V
 *   T_req = D + W·sinγ + m·a
 *   T_avail = fan chart thrust at the shaft-power/RPM limits (installation losses and electrical limits: Phase 2)
 *   Part throttle: tip speed where fan thrust = T_req; P_shaft from the power figure at that tip speed
 *   P_elec,prop = P_shaft/(η_m·η_ESC);  P_elec = P_elec,prop + P_aux
 *   ROC = (T_avail − D)·V/W,  γ_max = asin((T_avail − D)/W)
 */
var FlightCalc = (function () {
  /** @typedef {import('../types').Values} Values */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('../aero.js')} */
  const A = req ? require('../aero.js') : g.Aero;
  /** @type {typeof import('../propulsion.js')} */
  const Prop = req ? require('../propulsion.js') : g.Propulsion;
  /** @type {import('../types').ModelApi} */
  const Model = req ? require('../model.js') : g.Model;

  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);
  /** Model-validity limit on Mach (subsonic relations). */
  const MACH_LIMIT = A.MACH_LIMIT;

  /**
   * @typedef {{
   *   V: number, h?: number, dT?: number, m?: number, gamma?: number, accel?: number, n?: number, xcg?: number,
   *   throttle?: 'required' | 'max', Voc?: number, burst?: boolean, noPropulsion?: boolean,
   * }} Condition
   * @typedef {{ code: string, text: string, level: 'info' | 'warn' | 'error' }} Flag
   */

  /** Inputs required for any evaluation. */
  const NEEDS = ['W', 'S_ref', 'CD0', 'K', 'tc', 'sweep_c2', 'rho', 'a'];

  /** @param {Values} v */
  function missing(v) { return NEEDS.filter(k => !fin(v[k])); }

  /**
   * Evaluate one flight condition. Never returns NaN silently: anything that cannot be computed is null
   * and the reason is in `flags`.
   * @param {Values} v solved design values @param {Condition} c
   */
  function evaluate(v, c) {
    /** @type {Flag[]} */
    const flags = [];
    const V = c.V;
    const atm = fin(c.h) ? A.isa(/** @type {number} */ (c.h), fin(c.dT) ? /** @type {number} */ (c.dT) : (fin(v.dT) ? v.dT : 0)) : { rho: v.rho, a: v.a, mu: v.mu, T: v.T_amb };
    const m = fin(c.m) ? /** @type {number} */ (c.m) : v.W / A.G;
    const W = m * A.G;
    const gamma = c.gamma || 0, accel = c.accel || 0, n = c.n || 1;
    const ds = { rho: atm.rho, W: W * Math.cos(gamma), S: v.S_ref, a: atm.a, tc: v.tc, sweepC2: v.sweep_c2, K: v.K, CD0: v.CD0 };
    const d = A.dragAt(ds, V, n);
    const Re = fin(v.MAC) && fin(atm.mu) ? atm.rho * V * v.MAC / atm.mu : null;
    const belowStall = fin(v.CLmax) ? d.CL > v.CLmax : false;
    if (belowStall) flags.push({ code: 'BELOW_STALL', text: `CL ${d.CL.toFixed(2)} exceeds CL_max ${v.CLmax.toFixed(2)}: below stall speed.`, level: 'error' });
    if (!fin(v.CLmax)) flags.push({ code: 'STALL_UNKNOWN', text: 'CL_max unknown: stall margin not checked.', level: 'warn' });
    const machInvalid = d.M >= MACH_LIMIT;
    if (machInvalid) flags.push({ code: 'MACH_RANGE', text: `M ${d.M.toFixed(2)} is outside the subsonic models (M < ${MACH_LIMIT}).`, level: 'error' });
    if (d.CDw > 0) flags.push({ code: 'WAVE_DRAG', text: 'Above M_crit: wave drag included (Lock 4th-power estimate).', level: 'warn' });
    if (fin(v.q_D) && d.q > v.q_D * (1 + 1e-9)) flags.push({ code: 'Q_ABOVE_VD', text: `q ${Math.round(d.q)} Pa exceeds the design-dive q_D ${Math.round(v.q_D)} Pa.`, level: 'error' });

    const Treq = d.D + W * Math.sin(gamma) + m * accel;
    const hasThr = !c.noPropulsion && Model.THR.every(k => fin(v[k]));
    let ilimBy = '';
    /** @type {number | null} */ let Tavail = null;
    /** @type {import('../types').PropPoint | null} */ let full = null;
    /** @type {import('../types').PropPoint | null} */ let part = null;
    if (hasThr) {
      const ts = Object.assign(Model.thr(v), { rho: atm.rho });
      if (fin(c.Voc)) ts.Voc = /** @type {number} */ (c.Voc);
      if (c.burst && fin(v.I_lim_burst)) { ts.Ilim = v.I_lim_burst; ts.IlimBy = 'burst rating'; }
      full = Prop.full(ts, V);
      ilimBy = ts.IlimBy;
      Tavail = full.T;
      if (full.extrapolated) flags.push({ code: full.source === 'data' ? 'DATA_EXTRAPOLATED' : 'FAN_EXTRAPOLATED', text: full.source === 'data' ? 'Speed outside the imported thrust data: extrapolated.' : `Fan chart extrapolated (λ = ${full.lam.toFixed(2)} beyond digitised data).`, level: 'warn' });
      if (full.dataExceedsModel) flags.push({ code: 'DATA_ABOVE_MODEL', text: 'Imported thrust exceeds what the electrical model says is attainable: check the data or the battery/ESC limits.', level: 'warn' });
      if (c.throttle === 'max') part = full;
      else {
        part = Prop.forThrust(ts, V, Treq);
        if (!part) flags.push({ code: 'THRUST_SHORT', text: `Thrust required ${Treq.toFixed(1)} N exceeds available ${full.T.toFixed(1)} N (limited by ${limitLabel(full, ts.IlimBy)}).`, level: 'error' });
      }
    } else if (!c.noPropulsion) flags.push({ code: 'NO_PROPULSION', text: 'Propulsion or battery model incomplete: thrust, current and power not evaluated.', level: 'warn' });

    const eta = fin(v.eta_m) && fin(v.eta_esc) ? v.eta_m * v.eta_esc : null;
    const aux = auxPower(v);
    const PshaftReq = part ? part.P : null;
    const PelecProp = PshaftReq !== null && eta !== null ? PshaftReq / eta : null;
    const Pelec = part ? part.Pelec : null;
    const excessT = Tavail !== null ? Tavail - d.D : null;

    // Static margin and trim at this CG (low-order stability model: see model fidelity labels).
    const xcg = fin(c.xcg) ? /** @type {number} */ (c.xcg) : v.x_cg;
    /** @type {number | null} */ let SM = null, dTrim = null;
    if (fin(xcg) && fin(v.x_np) && fin(v.MAC)) {
      SM = (v.x_np - xcg) / v.MAC;
      if (fin(v.Cm0_w) && fin(v.CL_de) && fin(v.x_e)) {
        const CmD = -v.CL_de * (v.x_e - xcg) / v.MAC;
        dTrim = (SM * d.CL - v.Cm0_w) / CmD;
      }
    }

    return {
      V, h: fin(c.h) ? c.h : v.h, rho: atm.rho, a: atm.a, m, W, q: d.q, M: d.M, Re,
      CL: d.CL, CD: d.CD, CDi: d.CDi, CDw: d.CDw, D0: d.D0, Di: d.Di, Dw: d.Dw, D: d.D, LD: d.CL / d.CD,
      Paero: d.D * V, Treq, Tavail, excessT,
      excessP: excessT !== null ? excessT * V : null,
      ROC: excessT !== null ? excessT * V / W : null,
      gammaMax: excessT !== null ? Math.asin(Math.max(-1, Math.min(1, excessT / W))) : null,
      thrustMargin: Tavail !== null ? Tavail - Treq : null,
      fanFull: full, fanPart: part,
      PshaftMax: full ? full.P : null, PshaftReq, PelecProp, Pelec, Paux: aux,
      PelecMax: full ? full.Pelec : null, Imax: full ? full.I : null, VloadMax: full ? full.Vload : null,
      I: part ? part.I : null, Vload: part ? part.Vload : null,
      limitedBy: full ? full.limitedBy : null, limitText: full ? limitLabel(full, ilimBy) : null,
      source: full ? full.source : null,
      etaProp: part && part.eta ? part.eta : null,
      SM, deltaTrim: dTrim,
      belowStall, machInvalid, flags,
    };
  }

  /** Name of the component limiting a full-throttle point. @param {import('../types').PropPoint} p @param {string} [ilimBy] */
  function limitLabel(p, ilimBy) {
    if (!p.limitedBy) return 'no limit reached';
    if (p.limitedBy === 'current') return `current limit (${ilimBy || 'battery/ESC'})`;
    return Prop.LIMIT_LABEL[p.limitedBy];
  }

  /** Total auxiliary electrical load (avionics + servos + payload). null if any part is unknown.
   * @param {Values} v */
  function auxPower(v) {
    const ks = ['P_avionics', 'P_servo', 'P_payload'];
    return ks.every(k => fin(v[k])) ? ks.reduce((s, k) => s + v[k], 0) : null;
  }

  /**
   * Level-flight sweep across airspeed (configurable range, altitude, mass, CG).
   * @param {Values} v @param {{ Vmin?: number, Vmax?: number, n?: number, h?: number, m?: number, xcg?: number }} [o]
   */
  function sweep(v, o) {
    const need = missing(v);
    if (need.length) return { ok: /** @type {false} */ (false), needs: need };
    const opt = o || {};
    const Vs = fin(v.Vs) ? v.Vs : null;
    const Vmin = opt.Vmin || (Vs ? Vs * 0.9 : 15);
    const Vmax = opt.Vmax || Math.max(fin(v.V_tgt) ? v.V_tgt : 0, fin(v.V_max) ? v.V_max : 0, 60) * 1.15;
    const N = Math.max(2, opt.n || 120);
    const points = Array.from({ length: N }, (_, i) => evaluate(v, { V: Vmin + (Vmax - Vmin) * i / (N - 1), h: opt.h, m: opt.m, xcg: opt.xcg }));
    return { ok: /** @type {true} */ (true), Vmin, Vmax, points, hasThrust: points.length > 0 && points[0].Tavail !== null };
  }

  /**
   * Level-flight solutions: every T_avail = D intersection, classified, with stall and validity filtering.
   * @param {Values} v @param {{ h?: number, m?: number }} [o]
   */
  function levelFlight(v, o) {
    const need = missing(v).concat(Model.THR.filter(k => !fin(v[k])));
    if (need.length) return { ok: /** @type {false} */ (false), needs: need };
    const opt = o || {};
    const atm = fin(opt.h) ? A.isa(/** @type {number} */ (opt.h), fin(v.dT) ? v.dT : 0) : { rho: v.rho, a: v.a };
    const W = fin(opt.m) ? /** @type {number} */ (opt.m) * A.G : v.W;
    const s = Object.assign(Model.thr(v), { rho: atm.rho, W, S: v.S_ref, a: atm.a, tc: v.tc, sweepC2: v.sweep_c2, K: v.K, CD0: v.CD0 });
    const r = A.levelCrossings(s);
    const Vs = fin(v.CLmax) ? Math.sqrt(2 * W / (atm.rho * v.S_ref * v.CLmax)) : null;
    // Model validity: subsonic aerodynamics only. Intersections above M = MACH_LIMIT are not trusted.
    const Vmach = MACH_LIMIT * atm.a;
    const valid = r.crossings.filter(x => (Vs === null || x.V >= Vs) && x.V <= Vmach);
    const tops = valid.filter(x => x.type === 'max');
    const excessAtMach = A.thrustAt(s, Vmach).T > A.dragAt(s, Vmach).D;
    const beyondValidity = excessAtMach && (r.excessAtTop || r.crossings.some(x => x.type === 'max' && x.V > Vmach));
    const vmax = tops.length && !beyondValidity ? tops[tops.length - 1].V : null;
    // Lowest sustainable speed: stall, or a thrust-limited 'min' crossing above stall, whichever is higher.
    const mins = valid.filter(x => x.type === 'min' && (vmax === null || x.V < vmax));
    const vminThrust = mins.length ? mins[mins.length - 1].V : null;
    let message = null;
    if (beyondValidity) message = `Thrust still exceeds drag at the model-validity limit M = ${MACH_LIMIT} (${Vmach.toFixed(0)} m/s): the level-flight speed limit is outside the valid range of the aerodynamic model, so no V_max is reported. Structural (V_D) and Mach limits govern.`;
    else if (vmax === null) message = 'Sustained level flight is not predicted for this configuration within the analysed range.';
    return {
      ok: /** @type {true} */ (true), crossings: r.crossings, Vs, vmax, vminThrust,
      vminLevel: Vs !== null ? Math.max(Vs, vminThrust || 0) : vminThrust,
      multiple: tops.length > 1, message, range: A.LEVEL_RANGE, Vmach, beyondValidity,
    };
  }

  /**
   * Best-endurance (minimum electrical power) and best-range (minimum electrical energy per metre) speeds for
   * this ELECTRIC aircraft: both include the speed-dependent fan efficiency, not only aerodynamic power.
   * @param {Values} v @param {{ h?: number, m?: number }} [o]
   */
  function bestSpeeds(v, o) {
    const S = sweep(v, Object.assign({ n: 240 }, o || {}));
    if (!S.ok) return { ok: /** @type {false} */ (false), needs: S.needs };
    const ok = S.points.filter(p => p.Pelec !== null && !p.belowStall && !p.machInvalid);
    if (!ok.length) return { ok: /** @type {false} */ (false), needs: ['P_avionics', 'P_servo', 'P_payload', 'eta_m', 'eta_esc', ...Model.THR].filter(k => !fin(v[k])) };
    const endurance = ok.reduce((a, b) => (/** @type {number} */ (b.Pelec) < /** @type {number} */ (a.Pelec) ? b : a));
    const range = ok.reduce((a, b) => (/** @type {number} */ (b.Pelec) / b.V < /** @type {number} */ (a.Pelec) / a.V ? b : a));
    return { ok: /** @type {true} */ (true), endurance, range, atEdge: endurance === ok[0] || range === ok[0] };
  }

  return { NEEDS, MACH_LIMIT, missing, evaluate, auxPower, sweep, levelFlight, bestSpeeds, limitLabel };
})();
if (typeof module === 'object' && module.exports) module.exports = FlightCalc;
