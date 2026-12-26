#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Sync upstream OP-TEE OS + BayLibre KeyMint/Gatekeeper repos and verify that
# every patch in patches/series applies cleanly to the pinned *_BASE commits
# (or to the current branch tips when TRACK_LATEST=1).
#
# Environment:
#   TRACK_LATEST=0|1        (see config/upstream.env)
#   OFFLINE=1               reuse local upstream/ clones / seed repositories
#   OPTEE_OS_SEED=<path>    local optee_os git clone for OFFLINE=1
#   OPTEE_KEYMINT_SEED=<path> local keymint git clone for OFFLINE=1
#   UPSTREAM_DIR=<path>     where upstream clones are cached (default upstream/)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=../config/upstream.env
. "$REPO/config/upstream.env"

UPSTREAM_DIR="${UPSTREAM_DIR:-$REPO/upstream}"
TMP_DIR="${TMP_DIR:-$REPO/build/.verify-tmp}"
OFFLINE="${OFFLINE:-0}"
SERIES="$REPO/patches/series"

sync_repo() {
    local name="$1" url="$2" branch="$3" base="$4"
    local dir="$UPSTREAM_DIR/$name"
    local seed_var="${name^^}_SEED"
    local seed="${!seed_var:-}"

    if [[ ! -d "$dir/.git" ]]; then
        mkdir -p "$UPSTREAM_DIR"
        if [[ "$OFFLINE" = "1" ]]; then
            if [[ -n "$seed" && -d "$seed/.git" ]]; then
                git clone --quiet "$seed" "$dir"
            else
                echo "FAIL: OFFLINE=1 but $dir is missing and $seed_var is not a git clone" >&2
                exit 1
            fi
        else
            git init -q "$dir"
            git -C "$dir" remote add origin "$url"
        fi
    fi

    if [[ "$OFFLINE" != "1" ]]; then
        if [[ "$TRACK_LATEST" = "1" ]]; then
            git -C "$dir" fetch --quiet --depth=50 origin "$branch"
        else
            git -C "$dir" fetch --quiet --depth=1 origin "$base"
        fi
    fi

    if [[ "$TRACK_LATEST" = "1" ]]; then
        if git -C "$dir" rev-parse --verify "origin/$branch" >/dev/null 2>&1; then
            echo "origin/$branch"
        elif [[ -n "$seed" && -d "$seed/.git" ]]; then
            git -C "$seed" rev-parse "origin/$branch" 2>/dev/null ||
                git -C "$seed" rev-parse HEAD
        else
            echo "HEAD"
        fi
    else
        echo "$base"
    fi
}

check_orphans() {
    local prefix="$1" f rel
    local -A listed=()
    while IFS= read -r rel; do
        case "$rel" in ''|'#'*) continue ;; esac
        listed["$rel"]=1
    done < "$SERIES"
    shopt -s nullglob
    for f in "$REPO"/patches/"$prefix"/*.patch; do
        rel="$prefix/$(basename "$f")"
        if [[ -z "${listed[$rel]:-}" ]]; then
            echo "FAIL: patch not listed in patches/series: patches/$rel" >&2
            exit 1
        fi
    done
    shopt -u nullglob
}

apply_series() {
    local name="$1" repo_dir="$2" ref="$3" prefix="$4"
    local wt="$TMP_DIR/$name"
    local count=0 rel p

    if ! git -C "$repo_dir" rev-parse --verify "$ref^{commit}" >/dev/null 2>&1; then
        echo "FAIL: $name: ref '$ref' not found in $repo_dir" >&2
        exit 1
    fi

    rm -rf "$wt"
    mkdir -p "$wt"
    git -C "$repo_dir" archive "$ref" | tar -x -C "$wt"
    git -C "$wt" init -q

    while IFS= read -r rel; do
        case "$rel" in ''|'#'*) continue ;; esac
        case "$rel" in "$prefix"/*) ;; *) continue ;; esac
        p="$REPO/patches/$rel"
        if [[ ! -f "$p" ]]; then
            echo "FAIL: $name: series entry missing on disk: patches/$rel" >&2
            exit 1
        fi
        if ! git -C "$wt" apply --check --whitespace=nowarn "$p" 2>/dev/null; then
            echo "FAIL: $name patch does not apply cleanly on $ref: patches/$rel" >&2
            git -C "$wt" apply --check "$p"
            exit 1
        fi
        git -C "$wt" apply --whitespace=nowarn "$p"
        count=$((count + 1))
    done < "$SERIES"

    echo "OK: $name ($ref) — applied $count patch(es) cleanly"
}

OPTEE_OS_REF="$(sync_repo optee_os "$OPTEE_OS_URL" "$OPTEE_OS_BRANCH" "$OPTEE_OS_BASE")"
OPTEE_KEYMINT_REF="$(sync_repo optee_keymint "$OPTEE_KEYMINT_URL" "$OPTEE_KEYMINT_BRANCH" "$OPTEE_KEYMINT_BASE")"

check_orphans optee_os
check_orphans optee_keymint

apply_series optee_os "$UPSTREAM_DIR/optee_os" "$OPTEE_OS_REF" optee_os
apply_series optee_keymint "$UPSTREAM_DIR/optee_keymint" "$OPTEE_KEYMINT_REF" optee_keymint

rm -rf "$TMP_DIR"
echo "verify_patches.sh: ALL CHECKS PASSED"
