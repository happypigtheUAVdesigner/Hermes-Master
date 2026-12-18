# Hermes Designer — architecture (schema v3, calculation model 1.0.0)

Conceptual and preliminary design tool. Results are low-order analytical estimates: they are **not**
CFD-validated, structurally certified or flight-validated.

## Runtime
- `web/` — no-build browser app loaded as classic `<script>` files (works from `file://` inside WKWebView).
- `macos/main.swift` — native window, autosave to `~/Library/Application Support/Hermes Designer/state.json`,
  backups in `…/Backups/`, native Open/Save panels. `HERMES_SUPPORT_DIR` (testing only) redirects that folder.
- Every core file uses one pattern so it runs in the browser *and* under Node/TypeScript:
  `var Name = (function () { … return api; })(); if (typeof module === 'object' && module.exports) module.exports = Name;`
  Cross-module imports inside a module: `require('./x.js')` under Node, the global under the browser.

## Layers (calculation is never done in UI files)
| Layer | Files |
|---|---|
| Types (checker only) | `web/js/types.d.ts` |
| Numerics | `tolerances.js` (named tolerances), `units.js` (display↔SI, parsing, formatting) |
| Data quality | `provenance.js` (statuses, confidence propagation, sig figs), `validation.js` (input limits) |
| Physics | `edf.js` (Schübeler chart), `battery.js` (OCV + internal resistance), `propulsion.js` (coupled EDF–motor–ESC–battery solve), `aero.js` (atmosphere, drag, lift, level-flight intersections) |
| Geometry & sections | `planform.js` (multi-panel planform, exact panel integrals, Schrenk loading), `airfoils.js` (polar import, derived section data, log-Re interpolation), `calc/sections.js` (Re by station, section data, apply-to-model values) |
| Equation model | `model.js` (variables + directional equation rules), `solver.js` (forward chaining, structured failures) |
| Weight & balance | `cg.js` (mass properties, subsystems, configurations) |
| Packaging | `packaging.js` (component envelopes, clearance zones, centre-body skin check, body fit) |
| Project state | `defaults.js`, `schema.js` (versions, migrations), `persistence.js` (load/save/backup) |
| Orchestration | `engine.js` — the single entry point: validate → solve → layout → analysis mass → solve → confidence |
| Flight conditions (single source of speed-dependent results) | `calc/flight.js` |
| Mission segments & energy | `calc/mission.js` |
| Trim & control authority | `calc/trim.js` |
| Structures (conceptual) | `calc/structures.js` |
| Requirements & verification | `calc/requirements.js` |
| Trade studies, uncertainty cases | `calc/trade.js`, `calc/uncertainty.js` |
| Variants, report | `calc/variants.js`, `calc/report.js` |
| Data import | `calc/importers.js` (formats in `docs/DATA-FORMATS.md`) |
| Calculations for charts | `calc/constraint.js`, `calc/polar.js` (speed sweep delegates to `flight.js`), `calc/vn.js`, `calc/sensitivity.js` |
| UI | `charts.js` (SVG), `views.js`, `ui/mission_view.js`, `ui/propulsion_view.js`, `ui/layout_view.js`, `ui/stability_view.js`, `ui/geometry_view.js`, `ui/structures_view.js`, `ui/requirements_view.js`, `ui/trade_view.js`, `ui/report_view.js` (drawing only), `app.js` (state editing, panels) |

All modules consume one `DesignStateV3` through `Engine.run(state)`; no view keeps its own copy of mass,
area, speed or atmosphere.

## Units and conventions
- Internal: SI (m, m², kg, N, s, W, J, Pa) and **radians** for every angle; rates in rad/s. Display units are converted
  only in `Units.toDisplay/fromDisplay`. The unit selector sits beside every value.
- Datum: nose plane, x = 0, x aft, y starboard, z up (from the wing chord plane).
- Static margin SM = (x_np − x_cg)/MAC, positive = stable. Elevon δ positive = trailing edge down.
  Cm_δ < 0. Trim δ = (SM·CL − Cm₀)/Cm_δ.
- Forward CG limit (actual-CG form): x_fwd = (CL_max·x_np − CL_δ·δ_up·x_e − Cm₀·c̄)/(CL_max − CL_δ·δ_up).

## Tolerances (`tolerances.js`)
CONFLICT_REL 1 % (exact equations disagreeing → conflict), ESTIMATE_DISAGREE_REL 10 %, REQUIREMENT_BOUNDARY_REL
1e-9 (a value exactly on a limit passes), POSITION_ABS 0.01 mm, MASS_ABS 0.01 g, SPEED_ABS 1e-4 m/s
(thrust = drag bisection), TIP_SPEED_ABS 1e-6 m/s.

## Provenance and confidence
Statuses: specified (requirements and design choices — definitions, not evidence), assumed, estimated, calculated,
manufacturer-data-backed, measured, CAD-verified, ground-tested, flight-validated. Each input record stores value, status,
source, reference, date, notes, uncertainty (low/high, SI), validity range and applicable configuration.
A result's confidence is the weakest non-specified input on its equation path, capped at "estimated" when any rule on that
path is tagged `fidelity` (legacy/empirical/low-order). Display precision: assumed/estimated → 2 significant figures,
calculated/manufacturer → 3, measured or better/exact → 4; station coordinates always 4.

## Low-confidence models (kept, labelled, never authoritative)
| Rule | Model | Status |
|---|---|---|
| L3/L3b | CL_max ≈ 0.9·Cl_max·cosΛ (Raymer, high AR) | legacy; override with a value |
| P1 | Oswald e, Nita & Scholz with jet-transport k_D0 | legacy; override e or K |
| S1, S4b | Neutral point = wing AC at h_ac·MAC | low-order default |
| S2, S3, S4 | Non-lifting-fuselage NP correction (Raymer Fig. 16.14 from memory) | legacy, **opt-in**, off by default |
| S12–S16 | Panknin twist/trim relation | empirical |
| EL11, EL12 | Endurance from one fraction of maximum power | legacy until mission segments (Phase 1) |

## Project file format (JSON, schema 3)
`{ schema: 3, modelVersion, project{name,version,description,created,modified,notes,tags}, inputs{id: InputRecord},
units{id: displayUnit}, components[], cases[], activeCase, layout{clearance}, analysis{massBasis,npBodyCorrection},
mission{segments,sweep}, propulsion{thrustData,useData}, packaging{body}, planform{enabled,stations[],status,source},
airfoils[{id,name,tc,xc_m,source,polars[]}], structure{distribution,spar,sparMat,webMat,skinMat,skinT,materials[],mounts,linkRatio,status,source},
requirements{manual,notes}, trades{defs[]}, uncertainty{items}, variants[], stability{npSource},
meta{migratedFrom,migratedAt,anglesInRadians:true} }`. Derived results are never saved.

## Migration and backup
`schema.js` migrates v2 → v3 once: every v2 angle (fixed list `V2_ANGLE_IDS`, rates `V2_RATE_IDS`) × π/180, `m` → `m_mtow`.
Detection uses `schema === 3` first, so a v3 file is never re-converted. Before any migrated state can be written, the
original is backed up (native: file copy in `Backups/` before the page loads; browser: separate storage key). If the backup
fails, saving is disabled for the session. Unreadable/unsupported files are backed up, reported, and never silently replaced.

## Verification workflow
`npm run verify` = format check → `tsc` (JSDoc types, strict, core + calc modules) → Node tests → Python tests.
UI files (`charts.js`, `views.js`, `app.js`) are not yet under strict type checking.

## Flight-condition engine (`calc/flight.js`)
`evaluate(v, {V, h, dT, m, gamma, accel, n, xcg, throttle})` returns q, M, Re, CL, CD and its components, drag, P_aero = D·V,
T_req = D + W·sinγ + m·a, full-power thrust available, the **part-throttle** fan point that gives exactly T_req, shaft and
electrical power (P_shaft/(η_m·η_ESC) + avionics/servo/payload loads), excess thrust and power, ROC, γ_max, static margin and
trim at the given CG, and flags (below stall, M ≥ 0.8 outside the model, wave drag, q above q_D, fan-chart extrapolation,
thrust shortfall). Nothing returns NaN: unknown quantities are null with a flag.
`levelFlight(v)` lists every T_avail = D intersection in 5–400 m/s ('max' = upper limit, 'min' = thrust-limited low speed),
ignores those below stall or above the model-validity Mach 0.8, reports several upper limits explicitly, and states
"Sustained level flight is not predicted…" when none is valid. The solver's V_max rule uses the same crossings and limit.
`bestSpeeds(v)` gives the electric best-endurance (minimum electrical power) and best-range (minimum electrical energy per
metre) speeds, including fan-efficiency variation and auxiliary loads.

## Missions (`calc/mission.js`, stored in `state.mission`)
Segments: launch (full power), acceleration (from previous speed; T_req = D(V̄) + m·ΔV/t), climb/descent (t = Δh/rate,
T_req = D ± W·rate/V; descent with T_req ≤ 0 is idle), cruise/dash (time or distance), turn (load factor), loiter, recovery,
reserve (not flown, energy held in reserve). Speeds come from a value, V_tgt, V_turn, V_climb, V_launch, k·V_s, or the electric
best-endurance/best-range speed. E = (P_elec,prop + P_aux)·t per segment; reserve = f_reserve × usable + reserve segments;
margin = E_usable − E_mission − E_reserve. Any unknown input makes mission energy **unknown**, never zero.
Simplifications: one representative condition per segment; no voltage sag, current limit or installation loss yet (Phase 2).

## Propulsion and battery (`propulsion.js`, `battery.js`)
At tip speed u_a: T_chart = ½K_F·ρ·FSA·u_a², P_shaft = ½K_P·ρ·FSA·u_a³ (Schübeler chart), installed thrust
T = k_inst·T_chart with k_inst = k_inlet·k_duct·k_leak·k_fan·k_noz (assumed, low-order thrust factors).
P_elec = P_shaft/(η_m·η_ESC) + P_aux; current from P_elec = V_oc·I − I²R using the physical (smaller) root
I = 2P/(V_oc + √(V_oc² − 4RP)); if V_oc² < 4RP the request is undeliverable (failure with P_max = V_oc²/4R).
V_load = V_oc − I·R; attainable RPM = Kv·V_load·η_Kv. Full throttle is the largest u_a satisfying the motor power
rating, deliverable battery power, current limit (min of ESC and pack; burst ratings for segments ≤ t_burst),
RPM at loaded voltage and the loaded-voltage floor. All tighten with u_a, so the feasible range is [0, u*] and the
constraint violated just above u* is reported as the limiting component. R_pack = N_s·R_cell/N_p + R_wire.
Missions evaluate each segment at the state of charge at its energy midpoint: V_oc falls linearly from
N_s·V_cell,full to N_s·V_cell,end over the usable energy. Energy capacity (usable − mission − reserve ≥ 0) and power
capability (current, voltage floor, thermal duration, thrust at every segment) are separate verdicts.
Simplifications: constant resistance, no temperature or electrochemical dynamics, one condition per segment.
The model context `Model.CTX.thrustData` carries imported thrust data (non-numeric) into the equation rules; the
engine sets it before every solve so charts and rules share it.

## Mass, configurations and packaging (`cg.js`, `packaging.js`)
Each line item: unit mass × quantity, station (x, y, z from the nose datum), shape (box, cylinder, reserved volume),
the axis L runs along, fixed/adjustable with an x travel range and an optional move group, clearance zones
(mount, connector, wiring, cooling, access, removal; all faces or one face with a depth), provenance.
x_cg = Σmx/Σm (likewise y, z), point-mass inertias, mass by subsystem, growth allowance (f_growth × configuration mass,
a design margin), unallocated reserve = MTOW − configuration − growth. Mass basis may be MTOW, the active configuration,
or configuration + growth.
Configurations: every adjustable group at its forward and aft travel limit × lightest/heaviest battery at the bay (or
battery travel) limits × every payload on/off/released state (movable payloads at both ends); capped at 4096 with a
message. Closest CG margin = min(x_env,fwd − x_fwd, x_aft − x_env,aft)/MAC.
Packaging checks (axis-aligned; cylinders use their bounding box): component overlap, intrusion into reserved volumes
(ducts), each clearance zone against every other component, adjustable travel swept for collisions, and the skin check
against the centre-body envelope: stations (x, w, h, z_c) linear in between with super-elliptic sections
|y/a|^p + |(z − z_c)/b|^p ≤ 1 inset by wall + skin clearance. "Fit to layout" places stations at every box end with a
constant section centre, so linear interpolation provably encloses every fitted box. These are envelope checks only —
not proof of assembly, manufacturability, cooling or structural adequacy.

## Stability and trim (`calc/trim.js`)
Sign convention: SM = (x_np − x_cg)/c̄ (> 0 stable); δ > 0 trailing edge down; Cm > 0 nose up;
Cm = Cm₀ − SM·CL + Cm_δ·δ with Cm_δ = −CL_δ(x_e − x_cg)/c̄ about the evaluated CG. Trim δ = (SM·CL − Cm₀)/Cm_δ;
remaining nose-up authority δ_up + δ, nose-down δ_down − δ; "near limit" when less than f_trim_reserve of a travel
remains. Trim drag (low-order): ΔCD = K(CL_δδ)² + 0.9(c_f/c)^1.38(S_flap/S)sin²δ.
Speed × CG map cells are classified in priority order: unknown → outside model validity (M ≥ 0.8) → below stall →
statically unstable → untrimmable → outside the permitted CG range → near elevon limit → below the SM target → OK.
Named conditions (launch, rotation n/a for catapult, low-speed recovery 1.2V_s at 1.2 g, loiter, cruise, dash, descent,
dive recovery at V_D and n_lim, approach 1.3V_s) are evaluated at the forward-most and aft-most loading CGs.
Neutral-point sources: low-order (wing AC, labelled), user value, AVL, XFLR5, other analysis, test-derived; stored as
input records with provenance ([NP] source tag). AVL/XFLR5 imports shift file coordinates to the nose datum, convert AVL
per-degree control derivatives to per radian, and turn Cm_δ about X_ref into the elevon load station
x_e = X_ref − Cm_δ·c_ref/CL_δ (instead of importing a moment about a different point). Low-order estimate rules
(CLα, CL_max, e, x_ac, Panknin Cm₀, elevon τ, CL_δ, x_e) are marked non-exact so better data overrides them and
differences appear as alternative estimates, not as input conflicts.

## Planform and airfoils (`planform.js`, `airfoils.js`, `calc/sections.js`)
- Half-wing stations `{y, xLE, c, z, twist, airfoil, body}` (SI, radians; twist nose-up positive), mirrored about the
  centreline; chord and x_LE linear between stations. The first station is on the centreline.
- Exact panel integrals: S = 2Σ∫c dy, MAC = (2/S)∫c² dy, y_MAC = (2/S)∫c·y dy, x_LE,MAC = (2/S)∫c·x_LE dy, using
  ∫f·g dy = Δy(2f₁g₁ + f₁g₂ + f₂g₁ + 2f₂g₂)/6 for linear f, g. A single panel reproduces rules G2, G6–G8 exactly (tested).
- When `planform.enabled` and the table is valid, `Engine.run` sets aside the plain inputs listed in `Engine.PLAN_IDS`
  (kept in the file, not deleted) and injects b, c_r, c_t, x_apex, θ_w (= root − tip twist), Λ_LE (root-LE to tip-LE
  equivalent), S_ref, S_cb (panels flagged `body`), S_w, MAC, y_MAC, x_LE,MAC and an area-weighted Λ_c/4. Values the
  single-trapezoid rules would also produce carry `supersedes`: the solver lists those rules as comparisons, not conflicts.
  An invalid table falls back to the trapezoid inputs and the page lists the problems.
- Confidence of injected geometry = the planform's own provenance status.
- Polars store the original CSV text unchanged plus Re, Mach, transition, roughness, source, kind and import date.
  Derived per polar: Cl_max and α at Cl_max, Clα (least squares over |α| ≤ 4°), α₀, Cd_min, Cm₀ (Cm at Cl = 0).
- Interpolation: polars nearest in Mach (±0.1 treated as matching), then linear in log(Re); outside the imported Re
  range the nearest polar is used and a warning is shown. Nothing is extrapolated silently.
- "Apply section data" writes Cl_max2D (MAC at V_s), η_a = Clα/2π (MAC at V_tgt), Cm_r/Cm_t (root/tip airfoil), t/c and
  (x/c)_m as `calculated` inputs only after confirmation. For AR < 4 a warning states that the 2-D→3-D relations (L1, L3)
  are high-aspect-ratio corrections; their rules stay capped at "estimated".
- Span loading uses Schrenk's approximation (average of planform and elliptic loading); twist, sweep and centre-body
  effects are not included, and the page says so. Local cl is compared with section Cl_max at the stall-speed Re.

## Structures (`calc/structures.js`) — conceptual, not certification
- L = n·W on the whole planform, no inertia relief. Cases: A (+n_des at V_A), D (+n_des at V_D, governs torsion),
  G (n_neg at V_D; n_neg defaults to −0.4·n_lim through fallback rule ST7b). Limit load = case load factor;
  ultimate = FS_ult × limit (input `FS_ult`, default 1.5; rule ST8 n_ult = FS_ult·n_des).
- Span loading: Schrenk or elliptic. Shear, bending and torque integrated from the tip; cantilever from the centreline.
- Spar: round tube or cap + shear-web (depth = k·(t/c)·c). Bending on the spar only. Deflection EI·δ″ = M.
  Torsion: Bredt–Batho closed skin (A ≈ 0.68(t/c)c², perimeter ≈ 2.04c) plus tube J; twist ∫T/GJ.
- Checks report load case, limit, ultimate, allowable, FS = allowable/limit, MS = allowable/ultimate − 1, assumptions,
  material source, validity and status (pass ≥ 15 % MS, warning 0–15 %, fail < 0, unknown if data missing).
- Serviceability guide limits: tip deflection 5 % / 10 % of semispan (limit load), tip twist 1° / 3° (case D);
  q_D > 10 kPa warning; control reversal from a typical-section estimate (warning at q_D ≥ ½q_R, fail at q_D ≥ q_R).
- Mounts: EDF vertical n·m·g and longitudinal max(T₀, m·a_cat·g); battery n·m·g and m·a_cat·g; allowables are entered.
- Always listed as UNCHECKED: joints, fasteners, adhesive bonds, stress concentrations, skin buckling, panel buckling,
  fatigue, impact damage. Flutter is never cleared; when V_D ≥ 60 m/s, q_D ≥ 2 kPa, M_D ≥ 0.3, stiffness is unknown,
  twist is large, c_f/c ≥ 0.2 or reversal margin is small, the page shows:
  "Dedicated aeroelastic analysis and ground/flight flutter testing required."
- Headline values (M_root_calc, V_root_calc, sigma_spar, MS_struct, delta_tip, theta_tip, q_rev) are engine values
  with confidence capped at "estimated".

## Requirements and verification (`calc/requirements.js`)
- ~38 requirements in 13 categories (Mission … Validation), each with id, name, description, required value,
  predicted value, unit, margin, evaluation condition, status, limiting condition, data confidence, module link, notes.
- pass/warning/fail/unknown; **unknown whenever data or a valid model is missing** — never a pass. A value exactly on the
  requirement passes (tolerance `REQUIREMENT_BOUNDARY_REL`). Constraint-diagram requirements use
  `ConstraintCalc.compute(...).curveAt(key, W/S)` at the design point.
- Safety-critical items are tagged. Overall: fail if any fails; else **unknown if any safety-critical item is unknown**;
  else warning if any warning/unknown; pass only if all pass. Flutter clearance (STR-04), the unchecked structural items
  (STR-05) and the manufacturing review (MFG-02) can only pass on user-recorded evidence (`requirements.manual`).
- The dashboard lists counts, the five most important issues (safety fails, fails, safety unknowns, warnings), the
  recommended next action, configuration and model version. Every page shows its requirements in a strip at the top.

## Trade studies (`calc/trade.js`)
- A point = deep copy of the project + variable adapters → `Engine.run` → `Requirements.evaluate`. The baseline is never
  modified. Adapters: plain inputs (override the equation), wing area at fixed AR/taper, span or AR at fixed area
  (trapezoid inputs or planform stations scaled), battery station, payload mass, static margin (sets x_cg).
- Geometry or drag-polar variation sets aside the single-point drag input D_V (it would pin drag at V_tgt) and holds the
  baseline CD₀; this is noted on every affected point.
- Point status: feasible / infeasible (lists every violated constraint) / unknown (a constrained output missing) /
  invalid (input rejected by validation). Flags: extrapolated (outside `TradeCalc.VALIDITY`), low-fidelity outputs,
  failed safety requirements. Sweep, 2-D map (heat map with symbols and hatching), tornado ranking, Pareto front of
  feasible non-dominated points, CSV export. Definitions are saved in `trades.defs`; results are never saved.

## Uncertainty cases (`calc/uncertainty.js`)
- Low/high bounds from an input record's own `uncertainty` (absolute SI) or from `uncertainty.items` (relative, absolute
  or MAC-fraction; defaults are assumptions). One-at-a-time low/high, then combined pessimistic/optimistic per output.
  Deterministic bounding cases only — no statistical confidence. Measurement, model and estimate uncertainty are listed
  separately from design margins, the structural safety factor and operational reserves.

## Variants and report (`calc/variants.js`, `calc/report.js`)
- A variant stores the design sections (`Variants.DESIGN_KEYS`) and its model version. Loading one first saves the
  working design as an automatic variant; an older variant is upgraded through `Schema.normalize` and the changes are
  shown. Comparison re-solves each variant and lists changed inputs/components/sections, grouped metric differences,
  requirement status changes and each variant's limiting factor.
- The report is a self-contained HTML file. Evidence label from the weakest evidence behind key results (Conceptual,
  Preliminary, CAD-checked, Ground-test-supported, Flight-test-supported); never "validated". It always carries the
  statement that simplified results do not replace CFD, structural and aeroelastic analysis, ground or flight testing.

## Pages
1 Requirements · 2 Geometry · 3 Aerodynamics · 4 Constraint diagram · 5 Propulsion & electrical · 6 Mass & packaging ·
7 CG envelope · 8 Stability & trim · 9 Structures · 10 Mission performance · 11 Trade studies (variants, studies,
uncertainty, high-speed optimiser) · 12 Verification (dashboard, missing inputs, conflicts, checks) · 13 Reports &
export (design report, project JSON, CSV, equation reference).
