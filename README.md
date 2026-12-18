# Hermes

**A single-EDF, tailless, 3D-printed drone built to beat the battery-EDF speed record.**

Hermes is my self-built fixed-wing drone: a blended-wing / ogee planform with elevons and one electric ducted fan. It's an individual project under the Talaria name.

- **Goal:** beat the Guinness World Record for the fastest ducted-fan, battery-powered RC model aircraft (492.4 km/h).
- **Target:** 519 km/h (144 m/s, about Mach 0.42).
- **Also:** a fast, cheap, reusable high-speed test platform.

This repo is my engineering log. It has the CAD for every version, the analysis, the launcher and test rigs, the software and the media, so you can see how the design got to where it is.

> Hermes started in **August 2026**. This repo was only created in **December 2026**, when I moved everything onto GitHub, so the commit dates are later than the work. See [ABOUT_THIS_REPO.md](ABOUT_THIS_REPO.md).

![Spearhead 5.0 render](media/renders/spearhead-5.0/01_hero_front34.png)

## Where things are

| Folder | What's in it |
|---|---|
| [`LOG.md`](LOG.md) | **Start here.** The engineering log, month by month. |
| [`cad/`](cad/) | Airframe CAD for every version (STEP / STL), print plates, desk model |
| [`xflr5/`](xflr5/) | XFLR5 planes, sliced airfoils, analysis settings, screenshots |
| [`calcs/`](calcs/) | Design calcs: concept study data, links to the mass/CG/trim scripts |
| [`cfd/`](cfd/) | OpenFOAM work (still learning; no cases here yet) |
| [`electronics/`](electronics/) | Avionics and propulsion parts list |
| [`launcher/`](launcher/) | Bungee rail launcher: CAD, Fusion scripts, drawings, BOM |
| [`tests/`](tests/) | Thrust stand TS2 and test photos |
| [`software/`](software/) | Hermes Designer, search-and-rescue software, detection, website, render pipeline |
| [`media/`](media/) | Renders, photos, reveal videos, logos |
| [`docs/`](docs/) | Research write-ups and references |

## The aircraft (current: Spearhead 5.x)

| | |
|---|---|
| Layout | Tailless, blended wing / ogee planform, elevons, single EDF |
| Wing section | NACA 64A009 |
| Structure | Internal rib/spar cage with CF spars. CFRP airframe planned |
| Static margin target | 8–10 % MAC (MAC 139.9 mm) |
| Manufacture | Printed on a Bambu H2S: parts ≤ 240 mm, slide-in joints, heat-set inserts. CF-PLA, ASA Aero, ABS |
| First-flight power | Spare FMS 90 mm EDF |
| Speed-run power | Schübeler DS-51-DIA HST + DSM4341 on 12S (2 × 6S) |
| Flight controller | Matek F405-WMN |
| Launch | Angled bungee rail launcher |

## Version history

Hermes 0.0 → Hermes B → Spearhead 2.0 (chined 55° delta) → Spearhead 3.0 (ogee LE) → Spearhead 4.0 → **Spearhead 5.0 (current built airframe)** → 5.1, 5.2A/B → 5.5 EB1 (one elevon and one servo per side).

Hermes 2.0 (twin EDF) was explored and dropped. The full story is in [`LOG.md`](LOG.md), and the CAD for each version is in [`cad/airframe/`](cad/airframe/).

## Where it's at (December 2026)

All the first-flight parts are in hand and I'm assembling at the school lab.

| When | What |
|---|---|
| Dec 2026 – Feb 2027 | First flights, Singapore |
| From Feb 2027 | Higher-speed testing, Australia |
| Mar – Jun 2027 | Prototype 2 |
| Dec 2027 – Jun 2028 | Record attempt, Sydney, under CASA rules |

## Tools

Fusion 360 · XFLR5 · OpenFOAM (learning) · Python · a design spreadsheet with a constraint analysis tab · Bambu H2S

## More

Website: https://talaria-uav.vercel.app/
