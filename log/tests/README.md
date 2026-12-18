# Test log

One file per test: `YYYY-MM-DD_gate_short-name.md` (e.g. `2026-12-20_G1_failsafe.md`), copied from [`_template.md`](_template.md).

Tests follow the gated plan. I don't move to the next gate until the last one passes.

| Gate | Test | Pass criteria | Status | Log |
|---|---|---|---|---|
| G1 | Bench: FC setup, link bind, failsafe | Failsafe triggers when the transmitter is off | Not done | |
| G2 | Bench: servo directions, throws, free play | Free play ≤ 0.2°; correct directions | Not done | |
| G3 | CG + mass check | CG within target static margin; mass recorded | Not done | |
| G4 | Radio range test | Full control at walk-away range | Not done | |
| T1 | Thrust stand: FMS 90 mm on 6S | Thrust, current, temperatures logged | Not done | |
| T2 | Thermal check after a full-power run | ESC, connectors, pack in limits; PLA parts < 55 °C | Not done | |
| L1 | Launcher: dummy-mass shots | Exit speed ≥ 1.2 Vs | Not done | |
| F1 | First flight, low speed | Stable, trims OK, lands intact | Not done | |
| F2 | Speed step ≈ 40 m/s | No flutter or buzz; temperatures OK | Not done | |
| F3 | Speed step ≈ 60 m/s | Same + data logged | Not done | |
| F4 | Speed step ≈ 80 m/s | Same | Not done | |
| F5 | Speed step ≈ 100 m/s (5 psi airspeed sensor) | Same; elevon throws limited | Not done | |
| F6 | Speed step ≈ 120 m/s (record power system) | Same | Not done | |
| F7 | Speed step ≥ 144 m/s: record rehearsal | Two-direction runs, calibrated timing | Not done | |

Test rigs are in [`tests/`](../../tests/).
