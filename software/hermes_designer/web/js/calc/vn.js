// @ts-check
'use strict';
/* V–n diagram (limit loads). Pure calculation.
 *   positive stall line n = q·CL_max/(W/S) capped at n_lim up to V_D;
 *   negative side −q·CL_max/(W/S) (symmetric section), n_neg (default −0.4·n_lim), closing to 0 at V_D;
 *   Pratt gust lines n = 1 ± K_g·ρ·U·V·CLα/(2W/S): U at V_C (= V_tgt), U/2 at V_D.
 * Speeds are true airspeed at the design altitude (EAS = TAS·√σ; at 100 m σ ≈ 0.99). */
var VnCalc = (function () {
  /** @typedef {import('../types').Values} Values */
  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);

  /** @param {Values} v @param {number} [n] */
  function compute(v, n) {
    const needs = ['rho', 'WS', 'CLmax', 'n_lim', 'V_D', 'V_tgt'].filter(k => !fin(v[k]));
    if (needs.length) return { ok: /** @type {false} */ (false), needs };
    const N = n || 200;
    const nneg = fin(v.n_neg) ? v.n_neg : -0.4 * v.n_lim;
    const Vd = v.V_D;
    const VA = Math.sqrt(2 * v.n_lim * v.WS / (v.rho * v.CLmax));
    /** @type {[number, number][]} */ const pos = [];
    /** @type {[number, number][]} */ const neg = [];
    for (let i = 0; i <= N; i++) {
      const V = Vd * i / N, q = 0.5 * v.rho * V * V;
      pos.push([V, Math.min(q * v.CLmax / v.WS, v.n_lim)]);
      neg.push([V, Math.max(-q * v.CLmax / v.WS, V <= v.V_tgt ? nneg : nneg * (Vd - V) / (Vd - v.V_tgt))]);
    }
    /** @type {{ U: number, Vend: number, sign: 1 | -1, n: number }[]} */
    const gust = [];
    if (fin(v.K_g) && fin(v.U_de) && fin(v.CLa)) {
      /** @param {number} U @param {number} V */
      const dn = (U, V) => v.K_g * v.rho * U * V * v.CLa / (2 * v.WS);
      for (const [U, Vend] of [[v.U_de, v.V_tgt], [v.U_de / 2, Vd]]) {
        gust.push({ U, Vend, sign: 1, n: 1 + dn(U, Vend) }, { U, Vend, sign: -1, n: 1 - dn(U, Vend) });
      }
    }
    return { ok: /** @type {true} */ (true), pos, neg, gust, VA, Vd, nneg };
  }

  return { compute };
})();
if (typeof module === 'object' && module.exports) module.exports = VnCalc;
