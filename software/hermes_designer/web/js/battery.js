// @ts-check
'use strict';
/* Battery pack: a basic open-circuit-voltage + internal-resistance model.
 *
 *   V_loaded = V_oc − I·R_pack
 *   Requested electrical power P = V_oc·I − I²·R  ⇒  I = [V_oc − √(V_oc² − 4RP)] / (2R)
 * The smaller root is the physical one (the larger root has V_loaded < V_oc/2: past the maximum-power point,
 * where drawing more current delivers less power). If V_oc² < 4RP the power cannot be delivered at all:
 * the maximum deliverable power is V_oc²/(4R) at I = V_oc/(2R).
 *
 * Simplifications (stated wherever results are shown): no electrochemical dynamics, no thermal model,
 * resistance independent of state of charge and temperature, OCV linear in the used energy fraction. */
var Battery = (function () {
  /** @typedef {{ ok: true, I: number, V: number } | { ok: false, code: 'E_POWER_UNDELIVERABLE' | 'E_BAD_INPUT', message: string, Pmax: number }} CurrentResult */

  /**
   * Current drawn for a requested electrical power.
   * @param {number} P W (≥ 0) @param {number} Voc V (> 0) @param {number} R Ω (≥ 0)
   * @returns {CurrentResult}
   */
  function current(P, Voc, R) {
    if (!(Voc > 0) || !(R >= 0) || !(P >= 0) || !isFinite(P)) {
      return { ok: false, code: 'E_BAD_INPUT', message: 'Battery current needs P ≥ 0, V_oc > 0 and R ≥ 0.', Pmax: NaN };
    }
    if (R === 0) return { ok: true, I: P / Voc, V: Voc };
    const Pmax = Voc * Voc / (4 * R);
    const disc = Voc * Voc - 4 * R * P;
    if (disc < 0) {
      return { ok: false, code: 'E_POWER_UNDELIVERABLE', message: `Requested ${P.toFixed(0)} W exceeds the pack's maximum deliverable power V_oc²/4R = ${Pmax.toFixed(0)} W.`, Pmax };
    }
    // Numerically stable form of the smaller root: I = 2P / (V_oc + √disc)
    const I = 2 * P / (Voc + Math.sqrt(disc));
    return { ok: true, I, V: Voc - I * R };
  }

  /**
   * Open-circuit pack voltage at a state of charge described by the used fraction of USABLE energy (0 = full).
   * Linear between the full-charge and end-of-usable-window cell voltages.
   * @param {number} Ns @param {number} Vfull cell V @param {number} Vend cell V @param {number} used 0…1
   */
  function ocv(Ns, Vfull, Vend, used) {
    const u = Math.max(0, Math.min(1, used));
    return Ns * (Vfull - (Vfull - Vend) * u);
  }

  return { current, ocv };
})();
if (typeof module === 'object' && module.exports) module.exports = Battery;
