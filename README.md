# Hermes

**A single-EDF, tailless, 3D-printed drone built to beat the battery-EDF speed record.**

Hermes is my self-built fixed-wing drone: a blended-wing / ogee planform with elevons and one electric ducted fan. It's an individual project under the Talaria name.

- **Goal:** beat the Guinness World Record for the fastest ducted-fan, battery-powered RC model aircraft (492.4 km/h).
- **Target:** 519 km/h (144 m/s, about Mach 0.42).
- **Also:** a fast, cheap, reusable high-speed test platform.

![Spearhead 5.0 render](media/renders/spearhead-5.0/01_hero_front34.png)

## How this repo started

**Hermes did not start when this repo was created.** I started the project in **August 2026**. This repo was created on **17 December 2026**, when I moved the whole project onto GitHub.

Until then, Hermes lived in folders on my computer: Fusion 360 models, XFLR5 analyses, my design spreadsheet, photos, videos and notes. In December 2026 I transferred all of it here (design data, photos, files and progress records) so it's easier to access, review and share in one place.

Because everything was uploaded at once, the commit dates on GitHub say December 2026, not when each piece of work was actually done. Git records when a file was *added to the repo*, not when it was made. I haven't altered any commit dates. The real history is in the [timeline](#timeline) below and in the [engineering log](log/).

A few things are left out on purpose:
- Secrets and private documents (funding, admin, sponsor lists).
- Other people's books and papers (listed in [`docs/references.md`](docs/references.md) instead).
- Software libraries that can be reinstalled.
- The thousands of raw render frames behind the videos.

## What's in this repo

| Folder | What's in it |
|---|---|
| [`log/`](log/) | **Start here.** The engineering log: one file per month, plus build, test and design-decision logs |
| [`cad/`](cad/) | Airframe CAD for every version (STEP / STL), print plates for the Bambu H2S, desk model |
| [`research/`](research/) | [Technology and pre-design research](research/pre-design-research.md): fixed wing vs multirotor, why everything is enclosed, strengths and weaknesses |
| [`xflr5/`](xflr5/) | XFLR5 planes, airfoils sliced from the CAD, analysis settings, screenshots |
| [`calcs/`](calcs/) | Concept-study data, and links to the mass, CG, trim and drag calcs |
| [`cfd/`](cfd/) | OpenFOAM work (still learning; no cases yet) |
| [`electronics/`](electronics/) | Avionics and propulsion parts |
| [`launcher/`](launcher/) | Bungee rail launcher: CAD, Fusion scripts, drawings, budget BOM |
| [`tests/`](tests/) | Thrust stand TS2: CAD, generator script, renders, photo |
| [`software/`](software/) | Hermes Designer, search-and-rescue software, detection, website, render pipeline |
| [`media/`](media/) | Renders, build photos, reveal videos, logos |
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
| Launch | Angled bungee rail: 4040 V-slot, 700 mm segments, pulley-driven lower carriage, fits in a car boot |

## Version history

Hermes 0.0 → Hermes B → Spearhead 2.0 (chined 55° delta) → Spearhead 3.0 (ogee LE) → Spearhead 4.0 → **Spearhead 5.0 (current built airframe)** → 5.1, 5.2A/B → 5.5 EB1 (one elevon and one servo per side).

Hermes 2.0 (twin EDF) was explored and dropped. The CAD for each version is in [`cad/airframe/`](cad/airframe/).

## Timeline

| When | What |
|---|---|
| ~Apr 2026 | Started teaching myself aerodynamics theory |
| ~Jul 2026 | Started designing drones |
| **Aug 2026** | **Hermes starts**: first designs in Fusion 360 |
| Aug – Dec 2026 | Design iterations from Hermes 0.0 to Spearhead 5.5 EB1 |
| Dec 2026 | All first-flight parts in hand; assembling at the school lab. Project moved to GitHub |
| Dec 2026 – Feb 2027 | First flights, Singapore |
| From Feb 2027 | Higher-speed testing, Australia |
| Mar – Jun 2027 | Prototype 2 |
| Dec 2027 – Jun 2028 | Record attempt, Sydney, under CASA rules |

## Tools

Fusion 360 · XFLR5 · OpenFOAM (learning) · Python · a design spreadsheet with a constraint analysis tab · Bambu H2S

## More

Website: https://talaria-uav.vercel.app/
