# SPDX-License-Identifier: GPL-3.0-or-later
#
# Attribution & License Compliance:
#   The MediaTek cert2 ASN.1 hash-override structure is derived from
#   liblk / Fenrir by Roger Ortiz (R0rt1z2), licensed under GNU GPL v3.0.
#   See LICENSE in the repository root for full GPL-3.0 terms.
"""MediaTek cert2 ASN.1 hash bypasses matching the *current* liblk convention.

Reference (upstream master, 2026)::

    liblk/structures/certificate.py   # children 9/10 (image), 13/14 (header)
    kaeru/utils/patch.py              # build_bypass_cert2_override / _wrap

Differences from the old 2023 implementation this replaces:

* **OID values are read from the certificate**, not hardcoded. liblk's
  ``Certificate.build_hash_override_block`` takes the OID TLVs from the parsed
  TBS sequence (indices 13 and 9).
* **Hashes are BIT STRINGs** (``03 21 00 <32 bytes>``), as produced by
  liblk's ``pyasn1`` ``BitString(hexValue=...)``. The old code assumed
  ``02 20``/``04 20`` and, because its OID pattern swallowed the BIT STRING
  header, wrote the image hash 2 bytes late - corrupting the following OID
  and breaking the certificate chain.
* **Only partitions whose cert2 no longer matches are re-signed**, exactly
  like ``kaeru.utils.patch.apply_cert_bypass`` (which skips partitions where
  ``matches_cert2()`` is true). Overriding an untouched, validly signed
  partition only adds a broken cert chain.

The small DER reader below is byte-equivalent to liblk's pyasn1 re-encode for
32-byte SHA-256 digests, without adding a pyasn1 dependency.
"""
from __future__ import annotations

from dataclasses import dataclass

from .mkimg import LOKI_SUBPART_NAMES, Subpartition

# liblk certificate.py: child indices inside the TBS (top-level [0]) SEQUENCE.
IMAGE_HASH_OID_INDEX = 9
IMAGE_HASH_INDEX = 10
HEADER_HASH_OID_INDEX = 13
HEADER_HASH_INDEX = 14

CERT_BYPASS_MODES = ("override", "wrap")


class Cert2VerificationError(ValueError):
    """Raised when a subpartition's cert2 bypass is missing or malformed."""


@dataclass(frozen=True)
class _TLV:
    offset: int
    tag: int
    content_start: int
    content_len: int

    @property
    def header_len(self) -> int:
        return self.content_start - self.offset

    @property
    def total_len(self) -> int:
        return self.header_len + self.content_len


def _read_tlv(buf: bytes | bytearray, pos: int) -> _TLV:
    if pos + 2 > len(buf):
        raise Cert2VerificationError("cert2: truncated DER TLV")
    tag = buf[pos]
    length = buf[pos + 1]
    p = pos + 2
    if length & 0x80:
        nbytes = length & 0x7F
        if nbytes == 0 or nbytes > 4 or p + nbytes > len(buf):
            raise Cert2VerificationError("cert2: invalid long-form DER length")
        length = int.from_bytes(buf[p : p + nbytes], "big")
        p += nbytes
    if p + length > len(buf):
        raise Cert2VerificationError("cert2: DER value exceeds buffer")
    return _TLV(pos, tag, p, length)


def _encode_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _encode_tlv(tag: int, content: bytes) -> bytes:
    return bytes([tag]) + _encode_len(len(content)) + content


def _bitstring(digest: bytes) -> bytes:
    """liblk ``BitString(hexValue=digest.hex())`` -> ``03 21 00 <digest>``."""
    if len(digest) != 32:
        raise ValueError("SHA-256 digest must be 32 bytes")
    return _encode_tlv(0x03, b"\x00" + bytes(digest))


class Certificate:
    """Parsed cert2 certificate; OIDs and hash fields come from the DER itself."""

    def __init__(self, raw: bytes | bytearray):
        self.raw = bytes(raw)
        top = _read_tlv(self.raw, 0)
        if top.tag != 0x30:
            raise Cert2VerificationError("cert2: top-level element is not a SEQUENCE")
        tbs = _read_tlv(self.raw, top.content_start)
        if tbs.tag != 0x30:
            raise Cert2VerificationError("cert2: TBS element is not a SEQUENCE")

        self._top_children: list[_TLV] = []
        pos = top.content_start
        end = pos + top.content_len
        while pos < end:
            tlv = _read_tlv(self.raw, pos)
            self._top_children.append(tlv)
            pos += tlv.total_len

        self._children: list[_TLV] = []
        pos = tbs.content_start
        end = pos + tbs.content_len
        while pos < end:
            tlv = _read_tlv(self.raw, pos)
            self._children.append(tlv)
            pos += tlv.total_len

        if len(self._children) <= max(HEADER_HASH_INDEX, IMAGE_HASH_INDEX):
            raise Cert2VerificationError("cert2: TBS has too few elements")
        for oid_idx, hash_idx in (
            (IMAGE_HASH_OID_INDEX, IMAGE_HASH_INDEX),
            (HEADER_HASH_OID_INDEX, HEADER_HASH_INDEX),
        ):
            oid, digest = self._children[oid_idx], self._children[hash_idx]
            if oid.tag != 0x06:
                raise Cert2VerificationError(f"cert2: child {oid_idx} is not an OID")
            if digest.tag != 0x03 or digest.content_len != 33:
                raise Cert2VerificationError(f"cert2: child {hash_idx} is not a 32-byte BIT STRING")
            if self.raw[digest.content_start] != 0:
                raise Cert2VerificationError(f"cert2: child {hash_idx} has unused bits set")

    @classmethod
    def from_bytes(cls, raw: bytes | bytearray) -> "Certificate":
        return cls(raw)

    def _tlv_bytes(self, tlv: _TLV) -> bytes:
        return self.raw[tlv.offset : tlv.offset + tlv.total_len]

    def embedded_hashes(self) -> tuple[bytes, bytes]:
        """Return ``(header_hash, image_hash)`` stored in the signed cert."""

        def digest(index: int) -> bytes:
            tlv = self._children[index]
            return self.raw[tlv.content_start + 1 : tlv.content_start + tlv.content_len]

        return digest(HEADER_HASH_INDEX), digest(IMAGE_HASH_INDEX)

    def matches(self, header_hash: bytes, image_hash: bytes) -> bool:
        return self.embedded_hashes() == (bytes(header_hash), bytes(image_hash))

    def encode_with_hashes(self, header_hash: bytes, image_hash: bytes) -> bytes:
        """Re-encode the full certificate with new hashes (liblk encode_with_hashes)."""
        tbs_body = bytearray()
        for i, tlv in enumerate(self._children):
            if i == IMAGE_HASH_INDEX:
                tbs_body += _bitstring(image_hash)
            elif i == HEADER_HASH_INDEX:
                tbs_body += _bitstring(header_hash)
            else:
                tbs_body += self._tlv_bytes(tlv)
        new_tbs = _encode_tlv(0x30, bytes(tbs_body))

        top_body = bytearray()
        for i, tlv in enumerate(self._top_children):
            top_body += new_tbs if i == 0 else self._tlv_bytes(tlv)
        return _encode_tlv(0x30, bytes(top_body))

    def build_hash_override_block(self, header_hash: bytes, image_hash: bytes) -> bytes:
        """Build the context-specific [0] block (liblk build_hash_override_block)."""
        content = (
            self._tlv_bytes(self._children[HEADER_HASH_OID_INDEX])
            + _bitstring(header_hash)
            + self._tlv_bytes(self._children[IMAGE_HASH_OID_INDEX])
            + _bitstring(image_hash)
        )
        return _encode_tlv(0xA0, content)


def _unwrap_cert2(data: bytes | bytearray) -> bytes:
    """Recover the original signed certificate from a bypass blob."""
    data = bytes(data)
    if not data:
        return data
    if data[0] == 0xA0:
        tlv = _read_tlv(data, 0)
        if tlv.tag != 0xA0:
            raise Cert2VerificationError("cert2: malformed [0] override block")
        return data[tlv.content_start + tlv.content_len :]
    if data[0] == 0x03:
        tlv = _read_tlv(data, 0)
        if tlv.tag != 0x03 or tlv.content_len < 1:
            raise Cert2VerificationError("cert2: malformed BIT STRING wrap")
        return data[tlv.content_start + 1 : tlv.content_start + tlv.content_len]
    return data


def apply_cert2_overrides(parts: list[Subpartition], mode: str = "override") -> list[str]:
    """Re-sign only the primaries whose cert2 no longer matches (Kaeru behavior)."""
    if mode not in CERT_BYPASS_MODES:
        raise ValueError(f"Unknown cert bypass mode {mode!r}; expected {CERT_BYPASS_MODES}")
    # Sync headers/dsize after all payload/patch modifications are in place.
    for part in parts:
        part.update_data(part.data)

    overridden: list[str] = []
    for part in parts:
        if not part.is_primary or part.cert2 is None:
            continue
        if part.name.startswith("cert") or part.name in LOKI_SUBPART_NAMES:
            continue
        raw_cert2 = bytes(part.cert2.data)
        original = _unwrap_cert2(raw_cert2)
        cert = Certificate.from_bytes(original)
        header_hash, image_hash = part.hashes()
        if cert.matches(header_hash, image_hash):
            # Untouched: keep (or restore) the original, validly signed certificate.
            if raw_cert2 != original:
                part.cert2.update_data(original)
            continue
        if mode == "wrap":
            verified_copy = _encode_tlv(0x03, b"\x00" + original)
            bypassed = verified_copy + cert.encode_with_hashes(header_hash, image_hash)
        else:
            bypassed = cert.build_hash_override_block(header_hash, image_hash) + original
        part.cert2.update_data(bypassed)
        overridden.append(part.name)
    return overridden


def verify_cert2_overrides(parts: list[Subpartition], mode: str = "override") -> list[str]:
    """Verify every signed primary carries the expected cert2 state for ``mode``."""
    if mode not in CERT_BYPASS_MODES:
        raise ValueError(f"Unknown cert bypass mode {mode!r}; expected {CERT_BYPASS_MODES}")
    verified: list[str] = []
    for part in parts:
        if not part.is_primary or part.cert2 is None:
            continue
        cert2 = bytes(part.cert2.data)
        header_hash, image_hash = part.hashes()

        if cert2.startswith(b"\x30"):
            # Untouched partition: original signed cert must still match.
            if not Certificate.from_bytes(cert2).matches(header_hash, image_hash):
                raise Cert2VerificationError(f"{part.name}: original cert2 no longer matches")
        else:
            original = _unwrap_cert2(cert2)
            cert = Certificate.from_bytes(original)
            if cert.matches(header_hash, image_hash):
                raise Cert2VerificationError(f"{part.name}: unnecessary cert2 bypass")
            if mode == "wrap":
                if not cert2.startswith(b"\x03"):
                    raise Cert2VerificationError(f"{part.name}: missing BIT STRING wrap")
                wrap_tlv = _read_tlv(cert2, 0)
                forged = cert2[wrap_tlv.offset + wrap_tlv.total_len :]
                if forged != cert.encode_with_hashes(header_hash, image_hash):
                    raise Cert2VerificationError(f"{part.name}: wrapped hash mismatch")
            else:
                tlv = _read_tlv(cert2, 0)
                expected = cert.build_hash_override_block(header_hash, image_hash)
                if cert2[tlv.offset : tlv.offset + tlv.total_len] != expected:
                    raise Cert2VerificationError(f"{part.name}: cert2 [0] override mismatch")
        verified.append(part.name)
    return verified
