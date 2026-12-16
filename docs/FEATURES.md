# Feature reference

Per panel: id, risk, EC commands, contents, controls, persistence. Command
names omit the `EC_CMD_` prefix. "memmap": EC memory map (x86).

Risk levels:

| Level | Meaning |
|---|---|
| none | Read only. |
| low | Cosmetic or easily undone. |
| medium | Can stop charging or disconnect devices until undone or rebooted. |
| high | Can power off the machine, cause overheating, or change persistent state. |

| Category | Panels |
|---|---|
| System | [Overview](#overview), [Version & Identity](#version--identity), [Uptime & Resets](#uptime--resets), [EC Feature Flags](#ec-feature-flags) |
| Power | [Battery](#battery), [Charging & Limits](#charging--limits), [Power & Switches](#power--switches), [USB-C / Power Delivery](#usb-c--power-delivery) |
| Thermal | [Temperatures](#temperatures), [Fans](#fans) |
| Lighting | [Keyboard Backlight & PWM](#keyboard-backlight--pwm), [RGB Keyboard](#rgb-keyboard), [LEDs](#leds), [Lightbar](#lightbar) |
| Sensors | [Motion Sensors & Lid](#motion-sensors--lid), [ADC Channels](#adc-channels) |
| Firmware | [EC Console Log](#ec-console-log), [Flash & Write Protect](#flash--write-protect), [POST Codes](#post-codes-port-80), [Panic / Crash Info](#panic--crash-info), [Reboot & Hibernate](#reboot--hibernate), [Board Info (CBI)](#board-info-cbi) |
| Hardware | [GPIOs](#gpios), [I2C Passthrough](#i2c-passthrough), [Host Events](#host-events), [Real-Time Clock](#real-time-clock) |
| Advanced | [Raw Host Command](#raw-host-command), [Memory Map](#memory-map), [Supported Commands](#supported-commands), [Command Log](#command-log), [ectool Passthrough](#ectool-passthrough), [Kernel Interfaces](#kernel-interfaces) |

## System

### Overview

`overview`. Risk: none. Auto-refresh.

![](images/overview.png)

| Tile | Source | Detail line |
|---|---|---|
| Battery | memmap, BATTERY_GET_DYNAMIC | charging state |
| Battery power | voltage x rate | current and voltage |
| Hottest sensor | memmap temperatures, TEMP_SENSOR_GET_INFO | sensor name |
| Fan | memmap fan speed | fan count |
| Lid angle | MOTION_SENSE_CMD LID_ANGLE | |
| Keyboard backlight | PWM_GET_KEYBOARD_BACKLIGHT | |
| External power | memmap battery flags | |
| EC uptime | GET_UPTIME_INFO | reset flags |

Firmware section: running image, RO and RW versions, chip, lid, hardware
write protect, flash protection, device. n/a: value not reported.

### Version & Identity

`info`. Risk: none. GET_VERSION, GET_BUILD_INFO, GET_CHIP_INFO,
GET_BOARD_VERSION, GET_SKU_ID, GET_PROTOCOL_INFO, HELLO, RWSIG_CHECK_STATUS,
ROLLBACK_INFO, GET_KEYBOARD_ID.

| Field | Meaning |
|---|---|
| RO version, RW version | Factory image and updatable image. |
| Running image | Normally RW. RO after a failed RW check or in recovery. |
| Build | Version, board, date, builder. |
| Chip | Vendor, name, revision (e.g. `ite it8320`, `nuvoton npcx796fc`, `mchp mec1701`). |
| Board version | Hardware revision. |
| SKU ID | Configuration variant. |
| Protocol | Protocol versions, max request and response size. |
| RW signature status | EC-RWSIG verification result. |
| Rollback | Anti-rollback minimum version. |

Hello test: HELLO with a value; the EC must return value + 0x01020304.

### Uptime & Resets

`uptime`. Risk: none. GET_UPTIME_INFO.

Uptime: time since EC start. The EC keeps running while the AP is off.

| Reset flag | Meaning |
|---|---|
| `power-on` | Power applied |
| `sysjump` | Jumped RO to RW (normal) |
| `soft`, `hard` | Commanded reboot |
| `watchdog` | EC firmware hung; see Panic / Crash Info |
| `hibernate` | Woke from EC hibernate |
| `reset-pin` | External reset (Refresh+Power, debug hardware) |
| `brownout` | Supply voltage too low |
| `rtc-alarm`, `wake-pin` | Woke from hibernate by alarm or pin |
| `ap-off` | Stay off after reboot requested |
| `stay-in-ro` | RW jump blocked for this boot |
| `efs` | Early firmware selection reset |

Recent AP resets: last AP resets by the EC, board-specific cause code
(`chipset_shutdown_reason`), time.

### EC Feature Flags

`features`. Risk: none. GET_FEATURES.

64-bit feature mask with a description per bit: `LIMITED`, `FLASH`,
`PWM_FAN`, `PWM_KEYB`, `LIGHTBAR`, `LED`, `MOTION_SENSE`, `KEYB`, `PSTORE`,
`PORT80`, `THERMAL`, `BKLIGHT_SWITCH`, `WIFI_SWITCH`, `HOST_EVENTS`, `GPIO`,
`I2C`, `CHARGER`, `BATTERY`, `SMART_BATTERY`, `HANG_DETECT`, `PMU`,
`SUB_MCU`, `USB_PD`, `USB_MUX`, `MOTION_SENSE_FIFO`, `VSTORE`,
`USBC_SS_MUX_VIRTUAL`, `RTC`, `FINGERPRINT`, `TOUCHPAD`, `RWSIG`,
`DEVICE_EVENT`, `UNIFIED_WAKE_MASKS`, `HOST_EVENT64`, `EXEC_IN_RAM`, `CEC`,
`MOTION_SENSE_TIGHT_TIMESTAMPS`, `REFINED_TABLET_MODE_HYSTERESIS`, `SCP`,
`ISH`, `TYPEC_CMD`, `TYPEC_REQUIRE_AP_MODE_ENTRY`, `TYPEC_MUX_REQUIRE_AP_ACK`,
`S4_RESIDENCY`, `TYPEC_AP_MUX_SET`, `TYPEC_AP_VDM_SEND`, `SYSTEM_SAFE_MODE`,
`ASSERT_REBOOTS`, `TOKENIZED_LOGGING`, `AMD_STB_DUMP`, `MEMORY_DUMP`,
`TYPEC_DP2_1`, `SCP_C1`, `UCSI_PPM`.

Filter: Only show features this EC has. Panel support uses GET_CMD_VERSIONS,
not these flags.

## Power

### Battery

`battery`. Risk: none. memmap, BATTERY_GET_STATIC, BATTERY_GET_DYNAMIC,
SB_READ_WORD, SB_READ_BLOCK.

![](images/battery.png)

Charge: bar, state of charge, status flags (AC present, battery present,
charging, discharging, critical), remaining capacity, voltage, rate, power,
time to full or empty (from the current rate).

Battery power graph: W, positive when charging.

Pack: manufacturer, model, serial, chemistry, design capacity, last full
charge, health (last full / design), design voltage, cycle count, battery
count.

| Health | Typical state |
|---|---|
| 90 % and above | New |
| 80-90 % | Normal wear |
| 70-80 % | Shorter runtime |
| below 70 % | Replacement candidate |

Smart Battery registers: Read registers reads standard SBS registers from the
fuel gauge (temperature, cell voltage, average current, manufacture date,
...). Only where the EC implements SB_READ.

### Charging & Limits

`charging`. Risk: medium to high. CHARGE_STATE, CHARGE_CONTROL,
CHARGE_CURRENT_LIMIT, EXTERNAL_POWER_LIMIT, BATTERY_CUT_OFF.

![](images/charging.png)

Charger state: AC present, charge voltage and current, input current
limit, displayed state of charge, charge mode, sustainer.

#### Charge mode

| Mode | Effect |
|---|---|
| Normal | Charge as usual |
| Idle | Run from AC, no charging |
| Discharge | Run from battery with AC connected (asks first) |

Usually reset to Normal on AC unplug or EC reboot.

#### Charge limit

Keeps the battery between Lower and Upper percent while on AC. Needs
CHARGE_CONTROL v2 or newer.

| Preset | Range |
|---|---|
| Max lifespan | 55-60 % |
| Balanced | 75-80 % |
| Off | -1 / -1, charge to 100 % |

EC rule: 0 <= lower <= upper <= 100, or both -1. Older firmware: section
reports unsupported. Most boards drop the setting on EC reboot.

#### Current limits

- Battery charge current limit, mA. Apply sets it, 0 stops charging. Remove
  limit sends the maximum value. Lasts until AC change or EC reboot on most
  boards.
- External power limit, mA and mV (EXTERNAL_POWER_LIMIT). Clear removes it.

#### Charger parameters (CHARGE_STATE)

| # | Name | Meaning |
|---|---|---|
| 0 | CHG_VOLTAGE | Charger voltage limit, mV |
| 1 | CHG_CURRENT | Charger current limit, mA |
| 2 | CHG_INPUT_CURRENT | Input current limit, mA |
| 3 | CHG_STATUS | Charger-specific status bits |
| 4 | CHG_OPTION | Charger-specific option bits |
| 5 | LIMIT_POWER | Power limited (low battery, weak charger) |

Select a row, enter a value, Set (asks first). The EC recalculates most of
these continuously.

#### Battery cutoff

Cut off at next shutdown, or Cut off NOW. Battery disconnected; no power-on
until AC is connected. Both ask first.

### Power & Switches

`power`. Risk: medium. memmap switches, SWITCH_ENABLE_WIRELESS,
SWITCH_ENABLE_BKLIGHT, FORCE_LID_OPEN, CONFIG_POWER_BUTTON,
USB_CHARGE_SET_MODE, HIBERNATION_DELAY, POWER_INFO.

Switches (read only): lid, power button, hardware write protect, recovery
switch, raw byte.

Wireless radios: WLAN radio, Bluetooth radio, WWAN power, WLAN power;
separate now and suspend states; Apply. The OS sees the device disappear.
Board-dependent.

Display, lid and power button:

| Control | Effect |
|---|---|
| Backlight On, Off | EC panel backlight enable. Off asks first. |
| Force lid open Enable, Disable | Ignore the lid switch. |
| Power button Pulse, Level (default) | Pulse or button level to the AP. |

USB-A charge port mode, per port:

| Mode |
|---|
| disabled |
| SDP2 (500 mA) |
| CDP (1.5 A + data) |
| DCP short (charge only) |
| enabled (board default) |
| default |

Optional: inhibit charging. Port numbers are board-specific.

Hibernation: time in G3, time until hibernate, delay; Set changes the delay.

Power info: USB device type, AC and system voltage, system current, USB
current limit. Older boards only.

### USB-C / Power Delivery

`usbpd`. Risk: medium. USB_PD_PORTS, USB_PD_CONTROL, USB_PD_POWER_INFO,
TYPEC_STATUS, USB_PD_MUX_INFO, PD_CHIP_INFO, CHARGE_PORT_COUNT,
PD_CHARGE_PORT_OVERRIDE.

![](images/usbpd.png)

| Column | Meaning |
|---|---|
| Attached | Partner connected |
| Power role | SRC (supplies) or SNK (receives) |
| Data role | DFP (host) or UFP (device) |
| Polarity | CC1 or CC2 |
| State | State machine state, e.g. `SNK_READY`, `Attached.SNK` |
| Voltage, Current, Max power | Negotiated contract |
| Type | `PD`, `Type-C`, `BC1.2 SDP/CDP/DCP`, `Proprietary`, ... |
| Mux | USB, DP, dock, safe, ... |

Selected port: PD communication and revision, partner PD capability,
dual-role, VCONN, CC state, DP pin mode, TCPC chip, source capabilities:

```
Fixed 5.0 V @ 3.00 A (15.0 W)
Fixed 9.0 V @ 3.00 A (27.0 W)
Fixed 15.0 V @ 3.00 A (45.0 W)
Fixed 20.0 V @ 3.25 A (65.0 W)
PPS 3.3-21.0 V @ 3.00 A
```

| Control | Values |
|---|---|
| Power role | no change, toggle on (auto), toggle off, force sink, force source, freeze |
| Mux | no change, none, USB, DP, dock (USB+DP), auto |
| Swap | Data, Power, VCONN |
| Charge port | Automatic, a port, Don't charge (asks first) |

Role and mux changes ask first. All overrides reset on unplug or EC reboot.

## Thermal

### Temperatures

`thermal`. Risk: high. memmap temperatures, TEMP_SENSOR_GET_INFO,
THERMAL_GET_THRESHOLD, THERMAL_SET_THRESHOLD (v1).

![](images/thermal.png)

Sensors table: name (`TCPU`, `Charger`, `Ambient`, `DDR`, ...), type,
temperature (whole degrees), status, Warn, High, Halt, Fan off, Fan max.

| Status | Meaning |
|---|---|
| ok | Valid reading |
| not present | No sensor at this index |
| error | Read failed |
| not powered | Sensor powered off (e.g. in suspend) |
| not calibrated | No calibration data |

Temperature history graph, one line per sensor.

Threshold editor (first sensor selected automatically):

| Threshold | At the threshold |
|---|---|
| warn | Host event THROTTLE_START |
| high | EC asserts PROCHOT |
| halt | EC powers the machine off |
| release | Level clears (0: at the trigger) |
| fan off | No cooling requested below this |
| fan max | Full fan at and above this |

Fan speed follows the most demanding sensor. 0: not used. Display unit
from Preferences; stored in Kelvin. Apply thresholds asks first. Reload
re-reads. Lost on EC reboot.

### Fans

`fans`. Risk: high. memmap fan speeds, PWM_GET_FAN_TARGET_RPM,
PWM_GET_FAN_DUTY, PWM_SET_FAN_TARGET_RPM, PWM_SET_FAN_DUTY,
THERMAL_AUTO_FAN_CTRL.

![](images/fans.png)

Status per fan: rpm or STALLED, target rpm, duty, control mode.

Fan speed history graph.

| Control | Effect |
|---|---|
| Automatic | EC thermal loop (default) |
| Set RPM | Fixed target speed |
| Set duty | Fixed PWM duty, 0-100 % |

Fan selector: All fans or one fan. 0 rpm or 0 % asks first. The EC still
enforces high and halt thresholds. Overrides last until Automatic, EC reboot,
or suspend/resume on some boards.

## Lighting

### Keyboard Backlight & PWM

`kbdlight`. Risk: low. PWM_GET/SET_KEYBOARD_BACKLIGHT, PWM_GET/SET_DUTY.

Backlight slider 0-100 % and preset buttons, applied while dragging. The OS
(`chromeos::kbd_backlight`, power manager) may override it.

PWM channels: raw duty 0-65535 for type 0 generic (board-specific index),
1 keyboard light, 2 display light.

### RGB Keyboard

`rgbkbd`. Risk: low. RGBKBD (0x013B), RGBKBD_SET_COLOR (0x013A). Chromebooks
with an RGB keyboard; hidden elsewhere.

| Keyboard type (GET_CONFIG) | Example | Zones | Ids |
|---|---|---|---|
| 1 per-key | Vell | 5 column groups (as ChromeOS) | key ids, 1-127 |
| 2 four zones, 40 LEDs | Taniks | 4 x 10 LEDs | 1-10, 11-20, 21-30, 31-40 |
| 3 four zones, 12 LEDs | Osiris | 4 x 3 LEDs | 1-3, 4-6, 7-9, 10-12 |
| 4 four zones, 4 LEDs | Mithrax | 4 x 1 LED | 1, 2, 3, 4 |

Zones run left to right. Zone maps follow the ChromeOS `rgbkbd` daemon.

| Control | Effect |
|---|---|
| Layout | Detected type; override when the EC reports type 0 (unknown) or older firmware lacks GET_CONFIG |
| Brightness | Keyboard backlight percentage (same as Keyboard Backlight) |
| Whole keyboard | One colour for all keys (RGBKBD CLEAR); White, Rainbow, Off presets |
| Lighting zones | One swatch per zone; picking a colour applies that zone. Apply all zones sends every swatch |
| Single key / LED | Colour of one id; on per-key keyboards the key name is shown |
| Scale | Per-LED R/G/B current scale (colour calibration) |
| Demo | EC animation: Off, Flow, Dot |

The EC cannot report colours, so swatches show what was last sent from the
panel. Colours, scales and demos are kept until changed or EC reboot; on
ChromeOS the `rgbkbd` daemon may repaint the keyboard.

### LEDs

`leds`. Risk: low. LED_CONTROL v1.

LED ids: `battery`, `power`, `adapter`, `left`, `right`,
`recovery_hw_reinit`, `sysrq_debug`. Colours: red, green, blue, yellow,
white, amber, with brightness range per LED.

| Button | Effect |
|---|---|
| Set | Manual colour until Auto or EC reboot |
| Off | All colours 0 |
| Auto | EC control |

Absent LEDs: not present.

### Lightbar

`lightbar`. Risk: low. LIGHTBAR_CMD. Chromebook Pixel 2013 (link) and 2015
(samus) only; hidden elsewhere.

- State: version, brightness, sequence, demo mode.
- Control: power on or off, re-init, brightness, sequence (S5, S3, S0,
  S5S3, S3S0, S0S3, S3S5, STOP, RUN, KONAMI, TEST, TAP, PROGRAM), demo mode.
- Segment colours: RGB for each of 4 segments. Stop the sequence first.

## Sensors

### Motion Sensors & Lid

`motion`. Risk: low. MOTION_SENSE_CMD (DUMP, INFO, DATA, LID_ANGLE,
KB_WAKE_ANGLE, TABLET_MODE_LID_ANGLE, SENSOR_ODR, SENSOR_RANGE,
PERFORM_CALIB).

Lid: lid angle 0-360 (n/a when unreliable: lid closed, hinge vertical, no
base sensor), tablet-mode angle and hysteresis (Set), keyboard wake angle
(Set).

Sensors table: type (accel, gyro, mag, prox, light, activity, baro, sync),
location (base, lid, camera), chip, X, Y, Z, ODR (mHz), range (g or dps).
Accelerometer raw values: about 1024 per g.

### ADC Channels

`adc`. Risk: none. ADC_READ.

All channels until the EC rejects the index. Values scaled by the board,
usually mV or mA. Channel meanings: `adc_channels[]` in the board's EC
source.

## Firmware

### EC Console Log

`console`. Risk: none. CONSOLE_SNAPSHOT, CONSOLE_READ.

![](images/console.png)

EC console output: power state changes (`G3 to S5`, `S5 to S3`, `S3 to S0`),
charger and PD events, battery, errors.

| Control | Effect |
|---|---|
| Read | Snapshot and show the buffer |
| Follow | Re-read every refresh interval |
| Filter | Show matching lines only |
| Save | Write to a file |
| Clear view | Clear the display only |

Buffer: a few KiB. Console commands need a UART (SuzyQ, servo).

### Flash & Write Protect

`flash`. Risk: high. FLASH_INFO (v0-2), FLASH_REGION_INFO, FLASH_SPI_INFO,
FLASH_PROTECT, VBOOT_HASH, FLASH_READ.

Geometry: size, write, erase and protect block sizes, banks.

Regions: RO, ACTIVE (RW), WP_RO, UPDATE; offset and size.

Write protection, per flag: set, valid, writable.

| Flag | Meaning |
|---|---|
| RO_AT_BOOT | Protect RO at every boot (stored in flash) |
| RO_NOW | RO protected now |
| ALL_NOW | Whole flash protected until reboot |
| GPIO_ASSERTED | Hardware WP signal on |
| ERROR_STUCK, ERROR_INCONSISTENT, ERROR_UNKNOWN | Protection errors |
| ALL_AT_BOOT | Protect everything at boot |
| RW_AT_BOOT, RW_NOW | RW protection |
| ROLLBACK_AT_BOOT, ROLLBACK_NOW | Rollback region protection |

Only writable flags can be changed. Apply protection lists the changes and
asks first. With hardware WP on, RO_AT_BOOT usually cannot be cleared.

Image hash: SHA-256 of RO, RW (active) or the update slot, computed by the EC.

Dump flash to file: offset and size (default: whole flash), chunked with
progress and Cancel. Some ECs restrict readable regions.

No write or erase. See [SAFETY.md](SAFETY.md).

### POST Codes (Port 80)

`port80`. Risk: none. PORT80_READ (GET_INFO, READ_BUFFER), PORT80_LAST_BOOT.

Summary: writes since EC boot, last code. History: oldest first, with
`(RESET)` and `(S3 to S0)` markers. Meanings: coreboot `post_codes.h`.

### Panic / Crash Info

`panic`. Risk: none. GET_PANIC_INFO.

Saved crash data: architecture (Cortex-M, NDS32, RISC-V), structure
version, flags, size, magic, raw words (PC, LR, SP, fault status). Empty:
no crash since the EC last lost power. PC lookup: `addr2line -e ec.RW.elf`.

### Reboot & Hibernate

`reboot`. Risk: high. REBOOT_EC.

Options: Defer until the OS shuts down (at AP shutdown). Switch RW slot
(A/B) on reboot.

| Action | Effect |
|---|---|
| CANCEL | Cancel a deferred reboot |
| JUMP_RO | Jump to RO without reset (usually refused after boot) |
| JUMP_RW | Jump to active RW without reset |
| COLD | Cold EC reboot. Most Chromebooks reset immediately. |
| DISABLE_JUMP | Refuse jumps until reboot |
| HIBERNATE | Machine off; wake with power button or AC |
| HIBERNATE_CLEAR_AP_OFF | Hibernate and clear AP_OFF |
| COLD_AP_OFF | Cold reboot, machine stays off |

Destructive actions ask first. After an EC reboot: Menu > Reconnect.

### Board Info (CBI)

`cbi`. Risk: high. GET_CROS_BOARD_INFO, SET_CROS_BOARD_INFO.

| Tag | Name | Type |
|---|---|---|
| 0 | BOARD_VERSION | int |
| 1 | OEM_ID | int |
| 2 | SKU_ID | int |
| 3 | DRAM_PART_NUM | string |
| 4 | OEM_NAME | string |
| 5 | MODEL_ID | int |
| 6 | FW_CONFIG | int, bit field of fitted options |
| 7 | PCB_SUPPLIER | int |
| 8 | SSFC | int, second-source factory cache |
| 9 | REWORK_ID | int |

Write a field: tag, value, Write (asks first). Integers little-endian, 1-4
bytes. Usually refused with hardware WP on. Persistent.

## Hardware

### GPIOs

`gpio`. Risk: high. GPIO_GET v1 (COUNT, GET_INFO, GET_VALUE_BY_NAME),
GPIO_SET.

Table: index, name (`AC_PRESENT`, `LID_OPEN`, `EN_PP5000`,
`PCH_SLP_S0_L`, ...), level, raw flags. Get / set by name: Read, Set high,
Set low (asks first). GPIO_SET is refused on locked systems.

### I2C Passthrough

`i2c`. Risk: high. I2C_PASSTHRU, I2C_PASSTHRU_PROTECT.

Transfer: port, 7-bit address, bytes to write (hex), bytes to read.
Write then read with repeated start. Writes ask first.

Example: fuel gauge `0x0B`, register `0x0D` (relative state of charge):
write `0d`, read 2. Result `42 00` = 66 %.

| Tool | Effect |
|---|---|
| Scan bus | 1-byte read at 0x08-0x77, lists responders |
| Is port protected? | I2C_PASSTHRU_PROTECT status |

Read-only mode: at most 2 bytes written, then a read.

### Host Events

`hostevents`. Risk: medium. memmap host events, HOST_EVENT (v0 GET, SET,
CLEAR per mask), legacy HOST_EVENT_GET_B/SMI/SCI/WAKE.

Events: LID_CLOSED, LID_OPEN, POWER_BUTTON, AC_CONNECTED, AC_DISCONNECTED,
BATTERY_LOW, BATTERY_CRITICAL, BATTERY, THERMAL_THRESHOLD, DEVICE, THERMAL,
USB_CHARGER, KEY_PRESSED, INTERFACE_READY, KEYBOARD_RECOVERY,
THERMAL_SHUTDOWN, BATTERY_SHUTDOWN, THROTTLE_START, THROTTLE_STOP,
HANG_DETECT, HANG_REBOOT, PD_MCU, BATTERY_STATUS, PANIC, KEYBOARD_FASTBOOT,
RTC, MKBP, USB_MUX, MODE_CHANGE, KEYBOARD_RECOVERY_HW_REINIT, WOV, INVALID.
A dot marks a set bit.

| Column | Meaning |
|---|---|
| MAIN | Pending for the OS |
| B | Copy for firmware |
| SCI_MASK | Raise an ACPI SCI |
| SMI_MASK | Raise an SMI |
| ALWAYS_REPORT_MASK | Always reported |
| ACTIVE_WAKE_MASK | Wake from S0ix, S3, S5 |
| LAZY_WAKE_MASK_S0IX, _S3, _S5 | Wake masks per sleep state |

Edit: mask, event, Set bit or Clear bit (asks first). Clear all pending
(MAIN), Clear B. Example: clear LID_OPEN in the wake masks to stop wake on
lid open. Masks are reprogrammed on boot and suspend.

### Real-Time Clock

`rtc`. Risk: low. RTC_GET_VALUE, RTC_SET_VALUE, RTC_GET_ALARM,
RTC_SET_ALARM.

- Clock: EC time (UTC and local), offset from the system clock. Set EC
  clock to system time.
- Wake alarm: seconds from now, Set alarm, Clear alarm. Remaining time shown.

Mostly ARM boards; usually unsupported on x86.

## Advanced

### Raw Host Command

`raw`. Risk: unrestricted. Any command.

![](images/raw.png)

Request:

| Field | Format |
|---|---|
| Preset | Built-in requests (GET_VERSION, HELLO, GET_PROTOCOL_INFO, GET_FEATURES, CHARGE_STATE, fan target, keyboard backlight, memmap read, PD power info, uptime) and saved ones ("(saved)" suffix). Save as preset stores the current request. |
| Command | `GET_VERSION`, `ec_cmd_get_version`, `0x02`, `2`. Autocomplete. The line below shows the code and read-only status. |
| Version | 0-31. Supported versions? queries the EC. |
| Payload | `01 02 ff`, `0102ff`, `0x01,0x02`, or `struct <HB 300 4` (Python struct format). |
| Response size | Maximum bytes; the kernel clamps to the EC maximum. |

Send asks first for commands outside the read-only list.

Response: result, length, round-trip time, hex dump. Decode as: struct
format, e.g. `<IHH`.

Layouts: kernel `include/linux/platform_data/cros_ec_commands.h`, EC repo
`include/ec_commands.h`. Pitfalls: [PROTOCOL.md](PROTOCOL.md).

### Memory Map

`memmap`. Risk: none. memmap (READ_MEMMAP fallback).

Hex dump of 255 bytes and decoded fields:

| Offset | Content |
|---|---|
| 0x00, 0x18 | Temperature sensors |
| 0x10 | Fans |
| 0x20-0x27 | `EC` identifier, layout versions |
| 0x30 | Switches |
| 0x34 | Host events |
| 0x40-0x7F | Battery |
| 0x80 | Ambient light |
| 0x90-0xAF | Accelerometer and gyro data |

x86 (LPC, eSPI) only.

### Supported Commands

`commands`. Risk: none. GET_CMD_VERSIONS for every known command.

Probe all commands: code, name, supported versions, read-only status for
about 180 commands. Only supported: filter. Double-click: open in Raw Host
Command.

### Command Log

`log`. Risk: none. Ctrl+L.

![](images/log.png)

Last 2000 transactions: number, time, command, version, request and response
size, result, ms. Selected row: full hex. Errors only: filter. Clear.
Export: text file. Memory map reads: READ_MEMMAP, kind "memmap".

### ectool Passthrough

`ectool`. Risk: unrestricted.

Runs `ectool` with the given arguments, 30 s timeout. Shows exit status,
stdout, stderr. help runs `ectool help`. "Pass --name for the selected
device" adds `--name=cros_pd` etc. ectool path field if not on `PATH`. Asks
before running in read-only mode.

### Kernel Interfaces

`kernel`. Risk: none.

| Path | Content |
|---|---|
| `/sys/class/chromeos/cros_ec/` | version, flashinfo, kb_wake_angle, lightbar |
| `/sys/kernel/debug/cros_ec/` | console_log, panicinfo, uptime, pdinfo (root, debugfs) |
| `/sys/class/power_supply/` | battery, charger |
| `hwmon` | cros_ec temperatures and fans (newer kernels) |
| `leds`, `iio` | LEDs, sensors |

Rescan reloads. Independent of `/dev/cros_ec` permissions.
