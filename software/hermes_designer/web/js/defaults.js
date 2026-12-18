// @ts-check
'use strict';
/* Starting design (schema v3): values from "Hermes Design Spreadsheet – Budget Options" with the
 * corrections listed in the Optimiser, each carrying its provenance.
 * Datum: nose plane, x = 0. Angles in radians. Items with a blank mass must be filled in (or set to 0). */
var Defaults = (function () {
  /** @typedef {import('./types').InputRecord} InputRecord */
  /** @typedef {import('./types').ProvenanceStatus} ProvenanceStatus */
  const DEG = Math.PI / 180;
  const SHEET = 'Hermes Design Spreadsheet – Budget Options (Constraint Analysis / Cost sheets)';
  const SCHUEBELER = 'Schübeler DS-51-DIA HST data / Thrust Figure chart (2017)';

  /** @type {Record<string, [number, ProvenanceStatus, string, string?]>}  id → [SI value, status, source, notes] */
  const INPUTS = {
    V_tgt: [520 / 3.6, 'specified', 'Mission requirement: 520 km/h', 'Spreadsheet listed 144.06 m/s (= 518.6 km/h); corrected to 520 km/h.'],
    h: [100, 'specified', SHEET],
    dT: [0, 'specified', 'ISA standard day', 'Singapore is typically ISA+15 K.'],
    m_mtow: [3.5, 'specified', 'Design decision (user): 3.5 kg target MTOW'],
    TW_vto: [1.3, 'assumed', 'Tail-sitter minimum with climb and control margin (typical)'],
    Vz_vto: [3, 'assumed', 'Gentle vertical climb (typical)'],
    FS_ult: [1.5, 'specified', 'Design decision: conventional ultimate factor of safety 1.5'],
    Vs_req: [30, 'specified', SHEET],
    t_req: [240, 'specified', SHEET],
    SM_tgt: [0.05, 'specified', SHEET],
    b: [0.400, 'specified', SHEET],
    c_r: [0.184, 'specified', SHEET],
    c_t: [0.083, 'specified', SHEET],
    sweep_LE: [25 * DEG, 'specified', SHEET],
    t_r: [0.0166, 'specified', SHEET],
    t_t: [0.0075, 'specified', SHEET],
    xc_m: [0.40, 'manufacturer', 'NACA 64A009 section geometry (max thickness at 40 % chord)'],
    theta_w: [2 * DEG, 'specified', SHEET],
    S_cb: [0, 'assumed', 'No centre-body lifting area modelled yet'],
    l_body: [0.580, 'estimated', SHEET, 'Spreadsheet: "580 mm (estimate)".'],
    n_inlet: [2, 'specified', SHEET],
    A_inlet_each: [0.0028, 'specified', SHEET],
    D_V: [17, 'estimated', SHEET, 'Spreadsheet "Max speed drag (predicted)" at 144.06 m/s; method not recorded.'],
    FSA: [0.0051, 'manufacturer', SCHUEBELER],
    A_noz: [0.00296, 'estimated', SCHUEBELER, 'Changed from the spreadsheet 0.00375 m²: highest chart thrust at λ ≈ 0.75.'],
    Kv: [1050, 'manufacturer', 'Schübeler DSM4341-1050'],
    N_s: [12, 'specified', SHEET],
    N_p: [1, 'specified', SHEET, '2 × 6S in series.'],
    V_cell_nom: [3.7, 'manufacturer', 'LiPo nominal cell voltage (industry standard)'],
    V_cell_full: [4.2, 'manufacturer', 'LiPo full-charge cell voltage (industry standard)'],
    I_esc: [200, 'assumed', SHEET, '"200A-class HV OPTO ESC" — provisional, model not chosen.'],
    Cm_r: [0, 'manufacturer', 'NACA 64A009 is symmetric (Cm₀ = 0)'],
    Cm_t: [0, 'manufacturer', 'NACA 64A009 is symmetric (Cm₀ = 0)'],
    ce_frac: [0.18, 'specified', SHEET],
    be_frac: [0.40, 'specified', SHEET],
    T_servo: [5.3 * 0.0980665, 'manufacturer', 'KST X08H Plus V6: 5.3 kgf·cm'],
  };

  /** @returns {Record<string, InputRecord>} */
  function inputs() {
    /** @type {Record<string, InputRecord>} */
    const out = {};
    for (const [id, [value, status, source, notes]] of Object.entries(INPUTS)) {
      out[id] = { value, status, source, ref: '', date: '2026-09-06', notes: notes || '', uncertainty: null, validity: null, config: null };
    }
    return out;
  }

  // Battery envelope per case (kg per pack, stations m from the nose datum). null = you must enter it.
  /** @type {import('./types').LoadingCase[]} */
  const CASES = [
    { id: 'final', name: 'Final 12S — flight', battMin: null, battMax: 0.482, bayFwd: null, bayAft: null },
    { id: 'nobatt', name: 'Final 12S — batteries out', battMin: null, battMax: null, bayFwd: null, bayAft: null },
    { id: 'proto', name: 'Prototype 8S — flight', battMin: null, battMax: 0.468, bayFwd: null, bayAft: null },
  ];

  // [name, category, mass g | null, cases]
  const F = ['final', 'nobatt'], FA = ['final'], ALL = ['final', 'nobatt', 'proto'], P = ['proto'];
  /** @type {[string, string, number | null, string[]][]} */
  const LIST = [
    ['Schübeler DS-51-DIA HST + DSM4341-1050', 'Propulsion', 640, F],
    ['Carbon intake ring / inlet lip', 'Propulsion', 25, F],
    ['200A HV OPTO ESC', 'ESC', 287, F],
    ['6S LiPo #1 (≤482 g)', 'Battery', 482, FA],
    ['6S LiPo #2 (≤482 g)', 'Battery', 482, FA],
    ['Holybro Pixhawk 6C Mini', 'Avionics', 42.4, F],
    ['RadioMaster RP3 V2 receiver', 'Avionics', 4.6, ALL],
    ['KST X08H Plus V6 servo (L)', 'Controls', 9.5, ALL],
    ['KST X08H Plus V6 servo (R)', 'Controls', 9.5, ALL],
    ['Holybro M10 GPS', 'Avionics', 32, F],
    ['MS4525DO airspeed sensor', 'Avionics', 17.4, ALL],
    ['GNSS performance logger', 'Avionics', 40, F],
    ['SiK telemetry radio (air)', 'Avionics', 23.5, F],
    ['150–200A current sensor', 'Avionics', 25, F],
    ['Wire 8–10 AWG + AS150/QS8 connectors', 'Wiring', 90, ALL],
    ['Cooling ducts (ESC / battery)', 'Structure', null, ALL],
    ['Screws / fasteners (if not in hardware)', 'Structure', null, ALL],
    ['Payload (releasable)', 'Payload', null, ALL],
    ['Carbon centre-body / fuselage', 'Structure', 420, ALL],
    ['Wings (outer panels)', 'Structure', 180, ALL],
    ['Fin / control surfaces', 'Structure', 60, ALL],
    ['Mounting hardware', 'Structure', 100, ALL],
    ['JP Hobby 90mm 8S 1400Kv EDF', 'Propulsion', 459, P],
    ['ZTW Mantis G2 130A HV ESC', 'ESC', 135, P],
    ['Gens ace 4S 5000mAh #1', 'Battery', 468, P],
    ['Gens ace 4S 5000mAh #2', 'Battery', 468, P],
    ['Matek H743-WLite', 'Avionics', 22, P],
    ['Holybro Micro M10 GPS', 'Avionics', 16, P],
    ['Holybro PM02D power module', 'Avionics', 20, P],
  ];

  /** @returns {import('./types').Component[]} */
  function components() {
    return LIST.map(([name, cat, g, cases], i) => ({
      id: 'c' + (i + 1),
      name, cat,
      mass: g == null ? null : g / 1000,
      x: null, y: null, z: null,
      L: null, W: null, H: null,
      auto: name.startsWith('Wings') ? 'wing' : null,
      releasable: cat === 'Payload',
      cases: Object.fromEntries(CASES.map(c => [c.id, cases.includes(c.id)])),
      status: /** @type {ProvenanceStatus} */ (g == null ? 'assumed' : 'estimated'),
      source: g == null ? '' : SHEET,
      qty: 1, shape: /** @type {'box'} */ ('box'), orient: /** @type {'x'} */ ('x'), zones: [], adjustable: false, travel: { min: null, max: null }, moveGroup: cat === 'Battery' ? 'battery' : '', allowOutside: false,
    }));
  }

  /** @type {typeof import('./calc/mission.js')} */
  const Mission = typeof module === 'object' && module.exports ? require('./calc/mission.js') : /** @type {any} */ (globalThis).MissionCalc;
  const missionDefaults = () => Mission.defaults();
  /** @type {typeof import('./airfoils.js')} */
  const Airfoils = typeof module === 'object' && module.exports ? require('./airfoils.js') : /** @type {any} */ (globalThis).Airfoils;
  /** @type {typeof import('./calc/structures.js')} */
  const Struct = typeof module === 'object' && module.exports ? require('./calc/structures.js') : /** @type {any} */ (globalThis).StructCalc;

  /** @param {string} [now] ISO timestamp @returns {import('./types').DesignStateV3} */
  function state(now) {
    const t = now || new Date().toISOString();
    return {
      schema: 3,
      modelVersion: '1.1.0',
      project: {
        name: 'Hermes', version: '1', description: '520 km/h electric EDF blended-wing-body UAV',
        created: t, modified: t, notes: '', tags: ['EDF', 'BWB', 'high-speed'],
      },
      inputs: inputs(),
      units: {},
      components: components(),
      cases: CASES.map(c => Object.assign({}, c)),
      activeCase: 'final',
      layout: { clearance: 0.005 },
      analysis: { massBasis: 'mtow', npBodyCorrection: false, launchMode: 'vtol' },
      mission: { segments: missionDefaults(), sweep: { Vmin: null, Vmax: null, n: 120, h: null } },
      propulsion: { thrustData: null, useData: false },
      packaging: { body: null },
      planform: { enabled: false, stations: [], status: 'assumed', source: '' },
      airfoils: Airfoils.defaults(),
      structure: Struct.defaults(),
      requirements: { manual: {}, notes: {} },
      trades: { defs: [] },
      uncertainty: { items: null },
      variants: [],
      stability: { npSource: 'lowOrder' },
      meta: { migratedFrom: null, migratedAt: null, anglesInRadians: true },
    };
  }

  /** Model version in which each default input first appeared (for upgrading older v3 projects). */
  const INTRODUCED = Object.freeze({ N_p: '0.5.0', V_cell_nom: '0.5.0', V_cell_full: '0.5.0', FS_ult: '0.9.0', TW_vto: '1.1.0', Vz_vto: '1.1.0' });

  return { INPUTS, CASES, SHEET, INTRODUCED, inputs, components, state };
})();
if (typeof module === 'object' && module.exports) module.exports = Defaults;
