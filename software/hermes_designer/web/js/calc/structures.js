// @ts-check
'use strict';
/* Preliminary structural loads and sizing — CONCEPTUAL ANALYSIS, NOT CERTIFICATION OR MANUFACTURING APPROVAL.
 *
 * Loads.  L = n·W on the whole planform (no inertia relief: conservative for bending). Limit load = the load factor
 * of the case; ultimate load = FS_ult × limit (FS_ult is the structural safety factor, not an aerodynamic margin
 * or a model-uncertainty allowance). Half-wing running load w(y) = n·W·ℓ(y) with ∫₀^{b/2} ℓ dy = ½:
 *   elliptic  ℓ = (4/πb)·√(1 − (2y/b)²)
 *   Schrenk   ℓ = c·cl/(CL·S) (Planform.schrenk)
 * Shear V(y) = ∫_y^{b/2} w dη; bending M(y) = ∫_y^{b/2} V dη (trapezoidal integration, cantilever from the centreline).
 *
 * Spar (bending carried by the spar only; the skin's bending contribution is ignored — conservative for stress):
 *   tube:  I = π(D⁴ − d⁴)/64, σ = M·(D/2)/I, τ = 2V/A (thin-walled tube, max transverse shear)
 *   caps:  h = k_depth·(t/c)·c,  I = 2[w_c·t_c³/12 + w_c·t_c·((h − t_c)/2)²],  σ = M·(h/2)/I,  web τ = V/(h·t_web)
 * Deflection: EI·δ'' = M, clamped at the centreline. Serviceability at limit load; guide limits 5 % (warning) and
 * 10 % (fail) of the semispan.
 * Torsion about the spar axis (nose-up positive): m_t = w·(x_s − ¼)·c + q·c²·Cm₀(y). Closed skin box (Bredt–Batho):
 *   A_enc ≈ 0.68·(t/c)·c², perimeter ≈ 2.04·c, J = 4A²·t_skin/perimeter (+ tube J = π(D⁴ − d⁴)/32)
 *   skin shear τ = T/(2·A_enc·t_skin); twist θ(y) = ∫₀^y T/GJ dη.
 * Control reversal (typical-section estimate at the elevon, thin-airfoil flap coefficients):
 *   cosθ_h = 2c_f/c − 1, c_lδ = 2(π − θ_h + sinθ_h), c_mδ = −½·sinθ_h·(1 − cosθ_h)
 *   q_R = (GJ/y_e)·c_lδ / (c²·b_e·c_lα·|c_mδ|)
 * Mount loads: vertical n·m·g, longitudinal max(thrust, m·a_cat·g) for the EDF and m·a_cat·g for the battery.
 * Everything not modelled is listed as UNCHECKED; flutter is never cleared by this module. */
var StructCalc = (function () {
  /** @typedef {import('../types').Values} Values */
  /** @typedef {import('../types').PlanStation} PlanStation */
  /** @typedef {import('../types').Airfoil} Airfoil */
  /** @typedef {import('../types').StructureDef} StructureDef */
  /** @typedef {import('../types').Material} Material */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('../planform.js')} */
  const Plan = req ? require('../planform.js') : g.Planform;
  const G0 = 9.80665;
  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);

  const FLUTTER_TEXT = 'Dedicated aeroelastic analysis and ground/flight flutter testing required.';
  /** Guide limits used for warnings (preliminary; not requirements). */
  const LIMITS = Object.freeze({
    DEFL_WARN: 0.05, DEFL_FAIL: 0.10, // tip deflection / semispan at limit load
    TWIST_WARN: 1 * Math.PI / 180, TWIST_FAIL: 3 * Math.PI / 180, // tip twist at limit load
    Q_HIGH: 10e3, // Pa
    REVERSAL_WARN: 0.5, // q_D/q_R
    MS_WARN: 0.15, // margin of safety below which a check is a warning
  });
  const UNCHECKED = ['Joints', 'Fasteners', 'Adhesive bonds', 'Local stress concentrations (cut-outs, mount inserts, hatch edges)', 'Skin buckling', 'Panel buckling', 'Fatigue', 'Impact damage (launch, recovery, handling)'];

  /** Typical handbook values for preliminary sizing — replace with supplier or test data. */
  function materials() {
    const src = 'Typical handbook value for preliminary sizing — replace with supplier/test data';
    /** @type {Material[]} */
    const m = [
      { id: 'cf_ud', name: 'Carbon/epoxy UD pultruded (rod/tube, axial)', E: 120e9, G: 5e9, sig_t: 1500e6, sig_c: 1000e6, tau: 60e6, rho: 1550, source: src, status: 'estimated' },
      { id: 'cf_woven', name: 'Carbon/epoxy woven 0/90', E: 55e9, G: 4e9, sig_t: 500e6, sig_c: 450e6, tau: 70e6, rho: 1500, source: src, status: 'estimated' },
      { id: 'cf_pm45', name: 'Carbon/epoxy woven ±45 (torsion skins/webs)', E: 18e9, G: 16e9, sig_t: 200e6, sig_c: 180e6, tau: 180e6, rho: 1500, source: src, status: 'estimated' },
      { id: 'gf_woven', name: 'Glass/epoxy woven', E: 20e9, G: 3.5e9, sig_t: 300e6, sig_c: 250e6, tau: 50e6, rho: 1900, source: src, status: 'estimated' },
      { id: 'al6061', name: 'Aluminium 6061-T6 (yield values)', E: 69e9, G: 26e9, sig_t: 276e6, sig_c: 276e6, tau: 160e6, rho: 2700, source: src, status: 'estimated' },
      { id: 'balsa', name: 'Balsa, medium density (along grain)', E: 3.5e9, G: 0.15e9, sig_t: 15e6, sig_c: 10e6, tau: 2e6, rho: 150, source: src, status: 'estimated' },
    ];
    return m;
  }

  /** @returns {StructureDef} */
  function defaults() {
    return {
      distribution: 'schrenk',
      spar: { type: 'tube', xc: 0.30, D: 0.012, t: 0.001, capW: 0.012, capT: 0.001, webT: 0.0006, depthFrac: 0.85 },
      sparMat: 'cf_ud', webMat: 'cf_pm45', skinMat: 'gf_woven', skinT: 0.0003,
      materials: materials(),
      mounts: { edf: { allowZ: null, allowX: null, source: '' }, batt: { allowZ: null, allowX: null, source: '' } },
      linkRatio: 1,
      status: 'assumed', source: '',
    };
  }

  /** @param {StructureDef} sd @param {string} id */
  const mat = (sd, id) => sd.materials.find(m => m.id === id) || null;

  /**
   * Thickness ratio along the span: airfoil geometry per station if known, else linear (t/c)_r → (t/c)_t, else t/c.
   * @param {PlanStation[]} st @param {Airfoil[]} lib @param {Values} v @param {number} y
   */
  function tcAt(st, lib, v, y) {
    const half = st[st.length - 1].y, loc = Plan.at(st, y);
    const af = lib.find(a => a.id === loc.airfoil);
    if (af && fin(af.tc)) return af.tc;
    if (fin(v.tc_r) && fin(v.tc_t)) return v.tc_r + (v.tc_t - v.tc_r) * y / half;
    return fin(v.tc) ? v.tc : null;
  }

  /**
   * Beam solution for one load case.
   * @param {{ st: PlanStation[], lib: Airfoil[], v: Values, sd: StructureDef, n: number, q: number, N?: number }} o
   */
  function beam(o) {
    const { st, lib, v, sd, n, q } = o;
    const N = o.N || 80;
    const geo = Plan.geometry(st), half = geo.b / 2;
    const W = v.W;
    const sp = sd.spar, M1 = mat(sd, sd.sparMat), Mw = mat(sd, sd.webMat), Ms = mat(sd, sd.skinMat);
    const CL = n * W / (Math.max(q, 1e-9) * geo.S);
    const shape = sd.distribution === 'elliptic'
      ? (/** @type {number} */ y) => 4 / (Math.PI * geo.b) * Math.sqrt(Math.max(0, 1 - Math.pow(2 * y / geo.b, 2)))
      : (() => { const S = Plan.schrenk(st, 1, N); return (/** @type {number} */ y) => { const k = Math.min(N, Math.round(y / half * N)); return S.points[k].ccl / geo.S; }; })();
    const ys = Array.from({ length: N + 1 }, (_, i) => half * i / N);
    const pts = ys.map(y => {
      const loc = Plan.at(st, y), c = loc.c, tc = tcAt(st, lib, v, y);
      const cm0 = fin(v.Cm_r) && fin(v.Cm_t) ? v.Cm_r + (v.Cm_t - v.Cm_r) * y / half : 0;
      const w = n * W * shape(y);
      const mt = w * (sp.xc - 0.25) * c + q * c * c * cm0;
      return { y, c, tc, w, mt, V: 0, M: 0, T: 0, EI: NaN, GJ: NaN, sigma: NaN, tau: NaN, tauSkin: NaN, slope: 0, defl: 0, twist: 0 };
    });
    for (let i = N - 1; i >= 0; i--) {
      const dy = ys[i + 1] - ys[i], a = pts[i], b = pts[i + 1];
      a.V = b.V + dy * (a.w + b.w) / 2;
      a.T = b.T + dy * (a.mt + b.mt) / 2;
    }
    for (let i = N - 1; i >= 0; i--) pts[i].M = pts[i + 1].M + (ys[i + 1] - ys[i]) * (pts[i].V + pts[i + 1].V) / 2;
    const tube = sp.type === 'tube';
    for (const p of pts) {
      if (tube) {
        const d = sp.D - 2 * sp.t;
        if (sp.D > 0 && d >= 0) {
          const I = Math.PI * (Math.pow(sp.D, 4) - Math.pow(d, 4)) / 64, A = Math.PI * (sp.D * sp.D - d * d) / 4;
          if (M1) { p.EI = M1.E * I; p.sigma = p.M * (sp.D / 2) / I; p.tau = 2 * p.V / A; }
        }
      } else if (p.tc !== null) {
        const h = sp.depthFrac * p.tc * p.c;
        if (h > 2 * sp.capT) {
          const I = 2 * (sp.capW * Math.pow(sp.capT, 3) / 12 + sp.capW * sp.capT * Math.pow((h - sp.capT) / 2, 2));
          if (M1) { p.EI = M1.E * I; p.sigma = p.M * (h / 2) / I; }
          if (sp.webT > 0) p.tau = p.V / (h * sp.webT);
        }
      }
      let GJ = 0;
      if (Ms && p.tc !== null && sd.skinT > 0) {
        const A = 0.68 * p.tc * p.c * p.c, per = 2.04 * p.c;
        GJ += Ms.G * 4 * A * A * sd.skinT / per;
        p.tauSkin = p.T / (2 * A * sd.skinT);
      }
      if (tube && M1 && sp.D > 0) GJ += M1.G * Math.PI * (Math.pow(sp.D, 4) - Math.pow(sp.D - 2 * sp.t, 4)) / 32;
      p.GJ = GJ > 0 ? GJ : NaN;
    }
    for (let i = 1; i <= N; i++) {
      const a = pts[i - 1], b = pts[i], dy = ys[i] - ys[i - 1];
      b.slope = a.slope + dy * (a.M / a.EI + b.M / b.EI) / 2;
      b.defl = a.defl + dy * (a.slope + b.slope) / 2;
      b.twist = a.twist + dy * (a.T / a.GJ + b.T / b.GJ) / 2;
    }
    const absMax = (/** @type {(p: typeof pts[0]) => number} */ k) => pts.reduce((m, p) => (fin(k(p)) && Math.abs(k(p)) > Math.abs(m.x) ? { x: k(p), y: p.y } : m), { x: 0, y: 0 });
    return {
      n, q, CL, pts, half, S: geo.S,
      root: pts[0], tip: pts[N],
      sigmaMax: absMax(p => p.sigma), tauMax: absMax(p => p.tau), tauSkinMax: absMax(p => p.tauSkin),
      deflTip: pts[N].defl, twistTip: pts[N].twist,
    };
  }

  /**
   * Status of a strength check. applied = limit value; allowable from material; FS = ultimate factor.
   * @param {number | null} limit @param {number | null} allow @param {number} FS
   */
  function margin(limit, allow, FS) {
    if (!fin(limit) || !fin(allow) || allow <= 0) return { ult: fin(limit) ? FS * limit : null, fs: null, ms: null, status: 'unknown' };
    const L = Math.abs(limit), ult = FS * L;
    if (L === 0) return { ult: 0, fs: Infinity, ms: Infinity, status: 'pass' };
    const ms = allow / ult - 1;
    return { ult, fs: allow / L, ms, status: ms < 0 ? 'fail' : ms < LIMITS.MS_WARN ? 'warning' : 'pass' };
  }

  /**
   * Full conceptual structural analysis.
   * @param {{ sd: StructureDef, v: Values, stations: PlanStation[] | null, lib: Airfoil[], edf?: { m: number } | null, batt?: { m: number } | null }} o
   */
  function analyse(o) {
    const { sd, v, stations, lib } = o;
    /** @type {string[]} */ const needs = [];
    if (!stations) needs.push('wing planform (b, c_r, c_t, Λ_LE, x_apex or stations)');
    for (const k of ['W', 'rho', 'V_D', 'FS_ult']) if (!fin(v[k])) needs.push(k);
    if (!fin(v.n_design) && !fin(v.n_lim)) needs.push('n_lim');
    if (needs.length || !stations) return { ok: /** @type {false} */ (false), needs };
    const FS = v.FS_ult;
    const nPos = fin(v.n_design) ? v.n_design : v.n_lim;
    const nNeg = fin(v.n_neg) ? v.n_neg : -0.4 * (fin(v.n_lim) ? v.n_lim : nPos);
    const qD = 0.5 * v.rho * v.V_D * v.V_D;
    const VA = fin(v.V_A) ? v.V_A : v.V_D;
    const cases = [
      { key: 'A', name: `Positive manoeuvre/gust at V_A (n = ${nPos.toFixed(2)})`, n: nPos, V: VA },
      { key: 'D', name: `Positive at V_D (n = ${nPos.toFixed(2)})`, n: nPos, V: v.V_D },
      { key: 'G', name: `Negative at V_D (n = ${nNeg.toFixed(2)})`, n: nNeg, V: v.V_D },
    ].map(c => Object.assign(c, { r: beam({ st: stations, lib, v, sd, n: c.n, q: 0.5 * v.rho * c.V * c.V }) }));
    const M1 = mat(sd, sd.sparMat), Mw = mat(sd, sd.webMat), Ms = mat(sd, sd.skinMat);
    /** @type {string[]} */ const warnings = [];
    /** @type {any[]} */ const checks = [];
    const assume = sd.distribution === 'elliptic' ? 'Elliptic lift, no inertia relief' : 'Schrenk lift, no inertia relief';
    /** @param {string} item @param {string} caseName @param {number | null} limit @param {number | null} allow @param {string} unit @param {string} assumptions @param {Material | null} m @param {string} validity */
    const add = (item, caseName, limit, allow, unit, assumptions, m, validity) => {
      const mg = margin(limit, allow, FS);
      checks.push({ item, case: caseName, limit, ultimate: mg.ult, applied: limit, allowable: allow, unit, fs: mg.fs, ms: mg.ms, status: mg.status, assumptions, matSource: m ? `${m.name} — ${m.source}` : 'not defined', validity });
      if (mg.status === 'fail') warnings.push(`Negative margin: ${item} (${caseName}), MS = ${mg.ms !== null ? (mg.ms * 100).toFixed(0) : '?'} %.`);
      return mg;
    };
    // governing positive / negative cases for bending
    for (const c of cases.filter(k => k.key !== 'D')) {
      const r = c.r;
      const comp = c.n > 0 ? 'upper surface in compression' : 'lower surface in compression';
      add(`Spar bending stress (compression, max at y = ${(r.sigmaMax.y * 1000).toFixed(0)} mm)`, c.name, r.sigmaMax.x, M1 ? M1.sig_c : null, 'stress', `${assume}; bending on spar only; ${comp}`, M1, 'Engineering beam theory; valid for a slender spar away from joints');
      add(`Spar bending stress (tension, max at y = ${(r.sigmaMax.y * 1000).toFixed(0)} mm)`, c.name, r.sigmaMax.x, M1 ? M1.sig_t : null, 'stress', `${assume}; bending on spar only`, M1, 'Engineering beam theory');
      const sm = sd.spar.type === 'tube' ? M1 : Mw;
      add(sd.spar.type === 'tube' ? 'Spar transverse shear (thin tube)' : 'Spar web shear', c.name, r.tauMax.x, sm ? sm.tau : null, 'stress', sd.spar.type === 'tube' ? 'τ = 2V/A' : 'Web carries all shear, τ = V/(h·t_web)', sm, 'Thin-walled section');
    }
    const D = cases[1].r;
    add('Skin torsional shear (Bredt–Batho)', cases[1].name, D.tauSkinMax.x, Ms ? Ms.tau : null, 'stress', 'Closed skin box A ≈ 0.68(t/c)c²; no cut-outs', Ms, 'Only valid for a closed, un-cut skin; hatches and elevon cut-outs are unchecked');
    for (const m of [[M1, 'spar'], [Mw, 'web'], [Ms, 'skin']]) if (!m[0]) warnings.push(`Missing material properties: ${m[1]}.`);
    if (M1 && D.sigmaMax.x !== 0 && Math.abs(D.sigmaMax.x) * FS > (M1.sig_c || 0)) warnings.push('Excessive spar stress at ultimate load.');

    // serviceability (limit load)
    const A = cases[0].r;
    const deflRatio = fin(A.deflTip) ? Math.abs(A.deflTip) / A.half : null;
    const twist = fin(D.twistTip) ? D.twistTip : null;
    /** @type {any[]} */ const service = [];
    const sv = (/** @type {string} */ item, /** @type {number | null} */ x, /** @type {number} */ w, /** @type {number} */ f, /** @type {string} */ unit, /** @type {number} */ scale, /** @type {string} */ note) => {
      const status = x === null ? 'unknown' : Math.abs(x) > f ? 'fail' : Math.abs(x) > w ? 'warning' : 'pass';
      service.push({ item, value: x === null ? null : x * scale, warn: w * scale, fail: f * scale, unit, status, note });
      return status;
    };
    if (sv('Tip deflection / semispan at limit load (case A)', deflRatio, LIMITS.DEFL_WARN, LIMITS.DEFL_FAIL, '%', 100, 'Spar EI only, clamped at the centreline') !== 'pass' && deflRatio !== null) warnings.push(`Excessive deflection: ${(deflRatio * 100).toFixed(1)} % of the semispan at limit load.`);
    if (sv('Tip twist at limit load and V_D (case D)', twist, LIMITS.TWIST_WARN, LIMITS.TWIST_FAIL, '°', 180 / Math.PI, 'Skin box GJ (+ tube); nose-up positive') !== 'pass' && twist !== null) warnings.push(`Large predicted wing twist: ${(twist * 180 / Math.PI).toFixed(2)}° at the tip (case D).`);
    if (qD > LIMITS.Q_HIGH) warnings.push(`Very high dynamic pressure: q_D = ${(qD / 1000).toFixed(1)} kPa at V_D.`);

    // control reversal (typical section at the elevon)
    let reversal = null;
    if (fin(v.y_e) && fin(v.b_e) && fin(v.cf_loc) && fin(v.c_loc_e) && v.y_e > 0) {
      const GJe = beamAt(D, v.y_e).GJ;
      const cth = 2 * v.cf_loc - 1, th = Math.acos(Math.max(-1, Math.min(1, cth)));
      const cld = 2 * (Math.PI - th + Math.sin(th)), cmd = -0.5 * Math.sin(th) * (1 - cth);
      const cla = 2 * Math.PI * (fin(v.eta_a) ? v.eta_a : 1);
      const qR = fin(GJe) ? (GJe / v.y_e) * cld / (v.c_loc_e * v.c_loc_e * v.b_e * cla * Math.abs(cmd)) : null;
      const ratio = qR !== null ? qD / qR : null;
      const status = ratio === null ? 'unknown' : ratio >= 1 ? 'fail' : ratio >= LIMITS.REVERSAL_WARN ? 'warning' : 'pass';
      reversal = { qR, VR: qR !== null ? Math.sqrt(2 * qR / v.rho) : null, ratio, status, cld, cmd };
      if (status === 'fail' || status === 'warning') warnings.push(`Potential control reversal: q_D/q_R = ${ratio !== null ? ratio.toFixed(2) : '?'} (typical-section estimate).`);
      if (status === 'unknown') warnings.push('Control reversal not assessed: torsional stiffness unknown (skin material/thickness).');
    }

    // elevon hinge / actuator
    const lr = fin(sd.linkRatio) && sd.linkRatio > 0 ? sd.linkRatio : 1;
    if (fin(v.H_hinge)) add('Elevon actuator torque at V_D (δ_hs)', 'Hinge load at V_D', v.H_hinge * lr, fin(v.T_servo) ? v.T_servo : null, 'N·m', `H = |Ch_δ|·δ_hs·q_D·S_e·c_e; linkage ratio ${lr}`, null, 'Ch_δ is an estimate unless measured');
    if (fin(v.Ch_d) && fin(v.delta_up) && fin(v.S_e) && fin(v.c_e)) {
      const Hfull = Math.abs(v.Ch_d) * v.delta_up * qD * v.S_e / 2 * v.c_e;
      if (fin(v.T_servo) && Hfull * lr > v.T_servo) warnings.push(`Large elevon torsional loads: full δ_up at V_D needs ${(Hfull * lr / G0 * 100).toFixed(1)} kgf·cm, above the servo torque — travel must be limited at high speed.`);
    }

    // mounts
    /** @type {any[]} */ const mounts = [];
    const aCat = fin(v.a_cat) ? v.a_cat : null;
    const mountRows = (/** @type {string} */ name, /** @type {{ m: number } | null | undefined} */ it, /** @type {{ allowZ: number | null, allowX: number | null, source: string }} */ al, /** @type {number | null} */ thrust) => {
      if (!it || !fin(it.m)) { mounts.push({ name, status: 'unknown', note: 'component mass unknown' }); return; }
      const Fz = Math.abs(nPos) * it.m * G0;
      const Fx = Math.max(thrust || 0, aCat !== null ? it.m * aCat * G0 : 0);
      const z = add(`${name} mount — vertical`, `n = ${nPos.toFixed(2)}`, Fz, al.allowZ, 'N', 'Mass × load factor (no dynamic amplification)', null, al.source ? `Allowable: ${al.source}` : 'Allowable load not entered');
      const x = add(`${name} mount — longitudinal`, thrust ? 'max(thrust, launch inertia)' : 'launch inertia', Fx, al.allowX, 'N', aCat === null ? 'Catapult acceleration unknown' : `a_cat = ${aCat.toFixed(1)} g`, null, al.source ? `Allowable: ${al.source}` : 'Allowable load not entered');
      mounts.push({ name, m: it.m, Fz, Fx, statusZ: z.status, statusX: x.status });
    };
    mountRows('EDF', o.edf, sd.mounts.edf, fin(v.T_static) ? v.T_static : null);
    mountRows('Battery', o.batt, sd.mounts.batt, null);
    if (checks.some(c => c.status === 'unknown')) warnings.push('Some checks are unknown: enter the missing material properties or mount allowables.');
    warnings.push(...UNCHECKED.map(u => `Unchecked: ${u}.`));

    // flutter relevance
    /** @type {string[]} */ const fr = [];
    if (v.V_D >= 60) fr.push(`V_D = ${(v.V_D * 3.6).toFixed(0)} km/h`);
    if (qD >= 2e3) fr.push(`q_D = ${(qD / 1000).toFixed(1)} kPa`);
    if (fin(v.M_D) && v.M_D >= 0.3) fr.push(`M_D = ${v.M_D.toFixed(2)}`);
    if (twist === null) fr.push('torsional stiffness unknown');
    else if (Math.abs(twist) > LIMITS.TWIST_WARN) fr.push('flexible outer panels (large twist)');
    if (fin(v.cf_loc) && v.cf_loc >= 0.2) fr.push(`large control surfaces (c_f/c = ${(v.cf_loc * 100).toFixed(0)} %)`);
    if (reversal && reversal.status !== 'pass') fr.push('low reversal margin');
    const flutter = { required: fr.length > 0, reasons: fr, text: FLUTTER_TEXT };
    if (flutter.required) warnings.push(`Potential aeroelastic or flutter risk (${fr.join(', ')}): ${FLUTTER_TEXT}`);

    const decided = checks.filter(c => fin(c.ms));
    const msMin = decided.length ? Math.min(...decided.map(c => c.ms)) : null;
    const worst = ['fail', 'unknown', 'warning', 'pass'].find(s => checks.some(c => c.status === s) || service.some(c => c.status === s)) || 'unknown';
    return {
      ok: /** @type {true} */ (true), FS, nPos, nNeg, qD, cases, checks, service, reversal, mounts, warnings, flutter,
      msMin, worst, unchecked: UNCHECKED,
      values: {
        M_root_calc: FS * Math.max(Math.abs(cases[0].r.root.M), Math.abs(cases[2].r.root.M)),
        V_root_calc: FS * Math.max(Math.abs(cases[0].r.root.V), Math.abs(cases[2].r.root.V)),
        sigma_spar: fin(A.sigmaMax.x) ? FS * Math.abs(A.sigmaMax.x) : null,
        MS_struct: msMin,
        delta_tip: fin(A.deflTip) ? Math.abs(A.deflTip) : null,
        theta_tip: twist,
        q_rev: reversal ? reversal.qR : null,
      },
    };
  }

  /** Linear interpolation of the beam solution at y. @param {ReturnType<typeof beam>} r @param {number} y */
  function beamAt(r, y) {
    const p = r.pts;
    let i = 0; while (i < p.length - 2 && y > p[i + 1].y) i++;
    const t = (y - p[i].y) / (p[i + 1].y - p[i].y);
    return { GJ: p[i].GJ + (p[i + 1].GJ - p[i].GJ) * t, M: p[i].M + (p[i + 1].M - p[i].M) * t };
  }

  return { FLUTTER_TEXT, LIMITS, UNCHECKED, materials, defaults, beam, analyse, margin, tcAt, beamAt };
})();
if (typeof module === 'object' && module.exports) module.exports = StructCalc;
