# Safety

Reading is harmless. Some controls change EC state; a few can power off the
machine, cause overheating, stop charging or make persistent changes.

No warranty (see LICENSE). The EC still enforces thermal shutdown and refuses
many writes on locked production machines.

## Protections

1. Read-only mode (Preferences, `--read-only`). Blocks state changes before
   sending.
2. Confirmation dialogs on risky actions, with the consequence stated.
   Preference: Confirm risky actions (on by default).
3. Sidebar warning icon on panels with risky controls. Hide risky features
   preset in Manage features.
4. Flash protection: only flags the EC reports as writable are offered.
5. No flash write or erase. Flash dump is read only.
6. Input checks before sending (ranges, lower <= upper, I2C address range).
7. Command Log (Ctrl+L): every command with bytes and result.

## Read-only mode

- `ChromeEC` methods marked `@writes` raise `ReadOnlyError` without sending.
  `test_every_writes_method_is_marked` checks the set of marked methods.
- Combined get/set methods (hibernation delay, keyboard wake angle,
  tablet-mode angle, motion sensor parameters, USB-PD control) refuse only
  when a new value is given.
- Raw Host Command: only commands in `READ_ONLY_COMMANDS` (`ectool2/ec.py`),
  about 75 version, info and getter commands.
- I2C: at most 2 bytes written, then a read.
- ectool Passthrough: not covered; asks before running while read-only mode
  is on.
- Kernel Interfaces: reads files only.

## Risk table

| Action | Panel | Effect | Undo |
|---|---|---|---|
| Battery cutoff | Charging | Battery disconnected now or at next shutdown. No power-on until AC is connected. | Connect AC. |
| Charge mode Discharge | Charging | Runs from battery on AC. | Normal, or replug AC. |
| Charge mode Idle | Charging | No charging on AC. | Normal, replug AC, EC reboot. |
| Charge limit | Charging | Charging stops at Upper %. | Off (charge to 100 %). |
| Charge current limit | Charging | Slow or no charging. | Remove limit, replug AC, EC reboot. |
| Charger parameters | Charging | Wrong values can stop charging or stress the battery. | EC reboot. |
| Fan stopped or low duty | Fans | Heat, throttling, shutdown at halt threshold. | Automatic, EC reboot. |
| Thermal thresholds | Temperatures | Higher: hotter components, possible damage. Lower: throttling, shutdowns. | Reload shows current values; EC reboot restores defaults. |
| EC reboot (COLD etc.) | Reboot | Most Chromebooks reset immediately. Unsaved work lost. | None. |
| Hibernate | Reboot | Machine off. | Power button or AC. |
| JUMP_RO, JUMP_RW, DISABLE_JUMP | Reboot | Usually refused after boot. | EC reboot. |
| Flash protect RO_AT_BOOT | Flash | Persistent. Cannot be cleared while hardware WP is asserted. | Disable hardware WP, clear the flag. |
| Flash protect ALL_NOW | Flash | Whole flash protected until reboot. | EC reboot. |
| CBI write | CBI | Wrong board, SKU or FW_CONFIG: missing hardware, boot problems. Persistent. | Write the old value. Save it first. |
| GPIO set | GPIOs | Can cut power rails. Usually refused when locked. | EC reboot. |
| I2C write | I2C | Can reconfigure chargers, TCPCs, sensors, fuel gauge. Gauge changes can be permanent. | Device-dependent. |
| I2C scan | I2C | A read can have side effects on some devices. | Usually none needed. |
| Host event masks | Host Events | Lid, power or AC events lost, or unwanted wakes. | Reboot or suspend/resume. |
| USB-PD role, mux, swap | USB-C | Device or display disconnects, charging may stop. | Replug the cable. |
| Charge port "Don't charge" | USB-C | No charging. | Automatic, replug, EC reboot. |
| Wireless off | Power & Switches | Radios lose power. | Enable again, EC reboot. |
| Display backlight off | Power & Switches | Screen off. | On button (left of Off); suspend/resume; EC reboot. |
| Force lid open | Power & Switches | No suspend on lid close. | Disable. |
| Hibernation delay | Power & Switches | Long delay drains the battery while off. | Set again. |
| USB-A charge mode | Power & Switches | Port without power. | Set again, EC reboot. |
| Backlight, PWM, LEDs, lightbar | Lighting | Cosmetic. Generic PWM channels are board-specific. | LEDs: Auto. PWM: EC reboot. |
| Motion settings, calibration | Motion | Wrong tablet-mode switching; skewed sensors. | Set again, EC reboot. |
| RTC set, alarm | RTC | Wrong time where the EC is the RTC; unexpected wakes. | Set to system time; Clear alarm. |
| Raw host command | Raw | Anything. No checks except read-only mode. | Depends. |
| ectool passthrough | ectool | Anything ectool can do, including flash writes. Not covered by read-only mode. | Depends. |

## Not implemented

- EC flash write, erase, firmware update. Use `flashrom -p ec` or ectool.
- CCD and GSC (Cr50, Ti50) settings.
- Smart battery seal and unseal.

## Before changing settings

1. Menu > Save EC report.
2. Note thermal thresholds and CBI values.
3. Keep a charger nearby.
4. An EC reboot (Refresh+Power on Chromebooks) resets most temporary changes.

## Permissions

Access to `/dev/cros_ec` allows everything in the risk table without
ectool2's checks. The shipped udev rule grants access to the local seat user
only (`uaccess`). Do not use `MODE="0666"`. See
[INSTALL.md](INSTALL.md#permissions).
