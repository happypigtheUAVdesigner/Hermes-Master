"""The mock camera: makes the picture the drone would see.

How a frame is made:

1. For every pixel, work out which point of the sea it looks at
   (``geo.pixel_to_ground``, the same maths later used to locate detections).
2. Colour that pixel from a sea photo that is "glued" to the sea surface and
   repeated forever, so the water slides past smoothly as the drone flies.
3. If the person is inside the view, paste a person cut-out at the right pixel,
   at the right size for the drone's height.

LIMITS: the pasted person has no matching lighting, wake or waves, and is not
squashed by perspective when the camera is tilted. Good enough to test that the
system's plumbing works. NOT good enough to measure how well a detector works.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from talaria_sar.datatypes import CameraIntrinsics, PixelBox
from talaria_sar.geo import ground_to_pixel, in_image, pixel_to_ground
from talaria_sar.sim.assets import PersonSprite

SKY_COLOUR = np.array([190, 210, 230], dtype=np.uint8)  # used above the horizon


class MockCamera:
    def __init__(
        self,
        intrinsics: CameraIntrinsics,
        sea_texture: np.ndarray,
        person_sprite: PersonSprite,
        texture_gsd_m_per_px: float,
    ) -> None:
        self.intrinsics = intrinsics
        self.sea_texture = sea_texture
        self.person_sprite = person_sprite
        self.texture_gsd = texture_gsd_m_per_px
        # Pixel coordinate grids, made once and reused for every frame.
        self._v, self._u = np.mgrid[0 : intrinsics.height_px, 0 : intrinsics.width_px]

    # -- background -----------------------------------------------------------

    def _render_sea(
        self, drone_east_m: float, drone_north_m: float, alt_m: float, camera_to_ned: np.ndarray
    ) -> np.ndarray:
        north, east = pixel_to_ground(self._u, self._v, self.intrinsics, camera_to_ned, alt_m)
        hits_sea = ~np.isnan(north)
        # Absolute sea position of every pixel -> position in the texture, in pixels.
        tex_h, tex_w = self.sea_texture.shape[:2]
        col = np.nan_to_num((drone_east_m + east) / self.texture_gsd)
        row = np.nan_to_num(-(drone_north_m + north) / self.texture_gsd)  # north is "up"
        # Repeat the photo forever. Every second copy is mirrored so that the
        # edges of neighbouring copies match and no seams show.
        col = np.mod(np.floor(col).astype(np.int64), 2 * tex_w)
        row = np.mod(np.floor(row).astype(np.int64), 2 * tex_h)
        col = np.where(col < tex_w, col, 2 * tex_w - 1 - col)
        row = np.where(row < tex_h, row, 2 * tex_h - 1 - row)
        image = self.sea_texture[row, col]
        image[~hits_sea] = SKY_COLOUR
        return image

    # -- person ---------------------------------------------------------------

    def _paste_person(
        self,
        image: np.ndarray,
        offset_north_m: float,
        offset_east_m: float,
        person_heading_deg: float,
        drone_yaw_deg: float,
        alt_m: float,
        camera_to_ned: np.ndarray,
    ) -> PixelBox | None:
        """Paste the sprite if the person is in view. Returns its pixel box, else None."""
        cam = self.intrinsics
        pixel = ground_to_pixel(offset_north_m, offset_east_m, cam, camera_to_ned, alt_m)
        if pixel is None or not in_image(pixel[0], pixel[1], cam):
            return None
        u, v = pixel

        # How many pixels one metre covers at the person's distance from the lens.
        depth_m = float((camera_to_ned.T @ np.array([offset_north_m, offset_east_m, alt_m]))[2])
        px_per_m = cam.fx_px / depth_m
        sprite = Image.fromarray(self.person_sprite.rgba, mode="RGBA")
        scale = self.person_sprite.length_m * px_per_m / max(sprite.size)
        new_size = (max(2, round(sprite.width * scale)), max(2, round(sprite.height * scale)))
        sprite = sprite.resize(new_size, Image.Resampling.LANCZOS)
        # Turn the sprite to the person's compass heading, as seen in this image
        # (the top of the image points along the drone's heading). PIL rotates
        # anticlockwise for positive angles, hence the minus sign.
        sprite = sprite.rotate(-(person_heading_deg - drone_yaw_deg), expand=True)

        left = round(u - sprite.width / 2.0)
        top = round(v - sprite.height / 2.0)
        canvas = Image.fromarray(image, mode="RGB")
        canvas.paste(sprite, (left, top), mask=sprite)  # mask = use the transparency
        image[:] = np.asarray(canvas)

        # Tight box around the visible (non-transparent) part, clipped to the image.
        bbox = sprite.getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox()
        if bbox is None:
            return None
        x_min = max(0, left + bbox[0])
        y_min = max(0, top + bbox[1])
        x_max = min(cam.width_px - 1, left + bbox[2])
        y_max = min(cam.height_px - 1, top + bbox[3])
        if x_max <= x_min or y_max <= y_min:
            return None
        return PixelBox(x_min=x_min, y_min=y_min, x_max=x_max, y_max=y_max)

    # -- public ---------------------------------------------------------------

    def capture(
        self,
        drone_east_m: float,
        drone_north_m: float,
        alt_m: float,
        drone_yaw_deg: float,
        camera_to_ned: np.ndarray,
        person_east_m: float | None = None,
        person_north_m: float | None = None,
        person_heading_deg: float = 0.0,
    ) -> tuple[np.ndarray, PixelBox | None]:
        """Take one picture.

        Returns (RGB image array, pixel box of the person or None if not in view).
        """
        image = self._render_sea(drone_east_m, drone_north_m, alt_m, camera_to_ned)
        box = None
        if person_east_m is not None and person_north_m is not None:
            box = self._paste_person(
                image,
                person_north_m - drone_north_m,
                person_east_m - drone_east_m,
                person_heading_deg,
                drone_yaw_deg,
                alt_m,
                camera_to_ned,
            )
        return image, box
