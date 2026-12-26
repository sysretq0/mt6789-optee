# MT6789 OP-TEE Upstream Status

This document tracks the upstream patch queue, pinned baselines, and the
split between upstream-shaped work and device-specific secure-world glue.

- **Pinned baselines:**
  - `OP-TEE/optee_os` `master`: `b124438b52056f3e7af5dcf3e5e835e20d07765b`
  - `BayLibre/android_hardware_baylibre_optee_keymint` `android-16`: `3b71f699f764b1e59086e61a38168b140c20542b`
- **Patch author / Signed-off-by:** `Diky Vinus <dikyvinus@gmail.com>`
- **Automated gate:** `./scripts/verify_patches.sh` (clean `git apply` on
  pinned baselines, series/orphan check)

---

## 1. Patch Series Layout (5 patches)

| Directory | Count | Scope |
|---|---:|---|
| `patches/optee_os/` | 2 | `plat-mediatek` MT6789 platform flavor (`conf.mk`, `platform_config.h`, `core_pos_a64.S`) and GICv3 support (`main.c` init + secondary-core redistributor setup) |
| `patches/optee_keymint/` | 3 | `TA_setAdditionalAttestationInfo` response offset fix, `CFG_EMBEDDED_KEYBOX` + `KM_SELF_SIGN_CERT` device feature, and boot/vendor patchlevel + RootOfTrust wiring |
| **Total** | **5** | Not every patch is upstream-targeted — see section 3 |

Application order lives in [`patches/series`](../patches/series).

---

## 2. Patch Details

### `optee_os` (upstream-targeted)

1. `0001-plat-mediatek-add-MT6789-platform-flavor.patch`
   - Adds `PLATFORM_FLAVOR=mt6789` to `core/arch/arm/plat-mediatek/conf.mk`
     and `platform_config.h`.
   - 8 cores, GICv3 (`0x0c000000`, GICD `+0x0`, GICR `+0x40000`), 8 GiB DRAM
     at `0x40000000`, TZDRAM `0x70000000` + 32 MiB, SHMEM `0x7f600000` +
     2 MiB, UART0 console at `0x11002000` (26 MHz).
   - Makes the default 1 GiB `CFG_DRAM_SIZE` conditional on the flavor.
   - Adds `core_pos_a64.S` because MT6789 encodes the core index in
     MPIDR_EL1.Aff1 instead of the generic affinity layout.
2. `0002-plat-mediatek-mt6789-add-GICv3-support.patch`
   - Maps the GIC distributor (`GIC_DIST_REG_SIZE`) and the redistributor
     block for all cores (`GIC_REDIST_REG_SIZE * CFG_TEE_CORE_NB_CORE`) as
     secure I/O.
   - Initialises GICv3 via `gic_init_v3()` and implements
     `boot_secondary_init_intc()` with `gic_init_per_cpu()` so secondary
     cores configure their own redistributor interface.

These two patches target upstream `optee_os` and follow existing
`plat-mediatek` conventions (flavor config in `conf.mk`/`platform_config.h`,
platform core-position override in `core_pos_a64.S`, standard GICv3
registration, user-selectable options left overridable). They have not
been posted or acked upstream yet.

### `optee_keymint` (mixed upstream/device-specific)

1. `0001-keymaster-ta-fix-setAdditionalAttestationInfo-respon.patch`
   - Advances `out` by the length returned by `TA_serialize_rsp_err()`
     instead of overwriting the serialized error field. General bug fix.
2. `0002-keymaster-ta-add-CFG_EMBEDDED_KEYBOX-and-KM_SELF_SIG.patch`
   - **Device-specific.** Adds `CFG_EMBEDDED_KEYBOX` to compile an
     attestation keybox (`embedded_keybox.h`, generated from the private
     keybox tree) into the TA and seed EC/RSA attestation keys and
     certificates into secure storage. Adds a non-standard
     `KM_SELF_SIGN_CERT` command (38) to return a self-signed attestation
     certificate for a key, plus a `TEE_ERROR_OUT_OF_MEMORY` cleanup in
     `TA_read_attest_cert()`.
3. `0003-keymaster-ta-wire-boot-vendor-patchlevels-and-full-R.patch`
   - Wires `KM_CONFIGURE_VENDOR_PATCHLEVEL`,
     `KM_CONFIGURE_BOOT_PATCHLEVEL` and `KM_SET_BOOT_PARAMS` instead of
     stubbing them; these command IDs already exist in the BayLibre TA.
   - Adds a `TA_getRootOfTrust()` fallback to recorded boot parameters when
     the AVB TA is unavailable. The fallback and the boot-params wire
     format are device-specific and would need to be split out before any
     upstream submission.

---

## 3. Upstream vs Device-Specific Split

| Component | Upstream-targeted? | Notes |
|---|---|---|
| `patches/optee_os/` | Yes | Upstream-shaped MT6789 platform support (pending upstream review) |
| `patches/optee_keymint/0001` | Yes | General response-offset bug fix |
| `patches/optee_keymint/0003` | Partly | Wires existing KeyMint commands; AVB-TA fallback and `KM_SET_BOOT_PARAMS` semantics are device-specific and would need splitting |
| `patches/optee_keymint/0002` | No | Device attestation keybox (`CFG_EMBEDDED_KEYBOX`) and non-standard `KM_SELF_SIGN_CERT` command |
| `opteed_mt6789/` | No | Binary patching of stock vendor-signed MT6789 BL31 v2.4 (tbase cave, SPD tables). Kept for devices whose BL31 cannot be replaced |
| `scripts/pack_tee_optee.py`, `scripts/loki_tee/`, `scripts/teeimg.py` | No | MediaTek mkimg container repair + cert2 hash override (liblk/Loki convention) |
| `private/keybox/`, `private/prebuilt/` | No | Never redistributed; resolved locally (see `docs/provisioning.md`) |

---

## 4. Known Constraints

- The MT6789 `opteed` dispatcher is an in-place replacement in the dead
  `tbase` RX range of the stock BL31 (`0x4821c2dc..0x4821cdac`, 2,768 bytes);
  all `MTK_SIP_*` handlers and Loki v3 EL3 hooks stay intact. Its size budget
  is enforced by `opteed_mt6789/patch_bl31.py`.
- The OP-TEE OS image is embedded as an `EET KTM ` container payload inside
  the `tee` mkimg subpartition; see `docs/architecture.md`.
- The `tee_a_optee.img` packer requires a stock `tee.img` from the official
  Advan X1 firmware package; the stock image is not committed here.
