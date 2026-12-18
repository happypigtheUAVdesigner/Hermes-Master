/* Mission & performance page: segment editor, energy breakdown and speed sweeps.
 * Drawing only — every number comes from Engine.run (mission) and FlightCalc (sweeps). */
(function (root) {
  'use strict';
  const { Plot, esc, reg } = root.Charts;
  const U = root.Units, F = root.FlightCalc, MC = root.MissionCalc;
  const fin = x => typeof x === 'number' && isFinite(x);
  const f = (x, s) => U.fmt(x, s || 3);
  const I = (title, body) => ({ title, body });
  const kmh = V => `${f(V)} m/s (${f(V * 3.6)} km/h)`;
  const Wh = J => (fin(J) ? f(J / 3600, 3) + ' Wh' : '—');
  const mark = ok => (ok === null || ok === undefined ? '<span class="st unk">? unknown</span>' : ok ? '<span class="st ok">✓ pass</span>' : '<span class="st bad">✗ fail</span>');
  const COLORS = ['#3b82f6', '#8b5cf6', '#ef4444', '#f59e0b', '#10b981', '#06b6d4', '#ec4899', '#84cc16', '#f97316', '#64748b'];

  function kpis(ctx) {
    const v = ctx.res.val, T = ctx.mission.totals, lf = ctx.level;
    const k = (label, val, cls, id) => `<span class="kpi ${cls || ''}" ${id ? `data-var="${id}"` : ''}><b>${label}</b>${val}</span>`;
    const cross = lf && lf.ok ? lf.crossings.map(c => `${c.type === 'max' ? '↓' : '↑'} ${f(c.V * 3.6)} km/h`).join(', ') : '';
    return `<div class="kpis big">
      ${k('V_max level', fin(v.V_max_level) ? f(v.V_max_level * 3.6) + ' km/h' : '—', fin(v.V_max_level) ? (v.V_max_level >= v.V_tgt ? 'g' : 'r') : 'a', 'V_max_level')}
      ${k('V_min level', fin(v.V_min_level) ? f(v.V_min_level) + ' m/s' : '—', '', 'V_min_level')}
      ${k('Mission energy', Wh(T.Emission), '', 'E_mission')}
      ${k('Usable − reserve', Wh(T.Eavail), '', 'E_reserve')}
      ${k('Energy margin', Wh(T.margin), fin(T.margin) ? (T.margin >= 0 ? 'g' : 'r') : 'a', 'E_margin')}
      ${k('Endurance @ V_be', fin(T.endurance) ? f(T.endurance / 60) + ' min' : '—', '', 't_endurance')}
      ${k('Range @ V_br', fin(T.range) ? f(T.range / 1000) + ' km' : '—', '', 'range_est')}
    </div>
    ${lf && lf.ok ? `<p class="muted">Thrust = drag intersections in ${lf.range.lo}–${lf.range.hi} m/s: ${cross || 'none'}${lf.multiple ? ' — <b>several upper limits exist; the highest valid one above stall is used</b>' : ''}.</p>` : ''}
    ${lf && lf.ok && lf.message ? `<div class="failbox"><b>${esc(lf.message)}</b></div>` : ''}
    ${ctx.mission.needs.length ? `<div class="notice">Mission energy is <b>unknown</b> until you provide: ${ctx.mission.needs.map(esc).join('; ')}.</div>` : ''}
    <p class="muted">Energy uses the part-throttle fan point for each segment (power for thrust = required thrust), η_m·η_ESC, and the auxiliary loads. Voltage sag, current limits and installation losses are added in the propulsion & battery phase; until then electrical power is estimated from shaft power only.</p>`;
  }

  function energyBar(ctx) {
    const T = ctx.mission.totals, rows = ctx.mission.rows.filter(r => r.kind !== 'reserve');
    if (!fin(T.Eusable) || !fin(T.Emission)) return '';
    const cap = Math.max(T.Eusable, T.Emission + (T.Ereserve || 0)) * 1.02;
    const W = 760, H = 120, x = e => 10 + (W - 20) * e / cap;
    let acc = 0, g = '';
    rows.forEach((r, i) => {
      if (!fin(r.PelecProp) || !fin(r.duration)) return;
      const e = r.PelecProp * r.duration;
      g += `<rect x="${x(acc)}" y="30" width="${Math.max(0.5, x(acc + e) - x(acc))}" height="34" fill="${COLORS[i % COLORS.length]}" data-info="${reg(I(`Propulsion energy — ${r.name}`, `<p>${Wh(e)} = P_elec,prop ${f(r.PelecProp)} W × ${f(r.duration)} s (${f(e / T.Emission * 100)} % of mission).</p>`))}"><title>${esc(r.name)}</title></rect>`;
      acc += e;
    });
    const aux = [['Avionics', T.Eavionics, '#94a3b8'], ['Servos', T.Eservo, '#cbd5e1'], ['Payload', T.Epayload, '#e2e8f0']];
    for (const [n, e, c] of aux) {
      if (!fin(e) || e <= 0) continue;
      g += `<rect x="${x(acc)}" y="30" width="${Math.max(0.5, x(acc + e) - x(acc))}" height="34" fill="${c}" data-info="${reg(I(`${n} energy`, `<p>${Wh(e)} over the ${f(T.duration / 60)} min mission.</p>`))}"/>`;
      acc += e;
    }
    if (fin(T.Ereserve)) g += `<rect x="${x(acc)}" y="30" width="${Math.max(0.5, x(acc + T.Ereserve) - x(acc))}" height="34" fill="url(#hatch)" stroke="var(--c-stall)" data-info="${reg(I('Reserve', `<p>${Wh(T.Ereserve)}: f_reserve × usable (${Wh(T.EreserveFrac)}) + reserve segments (${Wh(T.EreserveSeg)}). Operational reserve — not a safety factor or model uncertainty.</p>`))}"/>`;
    g += `<line x1="${x(T.Eusable)}" x2="${x(T.Eusable)}" y1="18" y2="76" stroke="var(--ink)" stroke-width="2.5"/><text x="${x(T.Eusable)}" y="14" text-anchor="middle" class="plabel">usable ${Wh(T.Eusable)}</text>`;
    if (fin(T.Enominal)) g += `<text x="10" y="96" class="clabel">Nominal pack energy ${Wh(T.Enominal)} × usable fraction ${f((T.fUsable || 0) * 100)} % = ${Wh(T.Eusable)}. Margin ${Wh(T.margin)} ${T.margin >= 0 ? '✓' : '✗'}</text>`;
    return `<h3>Mission energy breakdown</h3><div class="chart"><svg viewBox="0 0 ${W} ${H}" class="plot"><defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="color-mix(in srgb, var(--c-stall) 25%, transparent)"/><line x1="0" y1="0" x2="0" y2="6" stroke="var(--c-stall)" stroke-width="2"/></pattern></defs>${g}</svg>
      <div class="legend">${rows.map((r, i) => `<span class="lg"><i style="background:${COLORS[i % COLORS.length]}"></i>${esc(r.name)}</span>`).join('')}<span class="lg"><i style="background:#94a3b8"></i>Avionics/servos/payload</span><span class="lg"><i class="hatch"></i>Reserve</span></div></div>`;
  }

  function segTable(ctx) {
    const segs = ctx.state.mission.segments, rows = ctx.mission.rows;
    const num = (s, k, conv, ph) => `<input class="n" data-sf="${k}" value="${fin(s[k]) ? f(conv ? conv(s[k]) : s[k], 5) : ''}" placeholder="${ph || '–'}">`;
    const body = segs.map((s, i) => {
      const r = rows[i] || {};
      const uses = MC.KINDS[s.kind].uses;
      const u = k => uses.includes(k);
      const status = r.feasible && fin(r.E) ? '<span class="st ok">✓</span>' : r.feasible ? '<span class="st unk">?</span>' : '<span class="st bad">✗</span>';
      return `<tr data-seg="${s.id}">
        <td>${i + 1}</td><td><input class="t" data-sf="name" value="${esc(s.name)}"></td>
        <td><select data-sf="kind">${Object.entries(MC.KINDS).map(([k, d]) => `<option value="${k}" ${k === s.kind ? 'selected' : ''}>${d.label}</option>`).join('')}</select></td>
        <td><select data-sf="speedMode">${Object.entries(MC.SPEED_MODES).map(([k, d]) => `<option value="${k}" ${k === s.speedMode ? 'selected' : ''}>${d}</option>`).join('')}</select></td>
        <td>${s.speedMode === 'value' ? num(s, 'V', x => x * 3.6, 'km/h') : s.speedMode === 'stall' ? num(s, 'k', null, 'k') : ''}</td>
        <td>${num(s, 'h', null, 'design')}</td>
        <td>${u('duration') ? num(s, 'duration') : ''}</td>
        <td>${u('distance') ? num(s, 'distance', x => x / 1000) : ''}</td>
        <td>${u('dh') ? num(s, 'dh') : ''}</td><td>${u('roc') ? num(s, 'roc') : ''}</td><td>${u('n') ? num(s, 'n', null, 'auto') : ''}</td>
        <td class="num">${fin(r.V) ? f(r.V * 3.6) : '—'}</td><td class="num">${fin(r.duration) ? f(r.duration) : '—'}</td>
        <td class="num">${fin(r.Treq) ? f(r.Treq) : '—'}</td><td class="num">${fin(r.Tavail) ? f(r.Tavail) : '—'}</td>
        <td class="num">${fin(r.Pelec) ? f(r.Pelec) : '—'}</td><td class="num">${fin(r.E) ? f(r.E / 3600) : '—'}</td>
        <td>${status} ${r.issues && r.issues.length ? `<span class="muted small">${r.issues.map(esc).join('; ')}</span>` : ''}</td>
        <td class="nowrap"><button class="mini" data-act="segup" title="Move up">↑</button><button class="mini" data-act="segdown" title="Move down">↓</button><button class="mini" data-act="segdel" title="Delete">×</button></td></tr>`;
    }).join('');
    return `<h3>Mission segments</h3>
      <table class="comps seg"><thead><tr><th>#</th><th>Name</th><th>Kind</th><th>Speed from</th><th>V km/h · k</th><th>h m</th><th>t s</th><th>dist km</th><th>Δh m</th><th>rate m/s</th><th>n g</th>
        <th>V km/h</th><th>t s</th><th>T_req N</th><th>T_avail N</th><th>P_el W</th><th>E Wh</th><th>Status</th><th></th></tr></thead><tbody>${body}</tbody></table>
      <div class="toolbar"><button class="btn" data-act="segadd">+ Segment</button><button class="btn" data-act="segreset">Reset to default mission</button>
      <span class="muted">Climb/descent duration = Δh/rate. Cruise/dash use distance if no time is given. Acceleration starts from the previous segment's speed. Reserve segments are not flown: their energy is held in reserve.</span></div>`;
  }

  function sweepCharts(ctx) {
    const v = ctx.res.val, sw = ctx.state.mission.sweep;
    const S = F.sweep(v, { Vmin: sw.Vmin || undefined, Vmax: sw.Vmax || undefined, n: sw.n || 120, h: fin(sw.h) ? sw.h : undefined });
    const settings = `<div class="toolbar"><b>Speed sweep</b>
      <label>V min <input class="n small" data-sw="Vmin" value="${fin(sw.Vmin) ? f(sw.Vmin * 3.6, 4) : ''}" placeholder="auto"> km/h</label>
      <label>V max <input class="n small" data-sw="Vmax" value="${fin(sw.Vmax) ? f(sw.Vmax * 3.6, 4) : ''}" placeholder="auto"> km/h</label>
      <label>points <input class="n small" data-sw="n" value="${sw.n || 120}"></label>
      <label>altitude <input class="n small" data-sw="h" value="${fin(sw.h) ? f(sw.h, 5) : ''}" placeholder="design"> m</label>
      <span class="muted">mass ${f(v.m)} kg (analysis mass basis)</span></div>`;
    if (!S.ok) return settings + root.Views.notice('Speed sweep needs:', S.needs);
    const P = S.points, X = P.map(p => p.V * 3.6);
    const x0 = S.Vmin * 3.6, x1 = S.Vmax * 3.6;
    const Vs = fin(v.Vs) ? v.Vs * 3.6 : null;
    const stall = p => { if (Vs !== null && Vs > x0) { p.area([[x0, p.y[0]], [x0, p.y[1]], [Vs, p.y[1]], [Vs, p.y[0]]], { fill: 'var(--c-stall)', opacity: 0.15, info: I('Below stall', `<p>Below V_s = ${kmh(v.Vs)} (CL > CL_max). No valid level flight; results here are outside the aerodynamic model.</p>`) }); p.vline(Vs, { color: 'var(--c-stall)', dash: '6 4' }); } };
    const tgt = p => p.vline(v.V_tgt * 3.6, { color: 'var(--c-design)', dash: '4 4', info: I('Target speed', `<p>${kmh(v.V_tgt)}</p>`) });
    const pointInfo = p => I(`Flight condition ${f(p.V * 3.6)} km/h`, `<table class="kv">
      <tr><td>q</td><td class="num">${f(p.q)} Pa</td></tr><tr><td>Mach</td><td class="num">${f(p.M)}</td></tr><tr><td>Re (MAC)</td><td class="num">${U.fmt(p.Re, 3)}</td></tr>
      <tr><td>CL / CD</td><td class="num">${f(p.CL)} / ${f(p.CD)}</td></tr><tr><td>Drag D₀ + D_i (+D_w)</td><td class="num">${f(p.D0)} + ${f(p.Di)} (+${f(p.Dw)}) = ${f(p.D)} N</td></tr>
      <tr><td>Thrust available</td><td class="num">${fin(p.Tavail) ? f(p.Tavail) + ' N' : '—'}</td></tr><tr><td>Thrust margin</td><td class="num">${fin(p.thrustMargin) ? f(p.thrustMargin) + ' N' : '—'}</td></tr>
      <tr><td>P_aero = D·V</td><td class="num">${f(p.Paero)} W</td></tr><tr><td>Shaft power (level, part throttle)</td><td class="num">${fin(p.PshaftReq) ? f(p.PshaftReq) + ' W' : '—'}</td></tr>
      <tr><td>Electrical power (level)</td><td class="num">${fin(p.Pelec) ? f(p.Pelec) + ' W' : '—'}</td></tr><tr><td>ROC / γ_max</td><td class="num">${fin(p.ROC) ? f(p.ROC) + ' m/s / ' + f(p.gammaMax / U.DEG) + '°' : '—'}</td></tr>
      </table>${p.flags.length ? `<ul>${p.flags.map(fl => `<li class="${fl.level === 'error' ? 'bad' : ''}">${fl.level === 'error' ? '✗' : '!'} ${esc(fl.text)}</li>`).join('')}</ul>` : ''}
      <p class="muted">Source: shared flight engine; fan: Schübeler chart (uninstalled); drag: current polar. Extrapolated fan data: ${p.fanFull && p.fanFull.extrapolated ? 'yes' : 'no'}.</p>`);
    const dots = (p, key, color, step) => P.forEach((pt, i) => { if (i % (step || 12) === 0 && fin(pt[key])) p.point(pt.V * 3.6, pt[key], { color, r: 3, info: pointInfo(pt) }); });

    // Thrust
    const Tmax = Math.max(...P.map(p => Math.max(p.D, p.Tavail || 0)));
    const pt = new Plot({ w: 520, h: 330, x: [x0, x1], y: [0, Math.min(Tmax, 4 * (v.D_V || Tmax)) * 1.05], xlabel: 'Airspeed (km/h)', ylabel: 'Force (N)', title: 'Thrust available vs required (level flight)' });
    stall(pt);
    if (S.hasThrust) {
      const pos = [], neg = [];
      P.forEach((p, i) => { const a = [X[i], p.D], b = [X[i], p.Tavail]; (p.Tavail >= p.D ? pos : neg).push([a, b]); });
      pt.area(P.map((p, i) => [X[i], Math.max(p.Tavail, p.D)]).concat(P.map((p, i) => [X[i], p.D]).reverse()), { fill: 'var(--g)', opacity: 0.12, info: I('Positive thrust margin', '<p>Thrust available exceeds drag: level flight possible with excess for climb/acceleration.</p>') });
      pt.area(P.map((p, i) => [X[i], Math.max(p.D, p.Tavail)]).concat(P.map((p, i) => [X[i], p.Tavail]).reverse()), { fill: 'var(--r)', opacity: 0.12, info: I('Negative thrust margin', '<p>Drag exceeds available thrust: level flight at this speed is not sustainable.</p>') });
      pt.line(P.map((p, i) => [X[i], p.Tavail]), { color: 'var(--c-thrust)', width: 2.6, info: I('Thrust available', `<p>Uninstalled chart thrust at P_max ${f(v.P_shaft_max / 1000)} kW and the RPM limit. Not static thrust: it falls with speed. Installation losses and battery/ESC limits: Phase 2.</p>`) });
      if (ctx.level && ctx.level.ok) for (const c of ctx.level.crossings) pt.point(c.V * 3.6, P.reduce((a, b) => Math.abs(b.V - c.V) < Math.abs(a.V - c.V) ? b : a).D, { color: c.type === 'max' ? 'var(--c-thrust)' : 'var(--c-climb)', r: 6, shape: 'diamond', label: `${c.type === 'max' ? 'V_max' : 'V_min,T'} ${f(c.V * 3.6)}`, anchor: 'end', dx: -8, info: I(c.type === 'max' ? 'Upper level-flight limit' : 'Lower thrust-limited speed', `<p>T_avail = D at ${kmh(c.V)}.</p>`) });
    }
    pt.line(P.map((p, i) => [X[i], p.D]), { color: 'var(--c-drag)', width: 2.6, info: I('Thrust required (= drag in level flight)', '<p>D = qS(CD₀ + K·CL² + CD_w).</p>') });
    dots(pt, 'D', 'var(--c-drag)');
    tgt(pt);

    // Drag components
    const pd = new Plot({ w: 520, h: 330, x: [x0, x1], y: [0, Math.min(Math.max(...P.map(p => p.D)), 4 * (v.D_V || 50)) * 1.05], xlabel: 'Airspeed (km/h)', ylabel: 'Drag (N)', title: 'Drag components' });
    stall(pd);
    pd.line(P.map((p, i) => [X[i], p.D0]), { color: 'var(--c-d0)', dash: '6 4', info: I('Parasite drag', '<p>D₀ = qS·CD₀</p>') });
    pd.line(P.map((p, i) => [X[i], p.Di]), { color: 'var(--c-di)', dash: '6 4', info: I('Induced drag', '<p>D_i = qS·K·CL²</p>') });
    if (P.some(p => p.Dw > 0)) pd.line(P.map((p, i) => [X[i], p.Dw]), { color: 'var(--c-stall)', dash: '2 3', info: I('Wave drag', '<p>Above M_crit (Lock).</p>') });
    pd.line(P.map((p, i) => [X[i], p.D]), { color: 'var(--c-drag)', width: 2.6, info: I('Total drag', '<p>Sum of components.</p>') });
    dots(pd, 'D', 'var(--c-drag)');
    tgt(pd);

    // Power
    const Pm = Math.max(...P.map(p => Math.max(p.Paero, p.Pelec || 0, p.PshaftMax || 0))) / 1000;
    const pp = new Plot({ w: 520, h: 330, x: [x0, x1], y: [0, Pm * 1.05], xlabel: 'Airspeed (km/h)', ylabel: 'Power (kW)', title: 'Power: required, available, electrical' });
    stall(pp);
    pp.line(P.map((p, i) => [X[i], p.Paero / 1000]), { color: 'var(--c-drag)', width: 2.4, info: I('Aerodynamic power required', '<p>P = D·V.</p>') });
    if (S.hasThrust) {
      pp.line(P.map((p, i) => [X[i], (p.Tavail * p.V) / 1000]), { color: 'var(--c-thrust)', width: 2.4, info: I('Thrust power available', '<p>T_avail·V.</p>') });
      pp.line(P.map((p, i) => [X[i], p.PshaftMax / 1000]), { color: 'var(--muted)', dash: '5 4', info: I('Maximum shaft power', '<p>Capped by P_max or the RPM limit.</p>') });
      pp.line(P.map((p, i) => [X[i], fin(p.Pelec) ? p.Pelec / 1000 : NaN]), { color: 'var(--c-launch)', width: 2.4, info: I('Electrical power in level flight', '<p>Part-throttle shaft power / (η_m·η_ESC) + auxiliary loads. This, not aerodynamic power, sets electric endurance and range.</p>') });
      dots(pp, 'Pelec', 'var(--c-launch)');
      const best = ctx.mission.best;
      if (best) {
        pp.point(best.endurance.V * 3.6, best.endurance.Pelec / 1000, { color: 'var(--c-rec)', label: 'best endurance', info: I('Best-endurance speed (electric)', `<p>${kmh(best.endurance.V)}: minimum electrical power ${f(best.endurance.Pelec)} W.</p>`) });
        pp.point(best.range.V * 3.6, best.range.Pelec / 1000, { color: 'var(--c-climb)', label: 'best range', dy: 16, info: I('Best-range speed (electric)', `<p>${kmh(best.range.V)}: minimum energy per metre (${f(best.range.Pelec / best.range.V / 3.6)} Wh/km).</p>`) });
      }
    }
    tgt(pp);

    // CL
    const top = fin(v.CLmax) ? v.CLmax * 1.3 : Math.max(...P.map(p => p.CL));
    const pc = new Plot({ w: 520, h: 330, x: [x0, x1], y: [0, top], xlabel: 'Airspeed (km/h)', ylabel: 'Lift coefficient CL (–)', title: 'Required CL vs speed' });
    stall(pc);
    pc.line(P.map((p, i) => [X[i], p.CL]), { color: 'var(--c-speed)', width: 2.4, info: I('Required CL', '<p>CL = W/(qS).</p>') });
    if (fin(v.CLmax)) pc.hline(v.CLmax, { color: 'var(--c-stall)', dash: '6 4', info: I('CL_max', `<p>${f(v.CLmax)} (low-confidence legacy estimate unless overridden).</p>`) });
    dots(pc, 'CL', 'var(--c-speed)');

    // Climb
    let pr = '';
    if (S.hasThrust) {
      const rocMax = Math.max(...P.map(p => p.ROC || 0));
      const q = new Plot({ w: 520, h: 330, x: [x0, x1], y: [Math.min(0, ...P.map(p => p.ROC || 0)), rocMax * 1.1], y2: [0, 90], xlabel: 'Airspeed (km/h)', ylabel: 'Rate of climb (m/s)', y2label: 'Climb angle (deg)', title: 'Rate of climb & climb angle (full power)' });
      stall(q);
      q.line(P.map((p, i) => [X[i], p.ROC]), { color: 'var(--c-climb)', width: 2.4, info: I('Rate of climb', '<p>ROC = (T_avail − D)·V/W at full power.</p>') });
      q.line(P.map((p, i) => [X[i], fin(p.gammaMax) ? p.gammaMax / U.DEG : NaN]), { color: 'var(--c-launch)', dash: '6 4', axis2: true, info: I('Maximum climb angle', '<p>γ = asin((T_avail − D)/W).</p>') });
      if (fin(v.ROC_req)) q.hline(v.ROC_req, { color: 'var(--c-design)', dash: '4 4', info: I('Climb requirement', `<p>ROC_req = ${f(v.ROC_req)} m/s.</p>`) });
      q.hline(0, { color: 'var(--muted)', width: 1 });
      dots(q, 'ROC', 'var(--c-climb)');
      pr = q.render();
    }
    return settings + `<div class="grid2"><div class="chart">${pt.render()}</div><div class="chart">${pp.render()}</div><div class="chart">${pd.render()}</div><div class="chart">${pc.render()}</div><div class="chart">${pr}</div></div>`;
  }

  root.MissionView = {
    render(ctx) { return kpis(ctx) + energyBar(ctx) + segTable(ctx) + sweepCharts(ctx); },
  };
})(this);
