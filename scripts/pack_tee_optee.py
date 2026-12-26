#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Unpack a stock MediaTek tee.img, patch BL31 with opteed_mt6789, embed
OP-TEE OS, and re-pack the fixed-size tee_a_optee.img partition image.

The input can be the 752 KiB stock tee.img from the Advan X1 ABPrepTool
package or a full 5 MiB dump of the tee_a partition; shorter inputs are
zero-padded to the partition size.
"""

import argparse
import os
import struct
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loki_tee.cert2 import apply_cert2_overrides, verify_cert2_overrides
from loki_tee.mkimg import find_subpartition, parse_container, serialize_container

DEFAULT_PARTITION_SIZE = 0x500000  # 5 MiB tee_a / tee_b partition


def build_eet_ktm_header(payload_len: int) -> bytes:
    hdr = bytearray(0x240)
    hdr[0:8] = b"EET KTM "
    struct.pack_into("<IIIII", hdr, 8, 0x240, 0x30010001, 1, payload_len, payload_len)
    return bytes(hdr)


def resolve_stock_tee(repo: Path, arg: Path | None) -> Path:
    if arg is not None:
        return arg
    candidates = []
    env = os.environ.get("STOCK_TEE_IMG")
    if env:
        candidates.append(Path(env))
    candidates += [
        repo / "stock" / "tee.img",
        repo / "private" / "prebuilt" / "tee_a.img",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SystemExit(
        "ERROR: no stock tee.img found; pass --stock-tee or set STOCK_TEE_IMG"
    )


def main() -> None:
    repo = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--stock-tee",
        type=Path,
        default=None,
        help="stock tee.img (ABPrepTool) or full tee_a partition dump",
    )
    ap.add_argument("--opteed-elf", type=Path, required=True)
    ap.add_argument("--opteed-bin", type=Path, required=True)
    ap.add_argument("--optee-bin", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=repo / "build" / "tee_a_optee.img")
    ap.add_argument("--nm", default="aarch64-linux-gnu-nm")
    ap.add_argument(
        "--container-size",
        type=lambda v: int(v, 0),
        default=DEFAULT_PARTITION_SIZE,
        help="output partition size in bytes (default 0x500000)",
    )
    args = ap.parse_args()

    stock_tee = resolve_stock_tee(repo, args.stock_tee)
    stock_raw = stock_tee.read_bytes()
    if len(stock_raw) > args.container_size:
        raise SystemExit(
            f"ERROR: {stock_tee} is {len(stock_raw)} B, larger than container "
            f"size {args.container_size} B"
        )
    if len(stock_raw) < args.container_size:
        stock_raw += b"\x00" * (args.container_size - len(stock_raw))
    parts = parse_container(stock_raw)

    atf = find_subpartition(parts, "atf")
    tee = find_subpartition(parts, "tee")
    assert atf is not None and tee is not None

    with tempfile.TemporaryDirectory() as td:
        bl31_in = Path(td) / "mt6789_bl31.bin"
        bl31_out = Path(td) / "mt6789_bl31_opteed.bin"
        bl31_in.write_bytes(bytes(atf.data))
        subprocess.run(
            [
                sys.executable,
                str(repo / "opteed_mt6789" / "patch_bl31.py"),
                "--elf",
                str(args.opteed_elf),
                "--bin",
                str(args.opteed_bin),
                "--bl31-in",
                str(bl31_in),
                "--bl31-out",
                str(bl31_out),
                "--nm",
                args.nm,
            ],
            check=True,
        )
        bl31_bytes = bl31_out.read_bytes()

    assert len(bl31_bytes) == atf.dsize, f"BL31 size mismatch: {len(bl31_bytes)} vs {atf.dsize}"
    atf.update_data(bl31_bytes)

    optee_payload = args.optee_bin.read_bytes()
    optee_padded = optee_payload + b"\x00" * ((-len(optee_payload)) % 16)
    tee.update_data(build_eet_ktm_header(len(optee_padded)) + optee_padded)

    overridden = apply_cert2_overrides(parts, mode="override")
    print("cert2 overridden:", overridden)

    out_bytes = serialize_container(parts, args.container_size)
    assert len(out_bytes) == args.container_size
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(out_bytes)

    vparts = parse_container(args.out.read_bytes())
    verified = verify_cert2_overrides(vparts, mode="override")
    print("cert2 verified:", verified)
    vatf = find_subpartition(vparts, "atf")
    vtee = find_subpartition(vparts, "tee")
    assert vatf is not None and vtee is not None
    assert bytes(vatf.data) == bl31_bytes
    assert bytes(vtee.data[0x240:]) == optee_padded
    print(f"Packed {args.out} ({len(out_bytes):,} B, sha256={sha256(out_bytes).hexdigest()})")


if __name__ == "__main__":
    main()
