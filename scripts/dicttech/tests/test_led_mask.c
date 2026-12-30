// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the actual driver helper with a simulated MDIO bus. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

typedef uint16_t u16;
struct mutex { int held; };
struct bus { struct mutex mdio_lock; };
struct phy_device {
	struct { struct bus *bus; } mdio;
	u16 regs[64];
	int mmd, writes, bad, fail, ignore;
};

#define WARN_ON(x) (x)
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define guard(type) __attribute__((cleanup(unlock))) struct mutex *locked = lock

static struct mutex *lock(struct mutex *m)
{
	assert(!m->held++);
	return m;
}

static void unlock(struct mutex **m)
{
	assert((*m)->held-- == 1);
}

static int phy_read_mmd(struct phy_device *p, int mmd, int reg)
{
	assert(mmd == p->mmd && reg >= 0 && reg < 64);
	return reg == p->bad ? 0xffff : p->regs[reg];
}

static int __phy_read_mmd(struct phy_device *p, int mmd, int reg)
{
	assert(p->mdio.bus->mdio_lock.held);
	return phy_read_mmd(p, mmd, reg);
}

static int __phy_write_mmd(struct phy_device *p, int mmd, int reg, u16 val)
{
	assert(p->mdio.bus->mdio_lock.held && mmd == p->mmd);
	if (reg == p->fail)
		return -ETIMEDOUT;
	if (reg != p->ignore)
		p->regs[reg] = val;
	p->writes++;
	return 0;
}

#include <linux/phy/led-mask.h>

static void exercise(int mmd, int first, int n, u16 mask)
{
	struct phy_led_mask state = {0};
	struct bus bus = {0};
	struct phy_device p = { .mdio.bus = &bus, .mmd = mmd };
	u16 initial[64];
	int i;

#define update(off) phy_led_mask_update(&p, &state, off, mmd, first, n, mask)
	for (i = 0; i < 64; i++)
		initial[i] = p.regs[i] = (0x41 ^ i) | mask;
	/* One already dark output must stay dark on restore. */
	initial[first + 2] = p.regs[first + 2] &= ~mask;
	assert(!update(false) && !p.writes);
	p.bad = first + 4;
	assert(update(true) == -EIO && !state.off && !p.writes);
	p.bad = 0;
	p.fail = first + 4;
	assert(update(true) == -ETIMEDOUT && state.off);
	assert(!bus.mdio_lock.held && !(p.regs[first] & mask));
	p.fail = 0;
	assert(!update(true));
	assert(!update(true));
	for (i = 0; i < 64; i++) {
		bool output = i >= first && i < first + 2*n && !((i - first) % 2);

		assert(p.regs[i] == (output ? initial[i] & ~mask : initial[i]));
	}
	/* A reset reasserts outputs. A different owner changes a non-LED bit. */
	p.regs[first + 2] |= mask;
	p.regs[first] ^= 0x4000;
	initial[first] ^= 0x4000;
	assert(!update(true) && !(p.regs[first + 2] & mask));
	p.ignore = first + 4;
	assert(update(false) == -EIO && state.off && !bus.mdio_lock.held);
	p.ignore = 0;
	assert(!update(false) && !state.off);
	assert(!memcmp(initial, p.regs, sizeof(initial)));
	assert(!update(false));
#undef update
}

int main(void)
{
	exercise(30, 22, 6, 0x20c); /* RTL8261N link and activity */
	exercise(31, 0x24, 3, 0x8000); /* EN8811H output enable */
}
