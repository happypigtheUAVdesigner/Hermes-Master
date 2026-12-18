// @ts-check
'use strict';
/* Forward-chaining equation solver.
 *
 * A model is a list of directional rules { id, out, inp[], f(v) }. Several rules may produce the same
 * variable (one per rearrangement of an equation), so entering any one quantity lets the solver work
 * outwards from it. A rule fires when its output is unknown and all of its inputs are known; the solver
 * loops until nothing new can be derived.
 *
 * Every failure is structured ({ status, code, message, suggestion }): a rule whose guard rejects its inputs,
 * or whose result is not finite, records why instead of letting NaN/Infinity propagate.
 *
 * Afterwards:
 *  - every exact rule whose output and inputs are all known is re-evaluated; a mismatch beyond
 *    Tolerances.T.CONFLICT_REL means the inputs over-constrain the design (conflict);
 *    (values injected with `supersedes`, e.g. the multi-panel planform, are compared instead);
 *  - approximate/fallback rules that disagree by more than ESTIMATE_DISAGREE_REL are listed as comparisons. */
var Solver = (function () {
  /** @typedef {import('./types').ModelApi} ModelApi */
  /** @typedef {import('./types').SolveResult} SolveResult */
  /** @typedef {import('./types').Failure} Failure */
  /** @typedef {import('./types').RuleDef} RuleDef */
  /** @type {typeof import('./tolerances.js')} */
  const Tol = typeof module === 'object' && module.exports ? require('./tolerances.js') : /** @type {any} */ (globalThis).Tolerances;

  /** @param {unknown} x @returns {x is number} */
  const isNum = x => typeof x === 'number' && isFinite(x);

  /** @param {RuleDef} r @returns {Failure} */
  const nonFinite = r => r.fail || {
    status: 'error', code: 'E_NONFINITE',
    message: `${r.eq} did not give a finite result for the current values.`,
    suggestion: 'Check the inputs of this equation for zero, negative or out-of-range values.',
  };

  /**
   * @param {ModelApi} model
   * @param {Record<string, number>} inputs plain SI values
   * @param {Record<string, import('./types').ExtraValue>} [extra] values injected by the engine/layout
   * @returns {SolveResult}
   */
  function solve(model, inputs, extra) {
    /** @type {SolveResult} */
    const res = { val: {}, src: {}, fail: {}, conflicts: [], comparisons: [] };
    const { val, src, fail } = res;
    for (const [k, x] of Object.entries(extra || {})) {
      if (isNum(x.value)) { val[k] = x.value; src[k] = { type: x.type || 'layout', note: x.note }; if (x.supersedes) src[k].supersedes = true; }
    }
    for (const [k, x] of Object.entries(inputs)) {
      if (isNum(x)) { val[k] = x; src[k] = { type: 'input' }; }
    }

    /** @param {RuleDef} r */
    const tryRule = r => {
      if (val[r.out] !== undefined) return false;
      if (!r.inp.every(k => val[k] !== undefined)) return false;
      if (r.guard) {
        const g = r.guard(val);
        if (g) { if (!fail[r.out]) fail[r.out] = g; return false; }
      }
      let y;
      try { y = r.f(val); } catch (e) { y = NaN; }
      if (isNum(y)) {
        val[r.out] = y;
        src[r.out] = { type: 'rule', rule: r.id, note: r.note };
        return true;
      }
      if (!fail[r.out]) fail[r.out] = nonFinite(r);
      return false;
    };
    // Fallback rules (approximations used only when no primary rule can give the value)
    // fire one at a time, after the primary rules have gone as far as they can.
    const primary = model.rules.filter(r => !r.fallback);
    const fallback = model.rules.filter(r => r.fallback);
    for (let round = 0; round < 100; round++) {
      let progress = true, pass = 0;
      while (progress && pass++ < 300) {
        progress = false;
        for (const r of primary) if (tryRule(r)) progress = true;
      }
      if (!fallback.some(tryRule)) break;
    }
    for (const k of Object.keys(fail)) if (val[k] !== undefined) delete fail[k];

    for (const r of model.rules) {
      if (val[r.out] === undefined || (src[r.out].rule === r.id)) continue;
      if (!r.inp.every(k => val[k] !== undefined)) continue;
      if (r.guard && r.guard(val)) continue;
      let y;
      try { y = r.f(val); } catch (e) { continue; }
      if (!isNum(y)) continue;
      const have = val[r.out];
      const diff = Tol.relDiff(y, have);
      // a superseding (higher-fidelity) engine value is only compared with the lower-order rule, never a conflict
      const exact = r.exact !== false && !r.fallback && !src[r.out].supersedes;
      if (exact && diff > Tol.T.CONFLICT_REL) res.conflicts.push({ rule: r.id, out: r.out, have, calc: y, diff });
      else if (!exact && diff > Tol.T.ESTIMATE_DISAGREE_REL) res.comparisons.push({ rule: r.id, out: r.out, have, calc: y, diff });
    }
    return res;
  }

  /**
   * For an unknown variable, list what is missing for each rule that could produce it.
   * @param {ModelApi} model @param {SolveResult} res @param {string} id
   */
  function missingFor(model, res, id) {
    return model.rules
      .filter(r => r.out === id)
      .map(r => ({ rule: r, missing: r.inp.filter(k => res.val[k] === undefined) }))
      .sort((a, b) => a.missing.length - b.missing.length);
  }

  /**
   * How many currently unknown values would become known if `id` were given.
   * @param {ModelApi} model @param {Record<string, number>} inputs @param {Record<string, import('./types').ExtraValue>} extra
   * @param {SolveResult} res @param {string[]} candidates @param {(id: string) => number} [trialValue]
   */
  function unlockCounts(model, inputs, extra, res, candidates, trialValue) {
    const before = Object.keys(res.val).length;
    /** @type {Record<string, number>} */
    const out = {};
    for (const id of candidates) {
      if (res.val[id] !== undefined) continue;
      const trial = Object.assign({}, inputs, { [id]: trialValue ? trialValue(id) : 1 });
      const r2 = solve(model, trial, extra);
      out[id] = Object.keys(r2.val).length - before - 1;
    }
    return out;
  }

  return { solve, missingFor, unlockCounts };
})();
if (typeof module === 'object' && module.exports) module.exports = Solver;
