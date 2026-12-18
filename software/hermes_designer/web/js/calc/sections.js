// @ts-check
'use strict';
/* Spanwise section analysis: Reynolds and Mach number by station, section properties from the airfoil library,
 * Schrenk span loading with a local-cl vs section-Cl_max check, and the explicit "apply section data" values.
 *
 *   Re(y) = V·c(y)/ν,   M = V/a
 * Section data are interpolated in log(Re) (Airfoils.interpolate); every extrapolation is reported.
 * Wing values derived from 2-D data use the low-order relations already in the model (L1 Helmbold/DATCOM with
 * η = Clα/2π, L3 CL_max = 0.9·Cl_max·cosΛ_c/4). Both are high-aspect-ratio assumptions: for AR below 4 a warning
 * says so and the results stay "estimated". */
var SectionCalc = (function () {
  /** @typedef {import('../types').Values} Values */
  /** @typedef {import('../types').PlanStation} PlanStation */
  /** @typedef {import('../types').Airfoil} Airfoil */
  /** @typedef {import('../types').DesignStateV3} DesignStateV3 */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('../planform.js')} */
  const Plan = req ? require('../planform.js') : g.Planform;
  /** @type {typeof import('../airfoils.js')} */
  const AF = req ? require('../airfoils.js') : g.Airfoils;

  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);
  const LOW_AR = 4;

  /**
   * Stations in use: the multi-panel definition when active, otherwise the equivalent of the solved trapezoid.
   * @param {DesignStateV3} state @param {Values} v
   * @returns {{ stations: PlanStation[], mode: 'panels' | 'trapezoid' } | null}
   */
  function stations(state, v) {
    const pf = state.planform;
    if (pf && pf.enabled && !Plan.validate(pf.stations).length) return { stations: pf.stations, mode: 'panels' };
    if (['b', 'c_r', 'c_t', 'sweep_LE', 'x_apex'].every(k => fin(v[k]))) {
      return { stations: Plan.fromTrapezoid({ b: v.b, c_r: v.c_r, c_t: v.c_t, sweep_LE: v.sweep_LE, x_apex: v.x_apex, theta_w: fin(v.theta_w) ? v.theta_w : 0 }), mode: 'trapezoid' };
    }
    return null;
  }

  /** @param {Airfoil[]} lib @param {string} id */
  const find = (lib, id) => lib.find(a => a.id === id) || null;

  /**
   * Reynolds/Mach and section properties per station, at the target speed and at stall speed.
   * @param {PlanStation[]} st @param {Values} v @param {Airfoil[]} lib
   */
  function table(st, v, lib) {
    const nu = fin(v.nu) ? v.nu : (fin(v.mu) && fin(v.rho) ? v.mu / v.rho : null);
    return st.map(s => {
      const af = find(lib, s.airfoil);
      /** @param {number | undefined} V */
      const at = V => {
        if (!fin(V) || nu === null) return null;
        const Re = V * s.c / nu, M = fin(v.a) ? V / v.a : 0;
        const sec = af ? AF.interpolate(af, Re, M) : null;
        return { V, Re, M, sec };
      };
      return { s, af, tgt: at(v.V_tgt), stall: at(v.Vs) };
    });
  }

  /**
   * Schrenk loading at a wing CL with the local cl compared with the section Cl_max at the stall-speed Re.
   * Twist and sweep effects are NOT included in the loading.
   * @param {PlanStation[]} st @param {number} CL @param {Values} v @param {Airfoil[]} lib
   */
  function loading(st, CL, v, lib) {
    const L = Plan.schrenk(st, CL, 40);
    const nu = fin(v.nu) ? v.nu : null;
    const pts = L.points.map(p => {
      const loc = Plan.at(st, p.y);
      const af = find(lib, loc.airfoil);
      let clmax = null;
      if (af && nu !== null && fin(v.Vs)) {
        const r = AF.interpolate(af, v.Vs * loc.c / nu, fin(v.a) ? v.Vs / v.a : 0);
        if (r.ok) clmax = r.props.Clmax;
      }
      return Object.assign({}, p, { clmax, exceeds: clmax !== null && p.cl > clmax });
    });
    const first = pts.find(p => p.exceeds);
    return { S: L.S, b: L.b, CL, points: pts, firstExceed: first ? first.y : null };
  }

  /**
   * Values the airfoil data would give the model (not applied until the user confirms).
   * @param {PlanStation[]} st @param {Values} v @param {Airfoil[]} lib
   * @returns {{ ok: boolean, values: Record<string, number>, basis: Record<string, string>, warnings: string[] }}
   */
  function apply(st, v, lib) {
    /** @type {Record<string, number>} */ const values = {};
    /** @type {Record<string, string>} */ const basis = {};
    /** @type {string[]} */ const warnings = [];
    const nu = fin(v.nu) ? v.nu : null;
    if (nu === null || !fin(v.Vs) || !fin(v.V_tgt) || !fin(v.MAC)) return { ok: false, values, basis, warnings: ['Needs ν, V_s, V_tgt and MAC to pick the section Reynolds numbers.'] };
    const g0 = Plan.geometry(st);
    const midAf = Plan.at(st, fin(v.y_MAC) ? v.y_MAC : g0.yMAC).airfoil;
    /** @param {string} id @param {number} Re @param {number} M @param {string} where */
    const sec = (id, Re, M, where) => {
      const af = find(lib, id);
      if (!af) { warnings.push(`${where}: airfoil "${id}" is not in the library.`); return null; }
      const r = AF.interpolate(af, Re, M);
      r.warnings.forEach(w => warnings.push(`${where}: ${w}`));
      return r.ok ? { af, p: r.props } : null;
    };
    const a = fin(v.a) ? v.a : 340;
    const st1 = sec(midAf, v.Vs * v.MAC / nu, v.Vs / a, 'MAC at V_s');
    if (st1) { values.Cl_max2D = st1.p.Clmax; basis.Cl_max2D = `${st1.af.name}, Re ${(v.Vs * v.MAC / nu).toExponential(2)} (MAC at V_s)`; }
    const st2 = sec(midAf, v.V_tgt * v.MAC / nu, v.V_tgt / a, 'MAC at V_tgt');
    if (st2 && fin(st2.p.Cla)) { values.eta_a = st2.p.Cla / (2 * Math.PI); basis.eta_a = `Clα ${st2.p.Cla.toFixed(3)}/rad ÷ 2π (${st2.af.name}, Re ${(v.V_tgt * v.MAC / nu).toExponential(2)})`; }
    const root = st[0], tip = st[st.length - 1];
    const r = sec(root.airfoil, v.V_tgt * root.c / nu, v.V_tgt / a, 'root at V_tgt');
    if (r && fin(r.p.Cm0)) { values.Cm_r = r.p.Cm0; basis.Cm_r = `${r.af.name} Cm at Cl = 0`; }
    const t = sec(tip.airfoil, v.V_tgt * tip.c / nu, v.V_tgt / a, 'tip at V_tgt');
    if (t && fin(t.p.Cm0)) { values.Cm_t = t.p.Cm0; basis.Cm_t = `${t.af.name} Cm at Cl = 0`; }
    const rf = find(lib, root.airfoil), tf = find(lib, tip.airfoil);
    if (rf && fin(rf.tc)) { values.tc_r = rf.tc; basis.tc_r = `${rf.name} geometry`; }
    if (tf && fin(tf.tc)) { values.tc_t = tf.tc; basis.tc_t = `${tf.name} geometry`; }
    if (rf && fin(rf.xc_m)) { values.xc_m = rf.xc_m; basis.xc_m = `${rf.name} geometry`; }
    if (g0.AR < LOW_AR) warnings.push(`Aspect ratio ${g0.AR.toFixed(2)} < ${LOW_AR}: turning 2-D section data into wing CLα (Helmbold/DATCOM) and CL_max (0.9·Cl_max·cosΛ) is a high-aspect-ratio correction and is unreliable for this low-AR blended wing. Results stay "estimated"; replace with AVL/XFLR5 or test data.`);
    return { ok: Object.keys(values).length > 0, values, basis, warnings };
  }

  return { stations, table, loading, apply, LOW_AR };
})();
if (typeof module === 'object' && module.exports) module.exports = SectionCalc;
