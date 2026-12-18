// @ts-check
'use strict';
/* Multi-panel planform geometry (one half-wing; mirrored about the centreline).
 *
 * Stations are ordered by spanwise position y (0 = centreline) and carry leading-edge station x_LE (from the nose datum),
 * chord c, height z (dihedral), geometric twist and airfoil. Chord and x_LE vary linearly between stations.
 *   S       = 2 Σ Δy (c₁ + c₂)/2
 *   MAC     = (2/S) ∫ c² dy                      y_MAC = (2/S) ∫ c·y dy
 *   x_LE,MAC= (2/S) ∫ c·x_LE dy                  centroid x_c = (2/S) ∫ c·(x_LE + c/2) dy
 * For linear f, g on a panel: ∫ f·g dy = Δy (2f₁g₁ + f₁g₂ + f₂g₁ + 2f₂g₂)/6.
 * Span loading (approximate, Schrenk): l(y)·/q = ½[c(y) + (4S/πb)√(1 − (2y/b)²)]·CL — the average of the planform and an
 * elliptic loading of the same area; twist and sweep effects on loading are NOT included (stated where shown). */
var Planform = (function () {
  /** @typedef {import('./types').PlanStation} PlanStation */
  /** @param {unknown} x @returns {x is number} */
  const num = x => typeof x === 'number' && isFinite(x);

  /** Linear-product integral over a panel. @param {number} dy @param {number} f1 @param {number} f2 @param {number} g1 @param {number} g2 */
  const iprod = (dy, f1, f2, g1, g2) => dy * (2 * f1 * g1 + f1 * g2 + f2 * g1 + 2 * f2 * g2) / 6;

  /**
   * Validate stations. Returns a list of problems (empty = valid).
   * @param {PlanStation[]} st
   */
  function validate(st) {
    /** @type {string[]} */
    const e = [];
    if (!Array.isArray(st) || st.length < 2) { e.push('At least two stations are needed (centreline and tip).'); return e; }
    st.forEach((s, i) => {
      for (const k of /** @type {const} */ (['y', 'xLE', 'c', 'z', 'twist'])) if (!num(s[k])) e.push(`Station ${i + 1}: ${k} is not a number.`);
      if (num(s.c) && s.c <= 0) e.push(`Station ${i + 1}: chord must be > 0.`);
      if (i > 0 && num(s.y) && num(st[i - 1].y) && s.y <= st[i - 1].y) e.push(`Station ${i + 1}: y must increase outboard.`);
    });
    if (num(st[0].y) && Math.abs(st[0].y) > 1e-9) e.push('The first station must be on the centreline (y = 0).');
    return e;
  }

  /**
   * Derived planform quantities.
   * @param {PlanStation[]} st
   */
  function geometry(st) {
    let S2 = 0, Ic2 = 0, Icy = 0, IcX = 0, IcXc = 0;
    const panels = [];
    for (let i = 0; i < st.length - 1; i++) {
      const a = st[i], b = st[i + 1], dy = b.y - a.y;
      const A = dy * (a.c + b.c) / 2;
      S2 += A;
      Ic2 += iprod(dy, a.c, b.c, a.c, b.c);
      Icy += iprod(dy, a.c, b.c, a.y, b.y);
      IcX += iprod(dy, a.c, b.c, a.xLE, b.xLE);
      IcXc += iprod(dy, a.c, b.c, a.xLE + a.c / 2, b.xLE + b.c / 2);
      panels.push({
        i, area: 2 * A, span: dy,
        sweepLE: Math.atan2(b.xLE - a.xLE, dy),
        sweepC4: Math.atan2(b.xLE + b.c / 4 - a.xLE - a.c / 4, dy),
        dihedral: Math.atan2(b.z - a.z, dy),
        taper: b.c / a.c, body: !!a.body,
      });
    }
    const S = 2 * S2, half = st[st.length - 1].y, b = 2 * half;
    const root = st[0], tip = st[st.length - 1];
    return {
      S, b, AR: b * b / S,
      MAC: 2 * Ic2 / S, yMAC: 2 * Icy / S, xLEMAC: 2 * IcX / S, xCentroid: 2 * IcXc / S,
      cRoot: root.c, cTip: tip.c, xApex: root.xLE,
      sweepEq: Math.atan2(tip.xLE - root.xLE, half),
      washout: root.twist - tip.twist,
      bodyArea: panels.filter(p => p.body).reduce((a, p) => a + p.area, 0),
      panels,
    };
  }

  /** Chord and x_LE at spanwise y (linear between stations; clamped). @param {PlanStation[]} st @param {number} y */
  function at(st, y) {
    const ya = Math.abs(y);
    let i = 0;
    while (i < st.length - 2 && ya > st[i + 1].y) i++;
    const a = st[i], b = st[i + 1];
    const t = Math.max(0, Math.min(1, (ya - a.y) / (b.y - a.y)));
    return { c: a.c + (b.c - a.c) * t, xLE: a.xLE + (b.xLE - a.xLE) * t, z: a.z + (b.z - a.z) * t, twist: a.twist + (b.twist - a.twist) * t, airfoil: t < 0.5 ? a.airfoil : b.airfoil };
  }

  /**
   * Schrenk span loading for a total lift coefficient CL.
   * Returns stations with c·cl (loading per unit q), local cl, and the normalised loading.
   * @param {PlanStation[]} st @param {number} CL @param {number} [n]
   */
  function schrenk(st, CL, n) {
    const g = geometry(st), N = n || 40, half = g.b / 2;
    const out = [];
    for (let k = 0; k <= N; k++) {
      const y = half * k / N;
      const c = at(st, y).c;
      const cEll = 4 * g.S / (Math.PI * g.b) * Math.sqrt(Math.max(0, 1 - Math.pow(2 * y / g.b, 2)));
      const ccl = 0.5 * (c + cEll) * CL; // c·cl
      out.push({ y, c, ccl, cl: c > 0 ? ccl / c : 0 });
    }
    return { S: g.S, b: g.b, points: out };
  }

  /** Stations equivalent to a single trapezoid (for conversion). @param {{ b: number, c_r: number, c_t: number, sweep_LE: number, x_apex: number, theta_w: number, airfoil?: string }} t */
  function fromTrapezoid(t) {
    const half = t.b / 2;
    return [
      { y: 0, xLE: t.x_apex, c: t.c_r, z: 0, twist: 0, airfoil: t.airfoil || 'naca64a009', body: false },
      { y: half, xLE: t.x_apex + half * Math.tan(t.sweep_LE), c: t.c_t, z: 0, twist: -t.theta_w, airfoil: t.airfoil || 'naca64a009', body: false },
    ];
  }

  return { validate, geometry, at, schrenk, fromTrapezoid, iprod };
})();
if (typeof module === 'object' && module.exports) module.exports = Planform;
