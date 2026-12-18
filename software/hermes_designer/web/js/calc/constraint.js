// @ts-check
'use strict';
/* Constraint diagram (T/W vs W/S). Pure calculation: returns curves and points in SI; the view only draws.
 *
 * Each constraint gives the INSTALLED T/W needed at its flight condition. When the propulsion model is
 * complete, curves are divided by the thrust lapse T(V)/T₀ at that condition so that every curve reads as
 * STATIC-equivalent T/W and can be compared with the aircraft's static T₀/W. Static thrust alone does not
 * determine maximum speed; the lapse at each speed is what links the two. */
var ConstraintCalc = (function () {
  /** @typedef {import('./../types').Values} Values */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('../aero.js')} */
  const A = req ? require('../aero.js') : g.Aero;
  /** @type {import('../types').ModelApi} */
  const Model = req ? require('../model.js') : g.Model;

  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);

  /**
   * @typedef {{ key: string, V: number | null, n?: number, tw: number[], installedAtDesign: number | null, lapse: number | null }} Curve
   * @typedef {{ key: string, ws: number }} Limit
   * @typedef {{
   *   ok: true, ws: number[], xmax: number, staticEquivalent: boolean,
   *   curves: Curve[], limits: Limit[], missing: { key: string, needs: string[] }[],
   *   design: { ws: number, tw: number } | null,
   *   recommended: { ws: number, tw: number } | null,
   *   optimum: { ws: number, tw: number, onChart: boolean } | null,
   *   required: (ws: number) => number,
   *   curveAt: (key: string, ws: number) => number | null,
   * }} ConstraintResult
   */

  /**
   * @param {Values} v solved design values
   * @param {{ extend?: boolean, n?: number }} [opt]
   * @returns {ConstraintResult | { ok: false, needs: string[] }}
   */
  function compute(v, opt) {
    const base = ['rho', 'CD0', 'K', 'q', 'V_tgt'];
    const needs = base.filter(k => !fin(v[k]));
    if (needs.length) return { ok: false, needs };
    const o = opt || {};
    const hasThr = Model.THR.every(k => fin(v[k]));
    const ts = hasThr ? Model.thr(v) : null;
    const T0 = ts ? A.thrustAt(ts, 0).T : NaN;
    /** @param {number} V */
    const lapse = V => (ts ? A.thrustAt(ts, V).T / T0 : 1);
    const CD0e = v.CD0 + (fin(v.CD_wave) ? v.CD_wave : 0);

    let xmax = Math.max(1.6 * (fin(v.WS) ? v.WS : 0), 1.6 * (fin(v.WS_max) ? v.WS_max : 0), 800);
    if (o.extend && fin(v.WS_opt)) xmax = Math.max(xmax, 1.15 * v.WS_opt);
    const N = o.n || 240, xmin = xmax / N;
    const ws = Array.from({ length: N }, (_, i) => xmin + (xmax - xmin) * i / (N - 1));

    /** @type {{ key: string, V: number | null, n?: number, f: (w: number) => number, l: number | null }[]} */
    const defs = [];
    /** @type {{ key: string, needs: string[] }[]} */
    const missing = [];
    const lV = lapse(v.V_tgt);
    defs.push({ key: 'speed', V: v.V_tgt, f: w => A.tw.speed(w, v.q, CD0e, v.K) / lV, l: ts ? lV : null });
    if (fin(v.V_turn) && fin(v.phi_turn)) {
      const qT = 0.5 * v.rho * v.V_turn ** 2, n = 1 / Math.cos(v.phi_turn), lT = lapse(v.V_turn);
      defs.push({ key: 'turn', V: v.V_turn, n, f: w => A.tw.turn(w, qT, v.CD0, v.K, n) / lT, l: ts ? lT : null });
    } else missing.push({ key: 'turn', needs: ['V_turn', 'phi_turn'].filter(k => !fin(v[k])) });
    if (fin(v.ROC_req) && fin(v.V_climb)) {
      const qC = 0.5 * v.rho * v.V_climb ** 2, lC = lapse(v.V_climb);
      defs.push({ key: 'climb', V: v.V_climb, f: w => A.tw.climb(w, qC, v.CD0, v.K, v.ROC_req, v.V_climb) / lC, l: ts ? lC : null });
    } else missing.push({ key: 'climb', needs: ['ROC_req', 'V_climb'].filter(k => !fin(v[k])) });
    if (v.vto_on) {
      if (fin(v.TW_vto)) defs.push({ key: 'vto', V: 0, f: () => v.TW_vto, l: null });
      else missing.push({ key: 'vto', needs: ['TW_vto'] });
    } else if (fin(v.G_launch) && fin(v.kL) && fin(v.CLmax)) {
      const twL = A.tw.launch(v.G_launch, v.kL, v.CD0, v.K, v.CLmax);
      defs.push({ key: 'launch', V: null, f: w => twL / lapse(v.kL * Math.sqrt(2 * w / (v.rho * v.CLmax))), l: null });
    } else missing.push({ key: 'launch', needs: ['G_launch', 'kL', 'CLmax'].filter(k => !fin(v[k])) });

    /** @type {Limit[]} */
    const limits = [];
    if (fin(v.WS_stall)) limits.push({ key: 'stall', ws: v.WS_stall });
    else missing.push({ key: 'stall', needs: ['Vs_req', 'CLmax'].filter(k => !fin(v[k])) });
    if (fin(v.WS_launch)) limits.push({ key: 'cat', ws: v.WS_launch });

    /** Governing (largest) requirement at a wing loading. @param {number} w */
    const required = w => Math.max(...defs.map(d => d.f(w)));

    return {
      ok: true, ws, xmax, staticEquivalent: !!ts,
      curves: defs.map(d => ({ key: d.key, V: d.V, n: d.n, tw: ws.map(d.f), installedAtDesign: fin(v.WS) ? d.f(v.WS) * (d.l || 1) : null, lapse: d.l })),
      limits, missing,
      design: fin(v.WS) && fin(v.TW_static) ? { ws: v.WS, tw: v.TW_static } : null,
      recommended: fin(v.WS_rec) ? { ws: v.WS_rec, tw: required(v.WS_rec) } : null,
      optimum: fin(v.WS_opt) ? { ws: v.WS_opt, tw: defs[0].f(v.WS_opt), onChart: v.WS_opt <= xmax } : null,
      required,
      curveAt: (key, w) => { const d = defs.find(k => k.key === key); return d ? d.f(w) : null; },
    };
  }

  return { compute };
})();
if (typeof module === 'object' && module.exports) module.exports = ConstraintCalc;
