#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Exercise the prepared MT7996 station rate and sounding fields."""

import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile


STUB = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>

typedef uint8_t u8;
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((BIT((h) + 1) - 1) & ~(BIT(l) - 1))
#define hweight32 __builtin_popcount
#define min_t(t, a, b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))

enum { NL80211_BAND_2GHZ, NL80211_BAND_5GHZ, NL80211_BAND_6GHZ };
enum { NL80211_CHAN_WIDTH_320 = 13 };
struct peer { enum ieee80211_sta_rx_bandwidth bandwidth; u8 rx_nss; };
struct rate {
	u8 op_mode, op_vht_chan_width, op_vht_rx_nss, op_vht_rx_nss_type;
	u8 rate_len, supp_mode, supp_cck_rate, supp_ofdm_rate;
};

static struct rate encode(struct peer *link_sta,
			  enum ieee80211_sta_rx_bandwidth cap_bw,
			  u8 cap_nss, int band, unsigned supp_rate, unsigned legacy)
{
	struct { struct { unsigned legacy; } control[3]; } m = {}, *mask = &m;
	struct rate result = {}, *ra = &result;

	mask->control[band].legacy = legacy;
	/* RATE */
	return result;
}

struct dims { u8 nrow, ncol, nrow_gt_bw80, ncol_gt_bw80; };
static struct dims sound(bool ebf, bool wide, struct peer *link_sta, struct dims d)
{
	struct radio { struct { int width; } main_chandef; } radio = {};
	struct { struct radio *mt76; } p = { &radio }, *phy = &p;
	struct dims *bf = &d;

	radio.main_chandef.width = wide ? NL80211_CHAN_WIDTH_320 : 0;
	/* SOUND */
	return d;
}
'''

TEST = r'''
int main(void)
{
	struct rate r;
	struct peer sta = { IEEE80211_STA_RX_BW_320, 2 };

	for (int nss = 1; nss <= 2; nss++) {
		sta.rx_nss = nss;
		r = encode(&sta, IEEE80211_STA_RX_BW_320, 2, NL80211_BAND_6GHZ, 0, 0);
		assert(!r.op_mode && r.op_vht_chan_width == CMD_CBW_320MHZ);
		assert(r.op_vht_rx_nss == nss - 1 && !r.op_vht_rx_nss_type);
	}
	sta.bandwidth = IEEE80211_STA_RX_BW_160;
	r = encode(&sta, IEEE80211_STA_RX_BW_320, 2, NL80211_BAND_6GHZ, 0, 0);
	assert(r.op_mode && r.op_vht_chan_width == CMD_CBW_160MHZ);
	for (int band = 0; band <= NL80211_BAND_6GHZ; band++) {
		unsigned limit = band == NL80211_BAND_2GHZ ? 0xfff : 0xff;
		for (unsigned bits = 0; bits <= limit; bits++) {
			unsigned cck = band == NL80211_BAND_2GHZ ? bits & 15 : 0;
			unsigned ofdm = band == NL80211_BAND_2GHZ ? bits >> 4 : bits;
			for (int masked = 0; masked <= 1; masked++) {
				r = encode(&sta, sta.bandwidth, 2, band,
					   masked ? limit : bits, masked ? bits : ~0U);
				assert(!r.op_mode && r.rate_len == hweight32(bits));
				assert(r.supp_mode == ((cck ? MODE_CCK : 0) |
						       (ofdm ? MODE_OFDM : 0)));
				assert(r.supp_ofdm_rate == ofdm && r.supp_cck_rate == cck);
			}
		}
	}
	sta.rx_nss = 1;
	assert(encode(&sta, sta.bandwidth, 2, 1, 0, 0).op_mode);

	for (int mode = 0; mode < 4; mode++) {
		struct dims b = { 3, 2, 1, 2 };
		struct dims out = sound(mode & 1, mode & 2, &sta, b);
		assert(out.nrow == (mode == 3 ? 1 : 3));
		assert(out.ncol == (mode == 3 ? 1 : 2));
		assert(out.ncol_gt_bw80 == out.ncol);
	}
	struct dims zero = { 3, 2, 0, 0 };
	assert(sound(true, true, &sta, zero).nrow == 3);
	struct dims packed = { 3, 2, 0x31, 0x21 };
	sta.bandwidth = IEEE80211_STA_RX_BW_320;
	struct dims out = sound(true, true, &sta, packed);
	assert(out.nrow == 3 && out.ncol == 2 && out.ncol_gt_bw80 == 0x21);
}
'''


def main(mt76, backports):
    source = (mt76 / "mt7996/mcu.c").read_text()
    header = (backports / "include/net/mac80211.h").read_text()
    enum = re.search(r"enum ieee80211_sta_rx_bandwidth \{[^}]+\};", header)[0]
    connac = (mt76 / "mt76_connac.h").read_text()
    fw = re.search(r"enum \{\s+CMD_CBW_20MHZ[^}]+?CMD_CBW_320MHZ,", connac)[0]
    modes = re.findall(r"^#define MODE_(?:CCK|OFDM)\s+.*$",
                       (mt76 / "mt76_connac_mcu.h").read_text(), re.M)
    start = source.index("ra->op_mode =", source.index("mt7996_mcu_sta_rate_ctrl_tlv("))
    rate = source[start:source.index("if (link_sta->ht_cap.ht_supported)", start)]
    start = source.index("mt7996_mcu_sta_bfer_tlv(")
    end = source.index("bf->bf_cap =", start)
    start = source.rindex("return true;", start, end) + len("return true;")
    stub = STUB.replace("/* RATE */", rate).replace("/* SOUND */", source[start:end])
    code = "\n".join([enum, fw + "\n};", *modes, stub, TEST])
    with tempfile.TemporaryDirectory() as directory:
        exe = Path(directory) / "rates"
        cc = shlex.split(os.environ.get("CC_FOR_BUILD", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-O2", "-x", "c", "-", "-o", exe],
                       input=code, text=True, check=True)
        subprocess.run([exe], check=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
