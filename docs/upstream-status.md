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
| `patches/optee_os/` | 2 | `plat-mediatek` MT6789 platform flavor (`conf.mk`, `platform_config.h`) and GICv3 + MPIDR core-position support (`main.c`) |
| `patches/optee_keymint/` | 3 | `TA_setAdditionalAttestationInfo` response offset fix, `CFG_EMBEDDED_KEYBOX` + `KM_SELF_SIGN_CERT` support, and boot/vendor patchlevel + full RootOfTrust wiring |
| **Total** | **5** | |

Application order lives in [`patches/series`](../patches/series).

---

## 2. Patch Details

### `optee_os`

1. `0001-plat-mediatek-add-MT6789-platform-flavor.patch`
   - Adds `PLATFORM_FLAVOR=mt6789` to `core/arch/arm/plat-mediatek/conf.mk`
     and `platform_config.h`.
   - 8 cores, cluster shift 3, GICv3 (`0x0c000000`, GICD `+0x0`, GICR
     `+0x40000`), 8 GiB DRAM at `0x40000000`, TZDRAM `0x70000000` + 32 MiB,
     SHMEM `0x7f600000` + 2 MiB, UART0 console at `0x11002000` (26 MHz).
   - Makes the default 1 GiB `CFG_DRAM_SIZE` conditional on the flavor.
2. `0002-plat-mediatek-mt6789-add-GICv3-and-MPIDR-core-positi.patch`
   - Maps the GIC distributor and redistributor frames as secure I/O and
     initialises GICv3 via `gic_init_v3()`.
   - Implements `get_core_pos_mpidr()` from MPIDR_EL1 bits `[15:8]`.

Both patches follow OP-TEE commit conventions and are applicable upstream as
platform support for MT6789.

### `optee_keymint`

1. `0001-keymaster-ta-fix-setAdditionalAttestationInfo-respon.patch`
   - Advances `out` by the length returned by `TA_serialize_rsp_err()`
     instead of overwriting the serialized error field.
2. `0002-keymaster-ta-add-CFG_EMBEDDED_KEYBOX-and-KM_SELF_SIG.patch`
   - Adds `CFG_EMBEDDED_KEYBOX` to compile an attestation keybox
     (`embedded_keybox.h`, generated from the private keybox tree) into the
     TA and seed EC/RSA attestation keys and certificates into secure storage.
   - Adds `KM_SELF_SIGN_CERT` to return a self-signed attestation certificate
     for a key, and returns `TEE_ERROR_OUT_OF_MEMORY` on allocation failure in
     `TA_read_attest_cert()`.
3. `0003-keymaster-ta-wire-boot-vendor-patchlevels-and-full-R.patch`
   - Implements `KM_CONFIGURE_VENDOR_PATCHLEVEL`,
     `KM_CONFIGURE_BOOT_PATCHLEVEL` and `KM_SET_BOOT_PARAMS` instead of
     stubbing them.
   - `TA_getRootOfTrust()` falls back to the recorded boot parameters when the
     AVB TA is unavailable; attestation serialization consumes them.

---

## 3. Upstream vs Device-Specific Split

| Component | Upstream-targeted? | Notes |
|---|---|---|
| `patches/optee_os/` | Yes | Generic MT6789 platform support on top of upstream `optee_os` |
| `patches/optee_keymint/` | Partly | TA keybox/self-sign/RootOfTrust changes target the BayLibre KeyMint TA; `CFG_EMBEDDED_KEYBOX` is a device-provisioning feature |
| `opteed_mt6789/` | No | Binary patching of stock vendor-signed MT6789 BL31 v2.4 (tbase cave, SPD tables). Kept for devices whose BL31 cannot be replaced |
| `scripts/pack_tee_optee.py`, `scripts/loki_tee/` | No | MediaTek mkimg container repair + cert2 hash override (liblk/Loki convention) |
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
