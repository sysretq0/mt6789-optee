#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Build MT6789 OP-TEE OS, opteed_mt6789, KeyMint/Gatekeeper TAs and
# tee_a_optee.img from a stock MediaTek tee.img container.
#
# Usage:
#   ./scripts/build.sh verify   -> only sync upstream and check patch series
#   ./scripts/build.sh          -> full build into build/
#
# Environment:
#   CROSS_COMPILE=aarch64-linux-gnu-
#   COMPILER=gcc|clang          (default gcc)
#   OPTEE_CLANG_COMPILER_PATH=  (clang bin directory, trailing slash optional)
#   ADVAN_X1_OPTEED_PRIVATE=    private tree with keybox/ (and optional prebuilt/)
#   ENABLE_KEYBOX=auto|1|0      (default auto: embed keybox when it is present)
#   STOCK_TEE_IMG=              stock tee.img from ABPrepTool (or 5 MiB dump)
#   JOBS=...
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
MODE="${1:-full}"
JOBS="${JOBS:-$(nproc)}"
CROSS_COMPILE="${CROSS_COMPILE:-aarch64-linux-gnu-}"
CROSS_COMPILE64="${CROSS_COMPILE64:-$CROSS_COMPILE}"
COMPILER="${COMPILER:-gcc}"
OUT="$REPO/build"
UPSTREAM="$REPO/upstream"

# shellcheck source=../config/upstream.env
. "$REPO/config/upstream.env"

"$REPO/scripts/verify_patches.sh"
if [[ "$MODE" = "verify" ]]; then
    exit 0
fi

# Locate the private tree (keybox and optional prebuilt tee partition dump).
PRIVATE_DIR=""
for c in "${ADVAN_X1_OPTEED_PRIVATE:-}" "$REPO/private" \
         "$REPO/../advan-x1-optee-private/private" "$REPO/../advan-x1-optee/private"; do
    [[ -n "$c" ]] || continue
    if [[ -d "$c/keybox/extracted" || -f "$c/prebuilt/tee_a.img" ]]; then
        PRIVATE_DIR="$c"
        break
    fi
done

KEYBOX_DIR=""
case "${ENABLE_KEYBOX:-auto}" in
    0|no|off)
        ;;
    1|yes|on)
        KEYBOX_DIR="${PRIVATE_DIR:+$PRIVATE_DIR/keybox/extracted}"
        if [[ -z "$KEYBOX_DIR" || ! -d "$KEYBOX_DIR" ]]; then
            echo "ERROR: ENABLE_KEYBOX=1 but keybox/extracted was not found" >&2
            exit 1
        fi
        ;;
    *)
        if [[ -n "$PRIVATE_DIR" && -d "$PRIVATE_DIR/keybox/extracted" ]]; then
            KEYBOX_DIR="$PRIVATE_DIR/keybox/extracted"
        fi
        ;;
esac

if [[ -n "$KEYBOX_DIR" ]]; then
    echo "Keybox: $KEYBOX_DIR (embedded into KeyMint TA)"
else
    echo "Keybox: not found — building unprovisioned KeyMint TA (CFG_EMBEDDED_KEYBOX=n)"
fi

case "$COMPILER" in
    clang)
        CLANG_BIN="${OPTEE_CLANG_COMPILER_PATH:-}"
        [[ -n "$CLANG_BIN" && "$CLANG_BIN" != */ ]] && CLANG_BIN="$CLANG_BIN/"
        OPTS_COMPILER=(COMPILER=clang OPTEE_CLANG_COMPILER_PATH="$CLANG_BIN")
        NM="${CLANG_BIN}llvm-nm"
        OPTEED_VARS=(CC="${CLANG_BIN}clang --target=aarch64-linux-gnu"
                     LD="${CLANG_BIN}ld.lld" OBJCOPY="${CLANG_BIN}llvm-objcopy")
        ;;
    gcc)
        OPTS_COMPILER=(COMPILER=gcc)
        NM="${CROSS_COMPILE}nm"
        OPTEED_VARS=()
        ;;
    *)
        echo "ERROR: unsupported COMPILER=$COMPILER (use gcc or clang)" >&2
        exit 1
        ;;
esac

prepare_worktree() {
    local name="$1" branch="$2" base="$3" patch_dir="$4"
    local src="$UPSTREAM/$name"
    local wt="$OUT/src/$name"
    local target="$base"

    if [[ "$TRACK_LATEST" = "1" ]]; then
        if git -C "$src" rev-parse --verify "origin/$branch" >/dev/null 2>&1; then
            target="$(git -C "$src" rev-parse "origin/$branch")"
        else
            target="$(git -C "$src" rev-parse HEAD)"
        fi
    fi

    rm -rf "$wt"
    mkdir -p "$wt"
    git -C "$src" archive "$target" | tar -x -C "$wt"
    git -C "$wt" init -q

    local rel p count=0
    while IFS= read -r rel; do
        case "$rel" in ''|'#'*) continue ;; esac
        case "$rel" in "$patch_dir"/*) ;; *) continue ;; esac
        p="$REPO/patches/$rel"
        git -C "$wt" apply --whitespace=nowarn "$p"
        count=$((count + 1))
    done < "$REPO/patches/series"
    if [[ "$count" -eq 0 ]]; then
        echo "ERROR: no patches applied for $name (check patches/series)" >&2
        exit 1
    fi
    echo "Prepared $name @ $target in $wt ($count patch(es))"
}

prepare_worktree "optee_os" "$OPTEE_OS_BRANCH" "$OPTEE_OS_BASE" optee_os
prepare_worktree "optee_keymint" "$OPTEE_KEYMINT_BRANCH" "$OPTEE_KEYMINT_BASE" optee_keymint

# 1. Build OP-TEE OS + export-ta_arm64
OPTEE_OUT="$OUT/optee_os_out"
rm -rf "$OPTEE_OUT"
# shellcheck disable=SC2046
make -C "$OUT/src/optee_os" -j"$JOBS" \
    CROSS_COMPILE="$CROSS_COMPILE" \
    CROSS_COMPILE64="$CROSS_COMPILE64" \
    O="$OPTEE_OUT" \
    "${OPTS_COMPILER[@]}" \
    $(grep -vE '^\s*(#|$)' "$REPO/config/optee_os.mk" | tr '\n' ' ')

# 2. Build opteed_mt6789 BL31 SPD cave
OPTEED_OUT="$OUT/opteed_mt6789"
rm -rf "$OPTEED_OUT"
cp -a "$REPO/opteed_mt6789" "$OPTEED_OUT"
make -C "$OPTEED_OUT" CROSS_COMPILE="$CROSS_COMPILE" "${OPTEED_VARS[@]}"

# 3. Generate optional keybox header & build KeyMint TA
TA_DEV_KIT_DIR="$OPTEE_OUT/export-ta_arm64"
KM_SRC="$OUT/src/optee_keymint/keymaster/ta"
KM_OUT="$OUT/km_ta_out"
rm -rf "$KM_OUT"

KM_KEYBOX=n
if [[ -n "$KEYBOX_DIR" ]]; then
    python3 "$REPO/scripts/gen_keybox_header.py" \
        --extracted-dir "$KEYBOX_DIR" \
        --out "$KM_SRC/include/embedded_keybox.h"
    KM_KEYBOX=y
fi

make -C "$KM_SRC" -j"$JOBS" \
    TA_DEV_KIT_DIR="$TA_DEV_KIT_DIR" \
    CROSS_COMPILE="$CROSS_COMPILE" \
    CROSS_COMPILE64="$CROSS_COMPILE64" \
    O="$KM_OUT" \
    "${OPTS_COMPILER[@]}" \
    CFG_EMBEDDED_KEYBOX="$KM_KEYBOX" \
    CFG_TA_OPTEE_CORE_API_COMPAT_1_1=y

# 4. Build Gatekeeper TA
GK_SRC="$OUT/src/optee_keymint/gatekeeper/ta"
GK_OUT="$OUT/gk_ta_out"
rm -rf "$GK_OUT"
make -C "$GK_SRC" -j"$JOBS" \
    TA_DEV_KIT_DIR="$TA_DEV_KIT_DIR" \
    CROSS_COMPILE="$CROSS_COMPILE" \
    CROSS_COMPILE64="$CROSS_COMPILE64" \
    O="$GK_OUT" \
    "${OPTS_COMPILER[@]}" \
    CFG_TA_OPTEE_CORE_API_COMPAT_1_1=y

# 5. Collect TAs
mkdir -p "$OUT/ta"
cp -f "$KM_OUT/dba51a17-0563-11e7-93b1-6fa7b0071a51.ta" "$OUT/ta/"
cp -f "$GK_OUT/4d573443-6a56-4272-ac6f-2425af9ef9bb.ta" "$OUT/ta/"

# 6. Pack tee_a_optee.img when a stock tee.img is available
rm -f "$OUT/tee_a_optee.img"
STOCK_TEE="${STOCK_TEE_IMG:-}"
if [[ -z "$STOCK_TEE" ]]; then
    for c in "$REPO/stock/tee.img" "${PRIVATE_DIR:+$PRIVATE_DIR/prebuilt/tee_a.img}"; do
        [[ -n "$c" ]] || continue
        if [[ -f "$c" ]]; then
            STOCK_TEE="$c"
            break
        fi
    done
fi

if [[ -n "$STOCK_TEE" && -f "$STOCK_TEE" ]]; then
    python3 "$REPO/scripts/pack_tee_optee.py" \
        --stock-tee "$STOCK_TEE" \
        --opteed-elf "$OPTEED_OUT/opteed_mt6789.elf" \
        --opteed-bin "$OPTEED_OUT/opteed_mt6789.bin" \
        --optee-bin "$OPTEE_OUT/core/tee-pager_v2.bin" \
        --out "$OUT/tee_a_optee.img" \
        --nm "$NM"
else
    echo "NOTE: stock tee.img not found — skipping tee_a_optee.img (set STOCK_TEE_IMG)"
fi

(
    cd "$OUT"
    : > sha256sums.txt
    for f in tee_a_optee.img ta/*.ta; do
        [[ -f "$f" ]] && sha256sum "$f" >> sha256sums.txt
    done
    cat sha256sums.txt
)
echo "build.sh: COMPLETE"
