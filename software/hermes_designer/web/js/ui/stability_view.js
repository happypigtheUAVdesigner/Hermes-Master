/* Stability & trim page: neutral-point source, derivatives, speed × CG trim map, named-condition checks.
 * Drawing only — all numbers from Engine.run and TrimCalc. */
(function (root) {
  'use strict';
  const { esc, reg } = root.Charts;
  const U = root.Units, T = root.TrimCalc, Prov = root.Provenance;
  const fin = x => typeof x === 'number' && isFinite(x);
  const f = (x, s) => U.fmt(x, s || 3);
  const deg = x => (fin(x) ? f(x / U.DEG, 3) + '°' : '—');
  const I = (title, body) => ({ title, body });
  const SOURCES = [['lowOrder', 'Low-order analytical estimate (wing AC)'], ['user', 'User-entered value'], ['avl', 'Imported AVL result'], ['xflr5', 'Imported XFLR5 result'], ['other', 'Other imported aerodynamic analysis'], ['test', 'Test-derived value']];

  function npPanel(ctx, ui) {
    const st = ctx.state, v = ctx.res.val, src = (st.stability && st.stability.npSource) || 'lowOrder';
    const rec = st.inputs.x_np;
    const cf = ctx.conf.x_np;
    const mm = x => (fin(x) ? f(x * 1000, 4) : '');
    const current = src === 'lowOrder'
      ? `<div class="fidwarn">⚠ Low-order estimate: neutral point = wing aerodynamic centre at h_ac·MAC (${mm(v.x_np)} mm). Ignores centre-body lift, twist and inlets. Treat trim and CG limits as preliminary until replaced by an AVL/XFLR5 or test value.</div>`
      : `<p>Neutral point <b>${mm(v.x_np)} mm</b> from ${esc(rec ? rec.source : '')} — status <b>${esc(rec ? Prov.status(rec.status).label : '?')}</b>. ${cf && cf.rank !== null ? '' : ''}</p>`;
    return `<h3>Neutral point and derivatives</h3>
      <div class="toolbar"><label>Source <select data-np="source">${SOURCES.map(([k, l]) => `<option value="${k}" ${k === src ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
      ${src !== 'lowOrder' ? `<label>x_np <input class="n" data-np="x_np" value="${mm(rec ? rec.value : v.x_np)}"> mm from nose</label>` : ''}</div>
      ${current}
      ${src === 'avl' || src === 'xflr5' || src === 'other' ? `<details ${ui.npImportOpen ? 'open' : ''}><summary>Import ${src === 'xflr5' ? 'XFLR5' : 'AVL'} stability output</summary><div class="importbox">
        <label>File origin station (x of the file's origin from our nose datum) <input id="np_off" value="${ui.npOff || '0'}"> mm</label>
        <label>File length unit <select id="np_scale"><option value="1">m</option><option value="0.001">mm</option></select></label>
        <label>Elevon control id (AVL) <input id="np_ctl" value="d01"></label>
        <textarea id="np_txt" rows="6" placeholder="Paste AVL ST output (Xnp = …, CLa = …, CLd01 = …) or the XFLR5 stability log (Neutral Point position = …)"></textarea>
        <button class="btn" data-act="npimport">Import</button></div></details>` : ''}
      <table class="kv">${['x_np', 'x_ac', 'h_ac', 'SM', 'SM_tgt', 'SM_min', 'Cm0_w', 'CLa', 'CL_de', 'x_e', 'Cm_de', 'Cm_alpha', 'x_cg_fwd', 'SM_fwd', 'x_cg_aft', 'delta_up', 'delta_down', 'f_trim_reserve'].map(id => root.Views.varRow(ctx, id)).join('')}</table>
      <p class="muted"><b>Sign convention.</b> x aft from the nose datum. SM = (x_np − x_cg)/MAC, positive = stable. Elevon δ positive = trailing edge down (nose-down); Cm positive = nose up; Cm_δ &lt; 0. Trim: δ = (SM·CL − Cm₀)/Cm_δ. Forward CG limit: most forward CG at which full up-elevon trims CL_max (elevon arm measured from that CG). Aft limit: SM_min with the selected neutral-point source.</p>`;
  }

  function trimMap(ctx, ui) {
    const v = ctx.res.val;
    const m = fin(ui.trimMass) ? ui.trimMass : v.m;
    const M = T.map(v, { m, nV: 28, nX: 20 });
    const W = 760, H = 420, ml = 70, mr = 20, mt = 30, mb = 50;
    const cw = (W - ml - mr) / M.Vs.length, ch = (H - mt - mb) / M.Xs.length;
    const pct = x => fin(v.x_LE_MAC) && fin(v.MAC) ? (x - v.x_LE_MAC) / v.MAC * 100 : NaN;
    let g = '';
    M.cells.forEach((row, j) => row.forEach((c, i) => {
      const K = T.CLASSES[c.cls];
      const x = ml + i * cw, y = H - mb - (j + 1) * ch;
      const body = c.cls === 'unknown' ? `<p>Missing: ${c.missing.map(esc).join(', ')}.</p>` : `<table class="kv">
        <tr><td>Speed</td><td class="num">${f(c.p.V * 3.6)} km/h</td></tr><tr><td>CG</td><td class="num">${f(M.Xs[j] * 1000, 4)} mm (${f(pct(M.Xs[j]))} % MAC)</td></tr>
        <tr><td>Static margin</td><td class="num">${f(c.SM * 100)} %</td></tr><tr><td>Required CL</td><td class="num">${f(c.CL)}</td></tr>
        <tr><td>Required elevon pitching moment (SM·CL − Cm₀)</td><td class="num">${f(c.CmReq, 3)}</td></tr><tr><td>Elevon deflection</td><td class="num">${deg(c.delta)} ${c.delta < 0 ? '(TE up)' : '(TE down)'}</td></tr>
        <tr><td>Remaining nose-up / nose-down</td><td class="num">${deg(c.remUp)} / ${deg(c.remDown)}</td></tr><tr><td>Trim-drag penalty</td><td class="num">${f(c.Dtrim)} N (${fin(c.DtrimPct) ? f(c.DtrimPct * 100) : '—'} % of drag)</td></tr>
        <tr><td>Limiting condition</td><td class="num">${esc(c.limiting || '—')}</td></tr></table>
        <p class="muted">Model: neutral point from ${esc((ctx.state.stability && ctx.state.stability.npSource) || 'low-order estimate')}; Cm₀ ${ctx.conf.Cm0_w && ctx.conf.Cm0_w.lowFidelity.length ? 'from the empirical Panknin relation (low confidence)' : 'as entered/imported'}. Confidence: ${ctx.conf.Cm_de && ctx.conf.Cm_de.rank !== null ? esc(Prov.rankLabel(Math.min(ctx.conf.Cm_de.rank, ctx.conf.x_np ? (ctx.conf.x_np.rank === null ? 7 : ctx.conf.x_np.rank) : 0))) : 'unknown'}.</p>`;
      g += `<g data-info="${reg(I(`${K.sym} ${K.label}`, body))}" class="cell"><rect x="${x}" y="${y}" width="${cw + 0.5}" height="${ch + 0.5}" fill="${K.color}" fill-opacity="0.78"/><text x="${x + cw / 2}" y="${y + ch / 2 + 4}" text-anchor="middle" class="cellsym">${K.sym}</text></g>`;
    }));
    const X = V => ml + (V - M.Vs[0]) / (M.Vs[M.Vs.length - 1] - M.Vs[0]) * (W - ml - mr - cw) + cw / 2;
    const Y = x => H - mb - ((x - M.Xs[0]) / (M.Xs[M.Xs.length - 1] - M.Xs[0]) * (H - mt - mb - ch) + ch / 2);
    const hl = (x, cls, label, info) => fin(x) && x >= M.Xs[0] && x <= M.Xs[M.Xs.length - 1] ? `<line x1="${ml}" x2="${W - mr}" y1="${Y(x)}" y2="${Y(x)}" class="${cls}" data-info="${reg(info)}"/><text x="${W - mr - 4}" y="${Y(x) - 3}" text-anchor="end" class="maplabel">${label}</text>` : '';
    const vl = (V, label) => fin(V) && V >= M.Vs[0] && V <= M.Vs[M.Vs.length - 1] ? `<line x1="${X(V)}" x2="${X(V)}" y1="${mt}" y2="${H - mb}" class="mapv"/><text x="${X(V) + 3}" y="${mt + 10}" class="maplabel">${label}</text>` : '';
    g += hl(v.x_cg, 'mapcg', 'current CG', I('Current CG', `<p>${f(v.x_cg * 1000, 4)} mm.</p>`));
    g += hl(v.x_cg_fwd, 'maplim', 'fwd limit', I('Forward CG limit', `<p>${f(v.x_cg_fwd * 1000, 4)} mm: control authority at CL_max.</p>`));
    g += hl(v.x_cg_aft, 'maplim', 'aft limit', I('Aft CG limit', `<p>${f(v.x_cg_aft * 1000, 4)} mm: SM_min ${f(v.SM_min * 100)} %.</p>`));
    g += hl(v.x_np, 'mapnp', 'NP', I('Neutral point', `<p>${f(v.x_np * 1000, 4)} mm.</p>`));
    if (fin(v.x_env_fwd) && fin(v.x_env_aft)) g += `<rect x="${ml}" y="${Y(v.x_env_aft)}" width="${W - ml - mr}" height="${Math.max(1, Y(v.x_env_fwd) - Y(v.x_env_aft))}" class="mapenv" data-info="${reg(I('Loading envelope CG range', `<p>${f(v.x_env_fwd * 1000, 4)}–${f(v.x_env_aft * 1000, 4)} mm across all configurations.</p>`))}"/>`;
    g += vl(v.Vs, 'V_s') + vl(v.V_tgt, 'V_tgt') + vl(v.V_D, 'V_D');
    // axes
    for (let i = 0; i < M.Vs.length; i += 4) g += `<text x="${X(M.Vs[i])}" y="${H - mb + 16}" text-anchor="middle" class="tick">${f(M.Vs[i] * 3.6, 3)}</text>`;
    for (let j = 0; j < M.Xs.length; j += 3) g += `<text x="${ml - 6}" y="${Y(M.Xs[j]) + 4}" text-anchor="end" class="tick">${f(pct(M.Xs[j]), 3)}</text>`;
    g += `<text x="${(ml + W - mr) / 2}" y="${H - 10}" text-anchor="middle" class="alabel">Airspeed (km/h)</text><text transform="translate(16 ${(mt + H - mb) / 2}) rotate(-90)" text-anchor="middle" class="alabel">CG position (% MAC)</text>
      <text x="${ml}" y="18" class="ptitle">Speed × CG trim map at ${f(m, 3)} kg — click any cell</text>`;
    const counts = Object.entries(M.counts).map(([k, n]) => `<span class="lg"><i style="background:${T.CLASSES[k].color}"></i>${T.CLASSES[k].sym} ${esc(T.CLASSES[k].label)} (${n})</span>`).join('');
    return `<h3>Speed × CG trim map</h3><div class="toolbar"><label>Mass for the map <input class="n small" data-ui-num="trimMass" value="${f(m, 4)}"> kg</label><span class="muted">default: analysis mass (${f(v.m, 4)} kg)</span></div>
      <div class="chart"><svg viewBox="0 0 ${W} ${H}" class="plot trimmap">${g}</svg><div class="legend">${counts}</div></div>`;
  }

  function conditions(ctx) {
    const rows = ctx.trim || [];
    const st = s => s === 'pass' ? '<span class="st ok">✓ pass</span>' : s === 'warning' ? '<span class="st unk">! warning</span>' : s === 'fail' ? '<span class="st bad">✗ fail</span>' : s === 'na' ? '<span class="muted">n/a</span>' : '<span class="st unk">? unknown</span>';
    return `<h3>Operational trim and authority checks</h3>
      <table class="kv"><tr><th>Condition</th><th>V km/h</th><th>n</th><th>Loading CG</th><th>Class</th><th>δ trim</th><th>Left up / down</th><th>SM</th><th>Trim drag</th><th>Status</th></tr>
      ${rows.map(r => r.results && r.results.length ? r.results.map((x, i) => `<tr>${i === 0 ? `<td rowspan="${r.results.length}">${esc(r.name)}<br><span class="muted small">${esc(r.note)}</span></td><td rowspan="${r.results.length}" class="num">${fin(r.V) ? f(r.V * 3.6) : '—'}</td><td rowspan="${r.results.length}" class="num">${f(r.n, 3)}</td>` : ''}
        <td>${esc(x.cg.tag)} (${f(x.cg.x * 1000, 4)} mm)</td><td>${T.CLASSES[x.cls].sym} ${esc(T.CLASSES[x.cls].label)}${x.limiting ? `<br><span class="muted small">${esc(x.limiting)}</span>` : ''}</td>
        <td class="num">${deg(x.delta)}</td><td class="num">${deg(x.remUp)} / ${deg(x.remDown)}</td><td class="num">${fin(x.SM) ? f(x.SM * 100) + ' %' : '—'}</td><td class="num">${fin(x.Dtrim) ? f(x.Dtrim) + ' N' : '—'}</td>
        ${i === 0 ? `<td rowspan="${r.results.length}">${st(r.status)}</td>` : ''}</tr>`).join('')
        : `<tr><td>${esc(r.name)}</td><td colspan="8" class="muted">${esc(r.na || 'Needs a speed and a CG (layout or target).')}</td><td>${st(r.status)}</td></tr>`).join('')}</table>
      <p class="muted">Each condition is checked at the forward-most and aft-most CG of the generated loading configurations (or the current/target CG when configurations are unavailable). Dive recovery uses V_D with a limit-load pull-up. Low-order, preliminary model: not a substitute for AVL/CFD or flight test.</p>`;
  }

  root.StabilityView = { render(ctx, ui) { return npPanel(ctx, ui) + trimMap(ctx, ui) + conditions(ctx); } };
})(this);
