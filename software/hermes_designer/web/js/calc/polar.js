// @ts-check
'use strict';
/* Drag polar and speed sweeps. Pure calculation; the view only draws.
 *   q = ½ρV², CL = W/(qS), CD = CD₀ + K·CL² (+ wave drag above M_crit), D = qS·CD, P = D·V */
var PolarCalc = (function () {
  /** @typedef {import('../types').Values} Values */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('../aero.js')} */
  const A = req ? require('../aero.js') : g.Aero;
  /** @type {import('../types').ModelApi} */
  const Model = req ? require('../model.js') : g.Model;
  /** @type {typeof import('./flight.js')} */
  const Flight = req ? require('./flight.js') : g.FlightCalc;
  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);

  /**
   * Parabolic polar CL → CD from −0.15 to CL_max (or 1 if CL_max unknown).
   * @param {Values} v @param {number} [n]
   */
  function polar(v, n) {
    if (!fin(v.CD0) || !fin(v.K)) return { ok: /** @type {false} */ (false), needs: ['CD0', 'K'].filter(k => !fin(v[k])) };
    const clTop = fin(v.CLmax) ? v.CLmax * 1.05 : 1;
    const N = n || 121;
    const cl = Array.from({ length: N }, (_, i) => -0.15 + (clTop + 0.15) * i / (N - 1));
    /** @param {number} c */
    const cd = c => v.CD0 + v.K * c * c;
    return {
      ok: /** @type {true} */ (true), clTop, cl, cd: cl.map(cd),
      /** Tangent from the origin: (L/D)max at CL* = √(CD₀/K), CD = 2CD₀. */
      ldmax: { CL: Math.sqrt(v.CD0 / v.K), CD: 2 * v.CD0, LD: 1 / (2 * Math.sqrt(v.K * v.CD0)) },
      /** Minimum power: CL = √(3CD₀/K), CD = 4CD₀. */
      minPower: { CL: Math.sqrt(3 * v.CD0 / v.K), CD: 4 * v.CD0 },
      launch: fin(v.CL_launch) ? { CL: v.CL_launch, CD: cd(v.CL_launch) } : null,
    };
  }

  /**
   * Level-flight sweep over airspeed — delegates to the shared flight engine (single source of speed results).
   * @param {Values} v @param {{ Vlo?: number, Vhi?: number, n?: number }} [opt]
   */
  function sweep(v, opt) {
    const needs = Model.DRAG.filter(k => !fin(v[k]));
    if (needs.length) return { ok: /** @type {false} */ (false), needs };
    const o = opt || {};
    const S = Flight.sweep(v, { Vmin: o.Vlo, Vmax: o.Vhi, n: o.n || 160 });
    if (!S.ok) return { ok: /** @type {false} */ (false), needs: S.needs };
    const rows = S.points.map(p => ({
      V: p.V, q: p.q, CL: p.CL, CD: p.CD, D0: p.D0, Di: p.Di, Dw: p.Dw, D: p.D, LD: p.LD, Preq: p.Paero,
      T: p.Tavail, Pshaft: p.PshaftMax, Pthrust: p.Tavail !== null ? p.Tavail * p.V : null,
      extrapolated: !!(p.fanFull && p.fanFull.extrapolated),
    }));
    return { ok: /** @type {true} */ (true), Vlo: S.Vmin, Vhi: S.Vmax, hasThrust: S.hasThrust, rows };
  }

  return { polar, sweep };
})();
if (typeof module === 'object' && module.exports) module.exports = PolarCalc;
