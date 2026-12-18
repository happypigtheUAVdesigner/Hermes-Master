"""One-command demo of the drift model.

    uv run python -m talaria_sar.drift.demo

A person is reported in the water at the simulator's reference point (open sea
east of Singapore). The demo drifts 5000 particles for six hours in the same
constant wind and current the Phase 0 simulator uses, then writes:

    out.nosync/drift/map.html     the interactive map (open it in a browser)
    out.nosync/drift/grids.json   the ProbabilityGrid series, as Phase 4 would get it
    out.nosync/drift/inputs.json  the DriftInputs that produced it

Try other objects and durations:

    uv run python -m talaria_sar.drift.demo --category life_raft_deep_ballast --hours 3
    uv run python -m talaria_sar.drift.demo --list-categories
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import timedelta
from pathlib import Path

from talaria_sar.drift.categories import category_title, print_category_table
from talaria_sar.drift.grid import containment_area_km2, most_likely_cell
from talaria_sar.drift.inputs import ConstantCurrent, ConstantWind, DriftInputs, PointDatum
from talaria_sar.drift.map import render_probability_map
from talaria_sar.drift.model import run_drift
from talaria_sar.sim.config import SimConfig


def build_inputs(args: argparse.Namespace) -> DriftInputs:
    """The demo scenario: the simulator's place, time and weather (all ASSUMPTIONS there)."""
    config = SimConfig()
    return DriftInputs(
        datum=PointDatum(
            lat_deg=config.origin_lat_deg,
            lon_deg=config.origin_lon_deg,
            radius_m=config.last_known_error_m,
        ),
        last_known_time_utc=config.start_time_utc,
        map_time_utc=config.start_time_utc + timedelta(hours=args.hours),
        object_category=args.category,
        wind=ConstantWind(speed_mps=config.wind_speed_mps, from_deg=config.wind_from_deg),
        current=ConstantCurrent(speed_mps=config.current_speed_mps, to_deg=config.current_to_deg),
        n_particles=args.particles,
        seed=args.seed,
        output_step_minutes=args.step_minutes,
        cell_size_m=args.cell_size,
        use_landmask=not args.no_land,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Drift probability map demo (OpenDrift Leeway).")
    parser.add_argument("--category", default="person_unknown", help="what is drifting")
    parser.add_argument("--hours", type=float, default=6.0, help="how long it drifts")
    parser.add_argument("--particles", type=int, default=5000, help="number of particles")
    parser.add_argument("--seed", type=int, default=0, help="random seed (same seed, same map)")
    parser.add_argument("--step-minutes", type=float, default=30.0, help="slider step")
    parser.add_argument("--cell-size", type=float, default=50.0, help="grid cell size, metres")
    parser.add_argument("--no-land", action="store_true", help="ignore coastlines")
    parser.add_argument("--out", type=Path, default=Path("out.nosync/drift"), help="output folder")
    parser.add_argument("--list-categories", action="store_true", help="show the categories")
    args = parser.parse_args()

    if args.list_categories:
        print_category_table()
        return

    inputs = build_inputs(args)
    print(f"Drifting {inputs.n_particles} particles for {args.hours:g} h ...")
    print("(the first run takes about 10 s extra while OpenDrift loads)")
    started = time.perf_counter()
    result = run_drift(inputs)
    grids = result.grids()
    print(f"Done in {time.perf_counter() - started:.1f} s.\n")

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "inputs.json").write_text(inputs.to_json(indent=2))
    (args.out / "grids.json").write_text(json.dumps([json.loads(grid.to_json()) for grid in grids]))
    wind, current = inputs.wind, inputs.current
    map_path = render_probability_map(
        grids,
        args.out / "map.html",
        title=category_title(inputs.object_category),
        subtitle=(
            f"Wind {wind.speed_mps:g} m/s from {wind.from_deg:03.0f}, "
            f"current {current.speed_mps:g} m/s towards {current.to_deg:03.0f}. "
            f"{inputs.n_particles} particles."
        ),
        datum=inputs.datum,
        mean_track=result.mean_track(),
    )

    final = grids[-1]
    best_lat, best_lon = most_likely_cell(final)
    n_rows, n_cols = final.shape
    print(f"Object:            {result.object_key} - {result.object_description}")
    print(f"Maps:              {len(grids)} time steps, {n_rows} x {n_cols} cells")
    print(f"After {args.hours:g} h:")
    print(f"  50 % of the probability is inside {containment_area_km2(final, 0.5):.2f} km2")
    print(f"  90 % of the probability is inside {containment_area_km2(final, 0.9):.2f} km2")
    print(f"  most likely cell: {best_lat:.5f}, {best_lon:.5f}")
    print(f"  washed ashore:    {result.stranded[:, -1].mean() * 100:.1f} % of particles")
    print(f"\nOpen this in a browser:  {map_path.resolve()}")


if __name__ == "__main__":
    main()
