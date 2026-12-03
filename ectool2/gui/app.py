"""Main window: sidebar of feature panels, stack of pages, dialogs."""

from __future__ import annotations

import json
import os
import webbrowser

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from .. import __version__  # noqa: E402
from ..config import ESSENTIALS, Config  # noqa: E402
from ..ec import ChromeEC  # noqa: E402
from ..mock import MockEC  # noqa: E402
from ..transport import CrosEcDevice, EcError, describe_device, find_devices  # noqa: E402
from . import widgets as W  # noqa: E402
from .panels import CATEGORIES, PANELS, PANELS_BY_ID  # noqa: E402
from .worker import Worker  # noqa: E402

DEMO = "demo"

CSS = b"""
.ec-tile { padding: 12px 16px; border-radius: 8px;
           background-color: alpha(currentColor, 0.05); }
.ec-sidebar-header { padding: 10px 12px 4px 12px; font-size: 0.85em; font-weight: bold;
                     opacity: 0.7; }
/* Theme default for dim text is 0.55 opacity (~3:1 contrast on Adwaita light),
   too faint for labels people need to read; 0.7 gives ~4.8:1. */
.dim-label { opacity: 0.7; }
.ec-tile-caption { opacity: 0.8; font-weight: 600; }
.ec-sidebar row { padding: 6px 12px; }
.ec-readonly { color: #b35900; font-weight: bold; }
.ec-status { padding: 3px 10px; }
.monospace { font-family: monospace; }
"""


def docs_dir():
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "..", "..", "docs"), "/usr/share/doc/ectool2",
                 "/usr/local/share/doc/ectool2"):
        if os.path.isdir(cand):
            return os.path.abspath(cand)
    return None


class App:
    def __init__(self, config: Config, device: str | None = None, demo: bool = False,
                 read_only: bool | None = None, start_panel: str | None = None):
        self.config = config
        if read_only is not None:
            self.config["read_only"] = read_only
        self.ec = None
        self.transport = None
        self.device_path = None
        self.support = {}          # panel id -> True/False/None
        self.panels = {}           # panel id -> Panel instance (built lazily)
        self.current = None
        self.worker = Worker(self._busy_changed, self._unhandled)
        self._timer = None

        self.window = Gtk.Window(title="ectool2")
        self.window.set_default_size(config["window_width"], config["window_height"])
        self.window.set_icon_name("computer")
        self.window.connect("delete-event", self._on_close)
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._build_header()
        self._build_body()
        self._build_accels()
        self.window.show_all()
        self.ro_label.set_visible(self.config["read_only"])
        if config.load_error:
            self.status(config.load_error, error=True)

        target = DEMO if demo else (device or config["device"] or None)
        self.connect_ec(target, start_panel=start_panel)

    # ================================================================ layout
    def _build_header(self):
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.set_title("ectool2")
        hb.set_subtitle("Chrome EC control panel")
        self.header = hb
        self.window.set_titlebar(hb)

        menu_btn = Gtk.MenuButton()
        menu_btn.set_image(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
        menu = Gtk.Menu()
        for text, cb, accel in [
            ("Manage features…", self.manage_features, "Ctrl+H"),
            ("Preferences…", self.preferences, "Ctrl+,"),
            ("Switch device…", self.choose_device, ""),
            ("Reconnect", lambda: self.connect_ec(self.device_path or None), ""),
            (None, None, None),
            ("Save EC report…", self.save_report, ""),
            (None, None, None),
            ("Documentation", self.open_docs, ""),
            ("Keyboard shortcuts", self.show_shortcuts, ""),
            ("About ectool2", self.about, ""),
            (None, None, None),
            ("Quit", self.quit, "Ctrl+Q"),
        ]:
            if text is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            item = Gtk.MenuItem(label=f"{text}" + (f"    ({accel})" if accel else ""))
            item.connect("activate", lambda _i, cb=cb: cb())
            menu.append(item)
        menu.show_all()
        menu_btn.set_popup(menu)
        hb.pack_end(menu_btn)

        self.pause_btn = Gtk.ToggleButton()
        self.pause_btn.set_tooltip_text("Auto-refresh (Ctrl+P)")
        self.pause_btn.set_active(self.config["auto_refresh"])
        self._update_pause_icon()
        self.pause_btn.connect("toggled", self._toggle_auto)
        hb.pack_end(self.pause_btn)

        refresh = W.button(None, self.refresh_current, icon="view-refresh-symbolic",
                           tooltip="Refresh (Ctrl+R / F5)")
        hb.pack_end(refresh)

        self.ro_label = Gtk.Label(label="READ-ONLY")
        self.ro_label.get_style_context().add_class("ec-readonly")
        self.ro_label.set_tooltip_text("Read-only mode: state-changing commands are blocked. "
                                       "Change in Preferences.")
        self.ro_label.set_no_show_all(True)
        hb.pack_start(self.ro_label)

    def _build_body(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        outer.pack_start(self.paned, True, True, 0)

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Search features (Ctrl+F)")
        self.search.set_margin_start(8)
        self.search.set_margin_end(8)
        self.search.set_margin_top(8)
        self.search.set_margin_bottom(4)
        self.search.connect("search-changed", lambda *_: self.listbox.invalidate_filter())
        self.search.connect("activate", self._search_activate)
        side.pack_start(self.search, False, False, 0)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = Gtk.ListBox()
        self.listbox.get_style_context().add_class("ec-sidebar")
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-selected", self._row_selected)
        self.listbox.connect("button-press-event", self._sidebar_click)
        self.listbox.set_filter_func(self._row_visible)
        self.listbox.set_header_func(self._row_header)
        self.rows = {}
        theme = Gtk.IconTheme.get_default()
        for cls in sorted(PANELS, key=lambda c: CATEGORIES.index(c.CATEGORY)):
            row = Gtk.ListBoxRow()
            row.panel_id = cls.ID
            box = Gtk.Box(spacing=10)
            icon = cls.ICON if theme.has_icon(cls.ICON) else "applications-system-symbolic"
            box.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU), False, False, 0)
            box.pack_start(W.label(cls.TITLE), True, True, 0)
            if cls.DANGER:
                warn = Gtk.Image.new_from_icon_name("dialog-warning-symbolic", Gtk.IconSize.MENU)
                warn.set_tooltip_text("Has actions that can power off the machine or change "
                                      "firmware state")
                warn.set_opacity(0.45)
                box.pack_end(warn, False, False, 0)
            row.set_tooltip_text(cls.SUMMARY)
            row.add(box)
            self.listbox.add(row)
            self.rows[cls.ID] = row
        sw.add(self.listbox)
        side.pack_start(sw, True, True, 0)
        self.hidden_note = W.label("", dim=True, wrap=True)
        self.hidden_note.set_margin_start(12)
        self.hidden_note.set_margin_bottom(8)
        btn = Gtk.LinkButton.new_with_label("", "Manage features…")
        btn.connect("activate-link", lambda *_: (self.manage_features(), True)[1])
        side.pack_start(Gtk.Separator(), False, False, 0)
        self.hidden_note.set_margin_top(6)
        side.pack_start(self.hidden_note, False, False, 0)
        side.pack_start(btn, False, False, 0)
        side.set_size_request(self.config["sidebar_width"], -1)
        self.paned.pack1(side, False, False)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.add_named(self._build_connect_page(), "_connect")
        self.paned.pack2(self.stack, True, False)

        status = Gtk.Box(spacing=8)
        status.get_style_context().add_class("ec-status")
        self.status_label = W.label("", dim=True)
        self.status_label.set_ellipsize(3)
        self.spinner = Gtk.Spinner()
        self.cmd_count = W.label("", dim=True)
        status.pack_start(self.status_label, True, True, 0)
        status.pack_end(self.cmd_count, False, False, 0)
        status.pack_end(self.spinner, False, False, 0)
        outer.pack_start(Gtk.Separator(), False, False, 0)
        outer.pack_start(status, False, False, 0)
        self.window.add(outer)

    def _build_connect_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_border_width(40)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        img = Gtk.Image.new_from_icon_name("dialog-warning-symbolic", Gtk.IconSize.DIALOG)
        box.pack_start(img, False, False, 0)
        self.connect_title = W.label("<span size='x-large' weight='bold'>Not connected</span>",
                                     markup=True, xalign=0.5)
        self.connect_text = W.label("", wrap=True, xalign=0.5, selectable=True)
        self.connect_text.set_justify(Gtk.Justification.CENTER)
        box.pack_start(self.connect_title, False, False, 0)
        box.pack_start(self.connect_text, False, False, 0)
        hints = W.label(
            "Permissions: install <tt>contrib/99-cros-ec.rules</tt> or run "
            "<tt>sudo -E ectool2</tt>. See docs/INSTALL.md.\n"
            "Driver: <tt>sudo modprobe cros_ec_lpcs</tt> (x86), then "
            "<tt>dmesg | grep -i cros</tt>.\n"
            "No EC: use Demo mode.",
            markup=True, wrap=True)
        box.pack_start(hints, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.set_halign(Gtk.Align.CENTER)
        row.pack_start(W.button("Retry", lambda: self.connect_ec(self.device_path or None),
                                suggested=True), False, False, 0)
        row.pack_start(W.button("Choose device…", self.choose_device), False, False, 0)
        row.pack_start(W.button("Demo mode", lambda: self.connect_ec(DEMO)), False, False, 0)
        box.pack_start(row, False, False, 0)
        return box

    def _build_accels(self):
        accel = Gtk.AccelGroup()
        self.window.add_accel_group(accel)

        def bind(key, cb):
            k, mods = Gtk.accelerator_parse(key)
            accel.connect(k, mods, 0, lambda *_: (cb(), True)[1])
        bind("<Control>r", self.refresh_current)
        bind("F5", self.refresh_current)
        bind("<Control>f", lambda: self.search.grab_focus())
        bind("<Control>h", self.manage_features)
        bind("<Control>p", lambda: self.pause_btn.set_active(not self.pause_btn.get_active()))
        bind("<Control>q", self.quit)
        bind("<Control>comma", self.preferences)
        bind("F1", self.panel_help)
        bind("<Control>l", lambda: self.select_panel("log"))
        bind("<Control>Page_Down", lambda: self._step_panel(1))
        bind("<Control>Page_Up", lambda: self._step_panel(-1))
        for i in range(1, 10):
            bind(f"<Alt>{i}", lambda i=i: self._nth_panel(i - 1))

    # ============================================================ connection
    def connect_ec(self, target, start_panel=None):
        """Open the EC.  target: device path, DEMO, or None = auto-detect."""
        self.worker.generation += 1
        for p in self.panels.values():
            self.stack.remove(p.widget)
            p.widget.destroy()
        self.panels.clear()
        self.current = None
        if self.transport:
            try:
                self.transport.close()
            except OSError:
                pass
        self.ec = self.transport = None
        self.support = {}
        try:
            if target == DEMO:
                self.transport = MockEC()
                self.device_path = None
            else:
                path = target or (find_devices() or ["/dev/cros_ec"])[0]
                self.device_path = path
                self.transport = CrosEcDevice(path)
            self.ec = ChromeEC(self.transport, read_only=self.config["read_only"])
        except EcError as e:
            self.connect_text.set_text(str(e))
            self.connect_title.set_markup("<span size='x-large' weight='bold'>"
                                          "Cannot talk to the EC</span>")
            self.stack.set_visible_child_name("_connect")
            self.header.set_subtitle("not connected")
            self.status(str(e), error=True)
            self.listbox.invalidate_filter()
            self._update_hidden_note()
            return
        self.header.set_subtitle(self.device_label)
        self.status(f"Connected to {self.device_label}. Detecting features…")
        self.worker.submit(self._probe_all, self._probed, lambda e: self.status(str(e), True))
        first = start_panel or self.config["start_panel"] or self.config["last_panel"] or "overview"
        if first not in PANELS_BY_ID:
            first = "overview"
        self.select_panel(first)
        self._restart_timer()
        self.worker.submit(self.ec.get_version, self._got_version, lambda e: None)

    def _got_version(self, v):
        self.header.set_subtitle(f"{self.device_label}, EC {v['rw'] if v['image'] != 'RO' else v['ro']}"
                                 f" ({v['image']})")

    def _probe_all(self):
        out = {}
        for cls in PANELS:
            try:
                out[cls.ID] = cls.probe(self.ec)
            except Exception:  # noqa: BLE001
                out[cls.ID] = None
        return out

    def _probed(self, support):
        self.support = support
        self.listbox.invalidate_filter()
        n = sum(1 for v in support.values() if v is not False)
        self.status(f"Connected to {self.device_label}: {n} of {len(PANELS)} features supported")
        self._update_hidden_note()
        row = self.listbox.get_selected_row()
        if row is None or not self._row_visible(row):
            self.select_panel("overview")

    @property
    def device_label(self):
        if isinstance(self.transport, MockEC):
            return "Demo mode (simulated EC)"
        if self.device_path:
            return f"{self.device_path} ({describe_device(self.device_path)})"
        return "not connected"

    @property
    def transport_label(self):
        if self.ec is None:
            return "n/a"
        return f"{self.transport.name}, max request {self.ec.max_request} B, " \
               f"max response {self.ec.max_response} B"

    # ============================================================== sidebar
    def is_visible(self, panel_id):
        if self.config.is_hidden(panel_id):
            return False
        if self.config["hide_unsupported"] and self.support.get(panel_id) is False:
            return False
        return True

    def _row_visible(self, row):
        pid = row.panel_id
        q = self.search.get_text().strip().lower()
        if q:
            cls = PANELS_BY_ID[pid]
            hay = f"{cls.TITLE} {cls.SUMMARY} {cls.CATEGORY} {cls.ID}".lower()
            return all(w in hay for w in q.split())   # search also finds hidden panels
        return self.is_visible(pid)

    def _row_header(self, row, before):
        if not self.config["sidebar_categories"]:
            row.set_header(None)
            return
        cat = PANELS_BY_ID[row.panel_id].CATEGORY
        if before is None or PANELS_BY_ID[before.panel_id].CATEGORY != cat:
            lab = W.label(cat.upper(), css=["ec-sidebar-header"])
            row.set_header(lab)
        else:
            row.set_header(None)

    def _update_hidden_note(self):
        hidden = [c for c in PANELS if not self.is_visible(c.ID)]
        if hidden:
            unsup = sum(1 for c in hidden if self.support.get(c.ID) is False
                        and not self.config.is_hidden(c.ID))
            parts = [f"{n} {what}" for n, what in ((unsup, "unsupported"),
                                                   (len(hidden) - unsup, "by choice")) if n]
            self.hidden_note.set_text(f"{len(hidden)} hidden: {', '.join(parts)}")
        else:
            self.hidden_note.set_text("")

    def _row_selected(self, _lb, row):
        if row is None:
            return
        self.show_panel(row.panel_id)

    def _search_activate(self, *_):
        for row in self.listbox.get_children():
            if row.get_child_visible() and self._row_visible(row):
                self.listbox.select_row(row)
                break

    def _sidebar_click(self, _w, event):
        if event.button != 3:
            return False
        row = self.listbox.get_row_at_y(int(event.y))
        if row is None:
            return False
        pid = row.panel_id
        menu = Gtk.Menu()
        hidden = self.config.is_hidden(pid)
        item = Gtk.MenuItem(label=("Show" if hidden else "Hide") +
                            f" \"{PANELS_BY_ID[pid].TITLE}\"")
        item.connect("activate", lambda *_: self.set_hidden(pid, not hidden))
        menu.append(item)
        m2 = Gtk.MenuItem(label="Manage features…")
        m2.connect("activate", lambda *_: self.manage_features())
        menu.append(m2)
        menu.show_all()
        menu.popup_at_pointer(event)
        return True

    def set_hidden(self, pid, hidden):
        self.config.set_hidden(pid, hidden)
        self.apply_visibility()

    def apply_visibility(self):
        """Save the config and re-filter the sidebar after visibility changes."""
        self.config.save()
        self.listbox.invalidate_filter()
        self.listbox.invalidate_headers()
        self._update_hidden_note()
        if self.current and not self.is_visible(self.current.ID):
            self.select_panel("overview" if self.is_visible("overview") else None)

    def select_panel(self, pid):
        if pid is None:
            for row in self.listbox.get_children():
                if self._row_visible(row):
                    pid = row.panel_id
                    break
        if pid in self.rows:
            self.listbox.select_row(self.rows[pid])
            self.show_panel(pid)

    def _visible_rows(self):
        return [r for r in self.listbox.get_children() if self._row_visible(r)]

    def _step_panel(self, delta):
        rows = self._visible_rows()
        cur = self.listbox.get_selected_row()
        if not rows:
            return
        i = rows.index(cur) if cur in rows else 0
        self.select_panel(rows[(i + delta) % len(rows)].panel_id)

    def _nth_panel(self, n):
        rows = self._visible_rows()
        if n < len(rows):
            self.select_panel(rows[n].panel_id)

    def show_panel(self, pid):
        if self.ec is None:
            self.stack.set_visible_child_name("_connect")
            return
        if self.current and self.current.ID == pid:
            return
        if self.current:
            self.current.on_hidden()
        panel = self.panels.get(pid)
        if panel is None:
            panel = PANELS_BY_ID[pid](self)
            self.panels[pid] = panel
            self.stack.add_named(panel.widget, pid)
        self.stack.set_visible_child_name(pid)
        self.current = panel
        self.config["last_panel"] = pid
        panel.on_shown()

    def open_raw(self, code):
        self.select_panel("raw")
        self.panels["raw"].set_command(code)

    # ============================================================ refreshing
    def _restart_timer(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = None
        if self.config["auto_refresh"]:
            self._timer = GLib.timeout_add(max(250, int(self.config["refresh_ms"])), self._tick)

    def _tick(self):
        if self.current and self.ec and self.window.get_visible():
            self.current.auto_tick()
        self.cmd_count.set_text(f"{len(self.ec.log.entries)} cmds" if self.ec else "")
        return True

    def _toggle_auto(self, btn):
        self.config["auto_refresh"] = btn.get_active()
        self._update_pause_icon()
        self._restart_timer()
        self.status("Auto-refresh " + ("on" if btn.get_active() else "paused"))

    def _update_pause_icon(self):
        icon = "media-playback-pause-symbolic" if self.pause_btn.get_active() else \
            "media-playback-start-symbolic"
        self.pause_btn.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))

    def refresh_current(self):
        if self.current:
            self.current._pending = False
            self.current.refresh_now()

    # ================================================================ status
    def status(self, text, error=False):
        self.status_label.set_text(text)
        self.status_label.set_tooltip_text(text)
        ctx = self.status_label.get_style_context()
        if error:
            ctx.remove_class("dim-label")
            ctx.add_class("error")
        else:
            ctx.remove_class("error")
            ctx.add_class("dim-label")

    def _busy_changed(self, n):
        if n:
            self.spinner.start()
        else:
            self.spinner.stop()

    def _unhandled(self, exc):
        self.status(W.describe_error(exc), error=True)

    # =============================================================== dialogs
    def manage_features(self):
        dlg = Gtk.Dialog(title="Manage features", transient_for=self.window, modal=True)
        dlg.set_default_size(760, 620)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        area = dlg.get_content_area()
        area.set_spacing(8)
        area.set_border_width(12)
        area.pack_start(W.label(
            "Unticked features are hidden from the sidebar. Search (Ctrl+F) still finds "
            "them. Changes are saved immediately.", wrap=True), False, False, 0)
        # columns: show, title, support, notes, panel id, is_panel, partially-shown
        store = Gtk.TreeStore(bool, str, str, str, str, bool, bool)
        cat_iters = {}
        for cat in CATEGORIES:
            cat_iters[cat] = store.append(None, [True, cat, "", "", "", False, False])
        for cls in PANELS:
            sup = self.support.get(cls.ID)
            sup_text = {True: "yes", False: "no", None: "?"}[sup] \
                if self.support else "not connected"
            store.append(cat_iters[cls.CATEGORY],
                         [not self.config.is_hidden(cls.ID), cls.TITLE, sup_text,
                          cls.SUMMARY,
                          cls.ID, True, False])

        def sync_categories():
            for cat, it in cat_iters.items():
                child = store.iter_children(it)
                vals = []
                while child:
                    vals.append(store[child][0])
                    child = store.iter_next(child)
                store[it][0] = all(vals)
                store[it][6] = any(vals) and not all(vals)

        view = Gtk.TreeView(model=store)
        tog = Gtk.CellRendererToggle()

        def toggled(_r, path):
            it = store.get_iter(path)
            new = not store[it][0]
            if store[it][5]:
                store[it][0] = new
                self.set_hidden(store[it][4], not new)
            else:
                store[it][0] = new
                child = store.iter_children(it)
                while child:
                    store[child][0] = new
                    self.config.set_hidden(store[child][4], not new)
                    child = store.iter_next(child)
                self.apply_visibility()
            sync_categories()
        tog.connect("toggled", toggled)
        view.append_column(Gtk.TreeViewColumn("Show", tog, active=0, inconsistent=6))
        r = Gtk.CellRendererText()
        col = Gtk.TreeViewColumn("Feature", r, text=1)
        view.append_column(col)
        view.append_column(Gtk.TreeViewColumn("Supported", Gtk.CellRendererText(), text=2))
        nr = Gtk.CellRendererText()
        nr.set_property("ellipsize", 3)
        notes = Gtk.TreeViewColumn("Description", nr, text=3)
        notes.set_expand(True)
        view.append_column(notes)
        view.expand_all()
        sync_categories()
        sw = Gtk.ScrolledWindow()
        sw.add(view)
        sw.set_shadow_type(Gtk.ShadowType.IN)
        area.pack_start(sw, True, True, 0)

        def preset(kind):
            for cls in PANELS:
                if kind == "all":
                    hide = False
                elif kind == "essentials":
                    hide = cls.ID not in ESSENTIALS
                elif kind == "nodanger":
                    hide = cls.DANGER or self.config.is_hidden(cls.ID)
                else:
                    hide = self.config.is_hidden(cls.ID)
                self.config.set_hidden(cls.ID, hide)
            self.apply_visibility()
            for cat, it in cat_iters.items():
                child = store.iter_children(it)
                while child:
                    store[child][0] = not self.config.is_hidden(store[child][4])
                    child = store.iter_next(child)
            sync_categories()

        unsup = Gtk.CheckButton(label="Also hide features my EC doesn't support")
        unsup.set_active(self.config["hide_unsupported"])

        def on_unsup(b):
            self.config["hide_unsupported"] = b.get_active()
            self.apply_visibility()
        unsup.connect("toggled", on_unsup)
        cats = Gtk.CheckButton(label="Group the sidebar by category")
        cats.set_active(self.config["sidebar_categories"])

        def on_cats(b):
            self.config["sidebar_categories"] = b.get_active()
            self.config.save()
            self.listbox.invalidate_headers()
        cats.connect("toggled", on_cats)
        area.pack_start(W.hbox(W.button("Show all", lambda: preset("all")),
                               W.button("Essentials only", lambda: preset("essentials")),
                               W.button("Hide risky features", lambda: preset("nodanger"))),
                        False, False, 0)
        area.pack_start(unsup, False, False, 0)
        area.pack_start(cats, False, False, 0)
        dlg.show_all()
        dlg.run()
        dlg.destroy()
        self.config.save()

    def preferences(self):
        dlg = Gtk.Dialog(title="Preferences", transient_for=self.window, modal=True)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        grid.set_border_width(16)
        dlg.get_content_area().add(grid)
        rows = []

        def add(label_text, widget, hint=""):
            n = len(rows)
            grid.attach(W.label(label_text), 0, n, 1, 1)
            grid.attach(widget, 1, n, 1, 1)
            if hint:
                h = W.label(hint, dim=True, wrap=True)
                h.set_max_width_chars(46)
                grid.attach(h, 2, n, 1, 1)
            rows.append(widget)

        interval = W.spin(250, 60000, self.config["refresh_ms"], step=250)
        add("Refresh interval (ms)", interval, "How often the visible panel re-reads the EC.")
        ro = Gtk.Switch()
        ro.set_active(self.config["read_only"])
        ro.set_halign(Gtk.Align.START)
        add("Read-only mode", ro, "Block every command that changes EC state.")
        conf = Gtk.Switch()
        conf.set_active(self.config["confirm_dangerous"])
        conf.set_halign(Gtk.Align.START)
        add("Confirm risky actions", conf, "Ask before reboot, cutoff, protection changes…")
        unit = W.combo([("C", "Celsius"), ("F", "Fahrenheit"), ("K", "Kelvin")])
        unit.set_active_id(self.config["temp_unit"])
        add("Temperature unit", unit, "Applies to panels opened afterwards.")
        start = W.combo([("", "Last used")] + [(c.ID, c.TITLE) for c in PANELS])
        start.set_active_id(self.config["start_panel"])
        add("Start on", start)
        pts = W.spin(30, 5000, self.config["graph_points"], step=30)
        add("Graph history (samples)", pts, "Samples kept per graph line.")
        dev = W.combo([("", "Auto-detect")] + [(d, f"{d} ({describe_device(d)})")
                                                for d in find_devices()])
        dev.set_active_id(self.config["device"] if self.config["device"] in find_devices() else "")
        add("Default device", dev)
        grid.attach(W.label(f"Settings file: {self.config.path}", dim=True, selectable=True),
                    0, len(rows) + 1, 3, 1)
        dlg.show_all()
        dlg.run()
        self.config["refresh_ms"] = int(interval.get_value())
        self.config["read_only"] = ro.get_active()
        self.config["confirm_dangerous"] = conf.get_active()
        self.config["temp_unit"] = unit.get_active_id() or "C"
        self.config["start_panel"] = start.get_active_id() or ""
        self.config["graph_points"] = int(pts.get_value())
        self.config["device"] = dev.get_active_id() or ""
        dlg.destroy()
        self.config.save()
        if self.ec:
            self.ec.read_only = self.config["read_only"]
        self.ro_label.set_visible(self.config["read_only"])
        self._restart_timer()
        self.status("Preferences saved")

    def choose_device(self):
        devices = find_devices()
        dlg = Gtk.Dialog(title="Choose EC device", transient_for=self.window, modal=True)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dlg.add_button("Connect", Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_border_width(14)
        box.set_spacing(8)
        group = None
        choices = []
        for d in devices + [DEMO]:
            text = "Demo mode (simulated EC)" if d == DEMO else f"{d} ({describe_device(d)})"
            rb = Gtk.RadioButton.new_with_label_from_widget(group, text)
            group = group or rb
            choices.append((d, rb))
            box.pack_start(rb, False, False, 0)
            if d == self.device_path or (d == DEMO and isinstance(self.transport, MockEC)):
                rb.set_active(True)
        if not devices:
            box.pack_start(W.label("No /dev/cros_* devices found on this machine.", dim=True),
                           False, False, 0)
        other = W.entry("", 30, placeholder="or type a path, e.g. /dev/cros_pd")
        box.pack_start(other, False, False, 0)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            target = other.get_text().strip() or next(d for d, rb in choices if rb.get_active())
            dlg.destroy()
            self.connect_ec(target)
        else:
            dlg.destroy()

    def panel_help(self):
        if self.current and self.current.help_button:
            self.current.help_button.set_active(True)

    def save_report(self):
        if not self.ec:
            return
        path = W.save_file_dialog(self.window, "Save EC report", "ec-report.json")
        if not path:
            return

        def work():
            rep = self.ec.report()
            rep["_device"] = self.device_label
            rep["_ectool2_version"] = __version__
            with open(path, "w", encoding="utf-8") as f:
                json.dump(rep, f, indent=2, default=lambda o: o.hex() if isinstance(o, bytes)
                          else str(o))
            return path
        self.worker.submit(work, lambda p: self.status(f"Report saved to {p}"),
                           lambda e: self.status(f"Report failed: {e}", True))

    def open_docs(self):
        d = docs_dir()
        if d:
            target = os.path.join(d, "INDEX.md")
            uri = "file://" + (target if os.path.exists(target) else d)
            try:
                Gtk.show_uri_on_window(self.window, uri, Gdk.CURRENT_TIME)
                return
            except GLib.Error:
                webbrowser.open(uri)
                return
        W.message(self.window, "Documentation",
                  "docs/ not found next to this copy of ectool2. "
                  "Panel help: the (?) button or F1.")

    def show_shortcuts(self):
        W.message(self.window, "Keyboard shortcuts",
                  "Ctrl+R / F5   refresh current panel\n"
                  "Ctrl+P        pause / resume auto-refresh\n"
                  "Ctrl+F        search features\n"
                  "Ctrl+H        manage (hide/show) features\n"
                  "Ctrl+,        preferences\n"
                  "F1            help for the current panel\n"
                  "Ctrl+L        command log\n"
                  "Ctrl+PgUp/PgDn  previous / next panel\n"
                  "Alt+1 to 9    jump to the n-th visible panel\n"
                  "Ctrl+Q        quit\n"
                  "Right-click a sidebar entry to hide it.")

    def about(self):
        dlg = Gtk.AboutDialog(transient_for=self.window, modal=True)
        dlg.set_program_name("ectool2")
        dlg.set_version(__version__)
        dlg.set_comments("A graphical control panel for the ChromeOS Embedded Controller "
                         "on Chromebooks running Linux.")
        dlg.set_logo_icon_name("computer")
        dlg.set_license_type(Gtk.License.BSD_3)
        dlg.run()
        dlg.destroy()

    # ================================================================= exit
    def _on_close(self, *_):
        self.quit()
        return True

    def quit(self):
        w, h = self.window.get_size()
        self.config["window_width"], self.config["window_height"] = w, h
        try:
            self.config.save()
        except OSError:
            pass
        if self.transport:
            self.transport.close()
        Gtk.main_quit()


def run(config, device=None, demo=False, read_only=None, start_panel=None):
    App(config, device=device, demo=demo, read_only=read_only, start_panel=start_panel)
    Gtk.main()
