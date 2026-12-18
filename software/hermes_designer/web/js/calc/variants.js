// @ts-check
'use strict';
/* Design variants (named copies of the design) and their comparison.
 *
 * A variant stores the design sections listed in DESIGN_KEYS plus the calculation-model version it was saved with.
 * Loading or comparing a variant saved with an older model version passes it through Schema.normalize (the same
 * explicit, logged upgrade used for project files), so older variants stay usable and the changes are reported.
 * Comparison re-solves every variant with Engine.run and Requirements.evaluate — nothing cached is trusted. */
var Variants = (function () {
  /** @typedef {import('../types').DesignStateV3} DesignStateV3 */
  /** @typedef {import('../types').Variant} Variant */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('../engine.js')} */
  const Engine = req ? require('../engine.js') : g.Engine;
  /** @type {typeof import('./requirements.js')} */
  const Rq = req ? require('./requirements.js') : g.Requirements;
  /** @type {typeof import('../schema.js')} */
  const Schema = req ? require('../schema.js') : g.Schema;
  /** @type {typeof import('./trade.js')} */
  const Trade = req ? require('./trade.js') : g.TradeCalc;
  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);
  const clone = (/** @type {any} */ x) => JSON.parse(JSON.stringify(x));
  /** Key-order-independent serialisation for comparisons. @param {unknown} x @returns {string} */
  const stable = x => (Array.isArray(x) ? `[${x.map(stable).join(',')}]` : x && typeof x === 'object' ? `{${Object.keys(x).sort().map(k => JSON.stringify(k) + ':' + stable(/** @type {any} */ (x)[k])).join(',')}}` : JSON.stringify(x));

  const DESIGN_KEYS = ['inputs', 'units', 'components', 'cases', 'activeCase', 'layout', 'analysis', 'mission', 'propulsion', 'packaging', 'planform', 'airfoils', 'structure', 'stability', 'requirements', 'uncertainty'];

  /** @param {DesignStateV3} s @param {string} name @param {string} [note] @param {string} [now] @returns {Variant} */
  function snapshot(s, name, note, now) {
    /** @type {Record<string, unknown>} */ const design = {};
    for (const k of DESIGN_KEYS) design[k] = clone(/** @type {any} */ (s)[k]);
    const t = now || new Date().toISOString();
    return { id: 'v' + Date.parse(t).toString(36) + Math.floor(Math.random() * 1e4).toString(36), name, created: t, note: note || '', modelVersion: s.modelVersion, design };
  }

  /**
   * Full design state for a variant (the project's metadata, the variant's design), upgraded if needed.
   * @param {DesignStateV3} s @param {Variant} vr @returns {{ state: DesignStateV3, changes: string[] }}
   */
  function materialize(s, vr) {
    const st = /** @type {any} */ (clone(s));
    // sections the variant does not have (saved by an older model) are left for normalize() to add, with a log entry
    for (const k of DESIGN_KEYS) { if (k in vr.design) st[k] = clone(vr.design[k]); else delete st[k]; }
    st.modelVersion = vr.modelVersion;
    st.variants = [];
    /** @type {string[]} */ const changes = [];
    Schema.normalize(st, changes);
    return { state: st, changes };
  }

  /** What differs between two designs. @param {DesignStateV3} a @param {DesignStateV3} b */
  function diff(a, b) {
    /** @type {{ id: string, a: number | null, b: number | null }[]} */ const inputs = [];
    const ids = new Set([...Object.keys(a.inputs), ...Object.keys(b.inputs)]);
    for (const id of ids) {
      const x = a.inputs[id] ? a.inputs[id].value : null, y = b.inputs[id] ? b.inputs[id].value : null;
      if (x !== y && !(fin(x) && fin(y) && Math.abs(x - y) <= 1e-12 * Math.max(1, Math.abs(x)))) inputs.push({ id, a: x, b: y });
    }
    /** @type {string[]} */ const components = [];
    const byId = (/** @type {DesignStateV3} */ s) => Object.fromEntries(s.components.map(c => [c.id, c]));
    const ca = byId(a), cb = byId(b);
    for (const id of new Set([...Object.keys(ca), ...Object.keys(cb)])) {
      const x = ca[id], y = cb[id];
      if (!x) components.push(`added "${y.name}"`);
      else if (!y) components.push(`removed "${x.name}"`);
      else {
        const f = /** @type {const} */ (['mass', 'x', 'y', 'z', 'L', 'W', 'H', 'qty']).filter(k => x[k] !== y[k]);
        if (f.length || x.name !== y.name) components.push(`"${y.name}": ${f.join(', ') || 'renamed'}`);
      }
    }
    const sections = DESIGN_KEYS.filter(k => !['inputs', 'components', 'units'].includes(k) && stable(/** @type {any} */ (a)[k]) !== stable(/** @type {any} */ (b)[k]));
    return { inputs, components, sections };
  }

  /** Metrics shown in the comparison, grouped. */
  const GROUPS = [
    ['Performance', ['V_max_level', 'Vs', 't_endurance', 'range_est', 'ROC_climb', 'T_margin', 'D_cruise']],
    ['Mass', ['m', 'm_env_max']],
    ['CG', ['x_cg', 'SM']],
    ['Electrical', ['E_margin', 'I_peak', 'V_load_min', 'I_margin']],
    ['Structural', ['M_root_calc', 'MS_struct']],
    ['Geometry', ['S_ref', 'b', 'C_Ah']],
  ];

  /**
   * Evaluate the working design and the chosen variants.
   * @param {DesignStateV3} s @param {string[]} ids
   */
  function compare(s, ids) {
    const outs = GROUPS.flatMap(gp => gp[1]);
    /** @param {string} name @param {DesignStateV3} st @param {string[]} changes */
    const one = (name, st, changes) => {
      const run = Engine.run(st), rq = Rq.evaluate(st, run);
      /** @type {Record<string, number | null>} */ const val = {};
      for (const o of outs) { const d = Trade.outById[o]; val[o] = d ? d.get(run) : null; }
      const extra = { x_env_fwd: run.res.val.x_env_fwd, x_env_aft: run.res.val.x_env_aft, x_np: run.res.val.x_np };
      return { name, state: st, val, extra, reqs: rq, limiting: rq.issues[0] ? `${rq.issues[0].id} ${rq.issues[0].name}${rq.issues[0].limiting ? ': ' + rq.issues[0].limiting : ''}` : 'none', changes };
    };
    const base = one('Working design', s, []);
    const cols = ids.map(id => s.variants.find(v => v.id === id)).filter(Boolean).map(vr => {
      const m = materialize(s, /** @type {Variant} */ (vr));
      const r = one(/** @type {Variant} */ (vr).name, m.state, m.changes);
      return Object.assign(r, { diff: diff(s, m.state), variant: vr });
    });
    const reqDiff = cols.map(c => c.reqs.rows.filter((r, i) => r.status !== base.reqs.rows[i].status).map((r, i) => ({ id: r.id, from: base.reqs.rows.find(k => k.id === r.id)?.status, to: r.status })));
    return { groups: GROUPS, base, cols, reqDiff };
  }

  return { DESIGN_KEYS, GROUPS, snapshot, materialize, diff, compare };
})();
if (typeof module === 'object' && module.exports) module.exports = Variants;
