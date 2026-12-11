/*
 *  NETGEAR JWNR2000 board support (Realtek RTL8196C + RTL8192SE/CE)
 *
 *  Based on mach-au-home-spot-cube.c (C) 2017 Weijie Gao <hackpascal@gmail.com>
 *
 *  This program is free software; you can redistribute it and/or modify it
 *  under the terms of the GNU General Public License version 2 as published
 *  by the Free Software Foundation.
 *
 *  GPIO map reverse-engineered from the stock firmware rootfs
 *  (JWNR2000v2_WNR1500-V1.0.0.11_1.0.1, sasquatch-unpacked):
 *   - GPIO 0: WPS LED "end" (unconfig/config)    [etc/rc.d/wscd.conf]
 *   - GPIO 1: WLAN LED (on/off)                  [etc/rc.d/wlan.sh: echo 1|0 > /proc/gpio]
 *   - GPIO 2: WPS LED "start" (blinks in WPS)    [etc/rc.d/wscd.conf]
 *   - GPIO 3: WPS error / PBC overlapping LED    [etc/rc.d/wscd.conf]
 *   - GPIO 6: Reset button                       [etc/rc.d/resetbutton.sh: "resetbutton 6 5"]
 *
 *  TODO (verify via UART bootlog / visually):
 *   - LED polarity (active_low guessed as 1, common for RTL819x boards);
 *   - physical meaning of GPIO 0/3 (may be a single bi-color WPS LED);
 *   - power/WAN LED GPIOs are driven by other means in the stock firmware
 *     (ledcontrol -> /proc/pw_led, switch driver) - not registered here.
 */

#include <linux/init.h>
#include <linux/platform_device.h>

#include <asm/mach-realtek/realtek.h>
#include <asm/mach-realtek/platform.h>

#include "machtypes.h"
#include "dev-gpio-buttons.h"
#include "dev-leds-gpio.h"
#include "dev-m25p80.h"
#include "dev-eth.h"
#include "gpio.h"

#define JW_GPIO_LED_WLAN		1
#define JW_GPIO_LED_WPS_START		2
#define JW_GPIO_LED_WPS_END		0
#define JW_GPIO_LED_WPS_ERROR		3

#define JW_GPIO_BTN_RESET		6

#define JW_KEYS_POLL_INTERVAL		20	/* msecs */
#define JW_KEYS_DEBOUNCE_INTERVAL	(3 * JW_KEYS_POLL_INTERVAL)

static struct gpio_led jwnr2000_leds_gpio[] __initdata = {
	{
		.name		= "jwnr2000:green:wlan",
		.gpio		= JW_GPIO_LED_WLAN,
		.active_low	= 1,
	}, {
		.name		= "jwnr2000:green:wps",
		.gpio		= JW_GPIO_LED_WPS_START,
		.active_low	= 1,
	}, {
		.name		= "jwnr2000:green:wps-alt",
		.gpio		= JW_GPIO_LED_WPS_END,
		.active_low	= 1,
	}, {
		.name		= "jwnr2000:green:wps-err",
		.gpio		= JW_GPIO_LED_WPS_ERROR,
		.active_low	= 1,
	},
};

static struct gpio_keys_button jwnr2000_gpio_keys[] __initdata = {
	{
		.desc		= "reset",
		.type		= EV_KEY,
		.code		= KEY_RESTART,
		.debounce_interval = JW_KEYS_DEBOUNCE_INTERVAL,
		.gpio		= JW_GPIO_BTN_RESET,
		.active_low	= 1,
	},
};

static void __init jwnr2000_init(void)
{
	realtek_register_leds_gpio(-1, ARRAY_SIZE(jwnr2000_leds_gpio),
		jwnr2000_leds_gpio);
	realtek_register_gpio_keys_polled(-1, JW_KEYS_POLL_INTERVAL,
		ARRAY_SIZE(jwnr2000_gpio_keys), jwnr2000_gpio_keys);

	realtek_register_m25p80(NULL);
	realtek_register_eth();

	realtek_set_gpio_control(JW_GPIO_LED_WLAN, true);
	realtek_set_gpio_control(JW_GPIO_LED_WPS_START, true);
	realtek_set_gpio_control(JW_GPIO_LED_WPS_END, true);
	realtek_set_gpio_control(JW_GPIO_LED_WPS_ERROR, true);
	realtek_set_gpio_control(JW_GPIO_BTN_RESET, true);

	/*
	 * Mux values copied from mach-au-home-spot-cube.c: they keep the
	 * PCIe port (Wi-Fi radio) and expose the reset pin as plain GPIO
	 * (RESET mux cleared), which the stock firmware also does.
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
