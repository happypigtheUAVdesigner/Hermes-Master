// @ts-check
'use strict';
/* Schübeler DS-51-DIA HST fan model.
 *
 * Thrust figure KF and power figure KP vs advance ratio λ = c0/ua, digitised from
 * "DS-51-DIA HST Thrustfigure, Powerfigure, ηpropulsion vs λ with Inletlossfactor of 0,032"
 * (© 2017 Schübeler Technologies GmbH) for the three published nozzle areas.
 *
 *   S  = ½·KF·ρ·FSA·ua²        (thrust)
 *   Pw = ½·KP·ρ·FSA·ua³        (shaft power)
 *   c0 = λ·ua                  (flight speed; ua = rotor tip speed ω·r)
 *   η  = KF·λ / KP             (propulsive efficiency)
 *
 * Between published nozzle areas the coefficients are interpolated linearly in area.
 * Past the last digitised λ the curves are extrapolated along the final segment.
 */
var EDF = (function () {

  /** @type {typeof import('./tolerances.js')} */
  const Tol = typeof module === 'object' && module.exports ? require('./tolerances.js') : /** @type {any} */ (globalThis).Tolerances;
  const TIP_TOL = Tol.T.TIP_SPEED_ABS;

  /** @typedef {{ A: number, KF: [number, number][], KP: [number, number][], lamMax: number }} FanCurve */
  /** @type {FanCurve[]} */
  const CURVES = [
    {
      A: 0.00296,
      KF: [[0, 0.430], [0.045, 0.426], [0.295, 0.320], [0.40, 0.300], [0.47, 0.276], [0.63, 0.237], [0.76, 0.205],
        [0.81, 0.192], [0.87, 0.180], [0.97, 0.155], [1.06, 0.130], [1.14, 0.105], [1.20, 0.090]],
      KP: [[0, 0.207], [0.045, 0.213], [0.295, 0.225], [0.47, 0.233], [0.63, 0.240], [0.76, 0.238], [0.87, 0.235],
        [0.97, 0.230], [1.06, 0.223], [1.14, 0.215], [1.20, 0.210]],
      lamMax: 1.20,
    },
    {
      A: 0.00375,
      KF: [[0, 0.520], [0.065, 0.490], [0.36, 0.330], [0.65, 0.212], [0.87, 0.127], [1.00, 0.070], [1.16, 0.0]],
      KP: [[0, 0.228], [0.30, 0.236], [0.50, 0.235], [0.71, 0.228], [0.87, 0.216], [1.00, 0.203], [1.10, 0.191], [1.20, 0.180]],
      lamMax: 1.16,
    },
    {
      A: 0.0051,
      KF: [[0, 0.600], [0.20, 0.415], [0.29, 0.358], [0.41, 0.281], [0.58, 0.172], [0.71, 0.087], [0.845, 0.0]],
      KP: [[0, 0.238], [0.20, 0.237], [0.29, 0.235], [0.41, 0.231], [0.50, 0.224], [0.58, 0.215], [0.71, 0.195], [0.845, 0.170]],
      lamMax: 0.845,
    },
  ];

  /** Linear interpolation; extrapolates along the end segment. @param {[number, number][]} tab @param {number} x */
  function interp(tab, x) {
    if (x <= tab[0][0]) return tab[0][1];
    for (let i = 1; i < tab.length; i++) {
      if (x <= tab[i][0]) {
        const [x0, y0] = tab[i - 1], [x1, y1] = tab[i];
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0);
      }
    }
    const [x0, y0] = tab[tab.length - 2], [x1, y1] = tab[tab.length - 1];
    return y1 + (y1 - y0) * (x - x1) / (x1 - x0);
  }

  /** @param {number} lam @param {number} A */
  function coeffs(lam, A) {
    const lo = CURVES[0].A, hi = CURVES[CURVES.length - 1].A;
    const a = Math.min(hi, Math.max(lo, A));
    let i = 0;
    while (i < CURVES.length - 2 && a > CURVES[i + 1].A) i++;
    const c0 = CURVES[i], c1 = CURVES[i + 1];
    const w = (a - c0.A) / (c1.A - c0.A);
    const KF = Math.max(0, (1 - w) * interp(c0.KF, lam) + w * interp(c1.KF, lam));
    const KP = Math.max(0.02, (1 - w) * interp(c0.KP, lam) + w * interp(c1.KP, lam));
    const lamMax = (1 - w) * c0.lamMax + w * c1.lamMax;
    return {
      KF, KP,
      eta: lam > 0 ? KF * lam / KP : 0,
      extrapolated: lam > lamMax + 1e-9 || A < lo * 0.999 || A > hi * 1.001,
    };
  }

  /**
   * Operating point at flight speed V with a shaft-power limit and a tip-speed (RPM) limit.
   * @param {{ V: number, rho: number, FSA: number, A: number, Pmax: number, uaMax?: number }} o
   * @returns {import('./types').FanPoint}
   */
  function operatingPoint(o) {
    const { V, rho, FSA, A, Pmax } = o;
    const uaMax = o.uaMax !== undefined && o.uaMax > 0 ? o.uaMax : Infinity;
    const power = (/** @type {number} */ ua) => 0.5 * coeffs(V / ua, A).KP * rho * FSA * ua * ua * ua;
    let lo = 1, hi = 5000;
    if (power(hi) < Pmax) lo = hi;
    for (let k = 0; k < 100 && hi - lo > TIP_TOL; k++) {
      const mid = 0.5 * (lo + hi);
      if (power(mid) > Pmax) hi = mid; else lo = mid;
    }
    const uaP = 0.5 * (lo + hi);
    const ua = Math.min(uaP, uaMax);
    const lam = V / ua;
    const c = coeffs(lam, A);
    return {
      ua, lam,
      KF: c.KF, KP: c.KP, eta: c.eta,
      T: 0.5 * c.KF * rho * FSA * ua * ua,
      P: 0.5 * c.KP * rho * FSA * ua * ua * ua,
      limitedBy: /** @type {'rpm' | 'power'} */ (uaMax < uaP ? 'rpm' : 'power'),
      extrapolated: c.extrapolated,
    };
  }

  /**
   * Part-throttle point: the tip speed at which the fan gives exactly thrust `T` at flight speed V
   * (thrust rises monotonically with tip speed at fixed V). Returns null if T exceeds what the limits allow.
   * @param {{ V: number, rho: number, FSA: number, A: number, Pmax: number, uaMax?: number, T: number }} o
   * @returns {import('./types').FanPoint | null}
   */
  function pointForThrust(o) {
    const full = operatingPoint(o);
    if (o.T > full.T) return null;
    if (o.T <= 0) return Object.assign({}, full, { ua: 0, T: 0, P: 0, lam: Infinity, KF: 0, KP: 0, eta: 0, limitedBy: /** @type {'power'} */ ('power') });
    const thrust = (/** @type {number} */ ua) => 0.5 * coeffs(o.V / ua, o.A).KF * o.rho * o.FSA * ua * ua;
    let lo = Math.max(1e-3, o.V / 50), hi = full.ua;
    for (let k = 0; k < 100 && hi - lo > TIP_TOL; k++) {
      const mid = 0.5 * (lo + hi);
      if (thrust(mid) > o.T) hi = mid; else lo = mid;
    }
    const ua = 0.5 * (lo + hi), lam = o.V / ua, c = coeffs(lam, o.A);
    return {
      ua, lam, KF: c.KF, KP: c.KP, eta: c.eta,
      T: 0.5 * c.KF * o.rho * o.FSA * ua * ua,
      P: 0.5 * c.KP * o.rho * o.FSA * ua * ua * ua,
      limitedBy: full.limitedBy, extrapolated: c.extrapolated,
    };
  }

  return { CURVES, interp, coeffs, operatingPoint, pointForThrust };
})();
if (typeof module === 'object' && module.exports) module.exports = EDF;
