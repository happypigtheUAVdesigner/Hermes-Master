"""Building blocks shared by every data type in the system.

CONVENTIONS (the whole project follows these):

* Units are written in the field name: ``alt_m`` (metres), ``yaw_deg`` (degrees),
  ``speed_mps`` (metres per second), ``width_px`` (pixels).
* Latitude / longitude are WGS-84 decimal degrees (what GPS gives you).
* Altitude is height above the sea surface, in metres.
* Timestamps are UTC and must carry a timezone.
* Angles follow the aerospace / MAVLink convention:
  yaw 0 = north and increases clockwise (90 = east),
  pitch positive = nose up, roll positive = right wing down.
* Images travel as JPEG bytes. In JSON they are written as URL-safe base64 text
  (base64 that uses ``-`` and ``_`` instead of ``+`` and ``/``).
"""

from __future__ import annotations

import math
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field

# The message formats are FROZEN at this version: several phases are built in
# parallel against them. If a field must be added, removed or change meaning:
#   1. agree it with everyone who uses the type,
#   2. bump this number,
#   3. run `uv run sar-schemas` to rewrite schemas/ and the lock file.
# A unit test fails if the schemas change without those steps.
#
# HISTORY
#   1.0  Phase 0. The five messages.
#   1.1  Phase 5 (integration). Only ADDS things, so every 1.0 message is still valid:
#        FramePacket: optional vel_north_mps / vel_east_mps.
#        SearchTask:  optional track_spacing_m, expected_duration_s,
#                     probability_of_success, orbit_radius_m.
#        New messages: DroneStatus (telemetry) and OperatorDecision (the human's answer).
#        Why each proposal was applied or rejected: the phase 5 notes.
SCHEMA_VERSION = "1.1"

# Reusable "number with limits" types. Pydantic rejects values outside the range.
Latitude = Annotated[float, Field(ge=-90.0, le=90.0, description="WGS-84 latitude, degrees")]
Longitude = Annotated[float, Field(ge=-180.0, le=180.0, description="WGS-84 longitude, degrees")]
Score = Annotated[float, Field(ge=0.0, le=1.0, description="Confidence from 0 (no) to 1 (sure)")]


class SarModel(BaseModel):
    """Base class for every message. Adds strict checking and JSON helpers."""

    model_config = ConfigDict(
        extra="forbid",  # a misspelt field name is an error, not silently ignored
        validate_assignment=True,  # values are re-checked when you change a field
        ser_json_bytes="base64",  # bytes (JPEG images) become base64 text in JSON
        val_json_bytes="base64",  # ...and are decoded back when reading JSON
    )

    def to_json(self, indent: int | None = None) -> str:
        """Turn this object into a JSON string (ready for a file or the radio link)."""
        return self.model_dump_json(indent=indent)

    @classmethod
    def from_json(cls, text: str | bytes) -> Self:
        """Rebuild an object from JSON. Raises ``ValidationError`` if anything is wrong."""
        return cls.model_validate_json(text)


class CameraIntrinsics(SarModel):
    """Pinhole camera model: how a direction in front of the lens maps to a pixel.

    ``fx_px``/``fy_px`` are the focal length measured in pixels.
    ``cx_px``/``cy_px`` is the pixel where the optical axis (lens centre) lands.
    Pixel (0, 0) is the centre of the top-left pixel; u goes right, v goes down.
    """

    width_px: int = Field(gt=0, description="Image width in pixels")
    height_px: int = Field(gt=0, description="Image height in pixels")
    fx_px: float = Field(gt=0, description="Focal length along x, in pixels")
    fy_px: float = Field(gt=0, description="Focal length along y, in pixels")
    cx_px: float = Field(description="Principal point x, in pixels")
    cy_px: float = Field(description="Principal point y, in pixels")

    @classmethod
    def from_hfov(cls, width_px: int, height_px: int, hfov_deg: float) -> CameraIntrinsics:
        """Build intrinsics from image size and horizontal field of view.

        This assumes square pixels and a perfect lens with no distortion, which
        is fine for simulation. A real camera needs to be calibrated.
        """
        fx = (width_px / 2.0) / math.tan(math.radians(hfov_deg) / 2.0)
        return cls(
            width_px=width_px,
            height_px=height_px,
            fx_px=fx,
            fy_px=fx,
            cx_px=(width_px - 1) / 2.0,
            cy_px=(height_px - 1) / 2.0,
        )


class CameraMount(SarModel):
    """How the camera is attached to the drone."""

    tilt_down_deg: float = Field(
        default=90.0,
        ge=0.0,
        le=90.0,
        description="0 = looking forward at the horizon, 90 = straight down (nadir)",
    )
    stabilised: bool = Field(
        default=True,
        description=(
            "True = a gimbal cancels the drone's roll and pitch, so only yaw turns the "
            "camera. False = the camera is bolted to the airframe and tilts with it."
        ),
    )


class PixelBox(SarModel):
    """A rectangle in an image, in pixels. (x_min, y_min) is the top-left corner."""

    x_min: float = Field(ge=0)
    y_min: float = Field(ge=0)
    x_max: float = Field(ge=0)
    y_max: float = Field(ge=0)

    @property
    def center(self) -> tuple[float, float]:
        """Centre of the box as (u, v) pixels."""
        return ((self.x_min + self.x_max) / 2.0, (self.y_min + self.y_max) / 2.0)

    @property
    def width(self) -> float:
        return self.x_max - self.x_min

    @property
    def height(self) -> float:
        return self.y_max - self.y_min


class GeoBounds(SarModel):
    """A lat/lon rectangle (edges run north-south and east-west)."""

    south_deg: Latitude
    west_deg: Longitude
    north_deg: Latitude
    east_deg: Longitude


class Waypoint(SarModel):
    """One point the drone should fly to."""

    lat_deg: Latitude
    lon_deg: Longitude
    alt_m: float = Field(gt=0, description="Height above the sea surface, metres")
