# Architecture & Boot Flow

## Boot chain

```
Stock LK (EL3) → Loki (EL3/EL2) → U-Boot (EL2) → Linux (Non-Secure EL2)
                        │
                        └─ loads tee_a/tee_b:
                             atf  = stock BL31 v2.4 + opteed_mt6789 cave
                             tee  = EET KTM header + OP-TEE OS (tee-pager_v2.bin)
```

- The `tee_a` / `tee_b` partition is a 5 MiB MediaTek mkimg container holding
  the Arm Trusted Firmware BL31 (`atf`) and the secure OS payload (`tee`),
  each with `cert1` / `cert2` signature subpartitions.
- Stock BL31 is vendor-signed and cannot be replaced on a locked device.
  `opteed_mt6789` is therefore written into dead `tbase` RX space inside the
  stock BL31 image, and its dispatcher/SPD tables are wired by patching BL31
  data structures in place. The modified `atf` payload is re-signed for the
  chain check via the MediaTek cert2 hash override (liblk/Loki convention) —
  the same technique applied to `tee`.
- OP-TEE OS is built for `PLATFORM=mediatek-mt6789` and placed in the `tee`
  subpartition behind a 0x240-byte `EET KTM ` header.

## MT6789 secure-world parameters

| Item | Address / size | Source |
|---|---|---|
| DRAM base | `0x40000000`, 8 GiB (`0x200000000`) | `platform_config.h` / `conf.mk` |
| TZDRAM (OP-TEE core/TA RAM) | `0x70000000`, 32 MiB (`0x02000000`) | `patches/optee_os/0001` |
| Non-secure shared memory (static) | `0x7f600000`, 2 MiB (`0x00200000`) | `patches/optee_os/0001` |
| GICv3 distributor | `0x0c000000` (`GICD_OFFSET 0x0`) | `platform_config.h` |
| GICv3 redistributor | `0x0c040000` (`GICR_OFFSET 0x40000`) | `platform_config.h` |
| Console UART0 | `0x11002000`, 115200 8n1, 26 MHz clock | `platform_config.h` |
| Cores | 8, `CFG_CORE_ARM64_PA_BITS=36`; `core_pos_a64.S` maps MPIDR_EL1.Aff1 to the core index | `conf.mk` / `core_pos_a64.S` |

Mainline Linux reserves the same regions: `tee_mem` at `0x70000000`
(108 MiB no-map carveout, of which OP-TEE uses the first 32 MiB) and
`tee_secmem` at `0x7f600000` (8 MiB no-map, of which 2 MiB is the static
SHMEM). See `docs/mainline-kernel.md`.

## BL31 `opteed_mt6789` cave

Stock BL31 v2.4 is linked at `0x48200000`. The compact SPD replaces the dead
`tbase` range and patches the following structures:

| Item | Address | Notes |
|---|---|---|
| `opteed` code cave | `0x4821c2dc..0x4821cdac` | 0xad0 bytes max; `0x4821cdb0` is BL31 `printf` |
| `opteed_pm` ops table (`spd_pm_ops_t`) | `0x48221078` | 9 qwords (on/off/suspend/finish/migrate/system) |
| `rt_svc_descs[3]` (FAST, OEN 50..63) | `0x4822ad40` | `opteed_setup`, `opteed_smc_handler` |
| `rt_svc_descs[4]` (YIELD/STD, OEN 50..63) | `0x4822ad60` | `opteed_smc_handler` |
| OP-TEE context array | `0x4822f060` | stride `0x250`, 8 cores; `cpu_context_t` header `0x1f0` |
| OP-TEE vector table pointer slot | `0x482302e0` | BL31 `.bss` reuse, clear of Loki state at `0x48230800` |

The patcher sanity-checks the Loki v3 fail-closed opcodes at `0x4820f880`
(`0xd101c3ff`) and `0x482040fc` (`0xd63f01e0`) plus the empty Loki hook cave
(`0x48220800..0x48221000`) before touching the image.

`opteed_mt6789.c` implements the TF-A SPD interface: `opteed_setup`,
`opteed_smc_handler`, the PSCI SPD-PM hooks (CPU on/off/suspend/resume,
system off/reset), the secure-EL1 FIQ interrupt handler, and the OP-TEE
AArch64 vector entry points. It matches the exact context layout of the
MT6789 BL31 v2.4 build (`sizeof(struct optee_context) == 0x210`).

## `tee.img` repacking

`scripts/pack_tee_optee.py`:

1. Parses the stock container (`scripts/loki_tee/mkimg.py`), checks the 752 KiB
   reference / pads to the 5 MiB partition size.
2. Copies the `atf` payload, runs `opteed_mt6789/patch_bl31.py` to inject the
   SPD, asserts the BL31 payload size is unchanged.
3. Builds the `EET KTM ` header (`magic`, version 1, payload length) around
   `tee-pager_v2.bin` (16-byte padded), replaces the `tee` payload.
4. Re-computes the `cert2` image/header hash fields for both modified
   subpartitions (mode `override`), then re-parses the packed image and
   verifies the bypass and both payloads.
5. Writes the 5 MiB `tee_a_optee.img`.

The `cert2` DER reader in `scripts/loki_tee/cert2.py` follows liblk's current
convention (OIDs read from the TBS, hashes as BIT STRINGs) and only re-signs
subpartitions whose hashes actually changed.
