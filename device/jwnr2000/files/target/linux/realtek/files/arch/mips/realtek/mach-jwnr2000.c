/*
 *  NETGEAR JWNR2000 board support (Realtek RTL8196B + RTL8192SE)
 *
 *  Based on mach-au-home-spot-cube.c (C) 2017 Weijie Gao <hackpascal@gmail.com>
 *
 *  This program is free software; you can redistribute it and/or modify it
 *  under the terms of the GNU General Public License version 2 as published
 *  by the Free Software Foundation.
 *
 *  TODO (verify on real hardware via UART, 38400 8N1, 3.3V):
 *   - LED GPIO numbers / polarity;
 *   - reset button GPIO number / polarity;
 *   - GPIO mux settings (the values below are copied from the reference
 *     board and only enable the PCIe port used by the RTL8192SE radio).
 */

#include <linux/init.h>
#include <linux/platform_device.h>

#include <asm/mach-realtek/realtek.h>
#include <asm/mach-realtek/platform.h>

#include "machtypes.h"
#include "dev-m25p80.h"
#include "dev-eth.h"
#include "gpio.h"

static void __init jwnr2000_init(void)
{
	realtek_register_m25p80(NULL);
	realtek_register_eth();

	/*
	 * Enable the mux needed by the PCIe port (Wi-Fi RTL8192SE).
	 * Values are taken from the reference mach-au-home-spot-cube.c;
	 * verify/adjust for JWNR2000 after the first UART boot.
	 */
	realtek_set_gpio_mux(
		RTL8196C_GPIO_MUX_PCIE_RST |
		(RTL8196C_GPIO_MUX_PORT0_MASK << RTL8196C_GPIO_MUX_PORT0_SHIFT) |
		(RTL8196C_GPIO_MUX_PORT4_MASK << RTL8196C_GPIO_MUX_PORT4_SHIFT),
		(RTL8196C_GPIO_MUX_PORT2_MASK << RTL8196C_GPIO_MUX_PORT2_SHIFT) |
		(RTL8196C_GPIO_MUX_PORT3_MASK << RTL8196C_GPIO_MUX_PORT3_SHIFT) |
		(RTL8196C_GPIO_MUX_RESET_MASK << RTL8196C_GPIO_MUX_RESET_SHIFT) |
		(RTL8196C_GPIO_MUX_GPIOC0_MASK << RTL8196C_GPIO_MUX_GPIOC0_SHIFT) |
		(RTL8196C_GPIO_MUX_JTAG_MASK << RTL8196C_GPIO_MUX_JTAG_SHIFT));

	/*
	 * NOTE: MAC addresses are initialized by re865x with a dummy value.
	 * The real MAC is stored in the flash partition named "MAC"
	 * (mtdblock1, offset 0x10000). Set it via uci after first boot:
	 *   uci set network.@device[0].macaddr=XX:XX:XX:XX:XX:XX
	 * TODO: add a proper MAC provider (parse mtd MAC partition).
	 */
}

MIPS_MACHINE(REALTEK_MACH_JWNR2000, "JWNR2000", "NETGEAR JWNR2000",
	     jwnr2000_init);
