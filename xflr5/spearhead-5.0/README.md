# Hermes Spearhead 5.0 → XFLR5

All geometry was sliced directly from `Hermes_Spearhead5.0.stl` (units mm, STL origin kept: nose at x=0).

## Files
| File | What it is |
|---|---|
| `foils/*.dat` | 24 real airfoil sections cut from the STL: 23 wing stations (y=64.2 → 249.9 mm) + 1 fin section |
| `Hermes_Spearhead5.xml` | Plane: wing + twin canted fins + fuselage/EDF nacelle body |
| `Hermes_Spearhead5_noBody.xml` | Same plane without the body (identical VLM results; lighter to work with) |
| `T1_144ms_VLM2-ring_viscous.xml` / `T1_144ms_VLM1-horseshoe_viscous.xml` | Fixed-speed analyses at 144 m/s, ring-vortex and horseshoe VLM, with extra drag for parts VLM can't model |
| `T1_30ms_*.xml` | Same at 30 m/s (launch / low speed) |
| `verification_overlay.png` | Model rebuilt from the XML, drawn over the STL |

## Steps in XFLR5
1. **File → New project**, then **File → Open** and select *all* `.dat` files in `foils/`.
2. **Foil direct analysis → Analysis → Batch analysis**: select all foils, Type 1, Re list
   50 000, 100 000, 200 000, 400 000, 700 000, 1 000 000, 1 500 000, 2 000 000, 3 000 000, 4 500 000;
   α −6° → 12°, step 0.5°; Ncrit 9. (At 144 m/s the wing runs at Re 0.75–4.3 M and the fins at 0.44–1.2 M. At 30 m/s it's 0.16–0.9 M.)
   If you skip a Re range, the viscous VLM will report "point out of flight envelope".
3. **Module → Wing and Plane Design → Plane → Import plane from XML** → `Hermes_Spearhead5.xml`.
4. Import the analysis XMLs (Polars/Analysis menu → import analysis from XML). If your version has no import option, define a Type 1 polar by hand using the values below.
5. Run α −4° → 12°. The drag polar, CL–α, Cm–α and L/D graphs come out of the same run.

## Analysis settings (if entering by hand)
- Type 1 fixed speed, VLM (ring = VLM2, or tick "Horseshoe vortex" = VLM1), viscous, ρ = 1.225 kg/m³, ν = 1.5e-5 m²/s
- Reference: planform. S = 0.13676 m², b = 0.4998 m, MAC = 0.3356 m
- Extra drag (area m² × coef):

| Item | 144 m/s | 30 m/s | Basis |
|---|---|---|---|
| Fuselage + EDF nacelle skin friction | 0.2134 × 0.00416 | 0.2134 × 0.00554 | Wetted area from the STL; turbulent Cf (Re_L, Mach-corrected) × Raymer form factor (fineness 5.89) |
| Carry-through overlap (negative) | 0.0575 × -0.0036 | 0.0575 × -0.0045 | Removes the profile drag XFLR5 puts on the wing strip *inside* the fuselage (y = 0–64.2), so it isn't counted twice |
| Elevon horns, servo arms, pushrods (×2) | 0.000187 × 1 | same | Exposed frontal area measured from the STL, Cd≈1 (pushrods half-shielded) |
| Nose probe (2.8 mm rod, 38 mm long) | 0.0000102 × 1 | same | Flat-ended rod |

## Where each STL part goes
- **Wing** (strakes, inner panels, outer panels, elevons, tip caps): 23 sections plus a centreline root. The curved ogee LE is followed to within 0.4 mm, and planform area matches to 0.03%. Dihedral and twist are 0 (measured |twist| < 0.03°, which is mesh tolerance). The wing is carried through the fuselage from y = 0–64.2 using the root section, as XFLR5 requires.
- **Elevons**: y = 140–238 mm, hinge line x = 606 mm. They're modelled at 0° deflection; the hinge-gap notches are faired over so XFoil converges. To deflect them, use **Foil → Set flap** on the foils from `HS5_y140p0` outward, with hinge at x/c = (606 − LE)/chord. LE and chord for each station are in the plane editor.
- **Twin fins**: canted 18.02° outboard, root chord 121.0 mm, tip chord 45.8 mm, span 79.7 mm along the cant, 6.98% symmetric section. The root starts on the wing mean plane (z = 0), as VLM needs.
- **Fuselage / EDF nacelle / intake / exhaust / probe / linkages**: VLM is a thin-surface method and XFLR5 never puts a body into VLM1/VLM2 (in the panel method the default is "ignore body panels"). Their drag is carried by the extra-drag terms above. The body in the XML is the exact outer mould line, for the 3D view and for panel-method experiments.

## Limits
- VLM is incompressible. 144 m/s is Mach ≈ 0.42, so expect real CL-slope and drag to be a few % higher (Prandtl–Glauert factor ≈ 1.10 on CLα).
- Intake and exhaust flow (ram drag, spillage) belong in the thrust accounting, not in the airframe polar.
- No mass or inertia has been entered. Type 1 drag polars don't need it, but Type 2 (fixed lift) and stability (Type 7) runs do: add your measured mass and CG in Plane → Edit inertia.
