// SPDX-License-Identifier: GPL-2.0-only
// This file was generated entirely by AI.
// It has not been reviewed line by line by a human.

/* Exercise the built driver's frame-size callbacks with packed MMIO. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

typedef uint32_t u32;

#define VLAN_ETH_HLEN 18
#define PPPOE_SES_HLEN 8
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define GENMASK(h, l) ((UINT32_MAX >> (31 - (h))) & (UINT32_MAX << (l)))
#define __field_prep(m, v) (((v) << __builtin_ctz(m)) & (m))
#define FIELD_PREP __field_prep
#define max(a, b) ((a) > (b) ? (a) : (b))
#define WRITE_ONCE(d, v) ((d) = (v))
#define test_bit(b, p) (*(p) & (1UL << (b)))
#define assign_bit(b, p, v) ((v) ? (*(p) |= 1UL << (b)) : (*(p) &= ~(1UL << (b))))
#define netdev_uses_dsa(n) ((n)->dsa)
#define netdev_from_priv(d) (&(d)->netdev)
#define netdev_priv(n) ((n)->priv)
#define mutex_lock(m) do { assert(!*(m)); ++*(m); } while (0)
#define mutex_unlock(m) do { assert(*(m) == 1); --*(m); } while (0)
#define lockdep_assert_held(m) assert(*(m) == 1)

static int flow_offload_mutex;
struct net_device {
	struct airoha_gdm_dev *priv;
	u32 mtu;
	bool dsa;
};
struct airoha_gdm_dev {
	struct net_device netdev;
	struct airoha_eth *eth;
	unsigned long flags;
};
struct airoha_gdm_port {
	int id;
	struct airoha_gdm_dev *devs[2];
};
struct airoha_eth {
	struct soc { int num_ppe; } *soc;
	struct airoha_gdm_port *ports[4];
	u32 regs[0x2400 / 4];
};

static void airoha_fe_rmw(struct airoha_eth *eth, u32 reg, u32 mask, u32 val)
{
	assert(flow_offload_mutex && !(reg % 4) && reg / 4 < ARRAY_SIZE(eth->regs));
	assert(!(val & ~mask));
	eth->regs[reg / 4] = (eth->regs[reg / 4] & ~mask) | val;
}

#include "ppe_mtu.h"

static void check(struct airoha_eth *eth, int slot, u32 expected)
{
	for (int i = 0; i < eth->soc->num_ppe; i++) {
		u32 base = i ? 0x1f04 : 0x0f04;
		u32 word = eth->regs[base / 4 + slot / 2];

		assert(((word >> (16 * (slot % 2))) & 0x3fff) == expected);
	}
}

static void check_wan(struct airoha_eth *eth, u32 expected)
{
	check(eth, 2, expected);
	assert((eth->regs[0x2300 / 4] & 0x3fff) == expected);
}

int main(void)
{
	struct soc soc = { .num_ppe = 2 };
	struct airoha_eth eth = { .soc = &soc };
	struct airoha_gdm_dev cpu = { .eth = &eth };
	struct airoha_gdm_dev lan = { .eth = &eth }, sibling = { .eth = &eth };
	struct airoha_gdm_dev wan = { .eth = &eth }, pon = { .eth = &eth };
	struct airoha_gdm_port gdm1 = { 1, { &cpu } };
	struct airoha_gdm_port gdm2 = { 2, { &wan, &pon } };
	struct airoha_gdm_port external = { 4, { &lan, &sibling } };

	eth.ports[0] = &gdm1;
	eth.ports[1] = &gdm2;
	eth.ports[3] = &external;
	cpu.netdev = (struct net_device){ &cpu, 1504, true };
	lan.netdev = (struct net_device){ &lan, 1500, false };
	wan.netdev = (struct net_device){ &wan, 1500, false };
	sibling.netdev = (struct net_device){ &sibling, 9000, false };
	pon.netdev = (struct net_device){ &pon, 1492, false };
	assign_bit(AIROHA_DEV_F_WAN, &wan.flags, true);
	assign_bit(AIROHA_DEV_F_WAN, &pon.flags, true);
	assign_bit(AIROHA_DEV_F_PON, &pon.flags, true);
	airoha_dev_set_mtu_active(&cpu, true);
	airoha_dev_set_mtu_active(&lan, true);
	airoha_dev_set_mtu_active(&wan, true);
	check(&eth, 1, 1522);
	check(&eth, 7, 1518);
	check_wan(&eth, 1518);
	airoha_dev_set_mtu_active(&sibling, true);
	check(&eth, 7, 9018);
	airoha_dev_set_mtu_active(&sibling, false);
	check(&eth, 7, 1518);

	/* A failed PON open must release its contribution immediately. */
	airoha_dev_set_mtu_active(&pon, true);
	airoha_dev_change_mtu(&pon.netdev, 1600);
	check_wan(&eth, 1626);
	airoha_dev_set_mtu_active(&pon, false);
	airoha_dev_change_mtu(&pon.netdev, 2000);
	check_wan(&eth, 1518);
	airoha_dev_set_mtu_active(&wan, false);
	airoha_dev_change_mtu(&pon.netdev, 1492);
	airoha_dev_set_mtu_active(&pon, true);
	check_wan(&eth, 1518);
	airoha_dev_set_mtu_active(&pon, false);

	/* A direct GDM2 user contributes even without a WAN flag. */
	assign_bit(AIROHA_DEV_F_WAN, &wan.flags, false);
	wan.netdev.dsa = true;
	airoha_dev_change_mtu(&wan.netdev, 2000);
	airoha_dev_set_mtu_active(&wan, true);
	check(&eth, 2, 2018);
	airoha_dev_set_mtu_active(&pon, true);
	check(&eth, 2, 2018);
	assert((eth.regs[0x2300 / 4] & 0x3fff) == 1518);
	airoha_dev_set_mtu_active(&wan, false);
	check_wan(&eth, 1518);
	airoha_dev_set_mtu_active(&pon, false);

	/* The WAN sibling uses QDMA1 and loops through GDM2. */
	eth.ports[1] = NULL;
	assign_bit(AIROHA_DEV_F_WAN, &sibling.flags, true);
	airoha_dev_set_mtu_active(&sibling, true);
	check_wan(&eth, 9018);
	check(&eth, 7, 1518);
	sibling.netdev.dsa = true;
	airoha_dev_change_mtu(&sibling.netdev, 1600);
	check(&eth, 7, 1618);
	check_wan(&eth, 1618);

	/* Replay after NPU initialization on a single PPE with GDM3. */
	soc.num_ppe = 1;
	eth.ports[3] = NULL;
	external.id = 3;
	eth.ports[2] = &external;
	sibling.netdev.dsa = false;
	memset(eth.regs, 0xff, sizeof(eth.regs));
	mutex_lock(&flow_offload_mutex);
	airoha_ppe_set_xmit_frame_sizes(&eth);
	mutex_unlock(&flow_offload_mutex);
	check_wan(&eth, 1618);
	check(&eth, 3, 1518);
	check(&eth, 1, 1522);
	assert((eth.regs[0x0f08 / 4] & 0xc000c000) == 0xc000c000);
	assert(eth.regs[0x1f08 / 4] == UINT32_MAX);
	assert((eth.regs[0x2300 / 4] & 0xffffc000) == 0xffffc000);
	assert(!flow_offload_mutex);
	return 0;
}
