// @ts-check
'use strict';
/* Hermes design model: variables (with meaning and high-speed guidance) and the equations
 * that connect them. All values SI; angles in RADIANS (schema v3).
 *
 * Model fidelity: rules tagged `fidelity` use relations whose validity for this low-aspect-ratio
 * BWB has NOT been established (legacy high-AR fits, empirical twist relation, non-lifting-body
 * neutral-point correction, single-fraction endurance). Their results are capped at "estimated"
 * confidence and carry the stated limitation wherever they are shown. */
var Model = (function () {
  /** @typedef {import('./types').VarDef} VarDef */
  /** @typedef {import('./types').RuleDef} RuleDef */
  /** @typedef {import('./types').Values} Values */
  /** @typedef {import('./types').Rating} Rating */
  const reqd = typeof module === 'object' && module.exports;
  /** @type {typeof import('./aero.js')} */
  const A = reqd ? require('./aero.js') : /** @type {any} */ (globalThis).Aero;
  /** @type {typeof import('./edf.js')} */
  const EDF = reqd ? require('./edf.js') : /** @type {any} */ (globalThis).EDF;
  const { G, CP, DEG } = A;
  /** @type {typeof import('./tolerances.js')} */
  const Tol = reqd ? require('./tolerances.js') : /** @type {any} */ (globalThis).Tolerances;

  /** @type {[string, string][]} */
  const GROUPS = [
    ['req', 'Mission & requirements'],
    ['atm', 'Atmosphere (ISA, design altitude)'],
    ['flow', 'Flight condition at target speed'],
    ['re', 'Reynolds numbers'],
    ['geo', 'Wing planform'],
    ['body', 'Centre-body, fin & inlets'],
    ['mass', 'Mass & loading'],
    ['aero', 'Aerodynamics — lift'],
    ['drag', 'Aerodynamics — drag & polar'],
    ['comp', 'Compressibility'],
    ['prop', 'Propulsion — DS-51-DIA HST'],
    ['elec', 'Electrical & battery'],
    ['perf', 'Performance'],
    ['cons', 'Constraint analysis (T/W – W/S)'],
    ['stab', 'Stability, trim & CG'],
    ['ctrl', 'Elevons & servos'],
    ['struct', 'Structure & V–n'],
    ['launch', 'Catapult launch'],
    ['mission', 'Mission, energy & level flight (segments)'],
    ['pack', 'Packaging (component-envelope checks)'],
  ];

  /** @type {VarDef[]} */
  const VARS = [];
  /** @type {Record<string, VarDef>} */
  const byId = {};
  /**
   * @param {string} id @param {string} sym @param {string} name @param {string} dim @param {string} unit
   * @param {string} group @param {string} desc @param {Partial<VarDef>} [o]
   */
  function V(id, sym, name, dim, unit, group, desc, o) {
    /** @type {VarDef} */
    const v = Object.assign({ id, sym, name, dim, unit, group, desc }, o || {});
    if (group === 'req' && v.kind === 'input') v.kind = 'requirement';
    VARS.push(v); byId[id] = v;
  }
  /** @param {string} m @returns {Rating} */ const good = m => ['g', m];
  /** @param {string} m @returns {Rating} */ const warn = m => ['a', m];
  /** @param {string} m @returns {Rating} */ const bad = m => ['r', m];
  /** @param {unknown} x @returns {x is number} */
  const isN = x => typeof x === 'number' && isFinite(x);

  /* ───────────── Mission & requirements ───────────── */
  V('V_tgt', 'V_tgt', 'Target maximum level speed', 'speed', 'km/h', 'req',
    'Design (maximum level) speed. Every "at target speed" value below is evaluated here.',
    { kind: 'input', hs: '520 km/h = 144.44 m/s. All drag, trim and thrust checks are made at this speed.' });
  V('h', 'h', 'Design altitude', 'len', 'm', 'req', 'Geometric altitude of the design point (ISA troposphere).', { kind: 'input' });
  V('dT', 'ΔT_ISA', 'ISA temperature offset', 'dtemp', 'K', 'req',
    'Temperature above standard. Singapore is typically ISA+15 K, which lowers density ≈5% (less drag, but less thrust and a higher stall speed).',
    { kind: 'input' });
  V('m_mtow', 'MTOW', 'Maximum take-off mass (requirement)', 'mass', 'kg', 'req',
    'Upper limit on take-off mass. Every loading configuration must stay at or below it. Performance uses the analysis mass m (see Mass & loading), which is set by the mass-basis selector.',
    { kind: 'input' });
  V('Vs_req', 'V_s,req', 'Maximum allowed stall speed', 'speed', 'm/s', 'req', 'Requirement: clean stall speed must be below this.', { kind: 'input' });
  V('t_req', 't_req', 'Required powered duration', 'time', 'min', 'req', 'Minimum powered flight time.', { kind: 'input' });
  V('SM_tgt', 'SM_tgt', 'Target static margin', 'frac', '%', 'req',
    'Static margin you want in flight, (x_np − x_cg)/MAC. The CG target line in the layout is placed here.',
    { kind: 'input', hs: 'Flying wings: 3–8 %. Lower margin = less reflex/trim drag; the autopilot supplies the damping.' });
  V('SM_min', 'SM_min', 'Minimum static margin (aft CG limit)', 'frac', '%', 'req', 'Aft CG limit expressed as the smallest acceptable static margin.',
    { kind: 'input', sug: [0.03, 'Typical autopilot-flown flying wing'] });
  V('n_lim', 'n_lim', 'Limit manoeuvre load factor', 'gload', 'g', 'req', 'Largest positive manoeuvre load factor the structure must carry without permanent deformation.',
    { kind: 'input', sug: [6, 'Small high-speed UAV'] });
  V('phi_turn', 'φ', 'Bank angle for turn constraint', 'angle', 'deg', 'req', 'Sustained level-turn bank angle for the constraint diagram; n = 1/cos φ.',
    { kind: 'input', sug: [60 * DEG, '2 g turn'] });
  V('V_turn', 'V_turn', 'Turn speed', 'speed', 'km/h', 'req', 'Speed for the sustained-turn constraint (e.g. turning on the speed course).',
    { kind: 'input', sug: [100, '≈ 360 km/h course turn'] });
  V('ROC_req', 'ROC_req', 'Required rate of climb', 'speed', 'm/s', 'req', 'Climb-rate requirement for the constraint diagram.',
    { kind: 'input', sug: [10, 'Spreadsheet: "not important"; modest value'] });
  V('V_climb', 'V_climb', 'Climb speed', 'speed', 'm/s', 'req', 'Airspeed at which the climb requirement is evaluated.',
    { kind: 'input', sug: [50, 'Above V_md for an EDF aircraft'] });
  V('G_launch', 'G_L', 'Climb gradient after launch', 'none', '–', 'req', 'Required climb gradient (rise/run) leaving the catapult.',
    { kind: 'input', sug: [0.1, '10 % gradient'] });
  V('kL', 'k_L', 'Launch speed factor V_launch/V_s', 'none', '–', 'req', 'Catapult exit speed as a multiple of stall speed.',
    { kind: 'input', sug: [1.15, 'Raymer: 1.1–1.2'] });
  V('a_cat', 'a_cat', 'Mean catapult acceleration', 'gload', 'g', 'req', 'Average longitudinal acceleration on the rail.',
    { kind: 'input', sug: [8, 'Bungee launchers: 5–15 g'] });
  V('V_cat_max', 'V_cat,max', 'Maximum catapult exit speed', 'speed', 'm/s', 'req', 'The fastest your launcher can throw the aircraft. Sets a wing-loading limit.',
    { kind: 'input' });
  V('f_mission', 'f_mis', 'Mean power fraction over the mission', 'frac', '%', 'req', 'Average shaft power as a fraction of maximum over the powered flight (launch, climb, runs, turns).',
    { kind: 'input', sug: [0.6, 'Speed runs + turns + climb'] });

  /* ───────────── Atmosphere ───────────── */
  V('T_amb', 'T', 'Static temperature', 'temp', '°C', 'atm', 'T = 288.15 − 0.0065·h + ΔT');
  V('p_amb', 'p', 'Static pressure', 'press', 'kPa', 'atm', 'p = 101325·(T_std/288.15)^5.2559');
  V('rho', 'ρ', 'Air density', 'dens', 'kg/m³', 'atm', 'ρ = p/(R·T)');
  V('sigma', 'σ', 'Density ratio', 'none', '–', 'atm', 'σ = ρ/1.225');
  V('a', 'a', 'Speed of sound', 'speed', 'm/s', 'atm', 'a = √(γ·R·T)');
  V('mu', 'μ', 'Dynamic viscosity', 'visc', 'Pa·s', 'atm', 'Sutherland: μ = 1.458×10⁻⁶·T^1.5/(T+110.4)');
  V('nu', 'ν', 'Kinematic viscosity', 'kvisc', 'm²/s', 'atm', 'ν = μ/ρ');

  /* ───────────── Flight condition ───────────── */
  V('M', 'M', 'Mach number at target speed', 'none', '–', 'flow', 'M = V/a',
    { rate: v => v.M < 0.6 ? good('Subsonic, well below transonic effects') : warn('Approaching transonic range') });
  V('q', 'q', 'Dynamic pressure at target speed', 'press', 'kPa', 'flow', 'q = ½ρV². Every aerodynamic force scales with q.',
    { hs: 'At 520 km/h q ≈ 12.6 kPa, about 150× the q at stall. Skin panels, hatches and elevons must be designed for it.' });
  V('beta', 'β', 'Prandtl–Glauert factor', 'none', '–', 'flow', 'β = √(1−M²). Lift slope and pressures grow as 1/β.');
  V('T_stag', 'T₀', 'Stagnation (total) temperature', 'temp', '°C', 'flow', 'T₀ = T + V²/(2c_p). Ram temperature at the nose, inlet lip and pitot.',
    { hs: 'About +10 K at 520 km/h. Air entering the EDF is warmer, so ESC/battery cooling air is warmer too.' });
  V('p_tot', 'p₀', 'Total (pitot) pressure', 'press', 'kPa', 'flow', 'p₀ = p·(1+0.2M²)^3.5 (isentropic). What the pitot measures, and the ideal inlet recovery.');
  V('Re_per_m', 'Re/l', 'Unit Reynolds number', 'perlen', '/m', 'flow', 'Re per metre of length = V/ν.');
  V('V_crit', 'V_crit', 'Critical speed (compressibility onset)', 'speed', 'km/h', 'flow', 'V_crit = M_crit·a. Above this, wave drag starts to rise.');

  /* ───────────── Reynolds numbers ───────────── */
  V('Re_MAC', 'Re_MAC', 'Reynolds number on MAC at target speed', 're', '–', 're', 'Re = V·MAC/ν. Governs skin friction on the wing.');
  V('Re_root', 'Re_root', 'Reynolds number at root chord', 're', '–', 're', 'Re = V·c_r/ν');
  V('Re_tip', 'Re_tip', 'Reynolds number at tip chord', 're', '–', 're', 'Re = V·c_t/ν');
  V('Re_body', 'Re_body', 'Reynolds number on body length', 're', '–', 're', 'Re = V·l_body/ν. Governs centre-body skin friction.');
  V('Re_MAC_stall', 'Re_MAC,s', 'Reynolds number on MAC at stall', 're', '–', 're', 'Low-speed Re sets the real airfoil Cl_max. Use polars at this Re when choosing Cl_max.');
  V('Re_tip_stall', 'Re_tip,s', 'Reynolds number at tip, at stall', 're', '–', 're', 'Tips stall first on a swept, tapered wing; low tip Re makes it worse.',
    { rate: v => v.Re_tip_stall < 1.5e5 ? warn('Low tip Re: expect early tip stall. Washout helps.') : good('Adequate tip Re') });
  V('Re_MAC_launch', 'Re_MAC,L', 'Reynolds number on MAC at launch speed', 're', '–', 're', 'Re at catapult exit.');
  V('x_tr', 'x_tr', 'Natural transition distance (Re = 5×10⁵)', 'len', 'mm', 're',
    'Distance from a leading edge where a smooth flat plate turns turbulent: x = 5×10⁵·ν/V.',
    { hs: 'At 520 km/h only the first few cm stay laminar, so skin friction is mostly turbulent. A very smooth finish still helps.' });

  /* ───────────── Planform ───────────── */
  V('b', 'b', 'Wing span', 'len', 'mm', 'geo', 'Tip-to-tip span of the trapezoidal wing (measured through the centre-body).', { kind: 'input' });
  V('c_r', 'c_r', 'Root chord (centreline)', 'len', 'mm', 'geo', 'Chord of the trapezoidal wing at the centreline.', { kind: 'input' });
  V('c_t', 'c_t', 'Tip chord', 'len', 'mm', 'geo', 'Chord at the wing tip.', { kind: 'input' });
  V('taper', 'λ', 'Taper ratio', 'none', '–', 'geo', 'λ = c_t/c_r',
    { rate: v => v.taper < 0.3 ? warn('Low taper → tip-stall tendency') : good('OK'), hs: 'λ ≈ 0.35–0.5 gives near-elliptic loading on a 20–30° swept wing.' });
  V('sweep_LE', 'Λ_LE', 'Leading-edge sweep', 'angle', 'deg', 'geo', 'Sweep of the leading edge.', { kind: 'input', hs: 'Sweep is what gives a flying wing its pitch lever arm (with washout). At M 0.42 it is not needed for compressibility.' });
  V('sweep_c4', 'Λ_c/4', 'Quarter-chord sweep', 'angle', 'deg', 'geo', 'tanΛ_n = tanΛ_LE − (4n/AR)·(1−λ)/(1+λ), n = 0.25');
  V('sweep_c2', 'Λ_c/2', 'Half-chord sweep', 'angle', 'deg', 'geo', 'Sweep at 50% chord (used by the Korn equation).');
  V('sweep_tmax', 'Λ_t', 'Sweep of max-thickness line', 'angle', 'deg', 'geo', 'Sweep at x/c of maximum thickness (used by the form factor and lift slope).');
  V('sweep_hinge', 'Λ_H', 'Elevon hinge-line sweep', 'angle', 'deg', 'geo', 'Sweep at the local elevon hinge chord fraction.');
  V('t_r', 't_r', 'Root thickness', 'len', 'mm', 'geo', 'Maximum thickness at the root chord.', { kind: 'input' });
  V('t_t', 't_t', 'Tip thickness', 'len', 'mm', 'geo', 'Maximum thickness at the tip chord.', { kind: 'input' });
  V('tc_r', '(t/c)_r', 'Root thickness ratio', 'frac', '%', 'geo', 't/c = t_r/c_r');
  V('tc_t', '(t/c)_t', 'Tip thickness ratio', 'frac', '%', 'geo', 't/c = t_t/c_t');
  V('tc', 't/c', 'Mean thickness ratio', 'frac', '%', 'geo', 'Mean of root and tip t/c.',
    { hs: 'Thinner cuts form drag (FF ∝ 1 + 1.5·t/c) but costs spar depth and battery volume. M_crit margin is large, so t/c is set by structure and volume, not Mach.' });
  V('xc_m', '(x/c)_m', 'Chordwise position of max thickness', 'frac', '%', 'geo', 'NACA 64A009: 40 % chord.', { kind: 'input' });
  V('theta_w', 'θ_w', 'Geometric washout (tip nose-down)', 'angle', 'deg', 'geo',
    'Twist between root and tip. On a flying wing it is what trims the aircraft with elevons neutral (Panknin).', { kind: 'input' });
  V('S_w', 'S_w', 'Trapezoidal wing area', 'area', 'dm²', 'geo', 'S_w = b·(c_r + c_t)/2');
  V('S_cb', 'S_cb', 'Extra centre-body reference area', 'area', 'dm²', 'geo',
    'Lifting area added by blending the centre-body beyond the trapezoid (0 if none). Use it to model the BWB centre-body lift.', { kind: 'input' });
  V('S_ref', 'S_ref', 'Reference wing area', 'area', 'dm²', 'geo', 'S_ref = S_w + S_cb. All coefficients are referenced to this.',
    { hs: 'For top speed, the smallest area that still meets stall/launch wins, because profile drag ∝ wetted area.' });
  V('AR_w', 'AR_w', 'Aspect ratio of trapezoid', 'none', '–', 'geo', 'AR_w = b²/S_w');
  V('AR', 'AR', 'Aspect ratio (reference)', 'none', '–', 'geo', 'AR = b²/S_ref', { hs: 'At CL ≈ 0.05 induced drag is <2 % of drag. High AR buys almost nothing at 520 km/h, so keep AR low for stiffness.' });
  V('MAC', 'c̄', 'Mean aerodynamic chord', 'len', 'mm', 'geo', 'c̄ = ⅔·c_r·(1+λ+λ²)/(1+λ)');
  V('y_MAC', 'y_MAC', 'Spanwise position of MAC', 'len', 'mm', 'geo', 'y = (b/6)·(1+2λ)/(1+λ)');
  V('x_apex', 'x_apex', 'Wing apex station (from nose datum)', 'len', 'mm', 'geo',
    'Station of the wing apex (root-chord leading edge on the centreline) measured aft from the datum: the nose plane, x = 0. Every station in the program uses this datum.',
    { kind: 'input', sug: [0.30, 'Placeholder: set where the wing sits on your body'] , sig: 4 });
  V('x_LE_MAC', 'x_LE,MAC', 'MAC leading-edge station (from nose datum)', 'len', 'mm', 'geo', 'x = x_apex + y_MAC·tanΛ_LE', { sig: 4 });
  V('x_tip_LE', 'x_tip', 'Tip leading-edge station (from nose datum)', 'len', 'mm', 'geo', 'x = x_apex + (b/2)·tanΛ_LE');
  V('V_wing', 'V_wing', 'Wing internal volume', 'vol', 'L', 'geo', 'Torenbeek: V ≈ 0.54·(S²/b)·(t/c)_r·(1+λ√τ+λ²τ)/(1+λ)², τ = (t/c)_t/(t/c)_r. Space for batteries or wiring.');
  V('S_wet_w', 'S_wet,w', 'Wing wetted area', 'area', 'dm²', 'geo', 'S_wet = S_w·(1.977 + 0.52·t/c)');

  /* ───────────── Body / inlets ───────────── */
  V('l_body', 'l_B', 'Centre-body length', 'len', 'mm', 'body', 'Overall body length from the nose datum to the tail. Filled from the layout envelope if left blank.', { kind: 'input' });
  V('w_body', 'w_B', 'Centre-body max width', 'len', 'mm', 'body', 'Largest width of the fuselage/centre-body. Filled from the component layout if left blank.',
    { kind: 'input', sug: [0.12, 'Placeholder; better taken from the layout'] });
  V('h_body', 'h_B', 'Centre-body max height', 'len', 'mm', 'body', 'Largest height of the fuselage/centre-body. Filled from the component layout if left blank.',
    { kind: 'input', sug: [0.10, 'Placeholder; better taken from the layout'] });
  V('d_body', 'd_eq', 'Equivalent body diameter', 'len', 'mm', 'body', 'd = √(w·h)');
  V('fineness', 'f', 'Fineness ratio', 'none', '–', 'body', 'f = l/d',
    { rate: v => v.fineness < 4 ? warn('Stubby body: form factor rising fast') : good('OK'), hs: 'Body pressure drag is lowest around f ≈ 6–8. Below 4 the form factor climbs steeply.' });
  V('S_wet_b', 'S_wet,B', 'Body wetted area', 'area', 'dm²', 'body', 'Torenbeek: S_wet = π·d·l·(1 − 2/f)^⅔·(1 + 1/f²)');
  V('S_fin', 'S_fin', 'Fin / winglet planform area (total)', 'area', 'dm²', 'body', 'Total planform area of vertical surfaces. Enter 0 if none.',
    { kind: 'input', sug: [0.006, 'Small central fin'] });
  V('c_fin', 'c_fin', 'Fin mean chord', 'len', 'mm', 'body', 'Mean chord of the fin(s).', { kind: 'input', sug: [0.09, ''] });
  V('tc_fin', '(t/c)_fin', 'Fin thickness ratio', 'frac', '%', 'body', 'Fin section t/c.', { kind: 'input', sug: [0.08, ''] });
  V('S_wet_fin', 'S_wet,fin', 'Fin wetted area', 'area', 'dm²', 'body', 'S_wet = S_fin·(1.977 + 0.52·t/c)');
  V('S_wet_tot', 'S_wet', 'Total wetted area', 'area', 'dm²', 'body', 'Wing + body + fin.');
  V('n_inlet', 'n_in', 'Number of inlets', 'none', '–', 'body', 'Bifurcated inlet = 2.', { kind: 'input' });
  V('A_inlet_each', 'A_in,1', 'Inlet area (each)', 'area', 'cm²', 'body', 'Throat/highlight area of one inlet.', { kind: 'input' });
  V('A_inlet', 'A_in', 'Total inlet area', 'area', 'cm²', 'body', 'A_in = n·A_in,1');
  V('inlet_FSA', 'A_in/FSA', 'Inlet area / fan swept area', 'frac', '%', 'body', 'Inlet sizing ratio.');
  V('x_inlet', 'x_in', 'Inlet lip distance from nose', 'len', 'mm', 'body', 'Run of boundary layer ahead of the inlet.', { kind: 'input', sug: [0.25, ''] });
  V('delta_BL', 'δ_BL', 'Boundary-layer thickness at inlet', 'len', 'mm', 'body', 'Turbulent flat plate: δ = 0.37·x/Re_x^0.2.',
    { hs: 'Flush/side inlets swallowing this layer lose pressure recovery. Use a diverter at least this tall, or accept the loss.' });

  /* ───────────── Mass ───────────── */
  V('m', 'm', 'Analysis mass', 'mass', 'kg', 'mass',
    'The single mass used by performance, stall, launch and structural calculations. Set explicitly by the mass basis: either the MTOW requirement (conservative sizing) or the actual mass of the active loading configuration.',
    { readonly: true, hs: 'Mass hardly changes top speed (CL is tiny at 520 km/h) but directly sets stall speed, launch speed and gust loads.' });
  V('W', 'W', 'Weight', 'force', 'N', 'mass', 'W = m·g');
  V('WS', 'W/S', 'Wing loading', 'wl', 'N/m²', 'mass', 'W/S_ref',
    { rate: v => isN(v.WS_max) ? (v.WS <= v.WS_max * 1.001 ? good('Within stall/launch limit') : bad('Exceeds the stall/launch wing-loading limit')) : null,
      hs: 'The fastest design sits on the stall/launch limit line, i.e. the highest W/S the low-speed requirements allow.' });
  V('m_layout', 'm_lay', 'Mass of placed components (active case)', 'mass', 'g', 'mass', 'Sum of the components included in the active loading case (CG & Layout tab).');
  V('m_unalloc', 'm_free', 'Unallocated mass reserve to MTOW', 'mass', 'g', 'mass', 'MTOW − m_layout − m_growth: mass budget still available after the growth allowance (or overrun if negative).',
    { rate: v => v.m_unalloc >= 0 ? good('Under target mass') : bad('Component list exceeds MTOW') });
  V('f_growth', 'f_grow', 'Mass-growth allowance', 'frac', '%', 'mass',
    'Design margin held for mass growth as a fraction of the configuration mass. A design margin — not a safety factor, reserve or model uncertainty.',
    { kind: 'input', sug: [0.10, 'Conceptual design: 10–15 %'] });
  V('m_growth', 'm_grow', 'Mass-growth allowance', 'mass', 'g', 'mass', 'f_growth × m_layout');
  V('m_config_growth', 'm_cfg+g', 'Configuration mass incl. growth', 'mass', 'kg', 'mass', 'm_layout + m_growth',
    { rate: v => isN(v.m_mtow) ? (v.m_config_growth <= v.m_mtow + Tol.T.MASS_ABS ? good('Within MTOW including growth') : bad('Exceeds MTOW once growth is allowed for')) : null });
  V('m_batt', 'm_bat', 'Battery mass (active case)', 'mass', 'g', 'mass', 'Components with category "Battery".');
  V('m_prop', 'm_prop', 'Propulsion + ESC mass', 'mass', 'g', 'mass', 'Components with category "Propulsion" or "ESC".');
  V('f_batt', 'm_bat/m', 'Battery mass fraction', 'frac', '%', 'mass', 'm_bat/m_layout (active configuration)');
  V('f_prop', 'm_prop/m', 'Propulsion mass fraction', 'frac', '%', 'mass', 'm_prop/m_layout (active configuration)');
  V('PW', 'P/m', 'Specific power', 'spower', 'W/kg', 'mass', 'P_shaft,max/m',
    { rate: v => v.PW > 1200 ? good('Speed-record class') : warn('Low power-to-mass for 500+ km/h') });

  /* ───────────── Lift ───────────── */
  V('Cl_max2D', 'Cl_max', 'Airfoil max lift coefficient (2-D)', 'none', '–', 'aero', 'Section Cl_max of NACA 64A009 at the stall Reynolds number.',
    { kind: 'input', sug: [1.0, 'NACA 64A009 at Re ≈ 5×10⁵–10⁶'] });
  V('eta_a', 'η_a', 'Airfoil efficiency Clα/2π', 'none', '–', 'aero', 'Ratio of real section lift slope to 2π.', { kind: 'input', sug: [0.95, 'Typical'] });
  V('CLa', 'CL_α', 'Wing lift-curve slope (at target Mach)', 'perrad', '/rad', 'aero',
    'DATCOM/Helmbold: CLα = 2πAR / [2 + √(4 + (AR²β²/η²)(1 + tan²Λ_t/β²))]');
  V('CLa_low', 'CL_α,0', 'Wing lift-curve slope (low speed)', 'perrad', '/rad', 'aero', 'Same formula at the stall Mach number.');
  V('CLmax', 'CL_max', 'Wing maximum lift coefficient (clean)', 'none', '–', 'aero', 'Raymer: CL_max ≈ 0.9·Cl_max·cos Λ_c/4',
    { hs: 'This is the lever that lets you shrink the wing. Every +10 % CL_max allows 10 % less area (less drag) at the same stall speed.' });
  V('CL_V', 'CL', 'Lift coefficient at target speed', 'none', '–', 'aero', 'CL = W/(q·S)',
    { hs: 'Tiny (≈0.05) at 520 km/h, so the airfoil should have minimum drag near zero lift: a symmetric/thin section like 64A009 is right.' });
  V('alpha_V', 'α', 'Angle of attack at target speed', 'angle', 'deg', 'aero', 'α = CL/CLα (symmetric airfoil, α₀ = 0).');
  V('alpha_stall', 'α_s', 'Approximate stall angle', 'angle', 'deg', 'aero', 'α_s ≈ CL_max/CLα,0 + 2° (non-linear allowance).');
  V('Cp_crit', 'Cp*', 'Critical pressure coefficient', 'none', '–', 'aero', 'Cp* = 2/(γM²)·[((2+(γ−1)M²)/(γ+1))^(γ/(γ−1)) − 1]. Local Cp below this means local supersonic flow.');

  /* ───────────── Drag ───────────── */
  V('k_lam', 'x_lam', 'Laminar-run fraction', 'frac', '%', 'drag', 'Fraction of each surface assumed laminar.', { kind: 'input', sug: [0.1, 'Smooth composite at Re ≈ 10⁶'] });
  V('Q_w', 'Q', 'Wing–body interference factor', 'none', '–', 'drag', 'Raymer Q; 1.0 for a well-blended BWB.', { kind: 'input', sug: [1.0, 'Blended'] });
  V('k_misc', 'k_misc', 'Miscellaneous drag allowance', 'frac', '%', 'drag', 'Leakage, protuberances, pitot, inlet/nozzle lips, as a fraction of component drag.',
    { kind: 'input', sug: [0.08, '5–10 %'] });
  V('Cf_w', 'C_f,w', 'Wing skin-friction coefficient', 'none', '–', 'drag', 'C_f = 0.455/(log₁₀Re)^2.58/(1+0.144M²)^0.65, mixed with laminar 1.328/√Re');
  V('Cf_b', 'C_f,B', 'Body skin-friction coefficient', 'none', '–', 'drag', 'Same, at body Re.');
  V('Cf_fin', 'C_f,fin', 'Fin skin-friction coefficient', 'none', '–', 'drag', 'Same, at fin Re.');
  V('FF_w', 'FF_w', 'Wing form factor', 'none', '–', 'drag', 'FF = [1 + 0.6/(x/c)_m·t/c + 100(t/c)⁴]·[1.34M^0.18·cos^0.28Λ_t]');
  V('FF_b', 'FF_B', 'Body form factor', 'none', '–', 'drag', 'FF = 1 + 60/f³ + f/400');
  V('FF_fin', 'FF_fin', 'Fin form factor', 'none', '–', 'drag', 'Lifting-surface FF with fin t/c, 30 % max-thickness, unswept.');
  V('CD0_w', 'CD₀,w', 'Wing zero-lift drag', 'none', '–', 'drag', 'C_f·FF·Q·S_wet/S_ref');
  V('CD0_b', 'CD₀,B', 'Body zero-lift drag', 'none', '–', 'drag', 'C_f·FF·S_wet/S_ref');
  V('CD0_fin', 'CD₀,fin', 'Fin zero-lift drag', 'none', '–', 'drag', 'C_f·FF·1.04·S_wet/S_ref');
  V('CD0_build', 'CD₀,build', 'Zero-lift drag — component build-up', 'none', '–', 'drag', '(CD₀,w + CD₀,B + CD₀,fin)·(1 + k_misc)',
    { rate: v => isN(v.CD0) && v.CD0_build ? (Math.abs(v.CD0_build / v.CD0 - 1) < 0.15 ? good('Agrees with CD₀ in use') : warn(`Differs from CD₀ in use by ${Math.round((v.CD0_build / v.CD0 - 1) * 100)} %`)) : null });
  V('CD0', 'CD₀', 'Zero-lift drag coefficient (in use)', 'none', '–', 'drag',
    'Parasite drag coefficient used everywhere. Comes from your drag at target speed if entered, otherwise from the component build-up.',
    { hs: 'THE top-speed parameter. At 520 km/h ≈98 % of drag is CD₀: V_max ∝ CD₀^(−⅓) at constant thrust power.' });
  V('e', 'e', 'Oswald span efficiency', 'none', '–', 'drag', 'Nita & Scholz: e = k_D0·k_M/(1 + f(λ−Δλ)·AR)');
  V('K', 'K', 'Induced-drag factor', 'none', '–', 'drag', 'K = 1/(π·e·AR)');
  V('CDi_V', 'CD_i', 'Induced drag coefficient at target speed', 'none', '–', 'drag', 'CD_i = K·CL²');
  V('CD_V', 'CD', 'Total drag coefficient at target speed', 'none', '–', 'drag', 'CD = CD₀ + K·CL² + CD_wave');
  V('D_V', 'D', 'Drag at target speed', 'force', 'N', 'drag', 'D = q·S·CD. Enter a measured/CFD value to back-solve CD₀.', { kind: 'input' });
  V('D0_V', 'D₀', 'Parasite drag at target speed', 'force', 'N', 'drag', 'q·S·CD₀');
  V('Di_V', 'D_i', 'Induced drag at target speed', 'force', 'N', 'drag', 'q·S·K·CL²');
  V('pct_induced', 'D_i/D', 'Induced share of drag at target speed', 'frac', '%', 'drag', 'CD_i/CD');
  V('LD_V', 'L/D', 'Lift-to-drag at target speed', 'none', '–', 'drag', 'CL/CD. Low at top speed: the aircraft is far above its best-L/D speed.');
  V('LDmax', '(L/D)_max', 'Maximum lift-to-drag ratio', 'none', '–', 'drag', '(L/D)max = 1/(2√(K·CD₀))');
  V('CL_LDmax', 'CL*', 'CL for (L/D)max', 'none', '–', 'drag', 'CL* = √(CD₀/K). Tangent point from the origin on the polar.');
  V('V_md', 'V_md', 'Minimum-drag speed', 'speed', 'm/s', 'drag', 'V = √(2W/(ρS·CL*)). Best glide / max range (jet-like) speed.');
  V('D_min', 'D_min', 'Minimum drag', 'force', 'N', 'drag', 'D_min = W/(L/D)max');
  V('V_mp', 'V_mp', 'Minimum-power speed', 'speed', 'm/s', 'drag', 'V_mp = V_md/3^¼. Max endurance / loiter speed.');
  V('P_min', 'P_min', 'Minimum thrust power required', 'power', 'W', 'drag', 'D·V at V_mp; CD = 4CD₀ there.');
  V('P_req_V', 'P_req', 'Thrust power required at target speed', 'power', 'kW', 'drag', 'P = D·V. The power the jet must deliver to the airframe.');
  V('f_e', 'f', 'Equivalent flat-plate area', 'area', 'cm²', 'drag', 'f = CD₀·S_ref. Compare designs independent of S_ref.',
    { hs: 'The single number to minimise. Every 10 cm² of flat-plate area costs ≈ 1.3 N at 520 km/h.' });
  V('Cfe', 'C_fe', 'Equivalent skin-friction coefficient', 'none', '–', 'drag', 'C_fe = CD₀·S_ref/S_wet. Clean composite jets reach ≈0.003–0.004.');

  /* ───────────── Compressibility ───────────── */
  V('M_dd', 'M_DD', 'Drag-divergence Mach (Korn)', 'none', '–', 'comp', 'M_DD = κ_A/cosΛ − (t/c)/cos²Λ − CL/(10cos³Λ), κ_A = 0.87 (6-series), Λ = Λ_c/2');
  V('M_crit', 'M_crit', 'Critical Mach number', 'none', '–', 'comp', 'M_crit = M_DD − (0.1/80)^⅓');
  V('dM_crit', 'ΔM', 'Mach margin M_crit − M', 'none', '–', 'comp', 'Positive = no wave drag at target speed.',
    { rate: v => v.dM_crit > 0.1 ? good('Large margin: compressibility negligible') : v.dM_crit > 0.03 ? warn('Small margin') : bad('Wave drag present'),
      hs: 'A large margin means you could use a thicker section (more spar and volume) or less sweep without a drag penalty.' });
  V('CD_wave', 'CD_w', 'Wave drag coefficient', 'none', '–', 'comp', "Lock's law: CD_w = 20·(M − M_crit)⁴ for M > M_crit.");

  /* ───────────── Propulsion ───────────── */
  V('FSA', 'FSA', 'Fan swept area', 'area', 'cm²', 'prop', 'DS-51-DIA HST: 51 cm² (0.0051 m²).', { kind: 'input' });
  V('A_noz', 'A_e', 'Exhaust nozzle exit area', 'area', 'cm²', 'prop', 'Nozzle exit area. Schübeler publish curves for 29.6, 37.5 and 51 cm².',
    { kind: 'input', rate: v => isN(v.lam_V) && v.lam_V > 0.55 && v.noz_ratio > 0.62 ? warn('At this λ a smaller nozzle (29.6 cm²) gives more thrust. See Optimiser.') : good('Suited to the operating λ'),
      hs: 'Smaller nozzle = higher jet speed = thrust holds up at high flight speed. At λ ≈ 0.75 the 29.6 cm² nozzle beats 37.5 cm² by ≈10–15 % thrust.' });
  V('d_noz', 'd_e', 'Nozzle exit diameter (open)', 'len', 'mm', 'prop', 'd = √(4A/π), no tail-cone.');
  V('noz_ratio', 'A_e/FSA', 'Nozzle area ratio', 'frac', '%', 'prop', 'A_e/FSA. Speed EDFs run ≈ 55–75 %.');
  V('D_rotor', 'D_fan', 'Rotor outer diameter', 'len', 'mm', 'prop', 'Rotor tip diameter; converts RPM to tip speed u_a = π·D·n/60.',
    { kind: 'input', sug: [0.090, 'Verify on the Schübeler datasheet'] });
  V('Kv', 'Kv', 'Motor Kv', 'rpm', 'rpm', 'prop', 'DSM4341-1050: 1050 rpm/V.', { kind: 'input' });
  V('N_s', 'N_s', 'Cells in series', 'none', '–', 'prop', '12S = 2 × 6S.', { kind: 'input' });
  V('eta_Kv', 'η_Kv', 'Loaded-RPM factor', 'none', '–', 'prop', 'Loaded RPM / (Kv·V_loaded): motor speed droop under load, beyond the pack voltage sag.', { kind: 'input', sug: [0.9, 'Inrunner at max load'] });
  V('V_pack_load', 'U_load', 'Loaded pack voltage at target speed (full power)', 'voltage', 'V', 'prop', 'U = V_oc − I·R_pack at the full-throttle operating point (voltage sag).');
  V('dV_sag_V', 'ΔU_sag', 'Voltage sag at target speed (full power)', 'voltage', 'V', 'prop', 'V_oc − U_load.',
    { rate: v => isN(v.V_pack_nom) ? (v.dV_sag_V / v.V_pack_nom < 0.12 ? good('< 12 % sag') : v.dV_sag_V / v.V_pack_nom < 0.2 ? warn('Significant sag: RPM and thrust reduced') : bad('Excessive sag: pack under-sized or high resistance')) : null });
  V('RPM_max', 'n_ceil', 'RPM ceiling before voltage sag', 'rpm', 'rpm', 'prop', 'n = Kv·U_nom·η_Kv. The attainable RPM is lower: Kv × LOADED voltage × η_Kv (solved at each condition).');
  V('ua_max', 'u_a,ceil', 'Tip-speed ceiling before voltage sag', 'speed', 'm/s', 'prop', 'u_a = π·D·n_ceil/60');
  V('P_shaft_max', 'P_max', 'Motor shaft-power rating', 'power', 'kW', 'prop', 'Continuous shaft power the motor/fan combination is rated for (the motor limit). Battery, ESC and voltage limits are applied separately.',
    { kind: 'input', sug: [5000, 'Check the Schübeler spec for DSM4341 + DS-51 on 12S'] });
  V('k_inlet', 'k_in', 'Inlet thrust factor', 'none', '–', 'prop', 'Installed/chart thrust ratio for inlet pressure recovery, relative to the Schübeler test inlet (which already includes an inlet-loss factor of 0.032). Low-order factor.',
    { kind: 'input', sug: [0.97, 'Bifurcated flush inlets, good lips'] });
  V('k_duct', 'k_duct', 'Duct friction/turning thrust factor', 'none', '–', 'prop', 'Thrust factor for duct friction and bends.', { kind: 'input', sug: [0.98, 'Short, gently curved ducts'] });
  V('k_leak', 'k_leak', 'Leakage thrust factor', 'none', '–', 'prop', 'Thrust factor for leaks at duct joints and tip clearance growth.', { kind: 'input', sug: [0.99, 'Sealed joints'] });
  V('k_fan', 'k_fan', 'Fan installation thrust factor', 'none', '–', 'prop', 'Thrust factor for inflow distortion/swirl at the fan face.', { kind: 'input', sug: [0.98, 'Distortion from bifurcated inlets'] });
  V('k_noz', 'k_noz', 'Nozzle thrust factor', 'none', '–', 'prop', 'Thrust factor for nozzle/tail-pipe losses.', { kind: 'input', sug: [0.98, 'Short conical nozzle'] });
  V('k_inst', 'k_inst', 'Installed thrust factor (product)', 'none', '–', 'prop', 'k_inlet·k_duct·k_leak·k_fan·k_noz. Applied to chart thrust at the same shaft power.',
    { rate: v => v.k_inst > 0.85 ? good('Installation losses < 15 %') : warn('Large installation losses') });
  V('ua_V', 'u_a', 'Tip speed at target speed', 'speed', 'm/s', 'prop', 'Operating tip speed at the power/RPM limit.');
  V('RPM_V', 'n', 'Fan RPM at target speed', 'rpm', 'rpm', 'prop', 'n = 60·u_a/(π·D)');
  V('lam_V', 'λ', 'Advance ratio at target speed', 'none', '–', 'prop', 'λ = V/u_a (Schübeler chart x-axis).');
  V('KF_V', 'K_F', 'Thrust figure at target speed', 'none', '–', 'prop', 'From the DS-51-DIA HST chart at λ and A_e.');
  V('KP_V', 'K_P', 'Power figure at target speed', 'none', '–', 'prop', 'From the DS-51-DIA HST chart at λ and A_e.');
  V('eta_p_V', 'η_prop', 'Propulsive efficiency at target speed', 'frac', '%', 'prop', 'η = K_F·λ/K_P = T·V/P_shaft',
    { rate: v => v.eta_p_V > 0.6 ? good('Near the chart optimum') : warn('Off-optimum: check nozzle area / RPM') });
  V('T_V', 'T', 'Thrust available at target speed', 'force', 'N', 'prop', 'T = ½·K_F·ρ·FSA·u_a²');
  V('P_V', 'P_shaft', 'Shaft power at target speed', 'power', 'kW', 'prop', 'P = ½·K_P·ρ·FSA·u_a³');
  V('T_static', 'T₀', 'Static thrust', 'force', 'kgf', 'prop', 'Thrust at λ = 0 at the same limits.');
  V('TW_static', 'T₀/W', 'Static thrust-to-weight', 'none', '–', 'prop', 'T₀/W. The y-axis of the constraint diagram.');
  V('lapse_V', 'T/T₀', 'Thrust lapse at target speed', 'frac', '%', 'prop', 'T(V)/T₀ — used to convert constraint lines to static T/W.');
  V('V_e', 'V_j', 'Jet (efflux) velocity at target speed', 'speed', 'm/s', 'prop', 'Momentum: T = ρA_eV_j(V_j − V) → V_j = [V + √(V² + 4T/(ρA_e))]/2');
  V('mdot', 'ṁ', 'Mass flow through fan', 'mdot', 'kg/s', 'prop', 'ṁ = ρ·A_e·V_j');
  V('A_cap', 'A_∞', 'Capture streamtube area at target speed', 'area', 'cm²', 'prop', 'A_∞ = ṁ/(ρV). Free-stream area of air actually swallowed.');
  V('MFR', 'A_∞/A_in', 'Inlet mass-flow ratio', 'frac', '%', 'prop', 'A_∞/A_in. <1 means the inlet spills air at high speed.',
    { rate: v => v.MFR >= 0.6 && v.MFR <= 0.9 ? good('Good high-speed inlet sizing') : v.MFR < 0.6 ? warn('Inlet oversized for high speed: spillage drag. See recommended area.') : warn('Inlet close to capture area: poor static/launch recovery') });
  V('A_inlet_rec', 'A_in,rec', 'Recommended total inlet area', 'area', 'cm²', 'prop', 'A_∞/0.75: mass-flow ratio 0.75 at target speed (low spillage, adequate static recovery).');
  V('eta_F', 'η_F', 'Ideal Froude efficiency', 'frac', '%', 'prop', 'η_F = 2/(1 + V_j/V). Upper bound for the jet; compare with η_prop.');
  V('M_tip', 'M_tip', 'Fan tip Mach number', 'none', '–', 'prop', 'u_a/a (rotational only).', { rate: v => v.M_tip < 0.75 ? good('OK') : warn('High tip Mach: noise & losses') });
  V('V_max', 'V_max', 'Achievable maximum level speed', 'speed', 'km/h', 'prop', 'Solves T_avail(V) = D(V) with the chart thrust model and the drag polar.',
    { rate: v => isN(v.V_tgt) ? (v.V_max >= v.V_tgt ? good('Meets target speed') : bad(`Short of target by ${Math.round((v.V_tgt - v.V_max) * 3.6)} km/h`)) : null,
      hs: 'The headline result. See the Optimiser tab for which input buys the most km/h.' });
  V('T_margin', 'T − D', 'Excess thrust at target speed', 'force', 'N', 'prop', 'T_avail − D at V_tgt.',
    { rate: v => v.T_margin >= 0 ? good('Thrust exceeds drag') : bad('Not enough thrust at target speed') });

  /* ───────────── Electrical ───────────── */
  V('eta_m', 'η_m', 'Motor efficiency', 'frac', '%', 'elec', '', { kind: 'input', sug: [0.9, 'Large inrunner at full load'] });
  V('eta_esc', 'η_ESC', 'ESC efficiency', 'frac', '%', 'elec', '', { kind: 'input', sug: [0.97, ''] });
  V('V_cell_nom', 'V_cell,nom', 'Cell nominal voltage', 'voltage', 'V', 'elec', 'LiPo nominal (mid-charge open-circuit) cell voltage. Used for energy and nominal performance.', { kind: 'input' });
  V('V_cell_full', 'V_cell,full', 'Cell fully charged voltage', 'voltage', 'V', 'elec', 'Open-circuit voltage at 100 % charge.', { kind: 'input' });
  V('V_cell_end', 'V_cell,end', 'Cell open-circuit voltage at end of usable window', 'voltage', 'V', 'elec', 'OCV when the usable fraction has been used (landing).', { kind: 'input', sug: [3.65, 'LiPo at ≈20 % remaining'] });
  V('V_cell_min', 'V_cell,min', 'Minimum loaded cell voltage', 'voltage', 'V', 'elec', 'Loaded-voltage floor (cut-off) the system must stay above.', { kind: 'input', sug: [3.3, 'Common LiPo loaded cut-off'] });
  V('R_cell', 'R_cell', 'Cell internal resistance', 'resist', 'mΩ', 'elec', 'DC internal resistance per cell (datasheet or measured).', { kind: 'input', sug: [0.003, 'High-C 6S 3.3 Ah LiPo, ≈2.5–4 mΩ/cell — measure your pack'] });
  V('N_p', 'N_p', 'Cells in parallel', 'none', '–', 'elec', '1 for two 6S packs in series.', { kind: 'input' });
  V('R_wire', 'R_wire', 'Wiring + connector resistance', 'resist', 'mΩ', 'elec', 'Series resistance of harness, connectors and current sensor.', { kind: 'input', sug: [0.002, '8–10 AWG + AS150/QS8'] });
  V('R_pack', 'R_pack', 'Pack + wiring resistance', 'resist', 'mΩ', 'elec', 'R = N_s·R_cell/N_p + R_wire');
  V('V_pack_nom', 'U_nom', 'Nominal pack voltage', 'voltage', 'V', 'elec', 'U = N_s·V_cell,nom');
  V('V_pack_full', 'U_full', 'Fully charged pack voltage', 'voltage', 'V', 'elec', 'U = N_s·V_cell,full',
    { rate: v => isN(v.V_esc_max) ? (v.V_pack_full <= v.V_esc_max ? good('Within ESC voltage rating') : bad('Exceeds ESC maximum voltage')) : null });
  V('V_pack_end', 'U_end', 'Pack OCV at end of usable energy', 'voltage', 'V', 'elec', 'U = N_s·V_cell,end');
  V('V_min_pack', 'U_min', 'Minimum loaded pack voltage', 'voltage', 'V', 'elec', 'U = N_s·V_cell,min');
  V('P_batt_max', 'P_bat,max', 'Maximum deliverable pack power (nominal OCV)', 'power', 'kW', 'elec', 'V_oc²/(4R): the most power the pack can deliver, at half its open-circuit voltage.');
  V('C_burst', 'C_burst', 'Pack burst C-rating', 'none', '–', 'elec', 'Short-duration discharge rating.', { kind: 'input', sug: [120, 'Typical 2× continuous for ≈10 s'] });
  V('t_burst', 't_burst', 'Burst rating duration', 'time', 's', 'elec', 'How long the burst rating may be used (thermal-duration assumption).', { kind: 'input', sug: [10, 'Datasheet-style 10 s'] });
  V('I_batt_burst', 'I_bat,burst', 'Pack burst current limit', 'current', 'A', 'elec', 'I = C·C_burst');
  V('I_esc_burst', 'I_ESC,burst', 'ESC burst rating', 'current', 'A', 'elec', 'Short-duration ESC rating. If blank, the continuous rating is used.', { kind: 'input' });
  V('I_lim_burst', 'I_lim,burst', 'Burst current limit (min of ESC, pack)', 'current', 'A', 'elec', 'min(I_ESC,burst, I_bat,burst)');
  V('V_esc_max', 'U_ESC,max', 'ESC maximum input voltage', 'voltage', 'V', 'elec', 'Highest pack voltage the ESC accepts.', { kind: 'input', sug: [58.8, '14S HV class (14 × 4.2 V)'] });
  V('P_aux', 'P_aux', 'Total auxiliary electrical load', 'power', 'W', 'elec', 'P_avionics + P_servo + P_payload');
  V('P_elec_max', 'P_el,max', 'Electrical power at motor rating', 'power', 'kW', 'elec', 'P_el = P_max/(η_m·η_ESC) + P_aux (upper bound; battery/ESC limits may prevent reaching it).');
  V('I_max', 'I_max', 'Full-throttle static current', 'current', 'A', 'elec', 'Current at full throttle, V = 0 (coupled solve with voltage sag); usually the highest current in flight.');
  V('P_elec_V', 'P_el', 'Electrical power at target speed (full throttle)', 'power', 'kW', 'elec', 'P_shaft/(η_m·η_ESC) + P_aux at the full-throttle operating point.');
  V('I_V', 'I', 'Current at target speed (full throttle)', 'current', 'A', 'elec', 'From P_el = V_oc·I − I²R (physical root).');
  V('C_Ah', 'C', 'Pack capacity', 'charge', 'mAh', 'elec', 'Capacity of the series string (2 × 6S → one pack capacity).',
    { kind: 'input', sug: [3.3, '6S ≤ 482 g class; replace with chosen pack'] });
  V('C_rate', 'C-rate', 'Pack continuous C-rating', 'none', '–', 'elec', '', { kind: 'input', sug: [60, ''] });
  V('I_batt_max', 'I_bat,max', 'Pack continuous current limit', 'current', 'A', 'elec', 'I = C·C-rate');
  V('I_esc', 'I_ESC', 'ESC continuous rating', 'current', 'A', 'elec', '200 A class HV OPTO.', { kind: 'input' });
  V('I_lim', 'I_lim', 'Current limit (min of ESC, pack)', 'current', 'A', 'elec', 'min(I_ESC, I_bat,max)');
  V('f_use', 'f_use', 'Usable capacity fraction', 'frac', '%', 'elec', '', { kind: 'input', sug: [0.8, 'Land with 20 %'] });
  V('E_bat', 'E', 'Pack energy', 'energy', 'Wh', 'elec', 'E = U_nom·C');
  V('E_use', 'E_use', 'Usable energy', 'energy', 'Wh', 'elec', 'E_use = f_use·E');
  V('t_full', 't_full', 'Full-power duration', 'time', 'min', 'elec', 't = E_use/P_el,max');
  V('t_mission', 't_mis', 'Powered duration (mission mix)', 'time', 'min', 'elec', 't = E_use/(f_mis·P_el,max)',
    { rate: v => isN(v.t_req) ? (v.t_mission >= v.t_req ? good('Meets duration requirement') : bad('Short of required duration')) : null });
  V('C_req', 'C_req', 'Capacity required for t_req', 'charge', 'mAh', 'elec', 'C = f_mis·P_el,max·t_req/(U_nom·f_use)',
    { rate: v => isN(v.C_Ah) ? (v.C_Ah >= v.C_req ? good('Pack is large enough') : bad('Pack too small for the duration requirement')) : null });
  V('Crate_req', 'C_req-rate', 'Required C-rate at max current', 'none', '–', 'elec', 'I_max/C',
    { rate: v => isN(v.C_rate) ? (v.Crate_req <= v.C_rate * 0.8 ? good('Within 80 % of rating') : v.Crate_req <= v.C_rate ? warn('Near pack rating') : bad('Exceeds pack C-rating')) : null });
  V('ESC_margin', 'I_ESC/I_max', 'ESC current margin', 'none', '–', 'elec', '≥ 1.2 recommended.',
    { rate: v => v.ESC_margin >= 1.2 ? good('≥ 20 % margin') : v.ESC_margin >= 1 ? warn('Less than 20 % margin') : bad('ESC under-rated') });
  V('e_spec', 'e_bat', 'Pack specific energy', 'specE', 'Wh/kg', 'elec', 'E/m_bat. LiPo ≈ 130–180 Wh/kg.');
  V('P_avionics', 'P_av', 'Avionics electrical load', 'power', 'W', 'elec', 'Continuous load of autopilot, GPS, receiver, telemetry, logger and sensors (from the pack, via BEC).',
    { kind: 'input', sug: [6, 'Pixhawk 6C Mini + M10 GPS + RX + SiK + logger ≈ 5–7 W'] });
  V('P_servo', 'P_srv', 'Servo mean electrical load', 'power', 'W', 'elec', 'Average servo power over the flight.', { kind: 'input', sug: [2, 'Two micro servos, active flight'] });
  V('P_payload', 'P_pl', 'Payload electrical load', 'power', 'W', 'elec', 'Enter 0 if the payload is unpowered.', { kind: 'input', sug: [0, 'Unpowered payload'] });
  V('f_reserve', 'f_res', 'Energy reserve (fraction of usable)', 'frac', '%', 'elec',
    'Operational reserve kept unused at landing, as a fraction of usable energy. This is an operational reserve, not a safety factor or a model-uncertainty allowance.',
    { kind: 'input', sug: [0.15, 'Typical small-UAV reserve'] });

  /* ───────────── Performance ───────────── */
  V('ROC_climb', 'ROC', 'Rate of climb at climb speed', 'speed', 'm/s', 'perf', 'ROC = (T − D)·V/W',
    { rate: v => isN(v.ROC_req) ? (v.ROC_climb >= v.ROC_req ? good('Meets requirement') : bad('Below requirement')) : null });
  V('gamma_climb', 'γ', 'Climb angle', 'angle', 'deg', 'perf', 'γ = asin(ROC/V)');
  V('n_sust', 'n_sust', 'Max sustained load factor at turn speed', 'gload', 'g', 'perf', 'n = (qS/W)·√((T/(qS) − CD₀)/K)');
  V('R_turn', 'R', 'Turn radius at n_sust', 'len', 'm', 'perf', 'R = V²/(g√(n²−1))');
  V('w_turn', 'ω', 'Turn rate at n_sust', 'rate', 'deg/s', 'perf', 'ω = g√(n²−1)/V');
  V('range_full', 'R_dash', 'Distance at full power (target speed)', 'dist', 'km', 'perf', 'V_tgt·t_full');
  V('E_per_km', 'E/km', 'Energy per km at target speed', 'eperdist', 'Wh/km', 'perf', 'P_el/V');

  /* ───────────── Constraint analysis ───────────── */
  V('TW_req_V_dyn', '(T/W)_V', 'T/W required at target speed (installed)', 'none', '–', 'cons', 'T/W = q·CD₀/(W/S) + K·(W/S)/q');
  V('TW_req_V', '(T₀/W)_V', 'Max-speed constraint (static-equivalent)', 'none', '–', 'cons', '(T/W)_V ÷ thrust lapse at V_tgt');
  V('TW_req_turn', '(T₀/W)_turn', 'Turn constraint (static-equivalent)', 'none', '–', 'cons', 'q[CD₀/(W/S) + K(n/q)²(W/S)] ÷ lapse at V_turn, n = 1/cos φ');
  V('TW_req_climb', '(T₀/W)_climb', 'Climb constraint (static-equivalent)', 'none', '–', 'cons', 'ROC/V + q·CD₀/(W/S) + K(W/S)/q ÷ lapse at V_climb');
  V('TW_req_launch', '(T₀/W)_L', 'Launch climb-out constraint (static-equivalent)', 'none', '–', 'cons', 'G + CD_L/CL_L at CL_L = CL_max/k_L², ÷ lapse at V_launch');
  V('TW_vto', '(T₀/W)_VTO', 'Required static T/W for vertical take-off', 'none', '–', 'req', 'Tail-sitter: the fan alone must lift the aircraft off its tail with margin for climb, gusts and control. T₀/W ≥ 1 only just hovers; 1.3–1.5 is a common minimum.', { kind: 'input', sug: [1.3, 'Tail-sitter minimum with climb and control margin'] });
  V('Vz_vto', 'V_z', 'Vertical climb speed after take-off', 'speed', 'm/s', 'req', 'Climb speed of the vertical segment before transition to wing-borne flight.', { kind: 'input', sug: [3, 'Gentle vertical climb'] });
  V('TW_margin_vto', 'Δ(T/W)_VTO', 'Vertical take-off T/W margin', 'none', '–', 'cons', 'T₀/W − (T₀/W)_VTO (installed, with voltage sag).',
    { rate: v => isN(v.TW_margin_vto) ? (v.TW_margin_vto >= 0 ? good('Enough static thrust to take off vertically') : bad('Not enough static thrust for vertical take-off')) : null });
  V('TW_req_max', '(T₀/W)_req', 'Governing T/W requirement at current W/S', 'none', '–', 'cons', 'Largest of the constraints at the design wing loading.');
  V('TW_margin', 'Δ(T/W)', 'T/W margin at design point', 'none', '–', 'cons', 'T₀/W − (T₀/W)_req',
    { rate: v => v.TW_margin >= 0 ? good('Design point inside feasible region') : bad('Design point violates a constraint') });
  V('WS_opt', '(W/S)*', 'Wing loading for minimum T/W at target speed', 'wl', 'N/m²', 'cons', '(W/S)* = q·√(CD₀/K). Bottom of the max-speed curve.',
    { hs: 'Far above anything stall/launch allows, so for top speed you want the highest W/S the low-speed limits permit.' });
  V('TW_min_dyn', '(T/W)_min', 'Minimum installed T/W for target speed', 'none', '–', 'cons', '(T/W)min = 2√(CD₀·K) at (W/S)*');
  V('WS_stall', '(W/S)_s', 'Wing-loading limit from stall requirement', 'wl', 'N/m²', 'cons', '(W/S) = ½ρV_s,req²·CL_max');
  V('WS_launch', '(W/S)_L', 'Wing-loading limit from launcher speed', 'wl', 'N/m²', 'cons', '(W/S) = ½ρ(V_cat,max/k_L)²·CL_max');
  V('WS_max', '(W/S)_max', 'Maximum allowable wing loading', 'wl', 'N/m²', 'cons', 'min(stall, launch limits)');
  V('WS_rec', '(W/S)_rec', 'Recommended wing loading for speed', 'wl', 'N/m²', 'cons', 'min((W/S)*, (W/S)_max)');
  V('S_ref_rec', 'S_rec', 'Recommended reference area', 'area', 'dm²', 'cons', 'S = W/(W/S)_rec. Smallest area meeting the low-speed limits.');
  V('S_cb_rec', 'S_cb,rec', 'Centre-body area needed for recommended S', 'area', 'dm²', 'cons', 'S_rec − S_w. What the blended centre-body must contribute.');

  /* ───────────── Stability & CG ───────────── */
  V('x_cg', 'x_cg', 'CG station (from nose datum)', 'len', 'mm', 'stab', 'x_cg = Σ(m_i·x_i)/Σm_i over every item of the active loading case, stations from the nose datum.', { sig: 4 });
  V('y_cg', 'y_cg', 'Lateral CG offset (starboard +)', 'len', 'mm', 'stab',
    'y_cg = Σ(m_i·y_i)/Σm_i. Must stay on the centreline: an offset is a constant rolling moment W·y_cg that the elevons must trim out, worst at launch where q is lowest.',
    { rate: v => Math.abs(v.y_cg) < 0.0005 ? good('On the centreline') : Math.abs(v.y_cg) < 0.002 ? warn('Small lateral offset: see roll trim') : bad('Lateral offset: roll trim problem') });
  V('z_cg', 'z_cg', 'Vertical CG (up +, from wing chord plane)', 'len', 'mm', 'stab',
    'z_cg = Σ(m_i·z_i)/Σm_i, measured from the wing chord plane. Above the plane (+) reduces the pendulum/dihedral roll stability and increases coupling; below it adds stability.',
    { rate: v => v.z_cg <= 0.005 ? good('At or below the wing plane') : v.z_cg <= 0.015 ? warn('CG above the wing plane: less roll stability') : bad('CG well above the wing plane: poor roll stability, strong coupling'),
      hs: 'Longitudinal CG sizes the aircraft. Vertical CG mostly matters through the thrust line (pitch trim change with power) and roll–yaw coupling.' });
  V('z_thrust', 'z_T', 'Thrust-line height (EDF axis)', 'len', 'mm', 'stab', 'z of the heaviest Propulsion item (the fan) in the mass table.');
  V('dz_T', 'Δz_T', 'Thrust line above CG', 'len', 'mm', 'stab', 'Δz = z_T − z_cg. A thrust line above the CG pitches the nose down with power.');
  V('dCm_T', 'ΔCm_T', 'Thrust pitching moment at target speed', 'none', '–', 'stab', 'ΔCm = −T·Δz_T/(q·S·c̄)');
  V('ddelta_T', 'Δδ_T', 'Elevon trim change, power on/off at target speed', 'angle', 'deg', 'stab', 'Δδ = −ΔCm_T/Cm_δ',
    { rate: v => Math.abs(v.ddelta_T) < 0.5 * DEG ? good('Negligible power-trim change') : Math.abs(v.ddelta_T) < 1.5 * DEG ? warn('Noticeable pitch change with throttle') : bad('Large pitch change with throttle: move the thrust line to the CG') });
  V('ddelta_T_L', 'Δδ_T,L', 'Elevon trim change from full thrust at launch', 'angle', 'deg', 'stab', 'Same at launch speed: full static-class thrust at low q, the worst case.',
    { rate: v => Math.abs(v.ddelta_T_L) < 2 * DEG ? good('Small') : Math.abs(v.ddelta_T_L) < 5 * DEG ? warn('Significant pitch moment off the rail') : bad('Thrust moment at launch too large for the elevons') });
  V('Ixz', 'I_xz', 'Product of inertia (point masses)', 'inertia', 'g·cm²', 'stab', 'I_xz = Σm(x − x_cg)(z − z_cg). Drives roll–yaw inertial coupling.');
  V('eps_p', 'ε', 'Principal-axis inclination', 'angle', 'deg', 'stab', 'ε = ½·atan(2I_xz/(I_zz − I_xx)): angle between the body x-axis and the principal roll axis.',
    { rate: v => Math.abs(v.eps_p) < 2 * DEG ? good('Principal axis ≈ body axis: little coupling') : Math.abs(v.eps_p) < 5 * DEG ? warn('Moderate roll–yaw coupling') : bad('Strong inertial coupling in fast rolls') });
  V('y_env_max', '|y|_env', 'Largest lateral CG offset of all configurations', 'len', 'mm', 'stab', 'max |y_cg| over every battery/payload configuration.');
  V('Ixx', 'I_xx', 'Roll inertia (point masses)', 'inertia', 'kg·m²', 'stab', 'Σm(y² + z²)');
  V('Iyy', 'I_yy', 'Pitch inertia (point masses)', 'inertia', 'kg·m²', 'stab', 'Σm(x² + z²) about the CG');
  V('Izz', 'I_zz', 'Yaw inertia (point masses)', 'inertia', 'kg·m²', 'stab', 'Σm(x² + y²) about the CG');
  V('h_ac', 'h_ac', 'Aerodynamic centre (fraction of MAC)', 'frac', '%', 'stab', 'Subsonic: ≈ 25 % MAC.', { kind: 'input', sug: [0.25, 'Subsonic thin wing'] });
  V('x_ac', 'x_ac', 'Wing aerodynamic centre (from nose datum)', 'len', 'mm', 'stab', 'x_ac = x_LE,MAC + h_ac·MAC', { sig: 4 });
  V('K_fus', 'K_fus', 'Body pitch-moment factor', 'none', '–', 'stab', 'Raymer Fig. 16.14 vs root c/4 position along the body.');
  V('dx_np_body', 'Δx_np', 'Neutral-point shift from body', 'len', 'mm', 'stab', 'Δx = −K_fus·w²·l/(S·CLα[/deg]) (Gilruth/Munk). Destabilising.');
  V('x_np', 'x_np', 'Neutral point (from nose datum)', 'len', 'mm', 'stab', 'Low-order estimate: the wing aerodynamic centre. The legacy non-lifting-body correction is available only as an opt-in (Analysis settings).', { sig: 4 });
  V('SM', 'SM', 'Static margin (active case)', 'frac', '%', 'stab', 'SM = (x_np − x_cg)/MAC',
    { rate: v => v.SM < 0 ? bad('Unstable') : isN(v.SM_min) && v.SM < v.SM_min ? bad('Aft of CG limit') : isN(v.SM_fwd) && v.SM > v.SM_fwd ? bad('Forward of CG limit (cannot trim at CL_max)') : good('Inside CG limits') });
  V('xcg_pct', 'x_cg/c̄', 'CG position, % MAC', 'frac', '%', 'stab', '(x_cg − x_LE,MAC)/MAC');
  V('xnp_pct', 'x_np/c̄', 'Neutral point, % MAC', 'frac', '%', 'stab', '(x_np − x_LE,MAC)/MAC');
  V('x_env_fwd', 'x_cg,env,fwd', 'Most forward CG of all configurations', 'len', 'mm', 'stab',
    'Forward edge of the loading envelope: the most forward CG over every battery (lightest/heaviest × fully fwd/aft) and payload combination.', { sig: 4 });
  V('x_env_aft', 'x_cg,env,aft', 'Most aft CG of all configurations', 'len', 'mm', 'stab', 'Aft edge of the loading envelope.', { sig: 4 });
  V('m_env_min', 'm_env,min', 'Lightest configuration mass', 'mass', 'g', 'stab', 'Lowest mass over all generated configurations.');
  V('m_env_max', 'm_env,max', 'Heaviest configuration mass', 'mass', 'g', 'stab', 'Highest mass over all generated configurations.',
    { rate: v => isN(v.m_mtow) ? (v.m_env_max <= v.m_mtow + Tol.T.MASS_ABS ? good('Within MTOW') : bad('A configuration exceeds MTOW')) : null });
  V('SM_env_aft', 'SM_env,min', 'Static margin at most-aft configuration', 'frac', '%', 'stab', '(x_np − x_env,aft)/MAC: the least stable loading.',
    { rate: v => v.SM_env_aft < 0 ? bad('Unstable configuration exists') : isN(v.SM_min) && v.SM_env_aft < v.SM_min ? bad('Loading envelope crosses the aft CG limit') : good('Aft edge inside limit') });
  V('SM_env_fwd', 'SM_env,max', 'Static margin at most-forward configuration', 'frac', '%', 'stab', '(x_np − x_env,fwd)/MAC: the most nose-heavy loading.',
    { rate: v => isN(v.SM_fwd) ? (v.SM_env_fwd <= v.SM_fwd ? good('Forward edge inside limit') : bad('Loading envelope crosses the forward CG limit (cannot trim CL_max)')) : null });
  V('env_pct_fwd', 'x_env,fwd/c̄', 'Envelope forward edge, % MAC', 'frac', '%', 'stab', '(x_env,fwd − x_LE,MAC)/MAC');
  V('cg_margin_min', 'ΔCG_min', 'Closest margin to a CG limit (all configurations)', 'frac', '%', 'stab',
    'min(x_env,fwd − x_fwd, x_aft − x_env,aft)/MAC. Negative = some configuration is outside the permitted CG range.',
    { rate: v => v.cg_margin_min >= 0.02 ? good('≥ 2 % MAC margin') : v.cg_margin_min >= 0 ? warn('Inside limits but < 2 % MAC margin') : bad('A configuration is outside the CG limits') });
  V('env_pct_aft', 'x_env,aft/c̄', 'Envelope aft edge, % MAC', 'frac', '%', 'stab', '(x_env,aft − x_LE,MAC)/MAC');
  V('x_cg_tgt', 'x_cg,tgt', 'Target CG position (from nose datum)', 'len', 'mm', 'stab', 'x_np − SM_tgt·MAC. Place components so the CG lands here.', { sig: 4 });
  V('dx_cg', 'Δx_cg', 'CG move needed to reach target', 'len', 'mm', 'stab', 'x_cg,tgt − x_cg (+ = move aft).');
  V('dx_batt', 'Δx_bat', 'Battery move to reach target CG', 'len', 'mm', 'stab', 'Δx_cg·m_lay/m_bat');
  V('x_cg_aft', 'x_cg,aft', 'Aft CG limit (from nose datum)', 'len', 'mm', 'stab', 'x_np − SM_min·MAC', { sig: 4 });
  V('SM_fwd', 'SM_fwd', 'Forward-limit static margin', 'frac', '%', 'stab', '(x_np − x_fwd)/MAC: the largest static margin that can still be trimmed at CL_max with full up-elevon.');
  V('x_cg_fwd', 'x_cg,fwd', 'Forward CG limit (from nose datum)', 'len', 'mm', 'stab',
    'Most forward CG at which full up-elevon trims CL_max, with the elevon moment arm measured from that CG: x_fwd = (CL_max·x_np − CL_δ·δ_up·x_e − Cm₀·c̄)/(CL_max − CL_δ·δ_up).', { sig: 4 });
  V('Cm_r', 'Cm_r', 'Root airfoil Cm₀', 'none', '–', 'stab', 'NACA 64A009 is symmetric: 0.', { kind: 'input' });
  V('Cm_t', 'Cm_t', 'Tip airfoil Cm₀', 'none', '–', 'stab', 'NACA 64A009 is symmetric: 0.', { kind: 'input' });
  V('K1p', 'K₁', 'Panknin root weighting', 'none', '–', 'stab', 'K₁ = ¼(3 + 2λ + λ²)/(1 + λ + λ²)');
  V('denom_p', 'k_Λ', 'Panknin sweep/AR term', 'none', '–', 'stab', '1.4×10⁻⁵·AR^1.43·Λ_c/4[deg]');
  V('Cm0_w', 'Cm₀', 'Wing zero-lift pitching moment', 'none', '–', 'stab', 'Panknin: Cm₀ = K₁Cm_r + K₂Cm_t + θ_w·1.4×10⁻⁵AR^1.43Λ');
  V('CL_trim0', 'CL_trim', 'Trim CL with elevons neutral (at SM_tgt)', 'none', '–', 'stab', 'CL = Cm₀/SM_tgt. The speed where the wing flies hands-off.',
    { rate: v => isN(v.CL_V) ? (Math.abs(v.CL_trim0 / v.CL_V - 1) < 0.15 ? good('Neutral-elevon trim ≈ target speed: minimum trim drag') : warn('Neutral-elevon trim is not at target speed. See θ_w,opt')) : null });
  V('theta_w_opt', 'θ_w,opt', 'Washout for zero-elevon trim at target speed', 'angle', 'deg', 'stab', 'Panknin solved for θ_w with CL = CL(V_tgt), SM = SM_tgt.',
    { hs: 'Speed-optimal twist: elevons are faired (zero trim drag) exactly at 520 km/h.' });
  V('Cm_alpha', 'Cm_α', 'Pitch stiffness', 'perrad', '/rad', 'stab', 'Cm_α = −CLα·SM_tgt');
  V('delta_trim_V', 'δ_V', 'Elevon trim at target speed', 'angle', 'deg', 'stab', 'δ = (SM·CL − Cm₀)/Cm_δ (+ = trailing edge down).',
    { rate: v => Math.abs(v.delta_trim_V) < 1 * DEG ? good('Near-zero trim drag') : warn('Elevon deflected at top speed: trim drag and hinge load') });
  V('delta_trim_L', 'δ_L', 'Elevon trim at launch', 'angle', 'deg', 'stab', 'Same at CL_launch (− = trailing edge up).',
    { rate: v => isN(v.delta_up) ? (Math.abs(v.delta_trim_L) < v.delta_up * 0.8 ? good('Within elevon authority') : bad('Near/over elevon travel')) : null });

  /* ───────────── Elevons ───────────── */
  V('ce_frac', 'c_e/c̄', 'Elevon chord (fraction of MAC)', 'frac', '%', 'ctrl', 'Constant elevon chord as a fraction of MAC.', { kind: 'input' });
  V('be_frac', 'b_e/(b/2)', 'Elevon span (fraction of half-span)', 'frac', '%', 'ctrl', 'Outboard elevon span.', { kind: 'input' });
  V('delta_up', 'δ_up', 'Maximum up elevon', 'angle', 'deg', 'ctrl', 'Maximum trailing-edge-up travel (pitch-up authority).', { kind: 'input', sug: [20 * DEG, ''] });
  V('delta_down', 'δ_down', 'Maximum down elevon', 'angle', 'deg', 'ctrl', 'Maximum trailing-edge-down travel (nose-down authority).', { kind: 'input', sug: [15 * DEG, ''] });
  V('f_trim_reserve', 'f_ctl', 'Required remaining control authority', 'frac', '%', 'ctrl', 'Fraction of each elevon travel that must remain after trimming (manoeuvre and gust reserve). Cells with less are "near the elevon limit".',
    { kind: 'input', sug: [0.2, 'Keep 20 % of travel for control'] });
  V('delta_hs', 'δ_hs', 'Max elevon at dive speed (hinge check)', 'angle', 'deg', 'ctrl', 'Largest deflection commanded at V_D.', { kind: 'input', sug: [5 * DEG, 'Rate-limit at high q'] });
  V('c_e', 'c_e', 'Elevon chord', 'len', 'mm', 'ctrl', 'c_e = (c_e/c̄)·MAC');
  V('b_e', 'b_e', 'Elevon span (each)', 'len', 'mm', 'ctrl', 'b_e = (b_e/(b/2))·b/2');
  V('S_e', 'S_e', 'Elevon area (both)', 'area', 'cm²', 'ctrl', '2·c_e·b_e');
  V('y_e', 'y_e', 'Elevon mid-span position', 'len', 'mm', 'ctrl', 'Centre of the elevon span.');
  V('c_loc_e', 'c(y_e)', 'Local chord at elevon mid-span', 'len', 'mm', 'ctrl', 'c = c_r − (c_r − c_t)·2y/b');
  V('cf_loc', 'c_f/c', 'Local elevon chord ratio', 'frac', '%', 'ctrl', 'c_e/c(y_e)');
  V('tau_e', 'τ', 'Elevon effectiveness', 'none', '–', 'ctrl', 'τ = 1 − (θ_f − sinθ_f)/π, θ_f = acos(2c_f/c − 1)');
  V('S_fl', 'S_flap', 'Wing area spanned by elevons', 'area', 'dm²', 'ctrl', '2·b_e·c(y_e)');
  V('CL_de', 'CL_δ', 'Lift per elevon deflection', 'perrad', '/rad', 'ctrl', 'CL_δ = CLα·τ·(S_flap/S)·cosΛ_H');
  V('x_e', 'x_e', 'Elevon load position (from nose datum)', 'len', 'mm', 'ctrl', 'x = x_apex + y_e·tanΛ_LE + 0.45·c(y_e)');
  V('Cm_de', 'Cm_δ', 'Elevon pitch power (about the CG)', 'perrad', '/rad', 'ctrl', 'Cm_δ = −CL_δ·(x_e − x_cg)/c̄ about the active configuration CG; about the target CG only while the layout CG is unknown.');
  V('Cl_da', 'Cl_δa', 'Roll power of differential elevons', 'perrad', '/rad', 'ctrl',
    'Strip theory: Cl_δa = (2·CLα·τ/(S·b))·∫c(y)·y dy over the elevon span, both sides deflected ±δa.');
  V('da_trim_L', 'δa_L', 'Roll trim for lateral CG at launch', 'angle', 'deg', 'ctrl', 'δa = W·y_cg/(q_L·S·b·Cl_δa). Lowest q: the worst case.',
    { rate: v => Math.abs(v.da_trim_L) < 1 * DEG ? good('Negligible') : Math.abs(v.da_trim_L) < 3 * DEG ? warn('Noticeable roll trim at launch') : bad('Large roll trim at launch: re-centre the batteries/wiring') });
  V('da_trim_V', 'δa_V', 'Roll trim for lateral CG at target speed', 'angle', 'deg', 'ctrl', 'Same at V_tgt (trim drag of a deflected elevon pair).');
  V('da_trim_env', 'δa_env', 'Worst-case roll trim at launch (all configurations)', 'angle', 'deg', 'ctrl', 'Using the largest |y_cg| of the loading envelope.',
    { rate: v => Math.abs(v.da_trim_env) < 1 * DEG ? good('All configurations balanced laterally') : Math.abs(v.da_trim_env) < 3 * DEG ? warn('Some configurations need roll trim') : bad('A configuration needs large roll trim') });
  V('Ch_d', 'Ch_δ', 'Hinge-moment derivative', 'perrad', '/rad', 'ctrl', 'Plain sealed elevon ≈ −0.5 to −0.7 /rad.', { kind: 'input', sug: [-0.6, 'Plain flap, c_f/c ≈ 0.25'] });
  V('H_hinge', 'H', 'Hinge moment at V_D (each)', 'moment', 'kgf·cm', 'ctrl', 'H = |Ch_δ|·δ_hs·q_D·S_e,each·c_e');
  V('T_servo', 'τ_servo', 'Servo torque', 'moment', 'kgf·cm', 'ctrl', 'KST X08H Plus V6: 5.3 kgf·cm.', { kind: 'input' });
  V('servo_margin', 'τ/H', 'Servo torque margin', 'none', '–', 'ctrl', '≥ 2 recommended (stall-free, flutter-stiff).',
    { rate: v => v.servo_margin >= 2 ? good('≥ 2× margin') : v.servo_margin >= 1.2 ? warn('Thin margin') : bad('Servo too weak') });

  /* ───────────── Structure ───────────── */
  V('V_D', 'V_D', 'Design dive speed', 'speed', 'km/h', 'struct', 'V_D = 1.25·V_tgt (structural design speed).');
  V('q_D', 'q_D', 'Dynamic pressure at V_D', 'press', 'kPa', 'struct', '½ρV_D²');
  V('M_D', 'M_D', 'Mach at V_D', 'none', '–', 'struct', 'V_D/a');
  V('U_de', 'U_de', 'Design gust velocity', 'speed', 'm/s', 'struct', '', { kind: 'input', sug: [15.24, '50 ft/s at V_C (FAR 23)'] });
  V('mu_g', 'μ_g', 'Mass ratio', 'none', '–', 'struct', 'μ = 2(W/S)/(ρ·c̄·CLα·g)');
  V('K_g', 'K_g', 'Gust alleviation factor', 'none', '–', 'struct', 'K_g = 0.88μ/(5.3 + μ)');
  V('n_gust', 'n_gust', 'Gust load factor at target speed', 'gload', 'g', 'struct', 'Pratt: n = 1 + K_g·ρ·U·V·CLα/(2W/S)',
    { hs: 'High speed and low wing loading make gusts, not manoeuvres, the sizing load. Build for it.' });
  V('n_design', 'n_des', 'Design limit load factor', 'gload', 'g', 'struct', 'max(n_lim, n_gust)');
  V('FS_ult', 'FS', 'Ultimate factor of safety', 'none', '–', 'struct', 'Ultimate load = FS × limit load. A structural safety factor — not an aerodynamic design margin or a model-uncertainty allowance.', { kind: 'input', sug: [1.5, 'Conventional ultimate factor'] });
  V('n_neg', 'n_neg', 'Negative limit load factor', 'gload', 'g', 'struct', 'Largest negative load factor. Default −0.4·n_lim.', { kind: 'input' });
  V('n_ult', 'n_ult', 'Ultimate load factor', 'gload', 'g', 'struct', 'n_ult = FS·n_des');
  V('M_root_calc', 'M_root,span', 'Root bending moment, ultimate (span-loading model)', 'moment', 'N·m', 'struct', 'FS × max |M(0)| of the positive and negative cases, from the selected span loading (Structures page).');
  V('V_root_calc', 'V_root', 'Root shear force, ultimate', 'force', 'N', 'struct', 'FS × max |V(0)|.');
  V('sigma_spar', 'σ_spar', 'Peak spar bending stress, ultimate', 'stress', 'MPa', 'struct', 'FS × max |M·z/I| along the spar (case A).');
  V('MS_struct', 'MS_min', 'Minimum structural margin of safety', 'frac', '%', 'struct', 'Smallest MS = allowable/ultimate − 1 across the checked items. Unchecked items are not included.',
    { rate: v => isN(v.MS_struct) ? (v.MS_struct < 0 ? bad('Negative margin') : v.MS_struct < 0.15 ? warn('Small margin') : good('Positive margin (checked items only)')) : null });
  V('delta_tip', 'δ_tip', 'Tip deflection at limit load', 'len', 'mm', 'struct', 'Spar EI only, clamped at the centreline (case A).');
  V('theta_tip', 'θ_tip', 'Tip elastic twist at limit load and V_D', 'angle', 'deg', 'struct', 'Skin torsion box (Bredt–Batho) + tube; nose-up positive (case D).');
  V('q_rev', 'q_R', 'Control-reversal dynamic pressure (estimate)', 'press', 'kPa', 'struct', 'Typical-section estimate at the elevon mid-span.',
    { rate: v => isN(v.q_rev) && isN(v.q_D) ? (v.q_D >= v.q_rev ? bad('Reversal predicted below V_D') : v.q_D >= 0.5 * v.q_rev ? warn('Reversal margin small') : good('q_D < ½q_R')) : null });
  V('Vs', 'V_s', 'Stall speed (clean, 1 g)', 'speed', 'm/s', 'struct', 'V_s = √(2W/(ρ·S·CL_max))',
    { rate: v => isN(v.Vs_req) ? (v.Vs <= v.Vs_req * 1.001 ? good('Meets stall requirement') : bad(`Exceeds requirement by ${(v.Vs - v.Vs_req).toFixed(1)} m/s`)) : null });
  V('V_A', 'V_A', 'Manoeuvring speed', 'speed', 'm/s', 'struct', 'V_A = V_s·√n_lim');
  V('M_root', 'M_root', 'Root bending moment (ultimate)', 'moment', 'N·m', 'struct', 'Elliptic lift: M = n_ult·W·b/(3π)');

  /* ───────────── Launch ───────────── */
  V('V_launch', 'V_L', 'Catapult exit speed', 'speed', 'm/s', 'launch', 'V_L = k_L·V_s',
    { rate: v => isN(v.V_cat_max) ? (v.V_launch <= v.V_cat_max ? good('Launcher can reach it') : bad('Faster than the launcher can throw')) : null });
  V('CL_launch', 'CL_L', 'CL at launch', 'none', '–', 'launch', 'CL_L = CL_max/k_L²');
  V('s_rail', 's_rail', 'Rail / stroke length', 'len', 'm', 'launch', 's = V_L²/(2a)', { rate: v => v.s_rail < 4 ? good('Practical') : warn('Long rail: consider a higher CL_max or lower wing loading') });
  V('t_rail', 't_rail', 'Time on rail', 'time', 's', 'launch', 't = V_L/a');
  V('E_launch', 'E_L', 'Launch kinetic energy', 'energy', 'kJ', 'launch', 'E = ½mV_L². Energy the bungee must store (plus losses).');
  V('F_launch', 'F_L', 'Mean launch force', 'force', 'N', 'launch', 'F = m·a');
  V('T_launch', 'T_L', 'Thrust at launch speed', 'force', 'N', 'launch', 'Chart thrust at V_L.');
  V('TW_launch_av', '(T/W)_L', 'Available T/W at launch speed', 'none', '–', 'launch', 'T_L/W');

  /* ───────────── Packaging (engine; read-only) ───────────── */
  V('pack_errors', 'n_err', 'Packaging conflicts (errors)', 'none', '–', 'pack', 'Overlaps, skin break-through, duct intrusion, blocked cooling/connector/access/removal zones in the active case. Envelope check only.',
    { readonly: true, rate: v => v.pack_errors === 0 ? good('No envelope conflicts') : bad(`${v.pack_errors} envelope conflict(s)`) });
  V('pack_warnings', 'n_warn', 'Packaging warnings', 'none', '–', 'pack', 'Mount/wiring clearance intrusions and adjustable-travel collisions.', { readonly: true, rate: v => v.pack_warnings === 0 ? good('None') : warn(`${v.pack_warnings} warning(s)`) });
  V('pack_unchecked', 'n_unchk', 'Components not packaging-checked', 'none', '–', 'pack', 'Components without a station or dimensions: they cannot be checked.', { readonly: true, rate: v => v.pack_unchecked === 0 ? good('All checked') : warn(`${v.pack_unchecked} unchecked`) });

  /* ───────────── Mission (computed by the mission/flight engines; read-only) ───────────── */
  const ENG = { readonly: true };
  V('V_max_level', 'V_max,lvl', 'Maximum sustainable level speed (all intersections)', 'speed', 'km/h', 'mission',
    'Highest valid T_avail = D intersection above stall from the shared flight engine. Several intersections are listed in the Mission tab; static thrust alone never sets this.', ENG);
  V('V_min_level', 'V_min,lvl', 'Minimum sustainable level speed', 'speed', 'm/s', 'mission', 'max(stall speed, lowest thrust-limited intersection).', ENG);
  V('V_best_end', 'V_be', 'Best-endurance speed (electric)', 'speed', 'm/s', 'mission', 'Speed of minimum electrical power, including the speed-dependent fan efficiency and auxiliary loads.', ENG);
  V('V_best_range', 'V_br', 'Best-range speed (electric)', 'speed', 'm/s', 'mission', 'Speed of minimum electrical energy per metre.', ENG);
  V('E_mission', 'E_mis', 'Mission energy (flown segments)', 'energy', 'Wh', 'mission', 'Σ (P_elec,prop + P_aux)·t over the flown segments, at part-throttle power.', ENG);
  V('E_reserve', 'E_res', 'Reserve energy', 'energy', 'Wh', 'mission', 'f_reserve × usable energy + reserve segments.', ENG);
  V('E_margin', 'ΔE', 'Energy margin', 'energy', 'Wh', 'mission', 'E_usable − E_mission − E_reserve.',
    Object.assign({ rate: (/** @type {Values} */ v) => v.E_margin >= 0 ? good('Usable energy covers mission + reserve') : bad('Not enough usable energy for mission + reserve') }, ENG));
  V('t_mission_seg', 't_mis', 'Mission duration (flown segments)', 'time', 'min', 'mission', 'Σ segment durations.', ENG);
  V('d_mission', 'd_mis', 'Mission distance', 'dist', 'km', 'mission', 'Σ V·t over flown segments.', ENG);
  V('P_mission_avg', 'P̄_el', 'Average mission electrical power', 'power', 'W', 'mission', 'E_mission / t_mission.', ENG);
  V('P_mission_peak', 'P_el,pk', 'Peak segment electrical power', 'power', 'kW', 'mission', 'Highest segment electrical power.', ENG);
  V('t_endurance', 't_end', 'Endurance estimate (best-endurance speed)', 'time', 'min', 'mission', '(E_usable − E_reserve)/P_elec(V_be).', ENG);
  V('range_est', 'R', 'Range estimate (best-range speed)', 'dist', 'km', 'mission', '(E_usable − E_reserve)·V_br/P_elec(V_br).', ENG);

  /* ═════════════════════════ Equations ═════════════════════════ */
  /** @type {RuleDef[]} */
  const RULES = [];
  /**
   * @param {string} id @param {string} out @param {string[]} inp @param {(v: Values) => number} f
   * @param {string} eq @param {Partial<RuleDef>} [o]
   */
  function R(id, out, inp, f, eq, o) { RULES.push(Object.assign({ id, out, inp, f, eq }, o || {})); }
  /** @param {string} code @param {string} message @param {string} [suggestion] @returns {import('./types').Failure} */
  function fail(code, message, suggestion) { return { status: 'error', code, message, suggestion }; }
  /** @param {number} x */
  const sq = x => x * x;
  /** @param {Values} v @returns {import('./types').DragState} */
  const drag = v => ({ rho: v.rho, W: v.W, S: v.S_ref, a: v.a, tc: v.tc, sweepC2: v.sweep_c2, K: v.K, CD0: v.CD0 });
  /** Non-numeric model context set by the engine before each solve (imported thrust data). */
  const CTX = { /** @type {import('./types').ThrustData | null} */ thrustData: null };
  /** @param {Values} v @returns {import('./types').ThrustState} */
  const thr = v => ({
    rho: v.rho, FSA: v.FSA, A: v.A_noz, Pmax: v.P_shaft_max, D: v.D_rotor, Kv: v.Kv, etaKv: v.eta_Kv,
    Voc: v.V_pack_nom, R: v.R_pack, Ilim: v.I_lim, IlimBy: v.I_esc <= v.I_batt_max ? 'ESC continuous rating' : 'battery continuous rating',
    Vmin: v.V_min_pack, etaDrive: v.eta_m * v.eta_esc, kInst: v.k_inst, Paux: v.P_aux, data: CTX.thrustData,
  });
  const DRAG = ['rho', 'W', 'S_ref', 'a', 'tc', 'sweep_c2', 'K', 'CD0'];
  const THR = ['rho', 'FSA', 'A_noz', 'P_shaft_max', 'D_rotor', 'Kv', 'eta_Kv', 'V_pack_nom', 'R_pack', 'I_lim', 'I_esc', 'I_batt_max', 'V_min_pack', 'eta_m', 'eta_esc', 'k_inst', 'P_aux'];
  /** @param {Values} v @param {number} V */
  const opAt = (v, V) => A.thrustAt(thr(v), V);
  /** @param {Values} v @param {number} V */
  const lapse = (v, V) => opAt(v, V).T / opAt(v, 0).T;

  // Atmosphere
  R('ATM1', 'T_amb', ['h', 'dT'], v => A.isa(v.h, v.dT).T, 'T = 288.15 − 0.0065h + ΔT');
  R('ATM2', 'p_amb', ['h'], v => A.isa(v.h, 0).p, 'p = 101325·(1 − 0.0065h/288.15)^5.2559');
  R('ATM3', 'rho', ['p_amb', 'T_amb'], v => v.p_amb / (A.R * v.T_amb), 'ρ = p/(R·T)');
  R('ATM4', 'sigma', ['rho'], v => v.rho / A.RHO0, 'σ = ρ/ρ₀');
  R('ATM5', 'a', ['T_amb'], v => Math.sqrt(A.GAMMA * A.R * v.T_amb), 'a = √(γRT)');
  R('ATM6', 'mu', ['T_amb'], v => 1.458e-6 * Math.pow(v.T_amb, 1.5) / (v.T_amb + 110.4), 'μ = 1.458×10⁻⁶·T^1.5/(T + 110.4)');
  R('ATM7', 'nu', ['mu', 'rho'], v => v.mu / v.rho, 'ν = μ/ρ');

  // Flight condition
  R('FC1', 'M', ['V_tgt', 'a'], v => v.V_tgt / v.a, 'M = V/a');
  R('FC1b', 'V_tgt', ['M', 'a'], v => v.M * v.a, 'V = M·a');
  R('FC2', 'q', ['rho', 'V_tgt'], v => 0.5 * v.rho * sq(v.V_tgt), 'q = ½ρV²');
  R('FC2b', 'V_tgt', ['q', 'rho'], v => Math.sqrt(2 * v.q / v.rho), 'V = √(2q/ρ)');
  const MACH_GUARD = { guard: (/** @type {Values} */ v) => v.M < 0.8 ? null : fail('E_MACH_RANGE', `M = ${v.M.toFixed(2)} is outside the subsonic models (M < 0.8).`, 'Reduce the target speed or altitude temperature assumption; transonic effects are not modelled.') };
  R('FC3', 'beta', ['M'], v => Math.sqrt(1 - sq(v.M)), 'β = √(1 − M²)', MACH_GUARD);
  R('FC4', 'T_stag', ['T_amb', 'V_tgt'], v => v.T_amb + sq(v.V_tgt) / (2 * CP), 'T₀ = T + V²/(2c_p)');
  R('FC5', 'p_tot', ['p_amb', 'M'], v => v.p_amb * Math.pow(1 + 0.2 * sq(v.M), 3.5), 'p₀ = p(1 + 0.2M²)^3.5');
  R('FC6', 'Re_per_m', ['V_tgt', 'nu'], v => v.V_tgt / v.nu, 'Re/l = V/ν');
  R('FC7', 'V_crit', ['M_crit', 'a'], v => v.M_crit * v.a, 'V_crit = M_crit·a');

  // Reynolds
  R('RE1', 'Re_MAC', ['V_tgt', 'MAC', 'nu'], v => v.V_tgt * v.MAC / v.nu, 'Re = V·c̄/ν');
  R('RE2', 'Re_root', ['V_tgt', 'c_r', 'nu'], v => v.V_tgt * v.c_r / v.nu, 'Re = V·c_r/ν');
  R('RE3', 'Re_tip', ['V_tgt', 'c_t', 'nu'], v => v.V_tgt * v.c_t / v.nu, 'Re = V·c_t/ν');
  R('RE4', 'Re_body', ['V_tgt', 'l_body', 'nu'], v => v.V_tgt * v.l_body / v.nu, 'Re = V·l_B/ν');
  R('RE5', 'Re_MAC_stall', ['Vs', 'MAC', 'nu'], v => v.Vs * v.MAC / v.nu, 'Re = V_s·c̄/ν');
  R('RE6', 'Re_tip_stall', ['Vs', 'c_t', 'nu'], v => v.Vs * v.c_t / v.nu, 'Re = V_s·c_t/ν');
  R('RE7', 'Re_MAC_launch', ['V_launch', 'MAC', 'nu'], v => v.V_launch * v.MAC / v.nu, 'Re = V_L·c̄/ν');
  R('RE8', 'x_tr', ['nu', 'V_tgt'], v => 5e5 * v.nu / v.V_tgt, 'x_tr = 5×10⁵·ν/V');

  // Planform
  R('G1', 'taper', ['c_t', 'c_r'], v => v.c_t / v.c_r, 'λ = c_t/c_r');
  R('G1b', 'c_t', ['taper', 'c_r'], v => v.taper * v.c_r, 'c_t = λ·c_r');
  R('G1c', 'c_r', ['c_t', 'taper'], v => v.c_t / v.taper, 'c_r = c_t/λ');
  R('G2', 'S_w', ['b', 'c_r', 'c_t'], v => v.b * (v.c_r + v.c_t) / 2, 'S_w = b(c_r + c_t)/2');
  R('G2b', 'b', ['S_w', 'c_r', 'c_t'], v => 2 * v.S_w / (v.c_r + v.c_t), 'b = 2S_w/(c_r + c_t)');
  R('G2c', 'c_r', ['S_w', 'b', 'taper'], v => 2 * v.S_w / (v.b * (1 + v.taper)), 'c_r = 2S_w/(b(1 + λ))');
  R('G3', 'S_ref', ['S_w', 'S_cb'], v => v.S_w + v.S_cb, 'S_ref = S_w + S_cb');
  R('G3b', 'S_cb', ['S_ref', 'S_w'], v => v.S_ref - v.S_w, 'S_cb = S_ref − S_w');
  R('G3c', 'S_ref', ['W', 'WS'], v => v.W / v.WS, 'S = W/(W/S)');
  R('G3d', 'S_ref', ['b', 'AR'], v => sq(v.b) / v.AR, 'S = b²/AR');
  R('G4', 'AR_w', ['b', 'S_w'], v => sq(v.b) / v.S_w, 'AR_w = b²/S_w');
  R('G5', 'AR', ['b', 'S_ref'], v => sq(v.b) / v.S_ref, 'AR = b²/S_ref');
  R('G5b', 'b', ['AR', 'S_ref'], v => Math.sqrt(v.AR * v.S_ref), 'b = √(AR·S)');
  R('G6', 'MAC', ['c_r', 'taper'], v => 2 / 3 * v.c_r * (1 + v.taper + sq(v.taper)) / (1 + v.taper), 'c̄ = ⅔c_r(1 + λ + λ²)/(1 + λ)');
  R('G6b', 'c_r', ['MAC', 'taper'], v => v.MAC / (2 / 3 * (1 + v.taper + sq(v.taper)) / (1 + v.taper)), 'c_r = c̄ / [⅔(1 + λ + λ²)/(1 + λ)]');
  R('G7', 'y_MAC', ['b', 'taper'], v => v.b / 6 * (1 + 2 * v.taper) / (1 + v.taper), 'y = (b/6)(1 + 2λ)/(1 + λ)');
  R('G8', 'x_LE_MAC', ['x_apex', 'y_MAC', 'sweep_LE'], v => v.x_apex + v.y_MAC * Math.tan(v.sweep_LE), 'x = x_apex + y_MAC·tanΛ_LE');
  R('G9', 'x_tip_LE', ['x_apex', 'b', 'sweep_LE'], v => v.x_apex + v.b / 2 * Math.tan(v.sweep_LE), 'x = x_apex + (b/2)·tanΛ_LE');
  R('G10', 'sweep_c4', ['sweep_LE', 'AR_w', 'taper'], v => A.sweepAt(v.sweep_LE, 0.25, v.AR_w, v.taper), 'tanΛ_n = tanΛ_LE − (4n/AR)(1 − λ)/(1 + λ), n = ¼');
  R('G11', 'sweep_c2', ['sweep_LE', 'AR_w', 'taper'], v => A.sweepAt(v.sweep_LE, 0.5, v.AR_w, v.taper), 'n = ½');
  R('G12', 'sweep_tmax', ['sweep_LE', 'AR_w', 'taper', 'xc_m'], v => A.sweepAt(v.sweep_LE, v.xc_m, v.AR_w, v.taper), 'n = (x/c)_m');
  R('G13', 'sweep_hinge', ['sweep_LE', 'AR_w', 'taper', 'cf_loc'], v => A.sweepAt(v.sweep_LE, 1 - v.cf_loc, v.AR_w, v.taper), 'n = 1 − c_f/c');
  R('G14', 'tc_r', ['t_r', 'c_r'], v => v.t_r / v.c_r, '(t/c)_r = t_r/c_r');
  R('G14b', 't_r', ['tc_r', 'c_r'], v => v.tc_r * v.c_r, 't_r = (t/c)_r·c_r');
  R('G15', 'tc_t', ['t_t', 'c_t'], v => v.t_t / v.c_t, '(t/c)_t = t_t/c_t');
  R('G15b', 't_t', ['tc_t', 'c_t'], v => v.tc_t * v.c_t, 't_t = (t/c)_t·c_t');
  R('G16', 'tc', ['tc_r', 'tc_t'], v => (v.tc_r + v.tc_t) / 2, 't/c = ((t/c)_r + (t/c)_t)/2');
  R('G17', 'V_wing', ['S_w', 'b', 'tc_r', 'tc_t', 'taper'], v => {
    const tau = v.tc_t / v.tc_r, l = v.taper;
    return 0.54 * sq(v.S_w) / v.b * v.tc_r * (1 + l * Math.sqrt(tau) + l * l * tau) / sq(1 + l);
  }, 'V = 0.54(S²/b)(t/c)_r(1 + λ√τ + λ²τ)/(1 + λ)²');
  R('G18', 'S_wet_w', ['S_w', 'tc'], v => v.S_w * (1.977 + 0.52 * v.tc), 'S_wet = S_w(1.977 + 0.52·t/c)');

  // Body & inlets
  R('B1', 'd_body', ['w_body', 'h_body'], v => Math.sqrt(v.w_body * v.h_body), 'd = √(w·h)');
  R('B2', 'fineness', ['l_body', 'd_body'], v => v.l_body / v.d_body, 'f = l/d');
  R('B3', 'S_wet_b', ['d_body', 'l_body', 'fineness'], v => Math.PI * v.d_body * v.l_body * Math.pow(1 - 2 / v.fineness, 2 / 3) * (1 + 1 / sq(v.fineness)),
    'S_wet = πdl(1 − 2/f)^⅔(1 + 1/f²)', { guard: v => v.fineness > 2 ? null : fail('E_FINENESS', 'Torenbeek wetted-area formula needs fineness ratio l/d > 2.', 'Check body length, width and height.') });
  R('B4', 'S_wet_fin', ['S_fin', 'tc_fin'], v => v.S_fin * (1.977 + 0.52 * v.tc_fin), 'S_wet = S_fin(1.977 + 0.52·t/c)');
  R('B5', 'S_wet_tot', ['S_wet_w', 'S_wet_b', 'S_wet_fin'], v => v.S_wet_w + v.S_wet_b + v.S_wet_fin, 'ΣS_wet');
  R('B6', 'A_inlet', ['n_inlet', 'A_inlet_each'], v => v.n_inlet * v.A_inlet_each, 'A_in = n·A_in,1');
  R('B6b', 'A_inlet_each', ['A_inlet', 'n_inlet'], v => v.A_inlet / v.n_inlet, 'A_in,1 = A_in/n');
  R('B7', 'inlet_FSA', ['A_inlet', 'FSA'], v => v.A_inlet / v.FSA, 'A_in/FSA');
  R('B8', 'delta_BL', ['x_inlet', 'V_tgt', 'nu'], v => 0.37 * v.x_inlet / Math.pow(v.V_tgt * v.x_inlet / v.nu, 0.2), 'δ = 0.37x/Re_x^0.2');
  R('B9e', 'l_body', ['body_l'], v => v.body_l, 'l_B from the centre-body envelope', { fallback: true, exact: false, note: 'from body envelope' });
  R('B10e', 'w_body', ['body_w'], v => v.body_w, 'w_B from the centre-body envelope', { fallback: true, exact: false, note: 'from body envelope' });
  R('B11e', 'h_body', ['body_h'], v => v.body_h, 'h_B from the centre-body envelope', { fallback: true, exact: false, note: 'from body envelope' });
  R('B9', 'l_body', ['l_body_lay'], v => v.l_body_lay, 'l_B from layout envelope', { fallback: true, exact: false, note: 'from layout' });
  R('B10', 'w_body', ['w_body_lay'], v => v.w_body_lay, 'w_B from layout envelope', { fallback: true, exact: false, note: 'from layout' });
  R('B11', 'h_body', ['h_body_lay'], v => v.h_body_lay, 'h_B from layout envelope', { fallback: true, exact: false, note: 'from layout' });

  // Mass
  R('W1', 'W', ['m'], v => v.m * G, 'W = m·g');
  R('W2', 'WS', ['W', 'S_ref'], v => v.W / v.S_ref, 'W/S');
  R('W2b', 'W', ['WS', 'S_ref'], v => v.WS * v.S_ref, 'W = (W/S)·S');
  R('W3', 'm_unalloc', ['m_mtow', 'm_layout', 'm_growth'], v => v.m_mtow - v.m_layout - v.m_growth, 'MTOW − m_layout − m_growth');
  R('W3b', 'm_unalloc', ['m_mtow', 'm_layout'], v => v.m_mtow - v.m_layout, 'MTOW − m_layout', { fallback: true, exact: false, note: 'no growth allowance entered' });
  R('W3c', 'm_growth', ['f_growth', 'm_layout'], v => v.f_growth * v.m_layout, 'f_growth·m_layout');
  R('W3d', 'm_config_growth', ['m_layout', 'm_growth'], v => v.m_layout + v.m_growth, 'm_layout + m_growth');
  R('W4', 'f_batt', ['m_batt', 'm_layout'], v => v.m_batt / v.m_layout, 'm_bat/m_layout');
  R('W5', 'f_prop', ['m_prop', 'm_layout'], v => v.m_prop / v.m_layout, 'm_prop/m_layout');
  R('W6', 'PW', ['P_shaft_max', 'm'], v => v.P_shaft_max / v.m, 'P/m');

  // Lift
  R('L1', 'CLa', ['AR', 'M', 'sweep_tmax', 'eta_a'], v => A.clAlpha(v.AR, v.M, v.sweep_tmax, v.eta_a), 'CLα = 2πAR/[2 + √(4 + (AR²β²/η²)(1 + tan²Λ_t/β²))]', MACH_GUARD);
  R('L2', 'CLa_low', ['AR', 'Vs', 'a', 'sweep_tmax', 'eta_a'], v => A.clAlpha(v.AR, v.Vs / v.a, v.sweep_tmax, v.eta_a), 'Same, at M = V_s/a');
  R('L2b', 'CLa_low', ['AR', 'sweep_tmax', 'eta_a'], v => A.clAlpha(v.AR, 0.1, v.sweep_tmax, v.eta_a), 'Same, at M = 0.1', { fallback: true, exact: false, note: 'at M 0.1' });
  const CLMAX = { fidelity: /** @type {'legacy'} */ ('legacy'), limitation: 'Raymer high-aspect-ratio relation CL_max ≈ 0.9·Cl_max·cosΛ_c/4. Its validity for this AR ≈ 3 swept BWB is not established (low-AR wings stall at higher α with different CL_max). Enter an imported, test or user value for CL_max to override it.' };
  R('L3', 'CLmax', ['Cl_max2D', 'sweep_c4'], v => 0.9 * v.Cl_max2D * Math.cos(v.sweep_c4), 'CL_max = 0.9·Cl_max·cosΛ_c/4', CLMAX);
  R('L3b', 'Cl_max2D', ['CLmax', 'sweep_c4'], v => v.CLmax / (0.9 * Math.cos(v.sweep_c4)), 'Cl_max = CL_max/(0.9cosΛ_c/4)', CLMAX);
  R('L4', 'CL_V', ['W', 'q', 'S_ref'], v => v.W / (v.q * v.S_ref), 'CL = W/(qS)');
  R('L5', 'alpha_V', ['CL_V', 'CLa'], v => v.CL_V / v.CLa, 'α = CL/CLα');
  R('L6', 'alpha_stall', ['CLmax', 'CLa_low'], v => v.CLmax / v.CLa_low + 2 * DEG, 'α_s ≈ CL_max/CLα + 2°');
  R('L7', 'Cp_crit', ['M'], v => A.cpCrit(v.M), 'Cp* (isentropic)');

  // Drag build-up
  R('D1', 'Cf_w', ['Re_MAC', 'M', 'k_lam'], v => A.cfMixed(v.Re_MAC, v.M, v.k_lam), 'C_f mixed laminar/turbulent at Re_MAC');
  R('D2', 'Cf_b', ['Re_body', 'M', 'k_lam'], v => A.cfMixed(v.Re_body, v.M, v.k_lam), 'C_f at Re_body');
  R('D3', 'Cf_fin', ['c_fin', 'V_tgt', 'nu', 'M', 'k_lam'], v => A.cfMixed(v.V_tgt * v.c_fin / v.nu, v.M, v.k_lam), 'C_f at Re_fin');
  R('D4', 'FF_w', ['tc', 'xc_m', 'M', 'sweep_tmax'], v => A.ffWing(v.tc, v.xc_m, v.M, v.sweep_tmax), 'FF = [1 + 0.6/(x/c)_m·t/c + 100(t/c)⁴]·[1.34M^0.18cos^0.28Λ]');
  R('D5', 'FF_b', ['fineness'], v => A.ffBody(v.fineness), 'FF = 1 + 60/f³ + f/400');
  R('D6', 'FF_fin', ['tc_fin', 'M'], v => A.ffWing(v.tc_fin, 0.3, v.M, 0), 'Lifting-surface FF');
  R('D7', 'CD0_w', ['Cf_w', 'FF_w', 'Q_w', 'S_wet_w', 'S_ref'], v => v.Cf_w * v.FF_w * v.Q_w * v.S_wet_w / v.S_ref, 'C_f·FF·Q·S_wet/S_ref');
  R('D8', 'CD0_b', ['Cf_b', 'FF_b', 'S_wet_b', 'S_ref'], v => v.Cf_b * v.FF_b * v.S_wet_b / v.S_ref, 'C_f·FF·S_wet/S_ref');
  R('D9', 'CD0_fin', ['Cf_fin', 'FF_fin', 'S_wet_fin', 'S_ref'], v => v.Cf_fin * v.FF_fin * 1.04 * v.S_wet_fin / v.S_ref, 'C_f·FF·1.04·S_wet/S_ref');
  R('D10', 'CD0_build', ['CD0_w', 'CD0_b', 'CD0_fin', 'k_misc'], v => (v.CD0_w + v.CD0_b + v.CD0_fin) * (1 + v.k_misc), '(ΣCD₀)(1 + k_misc)');

  // Polar
  R('P1', 'e', ['AR', 'taper', 'sweep_c4', 'M'], v => A.oswald(v.AR, v.taper, v.sweep_c4, v.M), 'Nita–Scholz', {
    fidelity: 'legacy', limitation: 'Nita & Scholz fit with the jet-transport factor k_e,D0 = 0.873, derived for conventional transport aircraft; not validated for a low-AR BWB. Enter an imported, test or user value for e (or K) to override.',
  });
  R('P1b', 'e', ['K', 'AR'], v => 1 / (Math.PI * v.K * v.AR), 'e = 1/(πK·AR)');
  R('P2', 'K', ['e', 'AR'], v => 1 / (Math.PI * v.e * v.AR), 'K = 1/(πe·AR)');
  R('P3', 'CD_V', ['D_V', 'q', 'S_ref'], v => v.D_V / (v.q * v.S_ref), 'CD = D/(qS)');
  R('P4', 'CD0', ['CD_V', 'K', 'CL_V', 'CD_wave'], v => v.CD_V - v.K * sq(v.CL_V) - v.CD_wave, 'CD₀ = CD − K·CL² − CD_w', { note: 'from drag at V_tgt' });
  R('P5', 'CD0', ['LDmax', 'K'], v => 1 / (4 * v.K * sq(v.LDmax)), 'CD₀ = 1/(4K(L/D)²max)');
  R('P6', 'CD0', ['CD0_build'], v => v.CD0_build, 'CD₀ = CD₀,build', { fallback: true, exact: false, note: 'component build-up' });
  R('P7', 'CD_V', ['CD0', 'K', 'CL_V', 'CD_wave'], v => v.CD0 + v.K * sq(v.CL_V) + v.CD_wave, 'CD = CD₀ + K·CL² + CD_w');
  R('P8', 'D_V', ['q', 'S_ref', 'CD_V'], v => v.q * v.S_ref * v.CD_V, 'D = q·S·CD');
  R('P9', 'CDi_V', ['K', 'CL_V'], v => v.K * sq(v.CL_V), 'CD_i = K·CL²');
  R('P10', 'D0_V', ['q', 'S_ref', 'CD0'], v => v.q * v.S_ref * v.CD0, 'D₀ = qS·CD₀');
  R('P11', 'Di_V', ['q', 'S_ref', 'CDi_V'], v => v.q * v.S_ref * v.CDi_V, 'D_i = qS·CD_i');
  R('P12', 'pct_induced', ['CDi_V', 'CD_V'], v => v.CDi_V / v.CD_V, 'CD_i/CD');
  R('P13', 'LD_V', ['CL_V', 'CD_V'], v => v.CL_V / v.CD_V, 'L/D = CL/CD');
  R('P14', 'LDmax', ['K', 'CD0'], v => 1 / (2 * Math.sqrt(v.K * v.CD0)), '(L/D)max = 1/(2√(K·CD₀))');
  R('P15', 'CL_LDmax', ['CD0', 'K'], v => Math.sqrt(v.CD0 / v.K), 'CL* = √(CD₀/K)');
  R('P16', 'V_md', ['W', 'rho', 'S_ref', 'CL_LDmax'], v => Math.sqrt(2 * v.W / (v.rho * v.S_ref * v.CL_LDmax)), 'V_md = √(2W/(ρS·CL*))');
  R('P17', 'D_min', ['W', 'LDmax'], v => v.W / v.LDmax, 'D_min = W/(L/D)max');
  R('P18', 'V_mp', ['V_md'], v => v.V_md / Math.pow(3, 0.25), 'V_mp = V_md/3^¼');
  R('P19', 'P_min', ['W', 'V_mp', 'CD0', 'K'], v => { const CL = Math.sqrt(3 * v.CD0 / v.K); return v.W * v.V_mp * 4 * v.CD0 / CL; }, 'P = W·V_mp·4CD₀/CL_mp');
  R('P20', 'P_req_V', ['D_V', 'V_tgt'], v => v.D_V * v.V_tgt, 'P = D·V');
  R('P21', 'f_e', ['CD0', 'S_ref'], v => v.CD0 * v.S_ref, 'f = CD₀·S');
  R('P22', 'Cfe', ['CD0', 'S_ref', 'S_wet_tot'], v => v.CD0 * v.S_ref / v.S_wet_tot, 'C_fe = CD₀·S/S_wet');

  // Compressibility
  R('C1', 'M_dd', ['tc', 'sweep_c2', 'CL_V'], v => A.mdd(v.tc, v.sweep_c2, v.CL_V), 'Korn: M_DD = 0.87/cosΛ − (t/c)/cos²Λ − CL/(10cos³Λ)');
  R('C2', 'M_crit', ['M_dd'], v => v.M_dd - Math.pow(0.1 / 80, 1 / 3), 'M_crit = M_DD − 0.108');
  R('C3', 'dM_crit', ['M_crit', 'M'], v => v.M_crit - v.M, 'ΔM = M_crit − M');
  R('C4', 'CD_wave', ['M', 'M_crit'], v => A.cdWave(v.M, v.M_crit), 'CD_w = 20(M − M_crit)⁴');

  // Propulsion
  R('E1', 'd_noz', ['A_noz'], v => Math.sqrt(4 * v.A_noz / Math.PI), 'd = √(4A/π)');
  R('E1b', 'A_noz', ['d_noz'], v => Math.PI * sq(v.d_noz) / 4, 'A = πd²/4');
  R('E2', 'noz_ratio', ['A_noz', 'FSA'], v => v.A_noz / v.FSA, 'A_e/FSA');
  R('E2b', 'A_noz', ['noz_ratio', 'FSA'], v => v.noz_ratio * v.FSA, 'A_e = ratio·FSA');
  R('E3', 'V_pack_load', [...THR, 'V_tgt'], v => opAt(v, v.V_tgt).Vload, 'U_load = V_oc − I·R at the full-throttle point (coupled solve)');
  R('E3b', 'dV_sag_V', ['V_pack_nom', 'V_pack_load'], v => v.V_pack_nom - v.V_pack_load, 'ΔU = V_oc − U_load');
  R('E4', 'RPM_max', ['Kv', 'V_pack_nom', 'eta_Kv'], v => v.Kv * v.V_pack_nom * v.eta_Kv, 'n_ceil = Kv·U_nom·η_Kv');
  R('E4b', 'k_inst', ['k_inlet', 'k_duct', 'k_leak', 'k_fan', 'k_noz'], v => v.k_inlet * v.k_duct * v.k_leak * v.k_fan * v.k_noz, 'k_inst = k_in·k_duct·k_leak·k_fan·k_noz',
    { fidelity: 'low', limitation: 'Installation losses are represented by assumed multiplicative thrust factors, not by an inlet/duct flow analysis.' });
  R('E5', 'ua_max', ['D_rotor', 'RPM_max'], v => Math.PI * v.D_rotor * v.RPM_max / 60, 'u_a = πDn/60');
  R('E5b', 'RPM_max', ['ua_max', 'D_rotor'], v => 60 * v.ua_max / (Math.PI * v.D_rotor), 'n = 60u_a/(πD)');
  R('E7', 'ua_V', [...THR, 'V_tgt'], v => opAt(v, v.V_tgt).ua, 'Largest tip speed meeting power, current, RPM (at loaded voltage) and voltage limits');
  R('E8', 'RPM_V', ['ua_V', 'D_rotor'], v => 60 * v.ua_V / (Math.PI * v.D_rotor), 'n = 60u_a/(πD)');
  R('E9', 'lam_V', ['V_tgt', 'ua_V'], v => v.V_tgt / v.ua_V, 'λ = V/u_a');
  R('E10', 'KF_V', ['lam_V', 'A_noz'], v => EDF.coeffs(v.lam_V, v.A_noz).KF, 'K_F(λ, A_e) from chart');
  R('E11', 'KP_V', ['lam_V', 'A_noz'], v => EDF.coeffs(v.lam_V, v.A_noz).KP, 'K_P(λ, A_e) from chart');
  R('E12', 'eta_p_V', ['T_V', 'V_tgt', 'P_V'], v => v.T_V * v.V_tgt / v.P_V, 'η = T_installed·V/P_shaft');
  R('E13', 'T_V', [...THR, 'V_tgt'], v => opAt(v, v.V_tgt).T, 'T = k_inst·½K_F·ρ·FSA·u_a² at the limited tip speed');
  R('E14', 'P_V', [...THR, 'V_tgt'], v => opAt(v, v.V_tgt).P, 'P = ½K_P·ρ·FSA·u_a³');
  R('E15', 'T_static', THR, v => opAt(v, 0).T, 'T₀ at V = 0 with all limits (installed)');
  R('E16', 'TW_static', ['T_static', 'W'], v => v.T_static / v.W, 'T₀/W');
  R('E17', 'lapse_V', ['T_V', 'T_static'], v => v.T_V / v.T_static, 'T(V)/T₀');
  R('E18', 'V_e', ['V_tgt', 'T_V', 'rho', 'A_noz'], v => (v.V_tgt + Math.sqrt(sq(v.V_tgt) + 4 * v.T_V / (v.rho * v.A_noz))) / 2, 'V_j = [V + √(V² + 4T/(ρA_e))]/2');
  R('E19', 'mdot', ['rho', 'A_noz', 'V_e'], v => v.rho * v.A_noz * v.V_e, 'ṁ = ρA_eV_j');
  R('E20', 'A_cap', ['mdot', 'rho', 'V_tgt'], v => v.mdot / (v.rho * v.V_tgt), 'A_∞ = ṁ/(ρV)');
  R('E21', 'MFR', ['A_cap', 'A_inlet'], v => v.A_cap / v.A_inlet, 'A_∞/A_in');
  R('E22', 'A_inlet_rec', ['A_cap'], v => v.A_cap / 0.75, 'A_in = A_∞/0.75');
  R('E23', 'eta_F', ['V_e', 'V_tgt'], v => 2 / (1 + v.V_e / v.V_tgt), 'η_F = 2/(1 + V_j/V)');
  R('E24', 'M_tip', ['ua_V', 'a'], v => v.ua_V / v.a, 'M_tip = u_a/a');
  R('E25', 'V_max', [...DRAG, ...THR], v => A.vmax(Object.assign(drag(v), thr(v))), 'Solve T_avail(V) = D(V)',
    { fail: fail('E_NO_INTERSECTION', 'Sustained level flight is not predicted for this configuration within the analysed range (thrust never exceeds drag).', 'Check CD₀, shaft power, nozzle area and RPM limit.') });
  R('E26', 'T_margin', ['T_V', 'D_V'], v => v.T_V - v.D_V, 'T − D');

  // Electrical
  R('EL1', 'V_pack_nom', ['N_s', 'V_cell_nom'], v => v.N_s * v.V_cell_nom, 'U = N_s·V_cell,nom');
  R('EL1b', 'V_pack_full', ['N_s', 'V_cell_full'], v => v.N_s * v.V_cell_full, 'U = N_s·V_cell,full');
  R('EL1c', 'V_pack_end', ['N_s', 'V_cell_end'], v => v.N_s * v.V_cell_end, 'U = N_s·V_cell,end');
  R('EL1d', 'V_min_pack', ['N_s', 'V_cell_min'], v => v.N_s * v.V_cell_min, 'U = N_s·V_cell,min');
  R('EL1e', 'R_pack', ['N_s', 'R_cell', 'N_p', 'R_wire'], v => v.N_s * v.R_cell / v.N_p + v.R_wire, 'R = N_s·R_cell/N_p + R_wire');
  R('EL1f', 'P_batt_max', ['V_pack_nom', 'R_pack'], v => sq(v.V_pack_nom) / (4 * v.R_pack), 'P = V_oc²/(4R)', { guard: v => v.R_pack > 0 ? null : fail('E_ZERO_R', 'Pack resistance is zero: maximum deliverable power is unbounded in this model.', 'Enter the cell internal resistance.') });
  R('EL1g', 'I_batt_burst', ['C_Ah', 'C_burst'], v => v.C_Ah * v.C_burst, 'I = C·C_burst');
  R('EL1h', 'I_lim_burst', ['I_esc_burst', 'I_batt_burst'], v => Math.min(v.I_esc_burst, v.I_batt_burst), 'min(I_ESC,burst, I_bat,burst)');
  R('EL1i', 'I_lim_burst', ['I_esc', 'I_batt_burst'], v => Math.min(v.I_esc, v.I_batt_burst), 'min(I_ESC, I_bat,burst)', { fallback: true, exact: false, note: 'ESC burst rating not given: continuous rating used' });
  R('EL1j', 'P_aux', ['P_avionics', 'P_servo', 'P_payload'], v => v.P_avionics + v.P_servo + v.P_payload, 'P_aux = P_av + P_srv + P_pl');
  R('EL2', 'P_elec_max', ['P_shaft_max', 'eta_m', 'eta_esc', 'P_aux'], v => v.P_shaft_max / (v.eta_m * v.eta_esc) + v.P_aux, 'P_el = P_max/(η_mη_ESC) + P_aux');
  R('EL3', 'I_max', THR, v => opAt(v, 0).I, 'I at full throttle, V = 0 (coupled solve)');
  R('EL4', 'P_elec_V', [...THR, 'V_tgt'], v => opAt(v, v.V_tgt).Pelec, 'P_el = P_shaft/(η_mη_ESC) + P_aux');
  R('EL5', 'I_V', [...THR, 'V_tgt'], v => opAt(v, v.V_tgt).I, 'I = [V_oc − √(V_oc² − 4R·P_el)]/(2R)');
  R('EL6', 'I_batt_max', ['C_Ah', 'C_rate'], v => v.C_Ah * v.C_rate, 'I = C·C-rate');
  R('EL7', 'I_lim', ['I_esc', 'I_batt_max'], v => Math.min(v.I_esc, v.I_batt_max), 'min(I_ESC, I_bat)');
  R('EL8', 'E_bat', ['V_pack_nom', 'C_Ah'], v => v.V_pack_nom * v.C_Ah * 3600, 'E = U·C');
  R('EL8b', 'C_Ah', ['E_bat', 'V_pack_nom'], v => v.E_bat / 3600 / v.V_pack_nom, 'C = E/U');
  R('EL9', 'E_use', ['E_bat', 'f_use'], v => v.E_bat * v.f_use, 'E_use = f·E');
  R('EL10', 't_full', ['E_use', 'P_elec_max'], v => v.E_use / v.P_elec_max, 't = E_use/P_el,max');
  const FMIS = { fidelity: /** @type {'legacy'} */ ('legacy'), limitation: 'Legacy single-fraction estimate: assumes a constant fraction of MAXIMUM electrical power for the whole flight. Superseded by mission-segment energy integration (Phase 1); do not use for battery sizing.' };
  R('EL11', 't_mission', ['E_use', 'P_elec_max', 'f_mission'], v => v.E_use / (v.f_mission * v.P_elec_max), 't = E_use/(f·P_el,max)', FMIS);
  R('EL12', 'C_req', ['f_mission', 'P_elec_max', 't_req', 'V_pack_nom', 'f_use'], v => v.f_mission * v.P_elec_max * v.t_req / (v.V_pack_nom * v.f_use) / 3600, 'C = f·P·t/(U·f_use)', FMIS);
  R('EL13', 'Crate_req', ['I_max', 'C_Ah'], v => v.I_max / v.C_Ah, 'I_max/C');
  R('EL14', 'ESC_margin', ['I_esc', 'I_max'], v => v.I_esc / v.I_max, 'I_ESC/I_max');
  R('EL15', 'e_spec', ['E_bat', 'm_batt'], v => v.E_bat / 3600 / v.m_batt, 'E/m_bat');

  // Performance
  R('PF1', 'ROC_climb', [...DRAG, ...THR, 'V_climb'], v => (opAt(v, v.V_climb).T - A.dragAt(drag(v), v.V_climb).D) * v.V_climb / v.W, 'ROC = (T − D)V/W');
  R('PF2', 'gamma_climb', ['ROC_climb', 'V_climb'], v => Math.asin(Math.max(-1, Math.min(1, v.ROC_climb / v.V_climb))), 'γ = asin(ROC/V)');
  R('PF3', 'n_sust', [...DRAG, ...THR, 'V_turn'], v => {
    const q = 0.5 * v.rho * sq(v.V_turn), T = opAt(v, v.V_turn).T;
    const x = (T / (q * v.S_ref) - v.CD0) / v.K;
    return x > 0 ? q * v.S_ref / v.W * Math.sqrt(x) : NaN;
  }, 'n = (qS/W)√((T/(qS) − CD₀)/K)', { fail: fail('E_NO_SUSTAINED_TURN', 'Thrust at turn speed is below parasite drag: no sustained turn.', 'Lower the turn speed or raise thrust.') });
  R('PF4', 'R_turn', ['n_sust', 'V_turn'], v => v.n_sust > 1 ? sq(v.V_turn) / (G * Math.sqrt(sq(v.n_sust) - 1)) : NaN, 'R = V²/(g√(n² − 1))', { fail: fail('E_NO_SUSTAINED_TURN', 'n ≤ 1: cannot sustain a level turn at this speed.') });
  R('PF5', 'w_turn', ['n_sust', 'V_turn'], v => v.n_sust > 1 ? G * Math.sqrt(sq(v.n_sust) - 1) / v.V_turn : NaN, 'ω = g√(n² − 1)/V');
  R('PF6', 'range_full', ['V_tgt', 't_full'], v => v.V_tgt * v.t_full, 'R = V·t');
  R('PF7', 'E_per_km', ['P_elec_V', 'V_tgt'], v => v.P_elec_V / v.V_tgt / 3.6, 'E/km = P_el/V');

  // Constraints
  R('K1', 'TW_req_V_dyn', ['WS', 'q', 'CD0', 'CD_wave', 'K'], v => A.tw.speed(v.WS, v.q, v.CD0 + v.CD_wave, v.K), 'T/W = q·CD₀/(W/S) + K(W/S)/q');
  R('K2', 'TW_req_V', ['TW_req_V_dyn', 'lapse_V'], v => v.TW_req_V_dyn / v.lapse_V, '÷ lapse');
  R('K3', 'TW_req_turn', ['WS', 'rho', 'V_turn', 'CD0', 'K', 'phi_turn', ...THR], v => {
    const q = 0.5 * v.rho * sq(v.V_turn), n = 1 / Math.cos(v.phi_turn);
    return A.tw.turn(v.WS, q, v.CD0, v.K, n) / lapse(v, v.V_turn);
  }, 'q[CD₀/(W/S) + K(n/q)²(W/S)] ÷ lapse');
  R('K4', 'TW_req_climb', ['WS', 'rho', 'V_climb', 'CD0', 'K', 'ROC_req', ...THR], v => {
    const q = 0.5 * v.rho * sq(v.V_climb);
    return A.tw.climb(v.WS, q, v.CD0, v.K, v.ROC_req, v.V_climb) / lapse(v, v.V_climb);
  }, 'ROC/V + q·CD₀/(W/S) + K(W/S)/q ÷ lapse');
  R('K5', 'TW_req_launch', ['G_launch', 'kL', 'CD0', 'K', 'CLmax', 'V_launch', ...THR], v => A.tw.launch(v.G_launch, v.kL, v.CD0, v.K, v.CLmax) / lapse(v, v.V_launch),
    'G + CD_L/CL_L ÷ lapse');
  R('K6', 'TW_req_max', ['TW_req_V', 'TW_req_turn', 'TW_req_climb', 'TW_req_launch'], v => Math.max(v.TW_req_V, v.TW_req_turn, v.TW_req_climb, v.TW_req_launch), 'max(constraints)');
  R('K6v', 'TW_req_max', ['TW_req_V', 'TW_req_turn', 'TW_req_climb', 'TW_vto', 'vto_on'], v => Math.max(v.TW_req_V, v.TW_req_turn, v.TW_req_climb, v.TW_vto), 'max(constraints, vertical take-off)');
  R('K6w', 'TW_margin_vto', ['TW_static', 'TW_vto', 'vto_on'], v => v.TW_static - v.TW_vto, 'T₀/W − (T₀/W)_VTO');
  R('K12v', 'WS_max', ['WS_stall', 'vto_on'], v => v.WS_stall, 'stall limit only (vertical take-off: no launcher limit)');
  R('K7', 'TW_margin', ['TW_static', 'TW_req_max'], v => v.TW_static - v.TW_req_max, 'T₀/W − (T₀/W)req');
  R('K8', 'WS_opt', ['q', 'CD0', 'CD_wave', 'K'], v => v.q * Math.sqrt((v.CD0 + v.CD_wave) / v.K), '(W/S)* = q√(CD₀/K)');
  R('K9', 'TW_min_dyn', ['CD0', 'K'], v => 2 * Math.sqrt(v.CD0 * v.K), '2√(CD₀K)');
  R('K10', 'WS_stall', ['rho', 'Vs_req', 'CLmax'], v => 0.5 * v.rho * sq(v.Vs_req) * v.CLmax, '½ρV_s²CL_max');
  R('K11', 'WS_launch', ['rho', 'V_cat_max', 'kL', 'CLmax'], v => 0.5 * v.rho * sq(v.V_cat_max / v.kL) * v.CLmax, '½ρ(V_cat/k_L)²CL_max');
  R('K12', 'WS_max', ['WS_stall', 'WS_launch'], v => Math.min(v.WS_stall, v.WS_launch), 'min(stall, launch)');
  R('K12b', 'WS_max', ['WS_stall'], v => v.WS_stall, '(W/S)max = stall limit', { fallback: true, exact: false, note: 'launcher limit not set' });
  R('K13', 'WS_rec', ['WS_opt', 'WS_max'], v => Math.min(v.WS_opt, v.WS_max), 'min((W/S)*, (W/S)max)');
  R('K14', 'S_ref_rec', ['W', 'WS_rec'], v => v.W / v.WS_rec, 'S = W/(W/S)rec');
  R('K15', 'S_cb_rec', ['S_ref_rec', 'S_w'], v => v.S_ref_rec - v.S_w, 'S_rec − S_w');

  // Stability
  R('S1', 'x_ac', ['x_LE_MAC', 'h_ac', 'MAC'], v => v.x_LE_MAC + v.h_ac * v.MAC, 'x_ac = x_LE,MAC + h_ac·c̄', {
    fidelity: 'low', limitation: 'h_ac is an assumed chord fraction (≈25 % subsonic thin-wing value), not computed for this swept low-AR planform.',
  });
  const BODYNP = { fidelity: /** @type {'legacy'} */ ('legacy'), limitation: 'Legacy non-lifting-fuselage correction (Gilruth/Munk, Raymer Fig. 16.14 read approximately from memory). Not applicable to a lifting blended centre-body without justification; off by default and only used when enabled in Analysis settings.' };
  R('S2', 'K_fus', ['c_r', 'x_apex', 'l_body'], v => A.kfus((v.x_apex + 0.25 * v.c_r) / v.l_body), 'K_fus(pos), pos = (x_apex + c_r/4)/l_B', BODYNP);
  R('S3', 'dx_np_body', ['K_fus', 'w_body', 'l_body', 'S_ref', 'CLa'], v => -v.K_fus * sq(v.w_body) * v.l_body / (v.S_ref * v.CLa * DEG), 'Δx = −K_fus·w²·l/(S·CLα,deg)', BODYNP);
  R('S4', 'x_np', ['x_ac', 'dx_np_body', 'np_body_on'], v => v.x_ac + v.dx_np_body, 'x_np = x_ac + Δx_np (legacy body correction)',
    Object.assign({ note: 'legacy body correction (opt-in)' }, BODYNP));
  R('S4b', 'x_np', ['x_ac'], v => v.x_ac, 'x_np = x_ac', {
    fallback: true, exact: false, note: 'low-order: wing aerodynamic centre', fidelity: 'low',
    limitation: 'Low-order estimate: neutral point taken as the wing aerodynamic centre at h_ac·MAC. Ignores centre-body lift, twist, sweep/taper AC shift and the inlets. Replace with an AVL/XFLR5 or test-derived value before relying on the static margin.',
  });
  R('S5', 'SM', ['x_np', 'x_cg', 'MAC'], v => (v.x_np - v.x_cg) / v.MAC, 'SM = (x_np − x_cg)/c̄');
  R('S6', 'xcg_pct', ['x_cg', 'x_LE_MAC', 'MAC'], v => (v.x_cg - v.x_LE_MAC) / v.MAC, '(x_cg − x_LE,MAC)/c̄');
  R('S7', 'xnp_pct', ['x_np', 'x_LE_MAC', 'MAC'], v => (v.x_np - v.x_LE_MAC) / v.MAC, '(x_np − x_LE,MAC)/c̄');
  R('S8', 'x_cg_tgt', ['x_np', 'SM_tgt', 'MAC'], v => v.x_np - v.SM_tgt * v.MAC, 'x_np − SM_tgt·c̄');
  R('S9', 'dx_cg', ['x_cg_tgt', 'x_cg'], v => v.x_cg_tgt - v.x_cg, 'x_cg,tgt − x_cg');
  R('S10', 'dx_batt', ['dx_cg', 'm_layout', 'm_batt'], v => v.dx_cg * v.m_layout / v.m_batt, 'Δx_cg·m/m_bat');
  R('S5b', 'SM_env_aft', ['x_np', 'x_env_aft', 'MAC'], v => (v.x_np - v.x_env_aft) / v.MAC, '(x_np − x_env,aft)/c̄');
  R('S5c', 'SM_env_fwd', ['x_np', 'x_env_fwd', 'MAC'], v => (v.x_np - v.x_env_fwd) / v.MAC, '(x_np − x_env,fwd)/c̄');
  R('S5k', 'cg_margin_min', ['x_env_fwd', 'x_env_aft', 'x_cg_fwd', 'x_cg_aft', 'MAC'], v => Math.min(v.x_env_fwd - v.x_cg_fwd, v.x_cg_aft - v.x_env_aft) / v.MAC, 'min(x_env,fwd − x_fwd, x_aft − x_env,aft)/c̄');
  R('S5d', 'env_pct_fwd', ['x_env_fwd', 'x_LE_MAC', 'MAC'], v => (v.x_env_fwd - v.x_LE_MAC) / v.MAC, '(x − x_LE,MAC)/c̄');
  R('S5e', 'env_pct_aft', ['x_env_aft', 'x_LE_MAC', 'MAC'], v => (v.x_env_aft - v.x_LE_MAC) / v.MAC, '(x − x_LE,MAC)/c̄');
  R('S5f', 'dz_T', ['z_thrust', 'z_cg'], v => v.z_thrust - v.z_cg, 'Δz = z_T − z_cg');
  R('S5g', 'dCm_T', ['T_V', 'dz_T', 'q', 'S_ref', 'MAC'], v => -v.T_V * v.dz_T / (v.q * v.S_ref * v.MAC), 'ΔCm = −T·Δz/(qSc̄)');
  R('S5h', 'ddelta_T', ['dCm_T', 'Cm_de'], v => -v.dCm_T / v.Cm_de, 'Δδ = −ΔCm_T/Cm_δ');
  R('S5i', 'ddelta_T_L', ['T_launch', 'dz_T', 'rho', 'V_launch', 'S_ref', 'MAC', 'Cm_de'], v => v.T_launch * v.dz_T / (0.5 * v.rho * sq(v.V_launch) * v.S_ref * v.MAC) / v.Cm_de, 'Δδ = T_L·Δz/(q_L·S·c̄·Cm_δ)');
  R('S5j', 'eps_p', ['Ixz', 'Ixx', 'Izz'], v => 0.5 * Math.atan2(2 * v.Ixz, v.Izz - v.Ixx), 'ε = ½atan(2I_xz/(I_zz − I_xx))');
  R('S11', 'x_cg_aft', ['x_np', 'SM_min', 'MAC'], v => v.x_np - v.SM_min * v.MAC, 'x_np − SM_min·c̄');
  const PANKNIN = { fidelity: /** @type {'empirical'} */ ('empirical'), limitation: 'Panknin twist relation: an empirical model-glider rule of thumb (sweep in degrees, twist in degrees). It is not a verified trim-zero or pitching-moment prediction for this BWB; the centre-body, inlets and thickness are ignored. Replace with a vortex-lattice (AVL/XFLR5) or test-derived Cm₀.' };
  R('S12', 'K1p', ['taper'], v => (3 + 2 * v.taper + sq(v.taper)) / (4 * (1 + v.taper + sq(v.taper))), 'K₁ = ¼(3 + 2λ + λ²)/(1 + λ + λ²)', PANKNIN);
  R('S13', 'denom_p', ['AR_w', 'sweep_c4'], v => 1.4e-5 * Math.pow(v.AR_w, 1.43) * (v.sweep_c4 / DEG), '1.4×10⁻⁵·AR^1.43·Λ_c/4[deg]', PANKNIN);
  R('S14', 'Cm0_w', ['K1p', 'Cm_r', 'Cm_t', 'theta_w', 'denom_p'], v => v.K1p * v.Cm_r + (1 - v.K1p) * v.Cm_t + (v.theta_w / DEG) * v.denom_p, 'Cm₀ = K₁Cm_r + K₂Cm_t + θ_w[deg]·k_Λ', PANKNIN);
  R('S15', 'CL_trim0', ['Cm0_w', 'SM_tgt'], v => v.Cm0_w / v.SM_tgt, 'CL = Cm₀/SM', PANKNIN);
  R('S16', 'theta_w_opt', ['CL_V', 'SM_tgt', 'K1p', 'Cm_r', 'Cm_t', 'denom_p'], v => (v.CL_V * v.SM_tgt - v.K1p * v.Cm_r - (1 - v.K1p) * v.Cm_t) / v.denom_p * DEG, 'θ[deg] = (CL·SM − K₁Cm_r − K₂Cm_t)/k_Λ', PANKNIN);
  R('S17', 'Cm_alpha', ['CLa', 'SM_tgt'], v => -v.CLa * v.SM_tgt, 'Cm_α = −CLα·SM');
  // Forward limit: most forward CG x at which full up-elevon still trims CL_max, with the elevon
  // arm measured from that same x (not from the target CG as in v2):
  //   Cm₀ − CL_max(x_np − x)/c̄ + CL_δ·δ_up·(x_e − x)/c̄ = 0
  //   ⇒ x_fwd = (CL_max·x_np − CL_δ·δ_up·x_e − Cm₀·c̄) / (CL_max − CL_δ·δ_up)
  R('S19', 'x_cg_fwd', ['CLmax', 'x_np', 'CL_de', 'delta_up', 'x_e', 'Cm0_w', 'MAC'], v => {
    const k = v.CL_de * v.delta_up;
    return (v.CLmax * v.x_np - k * v.x_e - v.Cm0_w * v.MAC) / (v.CLmax - k);
  }, 'x_fwd = (CL_max·x_np − CL_δδ_up·x_e − Cm₀c̄)/(CL_max − CL_δδ_up)', {
    guard: v => v.CLmax - v.CL_de * v.delta_up > 0 ? null : fail('E_FWD_LIMIT', 'Elevon lift at full deflection exceeds CL_max: the forward-limit relation has no physical solution.', 'Check CL_max, elevon size and δ_up.'),
  });
  R('S18', 'SM_fwd', ['x_np', 'x_cg_fwd', 'MAC'], v => (v.x_np - v.x_cg_fwd) / v.MAC, 'SM_fwd = (x_np − x_fwd)/c̄');
  R('S20', 'delta_trim_V', ['SM', 'CL_V', 'Cm0_w', 'Cm_de'], v => (v.SM * v.CL_V - v.Cm0_w) / v.Cm_de, 'δ = (SM·CL − Cm₀)/Cm_δ');
  R('S20b', 'delta_trim_V', ['SM_tgt', 'CL_V', 'Cm0_w', 'Cm_de'], v => (v.SM_tgt * v.CL_V - v.Cm0_w) / v.Cm_de, 'δ at SM_tgt', { fallback: true, exact: false, note: 'at SM_tgt (no layout CG)' });
  R('S21', 'delta_trim_L', ['SM', 'CL_launch', 'Cm0_w', 'Cm_de'], v => (v.SM * v.CL_launch - v.Cm0_w) / v.Cm_de, 'δ = (SM·CL_L − Cm₀)/Cm_δ');
  R('S21b', 'delta_trim_L', ['SM_tgt', 'CL_launch', 'Cm0_w', 'Cm_de'], v => (v.SM_tgt * v.CL_launch - v.Cm0_w) / v.Cm_de, 'δ at SM_tgt', { fallback: true, exact: false, note: 'at SM_tgt (no layout CG)' });

  // Elevons
  R('CT1', 'c_e', ['ce_frac', 'MAC'], v => v.ce_frac * v.MAC, 'c_e = frac·c̄');
  R('CT2', 'b_e', ['be_frac', 'b'], v => v.be_frac * v.b / 2, 'b_e = frac·b/2');
  R('CT3', 'S_e', ['c_e', 'b_e'], v => 2 * v.c_e * v.b_e, 'S_e = 2c_e·b_e');
  R('CT4', 'y_e', ['b', 'be_frac'], v => v.b / 2 * (1 - v.be_frac / 2), 'y_e = (b/2)(1 − frac/2)');
  R('CT5', 'c_loc_e', ['c_r', 'c_t', 'y_e', 'b'], v => v.c_r - (v.c_r - v.c_t) * 2 * v.y_e / v.b, 'c(y) = c_r − (c_r − c_t)2y/b');
  R('CT6', 'cf_loc', ['c_e', 'c_loc_e'], v => v.c_e / v.c_loc_e, 'c_f/c');
  R('CT7', 'tau_e', ['cf_loc'], v => A.flapTau(v.cf_loc), 'τ = 1 − (θ_f − sinθ_f)/π');
  R('CT8', 'S_fl', ['b_e', 'c_loc_e'], v => 2 * v.b_e * v.c_loc_e, 'S_flap = 2b_e·c(y_e)');
  R('CT9', 'CL_de', ['CLa', 'tau_e', 'S_fl', 'S_ref', 'sweep_hinge'], v => v.CLa * v.tau_e * v.S_fl / v.S_ref * Math.cos(v.sweep_hinge), 'CL_δ = CLα·τ·(S_flap/S)·cosΛ_H');
  R('CT10', 'x_e', ['x_apex', 'y_e', 'sweep_LE', 'c_loc_e'], v => v.x_apex + v.y_e * Math.tan(v.sweep_LE) + 0.45 * v.c_loc_e, 'x_e = x_apex + y_e·tanΛ_LE + 0.45c(y_e)');
  R('CT11', 'Cm_de', ['CL_de', 'x_e', 'x_cg', 'MAC'], v => -v.CL_de * (v.x_e - v.x_cg) / v.MAC, 'Cm_δ = −CL_δ(x_e − x_cg)/c̄');
  R('CT11f', 'Cm_de', ['CL_de', 'x_e', 'x_cg_tgt', 'MAC'], v => -v.CL_de * (v.x_e - v.x_cg_tgt) / v.MAC, 'Cm_δ = −CL_δ(x_e − x_cg,tgt)/c̄', { fallback: true, exact: false, note: 'about target CG (layout CG unknown)' });
  R('CT11b', 'Cl_da', ['CLa', 'tau_e', 'S_ref', 'b', 'c_r', 'c_t', 'be_frac'], v => {
    const k = (v.c_r - v.c_t) * 2 / v.b, I = (/** @type {number} */ y) => v.c_r * y * y / 2 - k * y * y * y / 3;
    return 2 * v.CLa * v.tau_e / (v.S_ref * v.b) * (I(v.b / 2) - I(v.b / 2 * (1 - v.be_frac)));
  }, 'Cl_δa = (2CLα·τ/(S·b))∫c(y)y dy');
  R('CT11c', 'da_trim_L', ['W', 'y_cg', 'rho', 'V_launch', 'S_ref', 'b', 'Cl_da'], v => v.W * v.y_cg / (0.5 * v.rho * sq(v.V_launch) * v.S_ref * v.b * v.Cl_da), 'δa = W·y_cg/(q_L·S·b·Cl_δa)');
  R('CT11d', 'da_trim_V', ['W', 'y_cg', 'q', 'S_ref', 'b', 'Cl_da'], v => v.W * v.y_cg / (v.q * v.S_ref * v.b * v.Cl_da), 'δa = W·y_cg/(q·S·b·Cl_δa)');
  R('CT11e', 'da_trim_env', ['W', 'y_env_max', 'rho', 'V_launch', 'S_ref', 'b', 'Cl_da'], v => v.W * v.y_env_max / (0.5 * v.rho * sq(v.V_launch) * v.S_ref * v.b * v.Cl_da), 'δa = W·|y|max/(q_L·S·b·Cl_δa)');
  R('CT12', 'H_hinge', ['Ch_d', 'delta_hs', 'q_D', 'S_e', 'c_e'], v => Math.abs(v.Ch_d) * v.delta_hs * v.q_D * v.S_e / 2 * v.c_e, 'H = |Ch_δ|·δ·q_D·S_e,1·c_e');
  R('CT13', 'servo_margin', ['T_servo', 'H_hinge'], v => v.T_servo / v.H_hinge, 'τ_servo/H');

  // Structure
  R('ST1', 'V_D', ['V_tgt'], v => 1.25 * v.V_tgt, 'V_D = 1.25·V_tgt');
  R('ST2', 'q_D', ['rho', 'V_D'], v => 0.5 * v.rho * sq(v.V_D), 'q_D = ½ρV_D²');
  R('ST3', 'M_D', ['V_D', 'a'], v => v.V_D / v.a, 'M_D = V_D/a');
  R('ST4', 'mu_g', ['WS', 'rho', 'MAC', 'CLa'], v => 2 * v.WS / (v.rho * v.MAC * v.CLa * G), 'μ = 2(W/S)/(ρc̄CLα·g)');
  R('ST5', 'K_g', ['mu_g'], v => 0.88 * v.mu_g / (5.3 + v.mu_g), 'K_g = 0.88μ/(5.3 + μ)');
  R('ST6', 'n_gust', ['K_g', 'rho', 'U_de', 'V_tgt', 'CLa', 'WS'], v => 1 + v.K_g * v.rho * v.U_de * v.V_tgt * v.CLa / (2 * v.WS), 'n = 1 + K_gρUVCLα/(2W/S)');
  R('ST7', 'n_design', ['n_lim', 'n_gust'], v => Math.max(v.n_lim, v.n_gust), 'max(n_lim, n_gust)');
  R('ST8', 'n_ult', ['n_design', 'FS_ult'], v => v.FS_ult * v.n_design, 'n_ult = FS·n_des');
  R('ST7b', 'n_neg', ['n_lim'], v => -0.4 * v.n_lim, 'n_neg = −0.4·n_lim', { fallback: true, exact: false, note: 'default negative limit' });
  R('ST9', 'Vs', ['W', 'rho', 'S_ref', 'CLmax'], v => Math.sqrt(2 * v.W / (v.rho * v.S_ref * v.CLmax)), 'V_s = √(2W/(ρS·CL_max))');
  R('ST9b', 'CLmax', ['W', 'rho', 'S_ref', 'Vs'], v => 2 * v.W / (v.rho * v.S_ref * sq(v.Vs)), 'CL_max = 2W/(ρSV_s²)');
  R('ST10', 'V_A', ['Vs', 'n_lim'], v => v.Vs * Math.sqrt(v.n_lim), 'V_A = V_s√n');
  R('ST11', 'M_root', ['n_ult', 'W', 'b'], v => v.n_ult * v.W * v.b / (3 * Math.PI), 'M = n·W·b/(3π)');

  // Launch
  R('LA1', 'V_launch', ['kL', 'Vs'], v => v.kL * v.Vs, 'V_L = k_L·V_s');
  R('LA2', 'CL_launch', ['CLmax', 'kL'], v => v.CLmax / sq(v.kL), 'CL_L = CL_max/k_L²');
  R('LA3', 's_rail', ['V_launch', 'a_cat'], v => sq(v.V_launch) / (2 * v.a_cat * G), 's = V²/(2a)');
  R('LA4', 't_rail', ['V_launch', 'a_cat'], v => v.V_launch / (v.a_cat * G), 't = V/a');
  R('LA5', 'E_launch', ['m', 'V_launch'], v => 0.5 * v.m * sq(v.V_launch), 'E = ½mV²');
  R('LA6', 'F_launch', ['m', 'a_cat'], v => v.m * v.a_cat * G, 'F = m·a');
  R('LA7', 'T_launch', [...THR, 'V_launch'], v => opAt(v, v.V_launch).T, 'T(V_L) from chart');
  R('LA8', 'TW_launch_av', ['T_launch', 'W'], v => v.T_launch / v.W, 'T_L/W');

  /** @type {Record<string, RuleDef>} */
  const ruleById = {};
  for (const r of RULES) ruleById[r.id] = r;
  /** Model ESTIMATES (not identities): a value from better data (import, test, user) overrides them, and a difference
   * is reported as an alternative estimate rather than as over-constrained inputs. */
  const ESTIMATE_RULES = ['L1', 'L2', 'L2b', 'L3', 'L3b', 'P1', 'S1', 'S2', 'S3', 'S14', 'CT7', 'CT9', 'CT10', 'D10', 'C1'];
  for (const id of ESTIMATE_RULES) ruleById[id].exact = false;
  const known = new Set(VARS.map(x => x.id));
  /** Values injected by the engine (not typed by the user). */
  const ENGINE_IDS = ['m', 'vto_on', 'np_body_on', 'pack_errors', 'pack_warnings', 'pack_unchecked'];
  /** Mission/flight-engine results injected after the solve (never used as rule inputs). */
  const STRUCT_IDS = ['M_root_calc', 'V_root_calc', 'sigma_spar', 'MS_struct', 'delta_tip', 'theta_tip', 'q_rev'];
  const MISSION_IDS = ['V_max_level', 'V_min_level', 'V_best_end', 'V_best_range', 'E_mission', 'E_reserve', 'E_margin', 't_mission_seg', 'd_mission', 'P_mission_avg', 'P_mission_peak', 't_endurance', 'range_est'];
  const LAYOUT_IDS = ['m_layout', 'm_batt', 'm_prop', 'x_cg', 'y_cg', 'z_cg', 'Ixx', 'Iyy', 'Izz', 'l_body_lay', 'w_body_lay', 'h_body_lay', 'x_env_fwd', 'x_env_aft', 'm_env_min', 'm_env_max', 'z_thrust', 'Ixz', 'y_env_max', 'body_l', 'body_w', 'body_h'];
  for (const r of RULES) for (const k of [r.out, ...r.inp]) {
    if (!known.has(k) && !LAYOUT_IDS.includes(k) && !ENGINE_IDS.includes(k)) throw new Error(`Rule ${r.id} references unknown variable ${k}`);
  }

  /** @type {import('./types').ModelApi} */
  const api = { GROUPS, VARS, byId, rules: RULES, ruleById, LAYOUT_IDS, ENGINE_IDS, MISSION_IDS, STRUCT_IDS, drag, thr, DRAG, THR, CTX };
  return api;
})();
if (typeof module === 'object' && module.exports) module.exports = Model;
