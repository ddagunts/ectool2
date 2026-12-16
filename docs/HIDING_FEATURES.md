# Hiding features

Hiding affects the sidebar only. Hidden panels send no EC commands and remain
reachable through search.

## Manage features dialog

Ctrl+H, Menu > Manage features, or the link at the bottom of the sidebar.

![Manage features](images/manage-features.png)

| Column | Meaning |
|---|---|
| Show | Unticked: hidden. Saved immediately. |
| Category rows | Toggle all panels in the category. Mixed state: some hidden. |
| Supported | yes, no, or ? (cannot tell: panels without EC commands). |
| Description | Panel summary. |

### Presets

| Button | Result |
|---|---|
| Show all | Nothing hidden by choice. Unsupported panels still follow the option below. |
| Essentials only | Overview, Battery, Charging & Limits, Power & Switches, USB-C/PD, Temperatures, Fans, Keyboard Backlight, RGB Keyboard, LEDs. |
| Hide risky features | Also hides Charging, Temperatures, Fans, Flash, Reboot, CBI, GPIOs, I2C, Host Events, Raw, ectool. |

Presets only set the checkboxes.

### Options

| Option | Default | Effect |
|---|---|---|
| Also hide features my EC doesn't support | on | Hides panels whose commands the EC lacks. Independent of the hidden list. |
| Group the sidebar by category | on | Category headings. |

## Sidebar context menu

Right-click > Hide. To show again: search for it, right-click > Show, or use
the dialog.

## Search

Ctrl+F. Results include hidden and unsupported panels. Clearing the search
restores the normal list.

## Command line

```bash
ectool2 --list-panels                  # ids, categories, titles, hidden state
ectool2 --hide lightbar,gpio,i2c,cbi   # hide, save, exit
ectool2 --show gpio                    # show, save, exit
ectool2 --hide raw --list-panels       # change, then print the list
ectool2 --reset-config                 # defaults
```

These options edit the settings and exit without opening the window.
Unknown ids produce a warning. Start the GUI afterwards:

```bash
ectool2 --hide lightbar,gpio && ectool2
```

Panel ids:

| Category | Ids |
|---|---|
| System | `overview` `info` `uptime` `features` |
| Power | `battery` `charging` `power` `usbpd` |
| Thermal | `thermal` `fans` |
| Lighting | `kbdlight` `rgbkbd` `leds` `lightbar` |
| Sensors | `motion` `adc` |
| Firmware | `console` `flash` `port80` `panic` `reboot` `cbi` |
| Hardware | `gpio` `i2c` `hostevents` `rtc` |
| Advanced | `raw` `memmap` `commands` `log` `ectool` `kernel` |

## Settings file

`~/.config/ectool2/config.json`:

```json
{
  "hidden": ["cbi", "gpio", "i2c", "lightbar"],
  "hide_unsupported": true,
  "sidebar_categories": true
}
```

Edit with ectool2 closed. Copy to other machines for the same layout.
Unknown ids are ignored. See [CONFIGURATION.md](CONFIGURATION.md).

## Examples

Battery and fans only:

```bash
ectool2 --hide $(ectool2 --list-panels | awk '$1!="battery" && $1!="fans" && $1!="overview"{print $1}' | paste -sd,)
```

Shared or kiosk machine: Essentials only, Hide risky features, then
Preferences > Read-only mode.

Development: Show all, untick "Also hide features my EC doesn't support".

## Hidden versus unsupported

| | Hidden by choice | Unsupported |
|---|---|---|
| Source | `hidden` list | EC rejected the panel's commands |
| In sidebar | no | no, while the option is on |
| Found by search | yes | yes |
| Sidebar note | "N by choice" | "N unsupported" |
| Other machine | same (saved) | probed per EC |
