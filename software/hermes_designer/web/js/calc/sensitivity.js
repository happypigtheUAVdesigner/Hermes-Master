// @ts-check
'use strict';
/* Speed sensitivities and nozzle comparison, evaluated with the same thrust/drag solution as V_max. */
var SensitivityCalc = (function () {
  /** @typedef {import('../types').Values} Values */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('../aero.js')} */
  const A = req ? require('../aero.js') : g.Aero;
  /** @type {typeof import('../edf.js')} */
  const EDF = req ? require('../edf.js') : g.EDF;
  /** @type {import('../types').ModelApi} */
  const Model = req ? require('../model.js') : g.Model;
  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);

  /** @param {Values} v */
  function ready(v) { return [...Model.DRAG, ...Model.THR].filter(k => !fin(v[k])); }

  /**
   * ΔV_max (m/s) for one-at-a-time changes.
   * @param {Values} v
   * @returns {{ ok: false, needs: string[] } | { ok: true, base: number, items: { key: string, label: string, dV: number }[] }}
   */
  function vmaxDeltas(v) {
    const needs = ready(v);
    if (needs.length) return { ok: false, needs };
    const ds = Model.drag(v), ts = Model.thr(v);
    const base = A.vmax(Object.assign({}, ds, ts));
    /** @param {Partial<import('../types').DragState>} dso @param {Partial<import('../types').ThrustState>} tso */
    const dv = (dso, tso) => { const x = A.vmax(Object.assign({}, ds, dso, ts, tso)); return fin(x) && fin(base) ? x - base : NaN; };
    return {
      ok: true, base,
      items: [
        { key: 'CD0', label: '−10 % CD₀ (cleaner surfaces / less wetted area)', dV: dv({ CD0: v.CD0 * 0.9 }, {}) },
        { key: 'P', label: '+10 % shaft power', dV: dv({}, { Pmax: v.P_shaft_max * 1.1 }) },
        { key: 'rpm', label: '+5 % motor Kv (RPM limit)', dV: dv({}, { Kv: v.Kv * 1.05 }) },
        { key: 'R', label: '−25 % pack resistance (less voltage sag)', dV: dv({}, { R: v.R_pack * 0.75 }) },
        { key: 'inst', label: '+3 % installed-thrust factor', dV: dv({}, { kInst: Math.min(1, v.k_inst * 1.03) }) },
        { key: 'm', label: '−300 g analysis mass', dV: dv({ W: (v.m - 0.3) * A.G }, {}) },
        { key: 'e', label: 'Oswald e +10 %', dV: dv({ K: v.K / 1.1 }, {}) },
      ],
    };
  }

  /**
   * V_max, static and target-speed thrust for each published nozzle area; optionally thrust and drag
   * curves on a speed grid (drag only where V ≥ stall).
   * @param {Values} v @param {number[]} [grid] speeds, m/s
   */
  function nozzles(v, grid) {
    const needs = ready(v);
    if (needs.length) return { ok: /** @type {false} */ (false), needs };
    const ds = Model.drag(v), ts = Model.thr(v);
    const Vg = grid || [];
    const Vs = fin(v.Vs) ? v.Vs : 0;
    return {
      ok: /** @type {true} */ (true),
      drag: Vg.map(V => (V >= Vs && V > 0 ? A.dragAt(ds, V).D : NaN)),
      rows: EDF.CURVES.map(c => {
        const t = Object.assign({}, ts, { A: c.A });
        const vmax = A.vmax(Object.assign({}, ds, t));
        return {
          A: c.A, vmax, Dvmax: fin(vmax) ? A.dragAt(ds, vmax).D : NaN,
          T: A.thrustAt(t, v.V_tgt).T, T0: A.thrustAt(t, 0).T,
          curve: Vg.map(V => A.thrustAt(t, V).T),
        };
      }),
    };
  }

  return { vmaxDeltas, nozzles };
})();
if (typeof module === 'object' && module.exports) module.exports = SensitivityCalc;
