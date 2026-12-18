// @ts-check
'use strict';
/* Unit system.
 * Internal values are SI: m, m², kg, N, s, W, J, Pa, and RADIANS for angles (schema v3).
 * Display units are converted only at the input/output boundary: SI = display·factor + offset. */
var Units = (function () {
  const DEG = Math.PI / 180;

  /** @typedef {[label: string, factor: number, offset?: number]} UnitDef */
  /** @type {Record<string, UnitDef[]>} */
  const DIMS = {
    none: [['–', 1]],
    frac: [['–', 1], ['%', 0.01]],
    len: [['m', 1], ['mm', 1e-3], ['cm', 1e-2], ['in', 0.0254], ['ft', 0.3048]],
    area: [['m²', 1], ['cm²', 1e-4], ['mm²', 1e-6], ['dm²', 1e-2], ['in²', 0.00064516], ['ft²', 0.09290304]],
    vol: [['L', 1e-3], ['cm³', 1e-6], ['m³', 1]],
    speed: [['m/s', 1], ['km/h', 1 / 3.6], ['kt', 0.514444], ['mph', 0.44704], ['ft/s', 0.3048]],
    mass: [['kg', 1], ['g', 1e-3], ['lb', 0.45359237]],
    force: [['N', 1], ['kgf', 9.80665], ['gf', 0.00980665], ['lbf', 4.4482216]],
    press: [['Pa', 1], ['kPa', 1000], ['psf', 47.880259], ['psi', 6894.757]],
    wl: [['N/m²', 1], ['kg/m²', 9.80665], ['g/dm²', 0.0980665], ['lb/ft²', 47.880259]],
    power: [['W', 1], ['kW', 1000], ['hp', 745.7]],
    angle: [['deg', DEG], ['rad', 1]],
    perrad: [['/rad', 1], ['/deg', 1 / DEG]],
    temp: [['K', 1, 0], ['°C', 1, 273.15]],
    dtemp: [['K', 1]],
    dens: [['kg/m³', 1]],
    visc: [['Pa·s', 1]],
    kvisc: [['m²/s', 1]],
    perlen: [['/m', 1]],
    time: [['s', 1], ['min', 60]],
    energy: [['Wh', 3600], ['kJ', 1000], ['J', 1]],
    charge: [['Ah', 1], ['mAh', 1e-3]],
    current: [['A', 1]],
    voltage: [['V', 1]],
    rpm: [['rpm', 1], ['krpm', 1000]],
    moment: [['N·m', 1], ['kgf·cm', 0.0980665], ['N·mm', 1e-3]],
    inertia: [['kg·m²', 1], ['g·cm²', 1e-7]],
    mdot: [['kg/s', 1], ['g/s', 1e-3]],
    rate: [['deg/s', DEG], ['rad/s', 1]],
    specE: [['Wh/kg', 1]],
    eperdist: [['Wh/km', 1]],
    spower: [['W/kg', 1]],
    gload: [['g', 1]],
    dist: [['km', 1000], ['m', 1]],
    re: [['–', 1]],
    resist: [['mΩ', 1e-3], ['Ω', 1]],
    stress: [['MPa', 1e6], ['GPa', 1e9], ['kPa', 1e3], ['Pa', 1], ['psi', 6894.757]],
  };

  /** @param {string} dim */
  function unitsFor(dim) { return DIMS[dim] || DIMS.none; }

  /** @param {string} dim @param {string} label @returns {UnitDef} */
  function find(dim, label) {
    const list = unitsFor(dim);
    return list.find(u => u[0] === label) || list[0];
  }

  /** SI → display. Non-finite input is returned unchanged (callers show it as missing).
   * @param {number} si @param {string} dim @param {string} label */
  function toDisplay(si, dim, label) {
    if (typeof si !== 'number' || !isFinite(si)) return si;
    const u = find(dim, label);
    return (si - (u[2] || 0)) / u[1];
  }

  /** display → SI. @param {number} x @param {string} dim @param {string} label */
  function fromDisplay(x, dim, label) {
    const u = find(dim, label);
    return x * u[1] + (u[2] || 0);
  }

  /**
   * Parse a number typed by the user. Accepts "1,234.5", "1.3e6", "1.3×10^6", "1.3×10⁶".
   * @param {string} raw
   * @returns {{ empty: true } | { empty: false, value: number } | { empty: false, error: string }}
   */
  function parse(raw) {
    const SUPER = { '⁻': '-', '⁰': '0', '¹': '1', '²': '2', '³': '3', '⁴': '4', '⁵': '5', '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9' };
    const s = String(raw).trim().replace(/,/g, '')
      .replace(/[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]/g, c => /** @type {Record<string,string>} */ (SUPER)[c])
      .replace(/\s*[×x*]\s*10\^?/i, 'e');
    if (s === '') return { empty: true };
    const n = Number(s);
    if (!isFinite(n)) return { empty: false, error: `"${raw}" is not a number` };
    return { empty: false, value: n };
  }

  /** @type {Record<string, string>} */
  const SUP = { '-': '⁻', '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹' };

  /**
   * Format with `sig` significant figures (default 4). Large/small magnitudes use ×10ⁿ.
   * @param {number | undefined | null} v @param {number} [sig]
   */
  function fmt(v, sig) {
    if (v === undefined || v === null || typeof v !== 'number' || !isFinite(v)) return '—';
    sig = sig || 4;
    const a = Math.abs(v);
    if (a !== 0 && (a >= 1e6 || a < 1e-3)) {
      const e = Math.floor(Math.log10(a));
      const m = v / Math.pow(10, e);
      return `${Number(m.toPrecision(Math.min(sig, 3)))}×10${String(e).split('').map(c => SUP[c]).join('')}`;
    }
    return String(Number(v.toPrecision(sig)));
  }

  return { DIMS, DEG, unitsFor, toDisplay, fromDisplay, parse, fmt };
})();
if (typeof module === 'object' && module.exports) module.exports = Units;
