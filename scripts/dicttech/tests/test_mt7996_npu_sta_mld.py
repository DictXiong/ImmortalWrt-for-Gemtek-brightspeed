#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Compile the STA MLD secondary selector from a patched mt76 tree."""

import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


STUBS = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>

typedef uint8_t u8;
typedef uint16_t u16;
#define BIT(n) (1UL << (n))
#define IEEE80211_MLD_MAX_NUM_LINKS 15
#define NL80211_IFTYPE_STATION 2
#define NL80211_IFTYPE_AP 3
#define hweight16(n) __builtin_popcount((u16)(n))
#define __ffs(n) __builtin_ctzl(n)

struct mt7996_dev { bool attached; };
struct mt7996_sta_link {
	struct {
		u16 idx;
		bool link_valid;
	} wcid;
};
struct mt7996_sta {
	u8 deflink_id, fw_mld_link_id, fw_sec_link_id;
	u16 fw_mld_idx, peer_mld_links, tx_released_links;
	struct mt7996_sta_link *link[IEEE80211_MLD_MAX_NUM_LINKS];
};
struct mt7996_vif_link { bool assigned; };
struct ieee80211_sta {
	bool mlo;
	u16 valid_links;
	struct mt7996_sta drv_priv[1];
};
struct ieee80211_vif {
	u16 valid_links, active_links, dormant_links;
	unsigned int type;
	struct mt7996_vif_link *link[IEEE80211_MLD_MAX_NUM_LINKS];
};

#define mt7996_npu_sta_active(dev) ((dev)->attached)
#define ieee80211_vif_usable_links(vif) ((vif)->valid_links & ~(vif)->dormant_links)
#define mt7996_sta_link_protected(dev, msta, id) ((msta)->link[id])
#define mt7996_vif_link(dev, vif, id) ((vif)->link[id])
#define mt7996_vif_link_phy(link) ((link)->assigned)
"""

CASES = r"""
static void test_pair(u8 primary, u8 secondary)
{
	struct mt7996_dev dev = { .attached = true };
	struct mt7996_sta_link first = { .wcid = { .idx = 83, .link_valid = true } };
	struct mt7996_sta_link second = { .wcid = { .idx = 97, .link_valid = true } };
	struct mt7996_vif_link main_vif_link = { .assigned = true };
	struct mt7996_vif_link other_vif_link = { .assigned = true };
	u16 both = BIT(primary) | BIT(secondary);
	struct ieee80211_vif vif = {
		.valid_links = both, .active_links = both, .type = NL80211_IFTYPE_STATION,
	};
	struct ieee80211_sta sta = { .valid_links = both, .mlo = true };
	struct mt7996_sta *msta = sta.drv_priv;
	u8 unused = 0;

	while (unused == primary || unused == secondary)
		unused++;

	msta->deflink_id = msta->fw_mld_link_id = msta->fw_sec_link_id = primary;
	msta->fw_mld_idx = first.wcid.idx;
	msta->peer_mld_links = BIT(primary);
	msta->link[primary] = &first;
	msta->link[secondary] = &second;
	vif.link[primary] = &main_vif_link;
	vif.link[secondary] = &other_vif_link;

	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == secondary);

	/* The active union can contain the anchor after its channel left. */
	vif.active_links = BIT(primary);
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, BIT(primary)) == primary);
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	vif.active_links = both;
	vif.dormant_links = BIT(secondary);
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	vif.dormant_links = 0;
	msta->fw_mld_idx = second.wcid.idx;
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	msta->fw_mld_idx = first.wcid.idx;
	main_vif_link.assigned = false;
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	vif.active_links = BIT(secondary);
	msta->deflink_id = secondary;
	first.wcid.link_valid = false;
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	vif.active_links = both;
	main_vif_link.assigned = true;
	first.wcid.link_valid = true;
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == secondary);
	assert(msta->fw_mld_link_id == primary && msta->fw_sec_link_id == primary);

	other_vif_link.assigned = false;
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	other_vif_link.assigned = true;
	vif.active_links |= BIT(unused);
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	vif.active_links = both;
	msta->tx_released_links = BIT(secondary);
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	msta->tx_released_links = 0;
	msta->link[unused] = &second;
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	msta->link[unused] = 0;
	dev.attached = false;
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
	dev.attached = true;
	vif.type = NL80211_IFTYPE_AP;
	assert(mt7996_mcu_sta_mld_secondary(&dev, &vif, &sta, both) == primary);
}

int main(void)
{
	test_pair(0, 1);
	test_pair(1, 0);
	test_pair(1, 2);
	test_pair(2, 1);
	return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mt76", type=Path)
    args = parser.parse_args()
    source = (args.mt76 / "mt7996/mcu.c").read_text()
    helper = re.search(r"^static u8\nmt7996_mcu_sta_mld_secondary\(.*?^}", source, re.M | re.S)
    if helper is None:
        parser.error("STA MLD secondary selector is missing from patched mt76")
    setup = re.search(r"^static void\nmt7996_mcu_sta_mld_setup_tlv\(.*?^}", source, re.M | re.S)
    call = r"if \(msta->peer_mld_links\)\s+seclink_id = mt7996_mcu_sta_mld_secondary\(dev, vif, sta, links\);"
    if setup is None or not re.search(call, setup[0]):
        parser.error("STA MLD secondary selector is not wired to the PEER_MLD setup path")

    cc = shlex.split(os.environ.get('CC_FOR_BUILD', 'cc'))
    with tempfile.TemporaryDirectory(prefix="mt7996-npu-sta-mld-") as tmp:
        work = Path(tmp)
        fixture = work / "test.c"
        binary = work / "test"
        fixture.write_text(STUBS + helper[0] + CASES)
        subprocess.run([*cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        str(fixture), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
    print("PASS MT7996 NPU STA MLD secondary link")


if __name__ == "__main__":
    main()
