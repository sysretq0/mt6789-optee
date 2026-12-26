#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Patch MT6789 BL31 v2.4 binary with opteed_mt6789 SPD cave."""

import argparse
import struct
import subprocess
from pathlib import Path

BASE = 0x48200000
CAVE_START = 0x4821C2DC
CAVE_END = 0x4821CDAC  # 0x4821cdb0 is BL31 printf
CAVE_MAX = CAVE_END - CAVE_START

PM_TABLE_VA = 0x48221078
RT_SVC_FAST_VA = 0x4822AD40
RT_SVC_STD_VA = 0x4822AD60


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--elf", type=Path, required=True)
    ap.add_argument("--bin", type=Path, required=True)
    ap.add_argument("--bl31-in", type=Path, required=True)
    ap.add_argument("--bl31-out", type=Path, required=True)
    ap.add_argument("--nm", default="aarch64-linux-gnu-nm")
    args = ap.parse_args()

    nm_out = subprocess.check_output([args.nm, str(args.elf)], text=True)
    syms: dict[str, int] = {}
    for line in nm_out.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            syms[parts[2]] = int(parts[0], 16)

    opteed_bytes = args.bin.read_bytes()
    print(f"opteed_mt6789.bin size: {len(opteed_bytes)} / {CAVE_MAX} bytes")
    if len(opteed_bytes) > CAVE_MAX:
        raise SystemExit(
            f"ERROR: opteed_mt6789.bin exceeds cave by {len(opteed_bytes) - CAVE_MAX} bytes"
        )

    buf = bytearray(args.bl31_in.read_bytes())

    # Sanity-check Loki v3 fail-closed opcodes & empty hook cave
    assert struct.unpack_from("<I", buf, 0x0F880)[0] == 0xD101C3FF, "sip_entry mismatch"
    assert struct.unpack_from("<I", buf, 0x040FC)[0] == 0xD63F01E0, "sip_call mismatch"
    assert all(b == 0 for b in buf[0x20800:0x21000]), "Loki hook cave not zero"

    # 1. Wipe old tbase RX cave with NOPs (0xd503201f) then write opteed binary
    for off in range(CAVE_START - BASE, CAVE_END - BASE, 4):
        struct.pack_into("<I", buf, off, 0xD503201F)
    buf[CAVE_START - BASE : CAVE_START - BASE + len(opteed_bytes)] = opteed_bytes

    # 2. Patch opteed_pm table @ 0x48221078 (spd_pm_ops_t: 9 qwords)
    pm_ops = [
        syms["opteed_cpu_on_handler"],
        syms["opteed_cpu_off_handler"],
        syms["opteed_cpu_suspend_handler"],
        syms["opteed_cpu_on_finish_handler"],
        syms["opteed_cpu_suspend_finish_handler"],
        0,  # svc_migrate
        syms["opteed_cpu_migrate_info"],
        syms["opteed_system_off"],
        syms["opteed_system_reset"],
    ]
    for i, addr in enumerate(pm_ops):
        struct.pack_into("<Q", buf, (PM_TABLE_VA - BASE) + i * 8, addr)

    # 3. Patch rt_svc_descs[3] (FAST, OEN 50..63)
    struct.pack_into("<BB", buf, RT_SVC_FAST_VA - BASE, 50, 63)
    struct.pack_into(
        "<QQ", buf, RT_SVC_FAST_VA - BASE + 16, syms["opteed_setup"], syms["opteed_smc_handler"]
    )

    # 4. Patch rt_svc_descs[4] (YIELD/STD, OEN 0..2 -> 50..63)
    struct.pack_into("<BB", buf, RT_SVC_STD_VA - BASE, 50, 63)
    struct.pack_into("<QQ", buf, RT_SVC_STD_VA - BASE + 16, 0, syms["opteed_smc_handler"])

    args.bl31_out.parent.mkdir(parents=True, exist_ok=True)
    args.bl31_out.write_bytes(buf)
    print(f"Wrote {args.bl31_out} ({len(buf)} B)")


if __name__ == "__main__":
    main()
