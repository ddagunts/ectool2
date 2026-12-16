# Command line

```
ectool2 [-h] [--version] [-d DEVICE] [--demo] [--read-only | --read-write]
        [--panel ID] [--config PATH] [--reset-config] [--hide IDS] [--show IDS]
        [--list-panels] [--probe] [--dump]
```

Also `python3 -m ectool2` and `./dist/ectool2.pyz`. Man page: `man ectool2`.

## Options

| Option | Meaning |
|---|---|
| `-h`, `--help` | Help. |
| `--version` | Version. |
| `-d DEVICE`, `--device DEVICE` | Device node, e.g. `/dev/cros_ec`, `/dev/cros_pd`. Default: Preferences > Default device, else auto-detect. |
| `--demo` | Simulated EC. |
| `--read-only` | Block state changes for this session. Not saved. |
| `--read-write` | Allow state changes for this session despite a saved read-only setting. |
| `--panel ID` | Startup panel. |
| `--config PATH` | Settings file. |
| `--reset-config` | Restore and save defaults. |
| `--hide IDS` | Comma-separated panel ids to hide. Saved. Unknown ids: warning. |
| `--show IDS` | Comma-separated panel ids to show. Saved. |
| `--list-panels` | Print `id category title [hidden]` and exit. |
| `--probe` | Print panel support (`yes`, `no`, `?`) and exit. |
| `--dump` | Print a JSON report and exit. |

`--reset-config`, `--hide` and `--show` exit after saving. They combine with
each other and with `--list-panels`, `--probe` and `--dump`.

`--probe` and `--dump` always run read-only and need no display. They and
`--list-panels` need PyGObject installed.

## Exit status

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | GTK or PyGObject missing; panel list not loadable |
| 2 | EC device could not be opened (`--probe`, `--dump`) |

## Examples

```bash
ectool2
ectool2 --demo
ectool2 --panel battery --read-only
ectool2 -d /dev/cros_pd

sudo ectool2 --probe
#   EC at /dev/cros_ec
#     overview    Overview                  ?
#     info        Version & Identity        yes
#     battery     Battery                   yes
#     lightbar    Lightbar                  no

sudo ectool2 --dump > ec-report.json
jq '.battery | {design_capacity_mah, last_full_mah, cycle_count}' ec-report.json
jq -r '.version.rw' ec-report.json
jq '.temperatures[] | {index, celsius: (.kelvin - 273.15)}' ec-report.json
diff <(jq -S . laptop1.json) <(jq -S . laptop2.json)

ectool2 --hide lightbar,gpio,i2c,cbi,raw,ectool && ectool2
ectool2 --config /tmp/ectool2-test.json --demo
```

## The `--dump` report

JSON object, one key per section. A failed section holds an error string,
e.g. `"<EcResultError: GET_CHIP_INFO: INVALID_COMMAND ...>"`. Bytes as hex.

| Key | Contents |
|---|---|
| `protocol` | `versions`, `max_request`, `max_response`, `in_progress_supported` |
| `version` | `ro`, `rw`, `image` (`RO` or `RW`) |
| `build_info` | build string |
| `chip` | `vendor`, `name`, `revision` |
| `board_version`, `sku_id` | integers |
| `features` | feature flag names |
| `uptime` | `uptime_ms`, `ap_resets`, `reset_flags`, `reset_flag_names`, `ap_reset_log` |
| `memmap_id` | memory map presence and layout versions |
| `battery` | `voltage_mv`, `rate_ma`, `remaining_mah`, `last_full_mah`, `design_capacity_mah`, `design_voltage_mv`, `cycle_count`, `manufacturer`, `model`, `serial`, `type`, `present`, `ac`, `charging`, `discharging`, `critical`, `flag_names`, ... |
| `battery_dynamic` | `voltage_mv`, `current_ma`, `remaining_mah`, `full_mah`, `desired_voltage_mv`, `desired_current_ma` |
| `charge_state` | `ac`, `chg_voltage_mv`, `chg_current_ma`, `chg_input_current_ma`, `soc_pct` |
| `charge_control` | `mode_name`, `sustain_lower`, `sustain_upper`, ... |
| `temperatures` | list of `{index, raw, kelvin, status}` |
| `fans` | list of `{index, rpm, stalled}` |
| `fan_target_rpm` | integer |
| `kb_backlight` | `percent`, `enabled` |
| `rgbkbd` | `type`, `name`, `zones`, `leds`; `null` without an RGB keyboard |
| `switches` | `lid_open`, `power_button`, `wp_disabled`, `recovery`, `names` |
| `lid_angle` | degrees or `null` |
| `pd_ports` | integer |
| `flash_info` | `flash_size`, `write_ideal_size`, `banks`, ... |
| `flash_protect` | `flags`, `valid`, `writable` |
| `host_events` | pending event names |
| `hibernation` | `time_g3_s`, `time_remaining_s`, `hibernate_delay_s` |
| `rtc` | seconds since 1970 |
| `_device`, `_ectool2_version` | source |

Fields are the return values of the matching `ChromeEC` methods
([API.md](API.md)). Thresholds, PD port details and console are not in the
report; use the API.

## Python one-liner

```bash
python3 -c 'from ectool2.ec import ChromeEC; from ectool2.transport import CrosEcDevice
ec = ChromeEC(CrosEcDevice("/dev/cros_ec"))
print(ec.battery_memmap()["remaining_mah"], "mAh")'
```
