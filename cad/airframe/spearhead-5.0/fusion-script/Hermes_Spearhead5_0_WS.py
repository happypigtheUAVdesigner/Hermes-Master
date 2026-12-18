"""
HERMES 1.0 "SPEARHEAD 5.0" - rev T1: full printable model (evolved from C6 XL-Chine rev X1).
Single 12S Schubeler DS-51-DIA HST behind an annular inlet, ogee (ogival) wing, round forebody with a
curvature-continuous neck into the ESC pod, clear polycarbonate nose with a DJI O4 camera, wingtip
navigation lights in clear tip caps, Hermes logo engraved under the forebody, real masses on every part.
Fusion 360 script. Utilities > Scripts and Add-Ins > Hermes_Spearhead5_0_WS > Run (about 5 min; a progress bar shows the stage). Always builds in a NEW document.

WING LOADING (WS rev, 20 Nov 2026): set ws_target (kg/m2) and ws_mode in Modify > Change Parameters of the last
build, then rerun this script (it reads that design's parameters and builds a NEW document).
  ws_mode 0 = shrink/grow the span only (neutral point moves forward when the wing shrinks: check sm_result)
  ws_mode 1 = scale the chords only, span as typed (NP moves aft)
  ws_mode 2 = span + chord together so the neutral point stays where it was (default: same balance, higher W/S)
  Results written back: span, chord_scale, s_ref, ws_result, vs_result (stall at clmax_trim), np_x, sm_result.
  Spearhead 5.0 as built: 4277 g, S 0.1563 m2, W/S 27.4 kg/m2, span 500, chord_scale 1.0.

Axes: X aft from the nose tip, Y starboard, Z up. Units mm (Fusion API works in cm: /10).

What changed from rev X1:
  * Planform: the cranked LE (chine -> LERX -> 64 deg -> 45 deg) is replaced by an OGEE leading edge, a
    cubic Bezier from the strake root (og_x0, og_y0) to the tip (og_xt, span/2). Sweep falls smoothly from
    ~83 deg at the strake to ~47 deg at 3/4 span, then rises to ~60 deg at the tip (the ogee S). The LE has
    continuous curvature everywhere (no crank). Thickness/chord blends 4 % -> 9 % with a C2 smootherstep.
    The wing is ONE loft through ~27 stations (X1 lofted station pairs = slope breaks at every station).
  * Forebody: circular (fb_d) instead of a 106 x 72 rounded rectangle. Sections are super-ellipses
    |y/a|^n + |z/b|^n = 1 drawn as closed splines (the rounded rectangle had curvature jumps at every
    line/arc joint). The nose is r = R (1 - (1 - x/L)^3)^q (curvature-continuous into the parallel body).
    The neck from the battery bay into the ESC pod uses quintic smootherstep blends of a, b and n
    (zero slope AND zero curvature change at both ends): max surface slope 25 deg (X1: 31 deg with a
    crease at the lip). The pod is a 66 x 48 super-ellipse (n 4).
  * Nose A: clear polycarbonate shell (pc_t, vacuum-formed) on a printed lip; DJI O4 camera on the
    centreline behind it; the pitot moves 12 mm below the camera and exits through the PC; O4 air unit,
    antenna, airspeed sensor and receiver on the R0 nose tray; 12S HV BEC on R1.
  * Lights: S_TipLight_R/L clear tip caps (y > y_light) with an LED pocket + wire hole into the wing.
  * Logo: the Hermes logo (arrowhead + HERMES) engraved logo_depth into the underside of B_Forebody_Aft.
  * Thrust-vector paddle, its lugs, servo pod and linkage removed.
  * Masses: every printed part, avionics mockup, servo, EDF, spar and harness lump gets its own physical
    material whose density = target mass / body volume, so Fusion's Inspect > Properties shows the real
    weight of each component and the whole aircraft (and its CG).
"""
import math
import traceback

COMP_NAME = "Hermes_Spearhead5.0"  # PS2 print-split build
MOCK_NAME = "Avionics mockups (not printed)"
EDF_NAME = "EDF DS-51-DIA HST"
LUMP_NAME = "Spars, harness, fasteners (mass items)"
OLD_NAMES = (COMP_NAME, MOCK_NAME, EDF_NAME, LUMP_NAME)
LAYOUT_REV = 3  # pitot_on added 25 Oct 2026 (missing -> default 0)

# name: (default expression, units, comment)
PARAMS = [
    ("layout_rev",    "3",       "",    "parameter layout revision (do not edit)"),
    # --- planform: ogee LE (cubic Bezier) ---
    # --- WING LOADING (edit these) ---
    ("ws_target",     "30",      "",    "TARGET WING LOADING kg/m2 (0 = off, build span/chord_scale as typed). Was 27.4 on Spearhead 5.0"),
    ("ws_mode",       "2",       "",    "how W/S is reached: 0 = resize span only, 1 = resize chord_scale only (span as typed), 2 = span + chord together, neutral point held (static margin kept)"),
    ("np_hold",       "0 mm",    "mm",  "mode 2: neutral point to hold (0 = keep the NP of the last build, np_x)"),
    ("auto_fit",      "1",       "",    "1 = after W/S sizing, move the outboard servo to where it fits and stop the main spar inside the wing; 0 = use s2_x0/s2_y0/spar_half as typed"),
    ("clmax_trim",    "0.6",     "",    "trimmed CLmax used for the stall-speed readout (tailless delta, elevon-limited: 0.55-0.7)"),
    ("span",          "500 mm",  "mm",  "WING SPAN (used as typed when ws_target = 0 or ws_mode = 1)"),
    ("span_min",      "360 mm",  "mm",  "smallest span the W/S sizing may use (below ~400 the outboard elevon and fins get crowded)"),
    ("span_max",      "640 mm",  "mm",  "largest span the W/S sizing may use"),
    ("chord_scale",   "1.0",     "",    "scales every wing chord about the TE (smaller = less area, NP moves aft); used as typed in mode 0"),
    ("chord_min",     "0.70",    "",    "smallest chord_scale the W/S sizing may use (tip chord ~56 mm at 0.70)"),
    ("chord_max",     "1.20",    "",    "largest chord_scale the W/S sizing may use"),
    ("chine_x0",      "6 mm",    "mm",  "most forward wing station (hidden inside the nose)"),
    ("og_x0",         "119.5 mm", "mm", "ogee root: LE station where the strake starts (inside the body side)"),
    ("og_y0",         "52 mm",   "mm",  "ogee root half-span"),
    ("og_xt",         "572.2 mm", "mm", "ogee tip: LE station at the tip"),
    ("og_sw_root",    "82.8 deg", "deg", "LE sweep at the strake root"),
    ("og_sw_tip",     "60.5 deg", "deg", "LE sweep at the tip"),
    ("og_k1",         "0.745",   "",    "root tangent length / chord of the Bezier (longer = more slender strake)"),
    ("og_k2",         "0.27",    "",    "tip tangent length / chord of the Bezier (longer = gentler tip curve)"),
    ("crank_y",       "136 mm",  "mm",  "F2|F3 print split and inboard|outboard elevon split (no LE crank now)"),
    ("wing_te_x",     "650 mm",  "mm",  "straight trailing edge station"),
    ("tc_root",       "0.040",   "",    "t/c inboard (centreline, strake)"),
    ("tc_wing",       "0.090",   "",    "t/c outboard (64A009)"),
    ("tc_y0",         "25 mm",   "mm",  "t/c blend start (half-span)"),
    ("tc_y1",         "125 mm",  "mm",  "t/c blend end (half-span)"),
    # --- forebody / avionics bay ---
    ("fb_d",          "106 mm",  "mm",  "forebody outer diameter (circular)"),
    ("nose_len",      "150 mm",  "mm",  "nose length to the full diameter"),
    ("nose_q",        "0.55",    "",    "nose bluntness: r = R (1 - (1 - x/L)^3)^q"),
    ("neck_xh",       "265 mm",  "mm",  "neck: height starts to fall (C2 blend to the pod at lip_x)"),
    ("neck_xw",       "300 mm",  "mm",  "neck: width starts to fall"),
    ("lip_x",         "380 mm",  "mm",  "annular inlet lip station (= B|C and B|D split)"),
    ("pod_w",         "66 mm",   "mm",  "ESC pod width"),
    ("pod_h",         "48 mm",   "mm",  "ESC pod height"),
    ("pod_n",         "4.0",     "",    "ESC pod super-ellipse exponent (2 = ellipse)"),
    # --- nacelle / EDF ---
    ("body_len",      "667 mm",  "mm",  "nose tip to nozzle exit"),
    ("nac_od",        "114 mm",  "mm",  "nacelle outer diameter"),
    ("lip_id",        "104 mm",  "mm",  "inlet lip inner diameter"),
    ("edf_face_x",    "492 mm",  "mm",  "fan face station"),
    ("edf_od",        "101 mm",  "mm",  "DS-51 flange OD (from mockup)"),
    ("edf_len",       "78 mm",   "mm",  "DS-51 casing length incl. flanges (from mockup)"),
    ("edf_clear", "0.2 mm", "mm", "radial clearance casing to duct (PS2: snug, EDF removable by hand)"),
    ("nozzle_id",     "78 mm",   "mm",  "nozzle exit diameter (~90 % FSA)"),
    ("splitter_t",    "6 mm",    "mm",  "splitter plate / chine slab thickness in front of and inside the inlet"),
    ("tab_slot_t",    "4.8 mm",  "mm",  "EDF mounting-tab slot height in D (tabs 4 mm)"),
    # --- printing / joints ---
    ("wall_t",        "1.6 mm",  "mm",  "printed skin (forebody, lid, pod, wing skins, trays)"),
    ("nac_wall_t",    "1.2 mm",  "mm",  "nacelle/nozzle skins (two skins with a hollow channel)"),
    ("rib_t",         "1.6 mm",  "mm",  "wing ribs / webs"),
    ("de_lap",        "20 mm",   "mm",  "D -> E lap spigot length"),
    ("de_lap_r",      "54.5 mm", "mm",  "D -> E lap spigot outer radius"),
    ("lip_len",       "8 mm",    "mm",  "alignment lip / spigot length"),
    ("lip_clear", "0.15 mm", "mm", "lip / spigot / glue-lap fit clearance per side (PS2: snug)"),
    ("split_ab_x",    "95 mm",   "mm",  "A|B split station (clear PC nose A in front)"),
    ("split_de_x",    "590 mm",  "mm",  "D|E split station (aft of the EDF casing)"),
    ("wing_root_y",   "64 mm",   "mm",  "wing F split from the body (half-span)"),
    ("spar_x",        "420 mm",  "mm",  "8 mm CF main spar station (stubs through the splitter plates)"),
    ("spar_d",        "8 mm",    "mm",  "main spar diameter"),
    ("spar_clear", "0.3 mm", "mm", "spar hole clearance on diameter (PS2: 0.15/side snug)"),
    ("spar_half",     "112 mm",  "mm",  "main spar outer end (half-span)"),
    ("rspar_x",       "576 mm",  "mm",  "rear 6 mm CF spar station"),
    ("rspar_d",       "6 mm",    "mm",  "rear spar diameter"),
    ("rspar_y0",      "52.5 mm", "mm",  "rear spar socket bottom (inside the nacelle boss)"),
    ("rspar_tip",     "50 mm",   "mm",  "rear spar stops this far inboard of the tip"),
    ("sleeve_wall",   "2 mm",    "mm",  "spar sleeve wall across the duct"),
    # --- clear polycarbonate nose + camera ---
    ("pc_t",          "1.0 mm",  "mm",  "vacuum-formed polycarbonate nose thickness"),
    ("nose_lip",      "10 mm",   "mm",  "B lip length into the PC nose"),
    ("nose_lip_t",    "3.0 mm",  "mm",  "B lip wall thickness inside the PC nose (M2 self-tappers)"),
    ("pitot_on",      "0",       "",    "1 = pitot-static tube through the nose, 0 = no pitot (removed 25 Oct 2026)"),
    ("pitot_z",       "-12 mm",  "mm",  "pitot tube axis height (below the camera)"),
    # --- wingtip lights ---
    ("light_len",     "11 mm",   "mm",  "clear tip-light cap length (span)"),
    # --- logo ---
    ("logo_x0",       "176 mm",  "mm",  "logo start station (underside of B_Forebody_Aft)"),
    ("logo_h",        "33 mm",   "mm",  "logo height (spanwise)"),
    ("logo_depth",    "0.6 mm",  "mm",  "engraving depth"),
    # --- wing/body junction ---
    ("junction_r",    "4 mm",    "mm",  "fillet radius at the strake/forebody junction (0 = none)"),
    # --- print splits ---
    ("bed_xy",        "256 mm",  "mm",  "printer bed X = Y"),
    ("bed_z",         "256 mm",  "mm",  "printer max build height"),
    ("bed_margin",    "8 mm",    "mm",  "keep-out at each bed edge (8 -> 240 mm max part length)"),
    ("wing_split_x",  "400 mm",  "mm",  "F1|F2 chordwise split (ahead of the main spar sleeve)"),
    ("wj_plug_len",   "16 mm",   "mm",  "joiner plug length (both wing joints, bonded lap)"),
    ("wj_dowel_d",    "4 mm",    "mm",  "carbon dowel diameter across the wing joints"),
    ("wj_dowel_len",  "24 mm",   "mm",  "carbon dowel length"),
    ("fb_split_x",    "168 mm",  "mm",  "forebody print split (ahead of the battery cradle)"),
    ("fb_sleeve_len", "12 mm",   "mm",  "forebody sleeve length into the front piece"),
    ("fb_sleeve_t",   "3 mm",    "mm",  "forebody sleeve wall"),
    ("insert_d",      "4 mm",    "mm",  "M3 heat-set insert hole diameter (check your inserts)"),
    ("insert_len",    "5 mm",    "mm",  "M3 heat-set insert hole depth"),
    ("screw_clear_d", "3.4 mm",  "mm",  "M3 clearance hole"),
    ("screw_head_d",  "6.2 mm",  "mm",  "M3 button-head counterbore diameter"),
    # --- elevons (4) ---
    ("elevon_c",      "42 mm",   "mm",  "elevon chord (hinge axis = wing_te_x - elevon_c)"),
    ("e1_y0",         "68 mm",   "mm",  "inboard elevon inboard edge"),
    ("e2_tip_gap",    "12 mm",   "mm",  "outboard elevon outer edge, inboard of the tip"),
    ("e_crank_gap",   "4 mm",    "mm",  "elevon edges stop this far from the F2|F3 joint"),
    ("hinge_gap",     "1 mm",    "mm",  "elevon side gap"),
    ("s1_x0",         "527 mm",  "mm",  "inboard elevon servo front (tab) station"),
    ("s1_y0",         "76 mm",   "mm",  "inboard elevon servo inboard face"),
    ("s2_x0",         "527 mm",  "mm",  "outboard elevon servo front (tab) station"),
    ("s2_y0",         "160 mm",  "mm",  "outboard elevon servo inboard face"),
    ("servo_len",     "30.3 mm", "mm",  "servo length over the tabs (KST X08H Plus)"),
    ("servo_body",    "23.6 mm", "mm",  "servo body length"),
    ("servo_t",       "8.1 mm",  "mm",  "servo thickness"),
    ("servo_h",       "16.8 mm", "mm",  "servo height (along the shaft)"),
    ("servo_shaft",   "6 mm",    "mm",  "shaft centre from the aft end of the body"),
    ("arm_len",       "14 mm",   "mm",  "elevon servo shaft -> arm pivot (arm points down)"),
    ("arm_hub_r",     "4.2 mm",  "mm",  "printed arm hub radius"),
    ("arm_tip_r",     "3.2 mm",  "mm",  "printed arm / horn eye radius"),
    ("arm_y0",        "1.2 mm",  "mm",  "arm inboard face, outboard of the servo shaft face"),
    ("arm_y1",        "5 mm",    "mm",  "arm outboard face, outboard of the servo shaft face"),
    ("tongue_t",      "2.6 mm",  "mm",  "arm tip / horn tongue thickness (inside the forks)"),
    ("tongue_u",      "8.8 mm",  "mm",  "arm is full thickness up to this distance from the shaft"),
    ("stock_hub_d",   "6 mm",    "mm",  "stock KST arm hub diameter (measure yours)"),
    ("stock_w",       "3.6 mm",  "mm",  "stock arm width at its trimmed end"),
    ("stock_len",     "8.5 mm",  "mm",  "stock arm length, shaft centre -> trimmed end"),
    ("stock_t",       "1.8 mm",  "mm",  "stock arm thickness"),
    ("screw_d",       "2.3 mm",  "mm",  "horn screw clearance hole in the printed arm"),
    ("pivot_d",       "2.1 mm",  "mm",  "M2 pivot hole in the fork prongs (snug)"),
    ("tongue_hole",   "2.25 mm", "mm",  "M2 pivot hole in the arm / horn tongue (free running)"),
    ("rod_w",         "4 mm",    "mm",  "pushrod width"),
    ("rod_h",         "4.5 mm",  "mm",  "pushrod height"),
    ("fork_r",        "3.4 mm",  "mm",  "fork eye radius"),
    ("prong_t",       "1.6 mm",  "mm",  "fork prong thickness"),
    ("fork_clear", "0.3 mm", "mm", "side clearance tongue <-> prong (PS2: running, pivots)"),
    ("fork_root",     "6 mm",    "mm",  "fork slot depth from the pivot"),
    ("horn_x0",       "2.2 mm",  "mm",  "horn base front, aft of the hinge axis"),
    ("horn_x1",       "14 mm",   "mm",  "horn base rear, aft of the hinge axis"),
    ("horn_top",      "0.8 mm",  "mm",  "top of the horn base inside the elevon (z, from the hinge axis)"),
    ("hinge_r",       "3 mm",    "mm",  "elevon bull-nose / wing knuckle radius"),
    ("hinge_clear",   "0.4 mm",  "mm",  "radial clearance nose <-> cove, knuckle <-> notch"),
    ("pin_d",         "1.5 mm",  "mm",  "hinge pin (steel wire or CF rod)"),
    ("pin_clear", "0.3 mm", "mm", "radial clearance on the hinge pin (PS2: running)"),
    ("knuckle_len",   "8 mm",    "mm",  "wing knuckle length (span)"),
    ("knuckle_clear", "0.4 mm",  "mm",  "end clearance at each knuckle"),
    ("web_h",         "2.2 mm",  "mm",  "half height of the web joining a knuckle to the wing"),
    ("elevon_max",    "25 deg",  "deg", "elevon throw each way (joint limit + clearance design)"),
    # --- fins (on F3) ---
    ("fin_y",         "150 mm",  "mm",  "fin root station (half-span)"),
    ("fin_x0",        "486 mm",  "mm",  "fin root LE station"),
    ("fin_root_c",    "112 mm",  "mm",  "fin root chord"),
    ("fin_tip_c",     "46 mm",   "mm",  "fin tip chord"),
    ("fin_h",         "70 mm",   "mm",  "fin height"),
    ("fin_sweep",     "48 deg",  "deg", "fin LE sweep"),
    ("fin_cant",      "18 deg",  "deg", "fin cant outboard from vertical"),
    ("fin_tc",        "0.07",    "",    "fin section t/c (64A series)"),
    ("fin_tab_t", "4.0 mm", "mm", "fin root tab thickness (PS2: thicker)"),
    ("fin_tab_d", "9 mm", "mm", "fin root tab depth into the wing (PS2: deeper)"),
    ("notch_d",       "0 mm",    "mm",  "LE notch depth (0 = none; the ogee has no crank vortex to anchor)"),
    ("notch_w",       "3 mm",    "mm",  "LE notch width"),
    # --- lid ---
    ("hatch_x0",      "100 mm",  "mm",  "lid front edge"),
    ("hatch_x1",      "336 mm",  "mm",  "lid rear edge"),
    ("hatch_z",       "22 mm",   "mm",  "lid parting plane height"),
    ("hatch_gap", "0.2 mm", "mm", "gap at the lid front/rear edges (PS2: snug)"),
    ("hook_len",      "0 mm",    "mm",  "front hook under B's skin (0 = none; the front M3 screws hold the lid)"),
    ("mag_y",         "20 mm",   "mm",  "lid screw offset from centreline"),
    ("mag_block",     "12 mm",   "mm",  "lid screw block length (front and rear of the hatch)"),
    ("mag_h",         "8 mm",    "mm",  "lid screw block height in B"),
    ("lid_pad_h",     "4 mm",    "mm",  "lid rear pad height"),
    ("lid_boss_d",    "9 mm",    "mm",  "lid screw boss diameter"),
    ("lid_split_x",   "212 mm",  "mm",  "lid split: PETG GPS window in front, CF-PLA behind"),
    ("lid_splice",    "12 mm",   "mm",  "lid splice lap length into the aft half"),
    # --- slide joint forebody <-> chines ---
    ("tg_x0",         "300 mm",  "mm",  "front end of the chine tongue"),
    ("tg_d",          "7 mm",    "mm",  "tongue depth inboard of wing_root_y"),
    ("tg_h_root",     "5 mm",    "mm",  "tongue height at the chine root face"),
    ("tg_h_tip",      "7 mm",    "mm",  "tongue height at its inboard tip (dovetail)"),
    ("tg_clear", "0.15 mm", "mm", "tongue / groove clearance per side (PS2: snug)"),
    ("lock_x",        "360 mm",  "mm",  "vertical M3 lock screw station"),
    ("lock_d",        "3.3 mm",  "mm",  "lock screw hole diameter"),
    # --- blow-in doors ---
    ("door_x0",       "424 mm",  "mm",  "door front (hinge) station"),
    ("door_len",      "40 mm",   "mm",  "door length"),
    ("door_half",     "11 deg",  "deg", "door half-width (azimuth)"),
    ("door_step",     "2 mm",    "mm",  "outward-stop rebate overlap (sides + aft)"),
    ("door_gap",      "0.4 mm",  "mm",  "door edge gap"),
    ("door_max",      "28 deg",  "deg", "door opening angle (joint limit)"),
    # --- trays ---
    ("tray_clear", "0.2 mm", "mm", "tray to inner skin clearance (PS2: snug, removable by hand)"),
    # --- component masses (g) -> physical materials in Fusion ---
    ("m_cam",         "3.1",     "",    "DJI O4 camera module, g"),
    ("m_vtx",         "5.1",     "",    "DJI O4 air unit transmission module, g"),
    ("m_ant",         "0.75",    "",    "O4 antenna, g"),
    ("m_airspeed",    "4.1",     "",    "MS4525DO airspeed sensor module, g (Holybro spec)"),
    ("m_pitot",       "5",       "",    "pitot-static tube 4 mm, g"),
    ("m_rx",          "4.6",     "",    "RadioMaster RP3 V2 receiver, g"),
    ("m_fc",          "42.4",    "",    "Pixhawk 6C Mini Model A (current), g (Holybro spec)"),
    ("m_gps",         "32",      "",    "Holybro M10 GPS, g"),
    ("m_bec",         "5",       "",    "Matek BEC12S-PRO 12S HV BEC (camera/VTX/lights rail), g"),
    ("m_pack",        "506",     "",    "each 6S 3300 pack, g"),
    ("m_pm",          "25",      "",    "200 A power module, g"),
    ("m_esc",         "287",     "",    "YGE 205 HVT ESC, g"),
    ("m_servo",       "9.5",     "",    "each KST X08H Plus servo, g"),
    ("m_light",       "3",       "",    "each wingtip LED board + lead, g"),
    ("m_edf",         "640",     "",    "DS-51-DIA HST + DSM4341 (12S), g"),
    ("m_harness_power",  "70", "",   "2 x 6S series link + PM leads + AS150 8 AWG, g (estimate)"),
    ("m_harness_motor",  "30", "",   "motor leads 3 x 10 AWG, g (estimate)"),
    ("m_harness_signal", "24", "",   "servo/camera/light/airspeed leads + tubing, g (estimate)"),
    # --- balance ---
    ("np_x",          "422.2 mm", "mm", "RESULT (recomputed every build): neutral point, VLM + body correction"),
    ("mac",           "427.3 mm",  "mm",  "RESULT: mean aerodynamic chord (whole planform incl. body)"),
    ("s_ref",         "0.1563",  "",    "RESULT: reference area m2 (whole planform incl. body)"),
    ("span_result",   "500 mm",  "mm",  "RESULT: span actually built"),
    ("ws_result",     "27.4",    "",    "RESULT: wing loading kg/m2 of this build"),
    ("sm_result",     "8.8",       "",    "RESULT: static margin % MAC of this build (before ballast)"),
    ("vs_result",     "27.0",    "",    "RESULT: 1 g stall speed m/s at clmax_trim, sea level ISA"),
    ("mass_est",      "4289",    "",    "RESULT: all-up mass g of this build (feeds the ws_target sizing on the next run)"),
    ("sm_target",     "9",       "",    "static margin target, % MAC"),
    ("infill",        "0.15",    "",    "slicer infill fraction inside solid regions"),
    ("glass_gsm",     "175",     "",    "fibreglass + epoxy areal mass, g/m2"),
]
OBSOLETE = ()

# NACA 64A010 ordinates (x %c, y %c). Sections are scaled to the local t/c.
NACA64A010 = [
    (0, 0), (0.5, .804), (0.75, .969), (1.25, 1.225), (2.5, 1.688), (5, 2.327),
    (7.5, 2.805), (10, 3.199), (15, 3.813), (20, 4.272), (25, 4.606), (30, 4.837),
    (35, 4.968), (40, 5.002), (45, 4.937), (50, 4.781), (55, 4.541), (60, 4.231),
    (65, 3.861), (70, 3.415), (75, 2.927), (80, 2.405), (85, 1.827), (90, 1.245),
    (95, .678), (100, .021),
]

# DS-51 mockup STL (mm, relative to the casing front face)
EDF_SPINNER = 12.0
EDF_TAIL = 172.5
EDF_TAB_R = 61.5
EDF_TAB_X = (9.0, 69.0)
EDF_STL = "DS51_EDF_aircraft_axes.stl"

NOSE_XS = (0.25, 0.8, 1.8, 3.2, 5.0, 7.5, 10.5, 14.0, 18.5, 24.0, 30.0, 38.0, 48.0, 60.0, 75.0, 92.0, 112.0, 132.0)
NSEC = 64              # points per forebody section spline
POD_LEN = 94.0         # constant pod section from the lip to lip + POD_LEN
POD_END = (98.0, 46.0, 38.0, 2.6)   # (dx, w, h, n) last pod station (fairs into the spinner)
POD_CAV = 95.0   # PS2: was 93 (ESC needs 84 mm + clearance)

# Avionics (name, x0, x1, y0, y1, z0, z1, mass parameter, shape). 6S packs sit in the MID position.
AVIONICS = [
    ("Camera DJI O4", 7.0, 23.5, -6.7, 6.7, -3.2, 9.2, "m_cam", "box"),
    ("Airspeed MS4525DO", 46, 71, -7.5, 7.5, -20.0, -8.0, "m_airspeed", "box"),
    ("VTX DJI O4 air unit", 48, 78, -15, 15, -5.0, 1.0, "m_vtx", "box"),
    ("VTX antenna O4", 79, 81, 22, 26, -20, 20, "m_ant", "box"),
    ("Receiver RP3 V2", 50, 72, 20, 31, -20, -16, "m_rx", "box"),
    ("FC Pixhawk 6C Mini", 106, 160.3, -19.5, 19.5, -19.5, -2.0, "m_fc", "box"),
    ("GPS Holybro M10", 113, 163, -25, 25, 10.4, 24.8, "m_gps", "disc"),
    ("HV BEC 12S to 12V", 120, 148, 27, 43, -19.5, -11.5, "m_bec", "box"),
    ("LiPo 6S 3300 port", 181, 319, -43.5, -1.5, -23.5, 19.5, "m_pack", "box"),
    ("LiPo 6S 3300 stbd", 181, 319, 1.5, 43.5, -23.5, 19.5, "m_pack", "box"),
    ("Power module 200A", 333, 347, -12.5, 12.5, -13, 12, "m_pm", "box"),
    ("ESC YGE 205 HVT", 388.4, 472.4, -28, 28, -15.5, 15.5, "m_esc", "box"),
]
PACK_ALT = ("LiPo 4S 5000 (8S option)", 154, 30, 46)   # name, length, width (on edge), height

# keel rails moulded in B's floor, stops (x0, x1) each with one M3 insert
RAIL_X = (100.0, 300.0)
RAIL_Y = (4.2, 7.2)
RAIL_H = 7.0           # rail height above the inner floor (RAIL_TOP is computed from the round floor)
KEEL_W = 4.0
STOPS = ((126, 134), (196, 204), (276, 284))
# rack decks: name, x0, x1, plate z0, plate z1
TRAYS = (("R1_Avionics_Deck", 104.0, 166.0, -22.0, -19.5),
         ("R2_Battery_Cradle", 170.0, 350.0, -25.5, -23.5))
FEET = {"R1_Avionics_Deck": (110, 150), "R2_Battery_Cradle": (186, 240, 300, 344)}
BAT = dict(x0=172.0, x1=328.0, wall=2.0, div=2.0, side=1.6)   # cradle inner length 156

# Hermes logo (vectorised from hermes_logo_black.jpg): glyphs = [outer loop, hole loops...], height 1.0
LOGO = [[[[0.0012, 0.0], [0.0942, 0.1872], [0.5205, 1.0], [0.5217, 0.2162]]], [[[1.0954, 0.0024], [0.5749, 0.2162], [0.5761, 1.0], [1.0628, 0.0713]]], [[[2.9505, 0.314], [2.9106, 0.3152], [2.8394, 0.4493], [2.6316, 0.4493], [2.6304, 0.3152], [2.5906, 0.314], [2.5894, 0.6461], [2.8466, 0.6473], [2.8853, 0.6449], [2.936, 0.628], [2.9517, 0.6099], [2.9589, 0.593], [2.9614, 0.5254], [2.9565, 0.4988], [2.9444, 0.4795], [2.9287, 0.4662], [2.8792, 0.4505]], [[2.872, 0.4867], [2.6316, 0.4855], [2.6304, 0.6099], [2.8659, 0.6111], [2.9046, 0.6014], [2.913, 0.593], [2.9203, 0.5737], [2.9179, 0.5109], [2.9094, 0.4976]]], [[[3.7065, 0.314], [3.6667, 0.3152], [3.6655, 0.6087], [3.465, 0.3357], [3.4275, 0.337], [3.2258, 0.6087], [3.2246, 0.3152], [3.1848, 0.314], [3.1836, 0.6461], [3.2464, 0.6461], [3.4396, 0.3829], [3.4481, 0.3768], [3.6449, 0.6461], [3.7065, 0.6473]]], [[[4.7403, 0.3068], [4.5423, 0.3092], [4.5012, 0.3188], [4.4758, 0.3345], [4.4565, 0.3732], [4.4517, 0.4215], [4.4553, 0.4251], [4.4891, 0.4251], [4.4952, 0.4191], [4.4952, 0.3901], [4.5048, 0.3635], [4.5254, 0.3478], [4.5495, 0.343], [4.779, 0.3454], [4.8007, 0.3527], [4.814, 0.3635], [4.8213, 0.3998], [4.8188, 0.4384], [4.8116, 0.4529], [4.7862, 0.4638], [4.5495, 0.4686], [4.5109, 0.4734], [4.4722, 0.4903], [4.4565, 0.5181], [4.4517, 0.5592], [4.4589, 0.6075], [4.4771, 0.6329], [4.5109, 0.6473], [4.5423, 0.6522], [4.7403, 0.6546], [4.8007, 0.6473], [4.8249, 0.6377], [4.8406, 0.622], [4.8527, 0.5882], [4.8539, 0.5483], [4.8152, 0.5483], [4.8068, 0.5978], [4.7983, 0.6087], [4.7669, 0.6184], [4.5495, 0.6184], [4.5205, 0.6135], [4.506, 0.6063], [4.4952, 0.5857], [4.4952, 0.5326], [4.506, 0.5169], [4.5229, 0.5097], [4.5592, 0.5048], [4.7886, 0.5], [4.8225, 0.4928], [4.8502, 0.4722], [4.8575, 0.4577], [4.8623, 0.4191], [4.8599, 0.3756], [4.8502, 0.3466], [4.837, 0.3309], [4.8152, 0.3188], [4.7886, 0.3116]]], [[[2.3877, 0.314], [2.0556, 0.3152], [2.0568, 0.6473], [2.3841, 0.6461], [2.3829, 0.6135], [2.1002, 0.6135], [2.0966, 0.6099], [2.0966, 0.5036], [2.1002, 0.5], [2.372, 0.4988], [2.372, 0.4698], [2.3684, 0.4662], [2.0978, 0.4662], [2.0966, 0.3514], [2.1002, 0.3478], [2.3877, 0.3478]]], [[[4.2669, 0.314], [3.9348, 0.3152], [3.936, 0.6473], [4.2609, 0.6461], [4.2597, 0.6135], [3.9758, 0.6123], [3.9771, 0.5], [4.2488, 0.4988], [4.2488, 0.4698], [4.2452, 0.4662], [3.9795, 0.4686], [3.9758, 0.465], [3.9758, 0.349], [4.2669, 0.3478]]], [[[1.8273, 0.314], [1.7899, 0.3152], [1.7899, 0.4626], [1.7862, 0.4686], [1.4819, 0.4662], [1.4831, 0.3176], [1.4795, 0.314], [1.4432, 0.314], [1.442, 0.6461], [1.4795, 0.6473], [1.4831, 0.6437], [1.4843, 0.5], [1.7862, 0.5], [1.7899, 0.506], [1.7874, 0.6437], [1.7911, 0.6473], [1.8273, 0.6473]]]]


# ---------------- pure geometry (no Fusion dependency) ----------------
def yt10(f):
    """64A010 half thickness (%c) at chord fraction f (0..1)."""
    xc = 100 * min(max(f, 0.0), 1.0)
    for (x0, y0), (x1, y1) in zip(NACA64A010, NACA64A010[1:]):
        if x0 <= xc <= x1:
            return y0 + (y1 - y0) * (xc - x0) / (x1 - x0)
    return 0.0


def smoother(s):
    """Quintic smootherstep 0 -> 1: zero slope AND zero curvature at both ends (a C2 blend)."""
    s = min(max(s, 0.0), 1.0)
    return s * s * s * (s * (6 * s - 15) + 10)


# ---- forebody: super-ellipse sections ----
def fb_params(p, x):
    """(a, b, n): outer half-width, half-height and super-ellipse exponent at station x."""
    R = p["fb_d"] / 2
    L = p["nose_len"]
    if x < L:
        f = (1 - (1 - max(x, 0.0) / L) ** 3) ** p["nose_q"]
        return R * f, R * f, 2.0
    pa, pb, pn = p["pod_w"] / 2, p["pod_h"] / 2, p["pod_n"]
    lx = p["lip_x"]
    sh = smoother((x - p["neck_xh"]) / (lx - p["neck_xh"]))
    sw = smoother((x - p["neck_xw"]) / (lx - p["neck_xw"]))
    a, b, n = R + (pa - R) * sw, R + (pb - R) * sh, 2.0 + (pn - 2.0) * sh
    if x > lx + POD_LEN:
        dx, w, h, nn = POD_END
        s = smoother((x - lx - POD_LEN) / (dx - POD_LEN))
        a, b, n = pa + (w / 2 - pa) * s, pb + (h / 2 - pb) * s, pn + (nn - pn) * s
    return a, b, n


def se_pts(a, b, n, N=NSEC):
    """Super-ellipse |y/a|^n + |z/b|^n = 1: N points from +y, counter-clockwise in (y, z)."""
    out = []
    e = 2.0 / n
    for i in range(N):
        th = 2 * math.pi * i / N
        c, s = math.cos(th), math.sin(th)
        out.append((a * math.copysign(abs(c) ** e, c), b * math.copysign(abs(s) ** e, s)))
    return out


def offset_loop(pts, d):
    """Every point of a closed CCW loop moved inward by d along its normal (exact for a circle)."""
    if abs(d) < 1e-9:
        return list(pts)
    N = len(pts)
    out = []
    for i in range(N):
        y0, z0 = pts[i - 1]
        y1, z1 = pts[(i + 1) % N]
        L = math.hypot(y1 - y0, z1 - z0) or 1.0
        out.append((pts[i][0] - d * (z1 - z0) / L, pts[i][1] + d * (y1 - y0) / L))
    return out


def section_loop(p, x, d=0.0, N=NSEC):
    a, b, n = fb_params(p, x)
    if abs(d) < 1e-9:
        return se_pts(a, b, n, N)
    return offset_loop(se_pts(a, b, n, N * 4), d)[::4]


def loop_gap(loop, y, z):
    """Signed distance (> 0 inside) from (y, z) to a closed polygon loop."""
    inside = False
    dmin = 1e9
    N = len(loop)
    for i in range(N):
        y0, z0 = loop[i]
        y1, z1 = loop[(i + 1) % N]
        if (z0 > z) != (z1 > z):
            if y0 + (z - z0) * (y1 - y0) / (z1 - z0) > y:
                inside = not inside
        dy, dz = y1 - y0, z1 - z0
        L2 = dy * dy + dz * dz or 1e-12
        t = max(0.0, min(1.0, ((y - y0) * dy + (z - z0) * dz) / L2))
        dmin = min(dmin, math.hypot(y - y0 - t * dy, z - z0 - t * dz))
    return dmin if inside else -dmin


def loop_halfwidth_at_z(loop, z):
    best = 0.0
    N = len(loop)
    for i in range(N):
        y0, z0 = loop[i]
        y1, z1 = loop[(i + 1) % N]
        if (z0 - z) * (z1 - z) <= 0 and z0 != z1:
            best = max(best, abs(y0 + (z - z0) * (y1 - y0) / (z1 - z0)))
    return best


def loop_area(loop):
    return abs(sum(loop[i - 1][0] * loop[i][1] - loop[i][0] * loop[i - 1][1] for i in range(len(loop)))) / 2


def body_x_at(p, y):
    """First station where the forebody half-width reaches y (nose region)."""
    if y >= p["fb_d"] / 2:
        return 1e9
    lo, hi = 0.0, p["nose_len"]
    for _ in range(40):
        m = (lo + hi) / 2
        if fb_params(p, m)[0] < y:
            lo = m
        else:
            hi = m
    return hi


def forebody_xs(p):
    """Loft stations of the forebody + pod (dense in the nose and through the neck)."""
    lx = p["lip_x"]
    xs = list(NOSE_XS) + [p["nose_len"], 180.0, 215.0, 245.0]
    x0n = min(p["neck_xh"], p["neck_xw"])
    n = max(8, int((lx - x0n) / 10))
    xs += [x0n + (lx - x0n) * i / n for i in range(n + 1)]
    xs += [lx + d for d in (6.0, 30.0, 60.0, POD_LEN, (POD_LEN + POD_END[0]) / 2, POD_END[0])]
    return sorted(set(round(x, 3) for x in xs if x > 0))


# ---- planform: ogee LE ----
def ogee_ctrl(p):
    s = p["span"] / 2
    a0, at = math.radians(p["og_sw_root"]), math.radians(p["og_sw_tip"])
    P0, P3 = (p["og_x0"], p["og_y0"]), (p["og_xt"], s)
    L = math.hypot(P3[0] - P0[0], P3[1] - P0[1])
    P1 = (P0[0] + p["og_k1"] * L * math.sin(a0), P0[1] + p["og_k1"] * L * math.cos(a0))
    P2 = (P3[0] - p["og_k2"] * L * math.sin(at), P3[1] - p["og_k2"] * L * math.cos(at))
    return P0, P1, P2, P3


def _bez(P, t):
    u = 1 - t
    return tuple(u ** 3 * P[0][i] + 3 * u * u * t * P[1][i] + 3 * u * t * t * P[2][i] + t ** 3 * P[3][i] for i in (0, 1))


_LE_CACHE = {}


def _le_table(p):
    P = ogee_ctrl(p)
    key = tuple(round(v, 6) for q in P for v in q)
    tb = _LE_CACHE.get(key)
    if tb is None:
        tb = [_bez(P, i / 2000.0) for i in range(2001)]
        if len(_LE_CACHE) > 64:
            _LE_CACHE.clear()
        _LE_CACHE[key] = tb
    return P, tb


def le_x(p, y):
    """LE station at half-span y (incl. the wing-loading chord scale chord_k, blended in from the strake root)."""
    x0 = le_x0(p, y)
    k = p.get("chord_k", 1.0)
    if abs(k - 1.0) < 1e-9:
        return x0
    kb = 1.0 + (k - 1.0) * smoother((y - p["og_y0"]) / 40.0)
    return p["wing_te_x"] - kb * (p["wing_te_x"] - x0)


def le_x0(p, y):
    """LE station at half-span y: ogee outboard of og_y0; inboard it runs on hidden inside the forebody."""
    P, tb = _le_table(p)
    y0 = P[0][1]
    if y <= y0:
        xl = P[0][0] - (y0 - y) * math.tan(math.radians(p["og_sw_root"]))
        return max(xl, body_x_at(p, y) + 12.0, p["chine_x0"])
    y = min(y, P[3][1])
    lo, hi = 0, len(tb) - 1
    while hi - lo > 1:
        m = (lo + hi) // 2
        if tb[m][1] < y:
            lo = m
        else:
            hi = m
    (xa, ya), (xb, yb) = tb[lo], tb[hi]
    return xa + (xb - xa) * (y - ya) / (yb - ya) if yb > ya else xb


def le_sweep(p, y, h=0.25):
    return math.degrees(math.atan2(le_x(p, y + h) - le_x(p, y - h), 2 * h))


def tc_at(p, y):
    return p["tc_root"] + (p["tc_wing"] - p["tc_root"]) * smoother((y - p["tc_y0"]) / (p["tc_y1"] - p["tc_y0"]))


def wing_station_ys(p, y_from=0.0, y_to=None):
    """Loft stations: a few inboard (hidden in the body), cosine-clustered along the ogee."""
    s = p["span"] / 2 if y_to is None else y_to
    y0 = p["og_y0"]
    ys = [0.0, 20.0, 34.0, y0 - 4.0, y0]
    n = 22
    for i in range(1, n + 1):
        u = 0.5 - 0.5 * math.cos(math.pi * i / n)
        ys.append(y0 + (p["span"] / 2 - y0) * u)
    ys = sorted(set(round(v, 3) for v in ys))
    out = [y for y in ys if y_from + 1e-6 < y < s - 1e-6]
    return [y_from] + out + [s]


def wing_stations(p):
    """[(y, le, chord, T)] loft stations."""
    return [(y,) + wing_sec(p, y) for y in wing_station_ys(p)]


def wing_sec(p, y):
    le = le_x(p, y)
    c = p["wing_te_x"] - le
    return le, c, c * tc_at(p, y)


def wing_le_at(p, y):
    return le_x(p, y)


def airfoil_loop(le, c, T, y, npts=None):
    up = [(le + c * xc / 100, y, T * yc / 10.0) for xc, yc in reversed(NACA64A010)]
    lo = [(le + c * xc / 100, y, -T * yc / 10.0) for xc, yc in NACA64A010[1:]]
    return up + lo


def wing_half_thickness(p, x, y):
    le, c, T = wing_sec(p, y)
    if not (le <= x <= le + c):
        return 0.0
    return T * yt10((x - le) / c) / 10.0


def wing_inner_loop(le, c, T, y, t, npts=36):
    """Cavity loop: outer surface offset t in z, trimmed where it closes up (returns None if closed)."""
    fr = [i / 400 for i in range(401)]
    ok = [f for f in fr if T * yt10(f) / 10.0 - t >= 0.8]
    if len(ok) < 4:
        return None
    fa, fb = ok[0], ok[-1]
    fs = [fa + (fb - fa) * (1 - math.cos(math.pi * i / (npts - 1))) / 2 for i in range(npts)]
    up = [(le + c * f, y, T * yt10(f) / 10.0 - t) for f in fs]
    lo = [(le + c * f, y, -(T * yt10(f) / 10.0 - t)) for f in reversed(fs[1:-1])]
    return up + lo


def outline_x(p, y):
    """Planform outline (forebody or wing, whichever is further forward) at half-span y."""
    return min(body_x_at(p, y), le_x(p, y))


def planform_numbers(p, n=500):
    """(S_ref m2, MAC mm, half-area) of the whole planform incl. the body, TE at wing_te_x."""
    s = p["span"] / 2
    A = A2 = 0.0
    for i in range(n):
        y = (i + 0.5) * s / n
        c = p["wing_te_x"] - outline_x(p, y)
        A += c * s / n
        A2 += c * c * s / n
    return 2 * A / 1e6, A2 / A, A


def logo_loops(p):
    """Logo glyph loops in (x, y) on the underside, read from below with the nose to the left:
    logo u -> +x, logo v -> -y (centred). Returns [[outer, hole, ...], ...]."""
    H = p["logo_h"]
    out = []
    for g in LOGO:
        out.append([[(p["logo_x0"] + u * H, -(v - 0.5) * H) for u, v in loop] for loop in g])
    return out


def logo_len(p):
    return max(u for g in LOGO for loop in g for u, v in loop) * p["logo_h"]


NP_OFFSET = 2.85      # mm: (fine VLM 100x14 + X1 body correction) - (in-script VLM 48x8) on the default T1 planform
DMDS = 5800.0         # g per m2 of reference area (printed wing + glass), from the X1/T1 builds


def vlm_np_py(xle, xte, s, ny=48, nx=8):
    """Pure-Python flat-plate horseshoe VLM (symmetric). Returns (x_np, CL_alpha per rad)."""
    yb = [s * j / ny for j in range(ny + 1)]
    pan = []
    for j in range(ny):
        ya, yb2 = yb[j], yb[j + 1]
        ym = (ya + yb2) / 2
        la, lb, lm = xle(ya), xle(yb2), xle(ym)
        ta, tb, tm = xte(ya), xte(yb2), xte(ym)
        for i in range(nx):
            f = i / nx
            pan.append((la + (ta - la) * (f + 0.25 / nx), ya, lb + (tb - lb) * (f + 0.25 / nx), yb2,
                        lm + (tm - lm) * (f + 0.75 / nx), ym, lm + (tm - lm) * (f + 0.25 / nx), yb2 - ya,
                        ((ta - la) + (tb - lb)) / 2 * (yb2 - ya) / nx))
    F = 1e6

    def seg(x1, y1, x2, y2, xp, yp):
        r1x, r1y, r2x, r2y = xp - x1, yp - y1, xp - x2, yp - y2
        cz = r1x * r2y - r1y * r2x
        cc = cz * cz
        if cc < 1e-10:
            return 0.0
        n1, n2 = math.hypot(r1x, r1y), math.hypot(r2x, r2y)
        return cz / cc * ((x2 - x1) * (r1x / n1 - r2x / n2) + (y2 - y1) * (r1y / n1 - r2y / n2)) / (4 * math.pi)

    N = len(pan)
    A = []
    for P in pan:
        xp, yp = P[4], P[5]
        A.append([seg(F, ya, xa, ya, xp, yp) + seg(xa, ya, xb, yb_, xp, yp) + seg(xb, yb_, F, yb_, xp, yp) +
                  seg(F, -yb_, xb, -yb_, xp, yp) + seg(xb, -yb_, xa, -ya, xp, yp) + seg(xa, -ya, F, -ya, xp, yp)
                  for xa, ya, xb, yb_ in ((Q[0], Q[1], Q[2], Q[3]) for Q in pan)])
    b = [-1.0] * N
    for c in range(N):
        piv = max(range(c, N), key=lambda r: abs(A[r][c]))
        A[c], A[piv] = A[piv], A[c]
        b[c], b[piv] = b[piv], b[c]
        rc, inv = A[c], 1.0 / A[c][c]
        for r in range(c + 1, N):
            fct = A[r][c] * inv
            if fct != 0.0:
                rr = A[r]
                for q in range(c, N):
                    rr[q] -= fct * rc[q]
                b[r] -= fct * b[c]
    G = [0.0] * N
    for r in range(N - 1, -1, -1):
        G[r] = (b[r] - sum(A[r][q] * G[q] for q in range(r + 1, N))) / A[r][r]
    L = [G[k] * pan[k][7] for k in range(N)]
    S = sum(P[8] for P in pan)
    return sum(L[k] * pan[k][6] for k in range(N)) / sum(L), abs(2 * sum(L) / S)


def derive(p):
    """Span-relative stations (elevon end, tip-light cap)."""
    s = p["span"] / 2
    p["chord_k"] = p.get("chord_scale", 1.0)
    p["e2_y1"] = s - p["e2_tip_gap"]
    p["y_light"] = s - p["light_len"]
    return p


def _np_of(p):
    return vlm_np_py(lambda y: outline_x(p, y), lambda y: p["wing_te_x"], p["span"] / 2)[0] + NP_OFFSET


def _span_for_area(p, S_need):
    lo, hi = p["span_min"], p["span_max"]
    for _ in range(40):
        p["span"] = (lo + hi) / 2
        if planform_numbers(derive(p))[0] < S_need:
            lo = p["span"]
        else:
            hi = p["span"]
    p["span"] = round((lo + hi) / 2, 1)
    derive(p)


def _chord_for_area(p, S_need):
    lo, hi = p["chord_min"], p["chord_max"]
    for _ in range(40):
        p["chord_scale"] = (lo + hi) / 2
        if planform_numbers(derive(p))[0] < S_need:
            lo = p["chord_scale"]
        else:
            hi = p["chord_scale"]
    p["chord_scale"] = round((lo + hi) / 2, 4)
    derive(p)


def size_planform(p, with_np=True):
    """Size the wing for the wing-loading target, then S_ref, MAC and the neutral point of this planform.
    W/S = M / S.  Mass model for the sizing: M(S) = mass_est + DMDS * (S - s_ref of the last build)
    (every m2 of wing removed takes DMDS g of printed wing + glass with it), so
        S_need = (mass_est - DMDS * s_ref_last) / (1000 * ws_target - DMDS).
    ws_mode 0: span is bisected for S_need (NP moves FORWARD as span shrinks -> static margin falls).
    ws_mode 1: chord_scale is bisected for S_need at the typed span (NP moves AFT -> margin rises).
    ws_mode 2: outer bisection on chord_scale, inner bisection on span for S_need, until the VLM neutral
               point equals np_hold (or the last build's np_x) -> same balance, higher W/S."""
    note = "span %.0f mm, chord_scale %.3f as typed" % (p["span"], p.get("chord_scale", 1.0))
    if p.get("ws_target", 0.0) > 0.1:
        ws, M0, S0 = p["ws_target"], p["mass_est"], p["s_ref"]
        S_need = (M0 - DMDS * S0) / (1000.0 * ws - DMDS)
        mode = int(round(p.get("ws_mode", 0)))
        lim = []
        if mode == 1:
            _chord_for_area(p, S_need)
            if min(abs(p["chord_scale"] - p["chord_min"]), abs(p["chord_scale"] - p["chord_max"])) < 0.002:
                lim.append("chord_scale")
        elif mode == 2:
            np_t = p["np_hold"] if p.get("np_hold", 0.0) > 1.0 else p["np_x"]
            lo, hi = p["chord_min"], p["chord_max"]
            for _ in range(14):
                p["chord_scale"] = (lo + hi) / 2
                _span_for_area(p, S_need)
                if _np_of(p) > np_t:
                    lo = p["chord_scale"]      # NP too far aft -> keep more chord
                else:
                    hi = p["chord_scale"]
            p["chord_scale"] = round((lo + hi) / 2, 4)
            _span_for_area(p, S_need)
            if min(abs(p["chord_scale"] - p["chord_min"]), abs(p["chord_scale"] - p["chord_max"])) < 0.002:
                lim.append("chord_scale")
            note_np = ", NP held at %.1f" % np_t
        else:
            _span_for_area(p, S_need)
        if min(abs(p["span"] - p["span_min"]), abs(p["span"] - p["span_max"])) < 1 and mode != 1:
            lim.append("span")
        note = "W/S target %.1f kg/m2, mode %d (mass est %.0f g) -> S %.4f m2 -> span %.1f mm, chord_scale %.3f%s%s" % (
            ws, mode, M0, S_need, p["span"], p["chord_scale"], note_np if mode == 2 else "",
            (" (LIMITED by %s: W/S target not reached, widen the limits)" % "/".join(lim)) if lim else "")
    derive(p)
    S, mac, _ = planform_numbers(p)
    p["s_ref"], p["mac"], p["span_result"] = round(S, 5), round(mac, 2), p["span"]
    if with_np:
        p["np_x"] = round(_np_of(p), 2)
    return note


def auto_fit(p):
    """Keep the internals inside a resized wing. Returns log lines.
    Main spar: ends where the wing at spar_x still covers spar + clearance + skin + 0.5 mm.
    Outboard (H2) servo: grid search (x, y) for a pocket under the upper skin with >= 0.5 mm room and the horn
    plane inside the elevon; nearest to the typed position wins. If none fits, reports the tc_wing that would."""
    out = []
    wy = p["wing_root_y"]
    need = p["spar_d"] / 2 + p["spar_clear"] / 2 + p["wall_t"] + 0.5
    y_end, y = wy, wy
    while y <= p["spar_half"] + 1e-6:
        if wing_half_thickness(p, p["spar_x"], y) < need:
            break
        y_end = y
        y += 1.0
    if y_end < p["spar_half"] - 0.5:
        out.append("auto_fit: main spar end %.0f -> %.0f mm (wing too thin / LE aft of spar_x beyond that)" % (p["spar_half"], y_end))
        p["spar_half"] = y_end
        if y_end < wy + 25:
            out.append("TIGHT: main spar only %.0f mm into the wing; move spar_x aft" % (y_end - wy))

    def search(pp):
        wht = lambda x_, y_: wing_half_thickness(pp, x_, y_)
        yk, g = pp["crank_y"], pp["e_crank_gap"]
        xh = pp["wing_te_x"] - pp["elevon_c"]
        best, cands = None, []
        y0 = yk + g
        while y0 <= pp["e2_y1"] - pp["servo_h"] - 8:
            x0 = 440.0
            while x0 <= xh - pp["servo_len"] - 6:
                sg = servo_geom(pp, x0, y0, wht)
                room = sg["top_room"] - sg["zt"]
                lg = link_geom(pp, sg, xh, 0.0, pp["arm_len"], pp["elevon_max"])
                if yk + g + 3 < lg["yc"] < pp["e2_y1"] - 3 and lg["rod_len"] >= 25:
                    if best is None or room > best[0]:
                        best = (room, x0, y0)
                    if room >= 0.5:
                        cands.append((math.hypot(x0 - pp["s2_x0"], y0 - pp["s2_y0"]), room, x0, y0))
                x0 += 2.0
            y0 += 1.0
        return (min(cands)[1:] if cands else None), best

    wht0 = lambda x_, y_: wing_half_thickness(p, x_, y_)
    sg0 = servo_geom(p, p["s2_x0"], p["s2_y0"], wht0)
    lg0 = link_geom(p, sg0, p["wing_te_x"] - p["elevon_c"], 0.0, p["arm_len"], p["elevon_max"])
    if sg0["top_room"] - sg0["zt"] >= 0.5 and p["crank_y"] + p["e_crank_gap"] + 3 < lg0["yc"] < p["e2_y1"] - 3:
        out.append("auto_fit: outboard servo fits as typed (%.1f mm room)" % (sg0["top_room"] - sg0["zt"]))
        return out
    fit, best = search(p)
    if fit:
        room, x0, y0 = fit
        out.append("auto_fit: outboard servo moved x %.0f -> %.0f, y %.0f -> %.0f (%.1f mm room under the skin)"
                   % (p["s2_x0"], x0, p["s2_y0"], y0, room))
        p["s2_x0"], p["s2_y0"] = x0, y0
        return out
    if best:
        p["s2_x0"], p["s2_y0"] = best[1], best[2]
    tc = p["tc_wing"]
    for k in range(1, 9):
        q = dict(p)
        q["tc_wing"] = round(tc + 0.005 * k, 3)
        if search(q)[0]:
            out.append("TIGHT: outboard servo cannot fit at tc_wing %.3f (best %.1f mm room). It fits at tc_wing %.3f, "
                       "or lower ws_target." % (tc, best[0] if best else -99, q["tc_wing"]))
            return out
    out.append("TIGHT: outboard servo cannot fit even at tc_wing %.3f: lower ws_target or use a slimmer servo." % (tc + 0.04))
    return out


def avionics_pts(item, x):
    name, x0, x1, y0, y1, z0, z1, m, shape = item
    if not (x0 <= x <= x1):
        return None
    if shape == "disc":
        rr_, xc = (x1 - x0) / 2, (x0 + x1) / 2
        hw = math.sqrt(max(rr_ * rr_ - (x - xc) ** 2, 0.0))
        y0, y1 = -hw, hw
    return [(y0, z0), (y0, z1), (y1, z0), (y1, z1)]


def _nac(p):
    L, nr = p["body_len"], p["nac_od"] / 2
    lr, er = p["lip_id"] / 2, p["nozzle_id"] / 2
    fr = p["edf_od"] / 2 + p["edf_clear"]
    f0, f1 = p["edf_face_x"] - 3, p["edf_face_x"] + p["edf_len"] + 5
    return L, nr, lr, er, fr, f0, f1, p["lip_x"]


def nacelle_profile(p):
    L, nr, lr, er, fr, f0, f1, lx = _nac(p)
    return [(lx, (lr + nr) / 2), (lx + 2, lr), (f0, fr), (f1, fr), (L, er),
            (L, er + 2), (L - 60, nr), (lx + 12, nr), (lx + 4, nr - 1.5)]


def nacelle_outer_solid(p):
    L, nr, lr, er, fr, f0, f1, lx = _nac(p)
    return [(lx, 0), (lx, (lr + nr) / 2), (lx + 4, nr - 1.5), (lx + 12, nr), (L - 60, nr), (L, er + 2), (L, 0)]


def duct_void(p):
    L, nr, lr, er, fr, f0, f1, lx = _nac(p)
    return [(lx, 0), (lx, lr), (lx + 2, lr), (f0, fr), (f1, fr), (L, er), (L + 5, er), (L + 5, 0)]


def capture_tube(p):
    """(x, r) of the inlet capture tube ahead of the lip: wing/chine material inside it is cut to the
    splitter-plane slab (splitter-plane rule: nothing thick ahead of the lip inside the lip radius)."""
    lx, lr = p["lip_x"], p["lip_id"] / 2
    x0 = min(p["neck_xh"], p["neck_xw"]) - 10
    return [(x0, 0), (x0, lr), (lx + 1, lr), (lx + 1, 0)]


def _interp(chain, x):
    for (x0, r0), (x1, r1) in zip(chain, chain[1:]):
        if x0 <= x <= x1:
            return r0 + (r1 - r0) * (x - x0) / (x1 - x0) if x1 > x0 else r1
    return chain[0][1] if x < chain[0][0] else chain[-1][1]


def nac_rin(p, x):
    L, nr, lr, er, fr, f0, f1, lx = _nac(p)
    return _interp([(lx + 2, lr), (f0, fr), (f1, fr), (L, er)], x)


def nac_rout(p, x):
    L, nr, lr, er, fr, f0, f1, lx = _nac(p)
    return _interp([(lx + 4, nr - 1.5), (lx + 12, nr), (L - 60, nr), (L, er + 2)], x)


def nacelle_channel(p):
    """(x, r) polygon of the hollow inside the nacelle wall (nac_wall_t skins each side)."""
    L = p["body_len"]
    t, gap = p["nac_wall_t"], 2 * p["nac_wall_t"] + 0.8
    x0 = p["lip_x"] + 14
    x1 = x = x0
    while x < L:
        if nac_rout(p, x) - nac_rin(p, x) >= gap:
            x1 = x
        else:
            break
        x += 0.5
    _, _, _, _, _, f0, f1, _ = _nac(p)
    xs = sorted(set([x0, x1] + [b for b in (f0, f1, L - 60) if x0 < b < x1]))
    top = [(x, nac_rout(p, x) - t) for x in xs]
    bot = [(x, nac_rin(p, x) + t) for x in reversed(xs)]
    return top + bot


def lap_spigot(p):
    xe, Lj, rs = p["split_de_x"], p["de_lap"], p["de_lap_r"]
    xs = [xe - 1 + i * (Lj + 1) / 8 for i in range(9)]
    return [(x, nac_rin(p, x)) for x in xs] + [(xe + Lj, rs), (xe - 1, rs)]


def lap_socket(p):
    xe, Lj, rs, c = p["split_de_x"], p["de_lap"], p["de_lap_r"], p["lip_clear"]
    return [(xe - 1, 0), (xe + Lj + c, 0), (xe + Lj + c, rs + c), (xe - 1, rs + c)]


def sector_yz(a0_deg, a1_deg, r0, r1, n=8):
    """(y, z) polygon of an annular sector; angle from +z towards +y."""
    pts = []
    for i in range(n + 1):
        a = math.radians(a0_deg + (a1_deg - a0_deg) * i / n)
        pts.append((r1 * math.sin(a), r1 * math.cos(a)))
    for i in range(n, -1, -1):
        a = math.radians(a0_deg + (a1_deg - a0_deg) * i / n)
        pts.append((r0 * math.sin(a), r0 * math.cos(a)))
    return pts


def diag_xy(xa, ya, xb, yb, w):
    dx, dy = xb - xa, yb - ya
    L = math.hypot(dx, dy)
    nx, ny = -dy / L * w / 2, dx / L * w / 2
    return [(xa + nx, ya + ny), (xb + nx, yb + ny), (xb - nx, yb - ny), (xa - nx, ya - ny)]


def tongue_poly(p, side, clear=0.0, root_over=1.0):
    """(y, z) dovetail outline, side +1 starboard / -1 port. clear > 0 gives the groove."""
    wy, d = p["wing_root_y"], p["tg_d"]
    hr, ht = p["tg_h_root"] / 2, p["tg_h_tip"] / 2
    yr = wy + root_over
    hr_ext = hr + (hr - ht) * root_over / d
    yt = wy - d - clear
    pts = [(yr, -(hr_ext + clear)), (yr, hr_ext + clear), (yt, ht + clear), (yt, -(ht + clear))]
    return [(side * y, z) for y, z in pts]


# ---- elevons / servos / linkage ----
def elevons(p):
    """[(name, y0, y1, servo_x0, servo_y0, host)] starboard side."""
    yk, g = p["crank_y"], p["e_crank_gap"]
    return [("H1", p["e1_y0"], yk - g, p["s1_x0"], p["s1_y0"], "F2"),
            ("H2", yk + g, p["e2_y1"], p["s2_x0"], p["s2_y0"], "F3")]


def servo_geom(p, x0, y0, wht):
    """Servo box, pocket, frame, arm and cover numbers (mm). wht(x, y) = wing half thickness."""
    L, B = p["servo_len"], p["servo_body"]
    t, hgt, w = p["servo_t"], p["servo_h"], p["wall_t"]
    xb0 = x0 + (L - B) / 2
    xs = xb0 + B - p["servo_shaft"]
    ys = y0 + hgt
    zl = max(-wht(x, y) + w + 0.4 for x in (x0 - 3, x0 + L / 2, x0 + L + 3) for y in (y0 - 2, y0 + hgt / 2, ys + 6))
    zt = zl + t + 0.4
    top_room = min(wht(x, y) - w for x in (x0, x0 + L / 2, x0 + L) for y in (y0, y0 + hgt / 2, ys + 6))
    return dict(x0=x0, x1=x0 + L, xb0=xb0, xb1=xb0 + B, xs=xs, y0=y0, y1=y0 + hgt, ys=ys,
                zl=zl, zt=zt, top_room=top_room,
                pocket=(x0 - 0.3, x0 + L + 0.3, y0 - 0.3, ys + 6.0),
                open_=(x0 - 3.8, x0 + L + 3.8, y0 - 2.8, ys + 8.0),
                frame=(x0 - 4.3, x0 + L + 4.3, y0 - 3.3, ys + 8.5))


def circle_pts(cx, cz, r, n=40, a0=0.0, a1=2 * math.pi):
    full = a1 - a0 >= 2 * math.pi - 1e-9
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cz + r * math.sin(a0 + (a1 - a0) * i / n))
            for i in range(n + (0 if full else 1))]


def hull(pts):
    pts = sorted(set((round(a, 5), round(b, 5)) for a, b in pts))
    if len(pts) < 3:
        return pts

    def cr(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for q in pts:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(pts):
        while len(up) >= 2 and cr(up[-2], up[-1], q) <= 0:
            up.pop()
        up.append(q)
    return lo[:-1] + up[:-1]


def rot(pts, cx, cz, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return [(cx + (x - cx) * c - (z - cz) * s, cz + (x - cx) * s + (z - cz) * c) for x, z in pts]


def link_geom(p, sg, xh, zh, La, dmax, e_wht=0.0):
    """Hinge (xh, zh) + linkage numbers. Arm points down from the servo shaft, horn hole straight below
    the hinge at the arm-pivot height -> near-parallelogram. e_wht = max half thickness at the hinge."""
    zm = sg["zl"] + p["servo_t"] / 2
    xs, ys = sg["xs"], sg["ys"]
    za = zm - La
    yc = ys + p["arm_y1"] - p["tongue_t"] / 2
    e = e_wht * math.sin(math.radians(dmax + 3)) + 0.3
    gap = p["tongue_t"] + 2 * p["fork_clear"]
    return dict(xh=xh, zh=zh, zm=zm, xs=xs, ys=ys, La=La, za=za, Lh=zh - za, yc=yc, e=e, gap=gap,
                fork_w=gap + 2 * p["prong_t"], arm_hole=(xs, za), horn_hole=(xh, za), rod_len=xh - xs)


def solve_arm(lg, delta_deg):
    hx, hz = rot([lg["horn_hole"]], lg["xh"], lg["zh"], delta_deg)[0]
    L = lg["rod_len"]
    best = None
    th = -70.0
    while th <= 70.0:
        ax, az = rot([lg["arm_hole"]], lg["xs"], lg["zm"], th)[0]
        err = abs(math.hypot(hx - ax, hz - az) - L)
        if best is None or err < best[0]:
            best = (err, th)
        th += 0.01
    return best[1]


def arm_outline(p, lg):
    return hull(circle_pts(lg["xs"], lg["zm"], p["arm_hub_r"], 48) + circle_pts(lg["xs"], lg["za"], p["arm_tip_r"], 48))


def stock_recess(p, lg, clear=0.1):
    xs, zm = lg["xs"], lg["zm"]
    return hull(circle_pts(xs, zm, p["stock_hub_d"] / 2 + clear, 40) +
                circle_pts(xs, zm - (p["stock_len"] - p["stock_w"] / 2), p["stock_w"] / 2 + clear, 32))


def fork_outline(p, hole, toward):
    hx, hz = hole
    xe = hx + toward * (p["fork_root"] + 2.5)
    return hull(circle_pts(hx, hz, p["fork_r"], 48) + [(xe, hz - p["rod_h"] / 2), (xe, hz + p["rod_h"] / 2)])


def horn_outline(p, lg, zlo):
    """Horn plate in x-z: buried base + web down to the eye. zlo = lower surface z at the horn."""
    xh, za = lg["xh"], lg["za"]
    x0, x1, zt = xh + p["horn_x0"], xh + p["horn_x1"], lg["zh"] + p["horn_top"]
    web = hull(circle_pts(xh, za, p["arm_tip_r"], 48) + [(x1, zlo + 0.8), (x0, zlo + 0.8)])
    base = [(x0, zlo), (x1, zlo), (x1, zt), (x0, zt)]
    return web, base


def horn_slot(p, lg):
    xh = lg["xh"]
    return (xh + p["horn_x0"] - 0.05, xh + p["horn_x1"] + 0.05, lg["yc"] - p["tongue_t"] / 2 - 0.05,
            lg["yc"] + p["tongue_t"] / 2 + 0.05, lg["zh"] + p["horn_top"] + 0.05)


def knuckle_ranges(p, y0, y1, yc):
    """[(ya, yb, kind)] along one elevon: 'W' wing knuckle, 'E' elevon. Knuckles at both ends and in the
    middle, never within 7 mm of the linkage plane yc."""
    kl, half = p["knuckle_len"], p["knuckle_len"] / 2
    ya, yb = y0 - p["hinge_gap"], y1 + p["hinge_gap"]
    n = max(2, int((y1 - y0) // 32) + 1)
    cand = [y0 + 7 + (y1 - y0 - 14) * i / (n - 1) for i in range(n)]
    ks = []
    for k in cand:
        if abs(k - yc) < 7 + half:
            k = yc - 7 - half if k < yc else yc + 7 + half
        if y0 + half + 2 <= k <= y1 - half - 2 and all(abs(k - q) > kl + 6 for q in ks):
            ks.append(k)
    ks.sort()
    out, y = [], ya
    for k in ks:
        out.append((y, k - half, "E"))
        out.append((k - half, k + half, "W"))
        y = k + half
    out.append((y, yb, "E"))
    return out


# ---- fins ----
def fin_sections(p):
    """Fin root/tip sections in the fin's own frame (x along chord, z_local up the span, y_local = thickness):
    [(z_local, le_x, chord)]. Root starts fin_tab_d below the wing surface datum (z_local = 0)."""
    x0, cr, ct, h = p["fin_x0"], p["fin_root_c"], p["fin_tip_c"], p["fin_h"]
    tle = x0 + h * math.tan(math.radians(p["fin_sweep"]))
    return [(-14.0, x0 - 14.0 * math.tan(math.radians(p["fin_sweep"])), cr + 14.0 * (cr - ct) / h), (h, tle, ct)]


def fin_root_z(p):
    """Wing upper-surface height at the fin root (max over the root chord) = fin frame datum."""
    y = p["fin_y"]
    return max(wing_half_thickness(p, p["fin_x0"] + p["fin_root_c"] * f, y) for f in (0.1, 0.3, 0.5, 0.7, 0.9))


def fin_area(p):
    return (p["fin_root_c"] + p["fin_tip_c"]) / 2 * p["fin_h"]


def check(p):
    msgs = []
    nr, fr = p["nac_od"] / 2, p["edf_od"] / 2 + p["edf_clear"]
    t, wy = p["wall_t"], p["wing_root_y"]
    if fr > nr - 2:
        msgs.append("Duct wall < 2 mm around the EDF: raise nac_od.")
    if p["edf_face_x"] + EDF_TAIL > p["body_len"]:
        msgs.append("EDF tail cone sticks out of the nozzle.")
    if p["lip_x"] + POD_END[0] > p["edf_face_x"] - EDF_SPINNER:
        msgs.append("Centre-body overlaps the spinner.")
    if p["split_de_x"] < p["edf_face_x"] + p["edf_len"]:
        msgs.append("D|E split cuts the EDF casing.")
    if EDF_TAB_R > wy - 1:
        msgs.append("EDF tabs reach into F.")
    worst = []
    for it in AVIONICS:
        g, gx = 1e9, None
        if it[0].startswith("ESC"):
            continue
        x = it[1]
        while x <= it[2] + 1e-6:
            pts = avionics_pts(it, x)
            if pts:
                lp = section_loop(p, x, p["pc_t"] if x < p["split_ab_x"] else t)
                for y, z in pts:
                    gg = loop_gap(lp, y, z)
                    if gg < g:
                        g, gx = gg, x
            x += 2.0
        worst.append((it[0], g, gx))
    esc = [a for a in AVIONICS if a[0].startswith("ESC")][0]
    g = min(loop_gap(section_loop(p, xq, t), y, z) for xq in (esc[1], esc[2]) for y, z in avionics_pts(esc, esc[1]))
    worst.append((esc[0], g, esc[1]))
    msgs.append("Min gap part->inner skin: " + ", ".join("%s %.1f" % (n.split()[0] + n.split()[-1][:4], g) for n, g, _ in worst))
    for n, g, x in worst:
        if g < 1.0:
            msgs.append("TIGHT: %s %.1f mm at x=%.0f" % (n, g, x))
    # 8S option packs (on edge, 30 wide x 46 tall) in the same cradle
    g8 = min(loop_gap(section_loop(p, xq, t), y, z) for xq in range(int(BAT["x0"]), int(BAT["x1"]) + 1, 4)
             for y in (31.5, -31.5) for z in (-23.5, 22.5))
    msgs.append("8S option (2 x 4S 5000 on edge): min gap %.1f mm, length %d in a %d mm cradle."
                % (g8, PACK_ALT[1], BAT["x1"] - BAT["x0"]))
    # duct area at the pod
    lr = p["lip_id"] / 2
    a_pod = loop_area(section_loop(p, p["lip_x"] + 30))
    a_open = math.pi * lr * lr - a_pod - 2 * (lr - p["pod_w"] / 2) * p["splitter_t"]
    msgs.append("Duct open area at the pod %.1f cm2 (DS-51 FSA ~51)." % (a_open / 100))
    # lid opening vs packs
    open_w = 2 * (loop_halfwidth_at_z(section_loop(p, 250, t), p["hatch_z"]) - (t + p["lip_clear"]))
    msgs.append("Lid opening at the packs %.0f mm wide (packs 87)." % open_w)
    # neck: max surface slope (gradient) and smoothness
    mx = 0.0
    xq = min(p["neck_xh"], p["neck_xw"])
    while xq < p["lip_x"]:
        a1, b1, _ = fb_params(p, xq)
        a2, b2, _ = fb_params(p, xq + 0.2)
        mx = max(mx, abs(a2 - a1) / 0.2, abs(b2 - b1) / 0.2)
        xq += 0.2
    msgs.append("Neck forebody -> pod: max surface slope %.1f deg, curvature-continuous (C2) at both ends." % math.degrees(math.atan(mx)))
    sw = [le_sweep(p, y) for y in range(int(p["og_y0"]) + 3, int(p["span"] / 2) - 1, 2)]
    msgs.append("Ogee LE sweep %.0f -> %.0f (min) -> %.0f deg at the tip." % (sw[0], min(sw), sw[-1]))
    # tongue inside the chine
    for x in (p["tg_x0"], p["tg_x0"] + 30, p["lip_x"] - 5):
        th_root = wing_half_thickness(p, x, wy)
        th_tip = wing_half_thickness(p, x, wy - p["tg_d"])
        if th_root - p["tg_h_root"] / 2 - p["tg_clear"] < 1.6 or th_tip - p["tg_h_tip"] / 2 - p["tg_clear"] < 1.6:
            msgs.append("Tongue skin < 1.6 mm at x=%.0f (chine half-thickness %.1f / %.1f)" % (x, th_root, th_tip))
    # spars inside the wing
    for xs_, d_, y0_, y1_, nm in ((p["spar_x"], p["spar_d"], wy, p["spar_half"], "main"),
                                  (p["rspar_x"], p["rspar_d"], wy, p["span"] / 2 - p["rspar_tip"], "rear")):
        tmin = min(wing_half_thickness(p, xs_, y) for y in (y0_, (y0_ + y1_) / 2, y1_))
        need = d_ / 2 + p["spar_clear"] / 2 + t
        msgs.append("%s spar: min half-thickness %.1f mm (needs %.1f)%s" % (nm, tmin, need, "" if tmin >= need else "  TIGHT"))
    wht = lambda x_, y_: wing_half_thickness(p, x_, y_)
    for nm, y0, y1, sx, sy, host in elevons(p):
        sg = servo_geom(p, sx, sy, wht)
        xh = p["wing_te_x"] - p["elevon_c"]
        lg = link_geom(p, sg, xh, 0.0, p["arm_len"], p["elevon_max"])
        up, dn = solve_arm(lg, p["elevon_max"]), solve_arm(lg, -p["elevon_max"])
        msgs.append("%s: y %.0f-%.0f, servo %.1f mm free above, rod %.1f, servo %+.1f/%+.1f deg for +-%.0f."
                    % (nm, y0, y1, sg["top_room"] - sg["zt"], lg["rod_len"], up, dn, p["elevon_max"]))
        if sg["top_room"] - sg["zt"] < 0.3:
            msgs.append("TIGHT: %s servo does not fit under the upper skin." % nm)
        if not (y0 + 3 < lg["yc"] < y1 - 3):
            msgs.append("TIGHT: %s horn plane y %.1f outside the elevon." % (nm, lg["yc"]))
    msgs.append("Fins: %.0f cm2 each." % (fin_area(p) / 100))
    return msgs


# ---------------- Fusion joints ----------------
def build_joints(adsk, design, comp, top_occs, mechs, doors, subs, step):
    """mechs: [(tag, host, moving, arm, rod, horn, lg, pin_hole, lim)] with lg from link_geom;
    doors: [(name, host, axis_x, axis_z, bore_d, lim_deg)]. Revolute axes come from the real bores."""
    MOVING = ("H1_", "H2_", "K", "L1_", "L2_", "M1_", "M2_", "N_")
    for o_ in top_occs:
        try:
            o_.isGrounded = True
        except Exception:
            pass
    grounded, gerr = 0, ""
    for name, sub in subs.items():
        if name.startswith(MOVING):
            continue
        try:
            sub.createForAssemblyContext(top_occs[0]).isGrounded = True
            grounded += 1
        except Exception as ex:
            gerr = str(ex).strip().splitlines()[-1]
    step("   grounded %d airframe parts %s" % (grounded, ("(" + gerr + ")") if gerr else ""))
    JD, KP = adsk.fusion.JointDirections, adsk.fusion.JointKeyPointTypes
    JG = adsk.fusion.JointGeometry
    ABJ = comp.asBuiltJoints
    CYL = adsk.core.SurfaceTypes.CylinderSurfaceType

    def bore(sub, d_mm, x_mm, z_mm):
        best = None
        for b in sub.component.bRepBodies:
            for f in b.faces:
                g = f.geometry
                if g.surfaceType != CYL:
                    continue
                if abs(abs(g.axis.y) - 1.0) > 1e-4:
                    continue
                err = abs(g.radius * 20 - d_mm) + abs(g.origin.x * 10 - x_mm) + abs(g.origin.z * 10 - z_mm)
                if best is None or err < best[0]:
                    best = (err, f)
        if best is None or best[0] > 0.3:
            raise RuntimeError("no %.2f mm bore at x %.1f z %.1f in %s (best err %s)"
                               % (d_mm, x_mm, z_mm, sub.component.name, None if best is None else round(best[0], 3)))
        return best[1].createForAssemblyContext(sub)

    def joint(o1, o2, face, kind, name, lim=None):
        ai = ABJ.createInput(o1, o2, JG.createByNonPlanarFace(face, KP.MiddleKeyPoint))
        if kind == "rev":
            ai.setAsRevoluteJointMotion(JD.ZAxisJointDirection)
        else:
            ai.setAsRigidJointMotion()
        j = ABJ.add(ai)
        j.name = name
        if lim is not None:
            lo, hi = lim if isinstance(lim, tuple) else (-lim, lim)
            rl = j.jointMotion.rotationLimits
            rl.isMinimumValueEnabled = True; rl.minimumValue = math.radians(lo)
            rl.isMaximumValueEnabled = True; rl.maximumValue = math.radians(hi)
            rl.isRestValueEnabled = True; rl.restValue = 0.0
        return j

    out = []
    for tag, host, mov, arm, rod, horn, lg, pin_hole, lim, pivot_d, tongue_hole, screw_d in mechs:
        try:
            F_o, H_o, K_o, L_o, M_o = subs[host], subs[mov], subs[arm], subs[rod], subs[horn]
            xs, zm, za, xh, zh = lg["xs"], lg["zm"], lg["za"], lg["xh"], lg["zh"]
            jH = joint(H_o, F_o, bore(H_o, pin_hole, xh, zh), "rev", "Hinge " + tag, lim)
            joint(M_o, H_o, bore(M_o, tongue_hole, xh, za), "rigid", "Horn glued " + tag)
            jK = joint(K_o, F_o, bore(K_o, screw_d, xs, zm), "rev", "Servo arm " + tag, 70)
            joint(L_o, K_o, bore(L_o, pivot_d, xs, za), "rev", "Rod-arm " + tag)
            note = "closed 4-bar"
            try:
                joint(L_o, M_o, bore(L_o, pivot_d, xh, za), "rev", "Rod-horn " + tag)
            except Exception as ex:
                note = "rod-horn refused (%s)" % str(ex).strip().splitlines()[-1]
            got = None
            try:
                jH.jointMotion.rotationValue = math.radians(12)
                adsk.doEvents()
                got = math.degrees(jK.jointMotion.rotationValue)
                jH.jointMotion.rotationValue = 0.0
                adsk.doEvents()
            except Exception as ex:
                note += "; drive test failed (%s)" % str(ex).strip().splitlines()[-1]
            if got is not None and got > 180:
                got -= 360
            exp = abs(solve_arm(lg, 12.0))
            if got is None or abs(abs(got) - exp) > 2.0:
                note += "; arm does NOT follow"
            out.append("%s %s, 12 deg -> arm %s (exp %.1f)" % (tag, note, "?" if got is None else "%.1f" % abs(got), exp))
        except Exception as ex:
            out.append("%s FAILED (%s)" % (tag, str(ex).strip().splitlines()[-1]))
            step("   joint %s failed: %s" % (tag, traceback.format_exc()))
    for name, host, ax_x, ax_z, bd, lim in doors:
        try:
            joint(subs[name], subs[host], bore(subs[name], bd, ax_x, ax_z), "rev", "Door " + name, lim)
            out.append("%s revolute" % name)
        except Exception as ex:
            out.append("%s FAILED (%s)" % (name, str(ex).strip().splitlines()[-1]))
    return "Joints: " + "; ".join(out)


# ---------------- Fusion build ----------------
def run(context):
    import os
    import adsk.core, adsk.fusion
    app = adsk.core.Application.get()
    ui = app.userInterface
    here = os.path.dirname(os.path.realpath(__file__))
    log = open(os.path.join(here, "build_log.txt"), "w")
    import time as _time
    t_start = _time.time()

    # progress bar: the build takes ~5 min and Fusion looks frozen without it -- do not force-quit
    prog = [None, 0]
    try:
        pd_ = ui.createProgressDialog()
        pd_.isCancelButtonShown = False
        pd_.show("Hermes_Spearhead5.0 - building (about 5 min, please wait)", "%p%  starting", 0, 36, 0)
        prog[0] = pd_
    except Exception:
        pass

    def step(msg):
        log.write("[%5.0fs] %s\n" % (_time.time() - t_start, msg)); log.flush()
        if prog[0] is not None:
            try:
                head_ = msg.strip().split(" ", 1)[0]
                if head_[:1].isdigit() and head_.rstrip("ab.").isdigit():
                    prog[1] = min(prog[1] + 1, 36)
                    prog[0].progressValue = prog[1]
                prog[0].message = "%p%  " + msg.strip()[:70].replace("%", " pct")
                adsk.doEvents()
            except Exception:
                pass

    def close_prog():
        if prog[0] is not None:
            try:
                prog[0].hide()
            except Exception:
                pass

    try:
        step("start (Hermes_Spearhead5.0 = Spearhead 4.0 rev T1 geometry)")
        # ---- parameters: defaults, overridden by the user parameters of the active design if it is a C6 build
        p = {}
        for name, expr, unit, comment in PARAMS:
            p[name] = float(expr.split()[0])
        src = "defaults"
        try:
            prev = adsk.fusion.Design.cast(app.activeProduct)
            lr_ = prev.userParameters.itemByName("layout_rev") if prev is not None else None
            if lr_ is not None and abs(lr_.value - LAYOUT_REV) < 1e-6 and prev.userParameters.itemByName("crank_y") is not None:
                for name, expr, unit, comment in PARAMS:
                    prm = prev.userParameters.itemByName(name)
                    if prm is None or name == "layout_rev":
                        continue
                    if name == "ws_target" and prev.userParameters.itemByName("ws_mode") is None:
                        continue   # pre-WS build (ws_target was 0 = off there): use this script's default target
                    p[name] = math.degrees(prm.value) if unit == "deg" else (prm.value * 10.0 if unit == "mm" else prm.value)
                src = "user parameters of the active design"
        except Exception:
            pass
        step("   parameters from %s (layout_rev %d)" % (src, LAYOUT_REV))
        size_note = size_planform(p)
        step("   sizing: %s; S_ref %.4f m2, MAC %.1f, NP %.1f (VLM)" % (size_note, p["s_ref"], p["mac"], p["np_x"]))
        fit_notes = auto_fit(p) if p.get("auto_fit", 1) > 0.5 else []
        for ln_ in fit_notes:
            step("   " + ln_)
        app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)   # never touch the user's work
        design = adsk.fusion.Design.cast(app.activeProduct)
        design.designType = adsk.fusion.DesignTypes.DirectDesignType          # no timeline while building (speed, memory)
        root = design.rootComponent
        VI = adsk.core.ValueInput
        P3 = adsk.core.Point3D
        OC = adsk.core.ObjectCollection
        FO = adsk.fusion.FeatureOperations
        NEW, JOIN, CUT, INTER = (FO.NewBodyFeatureOperation, FO.JoinFeatureOperation,
                                 FO.CutFeatureOperation, FO.IntersectFeatureOperation)
        t, c = p["wall_t"], p["lip_clear"]
        wy, lx = p["wing_root_y"], p["lip_x"]
        s_half = p["span"] / 2
        yj = p["crank_y"]

        occ = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        comp = occ.component
        comp.name = COMP_NAME
        feats = comp.features

        # ---- helpers
        def cm(pt):
            return P3.create(pt[0] / 10, pt[1] / 10, pt[2] / 10)

        _pcache = {}

        def plane_offset(base, d_mm):
            if abs(d_mm) < 1e-6:
                return base
            key = (base.name, round(d_mm, 4))
            if key in _pcache:
                return _pcache[key]
            pi = comp.constructionPlanes.createInput()
            pi.setByOffset(base, VI.createByReal(d_mm / 10))
            pl_ = comp.constructionPlanes.add(pi)
            _pcache[key] = pl_
            return pl_

        def closed_spline(plane, pts):
            sk = comp.sketches.add(plane)
            col = OC.create()
            for q in pts:
                col.add(sk.modelToSketchSpace(cm(q)))
            s_ = sk.sketchCurves.sketchFittedSplines.add(col)
            s_.isClosed = True
            return sk.profiles.item(0)

        def airfoil_profile(plane, pts):
            sk = comp.sketches.add(plane)
            col = OC.create()
            for q in pts:
                col.add(sk.modelToSketchSpace(cm(q)))
            s_ = sk.sketchCurves.sketchFittedSplines.add(col)
            sk.sketchCurves.sketchLines.addByTwoPoints(s_.startSketchPoint, s_.endSketchPoint)
            return sk.profiles.item(0)

        def polygon(sk, pts):
            ln = sk.sketchCurves.sketchLines
            sp = [sk.modelToSketchSpace(cm(q)) for q in pts]
            first = prev = None
            for q in sp[1:]:
                l_ = ln.addByTwoPoints(prev.endSketchPoint if prev else sp[0], q)
                first = first or l_
                prev = l_
            ln.addByTwoPoints(prev.endSketchPoint, first.startSketchPoint)
            return sk.profiles.item(0)

        def loft(profiles):
            li = feats.loftFeatures.createInput(NEW)
            for pr in profiles:
                li.loftSections.add(pr)
            li.isSolid = True
            return feats.loftFeatures.add(li).bodies.item(0)

        def revolve_xr(xr):
            sk = comp.sketches.add(comp.xZConstructionPlane)
            prof = polygon(sk, [(x, 0, r) for x, r in xr])
            ri = feats.revolveFeatures.createInput(prof, comp.xConstructionAxis, NEW)
            ri.setAngleExtent(False, VI.createByString("360 deg"))
            return feats.revolveFeatures.add(ri).bodies.item(0)

        def box(x0, x1, y0, y1, z0=-150.0, z1=150.0):
            sk = comp.sketches.add(plane_offset(comp.xYConstructionPlane, z0))
            prof = polygon(sk, [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)])
            return feats.extrudeFeatures.addSimple(prof, VI.createByReal((z1 - z0) / 10), NEW).bodies.item(0)

        def x_prism(yz, x0, x1):
            xm = (x0 + x1) / 2
            sk = comp.sketches.add(plane_offset(comp.yZConstructionPlane, xm))
            prof = polygon(sk, [(xm, y, z) for y, z in yz])
            ei = feats.extrudeFeatures.createInput(prof, NEW)
            ei.setSymmetricExtent(VI.createByReal((x1 - x0) / 10), True)
            return feats.extrudeFeatures.add(ei).bodies.item(0)

        def z_cylinder(x, y, d, z0, z1):
            sk = comp.sketches.add(plane_offset(comp.xYConstructionPlane, z0))
            sk.sketchCurves.sketchCircles.addByCenterRadius(sk.modelToSketchSpace(cm((x, y, z0))), d / 20)
            return feats.extrudeFeatures.addSimple(sk.profiles.item(0), VI.createByReal((z1 - z0) / 10), NEW).bodies.item(0)

        def x_cylinder(y, z, d, x0, x1):
            xm = (x0 + x1) / 2
            sk = comp.sketches.add(plane_offset(comp.yZConstructionPlane, xm))
            sk.sketchCurves.sketchCircles.addByCenterRadius(sk.modelToSketchSpace(cm((xm, y, z))), d / 20)
            ei = feats.extrudeFeatures.createInput(sk.profiles.item(0), NEW)
            ei.setSymmetricExtent(VI.createByReal((x1 - x0) / 10), True)
            return feats.extrudeFeatures.add(ei).bodies.item(0)

        def z_prism(xy, z0, z1):
            sk = comp.sketches.add(plane_offset(comp.xYConstructionPlane, z0))
            prof = polygon(sk, [(x, y, z0) for x, y in xy])
            return feats.extrudeFeatures.addSimple(prof, VI.createByReal((z1 - z0) / 10), NEW).bodies.item(0)

        def xz_plate(xz, thick):
            sk = comp.sketches.add(comp.xZConstructionPlane)
            prof = polygon(sk, [(x, 0, z) for x, z in xz])
            ei = feats.extrudeFeatures.createInput(prof, NEW)
            ei.setSymmetricExtent(VI.createByReal(thick / 10), True)
            return feats.extrudeFeatures.add(ei).bodies.item(0)

        def move(bodies, mtx):
            col = OC.create()
            for b in bodies:
                col.add(b)
            try:
                mi = feats.moveFeatures.createInput2(col); mi.defineAsFreeMove(mtx)
            except Exception:
                mi = feats.moveFeatures.createInput(col, mtx)
            feats.moveFeatures.add(mi)

        def rotate_x(bodies, deg, y0=0.0, z0=0.0):
            if abs(deg) < 1e-6:
                return
            mtx = adsk.core.Matrix3D.create()
            mtx.setToRotation(math.radians(deg), adsk.core.Vector3D.create(1, 0, 0), P3.create(0, y0 / 10, z0 / 10))
            move(bodies, mtx)

        def translate(bodies, dx, dy, dz):
            mtx = adsk.core.Matrix3D.create()
            mtx.translation = adsk.core.Vector3D.create(dx / 10, dy / 10, dz / 10)
            move(bodies, mtx)

        def y_cyl(x, z, d, ya, yb):
            ya, yb = min(ya, yb), max(ya, yb)
            sk = comp.sketches.add(comp.xZConstructionPlane)
            sk.sketchCurves.sketchCircles.addByCenterRadius(sk.modelToSketchSpace(cm((x, 0, z))), d / 20)
            ei = feats.extrudeFeatures.createInput(sk.profiles.item(0), NEW)
            ei.setSymmetricExtent(VI.createByReal((yb - ya) / 10), True)
            b = feats.extrudeFeatures.add(ei).bodies.item(0)
            if abs(ya + yb) > 1e-6:
                translate([b], 0, (ya + yb) / 2, 0)
            return b

        def y_cyl_pair(x, z, d, ya, yb):
            """Two coaxial cylinders along Y at (x, z): ya..yb and -yb..-ya."""
            return [y_cyl(x, z, d, ya, yb), y_cyl(x, z, d, -yb, -ya)]

        def y_plate(xz, ya, yb):
            ya, yb = min(ya, yb), max(ya, yb)
            b = xz_plate(xz, yb - ya)
            if abs(ya + yb) > 1e-6:
                translate([b], 0, (ya + yb) / 2, 0)
            return b

        def radial_cyl(x, az_deg, d, r0, r1):
            b = z_cylinder(x, 0, d, r0, r1)
            rotate_x([b], -az_deg)
            return b

        def union(bodies, label):
            bodies = [b for b in bodies if b is not None]
            if not bodies:
                return None
            if len(bodies) > 1:
                combine(bodies[0], bodies[1:], JOIN, label=label)
            return bodies[0]

        def hide(b_):
            try:
                b_.isVisible = False
                b_.isLightBulbOn = False
            except Exception:
                pass

        def remove(b_):
            try:
                if b_ is not None and b_.isValid:
                    b_.deleteMe()
            except Exception:
                try:
                    feats.removeFeatures.add(b_)
                except Exception:
                    hide(b_)

        def tokens():
            out = set()
            for i in range(comp.bRepBodies.count):
                try:
                    out.add(comp.bRepBodies.item(i).entityToken)
                except Exception:
                    pass
            return out

        def new_since(before):
            res = []
            for i in range(comp.bRepBodies.count):
                b = comp.bRepBodies.item(i)
                try:
                    if b.entityToken not in before:
                        res.append(b)
                except Exception:
                    pass
            return res

        def feat_bodies(f, before):
            """Bodies made by a feature (parametric: f.bodies; direct modelling: f is None -> new bodies)."""
            if f is not None:
                try:
                    return [f.bodies.item(i) for i in range(f.bodies.count)]
                except Exception:
                    pass
            return new_since(before)

        def mirror_new(bodies, plane=None):
            col = OC.create()
            for b in bodies:
                col.add(b)
            src = set(b.entityToken for b in bodies)
            before = tokens()
            mf = feats.mirrorFeatures.add(feats.mirrorFeatures.createInput(col, plane or comp.xZConstructionPlane))
            return [b for b in feat_bodies(mf, before) if b.entityToken not in src]

        TBM = adsk.fusion.TemporaryBRepManager.get()

        def copy(body):
            """Direct modelling: copy through the temporary B-rep manager (copy/paste bodies is parametric only)."""
            nb = comp.bRepBodies.add(TBM.copy(body))
            try:
                nb.isVisible = True
            except Exception:
                pass
            return nb

        nfail = [0]

        def combine(target, tools, op, keep=False, label=""):
            tools = [tl for tl in tools if tl is not None]
            if target is None or not tools:
                return [target] if target is not None else []
            col = OC.create()
            for tl in tools:
                col.add(tl)
            ci = feats.combineFeatures.createInput(target, col)
            ci.operation = op
            ci.isKeepToolBodies = keep
            tool_tok = set()
            for tl in tools:
                try:
                    tool_tok.add(tl.entityToken)
                except Exception:
                    pass
            try:
                before = tokens()
                f = feats.combineFeatures.add(ci)
                out = []
                if f is not None:
                    for i in range(f.bodies.count):
                        bi = f.bodies.item(i)
                        try:
                            if bi.entityToken in tool_tok:
                                continue
                        except Exception:
                            pass
                        out.append(bi)
                else:
                    if target.isValid:
                        out.append(target)
                    out += [b for b in new_since(before) if b.entityToken not in tool_tok]
                return out or ([target] if target.isValid else [])
            except Exception as e:
                nfail[0] += 1
                step("   combine FAILED (%s): %s" % (label, str(e).strip().splitlines()[-1] if str(e).strip() else repr(e)))
                return []

        def clip(tools, container, label, sub=None):
            """Join tool bodies, keep only what lies inside container (consumed), minus sub (kept)."""
            u = union(tools, label + " join")
            if u is None:
                remove(container)
                return None
            res = combine(u, [container], INTER, label=label + " clip")
            if sub:
                res2 = []
                for b in res:
                    res2 += combine(b, sub, CUT, keep=True, label=label + " cut")
                res = res2
                for sb in sub:
                    remove(sb)
            return union(res, label + " rejoin") if res else None

        STATIONS = forebody_xs(p)

        def body_loft(xs, shrink=0.0):
            """Loft of super-ellipse closed splines (offset inward by shrink) through stations xs."""
            profs = []
            for x in xs:
                a_, b_, n_ = fb_params(p, x)
                if min(a_, b_) - shrink < 1.0:
                    continue
                pl = plane_offset(comp.yZConstructionPlane, x)
                profs.append(closed_spline(pl, [(x, y, z) for y, z in section_loop(p, x, shrink)]))
            return loft(profs)

        cav_st = [x_ for x_ in STATIONS if x_ <= lx + POD_CAV]
        cav_cache = {}

        def cavity(delta):
            key = round(delta, 3)
            if key not in cav_cache:
                cav_cache[key] = body_loft(cav_st, delta)
                hide(cav_cache[key])
            return copy(cav_cache[key])

        def band(outer_delta, inner_delta, x0, x1, z0=-150.0, z1=150.0):
            b = cavity(outer_delta)
            combine(b, [box(x0, x1, -200, 200, z0, z1)], INTER, label="band clip")
            return combine(b, [cavity(inner_delta)], CUT, label="band bore")

        def wht(x_, y_):
            return wing_half_thickness(p, x_, abs(y_))

        # ================= 1. outer mould line =================
        step("1. forebody + ESC pod (%d stations)" % len(STATIONS))
        fore = body_loft([x_ for x_ in STATIONS if x_ <= lx])
        pod = body_loft([x_ for x_ in STATIONS if x_ >= lx])
        fore_keep = copy(fore)
        hide(fore_keep)

        step("2. ogee wing (one loft through all stations)")
        st = wing_stations(p)
        wprof = [airfoil_profile(plane_offset(comp.xZConstructionPlane, y), airfoil_loop(le, ch, T, y))
                 for y, le, ch, T in st]
        wing = [loft(wprof)]                      # ONE loft through all stations: no slope breaks
        wing_all = wing + mirror_new(wing)
        step("   wing bodies: %d" % len(wing_all))

        step("3. nacelle + duct")
        nacelle = revolve_xr(nacelle_profile(p))
        void = revolve_xr(duct_void(p))
        hide(void)

        step("4. join OML, splitter-plane cut ahead of the lip, cut the flow path")
        fil_msg = "Junction fillet: off."
        oml = None
        if p["junction_r"] > 0.1:
            # strake/forebody junction fillet on the starboard side, then the starboard half is mirrored (symmetric)
            try:
                half = fore
                combine(half, wing_all, JOIN, label="fore + wings")      # fillet on the whole body (works), keep starboard
                def junction_edges(sides):
                    out_ = {}
                    for i in range(half.edges.count):
                        e_ = half.edges.item(i)
                        bb_ = e_.boundingBox
                        x0e, x1e = bb_.minPoint.x * 10, bb_.maxPoint.x * 10
                        y0e = bb_.minPoint.y * 10
                        z0e, z1e = bb_.minPoint.z * 10, bb_.maxPoint.z * 10
                        if 100 < x0e < 220 and x1e - x0e > 40 and y0e > 20 and max(abs(z0e), abs(z1e)) < 20:
                            sd_ = "top" if z0e > -0.5 else ("bottom" if z1e < 0.5 else "both")
                            if sd_ in sides and sd_ not in out_:
                                out_[sd_] = e_
                    return out_

                def fillet(edges__):
                    c1 = OC.create()
                    for e_ in edges__:
                        c1.add(e_)
                    fi = feats.filletFeatures.createInput()
                    try:
                        fi.edgeSetInputs.addConstantRadiusEdgeSet(c1, VI.createByReal(p["junction_r"] / 10), False)
                    except Exception:
                        fi.addConstantRadiusEdgeSet(c1, VI.createByReal(p["junction_r"] / 10), False)
                    feats.filletFeatures.add(fi)

                found = junction_edges(("top", "bottom", "both"))
                step("   junction edges (starboard): %s" % ", ".join(sorted(found)))
                done, errs = [], []
                try:
                    fillet(list(found.values()))                  # both edges in one feature
                    done = sorted(found)
                except Exception as ex2:
                    errs.append(str(ex2).strip().splitlines()[-1][:80])
                    for sd_ in ("top", "bottom", "both"):          # one at a time, re-finding edges each time
                        e_ = junction_edges((sd_,)).get(sd_)
                        if e_ is None:
                            continue
                        try:
                            fillet([e_])
                            done.append(sd_)
                        except Exception as ex3:
                            errs.append("%s: %s" % (sd_, str(ex3).strip().splitlines()[-1][:60]))
                edges_ = list(found)
                combine(half, [box(-10, 900, -500, 0)], CUT, label="keep the starboard half")
                mir = mirror_new([half])[0]
                combine(half, [mir], JOIN, label="mirror half")
                oml = half
                combine(oml, [nacelle], JOIN, label="OML")
                fil_msg = "Junction fillet R%.0f: %s of %s per side (mirrored)%s." % (
                    p["junction_r"], "+".join(done) or "none", "+".join(edges_) or "none", (" (" + "; ".join(errs) + ")") if errs else "")
            except Exception as ex_:
                fil_msg = "Junction fillet skipped (%s)." % str(ex_).strip().splitlines()[-1][:120]
                oml = None
            step("   " + fil_msg)
        if oml is None:
            oml = fore
            combine(oml, [b_ for b_ in wing_all if b_.isValid] + [nacelle], JOIN, label="OML")
        tube = revolve_xr(capture_tube(p))
        slab = box(min(p["neck_xh"], p["neck_xw"]) - 15, lx + 2, -200, 200, -p["splitter_t"] / 2, p["splitter_t"] / 2)
        tubes = combine(tube, [slab, fore_keep], CUT, keep=True, label="capture tube minus slab + forebody")
        combine(oml, tubes, CUT, label="splitter-plane cut")
        remove(slab)
        combine(oml, [void], CUT, keep=True, label="duct")

        # ================= 2. C: ESC pod + splitters + spar sleeves =================
        step("5. C ESC pod + splitter plates + spar sleeves")
        lr = p["lip_id"] / 2
        r_sp = lr + 1
        splitter = box(lx + 4, lx + POD_END[0], -r_sp, r_sp, -p["splitter_t"] / 2, p["splitter_t"] / 2)
        C = pod
        combine(C, [splitter], JOIN, label="C splitters")
        combine(C, [cavity(t)], CUT, label="C hollow")
        pod_in = p["pod_w"] / 2 - t
        sleeves = y_cyl_pair(p["spar_x"], 0, p["spar_d"] + p["spar_clear"] + 2 * p["sleeve_wall"], pod_in, r_sp)
        combine(C, sleeves, JOIN, label="C sleeves")
        combine(C, [void], INTER, keep=True, label="C trim to duct")
        # motor-lead tunnel inside the starboard splitter (pod -> nacelle wall channel), 5 x 3.4 mm
        wire = box(p["spar_x"] + 22, p["spar_x"] + 27, pod_in - 1, r_sp + 1, -1.7, 1.7)
        combine(C, [wire], CUT, keep=True, label="C wire tunnel")

        # ================= 3. split the OML =================
        step("6. split wings F from the core at y = +-%.0f" % wy)
        F_R, F_L = copy(oml), copy(oml)
        combine(F_R, [box(-10, 900, wy, 500)], INTER, label="F_R")
        combine(F_L, [box(-10, 900, -500, -wy)], INTER, label="F_L")
        combine(oml, [box(-10, 900, wy, 500), box(-10, 900, -500, -wy)], CUT, label="core")
        FS = {1: copy(F_R), -1: copy(F_L)}          # solid wing copies: elevons, strips, knuckles, fins
        for b_ in FS.values():
            hide(b_)

        step("7. split core A | B | D | E")
        xab, xde = p["split_ab_x"], p["split_de_x"]
        A, B, D = copy(oml), copy(oml), copy(oml)
        E = oml
        combine(A, [box(-10, xab, -wy - 1, wy + 1)], INTER, label="A")
        combine(B, [box(xab, lx, -wy - 1, wy + 1)], INTER, label="B")
        combine(D, [box(lx, xde, -wy - 1, wy + 1)], INTER, label="D")
        combine(E, [box(xde, 900, -wy - 1, wy + 1)], INTER, label="E")

        # ================= 4. hollow shells, nacelle bosses, lips =================
        step("8. hollow A, B; nacelle two-skin wall with solid bosses")
        pc = p["pc_t"]
        combine(A, [cavity(pc)], CUT, label="A hollow (PC shell)")
        combine(B, [cavity(t)], CUT, label="B hollow")
        chan = revolve_xr(nacelle_channel(p))
        dh = p["door_half"] + 6
        dx0, dx1 = p["door_x0"] - 5, p["door_x0"] + p["door_len"] + 5
        bosses = [box(xde - 6, xde + p["de_lap"] + 2, -80, 80, -80, 80),
                  x_prism(sector_yz(78, 102, 40, 70), p["spar_x"] - 10, p["spar_x"] + 10),
                  x_prism(sector_yz(-102, -78, 40, 70), p["spar_x"] - 10, p["spar_x"] + 10),
                  x_prism(sector_yz(84, 96, 40, 70), p["edf_face_x"] + 4, p["edf_face_x"] + EDF_TAB_X[1] + 4),
                  x_prism(sector_yz(-96, -84, 40, 70), p["edf_face_x"] + 4, p["edf_face_x"] + EDF_TAB_X[1] + 4),
                  x_prism(sector_yz(78, 102, 40, 70), p["rspar_x"] - 10, p["rspar_x"] + 10),
                  x_prism(sector_yz(-102, -78, 40, 70), p["rspar_x"] - 10, p["rspar_x"] + 10),
                  x_prism(sector_yz(-dh, dh, 40, 70), dx0, dx1),
                  x_prism(sector_yz(180 - dh, 180 + dh, 40, 70), dx0, dx1)]
        chans = combine(chan, bosses, CUT, label="channel minus bosses")
        combine(D, chans, CUT, keep=True, label="D hollow wall")
        combine(E, chans, CUT, label="E hollow wall")
        # motor-lead path: splitter tunnel -> through D's inner skin into the wall channel -> out at x 584, az 60
        combine(D, [wire], CUT, label="D wire entry")
        combine(D, [radial_cyl(584.0, 60.0, 6.0, nac_rin(p, 584) - 2, nac_rin(p, 584) + p["nac_wall_t"] + 1.0)],
                CUT, label="D wire exit")

        step("9. alignment lips + D|E lap joint")
        L = p["lip_len"]
        Ln, tn = p["nose_lip"], p["nose_lip_t"]
        combine(B, band(t / 2, 2 * t + c, xab, xab + L) + band(pc + c, pc + c + tn, xab - Ln, xab), JOIN, label="lip B->A (PC nose)")
        # 4 x M2 self-tapping screws through the PC into the lip (45, 135, 225, 315 deg)
        xsn = xab - Ln / 2
        rn = fb_params(p, xsn)[0]
        for az in (45, 135, 225, 315):
            combine(A, [radial_cyl(xsn, az, 2.3, rn - pc - 1.0, rn + 1.0)], CUT, label="A M2 hole")
            combine(B, [radial_cyl(xsn, az, 1.6, rn - pc - c - tn + 0.6, rn - pc)], CUT, label="B M2 pilot")
        combine(C, band(t / 2, 2 * t + c, lx, lx + L) + band(t + c, 2 * t + c, lx - L, lx), JOIN, label="lip C->B")
        combine(D, [revolve_xr(lap_spigot(p))], JOIN, label="D lap spigot")
        combine(E, [revolve_xr(lap_socket(p))], CUT, label="E lap socket")
        xs_ = xde + p["de_lap"] / 2
        for az in (0, 180, 135, -135):
            combine(E, [radial_cyl(xs_, az, p["screw_clear_d"], p["de_lap_r"] - 0.5, 62)], CUT, label="E lap screw %d" % az)
            combine(D, [radial_cyl(xs_, az, p["insert_d"], p["de_lap_r"] - p["insert_len"], p["de_lap_r"] + 0.5)], CUT,
                    label="D insert %d" % az)

        step("9b. EDF mounting-tab slots in D (open aft, EDF slides in from the rear)")
        ts = p["tab_slot_t"] / 2
        for sgn in (1, -1):
            ya, yb = sorted((sgn * (p["edf_od"] / 2 - 1), sgn * (EDF_TAB_R + 0.8)))
            combine(D, [box(p["edf_face_x"] + EDF_TAB_X[0] - 1, xde + 2, ya, yb, -ts, ts)], CUT, label="D tab slot")

        # ================= 5. top lid (M3 screws into heat-set inserts) =================
        step("10. top lid")
        hx0, hx1, hz, g = p["hatch_x0"], p["hatch_x1"], p["hatch_z"], p["hatch_gap"]
        mb, mh, ph = p["mag_block"], p["mag_h"], p["lid_pad_h"]
        LID = copy(B)
        combine(LID, [box(hx0 + g / 2, hx1 - g / 2, -wy, wy, hz, 150)], INTER, label="lid")
        combine(B, [box(hx0 - g / 2, hx1 + g / 2, -wy, wy, hz, 150)], CUT, label="B hatch opening")
        lid_parts = (
            band(t / 2, 2 * t + c, hx0 + g, hx1 - mb - c, hz, hz + L)
            + band(t + c, 2 * t + c, hx0 + mb + c, hx1 - mb - c, hz - L, hz + 0.5)
            + band(t / 2, 2 * t + c, hx0 + g, hx0 + L, hz, 150)
            + (band(t + c, 2 * t + c, hx0 - p["hook_len"], hx0 + g + 0.5, hz + c, 150) if p["hook_len"] > 0.1 else []))
        pad = cavity(t / 2)
        combine(pad, [box(hx1 - mb, hx1 - g, -wy, wy, hz, hz + ph)], INTER, label="lid pad")
        lid_parts.append(pad)
        LID_SCREWS = [(hx0 + mb / 2 + 1.0, sy * p["mag_y"]) for sy in (1, -1)] + \
                     [(hx1 - mb / 2, sy * p["mag_y"]) for sy in (1, -1)]
        for sx_, sy_ in LID_SCREWS:
            bs = cavity(t / 2)
            lid_parts += combine(bs, [z_cylinder(sx_, sy_, p["lid_boss_d"], hz, 150)], INTER, label="lid boss")
        combine(LID, lid_parts, JOIN, label="lid lips + hook + pad + bosses")
        blk_a = cavity(2 * t + 2 * c)
        combine(blk_a, [box(hx1 - mb, hx1 + 1, -wy, wy, hz - mh, hz)], INTER, label="block rear fwd")
        blk_b = cavity(t / 2)
        combine(blk_b, [box(hx1, hx1 + mb, -wy, wy, hz - mh, hz)], INTER, label="block rear aft")
        blk_f = cavity(t / 2)
        combine(blk_f, [box(hx0 - 2, hx0 + mb, -wy, wy, hz - mh, hz)], INTER, label="block front")
        combine(B, [blk_a, blk_b, blk_f], JOIN, label="B lid screw blocks")
        idd_, ild_ = p["insert_d"], p["insert_len"]
        for sx_, sy_ in LID_SCREWS:
            combine(B, [z_cylinder(sx_, sy_, idd_, hz - ild_ - 1.0, hz + 0.5)], CUT, label="B lid insert")
            combine(LID, [z_cylinder(sx_, sy_, p["screw_clear_d"], hz - 0.5, 150),
                          z_cylinder(sx_, sy_, p["screw_head_d"], hz + 2.0, 150)], CUT, label="lid screw hole")

        # ================= 6. slide joint forebody <-> chines =================
        step("11. dovetail tongues on F + grooves in B, M3 locks")
        tc_ = p["tg_clear"]
        for sgn, F in ((1, F_R), (-1, F_L)):
            tongue = x_prism(tongue_poly(p, sgn, 0.0, 1.0), p["tg_x0"], lx - tc_)
            combine(F, [tongue], JOIN, label="tongue %+d" % sgn)
            groove = x_prism(tongue_poly(p, sgn, tc_, 3.0), p["tg_x0"] - tc_, lx + 5)
            combine(B, [groove], CUT, label="groove %+d" % sgn)
        ly = wy - p["tg_d"] / 2
        for sgn, F in ((1, F_R), (-1, F_L)):
            combine(B, [z_cylinder(p["lock_x"], sgn * ly, p["lock_d"], -60, 60)], CUT, label="B lock hole")
            combine(F, [z_cylinder(p["lock_x"], sgn * ly, p["lock_d"], -60, 60)], CUT, label="F lock hole")

        step("11b. hollow the chine stubs of B and the wing stubs of D (1.6 mm skins)")

        def stub_cav(ya, yb, x0, x1):
            profs = []
            for y in (ya, yb):
                le, ch, T = wing_sec(p, y)
                pts = wing_inner_loop(le, ch, T, y, t)
                if pts is None:
                    return None
                n2 = (len(pts) + 2) // 2
                up_ = pts[:n2]
                lo_ = [up_[-1]] + pts[n2:] + [up_[0]]
                lo_ = [(q[0], q[1], -abs(q[2])) for q in lo_]
                sk = comp.sketches.add(plane_offset(comp.xZConstructionPlane, y))
                c1 = OC.create(); c2 = OC.create()
                for q in up_:
                    c1.add(sk.modelToSketchSpace(cm(q)))
                for q in lo_:
                    c2.add(sk.modelToSketchSpace(cm(q)))
                s1 = sk.sketchCurves.sketchFittedSplines.add(c1)
                s2 = sk.sketchCurves.sketchFittedSplines.add(c2)
                ln = sk.sketchCurves.sketchLines
                ln.addByTwoPoints(s1.endSketchPoint, s2.startSketchPoint)
                ln.addByTwoPoints(s2.endSketchPoint, s1.startSketchPoint)
                profs.append(sk.profiles.item(0))
            a = loft(profs)
            res = combine(a, [box(x0, x1, -200, 200)], INTER, label="stub cavity clip")
            return union(res, "stub cavity") if res else None

        for host, ya, x0s, x1s in ((B, p["fb_d"] / 2 + t + 0.2, 140.0, p["tg_x0"] - 4),
                                   (D, p["nac_od"] / 2 + t + 0.2, lx + 12, xde - 8)):
            sc = stub_cav(ya, wy - t - 0.2, x0s, x1s)
            if sc is not None:
                scL = mirror_new([sc])[0]
                combine(host, [sc, scL], CUT, label="stub hollow")

        # ================= 7. wing skins + cage =================
        step("12. wing cavity (wall_t skins) + cage")
        y_tip_solid = p["y_light"]                 # the wing cavity runs out to the clear tip cap (open tip face)
        WCAV_Y = wing_station_ys(p, wy + 3.0, y_tip_solid)

        def wing_cav(off):
            """Starboard wing cavity: ONE loft through the same dense stations as the skin, offset 'off'."""
            profs = []
            for y in WCAV_Y:
                le, ch, T = wing_sec(p, y)
                pts = wing_inner_loop(le, ch, T, y, off)
                if pts is None:
                    continue
                n2 = (len(pts) + 2) // 2
                up_ = pts[:n2]
                lo_ = [up_[-1]] + pts[n2:] + [up_[0]]
                lo_ = [(q[0], q[1], -abs(q[2])) for q in lo_]
                sk = comp.sketches.add(plane_offset(comp.xZConstructionPlane, y))
                c1 = OC.create(); c2 = OC.create()
                for q in up_:
                    c1.add(sk.modelToSketchSpace(cm(q)))
                for q in lo_:
                    c2.add(sk.modelToSketchSpace(cm(q)))
                s1 = sk.sketchCurves.sketchFittedSplines.add(c1)
                s2 = sk.sketchCurves.sketchFittedSplines.add(c2)
                ln = sk.sketchCurves.sketchLines
                ln.addByTwoPoints(s1.endSketchPoint, s2.startSketchPoint)
                ln.addByTwoPoints(s2.endSketchPoint, s1.startSketchPoint)
                profs.append(sk.profiles.item(0))
            a = loft(profs)
            hide(a)
            return a

        wcav_R = wing_cav(t)
        ELV = elevons(p)
        xh_e = p["wing_te_x"] - p["elevon_c"]
        SG = {}
        for nm, y0, y1, sx, sy, host in ELV:
            SG[nm] = servo_geom(p, sx, sy, wht)
        rt = p["rib_t"]
        RIBS = [96.0] + [yj + 48.0 * k for k in range(1, 8) if yj + 48.0 * k < p["y_light"] - 6]
        cage = []
        for yr in RIBS:
            if yr < y_tip_solid - 6:
                cage.append(box(200, 700, yr - rt / 2, yr + rt / 2, -40, 40))
        cage += [y_cyl(p["spar_x"], 0, p["spar_d"] + p["spar_clear"] + 2 * rt, wy, p["spar_half"] + 3),
                 y_cyl(p["rspar_x"], 0, p["rspar_d"] + p["spar_clear"] + 2 * rt, wy, s_half - p["rspar_tip"] + 3)]
        for nm, sg in SG.items():
            fr = sg["frame"]
            cage.append(box(fr[0], fr[1], fr[2], fr[3], -40, 40))
        cage_R = clip(cage, copy(wcav_R), "cage")
        holes = []
        for yr in RIBS:
            le, ch, T = wing_sec(p, yr)
            stops_x = sorted([le + 0.12 * ch, p["spar_x"], 500.0, p["rspar_x"], xh_e - 8])
            for xa, xb in zip(stops_x, stops_x[1:]):
                if xb - xa < 14 or xa < le + 0.1 * ch:
                    continue
                xm = (xa + xb) / 2
                hh = max(0.0, wing_half_thickness(p, xm, yr) - t)
                d = min(1.2 * hh, 0.6 * (xb - xa))
                near = any(sg["frame"][0] - d / 2 - 2 < xm < sg["frame"][1] + d / 2 + 2 and
                           sg["frame"][2] - 4 < yr < sg["frame"][3] + 4 for sg in SG.values())
                if d >= 5 and not near:
                    holes.append(y_cyl(xm, 0, d, yr - 3, yr + 3))
        for yr in RIBS:
            if yj < yr < y_tip_solid - 6:
                holes.append(y_cyl((p["rspar_x"] + xh_e - 8) / 2, 0, 4.0, yr - 3, yr + 3))     # light lead
        if holes and cage_R is not None:
            combine(cage_R, holes, CUT, label="rib holes")
        cage_L = mirror_new([cage_R])[0] if cage_R is not None else None
        wcav_L = mirror_new([wcav_R])[0]
        combine(F_R, [wcav_R], CUT, keep=True, label="F_R hollow")
        combine(F_L, [wcav_L], CUT, keep=True, label="F_L hollow")
        if cage_R is not None:
            combine(F_R, [cage_R], JOIN, label="F_R cage")
            combine(F_L, [cage_L], JOIN, label="F_L cage")

        step("13. servo pockets + covers (inboard + outboard elevon servos)")
        J = {}
        for nm, y0, y1, sx, sy, host in ELV:
            sg = SG[nm]
            for sgn, F in ((1, F_R), (-1, F_L)):
                def yy(a, b_):
                    return (a, b_) if sgn > 0 else (-b_, -a)
                o, pk = sg["open_"], sg["pocket"]
                cover = copy(F)
                combine(cover, [box(o[0] + 0.15, o[1] - 0.15, *yy(o[2] + 0.15, o[3] - 0.15), -40, sg["zl"])], INTER,
                        label="cover %s" % nm)
                combine(cover, [box(sg["xs"] - 10, sg["xs"] + 10, *yy(sg["ys"] + p["arm_y0"] - 0.3, sg["ys"] + p["arm_y1"] + 0.3),
                                    -40, 40)], CUT, label="cover arm slot")
                combine(F, [box(o[0], o[1], *yy(o[2], o[3]), -40, sg["zl"]),
                            box(pk[0], pk[1], *yy(pk[2], pk[3]), -40, sg["zt"])], CUT, label="servo opening + pocket")
                ym = sgn * (o[2] + o[3]) / 2
                for xq in (o[0] + 1.9, o[1] - 1.9):
                    combine(cover, [z_cylinder(xq, ym, 2.2, -40, sg["zl"] + 1)], CUT, label="cover screw")
                    combine(F, [z_cylinder(xq, ym, 1.8, sg["zl"] - 1, sg["zl"] + 6)], CUT, label="frame pilot")
                # servo lead hole through the frame towards the root (inboard)
                yl = (sg["y0"] - 3.3 - 2, sg["y0"] - 0.2)
                combine(F, [box(sg["x0"] + 4, sg["x0"] + 10, *yy(*yl), sg["zl"] + 1, sg["zl"] + 6)], CUT, label="lead slot")
                J[(nm, sgn)] = cover

        step("14. spar holes")
        for bdy_list, d_, ya, yb, xx, nm in (
                ((F_R, F_L, D, C), p["spar_d"] + p["spar_clear"], pod_in + 1.5, p["spar_half"], p["spar_x"], "main spar"),
                ((F_R, F_L, D), p["rspar_d"] + p["spar_clear"], p["rspar_y0"], s_half - p["rspar_tip"], p["rspar_x"], "rear spar")):
            hs = y_cyl_pair(xx, 0, d_, ya, yb)
            for bdy in bdy_list:
                combine(bdy, hs, CUT, keep=True, label="%s hole" % nm)
            for h_ in hs:
                remove(h_)

        step("15. elevons: knuckle pin hinge, bull-nose + cove, horn slots; printed linkage")
        te, gh = p["wing_te_x"], p["hinge_gap"]
        R_, g_, kc = p["hinge_r"], p["hinge_clear"], p["knuckle_clear"]
        pin_hole = p["pin_d"] + 2 * p["pin_clear"]
        HE, LINK, LG = {}, {}, {}
        for nm, y0, y1, sx, sy, host in ELV:
            sg = SG[nm]
            e_max = max(wht(xh_e, y) for y in (y0, (y0 + y1) / 2, y1))
            lg = link_geom(p, sg, xh_e, 0.0, p["arm_len"], p["elevon_max"], e_max)
            LG[nm] = lg
            KR = knuckle_ranges(p, y0, y1, lg["yc"])
            e_ = lg["e"]
            pin_y = (max(y0 - gh - 3, wy + 1.5), yj) if nm == "H1" else (y0 - gh - 3, p["y_light"] + 3.0)
            step("   %s: y %.0f-%.0f, hinge x %.1f, TE set-back %.2f, knuckles %s, horn plane y %.1f"
                 % (nm, y0, y1, xh_e, e_, [(round(a, 1), round(b_, 1), k) for a, b_, k in KR], lg["yc"]))
            for sgn, F in ((1, F_R), (-1, F_L)):
                def yy(a, b_):
                    return (a, b_) if sgn > 0 else (-b_, -a)
                tag = "%s_%s" % (nm, "R" if sgn > 0 else "L")
                FSs = FS[sgn]
                Hb = copy(FSs)
                combine(Hb, [box(xh_e, te + 5, *yy(y0, y1))], INTER, label=tag + " body")
                combine(Hb, [y_cyl(xh_e, 0, 2 * R_, *yy(y0, y1))], JOIN, label=tag + " nose")
                notches = [y_cyl(xh_e, 0, 2 * (R_ + g_), *yy(a - kc, b_ + kc)) for a, b_, k in KR if k == "W"]
                combine(Hb, notches, CUT, label=tag + " knuckle notches")
                strip = copy(FSs)
                combine(strip, [box(xh_e - e_ - 6, xh_e - e_, *yy(y0 - gh - 3, y1 + gh + 3))], INTER, label=tag + " TE strip")
                boss = copy(FSs)
                combine(boss, [box(xh_e - e_ - 6, xh_e + 4, *yy(y0 - gh - 3.5, y0 - gh))], INTER, label=tag + " pin boss")
                combine(F, [strip, boss], JOIN, label=tag + " strip + boss")
                combine(F, [box(xh_e - e_, te + 5, *yy(y0 - gh, y1 + gh))], CUT, label=tag + " elevon cut")
                coves = [y_cyl(xh_e, 0, 2 * (R_ + g_), *yy(a, b_)) for a, b_, k in KR if k == "E"]
                combine(F, coves, CUT, label=tag + " coves")
                knk = []
                for a, b_, k in KR:
                    if k == "W":
                        knk.append(y_cyl(xh_e, 0, 2 * R_, *yy(a, b_)))
                        knk.append(box(xh_e - e_ - 0.5, xh_e, *yy(a, b_), -p["web_h"], p["web_h"]))
                combine(F, knk, JOIN, label=tag + " knuckles")
                pin_ = y_cyl(xh_e, 0, pin_hole, *yy(*pin_y))
                combine(F, [pin_], CUT, keep=True, label=tag + " pin bore")
                combine(Hb, [pin_], CUT, label=tag + " pin bore")
                hs = horn_slot(p, lg)
                combine(Hb, [box(hs[0], hs[1], *yy(hs[2], hs[3]), -40, hs[4])], CUT, label=tag + " horn slot")
                # PS1: also clear the horn web where it passes through the elevon lower skin (0.2 mm all round)
                _zlo = -wht(lg["xh"] + p["horn_x0"], lg["yc"])
                _hw, _hb = horn_outline(p, lg, _zlo)
                _hwo = hull([(x_ + 0.05 * math.cos(a_ * math.pi / 8), z_ + 0.05 * math.sin(a_ * math.pi / 8))
                             for x_, z_ in _hw for a_ in range(16)])
                combine(Hb, [y_plate(_hwo, *yy(hs[2], hs[3]))], CUT, label=tag + " horn web clearance")
                HE[(nm, sgn)] = Hb
                # --- K arm (fits over the trimmed stock arm)
                xs, zm, za, yc = lg["xs"], lg["zm"], lg["za"], lg["yc"]
                ya0, ya1 = lg["ys"] + p["arm_y0"], lg["ys"] + p["arm_y1"]
                K = y_plate(arm_outline(p, lg), *yy(ya0, ya1))
                combine(K, [box(xs - 12, xs + 12, *yy(ya0 - 1, ya1 - p["tongue_t"]), -80, zm - p["tongue_u"])], CUT,
                        label=tag + " K tongue")
                combine(K, [y_plate(stock_recess(p, lg), *yy(ya0 - 1, ya0 + p["stock_t"] + 0.1))], CUT, label=tag + " K stock recess")
                combine(K, [y_cyl(xs, zm, p["screw_d"], *yy(ya0 - 1, ya1 + 1)),
                            y_cyl(xs, za, p["tongue_hole"], *yy(ya0 - 1, ya1 + 1))], CUT, label=tag + " K holes")
                # --- L rod, fork each end
                A0, H0 = lg["arm_hole"], lg["horn_hole"]
                fw, gp = lg["fork_w"], lg["gap"]
                Lr = box(A0[0] + p["fork_r"], H0[0] - p["fork_r"], *yy(yc - p["rod_w"] / 2, yc + p["rod_w"] / 2),
                         za - p["rod_h"] / 2, za + p["rod_h"] / 2)
                combine(Lr, [y_plate(fork_outline(p, A0, +1), *yy(yc - fw / 2, yc + fw / 2)),
                             y_plate(fork_outline(p, H0, -1), *yy(yc - fw / 2, yc + fw / 2))], JOIN, label=tag + " L forks")
                combine(Lr, [box(A0[0] - 10, A0[0] + p["fork_root"], *yy(yc - gp / 2, yc + gp / 2), za - 10, za + 10),
                             box(H0[0] - p["fork_root"], H0[0] + 10, *yy(yc - gp / 2, yc + gp / 2), za - 10, za + 10)], CUT,
                        label=tag + " L fork slots")
                combine(Lr, [y_cyl(A0[0], za, p["pivot_d"], *yy(yc - fw, yc + fw)),
                             y_cyl(H0[0], za, p["pivot_d"], *yy(yc - fw, yc + fw))], CUT, label=tag + " L pivots")
                # --- M horn (glued into the elevon slot)
                zlo = -wht(xh_e + p["horn_x0"], yc)
                hw, hb = horn_outline(p, lg, zlo)
                tt = p["tongue_t"] / 2
                M = y_plate(hw, *yy(yc - tt, yc + tt))
                combine(M, [y_plate(hb, *yy(yc - tt, yc + tt))], JOIN, label=tag + " M base")
                combine(M, [y_cyl(H0[0], za, p["tongue_hole"], *yy(yc - 2, yc + 2))], CUT, label=tag + " M pivot")
                LINK[(nm, sgn)] = (K, Lr, M)

        step("16. canted fins at the crank (bonded tab into a slot in F3) + LE notch")
        secs = fin_sections(p)
        fprof = []
        for zl_, le_, ch_ in secs:
            T_ = ch_ * p["fin_tc"]
            pts = [(le_ + ch_ * xc / 100, T_ * yc / 10.0, zl_) for xc, yc in reversed(NACA64A010)] + \
                  [(le_ + ch_ * xc / 100, -T_ * yc / 10.0, zl_) for xc, yc in NACA64A010[1:]]
            fprof.append(airfoil_profile(plane_offset(comp.xYConstructionPlane, zl_), pts))
        fin = loft(fprof)
        fx0, fx1 = p["fin_x0"] + 3, p["fin_x0"] + p["fin_root_c"] - 8   # PS2: tab 101 mm long (was 92)
        tb2, tcl = p["fin_tab_t"] / 2, p["tg_clear"]
        tab = box(fx0, fx1, -tb2, tb2, -p["fin_tab_d"] - 8, 1.0)
        slot = box(fx0 - tcl, fx1 + tcl, -tb2 - tcl, tb2 + tcl, -p["fin_tab_d"] - 8 - tcl, 3.0)
        collar = box(fx0 - tcl - 4, fx1 + tcl + 4, -tb2 - tcl - rt - 1.2, tb2 + tcl + rt + 1.2, -p["fin_tab_d"] - 14, 3.0)   # PS2: 1.2 mm thicker socket walls
        zf = fin_root_z(p)
        rotate_x([fin, tab, slot, collar], -p["fin_cant"])
        translate([fin, tab, slot, collar], 0, p["fin_y"], zf)
        collar = clip([collar], copy(wcav_R), "fin collar")
        collar_L = mirror_new([collar])[0] if collar is not None else None
        combine(F_R, [collar], JOIN, label="F_R fin collar")
        combine(F_L, [collar_L], JOIN, label="F_L fin collar")
        combine(fin, [FS[1]], CUT, keep=True, label="fin root trim")
        combine(tab, [FS[1]], INTER, keep=True, label="fin tab inside the wing")
        combine(tab, [box(0, 900, 0, 500, zf - p["fin_tab_d"] - 6, 100)], INTER, label="fin tab depth")
        combine(fin, [tab], JOIN, label="fin + tab")
        G_R = fin
        G_L = mirror_new([fin])[0]
        slot_L = mirror_new([slot])[0]
        combine(F_R, [slot], CUT, label="F_R fin slot")
        combine(F_L, [slot_L], CUT, label="F_L fin slot")
        if p["notch_d"] > 0.1:
            yn = yj + 3.0
            le_n = wing_le_at(p, yn + p["notch_w"])
            for sgn, F in ((1, F_R), (-1, F_L)):
                ya, yb = sorted((sgn * yn, sgn * (yn + p["notch_w"])))
                combine(F, [box(le_n - 20, le_n + p["notch_d"], ya, yb, -40, 40)], CUT, label="LE notch")

        step("18. blow-in doors (top + bottom): bull-nose hinge, outward-stop rebate")
        x0d, x1d = p["door_x0"], p["door_x0"] + p["door_len"]
        ri, ro = nac_rin(p, x0d), nac_rout(p, x0d)
        za_d = ri + 2.2
        xa_d = x0d + 2.2
        Rd = 2.0
        rs = (ri + ro) / 2
        dg, dstp = p["door_gap"], p["door_step"]
        hd = p["door_half"]
        st_deg, gp_deg = math.degrees(dstp / rs), math.degrees(dg / rs)
        wdoor = ro * math.sin(math.radians(hd))
        shape_T = union([x_prism(sector_yz(-(hd - st_deg), hd - st_deg, rs, ro + 1), xa_d, x1d - dstp),
                         x_prism(sector_yz(-hd, hd, ri - 1, rs), xa_d, x1d),
                         clip([y_cyl(xa_d, za_d, 2 * Rd, -wdoor - 2, wdoor + 2)], x_prism(sector_yz(-hd, hd, ri - 1, ro + 1), x0d - 5, x1d), "door nose")],
                        "door shape")
        cut_T = union([x_prism(sector_yz(-(hd - st_deg + gp_deg), hd - st_deg + gp_deg, rs - 0.01, ro + 2), xa_d, x1d - dstp + dg),
                       x_prism(sector_yz(-(hd + gp_deg), hd + gp_deg, ri - 2, rs + dg), xa_d, x1d + dg),
                       clip([y_cyl(xa_d, za_d, 2 * (Rd + dg), -wdoor - 2, wdoor + 2)],
                            x_prism(sector_yz(-(hd + gp_deg), hd + gp_deg, ri - 2, ro + 2), x0d - 5, x1d), "door cove")],
                      "door cut")
        pin_T = y_cyl(xa_d, za_d, 1.9, -(wdoor + 3.0), wdoor + 3.0)
        shape_B, cut_B, pin_B = mirror_new([shape_T, cut_T, pin_T], comp.xYConstructionPlane)
        N_T, N_B = copy(D), copy(D)
        combine(N_T, [shape_T], INTER, label="door top")
        combine(N_B, [shape_B], INTER, label="door bottom")
        combine(D, [cut_T, cut_B], CUT, label="D door openings")
        combine(D, [pin_T, pin_B], CUT, keep=True, label="D door pin bores")
        combine(N_T, [pin_T], CUT, label="door top pin")
        combine(N_B, [pin_B], CUT, label="door bottom pin")
        DOOR_AX = (xa_d, za_d)

        # ================= 8. wing print splits: F1 glove | F2 inboard | F3 outboard =================
        xw, Lp = p["wing_split_x"], p["wj_plug_len"]
        idd, ild, scd, shd = p["insert_d"], p["insert_len"], p["screw_clear_d"], p["screw_head_d"]
        step("19. wing splits: F1|F2 chordwise at x %.0f, F2|F3 spanwise at the crank y %.0f" % (xw, yj))

        def clipped(src_body, x0, x1, y0, y1, z0=-150.0, z1=150.0, label=""):
            b = copy(src_body)
            res = combine(b, [box(x0, x1, y0, y1, z0, z1)], INTER, label=label)
            return union(res, label + " rejoin") if res else None

        cav_c_R = wing_cav(t + c)
        cav_c_L = mirror_new([cav_c_R])[0]
        hide(cav_c_L)
        cav_i_R = wing_cav(2 * t + c)
        cav_i_L = mirror_new([cav_i_R])[0]
        xs0 = xw - Lp - 0.3
        ys0 = yj - Lp - 0.3
        x_aft_lim = xh_e - 9.0                       # spanwise plug stays ahead of the TE strips / hinge
        WJ1_DOWEL_Y, WJ1_SCREW_Y, WJ1_ROOT = (80.0, 102.0), (72.0, 88.0, 104.0), (wy + 1.5, 3.0)
        WJ2_DOWEL_X, WJ2_SCREW_X = (455.0, 515.0), (440.0, 495.0, 550.0)
        WF, CAP, LIGHT = {}, {}, {}
        for sgn, F, cav_t, cav_c, cav_i in ((1, F_R, wcav_R, cav_c_R, cav_i_R), (-1, F_L, wcav_L, cav_c_L, cav_i_L)):
            tag = "R" if sgn > 0 else "L"

            def yy(a, b_):
                return (a, b_) if sgn > 0 else (-b_, -a)
            F1 = copy(F)
            combine(F1, [box(-10, xw, *yy(0, yj))], INTER, label="F1_%s" % tag)
            F3 = copy(F)
            combine(F3, [box(-10, 900, *yy(yj, 500))], INTER, label="F3_%s" % tag)
            combine(F, [box(xw, 900, *yy(0, yj))], INTER, label="F2_%s" % tag)
            F2 = F
            # --- joint 1 (F1|F2): plug on F2 into F1's skin
            sock = clipped(cav_t, xs0, xw + 1, *yy(0, yj), label="F1_%s socket" % tag)
            if sock is not None:
                combine(F1, [sock], CUT, label="F1_%s socket cut" % tag)
            adds = [clipped(cav_t, xs0 - t, xs0, *yy(0, yj), label="F1_%s bulkhead" % tag)]
            for yd in WJ1_DOWEL_Y:
                adds.append(clipped(cav_t, xs0 - 14, xs0, *yy(yd - 5, yd + 5), label="F1_%s pillar" % tag))
            combine(F1, [a_ for a_ in adds if a_ is not None], JOIN, label="F1_%s bulkhead + pillars" % tag)
            plug = clipped(cav_c, xw - Lp, xw + 0.5, *yy(0, yj), label="F2_%s plug" % tag)
            core_ = clipped(cav_i, xw - Lp - 1, xw + 1, *yy(0, yj), label="F2_%s plug core" % tag)
            if plug is not None and core_ is not None:
                combine(plug, [core_], CUT, label="F2_%s hollow plug" % tag)
            adds = [clipped(cav_t, xw, xw + t, *yy(0, yj), label="F2_%s fwd bulkhead" % tag), plug]
            for yd in WJ1_DOWEL_Y + WJ1_SCREW_Y:
                adds.append(clipped(cav_c, xw - Lp, xw + 0.5, *yy(yd - 4.5, yd + 4.5), label="F2_%s plug pillar" % tag))
            combine(F2, [a_ for a_ in adds if a_ is not None], JOIN, label="F2_%s plug + bulkhead" % tag)
            holes = [x_cylinder(sgn * yd, 0, p["wj_dowel_d"] + 0.1, xw - Lp - p["wj_dowel_len"] / 2 - 0.3,
                                xw - Lp + p["wj_dowel_len"] / 2 + 0.3) for yd in WJ1_DOWEL_Y]
            holes.append(x_cylinder(sgn * WJ1_ROOT[0], 0, WJ1_ROOT[1] + 0.1, xw - 12.3, xw + 12.3))
            combine(F1, holes, CUT, keep=True, label="F1_%s dowel holes" % tag)
            combine(F2, holes, CUT, label="F2_%s dowel holes" % tag)
            xc_ = xw - Lp / 2
            for ys in WJ1_SCREW_Y:
                zb = -wht(xc_, ys)
                combine(F1, [z_cylinder(xc_, sgn * ys, scd, zb - 3, zb + t + c + 0.5),
                             z_cylinder(xc_, sgn * ys, shd, zb - 3, zb + 1.0)], CUT, label="F1_%s screw" % tag)
                combine(F2, [z_cylinder(xc_, sgn * ys, idd, zb - 3, zb + t + c + ild)], CUT, label="F2_%s insert" % tag)
            # --- joint 2 (F2|F3): plug on F3 into F2's skin (spanwise lap at the crank)
            sock = clipped(cav_t, 0, x_aft_lim, *yy(ys0, yj + 1), label="F2_%s socket" % tag)
            if sock is not None:
                combine(F2, [sock], CUT, label="F2_%s socket cut" % tag)
            adds = [clipped(cav_t, 0, x_aft_lim, *yy(ys0 - t, ys0), label="F2_%s bulkhead" % tag)]
            for xd in WJ2_DOWEL_X:
                adds.append(clipped(cav_t, xd - 5, xd + 5, *yy(ys0 - 14, ys0), label="F2_%s pillar" % tag))
            combine(F2, [a_ for a_ in adds if a_ is not None], JOIN, label="F2_%s bulkhead + pillars" % tag)
            plug = clipped(cav_c, 0, x_aft_lim - 0.4, *yy(yj - Lp, yj + 0.5), label="F3_%s plug" % tag)
            core_ = clipped(cav_i, 0, x_aft_lim + 1, *yy(yj - Lp - 1, yj + 1), label="F3_%s plug core" % tag)
            if plug is not None and core_ is not None:
                combine(plug, [core_], CUT, label="F3_%s hollow plug" % tag)
            adds = [clipped(cav_t, 0, x_aft_lim, *yy(yj, yj + t), label="F3_%s bulkhead" % tag), plug]
            for xd in WJ2_DOWEL_X + WJ2_SCREW_X:
                adds.append(clipped(cav_c, xd - 4.5, xd + 4.5, *yy(yj - Lp, yj + 0.5), label="F3_%s plug pillar" % tag))
            combine(F3, [a_ for a_ in adds if a_ is not None], JOIN, label="F3_%s plug + bulkhead" % tag)
            holes = [y_cyl(xd, 0, p["wj_dowel_d"] + 0.1, *yy(yj - Lp - p["wj_dowel_len"] / 2 - 0.3,
                                                              yj - Lp + p["wj_dowel_len"] / 2 + 0.3)) for xd in WJ2_DOWEL_X]
            combine(F2, holes, CUT, keep=True, label="F2_%s dowel holes (crank)" % tag)
            combine(F3, holes, CUT, label="F3_%s dowel holes" % tag)
            yc2 = yj - Lp / 2
            for xq in WJ2_SCREW_X:
                zb = -wht(xq, yc2)
                combine(F2, [z_cylinder(xq, sgn * yc2, scd, zb - 3, zb + t + c + 0.5),
                             z_cylinder(xq, sgn * yc2, shd, zb - 3, zb + 1.0)], CUT, label="F2_%s screw (crank)" % tag)
                combine(F3, [z_cylinder(xq, sgn * yc2, idd, zb - 3, zb + t + c + ild)], CUT, label="F3_%s insert" % tag)
            # --- clear tip cap (navigation light lens): solid wing beyond y_light + plug into F3's open tip
            yl_ = p["y_light"]
            combine(F3, [box(-10, 900, *yy(yl_, 500))], CUT, label="F3_%s tip off" % tag)
            capb = copy(FS[sgn])
            combine(capb, [box(-10, 900, *yy(yl_, 500))], INTER, label="S_%s cap" % tag)
            cplug = clipped(cav_c, 0, x_aft_lim - 0.4, *yy(yl_ - 5.0, yl_ + 0.5), label="S_%s plug" % tag)
            combine(capb, [cplug], JOIN, label="S_%s cap + plug" % tag)
            lel = le_x(p, yl_ + 6.0)
            xl0 = lel + 13.0
            LIGHT[sgn] = (xl0, xl0 + 10.0, yl_ + 2.5, yl_ + 7.5)
            combine(capb, [box(xl0, xl0 + 10.0, *yy(yl_ + 2.5, yl_ + 7.5), -1.4, 1.4),
                           y_cyl(xl0 + 5.0, 0, 3.0, *yy(yl_ - 6.0, yl_ + 3.0))], CUT, label="S_%s LED pocket + lead" % tag)
            combine(capb, [y_cyl(xh_e, 0, pin_hole, *yy(yl_ - 1.0, yl_ + 3.0))], CUT, label="S_%s blind pin bore" % tag)
            CAP[sgn] = capb
            WF[sgn] = (F1, F2, F3)
        for b_ in (cav_c_R, cav_c_L, cav_i_R, cav_i_L):
            remove(b_)

        step("19b. re-cut the rear spar through the plugs; servo lead tunnel x 470 (wing -> D wall channel -> splitter tunnel)")
        for sgn in (1, -1):
            hs = [y_cyl(p["rspar_x"], 0, p["rspar_d"] + p["spar_clear"], *sorted((sgn * (wy - 0.5), sgn * (s_half - p["rspar_tip"]))))]
            hl = [y_cyl(470.0, 0, 5.0, *sorted((sgn * 54.0, sgn * (p["s2_y0"] + 2))))]
            for bdy in WF[sgn][1:]:
                combine(bdy, hs, CUT, keep=True, label="rear spar re-cut")
            for bdy in WF[sgn] + (D,):
                combine(bdy, hl, CUT, keep=True, label="lead tunnel")
            for h_ in hs + hl:
                remove(h_)

        # ================= 9. keel channel in B + avionics rack =================
        step("20. B keel channel (rails + stops) + avionics rack R0-R4")
        floor_lp = section_loop(p, 0.5 * (RAIL_X[0] + RAIL_X[1]), t)
        floor_z = -max(abs(z) for y, z in floor_lp if abs(y) <= RAIL_Y[1] + 3 and z < 0)
        RAIL_TOP = floor_z + RAIL_H
        step("   round floor z %.1f -> rail top z %.1f" % (floor_z, RAIL_TOP))
        rails = []
        for sgn in (1, -1):
            rails.append(box(RAIL_X[0], RAIL_X[1], *sorted((sgn * RAIL_Y[0], sgn * RAIL_Y[1])), -60, RAIL_TOP))
        for sx0, sx1 in STOPS:
            rails.append(box(sx0, sx1, -RAIL_Y[0], RAIL_Y[0], -60, RAIL_TOP))
        step("   rails")
        rail_body = clip(rails, cavity(0.0), "rails")
        if rail_body is not None:
            combine(B, [rail_body], JOIN, label="B rails")
        for sx0, sx1 in STOPS:
            combine(B, [z_cylinder((sx0 + sx1) / 2, 0, p["insert_d"], RAIL_TOP - p["insert_len"] - 0.5, RAIL_TOP + 0.5)], CUT,
                    label="B rack insert")
        tc2 = t + p["tray_clear"]
        TR = {}
        for nm, tx0, tx1, pz0, pz1 in TRAYS:
            step("   " + nm)
            parts_ = [box(tx0, tx1, -60, 60, pz0, pz1)]
            for xf in FEET[nm]:
                parts_.append(box(xf, xf + 3, -60, 60, -60, pz0))
            if nm.startswith("R1"):
                parts_ += [box(104, 162, 20.0, 21.6, pz1, -10), box(104, 162, -21.6, -20.0, pz1, -10),
                           box(104, 105.6, -21.6, 21.6, pz1, -15), box(160.7, 162.3, -21.6, 21.6, pz1, -15)]
                for xp_ in (113.0, 159.0):
                    for sy in (1, -1):
                        parts_.append(box(xp_, xp_ + 4, *sorted((sy * 22.0, sy * 26.0)), pz1, 8.6))
                parts_.append(box(113, 163, -26, 26, 8.4, 10.4))                        # GPS shelf
            if nm.startswith("R2"):
                b0, b1, bw = BAT["x0"], BAT["x1"], BAT["wall"]
                parts_ += [box(b0 - bw, b0, -45.2, 45.2, pz1, -4), box(b1, b1 + bw, -45.2, 45.2, pz1, -4),
                           box(b0, b1, 43.6, 45.2, pz1, -8), box(b0, b1, -45.2, -43.6, pz1, -8),
                           box(b0, b1, -1.0, 1.0, pz1, 12),
                           box(347.4, 349.0, -14.5, 14.5, pz1, 4), box(b1 + bw, 349.0, 12.9, 14.5, pz1, -2),
                           box(b1 + bw, 349.0, -14.5, -12.9, pz1, -2)]
            sub = [box(tx0 - 5, tx1 + 5, -(RAIL_Y[1] + 0.4), RAIL_Y[1] + 0.4, -60, RAIL_TOP + 0.4)]
            body_ = clip(parts_, cavity(tc2), nm, sub=sub)
            kb = clip([box(tx0, tx1, -KEEL_W, KEEL_W, -60, pz0)], cavity(t + 0.5), nm + " keel",
                      sub=[box(sx0 - 0.2, sx1 + 0.2, -6, 6, -60, RAIL_TOP + 0.4) for sx0, sx1 in STOPS if tx0 < sx0 < tx1])
            if kb is not None:
                wins_k = []
                xw_ = tx0 + 8.0
                while xw_ + 16 < tx1 - 6:
                    clear_ = all(abs(xw_ + 8 - (sx0 + sx1) / 2) > 14 for sx0, sx1 in STOPS) and \
                        all(abs(xw_ + 8 - (xf + 1.5)) > 12 for xf in FEET[nm])
                    if clear_:
                        wins_k.append(box(xw_, xw_ + 16, -KEEL_W - 1, KEEL_W + 1, RAIL_TOP + 3.0, pz0 - 3.0))
                    xw_ += 24.0
                if wins_k:
                    kres = combine(kb, wins_k, CUT, label=nm + " keel windows")
                    kb = union(kres, nm + " keel rejoin") if kres else kb
            body_ = union([body_, kb], nm + " + keel")
            for sx0, sx1 in STOPS:
                if tx0 < sx0 < tx1:
                    combine(body_, [z_cylinder((sx0 + sx1) / 2, 0, p["screw_clear_d"], -60, pz1 + 1)], CUT, label=nm + " M3")
            if nm.startswith("R1"):
                ring = z_cylinder(138.0, 0, 55.0, 10.4, 13.4)
                combine(ring, [z_cylinder(138.0, 0, 50.8, 10.0, 14.0)], CUT, label="GPS ring bore")
                body_ = union([body_, ring], "R1 + GPS ring")
                combine(body_, [box(122, 150, -12, 12, pz0 - 1, pz1 + 1)], CUT, label="R1 cable window")
            if nm.startswith("R2"):
                slots = []
                for xs0_ in (205.0, 290.0):
                    for ya, yb in ((10, 13), (30, 33), (-13, -10), (-33, -30)):
                        slots.append(box(xs0_, xs0_ + 20, ya, yb, pz0 - 1, pz1 + 1))
                combine(body_, slots, CUT, label="strap slots")
                wins = []
                for xa_, xb_ in ((176.0, 200.0), (230.0, 272.0), (316.0, 324.0)):
                    for ya, yb in ((15.0, 28.0), (-28.0, -15.0), (35.0, 41.5), (-41.5, -35.0)):
                        wins.append(box(xa_, xb_, ya, yb, pz0 - 1, pz1 + 1))
                combine(body_, wins, CUT, label="cradle windows")
            TR[nm] = [body_]
        step("   R0, spacers, ESC sleeves")
        # R0 nose tray (in A): airspeed + RX rails, ballast box; wedges into the nose, stops on B's lip ring
        # R0 nose tray: camera cradle + pitot clamp (front), airspeed sensor + RX on the plate, O4 air unit on a
        # shelf above the sensor, antenna clip, ballast box at the back. Wedges into the PC nose, stops on B's lip.
        pz_ = p["pitot_z"]
        cam = [a for a in AVIONICS if a[0].startswith("Camera")][0]
        cx0, cx1, cy1, cz0, cz1 = cam[1], cam[2], cam[4], cam[5], cam[6]
        cz = (cz0 + cz1) / 2
        r0 = [box(14, 93, -60, 60, -22.0, -20.0),                                   # plate
              box(14, 24, -6.0, 6.0, pz_ - 4.0, cz0),                             # pitot clamp block under the camera
              box(12, cx1, -(cy1 + 1.8), cy1 + 1.8, cz0 - 1.6, cz0),              # camera seat
              box(12, cx1, cy1 + 0.2, cy1 + 1.8, cz0 - 1.6, cz + 3.0),            # cheeks (M2 side screws)
              box(12, cx1, -(cy1 + 1.8), -(cy1 + 0.2), cz0 - 1.6, cz + 3.0),
              box(14, 30, -6.0, 6.0, -60, pz_ - 3.0),                             # front post to the floor
              box(44, 47, -60, 60, -60, -22.0), box(89, 92, -60, 60, -60, -22.0),    # feet
              box(44, 74, 8.2, 9.8, -20.0, -14.0), box(44, 74, -9.8, -8.2, -20.0, -14.0),   # sensor rails
              box(48, 78, -17.0, 17.0, -6.6, -5.0),                               # O4 shelf
              box(48, 51, 13.0, 17.0, -20.0, -6.6), box(48, 51, -17.0, -13.0, -20.0, -6.6),
              box(75, 78, 13.0, 17.0, -20.0, -6.6), box(75, 78, -17.0, -13.0, -20.0, -6.6),
              box(50, 72, 18.4, 20.0, -20.0, -15.0), box(50, 72, 31.0, 32.6, -20.0, -15.0),  # RX pocket
              box(77, 83, 20.0, 28.0, -20.0, -12.0),                              # antenna clip
              box(82, 83.6, -10, 10, -20.0, -4), box(91.4, 93, -10, 10, -20.0, -4),          # ballast box
              box(82, 93, 8.4, 10, -20.0, -4), box(82, 93, -10, -8.4, -20.0, -4)]
        r0b = clip(r0, cavity(pc + p["tray_clear"]), "R0",
                   sub=[box(cx0 - 0.2, cx1 + 1, -(cy1 + 0.2), cy1 + 0.2, cz0, cz1 + 0.2),          # camera
                        box(78.8, 81.2, 21.8, 26.2, -20.0, 30.0),                                 # antenna slot
                        y_cyl(18.0, cz, 2.2, -(cy1 + 3), cy1 + 3)])                              # M2 side screws
        lipz = band(pc, pc + c + p["nose_lip_t"] + 0.4, xab - p["nose_lip"] - 0.5, xab + 1)
        if r0b is not None and lipz:
            r0b = union(combine(r0b, lipz, CUT, label="R0 clear of B lip"), "R0 rejoin")
        TR["R0_Nose_Tray"] = [r0b]
        # CG spacers (MID set: 9 mm ahead of and behind the 138 mm packs)
        TR["R2s_CG_Spacers"] = [box(xa, xa + 8.6, ya, yb, -23.5, -3.0) for xa in (BAT["x0"] + 0.2, BAT["x1"] - 8.8)
                                for ya, yb in ((1.4, 43.2), (-43.2, -1.4))]
        # R4 ESC sleeves (slide onto the ESC, then into C_Lower)
        esc = [a for a in AVIONICS if a[0].startswith("ESC")][0]
        slv = []
        for xa in (lx + 20, lx + 60):
            rng = clip([box(xa, xa + 6, -60, 60, -60, 60)], cavity(t + p["tray_clear"]), "R4 ring")
            combine(rng, [box(xa - 1, xa + 7, esc[3] - 0.15, esc[4] + 0.15, esc[5] - 0.15, esc[6] + 0.15)], CUT, label="R4 bore")
            slv.append(rng)
        TR["R4_ESC_Sleeves"] = slv
        if p.get("pitot_on", 0) > 0.5:
            pit = x_cylinder(0, p["pitot_z"], 4.3, -2, 46)
            combine(A, [pit], CUT, keep=True, label="pitot bore")
            combine(TR["R0_Nose_Tray"][0], [pit], CUT, label="R0 pitot clear")
        else:
            step("   no pitot (pitot_on = 0): nose and R0 tray left closed")

        # ================= 10. forebody + lid print splits, pod split =================
        xf, Ls, ws = p["fb_split_x"], p["fb_sleeve_len"], p["fb_sleeve_t"]
        step("21. forebody split at x %.0f (U-sleeve + 4 M3), lid split at x %.0f (splice)" % (xf, p["lid_split_x"]))
        FB_SCREW_Z = (-2.0, -20.0)
        ztop = hz - L - 0.5
        ych = RAIL_Y[1] + 0.4
        B_F = copy(B)
        combine(B_F, [box(-10, xf, -200, 200)], INTER, label="B fwd")
        combine(B, [box(xf, 900, -200, 200)], INTER, label="B aft")

        def trim_sleeve(pieces, notch_y):
            out = []
            for pc in pieces:
                r1 = combine(pc, [box(xf - Ls - 5, xf + 10, -200, 200, -150, ztop)], INTER, label="sleeve top trim")
                for q in r1:
                    out += combine(q, [box(xf - Ls - 5, xf + 10, -notch_y, notch_y, -150, -24)], CUT, label="sleeve keel notch")
            return [q for q in out if q is not None and q.isValid]

        sleeve = trim_sleeve(band(t / 2, t + c + ws, xf, xf + 3) + band(t + c, t + c + ws, xf - Ls, xf), ych)
        xp = xf - Ls / 2
        lp_xp = section_loop(p, xp)
        pads, fb_holes_f, fb_holes_a = [], [], []
        for sgn in (1, -1):
            for zs in FB_SCREW_Z:
                yo = loop_halfwidth_at_z(lp_xp, zs)
                ya, yb = sorted((sgn * (yo - 8.0), sgn * (yo + 5.0)))
                pd = cavity(t + c)
                pads += combine(pd, [box(xp - 5, xp + 5, ya, yb, zs - 5, zs + 5)], INTER, label="B pad")
                fb_holes_f += [y_cyl(xp, zs, scd, sgn * (yo - t - 1.0), sgn * (yo + 3)),
                               y_cyl(xp, zs, shd, sgn * (yo - 1.0), sgn * (yo + 3))]
                fb_holes_a.append(y_cyl(xp, zs, idd, sgn * (yo - t - c - ild), sgn * (yo + 3)))
        combine(B, sleeve + pads, JOIN, label="B aft sleeve + pads")
        combine(B_F, fb_holes_f, CUT, label="B fwd screw holes")
        combine(B, fb_holes_a, CUT, label="B aft insert pockets")
        env = trim_sleeve(band(t, t + c + ws + 0.3, xf - Ls - 0.3, xf + 3.3), ych - 0.3)
        for sgn in (1, -1):
            for zs in FB_SCREW_Z:
                yo = loop_halfwidth_at_z(lp_xp, zs)
                ya, yb = sorted((sgn * (yo - 8.3), sgn * (yo + 5.0)))
                ev = cavity(t)
                env += combine(ev, [box(xp - 5.3, xp + 5.3, ya, yb, zs - 5.3, zs + 5.3)], INTER, label="B pad env")
        for nm in ("R1_Avionics_Deck", "R2_Battery_Cradle", "R2s_CG_Spacers"):
            new_list = []
            for tb in TR.get(nm, []):
                if tb is None:
                    continue
                res = combine(tb, env, CUT, keep=True, label="relieve " + nm)
                new_list.append(union(res, nm + " relieved") if res else tb)
            TR[nm] = new_list
        # PS1: CG spacers must slide in without touching the inner skin (tray_clear all round)
        sp_new = []
        for tb in TR.get("R2s_CG_Spacers", []):
            res = combine(tb, band(-2.0, t + p["tray_clear"], BAT["x0"] - 2, BAT["x1"] + 2), CUT, label="PS1 spacer skin clear")
            sp_new.append(union(res, "spacer rejoin") if res else tb)
        TR["R2s_CG_Spacers"] = sp_new
        for e_ in env:
            remove(e_)
        xl_, Ll = p["lid_split_x"], p["lid_splice"]
        LID_F = copy(LID)
        combine(LID_F, [box(-10, xl_, -200, 200)], INTER, label="lid fwd")
        combine(LID, [box(xl_, 900, -200, 200)], INTER, label="lid aft")
        combine(LID, band(t + c, 2 * t + c + 0.5, xl_ - 1, xl_ + Ll + c, hz - L - 1, 150), CUT, label="lid aft splice socket")
        spl = band(t / 2, 2 * t + c, xl_ - 6, xl_, hz, 150) + band(t + 2 * c, 2 * t + c, xl_ - 0.5, xl_ + Ll, hz - L, 150)
        combine(LID_F, spl, JOIN, label="lid fwd splice")

        step("21b. Hermes logo engraved %.1f mm into the underside of B_Forebody_Aft" % p["logo_depth"])
        logo_msg = "Logo: not engraved."
        try:
            zl0 = -80.0
            gl = []
            for g in logo_loops(p):
                sk = comp.sketches.add(plane_offset(comp.xYConstructionPlane, zl0))
                for loop in g:
                    polygon(sk, [(x_, y_, zl0) for x_, y_ in loop])
                best = None
                for i in range(sk.profiles.count):
                    pr = sk.profiles.item(i)
                    key_ = (pr.profileLoops.count, pr.areaProperties().area)
                    if best is None or key_ > best[0]:
                        best = (key_, pr)
                gl.append(feats.extrudeFeatures.addSimple(best[1], VI.createByReal(-zl0 / 10), NEW).bodies.item(0))
            xl0_, xl1_ = p["logo_x0"] - 3, p["logo_x0"] + logo_len(p) + 3
            lband = union(band(0.0, p["logo_depth"], xl0_, xl1_, -150.0, 0.0), "logo band")
            hide(lband)
            ncut = 0
            for gb in gl:                                     # one glyph at a time (disjoint bodies)
                lb_ = copy(lband)
                res_ = combine(gb, [lb_], INTER, label="logo glyph clip")
                for tb_ in res_:
                    if tb_ is not None and tb_.isValid:
                        combine(B, [tb_], CUT, label="logo engrave")
                        ncut += 1
            remove(lband)
            logo_msg = "Logo engraved %.1f mm deep (%d of %d glyphs), %.0f x %.0f mm, x %.0f-%.0f under B_Forebody_Aft." % (
                p["logo_depth"], ncut, len(gl), logo_len(p), p["logo_h"], p["logo_x0"], p["logo_x0"] + logo_len(p))
        except Exception as ex_:
            logo_msg = "Logo engraving failed: %s" % str(ex_).strip().splitlines()[-1][:120]
            step(traceback.format_exc())
        step("   " + logo_msg)

        step("22. split the pod C at the splitter plane")
        C_U = copy(C)
        combine(C_U, [box(300, 700, -80, 80, 0, 80)], INTER, label="C upper")
        combine(C, [box(300, 700, -80, 80, -80, 0)], INTER, label="C lower")
        for xd in (lx + 30, lx + 88):
            for sgn in (1, -1):
                pin = z_cylinder(xd, sgn * (lr - 6), 3.1, -3.5, 3.5)
                combine(C_U, [pin], CUT, keep=True, label="dowel U")
                combine(C, [pin], CUT, label="dowel L")

        # ================= 11. components + names =================
        # vacuum-forming plug for the PC nose (tooling, not flown): the inner surface of the shell + 20 mm trim skirt
        PLUG = cavity(pc)
        combine(PLUG, [box(-10, xab + 20, -200, 200)], INTER, label="nose plug")
        step("23. components")
        for bdy in list(cav_cache.values()) + [wcav_R, wcav_L, void, fore_keep] + list(FS.values()):
            remove(bdy)
        parts = [("A_Nose_PC", [A], "PC"), ("B_Forebody_Fwd", [B_F], "CF-PLA"), ("B_Forebody_Aft", [B], "CF-PLA"),
                 ("B_Lid_Fwd_GPS_Window", [LID_F], "PETG"), ("B_Lid_Aft", [LID], "CF-PLA"),
                 ("C_Pod_Upper", [C_U], "CF-PETG"), ("C_Pod_Lower", [C], "CF-PETG"),
                 ("D_Nacelle", [D], "CF-PLA"), ("E_Nozzle", [E], "CF-PLA")]
        for sgn, sd in ((1, "R"), (-1, "L")):
            F1, F2, F3 = WF[sgn]
            parts += [("F1_Glove_" + sd, [F1], "CF-PLA"), ("F2_Wing_" + sd, [F2], "CF-PLA"), ("F3_Wing_" + sd, [F3], "CF-PLA")]
        parts += [("G_Fin_R", [G_R], "CF-PLA"), ("G_Fin_L", [G_L], "CF-PLA")]
        for nm, y0, y1, sx, sy, host in ELV:
            k = nm[1]
            for sgn, sd in ((1, "R"), (-1, "L")):
                K, Lr, M = LINK[(nm, sgn)]
                parts += [("%s_Elevon_%s" % (nm, sd), [HE[(nm, sgn)]], "CF-PLA"),
                          ("J%s_ServoCover_%s" % (k, sd), [J[(nm, sgn)]], "CF-PLA"),
                          ("K%s_Arm_%s" % (k, sd), [K], "PETG"), ("L%s_Rod_%s" % (k, sd), [Lr], "PETG"),
                          ("M%s_Horn_%s" % (k, sd), [M], "PETG")]
        parts += [("N_Door_Top", [N_T], "CF-PLA"), ("N_Door_Bottom", [N_B], "CF-PLA"),
                  ("S_TipLight_R", [CAP[1]], "PETG-clear"), ("S_TipLight_L", [CAP[-1]], "PETG-clear")]
        for nm in ("R0_Nose_Tray", "R1_Avionics_Deck", "R2_Battery_Cradle", "R2s_CG_Spacers", "R4_ESC_Sleeves"):
            parts.append((nm, [b for b in TR.get(nm, []) if b is not None], "PETG" if nm.startswith("R0") else "CF-PLA"))
        try:
            tocc = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
            tocc.component.name = "Tooling (not flown)"
            pb_ = PLUG.moveToComponent(tocc) or PLUG
            pb_.name = "A0_Nose_Plug (vacuum-form mould for the PC nose)"
            tocc.isLightBulbOn = False
        except Exception as e:
            tocc = None
            step("   nose plug: %s" % e)
        moved = 0
        PRINTED = []
        for name, bodies, mat in parts:
            try:
                sub = comp.occurrences.addNewComponent(adsk.core.Matrix3D.create())
                sub.component.name = name
                nbs = []
                for i, bdy in enumerate(bodies):
                    if bdy is None or not bdy.isValid:
                        continue
                    nb = bdy.moveToComponent(sub) or bdy
                    nb.name = name if len(bodies) == 1 else "%s_%d" % (name, i + 1)
                    nbs.append(nb)
                PRINTED.append((name, mat, sub, nbs))
                moved += 1
                if not nbs:
                    step("   WARNING: %s has no body" % name)
            except Exception as e:
                step("   could not move %s: %s" % (name, e))
        leftovers = [comp.bRepBodies.item(i).name for i in range(comp.bRepBodies.count)]
        step("   moved %d parts; %d leftover tool bodies deleted (%s)" % (moved, len(leftovers), ", ".join(leftovers[:12])))
        for i in range(comp.bRepBodies.count - 1, -1, -1):
            b_ = comp.bRepBodies.item(i)
            try:
                b_.deleteMe()
            except Exception:
                hide(b_)
        comp.isSketchFolderLightBulbOn = False
        comp.isConstructionFolderLightBulbOn = False
        multi = []
        for name, mat, sub, nbs in PRINTED:
            for nb in nbs:
                try:
                    if nb.lumps.count > 1:
                        multi.append("%s (%d lumps)" % (nb.name, nb.lumps.count))
                except Exception:
                    pass
        step("   multi-lump bodies: %s" % (", ".join(multi) if multi else "none"))

        # ================= 12. mockups (not printed) =================
        step("24. avionics + servo mockups")
        mocc = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        mc = mocc.component
        mc.name = MOCK_NAME
        mf = mc.features
        MOCKS = []

        def mbox(name, mass, ax0, ax1, ay0, ay1, az0, az1, disc=False):
            try:
                pi = mc.constructionPlanes.createInput()
                pi.setByOffset(mc.xYConstructionPlane, VI.createByReal(az0 / 10))
                skm = mc.sketches.add(mc.constructionPlanes.add(pi))
                if disc:
                    skm.sketchCurves.sketchCircles.addByCenterRadius(
                        skm.modelToSketchSpace(cm(((ax0 + ax1) / 2, (ay0 + ay1) / 2, az0))), (ax1 - ax0) / 20)
                else:
                    pts = [skm.modelToSketchSpace(cm(q)) for q in
                           ((ax0, ay0, az0), (ax1, ay0, az0), (ax1, ay1, az0), (ax0, ay1, az0))]
                    ln = skm.sketchCurves.sketchLines
                    l1 = ln.addByTwoPoints(pts[0], pts[1]); l2 = ln.addByTwoPoints(l1.endSketchPoint, pts[2])
                    l3 = ln.addByTwoPoints(l2.endSketchPoint, pts[3]); ln.addByTwoPoints(l3.endSketchPoint, l1.startSketchPoint)
                bb = mf.extrudeFeatures.addSimple(skm.profiles.item(0), VI.createByReal((az1 - az0) / 10), NEW).bodies.item(0)
                bb.name = "%s (%g g)" % (name, mass)
                MOCKS.append((name, mass, bb))
            except Exception as e:
                step("   mockup %s failed: %s" % (name, e))

        for name, ax0, ax1, ay0, ay1, az0, az1, mkey, shape in AVIONICS:
            mbox(name, p[mkey], ax0, ax1, ay0, ay1, az0, az1, disc=(shape == "disc"))
        for key, sg in SG.items():
            for sgn, side in ((1, "R"), (-1, "L")):
                def yy(a, b_):
                    return (a, b_) if sgn > 0 else (-b_, -a)
                mbox("Servo KST X08H Plus %s %s" % (key, side), p["m_servo"], sg["xb0"], sg["xb1"], *yy(sg["y0"], sg["y1"]),
                     sg["zl"], sg["zl"] + p["servo_t"])
        if p.get("pitot_on", 0) > 0.5:
            mbox("Pitot-static tube 4 mm", p["m_pitot"], -38.0, 44.0, -1.4, 1.4, p["pitot_z"] - 1.4, p["pitot_z"] + 1.4)
        for sgn, side in ((1, "R green"), (-1, "L red")):
            lx0_, lx1_, ly0_, ly1_ = LIGHT[sgn]
            ya_, yb_ = sorted((sgn * (ly0_ + 0.3), sgn * (ly1_ - 0.3)))
            mbox("Nav light LED %s" % side, p["m_light"], lx0_ + 0.3, lx1_ - 0.3, ya_, yb_, -1.1, 1.1)
        mc.isSketchFolderLightBulbOn = False
        mc.isConstructionFolderLightBulbOn = False

        step("24b. mass items: EDF proxy, CF spar tubes, harness + fastener lumps")
        locc = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        locc.component.name = LUMP_NAME
        LUMPS = []

        def lump(name, grams, b_):
            try:
                nb_ = b_.moveToComponent(locc) or b_
                nb_.name = "%s (%g g)" % (name, round(grams, 1))
                LUMPS.append((name, grams, nb_))
            except Exception as e:
                step("   lump %s failed: %s" % (name, e))

        lump("EDF DS-51-DIA HST + DSM4341 12S (mass proxy)", p["m_edf"],
             x_cylinder(0, 0, p["edf_od"] - 6, p["edf_face_x"] + 11, p["edf_face_x"] + 89))
        ms_ = y_cyl(p["spar_x"], 0, p["spar_d"], -p["spar_half"], p["spar_half"])
        combine(ms_, [y_cyl(p["spar_x"], 0, p["spar_d"] - 2, -p["spar_half"] - 1, p["spar_half"] + 1)], CUT, label="main spar tube")
        lump("CF tube main spar 8-6", 0.034 * 2 * p["spar_half"], ms_)
        rs_len = s_half - p["rspar_tip"] - p["rspar_y0"]
        for sgn, sd in ((1, "R"), (-1, "L")):
            ya_, yb_ = sorted((sgn * p["rspar_y0"], sgn * (s_half - p["rspar_tip"])))
            rs_ = y_cyl(p["rspar_x"], 0, p["rspar_d"], ya_, yb_)
            combine(rs_, [y_cyl(p["rspar_x"], 0, p["rspar_d"] - 2, ya_ - 1, yb_ + 1)], CUT, label="rear spar tube")
            lump("CF tube rear spar 6-4 " + sd, 0.0243 * rs_len, rs_)
        for nm_, g_l, (xq, yq, zq) in (
                ("Harness 2 x 6S series link + PM + AS150 8 AWG", p["m_harness_power"], (335.0, 0.0, 16.0)),
                ("Harness motor leads 3 x 10 AWG", p["m_harness_motor"], ((lx + 80 + p["edf_face_x"] + 90) / 2, 0.0, 0.0)),
                ("Harness signal servo camera light leads", p["m_harness_signal"], (250.0, 0.0, 24.0)),
                ("Heat-set inserts + M3-M2 screws", 34.0, (300.0, 0.0, 26.0)),
                ("CF dowels hinge pins M2 bolts", 12.0, (520.0, 0.0, 0.0))):
            lump(nm_, g_l, box(xq - 4, xq + 4, yq - 4, yq + 4, zq - 4, zq + 4))
        locc.component.isSketchFolderLightBulbOn = False
        locc.component.isConstructionFolderLightBulbOn = False

        step("25. switch to parametric, user parameters, EDF")
        try:
            design.designType = adsk.fusion.DesignTypes.ParametricDesignType
        except Exception as e:
            step("   could not switch to parametric: %s" % e)
        try:
            up = design.userParameters
            for name, expr, unit, comment in PARAMS:
                v = p[name]
                ex = ("%g %s" % (v, unit)) if unit else ("%g" % v)
                if name == "layout_rev":
                    ex = "%d" % LAYOUT_REV
                up.add(name, VI.createByString(ex), unit, comment)
        except Exception as e:
            step("   user parameters failed: %s" % e)
        eocc = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        ec_ = eocc.component
        ec_.name = EDF_NAME
        edf_note = "EDF mesh imported."
        bf = None
        try:
            bf = ec_.features.baseFeatures.add()
            bf.startEdit()
            ec_.meshBodies.add(os.path.join(here, EDF_STL), adsk.fusion.MeshUnits.MillimeterMeshUnit, bf)
            bf.finishEdit()
            if ec_.meshBodies.count:
                ec_.meshBodies.item(0).name = "DS-51-DIA HST (mockup)"
        except Exception:
            edf_note = "EDF STL not imported - built a casing cylinder instead."
            try:
                bf.finishEdit()
            except Exception:
                pass
            sk = ec_.sketches.add(ec_.yZConstructionPlane)
            sk.sketchCurves.sketchCircles.addByCenterRadius(sk.modelToSketchSpace(P3.create(0, 0, 0)), p["edf_od"] / 20)
            ec_.features.extrudeFeatures.addSimple(sk.profiles.item(0), VI.createByReal(p["edf_len"] / 10), NEW).bodies.item(0).name = "DS-51 casing envelope"
        mtx = adsk.core.Matrix3D.create()
        mtx.translation = adsk.core.Vector3D.create(p["edf_face_x"] / 10, 0, 0)
        eocc.transform = mtx
        try:
            design.snapshots.add()
        except Exception:
            pass

        step("26. joints")
        subs = dict((name, sub) for name, mat, sub, nbs in PRINTED)
        mechs = []
        for nm, y0, y1, sx, sy, host in ELV:
            k = nm[1]
            for sd in ("R", "L"):
                mechs.append(("%s %s" % (nm, sd), "%s_Wing_%s" % (host, sd), "%s_Elevon_%s" % (nm, sd),
                              "K%s_Arm_%s" % (k, sd), "L%s_Rod_%s" % (k, sd), "M%s_Horn_%s" % (k, sd), LG[nm],
                              pin_hole, p["elevon_max"], p["pivot_d"], p["tongue_hole"], p["screw_d"]))
        doors = [("N_Door_Top", "D_Nacelle", DOOR_AX[0], DOOR_AX[1], 1.9, p["door_max"]),
                 ("N_Door_Bottom", "D_Nacelle", DOOR_AX[0], -DOOR_AX[1], 1.9, p["door_max"])]
        try:
            joint_msg = build_joints(adsk, design, comp, [occ, mocc, eocc], mechs, doors, subs, step)
        except Exception:
            joint_msg = "Joints failed: " + traceback.format_exc().strip().splitlines()[-1]
            step(traceback.format_exc())
        step("   " + joint_msg)

        # ================= 13. mass, CG, static margin, ballast =================
        step("27. mass + CG")
        rows = []
        dens = {"CF-PLA": 1.29, "PETG": 1.27, "CF-PETG": 1.30, "PC": 1.20, "PETG-clear": 1.27}
        BODY_MASS = []                                 # [body, grams, label] -> physical materials (27b)
        for name, mat, sub, nbs in PRINTED:
            for nb in nbs:
                try:
                    pp = nb.physicalProperties
                    V, Ar, cg = pp.volume, pp.area, pp.centerOfMass
                    if mat in ("PC", "PETG-clear"):
                        m = dens[mat] * V                # thermoformed sheet / 100 % infill clear print
                    else:
                        tw_ = (p["nac_wall_t"] if name[0] in "DE" else t) / 10.0
                        solid = min(V, Ar * tw_)
                        m = dens[mat] * (solid + p["infill"] * max(0.0, V - solid))
                    rows.append((nb.name, m, cg.x * 10, cg.y * 10, cg.z * 10, "printed"))
                    BODY_MASS.append([nb, m, nb.name])
                except Exception as e:
                    step("   mass of %s failed: %s" % (nb.name, e))
        for name, mass, bb in MOCKS + LUMPS:
            if mass > 0:
                pp = bb.physicalProperties
                rows.append((name, mass, pp.centerOfMass.x * 10, pp.centerOfMass.y * 10, pp.centerOfMass.z * 10, "bought"))
                BODY_MASS.append([bb, mass, name])
        g_ = p["glass_gsm"]
        ext_area = 0.0
        for name, mat, sub, nbs in PRINTED:
            if name[:2] in ("B_", "D_", "E_", "F1", "F2", "F3", "G_", "H1", "H2"):     # not the clear nose / tip caps
                for nb in nbs:
                    try:
                        ar_ = nb.physicalProperties.area / 1e4          # m2 (inner + outer surfaces)
                        frac = 0.5 if name[0] in "BFG" else (0.25 if name[0] in "DE" else 0.9)
                        mg = g_ * ar_ * frac
                        rows.append(("Glass/epoxy skin: " + nb.name, mg, nb.physicalProperties.centerOfMass.x * 10,
                                     0, 0, "glass"))
                        ext_area += ar_ * frac
                        for bm in BODY_MASS:
                            if bm[0] is nb:
                                bm[1] += mg                 # the part's Fusion mass includes its glass skin
                    except Exception:
                        pass
        M = sum(r_[1] for r_ in rows)
        XCG = sum(r_[1] * r_[2] for r_ in rows) / M
        ZCG = sum(r_[1] * r_[4] for r_ in rows) / M
        SM = (p["np_x"] - XCG) / p["mac"] * 100
        x_t = p["np_x"] - p["sm_target"] / 100 * p["mac"]
        xb = 87.5                                      # ballast box in R0 (nose)
        ballast = max(0.0, M * (XCG - x_t) / (x_t - xb))
        tail_bal = max(0.0, M * (x_t - XCG) / (600.0 - x_t))
        by = {}
        for r_ in rows:
            by[r_[5]] = by.get(r_[5], 0) + r_[1]
        WS = M / 1000.0 / p["s_ref"]
        VS = math.sqrt(2 * M / 1000.0 * 9.81 / (1.225 * p["s_ref"] * p["clmax_trim"]))
        p["vs_result"] = round(VS, 2)
        step("   %-46s %8s %8s" % ("item", "mass g", "x mm"))
        for r_ in sorted(rows, key=lambda q: -q[1]):
            step("   %-46s %8.1f %8.1f" % (r_[0][:46], r_[1], r_[2]))
        mass_msg = ("Span %.0f mm, S_ref %.4f m2. " % (p["span"], p["s_ref"])) + ("Mass %.0f g (printed %.0f, bought %.0f, glass %.0f on %.2f m2). W/S %.1f kg/m2 (S %.4f), stall %.1f m/s @CL %.2f. "
                    "CG x=%.1f z=%.1f. SM %.1f %% (NP %.1f, MAC %.0f). %s"
                    % (M, by.get("printed", 0), by.get("bought", 0), by.get("glass", 0), ext_area, WS, p["s_ref"], VS, p["clmax_trim"], XCG, ZCG, SM,
                       p["np_x"], p["mac"],
                       ("Ballast for SM %.0f %%: %.0f g in the R0 nose box." % (p["sm_target"], ballast)) if ballast > 0 else
                       ("SM above target: move the packs aft (AFT spacer set) or %.0f g at x 600 for SM %.0f %%." % (tail_bal, p["sm_target"]))))
        step("   " + mass_msg)
        try:
            with open(os.path.join(here, "mass_cg.csv"), "w") as fcsv:
                fcsv.write("item,kind,mass_g,x_mm,y_mm,z_mm\n")
                for r_ in rows:
                    fcsv.write("%s,%s,%.2f,%.2f,%.2f,%.2f\n" % (r_[0].replace(",", ";"), r_[5], r_[1], r_[2], r_[3], r_[4]))
                fcsv.write("TOTAL,,%.2f,%.2f,,%.2f\n" % (M, XCG, ZCG))
        except Exception:
            pass

        p["ws_result"], p["sm_result"], p["mass_est"] = round(WS, 2), round(SM, 2), round(M, 0)
        try:
            for nm_ in ("np_x", "mac", "s_ref", "span_result", "ws_result", "sm_result", "mass_est", "span", "chord_scale", "vs_result"):
                prm = design.userParameters.itemByName(nm_)
                unit_ = [u for n, e, u, c in PARAMS if n == nm_][0]
                if prm is not None:
                    prm.expression = ("%g %s" % (p[nm_], unit_)) if unit_ else ("%g" % p[nm_])
        except Exception as e:
            step("   result parameters: %s" % e)

        step("27b. masses -> Fusion physical materials (density = target mass / body volume)")
        mat_msg = "Fusion masses: not assigned."
        try:
            base_mat = None
            for i in range(app.materialLibraries.count):
                lib = app.materialLibraries.item(i)
                if "ppearance" in lib.name:
                    continue
                for nm_ in ("ABS Plastic", "Plastic", "PLA", "Nylon 6/6"):
                    try:
                        m_ = lib.materials.itemByName(nm_)
                    except Exception:
                        m_ = None
                    if m_ is not None:
                        base_mat = m_
                        break
                if base_mat is None and lib.materials.count:
                    base_mat = lib.materials.item(0)
                if base_mat is not None:
                    break
            n_ok, worst, fus_total = 0, 0.0, 0.0
            for i, (bd, grams, label) in enumerate(BODY_MASS):
                try:
                    V = bd.physicalProperties.volume                 # cm3
                    if V <= 1e-9:
                        continue
                    mname = "Hermes %02d %s" % (i, label[:40])
                    dm = design.materials.itemByName(mname)
                    if dm is None:
                        dm = design.materials.addByCopy(base_mat, mname)
                    prop = dm.materialProperties.itemById("structural_Density")
                    rho = grams / 1000.0 / V                          # kg/cm3 = Fusion internal units
                    prop.value = rho
                    bd.material = dm
                    got = bd.physicalProperties.mass * 1000.0
                    if got > 0 and abs(got - grams) > 0.005 * grams:  # unit safety: rescale once
                        prop.value = rho * grams / got
                        got = bd.physicalProperties.mass * 1000.0
                    try:
                        bd.attributes.add("Hermes", "mass_g", "%.2f" % grams)
                    except Exception:
                        pass
                    worst = max(worst, abs(got - grams))
                    fus_total += got
                    n_ok += 1
                except Exception as e:
                    step("   material for %s failed: %s" % (label, e))
            try:                                              # the vacuum-forming plug is tooling: (almost) massless
                if tocc is not None:
                    for i in range(tocc.component.bRepBodies.count):
                        pb2 = tocc.component.bRepBodies.item(i)
                        dm = design.materials.itemByName("Hermes tooling (massless)")
                        if dm is None:
                            dm = design.materials.addByCopy(base_mat, "Hermes tooling (massless)")
                        dm.materialProperties.itemById("structural_Density").value = 1e-9
                        pb2.material = dm
            except Exception as e:
                step("   tooling material: %s" % e)
            try:                                              # the EDF mesh is display only (mass is in the proxy)
                dmm = design.materials.itemByName("Hermes tooling (massless)") or design.materials.addByCopy(base_mat, "Hermes tooling (massless)")
                dmm.materialProperties.itemById("structural_Density").value = 1e-9
                for i in range(ec_.meshBodies.count):
                    try:
                        ec_.meshBodies.item(i).material = dmm
                    except Exception as e:
                        step("   EDF mesh material: %s" % e)
            except Exception as e:
                step("   EDF mesh material: %s" % e)
            rp = design.rootComponent.getPhysicalProperties(adsk.fusion.CalculationAccuracy.LowCalculationAccuracy)
            mat_msg = ("Fusion masses: %d bodies carry their real mass (worst error %.2f g). Fusion Properties of the whole "
                       "design: %.0f g, CG x %.1f (script %.0f g, x %.1f)." % (n_ok, worst, rp.mass * 1000, rp.centerOfMass.x * 10, M, XCG))
        except Exception as e:
            mat_msg = "Fusion masses failed: %s" % e
            step(traceback.format_exc())
        step("   " + mat_msg)
        # see-through parts: clear PC nose + tip-light caps, mass lumps faint
        for name, mat, sub, nbs in PRINTED:
            if mat in ("PC", "PETG-clear"):
                for nb in nbs:
                    try:
                        nb.opacity = 0.35
                    except Exception:
                        pass
        for name, grams, bb in LUMPS:
            try:
                bb.opacity = 0.25
            except Exception:
                pass

        # ================= 14. interference check =================
        step("28. interference check")
        inter_msg = "Interference check not run."
        try:
            col = OC.create()
            owner = {}
            for name, mat, sub, nbs in PRINTED:
                try:
                    sp = sub.createForAssemblyContext(occ)
                except Exception:
                    sp = None
                for nb in nbs:
                    try:
                        px = nb.createForAssemblyContext(sp) if sp is not None else nb
                    except Exception:
                        px = nb
                    col.add(px)
                    owner[px.entityToken] = name
            for name, mass, bb in MOCKS:
                try:
                    px = bb.createForAssemblyContext(mocc)
                except Exception:
                    px = bb
                col.add(px)
                owner[px.entityToken] = "mock:" + name
            ii = design.createInterferenceInput(col)
            try:
                ii.areCoincidentFacesIncluded = False
            except Exception:
                pass
            res = design.analyzeInterference(ii)
            clashes = []
            for i in range(res.count):
                it = res.item(i)

                def _nm(e):
                    try:
                        return owner.get(e.entityToken) or e.name
                    except Exception:
                        return "?"
                n1, n2 = _nm(it.entityOne), _nm(it.entityTwo)
                if n1.startswith("mock:") and n2.startswith("mock:"):
                    continue
                try:
                    ib = it.interferenceBody
                    v = ib.volume * 1000.0
                    bbx = ib.boundingBox
                    where = " at x %.0f-%.0f y %.0f-%.0f z %.0f-%.0f" % (bbx.minPoint.x * 10, bbx.maxPoint.x * 10, bbx.minPoint.y * 10,
                                                                      bbx.maxPoint.y * 10, bbx.minPoint.z * 10, bbx.maxPoint.z * 10)
                except Exception:
                    v, where = -1, ""
                step("   overlap %s x %s: %.4f mm3%s" % (n1, n2, v, where))
                if n1.startswith("mock:") or n2.startswith("mock:"):
                    if v > 1.0 or v < 0:
                        clashes.append("%s x %s: %.3f mm3%s" % (n1, n2, v, where))
                elif v > 0.0005 or v < 0:
                    clashes.append("%s x %s: %.3f mm3%s" % (n1, n2, v, where))
            for cl in clashes:
                step("   CLASH " + cl)
            inter_msg = ("Interference: ZERO overlap between printed parts (%d results, all < 0.0005 mm3)." % res.count if not clashes
                         else "Interference: %d clashes (see build_log.txt)." % len(clashes))
        except Exception as e:
            step("   interference check failed: %s" % e)
        step("   " + inter_msg)

        # ===== 28b. PS1 measured clearance table: every printed pair within 3 mm =====
        step("28b. clearance table (min distance between neighbouring printed parts)")
        gap_rows = []
        try:
            mm_ = app.measureManager
            items = []
            for name, mat, sub, nbs in PRINTED:
                try:
                    sp = sub.createForAssemblyContext(occ)
                except Exception:
                    sp = None
                for nb in nbs:
                    try:
                        px = nb.createForAssemblyContext(sp) if sp is not None else nb
                    except Exception:
                        px = nb
                    items.append((name, px, px.boundingBox))
            for name, mass, bb in MOCKS:
                try:
                    px = bb.createForAssemblyContext(mocc)
                except Exception:
                    px = bb
                items.append(("mock:" + name, px, px.boundingBox))
            def _near(a, b, d=0.3):
                return (a.minPoint.x - d <= b.maxPoint.x and b.minPoint.x - d <= a.maxPoint.x and
                        a.minPoint.y - d <= b.maxPoint.y and b.minPoint.y - d <= a.maxPoint.y and
                        a.minPoint.z - d <= b.maxPoint.z and b.minPoint.z - d <= a.maxPoint.z)
            for i_ in range(len(items)):
                for j_ in range(i_ + 1, len(items)):
                    na, ba, ga = items[i_]
                    nb_, bb_, gb = items[j_]
                    if na == nb_ or not _near(ga, gb) or (na.startswith("mock:") and nb_.startswith("mock:")):
                        continue
                    try:
                        dmin = mm_.measureMinimumDistance(ba, bb_).value * 10.0
                    except Exception:
                        dmin = -1
                    if dmin < 3.0:
                        gap_rows.append((na, nb_, dmin))
            with open(os.path.join(here, "clearance_table.csv"), "w") as fh:
                fh.write("part_a,part_b,min_gap_mm\n")
                for r_ in sorted(gap_rows, key=lambda r: r[2]):
                    fh.write("%s,%s,%.3f\n" % r_)
            for r_ in sorted(gap_rows, key=lambda r: r[2]):
                step("   gap %-26s %-26s %.3f mm" % r_)
        except Exception:
            step("   clearance table failed: " + traceback.format_exc())

        # ================= 15. print fit, STL export, check images =================
        step("29. print fit (bed %.0f, margin %.0f)" % (p["bed_xy"], p["bed_margin"]))
        S_, Z_ = p["bed_xy"] - 2 * p["bed_margin"], p["bed_z"]
        fit_rows, too_big = [], []
        for name, mat, sub, nbs in PRINTED:
            for nb in nbs:
                dims = None
                try:
                    ob = nb.orientedMinimumBoundingBox
                    dims = sorted([ob.length * 10, ob.width * 10, ob.height * 10], reverse=True)
                except Exception:
                    try:
                        bb_ = nb.boundingBox
                        dims = sorted([(bb_.maxPoint.x - bb_.minPoint.x) * 10, (bb_.maxPoint.y - bb_.minPoint.y) * 10,
                                       (bb_.maxPoint.z - bb_.minPoint.z) * 10], reverse=True)
                    except Exception:
                        pass
                if dims is None:
                    continue
                a_, b_, c_ = dims
                how = "TOO BIG"
                if c_ <= Z_ and a_ <= S_ and b_ <= S_:
                    how = "flat"
                elif c_ <= Z_ and (a_ + b_) / math.sqrt(2) <= S_:
                    how = "flat, diagonal"
                elif a_ <= Z_ and b_ <= S_ and c_ <= S_:
                    how = "standing (long side up)"
                if how == "TOO BIG":
                    too_big.append(nb.name)
                fit_rows.append((nb.name, mat, a_, b_, c_, how))
        for r_ in fit_rows:
            step("   %-28s %-7s %6.1f x %6.1f x %6.1f  %s" % r_)
        try:
            with open(os.path.join(here, "print_fit.csv"), "w") as fcsv:
                fcsv.write("body,material,L_mm,W_mm,H_mm,fits\n")
                for r_ in fit_rows:
                    fcsv.write("%s,%s,%.1f,%.1f,%.1f,%s\n" % r_)
        except Exception:
            pass
        fit_msg = ("Print fit: every printed body fits the %.0f mm bed (max %.0f mm)." % (p["bed_xy"], S_) if not too_big
                   else "Print fit: TOO BIG for the bed: " + ", ".join(too_big))
        step("   " + fit_msg)

        step("30. STL export")
        stl_dir = os.path.join(here, "STL_print")
        n_stl = 0
        try:
            if not os.path.isdir(stl_dir):
                os.makedirs(stl_dir)
            em = design.exportManager
            for name, mat, sub, nbs in PRINTED:
                try:
                    so = em.createSTLExportOptions(sub.component, os.path.join(stl_dir, "%s_%s.stl" % (name, mat)))
                    try:
                        so.meshRefinement = adsk.fusion.MeshRefinementSettings.MeshRefinementMedium
                    except Exception:
                        pass
                    if em.execute(so):
                        n_stl += 1
                except Exception as e:
                    step("   STL %s failed: %s" % (name, e))
        except Exception as e:
            step("   STL export failed: %s" % e)
        try:
            if tocc is not None:
                so = em.createSTLExportOptions(tocc.component, os.path.join(stl_dir, "A0_Nose_Plug_vacuumform_mould_CF-PLA.stl"))
                if em.execute(so):
                    n_stl += 1
        except Exception as e:
            step("   plug STL failed: %s" % e)
        stl_msg = "STL: %d part files in STL_print/ (incl. the PC-nose vacuum-forming plug)." % n_stl
        step("   " + stl_msg)

        step("31. check images")
        img_dir = os.path.join(here, "check_images")
        try:
            if not os.path.isdir(img_dir):
                os.makedirs(img_dir)
            vp = app.activeViewport

            def shot(fname, tgt, eye, hide_=(), up_=(0, 0, 1)):
                hidden = []
                for nm_ in hide_:
                    for key, so_ in subs.items():
                        if key.startswith(nm_):
                            try:
                                so_.isLightBulbOn = False
                                hidden.append(so_)
                            except Exception:
                                pass
                if "MOCK" in hide_:
                    mocc.isLightBulbOn = False
                    eocc.isLightBulbOn = False
                cam = vp.camera
                cam.cameraType = adsk.core.CameraTypes.PerspectiveCameraType
                cam.isSmoothTransition = False
                cam.target = P3.create(tgt[0] / 10, tgt[1] / 10, tgt[2] / 10)
                cam.eye = P3.create(eye[0] / 10, eye[1] / 10, eye[2] / 10)
                cam.upVector = adsk.core.Vector3D.create(*up_)
                cam.isFitView = False
                vp.camera = cam
                vp.refresh(); adsk.doEvents()
                vp.saveAsImageFile(os.path.join(img_dir, fname), 1600, 1000)
                for so_ in hidden:
                    so_.isLightBulbOn = True
                mocc.isLightBulbOn = True
                eocc.isLightBulbOn = True

            for cc_ in (comp, root):
                try:
                    cc_.isJointsFolderLightBulbOn = False
                except Exception:
                    pass
            try:
                locc.isLightBulbOn = False
            except Exception:
                pass
            shot("t1_0_warmup.png", (340, 0, 0), (-350, 750, 500))
            shot("t1_1_iso.png", (340, 0, 0), (-350, 750, 500))
            shot("t1_2_top.png", (335, 0, 0), (335, 0.1, 1900), up_=(-1, 0, 0))
            shot("t1_3_below.png", (330, 0, 0), (330, 0.1, -1900), up_=(-1, 0, 0))
            shot("t1_4_side.png", (335, 0, 0), (335, -1900, 0.1))
            shot("t1_5_nose_camera.png", (45, 0, 0), (-110, 140, 70))
            shot("t1_6_logo_below.png", (256, 0, -45), (300, 120, -420), up_=(0, -1, 0))
            shot("t1_7_neck.png", (360, 0, 0), (200, 330, 150))
            shot("t1_8_tip_light.png", (590, 240, 0), (470, 380, 120))
            shot("t1_9_avionics_rack.png", (200, 0, 0), (80, 330, 330), hide_=("B_Lid", "F1_Glove_R"))
            img_msg = "Check images in check_images/."
        except Exception as e:
            img_msg = "Check images failed: %s" % e
        step("   " + img_msg)

        msg = ["Hermes_Spearhead5.0 WS build: %d parts (%d failed combines)." % (moved, nfail[0]),
               "Wing loading: " + size_note] + fit_notes + [edf_note, fil_msg, logo_msg,
               joint_msg, mass_msg, mat_msg, inter_msg, fit_msg, stl_msg] + check(p)
        step("done in %.0f s: %s" % (_time.time() - t_start, " | ".join(msg)))
        log.close()
        close_prog()
        if not os.environ.get("HERMES_QUIET"):
            ui.messageBox("\n".join(msg))
    except Exception:
        tb = traceback.format_exc()
        try:
            step("FAILED\n" + tb)
            log.close()
        except Exception:
            pass
        close_prog()
        if not os.environ.get("HERMES_QUIET"):
            ui.messageBox("Failed:\n{}".format(tb))
