# Technology and pre-design research

The research behind Hermes' layout: why a fixed wing, why an enclosed fan, and what that costs.

---

## 1. Fixed wing vs multirotor: the physics

It all comes down to one fact: a wing makes lift almost for free once it moves, while a rotor pays for every newton of lift by pushing air down.

- **Hovering rotor:** ideal power grows with thrust^1.5 and shrinks only with √(disk area).
- **Fixed wing in level flight:** only pays for drag, D = W / (L/D).

A small fixed wing with L/D of 8–15 needs several times less power to stay up than a multirotor of the same mass.

| Factor | Fixed wing | Multirotor | VTOL hybrid |
|---|---|---|---|
| Endurance (small, approx.) | 1–3 h electric; 6–20+ h on fuel | 20–45 min | 1–2 h electric |
| Range | Long; scales with L/D | Short; energy burnt hovering | Medium |
| Cruise speed | High; set by thrust and drag | Low; high dash costs huge energy | Medium |
| Hover | No (must orbit) | Yes | Yes, power-hungry |
| Launch / recovery | Runway, catapult, **bungee rail**, hand, net, parachute | Anywhere | Anywhere |
| Wind | Handles strong wind well at speed | Struggles | Vulnerable in transition |
| Power loss | Can glide | Quad falls | Complex failure modes |

Endurance figures are approximate industry ranges.

**Where EDF and jet fixed wings sit:** at the fast end. They trade efficiency for speed, so they suit short, fast flights rather than long endurance. Fast multirotors exist too, but they buy speed with very short flight times.

**Why this matters for Hermes:** speed is the whole point, so a fixed wing is the only sensible layout. The cost is launch and recovery, hence the bungee rail and a parachute.

## 2. Why enclose everything

Hermes buries its fan in a duct and everything else in a smooth skin.

**What enclosure gets you:**
- **Drag and speed.** At 144 m/s the dynamic pressure is ~12.7 kPa, so every bump costs thrust. This is the main reason.
- **Handling safety.** No exposed spinning blades near people.
- **Environment.** Rain and spray don't reach the electronics.
- **Crash survivability.** With nothing sticking out, a parachute- or belly-recovered airframe gets reused.
- **Noise.** The duct and fairings change and can reduce fan noise.

**What enclosure costs:**
- **Heat.** Trapped ESCs and batteries overheat, and PLA softens near 55–60 °C. I need ducted cooling, or heat-sinking into the duct flow, plus PETG-CF / PA-CF near hot parts.
- **Antennas.** Carbon fibre blocks radio. A CFRP airframe needs RF-transparent (glass-fibre) panels over the antennas and GPS.
- **Access, mass and cost.** Every hatch adds weight and failure points.

## 3. Hermes: real strengths, honest weaknesses

| Strengths | Weaknesses to plan around |
|---|---|
| **Enclosed fan:** safer, lower drag at speed | **Endurance:** EDFs are inefficient at low speed; flights of minutes at full power |
| **Electric:** low heat, no fuel logistics, instant restart | **Needs launch and recovery:** every flight needs the rail and a landing plan |
| **Very low cost per airframe:** S$587 of electronics plus printed parts | **Speed headline:** a propeller-driven battery drone set a 727 km/h record in Nov 2026; my ducted-fan category is still distinct |
| **Fast iteration:** printed airframe, parametric Fusion model, XFLR5 / CFD loops | **Structure at 12.7 kPa:** printed parts risk flutter, hence the step-by-step speed build-up |
| **Portable rail launch:** a car-boot bungee rail | **No payload volume yet:** useful missions need room for sensors |

## 4. Design decisions this research drove

- **Fixed wing, not multirotor:** speed and wind tolerance. Endurance is the price.
- **Enclosed EDF:** drag at 12.7 kPa first, safety second.
- **Electric, not turbojet:** no fuel or heat plume, cheap, and fits the EDF record category.
- **Bungee rail plus parachute:** portable, and standard practice for small fixed wings.
- **Step-by-step speed build-up (40 → 144 m/s):** flutter and pitch sensitivity at speed.
- **Heat-resistant filaments near hot parts:** PLA's 55 °C limit.

## Sources

- Rotor momentum theory and fixed-wing drag: standard aerodynamics texts (see [`docs/references.md`](../docs/references.md))
- Press reports on the 727 km/h battery-electric speed record (Nov 2026)
