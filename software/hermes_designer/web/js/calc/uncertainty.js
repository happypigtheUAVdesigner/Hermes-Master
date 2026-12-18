// @ts-check
'use strict';
/* Deterministic low / nominal / high uncertainty cases.
 *
 * Each uncertain variable has a low and a high bound: from the input record's own `uncertainty` field when set
 * (absolute SI bounds), otherwise from the project's uncertainty table (relative, absolute or MAC-fraction offsets).
 * 1. One-at-a-time: every variable at its low and high bound (TradeCalc.point → Engine.run), others nominal.
 * 2. Combined cases per output: every variable set to the bound that makes THAT output worse (pessimistic) or better
 *    (optimistic), using the directions found in step 1. These are bounding cases, not probabilities: no statistical
 *    confidence is implied.
 * Kinds are kept separate and never merged into one percentage: measurement uncertainty, model uncertainty and
 * estimate uncertainty. Design margins, the structural safety factor and operational reserves are reported apart. */
var UncertaintyCalc = (function () {
  /** @typedef {import('../types').DesignStateV3} DesignStateV3 */
  /** @typedef {import('../types').UncertaintyItem} UncertaintyItem */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('./trade.js')} */
  const Trade = req ? require('./trade.js') : g.TradeCalc;
  /** @type {typeof import('../engine.js')} */
  const Engine = req ? require('../engine.js') : g.Engine;
  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);

  const KINDS = { measurement: 'Measurement uncertainty', model: 'Model uncertainty', estimate: 'Estimate uncertainty (pre-measurement)' };

  /** @returns {UncertaintyItem[]} */
  function defaults() {
    /** @param {string} v @param {UncertaintyItem['kind']} kind @param {UncertaintyItem['mode']} mode @param {number} low @param {number} high @param {string} basis @returns {UncertaintyItem} */
    const U = (v, kind, mode, low, high, basis) => ({ var: v, kind, mode, low, high, basis, on: true });
    return [
      U('m_mtow', 'estimate', 'rel', -0.05, 0.10, 'Conceptual mass estimate (assumed)'),
      U('f_growth', 'estimate', 'abs', -0.05, 0.10, 'Growth allowance (only affects the growth mass basis)'),
      U('CD0', 'model', 'rel', -0.15, 0.25, 'Component drag build-up on a BWB (assumed)'),
      U('K', 'model', 'rel', -0.10, 0.20, 'Oswald/induced-drag fit, low-AR (assumed)'),
      U('CLmax', 'model', 'rel', -0.15, 0.10, 'Raymer high-AR CL_max relation (assumed)'),
      U('k_inst', 'model', 'rel', -0.08, 0.03, 'Installation losses before thrust testing (assumed)'),
      U('k_duct', 'model', 'rel', -0.04, 0.01, 'Duct losses (assumed)'),
      U('R_cell', 'measurement', 'rel', -0.20, 0.50, 'Cell resistance vs temperature and age (assumed)'),
      U('f_use', 'measurement', 'rel', -0.10, 0.0, 'Usable capacity at temperature (assumed)'),
      U('x_np', 'model', 'mac', -0.05, 0.05, 'Low-order neutral point ±5 % MAC (assumed)'),
      U('x_batt', 'measurement', 'abs', -0.005, 0.005, 'Battery placement ±5 mm'),
      U('tau_e', 'model', 'rel', -0.20, 0.10, 'Elevon effectiveness (assumed)'),
    ];
  }

  /** Default outputs for the combined cases. */
  const OUTS = ['V_max_level', 'Vs', 'E_margin', 'T_margin', 'SM', 'I_peak', 'MS_struct', 'auth_min'];

  /**
   * Absolute low/high values for an item.
   * @param {UncertaintyItem} it @param {DesignStateV3} s @param {import('../types').Values} v
   * @returns {{ nominal: number, low: number, high: number, basis: string } | null}
   */
  function bounds(it, s, v) {
    const d = Trade.varById[it.var];
    if (!d) return null;
    const nom = d.base(v, s);
    if (!fin(nom)) return null;
    const rec = s.inputs[it.var];
    if (rec && rec.uncertainty && fin(rec.uncertainty.low) && fin(rec.uncertainty.high)) return { nominal: nom, low: rec.uncertainty.low, high: rec.uncertainty.high, basis: 'input record uncertainty' };
    if (it.mode === 'rel') return { nominal: nom, low: nom * (1 + it.low), high: nom * (1 + it.high), basis: it.basis };
    if (it.mode === 'mac') return fin(v.MAC) ? { nominal: nom, low: nom + it.low * v.MAC, high: nom + it.high * v.MAC, basis: it.basis } : null;
    return { nominal: nom, low: nom + it.low, high: nom + it.high, basis: it.basis };
  }

  /**
   * @param {DesignStateV3} s @param {{ items?: UncertaintyItem[], outs?: string[] }} [o]
   */
  function run(s, o) {
    const items = ((o && o.items) || (s.uncertainty && s.uncertainty.items) || defaults()).filter(k => k.on);
    const outs = (o && o.outs) || OUTS;
    const base = Engine.run(s), v = base.res.val;
    const nominal = Trade.point(s, v, [], outs);
    /** @type {any[]} */ const oat = [];
    /** @type {string[]} */ const skipped = [];
    for (const it of items) {
      const b = bounds(it, s, v);
      if (!b) { skipped.push(`${it.var}: nominal value unknown`); continue; }
      const lo = Trade.point(s, v, [{ id: it.var, x: b.low }], outs), hi = Trade.point(s, v, [{ id: it.var, x: b.high }], outs);
      oat.push({ item: it, b, lo, hi });
    }
    /** Combined bounding cases per output. */
    const combined = outs.map(out => {
      const od = Trade.outById[out];
      const sense = od && od.sense ? od.sense : 'max';
      /** @param {boolean} worst */
      const pick = worst => oat.map(r => {
        const l = r.lo.val[out], h = r.hi.val[out];
        if (!fin(l) || !fin(h) || l === h) return null;
        const better = sense === 'max' ? (h > l ? 'high' : 'low') : (h < l ? 'high' : 'low');
        const side = worst ? (better === 'high' ? 'low' : 'high') : better;
        return { id: r.item.var, x: side === 'high' ? r.b.high : r.b.low };
      }).filter(Boolean);
      const pw = pick(true), pb = pick(false);
      const W = pw.length ? Trade.point(s, v, /** @type {any} */ (pw), outs) : null;
      const B = pb.length ? Trade.point(s, v, /** @type {any} */ (pb), outs) : null;
      return { out, label: od ? od.label : out, sense, nominal: nominal.val[out], pessimistic: W ? W.val[out] : null, optimistic: B ? B.val[out] : null, pessimisticReq: W ? W.reqOverall : null, set: pw };
    });
    const margins = {
      designMargins: ['T_margin', 'E_margin', 'TW_margin', 'servo_margin'].filter(k => fin(v[k])).map(k => ({ id: k, value: v[k] })),
      safetyFactor: fin(v.FS_ult) ? v.FS_ult : null,
      reserves: [{ id: 'f_reserve', value: fin(v.f_reserve) ? v.f_reserve : null, what: 'energy reserve fraction' }, { id: 'f_trim_reserve', value: fin(v.f_trim_reserve) ? v.f_trim_reserve : null, what: 'elevon travel kept in reserve' }],
    };
    return { items, outs, nominal, oat, combined, skipped, margins };
  }

  return { KINDS, OUTS, defaults, bounds, run };
})();
if (typeof module === 'object' && module.exports) module.exports = UncertaintyCalc;
