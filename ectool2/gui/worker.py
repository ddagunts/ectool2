"""Background worker: runs EC calls off the GTK main thread.

GTK is single-threaded and some EC operations take a while (flash reads,
console dumps, probing 180 commands), so every EC call is submitted here.  A
single thread executes jobs in order (the EC itself can only do one command
at a time anyway) and delivers results back on the main loop with
GLib.idle_add.
"""

from __future__ import annotations

import queue
import threading
import traceback

from gi.repository import GLib


class Worker:
    def __init__(self, on_busy_changed=None, on_unhandled_error=None):
        self._q: queue.Queue = queue.Queue()
        self.busy = 0
        self.on_busy_changed = on_busy_changed
        self.on_unhandled_error = on_unhandled_error
        self.generation = 0     # bumped on reconnect; stale results are dropped
        self._thread = threading.Thread(target=self._loop, name="ec-worker", daemon=True)
        self._thread.start()

    def submit(self, fn, ok=None, err=None) -> None:
        """Run ``fn()`` in the worker; then ``ok(result)`` or ``err(exc)`` on
        the main thread."""
        self.busy += 1
        self._notify()
        self._q.put((self.generation, fn, ok, err))

    def _loop(self):
        while True:
            gen, fn, ok, err = self._q.get()
            try:
                result = fn()
            except Exception as exc:  # noqa: BLE001 - delivered to the UI
                exc.__traceback_text__ = traceback.format_exc()
                GLib.idle_add(self._deliver, gen, err, None, exc)
            else:
                GLib.idle_add(self._deliver, gen, ok, result, None)

    def _deliver(self, gen, cb, result, exc):
        self.busy -= 1
        self._notify()
        if gen != self.generation:
            return False
        try:
            if exc is not None:
                if cb:
                    cb(exc)
                elif self.on_unhandled_error:
                    self.on_unhandled_error(exc)
            elif cb:
                cb(result)
        except Exception as e:  # noqa: BLE001 - never kill the main loop
            traceback.print_exc()
            if self.on_unhandled_error:
                self.on_unhandled_error(e)
        return False

    def _notify(self):
        if self.on_busy_changed:
            self.on_busy_changed(self.busy)


class Results:
    """Outcome of several independent EC reads (see Panel.fetch)."""

    def __init__(self):
        self.values = {}
        self.errors = {}

    def __getitem__(self, key):
        return self.values.get(key)

    def get(self, key, default=None):
        return self.values.get(key, default)

    def ok(self, key) -> bool:
        return key in self.values

    def err(self, key):
        return self.errors.get(key)

    def value_or_error(self, key):
        return self.values[key] if key in self.values else self.errors.get(key)


def gather(fns: dict) -> Results:
    """Call each function, collecting values and exceptions separately."""
    r = Results()
    for key, fn in fns.items():
        try:
            r.values[key] = fn()
        except Exception as e:  # noqa: BLE001
            r.errors[key] = e
    return r
