# Configuration

File: `$XDG_CONFIG_HOME/ectool2/config.json` (normally
`~/.config/ectool2/config.json`), or `--config PATH`. Shown in Preferences.

- Created on the first setting change or on quit.
- Written atomically (temporary file and rename).
- Edit only while ectool2 is closed; it rewrites the file on exit.
- Unknown keys: kept, ignored. Wrong types: default used. Invalid JSON:
  ignored with a status bar warning; defaults used until the next save.
- `ectool2 --reset-config`: defaults.
- Under sudo: `/root/.config/ectool2/`.

## Keys

| Key | Type | Default | Meaning |
|---|---|---|---|
| `hidden` | list of panel ids | `[]` | Hidden panels. Ids: [HIDING_FEATURES.md](HIDING_FEATURES.md#command-line). |
| `hide_unsupported` | bool | `true` | Hide panels whose commands the EC lacks. |
| `sidebar_categories` | bool | `true` | Category headings in the sidebar. |
| `auto_refresh` | bool | `true` | Periodic refresh of the visible panel (Pause button). |
| `refresh_ms` | int | `2000` | Refresh interval, ms. UI range 250-60000. |
| `read_only` | bool | `false` | Block state changes. Overridden for one session by `--read-only` or `--read-write`. |
| `confirm_dangerous` | bool | `true` | Confirmation dialogs for risky actions. |
| `temp_unit` | `"C"`, `"F"`, `"K"` | `"C"` | Temperature display and input unit. |
| `device` | string | `""` | Default device; `""` auto-detects (`/dev/cros_ec` first). Overridden by `--device`. |
| `start_panel` | panel id or `""` | `""` | Startup panel; `""` uses the last one. Overridden by `--panel`. |
| `last_panel` | panel id | `"overview"` | Maintained automatically. |
| `window_width`, `window_height` | int | `1180`, `780` | Saved on quit. |
| `sidebar_width` | int | `230` | Minimum sidebar width, px. |
| `graph_points` | int | `300` | Samples per graph series. |
| `raw_presets` | list of objects | `[]` | Saved Raw Host Command presets. |

## raw_presets

Added by Save as preset in Raw Host Command, or by hand:

```json
"raw_presets": [
  {"name": "Lid angle",      "command": "MOTION_SENSE_CMD", "version": 2, "data": "05", "insize": 2},
  {"name": "Fan 0 duty",     "command": "PWM_GET_FAN_DUTY", "version": 0, "data": "00", "insize": 4},
  {"name": "Board-specific", "command": "0x3E01",           "version": 0, "data": "struct <B 1", "insize": 16}
]
```

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Listed with a "(saved)" suffix. Same name replaces. |
| `command` | yes | Name, with or without `EC_CMD_`, or number. |
| `version` | no (0) | Command version. |
| `data` | no (`""`) | Hex bytes or `struct <fmt values...>`. |
| `insize` | no (256) | Maximum response size. |

Malformed entries are skipped.

## Example

```json
{
  "auto_refresh": true,
  "confirm_dangerous": true,
  "device": "",
  "graph_points": 600,
  "hidden": ["adc", "cbi", "i2c", "lightbar", "port80"],
  "hide_unsupported": true,
  "read_only": false,
  "refresh_ms": 1000,
  "sidebar_categories": true,
  "start_panel": "battery",
  "temp_unit": "C"
}
```

The same file works on several machines; support detection runs per machine.

## Environment

| Variable | Effect |
|---|---|
| `XDG_CONFIG_HOME` | Base directory of the settings file. |
| `GDK_BACKEND` | GTK backend: `x11`, `wayland`, `broadway`. |
| `GTK_THEME` | e.g. `Adwaita:dark`. Graphs follow it. |
| `ECTOOL2_EC_HEADER` | Tests: path to `cros_ec_commands.h`. |
