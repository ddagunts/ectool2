# User guide

Panel contents: [FEATURES.md](FEATURES.md).

- [Window](#window)
- [Connection](#connection)
- [Sidebar](#sidebar)
- [Panels](#panels)
- [Refresh](#refresh)
- [Changes](#changes)
- [Read-only mode](#read-only-mode)
- [Graphs](#graphs)
- [Tables](#tables)
- [Menu](#menu)
- [Preferences](#preferences)
- [EC report](#ec-report)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Persistence of EC changes](#persistence-of-ec-changes)

## Window

```
+------------------------------------------------------------------+
| ectool2                                   [Refresh][Pause][Menu] |
| /dev/cros_ec (Main EC), EC board_v2.0... (RW)                    |
+-----------------+------------------------------------------------+
| [Search]        | Panel title                    [Refresh][Help] |
| SYSTEM          | Summary                                        |
|   Overview      | +- Section -------------------------------+    |
|   Version ...   | | key        value                       |    |
| POWER           | +----------------------------------------+    |
|   Battery       |                                                |
|   Charging  (!) |                                                |
| 3 hidden: ...   |                                                |
| Manage features |                                                |
+-----------------+------------------------------------------------+
| status message                                   spinner  N cmds |
+------------------------------------------------------------------+
```

| Area | Contents |
|---|---|
| Header bar | Title, device and EC version. Refresh, Pause, Menu buttons. READ-ONLY label in read-only mode. |
| Sidebar | Panels by category. |
| Panel area | Selected panel: title, summary, Refresh and Help buttons, sections. |
| Status bar | Last action or error. Spinner while commands run. Host command count. |

Panel errors appear in a bar at the top of the panel. Result codes:
[TROUBLESHOOTING.md](TROUBLESHOOTING.md#ec-result-codes).

## Connection

Device selection order:

1. `--device PATH` or `--demo`
2. Preferences > Default device
3. First existing `/dev/cros_*` node, `/dev/cros_ec` preferred

On failure the "Not connected" page shows the error and a fix, with buttons:

| Button | Action |
|---|---|
| Retry | Reopen the same device. |
| Choose device | Pick another node or demo mode. |
| Demo mode | Use the simulated EC. |

Menu > Switch device: change device at any time (e.g. `cros_pd`, `cros_fp`).
Most panels target the main EC; for other MCUs use Supported Commands and Raw
Host Command.

Menu > Reconnect: reopen the current device, e.g. after an EC reboot.

After connecting, each panel is probed with EC_CMD_GET_CMD_VERSIONS and a
memory map check. Unsupported panels are hidden by default.

## Sidebar

- Categories: System, Power, Thermal, Lighting, Sensors, Firmware, Hardware,
  Advanced. Headings can be turned off in Manage features.
- Warning icon: the panel contains controls that change important EC state.
  Viewing is always safe.
- Tooltip: panel summary.
- Right-click: Hide or Show, Manage features.
- Search (Ctrl+F): matches title, summary, category and id. Includes hidden
  panels. Enter opens the first match.
- Bottom note: hidden count, split into unsupported and by choice.

See [HIDING_FEATURES.md](HIDING_FEATURES.md).

## Panels

Built on first use and kept; graph history survives panel switches.

| Element | Meaning |
|---|---|
| Section | Group of readings or controls, optional description line. |
| Key / value rows | Values are selectable (Ctrl+C). |
| Help button | Panel help, also F1. |
| Refresh button | Re-read this panel. |
| Blue button | Main action of a section. |
| Red button | State change with consequences. Asks first unless confirmations are off. |
| n/a | Value not reported by the EC. |
| not supported | Command rejected as INVALID_COMMAND or INVALID_VERSION. |

## Refresh

- Auto-refresh: visible panel only, every Refresh interval (2000 ms default).
- No auto-refresh: Supported Commands, Flash, Console (unless Follow), Panic,
  CBI. Use the Refresh button.
- Pause button (Ctrl+P): stops all periodic EC traffic.
- Refresh (Ctrl+R, F5): re-read the visible panel.
- A tick is skipped while the previous refresh is still running.

EC calls run on a background thread.

## Changes

1. Button pressed.
2. Confirmation dialog for risky actions. Cancel aborts.
3. Command sent. Status bar on success, panel error bar on failure.
4. Panel re-read to show the EC's actual state.

Most changes are temporary. See
[Persistence of EC changes](#persistence-of-ec-changes).

## Read-only mode

Preferences > Read-only mode, or `--read-only` for one session.

- State-changing API methods refuse before sending.
- Raw Host Command: only commands on the read-only allow-list.
- I2C: at most 2 bytes written, then a read.
- Header shows READ-ONLY.
- Refused actions show "blocked: read-only mode".

`--probe` and `--dump` always run read-only.

## Graphs

Battery power, temperatures, fan speed.

- X axis: real time, newest on the right. History: Graph history preference
  (300 samples, about 10 minutes at 2 s).
- Hover: crosshair and values of all series.
- Legend above the plot for two or more series. Fixed colour per series.
- Data collected only while the panel is visible and auto-refresh runs.
- Light and dark palettes follow the GTK theme.

## Tables

- Click a header to sort.
- Select a row to load details (PD port, thermal sensor, ...).
- Type to search while focused.
- Supported Commands: double-click opens the command in Raw Host Command.

## Menu

| Item | Action |
|---|---|
| Manage features (Ctrl+H) | Hide and show panels. [HIDING_FEATURES.md](HIDING_FEATURES.md) |
| Preferences (Ctrl+,) | See below. |
| Switch device | Choose a `/dev/cros_*` node or demo mode. |
| Reconnect | Reopen the current device. |
| Save EC report | JSON snapshot. See below. |
| Documentation | Opens `docs/INDEX.md` or the installed copy. |
| Keyboard shortcuts | Shortcut list. |
| About ectool2 | Version, license. |
| Quit (Ctrl+Q) | Saves window size and last panel. |

## Preferences

| Setting | Default | Notes |
|---|---|---|
| Refresh interval (ms) | 2000 | 250-60000. |
| Read-only mode | off | |
| Confirm risky actions | on | Off skips confirmation dialogs. Read-only mode and EC-side protection still apply. |
| Temperature unit | Celsius | C, F, K. Applies to panels opened afterwards. |
| Start on | Last used | Panel at startup. |
| Graph history (samples) | 300 | Per series. |
| Default device | Auto-detect | Used without `--device`. |

Settings file keys: [CONFIGURATION.md](CONFIGURATION.md).

## EC report

Menu > Save EC report, or `ectool2 --dump`. JSON with protocol and firmware
versions, chip, build, board and SKU, feature flags, uptime and reset causes,
battery, charger state and charge limit, temperatures, fans, keyboard
backlight, switches, lid angle, PD port count, flash info and protection,
pending host events, hibernation timer, RTC. Failed sections hold the error
text. Key list: [CLI.md](CLI.md#the---dump-report).

Contains serial numbers (battery, possibly CBI).

## Keyboard shortcuts

| Keys | Action |
|---|---|
| Ctrl+R, F5 | Refresh current panel |
| Ctrl+P | Pause or resume auto-refresh |
| Ctrl+F | Search features |
| Ctrl+H | Manage features |
| Ctrl+, | Preferences |
| F1 | Panel help |
| Ctrl+L | Command log |
| Ctrl+Page Up, Ctrl+Page Down | Previous, next visible panel |
| Alt+1 to Alt+9 | n-th visible panel |
| Ctrl+Q | Quit |

## Persistence of EC changes

ectool2 stores only UI settings. Typical EC behaviour:

| Change | Lasts until |
|---|---|
| Fan RPM or duty | Automatic, EC reboot, on some boards suspend/resume |
| Thermal thresholds | EC reboot |
| Keyboard backlight | OS changes it (idle, resume) |
| LED manual colour | Auto or EC reboot |
| Charge mode Idle or Discharge | AC unplug, EC reboot (board-dependent) |
| Charge limit | EC reboot on most boards |
| Charge current limit | AC change or EC reboot |
| USB-PD role or mux override | Unplug or EC reboot |
| Charge port override | Unplug or EC reboot |
| Host event masks | Reprogrammed by firmware or kernel (boot, suspend) |
| Wireless, backlight, lid override | EC reboot or earlier |
| Hibernation delay | EC reboot |
| Flash protect RO_AT_BOOT | Permanent (flash) |
| CBI fields | Permanent (EEPROM) |
| RTC time | Permanent |
| Battery cutoff | AC connected |

Re-applying at boot: [FAQ.md](FAQ.md#making-the-charge-limit-permanent).
