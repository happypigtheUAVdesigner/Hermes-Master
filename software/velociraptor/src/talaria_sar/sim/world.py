"""The simulated world: a patch of sea, a drifting person, a drone and its camera.

Typical use:

    world = SimWorld(seed=1)
    task = world.make_demo_task()
    for packet, truth in world.fly(task):
        ...   # packet is what the drone "sees"; truth is the hidden answer

``truth`` is kept separate from ``packet`` on purpose. The search pipeline must
only ever look at packets. Truth is for scoring and for drawing maps.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

import numpy as np
from pydantic import AwareDatetime

from talaria_sar.datatypes import (
    CameraIntrinsics,
    CameraMount,
    FramePacket,
    PixelBox,
    SarModel,
    SearchTask,
)
from talaria_sar.geo import LocalFrame, rotation_camera_to_ned
from talaria_sar.imaging import encode_jpeg
from talaria_sar.sim.assets import load_person_sprites, load_sea_textures
from talaria_sar.sim.camera import MockCamera
from talaria_sar.sim.config import SimConfig
from talaria_sar.sim.drift import DriftingPerson
from talaria_sar.sim.drone import SimDrone, parallel_track_task


class GroundTruth(SarModel):
    """The hidden answer for one frame. Simulator-only: never sent to the pipeline."""

    frame_id: str
    timestamp_utc: AwareDatetime
    person_lat_deg: float
    person_lon_deg: float
    person_in_view: bool
    person_pixel_box: PixelBox | None = None


class SimWorld:
    def __init__(
        self, config: SimConfig | None = None, seed: int = 0, assets: str = "auto"
    ) -> None:
        """``assets`` is "auto", "real" or "drawn": see ``sim/assets.py``."""
        self.config = config or SimConfig()
        self.rng = np.random.default_rng(seed)  # same seed -> exactly the same run
        self.frame = LocalFrame(self.config.origin_lat_deg, self.config.origin_lon_deg)
        self.time_utc = self.config.start_time_utc
        self._frame_count = 0

        # The reported "last known position" is the origin. The person really
        # starts somewhere near it, because reports are never exact.
        start_east, start_north = self.rng.normal(0.0, self.config.last_known_error_m, size=2)
        self.person = DriftingPerson(float(start_east), float(start_north), self.config, self.rng)

        sea_textures, self.using_real_sea = load_sea_textures(mode=assets)
        sprites, self.using_real_person = load_person_sprites(
            default_length_m=self.config.person_length_m, mode=assets
        )
        self.intrinsics = CameraIntrinsics.from_hfov(
            self.config.image_width_px, self.config.image_height_px, self.config.hfov_deg
        )
        self.mount = CameraMount(
            tilt_down_deg=self.config.camera_tilt_down_deg,
            stabilised=self.config.camera_stabilised,
        )
        # One sea state and one person per run, picked by the seed.
        self.camera = MockCamera(
            self.intrinsics,
            sea_textures[int(self.rng.integers(len(sea_textures)))],
            sprites[int(self.rng.integers(len(sprites)))],
            self.config.texture_gsd_m_per_px,
        )

    # -- helpers --------------------------------------------------------------

    @property
    def last_known_latlon(self) -> tuple[float, float]:
        """Where the person was reported to be (the centre of the first search)."""
        return self.frame.to_latlon(0.0, 0.0)

    @property
    def person_latlon(self) -> tuple[float, float]:
        """TRUTH: where the person really is right now."""
        return self.frame.to_latlon(self.person.east_m, self.person.north_m)

    def make_demo_task(self) -> SearchTask:
        """A lawnmower search of a box centred on the last known position."""
        c = self.config
        return parallel_track_task(
            self.frame,
            center_east_m=0.0,
            center_north_m=0.0,
            width_m=c.search_width_m,
            height_m=c.search_height_m,
            sweep_width_m=c.sweep_width_m,
            altitude_m=c.altitude_m,
            speed_mps=c.speed_mps,
            created_utc=self.time_utc,
        )

    def _capture(self, drone: SimDrone) -> tuple[FramePacket, GroundTruth]:
        return self._capture_pose(
            drone.east_m,
            drone.north_m,
            drone.altitude_m,
            drone.roll_deg,
            drone.pitch_deg,
            drone.yaw_deg,
        )

    def capture_at(
        self,
        lat_deg: float,
        lon_deg: float,
        alt_m: float,
        yaw_deg: float,
        roll_deg: float = 0.0,
        pitch_deg: float = 0.0,
        vel_north_mps: float | None = None,
        vel_east_mps: float | None = None,
    ) -> tuple[FramePacket, GroundTruth]:
        """Take one picture from any pose, for a drone that is NOT the built-in ``SimDrone``.

        The flight integration uses this: the pose comes from the autopilot
        (ArduPilot SITL) and this world only supplies the camera and the person.
        Move the world's clock and the person with ``advance`` between pictures.
        """
        east_m, north_m = self.frame.to_local(lat_deg, lon_deg)
        return self._capture_pose(
            east_m, north_m, alt_m, roll_deg, pitch_deg, yaw_deg, vel_north_mps, vel_east_mps
        )

    def advance(self, dt_s: float) -> None:
        """Let ``dt_s`` seconds pass: the person drifts and the clock moves on."""
        if dt_s < 0:
            raise ValueError("time cannot go backwards")
        self.person.step(dt_s)
        self.time_utc += timedelta(seconds=dt_s)

    def _capture_pose(
        self,
        east_m: float,
        north_m: float,
        alt_m: float,
        roll_deg: float,
        pitch_deg: float,
        yaw_deg: float,
        vel_north_mps: float | None = None,
        vel_east_mps: float | None = None,
    ) -> tuple[FramePacket, GroundTruth]:
        camera_to_ned = rotation_camera_to_ned(roll_deg, pitch_deg, yaw_deg, self.mount)
        image, box = self.camera.capture(
            east_m,
            north_m,
            alt_m,
            yaw_deg,
            camera_to_ned,
            self.person.east_m,
            self.person.north_m,
            self.person.heading_deg,
        )
        frame_id = f"frame-{self._frame_count:06d}"
        self._frame_count += 1
        lat, lon = self.frame.to_latlon(east_m, north_m)
        packet = FramePacket(
            frame_id=frame_id,
            timestamp_utc=self.time_utc,
            image_jpeg=encode_jpeg(image, self.config.jpeg_quality),
            lat_deg=lat,
            lon_deg=lon,
            alt_m=alt_m,
            roll_deg=roll_deg,
            pitch_deg=pitch_deg,
            yaw_deg=yaw_deg % 360.0,
            vel_north_mps=vel_north_mps,
            vel_east_mps=vel_east_mps,
            camera=self.intrinsics,
            mount=self.mount,
        )
        person_lat, person_lon = self.person_latlon
        truth = GroundTruth(
            frame_id=frame_id,
            timestamp_utc=self.time_utc,
            person_lat_deg=person_lat,
            person_lon_deg=person_lon,
            person_in_view=box is not None,
            person_pixel_box=box,
        )
        return packet, truth

    # -- main loop ------------------------------------------------------------

    def fly(
        self, task: SearchTask, max_frames: int | None = None
    ) -> Iterator[tuple[FramePacket, GroundTruth]]:
        """Fly a SearchTask, yielding one (FramePacket, GroundTruth) per camera frame.

        The person keeps drifting while the drone flies. The world's clock carries
        on from where the last task ended, so tasks can be flown back to back.
        """
        waypoints = [self.frame.to_local(w.lat_deg, w.lon_deg) for w in task.waypoints]
        drone = SimDrone(waypoints, task.altitude_m, task.speed_mps)
        dt = self.config.frame_interval_s
        frames_made = 0
        while True:
            yield self._capture(drone)
            frames_made += 1
            if drone.done or (max_frames is not None and frames_made >= max_frames):
                return
            drone.step(dt)
            self.person.step(dt)
            self.time_utc += timedelta(seconds=dt)
