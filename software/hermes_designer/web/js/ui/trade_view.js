/* Trade studies page: saved study definitions, 1-D sweeps, 2-D feasibility heat maps, tornado ranking, Pareto plots,
 * CSV export and the low/nominal/high uncertainty cases. Drawing only — every point comes from TradeCalc.point
 * (Engine.run + Requirements.evaluate on a copy of the project). */
(function (root) {
  'use strict';
  const { esc, reg, Plot } = root.Charts;
  const U = root.Units, T = root.TradeCalc, UC = root.UncertaintyCalc;
  const fin = x => typeof x === 'number' && isFinite(x);
  const f = (x, s) => (fin(x) ? U.fmt(x, s || 3) : '—');
  const I = (title, body) => ({ title, body });
  const dispV = (d, x) => (d.dim === 'frac' ? x * 100 : U.toDisplay(x, d.dim, d.unit));
  const unitV = d => (d.dim === 'frac' ? '%' : d.unit);
  const OK = { feasible: ['✓', 'var(--g)', 'feasible'], infeasible: ['✗', 'var(--r)', 'infeasible'], unknown: ['?', 'var(--a)', 'unknown'], invalid: ['∅', 'var(--muted)', 'invalid input'] };

  function pointInfo(p, outs) {
    const rows = outs.map(o => { const d = T.outById[o]; return `<tr><td>${esc(d ? d.label : o)}</td><td class="num">${fin(p.val[o]) ? f(dispV(d, p.val[o]), 4) + ' ' + esc(unitV(d)) : '—'}${p.lowFidelity[o] ? ' <span class="tag">low-fidelity</span>' : ''}</td></tr>`; }).join('');
    const vars = p.set.map(a => { const d = T.varById[a.id]; return `${esc(d.label)} = ${f(dispV(d, a.x), 4)} ${esc(unitV(d))}`; }).join('<br>');
    return I(`${OK[p.status][0]} ${OK[p.status][2]}`, `<p>${vars || 'baseline'}</p><table class="kv">${rows}</table>
      ${p.limiting.length ? `<p><b>Limiting:</b> ${p.limiting.map(esc).join('; ')}</p>` : ''}${p.failedSafety.length ? `<p><b>Failed safety requirements:</b> ${p.failedSafety.map(esc).join('; ')}</p>` : ''}
      ${p.invalid.length ? `<p class="bad"><b>Invalid:</b> ${p.invalid.map(esc).join('; ')}</p>` : ''}${p.extrapolated.length ? `<p><b>Extrapolated:</b> ${p.extrapolated.map(esc).join('; ')}</p>` : ''}
      ${p.notes && p.notes.length ? `<p class="muted">${p.notes.map(esc).join(' ')}</p>` : ''}<p class="muted">Requirements overall: ${esc(p.reqOverall)} (${p.reqCount.fail} fail, ${p.reqCount.unknown} unknown). Conflicts: ${p.conflicts}.</p>`);
  }

  function editor(ctx, ui) {
    const defs = ctx.state.trades.defs, d = defs.find(k => k.id === ui.tradeSel) || defs[0];
    const vOpts = sel => T.VARIABLES.map(k => `<option value="${k.id}" ${k.id === sel ? 'selected' : ''}>${esc(k.label)}</option>`).join('');
    const oOpts = sel => T.OUTPUTS.map(k => `<option value="${k.id}" ${k.id === sel ? 'selected' : ''}>${esc(k.label)}</option>`).join('');
    const top = `<div class="toolbar"><label>Study <select data-ui="tradeSel">${defs.map(k => `<option value="${esc(k.id)}" ${d && k.id === d.id ? 'selected' : ''}>${esc(k.name)}</option>`).join('')}</select></label>
      <button class="btn" data-act="tdnew">New study</button>${d ? '<button class="btn" data-act="tddup">Duplicate</button><button class="btn ghost" data-act="tddel">Delete</button>' : ''}
      <span class="muted">Definitions are saved with the project; results are recalculated on demand and never saved as inputs.</span></div>`;
    if (!d) return top;
    const nVars = d.type === 'sweep' ? 1 : d.type === 'map' ? 2 : d.vars.length;
    const vrows = d.vars.slice(0, nVars).map((k, i) => { const vd = T.varById[k.id]; return `<tr data-tv="${i}"><td><select data-tvf="id">${vOpts(k.id)}</select></td>
      <td><input class="n small" data-tvf="min" value="${f(dispV(vd, k.min), 5)}"></td><td><input class="n small" data-tvf="max" value="${f(dispV(vd, k.max), 5)}"></td><td>${esc(unitV(vd))}</td>
      <td>${d.type === 'tornado' ? '—' : `<input class="n small" data-tvf="n" value="${k.n}">`}</td><td>${d.type === 'tornado' && d.vars.length > 1 ? '<button class="mini" data-act="tvdel">✕</button>' : ''}</td></tr>`; }).join('');
    const crows = d.constraints.map((c, i) => { const od = T.outById[c.out]; return `<tr data-tc="${i}"><td><select data-tcf="out">${oOpts(c.out)}</select></td><td><select data-tcf="op"><option ${c.op === '<=' ? 'selected' : ''}>&lt;=</option><option ${c.op === '>=' ? 'selected' : ''}>&gt;=</option></select></td>
      <td><input class="n small" data-tcf="value" value="${f(dispV(od, c.value), 5)}"> ${esc(unitV(od))}</td><td><button class="mini" data-act="tcdel">✕</button></td></tr>`; }).join('');
    const outs = T.OUTPUTS.map(o => `<label class="chk"><input type="checkbox" data-tout="${o.id}" ${d.outputs.includes(o.id) ? 'checked' : ''}>${esc(o.label)}</label>`).join('');
    const obj = [0, 1].map(i => { const o = d.objectives[i] || { out: 'V_max_level', sense: 'max' }; return `<label>Objective ${i + 1} <select data-tobj="${i}" data-tobjf="sense"><option value="max" ${o.sense === 'max' ? 'selected' : ''}>maximise</option><option value="min" ${o.sense === 'min' ? 'selected' : ''}>minimise</option></select> <select data-tobj="${i}" data-tobjf="out">${oOpts(o.out)}</select></label>`; }).join(' ');
    const n = T.plan(d).length;
    return top + `<div data-td="${esc(d.id)}"><div class="toolbar"><label>Name <input data-tdf="name" value="${esc(d.name)}"></label>
      <label>Type <select data-tdf="type"><option value="sweep" ${d.type === 'sweep' ? 'selected' : ''}>1-variable sweep</option><option value="map" ${d.type === 'map' ? 'selected' : ''}>2-variable heat map</option><option value="tornado" ${d.type === 'tornado' ? 'selected' : ''}>Tornado (low/high per variable)</option></select></label>
      ${d.type === 'tornado' ? '<button class="btn" data-act="tvadd">Add variable</button>' : ''}</div>
      <table class="kv"><tr><th>Variable</th><th>${d.type === 'tornado' ? 'Low' : 'From'}</th><th>${d.type === 'tornado' ? 'High' : 'To'}</th><th>Unit</th><th>Points</th><th></th></tr>${vrows}</table>
      <details open><summary>Outputs (${d.outputs.length})</summary><div class="chkgrid">${outs}</div></details>
      <h4>Hard constraints <button class="mini" data-act="tcadd">+ add</button></h4><table class="kv">${crows || '<tr><td class="muted">None — every valid point is feasible.</td></tr>'}</table>
      <div class="toolbar">${obj}</div>
      <div class="toolbar"><button class="btn" data-act="tdrun">Run study (${n} design points)</button>${ui.tradeRes && ui.tradeRes.def.id === d.id ? '<button class="btn" data-act="tdcsv">Export CSV</button>' : ''}<span id="tdprog" class="muted"></span></div></div>`;
  }

  function sweepCharts(R) {
    const d = R.def, vd = T.varById[d.vars[0].id], xs = R.points.map(p => dispV(vd, p.set[0].x));
    return d.outputs.map(o => {
      const od = T.outById[o]; if (!od) return '';
      const ys = R.points.map(p => (fin(p.val[o]) ? dispV(od, p.val[o]) : NaN));
      const good = ys.filter(fin); if (!good.length) return `<p class="muted">${esc(od.label)}: not computable at any point.</p>`;
      const cons = d.constraints.filter(c => c.out === o).map(c => ({ c, y: dispV(od, c.value) }));
      const all = good.concat(cons.map(k => k.y)).concat(fin(R.baseline.val[o]) ? [dispV(od, R.baseline.val[o])] : []);
      let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo) * 0.1 || Math.abs(hi) * 0.1 || 1; lo -= pad; hi += pad;
      const p = new Plot({ w: 380, h: 240, x: [Math.min(...xs), Math.max(...xs)], y: [lo, hi], xlabel: `${vd.label} (${unitV(vd)})`, ylabel: `${unitV(od)}`, title: od.label });
      for (const k of cons) {
        const bad = k.c.op === '<=' ? [[p.x[0], k.y], [p.x[1], k.y], [p.x[1], hi], [p.x[0], hi]] : [[p.x[0], lo], [p.x[1], lo], [p.x[1], k.y], [p.x[0], k.y]];
        p.area(bad, { fill: 'var(--r)', opacity: 0.08, info: I('Constraint violated here', `<p>${esc(od.label)} ${k.c.op} ${f(k.y, 4)} ${esc(unitV(od))}</p>`) });
        p.hline(k.y, { color: 'var(--r)', dash: '6 3', info: I('Constraint', `<p>${esc(od.label)} ${k.c.op} ${f(k.y, 4)} ${esc(unitV(od))}</p>`) });
      }
      p.line(xs.map((x, i) => [x, ys[i]]), { color: 'var(--c-speed)' });
      R.points.forEach((pt, i) => { if (!fin(ys[i])) return; const s = OK[pt.status]; p.point(xs[i], ys[i], { r: 4, shape: pt.status === 'feasible' ? 'circle' : pt.status === 'infeasible' ? 'square' : 'diamond', color: pt.extrapolated.length ? 'var(--muted)' : s[1], info: pointInfo(pt, R.outs) }); });
      const bx = R.def.vars[0] && T.varById[R.def.vars[0].id].base(root.__tradeBase || {}, root.__tradeState);
      if (fin(bx)) p.vline(dispV(vd, bx), { color: 'var(--muted)', dash: '2 3', info: I('Baseline', '<p>Current design value.</p>') });
      return `<div class="chart">${p.render()}</div>`;
    }).join('');
  }

  function heatMap(R, ui) {
    const d = R.def, a = T.varById[d.vars[0].id], b = T.varById[d.vars[1].id];
    const out = d.outputs.includes(ui.mapOut) ? ui.mapOut : d.outputs[0], od = T.outById[out];
    const nx = d.vars[0].n, ny = d.vars[1].n, W = 640, H = 380, ml = 70, mb = 50, mt = 26, mr = 20;
    const cw = (W - ml - mr) / nx, ch = (H - mt - mb) / ny;
    const vals = R.points.map(p => p.val[out]).filter(fin), lo = Math.min(...vals), hi = Math.max(...vals);
    let g = '';
    R.points.forEach((p, k) => {
      const i = k % nx, j = Math.floor(k / nx), x = ml + i * cw, y = H - mb - (j + 1) * ch;
      const t = fin(p.val[out]) && hi > lo ? (p.val[out] - lo) / (hi - lo) : 0.5;
      const s = OK[p.status];
      const fill = fin(p.val[out]) ? `hsl(${210 - 170 * t} 60% ${p.status === 'feasible' ? 48 : 30}%)` : 'var(--grid)';
      g += `<g data-info="${reg(pointInfo(p, R.outs))}" class="cell"><rect x="${x}" y="${y}" width="${cw + 0.5}" height="${ch + 0.5}" fill="${fill}" ${p.status !== 'feasible' ? 'fill-opacity="0.55"' : ''}/>
        ${p.status !== 'feasible' ? `<rect x="${x + 1}" y="${y + 1}" width="${cw - 2}" height="${ch - 2}" fill="url(#hatchInf)"/>` : ''}<text x="${x + cw / 2}" y="${y + ch / 2 + 4}" text-anchor="middle" class="cellsym">${s[0]}${p.extrapolated.length ? '△' : ''}</text></g>`;
    });
    for (let i = 0; i < nx; i += Math.max(1, Math.round(nx / 6))) g += `<text x="${ml + (i + 0.5) * cw}" y="${H - mb + 16}" text-anchor="middle" class="tick">${f(dispV(a, R.points[i].set[0].x), 3)}</text>`;
    for (let j = 0; j < ny; j += Math.max(1, Math.round(ny / 6))) g += `<text x="${ml - 6}" y="${H - mb - (j + 0.5) * ch + 4}" text-anchor="end" class="tick">${f(dispV(b, R.points[j * nx].set[1].x), 3)}</text>`;
    g += `<text x="${(ml + W - mr) / 2}" y="${H - 10}" text-anchor="middle" class="alabel">${esc(a.label)} (${esc(unitV(a))})</text><text transform="translate(16 ${(mt + H - mb) / 2}) rotate(-90)" text-anchor="middle" class="alabel">${esc(b.label)} (${esc(unitV(b))})</text>
      <text x="${ml}" y="18" class="ptitle">${esc(od.label)} (${esc(unitV(od))}): blue ${f(dispV(od, lo))} → red ${f(dispV(od, hi))}</text>`;
    return `<div class="toolbar"><label>Colour by <select data-ui="mapOut">${d.outputs.map(o => `<option value="${o}" ${o === out ? 'selected' : ''}>${esc(T.outById[o].label)}</option>`).join('')}</select></label></div>
      <div class="chart"><svg viewBox="0 0 ${W} ${H}" class="plot trimmap"><defs><pattern id="hatchInf" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#000" stroke-opacity="0.35" stroke-width="2"/></pattern></defs>${g}</svg><div class="legend"><span class="lg">✓ feasible</span><span class="lg">✗ infeasible (hatched, darker)</span><span class="lg">? unknown</span><span class="lg">∅ invalid input</span><span class="lg">△ extrapolated</span><span class="lg">Click a cell for values and the limiting requirement</span></div></div>`;
  }

  function tornadoChart(R, ui) {
    const d = R.def, out = d.outputs.includes(ui.torOut) ? ui.torOut : d.outputs[0], od = T.outById[out];
    const rows = T.tornado(d, R.points, R.baseline, out);
    const ext = rows.flatMap(r => [r.dl, r.dh]).filter(fin).map(x => Math.abs(dispV(od, x) - dispV(od, 0)));
    const m = Math.max(1e-12, ...ext) * 1.15;
    const p = new Plot({ w: 640, h: 60 + 34 * rows.length, x: [-m, m], y: [0, rows.length], xlabel: `Change in ${od.label} from baseline (${unitV(od)})`, ylabel: '', title: `Sensitivity ranking — ${od.label}`, m: { l: 230 } });
    rows.forEach((r, i) => {
      const y = rows.length - i - 0.5;
      const bar = (dx, lab, col, x) => { if (!fin(dx)) return; const X = dispV(od, dx) - dispV(od, 0); p.area([[0, y - 0.3], [X, y - 0.3], [X, y + 0.3], [0, y + 0.3]], { fill: col, opacity: 0.8, info: I(`${r.label} at ${lab}`, `<p>${esc(r.label)} = ${f(dispV(T.varById[r.id], x), 4)} ${esc(unitV(T.varById[r.id]))} → Δ = ${f(X, 4)} ${esc(unitV(od))}</p>${r.flags.length ? `<p class="bad">${r.flags.map(esc).join('; ')}</p>` : ''}`) }); p.text(X, y, lab === 'low' ? '▼ low' : '▲ high', { dx: X >= 0 ? 4 : -4, dy: 4, anchor: X >= 0 ? 'start' : 'end' }); };
      bar(r.dl, 'low', 'var(--c-launch)', r.min); bar(r.dh, 'high', 'var(--c-speed)', r.max);
      p.text(-m, y, `${i + 1}. ${r.label}`, { dx: -8, dy: 4, anchor: 'end', cls: 'alabel' });
    });
    p.vline(0, { color: 'var(--ink)', width: 1 });
    return `<div class="toolbar"><label>Output <select data-ui="torOut">${d.outputs.map(o => `<option value="${o}" ${o === out ? 'selected' : ''}>${esc(T.outById[o].label)}</option>`).join('')}</select></label></div><div class="chart">${p.render()}</div>`;
  }

  function paretoChart(R) {
    const [A, B] = R.def.objectives;
    if (!A || !B) return '';
    const ad = T.outById[A.out], bd = T.outById[B.out];
    const pts = R.points.filter(p => fin(p.val[A.out]) && fin(p.val[B.out]));
    if (pts.length < 2) return '';
    const front = T.pareto(R.points, A, B).sort((p, q) => p.val[A.out] - q.val[A.out]);
    const xs = pts.map(p => dispV(ad, p.val[A.out])), ys = pts.map(p => dispV(bd, p.val[B.out]));
    const px = (Math.max(...xs) - Math.min(...xs)) * 0.08 || 1, py = (Math.max(...ys) - Math.min(...ys)) * 0.08 || 1;
    const p = new Plot({ w: 520, h: 320, x: [Math.min(...xs) - px, Math.max(...xs) + px], y: [Math.min(...ys) - py, Math.max(...ys) + py], xlabel: `${ad.label} (${unitV(ad)}) — ${A.sense}imise`, ylabel: `${bd.label} (${unitV(bd)})`, title: `Pareto: ${A.sense}imise ${ad.label} vs ${B.sense}imise ${bd.label}` });
    pts.forEach((pt, i) => p.point(xs[i], ys[i], { r: 3.5, shape: pt.status === 'feasible' ? 'circle' : 'square', color: pt.status === 'feasible' ? 'var(--c-speed)' : 'var(--muted)', info: pointInfo(pt, R.outs) }));
    if (front.length) { p.line(front.map(q => [dispV(ad, q.val[A.out]), dispV(bd, q.val[B.out])]), { color: 'var(--c-design)', width: 2.5, info: I('Pareto front', `<p>${front.length} non-dominated feasible designs.</p>`) }); front.forEach(q => p.point(dispV(ad, q.val[A.out]), dispV(bd, q.val[B.out]), { r: 5, shape: 'diamond', color: 'var(--c-design)', info: pointInfo(q, R.outs) })); }
    return `<div class="chart">${p.render()}<div class="legend"><span class="lg">● feasible</span><span class="lg">■ infeasible / unknown</span><span class="lg">◆ Pareto-optimal (feasible, non-dominated)</span></div></div>${front.length ? '' : '<p class="muted">No feasible points: no Pareto front.</p>'}`;
  }

  function results(ctx, ui) {
    const R = ui.tradeRes;
    if (!R) return '';
    root.__tradeBase = ctx.res.val; root.__tradeState = ctx.state;
    const c = { feasible: 0, infeasible: 0, unknown: 0, invalid: 0 };
    R.points.forEach(p => { c[p.status]++; });
    const lim = {};
    R.points.forEach(p => p.limiting.forEach(l => { lim[l] = (lim[l] || 0) + 1; }));
    const limTxt = Object.entries(lim).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${esc(k)} (${n})`).join('; ');
    const charts = R.def.type === 'sweep' ? `<div class="cols">${sweepCharts(R)}</div>` : R.def.type === 'map' ? heatMap(R, ui) : tornadoChart(R, ui);
    return `<h3>Results — ${esc(R.def.name)} <span class="muted">(${R.points.length} points, ${R.ms} ms)</span></h3>
      <p>✓ ${c.feasible} feasible · ✗ ${c.infeasible} infeasible · ? ${c.unknown} unknown · ∅ ${c.invalid} invalid. ${limTxt ? `<b>Limiting requirements:</b> ${limTxt}.` : ''}</p>
      ${R.points.some(p => p.extrapolated.length) ? '<p class="muted">△ / grey markers: outside a model-validity range — treat as extrapolated.</p>' : ''}
      ${R.points.some(p => p.notes && p.notes.length) ? `<p class="muted">${esc(R.points.find(p => p.notes.length).notes[0])}</p>` : ''}
      ${charts}${R.def.type !== 'tornado' ? paretoChart(R) : ''}`;
  }

  function uncertainty(ctx, ui) {
    const items = ctx.state.uncertainty.items || UC.defaults();
    const v = ctx.res.val;
    const rows = items.map((it, i) => {
      const b = UC.bounds(it, ctx.state, v), d = T.varById[it.var];
      const sc = it.mode === 'rel' ? 100 : it.mode === 'mac' ? 100 : (d ? (d.dim === 'frac' ? 100 : U.toDisplay(1, d.dim, d.unit)) : 1);
      const un = it.mode === 'rel' ? '%' : it.mode === 'mac' ? '% MAC' : d ? unitV(d) : '';
      return `<tr data-ui-unc="${i}"><td><input type="checkbox" data-uncf="on" ${it.on ? 'checked' : ''}></td><td>${esc(d ? d.label : it.var)}</td><td>${esc(UC.KINDS[it.kind])}</td>
        <td><input class="n small" data-uncf="low" value="${f(it.low * sc, 4)}"> / <input class="n small" data-uncf="high" value="${f(it.high * sc, 4)}"> ${esc(un)}</td>
        <td class="num">${b && d ? `${f(dispV(d, b.low), 4)} … ${f(dispV(d, b.nominal), 4)} … ${f(dispV(d, b.high), 4)} ${esc(unitV(d))}` : '—'}</td><td class="small">${esc(b ? b.basis : it.basis)}</td></tr>`;
    }).join('');
    const U2 = ui.uncRes;
    const res = U2 ? `<h4>Combined bounding cases (every variable at the bound that worsens / improves that output)</h4>
      <table class="kv"><tr><th>Output</th><th>Pessimistic</th><th>Nominal</th><th>Optimistic</th><th>Requirements in pessimistic case</th></tr>${U2.combined.map(c => { const od = T.outById[c.out]; const s = x => (fin(x) ? f(dispV(od, x), 4) : '—'); return `<tr><td>${esc(c.label)} (${esc(unitV(od))})</td><td class="num">${s(c.pessimistic)}</td><td class="num">${s(c.nominal)}</td><td class="num">${s(c.optimistic)}</td><td>${c.pessimisticReq ? root.RequirementsView.badge(c.pessimisticReq) : '—'}</td></tr>`; }).join('')}</table>
      <h4>One at a time</h4><table class="kv"><tr><th>Variable</th>${U2.outs.map(o => `<th>${esc(T.outById[o].label)} low / high</th>`).join('')}</tr>${U2.oat.map(r => `<tr><td>${esc(T.varById[r.item.var].label)}</td>${U2.outs.map(o => { const od = T.outById[o]; const s = x => (fin(x) ? f(dispV(od, x), 3) : '—'); return `<td class="num">${s(r.lo.val[o])} / ${s(r.hi.val[o])}</td>`; }).join('')}</tr>`).join('')}</table>
      ${U2.skipped.length ? `<p class="muted">Skipped: ${U2.skipped.map(esc).join('; ')}</p>` : ''}` : '';
    const m = U2 ? U2.margins : null;
    return `<h2>Uncertainty cases (low / nominal / high)</h2>
      <p class="muted">Deterministic bounding cases — not a probability or confidence level. Bounds come from an input's own uncertainty field when set, otherwise from this table (defaults are assumptions). Measurement, model and estimate uncertainty are listed separately and never merged into one percentage.</p>
      <table class="kv"><tr><th>On</th><th>Variable</th><th>Kind</th><th>Low / high offset</th><th>Low … nominal … high</th><th>Basis</th></tr>${rows}</table>
      <div class="toolbar"><button class="btn" data-act="uncrun">Run uncertainty cases</button><button class="btn ghost" data-act="uncreset">Reset table to defaults</button></div>${res}
      ${m ? `<h4>Margins, safety factor and reserves (kept separate)</h4><table class="kv"><tr><td>Design margins</td><td>${m.designMargins.map(k => `${esc(k.id)} = ${f(k.value, 3)}`).join('; ') || '—'}</td></tr>
        <tr><td>Structural safety factor</td><td>FS_ult = ${f(m.safetyFactor)} (applied to limit loads only)</td></tr><tr><td>Operational reserves</td><td>${m.reserves.map(k => `${esc(k.what)} ${fin(k.value) ? f(k.value * 100) + ' %' : '—'}`).join('; ')}</td></tr>
        <tr><td>Measurement uncertainty</td><td>${items.filter(k => k.kind === 'measurement' && k.on).map(k => esc(k.var)).join(', ') || '—'}</td></tr><tr><td>Model uncertainty</td><td>${items.filter(k => k.kind === 'model' && k.on).map(k => esc(k.var)).join(', ') || '—'}</td></tr></table>` : ''}`;
  }

  function render(ctx, ui) {
    return `<div class="notice">Every point is a full re-solve of a copy of this project (same equations, requirement checks and model-validity flags as the rest of the app). The baseline design is never changed by a study.</div>`
      + editor(ctx, ui) + results(ctx, ui) + uncertainty(ctx, ui);
  }

  root.TradeView = { render };
})(this);
