// @ts-check
'use strict';
/* Preliminary packaging (component-envelope) checks.
 *
 * Every component with a station and dimensions becomes an axis-aligned volume:
 *   box       — L along its orientation axis, W along the next horizontal axis, H along the remaining one
 *   cylinder  — length L along its axis, diameter W; checked with its bounding box (conservative)
 *   reserved  — a volume with no hardware (duct, cooling path, tool access) that other parts must not enter
 * Clearance zones extend a component's keep-out volume: 'all' inflates every face, '+x'/'−x'/… adds a slab of the
 * stated depth on that face (connector, wire bend, cooling, access, removal path, mount).
 * The centre-body is an internal envelope given by stations (x, full width w, full height h, centre z) joined linearly
 * with super-elliptic cross-sections |y/a|^p + |(z−z_c)/b|^p ≤ 1, reduced by the wall thickness and skin clearance.
 *
 * These are ENVELOPE checks: a pass is not proof of assembly feasibility, manufacturability, cooling performance
 * or structural adequacy. Only axis orientations (0°/90°) are supported. */
var Packaging = (function () {
  /** @typedef {import('./types').Component} Component */
  /** @typedef {import('./types').BodyEnvelope} BodyEnvelope */
  /** @typedef {{ x0: number, x1: number, y0: number, y1: number, z0: number, z1: number }} Box */
  /** @typedef {{ severity: 'error' | 'warning', type: string, a: string, b?: string, message: string, depth: number }} Conflict */
  /** @typedef {{ x: number, y: number, z: number }} Pos */
  const req = typeof module === 'object' && module.exports;
  /** @type {typeof import('./tolerances.js')} */
  const Tol = req ? require('./tolerances.js') : /** @type {any} */ (globalThis).Tolerances;

  /** @param {unknown} x @returns {x is number} */
  const num = x => typeof x === 'number' && isFinite(x);
  const ZONE_TYPES = Object.freeze(['mount', 'connector', 'wiring', 'cooling', 'access', 'removal']);
  const DIRS = Object.freeze(['all', '+x', '-x', '+y', '-y', '+z', '-z']);

  /** Half-extents along world x, y, z. null when dimensions are missing.
   * @param {Component} c @returns {[number, number, number] | null} */
  function halfExtents(c) {
    const shape = c.shape || 'box';
    const L = c.L, W = c.W, H = shape === 'cylinder' ? c.W : c.H;
    if (!(num(L) && L > 0 && num(W) && W > 0 && num(H) && H > 0)) return null;
    const o = c.orient || 'x';
    if (o === 'y') return [W / 2, L / 2, H / 2];
    if (o === 'z') return [H / 2, W / 2, L / 2];
    return [L / 2, W / 2, H / 2];
  }

  /** Body box of a component at position p. @param {Component} c @param {Pos} p @returns {Box | null} */
  function bodyBox(c, p) {
    const h = halfExtents(c);
    if (!h) return null;
    return { x0: p.x - h[0], x1: p.x + h[0], y0: p.y - h[1], y1: p.y + h[1], z0: p.z - h[2], z1: p.z + h[2] };
  }

  /** Clearance-zone boxes of a component. @param {Component} c @param {Box} b */
  function zoneBoxes(c, b) {
    return (c.zones || []).filter(z => num(z.size) && z.size > 0).map(z => {
      const s = z.size, r = Object.assign({}, b);
      switch (z.dir) {
        case '+x': r.x0 = b.x1; r.x1 = b.x1 + s; break;
        case '-x': r.x1 = b.x0; r.x0 = b.x0 - s; break;
        case '+y': r.y0 = b.y1; r.y1 = b.y1 + s; break;
        case '-y': r.y1 = b.y0; r.y0 = b.y0 - s; break;
        case '+z': r.z0 = b.z1; r.z1 = b.z1 + s; break;
        case '-z': r.z1 = b.z0; r.z0 = b.z0 - s; break;
        default: r.x0 -= s; r.x1 += s; r.y0 -= s; r.y1 += s; r.z0 -= s; r.z1 += s;
      }
      return { zone: z, box: r };
    });
  }

  /** Overlap depth of two boxes (smallest interpenetration along any axis); ≤ 0 means no overlap.
   * @param {Box} a @param {Box} b */
  function overlap(a, b) {
    return Math.min(Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0), Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0), Math.min(a.z1, b.z1) - Math.max(a.z0, b.z0));
  }

  /** Inner cross-section (half-width a, half-height b, centre z) at station x; null outside the body length.
   * @param {BodyEnvelope} body @param {number} x */
  function sectionAt(body, x) {
    const st = body.stations;
    if (!st.length || x < st[0].x - 1e-9 || x > st[st.length - 1].x + 1e-9) return null;
    let i = 0;
    while (i < st.length - 2 && x > st[i + 1].x) i++;
    const s0 = st[i], s1 = st[Math.min(i + 1, st.length - 1)];
    const t = s1.x > s0.x ? Math.max(0, Math.min(1, (x - s0.x) / (s1.x - s0.x))) : 0;
    const lerp = (/** @type {number} */ a, /** @type {number} */ b) => a + (b - a) * t;
    const inset = (body.wall || 0) + (body.skinClear || 0);
    return { a: lerp(s0.w, s1.w) / 2 - inset, b: lerp(s0.h, s1.h) / 2 - inset, zc: lerp(s0.zc, s1.zc) };
  }

  /**
   * Worst normalised intrusion of a box into the (inset) skin. ≤ 1 is inside; > 1 penetrates. Infinity if any part
   * lies outside the body length or where the inset section has no room.
   * @param {BodyEnvelope} body @param {Box} b
   */
  function skinRatio(body, b) {
    const p = body.exponent || 2;
    const xs = [b.x0, b.x1, ...body.stations.map(s => s.x).filter(x => x > b.x0 && x < b.x1)];
    let worst = 0;
    for (const x of xs) {
      const s = sectionAt(body, x);
      if (!s || s.a <= 0 || s.b <= 0) return Infinity;
      for (const y of [b.y0, b.y1]) for (const z of [b.z0, b.z1]) {
        worst = Math.max(worst, Math.pow(Math.abs(y) / s.a, p) + Math.pow(Math.abs(z - s.zc) / s.b, p));
      }
    }
    return worst;
  }

  /**
   * Run every envelope check for the components of one loading case.
   * @param {Component[]} comps @param {string} caseId @param {(c: Component) => Pos | null} position
   * @param {BodyEnvelope | null} body
   */
  function check(comps, caseId, position, body) {
    /** @type {Conflict[]} */
    const conflicts = [];
    /** @type {{ c: Component, box: Box, zones: { zone: import('./types').Zone, box: Box }[], travel: Box | null, tr: [number, number] | null }[]} */
    const items = [];
    /** @type {string[]} */
    const unchecked = [];
    for (const c of comps) {
      if (!c.cases[caseId] || c.auto) continue;
      const p = position(c);
      const box = p ? bodyBox(c, p) : null;
      if (!box) { unchecked.push(c.name); continue; }
      let travel = null;
      /** @type {[number, number] | null} */
      let tr = null;
      if (c.adjustable && c.travel && num(c.travel.min) && num(c.travel.max) && p) {
        const hx = (box.x1 - box.x0) / 2;
        tr = [Math.min(c.travel.min, c.travel.max), Math.max(c.travel.min, c.travel.max)];
        travel = Object.assign({}, box, { x0: tr[0] - hx, x1: tr[1] + hx });
      }
      items.push({ c, box, zones: zoneBoxes(c, box), travel, tr });
    }
    const TOL = Tol.T.POSITION_ABS;
    for (let i = 0; i < items.length; i++) {
      const A = items[i];
      for (let j = i + 1; j < items.length; j++) {
        const B = items[j];
        const d = overlap(A.box, B.box);
        const duct = A.c.cat === 'Duct' || B.c.cat === 'Duct' || A.c.shape === 'reserved' || B.c.shape === 'reserved';
        if (d > TOL) {
          conflicts.push({
            severity: 'error', type: duct ? 'duct' : 'overlap', a: A.c.name, b: B.c.name, depth: d,
            message: duct ? `"${A.c.shape === 'reserved' || A.c.cat === 'Duct' ? B.c.name : A.c.name}" intrudes into reserved volume "${A.c.shape === 'reserved' || A.c.cat === 'Duct' ? A.c.name : B.c.name}" by ${(d * 1000).toFixed(1)} mm.`
              : `"${A.c.name}" and "${B.c.name}" overlap by ${(d * 1000).toFixed(1)} mm.`,
          });
        }
      }
    }
    // Clearance zones of each component against the bodies of all others.
    for (const A of items) for (const z of A.zones) for (const B of items) {
      if (B === A) continue;
      const d = overlap(z.box, B.box);
      if (d > TOL) {
        const sev = z.zone.type === 'mount' || z.zone.type === 'wiring' ? 'warning' : 'error';
        conflicts.push({ severity: sev, type: z.zone.type, a: A.c.name, b: B.c.name, depth: d, message: `${z.zone.type} clearance of "${A.c.name}" (${z.zone.dir}, ${(z.zone.size * 1000).toFixed(0)} mm) is intruded by "${B.c.name}" by ${(d * 1000).toFixed(1)} mm.` });
      }
    }
    // Adjustable travel: the swept volume must stay clear.
    for (const A of items) if (A.travel) for (const B of items) {
      if (B === A || (A.c.moveGroup && A.c.moveGroup === B.c.moveGroup)) continue;
      const d = overlap(A.travel, B.box);
      if (d > TOL && overlap(A.box, B.box) <= TOL) conflicts.push({ severity: 'warning', type: 'travel', a: A.c.name, b: B.c.name, depth: d, message: `Across its travel ${A.tr ? (A.tr[0] * 1000).toFixed(0) + '–' + (A.tr[1] * 1000).toFixed(0) : '?'} mm, "${A.c.name}" would hit "${B.c.name}".` });
    }
    // Skin clearance (reserved volumes such as ducts may pass through the skin at inlets and nozzles).
    if (body && body.stations.length >= 2) {
      for (const A of items) {
        if (A.c.cat === 'Duct' || A.c.allowOutside) continue;
        const r = skinRatio(body, A.box);
        if (r > 1 + 1e-9) conflicts.push({ severity: 'error', type: 'skin', a: A.c.name, depth: r, message: r === Infinity ? `"${A.c.name}" lies outside the centre-body length or where the inner section has no room.` : `"${A.c.name}" breaks through the inner skin surface (wall ${(body.wall * 1000).toFixed(1)} mm + clearance ${(body.skinClear * 1000).toFixed(1)} mm); section ratio ${r.toFixed(2)} > 1.` });
        for (const z of A.zones) {
          if (z.zone.type !== 'cooling' && z.zone.type !== 'connector') continue;
          const rz = skinRatio(body, z.box);
          if (rz > 1 + 1e-9) conflicts.push({ severity: 'warning', type: z.zone.type, a: A.c.name, depth: rz, message: `${z.zone.type} clearance of "${A.c.name}" extends through the skin.` });
        }
      }
    }
    const errors = conflicts.filter(c => c.severity === 'error').length;
    return { conflicts, errors, warnings: conflicts.length - errors, checked: items.length, unchecked, bodyDefined: !!(body && body.stations.length >= 2), items };
  }

  /**
   * Fit a centre-body envelope around placed components (keep-out zones included), adding wall and skin clearance.
   * @param {{ box: Box }[]} items @param {number} wall @param {number} skinClear @param {number} [exponent]
   * @returns {BodyEnvelope | null}
   */
  function fit(items, wall, skinClear, exponent) {
    const bx = items.map(i => i.box);
    if (!bx.length) return null;
    const p = exponent || 2.5, inset = wall + skinClear, k2 = Math.pow(2, 1 / p);
    // One section centre for the whole body: linear interpolation of a, b between stations that both enclose a
    // box then also encloses it in between (a box spanning an interval is present at both of its end stations).
    const zc = (Math.min(...bx.map(b => b.z0)) + Math.max(...bx.map(b => b.z1))) / 2;
    const xmin = Math.min(...bx.map(b => b.x0)), xmax = Math.max(...bx.map(b => b.x1));
    const lead = 0.04;
    const xs = [...new Set(bx.flatMap(b => [b.x0, b.x1]).map(x => Math.round(x * 1e6) / 1e6))].sort((a, c) => a - c);
    /** @param {number} x */
    const sec = x => {
      const here = bx.filter(b => b.x0 <= x + 1e-9 && b.x1 >= x - 1e-9);
      const ymax = Math.max(0, ...here.map(b => Math.max(Math.abs(b.y0), Math.abs(b.y1))));
      const hz = Math.max(0, ...here.map(b => Math.max(Math.abs(b.z1 - zc), Math.abs(b.z0 - zc))));
      return { x, w: 2 * (ymax * k2 + inset), h: 2 * (hz * k2 + inset), zc };
    };
    const tip = 2 * inset + 0.004;
    const st = [{ x: Math.max(0, xmin - lead), w: tip, h: tip, zc }].concat(xs.map(sec), [{ x: xmax + lead, w: tip, h: tip, zc }]);
    // Between two adjacent stations, keep the larger requirement of the boxes that span the whole interval.
    for (let k = 1; k < st.length - 2; k++) {
      const a = st[k], b = st[k + 1];
      const span = bx.filter(q => q.x0 <= a.x + 1e-9 && q.x1 >= b.x - 1e-9);
      if (!span.length) continue;
      const ymax = Math.max(...span.map(q => Math.max(Math.abs(q.y0), Math.abs(q.y1)))), hz = Math.max(...span.map(q => Math.max(Math.abs(q.z1 - zc), Math.abs(q.z0 - zc))));
      for (const s2 of [a, b]) { s2.w = Math.max(s2.w, 2 * (ymax * k2 + inset)); s2.h = Math.max(s2.h, 2 * (hz * k2 + inset)); }
    }
    return { stations: st, exponent: p, wall, skinClear, status: 'estimated', source: 'Fitted to the component layout' };
  }

  return { ZONE_TYPES, DIRS, halfExtents, bodyBox, zoneBoxes, overlap, sectionAt, skinRatio, check, fit };
})();
if (typeof module === 'object' && module.exports) module.exports = Packaging;
