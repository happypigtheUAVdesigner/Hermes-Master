"""Wire format: how a Candidate or Verdict becomes bytes for the radio, and back.

Two formats, chosen per message by the sender. The receiver reads the first
byte and handles either one, so both ends do not have to agree in advance.

``json``     The message's own ``to_json()`` text. Simple and readable, but
             JPEG bytes inside JSON must be written as base64 text, which makes
             them 33 % bigger.
``compact``  The same fields, but the two JPEGs travel as raw bytes after a
             small JSON header. Same information, fewer bytes on a weak radio.

Layout of one message:

    byte 0      format: b"J" (json) or b"C" (compact)
    byte 1      kind:   b"c" (Candidate) or b"v" (Verdict)
    json:       the rest is the message's JSON text
    compact:    4 bytes  header length (unsigned, big-endian)
                header   JSON of every field except the two images
                4 bytes  crop length
                crop     raw JPEG bytes
                rest     thumbnail, raw JPEG bytes

This is a LOCAL ADAPTER. The frozen Candidate/Verdict types are not changed:
``decode`` always gives back exactly the object that was encoded.
"""

from __future__ import annotations

import json
import struct

from talaria_sar.datatypes import Candidate, Verdict

FORMAT_JSON = b"J"
FORMAT_COMPACT = b"C"
KIND_CANDIDATE = b"c"
KIND_VERDICT = b"v"

WIRE_FORMATS = ("compact", "json")

_LENGTH = struct.Struct(">I")  # one unsigned 32-bit number, big-endian


class WireError(ValueError):
    """The bytes are not a message this code understands (corrupt or foreign)."""


def encode(message: Candidate | Verdict, wire_format: str = "compact") -> bytes:
    """Turn a Candidate or Verdict into bytes ready to send."""
    if wire_format not in WIRE_FORMATS:
        raise ValueError(f"wire_format must be one of {WIRE_FORMATS}, not {wire_format!r}")

    if isinstance(message, Verdict):
        # A Verdict has no images, so "compact" has nothing to save. Always JSON.
        return FORMAT_JSON + KIND_VERDICT + message.to_json().encode()
    if not isinstance(message, Candidate):
        raise TypeError(f"cannot send a {type(message).__name__} over the link")

    if wire_format == "json":
        return FORMAT_JSON + KIND_CANDIDATE + message.to_json().encode()

    # Compact: everything except the images as JSON, then the images as raw bytes.
    header = message.model_dump(mode="json", exclude={"crop_jpeg", "thumbnail_jpeg"})
    header_bytes = json.dumps(header, separators=(",", ":")).encode()
    return b"".join(
        [
            FORMAT_COMPACT,
            KIND_CANDIDATE,
            _LENGTH.pack(len(header_bytes)),
            header_bytes,
            _LENGTH.pack(len(message.crop_jpeg)),
            message.crop_jpeg,
            message.thumbnail_jpeg,
        ]
    )


def decode(data: bytes) -> Candidate | Verdict:
    """Turn received bytes back into a Candidate or Verdict.

    Raises ``WireError`` if the bytes are damaged or not one of our messages.
    """
    if len(data) < 2:
        raise WireError("message too short")
    wire_format, kind, body = data[0:1], data[1:2], data[2:]
    try:
        if wire_format == FORMAT_JSON:
            if kind == KIND_CANDIDATE:
                return Candidate.from_json(body)
            if kind == KIND_VERDICT:
                return Verdict.from_json(body)
            raise WireError(f"unknown message kind {kind!r}")

        if wire_format == FORMAT_COMPACT and kind == KIND_CANDIDATE:
            (header_len,) = _LENGTH.unpack_from(body, 0)
            header_end = _LENGTH.size + header_len
            header = json.loads(body[_LENGTH.size : header_end])
            (crop_len,) = _LENGTH.unpack_from(body, header_end)
            crop_start = header_end + _LENGTH.size
            crop_end = crop_start + crop_len
            if crop_end > len(body):
                raise WireError("message cut short")
            return Candidate.model_validate(
                {
                    **header,
                    "crop_jpeg": body[crop_start:crop_end],
                    "thumbnail_jpeg": body[crop_end:],
                }
            )
    except WireError:
        raise
    except Exception as exc:  # bad JSON, bad lengths, failed validation...
        raise WireError(f"could not decode message: {exc}") from exc
    raise WireError(f"unknown wire format {wire_format!r} / kind {kind!r}")
