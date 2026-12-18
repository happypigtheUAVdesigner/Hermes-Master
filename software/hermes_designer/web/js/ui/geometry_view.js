/* Geometry page: multi-panel planform editor, top view with datum/MAC/CG/NP/components, per-station Reynolds and
 * section data, Schrenk span loading, and the airfoil/polar library. Drawing only — numbers come from Planform,
 * Airfoils and SectionCalc via Engine.run. */
(function (root) {
  'use strict';
  const { esc, reg, Plot } = root.Charts;
  const U = root.Units, P = root.Planform, AF = root.Airfoils, SC = root.SectionCalc, Prov = root.Provenance;
  const fin = x => typeof x === 'number' && isFinite(x);
  const f = (x, s) => (fin(x) ? U.fmt(x, s || 3) : '—');
  const mm = x => (fin(x) ? U.fmt(x * 1000, 4) : '—');
  const deg = x => (fin(x) ? U.fmt(x / U.DEG, 3) + '°' : '—');
  const I = (title, body) => ({ title, body });
  const reS = x => (fin(x) ? x.toExponential(2) : '—');

  function editor(ctx) {
    const st = ctx.state, pf = st.planform, pr = ctx.planform;
    const errs = pf.enabled ? P.validate(pf.stations) : [];
    const opts = id => st.airfoils.map(a => `<option value="${esc(a.id)}" ${a.id === id ? 'selected' : ''}>${esc(a.name)}</option>`).join('');
    const rows = pf.stations.map((s, i) => `<tr data-ps="${i}">
      <td>${i + 1}</td>
      <td><input class="n small" data-pf="y" value="${mm(s.y)}" ${i === 0 ? 'disabled title="Centreline station"' : ''}></td>
      <td><input class="n small" data-pf="xLE" value="${mm(s.xLE)}"></td><td><input class="n small" data-pf="c" value="${mm(s.c)}"></td>
      <td><input class="n small" data-pf="z" value="${mm(s.z)}"></td><td><input class="n small" data-pf="twist" value="${f(s.twist / U.DEG, 4)}"></td>
      <td><select data-pf="airfoil">${opts(s.airfoil)}</select></td>
      <td>${i < pf.stations.length - 1 ? `<input type="checkbox" data-pf="body" ${s.body ? 'checked' : ''} title="Panel outboard of this station is centre-body">` : ''}</td>
      <td>${pf.stations.length > 2 && i > 0 ? '<button class="mini" data-act="psdel" title="Delete station">✕</button>' : ''}</td></tr>`).join('');
    return `<h3>Planform definition</h3>
      <div class="toolbar"><label><input type="checkbox" data-plan="enabled" ${pf.enabled ? 'checked' : ''}> Use multi-panel planform</label>
        <button class="btn" data-act="planfromtrap" title="Replace the station table with the current single trapezoid">Load from trapezoid inputs</button>
        <button class="btn" data-act="psadd" title="Split the outermost panel at mid-span">Add station</button>
        <label>Status <select data-plan="status">${Prov.STATUSES.map(s => `<option value="${s.id}" ${s.id === pf.status ? 'selected' : ''}>${esc(s.label)}</option>`).join('')}</select></label>
        <label>Source <input data-plan="source" value="${esc(pf.source || '')}" placeholder="e.g. CAD rev B"></label></div>
      ${!pf.enabled ? '<p class="muted">Multi-panel mode is off: the single-trapezoid inputs (b, c_r, c_t, Λ_LE, x_apex, θ_w, S_cb) drive the model. The drawing below uses that trapezoid.</p>' : ''}
      ${errs.length ? `<div class="notice bad">✗ Planform invalid — the trapezoid inputs are used until fixed:<ul>${errs.map(e => `<li>${esc(e)}</li>`).join('')}</ul></div>` : ''}
      ${pr && pr.active && pr.overridden.length ? `<div class="notice">ℹ Multi-panel planform active: these plain inputs are set aside (kept, not deleted): ${pr.overridden.map(id => `<span data-var="${id}" class="link">${esc(root.Model.byId[id].sym)}</span>`).join(', ')}.</div>` : ''}
      ${pf.stations.length ? `<table class="kv"><tr><th>#</th><th>y (mm)</th><th>x_LE (mm)</th><th>chord (mm)</th><th>z (mm)</th><th>twist (°, nose-up +)</th><th>airfoil</th><th>body panel</th><th></th></tr>${rows}</table>
      <p class="muted small">Half-wing, mirrored about the centreline. y outboard from the centreline; x aft from the nose datum; chord and x_LE vary linearly between stations.</p>` : '<p class="muted">No stations yet — use “Load from trapezoid inputs”.</p>'}`;
  }

  function derived(ctx, stations, mode) {
    const g = P.geometry(stations);
    const cmp = ctx.res.comparisons.filter(c => ['S_w', 'MAC', 'y_MAC', 'x_LE_MAC', 'sweep_c4'].includes(c.out));
    const row = (l, x) => `<tr><td>${l}</td><td class="num">${x}</td></tr>`;
    return `<h3>Derived planform ${mode === 'trapezoid' ? '(single trapezoid)' : '(multi-panel, exact panel integrals)'}</h3>
      <div class="cols"><table class="kv">
        ${row('Reference area S', f(g.S * 100, 4) + ' dm²')}${row('Span b', mm(g.b) + ' mm')}${row('Aspect ratio', f(g.AR))}
        ${row('MAC', mm(g.MAC) + ' mm')}${row('y_MAC', mm(g.yMAC) + ' mm')}${row('x_LE,MAC', mm(g.xLEMAC) + ' mm')}
        ${row('Area centroid x', mm(g.xCentroid) + ' mm')}${row('Equivalent Λ_LE (root–tip)', deg(g.sweepEq))}${row('Washout (root − tip twist)', deg(g.washout))}
        ${row('Centre-body panel area', f(g.bodyArea * 100, 4) + ' dm²')}</table>
      <table class="kv"><tr><th>Panel</th><th>Area dm²</th><th>Span mm</th><th>Λ_LE</th><th>Λ_c/4</th><th>Dihedral</th><th>Taper</th><th>Body</th></tr>
        ${g.panels.map(p => `<tr><td>${p.i + 1}–${p.i + 2}</td><td class="num">${f(p.area * 100, 4)}</td><td class="num">${mm(p.span)}</td><td class="num">${deg(p.sweepLE)}</td><td class="num">${deg(p.sweepC4)}</td><td class="num">${deg(p.dihedral)}</td><td class="num">${f(p.taper)}</td><td>${p.body ? '■ yes' : '—'}</td></tr>`).join('')}</table></div>
      ${cmp.length ? `<p class="muted">Single-trapezoid formulas differ from the panel integrals: ${cmp.map(c => `${esc(root.Model.byId[c.out].sym)} ${c.rule} ${f(c.calc * (c.out === 'sweep_c4' ? 180 / Math.PI : c.out === 'S_w' ? 100 : 1000))} vs ${f(c.have * (c.out === 'sweep_c4' ? 180 / Math.PI : c.out === 'S_w' ? 100 : 1000))} (${f(c.diff * 100, 2)} %)`).join('; ')}. The panel values are used.</p>` : ''}`;
  }

  /** Top view: nose up, span horizontal. */
  function topView(ctx, stations) {
    const v = ctx.res.val, g = P.geometry(stations), half = g.b / 2;
    const xs = stations.flatMap(s => [s.xLE, s.xLE + s.c]).concat([0]);
    for (const it of (ctx.mp && ctx.mp.items) || []) if (it.c.L) xs.push(it.p.x - it.c.L / 2, it.p.x + it.c.L / 2);
    const x0 = Math.min(...xs) - 0.02, x1 = Math.max(...xs) + 0.03;
    const W = 760, H = Math.max(300, Math.min(760, 760 * (x1 - x0) / (g.b * 1.15)));
    const s = Math.min((W - 60) / (g.b * 1.1), (H - 50) / (x1 - x0));
    const cx = W / 2, Y = x => 30 + (x - x0) * s, X = y => cx + y * s;
    let o = '';
    const poly = side => stations.map(t => `${X(side * t.y)},${Y(t.xLE)}`).concat(stations.slice().reverse().map(t => `${X(side * t.y)},${Y(t.xLE + t.c)}`)).join(' ');
    // body panels shaded (pattern + fill so not colour only)
    o += `<defs><pattern id="bodyhatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="var(--muted)" stroke-width="1"/></pattern></defs>`;
    for (const side of [-1, 1]) {
      o += `<polygon points="${poly(side)}" class="plan" data-info="${reg(I('Planform', `<p>S = ${f(g.S * 100, 4)} dm², b = ${mm(g.b)} mm, AR = ${f(g.AR)}.</p>`))}"/>`;
      g.panels.filter(p => p.body).forEach(p => {
        const a = stations[p.i], b = stations[p.i + 1];
        o += `<polygon points="${X(side * a.y)},${Y(a.xLE)} ${X(side * b.y)},${Y(b.xLE)} ${X(side * b.y)},${Y(b.xLE + b.c)} ${X(side * a.y)},${Y(a.xLE + a.c)}" fill="url(#bodyhatch)" stroke="none"/>`;
      });
      stations.forEach((t, i) => { if (i > 0 && i < stations.length - 1) o += `<line x1="${X(side * t.y)}" x2="${X(side * t.y)}" y1="${Y(t.xLE)}" y2="${Y(t.xLE + t.c)}" class="stline"/>`; });
      // elevons
      if (fin(v.y_e) && fin(v.b_e) && fin(v.cf_loc)) {
        const ya = Math.max(0, v.y_e - v.b_e / 2), yb = Math.min(half, v.y_e + v.b_e / 2);
        const A = P.at(stations, ya), B = P.at(stations, yb);
        const hA = A.xLE + (1 - v.cf_loc) * A.c, hB = B.xLE + (1 - v.cf_loc) * B.c;
        o += `<polygon points="${X(side * ya)},${Y(hA)} ${X(side * yb)},${Y(hB)} ${X(side * yb)},${Y(B.xLE + B.c)} ${X(side * ya)},${Y(A.xLE + A.c)}" class="elevon" data-info="${reg(I('Elevon', `<p>Span ${mm(ya)}–${mm(yb)} mm each side, c_f/c = ${f(v.cf_loc * 100)} %. Hinge line drawn at (1 − c_f/c) of the local chord.</p>`))}"/>`;
      }
      // MAC
      const ym = side * g.yMAC;
      o += `<line x1="${X(ym)}" x2="${X(ym)}" y1="${Y(g.xLEMAC)}" y2="${Y(g.xLEMAC + g.MAC)}" class="macline" data-info="${reg(I('Mean aerodynamic chord', `<p>MAC ${mm(g.MAC)} mm at y = ${mm(g.yMAC)} mm; leading edge at x = ${mm(g.xLEMAC)} mm.</p>`))}"/>`;
    }
    o += `<text x="${X(g.yMAC) + 4}" y="${Y(g.xLEMAC + g.MAC / 2)}" class="maplabel">MAC</text>`;
    // components (top view boxes)
    for (const it of (ctx.mp && ctx.mp.items) || []) {
      const c = it.c; if (!c.L || !c.W) continue;
      const kind = c.cat === 'Battery' ? 'battery' : c.cat === 'Propulsion' && !/ring|lip/i.test(c.name) ? 'edf' : c.cat === 'Duct' ? 'duct' : null;
      if (!kind) continue;
      const lab = kind === 'battery' ? 'BATT' : kind === 'edf' ? 'EDF' : /exh|nozz/i.test(c.name) ? 'exhaust' : 'inlet';
      o += `<rect x="${X(it.p.y - c.W / 2)}" y="${Y(it.p.x - c.L / 2)}" width="${c.W * s}" height="${c.L * s}" class="tv-${kind}" data-info="${reg(I(c.name, `<p>x ${mm(it.p.x)} mm, y ${mm(it.p.y)} mm; ${mm(c.L)} × ${mm(c.W)} mm (top view).</p>`))}"/><text x="${X(it.p.y)}" y="${Y(it.p.x) + 3}" text-anchor="middle" class="tvlab">${lab}</text>`;
    }
    // datum & centreline
    o += `<line x1="20" x2="${W - 20}" y1="${Y(0)}" y2="${Y(0)}" class="datum"/><text x="24" y="${Y(0) - 4}" class="maplabel">nose datum x = 0</text>`;
    o += `<line x1="${cx}" x2="${cx}" y1="18" y2="${H - 8}" class="cline"/><text x="${cx + 4}" y="16" class="maplabel">centreline</text>`;
    // CG, limits, NP, AC markers on the centreline
    const mark = (x, sym, label, info, dx) => fin(x) ? `<g data-info="${reg(info)}" class="pt"><text x="${cx + (dx || 0)}" y="${Y(x) + 4}" text-anchor="middle" class="tvsym">${sym}</text><text x="${cx + (dx || 0) + 10}" y="${Y(x) + 4}" class="maplabel">${label}</text></g>` : '';
    const lim = (x, label, dy) => fin(x) ? `<line x1="${cx - 60}" x2="${cx + 60}" y1="${Y(x)}" y2="${Y(x)}" class="maplim"/><text x="${cx - 64}" y="${Y(x) + dy}" text-anchor="end" class="maplabel">${label}</text>` : '';
    o += lim(v.x_cg_fwd, 'fwd CG limit', -3) + lim(v.x_cg_aft, 'aft CG limit', 11);
    o += mark(v.x_cg, '⊕', 'CG', I('Current CG', `<p>x = ${mm(v.x_cg)} mm${fin(v.xcg_pct) ? ` (${f(v.xcg_pct * 100)} % MAC)` : ''}.</p>`));
    o += mark(v.x_np, '▲', 'NP', I('Neutral point', `<p>x = ${mm(v.x_np)} mm (source: ${esc(ctx.state.stability.npSource)}).</p>`), 90);
    o += mark(v.x_ac, '◆', 'AC', I('Wing aerodynamic centre', `<p>x = ${mm(v.x_ac)} mm = x_LE,MAC + h_ac·MAC.</p>`), -90);
    return `<h3>Top view</h3><div class="chart"><svg viewBox="0 0 ${W} ${H}" class="plot topview">${o}</svg>
      <div class="legend"><span class="lg">⊕ CG</span><span class="lg">▲ neutral point</span><span class="lg">◆ aerodynamic centre</span><span class="lg">— — CG limits</span><span class="lg">▨ centre-body panel</span><span class="lg">▭ EDF / BATT / inlet / exhaust</span><span class="lg">▦ elevons</span></div></div>`;
  }

  function sections(ctx, stations) {
    const v = ctx.res.val, rows = SC.table(stations, v, ctx.state.airfoils);
    const cell = (x, key) => {
      if (!x) return '<td class="num">—</td><td class="num">—</td>';
      const sec = x.sec;
      const w = sec && sec.warnings.length ? ` <span class="st unk" data-info="${reg(I('Section data warnings', `<ul>${sec.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul>`))}">!</span>` : '';
      return `<td class="num">${reS(x.Re)}</td><td class="num">${sec && sec.ok ? f(key === 'tgt' ? sec.props.Cla : sec.props.Clmax) : '—'}${w}</td>`;
    };
    return `<h3>Reynolds number and section data by station</h3>
      <table class="kv"><tr><th>y mm</th><th>chord mm</th><th>airfoil</th><th>M (V_tgt)</th><th>Re at V_tgt</th><th>Clα /rad</th><th>Re at V_s</th><th>Cl_max</th></tr>
      ${rows.map(r => `<tr><td class="num">${mm(r.s.y)}</td><td class="num">${mm(r.s.c)}</td><td>${esc(r.af ? r.af.name : r.s.airfoil + ' (missing)')}</td><td class="num">${r.tgt ? f(r.tgt.M) : '—'}</td>${cell(r.tgt, 'tgt')}${cell(r.stall, 'stall')}</tr>`).join('')}</table>
      <p class="muted small">Re = V·c/ν at the design altitude. Section values interpolated linearly in log(Re) from the imported polars; ! marks extrapolation or missing data (click it).</p>`;
  }

  function spanLoading(ctx, stations) {
    const v = ctx.res.val;
    if (!fin(v.CLmax)) return '<h3>Span loading</h3><p class="muted">Needs CL_max.</p>';
    const L = SC.loading(stations, v.CLmax, v, ctx.state.airfoils);
    const half = L.b / 2;
    const ymax = Math.max(...L.points.map(p => Math.max(p.cl, p.clmax || 0))) * 1.15;
    const p = new Plot({ w: 720, h: 320, x: [0, half * 1000], y: [0, ymax], xlabel: 'Spanwise station y (mm)', ylabel: 'Section lift coefficient', title: `Schrenk span loading at CL_max = ${f(v.CLmax)} (approximate)` });
    p.line(L.points.map(q => [q.y * 1000, q.cl]), { color: 'var(--c-drag)', info: I('Local cl (Schrenk)', '<p>cl(y) = ½[c + c_elliptic]·CL / c. Average of planform-shaped and elliptic loading. Twist, sweep and centre-body effects are not included.</p>') });
    L.points.filter((_, i) => i % 4 === 0).forEach(q => p.point(q.y * 1000, q.cl, { r: 3, color: 'var(--c-drag)' }));
    const withMax = L.points.filter(q => q.clmax !== null);
    if (withMax.length) {
      p.line(withMax.map(q => [q.y * 1000, q.clmax]), { color: 'var(--c-stall)', dash: '6 4', info: I('Section Cl_max', '<p>From the airfoil library at the local stall-speed Reynolds number.</p>') });
      withMax.filter((_, i) => i % 4 === 0).forEach(q => p.point(q.y * 1000, q.clmax, { r: 3, shape: 'square', color: 'var(--c-stall)' }));
    }
    L.points.filter(q => q.exceeds).forEach(q => p.point(q.y * 1000, q.cl, { r: 4, shape: 'diamond', color: 'var(--r)' }));
    const verdict = !withMax.length ? '<p class="muted">No section Cl_max available (import polars for the airfoils in use) — the stall-onset check is <b>unknown</b>.</p>'
      : L.firstExceed !== null ? `<div class="notice bad">✗ Local cl exceeds section Cl_max from y = ${mm(L.firstExceed)} mm at the wing CL_max: stall starts there. ${L.firstExceed / half > 0.5 ? 'Outboard stall onset — risk of tip stall and loss of elevon authority; consider more washout or a higher-Cl_max tip section.' : ''}</div>`
        : '<p>✓ Local cl stays below section Cl_max across the span at the wing CL_max (Schrenk approximation).</p>';
    return `<h3>Span loading</h3><div class="chart">${p.render()}<div class="legend"><span class="lg"><i class="solid" style="background:var(--c-drag)"></i>● local cl</span><span class="lg"><i class="dash" style="border-color:var(--c-stall)"></i>■ section Cl_max</span><span class="lg">◆ exceeds</span></div></div>${verdict}
      <p class="muted small">Schrenk's method is a quick approximation for straight, moderately swept wings; for this BWB treat it as indicative only. Use AVL/XFLR5 for the real loading.</p>`;
  }

  function library(ctx, ui) {
    const st = ctx.state;
    const sel = st.airfoils.find(a => a.id === ui.afSel) || st.airfoils[0];
    const polarChart = a => {
      if (!a || !a.polars.length) return '';
      const all = a.polars.flatMap(q => q.points);
      const p = new Plot({ w: 520, h: 260, x: [Math.min(...all.map(q => q[0])) / U.DEG, Math.max(...all.map(q => q[0])) / U.DEG], y: [Math.min(0, ...all.map(q => q[1])) - 0.1, Math.max(...all.map(q => q[1])) + 0.1], xlabel: 'α (°)', ylabel: 'Cl', title: `${a.name} — Cl(α)` });
      const shapes = ['circle', 'square', 'diamond'];
      a.polars.forEach((q, i) => {
        p.line(q.points.map(r => [r[0] / U.DEG, r[1]]), { color: `hsl(${(i * 70) % 360} 60% 45%)`, dash: i % 2 ? '5 3' : '', info: I(`Re ${reS(q.Re)}, M ${f(q.Mach, 2)}`, `<p>${esc(q.source)} (${esc(q.kind)}), imported ${esc(q.date)}.</p>`) });
        q.points.filter((_, k) => k % 3 === 0).forEach(r => p.point(r[0] / U.DEG, r[1], { r: 2.5, shape: shapes[i % 3], color: `hsl(${(i * 70) % 360} 60% 45%)` }));
      });
      return `<div class="chart">${p.render()}</div>`;
    };
    const pol = a => a.polars.map((q, i) => {
      const d = AF.derive(q);
      return `<tr data-pol="${i}"><td class="num">${reS(q.Re)}</td><td class="num">${f(q.Mach, 2)}</td><td>${esc(q.kind)}</td><td>${esc(q.source)}</td><td>${esc(q.transition)} / ${esc(q.roughness)}</td><td class="num">${f(d.Clmax)} @ ${deg(d.alphaClmax)}</td><td class="num">${f(d.Cla)}</td><td class="num">${deg(d.alpha0)}</td><td class="num">${f(d.Cdmin, 3)}</td><td class="num">${f(d.Cm0, 3)}</td><td>${esc(q.date)}</td>
        <td><details><summary>raw</summary><pre class="raw">${esc(q.raw)}</pre></details></td><td><button class="mini" data-act="poldel">✕</button></td></tr>`;
    }).join('');
    const ap = SC.stations(st, ctx.res.val);
    const applied = ap ? SC.apply(ap.stations, ctx.res.val, st.airfoils) : null;
    return `<h3>Airfoil library</h3>
      <div class="toolbar"><label>Airfoil <select data-ui="afSel">${st.airfoils.map(a => `<option value="${esc(a.id)}" ${sel && a.id === sel.id ? 'selected' : ''}>${esc(a.name)}</option>`).join('')}</select></label>
        <button class="btn" data-act="afadd">New airfoil</button>${sel && st.airfoils.length > 1 ? '<button class="btn ghost" data-act="afdel">Delete airfoil</button>' : ''}</div>
      ${sel ? `<div data-afid="${esc(sel.id)}"><div class="toolbar"><label>Name <input data-af="name" value="${esc(sel.name)}"></label><label>t/c <input class="n small" data-af="tc" value="${fin(sel.tc) ? f(sel.tc * 100, 3) : ''}"> %</label><label>x/c of max t <input class="n small" data-af="xc_m" value="${fin(sel.xc_m) ? f(sel.xc_m * 100, 3) : ''}"> %</label><label>Geometry source <input data-af="source" value="${esc(sel.source || '')}"></label></div>
        ${sel.polars.length ? `<table class="kv"><tr><th>Re</th><th>M</th><th>kind</th><th>source</th><th>transition / roughness</th><th>Cl_max</th><th>Clα /rad</th><th>α₀</th><th>Cd_min</th><th>Cm₀</th><th>imported</th><th></th><th></th></tr>${pol(sel)}</table>${polarChart(sel)}` : '<p class="muted">No polars imported for this airfoil yet: section data are unknown.</p>'}
        <details ${ui.polOpen ? 'open' : ''}><summary>Import a polar (CSV)</summary><div class="importbox">
          <label>Reynolds number <input id="pol_re" placeholder="500000"></label><label>Mach <input id="pol_m" value="0"></label>
          <label>Kind <select id="pol_kind"><option value="solver">Solver (XFOIL/MSES/CFD)</option><option value="test">Wind-tunnel test</option><option value="published">Published data</option></select></label>
          <label>Source <input id="pol_src" placeholder="e.g. XFOIL 6.99, Ncrit 9"></label>
          <label>Transition <input id="pol_tr" placeholder="free, Ncrit 9"></label><label>Roughness <input id="pol_rough" placeholder="clean"></label>
          <textarea id="pol_txt" rows="6" placeholder="alpha,Cl,Cd,Cm&#10;-4,-0.44,0.0071,0.000&#10;0,0.00,0.0052,0.000&#10;…  (alpha in degrees; Cd and Cm optional; '# Re: 500000' lines allowed)"></textarea>
          <button class="btn" data-act="polimport">Import polar</button></div></details></div>` : ''}
      <h3>Apply section data to the model</h3>
      ${!applied ? '<p class="muted">Needs a planform.</p>' : !applied.ok ? `<p class="muted">${applied.warnings.map(esc).join(' ') || 'No section data available yet.'}</p>`
        : `<table class="kv"><tr><th>Input</th><th>Current</th><th>From airfoil data</th><th>Basis</th></tr>${Object.entries(applied.values).map(([id, x]) => `<tr><td data-var="${id}" class="link">${esc(root.Model.byId[id].sym)} — ${esc(root.Model.byId[id].name)}</td><td class="num">${fin(ctx.res.val[id]) ? f(ctx.res.val[id], 4) : '—'}</td><td class="num">${f(x, 4)}</td><td class="small">${esc(applied.basis[id])}</td></tr>`).join('')}</table>
          ${applied.warnings.length ? `<div class="fidwarn">⚠<ul>${applied.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>` : ''}
          <button class="btn" data-act="afapply">Apply these values (recorded as calculated, source = airfoil library)</button>`}`;
  }

  function render(ctx, ui) {
    const ap = SC.stations(ctx.state, ctx.res.val);
    let html = editor(ctx);
    if (!ap) return html + '<div class="notice">Planform unknown: enter b, c_r, c_t, Λ_LE and x_apex (or define stations) to see the geometry.</div>' + library(ctx, ui);
    return html + derived(ctx, ap.stations, ap.mode) + topView(ctx, ap.stations) + sections(ctx, ap.stations) + spanLoading(ctx, ap.stations) + library(ctx, ui);
  }

  root.GeometryView = { render };
})(this);
