/* Propulsion & electrical page: operating map, current/voltage, energy-vs-power verdicts, data import.
 * Drawing only — numbers come from Engine.run and the shared flight engine. */
(function (root) {
  'use strict';
  const { Plot, esc, reg } = root.Charts;
  const U = root.Units, F = root.FlightCalc, P = root.Propulsion;
  const fin = x => typeof x === 'number' && isFinite(x);
  const f = (x, s) => U.fmt(x, s || 3);
  const I = (title, body) => ({ title, body });
  const kmh = V => `${f(V)} m/s (${f(V * 3.6)} km/h)`;
  const verdict = ok => (ok === null || ok === undefined ? '<span class="st unk">? UNKNOWN</span>' : ok ? '<span class="st ok">✓ PASS</span>' : '<span class="st bad">✗ FAIL</span>');
  const LIMIT_COLOR = { power: '#3b82f6', rpm: '#8b5cf6', current: '#ef4444', battpower: '#f97316', voltage: '#a16207', data: '#0d9488' };

  function sweep(ctx) {
    const v = ctx.res.val, sw = ctx.state.mission.sweep;
    return F.sweep(v, { Vmin: sw.Vmin || undefined, Vmax: sw.Vmax || undefined, n: 160, h: fin(sw.h) ? sw.h : undefined });
  }

  function pointInfo(p) {
    return I(`Operating point ${f(p.V * 3.6)} km/h`, `<table class="kv">
      <tr><td>Required thrust (level)</td><td class="num">${f(p.Treq)} N</td></tr>
      <tr><td>Available thrust (installed)</td><td class="num">${fin(p.Tavail) ? f(p.Tavail) + ' N' : '—'}</td></tr>
      <tr><td>Thrust margin</td><td class="num">${fin(p.thrustMargin) ? (p.thrustMargin >= 0 ? '✓ ' : '✗ ') + f(p.thrustMargin) + ' N' : '—'}</td></tr>
      <tr><td>Electrical power, level / full throttle</td><td class="num">${fin(p.Pelec) ? f(p.Pelec) : '—'} / ${fin(p.PelecMax) ? f(p.PelecMax) : '—'} W</td></tr>
      <tr><td>Current, level / full throttle</td><td class="num">${fin(p.I) ? f(p.I) : '—'} / ${fin(p.Imax) ? f(p.Imax) : '—'} A</td></tr>
      <tr><td>Loaded voltage, level / full throttle</td><td class="num">${fin(p.Vload) ? f(p.Vload) : '—'} / ${fin(p.VloadMax) ? f(p.VloadMax) : '—'} V</td></tr>
      <tr><td>Limiting component (full throttle)</td><td class="num">${esc(p.limitText || '—')}</td></tr>
      <tr><td>Thrust data source</td><td class="num">${p.source === 'data' ? 'imported data' : 'Schübeler chart × installation factors (model)'}</td></tr>
      <tr><td>Extrapolated</td><td class="num">${p.fanFull && p.fanFull.extrapolated ? '! yes' : 'no'}</td></tr></table>
      ${p.flags.length ? `<ul>${p.flags.map(fl => `<li class="${fl.level === 'error' ? 'bad' : ''}">${fl.level === 'error' ? '✗' : '!'} ${esc(fl.text)}</li>`).join('')}</ul>` : ''}`);
  }

  function operatingMap(ctx, S) {
    const v = ctx.res.val, pts = S.points, X = pts.map(p => p.V * 3.6);
    const x0 = S.Vmin * 3.6, x1 = S.Vmax * 3.6;
    const Tmax = Math.max(...pts.map(p => Math.max(p.D, p.Tavail || 0)), 1);
    const ytop = Math.min(Tmax, 4 * (fin(v.D_V) ? v.D_V : Tmax)) * 1.08;
    const p = new Plot({ w: 760, h: 440, x: [x0, x1], y: [0, ytop], xlabel: 'Airspeed (km/h)', ylabel: 'Thrust / drag (N)', title: 'Operating map: installed thrust available vs thrust required (level flight)', m: { b: 70 } });
    // limit bands (strip along the bottom)
    const band = ytop * 0.045;
    for (let i = 0; i < pts.length - 1; i++) {
      const L = pts[i].limitedBy;
      if (!L) continue;
      p.area([[X[i], 0], [X[i], band], [X[i + 1], band], [X[i + 1], 0]], { fill: LIMIT_COLOR[L], opacity: 0.8, info: I(`Limited by ${P.LIMIT_LABEL[L] || L}`, `<p>At ${f(pts[i].V * 3.6)} km/h full-throttle thrust is set by the ${esc(pts[i].limitText || '')}.</p><p>${L === 'current' ? 'Battery or ESC current rating reached.' : L === 'rpm' ? 'Motor cannot spin faster at the sagged pack voltage (Kv × V_loaded × η_Kv).' : L === 'power' ? 'Motor shaft-power rating reached.' : L === 'voltage' ? 'Loaded pack voltage has fallen to the minimum allowed.' : L === 'battpower' ? 'Pack at its maximum deliverable power (V_oc²/4R).' : 'Imported data.'}</p>`) });
    }
    // extrapolation shading
    for (let i = 0; i < pts.length - 1; i++) {
      if (pts[i].fanFull && pts[i].fanFull.extrapolated) p.area([[X[i], band], [X[i], ytop], [X[i + 1], ytop], [X[i + 1], band]], { fill: 'var(--a)', opacity: 0.1, info: I('Extrapolated thrust data', '<p>Beyond the digitised fan chart (or the imported data range): values are extrapolated and less trustworthy.</p>') });
    }
    // stall and validity
    if (fin(v.Vs) && v.Vs * 3.6 > x0) p.area([[x0, band], [x0, ytop], [v.Vs * 3.6, ytop], [v.Vs * 3.6, band]], { fill: 'var(--c-stall)', opacity: 0.16, info: I('Below stall', `<p>V < V_s = ${kmh(v.Vs)}: no steady level flight; outside the aerodynamic model.</p>`) });
    const Vm = F.MACH_LIMIT * v.a * 3.6;
    if (Vm < x1) p.area([[Vm, band], [Vm, ytop], [x1, ytop], [x1, band]], { fill: 'var(--muted)', opacity: 0.18, info: I('Outside model validity', `<p>M > ${F.MACH_LIMIT}: the subsonic drag and lift models are not valid here.</p>`) });
    p.vline(x0, { color: 'var(--muted)', width: 1, info: I('Minimum analysed speed', `<p>${f(x0)} km/h (sweep setting on the Mission page).</p>`) });
    // margin regions
    if (S.hasThrust) {
      p.area(pts.map((q, i) => [X[i], Math.max(q.Tavail, q.D)]).concat(pts.map((q, i) => [X[i], q.D]).reverse()), { fill: 'var(--g)', opacity: 0.14, info: I('Positive thrust margin', '<p>Available thrust exceeds drag.</p>') });
      p.area(pts.map((q, i) => [X[i], Math.max(q.D, q.Tavail)]).concat(pts.map((q, i) => [X[i], q.Tavail]).reverse()), { fill: 'var(--r)', opacity: 0.14, info: I('Negative thrust margin', '<p>Drag exceeds available thrust: level flight not sustainable.</p>') });
      p.line(pts.map((q, i) => [X[i], q.Tavail]), { color: 'var(--c-thrust)', width: 2.8, info: I('Thrust available (installed, electrically limited)', `<p>Largest thrust meeting motor power, battery/ESC current, RPM at the loaded voltage and the voltage floor; × installation factor ${f(v.k_inst)}. Static thrust alone never sets V_max: this curve falls with speed.</p>`) });
    }
    p.line(pts.map((q, i) => [X[i], q.D]), { color: 'var(--c-drag)', width: 2.8, info: I('Thrust required', '<p>Level flight: T_req = D = qS(CD₀ + K·CL² + CD_w).</p>') });
    pts.forEach((q, i) => { if (i % 10 === 0) p.point(X[i], q.D, { color: 'var(--c-drag)', r: 3, info: pointInfo(q) }); });
    pts.forEach((q, i) => { if (i % 10 === 5 && fin(q.Tavail)) p.point(X[i], q.Tavail, { color: 'var(--c-thrust)', r: 3, info: pointInfo(q) }); });
    // requirements
    p.vline(v.V_tgt * 3.6, { color: 'var(--c-design)', dash: '5 4', info: I('Maximum-speed requirement', `<p>${kmh(v.V_tgt)}</p>`) });
    p.text(v.V_tgt * 3.6, ytop * 0.96, 'V_tgt', { dx: 4, cls: 'clabel' });
    const cruise = ctx.mission.rows.filter(r => (r.kind === 'cruise' || r.kind === 'loiter') && fin(r.V));
    for (const r of cruise) p.vline(r.V * 3.6, { color: 'var(--c-rec)', dash: '2 4', info: I(`${r.name} (requirement)`, `<p>${kmh(r.V)}</p>`) });
    // mission points
    for (const r of ctx.mission.rows) {
      if (!fin(r.V) || !fin(r.Treq) || r.kind === 'reserve') continue;
      const ok = r.feasible;
      p.point((r.point ? r.point.V : r.V) * 3.6, r.Treq, { color: ok ? 'var(--c-rec)' : 'var(--r)', r: 6, shape: ok ? 'square' : 'diamond', label: `${ok ? '■' : '✗'} ${r.name}`, dy: -10, info: I(`Mission point: ${r.name}`, `<p>T_req ${f(r.Treq)} N, T_avail ${fin(r.Tavail) ? f(r.Tavail) : '—'} N, current ${fin(r.I) ? f(r.I) : '—'} A at V_oc ${fin(r.Voc) ? f(r.Voc) : '—'} V (state of charge at this segment).</p>${r.issues.length ? `<ul>${r.issues.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}`) });
    }
    // intersections
    const lf = ctx.level;
    if (lf && lf.ok) for (const c of lf.crossings) {
      const near = pts.reduce((a, b) => Math.abs(b.V - c.V) < Math.abs(a.V - c.V) ? b : a);
      const valid = (!fin(v.Vs) || c.V >= v.Vs) && c.V <= F.MACH_LIMIT * v.a;
      p.point(c.V * 3.6, near.D, { color: valid ? 'var(--ink)' : 'var(--muted)', r: 6, shape: 'diamond', label: `${c.type === 'max' ? 'V_max' : 'V_min,T'} ${f(c.V * 3.6)}${valid ? '' : ' (invalid)'}`, anchor: 'end', dx: -8, dy: 14, info: I('Thrust = drag intersection', `<p>${kmh(c.V)} — ${c.type === 'max' ? 'upper level-flight limit' : 'lower thrust-limited speed'}${valid ? '' : ' — outside stall/validity limits, not used'}.</p>`) });
    }
    const legend = Object.entries(LIMIT_COLOR).map(([k, c]) => `<span class="lg"><i style="background:${c}"></i>${esc(P.LIMIT_LABEL[k])}</span>`).join('');
    const msg = lf && lf.ok && lf.message ? `<div class="failbox"><b>✗ ${esc(lf.message)}</b></div>` : lf && lf.ok ? `<p>Predicted sustainable level speed: <b>${f(lf.vmax * 3.6)} km/h</b>${lf.multiple ? ' — several intersections; the highest valid one is used' : ''}. Limited at that speed by the <b>${esc((pts.reduce((a, b) => Math.abs(b.V - lf.vmax) < Math.abs(a.V - lf.vmax) ? b : a)).limitText || '')}</b>.</p>` : '';
    return `<div class="chart">${p.render()}<div class="legend"><b>Full-throttle limit:</b> ${legend}<span class="lg"><i style="background:var(--c-stall)"></i>below stall</span><span class="lg"><i style="background:var(--muted)"></i>outside model validity</span><span class="lg"><i style="background:var(--a)"></i>extrapolated</span><span class="lg">■ feasible mission point · ✗ infeasible</span></div></div>${msg}`;
  }

  function electricalChart(ctx, S) {
    const v = ctx.res.val, pts = S.points.filter(q => fin(q.Imax)), X = pts.map(q => q.V * 3.6);
    if (!pts.length) return '';
    const Ih = Math.max(...pts.map(q => q.Imax), v.I_lim || 0, v.I_lim_burst || 0) * 1.1;
    const p = new Plot({ w: 520, h: 340, x: [S.Vmin * 3.6, S.Vmax * 3.6], y: [0, Ih], y2: [Math.min(...pts.map(q => q.VloadMax)) * 0.9, (v.V_pack_full || v.V_pack_nom || 50) * 1.05], xlabel: 'Airspeed (km/h)', ylabel: 'Current (A)', y2label: 'Loaded pack voltage (V)', title: 'Current & voltage vs speed (nominal state of charge)' });
    p.line(pts.map((q, i) => [X[i], q.Imax]), { color: 'var(--r)', width: 2.4, info: I('Full-throttle current', '<p>Current at the maximum available thrust.</p>') });
    p.line(pts.map((q, i) => [X[i], fin(q.I) ? q.I : NaN]), { color: 'var(--c-thrust)', width: 2.4, info: I('Level-flight current', '<p>Current at the part-throttle point that holds level flight.</p>') });
    p.line(pts.map((q, i) => [X[i], q.VloadMax]), { color: 'var(--c-climb)', dash: '6 4', axis2: true, info: I('Loaded voltage at full throttle', `<p>V_oc − I·R_pack (R = ${f(v.R_pack * 1000)} mΩ).</p>`) });
    if (fin(v.I_lim)) p.hline(v.I_lim, { color: 'var(--r)', dash: '4 4', info: I('Continuous current limit', `<p>${f(v.I_lim)} A = min(ESC ${f(v.I_esc)} A, pack ${f(v.I_batt_max)} A).</p>`) });
    if (fin(v.I_lim_burst)) p.hline(v.I_lim_burst, { color: 'var(--r)', dash: '1 4', info: I('Burst current limit', `<p>${f(v.I_lim_burst)} A for ≤ ${fin(v.t_burst) ? f(v.t_burst) : '?'} s.</p>`) });
    pts.forEach((q, i) => { if (i % 12 === 0) p.point(X[i], q.Imax, { color: 'var(--r)', r: 3, info: pointInfo(q) }); });
    return `<div class="chart">${p.render()}</div>`;
  }

  function checks(ctx) {
    const v = ctx.res.val, T = ctx.mission.totals, E = ctx.mission.electrical;
    const row = (name, val, lim, ok, note) => `<tr><td>${name}</td><td class="num">${val}</td><td class="num">${lim || ''}</td><td>${ok === undefined ? '' : verdict(ok)}</td><td class="muted">${note || ''}</td></tr>`;
    const Wh = J => (fin(J) ? f(J / 3600) + ' Wh' : '—');
    const Iok = fin(E.Ipeak) && fin(E.Icont) ? (E.Ipeak <= E.Icont || (E.burstSegments.length > 0 && fin(E.Iburst) && E.Ipeak <= E.Iburst)) : null;
    const Vok = fin(E.VloadMin) && fin(E.Vmin) ? E.VloadMin >= E.Vmin : null;
    return `<h3>Energy capacity and power capability — separate checks</h3>
      <div class="kpis big"><span class="kpi ${ctx.mission.energyPass ? 'g' : ctx.mission.energyPass === false ? 'r' : 'a'}"><b>Energy capacity</b>${verdict(ctx.mission.energyPass)}</span>
      <span class="kpi ${ctx.mission.powerPass ? 'g' : ctx.mission.powerPass === false ? 'r' : 'a'}"><b>Power capability</b>${verdict(ctx.mission.powerPass)}</span>
      <span class="kpi"><b>Limiting electrical component</b>${esc(E.limiting || '—')}</span></div>
      <table class="kv"><tr><th>Quantity</th><th>Value</th><th>Limit</th><th>Status</th><th>Note</th></tr>
      ${row('Total nominal battery energy', Wh(T.Enominal), '', undefined, `N_s·V_cell,nom·C = ${fin(v.V_pack_nom) ? f(v.V_pack_nom) : '?'} V × ${fin(v.C_Ah) ? f(v.C_Ah) : '?'} Ah`)}
      ${row('Usable battery energy', Wh(T.Eusable), '', undefined, `× usable fraction ${fin(v.f_use) ? f(v.f_use * 100) + ' %' : '?'} (state-of-charge window)`)}
      ${row('Mission energy required', Wh(T.Emission), '', undefined, 'Σ segments at part-throttle power + auxiliary loads')}
      ${row('Reserve energy', Wh(T.Ereserve), '', undefined, 'operational reserve — not a safety factor or model-uncertainty allowance')}
      ${row('Energy margin', Wh(T.margin), '≥ 0', ctx.mission.energyPass)}
      ${row('Average mission current', fin(E.Iavg) ? f(E.Iavg) + ' A' : '—')}
      ${row('Peak current', fin(E.Ipeak) ? f(E.Ipeak) + ' A' : '—', fin(E.Icont) ? `${f(E.Icont)} A cont · ${fin(E.Iburst) ? f(E.Iburst) + ' A burst' : 'burst ?'}` : '—', Iok, E.IpeakSeg ? `in "${esc(E.IpeakSeg)}"` : '')}
      ${row('Battery continuous / burst limit', `${fin(E.IbattCont) ? f(E.IbattCont) : '?'} / ${fin(E.IbattBurst) ? f(E.IbattBurst) : '?'} A`, '', undefined, 'C·C-rate and C·C_burst')}
      ${row('ESC continuous limit', fin(E.Iesc) ? f(E.Iesc) + ' A' : '—', '', undefined, fin(v.I_esc_burst) ? `burst ${f(v.I_esc_burst)} A` : 'ESC burst rating not given: continuous used')}
      ${row('Minimum loaded voltage', fin(E.VloadMin) ? f(E.VloadMin) + ' V' : '—', fin(E.Vmin) ? '≥ ' + f(E.Vmin) + ' V' : '—', Vok, E.VloadMinSeg ? `in "${esc(E.VloadMinSeg)}"` : '')}
      ${row('Largest voltage sag', fin(E.sagMax) ? f(E.sagMax) + ' V' : '—')}
      ${row('Peak electrical power', fin(T.Ppeak) ? f(T.Ppeak) + ' W' : '—', fin(v.P_batt_max) ? `pack max ${f(v.P_batt_max)} W` : '')}
      ${row('Thermal-duration assumption', fin(E.tBurst) ? `burst ≤ ${f(E.tBurst)} s` : '—', '', undefined, E.burstSegments.length ? `burst used in: ${E.burstSegments.map(esc).join(', ')}` : 'no segment uses the burst rating')}
      ${row('Charged pack voltage vs ESC rating', fin(v.V_pack_full) ? f(v.V_pack_full) + ' V' : '—', fin(v.V_esc_max) ? '≤ ' + f(v.V_esc_max) + ' V' : '—', fin(v.V_pack_full) && fin(v.V_esc_max) ? v.V_pack_full <= v.V_esc_max : null)}
      </table>
      <p class="muted">Battery model: open-circuit voltage linear in used energy (full → end-of-window), constant internal resistance, no thermal or electrochemical dynamics. It is not a full battery simulation.${E.socModel ? '' : ' State-of-charge voltage not modelled (needs V_cell,full, V_cell,end and usable energy): nominal OCV used for every segment.'}</p>`;
  }

  function segTable(ctx) {
    const rows = ctx.mission.rows;
    return `<h3>Margins at each mission point</h3><table class="kv"><tr><th>Segment</th><th>V km/h</th><th>T_req N</th><th>T_avail N</th><th>Thrust margin</th><th>P_el W</th><th>I A</th><th>V_oc V</th><th>V_load V</th><th>Sag V</th><th>Energy left Wh</th><th>Limiting (full throttle)</th><th>Status</th></tr>
      ${rows.map(r => `<tr><td>${esc(r.name)}${r.burst ? ' <span class="tag">burst</span>' : ''}</td><td class="num">${fin(r.V) ? f(r.V * 3.6) : '—'}</td><td class="num">${fin(r.Treq) ? f(r.Treq) : '—'}</td><td class="num">${fin(r.Tavail) ? f(r.Tavail) : '—'}</td>
        <td class="num">${fin(r.thrustMargin) ? (r.thrustMargin >= 0 ? '✓ ' : '✗ ') + f(r.thrustMargin) : '—'}</td><td class="num">${fin(r.Pelec) ? f(r.Pelec) : '—'}</td><td class="num">${fin(r.I) ? f(r.I) : '—'}</td>
        <td class="num">${fin(r.Voc) ? f(r.Voc) : '—'}</td><td class="num">${fin(r.Vload) ? f(r.Vload) : '—'}</td><td class="num">${fin(r.Voc) && fin(r.Vload) ? f(r.Voc - r.Vload) : '—'}</td>
        <td class="num">${fin(r.remaining) ? f(r.remaining / 3600) : '—'}</td><td>${esc(r.limit || '—')}</td><td>${r.feasible ? '<span class="st ok">✓</span>' : '<span class="st bad">✗</span>'} <span class="muted small">${r.issues.map(esc).join('; ')}</span></td></tr>`).join('')}</table>`;
  }

  function importPanel(ctx) {
    const pr = ctx.state.propulsion, d = pr.thrustData;
    return `<h3>Imported thrust-vs-airspeed data</h3>
      ${d ? `<p><b>${esc(d.name)}</b> — ${d.points.length} points, ${f(d.points[0][0] * 3.6)}–${f(d.points[d.points.length - 1][0] * 3.6)} km/h, source: ${esc(d.source || 'not stated')}, ${d.installed ? 'installed (k_inst not applied)' : 'uninstalled (× k_inst)'}, imported ${esc(d.date)}.
        <label><input type="checkbox" data-prop="useData" ${pr.useData ? 'checked' : ''}> Use it for thrust available</label> <button class="mini" data-act="thrustdel">Remove</button></p>
        ${pr.useData ? '<p class="muted">Full-throttle thrust now comes from the data; current and power at that thrust are still estimated from the fan + battery model and labelled "model". Outside the data range values are extrapolated and flagged.</p>' : ''}` : '<p class="muted">No data imported: forward-flight thrust is <b>estimated</b> from the Schübeler chart × installation factors, subject to the electrical limits.</p>'}
      <details ${d ? '' : 'open'}><summary>Import CSV (format: docs/DATA-FORMATS.md)</summary>
        <div class="importbox"><label>Name <input id="td_name" value="DS-51-DIA HST test"></label><label>Source <input id="td_source" placeholder="test stand / manufacturer / wind tunnel"></label>
        <label><input type="checkbox" id="td_inst"> Data already includes installation losses</label>
        <textarea id="td_csv" rows="6" placeholder="V_kmh,T_N,P_elec_W,I_A&#10;0,52.1,5480,123&#10;100,41.0,5390,121&#10;300,27.5,5300,118&#10;520,16.0,5200,115"></textarea>
        <button class="btn" data-act="thrustimport">Import</button></div></details>`;
  }

  root.PropulsionView = {
    render(ctx) {
      const v = ctx.res.val;
      const S = sweep(ctx);
      if (!S.ok) return root.Views.notice('The operating map needs:', S.needs);
      const lvl = ctx.level;
      return `<div class="kpis big">
          <span class="kpi" data-var="T_static"><b>Static thrust (installed)</b>${fin(v.T_static) ? f(v.T_static / 9.80665) + ' kgf' : '—'}</span>
          <span class="kpi" data-var="T_V"><b>Thrust at V_tgt</b>${fin(v.T_V) ? f(v.T_V) + ' N' : '—'}</span>
          <span class="kpi ${fin(v.V_max_level) && v.V_max_level >= v.V_tgt ? 'g' : 'r'}" data-var="V_max_level"><b>Sustainable V_max</b>${fin(v.V_max_level) ? f(v.V_max_level * 3.6) + ' km/h' : '✗ none'}</span>
          <span class="kpi" data-var="dV_sag_V"><b>Sag at V_tgt</b>${fin(v.dV_sag_V) ? f(v.dV_sag_V) + ' V' : '—'}</span>
          <span class="kpi" data-var="k_inst"><b>Installation factor</b>${fin(v.k_inst) ? f(v.k_inst) : '—'}</span></div>
        ${operatingMap(ctx, S)}
        <div class="grid2">${electricalChart(ctx, S)}<div>${root.Views.fanCharts(ctx)}</div></div>
        ${checks(ctx)}${segTable(ctx)}${importPanel(ctx)}
        <h3>Propulsion inputs and results</h3><table class="kv">${['FSA', 'A_noz', 'D_rotor', 'Kv', 'eta_Kv', 'P_shaft_max', 'k_inlet', 'k_duct', 'k_leak', 'k_fan', 'k_noz', 'k_inst', 'eta_m', 'eta_esc', 'V_pack_nom', 'R_pack', 'P_batt_max', 'I_lim', 'I_lim_burst', 'RPM_V', 'lam_V', 'eta_p_V', 'P_V', 'P_elec_V', 'I_V', 'V_pack_load', 'V_e', 'MFR', 'A_inlet_rec', 'M_tip'].map(id => root.Views.varRow(ctx, id)).join('')}</table>`;
    },
  };
})(this);
