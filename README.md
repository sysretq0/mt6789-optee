# mt6789-optee

OP-TEE OS, TF-A `opteed`, and KeyMint/Gatekeeper TAs for the MediaTek
**MT6789** (Advan X1 / Helio G99). The upstream-targeted part is an
email-ready `plat-mediatek` patch series on pristine `optee_os`; the
remaining patches and tools are the device-specific secure-world pieces
needed on a locked Advan X1 (see [`docs/upstream-status.md`](docs/upstream-status.md)).

This is the secure-world companion to the Advan X1 mainline Linux port
([`advan-x1-mainline`](https://github.com/sysretq0/advan-x1-mainline)). The
stock, vendor-signed BL31 in the device's `tee_a` / `tee_b` partition is
extended in place with a compact `opteed_mt6789` dispatcher SPD and an OP-TEE
OS payload, then re-packed into a flashable `tee_a_optee.img`. The stock BL31
signature is preserved through MediaTek's cert2 hash override (the same
convention used by liblk / Loki), so the secure-world changes require no
unlocked bootloader beyond what Loki already uses.

- **Pinned upstream baselines:**
  - `OP-TEE/optee_os` `master` @ `b124438b52056f3e7af5dcf3e5e835e20d07765b`
  - `BayLibre/android_hardware_baylibre_optee_keymint` `android-16` @ `3b71f699f764b1e59086e61a38168b140c20542b`
- **Patch queue:** 2 upstream-shaped `optee_os` platform patches in
  `patches/optee_os/`, plus 3 KeyMint TA patches in `patches/optee_keymint/`
  (1 general fix + device attestation features), listed in `patches/series`
- **Verification gate:** `./scripts/verify_patches.sh` — clean `git apply`
  onto the pinned baselines, plus series/orphan checks
- **Upstream vs device-specific:** `patches/optee_os/` is upstream-shaped
  MT6789 platform support (pending upstream review); `patches/optee_keymint/`
  mixes a general TA bug fix with device-specific keybox/RootOfTrust
  features; `opteed_mt6789/` (BL31 cave SPD) and the `tee.img` packing tools
  (`scripts/pack_tee_optee.py`, `scripts/loki_tee/`) are device-only glue

## Layout

| Path | Purpose |
|---|---|
| `config/upstream.env` | Pinned upstream repos and base commits (`TRACK_LATEST=0` by default) |
| `config/optee_os.mk` | `PLATFORM=mediatek-mt6789` OP-TEE OS build flags |
| `patches/series` | Patch application order for both upstream trees |
| `patches/optee_os/` | MT6789 platform support for upstream `optee_os` |
| `patches/optee_keymint/` | KeyMint TA keybox, self-sign and RootOfTrust patches |
| `opteed_mt6789/` | BL31 v2.4 `opteed` SPD replacement cave + BL31 patcher |
| `scripts/verify_patches.sh` | Sync upstream and check the series applies cleanly |
| `scripts/build.sh` | Build OP-TEE OS, opteed, TAs, and `tee_a_optee.img` |
| `scripts/teeimg.py` | List/extract mkimg subpartitions from a stock `tee.img` |
| `scripts/gen_keybox_header.py` | Verify a keybox DER chain and emit `embedded_keybox.h` |
| `docs/` | Architecture, upstream status, stock `tee.img` reference, provisioning, mainline kernel notes |

## Quick start

```bash
# 1. Stock tee.img reference container (not committed; see docs/stock-tee-img.md)
mkdir -p stock
unzip -j ABPrepTool_AdvanX1_20250701.zip tee.img -d stock/

# 2. Build OP-TEE OS, opteed_mt6789, TAs, and tee_a_optee.img
./scripts/build.sh

# 3. Optional: verify only
./scripts/build.sh verify
```

Outputs in `build/`:

- `build/tee_a_optee.img` — 5 MiB `tee_a` / `tee_b` partition image
- `build/ta/dba51a17-0563-11e7-93b1-6fa7b0071a51.ta` — KeyMint TA
- `build/ta/4d573443-6a56-4272-ac6f-2425af9ef9bb.ta` — Gatekeeper TA
- `build/sha256sums.txt`

Build options:

```bash
# Clang + LLD instead of aarch64-linux-gnu-gcc
COMPILER=clang OPTEE_CLANG_COMPILER_PATH=/path/to/clang/bin ./scripts/build.sh

# Public/unprovisioned build (no embedded keybox)
ENABLE_KEYBOX=0 ./scripts/build.sh

# Explicit stock tee.img location
STOCK_TEE_IMG=/path/to/tee.img ./scripts/build.sh
```

## Private keybox

The factory attestation keybox (`ec_key.der`, `rsa_key.der`, certificate
chains) is **not** part of this repository. `build.sh` looks for it in
`$ADVAN_X1_OPTEED_PRIVATE`, `./private/`, `../advan-x1-optee-private/private`
and `../advan-x1-optee/private` (all git-ignored when inside the tree). When
present it is verified with `openssl` and embedded into the KeyMint TA with
`CFG_EMBEDDED_KEYBOX=y`; otherwise an unprovisioned TA is built. See
[`docs/provisioning.md`](docs/provisioning.md).

## Documentation

| Document | Purpose |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | Boot chain, secure memory map, BL31 cave, `tee.img` container format and repacking flow |
| [`docs/upstream-status.md`](docs/upstream-status.md) | Patch series layout, pinned baselines, upstream vs device-specific split |
| [`docs/stock-tee-img.md`](docs/stock-tee-img.md) | Advan X1 stock `tee.img` layout, hashes, extraction commands |
| [`docs/provisioning.md`](docs/provisioning.md) | Keybox layout, verification, private-tree resolution, embedded keybox build |
| [`docs/mainline-kernel.md`](docs/mainline-kernel.md) | Linux `tee`/`optee` driver DT node, config and userspace notes |

## Verification & policy

Run the full clean-tree verification gate before every commit:

```bash
./scripts/verify_patches.sh
```

- Every platform address, IRQ, clock or memory-map value must trace to the
  Advan X1 stock artifacts (`tee.img` BL31 / stock DT) or the MT6789 SoC
  reference — no guesses borrowed from unrelated boards.
- Patches must be generated with `git format-patch` (author, subject body,
  `Signed-off-by`) and apply cleanly to the pinned upstream bases.
- Never commit the keybox, `private/`, or stock firmware images.
- Commits are GPG-signed.
