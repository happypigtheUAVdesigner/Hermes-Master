// @ts-check
'use strict';
/* Weight & balance.
 *
 * Datum: the nose plane, x = 0, used for every station. x aft, y starboard, z up (m).
 *   moment_i = m_i · x_i,   x_cg = Σ moment_i / Σ m_i
 * Every credible configuration is generated (lightest/heaviest battery × fully forward/aft
 * in its bay × every payload on/off/released state); the outer boundary of those points in
 * mass vs %MAC is the loading envelope. */
var CG = (function () {
  /** @typedef {import('./types').Component} Component */
  /** @typedef {import('./types').PlacedItem} PlacedItem */
  /** @typedef {import('./types').LoadingCase} LoadingCase */
  /** @typedef {{ x: number, y: number, z: number }} Pos */
  /** @typedef {Record<string, number>} Geo */
  /** @type {typeof import('./provenance.js')} */
  const Prov = typeof module === 'object' && module.exports ? require('./provenance.js') : /** @type {any} */ (globalThis).Provenance;

  /** @param {unknown} k @returns {k is number} */
  const num = k => typeof k === 'number' && isFinite(k);
  /** @param {Component} c */
  const hasPos = c => [c.x, c.y, c.z].every(num);
  /** @param {Component} c */
  const hasDims = c => [c.L, c.W, c.H].every(k => num(k) && k > 0);
  /** @param {Component} c */
  const hasMass = c => num(c.mass) && c.mass >= 0;
  /** Total mass of a line item (unit mass × quantity). @param {Component} c */
  const total = c => /** @type {number} */ (c.mass) * (num(c.qty) && c.qty >= 1 ? c.qty : 1);

  /** Subsystem of a category, for the mass statement. */
  const SUBSYSTEM = Object.freeze({
    Propulsion: 'Propulsion', ESC: 'Propulsion', Battery: 'Energy storage', Avionics: 'Avionics', Controls: 'Flight controls',
    Wiring: 'Electrical wiring', Structure: 'Structure', Payload: 'Payload', Duct: 'Ducts / reserved', Other: 'Other',
  });
  /** @param {Component} c */
  const subsystemOf = c => /** @type {Record<string, string>} */ (SUBSYSTEM)[c.cat] || 'Other';

  /* Automatic positions: wing panels sit at the planform area centroid ≈ 42 % MAC. */
  /** @param {Component} c @param {Geo} [geo] @returns {Pos | null} */
  function position(c, geo) {
    if (c.auto === 'wing' && geo && num(geo.x_LE_MAC) && num(geo.MAC)) {
      return { x: geo.x_LE_MAC + 0.42 * geo.MAC, y: 0, z: 0 };
    }
    return hasPos(c) ? { x: /** @type {number} */ (c.x), y: /** @type {number} */ (c.y), z: /** @type {number} */ (c.z) } : null;
  }

  /* Σm, Σm·x … for a list of {mass, p} items. */
  /** @param {{ mass: number, p: Pos }[]} items */
  function sums(items) {
    let m = 0, mx = 0, my = 0, mz = 0;
    for (const { mass, p } of items) { m += mass; mx += mass * p.x; my += mass * p.y; mz += mass * p.z; }
    return { m, mx, my, mz, x: mx / m, y: my / m, z: mz / m };
  }

  /**
   * @param {Component[]} components @param {string} caseId @param {Geo} geo @param {number} clearance
   * @returns {import('./types').MassProps}
   */
  function massProps(components, caseId, geo, clearance) {
    const inc = components.filter(c => c.cases[caseId]);
    /** @type {Component[]} */ const missing = [];
    /** @type {Component[]} */ const missingMass = [];
    /** @type {PlacedItem[]} */ const items = [];
    let m = 0, mBatt = 0, mProp = 0, rank = Infinity;
    /** @type {Record<string, number>} */
    const bySub = {};
    for (const c of inc) {
      const r = Prov.status(c.status || 'assumed').rank;
      if (r !== null) rank = Math.min(rank, r);
      if (!hasMass(c)) { missingMass.push(c); continue; }
      const cm = total(c);
      m += cm;
      bySub[subsystemOf(c)] = (bySub[subsystemOf(c)] || 0) + cm;
      if (c.cat === 'Battery') mBatt += cm;
      if (c.cat === 'Propulsion' || c.cat === 'ESC') mProp += cm;
      const p = position(c, geo);
      if (!p) { missing.push(c); continue; }
      items.push({ c, mass: cm, p });
    }
    /** @type {import('./types').MassProps} */
    const out = { m, mBatt, mProp, missing, missingMass, count: inc.length, items, complete: false, env: null, rank: rank === Infinity ? 0 : rank, bySub };
    out.complete = !missing.length && !missingMass.length && m > 0;
    if (out.complete) {
      const s = sums(items);
      Object.assign(out, { x: s.x, y: s.y, z: s.z, moment: s.mx });
      let Ixx = 0, Iyy = 0, Izz = 0, Ixz = 0;
      for (const { mass, p } of items) {
        const dx = p.x - s.x, dy = p.y - s.y, dz = p.z - s.z;
        Ixx += mass * (dy * dy + dz * dz);
        Iyy += mass * (dx * dx + dz * dz);
        Izz += mass * (dx * dx + dy * dy);
        Ixz += mass * dx * dz;
      }
      Object.assign(out, { Ixx, Iyy, Izz, Ixz, momentY: s.my, momentZ: s.mz });
    }
    const fan = items.filter(({ c }) => c.cat === 'Propulsion').sort((a, b) => b.mass - a.mass)[0];
    if (fan) out.zThrust = fan.p.z;
    out.env = envelope(items.filter(({ c }) => hasDims(c)), clearance || 0);
    return out;
  }

  /* ─── Credible configurations ─── */
  /** @template T @param {T[]} arr @returns {T[][]} */
  function subsets(arr) {
    const out = [];
    for (let k = 0; k < (1 << arr.length); k++) out.push(arr.filter((_, i) => k & (1 << i)));
    return out;
  }

  /**
   * @param {Component[]} components @param {string} caseId @param {Geo} geo @param {Partial<LoadingCase>} lay
   * @returns {import('./types').Configurations}
   */
  function configurations(components, caseId, geo, lay) {
    const inc = components.filter(c => c.cases[caseId]);
    /** @type {string[]} */
    const need = [];
    const batts = inc.filter(c => c.cat === 'Battery');
    const pay = inc.filter(c => c.cat === 'Payload');
    const hasTravel = (/** @type {Component} */ c) => !!(c.adjustable && c.travel && num(c.travel.min) && num(c.travel.max));
    const battsMoveSelf = batts.length > 0 && batts.every(hasTravel);
    for (const c of inc) {
      if (!hasMass(c) && c.cat !== 'Battery') need.push(`mass of "${c.name}"`);
      if (!position(c, geo) && c.cat !== 'Battery') need.push(`station of "${c.name}"`);
      if (c.adjustable && !hasTravel(c) && c.cat !== 'Battery') need.push(`travel range of adjustable "${c.name}"`);
    }
    if (batts.length) {
      if (!num(lay.battMin)) need.push('lightest battery mass (per pack)');
      if (!num(lay.battMax)) need.push('heaviest battery mass (per pack)');
      if (!battsMoveSelf) {
        if (!num(lay.bayFwd)) need.push('battery bay forward station');
        if (!num(lay.bayAft)) need.push('battery bay aft station');
      }
    }
    if (need.length) return { points: [], need };

    // Groups that move together between their forward and aft extremes.
    /** @type {Map<string, Component[]>} */
    const groups = new Map();
    for (const c of inc) {
      if (c.cat === 'Battery' || c.cat === 'Payload' || !hasTravel(c)) continue;
      const k = c.moveGroup || c.id;
      groups.set(k, (groups.get(k) || []).concat([c]));
    }
    const payMovers = pay.filter(hasTravel);
    for (const c of payMovers) groups.set(c.moveGroup || c.id, (groups.get(c.moveGroup || c.id) || []).concat([c]));
    const moving = new Set([...groups.values()].flat());
    const fixed = inc.filter(c => c.cat !== 'Battery' && c.cat !== 'Payload' && !moving.has(c));
    const base = fixed.map(c => ({ c, mass: total(c), p: /** @type {Pos} */ (position(c, geo)) }));
    /** @param {Component} c @param {'min' | 'max'} end */
    const at = (c, end) => { const p = /** @type {Pos} */ (position(c, geo)); return Object.assign({}, p, { x: /** @type {number} */ (/** @type {{ min: number, max: number }} */ (c.travel)[end]) }); };

    /** @type {{ name: string, items: { c: Component, mass: number, p: Pos }[] }[]} */
    let moveStates = [{ name: '', items: [] }];
    for (const [k, members] of groups) {
      const label = members.length > 1 ? k : members[0].name;
      const onPay = members.every(c => c.cat === 'Payload');
      if (onPay) continue; // payload movers handled with the payload states
      moveStates = moveStates.flatMap(ms => /** @type {('min' | 'max')[]} */ (['min', 'max']).map(end => ({
        name: [ms.name, `${label} ${end === 'min' ? 'fwd' : 'aft'}`].filter(Boolean).join(' · '),
        items: ms.items.concat(members.map(c => ({ c, mass: total(c), p: at(c, end) }))),
      })));
    }
    const battStates = batts.length
      ? [['lightest', lay.battMin], ['heaviest', lay.battMax]].flatMap(([wn, mass]) =>
        [['fwd', 'min'], ['aft', 'max']].map(([pn, end]) => ({
          name: `${wn} batt ${pn}`,
          items: batts.map(c => {
            const p = battsMoveSelf ? at(c, /** @type {'min' | 'max'} */ (end)) : { x: /** @type {number} */ (end === 'min' ? lay.bayFwd : lay.bayAft), y: num(c.y) ? c.y : 0, z: num(c.z) ? c.z : 0 };
            return { c, mass: /** @type {number} */ (mass) * (num(c.qty) && c.qty >= 1 ? c.qty : 1), p };
          }),
        })))
      : [{ name: '', items: /** @type {{ c: Component, mass: number, p: Pos }[]} */ ([]) }];
    const payStates = subsets(pay).flatMap(on => {
      const off = pay.filter(c => !on.includes(c));
      let name;
      if (!pay.length) name = '';
      else if (!off.length) name = 'payload on';
      else if (off.every(c => c.releasable)) name = on.length ? `after release of ${off.map(c => c.name).join(', ')}` : 'payload released';
      else name = on.length ? `payload: ${on.map(c => c.name).join(', ')}` : 'no payload';
      const movers = on.filter(hasTravel);
      if (!movers.length) return [{ name, items: on.map(c => ({ c, mass: total(c), p: /** @type {Pos} */ (position(c, geo)) })) }];
      return /** @type {('min' | 'max')[]} */ (['min', 'max']).map(end => ({
        name: `${name} (${end === 'min' ? 'fwd' : 'aft'})`,
        items: on.map(c => ({ c, mass: total(c), p: hasTravel(c) ? at(c, end) : /** @type {Pos} */ (position(c, geo)) })),
      }));
    });

    const count = moveStates.length * battStates.length * payStates.length;
    const LIMIT = 4096;
    if (count > LIMIT) return { points: [], need: [`${count} combinations exceed the ${LIMIT} limit: group components that move together (move group)`] };
    /** @type {import('./types').ConfigPoint[]} */
    const points = [];
    for (const ms of moveStates) for (const b of battStates) for (const pl of payStates) {
      const s2 = sums(base.concat(ms.items, b.items, pl.items));
      points.push({ name: [ms.name, b.name, pl.name].filter(Boolean).join(' · ') || 'as placed', m: s2.m, x: s2.x, y: s2.y, z: s2.z, moment: s2.mx, batt: b.name, pay: pl.name });
    }
    return { points, need: [] };
  }

  /* Minimum body envelope around components with dimensions. */
  /** @param {PlacedItem[]} placed @param {number} cl @returns {import('./types').Envelope | null} */
  function envelope(placed, cl) {
    if (!placed.length) return null;
    /** @type {[number, number][]} */ const top = [];
    /** @type {[number, number][]} */ const side = [];
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, z0 = Infinity, z1 = -Infinity;
    for (const { c, p } of placed) {
      const hx = /** @type {number} */ (c.L) / 2 + cl, hy = /** @type {number} */ (c.W) / 2 + cl, hz = /** @type {number} */ (c.H) / 2 + cl;
      x0 = Math.min(x0, p.x - hx); x1 = Math.max(x1, p.x + hx);
      y0 = Math.min(y0, p.y - hy); y1 = Math.max(y1, p.y + hy);
      z0 = Math.min(z0, p.z - hz); z1 = Math.max(z1, p.z + hz);
      for (const sx of [-1, 1]) for (const s2 of [-1, 1]) {
        top.push([p.x + sx * hx, p.y + s2 * hy]);
        top.push([p.x + sx * hx, -(p.y + s2 * hy)]); // body is symmetric
        side.push([p.x + sx * hx, p.z + s2 * hz]);
      }
    }
    const w = 2 * Math.max(Math.abs(y0), Math.abs(y1));
    // Length is measured from the datum (nose plane) to the aft end of the envelope.
    return { x0, x1, z0, z1, l: x1, w, h: z1 - z0, top: hull(top), side: hull(side) };
  }

  /** Convex hull (monotone chain). @param {[number, number][]} pts @returns {[number, number][]} */
  function hull(pts) {
    const p = pts.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    if (p.length < 3) return p;
    /** @param {[number, number]} o @param {[number, number]} a @param {[number, number]} b */
    const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    /** @type {[number, number][]} */ const lo = [];
    /** @type {[number, number][]} */ const up = [];
    for (const q of p) { while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], q) <= 0) lo.pop(); lo.push(q); }
    for (let i = p.length - 1; i >= 0; i--) { const q = p[i]; while (up.length >= 2 && cross(up[up.length - 2], up[up.length - 1], q) <= 0) up.pop(); up.push(q); }
    up.pop(); lo.pop();
    return lo.concat(up);
  }

  /* Estimated box sizes (m) used only by "Seed layout" when a component has none. */
  /** @type {[RegExp, [number, number, number]][]} */
  const DIM_EST = [
    [/DS-51|EDF/, [0.13, 0.095, 0.095]],
    [/ESC/, [0.09, 0.05, 0.03]],
    [/6S LiPo/, [0.14, 0.045, 0.05]],
    [/4S 5000/, [0.155, 0.048, 0.035]],
    [/Pixhawk|Matek/, [0.055, 0.04, 0.017]],
    [/receiver/i, [0.02, 0.015, 0.006]],
    [/GPS/, [0.035, 0.035, 0.012]],
    [/airspeed/i, [0.03, 0.02, 0.012]],
    [/logger|telemetry|current|power module/i, [0.05, 0.03, 0.015]],
    [/servo/i, [0.03, 0.009, 0.02]],
  ];

  /* Plausible starting arrangement (stations from the nose datum): avionics forward, EDF aft,
   * batteries solved onto the target CG. Masses are never invented. */
  /**
   * @param {Component[]} components @param {string} caseId @param {Geo} v @param {Partial<LoadingCase>} [lay]
   * @returns {{ ok: boolean, msg: string }}
   */
  function seed(components, caseId, v, lay) {
    const need = ['x_LE_MAC', 'MAC', 'x_cg_tgt', 'y_e', 'x_e'];
    const lack = need.filter(k => !num(v[k]));
    if (lack.length) return { ok: false, msg: 'Seed needs: ' + lack.join(', ') + ' (solve geometry and stability first).' };
    const l = num(v.l_body) ? v.l_body : 0.58;
    const tail = l;
    for (const c of components) {
      if (c.auto) continue;
      if (!hasDims(c)) {
        const d = DIM_EST.find(([re]) => re.test(c.name));
        if (d && c.cat !== 'Structure' && c.cat !== 'Wiring') [c.L, c.W, c.H] = d[1];
      }
      const n = c.name;
      /** @type {[number, number, number] | null} */
      let p = null;
      if (c.cat === 'Propulsion' && /ring|lip/i.test(n)) p = [tail - 0.20, 0, 0];
      else if (c.cat === 'Propulsion') p = [tail - 0.09, 0, 0];
      else if (c.cat === 'ESC') p = [tail - 0.23, 0, 0.03];
      else if (/servo \(L\)/i.test(n)) p = [v.x_e - 0.02, -v.y_e, 0];
      else if (/servo \(R\)/i.test(n)) p = [v.x_e - 0.02, v.y_e, 0];
      else if (/airspeed/i.test(n)) p = [0.05, 0, 0];
      else if (/GPS/.test(n)) p = [0.15, 0, 0.025];
      else if (/receiver/i.test(n)) p = [0.10, 0.045, 0];
      else if (/Pixhawk|Matek/.test(n)) p = [0.11, 0, 0];
      else if (/telemetry/i.test(n)) p = [0.10, -0.045, 0];
      else if (/logger/i.test(n)) p = [0.185, 0.03, 0];
      else if (/current|power module/i.test(n)) p = [tail - 0.30, 0, 0.02];
      else if (/duct/i.test(n)) p = [tail - 0.26, 0, 0.035];
      else if (c.cat === 'Wiring') p = [tail - 0.30, 0, 0];
      else if (/centre-body|fuselage/i.test(n)) p = [0.45 * l, 0, 0];
      else if (/Fin/.test(n)) p = [tail - 0.06, 0, 0.04];
      else if (/hardware|screw|fastener/i.test(n)) p = [0.5 * l, 0, 0];
      else if (c.cat === 'Payload') p = [v.x_cg_tgt, 0, -0.02];
      else if (c.cat === 'Battery') p = null; // solved below
      else p = [0.4 * l, 0, 0];
      if (p && !hasPos(c)) { [c.x, c.y, c.z] = p; c.status = 'assumed'; }
    }
    const inc = components.filter(c => c.cases[caseId]);
    const batts = inc.filter(c => c.cat === 'Battery');
    const unknownMass = inc.filter(c => !hasMass(c)).map(c => c.name);
    if (!batts.length) return { ok: true, msg: 'Placed components (no battery in this case to balance with).' };
    let m = 0, mx = 0, mb = 0;
    for (const c of inc) {
      if (!hasMass(c)) continue;
      const cm = total(c);
      m += cm;
      if (c.cat === 'Battery') { mb += cm; continue; }
      const p = position(c, v);
      if (p) mx += cm * p.x;
    }
    const xb = (m * v.x_cg_tgt - mx) / mb;
    batts.forEach((c, i) => {
      c.x = xb; c.y = batts.length > 1 ? (i % 2 ? 1 : -1) * 0.026 : 0; c.z = 0;
    });
    // Estimated clearance reservations and travel (only where none were entered), and duct volumes.
    /** @type {Record<string, import('./types').Zone[]>} */
    const ZONES = {
      Battery: [{ type: 'removal', dir: '+z', size: 0.06 }, { type: 'connector', dir: '+x', size: 0.02 }],
      Propulsion: [{ type: 'removal', dir: '+x', size: 0.08 }, { type: 'wiring', dir: '-x', size: 0.015 }],
      ESC: [{ type: 'cooling', dir: 'all', size: 0.005 }, { type: 'connector', dir: '+x', size: 0.015 }],
      Avionics: [{ type: 'connector', dir: '+x', size: 0.01 }],
      Controls: [{ type: 'access', dir: '+z', size: 0.01 }],
    };
    for (const c of components) {
      if (c.auto || c.cat === 'Duct') continue;
      if ((!c.zones || !c.zones.length) && ZONES[c.cat] && hasDims(c)) c.zones = ZONES[c.cat].map(z => Object.assign({}, z));
      if (c.cat === 'Battery' && !(c.travel && num(c.travel.min) && num(c.travel.max))) {
        c.adjustable = true; c.moveGroup = c.moveGroup || 'battery';
        c.travel = { min: xb - 0.03, max: xb + 0.03 };
      }
    }
    if (!components.some(c => c.cat === 'Duct')) {
      const fanFace = tail - 0.09 - 0.065;
      const all = Object.fromEntries(Object.keys(components[0] ? components[0].cases : {}).map(k => [k, true]));
      /** @param {string} id @param {string} name @param {number} x @param {number} y @param {number} L @param {number} W @param {number} H @returns {Component} */
      const duct = (id, name, x, y, L, W, H) => ({ id, name, cat: 'Duct', mass: 0, x, y, z: 0, L, W, H, auto: null, releasable: false, cases: Object.assign({}, all), status: 'assumed', source: 'Seeded duct reservation (estimate)', qty: 1, shape: 'reserved', orient: 'x', zones: [], adjustable: false, travel: { min: null, max: null }, moveGroup: '', allowOutside: true });
      const xin = num(v.x_inlet) ? v.x_inlet : 0.25;
      if (fanFace > xin + 0.02) {
        components.push(duct('d_inL', 'Inlet duct (L)', (xin + fanFace) / 2, -0.035, fanFace - xin, 0.056, 0.056));
        components.push(duct('d_inR', 'Inlet duct (R)', (xin + fanFace) / 2, 0.035, fanFace - xin, 0.056, 0.056));
      }
      components.push(duct('d_noz', 'Nozzle / tail pipe', tail + 0.02, 0, 0.08, 0.062, 0.062));
    }
    for (const c of components) if (c.cat === 'Battery' && !hasPos(c)) { c.x = xb; c.y = /#2/.test(c.name) ? 0.026 : -0.026; c.z = 0; }
    if (lay) {
      if (!num(lay.bayFwd)) lay.bayFwd = xb - 0.03;
      if (!num(lay.bayAft)) lay.bayAft = xb + 0.03;
    }
    return {
      ok: true,
      msg: `Seeded layout: batteries at x = ${(xb * 1000).toFixed(0)} mm from the nose datum (travel ±30 mm), which puts the CG on target; estimated clearance zones and duct reservations added.` +
        (unknownMass.length ? ` Balance ignores ${unknownMass.length} items with no mass yet.` : '') + ' Positions and box sizes are estimates.',
    };
  }

  return { SUBSYSTEM, massProps, configurations, envelope, hull, seed, position, hasPos, hasDims, hasMass, total, subsystemOf };
})();
if (typeof module === 'object' && module.exports) module.exports = CG;
