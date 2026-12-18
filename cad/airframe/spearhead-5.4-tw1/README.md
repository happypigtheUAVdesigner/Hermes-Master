# Hermes Spearhead 5.4 + TW1 low-speed test wing (1 Dec 2026)

**Spearhead 5.4** is 5.3 with outer wing panels you can take off. **TW1** is a bigger test panel that plugs into the same joint. If the 5.3 wing won't fly on the first flights, swap to TW1. If TW1 flies, the problem was stall speed or launch speed. If it still won't fly, look at CG, trim, control or thrust.

Axes as before: X aft from the nose tip, Y to starboard, Z up, mm.

## The joint (5.4)
The F2/F3 joint at y ±120 was already almost removable: F3's 16 mm plug slides into the F2 sleeve (to y ±136), with 3 × M3 countersunk screws from below into heat-set inserts and 2 × Ø4 dowels. Only two rods crossed it and made it permanent. In 5.4 **each rod belongs to the outer panel** and slides into the inner wing:

| Rod | Where | Glued in | Slides in |
|---|---|---|---|
| Front, **Ø6 CF** (was Ø5) | x 470, z 0 | outer panel ribs | F2 ribs → stops against the nacelle side rail (y 55.7) |
| Rear, Ø6 CF | x 576, z 0 | outer panel | the existing Ø6.2 bore in F2 |

- **Changed parts:** `F2_Wing_L/R_5.4`, `F3_Wing_L/R_5.4` and `D_Nacelle_5.4`. The only change is that the x 470 bores go from Ø5 to Ø6.2. On parts you have already printed, just drill them to 6.2 mm.
- **Ø4 dowels:** glue them into F2 only. They stick out 12 mm into the plug as alignment pins.
- **Never glue a rod into F2 or the nacelle.** Epoxy each rod only into its outer panel.
- **Rod lengths per side:**
  - TW1: front 440 mm (y 56 → 497), rear 140 mm (y 64 → 205)
  - F3: front 106 mm, rear 136 mm
- **To fit a panel:** slide it in along y, put in the 3 M3 screws from below, and plug in the servo lead. Put a servo extension connector at the joint and leave about 120 mm of slack so you can unplug it outside the wing.

## TW1 test panel (one per side)
| | 5.3 wing | Spearhead + TW1 |
|---|---|---|
| Span | 500 mm | **1000 mm** |
| Area (VLM) | 0.158 m² | **0.258 m²** |
| NP / MAC | x 422.5 / 434 mm | **x 438.1 / 342 mm** |
| Mass, one pack | ≈3,560 g | **≈3,760 g** (+198 g) |
| Stall at CLmax 0.7 | 23.1 m/s | **18.6 m/s** |
| Trim at CL 0.7 (VLM) | α 26°, elevon −15° | α 18°, elevon −12° (SM 10 %) |

- **Planform:**
  - Root at y 136: matches the 5.3 surface exactly (LE x 429.9, TE 650).
  - Tip at y 500: chord 150 (x 410–560).
  - LE nearly straight. The **TE is swept forward**, which keeps the NP near the CG range that a single pack can reach.
- **Section:** blends from the 5.3 section at the root to a **NACA 23111 reflex** at the tip (Cm ≈ 0). No twist (`TIP_TWIST` parameter).
- **Structure:**
  - ASA Aero skin 1.0 mm, ribs at y 200, 260, 318 (print split), 380 and 440.
  - Rod bosses for both rods.
  - The plug (y 120–136) is copied from F3, so the sleeve fit, dowel holes and M3 insert holes are identical.
- **Elevon:**
  - 25 % chord, y 140–485 (≈ 2.3× the old H2 area).
  - Bevel hinge (45° V nose, apex on the hinge line) on **5 CA hinges** per side; cut the slots by hand.
  - Ø3 CF stiffener along the hinge. It also passes through the horn and locks it.
- **Servo:**
  - ES08MD II in a 5.3-style bay. The servo screws to `TW1_Cover`, which is held by 2 × M2 into heat-set inserts.
  - Arm 10 mm, horn 14.8 mm (ratio 1.48), rod ≈ 42.8 mm ball to ball. The arm sits 6.9° forward of vertical at neutral.
  - ±40° at the servo gives about ±27° at the elevon.
- **Fin:** bigger than 5.3 (root 125, tip 70, height 150, 35° sweep, NACA 0007) at y ±160, with a 90 mm tab in a socket. It's bigger because a 1 m span with almost no sweep needs more yaw stability.

## CG: where to put the pack (one pack only)
| Pack centre x | CG x | Static margin |
|---|---|---|
| 178 (5.3 first-flight spot) | 391.7 | 13.6 % (safe, needs more up-elevon) |
| **240** | **403.9** | **10 %** (recommended) |
| 255.5 (furthest aft) | 406.9 | 9.0 % |

- Two packs give SM ≈ 23 %. Too nose-heavy for TW1, so don't fly it with two packs.
- Re-check the CG on the real aircraft. Balance point x ≈ 404 mm from the nose tip.

## Structure: do a proof load test before flying
TW1 roughly triples the bending at the wing root compared with the 5.3 wing:

| Station | 5.3 wing | TW1 |
|---|---|---|
| Wing root (y 64) | 0.92 N·m per g | 2.86 N·m per g |
| Joint (y 120) | – | 2.06 N·m per g |

- **The rods are fine.** At 3 g each Ø6 rod sees ≈ 3.1 N·m, which is ≈ 150 MPa against about 1,500 MPa for pultruded CF.
- **The weak point is the root joint:** the F2 wing root glued to the nacelle rail, which was sized for the 5.3 wing.
- **Proof test:**
  1. Support the aircraft under both TW1 panels at y ±250, on the front rod line (x 470), with padding.
  2. Hang 3.8 kg at the CG for 2 g, then 7.5 kg for 3 g, for 1 minute each.
  3. Check the root and the joint for cracks or creep.
- **Flying:** keep launches and pull-ups gentle (≤ 2.5 g).

## Files
- `STEP/`, `STL/`: 17 printed parts in aircraft coordinates (re-orient them in the slicer):
  - TW1_PanelIn_L/R (y 120–318, 198 mm)
  - TW1_PanelOut_L/R (y 318–500)
  - TW1_Elevon_L/R (345 mm long: print flat on the diagonal of the H2S bed)
  - TW1_Fin_L/R, TW1_Cover_L/R, TW1_Horn_L/R
  - F2/F3 5.4, D_Nacelle_5.4
- `Hermes_Spearhead5.4_TW1_assembly.step`: whole aircraft with TW1 fitted. Blue = TW1, orange = 5.4 changes, green = rods/servo mock-ups.
- `Hermes_Spearhead5_4_TW1/`: Fusion script.
  - It imports `Hermes_Spearhead5_3.step` (included) and adds 102 named operations in groups `5.4 - …` and `TW1 - …`.
  - All dimensions are User Parameters (group "TW1"). For example, set `TIP_Y` for the span, `TIP_X_LE/TE` for the tip and `Y_ARM`/`X_OUT` for the servo, then run the script again with that design active.
  - **It ran in Fusion on 1 Dec 2026: 102 operations, 0 failed.** Panel volumes match the cloud build to 0.01 cm³.
- `Checks/`: planform vs 5.3 with CG/NP, joint/servo sections, `mass_tw1.json`.
- `source/`: `geomTW.py` (geometry shared by the cloud build and Fusion), `buildTW_ocp.py`, the Fusion template, VLM/trim and mass scripts.

## Materials and printing
- **Panels and fins:** ASA Aero at 240 °C. Panels print solid as modelled (the walls are the CAD walls); fins 1.6 mm wall + 15 %.
- **Elevons:** ASA Aero at 230 °C, 1.6 mm wall + 15 %.
- **Cover:** ABS. **Horn:** PA6-GF.
- **Panel pieces stand span-up** on their joint or split face. Glue the two pieces at the y 318 rib. The rods align them.
- **Per-side masses:**
  - PanelIn ≈ 83 g, PanelOut 56 g, elevon 33 g, fin 24 g
  - Rods 30 g, servo and linkage ≈ 19 g

## Buy list (extra to 5.3)
- 2 × Ø6 mm solid CF rod, 1000 mm (for the TW1 and F3 rods)
- 1 × Ø3 mm CF rod, 1000 mm
- 10 × CA hinges
- 4 × M2 heat-set inserts and 4 × M2 × 6 CSK screws
- 6 × M3 × 10 CSK screws (if not already bought for F3)
- 2 × ES08MD II and 4 ball links + studs, so each panel set keeps its own servo (or move the servos across)
- 2 servo extension leads with connectors at the joint

## Not checked yet
- Fit of the rods through the printed F2 ribs. Drill to 6.2 mm; slip fit.
- Real CLmax: 0.7 is assumed, a guess for a trimmed reflex flying wing. Glide-test by hand first.
- Yaw stability is only estimated from fin volume (Vv ≈ 0.017). Watch for Dutch roll.
- The root joint strength: do the proof test.
