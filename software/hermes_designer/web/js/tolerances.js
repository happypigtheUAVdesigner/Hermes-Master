// @ts-check
'use strict';
/* Named numerical tolerances. Every comparison in the calculation modules uses one of these
 * instead of a literal, so the behaviour is documented and changeable in one place. */
var Tolerances = (function () {
  const T = Object.freeze({
    /** Relative mismatch at which two exact equations for the same value are reported as a conflict
     *  (over-constrained inputs). Replaces the v2 hard-coded 1 %. */
    CONFLICT_REL: 0.01,
    /** Relative difference above which two *approximate* estimates of one value are listed as disagreeing. */
    ESTIMATE_DISAGREE_REL: 0.10,
    /** Relative band treated as "on the boundary" when checking a requirement (value within ±this of the limit passes). */
    REQUIREMENT_BOUNDARY_REL: 1e-9,
    /** Absolute tolerance for comparing positions (m): 0.01 mm. */
    POSITION_ABS: 1e-5,
    /** Absolute tolerance for comparing masses (kg): 0.01 g. */
    MASS_ABS: 1e-5,
    /** Bisection convergence on speed (m/s) for thrust = drag intersections. */
    SPEED_ABS: 1e-4,
    /** Bisection convergence on fan tip speed (m/s). */
    TIP_SPEED_ABS: 1e-6,
  });

  /**
   * Relative difference |a − b| / max(|a|, |b|, tiny).
   * @param {number} a @param {number} b
   */
  function relDiff(a, b) {
    return Math.abs(a - b) / Math.max(Math.abs(a), Math.abs(b), 1e-300);
  }

  /**
   * True when `value` satisfies `value ≤ limit` allowing the boundary tolerance.
   * @param {number} value @param {number} limit
   */
  function leq(value, limit) {
    return value <= limit + Math.abs(limit) * T.REQUIREMENT_BOUNDARY_REL;
  }
  /** @param {number} value @param {number} limit */
  function geq(value, limit) {
    return value >= limit - Math.abs(limit) * T.REQUIREMENT_BOUNDARY_REL;
  }

  return { T, relDiff, leq, geq };
})();
if (typeof module === 'object' && module.exports) module.exports = Tolerances;
