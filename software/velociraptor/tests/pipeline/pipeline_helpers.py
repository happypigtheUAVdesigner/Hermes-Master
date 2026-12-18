"""Shared helper functions for the Phase 2 (pipeline) tests.

RULE FOR THESE TESTS: the frames in tests/fixtures/ are synthetic and will be
rebuilt with real photos. So no test here depends on what a fixture image looks
like. Tests that need a detector to find something either use a
``ScriptedDetector`` (which never looks at pixels) or draw their own picture
with ``make_sea_image``.
"""

from datetime import UTC, datetime

import numpy as np

from talaria_sar.datatypes import CameraIntrinsics, CameraMount, FramePacket, PixelBox
from talaria_sar.imaging import encode_jpeg
from talaria_sar.pipeline.detector import Detection


def make_sea_image(
    width: int = 640,
    height: int = 480,
    blob_center: tuple[int, int] | None = None,
    blob_size: int = 24,
    seed: int = 0,
) -> np.ndarray:
    """A noisy blue-green "sea", optionally with one orange square on it."""
    rng = np.random.default_rng(seed)
    image = np.array([20.0, 80.0, 110.0]) + rng.normal(0.0, 5.0, (height, width, 3))
    if blob_center is not None:
        u, v = blob_center
        half = blob_size // 2
        image[v - half : v + half, u - half : u + half] = (235.0, 110.0, 30.0)
    return image.clip(0, 255).astype(np.uint8)


def make_packet(
    image: np.ndarray | None = None,
    *,
    frame_id: str = "frame-000001",
    alt_m: float = 40.0,
    yaw_deg: float = 0.0,
    hfov_deg: float = 90.0,
    tilt_down_deg: float = 90.0,
) -> FramePacket:
    """A FramePacket built in the test, so nothing depends on fixture pixels."""
    if image is None:
        image = make_sea_image()
    height, width = image.shape[:2]
    return FramePacket(
        frame_id=frame_id,
        timestamp_utc=datetime(2026, 1, 1, 2, 0, 0, tzinfo=UTC),
        image_jpeg=encode_jpeg(image, 90),
        lat_deg=1.26,
        lon_deg=104.12,
        alt_m=alt_m,
        roll_deg=0.0,
        pitch_deg=0.0,
        yaw_deg=yaw_deg,
        camera=CameraIntrinsics.from_hfov(width, height, hfov_deg),
        mount=CameraMount(tilt_down_deg=tilt_down_deg, stabilised=True),
    )


def box_at(packet: FramePacket, fx_frac: float, fy_frac: float, size: float = 30.0) -> PixelBox:
    """A box whose top-left corner is at a fraction of the frame size."""
    x = packet.camera.width_px * fx_frac
    y = packet.camera.height_px * fy_frac
    return PixelBox(x_min=x, y_min=y, x_max=x + size, y_max=y + size)


def detection_at(packet: FramePacket, fx_frac: float, fy_frac: float, score: float) -> Detection:
    return Detection(box=box_at(packet, fx_frac, fy_frac), score=score)
