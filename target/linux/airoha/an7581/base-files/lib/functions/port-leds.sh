# SPDX-License-Identifier: GPL-2.0-only

# Share the wiring between first boot and systems with no UCI LED sections.
# Each callback takes the same arguments as ucidef_set_led_netdev.
board_port_leds() {
	local emit="$1"

	case "$(board_name)" in
	gemtek,w1700k-ubi)
		# Only the RTL8261CE variant exposes these two pairs in sysfs.
		"$emit" wan-yellow wan mt7530-0:08:yellow:wan wan "tx rx"
		"$emit" wan-green wan mt7530-0:08:green:wan wan link
		"$emit" lan2-yellow lan2 mt7530-0:05:yellow:lan-2 lan2 "tx rx"
		"$emit" lan2-green lan2 mt7530-0:05:green:lan-2 lan2 link
		"$emit" lan3-yellow lan3 yellow:lan-3 lan3 "tx rx"
		"$emit" lan3-green lan3 green:lan-3 lan3 link
		"$emit" lan4-yellow lan4 yellow:lan-4 lan4 "tx rx"
		"$emit" lan4-green lan4 green:lan-4 lan4 link
		;;
	gemtek,xr1710g|gemtek,xr1710g-ubi)
		"$emit" lan3-amber lan3 lan3:amber lan3 "tx rx"
		"$emit" lan3-green lan3 lan3:green lan3 link
		"$emit" lan4-amber lan4 lan4:amber lan4 "tx rx"
		"$emit" lan4-green lan4 lan4:green lan4 link
		;;
	gemtek,w1701k-ubi)
		"$emit" lan1-yellow lan1 mt7530-0:0f:yellow:lan-1 lan1 "tx rx"
		"$emit" lan1-green lan1 mt7530-0:0f:green:lan-1 lan1 link
		"$emit" lan2-yellow lan2 mt7530-0:0e:yellow:lan-2 lan2 "tx rx"
		"$emit" lan2-green lan2 mt7530-0:0e:green:lan-2 lan2 link
		;;
	esac
}
