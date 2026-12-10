# OpenWrt для NETGEAR JWNR2000-100RUS

Репозиторий собирает прошивку для NETGEAR JWNR2000-100RUS (2012) в GitHub
Actions. Используется форк [rlx-router/lede-rtl8196c](https://github.com/rlx-router/lede-rtl8196c),
ветка `realtek`, таргет `realtek/lexra`, ядро 4.14 и buildroot эпохи LEDE 17.01.

По маркировке платы подтверждены SoC Realtek RTL8196C (RLX, 330–400 МГц),
4 МиБ SPI-NOR Macronix MX25L3206E и 32 МиБ SDRAM Winbond W9825G6JH-6.
Модель Wi-Fi пока не подтверждена. Таргет включает оба драйвера:
`kmod-rtl8192se` и `kmod-rtl8192ce`. Конфигурация сборки минимальная, без LuCI.

## Сборка прошивки

Откройте **Actions → Build JWNR2000 firmware → Run workflow**. Сборка также
запускается при изменении сборочных файлов в `main` или `master` и по расписанию.
Готовые образы сохраняются в артефакте `jwnr2000-firmware`.

Параметры стока v2 заданы в профиле `Device/jwnr2000` в исходном
[Makefile](device/jwnr2000/files/target/linux/realtek/image/Makefile).
При подготовке платы `scripts/prepare.sh` копирует этот файл в дерево сборки.

```make
CVIMG_CPU_TYPE := new
CVIMG_KERNEL_BURN_ADDR := 0x20000
CVIMG_ROOTFS_BURN_ADDR := 0xD0000
MTDPARTS := spi0.0:64k(boot)ro,64k(MAC)ro,704k@0x20000(kernel),-@0xD0000(rootfs)
```

Адрес загрузки `CVIMG_LOADER_START_ADDR` наследуется из профиля по умолчанию
и равен `0x80500000`. Перед выгрузкой артефакта CI проверяет, что
`factory.bin` имеет сигнатуру `cr6c`, start `0x80500000` и burn
`0x00020000`. Образ должен помещаться в диапазон `0x20000–0x400000`
(3968 КиБ на весь файл). Фактическое положение rootfs в новом образе и
загрузка на роутере требуют отдельного подтверждения.

## Стоковый образ и разметка flash

У `JWNR2000v2_WNR1500-V1.0.0.11_1.0.1.img` первые 128 байт занимает
текстовая шапка NETGEAR. Далее идёт payload с 16-байтным заголовком
`cvimg`: сигнатура, start, burn и длина payload в big-endian.
Значения сигнатуры и адресов совпадают с ожидаемыми для `factory.bin`.
Стоковый rootfs начинается по смещению `128 + 0xB0000` от начала `.img`.
Это big-endian SquashFS с magic `sqsh` и полями версии `2.0`.

| Раздел | Диапазон flash | Размер |
| --- | --- | --- |
| boot | `0x000000–0x010000` | 64 КиБ |
| MAC/config | `0x010000–0x020000` | 64 КиБ |
| kernel | `0x020000–0x0D0000` | 704 КиБ |
| rootfs | `0x0D0000–0x400000` | 3264 КиБ |

MAC хранится в отдельном разделе flash. Для отката уже извлечён
`stock_firmware/stock_jwnr2000v2_rollback.bin`, payload стока после первых
128 байт с burn `0x20000`. Перед прошивкой сохраните полный дамп flash с
загрузчиком и MAC/config. Для веб-обновления и восстановления подтвердите,
какой контейнер принимает ваш роутер: переименование `factory.bin` в
`.img` само по себе не добавляет шапку NETGEAR.

## Поиск GPIO в стоковом rootfs

Добавьте исходный `stock_firmware/JWNR2000v2_WNR1500-V1.0.0.11_1.0.1.img`
в репозиторий и откройте **Actions → reverse-stock-rootfs → Run workflow**.
Workflow также запускается при push изменений этого образа или
[reverse-rootfs.yml](.github/workflows/reverse-rootfs.yml).

Workflow извлекает rootfs, выводит `unsquashfs -s` и пробует распаковку
системным `unsquashfs`. При ошибке он повторяет распаковку с помощью
[sasquatch](https://github.com/devttys0/sasquatch). Если и этот инструмент
не прочитает образ, понадобится распаковщик из подходящего Realtek SDK.

Артефакт `stock-rootfs-unpacked` содержит исходный `rootfs.squashfs` и
логи. После успешной распаковки в него также входят архив
`stock-rootfs-unpacked.tar.gz` и отчёт `gpio-recon.txt` с совпадениями в
конфигурации и строках бинарников. Отчёт помогает искать GPIO индикаторов
power, WLAN, WPS и LAN, а также кнопки reset. Светодиоды и кнопки в
`mach-jwnr2000.c` пока отключены до подтверждения распиновки.



## GPIO-карта: LED и кнопки (реверс стоковой прошивки)

Источники: распакованная rootfs стока `JWNR2000v2_WNR1500-V1.0.0.11_1.0.1.img`
(squashfs big-endian, распакована sasquatch; артефакт `stock-rootfs-unpacked`
из workflow `reverse-stock-rootfs`). Ключевые файлы: `etc/rc.d/wscd.conf`,
`etc/rc.d/wlan.sh`, `etc/rc.d/resetbutton.sh`, `sbin/ledcontrol`, `etc/rc.d/rc`.

### Светодиоды

| GPIO | Назначение | Как управляется в стоке |
|---|---|---|
| 0 | WPS LED «end» (unconfig/config) | `wscd.conf: WPS_END_LED_unconfig_GPIO_number = 0` |
| 1 | **WLAN LED** вкл/выкл | `wlan.sh`: `echo 1 > /proc/gpio` / `echo 0 > /proc/gpio` |
| 2 | WPS LED «start» (мигает при WPS) | `wscd.conf: WPS_START_LED_GPIO_number = 2` |
| 3 | WPS error / PBC overlapping | `wscd.conf: WPS_ERROR_LED_GPIO_number = 3` |
| ?  | Power LED (green/test amber) | через `/proc/pw_led` — **драйверный** proc-интерфейс, не прямой GPIO |
| ?  | WAN LED | в `ledcontrol` этой сборки не поддерживается (`monitor.sh`, закомментировано); вероятнее всего управляется драйвером свитча |

Демоны пишут в `/proc/gpio` числом (`echo 2 > /proc/gpio`) и `E` для ошибки WPS.
Мигалку WLAN делает сам Wi-Fi-драйвер: `iwpriv set_mib led_type=12`,
`ledBlinkingFreq=7` (`set_hw_nvram.sh`, `wlan.sh`).

`ledcontrol` (Delta Networks, «JWNR2000 LED Control Tool v1.0», 2007–2008):
`-n power|wps -c amber|green -s on|off|blink`; `power` → `/proc/pw_led`,
`wps` → `/proc/gpio`. После успешной загрузки `rc` делает
`ledcontrol -n power -s on`; в busybox есть строки `-n test -c amber -s off`
(классическая пара power/test на одном двухцветном диоде).

### Кнопки

| GPIO | Кнопка | Источник |
|---|---|---|
| 6 | Reset | `resetbutton.sh` запускает `/usr/sbin/resetbutton 6 5` (первый аргумент — GPIO, второй, вероятно, время удержания; сам бинарник в артефакте отсутствует). Согласуется с `state ar531xgpio6` в busybox (наследие Delta Networks) |

### Сеть

`rc`: `echo 4 > /proc/wan_port` — WAN-порт свитча = **порт 4**, LAN = 0–3.

### План для OpenWrt (`mach-jwnr2000.c`)

```c
static struct gpio_led jwnr2000_leds[] __initconst = {
    /* polarity (active_low) уточнить по bootlog/визуально */
    { .name = "jwnr2000:green:wlan", .gpio = 1, .active_low = 0 },
    { .name = "jwnr2000:green:wps",  .gpio = 2, .active_low = 0 },
};

static struct gpio_keys_button jwnr2000_buttons[] __initconst = {
    {
        .desc = "reset",
        .code = KEY_RESTART,
        .type = EV_KEY,
        .gpio = 6,
        .active_low = 1,
    },
};
```

Power LED в OpenWrt не регистрируем: он управляется драйверным
`/proc/pw_led`, не голым GPIO.

### Открытые вопросы

- полярность LED (active_low) — проверить по bootlog или визуально;
- GPIO светодиодов power/WAN — не найдены в rootfs, проверить по bootlog;
- семантика второго аргумента `resetbutton` (5) — секунды удержания? В `wscd.conf` для WPS-кнопки `button_hold_time = 3`;
- Wi-Fi-чип платы — RTL8192SE или RTL8192CE (оба драйвера уже в DEFAULT_PACKAGES дерева).
