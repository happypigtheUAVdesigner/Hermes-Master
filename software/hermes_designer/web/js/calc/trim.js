// @ts-check
'use strict';
/* Longitudinal trim and control authority (tailless / BWB, low-order).
 *
 * Sign convention: x aft from the nose datum; SM = (x_np − x_cg)/c̄ (> 0 stable); elevon δ > 0 trailing edge DOWN;
 * Cm > 0 nose up. About the CG:  Cm = Cm₀ − SM·CL + Cm_δ·δ,  Cm_δ = −CL_δ·(x_e − x_cg)/c̄ (< 0 when the elevon is aft).
 * Trim: δ = (SM·CL − Cm₀)/Cm_δ. Required elevon pitching moment = SM·CL − Cm₀ (what the elevons must supply).
 * Authority: nose-up (TE-up) travel δ_up, nose-down (TE-down) travel δ_down;
 *   remaining nose-up = δ_up + δ, remaining nose-down = δ_down − δ.
 * Trim-drag penalty (low-order): ΔCD ≈ K·(CL_δ·δ)² + 0.9·(c_f/c)^1.38·(S_flap/S)·sin²δ   (induced share of the elevon
 * lift + Young's plain-flap profile-drag increment). Every result inherits the neutral-point source and the
 * fidelity of Cm₀ (empirical Panknin unless imported).
 *
 * Cell classes, in priority order (the first that applies is shown):
 *   unknown → invalid (model range) → belowStall → unstable → untrimmable → outsideCG → nearLimit → belowTarget → ok */
var TrimCalc = (function () {
  /** @typedef {import('../types').Values} Values */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('./flight.js')} */
  const F = req ? require('./flight.js') : g.FlightCalc;
  /** @type {typeof import('../aero.js')} */
  const A = req ? require('../aero.js') : g.Aero;

  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);

  const CLASSES = Object.freeze({
    ok: { label: 'Stable and trimmable', sym: '✓', color: '#16a34a' },
    belowTarget: { label: 'Stable, below preferred static-margin target', sym: '◐', color: '#84cc16' },
    nearLimit: { label: 'Stable but near the elevon limit', sym: '!', color: '#eab308' },
    outsideCG: { label: 'Outside the permitted CG envelope', sym: '⊘', color: '#f97316' },
    untrimmable: { label: 'Untrimmable (elevon limit exceeded)', sym: '✗', color: '#dc2626' },
    unstable: { label: 'Statically unstable (SM ≤ 0)', sym: '⚠', color: '#7f1d1d' },
    belowStall: { label: 'Below stall / minimum valid speed', sym: '↓', color: '#64748b' },
    invalid: { label: "Outside the aerodynamic model's validity", sym: '∅', color: '#475569' },
    unknown: { label: 'Unknown — required data missing', sym: '?', color: '#a1a1aa' },
  });

  /** Inputs the trim model needs. */
  const NEEDS = ['x_np', 'MAC', 'Cm0_w', 'CL_de', 'x_e', 'delta_up', 'delta_down', 'W', 'S_ref', 'rho', 'CLmax'];

  /**
   * Trim at one speed, CG and load factor.
   * @param {Values} v @param {{ V: number, xcg: number, n?: number, m?: number }} c
   */
  function at(v, c) {
    const missing = NEEDS.filter(k => !fin(v[k]));
    const p = F.evaluate(v, { V: c.V, xcg: c.xcg, n: c.n, m: c.m, noPropulsion: true });
    const SM = fin(v.x_np) && fin(v.MAC) ? (v.x_np - c.xcg) / v.MAC : null;
    if (missing.length || SM === null) return { cls: 'unknown', missing, p, SM, CL: p.CL };
    const CL = p.CL;
    const CmD = -v.CL_de * (v.x_e - c.xcg) / v.MAC;
    const CmReq = SM * CL - v.Cm0_w;
    const delta = CmReq / CmD;
    const remUp = v.delta_up + delta, remDown = v.delta_down - delta;
    const reserve = fin(v.f_trim_reserve) ? v.f_trim_reserve : 0.2;
    const q = p.q;
    const cfc = fin(v.cf_loc) ? v.cf_loc : 0.25, sfl = fin(v.S_fl) ? v.S_fl / v.S_ref : 0.2;
    const dCD = (fin(v.K) ? v.K * Math.pow(v.CL_de * delta, 2) : 0) + 0.9 * Math.pow(cfc, 1.38) * sfl * Math.pow(Math.sin(delta), 2);
    const Dtrim = q * v.S_ref * dCD;
    let cls = 'ok', limiting = '';
    if (p.machInvalid) { cls = 'invalid'; limiting = `M ${p.M.toFixed(2)} ≥ ${F.MACH_LIMIT}`; }
    else if (p.belowStall) { cls = 'belowStall'; limiting = `CL ${CL.toFixed(2)} > CL_max ${v.CLmax.toFixed(2)}`; }
    else if (SM <= 0) { cls = 'unstable'; limiting = `SM ${(SM * 100).toFixed(1)} %`; }
    else if (remUp < 0 || remDown < 0) { cls = 'untrimmable'; limiting = remUp < 0 ? `needs ${((-delta) / A.DEG).toFixed(1)}° TE-up > δ_up ${(v.delta_up / A.DEG).toFixed(0)}°` : `needs ${(delta / A.DEG).toFixed(1)}° TE-down > δ_down ${(v.delta_down / A.DEG).toFixed(0)}°`; }
    else if ((fin(v.x_cg_fwd) && c.xcg < v.x_cg_fwd - 1e-9) || (fin(v.x_cg_aft) && c.xcg > v.x_cg_aft + 1e-9)) { cls = 'outsideCG'; limiting = c.xcg < v.x_cg_fwd ? 'forward of the forward CG limit' : 'aft of the aft CG limit'; }
    else if (remUp < reserve * v.delta_up || remDown < reserve * v.delta_down) { cls = 'nearLimit'; limiting = remUp < reserve * v.delta_up ? 'little nose-up authority left' : 'little nose-down authority left'; }
    else if (fin(v.SM_tgt) && SM < v.SM_tgt - 1e-12) { cls = 'belowTarget'; limiting = `SM ${(SM * 100).toFixed(1)} % < target ${(v.SM_tgt * 100).toFixed(1)} %`; }
    return { cls, limiting, p, SM, CL, CmReq, CmD, delta, remUp, remDown, dCD, Dtrim, DtrimPct: p.D > 0 ? Dtrim / p.D : null, missing: [] };
  }

  /**
   * Speed × CG map.
   * @param {Values} v @param {{ Vmin?: number, Vmax?: number, nV?: number, xmin?: number, xmax?: number, nX?: number, m?: number }} [o]
   */
  function map(v, o) {
    const opt = o || {};
    const Vs = fin(v.Vs) ? v.Vs : 20;
    const Vmin = opt.Vmin || Vs * 0.8, Vmax = opt.Vmax || (fin(v.V_D) ? v.V_D : (fin(v.V_tgt) ? v.V_tgt * 1.25 : 180));
    const cbar = fin(v.MAC) ? v.MAC : 0.14;
    const ref = fin(v.x_np) ? v.x_np : (fin(v.x_cg) ? v.x_cg : 0.3);
    const xmin = opt.xmin || (fin(v.x_cg_fwd) ? Math.min(v.x_cg_fwd, ref - 0.35 * cbar) - 0.05 * cbar : ref - 0.4 * cbar);
    const xmax = opt.xmax || ref + 0.08 * cbar;
    const nV = opt.nV || 24, nX = opt.nX || 18;
    const Vs_ = Array.from({ length: nV }, (_, i) => Vmin + (Vmax - Vmin) * i / (nV - 1));
    const Xs = Array.from({ length: nX }, (_, j) => xmin + (xmax - xmin) * j / (nX - 1));
    const cells = Xs.map(x => Vs_.map(V => at(v, { V, xcg: x, m: opt.m })));
    /** @type {Record<string, number>} */
    const counts = {};
    for (const row of cells) for (const c of row) counts[c.cls] = (counts[c.cls] || 0) + 1;
    return { Vs: Vs_, Xs, cells, counts };
  }

  /**
   * Named operational conditions, each evaluated at the forward-most and aft-most loading CG.
   * @param {Values} v @param {{ name: string, kind: string, V: number | null }[]} [missionRows] @param {boolean} [vto] vertical take-off
   */
  function conditions(v, missionRows, vto) {
    const rows = missionRows || [];
    const segV = (/** @type {string} */ kind) => { const r = rows.find(x => x.kind === kind && fin(x.V)); return r ? r.V : null; };
    const Vs = fin(v.Vs) ? v.Vs : null;
    /** @type {{ key: string, name: string, V: number | null, n: number, note: string, na?: string, unk?: string }[]} */
    const defs = [
      vto ? { key: 'launch', name: 'Vertical take-off, hover and transition', V: null, n: 1, note: 'tail-sitter', unk: 'Not modelled: hover and transition attitude control of a tail-sitter (the elevons sit outside the fan exhaust, so they have little authority at zero airspeed). Needs thrust vectoring, jet vanes or exhaust-blown surfaces, and a dedicated analysis/test.' }
        : { key: 'launch', name: 'Launch (catapult exit)', V: fin(v.V_launch) ? v.V_launch : null, n: 1, note: 'k_L·V_s at CL_max/k_L²' },
      { key: 'rotation', name: 'Rotation', V: null, n: 1, note: '', na: 'Not applicable: catapult launch has no ground rotation.' },
      { key: 'recovery', name: 'Low-speed recovery', V: Vs !== null ? 1.2 * Vs : null, n: 1.2, note: '1.2·V_s with a 1.2 g pull' },
      { key: 'loiter', name: 'Loiter', V: fin(v.V_best_end) ? v.V_best_end : segV('loiter'), n: 1, note: 'best-endurance speed' },
      { key: 'cruise', name: 'Cruise', V: segV('cruise') || (fin(v.V_best_range) ? v.V_best_range : null), n: 1, note: 'mission cruise segment or best-range speed' },
      { key: 'dash', name: 'High-speed dash', V: fin(v.V_tgt) ? v.V_tgt : null, n: 1, note: 'target speed' },
      { key: 'descent', name: 'Descent', V: segV('descent'), n: 1, note: 'mission descent segment' },
      { key: 'dive', name: 'Dive recovery', V: fin(v.V_D) ? v.V_D : null, n: fin(v.n_lim) ? v.n_lim : 1, note: 'V_D with a limit-load pull-up' },
      { key: 'approach', name: 'Landing / recovery approach', V: Vs !== null ? 1.3 * Vs : null, n: 1, note: '1.3·V_s' },
    ];
    /** @type {{ tag: string, x: number }[]} */
    const cgs = [];
    if (fin(v.x_env_fwd) && fin(v.x_env_aft)) cgs.push({ tag: 'fwd-most loading', x: v.x_env_fwd }, { tag: 'aft-most loading', x: v.x_env_aft });
    else if (fin(v.x_cg)) cgs.push({ tag: 'current CG', x: v.x_cg });
    else if (fin(v.x_cg_tgt)) cgs.push({ tag: 'target CG (no layout)', x: v.x_cg_tgt });
    return defs.map(d => {
      if (d.na) return Object.assign({}, d, { results: [], status: 'na' });
      if (d.unk) return Object.assign({}, d, { results: [], status: 'unknown', na: d.unk });
      if (d.V === null || !cgs.length) return Object.assign({}, d, { results: [], status: 'unknown' });
      const results = cgs.map(c => Object.assign({ cg: c }, at(v, { V: /** @type {number} */ (d.V), xcg: c.x, n: d.n })));
      const worst = ['unknown', 'invalid', 'belowStall', 'unstable', 'untrimmable', 'outsideCG', 'nearLimit', 'belowTarget', 'ok'].find(k => results.some(r => r.cls === k)) || 'unknown';
      const status = worst === 'ok' || worst === 'belowTarget' ? 'pass' : worst === 'nearLimit' ? 'warning' : worst === 'unknown' ? 'unknown' : 'fail';
      return Object.assign({}, d, { results, worst, status });
    });
  }

  return { CLASSES, NEEDS, at, map, conditions };
})();
if (typeof module === 'object' && module.exports) module.exports = TrimCalc;
