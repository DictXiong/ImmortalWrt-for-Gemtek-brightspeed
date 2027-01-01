/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _PHY_LED_MASK_H
#define _PHY_LED_MASK_H

#include <linux/phy.h>

/* Serialise the user override with config_init(), including PHY resets.
 * Only save the output bits. Speed selection, trigger rules, polarity
 * and other users of these registers must survive either transition.
 */
struct phy_led_mask {
	struct mutex lock;
	bool off;
	u16 saved[6];
};

static inline int phy_led_write_bits(struct phy_device *phydev, int mmd, u16 reg,
				     u16 mask, u16 bits)
{
	int val, ret;

	/* Reject floating-bus reads before a read/modify/write. */
	guard(mutex)(&phydev->mdio.bus->mdio_lock);
	val = __phy_read_mmd(phydev, mmd, reg);
	if (val < 0 || val == 0xffff)
		return val < 0 ? val : -EIO;
	if ((val & mask) == bits)
		return 0;

	ret = __phy_write_mmd(phydev, mmd, reg, (val & ~mask) | bits);
	if (ret < 0)
		return ret;

	val = __phy_read_mmd(phydev, mmd, reg);
	if (val < 0 || val == 0xffff || (val & mask) != bits)
		return val < 0 ? val : -EIO;
	return 0;
}

static inline int phy_led_mask_update(struct phy_device *phydev,
				      struct phy_led_mask *state, bool off,
				      int mmd, u16 first, unsigned int count, u16 mask)
{
	unsigned int i;
	int val, ret;

	if (WARN_ON(count > ARRAY_SIZE(state->saved)))
		return -EINVAL;

	if (!state->off) {
		if (!off)
			return 0;

		for (i = 0; i < count; i++) {
			val = phy_read_mmd(phydev, mmd, first + 2 * i);
			if (val < 0 || val == 0xffff)
				return val < 0 ? val : -EIO;
			state->saved[i] = val & mask;
		}
		/* Preserve the baseline across repeated requests, resets and
		 * partial write failures. A subsequent restore can still undo it.
		 */
		state->off = true;
	}

	for (i = 0; i < count; i++) {
		u16 bits = off ? 0 : state->saved[i];
		u16 reg = first + 2 * i;

		ret = phy_led_write_bits(phydev, mmd, reg, mask, bits);
		if (ret)
			return ret;
	}

	state->off = off;
	return 0;
}

#endif
