"""Command-line entry point.

    ectool2                 start the GUI on the auto-detected EC
    ectool2 --demo          start the GUI with a simulated EC
    ectool2 --probe         print which features this EC supports (no GUI)
    ectool2 --dump          print everything readable as JSON (no GUI)
    ectool2 --hide IDS      hide panels in the saved settings (no GUI)

Run ``ectool2 --help`` for all options; see docs/CLI.md.
"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .config import Config


def _connect(args):
    from .ec import ChromeEC
    from .mock import MockEC
    from .transport import CrosEcDevice, find_devices

    if args.demo:
        return ChromeEC(MockEC(), read_only=True), "demo"
    path = args.device or (find_devices() or ["/dev/cros_ec"])[0]
    return ChromeEC(CrosEcDevice(path), read_only=True), path


def cmd_probe(args) -> int:
    from .transport import EcError
    try:
        ec, where = _connect(args)
    except EcError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    # Panels import GTK only at build time; class metadata is importable
    # without a display only if GTK is installed, so fall back gracefully.
    try:
        from .gui.panels import PANELS
    except Exception as e:  # noqa: BLE001
        print(f"(cannot load panel list: {e})", file=sys.stderr)
        return 1
    print(f"EC at {where}")
    width = max(len(p.TITLE) for p in PANELS)
    for p in PANELS:
        try:
            s = p.probe(ec)
        except Exception:  # noqa: BLE001
            s = None
        mark = {True: "yes", False: "no", None: "?"}[s]
        print(f"  {p.ID:<11} {p.TITLE:<{width}}  {mark}")
    return 0


def cmd_dump(args) -> int:
    from .transport import EcError
    try:
        ec, where = _connect(args)
    except EcError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    rep = ec.report()
    rep["_device"] = where
    rep["_ectool2_version"] = __version__
    json.dump(rep, sys.stdout, indent=2,
              default=lambda o: o.hex() if isinstance(o, bytes) else str(o))
    print()
    return 0


def _panel_ids() -> set:
    """Known panel ids, or an empty set if the panel modules can't load."""
    try:
        from .gui.panels import PANELS
    except Exception:  # noqa: BLE001 - GTK missing: skip validation
        return set()
    return {p.ID for p in PANELS}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="ectool2",
        description="Graphical control panel for the ChromeOS Embedded Controller.",
        epilog="Documentation: docs/INDEX.md (or `man ectool2` if installed).")
    ap.add_argument("--version", action="version", version=f"ectool2 {__version__}")
    ap.add_argument("-d", "--device", help="EC device node (default: auto, /dev/cros_ec first)")
    ap.add_argument("--demo", action="store_true", help="use a simulated EC (no hardware needed)")
    ap.add_argument("--read-only", action="store_true", default=None,
                    help="block all state-changing commands for this session")
    ap.add_argument("--read-write", dest="read_only", action="store_false",
                    help="allow state-changing commands even if read-only is saved in config")
    ap.add_argument("--panel", help="panel to open at startup (see --list-panels)")
    ap.add_argument("--config", help="settings file (default ~/.config/ectool2/config.json)")
    ap.add_argument("--reset-config", action="store_true",
                    help="restore default settings and exit")
    ap.add_argument("--hide", metavar="IDS",
                    help="comma-separated panel ids to hide (saved), then exit")
    ap.add_argument("--show", metavar="IDS",
                    help="comma-separated panel ids to un-hide (saved), then exit")
    ap.add_argument("--list-panels", action="store_true", help="list panel ids and exit")
    ap.add_argument("--probe", action="store_true", help="print feature support and exit")
    ap.add_argument("--dump", action="store_true", help="print a JSON report and exit")
    args = ap.parse_args(argv)

    config = Config(args.config)
    if args.reset_config:
        config.reset()
        config.save()
        print(f"Settings reset ({config.path})")
    for flag, hidden in ((args.hide, True), (args.show, False)):
        if flag:
            ids = [pid.strip() for pid in flag.split(",") if pid.strip()]
            known = _panel_ids()
            unknown = [pid for pid in ids if known and pid not in known]
            if unknown:
                print(f"warning: unknown panel id(s): {', '.join(unknown)} "
                      "(see --list-panels)", file=sys.stderr)
            for pid in ids:
                config.set_hidden(pid, hidden)
            config.save()
            print(f"{'Hidden' if hidden else 'Shown'}: {', '.join(ids)}")
    config_only = args.reset_config or args.hide or args.show

    if args.list_panels:
        from .gui.panels import PANELS
        for p in PANELS:
            state = "hidden" if config.is_hidden(p.ID) else ""
            print(f"{p.ID:<11} {p.CATEGORY:<9} {p.TITLE:<26} {state}")
        return 0
    if args.probe:
        return cmd_probe(args)
    if args.dump:
        return cmd_dump(args)
    if config_only:
        return 0      # settings changed; run ectool2 again to start the GUI

    try:
        from .gui.app import run
    except (ImportError, ValueError) as e:
        print("ectool2 needs GTK 3 and PyGObject:\n"
              "  Debian/Ubuntu: sudo apt install python3-gi gir1.2-gtk-3.0\n"
              "  Fedora:        sudo dnf install python3-gobject gtk3\n"
              "  Arch:          sudo pacman -S python-gobject gtk3\n"
              f"({e})", file=sys.stderr)
        return 1
    run(config, device=args.device, demo=args.demo, read_only=args.read_only,
        start_panel=args.panel)
    return 0


if __name__ == "__main__":
    sys.exit(main())
