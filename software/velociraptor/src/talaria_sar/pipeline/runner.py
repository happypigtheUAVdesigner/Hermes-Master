"""Runs the drone side and the ground side together inside one program.

``make_simulated_pair`` builds the two link ends with a weak-radio model on
each direction. ``run_virtual`` then plays frames through an ``OnboardAgent``
and a ``GroundServer`` on a ``VirtualClock``: time is stepped forward in small
ticks, so a flight over a slow radio runs in seconds and is exactly repeatable.

Used by the demo, the bandwidth report and the tests.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from talaria_sar.datatypes import FramePacket
from talaria_sar.pipeline.clock import Clock, VirtualClock
from talaria_sar.pipeline.ground_server import GroundServer
from talaria_sar.pipeline.link_sim import LinkConfig, SimulatedEndpoint
from talaria_sar.pipeline.onboard_agent import OnboardAgent
from talaria_sar.pipeline.transport import make_queue_pair


def make_simulated_pair(
    clock: Clock,
    uplink: LinkConfig | None = None,
    downlink: LinkConfig | None = None,
    seed: int = 0,
) -> tuple[SimulatedEndpoint, SimulatedEndpoint]:
    """Build (drone end, ground end) of an in-process link with a simulated radio.

    ``uplink`` shapes drone -> ground (candidates); ``downlink`` shapes
    ground -> drone (verdicts). None = perfect in that direction.
    """
    drone_end, ground_end = make_queue_pair()
    return (
        SimulatedEndpoint(drone_end, uplink, clock, seed=seed),
        SimulatedEndpoint(ground_end, downlink, clock, seed=seed + 1),
    )


def run_virtual(
    frames: Iterable[FramePacket],
    agent: OnboardAgent,
    server: GroundServer,
    clock: VirtualClock,
    frame_interval_s: float,
    tick_s: float = 0.02,
    drain_s: float = 120.0,
    on_frame: Callable[[FramePacket], None] | None = None,
) -> float:
    """Feed frames through the agent and server on a virtual clock.

    One frame arrives every ``frame_interval_s``. In between, the clock moves
    in steps of ``tick_s`` and both sides do their radio work on every step, so
    delays are accurate to about one tick. After the last frame the loop keeps
    going until every candidate is answered or ``drain_s`` more seconds pass.

    Returns how many seconds of pretend time the whole run took.
    """
    start_s = clock.now_s()
    tick_s = min(tick_s, frame_interval_s)
    ticks_per_frame = max(1, round(frame_interval_s / tick_s))

    def tick() -> None:
        clock.advance(tick_s)
        agent.step()
        server.step()

    for packet in frames:
        agent.process_frame(packet)
        if on_frame is not None:
            on_frame(packet)
        for _ in range(ticks_per_frame):
            tick()

    # Frames are finished: let the radio empty its queue.
    waited_s = 0.0
    while agent.pending and waited_s < drain_s:
        tick()
        waited_s += tick_s
    return clock.now_s() - start_s
