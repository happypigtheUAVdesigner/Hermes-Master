"""The simulated camera: Phase 0's mock camera, pointed from wherever the autopilot says.

In the full loop the drone's position comes from the flight software (ArduPilot
SITL or the fake vehicle), not from Phase 0's own toy drone. ``SimCamera``
takes that position and asks the simulated world for the picture the camera
would see there, with the drifting person in it if they are in view.

``truths`` holds the hidden answer for every frame (where the person really
was). It exists ONLY for scoring a run afterwards and for drawing the "sim
truth" marker. The search loop never reads it: that is the Phase 0 rule.
"""

from __future__ import annotations

from talaria_sar.datatypes import FramePacket
from talaria_sar.integration.vehicle import VehicleState
from talaria_sar.sim.world import GroundTruth, SimWorld


class SimCamera:
    """A ``FrameSource`` backed by ``SimWorld``."""

    def __init__(self, world: SimWorld, keep_truths: int = 5000) -> None:
        self.world = world
        self.truths: list[GroundTruth] = []
        self._keep = keep_truths

    def advance(self, dt_s: float) -> None:
        self.world.advance(dt_s)  # the person drifts, the world's clock moves

    def capture(self, state: VehicleState) -> FramePacket:
        packet, truth = self.world.capture_at(
            state.lat_deg,
            state.lon_deg,
            state.alt_m,
            state.yaw_deg,
            # Kept inside the ranges FramePacket allows, whatever the autopilot reports.
            roll_deg=max(-180.0, min(180.0, state.roll_deg)),
            pitch_deg=max(-90.0, min(90.0, state.pitch_deg)),
            vel_north_mps=state.vel_north_mps,
            vel_east_mps=state.vel_east_mps,
        )
        self.truths.append(truth)
        del self.truths[: -self._keep]
        return packet

    @property
    def person_latlon(self) -> tuple[float, float]:
        """TRUTH, for scoring and the demo map only."""
        return self.world.person_latlon
