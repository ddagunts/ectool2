# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/);
versions follow [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-16

### Added

* RGB Keyboard panel (`rgbkbd`) for Chromebooks with RGB keyboards
  (EC_CMD_RGBKBD, EC_CMD_RGBKBD_SET_COLOR): detected keyboard type, whole
  keyboard colour with White/Rainbow/Off presets, per-zone colours for
  4-zone keyboards (40, 12 or 4 LEDs) and per-key keyboards, single key or
  LED colour and scale, EC demos, brightness. Layout override when the EC
  does not report its type.
* API: `rgbkbd_config`, `rgbkbd_set_color`, `rgbkbd_set_keys`,
  `rgbkbd_set_zones`, `rgbkbd_clear`, `rgbkbd_demo`, `rgbkbd_set_scale`.
  `--dump` has an `rgbkbd` key. Demo mode simulates a 4-zone, 40-LED
  keyboard.

## [1.0.0] - 2026-12-03

First release.

### Added

* GTK 3 GUI with 31 panels in 8 categories: Overview, Version & Identity,
  Uptime & Resets, EC Feature Flags, Battery, Charging & Limits, Power &
  Switches, USB-C / Power Delivery, Temperatures, Fans, Keyboard Backlight &
  PWM, LEDs, Lightbar, Motion Sensors & Lid, ADC Channels, EC Console Log,
  Flash & Write Protect, POST Codes, Panic / Crash Info, Reboot & Hibernate,
  Board Info (CBI), GPIOs, I2C Passthrough, Host Events, Real-Time Clock,
  Raw Host Command, Memory Map, Supported Commands, Command Log, ectool
  Passthrough, Kernel Interfaces.
* Feature hiding: Manage features dialog with presets (Show all, Essentials
  only, Hide risky features), right-click hide, automatic hiding of panels
  the EC does not support, `--hide`, `--show`, `--list-panels`. Search
  still finds hidden panels.
* Safety: read-only mode (`@writes` methods, raw command allow-list),
  confirmation dialogs, sidebar warning icons, writable-flag checks; no flash
  writes.
* Live graphs (battery power, temperatures, fan speed) with hover readouts, light
  and dark palettes.
* Battery sustainer (charge limit) with presets, CHARGE_CONTROL v2 or newer.
* Raw host command console with name autocomplete, struct payloads and
  decoding, built-in and user presets.
* Demo mode with a byte-level simulated EC.
* Headless `--probe` and `--dump` (JSON report).
* Python API (`ectool2.ec.ChromeEC`).
* Single-file build (`make pyz`), installer, udev rule, desktop entry, man page.
* Documentation: README, 18 documents in `docs/`, man page, in-app help for
  every panel.
* Tests: API, transport and config unit tests, C struct-size verification against
  `cros_ec_commands.h`, headless GUI smoke test.

### Known limitations

* Tested against the simulator and struct-verified against the kernel header,
  not yet on a wide range of real boards.
* No EC flash writing (by design).
* Board-specific commands (e.g. Framework's) only through Raw or ectool Passthrough.
