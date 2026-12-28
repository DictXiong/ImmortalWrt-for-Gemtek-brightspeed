// SPDX-License-Identifier: GPL-2.0-only
// This file was generated entirely by AI.
// It has not been reviewed line by line by a human.
#include <assert.h>
#include <stdbool.h>

enum { IPS_OFFLOAD_BIT = 3, NF_FLOW_TEARDOWN = 2 };
struct conntrack { unsigned long status; };
struct flow_offload {
	struct conntrack *ct;
	unsigned long flags;
	int fixups;
};

static bool test_and_set_bit(int bit, unsigned long *word)
{
	unsigned long prev = *word;

	*word |= 1UL << bit;
	return prev & (1UL << bit);
}

static void clear_bit(int bit, unsigned long *word)
{
	*word &= ~(1UL << bit);
}

static void flow_offload_fixup_ct(struct flow_offload *flow)
{
	flow->fixups++;
}

#include "flow_teardown.h"

int main(void)
{
	struct conntrack ct = { .status = 1 };
	struct flow_offload old = { .ct = &ct }, replacement = { .ct = &ct };

	assert(!test_and_set_bit(IPS_OFFLOAD_BIT, &ct.status));
	flow_offload_teardown(&old);
	assert(ct.status == 1 && old.fixups == 1);

	/* The hardware is still deleting old when its conntrack is reused. */
	assert(!test_and_set_bit(IPS_OFFLOAD_BIT, &ct.status));
	flow_offload_teardown(&old);
	assert(ct.status == (1 | (1UL << IPS_OFFLOAD_BIT)) && old.fixups == 1);
	flow_offload_teardown(&replacement);
	assert(ct.status == 1 && replacement.fixups == 1);
}
