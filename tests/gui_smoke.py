#!/usr/bin/env python3
"""Headless GUI smoke test: open every panel against the simulated EC, pump
the main loop, fail on any Python exception, and optionally save a PNG of
each panel.

Needs a display.  Without one, run it on a private Broadway display:

    broadwayd :7 &
    GDK_BACKEND=broadway BROADWAY_DISPLAY=:7 python3 tests/gui_smoke.py [outdir]
"""
import os
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from ectool2.config import Config  # noqa: E402

errors = []
_orig_hook = sys.excepthook


def hook(t, v, tb):
    errors.append("".join(traceback.format_exception(t, v, tb)))
    _orig_hook(t, v, tb)


sys.excepthook = hook


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)


def snapshot(window, path):
    import cairo
    alloc = window.get_allocation()
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, alloc.width, alloc.height)
    cr = cairo.Context(surf)
    window.draw(cr)
    surf.write_to_png(path)


def main():
    outdir = sys.argv[1] if len(sys.argv) > 1 else None
    from ectool2.gui.app import App
    from ectool2.gui.panels import PANELS
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Config(os.path.join(tmp, "config.json"))
        cfg["refresh_ms"] = 300
        app = App(cfg, demo=True)
        app.window.resize(1280, 860)
        pump(1.5)
        # Show unsupported panels too so we exercise their error paths.
        cfg["hide_unsupported"] = False
        app.listbox.invalidate_filter()
        for cls in PANELS:
            app.select_panel(cls.ID)
            pump(1.2 if cls.ID not in ("commands",) else 2.5)
            panel = app.panels.get(cls.ID)
            assert panel is not None, f"{cls.ID} not built"
            if outdir:
                os.makedirs(outdir, exist_ok=True)
                snapshot(app.window, os.path.join(outdir, f"{cls.ID}.png"))
            print(f"ok  {cls.ID:<11} {panel.infolabel.get_text() if panel.infobar.get_visible() else ''}")
        # Exercise hiding.
        app.set_hidden("lightbar", True)
        assert not app.is_visible("lightbar")
        app.set_hidden("lightbar", False)
        app.quit = lambda: None
    if errors:
        print(f"\n{len(errors)} exception(s):")
        for e in errors:
            print(e)
        return 1
    print("\nall panels OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
