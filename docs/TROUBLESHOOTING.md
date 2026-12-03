# Troubleshooting

- [Startup](#startup)
- [Connection errors](#connection-errors)
- [EC result codes](#ec-result-codes)
- [Panels](#panels)
- [Bug reports](#bug-reports)

## Startup

| Message | Cause | Fix |
|---|---|---|
| `ectool2 needs GTK 3 and PyGObject` | PyGObject or GTK typelibs missing | [INSTALL.md](INSTALL.md#dependencies) |
| `ValueError: Namespace Gtk not available` | GTK 3 typelib missing | `gir1.2-gtk-3.0` (Debian, Ubuntu), `gtk3` (Fedora, Arch) |
| `ModuleNotFoundError: gi` in a virtualenv | venv without system packages | `python3 -m venv --system-site-packages`, or system `python3` |
| `Gtk couldn't be initialized`, `cannot open display` | No reachable display: sudo on Wayland, SSH without X forwarding | udev rule instead of sudo; `ssh -X`; `--probe` and `--dump` without a display |
| Window too large, too small or off-screen | Saved geometry | `ectool2 --reset-config` |
| Status bar: `Could not read .../config.json ...; using defaults` | Invalid JSON in the settings file | Fix or delete the file |

Check GTK:

```bash
python3 -c "import gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk"
```

## Connection errors

Shown on the "Not connected" page with Retry, Choose device and Demo mode.

| Message | Cause | Fix |
|---|---|---|
| `/dev/cros_ec does not exist` | Driver not loaded or no Chrome EC | [INSTALL.md, EC driver](INSTALL.md#ec-driver); `sudo modprobe cros_ec_lpcs` (x86) |
| `Permission denied opening /dev/cros_ec` | Root-only device | udev rule ([INSTALL.md, Permissions](INSTALL.md#permissions)); log out and in for the group variant |
| `Inappropriate ioctl for device` (ENOTTY) | Not a cros_ec character device, or old kernel | Correct node; kernel with `CROS_EC_CHARDEV` |
| `Timer expired`, `Connection timed out` | EC busy, rebooting, or bus fault | Retry; check `dmesg`; reboot |
| `Protocol error` (EPROTO) | Malformed or failed EC response | Reported as EC result ERROR; retry; `dmesg` |
| `No such device` (ENODEV) | EC gone (EC reboot, driver unbind) | Menu > Reconnect |

ChromeOS Linux container (Crostini): no `/dev/cros_ec`. Not supported.

### udev rule not applied

```bash
udevadm info -q all -n /dev/cros_ec | grep -i -e tags -e devname
getfacl /dev/cros_ec                                       # user:<name>:rw- expected
loginctl show-session $XDG_SESSION_ID -p Seat -p Active
```

- `uaccess` applies to active local seat sessions only. SSH, `su`: group
  variant.
- File name must end in `.rules`, location `/etc/udev/rules.d/`.
- Reload: `sudo udevadm control --reload-rules && sudo udevadm trigger`, or
  reboot.
- Without systemd-logind (some Void, Alpine setups) `uaccess` has no effect.
  Group variant.

## EC result codes

| Result | Code | Meaning | Typical cause |
|---|---|---|---|
| SUCCESS | 0 | OK | |
| INVALID_COMMAND | 1 | Command not implemented | Old firmware, not built for the board. Shown as not supported. |
| ERROR | 2 | Generic failure | Device not responding, kernel protocol error |
| INVALID_PARAM | 3 | Parameter rejected | Out of range, unknown index, sustainer lower > upper |
| ACCESS_DENIED | 4 | Refused by policy | Locked system, WP on, CCD closed, protected I2C bus |
| INVALID_RESPONSE | 5 | Bad response from a sub-device | PD chip, battery |
| INVALID_VERSION | 6 | Version not supported | Raw commands with a wrong version |
| INVALID_CHECKSUM | 7 | Corrupt request | Bus noise |
| IN_PROGRESS | 8 | Accepted, running | Hash, flash operations |
| UNAVAILABLE | 9 | Temporarily unavailable | Battery not ready, sensor off, no console snapshot |
| TIMEOUT | 10 | EC-internal timeout | Slow bus device |
| OVERFLOW | 11 | Table or buffer overflow | Response too large |
| INVALID_HEADER | 12 | Bad request header | Transport |
| REQUEST_TRUNCATED | 13 | Request too short | Raw payload too short |
| RESPONSE_TOO_BIG | 14 | Response does not fit | Raw: increase Response size |
| BUS_ERROR | 15 | Bus communication error | I2C or SPI device failure |
| BUSY | 16 | Busy | Flash write in progress |
| INVALID_HEADER_VERSION | 17 | Unknown header version | |
| INVALID_HEADER_CRC | 18 | Header CRC mismatch | |
| INVALID_DATA_CRC | 19 | Data CRC mismatch | |
| DUP_UNAVAILABLE | 20 | Duplicate request not processed | |

## Panels

| Symptom | Cause | Fix |
|---|---|---|
| Panel missing from the sidebar | Hidden by choice or unsupported | Ctrl+F; Manage features shows which |
| Battery all zero (ARM) | No memory map; BATTERY_GET_* missing | Kernel Interfaces > `power_supply` |
| Temperatures all "not present" | No x86 memory map | Kernel Interfaces > `hwmon`; Supported Commands |
| Fans "not supported" | Fanless model or no PWM commands | Overview > Fan; Supported Commands (`PWM_SET_FAN_TARGET_RPM`) |
| Fan setting reverts | Board restores auto on suspend, AC change, thermal events | Re-apply or leave on Automatic |
| Charge limit not kept | CHARGE_CONTROL v1, or EC reboot | [FAQ](FAQ.md#making-the-charge-limit-permanent) |
| Keyboard backlight changes back | Desktop or `chromeos::kbd_backlight` also controls it | Desktop power settings |
| GPIO set, CBI write, I2C: ACCESS_DENIED | Production lock | Unlocked system: hardware WP off, developer firmware, CCD open |
| Flash protect change has no effect | Hardware WP asserted; some flags apply after reboot | Disable hardware WP; reboot |
| Console empty | Buffer drained (some kernels' debugfs `console_log`) | Trigger activity (AC replug), Read again |
| Raw: RESPONSE_TOO_BIG, truncated | Response size too small | Increase it; kernel caps at the EC maximum (Version & Identity > Protocol) |
| Raw: REQUEST_TRUNCATED, INVALID_PARAM | Wrong layout | `cros_ec_commands.h`; padding in `__ec_todo_unpacked` structs ([PROTOCOL.md](PROTOCOL.md#struct-packing)) |
| Slow | Low refresh interval, I2C or SPI attached EC | Longer interval, Pause; Command Log shows timing |
| "blocked: read-only mode" | Read-only mode on | Preferences, or `--read-write` |

## Bug reports

1. `ectool2 --version`, `uname -a`, distribution.
2. Menu > Save EC report, or `ectool2 --dump > report.json`. Serials can be
   removed.
3. Command Log (Ctrl+L) > Export, right after the problem.
4. `dmesg | grep -i cros`.
5. Screenshot of the error bar.
