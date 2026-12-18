"""The safety rules, checked against the transition table itself.

If one of these fails, someone changed what the drone is allowed to do on its
own. That needs Jayden's decision, not a test edit.
"""

from talaria_sar.datatypes import MissionPhase as P
from talaria_sar.integration.statemachine import (
    AIRBORNE_PHASES,
    TRANSITIONS,
    Event,
    next_phase,
)

E = Event


def test_a_confirmed_detection_only_ever_leads_to_circle_and_wait():
    targets = {new for (_old, event), new in TRANSITIONS.items() if event is E.CONFIRMED}
    assert targets == {P.ORBIT_WAIT}
    # ...and only a drone that is searching reacts to one.
    assert [old for (old, event) in TRANSITIONS if event is E.CONFIRMED] == [P.SEARCHING]


def test_only_a_human_or_a_low_battery_ends_the_wait():
    ways_out = {event for (old, event) in TRANSITIONS if old is P.ORBIT_WAIT}
    assert ways_out == {
        E.OPERATOR_ACCEPT,
        E.OPERATOR_REJECT,
        E.OPERATOR_RETURN_HOME,
        E.LOW_BATTERY,
    }


def test_the_drone_flies_home_only_on_low_battery_or_operator_command():
    reasons = {event for (_old, event), new in TRANSITIONS.items() if new is P.RETURNING}
    assert reasons == {E.LOW_BATTERY, E.OPERATOR_RETURN_HOME}


def test_low_battery_and_return_home_work_from_every_airborne_phase():
    for phase in AIRBORNE_PHASES:
        assert next_phase(phase, E.LOW_BATTERY) is P.RETURNING
        assert next_phase(phase, E.OPERATOR_RETURN_HOME) is P.RETURNING


def test_a_human_reject_sends_the_drone_back_to_searching():
    assert next_phase(P.ORBIT_WAIT, E.OPERATOR_REJECT) is P.SEARCHING
    assert next_phase(P.ORBIT_HOLD, E.OPERATOR_REJECT) is P.SEARCHING


def test_accept_keeps_the_drone_over_the_person():
    assert next_phase(P.ORBIT_WAIT, E.OPERATOR_ACCEPT) is P.ORBIT_HOLD
    # Accepting does not, by itself, lead anywhere else.
    assert {e for (old, e) in TRANSITIONS if old is P.ORBIT_HOLD} == {
        E.OPERATOR_REJECT,
        E.OPERATOR_RETURN_HOME,
        E.LOW_BATTERY,
    }


def test_nothing_interrupts_the_flight_home_and_landed_is_final():
    assert {e for (old, e) in TRANSITIONS if old is P.RETURNING} == {E.LANDED}
    assert not [e for (old, e) in TRANSITIONS if old is P.LANDED]


def test_events_that_do_not_apply_are_ignored():
    assert next_phase(P.SEARCHING, E.OPERATOR_ACCEPT) is None  # nothing to accept
    assert next_phase(P.IDLE, E.CONFIRMED) is None
    assert next_phase(P.RETURNING, E.CONFIRMED) is None
    assert next_phase(P.ORBIT_WAIT, E.CONFIRMED) is None  # already circling one


def test_every_phase_and_event_in_the_table_is_a_real_one():
    for (old, event), new in TRANSITIONS.items():
        assert isinstance(old, P) and isinstance(new, P) and isinstance(event, E)
