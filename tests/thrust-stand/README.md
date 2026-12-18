# Hermes thrust stand TS2: universal cradle + kitchen scale

A bell-crank lever stand. The fan sits on a rocker that pivots on an 8 mm axle in two 608 bearings. Thrust tips the rocker forward, and an arm presses an M6 foot down onto any ordinary kitchen scale sitting in the printed tray.

**Thrust = tared scale reading × 2.0** with the foot in the `x2.0` hole, or **× 1.5** in the `x1.5` hole.
The thrust axis is 110 mm above the pivot; the feet are at 220 mm and 165 mm.

## Swapping motors
The rocker has one fixed **Ø136 cradle**. Each fan gets its own small printed set:

| Part | What it does |
|---|---|
| A1 / A2 adapter halves | Bore = casing OD + 2 × liner. Keyed into the cradle, with lips on both sides so it can't slide. |
| B bellmouth | Throat = casing ID, elliptic lip. Slips over the casing front and is held with a hose clamp. |
| N nozzles (×3) | Slip over the casing rear, 90 mm long with a smooth contraction. Exits default to 80 / 73 / 66 % of the casing ID. |
| C cal plug | Replaces the bellmouth for calibration and puts a string eye exactly on the thrust axis. |

The thrust axis never moves, so the ×1.5 / ×2.0 factors are the same for every fan. Only that set is reprinted for a new motor.

**Range:** casing OD up to **128.7 mm**, casing length ≥ **40 mm**. The size sweep checked 56, 69, 76, 86, 98, 116 and 128 mm OD fans with no interference. Below about 40 mm the bellmouth/nozzle sleeves and the clamp band can't all fit on the casing; the script refuses those sizes.

### Adding a fan
Measure the casing outer diameter, the inner (duct) diameter at both ends and the casing length, then run:
```
python3 stand.py --add MyFan70 76 70 70 --noz 60 56 52 --mass 250 [--tabs]
```
Arguments are OD, ID and length in mm. `--noz` is optional (default 80/73/66 % of ID). `--tabs` cuts relief in the split plane for side mounting tabs. `--mass` is the fan mass in grams, used only for the preload check.
The fan is saved to `fans.json`, its STLs go to `STL/fans/MyFan70/`, and the interference report goes to `checks_MyFan70.txt`. Needs `pip install cadquery`.

## Print (PETG preferred, CF-PLA OK; 240 mm bed)
| Part | Qty | Orientation | Notes |
|---|---|---|---|
| TS2-01 Base | 1 | flat | 4 walls, 30 % gyroid |
| TS2-02/03 Towers | 1+1 | foot down | 5 walls, 40 % (bearing pocket must be round) |
| TS2-04 Rocker | 1 | hub down, cradle open up | 5 walls, 40 % |
| TS2-05 Cradle cap | 1 | ears down | 4 walls |
| TS2-06 Lever arm | 1 | flat side down | 5 walls, 40 % |
| TS2-11 Scale tray | 1 | flat | 3 walls |
| TS2-13/14 Pulley post + wheel | 1+1 | foot down / flat | calibration only |
| Fan set A1/A2 | 1+1 | lips flat on the bed | 4 walls |
| Fan set B, N, C | 1 each | sleeve end down | 3 walls; brim for the bellmouth |

## Hardware
- 3 × 608 bearings, Ø8 × 150 steel rod, 2 × Ø8 shaft collars, 2 × M8 washers (spacers between rocker and towers), 2 × M4 × 6 grub screws
- M5 bolts + nuts: 8 × 20 (towers), 4 × 35 (cradle), 4 × 50 (arm to hub), 2 × 12 (tray), 2 × 16 (pulley post); M8 × 30 + nut (pulley axle)
- Foot: M6 × 70 threaded rod, M6 jam nut, M6 **acorn nut** as the contact tip
- 2 × worm-drive hose clamps sized for the sleeve OD (casing OD + 8.4 mm)
- 1 mm rubber strip (old bike inner tube) 44 mm wide, lining the adapter bore
- Optional: nuts or lead in the ballast pocket if the reading jitters

## Use
1. Clamp the base and tray to the bench with screws or G-clamps. Tie a safety tether from the loop on top of the cap to the bench.
2. Mount the ESC on the arm with zip ties. Run the battery leads in a slack loop that comes off along the pivot axle line, so cable stiffness has almost no lever arm.
3. Wind the foot down until the arm is level and the foot just loads the scale (preload is about 150–200 g). **Tare.**
4. Run up the throttle. Multiply the reading by 2.0 (or 1.5). Film the scale with your phone to read peaks.
5. Max thrust ≈ (scale capacity − preload) × factor. That is about 9.7 kg on a 5 kg scale at ×2.0, which covers the DS-51 on 12S (≈ 5.3 kgf).

## Calibrate (once per new set-up)
Swap the bellmouth for the cal plug and bolt the pulley post to the tray lip. Run braided line from the plug's eye, over the pulley, and down to a known mass. The tared reading × factor should equal that mass. **Remove the post before running the fan.**

## Assumptions to verify
- DS-51 casing ID 93 and side tabs in the axis plane are assumed. Measure them and re-run `--add` if they differ.
- If a fan has mounting tabs or flanges under the bellmouth/nozzle sleeves, trim the sleeves or skip that part.
- Kitchen scales with "zero tracking" slowly drift a steady load back to zero. Test with a known weight held for 30 s before trusting long runs.
