// SPDX-License-Identifier: GPL-2.0-only
// This file was generated entirely by AI.
// It has not been reviewed line by line by a human.

/* Only the dBm attributes and their netlink destination are needed. */
#include <assert.h>
#include <linux/nl80211.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef int8_t s8;
typedef uint32_t u32;
#define U32_MAX UINT32_MAX
#define BIT(i) (1U << (i))
#define BIT_ULL(i) (1ULL << (i))
#define for_each_valid_link(s, i) \
	for (i = 0; i < 4; i++) if ((s)->valid_links & BIT(i))
#define CURRENT BIT_ULL(NL80211_STA_INFO_SIGNAL)
#define AVERAGE BIT_ULL(NL80211_STA_INFO_SIGNAL_AVG)
#define AGE BIT_ULL(NL80211_STA_INFO_INACTIVE_TIME)
#define BOTH (CURRENT | AVERAGE)

struct link_station_info {
	uint64_t filled;
	u32 inactive_time;
	s8 signal, signal_avg;
};
struct station_info {
	uint64_t filled;
	s8 signal, signal_avg;
	u32 valid_links;
	const struct link_station_info *links[4];
};

struct sk_buff { uint64_t filled; s8 signal, signal_avg; };

static int nla_put_u8(struct sk_buff *msg, int field, uint8_t value)
{
	if (!msg)
		return -1;
	assert(!(msg->filled & BIT_ULL(field)));
	msg->filled |= BIT_ULL(field);
	if (field == NL80211_STA_INFO_SIGNAL)
		msg->signal = (s8)value;
	else
		msg->signal_avg = (s8)value;
	return 0;
}

#include "mld.h"

static void check(const struct station_info *s, s8 signal, s8 avg)
{
	struct sk_buff msg = { 0 };

	assert(!nl80211_put_mld_signal(&msg, s, NL80211_STA_INFO_SIGNAL));
	assert(!nl80211_put_mld_signal(&msg, s, NL80211_STA_INFO_SIGNAL_AVG));
	assert(msg.filled == ((signal ? CURRENT : 0) | (avg ? AVERAGE : 0)));
	assert(msg.signal == signal && msg.signal_avg == avg);
}

int main(void)
{
	struct link_station_info unused = { .filled = BOTH | AGE };
	struct link_station_info active = {
		.filled = BOTH | AGE, .signal = -54, .signal_avg = -58, .inactive_time = 10,
	};
	struct station_info s = {
		.filled = BOTH, .valid_links = BIT(0) | BIT(2) | BIT(3),
		.links = { &unused, NULL, &active, NULL },
	};

	check(&s, -54, -58);
	s.links[0] = &active;
	s.links[2] = &unused;
	check(&s, -54, -58);
	assert(nl80211_put_mld_signal(NULL, &s, NL80211_STA_INFO_SIGNAL) == -1);

	struct link_station_info other = {
		.filled = BOTH | AGE, .signal = -35, .signal_avg = -38, .inactive_time = 30000,
	};
	s.signal = -35;
	s.signal_avg = -38;
	s.links[2] = &other;
	check(&s, -54, -58);
	other.inactive_time = 10;
	check(&s, -35, -38);
	other.filled &= ~AGE;
	check(&s, -54, -58);

	active.filled = CURRENT;
	active.signal = -110;
	other.filled = AVERAGE;
	check(&s, -110, -38);
	s.links[0] = &unused;
	s.links[2] = NULL;
	check(&s, -35, -38);
	s.filled = 0;
	check(&s, 0, 0);
	s.filled = BOTH;
	s.signal = s.signal_avg = 0;
	check(&s, 0, 0);
	return 0;
}
