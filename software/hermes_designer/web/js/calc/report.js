// @ts-check
'use strict';
/* Design report: a self-contained, printable HTML document built from one Engine.run, the requirement evaluation,
 * optional chart SVGs supplied by the interface, and optional trade-study / uncertainty results.
 *
 * Evidence label (never "validated"): from the weakest evidence behind the key results —
 *   rank ≤ 1 (assumed/estimated, or any low-fidelity model) → Conceptual; 2–3 → Preliminary; 4–5 → CAD-checked;
 *   6 → Ground-test-supported; 7 → Flight-test-supported. */
var Report = (function () {
  /** @typedef {import('../types').DesignStateV3} DesignStateV3 */
  /** @typedef {import('../types').EngineRun} EngineRun */
  const req = typeof module === 'object' && module.exports;
  const g = /** @type {any} */ (globalThis);
  /** @type {import('../types').ModelApi} */
  const Model = req ? require('../model.js') : g.Model;
  /** @type {typeof import('../units.js')} */
  const U = req ? require('../units.js') : g.Units;
  /** @type {typeof import('../provenance.js')} */
  const Prov = req ? require('../provenance.js') : g.Provenance;
  /** @type {typeof import('../schema.js')} */
  const Schema = req ? require('../schema.js') : g.Schema;
  /** @type {typeof import('./structures.js')} */
  const Struct = req ? require('./structures.js') : g.StructCalc;
  /** @param {unknown} x @returns {x is number} */
  const fin = x => typeof x === 'number' && isFinite(x);
  const esc = (/** @type {unknown} */ s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  const LEVELS = ['Conceptual', 'Conceptual', 'Preliminary', 'Preliminary', 'CAD-checked', 'CAD-checked', 'Ground-test-supported', 'Flight-test-supported'];
  const KEY_RESULTS = ['x_np', 'CD0', 'CLmax', 'SM', 'V_max_level', 'E_margin', 'MS_struct', 'm'];
  const STATEMENT = 'Simplified analytical results in this report do not replace detailed CFD, structural analysis, aeroelastic analysis, ground testing or flight testing where those are required. Nothing in this report constitutes validation, certification or manufacturing approval.';
  const LIMITATIONS = [
    'Aerodynamics: component drag build-up and legacy high-aspect-ratio relations (CL_max, Oswald e, lift slope) applied to a low-aspect-ratio blended wing; neutral point by a low-order estimate unless imported.',
    'Propulsion: manufacturer fan chart scaled by estimated installation factors unless installed thrust data are imported.',
    'Battery: linear state-of-charge OCV model with constant internal resistance; no thermal model beyond the burst-duration rule.',
    'Stability: static, longitudinal, rigid aircraft; no dynamic modes, no lateral-directional handling qualities.',
    'Structures: conceptual beam model (L = n·W, no inertia relief); joints, fasteners, bonds, buckling, fatigue and impact are unchecked; flutter is not assessed.',
    'Span loading: Schrenk approximation (twist, sweep and centre-body effects not included).',
    'Trade studies and uncertainty cases are deterministic; no statistical confidence is implied.',
  ];

  /** @param {EngineRun} run */
  function evidence(run) {
    let rank = 7;
    /** @type {string[]} */ const why = [];
    for (const id of KEY_RESULTS) {
      const c = run.conf[id];
      if (!c) { rank = Math.min(rank, 0); why.push(`${id} unknown`); continue; }
      const r = c.lowFidelity.length ? Math.min(c.rank === null ? 7 : c.rank, 1) : c.rank === null ? 7 : c.rank;
      if (r < rank) { rank = r; }
      if (r <= 1) why.push(`${id}: ${c.lowFidelity.length ? 'low-fidelity model' : Prov.rankLabel(r)}`);
    }
    return { rank, label: LEVELS[Math.max(0, Math.min(7, rank))], why };
  }

  /** Formatted value of a model variable in its default unit. @param {EngineRun} run @param {string} id */
  function val(run, id) {
    const d = Model.byId[id], x = run.res.val[id];
    if (!d || !fin(x)) return '—';
    const c = run.conf[id];
    const sig = Prov.sigFigs(c ? c.rank : null);
    return `${U.fmt(U.toDisplay(x, d.dim, d.unit), sig)} ${esc(d.unit)}`;
  }
  /** @param {EngineRun} run @param {string[]} ids */
  const table = (run, ids) => `<table><tr><th>Symbol</th><th>Quantity</th><th>Value</th><th>Source</th><th>Confidence</th></tr>${ids.filter(id => Model.byId[id]).map(id => {
    const d = Model.byId[id], s = run.res.src[id], c = run.conf[id];
    const src = !s ? (run.res.fail[id] ? 'error: ' + run.res.fail[id].message : 'not solved') : s.type === 'rule' ? `${s.rule}` : s.type;
    return `<tr><td>${esc(d.sym)}</td><td>${esc(d.name)}</td><td class="n">${val(run, id)}</td><td>${esc(src)}</td><td>${c ? esc(c.rank === null ? 'specified' : Prov.rankLabel(c.rank)) + (c.lowFidelity.length ? ' (low-fidelity model)' : '') : '—'}</td></tr>`;
  }).join('')}</table>`;

  /**
   * @param {DesignStateV3} state @param {EngineRun} run @param {any} reqs Requirements.evaluate result
   * @param {{ charts?: Record<string, string>, trade?: any, uncertainty?: any, appVersion?: string, date?: string }} [o]
   */
  function build(state, run, reqs, o) {
    const opt = o || {};
    const ev = evidence(run);
    const date = opt.date || new Date().toISOString().slice(0, 10);
    const v = run.res.val;
    const chart = (/** @type {string} */ k, /** @type {string} */ cap) => (opt.charts && opt.charts[k] ? `<figure>${opt.charts[k]}<figcaption>${esc(cap)}</figcaption></figure>` : `<p class="muted">(${esc(cap)} not included.)</p>`);
    const st = (/** @type {string} */ s) => `<span class="s ${s}">${{ pass: '✓', warning: '!', fail: '✗', unknown: '?' }[/** @type {'pass'} */ (s)] || ''} ${esc(s)}</span>`;
    const reqRow = (/** @type {any} */ r) => `<tr><td>${esc(r.id)}${r.safety ? ' (safety)' : ''}</td><td>${esc(r.name)}</td><td>${esc(r.cat)}</td><td>${fin(r.required) ? esc(U.fmt(r.required, 4)) : '—'}</td><td>${fin(r.value) ? esc(U.fmt(r.value, 4)) : '—'}</td><td>${fin(r.margin) ? esc(U.fmt(r.margin * 100, 3)) + ' %' : '—'}</td><td>${st(r.status)}</td><td>${esc(r.limiting || '')}${r.note ? ' — ' + esc(r.note) : ''}</td><td>${esc(r.confidence)}</td></tr>`;
    const S = run.structure;
    const low = new Set(); for (const c of Object.values(run.conf)) c.lowFidelity.forEach(x => low.add(x));
    const lowRules = [...low].map(id => { const r = Model.ruleById[/** @type {string} */ (id)]; return r ? `${r.id}: ${r.eq}${r.limitation ? ' — ' + r.limitation : ''}` : String(id); });
    const sections = [
      ['Mission requirements', table(run, ['V_tgt', 'h', 'm_mtow', 'Vs_req', 't_req', 'SM_tgt', 'SM_min', 'n_lim', 'ROC_req', 'V_cat_max'])],
      ['Aircraft geometry', table(run, ['S_ref', 'b', 'AR', 'c_r', 'c_t', 'taper', 'sweep_LE', 'MAC', 'x_LE_MAC', 'theta_w']) + `<p>Planform: ${state.planform && state.planform.enabled ? `multi-panel (${state.planform.stations.length} stations, status ${esc(state.planform.status)})` : 'single trapezoid'}.</p>`],
      ['Aerodynamic assumptions', table(run, ['CD0', 'CD0_build', 'K', 'e', 'CLmax', 'CLa', 'M', 'M_crit', 'Re_MAC'])],
      ['Drag polar', chart('polar', 'Drag polar')],
      ['Constraint diagram', chart('constraint', 'Constraint diagram (T/W vs W/S)') + table(run, ['WS', 'TW_static', 'TW_margin', 'WS_max'])],
      ['Propulsion system', table(run, ['T_static', 'T_V', 'T_margin', 'V_max', 'k_inst', 'P_shaft_max', 'Kv']) + `<p>Thrust source: ${state.propulsion.useData && state.propulsion.thrustData ? 'imported data — ' + esc(state.propulsion.thrustData.name) : 'manufacturer chart × installation factors'}.</p>`],
      ['Battery and ESC', table(run, ['N_s', 'N_p', 'C_Ah', 'R_pack', 'E_bat', 'E_use', 'I_lim', 'I_lim_burst', 'V_min_pack'])],
      ['Mission energy', (() => { const m = run.mission; if (!m) return '<p>Not computed.</p>'; const t = m.totals, E = (/** @type {number|null} */ x) => (fin(x) ? U.fmt(x / 3600, 3) + ' Wh' : '—'); return `<table><tr><th>Segment</th><th>Duration s</th><th>Speed km/h</th><th>Electrical power W</th><th>Energy</th><th>Feasible</th></tr>${m.rows.map((/** @type {any} */ r) => `<tr><td>${esc(r.name)}</td><td>${fin(r.duration) ? U.fmt(r.duration, 3) : '—'}</td><td>${fin(r.V) ? U.fmt(r.V * 3.6, 3) : '—'}</td><td>${fin(r.Pelec) ? U.fmt(r.Pelec, 3) : '—'}</td><td>${E(r.E)}</td><td>${r.feasible ? 'yes' : 'NO'}</td></tr>`).join('')}</table><p>Mission ${E(t.Emission)}, reserve ${E(t.Ereserve)}, usable ${E(t.Eusable)}, margin ${E(t.margin)}. Energy verdict: ${m.energyPass === null ? 'unknown' : m.energyPass ? 'pass' : 'FAIL'}; power verdict: ${m.powerPass === null ? 'unknown' : m.powerPass ? 'pass' : 'FAIL'}.</p>`; })()],
      ['Mass statement', `<table><tr><th>Subsystem</th><th>Mass g</th></tr>${Object.entries(run.mp.bySub).map(([k, x]) => `<tr><td>${esc(k)}</td><td class="n">${U.fmt(x * 1000, 4)}</td></tr>`).join('')}<tr><th>Total (active case)</th><th class="n">${U.fmt(run.mp.m * 1000, 4)}</th></tr></table>${run.mp.missingMass.length ? `<p>${run.mp.missingMass.length} item(s) without mass.</p>` : ''}`],
      ['Packaging results', `<p>${run.packaging.errors} error(s), ${run.packaging.warnings} warning(s), ${run.packaging.unchecked.length} component(s) unchecked.</p><ul>${run.packaging.conflicts.slice(0, 30).map((/** @type {any} */ c) => `<li>${esc(c.severity)}: ${esc(c.message)}</li>`).join('')}</ul>`],
      ['CG envelope', chart('cg', 'CG envelope') + `<table><tr><th>Configuration</th><th>Mass g</th><th>x_cg mm</th><th>y_cg mm</th><th>z_cg mm</th></tr>${run.cfg.points.map(p => `<tr><td>${esc(p.name)}</td><td class="n">${U.fmt(p.m * 1000, 4)}</td><td class="n">${U.fmt(p.x * 1000, 4)}</td><td class="n">${U.fmt(p.y * 1000, 3)}</td><td class="n">${U.fmt(p.z * 1000, 3)}</td></tr>`).join('')}</table>`],
      ['Stability and trim', table(run, ['x_np', 'x_cg', 'SM', 'x_cg_fwd', 'x_cg_aft', 'Cm0_w', 'CL_de', 'Cm_de']) + `<p>Neutral-point source: ${esc(state.stability.npSource)}.</p><table><tr><th>Condition</th><th>Status</th><th>Worst class</th></tr>${(run.trim || []).map((/** @type {any} */ c) => `<tr><td>${esc(c.name)}</td><td>${esc(c.status)}</td><td>${esc(c.worst || c.na || '—')}</td></tr>`).join('')}</table>`],
      ['Structural checks (conceptual)', S && S.ok ? `<p class="warn">${esc(Struct.FLUTTER_TEXT)}</p><table><tr><th>Item</th><th>Case</th><th>Limit</th><th>Ultimate</th><th>Allowable</th><th>FS</th><th>MS</th><th>Status</th></tr>${S.checks.map((/** @type {any} */ c) => `<tr><td>${esc(c.item)}</td><td>${esc(c.case)}</td><td class="n">${fin(c.limit) ? U.fmt(c.limit, 3) : '—'}</td><td class="n">${fin(c.ultimate) ? U.fmt(c.ultimate, 3) : '—'}</td><td class="n">${fin(c.allowable) ? U.fmt(c.allowable, 3) : '—'}</td><td class="n">${fin(c.fs) ? U.fmt(c.fs, 3) : '—'}</td><td class="n">${fin(c.ms) ? U.fmt(c.ms * 100, 3) + ' %' : '—'}</td><td>${st(c.status)}</td></tr>`).join('')}</table><p>Values in SI (Pa, N, N·m). Unchecked: ${S.unchecked.map(esc).join('; ')}.</p>` + chart('shear', 'Shear and bending distributions') : `<p>Structural analysis incomplete: ${esc(S ? S.needs.join(', ') : '')}</p>`],
      ['Performance predictions', table(run, ['V_max_level', 'V_min_level', 'Vs', 'V_best_end', 'V_best_range', 't_endurance', 'range_est', 'ROC_climb', 'gamma_climb'])],
    ];
    if (opt.trade) {
      const R = opt.trade;
      const c = { feasible: 0, infeasible: 0, unknown: 0, invalid: 0 }; R.points.forEach((/** @type {any} */ p) => { c[/** @type {'feasible'} */ (p.status)]++; });
      sections.push(['Trade-study results', `<p>Study "${esc(R.def.name)}" (${esc(R.def.type)}), ${R.points.length} points: ${c.feasible} feasible, ${c.infeasible} infeasible, ${c.unknown} unknown, ${c.invalid} invalid.</p><table><tr>${R.def.vars.slice(0, R.def.type === 'map' ? 2 : R.def.type === 'sweep' ? 1 : R.def.vars.length).map((/** @type {any} */ k) => `<th>${esc(k.id)}</th>`).join('')}${R.outs.map((/** @type {string} */ k) => `<th>${esc(k)}</th>`).join('')}<th>Status</th><th>Limiting</th></tr>${R.points.slice(0, 60).map((/** @type {any} */ p) => `<tr>${p.set.map((/** @type {any} */ a) => `<td class="n">${U.fmt(a.x, 4)}</td>`).join('')}${R.outs.map((/** @type {string} */ k) => `<td class="n">${fin(p.val[k]) ? U.fmt(p.val[k], 4) : '—'}</td>`).join('')}<td>${esc(p.status)}</td><td>${esc(p.limiting.join('; '))}</td></tr>`).join('')}</table><p>Values in SI units.</p>`]);
    }
    if (opt.uncertainty) {
      const Un = opt.uncertainty;
      sections.push(['Uncertainty cases', `<p>Deterministic bounding cases; no statistical confidence implied.</p><table><tr><th>Output</th><th>Pessimistic</th><th>Nominal</th><th>Optimistic</th></tr>${Un.combined.map((/** @type {any} */ c) => `<tr><td>${esc(c.label)}</td><td class="n">${fin(c.pessimistic) ? U.fmt(c.pessimistic, 4) : '—'}</td><td class="n">${fin(c.nominal) ? U.fmt(c.nominal, 4) : '—'}</td><td class="n">${fin(c.optimistic) ? U.fmt(c.optimistic, 4) : '—'}</td></tr>`).join('')}</table><p>Values in SI units.</p>`]);
    }
    const rows = reqs.rows;
    sections.push(
      ['Requirement verification matrix', `<table><tr><th>ID</th><th>Requirement</th><th>Category</th><th>Required (SI)</th><th>Predicted (SI)</th><th>Margin</th><th>Status</th><th>Limiting / evidence</th><th>Confidence</th></tr>${rows.map(reqRow).join('')}</table>`],
      ['Failures', `<ul>${rows.filter((/** @type {any} */ r) => r.status === 'fail').map((/** @type {any} */ r) => `<li>${esc(r.id)} ${esc(r.name)}: ${esc(r.limiting)}</li>`).join('') || '<li>None.</li>'}</ul>`],
      ['Warnings', `<ul>${rows.filter((/** @type {any} */ r) => r.status === 'warning').map((/** @type {any} */ r) => `<li>${esc(r.id)} ${esc(r.name)}: ${esc(r.limiting)}</li>`).join('')}${S && S.ok ? S.warnings.filter((/** @type {string} */ w) => !/^Unchecked/.test(w)).map((/** @type {string} */ w) => `<li>${esc(w)}</li>`).join('') : ''}${run.res.conflicts.map(c => `<li>Input conflict on ${esc(c.out)} (rule ${esc(c.rule)}), ${U.fmt(c.diff * 100, 3)} % apart.</li>`).join('')}</ul>`],
      ['Unknowns', `<ul>${rows.filter((/** @type {any} */ r) => r.status === 'unknown').map((/** @type {any} */ r) => `<li>${esc(r.id)} ${esc(r.name)}: ${esc(r.limiting)}</li>`).join('') || '<li>None.</li>'}</ul>`],
      ['Data sources', `<table><tr><th>Input</th><th>Value (SI)</th><th>Status</th><th>Source</th><th>Reference</th><th>Date</th><th>Uncertainty (SI)</th></tr>${Object.entries(state.inputs).map(([id, r]) => `<tr><td>${esc(Model.byId[id] ? Model.byId[id].sym : id)}</td><td class="n">${U.fmt(r.value, 5)}</td><td>${esc(Prov.status(r.status).label)}</td><td>${esc(r.source)}</td><td>${esc(r.ref || '')}</td><td>${esc(r.date || '')}</td><td>${r.uncertainty && fin(r.uncertainty.low) ? `${U.fmt(r.uncertainty.low, 4)} … ${U.fmt(/** @type {number} */ (r.uncertainty.high), 4)}` : '—'}</td></tr>`).join('')}</table>`],
      ['Confidence and validation status', `<p>Evidence level: <b>${esc(ev.label)}</b>. ${ev.why.length ? 'Limited by: ' + ev.why.map(esc).join('; ') + '.' : ''}</p><p>Overall requirement status: <b>${esc(reqs.overall)}</b> (${reqs.count.pass} pass, ${reqs.count.warning} warning, ${reqs.count.fail} fail, ${reqs.count.unknown} unknown).</p><p>Low-fidelity relations used:</p><ul>${lowRules.map(r => `<li>${esc(r)}</li>`).join('') || '<li>None.</li>'}</ul>`],
      ['Known limitations', `<ul>${LIMITATIONS.map(l => `<li>${esc(l)}</li>`).join('')}</ul><p class="warn">${esc(STATEMENT)}</p>`],
    );
    const toc = sections.map((s, i) => `<li><a href="#s${i + 1}">${i + 1}. ${esc(s[0])}</a></li>`).join('');
    return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>${esc(state.project.name)} v${esc(state.project.version)} — ${esc(ev.label)} design report</title>
<style>:root{color-scheme:light}html{background:#fff}body{background:#fff;font:13px/1.45 -apple-system,Helvetica,Arial,sans-serif;color:#111;max-width:1100px;margin:24px auto;padding:0 20px}h1{font-size:22px;margin-bottom:4px}h2{font-size:16px;border-bottom:1px solid #ccc;padding-bottom:3px;margin-top:26px;page-break-after:avoid}
table{border-collapse:collapse;width:100%;margin:6px 0;font-size:11.5px}th,td{border:1px solid #ccc;padding:3px 5px;text-align:left;vertical-align:top}th{background:#f2f2f2}td.n{text-align:right;font-variant-numeric:tabular-nums}
.banner{border:2px solid #b45309;background:#fffbeb;padding:8px 12px;border-radius:6px}.warn{border-left:4px solid #b91c1c;padding:4px 8px;background:#fef2f2}.muted{color:#666}.s.fail{color:#b91c1c;font-weight:700}.s.pass{color:#15803d;font-weight:700}.s.warning,.s.unknown{color:#b45309;font-weight:700}
figure{margin:8px 0}figure svg{max-width:100%;height:auto;background:#fff}figcaption{font-size:11px;color:#555}@media print{a{color:inherit;text-decoration:none}h2{page-break-before:auto}}</style></head><body>
<h1>${esc(state.project.name)} — ${esc(ev.label)} design report</h1>
<p>Project version ${esc(state.project.version)} · report date ${esc(date)} · application ${esc(opt.appVersion || Schema.APP_VERSION)} · schema ${state.schema} · calculation model ${esc(state.modelVersion)}${state.project.description ? ' · ' + esc(state.project.description) : ''}</p>
<div class="banner"><b>Evidence level: ${esc(ev.label)}.</b> Overall requirement status: <b>${esc(reqs.overall.toUpperCase())}</b> — ${reqs.count.pass} pass, ${reqs.count.warning} warning, ${reqs.count.fail} fail, ${reqs.count.unknown} unknown. Configuration: ${esc(reqs.configuration)}.<br>${esc(STATEMENT)}</div>
<h2>Contents</h2><ol>${toc}</ol>
${sections.map((s, i) => `<h2 id="s${i + 1}">${i + 1}. ${esc(s[0])}</h2>${s[1]}`).join('\n')}
<p class="muted">Generated by Hermes Designer. Derived values were recalculated for this report and are not stored as project inputs.</p></body></html>`;
  }

  return { build, evidence, LEVELS, STATEMENT, LIMITATIONS };
})();
if (typeof module === 'object' && module.exports) module.exports = Report;
