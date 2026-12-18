// @ts-check
'use strict';
/* Aerodynamic and performance functions shared by the model rules and the calculation modules.
 * All angles are RADIANS. Empirical fits that were published in degrees convert internally. */
var Aero = (function () {
  /** @typedef {import('./types').DragState} DragState */
  /** @typedef {import('./types').ThrustState} ThrustState */
  /** @typedef {import('./types').DragPoint} DragPoint */
  const req = typeof module === 'object' && module.exports;
  /** @type {typeof import('./edf.js')} */
  const EDF = req ? require('./edf.js') : /** @type {any} */ (globalThis).EDF;
  /** @type {typeof import('./tolerances.js')} */
  const Tol = req ? require('./tolerances.js') : /** @type {any} */ (globalThis).Tolerances;
  /** @type {typeof import('./propulsion.js')} */
  const Prop = req ? require('./propulsion.js') : /** @type {any} */ (globalThis).Propulsion;

  const G = 9.80665, R = 287.053, GAMMA = 1.4, CP = 1004.7, RHO0 = 1.225;
  const DEG = Math.PI / 180;

  /** ISA troposphere with a temperature offset. Pressure follows the standard profile (ΔT does not change p).
   * @param {number} h geometric altitude, m @param {number} dT K */
  function isa(h, dT) {
    const Tstd = 288.15 - 0.0065 * h;
    const T = Tstd + (dT || 0);
    const p = 101325 * Math.pow(Tstd / 288.15, 5.25588);
    const rho = p / (R * T);
    return { T, p, rho, a: Math.sqrt(GAMMA * R * T), mu: 1.458e-6 * Math.pow(T, 1.5) / (T + 110.4) };
  }

  /** Sweep of the line at chord fraction n, from the leading-edge sweep (rad → rad).
   * tanΛ_n = tanΛ_LE − (4n/AR)(1 − λ)/(1 + λ)
   * @param {number} le @param {number} n @param {number} ARw @param {number} taper */
  function sweepAt(le, n, ARw, taper) {
    return Math.atan(Math.tan(le) - (4 * n / ARw) * (1 - taper) / (1 + taper));
  }

  /** Turbulent flat-plate skin friction with compressibility (Raymer 12.27). @param {number} Re @param {number} M */
  const cfTurb = (Re, M) => 0.455 / Math.pow(Math.log10(Re), 2.58) / Math.pow(1 + 0.144 * M * M, 0.65);
  /** Blasius laminar skin friction. @param {number} Re */
  const cfLam = Re => 1.328 / Math.sqrt(Re);
  /** Mixed laminar/turbulent flat plate: laminar up to x_t = xl·L, turbulent afterwards.
   * @param {number} Re @param {number} M @param {number} xl */
  function cfMixed(Re, M, xl) {
    const t = cfTurb(Re, M);
    if (!(xl > 0)) return t;
    const Ret = xl * Re;
    if (Ret < 1e3) return t;
    return t - xl * (cfTurb(Ret, M) - cfLam(Ret));
  }

  /** Lifting-surface form factor (Raymer 12.30). @param {number} tc @param {number} xcm @param {number} M @param {number} sweepTmax rad */
  const ffWing = (tc, xcm, M, sweepTmax) =>
    (1 + 0.6 / xcm * tc + 100 * Math.pow(tc, 4)) * (1.34 * Math.pow(Math.max(M, 1e-3), 0.18) * Math.pow(Math.cos(sweepTmax), 0.28));
  /** Body form factor (Raymer 12.31), f = fineness ratio. @param {number} f */
  const ffBody = f => 1 + 60 / Math.pow(f, 3) + f / 400;

  /** DATCOM/Helmbold lift-curve slope, per rad. @param {number} AR @param {number} M @param {number} sweepTmax rad @param {number} eta */
  function clAlpha(AR, M, sweepTmax, eta) {
    const b2 = 1 - M * M;
    const t = Math.tan(sweepTmax);
    return 2 * Math.PI * AR / (2 + Math.sqrt(4 + (AR * AR * b2 / (eta * eta)) * (1 + t * t / b2)));
  }

  /** Oswald efficiency, Nita & Scholz (2012) with the jet-transport k_e,D0 = 0.873.
   * LEGACY/LOW-CONFIDENCE for this aircraft: fitted to conventional transport aircraft.
   * The published fit uses the quarter-chord sweep in degrees.
   * @param {number} AR @param {number} taper @param {number} sweepC4 rad @param {number} M */
  function oswald(AR, taper, sweepC4, M) {
    const dl = -0.357 + 0.45 * Math.exp(-0.0375 * (sweepC4 / DEG));
    const x = taper - dl;
    const f = 0.0524 * x ** 4 - 0.15 * x ** 3 + 0.1659 * x ** 2 - 0.0706 * x + 0.0119;
    const eTheo = 1 / (1 + f * AR);
    const kD0 = 0.873;
    const kM = M > 0.3 ? 1 - 0.00152 * Math.pow(M / 0.3 - 1, 10.82) : 1;
    return eTheo * kD0 * kM;
  }

  /** Korn equation drag-divergence Mach (κA = 0.87 for NACA 6-series). @param {number} tc @param {number} sweepC2 rad @param {number} CL */
  function mdd(tc, sweepC2, CL) {
    const c = Math.cos(sweepC2);
    return 0.87 / c - tc / (c * c) - CL / (10 * c * c * c);
  }
  /** @param {number} tc @param {number} sweepC2 @param {number} CL */
  const mcrit = (tc, sweepC2, CL) => mdd(tc, sweepC2, CL) - Math.pow(0.1 / 80, 1 / 3);
  /** Lock's fourth-power wave-drag rise. @param {number} M @param {number} Mc */
  const cdWave = (M, Mc) => (M > Mc ? 20 * Math.pow(M - Mc, 4) : 0);

  /** Isentropic critical pressure coefficient. @param {number} M */
  function cpCrit(M) {
    const g = GAMMA;
    return 2 / (g * M * M) * (Math.pow((2 + (g - 1) * M * M) / (g + 1), g / (g - 1)) - 1);
  }

  /** Drag polar state for level flight at speed V (n = load factor).
   * @param {DragState} s @param {number} V @param {number} [n] @returns {DragPoint} */
  function dragAt(s, V, n) {
    n = n || 1;
    const q = 0.5 * s.rho * V * V;
    const CL = n * s.W / (q * s.S);
    const M = V / s.a;
    const Mc = mcrit(s.tc, s.sweepC2, Math.abs(CL));
    const CDw = cdWave(M, Mc);
    const CDi = s.K * CL * CL;
    const CD = s.CD0 + CDi + CDw;
    return { q, CL, CD, CDi, CDw, M, D: q * s.S * CD, D0: q * s.S * s.CD0, Di: q * s.S * CDi, Dw: q * s.S * CDw };
  }

  /** Installed, electrically limited full-throttle thrust at speed V (the coupled propulsion solver).
   * @param {ThrustState} s @param {number} V */
  function thrustAt(s, V) {
    return Prop.full(s, V);
  }

  /** Analysed speed range for level-flight intersections (m/s). */
  const LEVEL_RANGE = Object.freeze({ lo: 5, hi: 400, step: 1 });

  /**
   * Every speed in the analysed range where available thrust equals drag, found by a 1 m/s scan and bisection.
   * type 'max': thrust falls below drag with increasing speed (an upper level-flight limit);
   * type 'min': thrust rises above drag (a lower, thrust-limited speed). Several may exist; none are discarded here.
   * `excessAtTop` is true when thrust still exceeds drag at the top of the range (V_max lies beyond it).
   * @param {DragState & ThrustState} s @param {{ lo?: number, hi?: number }} [range]
   * @returns {{ crossings: { V: number, type: 'max' | 'min' }[], excessAtTop: boolean, excessAtBottom: boolean }}
   */
  function levelCrossings(s, range) {
    const lo0 = range && range.lo ? range.lo : LEVEL_RANGE.lo, hi0 = range && range.hi ? range.hi : LEVEL_RANGE.hi;
    const f = (/** @type {number} */ V) => thrustAt(s, V).T - dragAt(s, V).D;
    /** @type {{ V: number, type: 'max' | 'min' }[]} */
    const crossings = [];
    let prevV = lo0, prev = f(lo0);
    const first = prev;
    for (let V = lo0 + LEVEL_RANGE.step; V <= hi0 + 1e-9; V += LEVEL_RANGE.step) {
      const cur = f(V);
      if ((prev > 0) !== (cur > 0)) {
        let a = prevV, b = V;
        for (let k = 0; k < 60 && b - a > Tol.T.SPEED_ABS; k++) { const m = 0.5 * (a + b); if ((f(m) > 0) === (prev > 0)) a = m; else b = m; }
        crossings.push({ V: 0.5 * (a + b), type: prev > 0 ? 'max' : 'min' });
      }
      prevV = V; prev = cur;
    }
    return { crossings, excessAtTop: prev > 0, excessAtBottom: first > 0 };
  }

  /** Model-validity limit on Mach for the subsonic aerodynamic relations. */
  const MACH_LIMIT = 0.8;

  /** Highest level-flight speed limit inside the analysed range AND the model-validity range (M ≤ MACH_LIMIT).
   * NaN if there is none, or if thrust still exceeds drag at the validity limit (the true limit is not modelled).
   * @param {DragState & ThrustState} s */
  function vmax(s) {
    const r = levelCrossings(s);
    const Vm = MACH_LIMIT * s.a;
    const tops = r.crossings.filter(c => c.type === 'max' && c.V <= Vm);
    const beyond = thrustAt(s, Vm).T > dragAt(s, Vm).D && (r.excessAtTop || r.crossings.some(c => c.type === 'max' && c.V > Vm));
    return tops.length && !beyond ? tops[tops.length - 1].V : NaN;
  }

  /** Constraint-analysis T/W relations (installed thrust at the stated condition). */
  const tw = {
    /** Level flight at dynamic pressure q. @param {number} WS @param {number} q @param {number} CD0 @param {number} K */
    speed: (WS, q, CD0, K) => q * CD0 / WS + K * WS / q,
    /** Sustained level turn at load factor n. @param {number} WS @param {number} q @param {number} CD0 @param {number} K @param {number} n */
    turn: (WS, q, CD0, K, n) => q * CD0 / WS + K * n * n * WS / q,
    /** Steady climb at rate roc and speed V. @param {number} WS @param {number} q @param {number} CD0 @param {number} K @param {number} roc @param {number} V */
    climb: (WS, q, CD0, K, roc, V) => roc / V + q * CD0 / WS + K * WS / q,
    /** Climb-out at gradient G from a catapult at V = kL·Vs (independent of W/S). @param {number} G_ @param {number} kL @param {number} CD0 @param {number} K @param {number} CLmax */
    launch: (G_, kL, CD0, K, CLmax) => { const CL = CLmax / (kL * kL); return G_ + (CD0 + K * CL * CL) / CL; },
  };

  /** LEGACY: non-lifting fuselage pitch factor K_fus vs root c/4 position along the body
   * (approximate reading of Raymer Fig. 16.14, entered from memory — unverified). Not valid for a lifting centre-body.
   * @type {[number, number][]} */
  const KFUS = [[0.1, 0.005], [0.2, 0.007], [0.3, 0.011], [0.4, 0.016], [0.5, 0.024], [0.6, 0.035]];
  /** @param {number} pos */
  function kfus(pos) {
    const t = KFUS;
    if (pos <= t[0][0]) return t[0][1];
    for (let i = 1; i < t.length; i++) if (pos <= t[i][0]) {
      return t[i - 1][1] + (t[i][1] - t[i - 1][1]) * (pos - t[i - 1][0]) / (t[i][0] - t[i - 1][0]);
    }
    return t[t.length - 1][1];
  }

  /** Plain-flap effectiveness τ from flap-chord ratio (thin-airfoil theory). @param {number} cf */
  function flapTau(cf) {
    const th = Math.acos(2 * cf - 1);
    return 1 - (th - Math.sin(th)) / Math.PI;
  }

  return {
    G, R, GAMMA, CP, RHO0, DEG,
    isa, sweepAt, cfTurb, cfLam, cfMixed, ffWing, ffBody, clAlpha, oswald, mdd, mcrit, cdWave, cpCrit,
    dragAt, thrustAt, vmax, levelCrossings, LEVEL_RANGE, MACH_LIMIT, tw, kfus, flapTau,
  };
})();
if (typeof module === 'object' && module.exports) module.exports = Aero;
