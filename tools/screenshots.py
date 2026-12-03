#!/usr/bin/env python3
"""Regenerate the documentation screenshots in docs/images/ (demo mode).

    broadwayd :7 &
    GDK_BACKEND=broadway BROADWAY_DISPLAY=:7 python3 tools/screenshots.py
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
import cairo  # noqa: E402
from gi.repository import Gtk  # noqa: E402

from ectool2.config import Config  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "images")


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)


def shot(widget, name):
    a = widget.get_allocation()
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, a.width, a.height)
    widget.draw(cairo.Context(surf))
    surf.write_to_png(os.path.join(OUT, name))
    print("wrote", name)


def main():
    os.makedirs(OUT, exist_ok=True)
    from ectool2.gui.app import App
    cfg = Config(os.path.join(tempfile.mkdtemp(), "c.json"))
    cfg["refresh_ms"] = 500
    app = App(cfg, demo=True)
    app.window.resize(1240, 820)
    pump(2)
    for pid, secs in [("overview", 2), ("battery", 8), ("charging", 2), ("thermal", 8),
                      ("fans", 8), ("usbpd", 2), ("console", 2), ("raw", 1), ("log", 2)]:
        app.select_panel(pid)
        if pid == "raw":
            app.panels["raw"].send()          # GET_VERSION: read-only, no confirmation
        pump(secs)
        shot(app.window, f"{pid}.png")

    # Manage-features dialog: replace the blocking run() with a snapshot.
    def fake_run(dlg):
        dlg.show_all()
        pump(0.8)
        shot(dlg, "manage-features.png")
        return Gtk.ResponseType.CLOSE
    Gtk.Dialog.run = fake_run
    cfg.set_hidden("lightbar", True)
    cfg.set_hidden("cbi", True)
    app.manage_features()


if __name__ == "__main__":
    main()
