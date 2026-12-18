// @ts-check
'use strict';
/* Coupled EDF – motor – ESC – battery operating point (installed, electrically limited).
 *
 * At flight speed V and fan tip speed u_a (λ = V/u_a):
 *   T_chart = ½·K_F(λ)·ρ·FSA·u_a²,  P_shaft = ½·K_P(λ)·ρ·FSA·u_a³        (Schübeler chart, uninstalled)
 *   T_installed = k_inst·T_chart     k_inst = k_inlet·k_duct·k_leak·k_fan·k_noz   (low-order thrust factors)
 *   P_elec = P_shaft/(η_m·η_ESC) + P_aux;   I from P_elec = V_oc·I − I²·R (Battery.current);   V_load = V_oc − I·R
 *   RPM = 60·u_a/(π·D);  RPM limit = Kv·V_load·η_Kv  (voltage sag lowers the attainable RPM)
 * Feasible when: P_shaft ≤ P_max (motor), P_elec deliverable (≤ V_oc²/4R), I ≤ I_lim (battery / ESC),
 * RPM ≤ Kv·V_load·η_Kv, V_load ≥ V_min. Every constraint tightens as u_a rises, so the feasible tip speeds form
 * [0, u*]: full throttle is u*, found by bisection, and the constraint violated just above u* is the limiting component.
 * If imported thrust-vs-airspeed data is enabled, full-throttle thrust comes from the data (labelled), while
 * electrical quantities are still estimated from the fan model at that thrust (labelled "model"). */
var Propulsion = (function () {
  /** @typedef {import('./types').ThrustState} ThrustState */
  /** @typedef {import('./types').PropPoint} PropPoint */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('./edf.js')} */
  const EDF = req ? require('./edf.js') : g.EDF;
  /** @type {typeof import('./battery.js')} */
  const Battery = req ? require('./battery.js') : g.Battery;
  /** @type {typeof import('./tolerances.js')} */
  const Tol = req ? require('./tolerances.js') : g.Tolerances;

  /** Human-readable names of the limiting components. */
  const LIMIT_LABEL = Object.freeze({
    power: 'motor shaft-power limit',
    rpm: 'RPM limit (Kv × loaded voltage)',
    current: 'current limit',
    battpower: 'battery maximum deliverable power (V_oc²/4R)',
    voltage: 'minimum loaded-voltage floor',
    data: 'imported thrust data',
  });

  /**
   * Evaluate the coupled system at one tip speed.
   * @param {ThrustState} s @param {number} V @param {number} ua
   * @returns {PropPoint}
   */
  function at(s, V, ua) {
    const lam = ua > 0 ? V / ua : Infinity;
    const c = ua > 0 ? EDF.coeffs(lam, s.A) : { KF: 0, KP: 0, eta: 0, extrapolated: false };
    const Tchart = 0.5 * c.KF * s.rho * s.FSA * ua * ua;
    const P = 0.5 * c.KP * s.rho * s.FSA * ua * ua * ua;
    const T = s.kInst * Tchart;
    const Pelec = P / s.etaDrive + s.Paux;
    const cur = Battery.current(Pelec, s.Voc, s.R);
    const I = cur.ok ? cur.I : NaN;
    const Vload = cur.ok ? cur.V : NaN;
    const rpm = 60 * ua / (Math.PI * s.D);
    const rpmLim = cur.ok ? s.Kv * Vload * s.etaKv : NaN;
    /** @type {PropPoint['violates']} */
    let violates = null;
    if (P > s.Pmax * (1 + 1e-12)) violates = 'power';
    else if (!cur.ok) violates = 'battpower';
    else if (I > s.Ilim * (1 + 1e-12)) violates = 'current';
    else if (Vload < s.Vmin) violates = 'voltage';
    else if (rpm > rpmLim * (1 + 1e-12)) violates = 'rpm';
    return {
      ua, lam, KF: c.KF, KP: c.KP, T, Tchart, P, Pelec, I, Vload, rpm, rpmLim,
      eta: P > 0 ? T * V / P : 0, extrapolated: c.extrapolated,
      violates, limitedBy: null, source: 'model', feasible: violates === null,
    };
  }

  /** Largest feasible tip speed at speed V. @param {ThrustState} s @param {number} V */
  function maxTip(s, V) {
    let lo = 0, hi = 5000;
    if (at(s, V, hi).feasible) return { ua: hi, limit: null };
    for (let k = 0; k < 200 && hi - lo > Tol.T.TIP_SPEED_ABS; k++) {
      const mid = 0.5 * (lo + hi);
      if (at(s, V, mid).feasible) lo = mid; else hi = mid;
    }
    return { ua: lo, limit: at(s, V, hi).violates };
  }

  /** Imported full-throttle thrust at V (linear; extrapolation flagged). @param {ThrustState} s @param {number} V */
  function dataThrust(s, V) {
    const d = /** @type {NonNullable<ThrustState['data']>} */ (s.data);
    const pts = d.points;
    const lo = pts[0][0], hi = pts[pts.length - 1][0];
    const T = EDF.interp(pts.map(p => /** @type {[number, number]} */ ([p[0], p[1]])), V);
    return { T: Math.max(0, T * (d.installed ? 1 : s.kInst)), extrapolated: V < lo - 1e-9 || V > hi + 1e-9 };
  }

  /**
   * Full-throttle (maximum available) installed thrust at speed V, subject to every limit.
   * @param {ThrustState} s @param {number} V @returns {PropPoint}
   */
  function full(s, V) {
    const m = maxTip(s, V);
    const p = at(s, V, m.ua);
    p.limitedBy = m.limit;
    if (s.data && s.data.points.length >= 2) {
      const d = dataThrust(s, V);
      const est = forThrust(Object.assign({}, s, { data: null }), V, Math.min(d.T, p.T));
      const base = est || p;
      return Object.assign({}, base, {
        T: d.T, source: /** @type {'data'} */ ('data'), limitedBy: /** @type {'data'} */ ('data'),
        extrapolated: d.extrapolated, dataExceedsModel: d.T > p.T * (1 + 1e-6),
      });
    }
    return p;
  }

  /**
   * Part-throttle point giving exactly installed thrust T at speed V. null if T exceeds the available thrust
   * (the caller reports the limiting component from full()).
   * @param {ThrustState} s @param {number} V @param {number} T @returns {PropPoint | null}
   */
  function forThrust(s, V, T) {
    const f = full(Object.assign({}, s, { data: null }), V);
    if (T > f.T * (1 + 1e-9)) return null;
    if (T <= 0) return at(s, V, 0);
    let lo = 0, hi = f.ua;
    for (let k = 0; k < 200 && hi - lo > Tol.T.TIP_SPEED_ABS; k++) {
      const mid = 0.5 * (lo + hi);
      if (at(s, V, mid).T > T) hi = mid; else lo = mid;
    }
    const p = at(s, V, 0.5 * (lo + hi));
    p.limitedBy = null;
    return p;
  }

  return { LIMIT_LABEL, at, maxTip, full, forThrust, dataThrust };
})();
if (typeof module === 'object' && module.exports) module.exports = Propulsion;
