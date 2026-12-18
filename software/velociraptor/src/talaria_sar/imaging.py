"""Small helpers for moving images between numpy arrays and JPEG bytes.

Inside the program an image is a numpy array of shape (height, width, 3),
type uint8, colour order RGB. On the wire (and in our data types) it is JPEG bytes.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image


def encode_jpeg(image: np.ndarray, quality: int = 85) -> bytes:
    """Compress an RGB image array to JPEG bytes."""
    buffer = io.BytesIO()
    Image.fromarray(image, mode="RGB").save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def decode_jpeg(data: bytes) -> np.ndarray:
    """Turn JPEG bytes back into an RGB image array of shape (height, width, 3)."""
    with Image.open(io.BytesIO(data)) as img:
        return np.asarray(img.convert("RGB"))


def make_thumbnail(image: np.ndarray, max_side_px: int = 96) -> np.ndarray:
    """Shrink an image so its longest side is at most ``max_side_px`` pixels."""
    img = Image.fromarray(image, mode="RGB")
    img.thumbnail((max_side_px, max_side_px))  # keeps the aspect ratio
    return np.asarray(img)
