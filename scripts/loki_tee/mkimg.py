# SPDX-License-Identifier: GPL-3.0-or-later
"""Canonical MediaTek mkimg composite container parser and serializer."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from hashlib import sha256

MTK_MAGIC = 0x58881688
MTK_EXT_MAGIC = 0x58891689
MKIMG_HDR_SZ = 512

LOKI_SUBPART_NAME = "loki_payload"
LOKI_HYP_SUBPART_NAME = "loki_hyp"
LOKI_EL3_EXT_SUBPART_NAME = "loki_el3_ext"
LOKI_SUBPART_NAMES = (LOKI_SUBPART_NAME, LOKI_HYP_SUBPART_NAME, LOKI_EL3_EXT_SUBPART_NAME)
LOKI_SUBPART_MAGIC = 0x494B4F4C  # "LOKI"
LOKI_SUBPART_VER = 3
LOKI_SUBPART_HDR_SZ = 64


def align_up(value: int, align: int) -> int:
    if align <= 1:
        return value
    return (value + align - 1) & ~(align - 1)


@dataclass
class Subpartition:
    """Single mkimg entry inside a MediaTek composite image (lk.img / tee.img)."""

    name: str
    offset: int
    dsize: int
    align: int
    header: bytearray
    data: bytearray
    cert1: Subpartition | None = field(default=None, repr=False)
    cert2: Subpartition | None = field(default=None, repr=False)
    is_primary: bool = True

    @property
    def maddr(self) -> int:
        lo = struct.unpack_from("<I", self.header, 40)[0]
        ext = struct.unpack_from("<I", self.header, 48)[0]
        if ext == MTK_EXT_MAGIC:
            hi = struct.unpack_from("<I", self.header, 76)[0]
            return (hi << 32) | lo
        return lo

    @property
    def container_span(self) -> int:
        total = align_up(MKIMG_HDR_SZ + len(self.data), self.align)
        if self.cert1 is not None:
            total += align_up(MKIMG_HDR_SZ + len(self.cert1.data), self.cert1.align)
        if self.cert2 is not None:
            total += align_up(MKIMG_HDR_SZ + len(self.cert2.data), self.cert2.align)
        return total

    def update_data(self, blob: bytes | bytearray) -> None:
        self.data = bytearray(blob)
        self.dsize = len(self.data)
        struct.pack_into("<I", self.header, 4, self.dsize & 0xFFFFFFFF)
        if struct.unpack_from("<I", self.header, 48)[0] == MTK_EXT_MAGIC:
            struct.pack_into("<I", self.header, 72, (self.dsize >> 32) & 0xFFFFFFFF)

    def hashes(self) -> tuple[bytes, bytes]:
        """Return (sha256(512B header), sha256(16B-padded payload)) per MTK cert2 rules."""
        pad = (-len(self.data)) % 16
        hdr_hash = sha256(bytes(self.header)).digest()
        img_hash = sha256(bytes(self.data) + b"\x00" * pad).digest()
        return hdr_hash, img_hash


def build_mkimg_header(
    name: str,
    dsize: int,
    *,
    align: int = 16,
    maddr: int = 0xFFFFFFFF,
    hdr_ver: int = 1,
) -> bytearray:
    """Build a standard 512-byte extended MediaTek mkimg header."""
    encoded = name.encode("ascii")
    if len(encoded) > 32:
        raise ValueError(f"mkimg subpartition name too long (>32 B): {name!r}")
    hdr = bytearray(MKIMG_HDR_SZ)
    struct.pack_into("<I", hdr, 0, MTK_MAGIC)
    struct.pack_into("<I", hdr, 4, dsize & 0xFFFFFFFF)
    hdr[8 : 8 + len(encoded)] = encoded
    struct.pack_into("<I", hdr, 40, maddr & 0xFFFFFFFF)
    struct.pack_into("<I", hdr, 48, MTK_EXT_MAGIC)
    struct.pack_into("<II", hdr, 52, MKIMG_HDR_SZ, hdr_ver)
    struct.pack_into("<I", hdr, 68, align)
    struct.pack_into("<I", hdr, 72, (dsize >> 32) & 0xFFFFFFFF)
    struct.pack_into("<I", hdr, 76, (maddr >> 32) & 0xFFFFFFFF)
    return hdr


def parse_container(raw: bytes) -> list[Subpartition]:
    """Parse all sequential mkimg entries from a composite lk.img or tee.img buffer."""
    parts: list[Subpartition] = []
    primary: Subpartition | None = None
    offset = 0
    total_len = len(raw)

    while offset + MKIMG_HDR_SZ <= total_len:
        magic = struct.unpack_from("<I", raw, offset)[0]
        if magic != MTK_MAGIC:
            break
        header = bytearray(raw[offset : offset + MKIMG_HDR_SZ])
        name = header[8:40].split(b"\x00")[0].decode("ascii", errors="replace").lower()
        dsize_lo = struct.unpack_from("<I", header, 4)[0]
        ext = struct.unpack_from("<I", header, 48)[0]
        if ext == MTK_EXT_MAGIC:
            dsize_hi = struct.unpack_from("<I", header, 72)[0]
            align = struct.unpack_from("<I", header, 68)[0] or 16
        else:
            dsize_hi = 0
            align = 16
        dsize = (dsize_hi << 32) | dsize_lo
        data_start = offset + MKIMG_HDR_SZ
        data_end = data_start + dsize
        if data_end > total_len:
            raise ValueError(
                f"Truncated mkimg subpartition {name!r} at 0x{offset:x}: "
                f"needs {data_end} B, image is {total_len} B"
            )
        next_offset = data_end + ((-data_end) % align)
        part = Subpartition(
            name=name,
            offset=offset,
            dsize=dsize,
            align=align,
            header=header,
            data=bytearray(raw[data_start:data_end]),
        )
        if name in ("cert1", "cert2"):
            if primary is not None:
                setattr(primary, name, part)
            part.is_primary = False
        else:
            primary = part
        parts.append(part)
        offset = next_offset
    return parts


def find_subpartition(parts: list[Subpartition], name: str) -> Subpartition | None:
    target = name.lower()
    for part in parts:
        if part.name == target:
            return part
    return None


def extract_subpartition(raw: bytes, name: str) -> bytes | None:
    """Return raw payload bytes for a named subpartition, or None if not an mkimg container/not found."""
    if len(raw) < MKIMG_HDR_SZ or struct.unpack_from("<I", raw, 0)[0] != MTK_MAGIC:
        return None
    part = find_subpartition(parse_container(raw), name)
    return bytes(part.data) if part is not None else None


def stock_used_end(parts: list[Subpartition]) -> int:
    """Compute the aligned byte offset immediately after all serialized subpartitions."""
    pos = 0
    for part in parts:
        pos += MKIMG_HDR_SZ + len(part.data)
        pos += (-pos) % part.align
    return pos


def serialize_container(
    parts: list[Subpartition],
    container_size: int,
    placed_offsets: dict[str, int] | None = None,
) -> bytes:
    """Serialize subpartitions into a fixed-size composite flash image."""
    placed = placed_offsets or {}
    out = bytearray()
    for part in parts:
        if part.name in placed:
            target_off = placed[part.name]
            if len(out) > target_off:
                raise ValueError(
                    f"Previous subpartitions end at 0x{len(out):x}, overlapping "
                    f"{part.name!r} target offset 0x{target_off:x}"
                )
            out += b"\x00" * (target_off - len(out))
        out += part.header
        out += part.data
        out += b"\x00" * ((-len(out)) % part.align)

    if len(out) > container_size:
        raise ValueError(
            f"Packed image ({len(out):,} B) exceeds container limit ({container_size:,} B)"
        )
    out += b"\x00" * (container_size - len(out))
    return bytes(out)
