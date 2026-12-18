// @ts-check
'use strict';
/* Airfoil library and polar handling.
 *
 * Polars are imported from a documented CSV (docs/DATA-FORMATS.md); the ORIGINAL text is stored unchanged with its
 * metadata (Reynolds number, Mach, transition, roughness, solver/test source, import date). Angles are stored in radians.
 * Derived section properties per polar: Cl_max (and α at Cl_max), lift slope Clα (least squares over |α| ≤ 4°),
 * zero-lift angle α₀, Cd_min, Cm₀ (Cm at Cl = 0).
 * interpolate(): linear in log(Re) between the two bracketing polars (after choosing the polars nearest in Mach);
 * outside the imported Re or Mach range the nearest polar is used and a warning says so. Nothing is extrapolated silently. */
var Airfoils = (function () {
  /** @typedef {import('./types').Airfoil} Airfoil */
  /** @typedef {import('./types').Polar} Polar */
  const DEG = Math.PI / 180;
  const MACH_TOL = 0.1;
  /** @param {unknown} x @returns {x is number} */
  const num = x => typeof x === 'number' && isFinite(x);

  /** @returns {Airfoil[]} */
  function defaults() {
    return [{ id: 'naca64a009', name: 'NACA 64A009', tc: 0.09, xc_m: 0.40, source: 'NACA 6A-series geometry (Abbott & von Doenhoff)', polars: [] }];
  }

  /**
   * Parse a polar CSV.
   * @param {string} text @param {{ Re?: number, Mach?: number, transition?: string, roughness?: string, source?: string, kind?: 'solver' | 'test' | 'published' }} [meta]
   * @returns {{ ok: true, polar: Polar, warnings: string[] } | { ok: false, errors: string[] }}
   */
  function parsePolar(text, meta) {
    /** @type {string[]} */ const errors = [];
    /** @type {string[]} */ const warnings = [];
    const m = Object.assign({}, meta || {});
    /** @type {Record<string, string>} */ const md = {};
    const lines = String(text || '').split(/\r?\n/).map((l, i) => ({ l: l.trim(), n: i + 1 }));
    const data = [];
    for (const x of lines) {
      if (!x.l) continue;
      if (x.l.startsWith('#')) { const mm = x.l.slice(1).match(/^\s*([A-Za-z ]+)\s*[:=]\s*(.+)$/); if (mm) md[mm[1].trim().toLowerCase()] = mm[2].trim(); continue; }
      data.push(x);
    }
    if (!data.length) return { ok: false, errors: ['No data rows.'] };
    const head = data[0].l.split(/[,;\t]/).map(h => h.trim().toLowerCase());
    const iA = head.findIndex(h => h === 'alpha' || h === 'alpha_deg' || h === 'aoa');
    const iCl = head.findIndex(h => h === 'cl'), iCd = head.findIndex(h => h === 'cd'), iCm = head.findIndex(h => h === 'cm');
    if (iA < 0 || iCl < 0) return { ok: false, errors: [`Line ${data[0].n}: header needs "alpha" (degrees) and "Cl" columns.`] };
    const Re = num(m.Re) ? m.Re : Number(md.re);
    if (!num(Re) || Re <= 0) errors.push('Reynolds number missing: give it in the form or as a "# Re: 500000" line.');
    const Mach = num(m.Mach) ? m.Mach : (md.mach !== undefined ? Number(md.mach) : 0);
    if (!num(Mach) || Mach < 0 || Mach >= 1) errors.push('Mach number must be between 0 and 1.');
    /** @type {Polar['points']} */
    const pts = [];
    for (const { l, n } of data.slice(1)) {
      const c = l.split(/[,;\t]/).map(s => s.trim());
      /** @param {number} i @param {boolean} opt */
      const val = (i, opt) => { if (i < 0 || c[i] === undefined || c[i] === '') { if (!opt) errors.push(`Line ${n}: missing ${head[i] || 'value'}.`); return null; } const v = Number(c[i]); if (!num(v)) { errors.push(`Line ${n}: "${c[i]}" is not a number.`); return null; } return v; };
      const a = val(iA, false), cl = val(iCl, false), cd = val(iCd, true), cm = val(iCm, true);
      if (a === null || cl === null) continue;
      if (cd !== null && cd < 0) errors.push(`Line ${n}: negative Cd.`);
      if (pts.length && a * DEG <= pts[pts.length - 1][0] + 1e-12) errors.push(`Line ${n}: alpha must increase (duplicate or unordered ${a}°).`);
      pts.push([a * DEG, cl, cd, cm]);
    }
    if (pts.length < 3) errors.push('At least three rows are needed.');
    if (errors.length) return { ok: false, errors };
    if (pts.every(p => p[2] === null)) warnings.push('No Cd column: minimum drag not available from this polar.');
    if (pts.every(p => p[3] === null)) warnings.push('No Cm column: Cm₀ not available from this polar.');
    return {
      ok: true, warnings,
      polar: {
        id: 'p' + Math.round(Re) + '_' + Math.round(Mach * 1000),
        Re, Mach, transition: m.transition || md.transition || 'not stated', roughness: m.roughness || md.roughness || 'not stated',
        source: m.source || md.source || 'not stated', kind: m.kind || 'solver', date: new Date().toISOString().slice(0, 10),
        raw: String(text), points: pts,
      },
    };
  }

  /** Linear interpolation of y(x) on ascending x. @param {number[]} xs @param {number[]} ys @param {number} x */
  function lin(xs, ys, x) {
    if (x <= xs[0]) return ys[0] + (ys[1] - ys[0]) * (x - xs[0]) / (xs[1] - xs[0]);
    for (let i = 1; i < xs.length; i++) if (x <= xs[i]) return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / (xs[i] - xs[i - 1]);
    const k = xs.length - 1;
    return ys[k] + (ys[k] - ys[k - 1]) * (x - xs[k]) / (xs[k] - xs[k - 1]);
  }

  /** Derived section properties of one polar. @param {Polar} p */
  function derive(p) {
    const a = p.points.map(q => q[0]), cl = p.points.map(q => q[1]);
    let imax = 0; cl.forEach((c, i) => { if (c > cl[imax]) imax = i; });
    const lin4 = p.points.filter(q => Math.abs(q[0]) <= 4 * DEG + 1e-12);
    let Cla = null, alpha0 = null;
    if (lin4.length >= 2) {
      const n = lin4.length, sx = lin4.reduce((s, q) => s + q[0], 0), sy = lin4.reduce((s, q) => s + q[1], 0);
      const sxx = lin4.reduce((s, q) => s + q[0] * q[0], 0), sxy = lin4.reduce((s, q) => s + q[0] * q[1], 0);
      Cla = (n * sxy - sx * sy) / (n * sxx - sx * sx);
      alpha0 = -(sy - Cla * sx) / n / Cla;
      if (Math.abs(alpha0) < 1e-12) alpha0 = 0; // round-off from symmetric data
    }
    const cds = p.points.filter(q => q[2] !== null).map(q => /** @type {number} */ (q[2]));
    // Cm₀ at Cl = 0 on the (monotonic) pre-stall branch
    const pre = p.points.slice(0, imax + 1).filter(q => q[3] !== null);
    const Cm0 = pre.length >= 2 && pre[0][1] <= 0 && pre[pre.length - 1][1] >= 0 ? lin(pre.map(q => q[1]), pre.map(q => /** @type {number} */ (q[3])), 0) : null;
    return { Clmax: cl[imax], alphaClmax: a[imax], Cla, alpha0, Cdmin: cds.length ? Math.min(...cds) : null, Cm0, alphaRange: [a[0], a[a.length - 1]] };
  }

  /**
   * Section properties at a Reynolds and Mach number.
   * @param {Airfoil} af @param {number} Re @param {number} M
   */
  function interpolate(af, Re, M) {
    /** @type {string[]} */ const warnings = [];
    if (!af.polars.length) return { ok: /** @type {false} */ (false), warnings: [`${af.name}: no polar data imported.`] };
    const machs = [...new Set(af.polars.map(p => p.Mach))].sort((x, y) => x - y);
    const Mnear = machs.reduce((a, b) => (Math.abs(b - M) < Math.abs(a - M) ? b : a));
    // within MACH_TOL of the imported range the data are used without comment (incompressible below M ≈ 0.2)
    if (M < machs[0] - MACH_TOL || M > machs[machs.length - 1] + MACH_TOL) warnings.push(`Mach ${M.toFixed(2)} is outside the imported Mach range ${machs[0].toFixed(2)}–${machs[machs.length - 1].toFixed(2)}: the M = ${Mnear.toFixed(2)} polars are used without compressibility correction.`);
    const set = af.polars.filter(p => p.Mach === Mnear).sort((x, y) => x.Re - y.Re);
    const d = set.map(derive);
    let props;
    if (set.length === 1) {
      props = d[0];
      if (Math.abs(Math.log(Re / set[0].Re)) > 1e-9) warnings.push(`Only one polar (Re ${set[0].Re.toExponential(2)}): used at Re ${Re.toExponential(2)} without Reynolds correction.`);
    } else if (Re <= set[0].Re || Re >= set[set.length - 1].Re) {
      const k = Re <= set[0].Re ? 0 : set.length - 1;
      props = d[k];
      if (Math.abs(Math.log(Re / set[k].Re)) > 1e-9) warnings.push(`Re ${Re.toExponential(2)} is outside the imported range ${set[0].Re.toExponential(2)}–${set[set.length - 1].Re.toExponential(2)}: the nearest polar is used (extrapolation).`);
    } else {
      let i = 0; while (Re > set[i + 1].Re) i++;
      const t = (Math.log(Re) - Math.log(set[i].Re)) / (Math.log(set[i + 1].Re) - Math.log(set[i].Re));
      /** @param {number | null} a @param {number | null} b */
      const mix = (a, b) => (a === null || b === null ? null : a + (b - a) * t);
      const a = d[i], b = d[i + 1];
      props = { Clmax: /** @type {number} */ (mix(a.Clmax, b.Clmax)), alphaClmax: /** @type {number} */ (mix(a.alphaClmax, b.alphaClmax)), Cla: mix(a.Cla, b.Cla), alpha0: mix(a.alpha0, b.alpha0), Cdmin: mix(a.Cdmin, b.Cdmin), Cm0: mix(a.Cm0, b.Cm0), alphaRange: [Math.max(a.alphaRange[0], b.alphaRange[0]), Math.min(a.alphaRange[1], b.alphaRange[1])] };
    }
    return { ok: /** @type {true} */ (true), props, warnings, used: set.map(p => p.Re), Mach: Mnear };
  }

  /** Cl at α from one polar, flagging extrapolation. @param {Polar} p @param {number} alpha rad */
  function clAt(p, alpha) {
    const a = p.points.map(q => q[0]);
    return { Cl: lin(a, p.points.map(q => q[1]), alpha), extrapolated: alpha < a[0] - 1e-12 || alpha > a[a.length - 1] + 1e-12 };
  }

  return { defaults, parsePolar, derive, interpolate, clAt, lin };
})();
if (typeof module === 'object' && module.exports) module.exports = Airfoils;
