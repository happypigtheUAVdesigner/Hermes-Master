"""The mission's state machine: every phase the drone can be in and every allowed change.

This file is deliberately tiny and has no flying code in it. It is the written
form of the project's safety rule:

    On a CONFIRMED detection the drone circles the position, reports it and
    WAITS. Everything after that is a human decision. The drone flies home on
    its own only when the battery says it must.

``TRANSITIONS`` is the complete list. If a (phase, event) pair is not in it,
that event does nothing in that phase. A unit test reads this table and fails
if anyone adds a way to leave ORBIT_WAIT without a human or a low battery, or a
way to start flying home for any other reason.

    IDLE --start--> TAKEOFF --airborne--> SEARCHING <---------------.
                                             |                      |
                                         confirmed            operator: reject
                                             v                      |
                                        ORBIT_WAIT -----------------+
                                             |                      |
                                      operator: accept              |
                                             v                      |
                                        ORBIT_HOLD -----------------'

    any airborne phase --low battery / operator: return home--> RETURNING --landed--> LANDED
"""

from __future__ import annotations

from enum import StrEnum

from talaria_sar.datatypes import MissionPhase


class Event(StrEnum):
    """Things that can change the phase."""

    START = "start"  # the operator launched the mission
    AIRBORNE = "airborne"  # reached search altitude
    CONFIRMED = "confirmed"  # the ground model confirmed a candidate
    OPERATOR_ACCEPT = "operator_accept"  # human: "yes, that is the person"
    OPERATOR_REJECT = "operator_reject"  # human: "no, keep searching"
    OPERATOR_RETURN_HOME = "operator_return_home"  # human: "come back now"
    LOW_BATTERY = "low_battery"  # just enough left to fly home with the reserve
    LANDED = "landed"  # on the ground, motors off


P, E = MissionPhase, Event

#: (phase, event) -> next phase. Anything not listed is ignored.
TRANSITIONS: dict[tuple[MissionPhase, Event], MissionPhase] = {
    (P.IDLE, E.START): P.TAKEOFF,
    (P.TAKEOFF, E.AIRBORNE): P.SEARCHING,
    (P.SEARCHING, E.CONFIRMED): P.ORBIT_WAIT,
    # Only a human ends the wait...
    (P.ORBIT_WAIT, E.OPERATOR_ACCEPT): P.ORBIT_HOLD,
    (P.ORBIT_WAIT, E.OPERATOR_REJECT): P.SEARCHING,
    # ...and a human can still change their mind after accepting.
    (P.ORBIT_HOLD, E.OPERATOR_REJECT): P.SEARCHING,
    # Flying home: low battery or operator command, from any airborne phase.
    (P.TAKEOFF, E.LOW_BATTERY): P.RETURNING,
    (P.SEARCHING, E.LOW_BATTERY): P.RETURNING,
    (P.ORBIT_WAIT, E.LOW_BATTERY): P.RETURNING,
    (P.ORBIT_HOLD, E.LOW_BATTERY): P.RETURNING,
    (P.TAKEOFF, E.OPERATOR_RETURN_HOME): P.RETURNING,
    (P.SEARCHING, E.OPERATOR_RETURN_HOME): P.RETURNING,
    (P.ORBIT_WAIT, E.OPERATOR_RETURN_HOME): P.RETURNING,
    (P.ORBIT_HOLD, E.OPERATOR_RETURN_HOME): P.RETURNING,
    (P.RETURNING, E.LANDED): P.LANDED,
}

#: Phases in which the drone is in the air and its camera is working.
AIRBORNE_PHASES = frozenset({P.TAKEOFF, P.SEARCHING, P.ORBIT_WAIT, P.ORBIT_HOLD})
#: Phases in which it is circling a detection.
ORBIT_PHASES = frozenset({P.ORBIT_WAIT, P.ORBIT_HOLD})


def next_phase(phase: MissionPhase, event: Event) -> MissionPhase | None:
    """The phase this event leads to, or None if the event is ignored in this phase."""
    return TRANSITIONS.get((phase, event))
