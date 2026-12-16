# ectool2

GTK 3 front end for the ChromeOS Embedded Controller on Linux. Talks to
`/dev/cros_ec` directly; `ectool` is not required.

![Overview](docs/images/overview.png)

## Features

- 32 panels in 8 groups: battery, charging and charge limit, USB-C/PD,
  temperatures and thresholds, fans, keyboard backlight, RGB keyboard
  (whole keyboard, lighting zones, single keys), LEDs, lightbar,
  motion sensors and lid angle, ADC, EC console, flash and write protect,
  POST codes, panic data, reboot and hibernate, CBI, GPIOs, I2C, host events,
  RTC. See [docs/FEATURES.md](docs/FEATURES.md).
- Raw host command panel for any command, with hex or struct payloads and
  response decoding. Supported Commands panel lists what the EC implements.
- Hiding: per panel, by preset, or automatically for unsupported commands.
  See [docs/HIDING_FEATURES.md](docs/HIDING_FEATURES.md).
- Read-only mode and confirmation for state changes. See
  [docs/SAFETY.md](docs/SAFETY.md).
- Live graphs for battery power, temperatures and fan speed.
- Demo mode (`--demo`) with a simulated EC.
- `--probe` and `--dump` for use without a display.
- Single-file build: `dist/ectool2.pyz`.

## Requirements

- Linux with the `cros_ec` drivers (`/dev/cros_ec` present). Not usable
  inside the ChromeOS Linux container.
- Python 3.9 or newer, PyGObject, GTK 3.
- Read and write access to `/dev/cros_ec`.

## Install

```bash
sudo apt install python3 python3-gi gir1.2-gtk-3.0      # Fedora, Arch: docs/INSTALL.md
sudo cp contrib/99-cros-ec.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

Run from the source tree:

```bash
python3 -m ectool2
python3 -m ectool2 --demo
```

Or build and install:

```bash
make pyz
sudo make install
```

## Screenshots

| Battery | Temperatures | USB-C / PD |
|---|---|---|
| ![](docs/images/battery.png) | ![](docs/images/thermal.png) | ![](docs/images/usbpd.png) |
| Charging & Limits | Manage features | Raw Host Command |
| ![](docs/images/charging.png) | ![](docs/images/manage-features.png) | ![](docs/images/raw.png) |

## Documentation

[docs/INDEX.md](docs/INDEX.md) lists everything. Main entries:

| Topic | Document |
|---|---|
| Installation, permissions | [INSTALL.md](docs/INSTALL.md) |
| First steps | [QUICKSTART.md](docs/QUICKSTART.md) |
| Interface | [USER_GUIDE.md](docs/USER_GUIDE.md) |
| Panel reference | [FEATURES.md](docs/FEATURES.md) |
| Hiding panels | [HIDING_FEATURES.md](docs/HIDING_FEATURES.md) |
| Risks and recovery | [SAFETY.md](docs/SAFETY.md) |
| Settings file | [CONFIGURATION.md](docs/CONFIGURATION.md) |
| Command line | [CLI.md](docs/CLI.md), `man ectool2` |
| ectool equivalents | [ECTOOL_MAPPING.md](docs/ECTOOL_MAPPING.md) |
| Problems | [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md), [FAQ.md](docs/FAQ.md) |
| Python API | [API.md](docs/API.md) |
| Internals | [ARCHITECTURE.md](docs/ARCHITECTURE.md), [PROTOCOL.md](docs/PROTOCOL.md), [EXTENDING.md](docs/EXTENDING.md), [TESTING.md](docs/TESTING.md) |
| Terms | [GLOSSARY.md](docs/GLOSSARY.md) |

Each panel also has a help popover (F1).

## Scope

No EC flash write or erase; use `flashrom -p ec` or `ectool`. Fingerprint
MCU and board-specific commands are available through the Raw panel only.

Struct layouts are checked against the kernel's `cros_ec_commands.h` by
`tests/test_struct_sizes.py`.

## License

BSD 3-Clause. See [LICENSE](LICENSE). Not affiliated with Google.
Chromebook and ChromeOS are trademarks of Google LLC.
