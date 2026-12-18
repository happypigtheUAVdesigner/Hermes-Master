/* Mass & packaging page and CG-envelope page. Drawing only: mass properties come from CG, envelope checks from
 * Packaging, limits from the solver — all through Engine.run. */
(function (root) {
  'use strict';
  const { esc, reg } = root.Charts;
  const U = root.Units, CG = root.CG, PK = root.Packaging;
  const fin = x => typeof x === 'number' && isFinite(x);
  const f = (x, s) => U.fmt(x, s || 3);
  const I = (title, body) => ({ title, body });
  const mmv = x => (fin(x) ? String(Math.round(x * 10000) / 10) : '');
  const ZONE_COLOR = { mount: '#94a3b8', connector: '#f59e0b', wiring: '#eab308', cooling: '#06b6d4', access: '#a855f7', removal: '#22c55e' };
  const CATS = ['Propulsion', 'ESC', 'Battery', 'Avionics', 'Controls', 'Wiring', 'Structure', 'Payload', 'Duct', 'Other'];
  const shortName = n => n.replace(/Schübeler |Holybro |RadioMaster |KST |Gens ace |JP Hobby |ZTW Mantis G2 /g, '').split(/[ ,(]/).slice(0, 2).join(' ').slice(0, 14);

  /* ─────────── drawings: top, side, section ─────────── */
  function drawings(ctx, sel) {
    const v = ctx.res.val, st = ctx.state, mp = ctx.mp, pk = ctx.packaging;
    const need = ['x_apex', 'b', 'c_r', 'c_t', 'MAC', 'x_LE_MAC', 'y_MAC'].filter(k => !fin(v[k]));
    if (need.length) return root.Views.notice('The drawings need the wing planform:', need);
    const body = st.packaging.body && st.packaging.body.stations.length >= 2 ? st.packaging.body : null;
    const half = v.b / 2, tipLE = v.x_tip_LE, xa = v.x_apex;
    const conflictNames = new Set(pk.conflicts.filter(c => c.severity === 'error').flatMap(c => [c.a, c.b]).filter(Boolean));
    const items = pk.items;
    let xmin = -0.02, xmax = Math.max(xa + v.c_r, tipLE + v.c_t, fin(v.l_body) ? v.l_body : 0);
    for (const it of items) { xmin = Math.min(xmin, it.box.x0); xmax = Math.max(xmax, it.box.x1); for (const z of it.zones) { xmin = Math.min(xmin, z.box.x0); xmax = Math.max(xmax, z.box.x1); } }
    if (body) xmax = Math.max(xmax, body.stations[body.stations.length - 1].x);
    xmin -= 0.03; xmax += 0.03;
    const W = 760, spanPx = 380;
    const s = Math.min((W - 40) / (xmax - xmin), (spanPx - 30) / v.b);
    const ox = 20 - xmin * s, oy = spanPx / 2;
    const X = x => ox + s * x, Y = y => oy + s * y;
    const zspan = 0.18, sideH = Math.max(160, s * zspan + 30), oz = sideH / 2;
    const Z = z => oz - s * z;
    const mm = x => f(x * 1000, 4);
    const limits = fin(v.x_cg_fwd) && fin(v.x_cg_aft);
    const cgBand = (h) => limits ? `<rect x="${X(v.x_cg_fwd)}" y="0" width="${Math.max(1, s * (v.x_cg_aft - v.x_cg_fwd))}" height="${h}" class="cgband" data-info="${reg(I('Permitted CG range', `<p>Forward limit ${mm(v.x_cg_fwd)} mm (control authority at CL_max), aft limit ${mm(v.x_cg_aft)} mm (SM_min ${f(v.SM_min * 100)} %). Low-order stability model — see the Stability page.</p>`))}"/>` : '';

    // ── top view
    let g = cgBand(spanPx);
    const wing = [[xa, 0], [tipLE, half], [tipLE + v.c_t, half], [xa + v.c_r, 0], [tipLE + v.c_t, -half], [tipLE, -half]];
    g += `<path d="M${wing.map(([x, y]) => X(x) + ' ' + Y(y)).join('L')}Z" class="wing" data-info="${reg(I('Wing planform', `<p>b = ${mm(v.b)} mm, c_r = ${mm(v.c_r)} mm, c_t = ${mm(v.c_t)} mm, Λ_LE = ${f(v.sweep_LE / U.DEG)}°. Apex at x = ${mm(xa)} mm from the nose datum.</p>`))}"/>`;
    if (fin(v.b_e) && fin(v.c_e)) for (const sg of [1, -1]) {
      const y0 = half - v.b_e, te = y => xa + v.c_r + (tipLE + v.c_t - xa - v.c_r) * (y / half);
      const pts = [[te(y0) - v.c_e, y0], [te(half) - v.c_e, half], [te(half), half], [te(y0), y0]].map(([x, y]) => [x, sg * y]);
      g += `<path d="M${pts.map(([x, y]) => X(x) + ' ' + Y(y)).join('L')}Z" class="elevon" data-info="${reg(I('Elevon', `<p>Chord ${mm(v.c_e)} mm, span ${mm(v.b_e)} mm each.</p>`))}"/>`;
    }
    for (const sg of [1, -1]) g += `<line x1="${X(v.x_LE_MAC)}" x2="${X(v.x_LE_MAC + v.MAC)}" y1="${Y(sg * v.y_MAC)}" y2="${Y(sg * v.y_MAC)}" class="macline" data-info="${reg(I('Mean aerodynamic chord', `<p>MAC ${mm(v.MAC)} mm, LE at ${mm(v.x_LE_MAC)} mm.</p>`))}"/>`;
    if (body) {
      const bs = body.stations, inset = body.wall + body.skinClear;
      const outer = bs.map(q => [q.x, q.w / 2]), inner = bs.map(q => [q.x, Math.max(0, q.w / 2 - inset)]);
      const info = reg(I('Centre-body envelope', `<p>${bs.length} stations, length ${mm(bs[bs.length - 1].x)} mm, max width ${mm(Math.max(...bs.map(q => q.w)))} mm, max height ${mm(Math.max(...bs.map(q => q.h)))} mm, super-ellipse exponent ${f(body.exponent)}. Solid: outer surface; dashed: inner surface less the ${mm(body.skinClear)} mm skin clearance (wall ${mm(body.wall)} mm). Status: ${esc(body.status)} — ${esc(body.source || '')}.</p>`));
      g += `<path d="M${outer.map(([x, y]) => X(x) + ' ' + Y(y)).join('L')}L${outer.slice().reverse().map(([x, y]) => X(x) + ' ' + Y(-y)).join('L')}Z" class="bodyenv" data-info="${info}"/>`;
      g += `<path d="M${inner.map(([x, y]) => X(x) + ' ' + Y(y)).join('L')}L${inner.slice().reverse().map(([x, y]) => X(x) + ' ' + Y(-y)).join('L')}Z" class="bodyinner"/>`;
    }
    g += `<line x1="${X(0)}" x2="${X(0)}" y1="4" y2="${spanPx - 4}" class="datum" data-info="${reg(I('Datum: nose plane', '<p>x = 0 for every station.</p>'))}"/><text x="${X(0) + 3}" y="28" class="stn">datum x=0</text>`;
    g += `<line x1="${X(xmin)}" x2="${X(xmax)}" y1="${oy}" y2="${oy}" class="centreline"/>`;
    const stn = (x, cls, label, info) => fin(x) ? `<line x1="${X(x)}" x2="${X(x)}" y1="8" y2="${spanPx - 8}" class="${cls}" data-info="${reg(info)}"/><text x="${X(x) + 3}" y="${spanPx - 10}" class="stn">${label}</text>` : '';
    g += stn(v.x_np, 'st-np', 'NP', I('Neutral point', `<p>${mm(v.x_np)} mm (low-order estimate unless imported).</p>`));
    g += stn(v.x_ac, 'st-np', 'AC', I('Aerodynamic centre', `<p>${mm(v.x_ac)} mm.</p>`));
    g += stn(v.x_cg_tgt, 'st-tgt', 'target', I('Target CG', `<p>${mm(v.x_cg_tgt)} mm.</p>`));
    const itemsSorted = items.slice().sort((a, b) => (a.c.cat === 'Duct' ? -1 : 0) - (b.c.cat === 'Duct' ? -1 : 0));
    const zoneSvg = (view) => itemsSorted.flatMap(it => it.zones.map(z => {
      const b = z.box, c = ZONE_COLOR[z.zone.type] || '#999';
      const [x0, x1] = [X(b.x0), X(b.x1)];
      const [a0, a1] = view === 'top' ? [Y(b.y0), Y(b.y1)] : [Z(b.z1), Z(b.z0)];
      return `<rect x="${x0}" y="${a0}" width="${x1 - x0}" height="${a1 - a0}" class="zone" style="stroke:${c};fill:${c}" data-info="${reg(I(`${z.zone.type} clearance — ${it.c.name}`, `<p>${z.zone.dir === 'all' ? 'All faces' : 'Face ' + z.zone.dir}, ${mm(z.zone.size)} mm.</p>`))}"/>`;
    })).join('');
    const compSvg = (view) => itemsSorted.map(it => {
      const b = it.box, c = it.c;
      const [x0, x1] = [X(b.x0), X(b.x1)];
      const [a0, a1] = view === 'top' ? [Y(b.y0), Y(b.y1)] : [Z(b.z1), Z(b.z0)];
      const cls = `comp cat-${c.cat}${c.id === sel ? ' sel' : ''}${conflictNames.has(c.name) ? ' conflict' : ''}${c.shape === 'reserved' || c.cat === 'Duct' ? ' reserved' : ''} draggable`;
      const rx = c.shape === 'cylinder' ? Math.min(x1 - x0, a1 - a0) / 2 : 2;
      const tr = it.travel ? `<rect x="${X(it.travel.x0)}" y="${a0}" width="${X(it.travel.x1) - X(it.travel.x0)}" height="${a1 - a0}" class="travel"/>` : '';
      return `${tr}<g class="${cls}" data-comp="${c.id}" data-view="${view}"><rect x="${x0}" y="${a0}" width="${x1 - x0}" height="${a1 - a0}" rx="${rx}"/><text x="${(x0 + x1) / 2}" y="${(a0 + a1) / 2 + 3}" text-anchor="middle">${conflictNames.has(c.name) ? '✗ ' : ''}${esc(shortName(c.name))}</text></g>`;
    }).join('');
    // components without dimensions: point masses
    const points = (view) => ctx.state.components.filter(c => c.cases[st.activeCase] && !c.auto && !items.some(it => it.c === c)).map(c => {
      const p = CG.position(c, v); if (!p) return '';
      const cx = X(p.x), cy = view === 'top' ? Y(p.y) : Z(p.z);
      return `<g class="comp cat-${c.cat}${c.id === sel ? ' sel' : ''} draggable" data-comp="${c.id}" data-view="${view}"><circle cx="${cx}" cy="${cy}" r="${Math.max(4, 3 + 18 * Math.cbrt(CG.total(c) || 0.001))}"/><text x="${cx}" y="${cy + 3}" text-anchor="middle">${esc(shortName(c.name))}</text></g>`;
    }).join('');
    const cgMark = (cx, cy) => fin(v.x_cg) ? `<g class="cgmark" data-info="${reg(I('Current CG', `<p>x ${mm(v.x_cg)} mm (${f(v.xcg_pct * 100)} % MAC), y ${mm(v.y_cg)} mm, z ${mm(v.z_cg)} mm; SM ${f(v.SM * 100)} %.</p>`))}"><circle cx="${cx}" cy="${cy}" r="9"/><path d="M${cx - 9} ${cy}A9 9 0 0 1 ${cx} ${cy - 9}L${cx} ${cy}Z M${cx + 9} ${cy}A9 9 0 0 1 ${cx} ${cy + 9}L${cx} ${cy}Z" class="cgfill"/></g>` : '';
    const top = `<svg viewBox="0 0 ${W} ${spanPx}" class="layout" data-view="top" data-ox="${ox}" data-oy="${oy}" data-s="${s}">${g}${zoneSvg('top')}${compSvg('top')}${points('top')}${fin(v.x_cg) ? cgMark(X(v.x_cg), Y(v.y_cg)) : ''}<text x="8" y="16" class="ptitle">Top view — drag components (Shift = x only). Shaded band: permitted CG range.</text></svg>`;

    // ── side view
    let sg = cgBand(sideH) + `<line x1="0" x2="${W}" y1="${Z(0)}" y2="${Z(0)}" class="chordplane"/>`;
    if (body) {
      const bs = body.stations;
      sg += `<path d="M${bs.map(q => X(q.x) + ' ' + Z(q.zc + q.h / 2)).join('L')}L${bs.slice().reverse().map(q => X(q.x) + ' ' + Z(q.zc - q.h / 2)).join('L')}Z" class="bodyenv"/>`;
      const inset = body.wall + body.skinClear;
      sg += `<path d="M${bs.map(q => X(q.x) + ' ' + Z(q.zc + Math.max(0, q.h / 2 - inset))).join('L')}L${bs.slice().reverse().map(q => X(q.x) + ' ' + Z(q.zc - Math.max(0, q.h / 2 - inset))).join('L')}Z" class="bodyinner"/>`;
    }
    const af = []; for (let i = 0; i <= 40; i++) { const t = i / 40, xx = t * t; const yt = 5 * v.tc_r * (0.2969 * Math.sqrt(xx) - 0.126 * xx - 0.3516 * xx * xx + 0.2843 * xx ** 3 - 0.1036 * xx ** 4); af.push([xx * v.c_r, yt * v.c_r]); }
    if (fin(v.tc_r)) sg += `<path d="M${af.map(([x, z]) => X(xa + x) + ' ' + Z(z)).join('L')}L${af.slice().reverse().map(([x, z]) => X(xa + x) + ' ' + Z(-z)).join('L')}Z" class="wing"/>`;
    sg += `<line x1="${X(0)}" x2="${X(0)}" y1="4" y2="${sideH - 4}" class="datum"/>`;
    if (fin(v.z_thrust)) sg += `<line x1="${X(xmin)}" x2="${X(xmax)}" y1="${Z(v.z_thrust)}" y2="${Z(v.z_thrust)}" class="thrustline" data-info="${reg(I('Thrust line', `<p>z = ${mm(v.z_thrust)} mm; ${mm(v.dz_T)} mm from the CG.</p>`))}"/>`;
    const side = `<svg viewBox="0 0 ${W} ${sideH}" class="layout" data-view="side" data-ox="${ox}" data-oy="${oz}" data-s="${s}">${sg}${zoneSvg('side')}${compSvg('side')}${points('side')}${fin(v.x_cg) ? cgMark(X(v.x_cg), Z(v.z_cg)) : ''}<text x="8" y="16" class="ptitle">Side view (z up from the wing chord plane)</text></svg>`;

    // ── section at the widest body station
    let section = '';
    if (body) {
      const bsMax = body.stations.reduce((a, b) => (b.w * b.h > a.w * a.h ? b : a));
      const sw = 260, sh = 220, sc = Math.min((sw - 40) / bsMax.w, (sh - 40) / bsMax.h);
      const Sx = y => sw / 2 + sc * y, Sy = z => sh / 2 - sc * (z - bsMax.zc);
      const curve = (a, b) => { const pts = []; for (let i = 0; i <= 72; i++) { const t = i / 72 * 2 * Math.PI, c = Math.cos(t), s2 = Math.sin(t); const e = 2 / body.exponent; pts.push([Math.sign(c) * a * Math.pow(Math.abs(c), e), bsMax.zc + Math.sign(s2) * b * Math.pow(Math.abs(s2), e)]); } return 'M' + pts.map(([y, z]) => `${Sx(y)} ${Sy(z)}`).join('L') + 'Z'; };
      const inset = body.wall + body.skinClear;
      let q = `<path d="${curve(bsMax.w / 2, bsMax.h / 2)}" class="bodyenv"/><path d="${curve(Math.max(0, bsMax.w / 2 - inset), Math.max(0, bsMax.h / 2 - inset))}" class="bodyinner"/>`;
      for (const it of items) {
        if (it.box.x0 > bsMax.x || it.box.x1 < bsMax.x) continue;
        q += `<rect x="${Sx(it.box.y0)}" y="${Sy(it.box.z1)}" width="${sc * (it.box.y1 - it.box.y0)}" height="${sc * (it.box.z1 - it.box.z0)}" class="secbox ${conflictNames.has(it.c.name) ? 'conflict' : ''}" data-info="${reg(I(it.c.name, `<p>Cut by the section at x = ${mm(bsMax.x)} mm.</p>`))}"/>`;
      }
      section = `<svg viewBox="0 0 ${sw} ${sh}" class="layout section">${q}<text x="6" y="14" class="ptitle">Section at x = ${mm(bsMax.x)} mm (widest)</text></svg>`;
    }
    return `${top}${side}${section ? `<div class="secwrap">${section}<div class="legend">${Object.entries(ZONE_COLOR).map(([k, c]) => `<span class="lg"><i style="background:${c}"></i>${k}</span>`).join('')}<span class="lg"><i class="dash"></i>body inner surface</span><span class="lg">✗ conflict</span></div></div>` : ''}`;
  }

  /* ─────────── mass statement ─────────── */
  function massStatement(ctx, h) {
    const mp = ctx.mp, v = ctx.res.val;
    const subs = Object.entries(mp.bySub).sort((a, b) => b[1] - a[1]);
    const rows = subs.map(([k, m]) => `<tr><td>${esc(k)}</td><td class="num">${f(m * 1000, 4)}</td><td class="num">${f(m / mp.m * 100, 3)} %</td><td><div class="bar" style="width:${Math.min(100, m / mp.m * 100)}%"></div></td></tr>`).join('');
    return `<h3>Mass statement — ${esc((ctx.state.cases.find(c => c.id === ctx.state.activeCase) || {}).name || '')}</h3>
      <table class="kv"><tr><th>Subsystem</th><th>Mass g</th><th>Share</th><th></th></tr>${rows}
      <tr class="total"><td><b>Configuration mass${mp.missingMass.length ? ' (incomplete)' : ''}</b></td><td class="num"><b>${f(mp.m * 1000, 4)}${mp.missingMass.length ? '+?' : ''}</b></td><td></td><td></td></tr>
      <tr><td>Mass-growth allowance (design margin)</td><td class="num">${fin(v.m_growth) ? f(v.m_growth * 1000, 3) : '—'}</td><td class="num">${fin(v.f_growth) ? f(v.f_growth * 100, 3) + ' %' : 'not set'}</td><td></td></tr>
      <tr><td>Configuration + growth</td><td class="num">${fin(v.m_config_growth) ? f(v.m_config_growth * 1000, 4) : '—'}</td><td>${h.dot('m_config_growth')}</td><td></td></tr>
      <tr><td>Unallocated reserve to MTOW (${fin(v.m_mtow) ? f(v.m_mtow, 3) + ' kg' : '?'})</td><td class="num">${fin(v.m_unalloc) ? f(v.m_unalloc * 1000, 3) : '—'}</td><td>${h.dot('m_unalloc')}</td><td></td></tr></table>`;
  }

  /* ─────────── packaging results ─────────── */
  function packagingList(ctx) {
    const pk = ctx.packaging;
    const head = `<div class="kpis"><span class="kpi ${pk.errors ? 'r' : 'g'}"><b>Envelope conflicts</b>${pk.errors ? '✗ ' + pk.errors : '✓ 0'}</span><span class="kpi ${pk.warnings ? 'a' : 'g'}"><b>Warnings</b>${pk.warnings}</span>
      <span class="kpi ${pk.unchecked.length ? 'a' : 'g'}"><b>Not checkable</b>${pk.unchecked.length}</span><span class="kpi ${pk.bodyDefined ? 'g' : 'a'}"><b>Skin check</b>${pk.bodyDefined ? 'on' : '? no body envelope'}</span></div>`;
    const list = pk.conflicts.length ? `<ul class="needed">${pk.conflicts.map(c => `<li class="${c.severity === 'error' ? 'bad' : ''}">${c.severity === 'error' ? '✗' : '!'} <b>${esc(c.type)}</b> — ${esc(c.message)}</li>`).join('')}</ul>` : '<p class="muted">No envelope conflicts among the checked components.</p>';
    const un = pk.unchecked.length ? `<p class="miss">Not checked (need a station and L/W/H): ${pk.unchecked.map(esc).join(', ')}.</p>` : '';
    return `<h3>Component-envelope checks</h3>${head}${list}${un}
      <p class="muted">These are envelope (bounding-volume) checks of overlap, skin clearance, duct intrusion, and connector/wiring/cooling/access/removal zones and adjustable travel. A pass is not proof of assembly feasibility, manufacturability, cooling performance or structural adequacy.</p>`;
  }

  /* ─────────── body editor ─────────── */
  function bodyEditor(ctx) {
    const b = ctx.state.packaging.body;
    const rows = b ? b.stations.map((q, i) => `<tr data-bs="${i}"><td>${i + 1}</td>${['x', 'w', 'h', 'zc'].map(k => `<td><input class="n" data-bf="${k}" value="${mmv(q[k])}"></td>`).join('')}<td><button class="mini" data-act="bsdel">×</button></td></tr>`).join('') : '';
    return `<h3>Centre-body envelope</h3>
      <div class="toolbar"><button class="btn" data-act="bodyfit" title="Fit stations around the placed components and their zones">Fit to layout</button>
      ${b ? `<button class="btn" data-act="bsadd">+ Station</button><button class="btn ghost" data-act="bodyclear">Remove envelope</button>
        <label>exponent <input class="n small" data-bp="exponent" value="${f(b.exponent, 4)}"></label><label>wall <input class="n small" data-bp="wall" value="${mmv(b.wall)}"> mm</label><label>skin clearance <input class="n small" data-bp="skinClear" value="${mmv(b.skinClear)}"> mm</label>
        <label>status <select data-bp="status">${root.Provenance.STATUSES.map(s2 => `<option value="${s2.id}" ${s2.id === b.status ? 'selected' : ''}>${esc(s2.label)}</option>`).join('')}</select></label>` : '<span class="muted">No envelope: the skin check is off and body dimensions come from the component hull.</span>'}</div>
      ${b ? `<table class="comps"><thead><tr><th>#</th><th>x mm</th><th>width mm</th><th>height mm</th><th>centre z mm</th><th></th></tr></thead><tbody>${rows}</tbody></table>
        <p class="muted">Cross-sections are super-ellipses |y/a|^p + |z/b|^p = 1 (p = exponent; 2 = ellipse, larger = boxier), linear between stations.</p>` : ''}`;
  }

  /* ─────────── component table and detail ─────────── */
  function compTable(ctx, h, ui) {
    const st = ctx.state, v = ctx.res.val, mp = ctx.mp;
    const head = st.cases.map(c => `<th title="${esc(c.name)}" class="casecol">${esc(c.name.split(/[ —]/)[0])}<br><small>${esc((c.name.split('—')[1] || '').trim())}</small></th>`).join('');
    const rows = st.components.map(c => {
      const p = CG.position(c, v), on = c.cases[st.activeCase];
      const miss = on && !p, noMass = on && !CG.hasMass(c);
      const tm = CG.hasMass(c) ? CG.total(c) : NaN;
      const mx = on && p && fin(tm) ? tm * p.x * 1e3 : NaN;
      return `<tr data-comp="${c.id}" class="${ui.selComp === c.id ? 'sel' : ''} ${on ? '' : 'off'}">
        ${st.cases.map(k => `<td class="casecol"><input type="checkbox" data-cf="case:${k.id}" ${c.cases[k.id] ? 'checked' : ''}></td>`).join('')}
        <td><input class="t" data-cf="name" value="${esc(c.name)}"></td>
        <td><select data-cf="cat">${CATS.map(k => `<option ${k === c.cat ? 'selected' : ''}>${k}</option>`).join('')}</select></td>
        <td><input class="n qty" data-cf="qty" value="${c.qty || 1}"></td>
        <td><input class="n ${noMass ? 'missing' : ''}" data-cf="mass" value="${CG.hasMass(c) ? f(c.mass * 1000, 5) : ''}" placeholder="?"></td>
        <td class="num">${fin(tm) ? f(tm * 1000, 4) : ''}</td>
        ${c.auto ? `<td colspan="3" class="muted">auto: ${fin(p && p.x) ? mmv(p.x) + ' mm' : '—'}</td>` : ['x', 'y', 'z'].map(k => `<td><input class="n ${miss && !fin(c[k]) ? 'missing' : ''}" data-cf="${k}" value="${mmv(c[k])}" placeholder="?"></td>`).join('')}
        <td class="num">${fin(mx) ? f(mx, 4) : ''}</td>
        ${['L', 'W', 'H'].map(k => `<td><input class="n" data-cf="${k}" value="${mmv(c[k])}" placeholder="–"></td>`).join('')}
        <td class="nowrap">${c.adjustable ? '<span class="tag">adj</span>' : ''}${(c.zones || []).length ? `<span class="tag">${c.zones.length} zone${c.zones.length > 1 ? 's' : ''}</span>` : ''}<button class="mini" data-act="compdetail" title="Shape, orientation, travel, clearances, provenance">⋯</button><button class="mini" data-cdel="${c.id}" title="Delete">×</button></td></tr>`;
    }).join('');
    const tot = mp.complete ? `<tr class="total"><td colspan="${st.cases.length + 4}"><b>Σ active case</b> (${mp.count} items)</td><td class="num"><b>${f(mp.m * 1000, 5)}</b></td><td class="num" colspan="3"><b>x_cg ${f(mp.x * 1000, 4)}</b> · y ${f(mp.y * 1000, 3)} · z ${f(mp.z * 1000, 3)} mm</td><td class="num"><b>${f(mp.moment * 1000, 5)}</b></td><td colspan="4"></td></tr>`
      : `<tr class="total"><td colspan="${st.cases.length + 4}"><b>Σ active case</b></td><td class="num">${f(mp.m * 1000, 5)}${mp.missingMass.length ? '+?' : ''}</td><td colspan="9" class="miss">CG needs every mass and station (${mp.missingMass.length} masses, ${mp.missing.length} stations missing)</td></tr>`;
    return `<table class="comps"><thead><tr>${head}<th>Item</th><th>Category</th><th>Qty</th><th>g each</th><th>g total</th><th>x</th><th>y</th><th>z</th><th>m·x<br><small>kg·mm</small></th><th>L</th><th>W</th><th>H</th><th></th></tr></thead><tbody>${rows}${tot}</tbody></table>`;
  }

  /** Detail editor for one component, shown in the info panel. */
  function compDetail(c, ctx) {
    const sel = (k, opts, cur) => `<select data-cd="${k}">${opts.map(([v2, l]) => `<option value="${v2}" ${v2 === cur ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
    const zones = (c.zones || []).map((z, i) => `<tr data-zi="${i}"><td>${sel('ztype', PK.ZONE_TYPES.map(t => [t, t]), z.type).replace('data-cd', 'data-zf')}</td><td>${sel('zdir', PK.DIRS.map(d => [d, d]), z.dir).replace('data-cd', 'data-zf')}</td><td><input class="n" data-zf="zsize" value="${mmv(z.size)}"> mm</td><td><button class="mini" data-act="zonedel">×</button></td></tr>`).join('');
    return `<div class="prov compdetail" data-compd="${c.id}"><b>${esc(c.name)} — shape, travel, clearances</b>
      <label>Shape ${sel('shape', [['box', 'Box'], ['cylinder', 'Cylinder (L length, W diameter)'], ['reserved', 'Reserved volume']], c.shape || 'box')}</label>
      <label>L runs along ${sel('orient', [['x', 'x (fore-aft)'], ['y', 'y (span)'], ['z', 'z (vertical)']], c.orient || 'x')}</label>
      <label><input type="checkbox" data-cd="adjustable" ${c.adjustable ? 'checked' : ''}> Adjustable position</label>
      <label>Travel x from <input class="n" data-cd="tmin" value="${mmv(c.travel && c.travel.min)}"> to <input class="n" data-cd="tmax" value="${mmv(c.travel && c.travel.max)}"> mm</label>
      <label>Move group <input data-cd="moveGroup" value="${esc(c.moveGroup || '')}" placeholder="items that move together"></label>
      <label><input type="checkbox" data-cd="allowOutside" ${c.allowOutside ? 'checked' : ''}> May pass through the skin (e.g. duct at inlet/nozzle)</label>
      <label>Status ${sel('status', root.Provenance.STATUSES.map(s2 => [s2.id, s2.label]), c.status)}</label>
      <label>Source <input data-cd="source" value="${esc(c.source || '')}"></label>
      <div class="wide"><b>Clearance zones</b><table class="kv"><tr><th>Type</th><th>Face</th><th>Depth</th><th></th></tr>${zones}</table><button class="mini" data-act="zoneadd">+ zone</button></div></div>`;
  }

  /* ─────────── pages ─────────── */
  function massPage(ctx, ui, h) {
    const caseSel = ctx.state.cases.map(c => `<option value="${c.id}" ${c.id === ctx.state.activeCase ? 'selected' : ''}>${esc(c.name)}</option>`).join('');
    const mp = ctx.mp;
    const missing = (mp.missing.length || mp.missingMass.length) ? `<div class="notice">${mp.missingMass.length ? `Mass needed (enter 0 if not fitted): ${mp.missingMass.map(c => `<span class="chip link" data-selcomp="${c.id}">${esc(c.name)}</span>`).join(' ')}. ` : ''}${mp.missing.length ? `Station needed: ${mp.missing.map(c => `<span class="chip link" data-selcomp="${c.id}">${esc(c.name)}</span>`).join(' ')}.` : ''}</div>` : '';
    return `<div class="toolbar"><label>Active case <select id="activeCase">${caseSel}</select></label>
        <button class="btn" data-act="seed" title="Place unplaced components, estimate box sizes, add duct and clearance reservations, and solve the battery station for the target CG">Seed layout</button>
        <button class="btn" data-act="addcomp">+ Item</button><button class="btn" data-act="addduct">+ Reserved volume</button>
        <label>Hull clearance <input class="n small" id="clearance" value="${f(ctx.state.layout.clearance * 1000, 3)}"> mm</label></div>
      ${missing}
      <div class="views">${drawings(ctx, ui.selComp)}</div>
      <div class="grid2"><div>${massStatement(ctx, h)}</div><div>${packagingList(ctx)}</div></div>
      ${bodyEditor(ctx)}
      <h3>Components</h3><p class="muted">Datum: nose plane, x = 0; stations in mm (x aft, y starboard, z up). Mass per unit × quantity. ⋯ opens shape, orientation, travel, clearance zones and provenance.</p>
      ${compTable(ctx, h, ui)}`;
  }

  function cgPage(ctx, ui, h) {
    const v = ctx.res.val, kase = ctx.state.cases.find(c => c.id === ctx.state.activeCase), cfg = ctx.cfg;
    const caseSel = ctx.state.cases.map(c => `<option value="${c.id}" ${c.id === ctx.state.activeCase ? 'selected' : ''}>${esc(c.name)}</option>`).join('');
    const bin = (k, label, title) => `<label title="${title}">${label} <input class="n small ${fin(kase[k]) ? '' : 'missing'}" data-case="${k}" value="${fin(kase[k]) ? f(kase[k] * 1000, 4) : ''}" placeholder="?"></label>`;
    const hasBatt = ctx.state.components.some(c => c.cases[ctx.state.activeCase] && c.cat === 'Battery');
    const pct = x => (x - v.x_LE_MAC) / v.MAC * 100;
    const inside = q => (!fin(v.x_cg_fwd) || q.x >= v.x_cg_fwd - 1e-9) && (!fin(v.x_cg_aft) || q.x <= v.x_cg_aft + 1e-9) && (!fin(v.m_mtow) || q.m <= v.m_mtow + 1e-5);
    const bad = cfg.points.filter(q => !inside(q));
    const cfgTable = cfg.points.length ? `<h3>Configurations (active case) — ${cfg.points.length} generated${bad.length ? `, <span class="bad">✗ ${bad.length} invalid</span>` : ', <span class="st ok">✓ all valid</span>'}</h3>
      <table class="kv"><tr><th>Configuration</th><th>Mass g</th><th>Σm·x kg·mm</th><th>x_cg mm</th><th>% MAC</th><th>SM</th><th>Margin to nearest limit</th><th>y_cg mm</th><th>z_cg mm</th><th></th></tr>
      ${cfg.points.slice().sort((a, b) => a.x - b.x).map(q => { const mg = fin(v.x_cg_fwd) && fin(v.x_cg_aft) ? Math.min(q.x - v.x_cg_fwd, v.x_cg_aft - q.x) / v.MAC * 100 : NaN; return `<tr class="${inside(q) ? '' : 'badrow'}"><td>${esc(q.name)}</td><td class="num">${f(q.m * 1000, 5)}</td><td class="num">${f(q.moment * 1000, 5)}</td><td class="num">${f(q.x * 1000, 4)}</td>
        <td class="num">${fin(v.MAC) ? f(pct(q.x), 3) : '—'}</td><td class="num">${fin(v.x_np) ? f((v.x_np - q.x) / v.MAC * 100, 3) + ' %' : '—'}</td><td class="num">${fin(mg) ? f(mg, 3) + ' % MAC' : '—'}</td><td class="num">${f(q.y * 1000, 3)}</td><td class="num">${f(q.z * 1000, 3)}</td>
        <td>${inside(q) ? '<span class="st ok">✓</span>' : '<span class="st bad">✗ outside</span>'}</td></tr>`; }).join('')}</table>` : '';
    return `<div class="toolbar"><label>Active case <select id="activeCase">${caseSel}</select></label>
        <button class="btn" data-act="balance" title="Move the batteries of the active case so the CG hits the target">Balance with batteries</button>
        <button class="btn" data-act="addcase">+ Loading case</button><button class="btn" data-act="rencase">Rename case</button><button class="btn" data-act="delcase">Delete case</button></div>
      ${hasBatt ? `<div class="toolbar battenv"><b>Battery envelope</b>${bin('battMin', 'Lightest pack g', 'Lightest battery you will fly (per pack)')}${bin('battMax', 'Heaviest pack g', 'Heaviest battery you will fly (per pack)')}${bin('bayFwd', 'Bay fwd x mm', 'Most forward battery CG station (if the batteries have no own travel)')}${bin('bayAft', 'Bay aft x mm', 'Most aft battery CG station')}</div>` : ''}
      <div class="kpis"><span class="kgrp">Longitudinal</span>${h.kpi('m_layout', 'Mass')}${h.kpi('x_cg', 'x_cg')}${h.kpi('xcg_pct', 'x_cg')}${h.kpi('SM', 'SM')}${h.kpi('x_cg_tgt', 'Target')}${h.kpi('dx_batt', 'Move batteries')}${h.kpi('env_pct_fwd', 'Fwd-most')}${h.kpi('env_pct_aft', 'Aft-most')}${h.kpi('cg_margin_min', 'Closest margin')}${h.kpi('m_env_min', 'Lightest')}${h.kpi('m_env_max', 'Heaviest')}</div>
      <div class="kpis"><span class="kgrp">Lateral</span>${h.kpi('y_cg', 'y_cg')}${h.kpi('y_env_max', '|y| worst')}${h.kpi('da_trim_L', 'Roll trim launch')}${h.kpi('da_trim_env', 'Roll trim worst')}
        <span class="kgrp">Vertical</span>${h.kpi('z_cg', 'z_cg')}${h.kpi('dz_T', 'Thrust above CG')}${h.kpi('ddelta_T_L', 'Δδ power launch')}${h.kpi('eps_p', 'Princ. axis')}</div>
      <div class="chart">${root.Views.envelopeChart(ctx, root.Engine.cases(ctx.state), cfg)}</div>
      ${cfgTable}`;
  }

  root.LayoutView = { massPage, cgPage, compDetail, drawings, CATS };
})(this);
