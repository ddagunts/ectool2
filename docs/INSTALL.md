# Installation

- [Requirements](#requirements)
- [Dependencies](#dependencies)
- [EC driver](#ec-driver)
- [Permissions](#permissions)
- [Run or install](#run-or-install)
- [Removal](#removal)
- [Platform notes](#platform-notes)

## Requirements

| Item | Requirement |
|---|---|
| Kernel | `cros_ec` drivers and `CONFIG_CROS_EC_CHARDEV` (`/dev/cros_ec`) |
| Hardware | Chromebook or Chromebox running Linux, or another machine with a Chrome EC (e.g. Framework) |
| Python | 3.9 or newer |
| GUI | GTK 3, PyGObject |
| Optional | `pytest`, `broadwayd` (headless tests), `ectool` (passthrough panel), C compiler (struct test) |

No pip packages are required.

## Dependencies

| Distribution | Command |
|---|---|
| Debian, Ubuntu, Mint, Pop!_OS, GalliumOS | `sudo apt install python3 python3-gi gir1.2-gtk-3.0` |
| Fedora | `sudo dnf install python3 python3-gobject gtk3` |
| Arch, Manjaro, EndeavourOS | `sudo pacman -S python python-gobject gtk3` |
| openSUSE | `sudo zypper install python3 python3-gobject python3-gobject-Gdk typelib-1_0-Gtk-3_0` |
| Alpine | `sudo apk add python3 py3-gobject3 gtk+3.0` |
| Void | `sudo xbps-install python3 python3-gobject gtk+3` |
| NixOS | `nix-shell -p 'python3.withPackages (p: [ p.pygobject3 ])' gtk3 gobject-introspection` |

Check:

```bash
python3 -c "import gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk; print('GTK OK')"
```

`python3 -m ectool2 --demo` works from this point.

## EC driver

```bash
ls -l /dev/cros_*
```

| Node | Device |
|---|---|
| `/dev/cros_ec` | Main EC |
| `/dev/cros_pd` | Separate PD MCU (e.g. Pixel 2015) |
| `/dev/cros_fp` | Fingerprint MCU |
| `/dev/cros_ish` | Intel Integrated Sensor Hub |
| `/dev/cros_scp` | MediaTek System Companion Processor |
| `/dev/cros_tp` | Touchpad MCU |

No nodes:

```bash
sudo modprobe cros_ec_lpcs        # x86 (LPC/eSPI)
lsmod | grep cros_ec
sudo dmesg | grep -i cros
```

- MrChromebox UEFI firmware: EC appears as ACPI `GOOG0004`; `cros_ec_lpcs`
  binds automatically on most distribution kernels.
- Without `CONFIG_CROS_EC_CHARDEV` there is no `/dev/cros_ec`.
- ARM: `cros_ec_spi` or `cros_ec_i2c`, loaded from the device tree.

## Permissions

Default mode of `/dev/cros_ec`: `crw------- root root`.

### udev rule (recommended)

```bash
sudo cp contrib/99-cros-ec.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger
ls -l /dev/cros_ec          # '+' (ACL) expected
```

Equivalent: `sudo make install-udev`.

The rule uses the `uaccess` tag: access for the user at the local seat
only, not for other users or SSH sessions. Group variant for shared machines
(instructions inside the rule file):

```bash
sudo groupadd --system cros_ec
sudo usermod -aG cros_ec "$USER"
# log out and in
```

Access to `/dev/cros_ec` allows battery cutoff, power off, fan stop and
thermal limit changes. See [SAFETY.md](SAFETY.md).

### root

```bash
sudo -E python3 -m ectool2        # X11; -E keeps DISPLAY and XAUTHORITY
```

Wayland usually refuses root clients. Workaround:

```bash
xhost +si:localuser:root
sudo -E GDK_BACKEND=x11 python3 -m ectool2
xhost -si:localuser:root
```

Settings are then stored in `/root/.config/ectool2/`.

### Without a display

`sudo python3 -m ectool2 --dump` and `--probe` need no GUI.

## Run or install

### Source tree

```bash
python3 -m ectool2
```

### Single file

```bash
make pyz                    # dist/ectool2.pyz, about 100 KB
./dist/ectool2.pyz
```

Contains all ectool2 code; needs system Python 3 and GTK 3. In-app help is
included, docs are not.

Release builds: `ectool2.pyz` and `ectool2.pyz.sig` on the GitHub releases
page. The signature is an SSH signature by the key in
`contrib/allowed_signers`:

```bash
ssh-keygen -Y verify -f contrib/allowed_signers -I ectool2-release \
    -n ectool2-release -s ectool2.pyz.sig < ectool2.pyz
chmod +x ectool2.pyz
```

### System-wide

```bash
make pyz
sudo make install           # PREFIX=/usr/local
sudo make install-udev
```

| Path | Content |
|---|---|
| `$PREFIX/bin/ectool2` | program |
| `$PREFIX/share/applications/ectool2.desktop` | menu entry |
| `$PREFIX/share/man/man1/ectool2.1` | man page |
| `$PREFIX/share/doc/ectool2/` | docs (Menu > Documentation) |
| `/etc/udev/rules.d/99-cros-ec.rules` | `install-udev` only |

Per-user: `make install PREFIX=$HOME/.local` without sudo. `~/.local/bin`
must be on `PATH`.

### pip

```bash
pip install --user .        # PyGObject from the distribution
```

## Removal

```bash
sudo make uninstall
sudo rm /etc/udev/rules.d/99-cros-ec.rules && sudo udevadm control --reload-rules
rm -r ~/.config/ectool2
```

## Platform notes

| Platform | Notes |
|---|---|
| ChromeOS Linux container (Crostini) | Not supported. No EC access. |
| ChromeOS developer mode, native Linux desktop | Works if Python and GTK are available. |
| MrChromebox UEFI firmware | Main target. Needs `cros_ec_lpcs`. |
| Framework laptops | Most read panels work. Board-specific commands (0x3E00 and up) through Raw. |
| ARM Chromebooks | `cros_ec_spi` or `cros_ec_i2c`. No memory map: battery data from BATTERY_GET_*, temperatures and fan speed may be n/a. |
| Chromeboxes, Chromebases | No battery; battery panels report not present or are hidden. |
