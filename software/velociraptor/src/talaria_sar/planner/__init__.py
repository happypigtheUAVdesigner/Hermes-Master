"""Search planner: turns a probability map into the next search for the drone.

The usual way in:

    from talaria_sar.planner import DroneState, PlannerConfig, plan_next_task

    result = plan_next_task(grid, DroneState(lat, lon, remaining_endurance_s=900))
    result.task         # SearchTask (the shared message) to send to the drone
    result.grid_after   # the probability map if that task finds nothing

Mission files and figures are in their own modules so that importing the
planner does not need pymavlink or matplotlib:

    from talaria_sar.planner.mission import write_mission_file
    from talaria_sar.planner.viz import plot_round

See README.md in this folder for the full picture.
"""

from talaria_sar.planner.bayes import probability_of_success, update_after_search
from talaria_sar.planner.blobs import Blob, find_blobs
from talaria_sar.planner.chooser import (
    CandidatePlan,
    DroneState,
    NoFeasiblePlan,
    PlanResult,
    orbit_task,
    plan_next_task,
)
from talaria_sar.planner.config import PlannerConfig, beaufort_from_wind
from talaria_sar.planner.gridmath import GridGeometry
from talaria_sar.planner.patterns import expanding_square, parallel_sweep, sector_search
from talaria_sar.planner.pod import (
    pod_map,
    pod_map_for_latlon_track,
    pod_map_for_task,
    swath_width_m,
    sweep_width_m,
)

__all__ = [
    "Blob",
    "CandidatePlan",
    "DroneState",
    "GridGeometry",
    "NoFeasiblePlan",
    "PlanResult",
    "PlannerConfig",
    "beaufort_from_wind",
    "expanding_square",
    "find_blobs",
    "orbit_task",
    "parallel_sweep",
    "plan_next_task",
    "pod_map",
    "pod_map_for_latlon_track",
    "pod_map_for_task",
    "probability_of_success",
    "sector_search",
    "swath_width_m",
    "sweep_width_m",
    "update_after_search",
]
