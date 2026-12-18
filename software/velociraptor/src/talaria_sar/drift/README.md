# `talaria_sar.drift` — drift prediction and probability map (Phase 3)

Answers one question: **given where and when someone was last known to be, where
are they probably now?**

It runs [OpenDrift](https://opendrift.github.io)'s Leeway model (the open-source
search-and-rescue drift model from the Norwegian Meteorological Institute),
turns the result into the shared `ProbabilityGrid` type, and draws it on an
interactive map with a time slider.

## Install

OpenDrift is not in `pyproject.toml` yet (Phase 5 merges it in). Install it into
your environment once:

```bash
uv sync
uv pip install -r requirements/phase-3.txt
```

This downloads about 100 packages (roughly 800 MB installed). **A plain
`uv sync` removes them again**, so re-run the second command after any
`uv sync`. `uv run ...` does not remove them.

## Run the demo

```bash
uv run python -m talaria_sar.drift.demo
```

Takes about 15 seconds. It drifts 5000 particles for six hours from the
simulator's reference point east of Singapore, using the simulator's constant
wind and current, and writes:

| File | What it is |
|---|---|
| `out.nosync/drift/map.html` | The interactive map. Open it in a browser (needs internet for the background map). |
| `out.nosync/drift/grids.json` | The series of `ProbabilityGrid`s, exactly as Phase 4 would receive them. |
| `out.nosync/drift/inputs.json` | The `DriftInputs` that produced it. |

Options:

```bash
uv run python -m talaria_sar.drift.demo --category life_raft_deep_ballast --hours 3
uv run python -m talaria_sar.drift.demo --list-categories   # table with OpenDrift's live numbers
uv run python -m talaria_sar.drift.demo --help
```

## Run the tests

```bash
uv run pytest tests/drift
```

89 tests, about 15 seconds (most of it is real OpenDrift runs). Without OpenDrift
installed, the tests that need it skip themselves and the rest still run.

## Use it from Python

```python
from datetime import UTC, datetime, timedelta

from talaria_sar.drift import (
    ConstantCurrent,
    ConstantWind,
    DriftInputs,
    LeewayCategory,
    PointDatum,
    make_probability_grid,
)

last_seen = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)
inputs = DriftInputs(
    datum=PointDatum(lat_deg=1.26, lon_deg=104.12, radius_m=100),  # where, and how sure
    last_known_time_utc=last_seen,  # when
    map_time_utc=last_seen + timedelta(hours=3),  # "where are they at this time?"
    object_category=LeewayCategory.PERSON_UNKNOWN,  # what is drifting
    wind=ConstantWind(speed_mps=6.0, from_deg=45.0),  # wind blows FROM the north-east
    current=ConstantCurrent(speed_mps=0.3, to_deg=250.0),  # water flows TO the west-south-west
)
grid = make_probability_grid(inputs)  # -> talaria_sar.datatypes.ProbabilityGrid
```

### The three functions

| Function | Returns | Use it when |
|---|---|---|
| `make_probability_grid(inputs)` | one `ProbabilityGrid` at `map_time_utc` | you want the map for one moment. **This is the one Phase 4 calls.** |
| `make_probability_grid_series(inputs)` | a list of grids, one every `output_step_minutes`, all on the same bounds | you want the time slider, or to plan ahead |
| `run_drift(inputs)` | a `DriftResult`: every particle's position at every step | you need more than a grid (see "For the search planner" below) |

And `render_probability_map(grids, "map.html", ...)` draws any list of grids.

### What goes into `DriftInputs`

| Field | Meaning | Default |
|---|---|---|
| `datum` | Where they were last known to be: `PointDatum` (a position and an uncertainty radius), `LineDatum` (somewhere along a track) or `AreaDatum` (somewhere inside a polygon) | required |
| `last_known_time_utc` | When they were there | required |
| `map_time_utc` | The moment the map should describe | required |
| `object_category` | What is drifting (next section) | `person_unknown` |
| `wind`, `current` | `ConstantWind` / `ConstantCurrent`, or `ForecastFile` | required |
| `wind_uncertainty_mps`, `current_uncertainty_mps` | Extra random error on the forcing, for when you do not trust the forecast | 0 |
| `n_particles` | How many simulated "possible persons" | 5000 |
| `seed` | Same seed, same map. `None` = different every run | 0 |
| `cell_size_m` | Grid cell size | 50 |
| `bounds` | Fixed grid area. `None` = fitted around the whole run | `None` |
| `smoothing_sigma_cells` | Blur that removes particle speckle. `"auto"`, a number of cells, or 0 for raw counts | `"auto"` |
| `use_landmask` | Particles stop when they reach land | `True` |
| `output_step_minutes` | Spacing of the maps in a series | 30 |

Conventions are the same as the rest of the project: wind direction is where it
blows **from**, current direction is where it flows **to**, 0 = north, 90 = east,
times are UTC with a timezone.

## Leeway categories in plain English

**Leeway** is how much the *wind* pushes a floating object through the water, on
top of the current carrying it along. It depends on how much of the object
sticks out of the water (catches wind) compared with how much is under it
(drags). A life raft sits high and is blown along. A person is almost entirely
under water and barely feels the wind, so for a person **the current usually
matters more than the wind**.

The numbers were measured: people, dummies, rafts and boats were put in the sea
and tracked, mostly by the US Coast Guard (Allen & Plourde 1999, *Review of
Leeway*). OpenDrift ships them as a table of 85 object types. This package
gives friendly names to the 13 most relevant ones; the numbers themselves are
always read from OpenDrift at run time.

"Speed in a 6 m/s wind" below is the average speed *through the water*, straight
downwind, in a moderate breeze (6 m/s is about 12 knots). The current is added
on top. "Spread" is how much individual objects scattered around that average
in the experiments: a big spread means a big, fast-growing search area.

### A person in the water

| Category | Pick it when | Speed in a 6 m/s wind | Spread |
|---|---|---|---|
| `person_unknown` | You only know someone is in the water. **Also use this for a person with no life jacket**: the table has no separate row for that. It is the average of all the person experiments. | 0.06 m/s (1.0 % of wind) | very large (0.12 m/s) |
| `person_lifejacket_upright` | Wearing a vest-style buoyancy aid (kayak or sailing vest, US "PFD type III"), floating upright and awake. Only the head is out of the water, so this is the **slowest** wind drift. | 0.03 m/s (0.5 %) | large (0.08) |
| `person_lifejacket_sitting` | Wearing a proper life jacket (the bulky kind on ships and aircraft, US "PFD type I or II") that tips you onto your back with knees up. | 0.06 m/s (1.6 %, but it only starts moving above about 2.5 m/s of wind) | small (0.02) |
| `person_survival_suit` | Wearing an immersion (survival) suit, floating flat on the back. The buoyant suit holds the whole body at the surface: the **fastest** living-person category, and it slides off to one side of the wind. | 0.11 m/s (1.7 %) | medium (0.04) |
| `person_scuba_suit` | A diver at the surface in a wetsuit, on their back. Sits low in the water. | 0.04 m/s (0.6 %) | medium (0.05) |
| `person_face_down` | Floating face down (unconscious or deceased). Measured with dummies. Keeps moving at about 0.1 m/s even in almost no wind. | 0.17 m/s (1.1 % plus a constant 0.10 m/s) | small (0.03) |

### Rafts and small craft

| Category | Pick it when | Speed in a 6 m/s wind | Spread |
|---|---|---|---|
| `life_raft_deep_ballast` | A modern inflatable life raft with big water-filled bags hanging under it to stop it capsizing. Average over sizes and loads. | 0.19 m/s (3.5 %) | medium (0.06) |
| `life_raft_shallow_ballast` | An older or smaller raft with small ballast pockets and a canopy. | 0.16 m/s (2.7 %) | very large (0.12) |
| `life_raft_no_ballast` | A raft with nothing under it (some aviation and leisure rafts). It skates over the water: the **fastest** raft, and it strays furthest sideways. | 0.22 m/s (3.7 %) | very large (0.12) |
| `sea_kayak` | A kayak with someone lying or sitting on the back, not paddling. | 0.18 m/s | medium (0.04) |
| `surfboard` | Someone lying on a surfboard or paddleboard, not paddling. | 0.12 m/s (1.9 %) | large (0.08) |
| `skiff` | A small open motor boat with a V-shaped hull and a dead engine. | 0.21 m/s (2.9 %) | small (0.03) |
| `drift_buoy` | A marker buoy built to ignore the wind and follow the current. Zero leeway. For testing, and to see where the current alone would take something. | 0 | 0 |

To put those speeds in perspective: 0.06 m/s is about 200 m per hour, 0.2 m/s is
about 700 m per hour. A 0.3 m/s current moves everything about 1 km per hour.

Any of OpenDrift's 85 object keys also works directly, for example
`object_category="LIFE-RAFT-DB-14"` (a heavily loaded 4-14 person raft).

### Three things about the model that are worth knowing

1. **Objects do not drift straight downwind.** Each one settles a little to the
   left or right of the wind and occasionally flips sides ("jibes"). Half the
   particles start left, half right, which is why the cloud widens sideways.
2. **`person_unknown` spreads in every direction, including a little upwind.**
   Its scatter (0.12 m/s) is twice its average speed (0.06 m/s). That is the
   model saying "we really do not know how this person drifts", not a bug. If
   you learn anything about the person (life jacket? conscious?), a more
   specific category shrinks the search area a lot.
3. **The cloud's average moves a bit faster than the table says** for
   `person_unknown` (about 20 % in the tests). OpenDrift re-draws any particle
   whose wind factor would be negative, which removes the slowest ones.

## How to read the map

Cells are coloured by **containment band**, not raw probability:

- Sort the cells from most to least likely and walk down the list, adding up
  probability.
- The **darkest** band is the cells passed before reaching 25 %: the smallest
  patch of sea that holds a quarter of the chance of finding the person.
- Then 25-50 %, 50-75 %, 75-90 % and 90-99 %, each lighter. The last 1 % is not
  drawn.

So "search the dark cells first" is the right reading at every time step, and
the growing coloured patch shows the uncertainty growing. (Colouring by raw
probability fades to nothing as the cloud spreads.) Move the pointer over a cell
to read its actual probability. The panel shows the area of the 50 % and 90 %
regions, the most likely cell, and how much probability has left the grid.

The black dot is the last known position, the dashed circle its uncertainty,
the dashed line the path of the cloud's centre, and the dotted box the edge of
the grid.

## Real wind and current forecasts

`ForecastFile` reads NetCDF files (or OPeNDAP URLs) through OpenDrift:

```python
from talaria_sar.drift import ForecastFile

inputs = DriftInputs(
    ...,
    current=ForecastFile(
        source="data/currents.nc",
        variable_names={"utotal": "x_sea_water_velocity", "vtotal": "y_sea_water_velocity"},
    ),
    wind=ForecastFile(
        source="data/wind.nc", variable_names={"ugrd10m": "x_wind", "vgrd10m": "y_wind"}
    ),
)
```

The file must cover the search area and the whole time span, or you get a clear
error. `variable_names` is only needed when the file does not label its
variables the standard ("CF") way. You can mix: a current file with a constant
wind, or the other way round.

**What has been tested:** the file-reading path, with a small made-up NetCDF
file written by the tests. **What has NOT been tested: any real forecast
download.** The recipes below are a starting point, not verified commands.

### Currents: Copernicus Marine (needs your own free account)

1. Create an account at <https://data.marine.copernicus.eu> (free). You have to
   do this yourself.
2. Log in once on this laptop (it asks for your username and password and
   stores them in your home folder): `uv run copernicusmarine login`
3. Download a small box around the search area:

```bash
uv run copernicusmarine subset --dataset-id cmems_mod_glo_phy_anfc_merged-uv_PT1H-i --variable utotal --variable vtotal --minimum-longitude 103.5 --maximum-longitude 104.7 --minimum-latitude 0.8 --maximum-latitude 1.8 --start-datetime 2026-11-15T00:00:00 --end-datetime 2026-11-16T00:00:00 --maximum-depth 1 --output-directory data --output-filename currents.nc
```

That dataset is the hourly "merged" surface current from the global forecast
(general circulation + tides + wave drift, about 9 km cells). The dataset ID
exists in the Copernicus catalogue; the variable names `utotal` / `vtotal` come
from the product's description and **were not confirmed by a download**. Run
`uv run copernicusmarine describe --contains cmems_mod_glo_phy_anfc_merged-uv`
to check.

### Wind: NOAA GFS (no account)

NOAA switched off the OPeNDAP service that OpenDrift examples used to read GFS
from (February 2026). GFS now comes as GRIB2 files from
<https://nomads.ncep.noaa.gov> ("grib filter", pick the 10 m U and V wind for a
small box). **This package does not read GRIB files yet.** Two ways forward,
neither tested here:

- Convert the GRIB file to NetCDF first (`xarray` with the `cfgrib` package,
  which also needs the `eccodes` library), then use `ForecastFile`.
- Use a NOAA ERDDAP server that re-serves GFS as NetCDF, where the variables
  are called `ugrd10m` and `vgrd10m`.

Until then, a constant wind typed in from a forecast website is a reasonable
stand-in for a search lasting a few hours.

## For the search planner (Phase 4)

A grid alone cannot be updated properly after a search, because the probability
has to keep drifting. The particles can. `run_drift` returns them:

```python
from talaria_sar.drift import run_drift

result = run_drift(inputs)
result.lat_deg, result.lon_deg  # arrays [particle, time step]
result.times_utc  # one time per step
result.weights  # one per particle, add up to 1

# After a search that found nothing: lower the weight of the particles that were
# inside the searched area at the time (Bayes: multiply by 1 - chance of spotting).
searched = result.with_weights(new_weights)
searched.grid_at(-1)  # every later map now reflects that search
```

Helpers for reading grids: `cell_centres(grid)` (lat/lon of each row and
column), `most_likely_cell(grid)`, `containment_area_km2(grid, 0.9)`,
`grid_shape(bounds, cell_size_m)`.

**Grid geometry:** rows split the latitude range evenly, columns split the
longitude range evenly, row 0 is south, column 0 is west. Cells are square to
within a fraction of a percent for areas up to tens of km.

## Assumptions and limits

- **Not validated against any real drift.** The physics is OpenDrift's; this
  package was checked against OpenDrift's own coefficient table, not against the
  sea.
- **The Singapore Strait is a hard case.** Tidal currents there are strong and
  reverse every few hours. A constant current is wrong after an hour or two,
  and the global forecast (9 km cells) is too coarse for the narrow parts.
- **Coastline is OpenDrift's built-in world coastline (GSHHG).** Small islands,
  reclaimed land and breakwaters may be missing or misplaced.
- **Leeway coefficients come from open-ocean trials**, mostly in winds up to
  about 15 m/s. They are used as they are.
- **Everyone starts at the last known time.** A line datum means "unknown
  position along the track", not "fell off at an unknown time".
- **The blur can smear probability onto land** next to a coast, and it will
  soften the sharp edges of a searched area. Set `smoothing_sigma_cells=0` when
  exact counts matter. The `"auto"` amount uses a tuning factor
  (`AUTO_SMOOTHING_FACTOR = 0.5` in `grid.py`) that is a judgement call.
- **Positions are stored by OpenDrift as 32-bit numbers:** about 1 m of rounding
  near Singapore. Irrelevant for 50 m cells.
- **Licence:** OpenDrift is GPL-2. Fine for our own use; it matters if Talaria
  ever ships this software to someone else.

## Files

| File | Job |
|---|---|
| `api.py` | `make_probability_grid`, `make_probability_grid_series` |
| `inputs.py` | `DriftInputs` and the datum / wind / current types |
| `categories.py` | Friendly category names mapped to OpenDrift's table |
| `forcing.py` | Builds OpenDrift "readers" for constant values and forecast files |
| `model.py` | Runs OpenDrift Leeway, returns `DriftResult` |
| `grid.py` | Particles to `ProbabilityGrid`, plus grid helpers (no OpenDrift needed) |
| `map.py` | The Folium map with the time slider |
| `demo.py` | The one-command demo |
