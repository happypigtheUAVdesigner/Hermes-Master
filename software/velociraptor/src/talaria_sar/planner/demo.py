"""One-command demo of the search planner.

    uv run python -m talaria_sar.planner.demo
    uv run python -m talaria_sar.planner.demo --grid two-blobs --rounds 5
    uv run python -m talaria_sar.planner.demo --grid smear --sea-state 2 --endurance-min 30

What it does: takes a probability map, then repeats

    plan the best search -> pretend it was flown and found nothing
    -> update the map -> plan again

until the rounds run out or the battery says "go home". For every round it
writes into ``out.nosync/planner/<grid>/``:

    round-01.png          before / detection chance / after maps
    round-01-task.json    the SearchTask (the shared message for the drone)
    round-01.waypoints    the same task as a MAVLink mission file
    summary.png           chance of having found the person, by minutes flown
    summary.json          the numbers behind it

Nothing here flies anything: there is no drone and no hidden person. It only
shows what the planner would decide.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path

from talaria_sar.datatypes import ProbabilityGrid
from talaria_sar.planner.chooser import DroneState, NoFeasiblePlan, PlanResult, plan_next_task
from talaria_sar.planner.config import PlannerConfig
from talaria_sar.planner.gridmath import GridGeometry
from talaria_sar.planner.mission import write_mission_file
from talaria_sar.planner.pod import detector_recall, pixels_on_target, swath_width_m, sweep_width_m
from talaria_sar.planner.synthetic import SYNTHETIC_GRIDS
from talaria_sar.planner.viz import plot_round, plot_summary

GRID_CHOICES = [*SYNTHETIC_GRIDS, "fixture"]


@dataclass
class RoundRecord:
    """What happened in one round of the demo."""

    round_number: int
    result: PlanResult
    minutes_flown_total: float  # transit + search time of all rounds so far
    cumulative_pos: float  # chance the person has been found by the end of this round


def load_grid(name: str) -> ProbabilityGrid:
    """A demo grid by name: one of the synthetic shapes, or Phase 0's fixture grid."""
    if name == "fixture":
        from talaria_sar.testing import load_fixtures

        return load_fixtures().probability_grids[0]
    return SYNTHETIC_GRIDS[name]()


def run_rounds(
    grid: ProbabilityGrid,
    out_dir: Path,
    rounds: int = 4,
    endurance_s: float = 1200.0,
    config: PlannerConfig | None = None,
    verbose: bool = True,
) -> list[RoundRecord]:
    """Plan, "fly" and update for up to ``rounds`` rounds. Writes files to ``out_dir``."""
    config = config or PlannerConfig()
    say = print if verbose else (lambda *args, **kwargs: None)
    geom = GridGeometry.from_grid(grid)

    # The drone launches 100 m inside the south-west corner of the grid.
    home = geom.to_latlon(geom.west_m + 100.0, geom.south_m + 100.0)
    drone = DroneState(home[0], home[1], endurance_s, home[0], home[1])

    records: list[RoundRecord] = []
    elapsed_s = 0.0
    chance_still_missing = 1.0  # probability that every search so far has failed
    for number in range(1, rounds + 1):
        now = grid.timestamp_utc + timedelta(seconds=elapsed_s)
        try:
            result = plan_next_task(grid, drone, config, now_utc=now, task_id=f"task-{number:04d}")
        except NoFeasiblePlan as stop:
            say(f"\nRound {number}: no task planned. {stop}")
            break

        stem = out_dir / f"round-{number:02d}"
        plot_round(result, stem.with_suffix(".png"), round_number=number)
        Path(f"{stem}-task.json").write_text(result.task.to_json(indent=1))
        write_mission_file(result.task, stem.with_suffix(".waypoints"), home_latlon=home)

        elapsed_s += result.expected_duration_s
        # result.pos is the chance THIS search succeeds given all earlier ones failed.
        chance_still_missing *= 1.0 - result.pos
        records.append(RoundRecord(number, result, elapsed_s / 60.0, 1.0 - chance_still_missing))

        say(f"\nRound {number}  ({drone.remaining_endurance_s / 60:.1f} min of endurance left)")
        say(result.summary())
        say("  best candidates (probability of success, minutes, per minute):")
        for c in result.candidates[:5]:
            flag = "  [too short]" if c.too_short else ""
            say(f"    {c.label:<40} {c.pos:6.1%} {c.task_s / 60:5.1f} {c.pos_per_min:6.1%}{flag}")
        say(f"  found by now with probability {1.0 - chance_still_missing:.1%}")

        # Nothing was found: carry on from the end of the pattern with the updated map.
        last = result.task.waypoints[-1]
        drone = replace(
            drone,
            lat_deg=last.lat_deg,
            lon_deg=last.lon_deg,
            remaining_endurance_s=drone.remaining_endurance_s - result.expected_duration_s,
        )
        grid = result.grid_after.model_copy(
            update={"timestamp_utc": grid.timestamp_utc + timedelta(seconds=elapsed_s)}
        )

    if records:
        plot_summary(
            [r.minutes_flown_total for r in records],
            [r.cumulative_pos for r in records],
            out_dir / "summary.png",
        )
        summary = [
            {
                "round": r.round_number,
                "task_id": r.result.task.task_id,
                "pattern": r.result.task.pattern.value,
                "label": r.result.chosen.label,
                "probability_of_success": round(r.result.pos, 4),
                "task_minutes": round(r.result.expected_duration_s / 60.0, 2),
                "minutes_flown_total": round(r.minutes_flown_total, 2),
                "cumulative_probability_of_success": round(r.cumulative_pos, 4),
            }
            for r in records
        ]
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Search planner demo (no hardware needed).")
    parser.add_argument("--grid", choices=GRID_CHOICES, default="blob", help="which map to search")
    parser.add_argument("--rounds", type=int, default=4, help="maximum number of search rounds")
    parser.add_argument(
        "--endurance-min", type=float, default=20.0, help="battery at launch, minutes of flight"
    )
    parser.add_argument(
        "--sea-state", type=int, default=None, help="Beaufort wind force 0-12 (default 4)"
    )
    parser.add_argument(
        "--out", type=Path, default=Path("out.nosync/planner"), help="folder for the output"
    )
    args = parser.parse_args(argv)

    config = PlannerConfig()
    if args.sea_state is not None:
        config = replace(config, sea_state_beaufort=args.sea_state)
    out_dir = args.out / args.grid
    out_dir.mkdir(parents=True, exist_ok=True)

    print(
        f"Grid: {args.grid}.  Endurance {args.endurance_min:g} min, "
        f"of which {config.reserve_s / 60:g} min is reserve."
    )
    print(
        f"Camera strip {swath_width_m(config.altitude_m, config.hfov_deg):.0f} m wide at "
        f"{config.altitude_m:g} m, person is {pixels_on_target(config):.0f} px long, "
        f"detector recall {detector_recall(config):.0%}, "
        f"Beaufort {config.sea_state_beaufort} -> sweep width {sweep_width_m(config):.0f} m."
    )
    records = run_rounds(
        load_grid(args.grid), out_dir, args.rounds, args.endurance_min * 60.0, config
    )

    if records:
        last = records[-1]
        print(
            f"\nAfter {len(records)} round(s) and {last.minutes_flown_total:.1f} min of flying: "
            f"{last.cumulative_pos:.1%} chance the person would have been found."
        )
    print(f"Output written to {out_dir}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
