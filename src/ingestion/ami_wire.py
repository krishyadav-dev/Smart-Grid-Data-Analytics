"""Field protocol between the Layer 1 AMI field process (the meters) and the Layer 2 head-end system (HES).

A frame is ``u32 body_length`` followed by the body.  The body is ``u8 type | u32 header_length | header |
blob``; the header is compact UTF-8 JSON and the blob raw big-endian arrays.  Measured values travel as the
scaled integers the meter registers hold (``config/ami_map.yaml``), and the HES applies the scale, exactly as
the gateway does with ``config/register_map.yaml``.  This is a data-model-aligned protocol (IS 15959-2 object
names and OBIS codes), **not** DLMS/COSEM (no HDLC, A-XDR or security association: decision recorded at
project start).

======  =========  ================================================================================================
Type    Direction  Content
======  =========  ================================================================================================
0x01    field->HES HELLO: series start, step, replay speed, current simulated time, the meters of every group
0x10    HES->field READ_PROFILE ``{req_id, group, from_block, n_blocks}`` (block index counted from series start)
0x11    field->HES PROFILE ``{req_id, group, from_block, n_blocks, meters}`` + blob ``(n_meters, n, 2) >u2``
                   (Wh, V x 100; 0xFFFF = no data).  ``n`` may be smaller than requested (blocks not yet complete)
0x12    HES->field READ_DAILY ``{req_id, group, day}`` (ISO date)
0x13    field->HES DAILY ``{req_id, group, day, meters}`` + blob ``(n_meters,) >f4`` (NaN = no data)
0x14    HES->field READ_LOG ``{req_id, group, after_seq: {meter: seq}}``
0x15    field->HES LOG ``{req_id, group, entries: {meter: [[seq, event_id, "ISO minute", v100 | null], ...]}}``
0x20    field->HES PUSH ``{meter, setup, rtc, esw}`` (IS 15959-2 Table 8: device id, push setup id, clock, ESW)
0x7F    field->HES ERROR ``{req_id, error}``
======  =========  ================================================================================================

Pure functions, no I/O, so the same code serves the live TCP path and the in-process batch path.
"""

from __future__ import annotations

import asyncio
import json
import struct
from dataclasses import dataclass
from typing import Optional

import numpy as np

HELLO, READ_PROFILE, PROFILE, READ_DAILY, DAILY, READ_LOG, LOG, PUSH, ERROR = (
    0x01, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x20, 0x7F)
TYPE_NAMES = {HELLO: "HELLO", READ_PROFILE: "READ_PROFILE", PROFILE: "PROFILE", READ_DAILY: "READ_DAILY",
              DAILY: "DAILY", READ_LOG: "READ_LOG", LOG: "LOG", PUSH: "PUSH", ERROR: "ERROR"}
U16_MISSING = 0xFFFF
MAX_FRAME = 64 * 1024 * 1024
_HEAD = struct.Struct(">BI")      # type, header length


@dataclass
class Frame:
    type: int
    header: dict
    blob: bytes = b""

    @property
    def name(self) -> str:
        return TYPE_NAMES.get(self.type, hex(self.type))


def encode_frame(ftype: int, header: dict, blob: bytes = b"") -> bytes:
    h = json.dumps(header, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    body = _HEAD.pack(ftype, len(h)) + h + blob
    return struct.pack(">I", len(body)) + body


def decode_body(body: bytes) -> Frame:
    if len(body) < _HEAD.size:
        raise ValueError("frame body too short")
    ftype, hlen = _HEAD.unpack_from(body)
    if _HEAD.size + hlen > len(body):
        raise ValueError("frame header exceeds the body")
    header = json.loads(body[_HEAD.size:_HEAD.size + hlen].decode("utf-8"))
    return Frame(ftype, header, bytes(body[_HEAD.size + hlen:]))


def decode_frame(data: bytes) -> Frame:
    """Decode one complete frame (length prefix included)."""
    (n,) = struct.unpack_from(">I", data)
    if n != len(data) - 4:
        raise ValueError(f"frame length {n} != {len(data) - 4}")
    return decode_body(data[4:])


async def read_frame(reader: asyncio.StreamReader) -> Optional[Frame]:
    """Next frame from a stream, or None at a clean end of stream."""
    try:
        raw = await reader.readexactly(4)
    except asyncio.IncompleteReadError as exc:
        if not exc.partial:
            return None
        raise
    (n,) = struct.unpack(">I", raw)
    if n > MAX_FRAME:
        raise ValueError(f"frame of {n} bytes exceeds {MAX_FRAME}")
    return decode_body(await reader.readexactly(n))


# ---- profile blob ---------------------------------------------------------------------------------------------------

def pack_profile(wh: np.ndarray, v100: np.ndarray) -> bytes:
    """``wh`` and ``v100`` (n_meters, n) of u16, 0xFFFF = no data -> blob."""
    if wh.shape != v100.shape:
        raise ValueError("wh and v100 must have the same shape")
    out = np.stack([wh, v100], axis=-1).astype(">u2")
    return out.tobytes()


def unpack_profile(blob: bytes, n_meters: int, n: int) -> tuple[np.ndarray, np.ndarray]:
    a = np.frombuffer(blob, dtype=">u2")
    if a.size != n_meters * n * 2:
        raise ValueError(f"profile blob holds {a.size} values, expected {n_meters * n * 2}")
    a = a.reshape(n_meters, n, 2).astype(np.uint16)
    return a[..., 0], a[..., 1]


def pack_daily(kwh: np.ndarray) -> bytes:
    """float32 daily energies, NaN = no data."""
    return np.asarray(kwh, dtype=">f4").tobytes()


def unpack_daily(blob: bytes, n_meters: int) -> np.ndarray:
    a = np.frombuffer(blob, dtype=">f4")
    if a.size != n_meters:
        raise ValueError(f"daily blob holds {a.size} values, expected {n_meters}")
    return a.astype(np.float32)


# ---- Event Status Word ----------------------------------------------------------------------------------------------

def esw_hex(bits) -> str:
    """128-bit Event Status Word with the given bits set, as 32 hex digits."""
    word = 0
    for b in bits:
        if not 0 <= b < 128:
            raise ValueError(f"ESW bit {b} outside 0..127")
        word |= 1 << b
    return f"{word:032x}"


def esw_int(h: str) -> int:
    return int(h, 16)
