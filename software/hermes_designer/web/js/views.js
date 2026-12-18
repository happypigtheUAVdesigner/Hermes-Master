/* Chart and drawing views. Each returns an HTML string; clickable parts carry data-info. */
(function (root) {
  'use strict';
  const { Plot, esc } = root.Charts;
  const A = root.Aero, EDF = root.EDF, U = root.Units, M = root.Model;
  const f = (x, s) => U.fmt(x, s || 3);
  const fin = x => typeof x === 'number' && isFinite(x);
  const I = (title, body) => ({ title, body });
  const kmh = v => `${f(v)} m/s (${f(v * 3.6)} km/h)`;

  function notice(msg, ids) {
    const list = (ids || []).map(id => `<span class="chip link" data-var="${id}">${esc(M.byId[id] ? M.byId[id].sym : id)}</span>`).join(' ');
    return `<div class="notice">${esc(msg)} ${list}</div>`;
  }
  const lacking = (v, ids) => ids.filter(k => !fin(v[k]));

  const COL = {
    speed: 'var(--c-speed)', turn: 'var(--c-turn)', climb: 'var(--c-climb)', launch: 'var(--c-launch)', vto: 'var(--c-launch)',
    stall: 'var(--c-stall)', cat: 'var(--c-cat)', design: 'var(--c-design)', rec: 'var(--c-rec)',
    D: 'var(--c-drag)', T: 'var(--c-thrust)', D0: 'var(--c-d0)', Di: 'var(--c-di)',
  };

  function thrState(v) {
    return M.THR.every(k => fin(v[k])) ? M.thr(v) : null;
  }

  /* ─────────────── Constraint diagram ─────────────── */
  function constraint(ctx, ui) {
    const v = ctx.res.val;
    const C = root.ConstraintCalc.compute(v, { extend: ui.extend });
    if (!C.ok) return notice('The constraint diagram needs:', C.needs);
    const wsu = ui.wsUnit || 'N/m²';
    const toX = ws => U.toDisplay(ws, 'wl', wsu);
    const deg = x => f(x / U.DEG);
    const META = {
      speed: c => ({
        name: `Max speed ${f(v.V_tgt * 3.6)} km/h`, color: COL.speed,
        info: I('Max-speed constraint', `<p>T/W = q·CD₀/(W/S) + K·(W/S)/q at V = ${kmh(v.V_tgt)}, q = ${f(v.q / 1000)} kPa${c.lapse ? `, divided by the thrust lapse T(V)/T₀ = ${f(c.lapse)} so it reads as static T/W` : ''}.</p>
          <p>Below this line the aircraft cannot hold the target speed in level flight. The parasite term dominates at low wing loading. The curve bottoms out at (W/S)* = q√(CD₀/K) = ${f(toX(v.WS_opt))} ${wsu}.</p>
          <p><b>High speed:</b> move right (higher W/S, smaller wing) until a low-speed limit stops you.</p>`),
      }),
      turn: c => ({
        name: `Turn ${f(c.n)} g at ${f(c.V * 3.6)} km/h`, color: COL.turn,
        info: I('Sustained-turn constraint', `<p>T/W = q[CD₀/(W/S) + K(n/q)²(W/S)], n = 1/cos ${deg(v.phi_turn)}° = ${f(c.n)} g at ${kmh(c.V)}.</p><p>Thrust needed to hold speed and altitude in the turn at the end of each speed pass.</p>`),
      }),
      climb: c => ({
        name: `Climb ${f(v.ROC_req)} m/s`, color: COL.climb,
        info: I('Climb constraint', `<p>T/W = ROC/V + q·CD₀/(W/S) + K(W/S)/q with ROC = ${f(v.ROC_req)} m/s at ${kmh(c.V)}.</p>`),
      }),
      vto: () => ({
        name: `Vertical take-off T₀/W ≥ ${f(v.TW_vto)}`, color: COL.launch,
        info: I('Vertical take-off (tail-sitter) constraint', `<p>Sitting on its tail, the aircraft leaves the ground on fan thrust alone, so static installed thrust must exceed weight with margin: T₀/W ≥ ${f(v.TW_vto)}. Independent of wing loading (a horizontal line).</p><p>Current T₀/W = ${f(v.TW_static)} (margin ${f(v.TW_margin_vto)}). Voltage sag and installation losses are included; hover control and transition are not modelled.</p>`),
      }),
      launch: () => ({
        name: 'Launch climb-out', color: COL.launch,
        info: I('Catapult climb-out constraint', `<p>Leaving the rail at V_L = k_L·V_s the wing flies at CL_L = CL_max/k_L² = ${f(v.CLmax / v.kL ** 2)}. It needs T/W = G + CD_L/CL_L to hold a ${f(v.G_launch * 100)} % climb gradient.</p>
          <p>In installed terms this is independent of W/S (a horizontal line). It tilts only through the thrust lapse at the launch speed. It replaces the ground-roll constraint of wheeled aircraft.</p>`),
      }),
    };
    const LIM = {
      stall: () => ({ name: `Stall ≤ ${f(v.Vs_req)} m/s`, color: COL.stall, info: I('Stall-speed limit', `<p>(W/S)max = ½ρV_s²·CL_max = ${f(toX(v.WS_stall))} ${wsu} with CL_max = ${f(v.CLmax)}.</p><p>Everything to the right stalls above ${f(v.Vs_req)} m/s. For top speed you want to sit <b>on</b> this line: the smallest wing that still meets it.</p>${lowFid(ctx, 'CLmax')}`) }),
      cat: () => ({ name: `Launcher ≤ ${f(v.V_cat_max)} m/s`, color: COL.cat, info: I('Launcher-speed limit', `<p>(W/S)max = ½ρ(V_cat/k_L)²·CL_max = ${f(toX(v.WS_launch))} ${wsu}.</p><p>To the right the catapult cannot reach k_L·V_s.</p>`) }),
    };
    const curves = C.curves.map(c => Object.assign({}, c, META[c.key](c)));
    const verts = C.limits.map(l => Object.assign({}, l, LIM[l.key]()));
    const xs = C.ws.map(toX), xmax = toX(C.xmax), xmin = xs[0];
    const atDesign = fin(v.WS) ? C.required(v.WS) : 0;
    const ymax = Math.min(4, Math.max(0.6, 1.4 * Math.max(v.TW_static || 0, atDesign, 0)));
    const p = new Plot({ w: 760, h: 470, x: [0, xmax], y: [0, ymax], xlabel: `Wing loading W/S (${wsu})`, ylabel: C.staticEquivalent ? 'Static thrust-to-weight T₀/W (–)' : 'Installed T/W at each condition (–) — no propulsion model, no lapse' });
    for (const c of curves) p.area(xs.map((x, i) => [x, c.tw[i]]).concat([[xmax, 0], [xmin, 0]]), { fill: c.color, opacity: 0.16, info: c.info });
    for (const vt of verts) p.area([[toX(vt.ws), 0], [toX(vt.ws), ymax], [xmax, ymax], [xmax, 0]], { fill: vt.color, opacity: 0.22, info: vt.info });
    for (const c of curves) p.line(xs.map((x, i) => [x, c.tw[i]]), { color: c.color, width: 2.4, info: c.info });
    for (const vt of verts) p.vline(toX(vt.ws), { color: vt.color, width: 2.4, info: vt.info });
    p.text(xmax * 0.45, ymax * 0.9, 'FEASIBLE DESIGN REGION', { cls: 'region', anchor: 'middle', info: I('Design region', '<p>Above every T/W curve and left of every wing-loading limit. Any point here meets these constraints. The fastest design is the point furthest right and lowest.</p>') });
    if (C.optimum) {
      if (C.optimum.onChart) p.point(toX(C.optimum.ws), C.optimum.tw, { color: COL.speed, shape: 'diamond', label: '(W/S)* speed optimum', info: I('Speed-optimal wing loading', `<p>(W/S)* = q·√(CD₀/K) = ${f(toX(v.WS_opt))} ${wsu}. Minimum installed T/W for ${f(v.V_tgt * 3.6)} km/h is 2√(CD₀K) = ${f(v.TW_min_dyn)}.</p>`) });
      else p.text(xmax, ymax * 0.06, `(W/S)* = ${f(toX(v.WS_opt))} ${wsu} →`, { anchor: 'end', dx: -6, cls: 'clabel', info: I('Speed optimum is off the chart', `<p>(W/S)* = q√(CD₀/K) = ${f(toX(v.WS_opt))} ${wsu}, far beyond the stall/launch limits. The best achievable high-speed design is therefore the highest W/S the low-speed limits allow. Tick "Extend to (W/S)*" to see it.</p>`) });
    }
    if (C.recommended) p.point(toX(C.recommended.ws), C.recommended.tw, { color: COL.rec, shape: 'square', label: '■ Recommended', dy: 18, info: I('Recommended design point', `<p>W/S = ${f(toX(v.WS_rec))} ${wsu} (S_ref = ${f(v.S_ref_rec * 100)} dm²), T₀/W ≥ ${f(C.recommended.tw)}.</p><p>The highest wing loading that satisfies the low-speed limits: the smallest wetted area and lowest drag. With the current trapezoid (${f(v.S_w * 100)} dm²) the centre-body must add ${f(v.S_cb_rec * 100)} dm² of lifting area.</p>`) });
    if (C.design) {
      p.vline(toX(C.design.ws), { color: COL.design, width: 1.2, dash: '6 5' });
      p.hline(C.design.tw, { color: COL.design, width: 1.2, dash: '6 5' });
      const okWS = !fin(v.WS_max) || v.WS <= v.WS_max * (1 + 1e-9), okTW = !fin(v.TW_margin) || v.TW_margin >= 0;
      p.point(toX(C.design.ws), C.design.tw, { color: COL.design, r: 6, label: `● Design point ${okWS && okTW ? '(inside)' : '✗ violates a constraint'}`, info: I('Current design point', `<p>W/S = ${f(toX(v.WS))} ${wsu}, T₀/W = ${f(v.TW_static)} (static thrust ${f(v.T_static / 9.80665)} kgf at the analysis mass ${f(v.m)} kg).</p>
        <p>Governing requirement at this W/S: T₀/W ≥ ${f(v.TW_req_max)}. Margin ${f(v.TW_margin)}.</p>${okWS ? '' : '<p class="bad">✗ This W/S is to the right of the stall/launch limit: the wing is too small for the stall requirement at this CL_max.</p>'}`) });
    }
    const legend = curves.concat(verts).map(c => `<span class="lg" data-info="${root.Charts.reg(c.info)}"><i style="background:${c.color}"></i>${esc(c.name)}</span>`).join('');
    const NAMES = { turn: 'Turn', climb: 'Climb', launch: 'Launch', vto: 'Vertical take-off', stall: 'Stall line' };
    const nt = C.missing.map(m => notice(`${NAMES[m.key]} not plotted, needs:`, m.needs)).join('');
    const opts = U.unitsFor('wl').map(u => `<option ${u[0] === wsu ? 'selected' : ''}>${u[0]}</option>`).join('');
    return `<div class="toolbar"><label>W/S unit <select data-ui="wsUnit">${opts}</select></label>
      <label><input type="checkbox" data-ui="extend" ${ui.extend ? 'checked' : ''}> Extend to (W/S)*</label></div>
      <div class="chart">${p.render()}</div><div class="legend">${legend}<span class="lg"><i style="background:var(--c-design)"></i>● Design point</span><span class="lg"><i style="background:var(--c-rec)"></i>■ Recommended</span></div>${nt}
      ${C.staticEquivalent ? '' : notice('Propulsion inputs missing: y-axis is installed T/W at each condition, not static.', lacking(v, M.THR))}`;
  }

  /** Visible (not tooltip) statement of any low-fidelity model behind a value. */
  function lowFid(ctx, id) {
    const c = ctx.conf && ctx.conf[id];
    if (!c || !c.lowFidelity.length) return '';
    return `<div class="fidwarn">⚠ Low-confidence model: ${c.lowFidelity.map(r => `<b>${esc(r)}</b> — ${esc(M.ruleById[r].limitation || '')}`).join('<br>')}</div>`;
  }

  /* ─────────────── Drag polar ─────────────── */
  function polar(ctx) {
    const v = ctx.res.val;
    const P = root.PolarCalc.polar(v);
    if (!P.ok) return notice('The drag polar needs:', P.needs);
    const cdmax = P.cd[P.cd.length - 1] * 1.05;
    const a = new Plot({ w: 520, h: 330, x: [0, cdmax], y: [-0.15, P.clTop], xlabel: 'Drag coefficient CD (–)', ylabel: 'Lift coefficient CL (–)', title: 'Drag polar CL vs CD' });
    a.line(P.cl.map((c, i) => [P.cd[i], c]), { color: COL.D, width: 2.5, info: I('Drag polar', `<p>CD = CD₀ + K·CL² with CD₀ = ${f(v.CD0, 4)}, K = ${f(v.K)} (e = ${f(v.e)}, AR = ${f(v.AR)}).</p><p>Every point is one flight condition. Low CL = high speed, high CL = slow flight.</p>${lowFid(ctx, 'K')}`) });
    a.point(v.CD0, 0, { color: COL.D0, label: 'CD₀', info: I('Zero-lift drag CD₀', `<p>CD₀ = ${f(v.CD0, 4)} (equivalent flat plate f = ${f(v.f_e * 1e4)} cm²).</p><p>Where the polar crosses CL = 0: skin friction + form drag + miscellaneous. At the target speed this is ≈${f((1 - (v.pct_induced || 0)) * 100)} % of all drag. Reducing wetted area and improving surface finish are the main levers for speed.</p>`) });
    a.line([[0, 0], [P.ldmax.CD * 1.4, P.ldmax.CL * 1.4]], { color: 'var(--muted)', width: 1.2, dash: '5 4', info: I('Tangent from origin', '<p>The steepest line from the origin that touches the polar marks (L/D)max. Its slope is CL/CD.</p>') });
    a.point(P.ldmax.CD, P.ldmax.CL, { color: 'var(--c-rec)', label: `(L/D)max ${f(P.ldmax.LD)}`, info: I('Best lift-to-drag', `<p>(L/D)max = 1/(2√(K·CD₀)) = ${f(P.ldmax.LD)} at CL* = ${f(P.ldmax.CL)}, CD = 2CD₀. Induced drag equals parasite drag here. Speed V_md = ${kmh(v.V_md)}.</p>`) });
    a.point(P.minPower.CD, P.minPower.CL, { color: 'var(--c-climb)', label: 'min power', info: I('Minimum aerodynamic power', `<p>CL = √(3CD₀/K) = ${f(P.minPower.CL)}, CD = 4CD₀. Speed V_mp = ${kmh(v.V_mp)}. For an electric aircraft the best-endurance speed also depends on how propulsive and electrical efficiency vary with speed (Phase 1–2).</p>`) });
    if (fin(v.CL_V)) a.point(v.CD_V, v.CL_V, { color: COL.design, r: 6, label: `${f(v.V_tgt * 3.6)} km/h`, dy: 16, info: I('Operating point at target speed', `<p>CL = ${f(v.CL_V)}, CD = ${f(v.CD_V, 4)}, L/D = ${f(v.LD_V)}, D = ${f(v.D_V)} N.</p>`) });
    if (P.launch) a.point(P.launch.CD, P.launch.CL, { color: COL.launch, label: 'launch', info: I('Launch condition', `<p>CL_L = CL_max/k_L² = ${f(v.CL_launch)} at V_L = ${f(v.V_launch)} m/s.</p>`) });
    if (fin(v.CLmax)) a.hline(v.CLmax, { color: COL.stall, dash: '6 4', info: I('CL_max', `<p>Clean CL_max = ${f(v.CLmax)}. The polar stops here: stall.</p>${lowFid(ctx, 'CLmax')}`) });

    const S = root.PolarCalc.sweep(v);
    let b = '', c = '', d = '';
    if (S.ok) {
      const R = S.rows, X = R.map(r => r.V * 3.6);
      const Dmax = Math.max(...R.map(r => Math.max(r.D, r.T || 0)));
      const pb = new Plot({ w: 520, h: 330, x: [S.Vlo * 3.6, S.Vhi * 3.6], y: [0, Math.min(Dmax, 3 * (v.D_V || Dmax)) * 1.05], xlabel: 'Airspeed (km/h)', ylabel: 'Force (N)', title: 'Drag & thrust vs speed' });
      pb.line(R.map((r, i) => [X[i], r.D0]), { color: COL.D0, dash: '6 4', info: I('Parasite drag D₀', '<p>D₀ = q·S·CD₀ ∝ V². Dominates at high speed.</p>') });
      pb.line(R.map((r, i) => [X[i], r.Di]), { color: COL.Di, dash: '6 4', info: I('Induced drag D_i', '<p>D_i = K·W²/(q·S) ∝ 1/V². Dominates near stall and vanishes at high speed.</p>') });
      pb.line(R.map((r, i) => [X[i], r.D]), { color: COL.D, width: 2.6, info: I('Total drag', `<p>D = D₀ + D_i (+ wave drag above M_crit = ${f(v.M_crit)}). Minimum ${f(v.D_min)} N at V_md = ${kmh(v.V_md)}.</p>`) });
      if (S.hasThrust) pb.line(R.map((r, i) => [X[i], r.T]), { color: COL.T, width: 2.6, info: I('Available thrust (DS-51-DIA HST chart)', `<p>T(V) at ${f(v.P_shaft_max / 1000)} kW shaft power, tip speed ≤ ${f(v.ua_max)} m/s, nozzle ${f(v.A_noz * 1e4)} cm², from the Schübeler K_F/K_P curves. Installation losses and current limits are not yet applied (Phase 2).</p>`) });
      pb.vline(v.V_tgt * 3.6, { color: COL.design, dash: '4 4', info: I('Target speed', `<p>${kmh(v.V_tgt)}. Drag here: ${f(v.D_V)} N. Thrust available: ${f(v.T_V)} N.</p>`) });
      if (fin(v.V_max)) pb.point(v.V_max * 3.6, R.reduce((best, r) => Math.abs(r.V - v.V_max) < Math.abs(best.V - v.V_max) ? r : best).D, { color: COL.T, r: 6, label: `V_max ${f(v.V_max * 3.6)} km/h`, anchor: 'end', dx: -8, info: I('Maximum level speed', `<p>T_avail = D at ${kmh(v.V_max)}. ${v.V_max >= v.V_tgt ? 'Target met with' : 'Short of target by'} ${f(Math.abs(v.V_max - v.V_tgt) * 3.6)} km/h.</p>`) });
      if (fin(v.V_md)) pb.point(v.V_md * 3.6, v.D_min, { color: 'var(--c-rec)', label: 'V_md', info: I('Minimum-drag speed', `<p>${kmh(v.V_md)}, D = ${f(v.D_min)} N.</p>`) });
      if (fin(v.Vs)) pb.vline(v.Vs * 3.6, { color: COL.stall, dash: '6 4', info: I('Stall speed', `<p>V_s = ${kmh(v.Vs)} at CL_max = ${f(v.CLmax)}.</p>${lowFid(ctx, 'Vs')}`) });
      b = pb.render();
      const Pmax = Math.max(...R.map(r => Math.max(r.Preq, r.Pthrust || 0, r.Pshaft || 0)));
      const pc = new Plot({ w: 520, h: 330, x: [S.Vlo * 3.6, S.Vhi * 3.6], y: [0, Pmax * 1.05 / 1000], xlabel: 'Airspeed (km/h)', ylabel: 'Power (kW)', title: 'Power required & available' });
      pc.line(R.map((r, i) => [X[i], r.Preq / 1000]), { color: COL.D, width: 2.6, info: I('Aerodynamic power required', '<p>P = D·V ∝ V³ at high speed: +10 % speed needs +33 % thrust power.</p>') });
      if (S.hasThrust) {
        pc.line(R.map((r, i) => [X[i], r.Pthrust / 1000]), { color: COL.T, width: 2.6, info: I('Thrust power available', '<p>T·V from the fan chart = η_prop × shaft power.</p>') });
        pc.line(R.map((r, i) => [X[i], r.Pshaft / 1000]), { color: 'var(--muted)', dash: '5 4', info: I('Shaft power', '<p>Shaft power absorbed by the fan (capped by P_max or the RPM limit). The gap to thrust power is the fan + jet losses (1 − η).</p>') });
      }
      if (fin(v.V_mp)) pc.point(v.V_mp * 3.6, v.P_min / 1000, { color: 'var(--c-climb)', label: 'V_mp', info: I('Minimum aerodynamic power speed', `<p>${kmh(v.V_mp)}, P = ${f(v.P_min)} W.</p>`) });
      c = pc.render();
      const pd = new Plot({ w: 520, h: 330, x: [S.Vlo * 3.6, S.Vhi * 3.6], y: [0, (v.LDmax || 10) * 1.1], xlabel: 'Airspeed (km/h)', ylabel: 'L/D (–)', title: 'Lift-to-drag vs speed' });
      pd.line(R.map((r, i) => [X[i], r.LD]), { color: COL.speed, width: 2.6, info: I('L/D', `<p>Peaks at ${f(v.LDmax)} at V_md and drops to ${f(v.LD_V)} at target speed: a speed aircraft flies far above its efficient speed.</p>`) });
      pd.vline(v.V_tgt * 3.6, { color: COL.design, dash: '4 4' });
      d = pd.render();
    } else b = notice('Speed plots need:', S.needs);
    return `<div class="grid2"><div class="chart">${a.render()}</div><div class="chart">${b}</div><div class="chart">${c}</div><div class="chart">${d}</div></div>`;
  }

  /* ─────────────── Propulsion ─────────────── */
  function fanCharts(ctx) {
    const v = ctx.res.val;
    const lams = Array.from({ length: 125 }, (_, i) => i * 0.01);
    const p = new Plot({ w: 520, h: 360, x: [0, 1.24], y: [0, 0.7], y2: [0, 0.75], xlabel: 'Advance ratio λ = V/u_a', ylabel: 'K_F, K_P', y2label: 'η propulsion', title: 'DS-51-DIA HST chart (digitised)' });
    const cols = ['var(--c-speed)', 'var(--c-launch)', 'var(--c-turn)'];
    EDF.CURVES.forEach((cv, i) => {
      const lab = `${f(cv.A * 1e4)} cm²`;
      p.line(lams.map(l => [l, EDF.coeffs(l, cv.A).KF]), { color: cols[i], width: 2.2, info: I(`Thrust figure K_F, A_e = ${lab}`, '<p>S = ½·K_F·ρ·FSA·u_a². Falls with λ: the faster you fly relative to the blade tip speed, the less thrust.</p><p>Smaller nozzles start lower (less static thrust) but fall more slowly, so they keep thrust at high λ.</p>') });
      p.line(lams.map(l => [l, EDF.coeffs(l, cv.A).KP]), { color: cols[i], width: 1.4, dash: '2 3', info: I(`Power figure K_P, A_e = ${lab}`, '<p>P_w = ½·K_P·ρ·FSA·u_a³. Nearly flat: shaft power is set by tip speed (RPM), almost independent of flight speed.</p>') });
      p.line(lams.map(l => [l, EDF.coeffs(l, cv.A).eta]), { color: cols[i], width: 1.6, dash: '8 4', axis2: true, info: I(`Propulsive efficiency, A_e = ${lab}`, `<p>η = K_F·λ/K_P. Peaks near λ ≈ ${cv.A < 0.003 ? '0.85' : cv.A < 0.004 ? '0.65' : '0.46'} for this nozzle. For a speed run you want your operating λ at or just below the peak of the nozzle you choose.</p>`) });
    });
    if (fin(v.lam_V)) {
      p.vline(v.lam_V, { color: COL.design, dash: '4 4' });
      p.point(v.lam_V, v.KF_V, { color: COL.design, r: 6, label: `λ = ${f(v.lam_V)} @ ${f(v.V_tgt * 3.6)} km/h`, info: I('Operating point at target speed', `<p>u_a = ${f(v.ua_V)} m/s (${f(v.RPM_V)} rpm, ${v.RPM_V && v.ua_max && v.ua_V >= v.ua_max * 0.999 ? 'RPM-limited' : 'power-limited'}), λ = ${f(v.lam_V)}.</p><p>K_F = ${f(v.KF_V)}, K_P = ${f(v.KP_V)}, η = ${f(v.eta_p_V * 100)} %, T = ${f(v.T_V)} N, P_shaft = ${f(v.P_V / 1000)} kW.</p>`) });
    }
    let chart2 = notice('Thrust-vs-speed comparison needs:', lacking(v, [...M.THR, ...M.DRAG]));
    const Vhi = Math.max(v.V_tgt || 0, v.V_max || 0) * 1.25;
    const grid = Array.from({ length: 120 }, (_, i) => Vhi * i / 119);
    const NZ = root.SensitivityCalc.nozzles(v, grid);
    if (NZ.ok) {
      const q = new Plot({ w: 520, h: 360, x: [0, Vhi * 3.6], y: [0, (v.T_static || 50) * 1.1], xlabel: 'Airspeed (km/h)', ylabel: 'Thrust / drag (N)', title: 'Thrust by nozzle area vs drag' });
      q.line(grid.map((V, i) => [V * 3.6, NZ.drag[i]]), { color: COL.D, width: 2.6, info: I('Airframe drag', `<p>D(V) from the polar. CD₀ = ${f(v.CD0, 4)}.</p>`) });
      NZ.rows.forEach((r, i) => {
        q.line(grid.map((V, k) => [V * 3.6, r.curve[k]]), { color: cols[i], width: 2.2, info: I(`Thrust with ${f(r.A * 1e4)} cm² nozzle`, `<p>Static ${f(r.T0 / 9.80665)} kgf. At ${f(v.V_tgt * 3.6)} km/h: ${f(r.T)} N. V_max = ${fin(r.vmax) ? f(r.vmax * 3.6) + ' km/h' : 'not reached'}.</p>`) });
        if (fin(r.vmax)) q.point(r.vmax * 3.6, r.Dvmax, { color: cols[i], label: `${f(r.vmax * 3.6)} km/h`, anchor: 'end', dx: -8 });
      });
      q.vline(v.V_tgt * 3.6, { color: COL.design, dash: '4 4' });
      chart2 = q.render();
    }
    return `<div class="chart">${p.render()}<div class="legend"><span class="lg"><i class="solid"></i>K_F (solid)</span><span class="lg"><i class="dot2"></i>K_P (dotted)</span><span class="lg"><i class="dash"></i>η (dashed, right axis)</span>
      ${EDF.CURVES.map((c, i) => `<span class="lg"><i style="background:${cols[i]}"></i>${f(c.A * 1e4)} cm²</span>`).join('')}</div><p class="muted">Uninstalled chart data (Schübeler). The operating map applies installation factors and electrical limits.</p></div>
      <div class="chart">${chart2}</div>`;
  }

  function varRow(ctx, id) {
    const d = M.byId[id], x = ctx.res.val[id];
    const u = (ctx.state.units[id]) || d.unit;
    const r = fin(x) && d.rate ? d.rate(ctx.res.val) : null;
    return `<tr data-var="${id}" class="link"><td>${esc(d.sym)}</td><td>${esc(d.name)}</td><td class="num">${fin(x) ? f(U.toDisplay(x, d.dim, u), 4) : '<span class="miss">missing</span>'}</td><td>${esc(u)}</td><td>${r ? `<span class="dot ${r[0]}"></span>${esc(r[1])}` : ''}</td></tr>`;
  }

  /* ─────────────── V–n diagram ─────────────── */
  function vn(ctx) {
    const v = ctx.res.val;
    const C = root.VnCalc.compute(v);
    if (!C.ok) return notice('The V–n diagram needs:', C.needs);
    const kmhp = pts => pts.map(([V, n]) => [V * 3.6, n]);
    const nmax = Math.max(v.n_lim, v.n_gust || 0, ...C.gust.map(g => g.n)) * 1.1;
    const nmin = Math.min(C.nneg, ...C.gust.map(g => g.n)) * 1.1;
    const p = new Plot({ w: 760, h: 460, x: [0, C.Vd * 3.6 * 1.05], y: [nmin, nmax], xlabel: 'True airspeed (km/h)', ylabel: 'Load factor n (g)', title: 'V–n diagram (limit loads)' });
    p.area(kmhp(C.pos).concat(kmhp(C.neg).reverse()), { fill: 'var(--c-speed)', opacity: 0.12, info: I('Flight envelope', `<p>Combinations of speed and load factor the structure must carry without permanent deformation (limit load). Ultimate = limit × FS_ult (${f(v.FS_ult)}). Conceptual loads only — not a certification envelope.</p>`) });
    p.line(kmhp(C.pos), { color: 'var(--c-speed)', width: 2.4, info: I('Positive envelope', `<p>Curved part: stall line n = q·CL_max/(W/S). Flat part: limit load n = ${f(v.n_lim)} g up to V_D = ${kmh(C.Vd)}.</p><p>V_A = V_s√n = ${kmh(C.VA)}: full, abrupt control deflection is only safe below this speed.</p>${lowFid(ctx, 'CLmax')}`) });
    p.line(kmhp(C.neg), { color: 'var(--c-launch)', width: 2.4, info: I('Negative envelope', `<p>Negative stall line (symmetric section: −CL_max) and n_neg = ${f(C.nneg)} g, closing to 0 at V_D.</p>`) });
    const gi = I('Gust lines (Pratt)', `<p>n = 1 ± K_g·ρ·U·V·CLα/(2W/S), with U = ${f(v.U_de)} m/s up to V_C = V_tgt and U/2 at V_D. K_g = ${f(v.K_g)}.</p><p>At ${f(v.V_tgt * 3.6)} km/h with W/S = ${f(v.WS)} N/m², a design gust gives n = ${f(v.n_gust)} g. For a light, fast aircraft the gust load, not manoeuvres, usually sizes the spar.</p>`);
    for (const g of C.gust) p.line([[0, 1], [g.Vend * 3.6, g.n]], { color: 'var(--c-stall)', dash: '6 4', width: 1.6, info: gi });
    p.hline(0, { color: 'var(--muted)', width: 1 });
    p.vline(v.V_tgt * 3.6, { color: COL.design, dash: '4 4', info: I('V_C (target speed)', `<p>${kmh(v.V_tgt)}</p>`) });
    p.vline(C.Vd * 3.6, { color: 'var(--c-drag)', dash: '4 4', info: I('V_D, design dive speed', `<p>1.25·V_tgt = ${kmh(C.Vd)}. q_D = ${f(v.q_D / 1000)} kPa. Flutter, divergence and control-surface hinge loads must be cleared to here; a static calculation cannot show flutter safety.</p>`) });
    if (fin(v.Vs)) p.point(v.Vs * 3.6, 1, { color: COL.stall, label: 'V_s', info: I('1-g stall', `<p>${kmh(v.Vs)}</p>`) });
    p.point(C.VA * 3.6, v.n_lim, { color: 'var(--c-rec)', label: 'V_A', info: I('Manoeuvring speed', `<p>${kmh(C.VA)}</p>`) });
    return `<div class="chart">${p.render()}</div><table class="kv">${['n_lim', 'n_gust', 'n_design', 'n_ult', 'V_A', 'V_D', 'q_D', 'M_D', 'mu_g', 'K_g', 'M_root'].map(id => varRow(ctx, id)).join('')}</table>`;
  }

  /* ─────────────── CG envelope ─────────────── */
  function envelopeChart(ctx, cases, cfg) {
    const v = ctx.res.val;
    if (!fin(v.MAC) || !fin(v.x_LE_MAC)) return notice('CG envelope needs the wing geometry:', lacking(v, ['MAC', 'x_LE_MAC']));
    const pct = x => (x - v.x_LE_MAC) / v.MAC * 100;
    const pts = (cfg && cfg.points) || [];
    const xs = [v.x_np, v.x_cg_fwd, v.x_cg_aft, v.x_cg_tgt].filter(fin).map(pct).concat(cases.map(c => c.xcg_pct * 100).filter(fin), pts.map(q => pct(q.x)));
    const lo = Math.min(0, ...xs) - 5, hi = Math.max(40, ...xs) + 5;
    const mtow = fin(v.m_mtow) ? v.m_mtow : Math.max(...cases.map(c => c.mp.m));
    const p = new Plot({ w: 520, h: 330, x: [lo, hi], y: [0, mtow * 1.15], xlabel: 'CG position (% MAC)', ylabel: 'Mass (kg)', title: 'CG envelope' });
    if (fin(v.x_cg_fwd) && fin(v.x_cg_aft)) {
      const a = pct(v.x_cg_fwd), b = pct(v.x_cg_aft);
      p.area([[a, 0], [a, mtow], [b, mtow], [b, 0]], { fill: 'var(--c-speed)', opacity: 0.18, info: I('Allowable CG range', `<p>Forward limit ${f(a)} % MAC: the most forward CG at which full up-elevon (δ_up = ${f(v.delta_up / U.DEG)}°) can still trim CL_max, with the elevon arm measured from that CG.</p><p>Aft limit ${f(b)} % MAC: SM = ${f(v.SM_min * 100)} %.</p><p>Every loading case must fall inside this box, at or below MTOW.</p>`) });
      p.vline(a, { color: 'var(--c-launch)', width: 2, info: I('Forward CG limit', `<p>x = ${f(v.x_cg_fwd * 1000)} mm from the nose datum, SM_fwd = ${f(v.SM_fwd * 100)} %. SM_fwd = (Cm₀ + |Cm_δ|δ_up)/CL_max.</p>`) });
      p.vline(b, { color: 'var(--c-stall)', width: 2, info: I('Aft CG limit', `<p>x = ${f(v.x_cg_aft * 1000)} mm from the nose datum (SM = ${f(v.SM_min * 100)} %). Aft of this the flying wing becomes too twitchy, and at the NP it is neutrally stable.</p>`) });
    } else if (fin(v.x_cg_aft)) p.vline(pct(v.x_cg_aft), { color: 'var(--c-stall)', width: 2 });
    p.hline(mtow, { color: 'var(--c-drag)', dash: '6 4', info: I('MTOW', `<p>${f(mtow)} kg design mass.</p>`) });
    if (fin(v.x_np)) p.vline(pct(v.x_np), { color: 'var(--ink)', dash: '2 3', info: I('Neutral point', `<p>x_np = ${f(v.x_np * 1000)} mm from the nose datum = ${f(pct(v.x_np))} % MAC ${ctx.res.src.x_np && ctx.res.src.x_np.note ? '(' + esc(ctx.res.src.x_np.note) + ')' : '(wing + body)'}. The CG must stay ahead of it.</p>`) });
    if (fin(v.x_cg_tgt)) p.vline(pct(v.x_cg_tgt), { color: COL.rec, width: 2, dash: '8 4', info: I('Target CG', `<p>x = ${f(v.x_cg_tgt * 1000)} mm from the nose datum: SM = ${f(v.SM_tgt * 100)} %. With 2° washout this is also the CG at which the elevons sit faired at 520 km/h.</p>`) });
    if (pts.length) {
      const inside = q => (!fin(v.x_cg_fwd) || q.x >= v.x_cg_fwd - 1e-9) && (!fin(v.x_cg_aft) || q.x <= v.x_cg_aft + 1e-9) && (!fin(v.m_mtow) || q.m <= v.m_mtow + 1e-5);
      const hp = root.CG.hull(pts.map(q => [pct(q.x), q.m]));
      const bad = pts.filter(q => !inside(q));
      const envInfo = I('Loading envelope (actual)', `<p>Outer boundary of every credible configuration of the active case: lightest and heaviest battery at the fully forward and fully aft bay stations, combined with every payload on/off/released state (${pts.length} points).</p>
        <p>CG range ${f(pct(Math.min(...pts.map(q => q.x))))} to ${f(pct(Math.max(...pts.map(q => q.x))))} % MAC, mass ${f(Math.min(...pts.map(q => q.m)) * 1000)}–${f(Math.max(...pts.map(q => q.m)) * 1000)} g.</p>
        ${bad.length ? `<p class="bad">${bad.length} configuration(s) fall outside the allowable CG range or above MTOW: ${bad.map(q => esc(q.name)).join('; ')}.</p>` : '<p>Every configuration lies inside the allowable CG range.</p>'}`);
      if (hp.length > 2) p.area(hp, { fill: 'var(--c-design)', opacity: 0.14, info: envInfo });
      p.line(hp.concat(hp.length ? [hp[0]] : []), { color: 'var(--c-design)', width: 1.8, info: envInfo });
      for (const q of pts) p.point(pct(q.x), q.m, {
        color: inside(q) ? 'var(--c-design)' : 'var(--r)', r: 3.5, shape: inside(q) ? 'circle' : 'square',
        info: I(`Configuration: ${q.name}`, `<p>Mass ${f(q.m * 1000)} g, x_cg = ${f(q.x * 1000)} mm from the nose datum = ${f(pct(q.x))} % MAC, y_cg = ${f(q.y * 1000)} mm, z_cg = ${f(q.z * 1000)} mm.</p><p>Σm·x = ${f(q.moment * 1000)} kg·mm.</p>${inside(q) ? '' : '<p class="bad">Outside the allowable CG range / MTOW.</p>'}`),
      });
    }
    for (const c of cases) {
      if (fin(c.xcg_pct)) p.point(c.xcg_pct * 100, c.mp.m, {
        color: c.c.id === ctx.state.activeCase ? COL.design : 'var(--c-turn)', r: 6, label: c.c.name,
        info: I(`Loading case: ${c.c.name}`, `<p>Mass ${f(c.mp.m * 1000)} g, CG ${f(c.xcg_pct * 100)} % MAC (x = ${f(c.mp.x * 1000)} mm), SM = ${f(c.SM * 100)} %.</p>`),
      });
    }
    const unplaced = cases.filter(c => !fin(c.xcg_pct)).map(c => `${esc(c.c.name)} (${c.mp.missing.length} without station, ${c.mp.missingMass.length} without mass)`);
    return p.render() + `<div class="legend"><span class="lg"><i style="background:var(--c-speed)"></i>Allowable CG range</span><span class="lg"><i style="background:var(--c-design)"></i>Loading envelope (configurations)</span><span class="lg"><i style="background:var(--c-turn)"></i>Loading cases</span></div>` +
      (cfg && cfg.need.length ? `<div class="notice">Configurations not generated, need: ${cfg.need.map(esc).join('; ')}</div>` : '') +
      (unplaced.length ? `<div class="notice">Cases not plotted until every item has mass and station: ${unplaced.join(', ')}</div>` : '');
  }

  /* ─────────────── Planform & side view (editable) ─────────────── */
  function layoutViews(ctx, sel) {
    const v = ctx.res.val, st = ctx.state, mp = ctx.mp;
    const need = lacking(v, ['x_apex', 'b', 'c_r', 'c_t', 'sweep_LE', 'MAC', 'x_LE_MAC', 'y_MAC']);
    if (need.length) return notice('Layout view needs the wing planform:', need);
    const half = v.b / 2, tipLE = v.x_tip_LE, xa = v.x_apex;
    const comps = st.components.filter(c => c.cases[st.activeCase]);
    let xmin = -0.02, xmax = Math.max(xa + v.c_r, tipLE + v.c_t);
    if (fin(v.l_body)) xmax = Math.max(xmax, v.l_body);
    for (const c of comps) { const p = root.CG.position(c, v); if (p) { xmin = Math.min(xmin, p.x - (c.L || 0) / 2); xmax = Math.max(xmax, p.x + (c.L || 0) / 2); } }
    if (mp.env) { xmin = Math.min(xmin, mp.env.x0); xmax = Math.max(xmax, mp.env.x1); }
    xmin -= 0.04; xmax += 0.04;
    const W = 760, spanPx = 380;
    const s = Math.min((W - 40) / (xmax - xmin), (spanPx - 30) / v.b);
    const ox = 20 - xmin * s, oy = spanPx / 2;
    const X = x => ox + s * x, Y = y => oy + s * y;
    const mm = x => f(x * 1000, 4);

    let g = '';
    // wing
    const wing = [[xa, 0], [tipLE, half], [tipLE + v.c_t, half], [xa + v.c_r, 0], [tipLE + v.c_t, -half], [tipLE, -half]];
    g += `<path d="M${wing.map(([x, y]) => X(x) + ' ' + Y(y)).join('L')}Z" class="wing" data-info="${root.Charts.reg(I('Wing planform', `<p>Trapezoid: b = ${mm(v.b)} mm, c_r = ${mm(v.c_r)} mm, c_t = ${mm(v.c_t)} mm, Λ_LE = ${f(v.sweep_LE)}°, S_w = ${f(v.S_w * 100)} dm², AR = ${f(v.AR_w)}.</p><p>Apex (root leading edge on the centreline) at x = ${mm(xa)} mm from the nose datum. x is aft, y is to starboard.</p>`))}"/>`;
    // elevons
    if (fin(v.b_e) && fin(v.c_e)) {
      for (const sg of [1, -1]) {
        const y0 = half - v.b_e;
        const te = y => xa + v.c_r + (tipLE + v.c_t - xa - v.c_r) * (y / half);
        const pts = [[te(y0) - v.c_e, y0], [te(half) - v.c_e, half], [te(half), half], [te(y0), y0]].map(([x, y]) => [x, sg * y]);
        g += `<path d="M${pts.map(([x, y]) => X(x) + ' ' + Y(y)).join('L')}Z" class="elevon" data-info="${root.Charts.reg(I('Elevon', `<p>Chord ${mm(v.c_e)} mm (${f(v.ce_frac * 100)} % MAC), span ${mm(v.b_e)} mm each, τ = ${f(v.tau_e)}. Cm_δ = ${f(v.Cm_de)} /rad.</p>`))}"/>`;
      }
    }
    // MAC
    for (const sg of [1, -1]) g += `<line x1="${X(v.x_LE_MAC)}" x2="${X(v.x_LE_MAC + v.MAC)}" y1="${Y(sg * v.y_MAC)}" y2="${Y(sg * v.y_MAC)}" class="macline" data-info="${root.Charts.reg(I('Mean aerodynamic chord', `<p>MAC = ${mm(v.MAC)} mm at y = ${mm(v.y_MAC)} mm, LE at x = ${mm(v.x_LE_MAC)} mm. Static margin and CG limits are measured along it.</p>`))}"/>`;
    // body envelope
    if (mp.env && mp.env.top.length > 2) g += `<path d="M${mp.env.top.map(([x, y]) => X(x) + ' ' + Y(y)).join('L')}Z" class="hull" data-info="${root.Charts.reg(I('Minimum body envelope', `<p>Convex hull around every placed component with dimensions, plus ${mm(st.layout.clearance)} mm clearance, mirrored about the centreline.</p><p>Length ${mm(mp.env.l)} mm, width ${mm(mp.env.w)} mm, height ${mm(mp.env.h)} mm. Draw the centre-body around this. Where you leave body dimensions blank, these feed the drag build-up and neutral-point calculation.</p>`))}"/>`;
    if (fin(v.l_body) && fin(v.w_body)) {
      g += `<rect x="${X(0)}" y="${Y(-v.w_body / 2)}" width="${s * v.l_body}" height="${s * v.w_body}" rx="${s * v.w_body / 2}" class="bodybox" data-info="${root.Charts.reg(I('Body used in calculations', `<p>l = ${mm(v.l_body)} mm from the nose datum, w = ${mm(v.w_body)} mm. Source: ${['l_body', 'w_body'].map(k => ctx.res.src[k] ? (ctx.res.src[k].type === 'input' ? 'input' : ctx.res.src[k].note || 'equation') : '?').join(' / ')}.</p>`))}"/>`;
    }
    g += `<line x1="${X(0)}" x2="${X(0)}" y1="4" y2="${spanPx - 4}" class="datum" data-info="${root.Charts.reg(I('Datum: nose plane', '<p>x = 0. Every station (components, CG, MAC, neutral point, limits) is measured aft from this plane.</p>'))}"/><text x="${X(0) + 3}" y="28" class="stn">datum x=0</text>`;
    if (fin(ctx.state.cases.find(c => c.id === ctx.state.activeCase).bayFwd)) {
      const k = ctx.state.cases.find(c => c.id === ctx.state.activeCase);
      if (fin(k.bayAft)) g += `<rect x="${X(k.bayFwd)}" y="${Y(-0.06)}" width="${s * (k.bayAft - k.bayFwd)}" height="${s * 0.12}" class="bay" data-info="${root.Charts.reg(I('Battery bay travel', `<p>Battery CG can sit anywhere from ${mm(k.bayFwd)} to ${mm(k.bayAft)} mm. The loading envelope uses both ends.</p>`))}"/>`;
    }
    // stations
    const stn = (x, cls, label, info) => fin(x) ? `<line x1="${X(x)}" x2="${X(x)}" y1="8" y2="${spanPx - 8}" class="${cls}" data-info="${root.Charts.reg(info)}"/><text x="${X(x) + 3}" y="${spanPx - 10}" class="stn">${label}</text>` : '';
    g += stn(v.x_np, 'st-np', 'NP', I('Neutral point', `<p>x = ${mm(v.x_np)} mm.</p>`));
    g += stn(v.x_cg_tgt, 'st-tgt', 'target', I('Target CG', `<p>x = ${mm(v.x_cg_tgt)} mm (SM ${f(v.SM_tgt * 100)} %).</p>`));
    g += stn(v.x_cg_fwd, 'st-lim', 'fwd', I('Forward CG limit', `<p>x = ${mm(v.x_cg_fwd)} mm.</p>`));
    g += stn(v.x_cg_aft, 'st-lim', 'aft', I('Aft CG limit', `<p>x = ${mm(v.x_cg_aft)} mm.</p>`));
    // components
    const compG = (view) => comps.map(c => {
      const p = root.CG.position(c, v);
      if (!p) return '';
      const cx = X(p.x), cy = view === 'top' ? Y(p.y) : oy2(p.z);
      const selc = c.id === sel ? ' sel' : '';
      const drag = c.auto ? '' : ' draggable';
      const hw = view === 'top' ? c.W : c.H;
      const shape = root.CG.hasDims(c)
        ? `<rect x="${cx - s * c.L / 2}" y="${cy - s * hw / 2}" width="${s * c.L}" height="${s * hw}" rx="2"/>`
        : `<circle cx="${cx}" cy="${cy}" r="${Math.max(4, 3 + 18 * Math.cbrt(c.mass))}"/>`;
      return `<g class="comp cat-${c.cat}${selc}${drag}" data-comp="${c.id}" data-view="${view}">${shape}<text x="${cx}" y="${cy + 3}" text-anchor="middle">${esc(shortName(c.name))}</text></g>`;
    }).join('');
    const cgMark = (cx, cy) => `<g class="cgmark" data-info="${root.Charts.reg(I('Current CG', `<p>x = ${mm(v.x_cg)} mm, y = ${mm(v.y_cg)} mm, z = ${mm(v.z_cg)} mm (${f(v.xcg_pct * 100)} % MAC). SM = ${f(v.SM * 100)} %. Move ${f(v.dx_cg * 1000)} mm ${v.dx_cg > 0 ? 'aft' : 'forward'} to reach target (or move the batteries ${f(v.dx_batt * 1000)} mm).</p>`))}"><circle cx="${cx}" cy="${cy}" r="9"/><path d="M${cx - 9} ${cy}A9 9 0 0 1 ${cx} ${cy - 9}L${cx} ${cy}Z M${cx + 9} ${cy}A9 9 0 0 1 ${cx} ${cy + 9}L${cx} ${cy}Z" class="cgfill"/></g>`;

    // side view scale shares x
    const zspan = 0.16, sideH = Math.max(150, s * zspan + 30);
    const oz = sideH / 2;
    function oy2(z) { return oz - s * z; }
    let top = `<svg viewBox="0 0 ${W} ${spanPx}" class="layout" data-view="top" data-ox="${ox}" data-oy="${oy}" data-s="${s}">${g}${compG('top')}${fin(v.x_cg) ? cgMark(X(v.x_cg), Y(v.y_cg)) : ''}<text x="8" y="16" class="ptitle">Top view: x aft from nose datum →, drag components to move (Shift = x only)</text></svg>`;
    let sg = `<line x1="0" x2="${W}" y1="${oy2(0)}" y2="${oy2(0)}" class="chordplane"/>`;
    // root airfoil outline (NACA 00xx thickness distribution) for scale
    const af = []; for (let i = 0; i <= 40; i++) { const t = i / 40, xx = t * t; const yt = 5 * v.tc_r * (0.2969 * Math.sqrt(xx) - 0.126 * xx - 0.3516 * xx * xx + 0.2843 * xx ** 3 - 0.1036 * xx ** 4); af.push([xx * v.c_r, yt * v.c_r]); }
    if (fin(v.tc_r)) sg += `<path d="M${af.map(([x, z]) => X(xa + x) + ' ' + oy2(z)).join('L')}L${af.slice().reverse().map(([x, z]) => X(xa + x) + ' ' + oy2(-z)).join('L')}Z" class="wing" data-info="${root.Charts.reg(I('Root section', `<p>Root chord ${mm(v.c_r)} mm, ${f(v.tc_r * 100)} % thick (${mm(v.t_r)} mm). Symmetric 4-digit-style outline drawn for scale.</p>`))}"/>`;
    if (mp.env && mp.env.side.length > 2) sg += `<path d="M${mp.env.side.map(([x, z]) => X(x) + ' ' + oy2(z)).join('L')}Z" class="hull"/>`;
    sg += `<line x1="${X(0)}" x2="${X(0)}" y1="4" y2="${sideH - 4}" class="datum"/>`;
    if (fin(v.z_thrust)) sg += `<line x1="${X(xmin)}" x2="${X(xmax)}" y1="${oy2(v.z_thrust)}" y2="${oy2(v.z_thrust)}" class="thrustline" data-info="${root.Charts.reg(I('Thrust line', `<p>EDF axis at z = ${mm(v.z_thrust)} mm, ${mm(v.dz_T)} mm ${v.dz_T >= 0 ? 'above' : 'below'} the CG. Power-on/off elevon trim change at 520 km/h: ${f(v.ddelta_T)}°; at launch: ${f(v.ddelta_T_L)}°.</p>`))}"/>`;
    const side = `<svg viewBox="0 0 ${W} ${sideH}" class="layout" data-view="side" data-ox="${ox}" data-oy="${oz}" data-s="${s}">${sg}${compG('side')}${fin(v.x_cg) ? cgMark(X(v.x_cg), oy2(v.z_cg)) : ''}<text x="8" y="16" class="ptitle">Side view (z up)</text></svg>`;
    return top + side;
  }
  function shortName(n) {
    return n.replace(/Schübeler |Holybro |RadioMaster |KST |Gens ace |JP Hobby |ZTW Mantis G2 /g, '').split(/[ ,(]/).slice(0, 2).join(' ').slice(0, 14);
  }

  root.Views = { constraint, polar, fanCharts, vn, envelopeChart, layoutViews, varRow, notice, lacking };
})(this);
