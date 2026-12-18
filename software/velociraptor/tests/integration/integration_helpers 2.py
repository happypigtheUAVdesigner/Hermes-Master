"""Shared helpers for the integration tests (imported by name, so the file name is unique).

Everything here is deliberately cheap, so a whole mission runs in about a second:

* ``tiny_drift``     a straight-line particle cloud (no OpenDrift).
* ``TinyCamera``     96 x 54 pixel frames of flat blue sea, with an orange
                     square wherever a "floating object" is in view.
* ``OrangeDetector`` finds orange squares. Used as both the onboard and the
                     ground "model".

None of this says anything about real detection. It tests the LOGIC of the loop.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np
from scipy import ndimage

from talaria_sar.datatypes import CameraIntrinsics, FramePacket, PixelBox
from talaria_sar.drift.inputs import ConstantCurrent, ConstantWind, DriftInputs, PointDatum
from talaria_sar.geo import LocalFrame, latlon_to_pixel
from talaria_sar.imaging import encode_jpeg
from talaria_sar.integration.controller import MissionConfig, MissionController, Observer
from talaria_sar.integration.searchmap import SearchMap
from talaria_sar.integration.simple_drift import straight_line_drift
from talaria_sar.integration.vehicle import FakeVehicle, VehicleState
from talaria_sar.pipeline.detector import Detection, Detector
from talaria_sar.pipeline.ground_server import GroundConfig
from talaria_sar.pipeline.onboard_agent import OnboardConfig
from talaria_sar.planner import PlannerConfig

HOME = (1.2600, 104.1200)
LAST_KNOWN_UTC = datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC)
LAUNCH_UTC = LAST_KNOWN_UTC + timedelta(minutes=5)
FRAME = LocalFrame(*HOME)
# The cloud drifts this way (metres per second, east and north) in ``tiny_drift``.
DRIFT_EAST_MPS, DRIFT_NORTH_MPS = -0.2, 0.0


def tiny_drift(n_particles: int = 600, radius_m: float = 60.0, minutes: float = 60.0):
    """A small particle cloud that starts at HOME and drifts slowly west."""
    inputs = DriftInputs(
        datum=PointDatum(lat_deg=HOME[0], lon_deg=HOME[1], radius_m=radius_m),
        last_known_time_utc=LAST_KNOWN_UTC,
        map_time_utc=LAST_KNOWN_UTC + timedelta(minutes=minutes),
        wind=ConstantWind(speed_mps=0.0, from_deg=0.0),
        current=ConstantCurrent(speed_mps=abs(DRIFT_EAST_MPS), to_deg=270.0),
        n_particles=n_particles,
        seed=3,
        time_step_minutes=2.0,
        cell_size_m=25.0,
    )
    return straight_line_drift(inputs, spread_mps=0.02)


@dataclass
class FloatingObject:
    """Something orange in the water. Position is metres east/north of HOME at launch."""

    east_m: float
    north_m: float
    vel_east_mps: float = DRIFT_EAST_MPS
    vel_north_mps: float = DRIFT_NORTH_MPS

    def latlon(self) -> tuple[float, float]:
        return FRAME.to_latlon(self.east_m, self.north_m)


class TinyCamera:
    """A ``FrameSource`` that draws flat sea and orange squares. Very fast."""

    WIDTH, HEIGHT = 96, 54

    def __init__(self, objects: list[FloatingObject]) -> None:
        self.objects = objects
        self.time_utc = LAUNCH_UTC
        self.frames_taken = 0
        self._camera = CameraIntrinsics.from_hfov(self.WIDTH, self.HEIGHT, 73.0)

    def advance(self, dt_s: float) -> None:
        self.time_utc += timedelta(seconds=dt_s)
        for thing in self.objects:
            thing.east_m += thing.vel_east_mps * dt_s
            thing.north_m += thing.vel_north_mps * dt_s

    def capture(self, state: VehicleState) -> FramePacket:
        image = np.full((self.HEIGHT, self.WIDTH, 3), (20, 80, 115), dtype=np.uint8)
        packet = FramePacket(
            frame_id=f"tiny-{self.frames_taken:05d}",
            timestamp_utc=self.time_utc,
            image_jpeg=b"placeholder",
            lat_deg=state.lat_deg,
            lon_deg=state.lon_deg,
            alt_m=state.alt_m,
            roll_deg=0.0,
            pitch_deg=0.0,
            yaw_deg=state.yaw_deg % 360.0,
            vel_north_mps=state.vel_north_mps,
            vel_east_mps=state.vel_east_mps,
            camera=self._camera,
        )
        for thing in self.objects:
            pixel = latlon_to_pixel(packet, *thing.latlon())
            if pixel is None:
                continue
            u, v = (int(round(float(p))) for p in pixel)
            if 2 <= u < self.WIDTH - 2 and 2 <= v < self.HEIGHT - 2:
                image[v - 2 : v + 3, u - 2 : u + 3] = (245, 120, 20)  # a 5 x 5 orange square
        self.frames_taken += 1
        # Quality 95 keeps the orange clean enough for the simple detector below.
        return packet.model_copy(update={"image_jpeg": encode_jpeg(image, quality=95)})


class OrangeDetector(Detector):
    """Finds orange patches. Stands in for both the onboard and the ground model."""

    def __init__(self, name: str = "orange", score: float = 0.9) -> None:
        self.name = name
        self.score = score

    def detect_image(self, image: np.ndarray) -> list[Detection]:
        red, blue = image[..., 0].astype(int), image[..., 2].astype(int)
        labels, count = ndimage.label((red > 180) & (blue < 110))
        found = []
        for patch in ndimage.find_objects(labels)[:count]:
            rows, cols = patch
            box = PixelBox(x_min=cols.start, y_min=rows.start, x_max=cols.stop, y_max=rows.stop)
            found.append(Detection(box=box, score=self.score))
        return found


class Recorder(Observer):
    """An observer that just remembers what it was told."""

    def __init__(self) -> None:
        self.statuses, self.grids, self.tasks = [], [], []
        self.detections, self.alerts, self.events = [], [], []

    def on_status(self, status):
        self.statuses.append(status)

    def on_grid(self, grid):
        self.grids.append(grid)

    def on_task(self, task):
        self.tasks.append(task)

    def on_detection(self, candidate, verdict):
        self.detections.append((candidate, verdict))

    def on_alert(self, alert):
        self.alerts.append((alert.candidate_id, alert.state))

    def on_event(self, text, level="info"):
        self.events.append((level, text))


@dataclass
class Rig:
    """Everything a test needs to poke at one mission."""

    controller: MissionController
    vehicle: FakeVehicle
    camera: TinyCamera
    recorder: Recorder

    def run_until(self, done, max_s: float = 3000.0) -> None:
        """Step the mission until ``done(controller)`` is true. Fails the test on a timeout."""
        if self.controller.phase.value == "idle":
            self.controller.start()
        while not done(self.controller):
            self.controller.step()
            assert self.controller.clock.elapsed_s < max_s, (
                f"still {self.controller.phase.value} after {max_s:g} s: "
                f"{self.controller.events[-3:]}"
            )

    def run_for(self, seconds: float) -> None:
        end = self.controller.clock.elapsed_s + seconds
        self.run_until(lambda c: c.clock.elapsed_s >= end, max_s=end + 10.0)

    def distance_to(self, east_m: float, north_m: float) -> float:
        state = self.vehicle.state
        east, north = FRAME.to_local(state.lat_deg, state.lon_deg)
        return math.hypot(east - east_m, north - north_m)


def make_rig(
    objects: list[FloatingObject] | None = None,
    endurance_s: float = 1200.0,
    battery_life_s: float | None = None,
    **mission_settings,
) -> Rig:
    """Build a whole mission on the fake vehicle with the tiny camera."""
    planner_config = PlannerConfig()
    vehicle = FakeVehicle(*HOME, battery_life_s=battery_life_s)
    camera = TinyCamera(objects or [])
    recorder = Recorder()
    controller = MissionController(
        vehicle=vehicle,
        frames=camera,
        search_map=SearchMap(tiny_drift(), planner_config),
        onboard_detector=OrangeDetector("orange-onboard"),
        ground_detector=OrangeDetector("orange-ground"),
        start_utc=LAUNCH_UTC,
        config=MissionConfig(endurance_s=endurance_s, **mission_settings),
        onboard_config=OnboardConfig(min_score=0.5),
        ground_config=GroundConfig(confirm_score=0.5),
        observer=recorder,
    )
    return Rig(controller, vehicle, camera, recorder)


def cloud_centre_at_launch() -> tuple[float, float]:
    """(east, north) of the middle of the particle cloud at launch time."""
    seconds = (LAUNCH_UTC - LAST_KNOWN_UTC).total_seconds()
    return DRIFT_EAST_MPS * seconds, DRIFT_NORTH_MPS * seconds
