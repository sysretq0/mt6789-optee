#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""List and extract mkimg subpartitions from MediaTek tee.img / lk.img."""

import argparse
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loki_tee.mkimg import parse_container


def labelled_parts(parts):
    last = None
    for index, part in enumerate(parts):
        if part.name in ("cert1", "cert2") and last is not None:
            yield index, f"{last}.{part.name}", part
        else:
            if part.name not in ("cert1", "cert2"):
                last = part.name
            yield index, part.name, part


def cmd_list(args) -> int:
    raw = args.image.read_bytes()
    parts = parse_container(raw)
    print(f"{args.image}: {len(raw)} B, {len(parts)} subpartition(s)")
    print(f"{'idx':>3}  {'name':<12} {'offset':>10} {'size':>9} {'align':>5}  sha256")
    for index, label, part in labelled_parts(parts):
        digest = hashlib.sha256(bytes(part.data)).hexdigest()
        print(
            f"{index:>3}  {label:<12} 0x{part.offset:08x} {part.dsize:>9} "
            f"{part.align:>5}  {digest}"
        )
    return 0


def cmd_extract(args) -> int:
    parts = parse_container(args.image.read_bytes())
    for _, label, part in labelled_parts(parts):
        if label == args.name:
            args.out.write_bytes(bytes(part.data))
            print(f"extracted {label} ({part.dsize} B) -> {args.out}")
            return 0
    raise SystemExit(f"ERROR: subpartition '{args.name}' not found in {args.image}")


def cmd_extract_all(args) -> int:
    parts = parse_container(args.image.read_bytes())
    args.outdir.mkdir(parents=True, exist_ok=True)
    for _, label, part in labelled_parts(parts):
        out = args.outdir / f"{label}.bin"
        out.write_bytes(bytes(part.data))
        print(f"extracted {label} ({part.dsize} B) -> {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="list subpartitions")
    p_list.add_argument("image", type=Path)
    p_list.set_defaults(func=cmd_list)

    p_ext = sub.add_parser("extract", help="extract one subpartition by name")
    p_ext.add_argument("image", type=Path)
    p_ext.add_argument("name", help="e.g. atf, tee, atf.cert1, tee.cert2")
    p_ext.add_argument("out", type=Path)
    p_ext.set_defaults(func=cmd_extract)

    p_all = sub.add_parser("extract-all", help="extract every subpartition")
    p_all.add_argument("image", type=Path)
    p_all.add_argument("outdir", type=Path)
    p_all.set_defaults(func=cmd_extract_all)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
