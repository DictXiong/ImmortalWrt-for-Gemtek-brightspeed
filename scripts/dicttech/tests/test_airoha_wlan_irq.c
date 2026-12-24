// SPDX-License-Identifier: GPL-2.0-only
// This file was generated entirely by AI.
// It has not been reviewed line by line by a human.

/* Replay both arrival orders against the built driver's IRQ callbacks. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>

typedef uint32_t u32;
#define BIT(i) (1U << (i))

struct regmap {
	u32 status;
	bool fail_read;
};

struct airoha_npu {
	struct regmap *regmap;
};

static int regmap_read(struct regmap *map, u32 reg, u32 *value);
static int regmap_write(struct regmap *map, u32 reg, u32 value);

#include "wlan_irq.h"

static int regmap_read(struct regmap *map, u32 reg, u32 *value)
{
	assert(reg == REG_IRQ_STATUS);
	*value = map->status;
	return map->fail_read ? -1 : 0;
}

static int regmap_write(struct regmap *map, u32 reg, u32 value)
{
	assert(reg == REG_IRQ_STATUS);
	map->status &= ~value;
	return 0;
}

static void handle(struct airoha_npu *npu, int q)
{
	u32 before = npu->regmap->status;
	u32 mask = BIT(16 + q);
	u32 status = airoha_npu_wlan_irq_status_get(npu, q);

	assert(status == (before & mask));
	if (status)
		airoha_npu_wlan_irq_status_set(npu, status);
	assert(npu->regmap->status == (before & ~mask));
}

int main(void)
{
	struct regmap map = {};
	struct airoha_npu npu = { .regmap = &map };
	u32 other = BIT(3) | BIT(31);

	for (int first = 0; first < 2; first++) {
		for (int bits = 3; bits >= 0; bits--) {
			for (int mixed = 0; mixed < 2; mixed++) {
				u32 keep = mixed ? other : 0;

				map.status = (bits << 16) | keep;
				handle(&npu, first);
				handle(&npu, !first);
				assert(map.status == keep);
			}
		}
	}

	map.status = UINT32_MAX;
	assert(!airoha_npu_wlan_irq_status_get(&npu, -1));
	assert(!airoha_npu_wlan_irq_status_get(&npu, 2));
	map.fail_read = true;
	for (int q = 0; q < 2; q++)
		assert(!airoha_npu_wlan_irq_status_get(&npu, q));
	assert(map.status == UINT32_MAX);
	return 0;
}
