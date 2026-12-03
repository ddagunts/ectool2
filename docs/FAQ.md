# FAQ

- [Relation to ectool](#relation-to-ectool)
- [Supported machines](#supported-machines)
- [ChromeOS](#chromeos)
- [Limiting charge to 80 %](#limiting-charge-to-80-)
- [Making the charge limit permanent](#making-the-charge-limit-permanent)
- [Battery health](#battery-health)
- [Time to full](#time-to-full)
- [Quieter fan](#quieter-fan)
- [Cooler operation](#cooler-operation)
- [Flash writing](#flash-writing)
- [Hidden panels](#hidden-panels)
- [Commands without a panel](#commands-without-a-panel)
- [Scripting](#scripting)
- [Network access](#network-access)
- [Toolkit choice](#toolkit-choice)

## Relation to ectool

Covers monitoring, charge limits, fans, thermals, USB-C, LEDs, console and
diagnostics. Flash writing, fingerprint MCU work and rare sub-commands stay
with ectool; the ectool Passthrough panel runs it. ectool is not required
otherwise. Mapping: [ECTOOL_MAPPING.md](ECTOOL_MAPPING.md).

## Supported machines

Any Linux system with `/dev/cros_ec`:

- Chromebooks and Chromeboxes on a regular distribution (commonly with
  MrChromebox UEFI firmware), x86 and ARM.
- Machines with Chrome EC-derived firmware, e.g. Framework laptops.
  Board-specific commands through Raw only.

Coverage per board: Supported Commands panel.

## ChromeOS

Not inside the Linux container (Crostini): no EC access. ChromeOS has its
own `ectool` in developer mode.

## Limiting charge to 80 %

Charging & Limits > Charge limit > Balanced 75-80 %, or custom values and
Apply. Needs CHARGE_CONTROL v2 or newer. Older firmware: unsupported, no
alternative without new EC firmware. Framework laptops use a board-specific
command (Raw, or their ectool).

## Making the charge limit permanent

Most EC firmware drops it on EC reboot (firmware update, battery disconnect,
sometimes hibernate). Re-apply at boot with a systemd unit:

```ini
# /etc/systemd/system/ec-charge-limit.service
[Unit]
Description=EC battery sustainer 75-80 %
After=multi-user.target

[Service]
Type=oneshot
Environment=PYTHONPATH=/opt/ectool2
ExecStart=/usr/bin/python3 -c "from ectool2.ec import ChromeEC; from ectool2.transport import CrosEcDevice; ChromeEC(CrosEcDevice('/dev/cros_ec')).charge_control_set(0, 75, 80)"

[Install]
WantedBy=multi-user.target
```

Copy the `ectool2/` package to `/opt/ectool2/`, then
`sudo systemctl enable --now ec-charge-limit`. Boards that drop it on resume
need a matching unit for `sleep.target`.

## Battery health

Last full charge capacity / design capacity.

## Time to full

Computed from the instantaneous current, which changes near full charge
(constant voltage phase) and with system load. Rough estimate only.

## Quieter fan

1. Fans on Automatic; raise "fan off" for the CPU sensor a few degrees in
   Temperatures. Lost on EC reboot.
2. Fixed low duty in Fans. Throttling and shutdown at high and halt still
   apply.

Do not leave the fan at 0 under sustained load.

## Cooler operation

Lower "fan off" and "fan max" in Temperatures for an earlier, stronger fan
response. Raising "high" (PROCHOT) trades component temperature for speed;
not recommended.

## Flash writing

Not implemented. A bad EC flash write can leave the machine unable to power
on or charge; `flashrom -p ec` and `ectool` handle board-specific sequencing.
Available: flash info, protection status, hashes, dumps.

## Hidden panels

Hidden by choice, or unsupported by the EC (Lightbar on non-Pixel models,
Motion on clamshells, RTC on most x86 boards). See
[HIDING_FEATURES.md](HIDING_FEATURES.md#hidden-versus-unsupported).

## Commands without a panel

1. Supported Commands > find the command > double-click.
2. Request and response layout from `cros_ec_commands.h`.
3. Payload as hex or `struct <fmt values...>`; Send; Decode as with a struct
   format. Save as preset.

Or ectool Passthrough.

## Scripting

- `ectool2 --dump`: JSON report.
- `ectool2 --probe`: support list.
- Python API: `from ectool2.ec import ChromeEC`. See [API.md](API.md).

## Network access

None. Files written: the settings file and files saved explicitly (reports,
dumps, logs).

## Toolkit choice

GTK 3 and PyGObject are packaged by every major distribution, including
older and lightweight ones, and need no compiler. No pip dependencies.
