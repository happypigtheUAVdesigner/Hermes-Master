/* Requirements matrix, verification dashboard and the per-page requirement strip. Drawing only — statuses come from
 * Requirements.evaluate (calc/requirements.js). */
(function (root) {
  'use strict';
  const { esc } = root.Charts;
  const U = root.Units, RQ = root.Requirements;
  const fin = x => typeof x === 'number' && isFinite(x);
  const SYM = { pass: '✓', warning: '!', fail: '✗', unknown: '?' };
  const CLS = { pass: 'ok', warning: 'unk', fail: 'bad', unknown: 'unk' };
  const badge = s => `<span class="st ${CLS[s]}">${SYM[s]} ${s}</span>`;
  const TAB_NAME = { req: 'Requirements', geo: 'Geometry', polar: 'Aerodynamics', constraint: 'Constraint diagram', prop: 'Propulsion & electrical', mass: 'Mass & packaging', cg: 'CG envelope', stab: 'Stability & trim', vn: 'Structures', mission: 'Mission performance', trade: 'Trade studies', verify: 'Verification', report: 'Reports & export', missing: 'Verification' };

  /** Value in the requirement's display unit. */
  function show(r, x) {
    if (!fin(x)) return '—';
    if (r.dim === 'none') return U.fmt(x, 3);
    if (r.dim === 'frac') return U.fmt(x * 100, 3) + ' %';
    return U.fmt(U.toDisplay(x, r.dim, r.unit), 4) + ' ' + esc(r.unit);
  }

  function row(r, editable) {
    const man = r.manual && editable ? `<div class="man" data-req="${r.id}"><select data-rq="status"><option value="">no evidence</option>${['pass', 'warning', 'fail'].map(s => `<option value="${s}" ${r.note && r.status === s ? 'selected' : ''}>${s}</option>`).join('')}</select>
      <input data-rq="evidence" placeholder="evidence (report, test ID)" value="${esc(((root.__reqManual || {})[r.id] || {}).evidence || '')}"></div>` : '';
    return `<tr class="${r.status}"><td><b>${esc(r.id)}</b>${r.safety ? ' <span class="tag" title="Safety-critical">safety</span>' : ''}</td><td>${esc(r.name)}<br><span class="muted small">${esc(r.desc)}</span></td>
      <td class="num">${show(r, r.required)}</td><td class="num">${show(r, r.value)}</td><td class="num">${fin(r.margin) ? U.fmt(r.margin * 100, 3) + ' %' : '—'}</td>
      <td class="small">${esc(r.cond || '—')}</td><td>${badge(r.status)}</td><td class="small">${esc(r.limiting || '')}${r.note ? `<br><i>${esc(r.note)}</i>` : ''}</td>
      <td class="small">${esc(r.confidence)}</td><td><button class="mini" data-tab="${r.module === 'missing' ? 'verify' : r.module}">${esc(TAB_NAME[r.module] || r.module)}</button></td>
      <td>${editable ? `<input class="rqnote" data-reqnote="${r.id}" value="${esc(r.userNote || '')}" placeholder="notes">` : esc(r.userNote || '')}${man}</td></tr>`;
  }

  const HEAD = '<tr><th>ID</th><th>Requirement</th><th>Required</th><th>Predicted / measured</th><th>Margin</th><th>Evaluation condition</th><th>Status</th><th>Limiting condition</th><th>Data confidence</th><th>Module</th><th>Notes / evidence</th></tr>';

  /** Requirements page: the full matrix grouped by category, with requirement inputs. */
  function requirementsPage(ctx) {
    const Q = ctx.reqs;
    root.__reqManual = ctx.state.requirements.manual;
    const inputs = ['V_tgt', 'h', 'm_mtow', 'Vs_req', 't_req', 'SM_tgt', 'SM_min', 'n_lim', 'V_turn', 'phi_turn', 'ROC_req', 'V_climb', 'G_launch', 'kL', 'a_cat', 'V_cat_max'].filter(id => root.Model.byId[id]);
    return `<div class="notice">Each requirement is evaluated from the one shared design solution. <b>Unknown</b> means data or a valid model is missing — it never counts as a pass. Items tagged <span class="tag">safety</span> are safety-critical: the design cannot be reported as passing while any of them fails or is unknown. Items with an evidence selector (flutter, joints, manufacturing review) can only pass on recorded verification evidence.</div>
      <h3>Requirement values</h3><table class="kv">${inputs.map(id => root.Views.varRow(ctx, id)).join('')}</table>
      ${RQ.CATEGORIES.map(cat => { const rs = Q.rows.filter(r => r.cat === cat); return rs.length ? `<h3>${esc(cat)}</h3><table class="kv reqs">${HEAD}${rs.map(r => row(r, true)).join('')}</table>` : ''; }).join('')}`;
  }

  /** Verification dashboard. */
  function dashboard(ctx, extra) {
    const Q = ctx.reqs, c = Q.count;
    const overallText = { pass: 'All requirements pass with the current data', warning: 'No failures; warnings or non-critical unknowns remain', fail: 'One or more requirements fail', unknown: 'Not demonstrated: a safety-critical requirement is unknown' }[Q.overall];
    const byCat = RQ.CATEGORIES.map(cat => {
      const rs = Q.rows.filter(r => r.cat === cat);
      if (!rs.length) return '';
      const worst = ['fail', 'unknown', 'warning', 'pass'].find(s => rs.some(r => r.status === s));
      return `<tr><td>${esc(cat)}</td><td>${badge(worst)}</td><td class="num">${rs.filter(r => r.status === 'pass').length}/${rs.length}</td><td class="small">${rs.filter(r => r.status !== 'pass').map(r => `${SYM[r.status]} ${esc(r.id)}`).join(', ')}</td></tr>`;
    }).join('');
    return `<div class="dash ${Q.overall}"><div class="big">${SYM[Q.overall]} Overall design status: <b>${Q.overall.toUpperCase()}</b></div><div>${esc(overallText)}.</div>
        <div class="counts"><span class="st ok">✓ ${c.pass} pass</span><span class="st unk">! ${c.warning} warning</span><span class="st bad">✗ ${c.fail} fail</span><span class="st unk">? ${c.unknown} unknown</span></div>
        <div class="small">Configuration: ${esc(Q.configuration)} · calculation model ${esc(Q.modelVersion)} · schema ${ctx.state.schema}</div></div>
      <h3>Five most important limiting issues</h3>
      <table class="kv reqs">${HEAD}${Q.issues.map(r => row(r, false)).join('') || '<tr><td colspan="11">None.</td></tr>'}</table>
      <div class="notice"><b>Recommended next design action:</b> ${esc(Q.next)}</div>
      <h3>Status by category</h3><table class="kv"><tr><th>Category</th><th>Worst</th><th>Passing</th><th>Open items</th></tr>${byCat}</table>
      ${extra || ''}`;
  }

  /** Compact strip listing the requirements tied to a page. */
  function strip(ctx, tab) {
    if (!ctx.reqs || tab === 'req' || tab === 'verify') return '';
    const rs = RQ.forModule(ctx.reqs.rows, tab);
    if (!rs.length) return '';
    return `<div class="reqstrip"><b>Requirements on this page:</b> ${rs.map(r => `<span class="st ${CLS[r.status]}" data-tab="req" title="${esc(r.name + (r.limiting ? ' — ' + r.limiting : ''))}">${SYM[r.status]} ${esc(r.id)} ${esc(r.name)}</span>`).join(' ')}</div>`;
  }

  root.RequirementsView = { requirementsPage, dashboard, strip, badge };
})(this);
