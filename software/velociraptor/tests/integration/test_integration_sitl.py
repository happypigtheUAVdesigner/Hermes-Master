"""The loop against the real ArduCopter flight code (SITL). Skipped if SITL is not built.

Takes about a minute: SITL is started, the drone takes off, flies a planned
search, confirms an object, circles it and waits, the "operator" accepts and
then orders it home, and it lands. The camera and detector are the tiny test
stand-ins, so the time goes on flying, not rendering.
"""

import math
import shutil

import pytest
from integration_helpers import (
    FRAME,
    HOME,
    LAUNCH_UTC,
    FloatingObject,
    OrangeDetector,
    Recorder,
    TinyCamera,
    cloud_centre_at_launch,
    tiny_drift,
)

from talaria_sar.datatypes import MissionPhase, OperatorAction, OperatorDecision
from talaria_sar.integration.controller import MissionConfig, MissionController
from talaria_sar.integration.searchmap import SearchMap
from talaria_sar.integration.sitl import SitlProcess, SitlVehicle, find_sitl_binary
from talaria_sar.pipeline.ground_server import GroundConfig
from talaria_sar.pipeline.onboard_agent import OnboardConfig
from talaria_sar.planner import PlannerConfig

pytestmark = pytest.mark.skipif(
    find_sitl_binary() is None, reason="ArduPilot SITL not built (see integration/README.md)"
)
P = MissionPhase


def test_full_loop_in_ardupilot_sitl(tmp_path):
    east, north = cloud_centre_at_launch()
    target = FloatingObject(east + 20.0, north - 15.0)
    camera = TinyCamera([target])
    recorder = Recorder()

    with SitlProcess(*HOME, run_dir=tmp_path / "sitl", speedup=10.0) as sitl:
        vehicle = SitlVehicle(sitl.address)
        vehicle.connect()
        try:
            controller = MissionController(
                vehicle=vehicle,
                frames=camera,
                search_map=SearchMap(tiny_drift(), PlannerConfig()),
                onboard_detector=OrangeDetector("orange-onboard"),
                ground_detector=OrangeDetector("orange-ground"),
                start_utc=LAUNCH_UTC,
                config=MissionConfig(),
                onboard_config=OnboardConfig(min_score=0.5),
                ground_config=GroundConfig(confirm_score=0.5),
                observer=recorder,
            )

            def run_until(phase, max_s):
                while controller.phase is not phase:
                    controller.step()
                    assert controller.clock.elapsed_s < max_s, (
                        f"still {controller.phase.value}: {controller.events[-3:]} "
                        f"| autopilot: {vehicle.recent()}"
                    )

            controller.start()
            run_until(P.SEARCHING, 120.0)
            # The planned task is uploaded on the next tick and flown in AUTO mode.
            for _ in range(100):
                if vehicle.state.mode == "AUTO":
                    break
                controller.step()
            assert vehicle.state.mode == "AUTO", vehicle.recent()
            assert recorder.tasks and recorder.tasks[-1].pattern.value != "orbit"
            run_until(P.ORBIT_WAIT, 600.0)

            # Circling: GUIDED mode, close to the object, for as long as nobody answers.
            alert = controller.alerts[-1]
            fix_east, fix_north = FRAME.to_local(alert.lat_deg, alert.lon_deg)
            assert math.hypot(fix_east - target.east_m, fix_north - target.north_m) < 8.0
            waited_from = controller.clock.elapsed_s
            while controller.clock.elapsed_s - waited_from < 60.0:
                controller.step()
            assert controller.phase is P.ORBIT_WAIT
            assert vehicle.state.mode == "GUIDED"
            state = vehicle.state
            drone_east, drone_north = FRAME.to_local(state.lat_deg, state.lon_deg)
            assert math.hypot(drone_east - target.east_m, drone_north - target.north_m) < 25.0

            now = controller.clock.utc_now
            controller.submit_decision(
                OperatorDecision(
                    timestamp_utc=now(),
                    action=OperatorAction.ACCEPT,
                    candidate_id=alert.candidate_id,
                )
            )
            run_until(P.ORBIT_HOLD, controller.clock.elapsed_s + 10.0)
            controller.submit_decision(
                OperatorDecision(timestamp_utc=now(), action=OperatorAction.RETURN_HOME)
            )
            run_until(P.LANDED, controller.clock.elapsed_s + 300.0)
            state = vehicle.state
            assert not state.armed
            assert math.hypot(*FRAME.to_local(state.lat_deg, state.lon_deg)) < 5.0
        finally:
            vehicle.close()
    shutil.rmtree(tmp_path / "sitl", ignore_errors=True)
