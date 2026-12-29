#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
# Run host regressions on the Full build's prepared wireless sources.
set -Eeuo pipefail
target=$(realpath "${1:?Pass the target build directory}")
cd "$(dirname "$0")/../../.."

python3 scripts/dicttech/tests/test_hostapd_inactivity.py "$target"/hostapd-wpad-*/hostapd-*
python3 scripts/dicttech/tests/test_hostapd_btm.py "$target"/hostapd-wpad-*/hostapd-*
python3 scripts/dicttech/tests/test_wifi_mlo.py --sanitize \
 "$target"/hostapd-wpad-*/hostapd-* \
 "$target"/linux-airoha_an7581/mac80211-regular/backports-*

mt76=("$target"/linux-airoha_an7581/mt76-*)
[[ ${#mt76[@]} == 1 && -f $mt76/npu.c ]] || {
 echo 'Expected a single prepared mt76 directory' >&2
 exit 1
}
python3 scripts/dicttech/tests/test_mt7996_adm.py --sanitize "$mt76/mt7996"
python3 scripts/tests/test-mt76-npu-rx.py "$mt76"
python3 scripts/dicttech/tests/test_mt7996_npu_sta_mld.py "$mt76"
python3 scripts/dicttech/tests/test_mt7996_leave.py "$mt76"
python3 scripts/dicttech/tests/test_mt7996_punct.py "$mt76"
python3 scripts/dicttech/tests/test_mt7996_rates.py "$mt76" \
 "$target"/linux-airoha_an7581/mac80211-regular/backports-*
python3 scripts/dicttech/tests/test_mt7996_dma.py "$mt76"

# The TX test independently replays the patch series on the original archive.
archive="dl/${mt76##*/}.tar.zst"
sha256=$(sed -n 's/^PKG_MIRROR_HASH:=//p' package/kernel/mt76/Makefile)
printf '%s  %s\n' "$sha256" "$archive" | sha256sum --check -
pristine=$(mktemp -d)
trap 'rm -rf -- "$pristine"' EXIT
tar -xf "$archive" --strip-components=1 -C "$pristine"
python3 scripts/tests/test-mt7996-npu-tx-map.py "$pristine"
