"""Base class for feature panels.

A panel is one page in the sidebar.  To add a feature you subclass
:class:`Panel`, fill in the class attributes, implement :meth:`build` (create
widgets) and :meth:`refresh` (read the EC, update widgets), and add the class
to ``PANELS`` in ``gui/panels/__init__.py``.  See docs/EXTENDING.md.
"""

from __future__ import annotations

from gi.repository import GLib, Gtk

from ..transport import EcError, ReadOnlyError, is_unsupported
from . import widgets as W
from .worker import gather


class Panel:
    # --- metadata (override in subclasses) -----------------------------------
    ID = ""                 # stable identifier, used in config "hidden" list
    TITLE = ""
    CATEGORY = "Other"
    ICON = "applications-system-symbolic"
    SUMMARY = ""            # one line, shown under the title and in Manage Features
    HELP = ""               # Pango markup, shown by the Help button / F1
    COMMANDS = ()           # EC commands; panel is "supported" if any is
    MEMMAP = False          # panel also works from the memory map alone
    DANGER = False          # contains actions that can power off / brick-ish things
    AUTO_REFRESH = True     # refresh periodically while visible
    REFRESH_EVERY = 1       # refresh every Nth auto-refresh tick

    def __init__(self, app):
        self.app = app
        self._pending = False
        self._tick = 0
        self.widget = Gtk.ScrolledWindow()
        self.widget.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        outer.set_border_width(20)
        self.widget.add(outer)

        # Header: title, summary, help.
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        titles.pack_start(W.label(f"<span size='x-large' weight='bold'>"
                                  f"{GLib.markup_escape_text(self.TITLE)}</span>", markup=True),
                          False, False, 0)
        if self.SUMMARY:
            titles.pack_start(W.label(self.SUMMARY, dim=True, wrap=True), False, False, 0)
        head.pack_start(titles, True, True, 0)
        if self.HELP:
            self.help_button = Gtk.MenuButton()
            self.help_button.set_image(Gtk.Image.new_from_icon_name("help-about-symbolic",
                                                                    Gtk.IconSize.BUTTON))
            self.help_button.set_tooltip_text("What is this? (F1)")
            pop = Gtk.Popover()
            body = W.label(self.HELP.strip(), markup=True, wrap=True, selectable=False)
            body.set_max_width_chars(70)
            body.set_margin_start(14)
            body.set_margin_end(14)
            body.set_margin_top(12)
            body.set_margin_bottom(12)
            pop.add(body)
            body.show()
            self.help_button.set_popover(pop)
            head.pack_end(self.help_button, False, False, 0)
        else:
            self.help_button = None
        refresh = W.button(None, self.refresh_now, icon="view-refresh-symbolic",
                           tooltip="Refresh this panel (Ctrl+R)")
        refresh.set_relief(Gtk.ReliefStyle.NONE)
        head.pack_end(refresh, False, False, 0)
        outer.pack_start(head, False, False, 0)

        # Error bar.
        self.infobar = Gtk.InfoBar()
        self.infobar.set_message_type(Gtk.MessageType.ERROR)
        self.infobar.set_show_close_button(True)
        self.infolabel = W.label("", wrap=True, selectable=True)
        self.infobar.get_content_area().add(self.infolabel)
        self.infobar.connect("response", lambda *_: self.infobar.hide())
        self.infobar.set_no_show_all(True)
        self.infolabel.show()
        outer.pack_start(self.infobar, False, False, 0)

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        outer.pack_start(self.body, True, True, 0)
        self.build()
        self.widget.show_all()

    # --- convenience accessors ------------------------------------------------
    @property
    def ec(self):
        return self.app.ec

    @property
    def config(self):
        return self.app.config

    @property
    def window(self):
        return self.app.window

    # --- support detection ----------------------------------------------------
    @classmethod
    def probe(cls, ec) -> bool | None:
        """Does the connected EC support this panel?  Runs in the worker.
        True / False / None (= can't tell, show it)."""
        if not cls.COMMANDS and not cls.MEMMAP:
            return None
        if any(ec.supports(c) for c in cls.COMMANDS):
            return True
        if cls.MEMMAP:
            try:
                return ec.memmap_id()["valid"]
            except EcError:
                return False
        return False

    # --- to override ------------------------------------------------------------
    def build(self):
        pass

    def refresh(self):
        pass

    def on_shown(self):
        """Called when the panel becomes visible."""
        self.refresh_now()

    def on_hidden(self):
        pass

    # --- helpers ----------------------------------------------------------------
    def refresh_now(self):
        if self.app.ec is None:
            return
        self.refresh()

    def auto_tick(self):
        self._tick += 1
        if self.AUTO_REFRESH and self._tick % self.REFRESH_EVERY == 0 and not self._pending:
            self.refresh()

    def section(self, title, description=None, parent=None) -> W.Section:
        s = W.Section(title, description)
        (parent or self.body).pack_start(s, False, False, 0)
        return s

    def fetch(self, fns: dict, done):
        """Run several independent reads in the worker; ``done(results)``."""
        if self._pending:
            return
        self._pending = True

        def ok(res):
            self._pending = False
            done(res)

        def err(exc):
            self._pending = False
            self.show_error(exc)

        self.app.worker.submit(lambda: gather(fns), ok, err)

    def call(self, fn, done=None, *, error=None):
        """Run one EC call in the worker."""
        def err(exc):
            (error or self.show_error)(exc)
        self.app.worker.submit(fn, done, err)

    def action(self, fn, *, confirm: str | None = None, title: str | None = None,
               ok_label="Continue", success: str | None = None, then=None):
        """Run a state-changing action, optionally after a confirmation dialog.

        ``confirm`` is the explanation shown in the dialog; it is skipped when
        the user turned off confirmations in Preferences."""
        if confirm and self.config["confirm_dangerous"]:
            if not W.confirm(self.window, title or "Are you sure?", confirm, ok_label):
                return

        def ok(result):
            self.infobar.hide()
            if success:
                self.app.status(success)
            if then:
                then(result)
            self.refresh_now()

        self.call(fn, ok)

    def show_error(self, exc):
        if isinstance(exc, ReadOnlyError):
            self.infobar.set_message_type(Gtk.MessageType.WARNING)
        elif is_unsupported(exc):
            self.infobar.set_message_type(Gtk.MessageType.INFO)
        else:
            self.infobar.set_message_type(Gtk.MessageType.ERROR)
        if is_unsupported(exc):
            self.infolabel.set_text(f"This EC does not support that operation. ({exc})")
        else:
            self.infolabel.set_text(W.describe_error(exc))
        self.infobar.show()
        self.app.status(W.describe_error(exc), error=True)

    def temp(self, kelvin):
        return W.fmt_temp(kelvin, self.config["temp_unit"])
