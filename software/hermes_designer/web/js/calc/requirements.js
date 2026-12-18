// @ts-check
'use strict';
/* Requirements and verification: one list of requirements evaluated against a single Engine.run result.
 *
 * Status per requirement: pass | warning | fail | unknown. "unknown" whenever the predicted value, the required value or
 * a valid model is missing — missing data never passes. A design exactly on a requirement boundary passes (tolerance
 * Tolerances.T.REQUIREMENT_BOUNDARY_REL). Items marked `manual` (e.g. flutter clearance) can only pass on user-entered
 * verification evidence.
 *
 * Overall status: fail if anything fails; otherwise unknown if any SAFETY-CRITICAL item is unknown; otherwise warning
 * if any item is a warning or unknown; pass only when every item passes. */
var Requirements = (function () {
  /** @typedef {import('../types').Values} Values */
  /** @typedef {import('../types').DesignStateV3} DesignStateV3 */
  /** @typedef {import('../types').EngineRun} EngineRun */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {typeof import('../tolerances.js')} */
  const Tol = req ? require('../tolerances.js') : g.Tolerances;
  /** @type {typeof import('../provenance.js')} */
  const Prov = req ? require('../provenance.js') : g.Provenance;
  /** @type {typeof import('./constraint.js')} */
  const Cons = req ? require('./constraint.js') : g.ConstraintCalc;
  /** @type {typeof import('./structures.js')} */
  const Struct = req ? require('./structures.js') : g.StructCalc;

  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);

  const CATEGORIES = ['Mission', 'Geometry', 'Aerodynamics', 'Propulsion', 'Electrical', 'Mass', 'Packaging', 'CG', 'Stability', 'Control', 'Structure', 'Manufacturing', 'Validation'];
  const RANK = { fail: 0, unknown: 1, warning: 2, pass: 3 };

  /**
   * @typedef {'pass' | 'warning' | 'fail' | 'unknown'} Status
   * @typedef {{ value: number | null, required: number | null, margin: number | null, status: Status, limiting: string, conf?: string[], note?: string, text?: string, reqText?: string }} Eval
   * @typedef {{ id: string, cat: string, name: string, desc: string, module: string, safety: boolean, cond: string, dim: string, unit: string, action: string, manual?: boolean, fn: (c: Ctx) => Eval }} Def
   * @typedef {{ v: Values, run: EngineRun, state: DesignStateV3 }} Ctx
   */

  /** @param {number | null | undefined} x @param {number | null | undefined} r @param {{ warnBand?: number, what?: string, conf?: string[] }} [o] @returns {Eval} */
  function atLeast(x, r, o) {
    const opt = o || {};
    if (!fin(x) || !fin(r)) return { value: fin(x) ? x : null, required: fin(r) ? r : null, margin: null, status: 'unknown', limiting: !fin(x) ? 'predicted value unavailable' : 'required value not set', conf: opt.conf };
    const m = r !== 0 ? (x - r) / Math.abs(r) : x - r;
    const ok = x >= r - Math.abs(r) * Tol.T.REQUIREMENT_BOUNDARY_REL;
    const status = !ok ? 'fail' : opt.warnBand && m < opt.warnBand ? 'warning' : 'pass';
    return { value: x, required: r, margin: m, status, limiting: status === 'pass' ? '' : opt.what || '', conf: opt.conf };
  }
  /** @param {number | null | undefined} x @param {number | null | undefined} r @param {{ warnBand?: number, what?: string, conf?: string[] }} [o] @returns {Eval} */
  function atMost(x, r, o) {
    const opt = o || {};
    if (!fin(x) || !fin(r)) return { value: fin(x) ? x : null, required: fin(r) ? r : null, margin: null, status: 'unknown', limiting: !fin(x) ? 'predicted value unavailable' : 'required value not set', conf: opt.conf };
    const m = r !== 0 ? (r - x) / Math.abs(r) : r - x;
    const ok = x <= r + Math.abs(r) * Tol.T.REQUIREMENT_BOUNDARY_REL;
    const status = !ok ? 'fail' : opt.warnBand && m < opt.warnBand ? 'warning' : 'pass';
    return { value: x, required: r, margin: m, status, limiting: status === 'pass' ? '' : opt.what || '', conf: opt.conf };
  }
  /** @param {Status} status @param {string} limiting @param {Partial<Eval>} [o] @returns {Eval} */
  const flag = (status, limiting, o) => Object.assign({ value: null, required: null, margin: null, status, limiting }, o || {});

  /** @type {Def[]} */
  const DEFS = [];
  /** @param {string} id @param {string} cat @param {string} name @param {string} desc @param {Partial<Def> & { fn: Def['fn'] }} o */
  function R(id, cat, name, desc, o) {
    DEFS.push(Object.assign({ id, cat, name, desc, module: 'req', safety: false, cond: '', dim: 'none', unit: '–', action: '' }, o));
  }

  /* ───── Mission ───── */
  R('MIS-01', 'Mission', 'Maximum level speed', 'Sustained level flight at the target speed (flight engine, full throttle, installed thrust).', {
    module: 'mission', cond: 'Design altitude, analysis mass, full throttle', dim: 'speed', unit: 'km/h',
    action: 'Reduce drag (CD₀, wetted area) or raise installed thrust (nozzle, installation factors, voltage).',
    fn: c => atLeast(c.v.V_max_level, c.v.V_tgt, { what: 'thrust available < drag below V_tgt', conf: ['V_max_level'] }),
  });
  R('MIS-02', 'Mission', 'Stall speed', 'Clean 1-g stall speed at the analysis mass.', {
    module: 'constraint', cond: '1 g, clean, analysis mass', dim: 'speed', unit: 'm/s', action: 'Increase wing area or CL_max, or reduce mass.',
    fn: c => atMost(c.v.Vs, c.v.Vs_req, { what: 'wing loading too high for CL_max', conf: ['Vs'] }),
  });
  R('MIS-03', 'Mission', 'Mission energy with reserve', 'Usable energy covers every mission segment plus the reserve.', {
    module: 'mission', safety: true, cond: 'Mission segment table', dim: 'energy', unit: 'Wh', action: 'Increase pack capacity, shorten high-power segments or reduce drag.',
    fn: c => { const e = atLeast(c.v.E_margin, 0, { what: 'energy margin negative', conf: ['E_margin'] }); e.value = fin(c.v.E_margin) ? c.v.E_margin : null; e.margin = fin(c.v.E_margin) && fin(c.v.E_use) ? c.v.E_margin / c.v.E_use : null; return e; },
  });
  R('MIS-04', 'Mission', 'Powered endurance', 'Endurance at the best-endurance speed from usable energy less reserve.', {
    module: 'mission', cond: 'Best-endurance speed', dim: 'time', unit: 'min', action: 'Increase usable energy or reduce power at loiter.',
    fn: c => atLeast(c.v.t_endurance, c.v.t_req, { what: 'endurance below requirement', conf: ['t_endurance'] }),
  });
  R('MIS-05', 'Mission', 'Rate of climb', 'Climb rate at the climb speed.', {
    module: 'mission', cond: 'V_climb, full throttle', dim: 'speed', unit: 'm/s', action: 'Increase thrust at climb speed or reduce drag/mass.',
    fn: c => atLeast(c.v.ROC_climb, c.v.ROC_req, { what: 'excess power too low', conf: ['ROC_climb'] }),
  });
  R('MIS-06', 'Mission', 'Catapult exit speed within launcher capability', 'k_L·V_s must not exceed the launcher speed.', {
    module: 'constraint', safety: true, cond: 'Catapult launch', dim: 'speed', unit: 'm/s', action: 'Reduce wing loading or raise CL_max; or a faster launcher.',
    fn: c => (c.v.vto_on ? flag('pass', '', { note: 'Not applicable: vertical take-off selected (no catapult).' }) : atMost(c.v.V_launch, c.v.V_cat_max, { what: 'launch speed above launcher capability', conf: ['V_launch'] })),
  });
  R('MIS-08', 'Mission', 'Vertical take-off thrust-to-weight', 'Tail-sitter: installed static thrust (with voltage sag) ≥ (T₀/W)_VTO × weight.', {
    module: 'constraint', safety: true, cond: 'Static, full throttle, analysis mass, design altitude', action: 'More static thrust (voltage, fan, nozzle area) or less mass; lower the requirement only with test evidence.',
    fn: c => (c.v.vto_on ? atLeast(c.v.TW_static, c.v.TW_vto, { what: 'static thrust too low to take off vertically with margin', conf: ['TW_static'] }) : flag('pass', '', { note: 'Not applicable: catapult launch selected.' })),
  });
  R('CTL-03', 'Control', 'Hover and transition control (tail-sitter)', 'Attitude control at zero airspeed and through the transition to wing-borne flight. Not modelled by this tool.', {
    module: 'stab', safety: true, manual: true, action: 'Provide hover control (thrust vectoring, jet vanes or exhaust-blown surfaces), then show it by analysis and tethered hover tests; record the evidence.',
    fn: c => (c.v.vto_on ? flag('unknown', 'hover/transition control not modelled — elevons outside the fan exhaust have little authority at zero airspeed') : flag('pass', '', { note: 'Not applicable: catapult launch.' })),
  });
  R('MIS-07', 'Mission', 'Every mission segment flyable', 'Thrust and electrical power are available for every segment.', {
    module: 'mission', safety: true, cond: 'Mission segment table', action: 'See the infeasible segment on the Mission page.',
    fn: c => {
      const m = c.run.mission;
      if (!m || m.powerPass === null || m.powerPass === undefined) return flag('unknown', 'segment powers not computable');
      const bad = (m.rows || []).filter((/** @type {any} */ r) => !r.feasible).map((/** @type {any} */ r) => r.name);
      return m.powerPass ? flag('pass', '') : flag('fail', 'infeasible: ' + bad.join(', '));
    },
  });

  /* ───── Geometry ───── */
  R('GEO-01', 'Geometry', 'Wing loading within stall and launch limits', 'W/S at or below the lower of the stall and catapult wing-loading limits.', {
    module: 'constraint', cond: 'Constraint diagram', dim: 'wl', unit: 'N/m²', action: 'Increase wing area or relax the stall/launch requirement.',
    fn: c => atMost(c.v.WS, c.v.WS_max, { what: 'wing loading above the stall/launch limit', conf: ['WS'] }),
  });
  R('GEO-02', 'Geometry', 'Planform definition valid', 'The multi-panel planform (if enabled) passes validation.', {
    module: 'geo', action: 'Fix the station table on the Geometry page.',
    fn: c => {
      const p = c.run.planform;
      if (!c.state.planform || !c.state.planform.enabled) return flag('pass', '', { note: 'single-trapezoid inputs in use' });
      return p && p.active ? flag('pass', '') : flag('fail', 'invalid station table: ' + (p ? p.errors.join(' ') : ''));
    },
  });

  /* ───── Aerodynamics ───── */
  R('AER-01', 'Aerodynamics', 'Target Mach below critical Mach', 'M at V_tgt should stay below M_crit (Korn estimate) to avoid wave drag.', {
    module: 'polar', cond: 'V_tgt, design altitude', action: 'Thinner section, more sweep, or lower CL at speed.',
    fn: c => atMost(c.v.M, c.v.M_crit, { warnBand: 0.03, what: 'drag rise near M_crit', conf: ['M_crit'] }),
  });
  R('AER-02', 'Aerodynamics', 'Aerodynamic model within validity', 'Level-flight results only within the flight engine validity (M < 0.8, above stall).', {
    module: 'polar', action: 'Operate within the model range or supply higher-fidelity data.',
    fn: c => {
      const lf = c.run.level;
      if (!lf || !lf.ok) return flag('unknown', 'level-flight sweep not computable');
      return lf.message && !fin(c.v.V_max_level) ? flag('fail', lf.message) : flag('pass', '');
    },
  });

  /* ───── Propulsion (and constraint curves) ───── */
  R('PRO-01', 'Propulsion', 'Excess thrust at target speed', 'Installed thrust available minus drag at V_tgt.', {
    module: 'prop', cond: 'V_tgt, full throttle', dim: 'force', unit: 'N', action: 'Raise installed thrust or reduce drag.',
    fn: c => atLeast(c.v.T_margin, 0, { what: 'drag exceeds thrust at V_tgt', conf: ['T_margin'] }),
  });
  for (const [key, name] of /** @type {[string, string][]} */ ([['speed', 'Top speed'], ['turn', 'Sustained turn'], ['climb', 'Climb'], ['launch', 'Launch climb gradient'], ['vto', 'Vertical take-off']])) {
    R(`CON-${key}`, 'Propulsion', `Constraint diagram: ${name}`, `Static-equivalent T₀/W at the design W/S meets the ${name.toLowerCase()} constraint curve.`, {
      module: 'constraint', cond: 'Design point on the constraint diagram', action: 'Move the design point: raise T₀/W or change W/S.',
      fn: c => {
        if ((key === 'launch' && c.v.vto_on) || (key === 'vto' && !c.v.vto_on)) return flag('pass', '', { note: `Not applicable: ${c.v.vto_on ? 'vertical take-off' : 'catapult launch'} selected.` });
        const r = Cons.compute(c.v);
        if (!r.ok) return flag('unknown', 'needs ' + r.needs.join(', '));
        const cv = r.curves.find(k => k.key === key);
        if (!cv) { const ms = r.missing.find(k => k.key === key); return flag('unknown', ms ? 'needs ' + ms.needs.join(', ') : 'curve not defined'); }
        if (!r.design) return flag('unknown', 'design point unknown (W/S or T₀/W)');
        const reqTW = r.curveAt(key, r.design.ws);
        return atLeast(r.design.tw, reqTW, { what: `${name.toLowerCase()} curve above the design point`, conf: ['TW_static'] });
      },
    });
  }

  /* ───── Electrical ───── */
  R('ELE-01', 'Electrical', 'Peak mission current within limits', 'Largest segment current ≤ ESC/pack limit (burst rating where the segment is within t_burst).', {
    module: 'prop', safety: true, cond: 'Mission segments', dim: 'current', unit: 'A', action: 'Higher-rated ESC/pack, more parallel cells, or less power in the peak segment.',
    fn: c => {
      const e = c.run.mission && c.run.mission.electrical;
      if (!e) return flag('unknown', 'mission not computed');
      const burst = e.IpeakSeg && e.burstSegments && e.burstSegments.includes(e.IpeakSeg);
      const lim = burst && fin(e.Iburst) ? e.Iburst : e.Icont;
      const r = atMost(e.Ipeak, lim, { warnBand: 0.1, what: `current limit in "${e.IpeakSeg || '?'}"` });
      if (r.status !== 'pass' && e.limiting) r.limiting += ` (${e.limiting})`;
      return r;
    },
  });
  R('ELE-02', 'Electrical', 'Minimum loaded pack voltage', 'Loaded voltage stays above the pack minimum through the mission.', {
    module: 'prop', safety: true, cond: 'Mission segments, end-of-segment state of charge', dim: 'voltage', unit: 'V', action: 'Lower pack resistance, more series cells or less peak power.',
    fn: c => { const e = c.run.mission && c.run.mission.electrical; return e ? atLeast(e.VloadMin, e.Vmin, { what: `voltage sag in "${e.VloadMinSeg || '?'}"` }) : flag('unknown', 'mission not computed'); },
  });

  /* ───── Mass ───── */
  R('MAS-01', 'Mass', 'Heaviest configuration within MTOW', 'Every loading configuration at or below the MTOW requirement.', {
    module: 'mass', safety: true, cond: 'All generated loading configurations', dim: 'mass', unit: 'g', action: 'Remove mass or raise the MTOW requirement (re-check structure and performance).',
    fn: c => atMost(fin(c.v.m_env_max) ? c.v.m_env_max : c.v.m_layout, c.v.m_mtow, { what: 'configuration mass above MTOW' }),
  });
  R('MAS-02', 'Mass', 'Mass table complete', 'Every included component has a mass.', {
    module: 'mass', action: 'Enter the missing masses in the Mass & packaging table (0 if not fitted).',
    fn: c => (c.run.mp.missingMass.length ? flag('unknown', `${c.run.mp.missingMass.length} item(s) without mass`) : flag('pass', '')),
  });

  /* ───── Packaging / Manufacturing ───── */
  R('PAK-01', 'Packaging', 'No component overlaps or clearance violations', 'Component envelopes, clearance zones, ducts and the centre-body skin.', {
    module: 'mass', cond: 'Active loading case and battery travel', action: 'Move components or enlarge the centre-body.',
    fn: c => { const n = c.v.pack_errors; return !fin(n) ? flag('unknown', 'packaging not checked') : n > 0 ? flag('fail', `${n} conflict(s)`, { value: n, required: 0 }) : flag('pass', '', { value: 0, required: 0 }); },
  });
  R('MFG-01', 'Manufacturing', 'All components dimensioned for packaging checks', 'Components without dimensions are not checked for fit.', {
    module: 'mass', action: 'Enter L × W × H for the unchecked components.',
    fn: c => { const n = c.v.pack_unchecked; return !fin(n) ? flag('unknown', 'packaging not checked') : n > 0 ? flag('warning', `${n} component(s) unchecked`, { value: n, required: 0 }) : flag('pass', '', { value: 0, required: 0 }); },
  });
  R('MFG-02', 'Manufacturing', 'Manufacturing and assembly review', 'Joints, fasteners, bonds, access and assembly sequence reviewed. Manual verification only.', {
    module: 'req', manual: true, action: 'Hold a manufacturing review and record the evidence.', fn: () => flag('unknown', 'no verification evidence recorded'),
  });

  /* ───── CG ───── */
  R('CG-01', 'CG', 'Forward-most loading within forward CG limit', 'Forward-most configuration CG aft of the control-authority forward limit.', {
    module: 'cg', safety: true, cond: 'All loading configurations', dim: 'len', unit: 'mm', action: 'Move mass aft or increase elevon authority.',
    fn: c => atLeast(c.v.x_env_fwd, c.v.x_cg_fwd, { what: 'forward-most CG ahead of the forward limit', conf: ['x_cg_fwd'] }),
  });
  R('CG-02', 'CG', 'Aft-most loading within aft CG limit', 'Aft-most configuration CG ahead of the stability aft limit.', {
    module: 'cg', safety: true, cond: 'All loading configurations', dim: 'len', unit: 'mm', action: 'Move mass forward, restrict battery travel, or move the neutral point aft.',
    fn: c => atMost(c.v.x_env_aft, c.v.x_cg_aft, { what: 'aft-most CG behind the aft limit', conf: ['x_cg_aft'] }),
  });

  /* ───── Stability ───── */
  R('STB-01', 'Stability', 'Static margin at aft-most loading', 'SM ≥ SM_min at the aft-most configuration CG.', {
    module: 'stab', safety: true, cond: 'Aft-most loading configuration', dim: 'frac', unit: '%', action: 'Move the aft-most CG forward or the neutral point aft.',
    fn: c => atLeast(fin(c.v.x_np) && fin(c.v.x_env_aft) && fin(c.v.MAC) ? (c.v.x_np - c.v.x_env_aft) / c.v.MAC : null, c.v.SM_min, { what: 'insufficient static margin', conf: ['x_np'] }),
  });
  R('STB-02', 'Stability', 'Static margin at the active configuration', 'SM ≥ preferred target SM_tgt.', {
    module: 'stab', cond: 'Active loading case', dim: 'frac', unit: '%', action: 'Rebalance toward the target CG.',
    fn: c => { const e = atLeast(c.v.SM, c.v.SM_tgt, { what: 'below preferred margin', conf: ['SM'] }); if (e.status === 'fail' && fin(c.v.SM) && fin(c.v.SM_min) && c.v.SM >= c.v.SM_min) e.status = 'warning'; return e; },
  });

  /* ───── Control ───── */
  R('CTL-01', 'Control', 'Trim and authority at every operational condition', 'Launch, recovery, loiter, cruise, dash, descent, dive recovery and approach at forward- and aft-most CG.', {
    module: 'stab', safety: true, cond: 'Named conditions × loading extremes', action: 'See the failing condition on the Stability & trim page.',
    fn: c => {
      const rows = (c.run.trim || []).filter((/** @type {any} */ r) => r.status !== 'na');
      if (!rows.length) return flag('unknown', 'no conditions evaluated');
      const worst = ['fail', 'unknown', 'warning', 'pass'].find(s => rows.some((/** @type {any} */ r) => r.status === s)) || 'unknown';
      const names = rows.filter((/** @type {any} */ r) => r.status === worst).map((/** @type {any} */ r) => r.name);
      return flag(/** @type {Status} */ (worst), worst === 'pass' ? '' : names.join(', '));
    },
  });
  R('CTL-02', 'Control', 'Servo torque margin at V_D', 'Servo torque / hinge moment at δ_hs and V_D ≥ 2.', {
    module: 'vn', safety: true, cond: 'V_D, δ_hs', action: 'Stronger servo, smaller elevon chord, or aerodynamic balance.',
    fn: c => { const e = atLeast(c.v.servo_margin, 2, { what: 'servo torque margin below 2' }); if (e.status === 'fail' && fin(c.v.servo_margin) && c.v.servo_margin >= 1) e.status = 'warning'; return e; },
  });

  /* ───── Structure ───── */
  R('STR-01', 'Structure', 'Positive margin of safety on all checked items', 'Spar bending/shear, skin torsion, mounts and actuator at ultimate load.', {
    module: 'vn', safety: true, cond: 'Load cases A, D, G', dim: 'frac', unit: '%', action: 'Resize the spar/skin or enter the missing allowables.',
    fn: c => {
      const s = c.run.structure;
      if (!s || !s.ok) return flag('unknown', 'structural analysis incomplete');
      const e = atLeast(s.msMin, 0, { warnBand: Struct.LIMITS.MS_WARN, what: 'negative margin of safety', conf: ['MS_struct'] });
      const unk = s.checks.filter((/** @type {any} */ k) => k.status === 'unknown').length;
      if (e.status !== 'fail' && unk) { e.status = 'unknown'; e.limiting = `${unk} check(s) without allowables/material data`; }
      return e;
    },
  });
  R('STR-02', 'Structure', 'Deflection and twist within guide limits', 'Tip deflection and elastic twist at limit load.', {
    module: 'vn', cond: 'Cases A and D', action: 'Stiffer spar or torsion box.',
    fn: c => {
      const s = c.run.structure;
      if (!s || !s.ok) return flag('unknown', 'structural analysis incomplete');
      const worst = ['fail', 'unknown', 'warning', 'pass'].find(k => s.service.some((/** @type {any} */ x) => x.status === k)) || 'unknown';
      return flag(/** @type {Status} */ (worst), s.service.filter((/** @type {any} */ x) => x.status === worst && worst !== 'pass').map((/** @type {any} */ x) => x.item).join('; '));
    },
  });
  R('STR-03', 'Structure', 'No control reversal below V_D', 'Typical-section reversal estimate: q_D < ½·q_R preferred.', {
    module: 'vn', safety: true, cond: 'V_D', action: 'Increase torsional stiffness or reduce elevon chord/outboard span.',
    fn: c => { const s = c.run.structure; const r = s && s.ok ? s.reversal : null; return r ? flag(r.status, r.status === 'pass' ? '' : `q_D/q_R = ${fin(r.ratio) ? r.ratio.toFixed(2) : '?'}`, { value: r.ratio, required: 1 }) : flag('unknown', 'elevon geometry or stiffness unknown'); },
  });
  R('STR-04', 'Structure', 'Flutter and divergence clearance', 'Freedom from flutter/divergence up to V_D with margin. Cannot be shown by the static beam model.', {
    module: 'vn', safety: true, manual: true, action: Struct.FLUTTER_TEXT, fn: () => flag('unknown', Struct.FLUTTER_TEXT),
  });
  R('STR-05', 'Structure', 'Joints, fasteners, bonds, buckling, fatigue, impact', 'Items outside the conceptual model. Manual verification only.', {
    module: 'vn', safety: true, manual: true, action: 'Detailed stress analysis or test of the unchecked items.', fn: () => flag('unknown', 'not checked by this tool'),
  });

  /* ───── Validation ───── */
  R('VAL-01', 'Validation', 'Neutral point from analysis or test', 'The low-order wing-AC estimate is not adequate for the final CG limits.', {
    module: 'stab', action: 'Import an AVL/XFLR5 result or test-derived neutral point.',
    fn: c => ((c.state.stability || {}).npSource === 'lowOrder' ? flag('warning', 'low-order neutral-point estimate in use') : flag('pass', '')),
  });
  R('VAL-02', 'Validation', 'Installed thrust from measured data', 'Chart thrust with estimated installation factors until installed data are imported.', {
    module: 'prop', action: 'Import static/wind-tunnel thrust data for the installed fan.',
    fn: c => (c.state.propulsion.useData && c.state.propulsion.thrustData ? flag('pass', '') : flag('warning', 'manufacturer chart × estimated installation factors')),
  });
  R('VAL-03', 'Validation', 'Safety-critical results not driven by low-fidelity models', 'Static margin, CL_max and structural margin paths.', {
    module: 'missing', action: 'Replace the low-fidelity estimates with analysis or test data.',
    fn: c => {
      const low = new Set();
      for (const id of ['SM', 'CLmax', 'x_cg_fwd', 'MS_struct']) { const k = c.run.conf[id]; if (k) k.lowFidelity.forEach(x => low.add(x)); }
      return low.size ? flag('warning', [...low].slice(0, 4).join('; ')) : flag('pass', '');
    },
  });
  R('VAL-04', 'Validation', 'Safety-critical results not driven by assumed inputs', 'Weakest inputs on the stability, energy and structural paths.', {
    module: 'missing', action: 'Replace assumed inputs with measured or manufacturer data.',
    fn: c => {
      const weak = new Set();
      for (const id of ['SM', 'E_margin', 'MS_struct', 'V_launch']) { const k = c.run.conf[id]; if (k && k.rank === 0) k.weakest.forEach(x => weak.add(x)); }
      return weak.size ? flag('warning', 'assumed: ' + [...weak].slice(0, 6).join(', ')) : flag('pass', '');
    },
  });

  /**
   * Evaluate every requirement.
   * @param {DesignStateV3} state @param {EngineRun} run
   */
  function evaluate(state, run) {
    const c = { v: run.res.val, run, state };
    const manual = (state.requirements && state.requirements.manual) || {};
    const notes = (state.requirements && state.requirements.notes) || {};
    const rows = DEFS.map(d => {
      let e;
      try { e = d.fn(c); } catch (err) { e = flag('unknown', 'evaluation error: ' + (/** @type {Error} */ (err)).message); }
      const man = d.manual ? manual[d.id] : null;
      if (man && man.status) e = Object.assign({}, e, { status: man.status, limiting: man.status === 'pass' ? '' : e.limiting, note: `Manual verification (${man.date || 'undated'}): ${man.evidence || 'no evidence text'}` });
      const confIds = e.conf || [];
      let rank = /** @type {number | null} */ (null);
      for (const id of confIds) { const k = run.conf[id]; if (k && k.rank !== null && (rank === null || k.rank < rank)) rank = k.rank; }
      const { fn, ...def } = d;
      return Object.assign({}, def, e, { confidence: confIds.length ? (rank === null ? 'specified' : Prov.rankLabel(rank)) : man && man.status ? 'manual evidence' : '—', userNote: notes[d.id] || '' });
    });
    return Object.assign({ rows }, summarise(rows, state));
  }

  /** @param {any[]} rows @param {DesignStateV3} state */
  function summarise(rows, state) {
    const count = { pass: 0, warning: 0, fail: 0, unknown: 0 };
    rows.forEach(r => { count[/** @type {Status} */ (r.status)]++; });
    const safetyUnknown = rows.some(r => r.safety && r.status === 'unknown');
    const overall = count.fail ? 'fail' : safetyUnknown ? 'unknown' : count.warning || count.unknown ? 'warning' : 'pass';
    const sev = (/** @type {any} */ r) => (r.status === 'fail' ? (r.safety ? 0 : 1) : r.status === 'unknown' ? (r.safety ? 2 : 4) : r.status === 'warning' ? 3 : 9);
    const issues = rows.filter(r => r.status !== 'pass').sort((a, b) => sev(a) - sev(b) || (fin(a.margin) ? a.margin : 0) - (fin(b.margin) ? b.margin : 0)).slice(0, 5);
    const next = issues.length ? `${issues[0].id} ${issues[0].name}: ${issues[0].action}` : 'All requirements pass with the current data; raise evidence levels (test, CAD) next.';
    const cs = state.cases.find(k => k.id === state.activeCase);
    return {
      count, overall, safetyUnknown, issues, next,
      configuration: `${cs ? cs.name : state.activeCase}; mass basis ${state.analysis.massBasis}; planform ${state.planform && state.planform.enabled ? 'multi-panel' : 'single trapezoid'}`,
      modelVersion: state.modelVersion,
    };
  }

  /** Worst status of the requirements on one page (for the page strip). @param {any[]} rows @param {string} module */
  function forModule(rows, module) { return rows.filter(r => r.module === module); }

  return { CATEGORIES, DEFS, RANK, evaluate, summarise, forModule, atLeast, atMost };
})();
if (typeof module === 'object' && module.exports) module.exports = Requirements;
