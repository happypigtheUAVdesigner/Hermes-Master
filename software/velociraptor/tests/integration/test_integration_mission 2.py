"""Whole missions on the fake vehicle: the loop's decisions, start to landing.

The fake vehicle and the tiny camera make each mission take about a second.
They test WHAT the loop decides (search, circle, wait, obey the human, go home
on low battery), not how well a real drone or a real detector would do.
"""

import math
from datetime import UTC, datetime

import pytest
from integration_helpers import FRAME, FloatingObject, cloud_centre_at_launch, make_rig

from talaria_sar.datatypes import MissionPhase, OperatorAction, OperatorDecision
from talaria_sar.datatypes import SearchPattern as Pattern

P = MissionPhase


def decision(rig, action, candidate_id=None):
    return OperatorDecision(
        timestamp_utc=rig.controller.clock.utc_now(), action=action, candidate_id=candidate_id
    )


def person_near_the_middle_of_the_map():
    east, north = cloud_centre_at_launch()
    return FloatingObject(east + 20.0, north - 15.0)


def in_phase(*phases):
    return lambda controller: controller.phase in phases


# ---------------------------------------------------------------------------
# Finding someone
# ---------------------------------------------------------------------------


def test_a_confirmed_person_is_circled_and_the_drone_waits():
    person = person_near_the_middle_of_the_map()
    rig = make_rig([person])
    rig.run_until(in_phase(P.ORBIT_WAIT))

    alert = rig.controller.alerts[-1]
    assert alert.state == "awaiting"
    east, north = FRAME.to_local(alert.lat_deg, alert.lon_deg)
    assert math.hypot(east - person.east_m, north - person.north_m) < 5.0  # good fix
    assert any(level == "alert" for level, _text in rig.recorder.events)
    assert rig.recorder.tasks[-1].pattern is Pattern.ORBIT

    # Five minutes later it is still there, still circling: it does not decide anything itself.
    rig.run_for(300.0)
    assert rig.controller.phase is P.ORBIT_WAIT
    assert rig.distance_to(person.east_m, person.north_m) < 25.0
    assert "return_home" not in rig.vehicle.commands


def test_the_circle_follows_the_person_as_they_drift():
    person = person_near_the_middle_of_the_map()
    rig = make_rig([person])
    rig.run_until(in_phase(P.ORBIT_WAIT))
    first_fix = (rig.controller.alerts[-1].lat_deg, rig.controller.alerts[-1].lon_deg)
    rig.run_for(300.0)  # the person drifts 60 m west in 5 minutes
    alert = rig.controller.alerts[-1]
    moved_m = math.hypot(*FRAME.to_local(*first_fix)) - math.hypot(
        *FRAME.to_local(alert.lat_deg, alert.lon_deg)
    )
    east, north = FRAME.to_local(alert.lat_deg, alert.lon_deg)
    assert alert.fixes > 1
    assert math.hypot(east - person.east_m, north - person.north_m) < 15.0
    assert moved_m != 0.0


def test_accept_keeps_holding_over_the_person():
    rig = make_rig([person_near_the_middle_of_the_map()])
    rig.run_until(in_phase(P.ORBIT_WAIT))
    alert_id = rig.controller.alerts[-1].candidate_id
    rig.controller.submit_decision(decision(rig, OperatorAction.ACCEPT, alert_id))
    rig.run_for(5.0)
    assert rig.controller.phase is P.ORBIT_HOLD
    assert rig.controller.alerts[-1].state == "accepted"
    rig.run_for(120.0)
    assert rig.controller.phase is P.ORBIT_HOLD


def test_reject_sends_the_drone_back_to_searching_and_it_leaves_that_object_alone():
    rig = make_rig([person_near_the_middle_of_the_map()])  # "person" is really a buoy here
    rig.run_until(in_phase(P.ORBIT_WAIT))
    alert_id = rig.controller.alerts[-1].candidate_id
    rig.controller.submit_decision(decision(rig, OperatorAction.REJECT, alert_id))
    rig.run_for(5.0)
    assert rig.controller.phase is P.SEARCHING
    assert rig.controller.alerts[-1].state == "rejected"

    # For the next 150 s (inside the 3-minute memory) it keeps searching and
    # flies past the same buoy without circling it again.
    rig.run_for(150.0)
    assert rig.controller.phase in (P.SEARCHING, P.RETURNING)
    assert len([a for a in rig.controller.alerts if a.state == "awaiting"]) == 0


def test_a_rejection_is_forgotten_so_a_mistaken_reject_is_not_final():
    # The operator rejects the REAL person by mistake. Some minutes later the
    # drone sees them again and must ask again rather than ignore them for good.
    rig = make_rig([person_near_the_middle_of_the_map()], reject_memory_s=120.0)
    rig.run_until(in_phase(P.ORBIT_WAIT))
    first = rig.controller.alerts[-1].candidate_id
    rig.controller.submit_decision(decision(rig, OperatorAction.REJECT, first))
    rig.run_for(2.0)
    rejected_at = rig.controller.clock.elapsed_s
    rig.run_until(in_phase(P.ORBIT_WAIT, P.RETURNING, P.LANDED))
    assert rig.controller.phase is P.ORBIT_WAIT
    assert rig.controller.alerts[-1].candidate_id != first
    assert rig.controller.clock.elapsed_s - rejected_at >= 120.0


def test_a_decision_about_another_detection_is_ignored():
    rig = make_rig([person_near_the_middle_of_the_map()])
    rig.run_until(in_phase(P.ORBIT_WAIT))
    rig.controller.submit_decision(decision(rig, OperatorAction.REJECT, "some-other-candidate"))
    rig.run_for(5.0)
    assert rig.controller.phase is P.ORBIT_WAIT
    assert any("ignored" in text for _level, text in rig.recorder.events)


def test_a_decision_must_name_its_candidate():
    with pytest.raises(ValueError, match="candidate_id"):
        OperatorDecision(timestamp_utc=datetime.now(UTC), action=OperatorAction.ACCEPT)


# ---------------------------------------------------------------------------
# Going home
# ---------------------------------------------------------------------------


def test_operator_return_home_works_even_while_waiting_over_a_person():
    rig = make_rig([person_near_the_middle_of_the_map()])
    rig.run_until(in_phase(P.ORBIT_WAIT))
    rig.controller.submit_decision(decision(rig, OperatorAction.RETURN_HOME))
    rig.run_until(in_phase(P.LANDED))
    assert rig.controller.alerts[-1].state == "left"
    assert rig.vehicle.commands.count("return_home") == 1
    assert rig.distance_to(0.0, 0.0) < 1.0


def test_low_battery_ends_the_wait_and_the_last_position_is_kept():
    # Only 9 minutes of battery: it finds the person, circles, and must leave.
    rig = make_rig([person_near_the_middle_of_the_map()], endurance_s=540.0)
    rig.run_until(in_phase(P.ORBIT_WAIT))
    rig.run_until(in_phase(P.LANDED))
    alert = rig.controller.alerts[-1]
    assert alert.state == "left"
    assert any("LEAVING" in text for _level, text in rig.recorder.events)
    assert rig.distance_to(0.0, 0.0) < 1.0
    # It left with the planner's reserve still in hand (4 minutes) minus a little.
    assert rig.controller.remaining_endurance_s > 180.0


def test_with_nobody_there_it_searches_until_the_battery_says_stop():
    rig = make_rig([], endurance_s=900.0)
    summary = rig.controller.run(max_elapsed_s=2000.0)
    assert summary.phase is P.LANDED
    assert summary.tasks_flown >= 2
    assert summary.alerts == []
    assert 0.0 < summary.cumulative_pos < 1.0  # searches counted, nothing found
    assert rig.controller.remaining_endurance_s > 180.0
    # A fresh map was handed to the planner (and the dashboard) for every task.
    assert len(rig.recorder.grids) >= summary.tasks_flown


def test_the_autopilot_battery_report_also_triggers_the_return():
    # The simple estimate says 20 minutes, but the autopilot reports the pack draining
    # in 6: the lower of the two wins.
    rig = make_rig([], endurance_s=1200.0, battery_life_s=360.0)
    rig.run_until(in_phase(P.RETURNING, P.LANDED))
    assert rig.controller.clock.elapsed_s < 360.0
    assert any("battery" in text for _level, text in rig.recorder.events)


def test_a_detection_on_the_way_home_is_reported_but_not_circled():
    person = person_near_the_middle_of_the_map()
    rig = make_rig([person])
    rig.controller.start()
    rig.run_until(in_phase(P.SEARCHING))
    rig.controller.submit_decision(decision(rig, OperatorAction.RETURN_HOME))
    rig.run_until(in_phase(P.LANDED))
    assert all(a.state == "not_held" for a in rig.controller.alerts)
    assert "guided" not in rig.vehicle.commands[rig.vehicle.commands.index("return_home") :]


# ---------------------------------------------------------------------------
# What the dashboard is told
# ---------------------------------------------------------------------------


def test_the_observer_gets_telemetry_maps_tasks_and_detections():
    rig = make_rig([person_near_the_middle_of_the_map()])
    rig.run_until(in_phase(P.ORBIT_WAIT))
    recorder = rig.recorder
    assert recorder.statuses and recorder.statuses[-1].phase is P.ORBIT_WAIT
    assert recorder.grids and recorder.tasks and recorder.detections
    assert recorder.statuses[-1].remaining_endurance_s is not None
    phases_seen = [s.phase for s in recorder.statuses]
    assert phases_seen.index(P.SEARCHING) < phases_seen.index(P.ORBIT_WAIT)
