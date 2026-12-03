# Quick start

Assumes [INSTALL.md](INSTALL.md) is done. Demo mode needs no installation
beyond GTK.

## Launch

```bash
ectool2                     # installed
python3 -m ectool2          # source tree
python3 -m ectool2 --demo   # simulated EC
```

Window subtitle: device and running EC firmware version.

"Not connected" page: the reason and a fix are shown, usually permissions.
See [INSTALL.md, Permissions](INSTALL.md#permissions).

## Main panels

![Overview](images/overview.png)

| Panel | Shows |
|---|---|
| Overview | Battery, power draw, hottest sensor, fan, lid angle, keyboard backlight, AC, EC uptime, firmware. |
| Battery | Charge, health (last full / design), cycle count, power graph. |
| Temperatures | All sensors, thresholds, graph. |
| Charging & Limits | Charger state, charge mode, charge limit. |
| USB-C / Power Delivery | Ports, negotiated power, charger PDOs. |

Auto-refresh: every 2 s, visible panel only. Pause button: Ctrl+P.
Refresh button: Ctrl+R.

## Hide panels

Ctrl+H opens Manage features. Untick panels, or use Essentials only.
Unsupported panels are already hidden. Right-click a sidebar entry for a
quick Hide. Search (Ctrl+F) still finds hidden panels.
Details: [HIDING_FEATURES.md](HIDING_FEATURES.md).

## Example change: charge limit

1. Charging & Limits > Charge limit.
2. Balanced 75-80 %.
3. Sustainer row shows `75-80 %`.
4. Undo: Off (charge to 100 %).

Needs CHARGE_CONTROL v2 or newer; otherwise the section reports it as
unsupported.

## Safety

- Read-only mode: Preferences (Ctrl+,). Blocks all state changes. Header
  shows READ-ONLY.
- Red buttons ask for confirmation first.
- [SAFETY.md](SAFETY.md) before battery cutoff, EC reboot, flash protection
  or CBI writes.

## Help

- F1: help for the current panel.
- [FEATURES.md](FEATURES.md): full panel reference.
- Menu > Save EC report: JSON snapshot for bug reports.
