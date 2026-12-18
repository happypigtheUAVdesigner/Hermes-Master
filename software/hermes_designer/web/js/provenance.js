// @ts-check
'use strict';
/* Provenance, confidence propagation and display precision.
 *
 * Every stored input is an InputRecord { value, status, source, ref, date, notes, uncertainty, validity, config }.
 * Derived results inherit the WEAKEST confidence of the inputs they depend on, further capped by the
 * fidelity of any low-order/empirical model used on the way. "Specified" values (requirements and design
 * choices such as a chosen chord) are definitions, not evidence, so they neither raise nor lower confidence. */
var Provenance = (function () {
  /** @typedef {import('./types').ProvenanceStatus} ProvenanceStatus */
  /** @typedef {import('./types').InputRecord} InputRecord */
  /** @typedef {import('./types').ConfidenceSummary} ConfidenceSummary */

  /** Ordered from weakest to strongest evidence. `specified` has no rank. */
  /** @type {ReadonlyArray<{ id: ProvenanceStatus, label: string, rank: number | null }>} */
  const STATUSES = Object.freeze([
    { id: 'specified', label: 'Specified (requirement / design choice)', rank: null },
    { id: 'assumed', label: 'Assumed', rank: 0 },
    { id: 'estimated', label: 'Estimated', rank: 1 },
    { id: 'calculated', label: 'Calculated', rank: 2 },
    { id: 'manufacturer', label: 'Manufacturer-data-backed', rank: 3 },
    { id: 'measured', label: 'Measured', rank: 4 },
    { id: 'cad', label: 'CAD-verified', rank: 5 },
    { id: 'ground', label: 'Ground-tested', rank: 6 },
    { id: 'flight', label: 'Flight-validated', rank: 7 },
  ]);
  /** Confidence cap applied by a rule of the given model fidelity (rank of "estimated"). */
  const LOW_FIDELITY_CAP = 1;
  /** Rank shown for results that depend only on specified values and exact equations. */
  const EXACT_RANK = 7;

  /** @param {string} id */
  function status(id) { return STATUSES.find(s => s.id === id) || STATUSES[1]; }

  /** @param {number} rank */
  function rankLabel(rank) {
    const s = STATUSES.find(x => x.rank === rank);
    return s ? s.label : 'Unknown';
  }

  /**
   * New input record. Defaults to "assumed" so nothing is silently treated as evidence.
   * @param {number} value @param {Partial<InputRecord>} [o] @returns {InputRecord}
   */
  function record(value, o) {
    return Object.assign({
      value, status: 'assumed', source: '', ref: '', date: '', notes: '',
      uncertainty: null, validity: null, config: null,
    }, o || {});
  }

  /**
   * Plain SI values for the solver.
   * @param {Record<string, InputRecord>} inputs @returns {Record<string, number>}
   */
  function values(inputs) {
    /** @type {Record<string, number>} */
    const out = {};
    for (const [k, r] of Object.entries(inputs)) if (r && typeof r.value === 'number' && isFinite(r.value)) out[k] = r.value;
    return out;
  }

  /**
   * Confidence of every solved value: weakest input rank reached through the equations that produced it.
   * @param {import('./types').ModelApi} model
   * @param {import('./types').SolveResult} res
   * @param {Record<string, InputRecord>} inputs
   * @param {Record<string, number | null>} [extraRank] rank of values injected by the engine (e.g. layout); null = specified
   * @returns {Record<string, ConfidenceSummary>}
   */
  function confidence(model, res, inputs, extraRank) {
    /** @type {Record<string, ConfidenceSummary>} */
    const memo = {};
    /** @param {string} id @param {Set<string>} stack @returns {ConfidenceSummary} */
    function walk(id, stack) {
      if (memo[id]) return memo[id];
      const src = res.src[id];
      /** @type {ConfidenceSummary} */
      let out;
      if (!src) out = { rank: null, weakest: [], lowFidelity: [] };
      else if (src.type === 'input') {
        const r = inputs[id] ? status(inputs[id].status).rank : 0;
        out = r === null ? { rank: null, weakest: [], lowFidelity: [] } : { rank: r, weakest: [id], lowFidelity: [] };
      } else if (src.type !== 'rule') {
        const r = extraRank && id in extraRank ? extraRank[id] : 0;
        out = r === null ? { rank: null, weakest: [], lowFidelity: [] } : { rank: r, weakest: [id], lowFidelity: [] };
      } else if (stack.has(id)) {
        out = { rank: null, weakest: [], lowFidelity: [] };
      } else {
        stack.add(id);
        const rule = model.ruleById[/** @type {string} */ (src.rule)];
        /** @type {number | null} */
        let rank = null;
        const weakest = new Set(), low = new Set();
        for (const k of rule.inp) {
          const c = walk(k, stack);
          c.lowFidelity.forEach(x => low.add(x));
          if (c.rank === null) continue;
          if (rank === null || c.rank < rank) { rank = c.rank; weakest.clear(); }
          if (c.rank === rank) c.weakest.forEach(x => weakest.add(x));
        }
        if (rule.fidelity) {
          low.add(rule.id);
          if (rank === null || rank > LOW_FIDELITY_CAP) rank = LOW_FIDELITY_CAP;
        }
        stack.delete(id);
        out = { rank, weakest: [...weakest], lowFidelity: [...low] };
      }
      memo[id] = out;
      return out;
    }
    for (const id of Object.keys(res.val)) walk(id, new Set());
    return memo;
  }

  /**
   * Significant figures to display for a value of the given confidence rank.
   * Assumed/estimated → 2, calculated/manufacturer → 3, measured and better (or exact) → 4.
   * @param {number | null} rank
   */
  function sigFigs(rank) {
    if (rank === null) return 4;
    if (rank <= 1) return 2;
    if (rank <= 3) return 3;
    return 4;
  }

  return { STATUSES, LOW_FIDELITY_CAP, EXACT_RANK, status, rankLabel, record, values, confidence, sigFigs };
})();
if (typeof module === 'object' && module.exports) module.exports = Provenance;
