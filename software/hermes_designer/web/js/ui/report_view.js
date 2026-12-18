/* Variants & comparison (shown on the Trade studies page) and the Reports & export page. Drawing only — numbers from
 * Variants.compare and Report.build. */
(function (root) {
  'use strict';
  const { esc, reg, Plot } = root.Charts;
  const U = root.Units, T = root.TradeCalc, V = root.Variants;
  const fin = x => typeof x === 'number' && isFinite(x);
  const f = (x, s) => (fin(x) ? U.fmt(x, s || 3) : '—');
  const I = (title, body) => ({ title, body });
  const dispV = (d, x) => (d.dim === 'frac' ? x * 100 : U.toDisplay(x, d.dim, d.unit));
  const unitV = d => (d.dim === 'frac' ? '%' : d.unit);

  function variants(ctx, ui) {
    const vs = ctx.state.variants;
    const sel = ui.cmpSel || [];
    const list = vs.map(v => `<tr data-var-id="${esc(v.id)}"><td><input type="checkbox" data-cmp="${esc(v.id)}" ${sel.includes(v.id) ? 'checked' : ''}></td><td><input data-vname value="${esc(v.name)}"></td>
      <td class="small">${esc(v.created.slice(0, 16).replace('T', ' '))}</td><td class="small">model ${esc(v.modelVersion)}${v.modelVersion !== ctx.state.modelVersion ? ' <span class="tag">upgraded on use</span>' : ''}</td>
      <td><input data-vnote value="${esc(v.note)}" placeholder="what differs"></td><td><button class="mini" data-act="vload">Load into working design</button> <button class="mini" data-act="vdel">✕</button></td></tr>`).join('');
    return `<h2>Design variants and comparison</h2>
      <p class="muted">A variant is a named copy of the whole design (inputs, components, configurations, mission, propulsion, planform, structure, requirements evidence, uncertainty). The working design autosaves as before; variants change only when you save or load one. Loading a variant first saves the working design as an automatic variant.</p>
      <div class="toolbar"><button class="btn" data-act="vsave">Save working design as variant…</button>${vs.length ? `<button class="btn" data-act="vcompare">Compare selected with working design (${sel.length})</button>` : ''}</div>
      ${vs.length ? `<table class="kv"><tr><th>Compare</th><th>Name</th><th>Saved</th><th>Model</th><th>Note</th><th></th></tr>${list}</table>` : '<p class="muted">No variants yet.</p>'}
      ${ui.cmpRes ? comparison(ui.cmpRes) : ''}`;
  }

  function comparison(C) {
    const cols = [C.base, ...C.cols];
    const cell = (o, c) => {
      const d = T.outById[o], x = c.val[o], b = C.base.val[o];
      if (!fin(x)) return '<td class="num">—</td>';
      const dv = c === C.base || !fin(b) ? '' : ` <span class="muted small">(${x - b >= 0 ? '+' : ''}${f(dispV(d, x) - dispV(d, b), 3)})</span>`;
      return `<td class="num">${f(dispV(d, x), 4)}${dv}</td>`;
    };
    const rows = C.groups.map(([g, outs]) => `<tr><th colspan="${cols.length + 1}">${esc(g)}</th></tr>` + outs.map(o => { const d = T.outById[o]; return d ? `<tr><td>${esc(d.label)} (${esc(unitV(d))})</td>${cols.map(c => cell(o, c)).join('')}</tr>` : ''; }).join('')).join('');
    const req = `<tr><th colspan="${cols.length + 1}">Requirements</th></tr><tr><td>Overall</td>${cols.map(c => `<td>${root.RequirementsView.badge(c.reqs.overall)} ${c.reqs.count.fail} fail · ${c.reqs.count.unknown} unknown</td>`).join('')}</tr>
      <tr><td>Status changes vs working design</td><td>—</td>${C.reqDiff.map(d => `<td class="small">${d.map(x => `${esc(x.id)}: ${esc(x.from)} → ${esc(x.to)}`).join('<br>') || 'none'}</td>`).join('')}</tr>
      <tr><td>Limiting factor</td>${cols.map(c => `<td class="small">${esc(c.limiting)}</td>`).join('')}</tr>`;
    const changed = `<tr><th colspan="${cols.length + 1}">What is different</th></tr><tr><td>Changed inputs</td><td>—</td>${C.cols.map(c => `<td class="small">${c.diff.inputs.map(k => { const d = root.Model.byId[k.id]; return `${esc(d ? d.sym : k.id)}: ${fin(k.a) && d ? f(U.toDisplay(k.a, d.dim, d.unit), 4) : '—'} → ${fin(k.b) && d ? f(U.toDisplay(k.b, d.dim, d.unit), 4) : '—'} ${d ? esc(d.unit) : ''}`; }).join('<br>') || 'none'}</td>`).join('')}</tr>
      <tr><td>Components</td><td>—</td>${C.cols.map(c => `<td class="small">${c.diff.components.map(esc).join('<br>') || 'none'}</td>`).join('')}</tr>
      <tr><td>Other sections</td><td>—</td>${C.cols.map(c => `<td class="small">${c.diff.sections.map(esc).join(', ') || 'none'}${c.changes.length ? `<br><i>upgrade: ${c.changes.map(esc).join('; ')}</i>` : ''}</td>`).join('')}</tr>`;
    // chart: % change vs working design for key metrics
    const keys = ['V_max_level', 'Vs', 't_endurance', 'E_margin', 'SM', 'm', 'MS_struct', 'I_peak'].filter(o => fin(C.base.val[o]) && C.base.val[o] !== 0);
    let chart = '';
    if (C.cols.length && keys.length) {
      const pc = (c, o) => (fin(c.val[o]) ? (c.val[o] - C.base.val[o]) / Math.abs(C.base.val[o]) * 100 : NaN);
      const all = C.cols.flatMap(c => keys.map(o => pc(c, o))).filter(fin);
      const m = Math.max(5, ...all.map(Math.abs)) * 1.15;
      const p = new Plot({ w: 640, h: 70 + keys.length * 16 * C.cols.length + keys.length * 8, x: [-m, m], y: [0, keys.length], xlabel: 'Change from working design (%)', ylabel: '', title: 'Variant comparison', m: { l: 200 } });
      const shapes = ['circle', 'square', 'diamond'];
      keys.forEach((o, i) => {
        const y0 = keys.length - i - 0.5;
        p.text(-m, y0, T.outById[o].label, { dx: -8, dy: 4, anchor: 'end', cls: 'alabel' });
        C.cols.forEach((c, j) => { const x = pc(c, o); if (!fin(x)) return; const y = y0 + 0.3 - 0.6 * (j + 0.5) / C.cols.length; p.line([[0, y], [x, y]], { color: `hsl(${(j * 110 + 200) % 360} 60% 45%)`, width: 5 }); p.point(x, y, { r: 4, shape: shapes[j % 3], color: `hsl(${(j * 110 + 200) % 360} 60% 45%)`, info: I(`${c.name}: ${T.outById[o].label}`, `<p>${f(x, 3)} % vs working design.</p>`) }); });
      });
      p.vline(0, { color: 'var(--ink)', width: 1 });
      chart = `<div class="chart">${p.render()}<div class="legend">${C.cols.map((c, j) => `<span class="lg"><i style="background:hsl(${(j * 110 + 200) % 360} 60% 45%)"></i>${['●', '■', '◆'][j % 3]} ${esc(c.name)}</span>`).join('')}</div></div>`;
    }
    return `<h3>Comparison</h3><table class="kv"><tr><th>Metric</th>${cols.map(c => `<th>${esc(c.name)}</th>`).join('')}</tr>${rows}${req}${changed}</table>${chart}`;
  }

  function reportPage(ctx, ui) {
    const ev = root.Report.evidence(ctx);
    return `<h2>Design report</h2>
      <p>Exports a self-contained HTML report (open it in a browser and print to PDF if needed) with requirements, geometry, aerodynamics, drag polar, constraint diagram, propulsion, battery/ESC, mission energy, mass statement, packaging, CG envelope, stability and trim, structural checks, performance, the verification matrix, warnings, failures, unknowns, data sources, confidence and limitations.</p>
      <p>Evidence level from the current data: <b>${esc(ev.label)}</b>${ev.why.length ? ` — limited by ${esc(ev.why.slice(0, 4).join('; '))}` : ''}. The report is never labelled "validated".</p>
      <div class="toolbar"><label><input type="checkbox" data-ui="repTrade" ${ui.repTrade !== false ? 'checked' : ''} ${ui.tradeRes ? '' : 'disabled'}> Include the last trade-study result${ui.tradeRes ? ` (${esc(ui.tradeRes.def.name)})` : ' (none run this session)'}</label>
        <label><input type="checkbox" data-ui="repUnc" ${ui.repUnc !== false ? 'checked' : ''} ${ui.uncRes ? '' : 'disabled'}> Include the uncertainty cases${ui.uncRes ? '' : ' (not run this session)'}</label></div>
      <div class="toolbar"><button class="btn" data-act="report">Export design report (HTML)</button><button class="btn" data-act="export">Export project (JSON)</button><button class="btn" data-act="csv">Export all values (CSV)</button></div>
      <p class="muted">Project JSON format: see docs/DATA-FORMATS.md — schema ${ctx.state.schema}, calculation model ${esc(ctx.state.modelVersion)}; derived results are never saved as inputs.</p>`;
  }

  root.ReportView = { render: reportPage, variants };
})(this);
