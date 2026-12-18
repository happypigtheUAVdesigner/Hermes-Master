/* Hermes Designer UI. */
(function () {
  'use strict';
  const { Model: M, Solver, Engine, Units: U, Views, Charts, CG, Defaults, Persistence, Provenance: Prov, Validation, SensitivityCalc } = window;
  const $ = (s, el) => (el || document).querySelector(s);
  const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
  const esc = Charts.esc;
  const fin = x => typeof x === 'number' && isFinite(x);
  const f = (x, s) => U.fmt(x, s || 4);
  const bridge = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.bridge;

  /* ─────────── state & persistence ─────────── */
  // macOS app: the Swift shell injects the saved text and, for anything that is not schema v3, has already
  // copied the file to Application Support/Hermes Designer/Backups before the page loaded.
  const memStore = () => { let t = null; return { read: () => t, write: x => { t = x; }, backup: () => { throw new Error('no storage'); } }; };
  const store = bridge ? {
    read: () => (typeof window.__HERMES_SAVED_TEXT__ === 'string' ? window.__HERMES_SAVED_TEXT__ : null),
    write: text => bridge.postMessage({ action: 'save', data: text }),
    backup: () => { if (window.__HERMES_BACKUP__) return window.__HERMES_BACKUP__; throw new Error('native backup missing'); },
  } : (() => { try { localStorage.getItem('x'); return Persistence.localStore(localStorage); } catch (e) { return memStore(); } })();
  const loaded = Persistence.load(store);
  let state = loaded.state;
  let persistAllowed = loaded.persistAllowed;
  let banner = loaded.message ? { level: loaded.level, message: loaded.message, changes: loaded.changes } : null;
  let ctx = null;
  const ui = { tab: 'verify', filter: 'all', search: '', wsUnit: 'N/m²', extend: false, sel: null, collapsed: {}, selComp: null };

  let saveTimer = null;
  function save() {
    clearTimeout(saveTimer);
    if (!persistAllowed) { $('#saved').textContent = 'Not saving — see banner'; return; }
    saveTimer = setTimeout(() => {
      try {
        store.write(Persistence.serialize(state));
        $('#saved').textContent = 'Saved';
      } catch (e) { $('#saved').textContent = 'Save failed: ' + e.message; }
      setTimeout(() => { if ($('#saved').textContent === 'Saved') $('#saved').textContent = ''; }, 1200);
    }, 300);
  }
  window.HermesApp = {
    importJSON(text) {
      try {
        const r = Persistence.importText(text);
        state = r.state; buildList(); update(); save();
        if (r.from === 2) { banner = { level: 'info', message: 'Imported a schema v2 project and upgraded it to v3. The file you opened was not modified.', changes: r.changes }; renderBanner(); }
        toast('Design loaded');
      } catch (e) { toast('Import failed: ' + e.message + ' Your current project is unchanged.'); }
    },
  };
  function exportFile(name, content, kind) {
    if (bridge) { bridge.postMessage({ action: 'export', name, data: content, kind }); return; }
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([content], { type: 'text/plain' }));
    a.download = name; a.click();
  }

  /* ─────────── compute ─────────── */
  function compute() {
    Charts.clearRegistry();
    const r = Engine.run(state);
    ctx = Object.assign({ state }, r); // every engine result (res, mp, cfg, conf, invalid, level, mission, packaging, trim …)
    ctx.reqs = window.Requirements.evaluate(state, r);
  }
  const unitOf = id => state.units[id] || M.byId[id].unit;
  function disp(id, x) { const d = M.byId[id]; return U.toDisplay(x, d.dim, unitOf(id)); }
  /** Significant figures: inputs as entered; results by the weakest evidence behind them (or the variable's own override). */
  function sigOf(id) {
    if (state.inputs[id]) return 6;
    const d = M.byId[id];
    if (d && d.sig) return d.sig;
    const c = ctx.conf[id];
    return Prov.sigFigs(c ? c.rank : null);
  }
  const fmtVar = (id, x) => f(disp(id, x), sigOf(id));
  const SHORT = { specified: 'spec', assumed: 'assumed', estimated: 'est.', calculated: 'calc', manufacturer: 'mfr', measured: 'meas.', cad: 'CAD', ground: 'ground', flight: 'flight' };
  const today = () => new Date().toISOString().slice(0, 10);
  const rating = id => { const d = M.byId[id], x = ctx.res.val[id]; return fin(x) && d.rate ? d.rate(ctx.res.val) : null; };

  /* ─────────── variable list ─────────── */
  function buildList() {
    const host = $('#varlist');
    host.innerHTML = M.GROUPS.map(([g, title]) => {
      const rows = M.VARS.filter(v => v.group === g).map(v => {
        const units = U.unitsFor(v.dim);
        const sel = units.length > 1
          ? `<select class="unit" data-id="${v.id}">${units.map(u => `<option ${u[0] === unitOf(v.id) ? 'selected' : ''}>${u[0]}</option>`).join('')}</select>`
          : `<span class="unit">${esc(units[0][0])}</span>`;
        return `<div class="row" data-id="${v.id}"><span class="dot"></span><span class="sym" title="${esc(v.sym)}">${esc(v.sym)}</span><span class="name" title="${esc(v.name)}">${esc(v.name)}</span>
          <input class="val" data-id="${v.id}" spellcheck="false" autocomplete="off">${sel}<span class="src"></span><span class="act"></span></div>`;
      }).join('');
      return `<section class="grp" data-group="${g}"><h3 data-group="${g}"><span class="caret">▾</span>${esc(title)}<span class="gstat"></span></h3><div class="rows">${rows}</div></section>`;
    }).join('');
  }

  function refreshList() {
    const q = ui.search.trim().toLowerCase();
    for (const row of $$('#varlist .row')) {
      const id = row.dataset.id, d = M.byId[id];
      const x = ctx.res.val[id], s = ctx.res.src[id];
      const rec = state.inputs[id];
      const isIn = rec !== undefined;
      const bad = ctx.invalid[id];
      const inp = $('.val', row);
      const shown = bad ? rec.value : x;
      if (document.activeElement !== inp) inp.value = fin(shown) ? fmtVar(id, shown).replace(/×10(.*)$/, m => 'e' + toPlainExp(m)) : '';
      inp.placeholder = fin(x) ? '' : 'missing';
      inp.disabled = !!d.readonly;
      inp.classList.toggle('isinput', isIn && !bad);
      inp.classList.toggle('invalid', !!bad);
      inp.classList.toggle('missing', !fin(x) && !bad);
      const r = rating(id);
      $('.dot', row).className = 'dot ' + (r ? r[0] : '');
      $('.dot', row).title = r ? r[1] : '';
      const conflict = ctx.res.conflicts.some(c => c.out === id);
      let srcTxt = '', srcCls = '';
      const cf = ctx.conf[id];
      const low = cf && cf.lowFidelity.length ? '⚠ ' : '';
      if (bad) { srcTxt = 'invalid'; srcCls = 'bad'; }
      else if (conflict) { srcTxt = 'conflict'; srcCls = 'bad'; }
      else if (!s) { srcTxt = ctx.res.fail[id] ? 'error' : 'missing'; srcCls = ctx.res.fail[id] ? 'bad' : 'miss'; }
      else if (s.type === 'input') { srcTxt = 'input · ' + SHORT[rec.status]; srcCls = 'in'; }
      else if (s.type === 'layout') { srcTxt = 'layout'; srcCls = 'lay'; }
      else if (s.type === 'engine') { srcTxt = s.note || 'engine'; srcCls = 'lay'; }
      else { srcTxt = low + (s.note ? s.note : s.rule); srcCls = low ? 'fb' : (s.note ? 'fb' : 'eq'); }
      const src = $('.src', row); src.textContent = srcTxt; src.className = 'src ' + srcCls;
      let act = '';
      if (d.readonly) act = '';
      else if (isIn && M.rules.some(r2 => r2.out === id)) act = `<button class="mini" data-clear="${id}" title="Remove input and let it be calculated">×</button>`;
      else if (isIn) act = `<button class="mini" data-clear="${id}" title="Clear input">×</button>`;
      else if (!fin(x) && d.sug) act = `<button class="mini sug" data-sug="${id}" title="${esc(d.sug[1])}">use ${f(U.toDisplay(d.sug[0], d.dim, unitOf(id)), 4)}</button>`;
      const actEl = $('.act', row);
      if (actEl.innerHTML !== act) actEl.innerHTML = act;
      row.classList.toggle('selected', ui.sel === id);
      let show = true;
      if (ui.filter === 'inputs') show = isIn;
      else if (ui.filter === 'missing') show = !fin(x);
      else if (ui.filter === 'issues') show = !!bad || conflict || !!ctx.res.fail[id] || (r && r[0] !== 'g');
      if (q) show = show && (d.name.toLowerCase().includes(q) || d.sym.toLowerCase().includes(q) || id.toLowerCase().includes(q) || (d.desc || '').toLowerCase().includes(q));
      row.style.display = show ? '' : 'none';
    }
    for (const sec of $$('#varlist .grp')) {
      const g = sec.dataset.group;
      const vs = M.VARS.filter(v => v.group === g);
      const solved = vs.filter(v => fin(ctx.res.val[v.id])).length;
      const bad = vs.filter(v => { const r = rating(v.id); return r && r[0] === 'r'; }).length;
      $('.gstat', sec).innerHTML = `${solved}/${vs.length}${bad ? ` <span class="dot r"></span>${bad}` : ''}`;
      const anyVisible = $$('.row', sec).some(r => r.style.display !== 'none');
      sec.style.display = anyVisible ? '' : 'none';
      sec.classList.toggle('collapsed', !!ui.collapsed[g] && !q && ui.filter === 'all');
    }
  }
  const toPlainExp = m => m.replace('×10', '').replace(/[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]/g, c => ({ '⁻': '-', '⁰': '0', '¹': '1', '²': '2', '³': '3', '⁴': '4', '⁵': '5', '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9' })[c]);

  /* ─────────── status bar ─────────── */
  function refreshStatus() {
    const v = ctx.res.val;
    const chip = (id, label, txt) => {
      const r = rating(id);
      return `<span class="kpi ${r ? r[0] : ''}" data-var="${id}"><b>${label}</b>${txt}</span>`;
    };
    const missing = M.VARS.filter(d => !fin(v[d.id])).length;
    const nc = ctx.res.conflicts.length;
    $('#status').innerHTML = [
      chip('V_max', 'V_max', fin(v.V_max) ? `${f(v.V_max * 3.6, 3)} km/h` : '—'),
      chip('Vs', 'V_stall', fin(v.Vs) ? `${f(v.Vs, 3)} m/s` : '—'),
      chip('SM', 'SM', fin(v.SM) ? `${f(v.SM * 100, 3)} %` : '—'),
      chip('TW_margin', 'T/W margin', fin(v.TW_margin) ? f(v.TW_margin, 3) : '—'),
      chip('E_margin', 'Energy margin', fin(v.E_margin) ? `${fmtVar('E_margin', v.E_margin)} ${unitOf('E_margin')}` : '—'),
      chip('m_unalloc', 'Mass left', fin(v.m_unalloc) ? `${f(v.m_unalloc * 1000, 3)} g` : '—'),
      `<span class="kpi ${{ pass: 'g', warning: 'a', fail: 'r', unknown: 'a' }[ctx.reqs.overall]}" data-tab="verify"><b>Requirements</b>${{ pass: '✓', warning: '!', fail: '✗', unknown: '?' }[ctx.reqs.overall]} ${ctx.reqs.count.fail} fail · ${ctx.reqs.count.unknown} unknown</span>`,
      `<span class="kpi ${missing ? 'a' : 'g'}" data-tab="missing"><b>Unsolved</b>${missing}</span>`,
      `<span class="kpi ${nc ? 'r' : 'g'}" data-tab="missing"><b>Conflicts</b>${nc}</span>`,
      Object.keys(ctx.invalid).length ? `<span class="kpi r" data-tab="missing"><b>Invalid inputs</b>${Object.keys(ctx.invalid).length}</span>` : '',
    ].join('') + `<div class="settings">
      <label title="Which mass performance, stall, launch and loads use">Analysis mass <select data-analysis="massBasis">
        <option value="mtow" ${state.analysis.massBasis === 'mtow' ? 'selected' : ''}>MTOW requirement (${fin(v.m_mtow) ? f(v.m_mtow, 4) + ' kg' : '—'})</option>
        <option value="configuration" ${state.analysis.massBasis === 'configuration' ? 'selected' : ''}>Active configuration (${fin(ctx.mp.m) && !ctx.mp.missingMass.length ? f(ctx.mp.m, 4) + ' kg' : 'incomplete'})</option>
        <option value="configurationGrowth" ${state.analysis.massBasis === 'configurationGrowth' ? 'selected' : ''}>Configuration + growth</option></select></label>
      <label title="How the aircraft takes off">Take-off <select data-analysis="launchMode">
        <option value="vtol" ${state.analysis.launchMode === 'vtol' ? 'selected' : ''}>Vertical (tail-sitter, T/W only)</option>
        <option value="catapult" ${state.analysis.launchMode === 'catapult' ? 'selected' : ''}>Catapult</option></select></label>
      <label title="Legacy non-lifting-fuselage correction; not valid for a blended centre-body without justification"><input type="checkbox" data-analysis="npBodyCorrection" ${state.analysis.npBodyCorrection ? 'checked' : ''}> Legacy body NP correction</label>
      <span class="muted">${esc(state.project.name)} v${esc(state.project.version)} · schema ${state.schema} · model ${esc(state.modelVersion)}</span></div>`;
  }

  /* ─────────── info panel ─────────── */
  function showVarInfo(id) {
    ui.sel = id;
    const d = M.byId[id], v = ctx.res.val, x = v[id], s = ctx.res.src[id];
    const sg = sigOf(id);
    const all = fin(x) ? U.unitsFor(d.dim).map(u => `${f(U.toDisplay(x, d.dim, u[0]), sg)} ${u[0]}`).join(' · ') : '<span class="miss">not solved</span>';
    const chipV = k => `<span class="chip link" data-var="${k}">${esc(M.byId[k] ? M.byId[k].sym : k)}${fin(v[k]) ? ' = ' + (M.byId[k] ? fmtVar(k, v[k]) + ' ' + unitOf(k) : f(v[k], 4)) : ' <i>?</i>'}</span>`;
    const rec = state.inputs[id];
    let how = '';
    if (ctx.invalid[id]) how = failHtml(ctx.invalid[id], 'Invalid input — not used in any calculation');
    else if (s && s.type === 'input') how = provEditor(id, rec);
    else if (s && s.type === 'layout') how = '<p><b>Source:</b> component layout (Mass & CG tab); confidence follows the weakest component status.</p>';
    else if (s && s.type === 'engine') how = `<p><b>Source:</b> ${esc(s.note || 'engine')}. Change it with the Analysis mass selector at the top of the list.</p>`;
    else if (s) {
      const r = M.ruleById[s.rule];
      how = `<p><b>Solved by ${r.id}:</b> <code>${esc(r.eq)}</code>${s.note ? ` <span class="tag">${esc(s.note)}</span>` : ''}</p><p>${r.inp.map(chipV).join(' ')}</p>`;
    } else {
      const opts = Solver.missingFor(M, ctx.res, id).slice(0, 4);
      how = (ctx.res.fail[id] ? failHtml(ctx.res.fail[id], 'Calculation failed') : '<p class="miss"><b>Not solved.</b> Enter it directly, or provide the missing inputs of one of these equations:</p>') +
        opts.map(o => `<p><code>${esc(o.rule.eq)}</code> needs ${o.missing.map(chipV).join(' ')}</p>`).join('') +
        (d.sug ? `<p><button class="btn" data-sug="${id}">Use suggested ${f(U.toDisplay(d.sug[0], d.dim, unitOf(id)))} ${unitOf(id)}</button> <span class="muted">${esc(d.sug[1])}</span></p>` : '');
    }
    const conflict = ctx.res.conflicts.filter(c => c.out === id).map(c => `<p class="bad"><b>Conflict:</b> ${esc(M.ruleById[c.rule].eq)} gives ${f(disp(id, c.calc))} ${unitOf(id)} but the value is ${f(disp(id, c.have))}. The inputs over-constrain this: remove one.</p>`).join('');
    const cmp = ctx.res.comparisons.filter(c => c.out === id).map(c => `<p class="muted">Alternative estimate (${esc(M.ruleById[c.rule].eq)}): ${f(disp(id, c.calc))} ${unitOf(id)} (${f(c.diff * 100, 2)} % different).</p>`).join('');
    const alts = M.rules.filter(r => r.out === id && (!s || r.id !== s.rule)).map(r => `<li><code>${esc(r.eq)}</code></li>`).join('');
    const used = [...new Set(M.rules.filter(r => r.inp.includes(id)).map(r => r.out))].map(chipV).join(' ');
    const r = rating(id);
    const cf = ctx.conf[id];
    const confHtml = s && s.type !== 'input' && cf ? `<p class="conf"><b>Confidence:</b> ${cf.rank === null ? 'exact (depends only on specified requirements/design values)' : esc(Prov.rankLabel(cf.rank))}
        ${cf.weakest.length ? ` — weakest input${cf.weakest.length > 1 ? 's' : ''}: ${cf.weakest.slice(0, 6).map(chipV).join(' ')}` : ''}. Shown to ${sg} significant figures.</p>` : '';
    const fid = cf && cf.lowFidelity.length ? `<div class="fidwarn">⚠ Uses model(s) whose validity for this low-aspect-ratio BWB is not established:<ul>${cf.lowFidelity.map(k => `<li><b>${esc(k)}</b> <code>${esc(M.ruleById[k].eq)}</code> — ${esc(M.ruleById[k].limitation || '')}</li>`).join('')}</ul></div>` : '';
    $('#info').innerHTML = `<h2>${esc(d.name)} <span class="sym">${esc(d.sym)}</span></h2>
      <div class="big">${all}</div>
      ${r ? `<p class="rate ${r[0]}"><span class="dot ${r[0]}"></span>${r[0] === 'r' ? '✗ ' : r[0] === 'a' ? '! ' : '✓ '}${esc(r[1])}</p>` : ''}
      ${fid}${confHtml}
      <p>${esc(d.desc || '')}</p>
      ${d.hs ? `<p class="hs"><b>High-speed:</b> ${esc(d.hs)}</p>` : ''}
      ${how}${conflict}${cmp}
      ${alts ? `<details><summary>Other equations for this value</summary><ul>${alts}</ul></details>` : ''}
      ${used ? `<details open><summary>Feeds into</summary><p>${used}</p></details>` : ''}`;
    refreshList();
  }
  function failHtml(fl, title) {
    return `<div class="failbox"><b>${esc(title)}</b> <code>${esc(fl.code)}</code><p>${esc(fl.message)}</p>${fl.suggestion ? `<p><b>Suggested correction:</b> ${esc(fl.suggestion)}</p>` : ''}</div>`;
  }
  function provEditor(id, rec) {
    const d = M.byId[id], u = unitOf(id);
    const lo = rec.uncertainty && fin(rec.uncertainty.low) ? f(disp(id, rec.uncertainty.low), 6) : '';
    const hi = rec.uncertainty && fin(rec.uncertainty.high) ? f(disp(id, rec.uncertainty.high), 6) : '';
    return `<div class="prov" data-prov="${id}"><b>Your input — provenance</b>
      <label>Status <select data-pf="status">${Prov.STATUSES.map(st => `<option value="${st.id}" ${st.id === rec.status ? 'selected' : ''}>${esc(st.label)}</option>`).join('')}</select></label>
      <label>Source <input data-pf="source" value="${esc(rec.source || '')}" placeholder="e.g. datasheet, test report"></label>
      <label>Reference / URL <input data-pf="ref" value="${esc(rec.ref || '')}"></label>
      <label>Date <input type="date" data-pf="date" value="${esc(rec.date || '')}"></label>
      <label>Uncertainty low <input data-pf="low" class="n" value="${lo}" placeholder="—"> high <input data-pf="high" class="n" value="${hi}" placeholder="—"> ${esc(u)}</label>
      <label>Applies to <select data-pf="config"><option value="">All configurations</option>${state.cases.map(c => `<option value="${c.id}" ${rec.config === c.id ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></label>
      <label class="wide">Notes <textarea data-pf="notes" rows="2">${esc(rec.notes || '')}</textarea></label>
      ${d.kind === 'requirement' ? '<p class="muted">Requirements are "specified": they define the target and do not lower the confidence of results.</p>' : ''}</div>`;
  }
  function editProv(id, field, el) {
    const rec = state.inputs[id]; if (!rec) return;
    if (field === 'low' || field === 'high') {
      const pr = U.parse(el.value);
      rec.uncertainty = rec.uncertainty || { low: null, high: null };
      if (pr.empty) rec.uncertainty[field] = null;
      else if (pr.error) { toast(pr.error); return; }
      else rec.uncertainty[field] = U.fromDisplay(pr.value, M.byId[id].dim, unitOf(id));
      const { low, high } = rec.uncertainty;
      if ((fin(low) && low > rec.value) || (fin(high) && high < rec.value)) toast('Note: the nominal value lies outside the low–high range.');
    } else if (field === 'config') rec.config = el.value || null;
    else rec[field] = el.value;
    save(); update();
  }
  function renderBanner() {
    const el = $('#banner');
    if (!banner) { el.innerHTML = ''; el.className = ''; return; }
    el.className = 'banner ' + banner.level;
    el.innerHTML = `<b>${banner.level === 'error' ? '✗' : 'ℹ'}</b> ${esc(banner.message)}${banner.changes && banner.changes.length ? ` <details><summary>${banner.changes.length} changes</summary><ul>${banner.changes.map(c => `<li>${esc(c)}</li>`).join('')}</ul></details>` : ''} <button class="mini" data-act="dismissbanner">Dismiss</button>`;
  }
  function showInfo(info) {
    $('#info').innerHTML = `<h2>${esc(info.title)}</h2>${info.body}`;
  }

  /* ─────────── tabs ─────────── */
  const TABS = [
    ['req', '1 Requirements'], ['geo', '2 Geometry'], ['polar', '3 Aerodynamics'], ['constraint', '4 Constraint diagram'], ['prop', '5 Propulsion & electrical'],
    ['mass', '6 Mass & packaging'], ['cg', '7 CG envelope'], ['stab', '8 Stability & trim'], ['vn', '9 Structures'], ['mission', '10 Mission performance'],
    ['trade', '11 Trade studies'], ['verify', '12 Verification'], ['report', '13 Reports & export'],
  ];
  const TAB_ALIAS = { missing: 'verify', eq: 'report', opt: 'trade', layout: 'mass' };
  function renderTab() {
    if (ui.tab === 'trade' && !state.trades.defs.length) { state.trades.defs.push(window.TradeCalc.defaultDef(ctx.res.val)); save(); }
    $$('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === ui.tab));
    const view = $('#view');
    let html = '';
    try {
      switch (ui.tab) {
        case 'constraint': html = Views.constraint(ctx, ui); break;
        case 'polar': html = Views.polar(ctx) + `<h3>Aerodynamic assumptions in use</h3><p class="muted">Low-fidelity relations are marked; override any value with an imported or measured one (it then becomes an input with its own provenance).</p><table class="kv">${['CD0', 'K', 'e', 'CLmax', 'Cl_max2D', 'CLa', 'eta_a', 'M', 'M_crit', 'M_dd', 'Re_MAC', 'k_misc', 'k_lam'].filter(id => M.byId[id]).map(id => Views.varRow(ctx, id)).join('')}</table>`; break;
        case 'mission': html = window.MissionView.render(ctx); break;
        case 'prop': html = window.PropulsionView.render(ctx); break;
        case 'vn': html = window.StructuresView.render(ctx); break;
        case 'mass': html = window.LayoutView.massPage(ctx, ui, layoutHelpers); break;
        case 'cg': html = window.LayoutView.cgPage(ctx, ui, layoutHelpers); break;
        case 'stab': html = window.StabilityView.render(ctx, ui); break;
        case 'geo': html = window.GeometryView.render(ctx, ui); break;
        case 'req': html = window.RequirementsView.requirementsPage(ctx); break;
        case 'verify': html = window.RequirementsView.dashboard(ctx, `<h2>Inputs, conflicts and checks</h2>${missingTab()}`); break;
        case 'trade': html = window.ReportView.variants(ctx, ui) + `<h2>Trade study</h2>` + window.TradeView.render(ctx, ui) + `<h2>High-speed optimiser</h2>${optimiserTab()}`; break;
        case 'report': html = window.ReportView.render(ctx, ui) + `<h2>Equation reference</h2>${equationsTab()}`; break;
      }
      html = window.RequirementsView.strip(ctx, ui.tab) + html;
    } catch (e) { html = `<div class="notice bad">View error: ${esc(e.message)}</div>`; console.error(e); }
    const scroll = view.scrollTop;
    view.innerHTML = html;
    view.scrollTop = scroll;
    if (ui.tab === 'verify') scheduleUnlock();
  }

  /* ─────────── mass, packaging & CG pages ─────────── */
  const layoutHelpers = {
    kpi: (id, label) => `<span class="kpi ${(rating(id) || [''])[0]}" data-var="${id}"><b>${label}</b>${fin(ctx.res.val[id]) ? fmtVar(id, ctx.res.val[id]) + ' ' + unitOf(id) : '—'}</span>`,
    dot: id => { const r = rating(id); return r ? `<span class="dot ${r[0]}"></span> ${r[0] === 'r' ? '✗' : r[0] === 'a' ? '!' : '✓'}` : ''; },
  };
  function showCompDetail(id) {
    const c = state.components.find(k => k.id === id);
    if (!c) return;
    ui.selComp = id; ui.detailComp = id; ui.sel = null;
    showInfo({ title: `Component: ${c.name}`, body: window.LayoutView.compDetail(c, ctx) });
  }
  function editCompDetail(id, field, el) {
    const c = state.components.find(k => k.id === id);
    if (!c) return;
    if (field === 'adjustable' || field === 'allowOutside') c[field] = el.checked;
    else if (field === 'tmin' || field === 'tmax') {
      const pr = U.parse(el.value);
      if (pr.error) { toast(pr.error); return; }
      const val = pr.empty ? null : pr.value / 1000;
      if (val !== null && Math.abs(val) > 5) { toast('✗ Travel station more than 5 m from the datum.'); return; }
      c.travel = Object.assign({ min: null, max: null }, c.travel || {});
      c.travel[field === 'tmin' ? 'min' : 'max'] = val;
    } else c[field] = el.value;
    save(); update(); showCompDetail(id);
  }
  function editZone(id, idx, field, el) {
    const c = state.components.find(k => k.id === id);
    if (!c || !c.zones || !c.zones[idx]) return;
    const z = c.zones[idx];
    if (field === 'ztype') z.type = el.value;
    else if (field === 'zdir') z.dir = el.value;
    else {
      const pr = U.parse(el.value);
      if (pr.error || pr.empty || pr.value <= 0) { toast('✗ Zone depth must be a positive number of mm.'); showCompDetail(id); return; }
      z.size = pr.value / 1000;
    }
    save(); update(); showCompDetail(id);
  }
  function editBody(idx, field, el) {
    const b = state.packaging.body;
    if (!b) return;
    const pr = U.parse(el.value);
    if (pr.error || pr.empty) { toast('✗ Enter a number.'); renderTab(); return; }
    const val = pr.value / 1000;
    if (field !== 'zc' && field !== 'x' && val <= 0) { toast('✗ Width and height must be positive.'); renderTab(); return; }
    b.stations[idx][field] = val;
    b.stations.sort((a, c) => a.x - c.x);
    b.status = b.status === 'estimated' ? 'assumed' : b.status; b.source = b.source && b.source.startsWith('Fitted') ? 'Fitted to layout, then edited' : b.source;
    save(); update();
  }
  function editBodyParam(field, el) {
    const b = state.packaging.body;
    if (!b) return;
    if (field === 'status') b.status = el.value;
    else {
      const pr = U.parse(el.value);
      if (pr.error || pr.empty) { toast('✗ Enter a number.'); renderTab(); return; }
      if (field === 'exponent') { if (pr.value < 1.5 || pr.value > 10) { toast('✗ Exponent must be 1.5–10 (2 = ellipse).'); renderTab(); return; } b.exponent = pr.value; }
      else { if (pr.value < 0) { toast('✗ Must be ≥ 0.'); renderTab(); return; } b[field] = pr.value / 1000; }
    }
    save(); update();
  }

  function editComp(id, field, raw, el) {
    const c = state.components.find(k => k.id === id);
    if (!c) return;
    if (field.startsWith('case:')) c.cases[field.slice(5)] = el.checked;
    else if (field === 'rel') c.releasable = el.checked;
    else if (field === 'qty') {
      const pr = U.parse(raw);
      if (pr.error || pr.empty || !Number.isInteger(pr.value) || pr.value < 1) { toast('✗ Quantity must be a whole number ≥ 1.'); renderTab(); return; }
      c.qty = pr.value;
    }
    else if (field === 'name') c.name = raw;
    else if (field === 'cat') c.cat = raw;
    else {
      const pr = U.parse(raw);
      if (pr.error) { toast(pr.error); renderTab(); return; }
      const val = pr.empty ? null : pr.value / 1000;
      const fl = Validation.componentField(field, val);
      if (fl) { toast(`✗ ${fl.message} ${fl.suggestion || ''}`); renderTab(); return; }
      if (fl === null && field === 'x' && val !== null && val < 0) toast('Note: this station is ahead of the nose datum (x < 0).');
      c[field] = val;
    }
    save(); update();
  }

  /* ─────────── mission segments ─────────── */
  const SEG_CONV = { V: x => x / 3.6, distance: x => x * 1000 };
  function editSegment(id, field, el) {
    const s = state.mission.segments.find(k => k.id === id);
    if (!s) return;
    if (field === 'name' || field === 'kind' || field === 'speedMode') s[field] = el.value;
    else {
      const pr = U.parse(el.value);
      if (pr.error) { toast(pr.error); renderTab(); return; }
      const val = pr.empty ? null : (SEG_CONV[field] ? SEG_CONV[field](pr.value) : pr.value);
      if (val !== null && (val < 0 || (field !== 'h' && val === 0))) { toast(`✗ ${field} must be positive.`); renderTab(); return; }
      if (field === 'n' && val !== null && val < 1) { toast('✗ Load factor must be ≥ 1 g.'); renderTab(); return; }
      if (field === 'h' && val !== null && val > 11000) { toast('✗ Altitude outside the ISA troposphere model (≤ 11 000 m).'); renderTab(); return; }
      s[field] = val;
    }
    save(); update();
  }
  function editSweep(field, el) {
    const sw = state.mission.sweep, pr = U.parse(el.value);
    if (pr.error) { toast(pr.error); renderTab(); return; }
    let val = pr.empty ? null : pr.value;
    if (val !== null && field !== 'h' && val <= 0) { toast('✗ Must be positive.'); renderTab(); return; }
    if (field === 'Vmin' || field === 'Vmax') val = val === null ? null : val / 3.6;
    if (field === 'n') val = val === null ? 120 : Math.max(10, Math.min(400, Math.round(val)));
    sw[field] = val;
    if (fin(sw.Vmin) && fin(sw.Vmax) && sw.Vmin >= sw.Vmax) { toast('✗ V min must be below V max.'); sw[field] = null; }
    save(); renderTab();
  }
  function segAction(a, id) {
    const L = state.mission.segments, i = L.findIndex(s => s.id === id);
    if (a === 'segdel' && i >= 0) L.splice(i, 1);
    if (a === 'segup' && i > 0) [L[i - 1], L[i]] = [L[i], L[i - 1]];
    if (a === 'segdown' && i >= 0 && i < L.length - 1) [L[i + 1], L[i]] = [L[i], L[i + 1]];
    if (a === 'segadd') L.push({ id: 's' + Date.now().toString(36), name: 'New segment', kind: 'cruise', speedMode: 'value', V: 40, k: null, h: null, duration: 60, distance: null, dh: null, roc: null, n: null });
    if (a === 'segreset' && confirm('Replace the mission with the default Hermes mission?')) state.mission.segments = window.MissionCalc.defaults();
    save(); update();
  }

  /* ─────────── neutral-point source ─────────── */
  const NP_STATUS = { user: 'assumed', avl: 'calculated', xflr5: 'calculated', other: 'calculated', test: 'ground' };
  const NP_LABEL = { user: 'User-entered neutral point', avl: 'AVL', xflr5: 'XFLR5', other: 'Other aerodynamic analysis', test: 'Test-derived' };
  const NP_IDS = ['x_np', 'CLa', 'CL_de', 'x_e', 'Cm0_w'];
  function clearNP() { for (const k of NP_IDS) if (state.inputs[k] && /^\[NP\]/.test(state.inputs[k].source)) delete state.inputs[k]; }
  function setNP(id, si, src, extra) {
    state.inputs[id] = Prov.record(si, Object.assign({ status: NP_STATUS[src], source: `[NP] ${NP_LABEL[src]}`, date: today() }, extra || {}));
  }
  function editStruct(path, el) {
    const keys = path.split('.'), last = keys.pop();
    let o = state.structure; for (const k of keys) o = o[k];
    if (el.tagName === 'SELECT' || el.dataset.text) o[last] = el.value;
    else {
      const pr = U.parse(el.value);
      if (pr.error) { toast('✗ ' + pr.error); renderTab(); return; }
      if (pr.empty) { if (/^mounts\./.test(path)) o[last] = null; else { toast('✗ A value is required.'); renderTab(); return; } }
      else {
        const x = pr.value * Number(el.dataset.scale || 1);
        if (!(x > 0)) { toast('✗ Enter a positive value.'); renderTab(); return; }
        if (path === 'spar.t' && x * 2 >= state.structure.spar.D) { toast('✗ The wall must be thinner than half the tube diameter.'); renderTab(); return; }
        if ((path === 'spar.xc' || path === 'spar.depthFrac') && x > 1) { toast('✗ Enter a percentage up to 100.'); renderTab(); return; }
        o[last] = x;
      }
    }
    save(); update();
  }
  function editMaterial(i, field, el) {
    const m = state.structure.materials[i];
    if (field === 'name' || field === 'source' || field === 'status') m[field] = el.value;
    else {
      const pr = U.parse(el.value);
      if (pr.error || pr.empty) { m[field] = NaN; if (pr.error) toast('✗ ' + pr.error); }
      else if (!(pr.value > 0)) { toast('✗ Material properties must be positive.'); renderTab(); return; }
      else m[field] = pr.value * Number(el.dataset.scale || 1);
    }
    save(); update();
  }
  /** Exact values at a clicked chart position: cursor coordinates, each curve at that x, and the nearest data point. */
  function plotReadout(svg, e) {
    const P = Charts.registry.get(svg.dataset.plot).plot;
    const ctm = svg.getScreenCTM(); if (!ctm) return null;
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse());
    const { w, h, m } = P, X0 = m.l, X1 = w - m.r, Y0 = m.t, Y1 = h - m.b;
    if (pt.x < X0 || pt.x > X1 || pt.y < Y0 || pt.y > Y1) return null;
    const fx = px => P.x[0] + (px - X0) / (X1 - X0) * (P.x[1] - P.x[0]);
    const fy = (py, a) => a[0] + (Y1 - py) / (Y1 - Y0) * (a[1] - a[0]);
    const sx = x => X0 + (x - P.x[0]) / (P.x[1] - P.x[0]) * (X1 - X0);
    const sy = (y, a) => Y1 - (y - a[0]) / (a[1] - a[0]) * (Y1 - Y0);
    const x = fx(pt.x), y = fy(pt.y, P.y), y2 = P.y2 ? fy(pt.y, P.y2) : null;
    const g4 = v => (Number.isFinite(v) ? U.fmt(v, 5) : '—');
    // each curve at the clicked x (linear interpolation where the curve spans that x), and the nearest plotted point
    let near = null;
    const rows = [];
    for (const s of P.series) {
      const ax = s.axis2 && P.y2 ? P.y2 : P.y;
      for (const p of s.pts) { const d = Math.hypot(sx(p[0]) - pt.x, sy(p[1], ax) - pt.y); if (!near || d < near.d) near = { d, s, p }; }
      if (s.single || !s.name) continue;
      let at = null;
      for (let i = 1; i < s.pts.length; i++) {
        const [a, b] = [s.pts[i - 1], s.pts[i]];
        if ((a[0] - x) * (b[0] - x) <= 0 && a[0] !== b[0]) { at = a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]); break; }
      }
      if (at !== null) rows.push(`<tr><td><i class="swatch" style="background:${s.color}"></i>${esc(s.name)}</td><td class="num">${g4(at)}${s.axis2 ? ' (right axis)' : ''}</td></tr>`);
    }
    // crosshair and marker
    svg.querySelectorAll('.readout').forEach(n => n.remove());
    const NS = 'http://www.w3.org/2000/svg', gEl = document.createElementNS(NS, 'g');
    gEl.setAttribute('class', 'readout');
    const snap = near && near.d < 12 ? { x: sx(near.p[0]), y: sy(near.p[1], near.s.axis2 && P.y2 ? P.y2 : P.y) } : { x: pt.x, y: pt.y };
    gEl.innerHTML = `<line x1="${snap.x}" x2="${snap.x}" y1="${Y0}" y2="${Y1}"/><line x1="${X0}" x2="${X1}" y1="${snap.y}" y2="${snap.y}"/><circle cx="${snap.x}" cy="${snap.y}" r="4"/>`;
    svg.appendChild(gEl);
    const nearTxt = near && near.d < 12 ? `<p><b>Snapped to ${esc(near.s.name || 'curve')}:</b> ${esc(P.xlabel)} = <b>${g4(near.p[0])}</b>, ${esc(near.s.axis2 ? P.y2label : P.ylabel)} = <b>${g4(near.p[1])}</b></p>` : '';
    return `<div class="readoutbox">${nearTxt}<p><b>Clicked position:</b> ${esc(P.xlabel || 'x')} = <b>${g4(x)}</b>; ${esc(P.ylabel || 'y')} = <b>${g4(y)}</b>${y2 !== null ? `; ${esc(P.y2label)} = <b>${g4(y2)}</b>` : ''}</p>
      ${rows.length ? `<table class="kv"><tr><th>Curve</th><th>Value at ${esc(P.xlabel || 'x')} = ${g4(x)}</th></tr>${rows.join('')}</table>` : ''}</div>`;
  }
  /** A chart as a standalone SVG document (CSS variables resolved; light palette for reports). */
  function standaloneSvg(svg, light) {
    const s = svg.cloneNode(true);
    s.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    const css = getComputedStyle(document.documentElement);
    const keys = ['--bg', '--ink', '--muted', '--grid', '--accent', '--c-speed', '--c-turn', '--c-climb', '--c-launch', '--c-stall', '--c-cat', '--c-design', '--c-rec', '--c-drag', '--c-thrust', '--c-d0', '--c-di', '--panel', '--line', '--g', '--a', '--r'];
    const LIGHT = { '--bg': '#ffffff', '--ink': '#111111', '--muted': '#666666', '--grid': '#e6e6e6', '--panel': '#ffffff', '--line': '#cccccc' };
    const vars = keys.map(k => `${k}:${light && LIGHT[k] ? LIGHT[k] : css.getPropertyValue(k)}`).join(';');
    const style = document.createElementNS('http://www.w3.org/2000/svg', 'style');
    style.textContent = `svg{${vars};font-family:-apple-system,Helvetica,sans-serif;background:${light ? '#fff' : css.getPropertyValue('--bg')}}` + [...document.styleSheets].flatMap(ss => { try { return [...ss.cssRules].map(r => r.cssText).filter(t => /^\.(plot|grid|tick|frame|alabel|ptitle|plabel|clabel|region|hit|pt|area|trimmap|topview|cellsym)/.test(t) || t.startsWith('svg')); } catch (e) { return []; } }).join('');
    s.insertBefore(style, s.firstChild);
    return s.outerHTML;
  }
  function currentTrade() { return state.trades.defs.find(k => k.id === ui.tradeSel) || state.trades.defs[0] || null; }
  const tdDisp = (d, x) => (d.dim === 'frac' ? x * 100 : U.toDisplay(x, d.dim, d.unit));
  const tdSI = (d, x) => (d.dim === 'frac' ? x / 100 : U.fromDisplay(x, d.dim, d.unit));
  function editTrade(el) {
    const d = currentTrade(); if (!d) return;
    const T = window.TradeCalc;
    const num = () => { const pr = U.parse(el.value); if (pr.empty || pr.error) { toast('✗ ' + (pr.error || 'A number is required.')); return null; } return pr.value; };
    if (el.dataset.tdf === 'name') d.name = el.value;
    else if (el.dataset.tdf === 'type') {
      d.type = el.value;
      if (d.type === 'map' && d.vars.length < 2) { const nv = T.VARIABLES.find(k => k.id !== d.vars[0].id && fin(k.base(ctx.res.val, state))); const b = nv.base(ctx.res.val, state); d.vars.push({ id: nv.id, min: b * 0.8, max: b * 1.2, n: 7 }); }
      if (d.type === 'map') d.vars.slice(0, 2).forEach(k => { k.n = Math.min(Math.max(k.n, 3), 15); });
    } else if (el.dataset.tvf) {
      const k = d.vars[+el.closest('tr[data-tv]').dataset.tv], vd = T.varById[k.id];
      if (el.dataset.tvf === 'id') { const nv = T.varById[el.value], b = nv.base(ctx.res.val, state); k.id = nv.id; if (fin(b)) { k.min = b * 0.8; k.max = b * 1.2; } }
      else if (el.dataset.tvf === 'n') { const x = num(); if (x === null) return renderTab(); k.n = Math.max(2, Math.min(d.type === 'map' ? 25 : 60, Math.round(x))); }
      else { const x = num(); if (x === null) return renderTab(); k[el.dataset.tvf] = tdSI(vd, x); }
    } else if (el.dataset.tout) {
      d.outputs = el.checked ? [...new Set([...d.outputs, el.dataset.tout])] : d.outputs.filter(o => o !== el.dataset.tout);
    } else if (el.dataset.tcf) {
      const c = d.constraints[+el.closest('tr[data-tc]').dataset.tc];
      if (el.dataset.tcf === 'out') c.out = el.value;
      else if (el.dataset.tcf === 'op') c.op = el.value === '>=' ? '>=' : '<=';
      else { const x = num(); if (x === null) return renderTab(); c.value = tdSI(T.outById[c.out], x); }
    } else if (el.dataset.tobjf) {
      const i = +el.dataset.tobj; d.objectives[i] = d.objectives[i] || { out: 'V_max_level', sense: 'max' };
      d.objectives[i][el.dataset.tobjf] = el.value;
    }
    ui.tradeRes = ui.tradeRes && ui.tradeRes.def.id === d.id && !el.dataset.tobjf ? null : ui.tradeRes;
    save(); renderTab();
  }
  function runTrade() {
    const d = currentTrade(); if (!d) return;
    const T = window.TradeCalc, plan = T.plan(d);
    if (!d.outputs.length) { toast('✗ Select at least one output.'); return; }
    const outs = [...new Set([...d.outputs, ...d.constraints.map(c => c.out), ...d.objectives.map(o => o.out)])];
    const base = JSON.parse(JSON.stringify(state)), bv = ctx.res.val, t0 = Date.now();
    const pts = []; const baseline = T.point(base, bv, [], outs, d.constraints);
    let i = 0;
    const step = () => {
      const end = Math.min(plan.length, i + 4);
      for (; i < end; i++) pts.push(T.point(base, bv, plan[i], outs, d.constraints));
      const pg = $('#tdprog'); if (pg) pg.textContent = `${i}/${plan.length} points…`;
      if (i < plan.length) setTimeout(step, 0);
      else { ui.tradeRes = { def: JSON.parse(JSON.stringify(d)), points: pts, baseline, outs, ms: Date.now() - t0 }; renderTab(); }
    };
    step();
  }
  function editUnc(i, field, el) {
    if (!state.uncertainty.items) state.uncertainty.items = window.UncertaintyCalc.defaults();
    const it = state.uncertainty.items[i], d = window.TradeCalc.varById[it.var];
    if (field === 'on') it.on = el.checked;
    else {
      const pr = U.parse(el.value); if (pr.empty || pr.error) { toast('✗ ' + (pr.error || 'A number is required.')); renderTab(); return; }
      it[field] = it.mode === 'rel' || it.mode === 'mac' ? pr.value / 100 : tdSI(d, pr.value);
    }
    ui.uncRes = null; save(); renderTab();
  }
  function currentAirfoil() { return state.airfoils.find(a => a.id === ui.afSel) || state.airfoils[0] || null; }
  function editPlan(field, el) {
    const pf = state.planform;
    if (field === 'enabled') {
      if (el.checked && !pf.stations.length) { action('planfromtrap'); if (!pf.stations.length) { el.checked = false; return; } }
      pf.enabled = el.checked;
    } else if (field === 'status') pf.status = el.value;
    else if (field === 'source') pf.source = el.value;
    save(); update();
  }
  function editStation(i, field, el) {
    const s = state.planform.stations[i];
    if (field === 'airfoil') s.airfoil = el.value;
    else if (field === 'body') s.body = el.checked;
    else {
      const pr = U.parse(el.value);
      if (pr.empty || pr.error) { toast('✗ ' + (pr.error || 'A value is required.')); renderTab(); return; }
      const x = field === 'twist' ? pr.value * U.DEG : pr.value / 1000;
      if (field === 'c' && !(x > 0)) { toast('✗ Chord must be greater than zero.'); renderTab(); return; }
      s[field] = x;
    }
    save(); update();
  }
  function editAirfoil(id, field, el) {
    const a = state.airfoils.find(k => k.id === id); if (!a) return;
    if (field === 'name' || field === 'source') a[field] = el.value;
    else {
      const pr = U.parse(el.value);
      if (pr.error) { toast('✗ ' + pr.error); renderTab(); return; }
      const x = pr.empty ? null : pr.value / 100;
      if (x !== null && !(x > 0 && x < 1)) { toast('✗ Enter a percentage between 0 and 100.'); renderTab(); return; }
      a[field] = x;
    }
    save(); update();
  }
  function editNP(field, el) {
    state.stability = state.stability || { npSource: 'lowOrder' };
    if (field === 'source') {
      const src = el.value;
      clearNP();
      state.stability.npSource = src;
      if (src !== 'lowOrder' && fin(ctx.res.val.x_np)) setNP('x_np', ctx.res.val.x_np, src, { notes: 'Initialised from the low-order estimate: replace with the value from your analysis or test.' });
      if (src === 'avl' || src === 'xflr5' || src === 'other') ui.npImportOpen = true;
    } else if (field === 'x_np') {
      const pr = U.parse(el.value);
      if (pr.error || pr.empty) { toast('✗ Enter the neutral-point station in mm.'); renderTab(); return; }
      const fl = Validation.componentField('x', pr.value / 1000);
      if (fl) { toast(`✗ ${fl.message}`); renderTab(); return; }
      setNP('x_np', pr.value / 1000, state.stability.npSource);
    }
    save(); update();
  }

  function balance() {
    const v = ctx.res.val;
    if (!fin(v.dx_batt)) { toast('Balance needs the CG, target CG and a battery in the active case.'); return; }
    for (const c of state.components) if (c.cases[state.activeCase] && c.cat === 'Battery' && fin(c.x)) c.x += v.dx_batt;
    const k = state.cases.find(c => c.id === state.activeCase);
    if (fin(k.bayFwd)) k.bayFwd += v.dx_batt;
    if (fin(k.bayAft)) k.bayAft += v.dx_batt;
    save(); update(); toast(`Batteries moved ${f(v.dx_batt * 1000, 3)} mm`);
  }

  /* drag components in the top/side views */
  let drag = null;
  function onPointerDown(e) {
    const g = e.target.closest('.comp.draggable');
    if (!g) return;
    const svg = g.closest('svg');
    const c = state.components.find(k => k.id === g.dataset.comp);
    ui.selComp = c.id;
    drag = { c, svg, view: svg.dataset.view, ox: +svg.dataset.ox, oy: +svg.dataset.oy, s: +svg.dataset.s };
    if (!fin(c.x)) { c.x = 0; c.y = 0; c.z = 0; }
    e.preventDefault();
  }
  function onPointerMove(e) {
    if (!drag) return;
    const pt = drag.svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(drag.svg.getScreenCTM().inverse());
    const x = Math.round((p.x - drag.ox) / drag.s * 1000) / 1000;
    const y = Math.round((p.y - drag.oy) / drag.s * 1000) / 1000;
    drag.c.x = x;
    if (drag.view === 'top') drag.c.y = e.shiftKey ? drag.c.y : y; else drag.c.z = -y;
    if (!drag.raf) drag.raf = requestAnimationFrame(() => { if (drag) { drag.raf = null; compute(); $('.views').innerHTML = window.LayoutView.drawings(ctx, ui.selComp); refreshStatus(); } });
  }
  function onPointerUp() { if (drag) { drag = null; save(); update(); } }

  /* ─────────── optimiser ─────────── */
  function optimiserTab() {
    const v = ctx.res.val;
    const rowsHtml = [];
    const row = (item, cur, rec, verdict, action, why) => rowsHtml.push(`<tr><td>${item}</td><td class="num">${cur}</td><td class="num">${rec}</td><td>${verdict}</td><td>${action || ''}</td><td class="muted">${why}</td></tr>`);
    const SD = SensitivityCalc.vmaxDeltas(v);
    let head = '';
    if (SD.ok) {
      const base = SD.base;
      head = `<div class="kpis big"><span class="kpi ${(rating('V_max') || [''])[0]}" data-var="V_max"><b>Predicted V_max</b>${fin(base) ? fmtVar('V_max', base) + ' km/h' : '—'}</span>
        <span class="kpi"><b>Target</b>${f(v.V_tgt * 3.6, 4)} km/h</span><span class="kpi" data-var="T_margin"><b>T − D at target</b>${fmtVar('T_margin', v.T_margin)} N</span>
        <span class="kpi" data-var="pct_induced"><b>Parasite share</b>${f((1 - v.pct_induced) * 100, 2)} %</span></div>
        <h3>What buys speed <span class="muted">(ΔV_max from the full thrust/drag solution; same model as V_max)</span></h3>
        <table class="kv">${SD.items.map(it => { const d = it.dV * 3.6; return `<tr><td>${esc(it.label)}</td><td class="num">${fin(d) ? (d >= 0 ? '+' : '') + f(d, 2) + ' km/h' : '—'}</td><td><div class="bar" style="width:${fin(d) ? Math.min(100, Math.abs(d) * 3) : 0}%"></div></td></tr>`; }).join('')}</table>
        <p class="muted">Mass barely matters at 520 km/h (CL ≈ ${f(v.CL_V, 2)}). Parasite drag and the fan operating point dominate. Thrust is the uninstalled chart value; installation losses and current limits arrive in Phase 2.</p>`;
      const NZ = SensitivityCalc.nozzles(v);
      const best = NZ.rows.reduce((a, b) => ((b.vmax || 0) > (a.vmax || 0) ? b : a));
      head += `<h3>Nozzle exit area (DS-51-DIA HST chart)</h3><table class="kv"><tr><th>A_e</th><th>A_e/FSA</th><th>Static</th><th>T at ${f(v.V_tgt * 3.6, 3)} km/h</th><th>V_max</th><th></th></tr>
        ${NZ.rows.map(n => `<tr class="${Math.abs(n.A - v.A_noz) < 1e-6 ? 'cur' : ''}"><td>${f(n.A * 1e4, 3)} cm² (Ø${f(Math.sqrt(4 * n.A / Math.PI) * 1000, 3)} mm)</td><td>${f(n.A / v.FSA * 100, 3)} %</td><td>${f(n.T0 / 9.80665, 2)} kgf</td><td>${f(n.T, 2)} N</td><td><b>${fin(n.vmax) ? f(n.vmax * 3.6, 2) + ' km/h' : '—'}</b></td>
        <td>${Math.abs(n.A - v.A_noz) < 1e-6 ? 'current' : `<button class="mini" data-set="A_noz=${n.A}">use</button>`}</td></tr>`).join('')}</table>
        <p class="muted">Best for speed: ${f(best.A * 1e4, 3)} cm². The small nozzle trades static thrust (launch) for thrust retained at λ ≈ ${f(v.lam_V, 2)}.</p>`;
    } else head = Views.notice('Speed optimisation needs:', SD.needs);

    // Recommendations
    if (fin(v.theta_w_opt)) row('Washout θ_w', `${f(v.theta_w / U.DEG, 3)}°`, `${f(v.theta_w_opt / U.DEG, 2)}° (empirical)`,
      Math.abs(v.theta_w - v.theta_w_opt) < 0.2 * U.DEG ? '<span class="dot g"></span>✓ consistent' : '<span class="dot a"></span>! adjust',
      Math.abs(v.theta_w - v.theta_w_opt) >= 0.2 * U.DEG ? `<button class="mini" data-set="theta_w=${v.theta_w_opt}">apply</button>` : '',
      '⚠ Empirical Panknin twist relation (low confidence for this BWB): the twist that would trim at CL(target speed) with elevons faired. Confirm with AVL/XFLR5 or flight test before relying on it.');
    if (fin(v.S_ref_rec)) row('Reference area S_ref', `${f(v.S_ref * 100, 4)} dm²`, `${f(v.S_ref_rec * 100, 4)} dm²`,
      v.S_ref >= v.S_ref_rec * 0.995 ? '<span class="dot g"></span>meets stall/launch' : '<span class="dot r"></span>too small for stall req.',
      Math.abs(v.S_ref - v.S_ref_rec) > 1e-5 ? `<button class="mini" data-set="S_cb=${v.S_cb_rec}">set S_cb = ${f(v.S_cb_rec * 100, 3)} dm²</button>` : '',
      `Smallest area meeting V_s ≤ ${f(v.Vs_req, 3)} m/s${fin(v.WS_launch) ? ' and the launcher' : ''}. Put the extra area in the lifting centre-body (BWB) rather than span. Or raise CL_max instead.`);
    if (fin(v.A_inlet_rec)) row('Inlet area (total)', `${f(v.A_inlet * 1e4, 4)} cm²`, `${f(v.A_inlet_rec * 1e4, 4)} cm²`,
      v.MFR >= 0.6 && v.MFR <= 0.9 ? '<span class="dot g"></span>OK' : '<span class="dot a"></span>resize',
      `<button class="mini" data-set="A_inlet_each=${v.A_inlet_rec / (v.n_inlet || 1)}">apply</button>`,
      `Mass-flow ratio 0.75 at target speed: less spillage drag. Current MFR ${f(v.MFR, 3)}. Keep a rounded lip for launch.`);
    if (fin(v.dx_cg)) row('CG position', `${f(v.x_cg * 1000, 4)} mm`, `${f(v.x_cg_tgt * 1000, 4)} mm`,
      Math.abs(v.dx_cg) < 0.002 ? '<span class="dot g"></span>on target' : '<span class="dot a"></span>move',
      Math.abs(v.dx_cg) >= 0.002 ? '<button class="mini" data-act="balance">move batteries</button>' : '', `SM ${f(v.SM * 100, 3)} % → ${f(v.SM_tgt * 100, 3)} %.`);
    if (fin(v.dM_crit)) row('Thickness t/c', `${f(v.tc * 100, 3)} %`, v.dM_crit > 0.15 ? 'can go thicker' : 'keep', v.dM_crit > 0.1 ? '<span class="dot g"></span>no wave drag' : '<span class="dot a"></span>check', '',
      `M_crit ${f(v.M_crit, 3)} vs M ${f(v.M, 3)}. Compressibility is not a constraint, so pick t/c for spar depth and battery volume. Each +1 % t/c costs ≈1.5 % wing profile drag.`);
    if (fin(v.P_shaft_max) && fin(v.lam_V)) row('Operating λ', f(v.lam_V, 3), '≈ 0.75–0.9 (29.6 cm²)', v.eta_p_V > 0.6 ? '<span class="dot g"></span>near η peak' : '<span class="dot a"></span>off peak', '',
      `η_prop ${f(v.eta_p_V * 100, 3)} %. ${v.RPM_V && v.ua_max && v.ua_V >= v.ua_max * 0.999 ? 'RPM-limited: more Kv or voltage raises thrust.' : 'Power-limited: more power raises thrust.'}`);
    if (fin(v.C_req)) row('Battery capacity', fin(v.C_Ah) ? `${f(v.C_Ah * 1000, 4)} mAh` : '—', `${f(v.C_req * 1000, 4)} mAh`,
      fin(v.C_Ah) && v.C_Ah >= v.C_req ? '<span class="dot g"></span>OK' : '<span class="dot r"></span>short', '',
      `For ${f(v.t_req / 60, 3)} min at ${f(v.f_mission * 100, 3)} % mean power (${f(v.P_elec_max / 1000, 3)} kW peak electrical).`);
    if (fin(v.s_rail)) row('Launch rail', `${f(v.s_rail, 3)} m`, '< 4 m', v.s_rail < 4 ? '<span class="dot g"></span>OK' : '<span class="dot a"></span>long', '',
      `V_L = ${f(v.V_launch, 3)} m/s at ${f(v.a_cat, 3)} g. Lower W/S or higher CL_max shortens it.`);

    const audit = [
      ['Max target speed', '144.06 m/s', `${f(v.V_tgt, 5)} m/s = ${f(v.V_tgt * 3.6, 4)} km/h`, '144.06 m/s is 518.6 km/h, not 520.'],
      ['MTOW', '4 kg req. / 2.91 kg est.', `${f(v.m_mtow, 3)} kg`, 'Your target. The 12S parts list is 2.97 kg, leaving ' + (fin(v.m_unalloc) ? f(v.m_unalloc * 1000, 3) + ' g' : '≈530 g') + ' margin (active case).'],
      ['MAC', '144 mm', `${f(v.MAC * 1000, 4)} mm`, '⅔c_r(1+λ+λ²)/(1+λ) for 184/83 mm.'],
      ['Reynolds number (MAC)', '1.3×10⁶', f(v.Re_MAC), `At ${f(v.V_tgt * 3.6, 3)} km/h, ${f(v.h)} m ISA${v.dT ? '+' + f(v.dT) : ''}.`],
      ['Mach number', '0.42', f(v.M, 3), 'V/a at design altitude.'],
      ['Cruise CL', '0.05', f(v.CL_V, 2), `At the analysis mass ${f(v.m, 3)} kg.`],
      ['Nozzle area', '0.00375 m²', `${f(v.A_noz * 1e4, 3)} cm²`, 'Schübeler chart: highest thrust at λ ≈ 0.75 is the 29.6 cm² nozzle.'],
      ['Nozzle exit diameter', '69–70 mm', `${f(v.d_noz * 1000, 3)} mm`, 'Follows from the nozzle area (no tail-cone).'],
      ['Stall speed', '< 30 m/s', fin(v.Vs) ? `${f(v.Vs, 3)} m/s` : 'needs CL_max', 'With S = trapezoid only. Fix: S_cb (above) or higher CL_max.'],
      ['Washout', '2°', fin(v.theta_w_opt) ? `${f(v.theta_w_opt / U.DEG, 2)}° (empirical)` : '—', 'Panknin estimate only (low confidence): 2° appears consistent with SM 5 % at 520 km/h.'],
    ];
    return `${head}<h3>Recommendations</h3><table class="kv opt"><tr><th>Item</th><th>Current</th><th>Recommended</th><th>Verdict</th><th></th><th>Why</th></tr>${rowsHtml.join('')}</table>
      <h3>Spreadsheet corrections</h3><table class="kv"><tr><th>Item</th><th>Spreadsheet</th><th>Now</th><th>Note</th></tr>${audit.map(r => `<tr><td>${r[0]}</td><td>${r[1]}</td><td class="num">${r[2]}</td><td class="muted">${r[3]}</td></tr>`).join('')}</table>`;
  }

  /* ─────────── missing & checks ─────────── */
  let unlockTimer = null, unlockCache = {};
  function scheduleUnlock() {
    clearTimeout(unlockTimer);
    unlockTimer = setTimeout(() => {
      const cands = M.VARS.filter(d => (d.kind === 'input' || d.sug) && !fin(ctx.res.val[d.id])).map(d => d.id);
      const r = Engine.run(state);
      unlockCache = Solver.unlockCounts(M, Prov.values(Engine.validInputs(state).ok), r.extra, r.res, cands, id => (M.byId[id].sug ? M.byId[id].sug[0] : 1));
      $$('[data-unlock]').forEach(el => { const n = unlockCache[el.dataset.unlock]; el.textContent = fin(n) ? `unlocks ${n}` : ''; });
      const list = $('#baselist');
      if (list) {
        const items = $$('li', list).sort((a, b) => (unlockCache[b.dataset.id] || 0) - (unlockCache[a.dataset.id] || 0));
        items.forEach(li => list.appendChild(li));
      }
    }, 250);
  }
  function missingTab() {
    const v = ctx.res.val;
    const base = M.VARS.filter(d => (d.kind === 'input' || d.sug) && !fin(v[d.id]));
    const derived = M.VARS.filter(d => !(d.kind === 'input' || d.sug) && !fin(v[d.id]));
    const chip = k => `<span class="chip link" data-var="${k}">${esc(M.byId[k] ? M.byId[k].sym : k)}</span>`;
    const conf = ctx.res.conflicts.map(c => `<li class="bad"><b>${esc(M.byId[c.out].name)}</b>: value ${f(disp(c.out, c.have))} ${unitOf(c.out)} but ${esc(M.ruleById[c.rule].eq)} gives ${f(disp(c.out, c.calc))} ${unitOf(c.out)}. ${M.ruleById[c.rule].inp.map(chip).join(' ')} Remove one of the inputs.</li>`).join('');
    const cmp = ctx.res.comparisons.map(c => `<li>${chip(c.out)} used ${f(disp(c.out, c.have))} ${unitOf(c.out)}; alternative (${esc(M.ruleById[c.rule].eq)}) gives ${f(disp(c.out, c.calc))} ${unitOf(c.out)}: ${f(c.diff * 100, 2)} % apart.</li>`).join('');
    const issues = M.VARS.map(d => [d, rating(d.id)]).filter(([, r]) => r && r[0] !== 'g')
      .sort((a, b) => (a[1][0] === 'r' ? 0 : 1) - (b[1][0] === 'r' ? 0 : 1))
      .map(([d, r]) => `<li><span class="dot ${r[0]}"></span>${chip(d.id)} ${esc(d.name)}: ${esc(r[1])}</li>`).join('');
    const layoutMiss = ctx.mp.missing.length ? `<li>${ctx.mp.missing.length} components in the active case have no position → CG, SM, inertias unknown. <button class="mini" data-tab="layout">Open CG & Layout</button></li>` : '';
    return `<div class="toolbar"><button class="btn" data-act="acceptall">Accept all suggestions</button> <span class="muted">Fills every missing input that has a typical value. Each is shown as "input" and you can change it.</span></div>
      ${conf ? `<h3>Conflicts (over-constrained inputs)</h3><ul>${conf}</ul>` : '<h3>Conflicts</h3><p class="muted">None: your inputs are consistent.</p>'}
      <h3>Inputs still needed <span class="muted">(sorted by how many values each one unlocks)</span></h3>
      <ul id="baselist" class="needed">${base.map(d => `<li data-id="${d.id}">${chip(d.id)} ${esc(d.name)} <span class="muted" data-unlock="${d.id}"></span>
        ${d.sug ? `<button class="mini sug" data-sug="${d.id}">use ${f(U.toDisplay(d.sug[0], d.dim, unitOf(d.id)), 4)} ${unitOf(d.id)}</button> <span class="muted">${esc(d.sug[1])}</span>` : ''}</li>`).join('')}${layoutMiss}</ul>
      <h3>Values not yet solvable</h3><ul class="needed">${derived.map(d => {
        const best = Solver.missingFor(M, ctx.res, d.id)[0];
        return `<li>${chip(d.id)} ${esc(d.name)}: ${ctx.res.fail[d.id] ? esc(ctx.res.fail[d.id].message) : best ? 'needs ' + best.missing.map(chip).join(' ') : ''}</li>`;
      }).join('')}</ul>
      <h3>Design checks</h3><ul class="needed">${issues || '<li class="muted">All rated values are green.</li>'}</ul>
      ${cmp ? `<h3>Alternative estimates that disagree</h3><ul>${cmp}</ul>` : ''}`;
  }

  function equationsTab() {
    const byOut = {};
    for (const r of M.rules) (byOut[r.out] = byOut[r.out] || []).push(r);
    return `<p class="muted">Every equation in the solver (${M.rules.length} forms over ${M.VARS.length} variables). Rearrangements are listed under the variable they solve for. Click a symbol to inspect it.</p>` +
      M.GROUPS.map(([g, t]) => `<h3>${esc(t)}</h3><table class="kv eqs">${M.VARS.filter(v => v.group === g).map(v => (byOut[v.id] || []).map(r =>
        `<tr><td class="link" data-var="${v.id}">${esc(v.sym)}</td><td><code>${esc(r.eq)}</code>${r.fallback ? ' <span class="tag">fallback</span>' : ''}</td><td class="muted">${r.id}</td></tr>`).join('')).join('')}</table>`).join('');
  }

  /* ─────────── update cycle ─────────── */
  function update() {
    compute();
    refreshList();
    refreshStatus();
    renderTab();
    if (ui.sel && M.byId[ui.sel]) showVarInfo(ui.sel);
  }

  /** Store (or clear) an input, validating it first. Existing provenance is kept when only the value changes. */
  function setInput(id, si, prov) {
    const d = M.byId[id];
    if (d.readonly) { toast(`${d.name} is set by the analysis-mass selector.`); return false; }
    if (si === null) { delete state.inputs[id]; save(); update(); return true; }
    const fl = Validation.input(id, si, d.dim, d.name);
    if (fl) { toast(`✗ ${fl.message} ${fl.suggestion || ''}`); refreshList(); return false; }
    const rec = state.inputs[id];
    if (rec) Object.assign(rec, { value: si }, prov || {});
    else state.inputs[id] = Prov.record(si, Object.assign({ status: d.kind === 'requirement' ? 'specified' : 'assumed', source: 'Entered by user', date: today() }, prov || {}));
    save(); update();
    return true;
  }
  const sugProv = d => ({ status: 'assumed', source: `Typical value suggested by Hermes Designer: ${d.sug[1] || 'no specific source'}`, date: today() });

  function toast(msg) {
    const t = $('#toast'); t.textContent = msg; t.classList.add('on');
    clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('on'), 3500);
  }


  function csv() {
    const lines = [`Project,${state.project.name} v${state.project.version},Schema ${state.schema},Model ${state.modelVersion}`, 'Group,Symbol,Name,Value,Unit,Value (SI; angles rad),Source,Status/confidence,Input source,Low-fidelity models'];
    for (const d of M.VARS) {
      const x = ctx.res.val[d.id], s = ctx.res.src[d.id], rec = state.inputs[d.id], cf = ctx.conf[d.id];
      const g = M.GROUPS.find(k => k[0] === d.group)[1];
      const src = ctx.invalid[d.id] ? 'invalid input' : !s ? (ctx.res.fail[d.id] ? 'error ' + ctx.res.fail[d.id].code : 'missing') : s.type === 'rule' ? `${s.rule}${s.note ? ' (' + s.note + ')' : ''}` : s.type;
      const conf = rec ? Prov.status(rec.status).label : cf ? (cf.rank === null ? 'exact' : Prov.rankLabel(cf.rank)) : '';
      lines.push([g, d.sym, d.name, fin(x) ? fmtVar(d.id, x) : '', unitOf(d.id), fin(x) ? x : '', src, conf, rec ? rec.source : '', cf ? cf.lowFidelity.join(' ') : ''].map(c => `"${String(c).replace(/"/g, '""')}"`).join(','));
    }
    lines.push('', 'Datum: nose plane (x = 0)', 'Item,Category,Mass (g),x (mm),y (mm),z (mm),m·x (kg·mm),L (mm),W (mm),H (mm),' + state.cases.map(c => c.name).join(','));
    for (const c of state.components) {
      const p = CG.position(c, ctx.res.val);
      lines.push([c.name, c.cat, CG.hasMass(c) ? c.mass * 1000 : '', p ? p.x * 1000 : '', p ? p.y * 1000 : '', p ? p.z * 1000 : '', p && CG.hasMass(c) ? c.mass * p.x * 1e6 / 1000 : '', c.L ? c.L * 1000 : '', c.W ? c.W * 1000 : '', c.H ? c.H * 1000 : '', ...state.cases.map(k => (c.cases[k.id] ? 'yes' : ''))].map(x => `"${String(x).replace(/"/g, '""')}"`).join(','));
    }
    return lines.join('\n');
  }

  /* ─────────── events ─────────── */
  function wire() {
    $('#tabs').innerHTML = TABS.map(([k, t]) => `<button data-tab="${k}">${t}</button>`).join('');
    document.addEventListener('click', e => {
      const t = e.target;
      const tab = t.closest('[data-tab]');
      if (tab && !t.closest('#varlist')) { ui.tab = TAB_ALIAS[tab.dataset.tab] || tab.dataset.tab; renderTab(); return; }
      const info = t.closest('[data-info]');
      const plotSvg = t.closest('svg[data-plot]');
      if (plotSvg && Charts.registry.has(plotSvg.dataset.plot)) {
        const ro = plotReadout(plotSvg, e);
        if (ro) {
          const base = info && Charts.registry.has(info.dataset.info) ? Charts.registry.get(info.dataset.info) : { title: 'Chart point', body: '' };
          showInfo({ title: base.title, body: ro + base.body });
          return;
        }
      }
      if (info && Charts.registry.has(info.dataset.info)) { showInfo(Charts.registry.get(info.dataset.info)); return; }
      const sug = t.closest('[data-sug]');
      if (sug) { const d = M.byId[sug.dataset.sug]; setInput(d.id, d.sug[0], sugProv(d)); return; }
      const clr = t.closest('[data-clear]');
      if (clr) { setInput(clr.dataset.clear, null); return; }
      const set = t.closest('[data-set]');
      if (set) { const [k, x] = set.dataset.set.split('='); if (setInput(k, Number(x), { status: 'calculated', source: 'Applied from the High-speed optimiser recommendation', date: today() })) toast(`${M.byId[k].name} set`); return; }
      const cdel = t.closest('[data-cdel]');
      if (cdel) { const c = state.components.find(k => k.id === cdel.dataset.cdel); if (confirm(`Delete "${c.name}"?`)) { state.components = state.components.filter(k => k !== c); save(); update(); } return; }
      const selc = t.closest('[data-selcomp]');
      if (selc) { ui.selComp = selc.dataset.selcomp; renderTab(); const r = $(`tr[data-comp="${ui.selComp}"]`); if (r) r.scrollIntoView({ block: 'center' }); return; }
      const act = t.closest('[data-act]');
      if (act && /^seg/.test(act.dataset.act)) { const tr = act.closest('tr[data-seg]'); return segAction(act.dataset.act, tr ? tr.dataset.seg : null); }
      if (act && act.dataset.act === 'compdetail') { const tr = act.closest('tr[data-comp]'); renderTab(); return showCompDetail(tr.dataset.comp); }
      if (act && (act.dataset.act === 'zoneadd' || act.dataset.act === 'zonedel')) {
        const id = act.closest('[data-compd]').dataset.compd, c = state.components.find(k => k.id === id);
        c.zones = c.zones || [];
        if (act.dataset.act === 'zoneadd') c.zones.push({ type: 'connector', dir: '+x', size: 0.01 });
        else c.zones.splice(+act.closest('tr[data-zi]').dataset.zi, 1);
        save(); update(); return showCompDetail(id);
      }
      if (act && act.dataset.act === 'bsdel') { const i = +act.closest('tr[data-bs]').dataset.bs; state.packaging.body.stations.splice(i, 1); if (state.packaging.body.stations.length < 2) state.packaging.body = null; save(); update(); return; }
      if (act && (act.dataset.act === 'vload' || act.dataset.act === 'vdel')) {
        const id = act.closest('tr[data-var-id]').dataset.varId, vr = state.variants.find(v => v.id === id);
        if (!vr) return;
        if (act.dataset.act === 'vdel') { if (confirm(`Delete variant "${vr.name}"? This cannot be undone.`)) { state.variants = state.variants.filter(v => v !== vr); ui.cmpSel = (ui.cmpSel || []).filter(k => k !== id); ui.cmpRes = null; save(); renderTab(); } return; }
        if (!confirm(`Load "${vr.name}" into the working design? The current working design is first saved as an automatic variant.`)) return;
        state.variants.push(window.Variants.snapshot(state, `Autosave before loading "${vr.name}"`, 'automatic'));
        const m = window.Variants.materialize(state, vr);
        for (const k of window.Variants.DESIGN_KEYS) state[k] = m.state[k];
        state.modelVersion = m.state.modelVersion;
        ui.cmpRes = null; ui.tradeRes = null; ui.uncRes = null;
        buildList(); update(); save();
        if (m.changes.length) { banner = { level: 'info', message: `Variant "${vr.name}" was saved with model ${vr.modelVersion} and has been upgraded.`, changes: m.changes }; renderBanner(); }
        toast(`Loaded "${vr.name}".`);
        return;
      }
      if (act && ['tvdel', 'tcdel'].includes(act.dataset.act)) {
        const d = currentTrade(); if (!d) return;
        if (act.dataset.act === 'tvdel') d.vars.splice(+act.closest('tr[data-tv]').dataset.tv, 1);
        else d.constraints.splice(+act.closest('tr[data-tc]').dataset.tc, 1);
        ui.tradeRes = null; save(); renderTab(); return;
      }
      if (act && act.dataset.act === 'matdel') {
        const sd = state.structure, i = +act.closest('tr[data-mi]').dataset.mi, m = sd.materials[i];
        if (['sparMat', 'webMat', 'skinMat'].some(k => sd[k] === m.id)) { toast('✗ This material is in use; select another first.'); return; }
        if (confirm(`Delete material "${m.name}"?`)) { sd.materials.splice(i, 1); save(); update(); }
        return;
      }
      if (act && act.dataset.act === 'psdel') { const i = +act.closest('tr[data-ps]').dataset.ps; state.planform.stations.splice(i, 1); save(); update(); return; }
      if (act && act.dataset.act === 'poldel') {
        const a = currentAirfoil(), i = +act.closest('tr[data-pol]').dataset.pol;
        if (a && confirm(`Delete the Re ${a.polars[i].Re.toExponential(2)} polar of ${a.name}?`)) { a.polars.splice(i, 1); save(); update(); }
        return;
      }
      if (act) return action(act.dataset.act);
      const h3 = t.closest('#varlist h3');
      if (h3) { const g = h3.dataset.group; ui.collapsed[g] = !ui.collapsed[g]; refreshList(); return; }
      const vv = t.closest('[data-var]');
      if (vv) { showVarInfo(vv.dataset.var); const row = $(`#varlist .row[data-id="${vv.dataset.var}"]`); if (row) { if (ui.collapsed[M.byId[vv.dataset.var].group]) { ui.collapsed[M.byId[vv.dataset.var].group] = false; refreshList(); } row.scrollIntoView({ block: 'nearest' }); } return; }
      const row = t.closest('#varlist .row');
      if (row && !t.matches('input,select,button')) { showVarInfo(row.dataset.id); return; }
      const cr = t.closest('.comp');
      if (cr && !drag) { ui.selComp = cr.dataset.comp; }
    });
    document.addEventListener('focusin', e => { const r = e.target.closest('#varlist .row'); if (r) showVarInfo(r.dataset.id); });
    document.addEventListener('change', e => {
      const t = e.target;
      if (t.matches('#varlist .val')) {
        const id = t.dataset.id, d = M.byId[id];
        const pr = U.parse(t.value);
        if (pr.empty) return setInput(id, null);
        if (pr.error) { toast(pr.error); refreshList(); return; }
        return setInput(id, U.fromDisplay(pr.value, d.dim, unitOf(id)));
      }
      if (t.matches('#varlist select.unit')) { state.units[t.dataset.id] = t.value; save(); update(); return; }
      const pv = t.closest('[data-prov]');
      if (pv && t.dataset.pf) { editProv(pv.dataset.prov, t.dataset.pf, t); return; }
      const cd = t.closest('[data-compd]');
      if (cd && t.dataset.cd) { editCompDetail(cd.dataset.compd, t.dataset.cd, t); return; }
      if (cd && t.dataset.zf) { editZone(cd.dataset.compd, +t.closest('tr[data-zi]').dataset.zi, t.dataset.zf, t); return; }
      if (t.dataset.bf) { editBody(+t.closest('tr[data-bs]').dataset.bs, t.dataset.bf, t); return; }
      if (t.dataset.bp) { editBodyParam(t.dataset.bp, t); return; }
      const segRow = t.closest('tr[data-seg]');
      if (segRow && t.dataset.sf) { editSegment(segRow.dataset.seg, t.dataset.sf, t); return; }
      if (t.dataset.sw) { editSweep(t.dataset.sw, t); return; }
      if (t.dataset.prop === 'useData') { state.propulsion.useData = t.checked; save(); update(); return; }
      if (t.dataset.np) { editNP(t.dataset.np, t); return; }
      if (t.dataset.plan) { editPlan(t.dataset.plan, t); return; }
      if (t.dataset.st) { editStruct(t.dataset.st, t); return; }
      if (t.dataset.cmp) { const s = new Set(ui.cmpSel || []); if (t.checked) s.add(t.dataset.cmp); else s.delete(t.dataset.cmp); ui.cmpSel = [...s]; renderTab(); return; }
      const vRow = t.closest('tr[data-var-id]');
      if (vRow && (t.hasAttribute('data-vname') || t.hasAttribute('data-vnote'))) { const vr = state.variants.find(v => v.id === vRow.dataset.varId); if (vr) { if (t.hasAttribute('data-vname')) vr.name = t.value.trim() || vr.name; else vr.note = t.value; save(); } return; }
      if (t.closest('[data-td]') && (t.dataset.tdf || t.dataset.tvf || t.dataset.tout || t.dataset.tcf || t.dataset.tobjf)) { editTrade(t); return; }
      const uncRow = t.closest('tr[data-ui-unc]');
      if (uncRow && t.dataset.uncf) { editUnc(+uncRow.dataset.uiUnc, t.dataset.uncf, t); return; }
      const rq = t.closest('[data-req]');
      if (rq && t.dataset.rq) {
        const id = rq.dataset.req, man = state.requirements.manual, box = rq;
        const status = $('[data-rq=status]', box).value, evidence = $('[data-rq=evidence]', box).value.trim();
        if (!status) delete man[id];
        else {
          if (status === 'pass' && !evidence) { toast('✗ Record the evidence (report or test reference) before marking this verified.'); renderTab(); return; }
          man[id] = { status, evidence, date: today() };
        }
        save(); update(); return;
      }
      if (t.dataset.reqnote) { const n = state.requirements.notes; if (t.value.trim()) n[t.dataset.reqnote] = t.value.trim(); else delete n[t.dataset.reqnote]; save(); return; }
      const miRow = t.closest('tr[data-mi]');
      if (miRow && t.dataset.mf) { editMaterial(+miRow.dataset.mi, t.dataset.mf, t); return; }
      const psRow = t.closest('tr[data-ps]');
      if (psRow && t.dataset.pf) { editStation(+psRow.dataset.ps, t.dataset.pf, t); return; }
      const afBox = t.closest('[data-afid]');
      if (afBox && t.dataset.af) { editAirfoil(afBox.dataset.afid, t.dataset.af, t); return; }
      if (t.dataset.uiNum) { const pr = U.parse(t.value); ui[t.dataset.uiNum] = pr.empty || pr.error || !(pr.value > 0) ? null : pr.value; renderTab(); return; }
      if (t.dataset.analysis) {
        state.analysis[t.dataset.analysis] = t.type === 'checkbox' ? t.checked : t.value; save(); update(); return;
      }
      if (t.dataset.ui) { ui[t.dataset.ui] = t.type === 'checkbox' ? t.checked : t.value; renderTab(); return; }
      if (t.id === 'activeCase') { state.activeCase = t.value; save(); update(); return; }
      if (t.dataset.case) {
        const k = state.cases.find(c => c.id === state.activeCase), pr = U.parse(t.value);
        if (pr.error) { toast(pr.error); renderTab(); return; }
        const val = pr.empty ? null : pr.value / 1000;
        if (val !== null && /^batt/.test(t.dataset.case) && val <= 0) { toast('✗ Battery mass must be greater than zero.'); renderTab(); return; }
        k[t.dataset.case] = val; save(); update(); return;
      }
      if (t.id === 'clearance') { const n = parseFloat(t.value); if (isFinite(n)) { state.layout.clearance = n / 1000; save(); update(); } return; }
      const tr = t.closest('tr[data-comp]');
      if (tr && t.dataset.cf) editComp(tr.dataset.comp, t.dataset.cf, t.value, t);
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Enter' && e.target.matches('input')) e.target.blur();
      if ((e.metaKey || e.ctrlKey) && e.key === 's') { e.preventDefault(); action('export'); }
    });
    $('#search').addEventListener('input', e => { ui.search = e.target.value; refreshList(); });
    $$('#filters button').forEach(b => b.addEventListener('click', () => {
      ui.filter = b.dataset.filter; $$('#filters button').forEach(k => k.classList.toggle('on', k === b)); refreshList();
    }));
    // draggable divider between the value list and the pages (width remembered)
    const main = $('main'), split = $('#split');
    const setW = px => main.style.setProperty('--leftw', px ? `${px}px` : null);
    try { const w = +localStorage.getItem('hermes.leftw'); if (w > 0) setW(w); } catch (e) { /* storage unavailable */ }
    split.addEventListener('pointerdown', e => {
      e.preventDefault(); split.setPointerCapture(e.pointerId); document.body.classList.add('dragging');
      const move = ev => setW(Math.max(320, Math.min(window.innerWidth - 400, ev.clientX - main.getBoundingClientRect().left)));
      const up = () => { split.removeEventListener('pointermove', move); split.removeEventListener('pointerup', up); document.body.classList.remove('dragging');
        try { localStorage.setItem('hermes.leftw', String(parseFloat(main.style.getPropertyValue('--leftw')) || 0)); } catch (e2) { /* ignore */ } };
      split.addEventListener('pointermove', move); split.addEventListener('pointerup', up);
    });
    split.addEventListener('dblclick', () => { setW(null); try { localStorage.removeItem('hermes.leftw'); } catch (e) { /* ignore */ } });
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('pointermove', onPointerMove);
    document.addEventListener('pointerup', onPointerUp);
    $('#fileInput').addEventListener('change', e => {
      const file = e.target.files[0]; if (!file) return;
      file.text().then(t => window.HermesApp.importJSON(t)); e.target.value = '';
    });
  }

  function action(a) {
    switch (a) {
      case 'acceptall': {
        let n = 0;
        for (const d of M.VARS) if (d.sug && state.inputs[d.id] === undefined && !fin(ctx.res.val[d.id])) { state.inputs[d.id] = Prov.record(d.sug[0], sugProv(d)); n++; }
        save(); update(); toast(`${n} suggested values accepted`); break;
      }
      case 'export': exportFile(`${(state.project.name || 'hermes').replace(/[^\w-]+/g, '_')}-v${state.project.version}.json`, JSON.stringify(JSON.parse(Persistence.serialize(state)), null, 1), 'json'); break;
      case 'dismissbanner': banner = null; renderBanner(); break;
      case 'npimport': {
        const src = state.stability.npSource;
        const off = U.parse($('#np_off').value), scale = Number($('#np_scale').value);
        ui.npOff = $('#np_off').value;
        if (off.error || off.empty) { toast('✗ Enter the file origin station in mm (0 if the file uses the nose as origin).'); break; }
        const r = window.Importers.stability($('#np_txt').value, { offset: off.value / 1000, scale, control: $('#np_ctl').value.trim() || 'd01' });
        if (!r.ok) { toast('✗ ' + r.errors.join(' ')); break; }
        const ref = { notes: `Imported ${r.source} output. ${r.notes.join(' ')}`.trim() };
        clearNP();
        setNP('x_np', r.x_np, src, ref);
        if (r.CLa !== null) setNP('CLa', r.CLa, src, ref);
        if (r.CL_de !== null) setNP('CL_de', r.CL_de, src, ref);
        if (r.x_e !== null) setNP('x_e', r.x_e, src, ref);
        save(); update();
        toast(`Imported ${r.source}: x_np = ${f(r.x_np * 1000, 4)} mm${r.CLa !== null ? ', CLα' : ''}${r.CL_de !== null ? ', CL_δ' : ''}${r.x_e !== null ? ', x_e' : ''}.`);
        break;
      }
      case 'thrustimport': {
        const r = window.Importers.thrustCSV($('#td_csv').value, { name: $('#td_name').value, source: $('#td_source').value, installed: $('#td_inst').checked });
        if (!r.ok) { toast('✗ Import failed: ' + r.errors.slice(0, 3).join(' ')); break; }
        state.propulsion.thrustData = r.data; state.propulsion.useData = true; save(); update();
        toast(`Imported ${r.data.points.length} points.${r.warnings.length ? ' ' + r.warnings.join(' ') : ''}`);
        break;
      }
      case 'tdnew': { const id = 'td' + Date.now().toString(36); state.trades.defs.push(window.TradeCalc.defaultDef(ctx.res.val, id)); ui.tradeSel = id; ui.tradeRes = null; save(); renderTab(); break; }
      case 'tddup': { const d = currentTrade(); if (!d) break; const c = JSON.parse(JSON.stringify(d)); c.id = 'td' + Date.now().toString(36); c.name += ' (copy)'; state.trades.defs.push(c); ui.tradeSel = c.id; save(); renderTab(); break; }
      case 'tddel': { const d = currentTrade(); if (d && confirm(`Delete study "${d.name}"?`)) { state.trades.defs = state.trades.defs.filter(k => k !== d); ui.tradeSel = null; ui.tradeRes = null; save(); renderTab(); } break; }
      case 'tvadd': { const d = currentTrade(); if (!d) break; const used = new Set(d.vars.map(k => k.id)); const nv = window.TradeCalc.VARIABLES.find(k => !used.has(k.id) && Number.isFinite(k.base(ctx.res.val, state))); if (nv) { const b = nv.base(ctx.res.val, state); d.vars.push({ id: nv.id, min: b * 0.9, max: b * 1.1, n: 2 }); save(); renderTab(); } break; }
      case 'tcadd': { const d = currentTrade(); if (!d) break; const o = window.TradeCalc.outById.Vs; d.constraints.push({ out: o.id, op: '<=', value: fin(ctx.res.val.Vs_req) ? ctx.res.val.Vs_req : 30 }); save(); renderTab(); break; }
      case 'tdrun': runTrade(); break;
      case 'tdcsv': if (ui.tradeRes) exportFile(`${ui.tradeRes.def.name.replace(/[^\w-]+/g, '_')}.csv`, window.TradeCalc.csv(ui.tradeRes.points, ui.tradeRes.outs), 'csv'); break;
      case 'uncrun': { const t0 = Date.now(); ui.uncRes = window.UncertaintyCalc.run(state); toast(`Uncertainty cases: ${ui.uncRes.oat.length * 2 + ui.uncRes.combined.length * 2 + 1} solves in ${Date.now() - t0} ms`); renderTab(); break; }
      case 'uncreset': if (confirm('Reset the uncertainty table to the default assumptions?')) { state.uncertainty.items = null; ui.uncRes = null; save(); renderTab(); } break;
      case 'matadd': {
        const sd = state.structure; let id = 'mat' + (sd.materials.length + 1); while (sd.materials.some(m => m.id === id)) id += '_';
        sd.materials.push({ id, name: 'New material', E: NaN, G: NaN, sig_t: NaN, sig_c: NaN, tau: NaN, rho: NaN, source: '', status: 'assumed' });
        save(); update(); break;
      }
      case 'planfromtrap': {
        const v = ctx.res.val;
        if (!['b', 'c_r', 'c_t', 'sweep_LE', 'x_apex'].every(k => fin(v[k]))) { toast('✗ The trapezoid needs b, c_r, c_t, Λ_LE and x_apex.'); break; }
        if (state.planform.stations.length && !confirm('Replace the current station table with the single trapezoid?')) break;
        const af = state.airfoils[0] ? state.airfoils[0].id : 'naca64a009';
        state.planform.stations = window.Planform.fromTrapezoid({ b: v.b, c_r: v.c_r, c_t: v.c_t, sweep_LE: v.sweep_LE, x_apex: v.x_apex, theta_w: fin(v.theta_w) ? v.theta_w : 0, airfoil: af });
        state.planform.source = state.planform.source || 'Converted from the single-trapezoid inputs';
        save(); update(); toast('Stations loaded from the trapezoid.');
        break;
      }
      case 'psadd': {
        const s = state.planform.stations;
        if (s.length < 2) { toast('Load the trapezoid first.'); break; }
        const a = s[s.length - 2], b = s[s.length - 1], y = (a.y + b.y) / 2, m = window.Planform.at(s, y);
        s.splice(s.length - 1, 0, { y, xLE: m.xLE, c: m.c, z: m.z, twist: m.twist, airfoil: a.airfoil, body: false });
        save(); update(); break;
      }
      case 'afadd': {
        const name = prompt('Airfoil name', 'New airfoil'); if (!name) break;
        let id = name.toLowerCase().replace(/[^a-z0-9]+/g, '') || 'airfoil'; while (state.airfoils.some(a => a.id === id)) id += '_';
        state.airfoils.push({ id, name, tc: null, xc_m: null, source: '', polars: [] }); ui.afSel = id; save(); update(); break;
      }
      case 'afdel': {
        const a = currentAirfoil(); if (!a) break;
        const used = state.planform.stations.some(s => s.airfoil === a.id);
        if (used) { toast('✗ This airfoil is used by a planform station; reassign the station first.'); break; }
        if (confirm(`Delete airfoil "${a.name}" and its ${a.polars.length} polar(s)?`)) { state.airfoils = state.airfoils.filter(k => k !== a); ui.afSel = null; save(); update(); }
        break;
      }
      case 'polimport': {
        const a = currentAirfoil(); if (!a) break;
        ui.polOpen = true;
        const re = U.parse($('#pol_re').value), m = U.parse($('#pol_m').value);
        const r = window.Airfoils.parsePolar($('#pol_txt').value, { Re: re.empty || re.error ? undefined : re.value, Mach: m.empty || m.error ? undefined : m.value, kind: $('#pol_kind').value, source: $('#pol_src').value.trim(), transition: $('#pol_tr').value.trim(), roughness: $('#pol_rough').value.trim() });
        if (!r.ok) { toast('✗ Polar import failed: ' + r.errors.slice(0, 3).join(' ')); break; }
        const dup = a.polars.findIndex(q => q.Re === r.polar.Re && q.Mach === r.polar.Mach);
        if (dup >= 0 && !confirm('A polar at this Re and Mach exists. Replace it?')) break;
        if (dup >= 0) a.polars.splice(dup, 1);
        a.polars.push(r.polar); ui.polOpen = false; save(); update();
        toast(`Imported ${r.polar.points.length} points at Re ${r.polar.Re.toExponential(2)}.${r.warnings.length ? ' ' + r.warnings.join(' ') : ''}`);
        break;
      }
      case 'afapply': {
        const ap = window.SectionCalc.stations(state, ctx.res.val); if (!ap) break;
        const r = window.SectionCalc.apply(ap.stations, ctx.res.val, state.airfoils);
        if (!r.ok) { toast('✗ ' + r.warnings.join(' ')); break; }
        if (!confirm(`Write ${Object.keys(r.values).length} inputs from the airfoil library (${Object.keys(r.values).join(', ')})? Current values are replaced.`)) break;
        for (const [id, x] of Object.entries(r.values)) {
          const rec = Prov.record(x, { status: 'calculated', source: 'Airfoil library: ' + r.basis[id], date: today(), notes: r.warnings.join(' ') });
          state.inputs[id] = rec;
        }
        save(); update(); toast('Section data applied.');
        break;
      }
      case 'thrustdel':
        if (confirm('Remove the imported thrust data?')) { state.propulsion.thrustData = null; state.propulsion.useData = false; save(); update(); }
        break;
      case 'import': if (bridge) bridge.postMessage({ action: 'import' }); else $('#fileInput').click(); break;
      case 'csv': exportFile('hermes-values.csv', csv(), 'csv'); break;
      case 'svg': {
        const svgs = $$('#view svg');
        if (!svgs.length) { toast('No chart on this tab'); break; }
        exportFile(`hermes-${ui.tab}.svg`, standaloneSvg(svgs[0], false), 'svg');
        break;
      }
      case 'report': {
        const charts = {};
        const grab = (html, test) => { const d = document.createElement('div'); d.innerHTML = html; const s = [...d.querySelectorAll('svg')].find(x => !test || test(x)); return s ? standaloneSvg(s, true) : null; };
        try {
          charts.polar = grab(Views.polar(ctx));
          charts.constraint = grab(Views.constraint(ctx, ui));
          charts.cg = grab(window.LayoutView.cgPage(ctx, ui, layoutHelpers), s => /%\s*MAC|MAC/.test(s.textContent));
          charts.shear = grab(window.StructuresView.render(ctx), s => /Shear force/.test(s.textContent));
        } catch (e) { console.error(e); }
        const html = window.Report.build(state, ctx, ctx.reqs, { charts, trade: ui.repTrade !== false ? ui.tradeRes : null, uncertainty: ui.repUnc !== false ? ui.uncRes : null });
        exportFile(`${(state.project.name || 'hermes').replace(/[^\w-]+/g, '_')}-v${state.project.version}-report-${today()}.html`, html, 'html');
        break;
      }
      case 'vsave': {
        const name = prompt('Variant name', `${state.project.name} ${today()}`); if (!name) break;
        const note = prompt('What is different about it? (optional)', '') || '';
        state.variants.push(window.Variants.snapshot(state, name, note)); save(); renderTab(); toast(`Variant "${name}" saved.`);
        break;
      }
      case 'vcompare': {
        const sel = (ui.cmpSel || []).filter(id => state.variants.some(v => v.id === id));
        if (!sel.length) { toast('Tick one or more variants to compare.'); break; }
        const t0 = Date.now(); ui.cmpRes = window.Variants.compare(state, sel); toast(`Compared ${sel.length} variant(s) in ${Date.now() - t0} ms.`); renderTab();
        break;
      }
      case 'reset':
        if (confirm('Reset everything to the Hermes spreadsheet values? Your inputs and component positions will be replaced. Export first if you want to keep them.')) { state = Defaults.state(); buildList(); update(); save(); }
        break;
      case 'seed': {
        const r = CG.seed(state.components, state.activeCase, ctx.res.val, state.cases.find(c => c.id === state.activeCase));
        toast(r.msg); if (r.ok) { save(); update(); }
        break;
      }
      case 'balance': balance(); break;
      case 'bodyfit': {
        const pk = ctx.packaging;
        const items = pk.items.filter(it => it.c.cat !== 'Duct').flatMap(it => [it].concat(it.zones.filter(z => z.zone.type !== 'removal' && z.zone.type !== 'access').map(z => ({ box: z.box }))));
        const old = state.packaging.body;
        const b = window.Packaging.fit(items, old ? old.wall : 0.0015, old ? old.skinClear : 0.003, old ? old.exponent : 2.5);
        if (!b) { toast('Fit needs placed components with L/W/H — press Seed layout first.'); break; }
        state.packaging.body = b; save(); update(); toast(`Centre-body envelope fitted: ${b.stations.length} stations (estimate).`);
        break;
      }
      case 'bsadd': {
        const st = state.packaging.body.stations, last = st[st.length - 1];
        st.push({ x: last.x + 0.05, w: last.w, h: last.h, zc: last.zc }); save(); update();
        break;
      }
      case 'bodyclear': if (confirm('Remove the centre-body envelope? The skin check will be switched off.')) { state.packaging.body = null; save(); update(); } break;
      case 'addduct': {
        const id = 'r' + Date.now().toString(36);
        state.components.push({ id, name: 'Reserved volume', cat: 'Duct', mass: 0, x: null, y: 0, z: 0, L: null, W: null, H: null, auto: null, releasable: false, cases: Object.fromEntries(state.cases.map(c => [c.id, true])), status: 'assumed', source: '', qty: 1, shape: 'reserved', orient: 'x', zones: [], adjustable: false, travel: { min: null, max: null }, moveGroup: '', allowOutside: true });
        ui.selComp = id; save(); update(); showCompDetail(id);
        break;
      }
      case 'addcomp': {
        const id = 'c' + Date.now().toString(36);
        state.components.push({ id, name: 'New item', cat: 'Other', mass: null, releasable: false, qty: 1, shape: 'box', orient: 'x', zones: [], adjustable: false, travel: { min: null, max: null }, moveGroup: '', allowOutside: false, status: 'assumed', source: 'Entered by user', x: null, y: null, z: null, L: null, W: null, H: null, auto: null, cases: Object.fromEntries(state.cases.map(c => [c.id, c.id === state.activeCase])) });
        ui.selComp = id; save(); update();
        break;
      }
      case 'addcase': {
        const name = prompt('Name of the new loading case', 'New case'); if (!name) break;
        const id = 'k' + Date.now().toString(36);
        const cur = state.cases.find(c => c.id === state.activeCase);
        state.cases.push({ id, name, battMin: cur.battMin, battMax: cur.battMax, bayFwd: cur.bayFwd, bayAft: cur.bayAft });
        for (const c of state.components) c.cases[id] = !!c.cases[state.activeCase];
        state.activeCase = id; save(); update();
        break;
      }
      case 'rencase': {
        const c = state.cases.find(k => k.id === state.activeCase);
        const name = prompt('Rename loading case', c.name); if (name) { c.name = name; save(); update(); }
        break;
      }
      case 'delcase': {
        if (state.cases.length < 2) { toast('Keep at least one case'); break; }
        const c = state.cases.find(k => k.id === state.activeCase);
        if (!confirm(`Delete loading case "${c.name}"?`)) break;
        state.cases = state.cases.filter(k => k !== c);
        for (const k of state.components) delete k.cases[c.id];
        state.activeCase = state.cases[0].id; save(); update();
        break;
      }
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    wire();
    buildList();
    update();
    renderBanner();
    if (loaded.from === 2 && persistAllowed) save();
    showInfo({
      title: 'Hermes Designer',
      body: `<p>Enter any values you know in the list on the left. The solver works outwards from every input through ${M.rules.length} equation forms and marks each result with the equation that produced it.</p>
        <ul><li><b>Blue</b> values are your inputs. Type over any calculated value to make it an input; × reverts it.</li>
        <li><b>missing</b> values show what they need. <b>use …</b> offers a typical value.</li>
        <li>Coloured dots rate a value against the requirements and high-speed practice.</li>
        <li>Click any symbol, curve, line or point in a chart to see what it means.</li></ul>
        <p>Start with <b>12 Verification</b> for the overall status and missing inputs, then place the components in <b>6 Mass & packaging</b>.</p>`,
    });
  });
})();
