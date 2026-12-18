// @ts-check
'use strict';
/* Project schema versions and migrations.
 *
 *   v2 (app 1.0, commit f18ec05): { version: 2, inputs: {id: number}, … }  — angles in DEGREES, one mass "m".
 *   v3 (this model):               { schema: 3, modelVersion, project, inputs: {id: InputRecord}, … }
 *                                  — angles in RADIANS, MTOW requirement "m_mtow" separate from analysis mass.
 *
 * Migrations run only on the version they are written for, and the output carries `schema: 3` and
 * `meta.anglesInRadians = true`, so an angle is converted exactly once: a v3 project is never re-migrated. */
var Schema = (function () {
  /** @typedef {import('./types').DesignStateV3} DesignStateV3 */
  /** @typedef {import('./types').DesignStateV2} DesignStateV2 */
  const req = typeof module === 'object' && module.exports;
  /** @type {typeof import('./defaults.js')} */
  const Defaults = req ? require('./defaults.js') : /** @type {any} */ (globalThis).Defaults;

  const SCHEMA = 3;
  const MODEL_VERSION = '1.1.0';
  /** Application release (shown in reports and the macOS bundle). */
  const APP_VERSION = '2.0.0';
  const DEG = Math.PI / 180;

  /** Every v2 variable whose stored value was an angle in degrees (inputs or user overrides). Fixed list:
   * it must describe the v2 format, not the current model, so later model changes cannot alter the migration. */
  const V2_ANGLE_IDS = Object.freeze([
    'sweep_LE', 'theta_w', 'phi_turn', 'delta_up', 'delta_hs',
    'sweep_c4', 'sweep_c2', 'sweep_tmax', 'sweep_hinge', 'alpha_V', 'alpha_stall', 'gamma_climb', 'theta_w_opt',
    'delta_trim_V', 'delta_trim_L', 'ddelta_T', 'ddelta_T_L', 'eps_p', 'da_trim_L', 'da_trim_V', 'da_trim_env',
  ]);
  /** v2 variables stored in deg/s. */
  const V2_RATE_IDS = Object.freeze(['w_turn']);
  /** v2 → v3 renames. */
  const V2_RENAMES = Object.freeze({ m: 'm_mtow' });

  class MigrationError extends Error {
    /** @param {string} code @param {string} message */
    constructor(code, message) { super(message); this.code = code; }
  }

  /** @param {unknown} raw */
  function detect(raw) {
    if (!raw || typeof raw !== 'object') return 0;
    const r = /** @type {any} */ (raw);
    if (r.schema === 3) return 3;
    if (r.version === 2 && r.schema === undefined) return 2;
    if (typeof r.version === 'number') return r.version;
    return 0;
  }

  /**
   * v2 → v3. Pure: returns a new object, never mutates the input.
   * @param {DesignStateV2} v2 @param {string} now ISO timestamp
   * @returns {{ state: DesignStateV3, changes: string[] }}
   */
  function v2to3(v2, now) {
    const base = Defaults.state(now);
    const defaults = Defaults.inputs();
    const changes = [];
    /** @type {DesignStateV3['inputs']} */
    const inputs = {};
    for (const [k0, x0] of Object.entries(v2.inputs || {})) {
      if (typeof x0 !== 'number' || !isFinite(x0)) continue;
      const k = /** @type {Record<string, string>} */ (V2_RENAMES)[k0] || k0;
      let x = x0;
      if (V2_ANGLE_IDS.includes(k0)) { x = x0 * DEG; changes.push(`${k0}: ${x0}° → ${x} rad`); }
      if (V2_RATE_IDS.includes(k0)) { x = x0 * DEG; changes.push(`${k0}: ${x0}°/s → ${x} rad/s`); }
      if (k !== k0) changes.push(`${k0} renamed to ${k} (MTOW requirement; analysis mass is now selected by the mass basis)`);
      const d = defaults[k];
      const same = d && Math.abs(d.value - x) <= 1e-12 * Math.max(1, Math.abs(x));
      inputs[k] = same ? Object.assign({}, d) : {
        value: x, status: k === 'm_mtow' ? 'specified' : 'assumed', source: 'Entered in Hermes Designer 1.0 (migrated from v2)',
        ref: '', date: now.slice(0, 10), notes: '', uncertainty: null, validity: null, config: null,
      };
    }
    const comps = (v2.components || []).map(c => Object.assign({ status: 'assumed', source: '' }, c, {
      releasable: !!c.releasable,
      status: /** @type {import('./types').ProvenanceStatus} */ ('assumed'),
      source: 'Migrated from v2',
    }));
    /** @type {DesignStateV3} */
    const state = Object.assign(base, {
      inputs,
      units: Object.assign({}, v2.units || {}),
      components: comps.length ? comps : base.components,
      cases: v2.cases && v2.cases.length ? v2.cases.map(c => Object.assign({ battMin: null, battMax: null, bayFwd: null, bayAft: null }, c)) : base.cases,
      activeCase: v2.activeCase || base.activeCase,
      layout: Object.assign({ clearance: 0.005 }, v2.layout || {}),
      meta: { migratedFrom: 2, migratedAt: now, anglesInRadians: /** @type {true} */ (true) },
    });
    if (!state.cases.find(c => c.id === state.activeCase)) state.activeCase = state.cases[0].id;
    state.modelVersion = '0.3.0'; // content corresponds to the Phase 0 model; normalize() adds later defaults
    changes.push('Analysis mass basis set to MTOW (same mass as v2 used for performance).');
    changes.push('Neutral point: legacy non-lifting-body correction switched OFF by default (not valid for a blended centre-body without justification).');
    return { state, changes };
  }

  /** Compare dotted versions. @param {string} a @param {string} b */
  function older(a, b) {
    const x = String(a || '0').split('.').map(Number), y = String(b).split('.').map(Number);
    for (let i = 0; i < 3; i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) < (y[i] || 0); }
    return false;
  }

  /** Fill fields added within v3 so older v3 files stay loadable; records what changed.
   * @param {DesignStateV3} s @param {string[]} [changes] */
  function normalize(s, changes) {
    const log = changes || [];
    const d = Defaults.state(s.project && s.project.created);
    const was = s.modelVersion;
    const defIn = Defaults.inputs();
    for (const [id, ver] of Object.entries(Defaults.INTRODUCED)) {
      if (older(was, ver) && !s.inputs[id]) { s.inputs[id] = defIn[id]; log.push(`${id} added with its standard value (${defIn[id].source}); new in model ${ver}.`); }
    }
    if (older(was, '0.5.0') && s.inputs.V_cell_load) {
      delete s.inputs.V_cell_load;
      log.push('V_cell_load removed: the RPM limit now uses the loaded voltage from the battery internal-resistance model.');
    }
    s.propulsion = Object.assign({ thrustData: null, useData: false }, s.propulsion || {});
    s.packaging = Object.assign({ body: null }, s.packaging || {});
    s.stability = Object.assign({ npSource: 'lowOrder' }, s.stability || {});
    if (!s.planform) { s.planform = d.planform; if (older(was, '0.8.0')) log.push('Multi-panel planform added (disabled: the single-trapezoid inputs remain in use).'); }
    if (!Array.isArray(s.airfoils)) s.airfoils = d.airfoils;
    s.requirements = Object.assign({ manual: {}, notes: {} }, s.requirements || {});
    s.trades = s.trades && Array.isArray(s.trades.defs) ? s.trades : { defs: [] };
    s.uncertainty = s.uncertainty && 'items' in s.uncertainty ? s.uncertainty : { items: null };
    if (!Array.isArray(s.variants)) s.variants = [];
    if (!s.structure) { s.structure = d.structure; if (older(was, '0.9.0')) log.push('Structural sizing inputs added with typical placeholder materials (status: assumed/estimated).'); }
    s.project = Object.assign(d.project, s.project || {});
    if (!(s.analysis && s.analysis.launchMode)) log.push('Take-off mode set to vertical (tail-sitter, fan thrust only). Choose "Catapult" at the top of the value list to use the previous launch model.');
    s.analysis = Object.assign(d.analysis, s.analysis || {});
    s.mission = s.mission && Array.isArray(s.mission.segments) ? Object.assign({ sweep: d.mission.sweep }, s.mission) : d.mission;
    s.layout = Object.assign(d.layout, s.layout || {});
    s.units = s.units || {};
    s.meta = Object.assign({ migratedFrom: null, migratedAt: null }, s.meta || {}, { anglesInRadians: /** @type {true} */ (true) });
    s.modelVersion = MODEL_VERSION;
    if (!s.cases || !s.cases.length) s.cases = d.cases;
    if (!s.cases.find(c => c.id === s.activeCase)) s.activeCase = s.cases[0].id;
    for (const c of s.components || []) {
      if (!c.status) c.status = 'assumed';
      if (c.source === undefined) c.source = '';
      c.releasable = !!c.releasable;
      Object.assign(c, Object.assign({ qty: 1, shape: 'box', orient: 'x', zones: [], adjustable: false, travel: { min: null, max: null }, moveGroup: c.cat === 'Battery' ? 'battery' : '', allowOutside: false }, c));
    }
    return s;
  }

  /**
   * Bring any supported saved project to v3.
   * @param {unknown} raw parsed JSON @param {string} [now]
   * @returns {{ state: DesignStateV3, from: number, changes: string[] }}
   */
  function migrate(raw, now) {
    const t = now || new Date().toISOString();
    const v = detect(raw);
    if (v === 3) {
      /** @type {string[]} */
      const changes = [];
      const st = normalize(/** @type {DesignStateV3} */ (JSON.parse(JSON.stringify(raw))), changes);
      return { state: st, from: 3, changes };
    }
    if (v === 2) {
      const { state, changes } = v2to3(/** @type {DesignStateV2} */ (JSON.parse(JSON.stringify(raw))), t);
      return { state: normalize(state, changes), from: 2, changes };
    }
    throw new MigrationError('E_SCHEMA_UNSUPPORTED', v ? `Project schema version ${v} is not supported by this version of Hermes Designer.` : 'The file is not a Hermes Designer project.');
  }

  return { SCHEMA, MODEL_VERSION, APP_VERSION, V2_ANGLE_IDS, V2_RATE_IDS, V2_RENAMES, MigrationError, detect, migrate, v2to3, normalize, older };
})();
if (typeof module === 'object' && module.exports) module.exports = Schema;
