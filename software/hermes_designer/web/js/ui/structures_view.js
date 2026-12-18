/* Structures page: V–n envelope, structural definition, load cases, span distributions, strength and serviceability
 * checks, reversal, mounts, unchecked items and the flutter status. Drawing only — numbers from StructCalc via Engine.run. */
(function (root) {
  'use strict';
  const { esc, reg, Plot } = root.Charts;
  const U = root.Units, SC = root.StructCalc, Prov = root.Provenance;
  const fin = x => typeof x === 'number' && isFinite(x);
  const f = (x, s) => (fin(x) ? U.fmt(x, s || 3) : '—');
  const I = (title, body) => ({ title, body });
  const UNIT = { stress: ['MPa', 1e6], force: ['N', 1], 'N·m': ['N·m', 1] };
  const disp = (x, u) => { const k = UNIT[u] || [u, 1]; return fin(x) ? `${f(x / k[1])} ${k[0]}` : '—'; };
  const ST = { pass: '<span class="st ok">✓ pass</span>', warning: '<span class="st unk">! warning</span>', fail: '<span class="st bad">✗ fail</span>', unknown: '<span class="st unk">? unknown</span>' };

  const kpi = (id, x) => { const d = root.Model.byId[id]; return fin(x) ? `${f(U.toDisplay(x, d.dim, d.unit))} ${esc(d.unit)}` : '—'; };
  const inp = (path, val, scale, extra) => `<input class="n small" data-st="${path}" data-scale="${scale}" value="${fin(val) ? f(val / scale, 4) : ''}" ${extra || ''}>`;

  function definition(ctx) {
    const sd = ctx.state.structure, sp = sd.spar;
    const matSel = key => `<select data-st="${key}">${sd.materials.map(m => `<option value="${esc(m.id)}" ${m.id === sd[key] ? 'selected' : ''}>${esc(m.name)}</option>`).join('')}<option value="" ${sd.materials.some(m => m.id === sd[key]) ? '' : 'selected'}>— none —</option></select>`;
    const mats = sd.materials.map((m, i) => `<tr data-mi="${i}"><td><input data-mf="name" value="${esc(m.name)}"></td>
      ${[['E', 1e9], ['G', 1e9], ['sig_t', 1e6], ['sig_c', 1e6], ['tau', 1e6], ['rho', 1]].map(([k, s]) => `<td><input class="n small" data-mf="${k}" data-scale="${s}" value="${fin(m[k]) ? f(m[k] / s, 4) : ''}"></td>`).join('')}
      <td><select data-mf="status">${Prov.STATUSES.map(s => `<option value="${s.id}" ${s.id === m.status ? 'selected' : ''}>${esc(s.label)}</option>`).join('')}</select></td>
      <td><input data-mf="source" value="${esc(m.source)}"></td><td><button class="mini" data-act="matdel">✕</button></td></tr>`).join('');
    const al = (k, lab) => `<tr><td>${lab}</td><td>${inp(`mounts.${k}.allowZ`, sd.mounts[k].allowZ, 1)} N</td><td>${inp(`mounts.${k}.allowX`, sd.mounts[k].allowX, 1)} N</td><td><input data-st="mounts.${k}.source" data-text="1" value="${esc(sd.mounts[k].source)}" placeholder="test report / insert data"></td></tr>`;
    return `<h3>Structural definition</h3>
      <div class="toolbar"><label>Span loading <select data-st="distribution"><option value="schrenk" ${sd.distribution === 'schrenk' ? 'selected' : ''}>Schrenk (planform + elliptic)/2</option><option value="elliptic" ${sd.distribution === 'elliptic' ? 'selected' : ''}>Elliptic</option></select></label>
        <label>Spar <select data-st="spar.type"><option value="tube" ${sp.type === 'tube' ? 'selected' : ''}>Round tube (constant)</option><option value="caps" ${sp.type === 'caps' ? 'selected' : ''}>Cap + shear-web spar (depth follows airfoil)</option></select></label>
        <label>Spar at x/c ${inp('spar.xc', sp.xc, 0.01)} %</label>
        <label>Status <select data-st="status">${Prov.STATUSES.map(s => `<option value="${s.id}" ${s.id === sd.status ? 'selected' : ''}>${esc(s.label)}</option>`).join('')}</select></label></div>
      <div class="toolbar">${sp.type === 'tube' ? `<label>Tube OD ${inp('spar.D', sp.D, 1e-3)} mm</label><label>Wall ${inp('spar.t', sp.t, 1e-3)} mm</label>`
        : `<label>Cap width ${inp('spar.capW', sp.capW, 1e-3)} mm</label><label>Cap thickness ${inp('spar.capT', sp.capT, 1e-3)} mm</label><label>Web thickness ${inp('spar.webT', sp.webT, 1e-3)} mm</label><label>Spar depth / airfoil thickness ${inp('spar.depthFrac', sp.depthFrac, 0.01)} %</label>`}
        <label>Skin thickness ${inp('skinT', sd.skinT, 1e-3)} mm</label><label>Servo linkage ratio (servo torque / hinge moment) ${inp('linkRatio', sd.linkRatio, 1)}</label></div>
      <div class="toolbar"><label>Spar material ${matSel('sparMat')}</label>${sp.type === 'caps' ? `<label>Web material ${matSel('webMat')}</label>` : ''}<label>Skin material ${matSel('skinMat')}</label></div>
      <details><summary>Materials (${sd.materials.length}) — typical values unless replaced</summary>
        <table class="kv"><tr><th>Name</th><th>E GPa</th><th>G GPa</th><th>σ_t MPa</th><th>σ_c MPa</th><th>τ MPa</th><th>ρ kg/m³</th><th>Status</th><th>Source</th><th></th></tr>${mats}</table>
        <button class="btn" data-act="matadd">Add material</button></details>
      <table class="kv"><tr><th>Mount allowables (ultimate)</th><th>Vertical</th><th>Longitudinal</th><th>Source</th></tr>${al('edf', 'EDF mount')}${al('batt', 'Battery mount')}</table>
      <table class="kv">${['W', 'n_lim', 'n_gust', 'n_design', 'n_neg', 'FS_ult', 'n_ult', 'V_D', 'q_D', 'Ch_d', 'delta_hs', 'H_hinge', 'T_servo', 'a_cat'].map(id => root.Views.varRow(ctx, id)).join('')}</table>`;
  }

  function cases(S) {
    return `<h3>Load cases (L = n·W)</h3><table class="kv"><tr><th>Case</th><th>n (limit)</th><th>V km/h</th><th>q kPa</th><th>CL</th><th>Root shear limit / ult</th><th>Root bending limit / ult</th><th>Peak spar σ (limit)</th><th>Tip δ</th><th>Tip twist</th></tr>
      ${S.cases.map(c => `<tr><td>${c.key}: ${esc(c.name)}</td><td class="num">${f(c.n)}</td><td class="num">${f(c.V * 3.6)}</td><td class="num">${f(c.r.q / 1000)}</td><td class="num">${f(c.r.CL)}</td>
        <td class="num">${f(c.r.root.V)} / ${f(S.FS * c.r.root.V)} N</td><td class="num">${f(c.r.root.M)} / ${f(S.FS * c.r.root.M)} N·m</td><td class="num">${disp(c.r.sigmaMax.x, 'stress')}</td>
        <td class="num">${fin(c.r.deflTip) ? f(c.r.deflTip * 1000) + ' mm' : '—'}</td><td class="num">${fin(c.r.twistTip) ? f(c.r.twistTip / U.DEG) + '°' : '—'}</td></tr>`).join('')}</table>
      <p class="muted small">Limit load = the case's load factor (no permanent deformation). Ultimate = FS_ult × limit = ${f(S.FS)} × limit (no failure). The whole lift acts on the planform with no inertia relief (conservative for bending). The centre-body is treated as the rigid root.</p>`;
  }

  function charts(S) {
    const A = S.cases[0].r, D = S.cases[1].r, G = S.cases[2].r, half = A.half * 1000;
    const yy = p => p.y * 1000;
    const mk = (title, ylabel, series, info) => {
      const all = series.flatMap(s => s.pts.map(s.fn)).filter(fin);
      if (!all.length) return `<p class="muted">${esc(title)}: not computable (missing section or material data).</p>`;
      const lo = Math.min(0, ...all), hi = Math.max(0, ...all), pad = (hi - lo) * 0.08 || 1;
      const p = new Plot({ w: 360, h: 230, x: [0, half], y: [lo - pad, hi + pad], xlabel: 'y (mm)', ylabel, title });
      series.forEach(s => {
        p.line(s.pts.map(q => [yy(q), s.fn(q)]), { color: s.color, dash: s.dash, info: I(s.name, info) });
        s.pts.filter((_, i) => i % 10 === 0).forEach(q => p.point(yy(q), s.fn(q), { r: 3, shape: s.shape, color: s.color }));
      });
      p.hline(0, { color: 'var(--muted)', width: 1 });
      return `<div class="chart">${p.render()}</div>`;
    };
    const ser = (fn, u) => [
      { name: `Case A, limit (n = ${f(S.nPos)})`, pts: A.pts, fn: q => fn(q) / u, color: 'var(--c-speed)', shape: 'circle' },
      { name: `Case A, ultimate (×${f(S.FS)})`, pts: A.pts, fn: q => S.FS * fn(q) / u, color: 'var(--r)', dash: '6 3', shape: 'square' },
      { name: `Case G, limit (n = ${f(S.nNeg)})`, pts: G.pts, fn: q => fn(q) / u, color: 'var(--c-launch)', dash: '2 3', shape: 'diamond' },
    ];
    const legend = '<div class="legend"><span class="lg"><i class="solid" style="background:var(--c-speed)"></i>● case A limit</span><span class="lg"><i class="dash" style="border-color:var(--r)"></i>■ case A ultimate</span><span class="lg"><i class="dot2" style="border-color:var(--c-launch)"></i>◆ case G (negative) limit</span></div>';
    return `<h3>Span distributions (half-wing, from the centreline)</h3><div class="cols">
      ${mk('Shear force V(y)', 'N', ser(q => q.V, 1), '<p>V(y) = ∫ w dη from the tip inward.</p>')}
      ${mk('Bending moment M(y)', 'N·m', ser(q => q.M, 1), '<p>M(y) = ∫ V dη from the tip inward.</p>')}
      ${mk('Spar bending stress', 'MPa', ser(q => q.sigma, 1e6), '<p>σ = M·z/I on the spar only.</p>')}
      ${mk('Deflection (limit)', 'mm', [{ name: 'Case A', pts: A.pts, fn: q => q.defl * 1000, color: 'var(--c-speed)', shape: 'circle' }, { name: 'Case G', pts: G.pts, fn: q => q.defl * 1000, color: 'var(--c-launch)', dash: '2 3', shape: 'diamond' }], '<p>EI·δ″ = M, clamped at the centreline.</p>')}
      ${mk('Elastic twist (limit)', '°', [{ name: 'Case D (V_D)', pts: D.pts, fn: q => q.twist / U.DEG, color: 'var(--c-drag)', shape: 'circle' }, { name: 'Case G (V_D)', pts: G.pts, fn: q => q.twist / U.DEG, color: 'var(--c-launch)', dash: '2 3', shape: 'diamond' }], '<p>θ = ∫ T/GJ dη; torque about the spar from lift at c/4 and Cm₀. Nose-up positive.</p>')}
      </div>${legend}`;
  }

  function checks(S) {
    return `<h3>Strength checks</h3><table class="kv"><tr><th>Item</th><th>Load case</th><th>Limit (applied)</th><th>Ultimate</th><th>Allowable</th><th>Factor of safety</th><th>Margin of safety</th><th>Assumptions</th><th>Material source</th><th>Model validity</th><th>Status</th></tr>
      ${S.checks.map(c => `<tr><td>${esc(c.item)}</td><td>${esc(c.case)}</td><td class="num">${disp(c.limit, c.unit)}</td><td class="num">${disp(c.ultimate, c.unit)}</td><td class="num">${disp(c.allowable, c.unit)}</td>
        <td class="num">${fin(c.fs) ? f(c.fs) : '—'}</td><td class="num">${fin(c.ms) ? f(c.ms * 100) + ' %' : '—'}</td><td class="small">${esc(c.assumptions)}</td><td class="small">${esc(c.matSource)}</td><td class="small">${esc(c.validity)}</td><td>${ST[c.status]}</td></tr>`).join('')}</table>
      <p class="muted small">Factor of safety = allowable / limit. Margin of safety = allowable / ultimate − 1 (negative = fails at ultimate load). Allowables are material strengths or entered mount allowables; knock-downs for environment, defects and joints are not applied.</p>
      <h3>Serviceability and aeroelastic indicators</h3><table class="kv"><tr><th>Item</th><th>Value</th><th>Warning above</th><th>Fail above</th><th>Basis</th><th>Status</th></tr>
      ${S.service.map(s => `<tr><td>${esc(s.item)}</td><td class="num">${fin(s.value) ? f(s.value) + ' ' + s.unit : '—'}</td><td class="num">${f(s.warn)} ${s.unit}</td><td class="num">${f(s.fail)} ${s.unit}</td><td class="small">${esc(s.note)}</td><td>${ST[s.status]}</td></tr>`).join('')}
      ${S.reversal ? `<tr><td>Control reversal (typical section at the elevon)</td><td class="num">q_R ${fin(S.reversal.qR) ? f(S.reversal.qR / 1000) + ' kPa (V_R ' + f(S.reversal.VR * 3.6) + ' km/h)' : '—'}; q_D/q_R ${fin(S.reversal.ratio) ? f(S.reversal.ratio) : '—'}</td><td class="num">0.5</td><td class="num">1</td><td class="small">Thin-airfoil flap coefficients, outer panel GJ/y_e. Indicative only.</td><td>${ST[S.reversal.status]}</td></tr>` : ''}
      <tr><td>Dynamic pressure at V_D</td><td class="num">${f(S.qD / 1000)} kPa</td><td class="num">${f(SC.LIMITS.Q_HIGH / 1000)} kPa</td><td>—</td><td class="small">½ρV_D²</td><td>${S.qD > SC.LIMITS.Q_HIGH ? ST.warning : ST.pass}</td></tr></table>`;
  }

  function render(ctx) {
    const S = ctx.structure;
    const head = `<div class="notice"><b>Conceptual structural analysis.</b> Preliminary loads and sizing for design iteration only — not certification, not a stress report, and not manufacturing approval.</div>`;
    const vn = `<h3>V–n envelope (limit loads)</h3>${root.Views.vn(ctx)}`;
    if (!S || !S.ok) return head + vn + definition(ctx) + `<div class="notice bad">Structural analysis needs: ${esc(S ? S.needs.join(', ') : 'a solved design')}.</div>`;
    const flutter = S.flutter.required ? `<div class="flutter"><b>⚠ ${esc(S.flutter.text)}</b><br><span class="small">Why this applies: ${esc(S.flutter.reasons.join('; '))}. A static beam calculation cannot show freedom from flutter or divergence.</span></div>` : `<div class="notice">Flutter: no trigger identified by the simple screening rules — this is <b>not</b> a clearance. ${esc(S.flutter.text)}</div>`;
    const worst = { fail: 'bad', unknown: '', warning: '', pass: '' }[S.worst];
    const summary = `<div class="toolbar">${['M_root_calc', 'sigma_spar', 'MS_struct', 'delta_tip', 'theta_tip', 'q_rev'].map(id => `<span class="kpi" data-var="${id}"><b>${esc(root.Model.byId[id].sym)}</b>${kpi(id, ctx.res.val[id])}</span>`).join('')}<span class="st ${worst}">Overall: ${ST[S.worst]}</span></div>`;
    const warn = S.warnings.filter(w => !/^Unchecked/.test(w));
    const unchecked = `<h3>Not checked by this module</h3><table class="kv">${S.unchecked.map(u => `<tr><td>${esc(u)}</td><td><span class="st unk">UNCHECKED</span></td></tr>`).join('')}</table>`;
    return head + flutter + summary
      + (warn.length ? `<div class="fidwarn">⚠ Structural warnings<ul>${warn.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>` : '')
      + vn + definition(ctx) + cases(S) + charts(S) + checks(S) + unchecked;
  }

  root.StructuresView = { render };
})(this);
