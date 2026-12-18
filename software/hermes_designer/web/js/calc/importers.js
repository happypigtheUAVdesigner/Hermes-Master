// @ts-check
'use strict';
/* Importers for measured / manufacturer data. Formats are documented in docs/DATA-FORMATS.md.
 *
 * Thrust-vs-airspeed CSV:
 *   # optional comment lines start with '#'
 *   V_kmh,T_N,P_elec_W,I_A          ← header; speed column V_mps or V_kmh; thrust T_N or T_kgf;
 *   0,52.1,5480,123                   P_elec_W and I_A optional
 *   100,41.0,5390,121
 * Rows must have strictly increasing speed, thrust ≥ 0, and at least two rows. Nothing is guessed:
 * any malformed line rejects the file with the line number. */
var Importers = (function () {
  /** @typedef {import('../types').ThrustData} ThrustData */

  /**
   * @param {string} text
   * @param {{ name?: string, source?: string, date?: string, installed?: boolean }} [meta]
   * @returns {{ ok: true, data: ThrustData, warnings: string[] } | { ok: false, errors: string[] }}
   */
  function thrustCSV(text, meta) {
    /** @type {string[]} */ const errors = [];
    /** @type {string[]} */ const warnings = [];
    const lines = String(text || '').split(/\r?\n/).map((l, i) => ({ l: l.trim(), n: i + 1 })).filter(x => x.l && !x.l.startsWith('#'));
    if (!lines.length) return { ok: false, errors: ['The file is empty.'] };
    const head = lines[0].l.split(/[,;\t]/).map(h => h.trim().toLowerCase());
    const col = (/** @type {string[]} */ names) => head.findIndex(h => names.includes(h));
    const iVm = col(['v_mps', 'v (m/s)', 'v_m/s']), iVk = col(['v_kmh', 'v (km/h)', 'v_km/h']);
    const iTN = col(['t_n', 't (n)']), iTk = col(['t_kgf', 't (kgf)']);
    const iP = col(['p_elec_w', 'p (w)', 'p_w']), iI = col(['i_a', 'i (a)']);
    if (iVm < 0 && iVk < 0) errors.push(`Line ${lines[0].n}: header needs a speed column V_mps or V_kmh.`);
    if (iTN < 0 && iTk < 0) errors.push(`Line ${lines[0].n}: header needs a thrust column T_N or T_kgf.`);
    if (errors.length) return { ok: false, errors };
    /** @type {ThrustData['points']} */
    const points = [];
    for (const { l, n } of lines.slice(1)) {
      const c = l.split(/[,;\t]/).map(x => x.trim());
      /** @param {number} i @param {boolean} [opt] */
      const num = (i, opt) => {
        if (i < 0) return null;
        if (c[i] === undefined || c[i] === '') { if (!opt) errors.push(`Line ${n}: missing value in column ${head[i]}.`); return null; }
        const x = Number(c[i]);
        if (!isFinite(x)) { errors.push(`Line ${n}: "${c[i]}" in column ${head[i]} is not a number.`); return null; }
        return x;
      };
      const V = iVm >= 0 ? num(iVm) : (() => { const x = num(iVk); return x === null ? null : x / 3.6; })();
      const T = iTN >= 0 ? num(iTN) : (() => { const x = num(iTk); return x === null ? null : x * 9.80665; })();
      const P = num(iP, true), I = num(iI, true);
      if (V === null || T === null) continue;
      if (V < 0) errors.push(`Line ${n}: negative speed.`);
      if (T < 0) errors.push(`Line ${n}: negative thrust.`);
      if (P !== null && P < 0) errors.push(`Line ${n}: negative electrical power.`);
      if (I !== null && I < 0) errors.push(`Line ${n}: negative current.`);
      if (points.length) {
        const prev = points[points.length - 1][0];
        if (V === prev) errors.push(`Line ${n}: duplicate speed ${V.toFixed(3)} m/s.`);
        else if (V < prev) errors.push(`Line ${n}: speeds must increase down the file.`);
      }
      points.push([V, T, P, I]);
    }
    if (points.length < 2) errors.push('At least two data rows are needed for interpolation.');
    if (errors.length) return { ok: false, errors };
    if (points[0][0] > 0) warnings.push(`No static (V = 0) point: speeds below ${points[0][0].toFixed(1)} m/s are extrapolated.`);
    const m = meta || {};
    return {
      ok: true, warnings,
      data: { name: m.name || 'Imported thrust data', source: m.source || '', date: m.date || new Date().toISOString().slice(0, 10), notes: '', installed: !!m.installed, points },
    };
  }

  /**
   * Stability results from AVL (".st" / "ST" command output) or XFLR5 (stability analysis log / text export).
   * Coordinates are converted to the nose datum: x_datum = x_file·scale + offset.
   * AVL control derivatives (CLd01, Cmd01 …) are per DEGREE by AVL's convention; they are converted to per radian.
   * @param {string} text @param {{ offset: number, scale: number, control?: string }} o
   * @returns {{ ok: true, source: 'AVL' | 'XFLR5', x_np: number, CLa: number | null, Cma: number | null, CL_de: number | null, Cm_de: number | null, Cm0: number | null, x_e: number | null, notes: string[] } | { ok: false, errors: string[] }}
   */
  function stability(text, o) {
    const t = String(text || '');
    if (!t.trim()) return { ok: false, errors: ['The file is empty.'] };
    /** @param {RegExp} re */
    const grab = re => { const m = t.match(re); return m ? Number(m[1]) : null; };
    /** @type {string[]} */
    const notes = [];
    const isAVL = /Vortex Lattice Output|Xnp\s*=|AVL/i.test(t) && /Xnp\s*=/.test(t);
    const isX = /XFLR5|Neutral Point position/i.test(t);
    let x = null, src = /** @type {'AVL' | 'XFLR5'} */ ('AVL');
    if (isAVL) x = grab(/Xnp\s*=\s*([-+0-9.eE]+)/);
    else if (isX) { src = 'XFLR5'; x = grab(/Neutral Point position\s*=?\s*([-+0-9.eE]+)/i); }
    if (x === null || !isFinite(x)) return { ok: false, errors: ['No neutral point found (AVL "Xnp =" or XFLR5 "Neutral Point position =").'] };
    const c = o.control || 'd01';
    const deg2rad = 180 / Math.PI;
    const CLa = grab(/CLa\s*=\s*([-+0-9.eE]+)/), Cma = grab(/Cma\s*=\s*([-+0-9.eE]+)/);
    let CLd = grab(new RegExp('CL' + c + '\\s*=\\s*([-+0-9.eE]+)')), Cmd = grab(new RegExp('Cm' + c + '\\s*=\\s*([-+0-9.eE]+)'));
    if (src === 'AVL' && CLd !== null) { CLd *= deg2rad; notes.push('AVL control derivatives converted from per degree to per radian.'); }
    if (src === 'AVL' && Cmd !== null) Cmd *= deg2rad;
    const Cm0 = grab(/Cmtot\s*=\s*([-+0-9.eE]+)/);
    if (Cm0 !== null) notes.push('Cmtot is the total moment at the analysed condition, not necessarily the zero-lift Cm₀: not imported as Cm₀.');
    // Cm_δ is about the file's reference point; convert it to the equivalent elevon load station instead:
    // Cm_δ,ref = −CL_δ·(x_e − x_ref)/c_ref  ⇒  x_e = x_ref − Cm_δ·c_ref/CL_δ.
    const Xref = grab(/Xref\s*=\s*([-+0-9.eE]+)/), Cref = grab(/Cref\s*=\s*([-+0-9.eE]+)/);
    let x_e = null;
    if (CLd !== null && Cmd !== null && Xref !== null && Cref !== null && CLd !== 0) {
      x_e = (Xref - Cmd * Cref / CLd) * o.scale + o.offset;
      notes.push('Elevon load station x_e derived from Cm_δ about X_ref (moment reference transferred to the nose datum).');
    }
    return { ok: true, source: src, x_np: x * o.scale + o.offset, CLa, Cma, CL_de: CLd, Cm_de: Cmd, Cm0: null, x_e, notes };
  }

  return { thrustCSV, stability };
})();
if (typeof module === 'object' && module.exports) module.exports = Importers;
