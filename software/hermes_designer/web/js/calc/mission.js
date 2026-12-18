// @ts-check
'use strict';
/* Mission segments and electrical energy integration.
 *
 * Each segment is evaluated at one representative flight condition through FlightCalc (the shared engine):
 *   cruise / dash / loiter / turn / recovery / reserve : T_req = D(V, n)
 *   climb          : T_req = D + W·ROC/V,   t = Δh/ROC
 *   descent        : T_req = D − W·ROC/V,   t = Δh/ROC  (T_req ≤ 0 → propulsion idle, only auxiliary loads)
 *   acceleration   : T_req = D(V_mean) + m·(V₂ − V₁)/t   (V₁ = previous segment speed)
 *   launch         : full power for the stated time (catapult provides the kinetic energy)
 * Energy E = (P_elec,prop + P_aux)·t, with P_elec,prop from the PART-THROTTLE fan point, never from maximum power
 * unless the segment is flown at full throttle. Reserve = reserve segments + f_reserve × usable energy.
 * Battery: the open-circuit voltage falls linearly with the used fraction of usable energy (full → end-of-window OCV),
 * evaluated at each segment's midpoint; current and voltage sag come from the internal-resistance model. A segment
 * no longer than t_burst may use the burst current rating; a longer one needing more than the continuous rating fails
 * the thermal-duration check. Energy capacity and power capability are separate verdicts.
 * Simplification: one representative condition per segment (mean speed for acceleration). */
var MissionCalc = (function () {
  /** @typedef {import('../types').Values} Values */
  /** @typedef {import('../types').Segment} Segment */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('./flight.js')} */
  const F = req ? require('./flight.js') : g.FlightCalc;
  /** @type {typeof import('../aero.js')} */
  const A = req ? require('../aero.js') : g.Aero;
  /** @type {typeof import('../battery.js')} */
  const Battery = req ? require('../battery.js') : g.Battery;

  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);

  /** Segment kinds and the fields each one uses. */
  const KINDS = Object.freeze({
    launch: { label: 'Launch', uses: ['speed', 'duration'] },
    accel: { label: 'Acceleration', uses: ['speed', 'duration'] },
    climb: { label: 'Climb', uses: ['speed', 'dh', 'roc'] },
    cruise: { label: 'Cruise', uses: ['speed', 'duration', 'distance'] },
    dash: { label: 'High-speed dash', uses: ['speed', 'duration', 'distance'] },
    turn: { label: 'Turn', uses: ['speed', 'duration', 'n'] },
    loiter: { label: 'Loiter', uses: ['speed', 'duration'] },
    descent: { label: 'Descent', uses: ['speed', 'dh', 'roc'] },
    recovery: { label: 'Landing / recovery', uses: ['speed', 'duration'] },
    reserve: { label: 'Reserve (not flown)', uses: ['speed', 'duration'] },
  });
  /** Speed modes: where a segment's speed comes from. */
  const SPEED_MODES = Object.freeze({
    value: 'Entered value', target: 'Target speed V_tgt', turn: 'Turn speed V_turn', climb: 'Climb speed V_climb',
    launch: 'Launch speed V_L', stall: 'k × stall speed', bestEndurance: 'Best-endurance speed', bestRange: 'Best-range speed',
  });

  /**
   * Resolve a segment's speed. @param {Segment} s @param {Values} v
   * @param {{ endurance?: { V: number }, range?: { V: number } } | null} best
   * @returns {{ V: number | null, why?: string }}
   */
  function speedOf(s, v, best) {
    switch (s.speedMode) {
      case 'value': return fin(s.V) ? { V: s.V } : { V: null, why: 'enter the segment speed' };
      case 'target': return fin(v.V_tgt) ? { V: v.V_tgt } : { V: null, why: 'V_tgt unknown' };
      case 'turn': return fin(v.V_turn) ? { V: v.V_turn } : { V: null, why: 'V_turn unknown' };
      case 'climb': return fin(v.V_climb) ? { V: v.V_climb } : { V: null, why: 'V_climb unknown' };
      case 'launch': if (v.vto_on) return fin(v.Vz_vto) ? { V: v.Vz_vto } : { V: null, why: 'vertical climb speed V_z unknown' };
        return fin(v.V_launch) ? { V: v.V_launch } : { V: null, why: 'launch speed unknown (needs k_L and V_s)' };
      case 'stall': return fin(v.Vs) && fin(s.k) ? { V: v.Vs * /** @type {number} */ (s.k) } : { V: null, why: 'needs stall speed and k' };
      case 'bestEndurance': return best && best.endurance ? { V: best.endurance.V } : { V: null, why: 'best-endurance speed unknown (needs propulsion, efficiencies and auxiliary loads)' };
      case 'bestRange': return best && best.range ? { V: best.range.V } : { V: null, why: 'best-range speed unknown' };
      default: return { V: null, why: 'unknown speed mode' };
    }
  }

  /**
   * @param {Values} v solved design values
   * @param {Segment[]} segments
   */
  function compute(v, segments) {
    const bs = F.bestSpeeds(v);
    const best = bs.ok ? { endurance: bs.endurance, range: bs.range } : null;
    const m = v.W / A.G;
    /** @type {any[]} */
    const rows = [];
    let prevV = null;
    const socModel = fin(v.N_s) && fin(v.V_cell_full) && fin(v.V_cell_end) && fin(v.E_use);
    let Eused = 0;
    for (const s of segments) {
      /** @type {string[]} */
      const issues = [];
      const sp = speedOf(s, v, best);
      const row = { id: s.id, name: s.name, kind: s.kind, V: sp.V, h: fin(s.h) ? s.h : v.h, duration: /** @type {number | null} */ (null), distance: /** @type {number | null} */ (null), Treq: /** @type {number | null} */ (null), Tavail: /** @type {number | null} */ (null), Pshaft: /** @type {number | null} */ (null), PelecProp: /** @type {number | null} */ (null), Paux: /** @type {number | null} */ (null), Pelec: /** @type {number | null} */ (null), E: /** @type {number | null} */ (null), thrustMargin: /** @type {number | null} */ (null), eta: /** @type {number | null} */ (null), feasible: true, issues, point: /** @type {any} */ (null), burst: false, Voc: /** @type {number | null} */ (null), I: /** @type {number | null} */ (null), Vload: /** @type {number | null} */ (null), limit: /** @type {string | null} */ (null), remaining: /** @type {number | null} */ (null) };
      rows.push(row);
      if (sp.V === null) { issues.push(sp.why || 'speed unknown'); row.feasible = false; prevV = null; continue; }
      const V = sp.V;
      /** @type {Parameters<typeof F.evaluate>[1]} */
      const cond = { V, h: row.h, throttle: 'required' };
      // duration
      if (s.kind === 'climb' || s.kind === 'descent') {
        if (!(fin(s.dh) && s.dh > 0 && fin(s.roc) && s.roc > 0)) { issues.push('enter height change Δh > 0 and rate > 0'); row.feasible = false; continue; }
        row.duration = s.dh / s.roc;
        cond.gamma = (s.kind === 'climb' ? 1 : -1) * Math.asin(Math.min(1, s.roc / V));
        cond.h = row.h + (s.kind === 'climb' ? 1 : -1) * s.dh / 2;
      } else if ((s.kind === 'cruise' || s.kind === 'dash') && fin(s.distance) && s.distance > 0 && !fin(s.duration)) {
        row.duration = s.distance / V;
      } else if (fin(s.duration) && s.duration > 0) row.duration = s.duration;
      else { issues.push('enter a duration'); row.feasible = false; continue; }
      if (s.kind === 'turn') cond.n = fin(s.n) && s.n >= 1 ? s.n : (fin(v.phi_turn) ? 1 / Math.cos(v.phi_turn) : 1);
      if (s.kind === 'launch' && v.vto_on) {
        // Tail-sitter: nose-up vertical climb at V_z — no wing lift, thrust = weight + drag (+ acceleration).
        cond.gamma = Math.PI / 2;
        issues.push('Vertical take-off: fan thrust carries the full weight; the transition to wing-borne flight is not modelled.');
      } else if (s.kind === 'launch') cond.throttle = 'max';
      if (s.kind === 'accel') {
        const V1 = prevV !== null ? prevV : (fin(v.V_launch) ? v.V_launch : null);
        if (V1 === null) { issues.push('acceleration needs a previous segment speed'); row.feasible = false; continue; }
        cond.V = 0.5 * (V1 + V);
        cond.accel = (V - V1) / /** @type {number} */ (row.duration);
        row.V = V;
      }
      // Battery state at the segment midpoint (reserve segments are assumed flown after the mission).
      // Two passes: at the segment-start state of charge, then at the segment's own energy midpoint,
      // so the open-circuit voltage can only fall through the mission.
      if (socModel && fin(Eused)) {
        cond.Voc = Battery.ocv(v.N_s, v.V_cell_full, v.V_cell_end, Eused / v.E_use);
        const first = F.evaluate(v, cond);
        const P0 = first.Pelec !== null ? first.Pelec : (first.fanFull ? first.fanFull.Pelec : 0);
        cond.Voc = Battery.ocv(v.N_s, v.V_cell_full, v.V_cell_end, (Eused + 0.5 * P0 * /** @type {number} */ (row.duration)) / v.E_use);
      }
      const canBurst = fin(v.t_burst) && fin(v.I_lim_burst) && /** @type {number} */ (row.duration) <= v.t_burst;
      let pt = F.evaluate(v, cond);
      row.burst = false;
      if (!pt.fanPart && pt.Tavail !== null) {
        const pb = fin(v.I_lim_burst) ? F.evaluate(v, Object.assign({}, cond, { burst: true })) : null;
        if (pb && pb.fanPart) {
          if (canBurst) { pt = pb; row.burst = true; issues.push(`Uses the burst current rating for ${row.duration} s (≤ t_burst ${v.t_burst} s).`); }
          else issues.push(`Needs more than the continuous current rating for ${row.duration} s — longer than the burst duration t_burst${fin(v.t_burst) ? ' = ' + v.t_burst + ' s' : ' (unknown)'}: thermal-duration failure.`);
        }
      } else if (s.kind === 'launch' && canBurst) {
        pt = F.evaluate(v, Object.assign({}, cond, { burst: true })); row.burst = true;
      }
      row.point = pt;
      row.Voc = fin(cond.Voc) ? cond.Voc : (fin(v.V_pack_nom) ? v.V_pack_nom : null);
      row.I = pt.fanPart ? pt.fanPart.I : null;
      row.Vload = pt.fanPart ? pt.fanPart.Vload : null;
      row.limit = pt.limitText;
      row.distance = s.kind === 'launch' && v.vto_on ? 0 : cond.V * /** @type {number} */ (row.duration);
      row.Treq = pt.Treq; row.Tavail = pt.Tavail; row.thrustMargin = pt.thrustMargin;
      row.Paux = pt.Paux; row.eta = pt.etaProp;
      for (const fl of pt.flags) if (fl.level !== 'info' && fl.code !== 'STALL_UNKNOWN') issues.push(fl.text);
      if (pt.belowStall || pt.machInvalid) row.feasible = false;
      if (s.kind === 'descent' && pt.Treq <= 0) {
        row.Pshaft = 0; row.PelecProp = 0;
        issues.push('Idle descent: required thrust ≤ 0, propulsion power taken as zero.');
      } else if (pt.fanPart) {
        row.Pshaft = pt.PshaftReq; row.PelecProp = pt.PelecProp;
      } else if (pt.Tavail !== null) {
        row.feasible = false;
      }
      if (row.PelecProp !== null && pt.Paux !== null) row.Pelec = row.PelecProp + pt.Paux;
      if (s.kind === 'descent' && pt.Treq <= 0 && pt.Paux !== null && fin(row.Voc)) {
        const cur = Battery.current(pt.Paux, row.Voc, fin(v.R_pack) ? v.R_pack : 0);
        if (cur.ok) { row.I = cur.I; row.Vload = cur.V; }
      }
      if (row.Pelec !== null) row.E = row.Pelec * /** @type {number} */ (row.duration);
      if (s.kind !== 'reserve') Eused = row.E !== null ? Eused + row.E : NaN;
      row.remaining = fin(v.E_use) && fin(Eused) ? v.E_use - Eused : null;
      prevV = V;
    }

    const flown = rows.filter(r => r.kind !== 'reserve');
    const reserveRows = rows.filter(r => r.kind === 'reserve');
    const sum = (/** @type {any[]} */ rs, /** @type {(r: any) => number | null} */ f) => rs.every(r => f(r) !== null) ? rs.reduce((a, r) => a + /** @type {number} */ (f(r)), 0) : null;
    const Eprop = sum(flown, r => r.PelecProp !== null && r.duration !== null ? r.PelecProp * r.duration : null);
    const t = sum(flown, r => r.duration);
    /** @param {string} k */
    const auxE = k => (fin(v[k]) && t !== null ? v[k] * t : null);
    const Eav = auxE('P_avionics'), Esv = auxE('P_servo'), Epl = auxE('P_payload');
    const Emission = sum(flown, r => r.E);
    const EreserveSeg = sum(reserveRows, r => r.E);
    const Eusable = fin(v.E_use) ? v.E_use : null;
    const EreserveFrac = Eusable !== null && fin(v.f_reserve) ? Eusable * v.f_reserve : null;
    const Ereserve = EreserveFrac !== null && EreserveSeg !== null ? EreserveFrac + EreserveSeg : null;
    const margin = Eusable !== null && Emission !== null && Ereserve !== null ? Eusable - Emission - Ereserve : null;
    const allFeasible = rows.every(r => r.feasible);
    /** @type {string[]} */
    const needs = [];
    if (Eusable === null) needs.push('usable battery energy (C_Ah, N_s, f_use)');
    if (!fin(v.f_reserve)) needs.push('reserve fraction f_reserve');
    if (F.auxPower(v) === null) needs.push('auxiliary loads (P_avionics, P_servo, P_payload)');
    if (Emission === null) needs.push('an energy value for every segment');

    // Endurance and range estimates from usable energy less reserve, at the electric best speeds.
    const Eavail = Eusable !== null && Ereserve !== null ? Eusable - Ereserve : null;
    const endurance = best && Eavail !== null && best.endurance.Pelec ? Eavail / best.endurance.Pelec : null;
    const range = best && Eavail !== null && best.range.Pelec ? Eavail / best.range.Pelec * best.range.V : null;
    // Electrical (power-capability) results, separate from energy capacity.
    const withI = flown.filter(r => fin(r.I));
    const Iavg = t && withI.length === flown.length ? flown.reduce((a, r) => a + r.I * r.duration, 0) / t : null;
    const peak = withI.reduce((a, r) => (!a || r.I > a.I ? r : a), null);
    const minV = withI.reduce((a, r) => (!a || r.Vload < a.Vload ? r : a), null);
    const electrical = {
      Iavg, Ipeak: peak ? peak.I : null, IpeakSeg: peak ? peak.name : null,
      Icont: fin(v.I_lim) ? v.I_lim : null, Iburst: fin(v.I_lim_burst) ? v.I_lim_burst : null,
      IbattCont: fin(v.I_batt_max) ? v.I_batt_max : null, IbattBurst: fin(v.I_batt_burst) ? v.I_batt_burst : null, Iesc: fin(v.I_esc) ? v.I_esc : null,
      VloadMin: minV ? minV.Vload : null, VloadMinSeg: minV ? minV.name : null, Vmin: fin(v.V_min_pack) ? v.V_min_pack : null,
      sagMax: withI.reduce((a, r) => (fin(r.Voc) ? Math.max(a, r.Voc - r.Vload) : a), 0) || null,
      tBurst: fin(v.t_burst) ? v.t_burst : null,
      burstSegments: rows.filter(r => r.burst).map(r => r.name),
      limiting: peak && peak.limit ? peak.limit : null,
      socModel,
    };
    const powerPass = rows.every(r => r.feasible) && withI.length === flown.length ? true : (rows.some(r => !r.feasible && r.point && r.point.Tavail !== null) ? false : null);
    return {
      rows, best, feasible: allFeasible, electrical,
      energyPass: margin !== null ? margin >= 0 : null,
      powerPass,
      totals: {
        duration: t, distance: sum(flown, r => r.distance), Eprop, Eavionics: Eav, Eservo: Esv, Epayload: Epl, Emission,
        Enominal: fin(v.E_bat) ? v.E_bat : null, Eusable, fUsable: fin(v.f_use) ? v.f_use : null,
        EreserveSeg, EreserveFrac, Ereserve, margin, Eavail,
        Pavg: Emission !== null && t ? Emission / t : null,
        Ppeak: rows.reduce((a, r) => (r.Pelec !== null && r.Pelec > a ? r.Pelec : a), 0) || null,
        endurance, range,
      },
      pass: margin === null || powerPass === null ? (powerPass === false || (margin !== null && margin < 0) ? false : null) : margin >= 0 && powerPass,
      needs,
    };
  }

  /** Default Hermes mission (SI). @returns {Segment[]} */
  function defaults() {
    /** @param {string} id @param {string} name @param {Segment['kind']} kind @param {Partial<Segment>} o @returns {Segment} */
    const S = (id, name, kind, o) => Object.assign({ id, name, kind, speedMode: 'value', V: null, k: null, h: null, duration: null, distance: null, dh: null, roc: null, n: null }, o);
    return [
      S('s1', 'Vertical take-off (tail-sitter) + transition', 'launch', { speedMode: 'launch', duration: 10 }),
      S('s2', 'Climb to 100 m', 'climb', { speedMode: 'climb', dh: 90, roc: 10 }),
      S('s3', 'Accelerate to 520 km/h', 'accel', { speedMode: 'target', duration: 20 }),
      S('s4', 'Speed passes', 'dash', { speedMode: 'target', duration: 60 }),
      S('s5', 'Course turns', 'turn', { speedMode: 'turn', duration: 40 }),
      S('s6', 'Loiter', 'loiter', { speedMode: 'bestEndurance', duration: 60 }),
      S('s7', 'Descent', 'descent', { speedMode: 'value', V: 40, dh: 90, roc: 3 }),
      S('s8', 'Recovery approach', 'recovery', { speedMode: 'stall', k: 1.3, duration: 20 }),
    ];
  }

  return { KINDS, SPEED_MODES, speedOf, compute, defaults };
})();
if (typeof module === 'object' && module.exports) module.exports = MissionCalc;
