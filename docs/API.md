# Python API

`ectool2.ec.ChromeEC`: the layer under the GUI. Usable from scripts, systemd
units, a Python shell.

```python
from ectool2.ec import ChromeEC
from ectool2.transport import CrosEcDevice, EcError, EcResultError

ec = ChromeEC(CrosEcDevice("/dev/cros_ec"))      # read_only=False by default

print(ec.get_version())        # {'ro': '...', 'rw': '...', 'image': 'RW'}
b = ec.battery_memmap()
print(f"{b['remaining_mah']}/{b['last_full_mah']} mAh, {b['cycle_count']} cycles")

for t in ec.temperatures():
    print(t["index"], t["kelvin"] - 273.15 if t["kelvin"] else t["status"])

ec.charge_control_set(0, 75, 80)                  # NORMAL mode, sustain 75-80 %
ec.fan_auto()                                     # back to automatic fan control
```

Run the same code against the simulator, without hardware:

```python
from ectool2.mock import MockEC
ec = ChromeEC(MockEC())
```

To use it without installing, put the source directory on `PYTHONPATH`
(the `ectool2.pyz` zipapp also works: `PYTHONPATH=dist/ectool2.pyz python3 ...`).
The API has no GTK dependency.

## Errors

| Exception (`ectool2.transport`) | When |
|---|---|
| `EcError` | Base class of all below |
| `EcTransportError` | The kernel couldn't deliver the command (open failure, timeout, ENOTTY...). `.errno` |
| `EcResultError` | The EC answered with a failure. `.result` (int), `.command`, `.version`; `.unsupported` is True for INVALID_COMMAND/INVALID_VERSION |
| `ReadOnlyError` | A state-changing call while `read_only=True` (nothing was sent) |

`is_unsupported(exc)` is True for "this EC doesn't do that".

```python
try:
    ec.charge_control_set(0, 75, 80)
except EcResultError as e:
    if e.unsupported:
        print("firmware too old for the battery sustainer")
    else:
        raise
```

## Plumbing

| Member | |
|---|---|
| `ChromeEC(transport, read_only=False)` | Queries GET_PROTOCOL_INFO to learn size limits. |
| `.read_only` | Toggle at any time. |
| `.max_request`, `.max_response` | Usable payload sizes (bytes). |
| `.log` | `TransactionLog`: `.snapshot()` list of `Transaction` (`when`, `command`, `version`, `request`, `response`, `result`, `error`, `elapsed_ms`, `kind`, `ok`); `.clear()`; `.serial`. |
| `.cmd(command, version=0, data=b"", insize=None)` | Send a host command, return the response bytes. No read-only check: use for reads. |
| `.raw(command, version=0, data=b"", insize=None)` | Like `cmd` but enforces the read-only allow-list. |
| `.memmap(offset, size)` | Read the memory map (ioctl, or READ_MEMMAP fallback). |
| `.cmd_versions(command)` | Bitmask of supported versions (cached). |
| `.supports(command, version=None)` | bool. |
| `.best_version(command, highest)` | Highest supported version <= `highest`. |
| `.report()` | Dict of the main readable state (what `--dump` prints). |

Helpers in `ectool2.ec`: `cstr(bytes)`, `unpack(fmt, data, offset=0)`
(zero-pads short data), `READ_ONLY_COMMANDS`, `writes` (decorator).

Name helpers in `ectool2.protocol`: `command_name(code)`,
`parse_command("GET_VERSION" | "0x02")`, `flag_names(value, table)`,
`host_event_names(mask)`, `reset_flag_names(flags)`, plus tables (see the
module).

## Methods

W = state-changing (blocked in read-only mode). Return values are
plain dicts/ints/lists; the docstrings in `ec.py` name the C structs.

### Identity

| Method | Returns |
|---|---|
| `hello()` | bool: communication sanity check |
| `protocol_info()` | `versions`, `max_request`, `max_response`, `in_progress_supported` |
| `get_version()` | `ro`, `rw`, `image` |
| `build_info()` | str |
| `chip_info()` | `vendor`, `name`, `revision` |
| `board_version()`, `sku_id()`, `keyboard_id()` | int |
| `features()` | 64-bit mask; `feature_list()` -> `[(bit, name, desc)]`; `has_feature(bit)` |
| `uptime_info()` | `uptime_ms`, `ap_resets`, `reset_flags`, `reset_flag_names`, `ap_reset_log` |
| `mkbp_info()`, `rwsig_status()`, `rollback_info()`, `memmap_id()` | |
| `supported_commands(progress=None)` | `[(code, name, version_mask)]` for every known command |

### Battery & charging

| Method | |
|---|---|
| `battery_memmap()` | memmap battery block (x86) |
| `battery_static(index=0)`, `battery_dynamic(index=0)` | BATTERY_GET_* (any bus) |
| `sb_read_word(reg)`, `sb_read_block(reg)` | Smart Battery registers |
| `charge_state()` | `ac`, `chg_voltage_mv`, `chg_current_ma`, `chg_input_current_ma`, `soc_pct` |
| `charge_state_get_param(p)` / W `charge_state_set_param(p, v)` | |
| `charge_control_get()` | `mode`, `mode_name`, `sustain_lower`, `sustain_upper`, `no_idle`, `version` |
| W `charge_control_set(mode, lower=-1, upper=-1, no_idle=False)` | mode 0 NORMAL, 1 IDLE, 2 DISCHARGE |
| W `charge_current_limit(ma)` | |
| W `external_power_limit(ma=65535, mv=65535)` | 0xFFFF = no limit |
| W `battery_cutoff(at_shutdown=False)` | ship mode |
| `power_info()` | |
| `hibernation_delay(seconds=0)` | 0 reads; > 0 sets (W) |

### Thermal & fans

| Method | |
|---|---|
| `temperatures()` | `[{index, raw, kelvin, status}]` |
| `temp_sensor_info(i)` | `name`, `type`, `type_name` |
| `thermal_get_threshold(i)` / W `thermal_set_threshold(i, cfg)` | cfg: `host` [warn, high, halt], `release` [3], `fan_off`, `fan_max` (Kelvin) |
| `fan_speeds()` | `[{index, rpm, stalled}]` |
| `fan_target_rpm()`, `fan_get_duty(i)`, `fan_is_auto(i)` | |
| W `fan_set_rpm(rpm, index=None)`, `fan_set_duty(pct, index=None)`, `fan_auto(index=None)` | `None` = all fans |

### Lighting

| Method | |
|---|---|
| `kb_backlight()` / W `kb_backlight_set(pct)` | |
| `pwm_get_duty(type, index=0)` / W `pwm_set_duty(type, index, duty)` | duty 0-65535 |
| `led_query(id)` -> `{color: max}` / W `led_set(id, {color: v})` / W `led_auto(id)` | ids/colours in `protocol.LED_IDS`/`LED_COLORS` |
| `lightbar_version/brightness/seq/demo/get_rgb` / W `lightbar_power/init/set_brightness/set_seq/set_demo/set_rgb` | |
| `rgbkbd_config()` -> `{type, name, zones, leds}` | zones: lists of key/LED ids, from `protocol.RGBKBD_ZONES` |
| W `rgbkbd_set_color(start_key, [(r, g, b), ...])`, W `rgbkbd_set_keys({key: (r, g, b)})` | split to fit the request size |
| W `rgbkbd_set_zones(type, {zone: (r, g, b)})`, W `rgbkbd_clear((r, g, b))` | |
| W `rgbkbd_demo(n)`, W `rgbkbd_set_scale(key, (r, g, b))` | demos in `protocol.RGBKBD_DEMOS` |

### Sensors

| Method | |
|---|---|
| `motion_dump()`, `motion_info(i)`, `motion_data(i)` | |
| `lid_angle()` | degrees or `None` |
| `kb_wake_angle(value=None)`, `tablet_mode_angle(lid_angle=None, hysteresis=None)`, `motion_param(subcmd, sensor, value=None)` | get, or set (W) when a value is given |
| W `motion_calibrate(i)` | |
| `als_memmap()`, `adc_read(ch)` | |

### USB-C / PD

| Method | |
|---|---|
| `pd_ports()`, `charge_port_count()` | |
| `pd_control(port)` | status: `state`, `connected`, `pd_capable`, `power_role`, `data_role`, `polarity`, `vconn`, `cc_state`, `dp_mode`, `cable_speed`, partner flags... |
| W `pd_set(port, role=0, mux=0, swap=0)` | role/mux/swap codes: `protocol.PD_ROLE_CTRL`, `PD_MUX_CTRL`, `PD_SWAP_CTRL` (index = code) |
| `pd_power_info(port)` | `role`, `type`, `dualrole`, `voltage_now_mv`, `voltage_max_mv`, `current_max_ma`, `current_lim_ma`, `max_power_uw` |
| `typec_status(port)` | `connected`, `tc_state`, `power_role`, `data_role`, `polarity`, `cc_state`, `dp_pin`, `mux_names`, `sop_revision`, `source_pdos`, `sink_pdos`, ... |
| `pd_mux_info(port)`, `pd_chip_info(port)` | |
| W `charge_port_override(port)` | -1 auto, -2 don't charge |

### Power, switches, events, RTC

| Method | |
|---|---|
| `switches()` | `lid_open`, `power_button`, `wp_disabled`, `recovery`, `names` |
| `wireless()` / W `wireless_set(now_flags, now_mask, suspend_flags=0, suspend_mask=0)` | bits: `protocol.WIRELESS_NAMES` |
| W `backlight_enable(on)`, `force_lid_open(on)`, `config_power_button(pulse)`, `usb_charge_mode(port, mode, inhibit_charge=False)` | |
| `host_events_memmap()`, `host_event_get(mask_type)` / W `host_event_set/clear(mask_type, value)` | mask types: `protocol.HOST_EVENT_MASK_TYPES` |
| `device_events(param=0, mask=0)` | |
| `rtc_get()`, `rtc_get_alarm()` / W `rtc_set(t)`, `rtc_set_alarm(seconds)` | |

### Firmware & hardware

| Method | |
|---|---|
| `console_read(max_chunks=256)` | str |
| `flash_info()`, `flash_region_info(r)`, `flash_spi_info()` | |
| `flash_protect()` / W `flash_protect_set(mask, flags)` | `flags`, `valid`, `writable` |
| `flash_read(offset, size, progress=None, cancel=None)` | bytes; `progress(done, total)`, `cancel()` -> bool |
| `vboot_hash(start_offset=None, wait=10.0)` | |
| `port80_last_boot()`, `port80_history()` | |
| `panic_info()` | |
| W `reboot_ec(cmd, flags=0)` | cmds: `protocol.REBOOT_CMDS` |
| `cbi_get(tag, reload=False)` / W `cbi_set(tag, data, flag=0)` | bytes |
| `gpio_count()`, `gpio_info(i)`, `gpio_get(name)` / W `gpio_set(name, value)` | |
| `i2c_xfer(port, addr7, write=b"", read_len=0)` | read-only mode allows <= 2 written bytes + read |
| `i2c_protect_status(port)` | |
| `vstore_info()`, `vstore_read(slot)` | |

## Recipes

Log battery power every 10 s to CSV

```python
import time, csv, sys
from ectool2.ec import ChromeEC
from ectool2.transport import CrosEcDevice
ec = ChromeEC(CrosEcDevice("/dev/cros_ec"), read_only=True)
w = csv.writer(sys.stdout)
while True:
    b = ec.battery_memmap()
    w.writerow([int(time.time()), b["remaining_mah"], b["voltage_mv"] * b["rate_ma"] / 1e6])
    time.sleep(10)
```

Alert when any sensor is above 85 °C

```python
hot = [t for t in ec.temperatures() if t["kelvin"] and t["kelvin"] - 273.15 > 85]
```

Dump the EC console to a file

```python
open("ec-console.txt", "w").write(ec.console_read())
```

Raw command with a struct

```python
import struct
from ectool2 import protocol as P
d = ec.raw(P.parse_command("GET_UPTIME_INFO"), 0, b"", 64)
uptime_ms = struct.unpack_from("<I", d, 0)[0]
```

## Custom transport

Subclass `Transport` and implement `_xfer(command, version, data, insize)
-> (result_code, response_bytes)` and optionally `_readmem(offset, size)`.
Logging, locking and error mapping come from the base class. See `MockEC`
for a complete example.
