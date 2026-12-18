// @ts-check
'use strict';
/* Structured input validation. Physically impossible or unsupported values are rejected at the
 * input boundary with an explanation and a suggested correction; they never reach the solver. */
var Validation = (function () {
  /** @typedef {import('./types').Failure} Failure */
  const DEG = Math.PI / 180;

  /**
   * @typedef {{ min?: number, max?: number, minEx?: boolean, maxEx?: boolean, int?: boolean, why?: string }} Limit
   * `min`/`max` inclusive unless minEx/maxEx. SI units (angles in rad).
   */
  const POS = { min: 0, minEx: true };
  const NONNEG = { min: 0 };
  const EFF = { min: 0, max: 1, minEx: true, why: 'efficiencies and fractions must be in (0, 1]' };
  /** @type {Record<string, Limit>} */
  const LIMITS = {
    V_tgt: POS, Vs_req: POS, t_req: POS, m_mtow: POS, V_turn: POS, V_climb: POS, a_cat: POS, V_cat_max: POS,
    h: { min: -500, max: 11000, why: 'the ISA model implemented covers the troposphere, −500 to 11 000 m' },
    dT: { min: -60, max: 60, why: 'ISA offsets beyond ±60 K are not physical near the ground' },
    n_lim: { min: 1, why: 'a limit load factor below 1 g cannot support level flight' },
    FS_ult: { min: 1, max: 5, why: 'an ultimate factor below 1 is not a safety factor; above 5 is outside the intended use' },
    n_neg: { max: 0, why: 'the negative limit load factor must be ≤ 0' },
    kL: { min: 1, why: 'the launch speed must be at least the stall speed (k_L ≥ 1)' },
    ROC_req: NONNEG, U_de: NONNEG, G_launch: { min: 0, max: 1 },
    f_mission: EFF, f_use: EFF, eta_m: EFF, eta_esc: EFF, eta_Kv: EFF,
    eta_a: { min: 0, max: 1.1, minEx: true, why: 'Clα/2π is ≈0.85–1.0 for real sections' },
    SM_tgt: { min: -0.5, max: 0.5 }, SM_min: { min: -0.5, max: 0.5 },
    phi_turn: { min: 0, max: 80 * DEG, minEx: true, why: 'bank angle must be between 0 and 80°' },
    b: POS, c_r: POS, c_t: POS, t_r: POS, t_t: POS, S_w: POS, S_ref: POS, MAC: POS, AR: POS, AR_w: POS,
    taper: { min: 0, max: 1, minEx: true, why: 'the planform relations support taper ratios in (0, 1]' },
    sweep_LE: { min: 0, max: 70 * DEG, why: 'leading-edge sweep supported range is 0–70°' },
    theta_w: { min: -15 * DEG, max: 15 * DEG, why: 'twist beyond ±15° is outside the models' },
    tc_r: { min: 0, max: 0.3, minEx: true }, tc_t: { min: 0, max: 0.3, minEx: true }, tc: { min: 0, max: 0.3, minEx: true },
    xc_m: { min: 0.1, max: 0.7 },
    S_cb: NONNEG, x_apex: NONNEG,
    l_body: POS, w_body: POS, h_body: POS, S_fin: NONNEG, c_fin: POS, tc_fin: { min: 0, max: 0.3, minEx: true },
    n_inlet: { min: 1, max: 4, int: true }, A_inlet_each: POS, x_inlet: NONNEG,
    Cl_max2D: { min: 0, max: 3, minEx: true }, CLmax: { min: 0, max: 3, minEx: true },
    k_lam: { min: 0, max: 1, maxEx: true }, Q_w: { min: 1, max: 1.5 }, k_misc: { min: 0, max: 1 },
    e: { min: 0, max: 1.2, minEx: true }, K: POS, CD0: POS, D_V: POS,
    M: { min: 0, max: 0.8, minEx: true, maxEx: true, why: 'the aerodynamic models are subsonic (M < 0.8)' },
    FSA: POS, A_noz: POS, D_rotor: POS, Kv: POS,
    N_s: { min: 1, max: 30, int: true, why: 'cell count must be a whole number of cells, 1–30' },
    P_shaft_max: POS, C_Ah: POS, C_rate: POS, I_esc: POS,
    h_ac: { min: 0, max: 1 }, Cm_r: { min: -0.3, max: 0.3 }, Cm_t: { min: -0.3, max: 0.3 },
    ce_frac: { min: 0, max: 0.5, minEx: true }, be_frac: { min: 0, max: 1, minEx: true },
    delta_up: { min: 0, max: 45 * DEG, minEx: true, why: 'elevon travel must be between 0 and 45°' },
    delta_hs: { min: 0, max: 45 * DEG, minEx: true, why: 'elevon travel must be between 0 and 45°' },
    delta_down: { min: 0, max: 45 * DEG, minEx: true, why: 'elevon travel must be between 0 and 45°' },
    f_trim_reserve: { min: 0, max: 0.9 },
    Ch_d: { min: -3, max: 0, why: 'a hinge-moment derivative is normally negative (restoring)' },
    T_servo: POS,
    V_cell_nom: { min: 2.5, max: 4.35, why: 'LiPo cell voltage is 2.5–4.35 V' }, V_cell_full: { min: 2.5, max: 4.35, why: 'LiPo cell voltage is 2.5–4.35 V' },
    V_cell_end: { min: 2.5, max: 4.35, why: 'LiPo cell voltage is 2.5–4.35 V' }, V_cell_min: { min: 2.5, max: 4.35, why: 'LiPo cell voltage is 2.5–4.35 V' },
    R_cell: { min: 0, max: 0.1, why: 'cell resistance must be ≥ 0 and realistic (< 100 mΩ)' }, R_wire: { min: 0, max: 0.1 }, R_pack: { min: 0 },
    N_p: { min: 1, max: 10, int: true, why: 'parallel count must be a whole number' },
    C_burst: POS, t_burst: POS, I_esc_burst: POS, V_esc_max: POS,
    k_inlet: EFF, k_duct: EFF, k_leak: EFF, k_fan: EFF, k_noz: EFF, k_inst: EFF,
    P_avionics: NONNEG, P_servo: NONNEG, P_payload: NONNEG, f_reserve: { min: 0, max: 1, maxEx: true },
  };

  /** Dimensions for which a negative or zero value is impossible, unless the variable is signed. */
  const POSITIVE_DIMS = new Set(['mass', 'area', 'vol', 'dens', 'visc', 'kvisc', 'charge', 'energy', 'voltage', 'rpm', 'specE']);
  const SIGNED = new Set(['m_unalloc', 'S_cb_rec', 'T_margin', 'TW_margin', 'Ixz', 'E_margin']);

  /** @param {string} code @param {string} message @param {string} [suggestion] @returns {Failure} */
  const err = (code, message, suggestion) => ({ status: 'error', code, message, suggestion });

  /**
   * Validate one SI value for variable `id` (of dimension `dim`). Returns null when acceptable.
   * @param {string} id @param {number} v @param {string} [dim] @param {string} [name]
   * @returns {Failure | null}
   */
  function input(id, v, dim, name) {
    const label = name || id;
    if (typeof v !== 'number' || !isFinite(v)) return err('E_NOT_NUMBER', `${label}: not a finite number.`, 'Enter a number.');
    const L = LIMITS[id] || (dim && POSITIVE_DIMS.has(dim) && !SIGNED.has(id) ? POS : null);
    if (!L) return null;
    const why = L.why ? ` (${L.why})` : '';
    if (L.int && !Number.isInteger(v)) return err('E_NOT_INTEGER', `${label} must be a whole number${why}.`, `Use ${Math.round(v)}.`);
    if (L.min !== undefined && (L.minEx ? v <= L.min : v < L.min)) {
      return err('E_BELOW_MIN', `${label} must be ${L.minEx ? '>' : '≥'} ${L.min}${why}.`, 'Check the sign and the unit selected beside the field.');
    }
    if (L.max !== undefined && (L.maxEx ? v >= L.max : v > L.max)) {
      return err('E_ABOVE_MAX', `${label} must be ${L.maxEx ? '<' : '≤'} ${L.max}${why}.`, 'Check the unit selected beside the field (e.g. % vs fraction, mm vs m).');
    }
    return null;
  }

  /**
   * Validate a component field (SI). null = acceptable; null values mean "unknown" and are allowed.
   * @param {string} field @param {number | null} v
   * @returns {Failure | null}
   */
  function componentField(field, v) {
    if (v === null) return null;
    if (typeof v !== 'number' || !isFinite(v)) return err('E_NOT_NUMBER', `${field}: not a finite number.`, 'Enter a number or leave blank.');
    if (field === 'mass' && v < 0) return err('E_NEG_MASS', 'Mass cannot be negative.', 'Enter 0 for an item that is not fitted.');
    if ((field === 'L' || field === 'W' || field === 'H') && v <= 0) return err('E_BAD_DIM', 'Envelope dimensions must be greater than zero.', 'Leave blank if unknown.');
    if ((field === 'x' || field === 'y' || field === 'z') && Math.abs(v) > 5) {
      return err('E_POS_RANGE', 'Station more than 5 m from the datum: outside a reasonable geometry range for this aircraft.', 'Stations are in mm from the nose datum.');
    }
    return null;
  }

  return { LIMITS, input, componentField };
})();
if (typeof module === 'object' && module.exports) module.exports = Validation;
