"""User preferences, stored as JSON.

Location: ``$XDG_CONFIG_HOME/ectool2/config.json`` (normally
``~/.config/ectool2/config.json``), or the path given with ``--config``.
The file is plain JSON; you can edit it by hand while ectool2 is closed.
See docs/CONFIGURATION.md for every key.
"""

from __future__ import annotations

import json
import os
import tempfile

DEFAULTS = {
    # Panels (by id) the user chose to hide.
    "hidden": [],
    # Also hide panels whose EC commands the connected EC does not support.
    "hide_unsupported": True,
    # Auto-refresh the visible panel every N milliseconds.
    "auto_refresh": True,
    "refresh_ms": 2000,
    # Device node; "" = auto-detect (/dev/cros_ec first).
    "device": "",
    # Block every state-changing command.
    "read_only": False,
    # Ask before actions marked dangerous (reboot, cutoff, flash protect...).
    "confirm_dangerous": True,
    # Temperature unit: "C", "F" or "K".
    "temp_unit": "C",
    # Panel shown at startup; "" = last one used.
    "start_panel": "",
    "last_panel": "overview",
    # Window geometry.
    "window_width": 1180,
    "window_height": 780,
    "sidebar_width": 230,
    # Graph history length in samples.
    "graph_points": 300,
    # Show the category headings in the sidebar.
    "sidebar_categories": True,
    # Saved raw-command presets: [{"name", "command", "version", "data", "insize"}].
    "raw_presets": [],
}

# Panels shown by the "Essentials" preset in Manage Features.
ESSENTIALS = ["overview", "battery", "charging", "thermal", "fans", "kbdlight", "rgbkbd", "leds",
              "usbpd", "power"]


def default_path() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "ectool2", "config.json")


class Config:
    """Dict-like settings object that saves itself atomically."""

    def __init__(self, path: str | None = None):
        self.path = path or default_path()
        self.data = dict(DEFAULTS)
        self.load_error = None
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                stored = json.load(f)
            if isinstance(stored, dict):
                for key, value in stored.items():
                    if key in DEFAULTS and type(value) is not type(DEFAULTS[key]) \
                            and not (isinstance(DEFAULTS[key], (int, float))
                                     and isinstance(value, (int, float))):
                        continue  # ignore values of the wrong type
                    self.data[key] = value
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            self.load_error = f"Could not read {self.path}: {e}; using defaults."

    def save(self) -> None:
        directory = os.path.dirname(self.path)
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".config-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, sort_keys=True)
                f.write("\n")
            os.replace(tmp, self.path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def __getitem__(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key, value):
        self.data[key] = value

    def get(self, key, default=None):
        return self.data.get(key, default)

    # Convenience ------------------------------------------------------------
    def is_hidden(self, panel_id: str) -> bool:
        return panel_id in self.data["hidden"]

    def set_hidden(self, panel_id: str, hidden: bool) -> None:
        h = [p for p in self.data["hidden"] if p != panel_id]
        if hidden:
            h.append(panel_id)
        self.data["hidden"] = sorted(h)

    def reset(self) -> None:
        self.data = dict(DEFAULTS)
