#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Check the PP command sent by the prepared MT7996 driver."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


STUB = r'''
#include <assert.h>
#include <endian.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t __le16;
#define cpu_to_le16 htole16
#define __packed __attribute__((packed))
enum { NL80211_BAND_2GHZ, NL80211_BAND_5GHZ, NL80211_BAND_6GHZ };
enum { UNI_CMD_PP_EN_CTRL = 7, PP = 42 };
#define MCU_WM_UNI_CMD(x) (x)

struct channel { int band; };
struct cfg80211_chan_def { struct channel *chan; uint16_t punctured; };
struct mt76_phy { struct cfg80211_chan_def chandef; int band_idx; };
struct mt7996_dev { int mt76; };
struct mt7996_phy { struct mt76_phy *mt76; struct mt7996_dev *dev; };

static struct mt7996_dev dev;
static unsigned calls;
static u8 wire[16];

static int mt76_mcu_send_msg(int *m, int cmd, const void *req, int len, bool wait)
{
	assert(m == &dev.mt76 && cmd == PP && !wait);
	assert(len == sizeof(wire));
	memcpy(wire, req, len);
	calls++;
	return -5;
}
'''

TEST = r'''
int main(void)
{
	struct channel chan;
	struct mt76_phy m = { .chandef.chan = &chan };
	struct mt7996_phy phy = { .mt76 = &m, .dev = &dev };
	const uint16_t masks[] = { 0, 0x0008, 0x8100, 0 };

	chan.band = NL80211_BAND_2GHZ;
	assert(mt7996_mcu_set_punct(&phy) == 0 && !calls);
	for (int band = NL80211_BAND_5GHZ; band <= NL80211_BAND_6GHZ; band++) {
		chan.band = band;
		m.band_idx = band;
		for (unsigned i = 0; i < sizeof(masks) / sizeof(*masks); i++) {
			unsigned before = calls;
			m.chandef.punctured = masks[i];
			assert(mt7996_mcu_set_punct(&phy) == -5);
			assert(calls == before + 1);
			assert(wire[4] == UNI_CMD_PP_EN_CTRL && wire[6] == 12);
			assert(wire[8] == 1 && wire[9] == band);
			assert(wire[10] == (masks[i] ? 2 : 0) && wire[11] == 0);
			assert((wire[12] | wire[13] << 8) == masks[i]);
		}
	}
}
'''


def main(tree):
    source = (tree / "mt7996/mcu.c").read_text()
    start = source.index("int mt7996_mcu_set_punct(")
    function = source[start:source.index("\n}\n", start) + 3]
    cc = shlex.split(os.environ.get("CC_FOR_BUILD", "cc"))
    with tempfile.TemporaryDirectory() as directory:
        exe = Path(directory) / "punct"
        subprocess.run([*cc, "-std=gnu11", "-x", "c", "-", "-o", exe],
                       input=STUB + function + TEST, text=True, check=True)
        subprocess.run([exe], check=True)
    print("PASS MT7996 puncturing command, clear after use and 2.4 GHz bypass")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
