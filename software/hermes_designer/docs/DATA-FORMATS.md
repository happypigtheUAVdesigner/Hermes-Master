# Imported data formats

All imports are plain CSV (comma, semicolon or tab separated). Lines starting with `#` are comments.
A file with any malformed line is rejected with the line number; nothing is guessed or silently skipped.

## Thrust versus airspeed (Propulsion & electrical page)
Full-throttle thrust measured or published at several airspeeds.

| Column | Meaning | Required |
|---|---|---|
| `V_mps` or `V_kmh` | airspeed | yes (one of them) |
| `T_N` or `T_kgf` | full-throttle thrust | yes (one of them) |
| `P_elec_W` | electrical input power at that point | optional |
| `I_A` | pack current at that point | optional |

Rules: speeds strictly increasing, no duplicates, thrust/power/current ≥ 0, at least two rows.
Stored with name, source, date and whether the data already includes installation losses (if not, the
installed-thrust factor k_inst is applied). Between points the thrust is interpolated linearly; outside the
range it is extrapolated linearly and every result there is flagged "extrapolated". Current and power at a
data point are still estimated from the fan + battery model (labelled "model").

```
# DS-51-DIA HST, 12S, bench + wind tunnel (example)
V_kmh,T_N,P_elec_W,I_A
0,52.1,5480,123
100,41.0,5390,121
300,27.5,5300,118
520,16.0,5200,115
```

## Stability results (Stability & trim page)
Paste AVL "ST" output or an XFLR5 stability log. Read: AVL `Xnp =`, `CLa =`, `Cma =`, `CL<ctl> =`, `Cm<ctl> =`,
`Xref =`, `Cref =`; XFLR5 `Neutral Point position =`. Give the station of the file's coordinate origin measured from
the nose datum and the file length unit. AVL control derivatives are per degree (AVL convention) and are converted.
`Cmtot` is not imported as Cm₀ (it is the moment at the analysed condition, not the zero-lift moment).

## Airfoil polar (Geometry & airfoils page)
```
# Re: 500000          ← optional here if entered in the form
# Mach: 0
# source: XFOIL 6.99, Ncrit 9
alpha,Cl,Cd,Cm        ← alpha in DEGREES; Cd and Cm optional
-4,-0.44,0.0071,0.000
0,0.00,0.0052,0.000
4,0.44,0.0070,0.000
```
Separators: comma, semicolon or tab. Alpha must strictly increase; Cd ≥ 0; at least three rows. The Reynolds number is
required (form or `# Re:` line). The original text is stored unchanged with the polar. A polar at the same Re and Mach
replaces the existing one only after confirmation.

## Planform stations (project file, `planform.stations`)
`[{ "y": 0, "xLE": 0.30, "c": 0.26, "z": 0, "twist": 0, "airfoil": "naca64a009", "body": true }, …]` — metres and
radians, y increasing outboard from 0 at the centreline, `body` marks the panel outboard of that station as centre-body.

## Project file (JSON, schema 3, calculation model 1.0.0)
Top level: `schema` (3), `modelVersion`, `project` {name, version, description, created, modified, notes, tags},
`inputs` {id: {value (SI, radians), status, source, ref, date, notes, uncertainty {low, high} | null, validity, config}},
`units` {id: display unit}, `components[]` (mass, position, dimensions, shape, zones, travel, status, source),
`cases[]` (loading configurations), `activeCase`, `layout`, `analysis`, `mission`, `propulsion` (incl. imported
thrust data), `packaging` (centre-body), `planform`, `airfoils` (polars with original text), `structure`,
`requirements` {manual: {id: {status, evidence, date}}, notes: {id: text}}, `trades` {defs: [{id, name,
type: sweep|map|tornado, vars: [{id, min, max, n}], outputs[], objectives: [{out, sense}], constraints: [{out, op, value}]}]}
(values SI), `uncertainty` {items: [{var, kind, mode: rel|abs|mac, low, high, basis, on}] | null (defaults)},
`variants[]` {id, name, created, note, modelVersion, design: {the design sections}}, `stability`, `meta`.
Derived results are never stored. Files with an older `modelVersion` are upgraded on load (every change is listed);
schema 2 files are migrated after a backup.
