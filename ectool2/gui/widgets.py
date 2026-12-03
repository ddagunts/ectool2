"""Reusable GTK widgets for panels."""

from __future__ import annotations

import collections
import math
import time

from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo

from ..transport import EcError, ReadOnlyError, is_unsupported

# ----------------------------------------------------------------- formatting
UNSUPPORTED_TEXT = "not supported by this EC"


def describe_error(exc) -> str:
    if is_unsupported(exc):
        return UNSUPPORTED_TEXT
    if isinstance(exc, ReadOnlyError):
        return "blocked: read-only mode"
    if isinstance(exc, EcError):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"


def fmt_temp(kelvin, unit: str = "C") -> str:
    if kelvin is None:
        return "n/a"
    if unit == "K":
        return f"{kelvin:.0f} K"
    c = kelvin - 273.15
    if unit == "F":
        return f"{c * 9 / 5 + 32:.0f} °F"
    return f"{c:.0f} °C"


def temp_from_display(value: float, unit: str) -> int:
    """Convert a displayed temperature back to Kelvin."""
    if unit == "K":
        return int(round(value))
    if unit == "F":
        value = (value - 32) * 5 / 9
    return int(round(value + 273.15))


def temp_to_display(kelvin: float, unit: str) -> float:
    if unit == "K":
        return kelvin
    c = kelvin - 273.15
    return c * 9 / 5 + 32 if unit == "F" else c


def fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d}d {h}h {m}m"
    if h:
        return f"{h}h {m}m {s}s"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def fmt_bytes(n: int) -> str:
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024 or unit == "GiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def hexdump(data: bytes, base: int = 0, width: int = 16) -> str:
    lines = []
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        hx = " ".join(f"{b:02x}" for b in chunk)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{base + off:08x}  {hx:<{width * 3}} {asc}")
    return "\n".join(lines) if lines else "(empty)"


# --------------------------------------------------------------------- layout
def label(text="", *, markup=False, xalign=0.0, wrap=False, dim=False, selectable=False,
          css=None) -> Gtk.Label:
    lab = Gtk.Label()
    if markup:
        lab.set_markup(text)
    else:
        lab.set_text(text)
    lab.set_xalign(xalign)
    if wrap:
        lab.set_line_wrap(True)
        lab.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        lab.set_max_width_chars(90)
        # A sensible minimum width keeps GTK's height-for-width estimate
        # (made at the minimum width) from ballooning to one word per line.
        lab.set_width_chars(min(len(text), 30) if not markup else 30)
    if dim:
        lab.get_style_context().add_class("dim-label")
    if selectable:
        lab.set_selectable(True)
    for c in (css or []):
        lab.get_style_context().add_class(c)
    return lab


def hbox(*children, spacing=6) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing)
    for c in children:
        box.pack_start(c, False, False, 0)
    return box


def vbox(*children, spacing=6) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for c in children:
        box.pack_start(c, False, False, 0)
    return box


def button(text, callback=None, *, danger=False, suggested=False, icon=None,
           tooltip=None) -> Gtk.Button:
    b = Gtk.Button(label=text) if text else Gtk.Button()
    if icon:
        b.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
        b.set_always_show_image(True)
    if danger:
        b.get_style_context().add_class("destructive-action")
    if suggested:
        b.get_style_context().add_class("suggested-action")
    if tooltip:
        b.set_tooltip_text(tooltip)
    if callback:
        b.connect("clicked", lambda *_: callback())
    return b


def spin(lo, hi, value=0, step=1, digits=0, width=8) -> Gtk.SpinButton:
    adj = Gtk.Adjustment(value=value, lower=lo, upper=hi, step_increment=step,
                         page_increment=step * 10)
    s = Gtk.SpinButton(adjustment=adj, digits=digits)
    s.set_width_chars(width)
    s.set_numeric(True)
    return s


def combo(items, active=0) -> Gtk.ComboBoxText:
    """items: list of str or (id, text)."""
    c = Gtk.ComboBoxText()
    for it in items:
        if isinstance(it, tuple):
            c.append(str(it[0]), it[1])
        else:
            c.append_text(it)
    if items:
        c.set_active(active)
    return c


def entry(text="", width=20, placeholder=None, mono=False) -> Gtk.Entry:
    e = Gtk.Entry()
    e.set_text(text)
    e.set_width_chars(width)
    if placeholder:
        e.set_placeholder_text(placeholder)
    if mono:
        e.get_style_context().add_class("monospace")
    return e


class Section(Gtk.Frame):
    """A titled card holding part of a panel."""

    def __init__(self, title: str, description: str | None = None):
        super().__init__()
        self.get_style_context().add_class("ec-section")
        self.set_shadow_type(Gtk.ShadowType.ETCHED_IN)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.set_border_width(12)
        head = label(f"<b>{GLib.markup_escape_text(title)}</b>", markup=True)
        outer.pack_start(head, False, False, 0)
        if description:
            outer.pack_start(label(description, wrap=True, dim=True), False, False, 0)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.pack_start(self.content, True, True, 0)
        self.status = label("", dim=True, wrap=True)
        self.status.set_no_show_all(True)
        outer.pack_start(self.status, False, False, 0)
        self.add(outer)

    def add_widget(self, w, expand=False):
        self.content.pack_start(w, expand, expand, 0)
        return w

    def set_status(self, text: str | None):
        if text:
            self.status.set_text(text)
            self.status.show()
        else:
            self.status.hide()


class KVGrid(Gtk.Grid):
    """Two-column key/value table that creates rows on demand."""

    def __init__(self):
        super().__init__(column_spacing=18, row_spacing=4)
        self.rows = {}

    def set(self, key: str, value, unit: str = "", tooltip: str | None = None):
        if key not in self.rows:
            k = label(key, dim=True)
            v = label("", selectable=True, wrap=True)
            v.set_width_chars(24)     # see label(): keeps height-for-width sane
            v.set_hexpand(True)
            n = len(self.rows)
            self.attach(k, 0, n, 1, 1)
            self.attach(v, 1, n, 1, 1)
            k.show()
            v.show()
            self.rows[key] = (k, v)
        k, v = self.rows[key]
        if isinstance(value, BaseException):
            text = describe_error(value)
            v.get_style_context().add_class("dim-label")
        else:
            v.get_style_context().remove_class("dim-label")
            if value is None:
                text = "n/a"
            elif isinstance(value, bool):
                text = "yes" if value else "no"
            else:
                text = f"{value}{(' ' + unit) if unit else ''}"
        if v.get_text() != text:
            v.set_text(text)
        if tooltip:
            k.set_tooltip_text(tooltip)
            v.set_tooltip_text(tooltip)

    def clear(self):
        for k, v in self.rows.values():
            k.destroy()
            v.destroy()
        self.rows = {}


class Table(Gtk.ScrolledWindow):
    """A list of rows (all strings) with sortable columns."""

    def __init__(self, columns, height=200, mono_cols=()):
        super().__init__()
        self.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.set_min_content_height(height)
        self.set_shadow_type(Gtk.ShadowType.IN)
        self.store = Gtk.ListStore(*([str] * len(columns)))
        self.view = Gtk.TreeView(model=self.store)
        self.view.set_enable_search(True)
        for i, title in enumerate(columns):
            r = Gtk.CellRendererText()
            if i in mono_cols:
                r.set_property("family", "monospace")
            col = Gtk.TreeViewColumn(title, r, text=i)
            col.set_resizable(True)
            col.set_sort_column_id(i)
            self.view.append_column(col)
        self.add(self.view)

    def set_rows(self, rows):
        sel = self.selected_index()
        self.store.clear()
        for row in rows:
            self.store.append([str(x) for x in row])
        if sel is not None and sel < len(self.store):
            self.view.get_selection().select_path(Gtk.TreePath(sel))

    def selected_index(self):
        model, it = self.view.get_selection().get_selected()
        if it is None:
            return None
        return model.get_path(it).get_indices()[0]

    def selected_row(self):
        model, it = self.view.get_selection().get_selected()
        if it is None:
            return None
        return [model.get_value(it, i) for i in range(model.get_n_columns())]


class TextLog(Gtk.ScrolledWindow):
    """Monospace read-only text area."""

    def __init__(self, height=260, wrap=False):
        super().__init__()
        self.set_min_content_height(height)
        self.set_shadow_type(Gtk.ShadowType.IN)
        self.view = Gtk.TextView()
        self.view.set_editable(False)
        self.view.set_monospace(True)
        self.view.set_left_margin(6)
        self.view.set_top_margin(4)
        if wrap:
            self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.buf = self.view.get_buffer()
        self.add(self.view)

    def set_text(self, text):
        self.buf.set_text(text)

    def get_text(self):
        return self.buf.get_text(self.buf.get_start_iter(), self.buf.get_end_iter(), False)

    def append(self, text, scroll=True):
        self.buf.insert(self.buf.get_end_iter(), text)
        if scroll:
            mark = self.buf.create_mark(None, self.buf.get_end_iter(), False)
            self.view.scroll_mark_onscreen(mark)
            self.buf.delete_mark(mark)


class BitField(Gtk.FlowBox):
    """Grid of check buttons for a bitmask; optionally read-only."""

    def __init__(self, names: dict, editable=False, columns=4):
        super().__init__()
        self.set_selection_mode(Gtk.SelectionMode.NONE)
        self.set_max_children_per_line(columns)
        self.set_min_children_per_line(1)
        self.set_homogeneous(True)
        self.checks = {}
        self._updating = False
        for bit, name in names.items():
            cb = Gtk.CheckButton(label=name)
            cb.set_sensitive(editable)
            cb.set_tooltip_text(f"bit {bit} (0x{1 << bit:X})")
            self.checks[bit] = cb
            self.add(cb)

    def set_value(self, value: int):
        self._updating = True
        for bit, cb in self.checks.items():
            cb.set_active(bool(value & (1 << bit)))
        self._updating = False

    def get_value(self) -> int:
        return sum(1 << bit for bit, cb in self.checks.items() if cb.get_active())


# ---------------------------------------------------------------------- dialogs
def confirm(parent, title: str, text: str, ok_label="Continue", danger=True) -> bool:
    dlg = Gtk.MessageDialog(transient_for=parent, modal=True,
                            message_type=Gtk.MessageType.WARNING if danger else Gtk.MessageType.QUESTION,
                            buttons=Gtk.ButtonsType.NONE, text=title)
    dlg.format_secondary_text(text)
    dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = dlg.add_button(ok_label, Gtk.ResponseType.OK)
    if danger:
        ok.get_style_context().add_class("destructive-action")
    dlg.set_default_response(Gtk.ResponseType.CANCEL)
    resp = dlg.run()
    dlg.destroy()
    return resp == Gtk.ResponseType.OK


def ask_text(parent, title: str, prompt: str, initial: str = "") -> str | None:
    """Small modal dialog asking for one line of text. None if cancelled."""
    dlg = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dlg.add_button("OK", Gtk.ResponseType.OK)
    dlg.set_default_response(Gtk.ResponseType.OK)
    area = dlg.get_content_area()
    area.set_border_width(12)
    area.set_spacing(8)
    area.pack_start(label(prompt), False, False, 0)
    ent = Gtk.Entry(text=initial, activates_default=True, width_chars=32)
    area.pack_start(ent, False, False, 0)
    dlg.show_all()
    ok = dlg.run() == Gtk.ResponseType.OK
    text = ent.get_text().strip()
    dlg.destroy()
    return text if ok and text else None


def message(parent, title: str, text: str = "", error=False):
    dlg = Gtk.MessageDialog(transient_for=parent, modal=True,
                            message_type=Gtk.MessageType.ERROR if error else Gtk.MessageType.INFO,
                            buttons=Gtk.ButtonsType.CLOSE, text=title)
    if text:
        dlg.format_secondary_text(text)
    dlg.run()
    dlg.destroy()


def save_file_dialog(parent, title, filename) -> str | None:
    dlg = Gtk.FileChooserDialog(title=title, parent=parent, action=Gtk.FileChooserAction.SAVE)
    dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.ACCEPT)
    dlg.set_do_overwrite_confirmation(True)
    dlg.set_current_name(filename)
    path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.ACCEPT else None
    dlg.destroy()
    return path


# ----------------------------------------------------------------------- graph
# Categorical palette, fixed slot order (validated for colour-vision
# deficiency on adjacent pairs; light and dark steps of the same eight hues).
PALETTE_LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2",
                 "#ec4647"]
PALETTE_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef",
                "#eb6263"]


def _hex(c):
    return tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _nice_ticks(lo, hi, count=4):
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / count
    mag = 10 ** math.floor(math.log10(raw))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=raw)
    start = math.floor(lo / step) * step
    ticks = []
    v = start
    while v <= hi + step * 0.5:
        ticks.append(v)
        v += step
    return ticks


class Graph(Gtk.DrawingArea):
    """Live time-series line chart (one y-axis, several series).

    Series keep their colour slot for their whole life (colour follows the
    entity, not its rank).  Hover shows a crosshair with every series' value.
    """

    def __init__(self, unit: str = "", height: int = 170, points: int = 300,
                 y_min: float | None = None, fmt="{:.0f}"):
        super().__init__()
        self.unit = unit
        self.points = points
        self.y_min = y_min
        self.fmt = fmt
        self.series = collections.OrderedDict()   # name -> deque[(t, v)]
        self.slots = {}                           # name -> palette slot
        self.hover_x = None
        self.set_size_request(-1, height)
        self.set_hexpand(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self._draw)
        self.connect("motion-notify-event", self._motion)
        self.connect("leave-notify-event", self._leave)

    def add(self, name: str, value, t: float | None = None):
        if value is None:
            return
        if name not in self.series:
            self.series[name] = collections.deque(maxlen=self.points)
            self.slots[name] = len(self.slots) % len(PALETTE_LIGHT)
        self.series[name].append((t or time.monotonic(), float(value)))

    def commit(self):
        self.queue_draw()

    def clear(self):
        self.series.clear()
        self.slots.clear()
        self.queue_draw()

    def _motion(self, _w, ev):
        self.hover_x = ev.x
        self.queue_draw()

    def _leave(self, *_):
        self.hover_x = None
        self.queue_draw()

    def _draw(self, widget, cr):
        alloc = widget.get_allocation()
        w, h = alloc.width, alloc.height
        ctx = widget.get_style_context()
        fg = ctx.get_color(Gtk.StateFlags.NORMAL)
        dark = (0.299 * fg.red + 0.587 * fg.green + 0.114 * fg.blue) > 0.5
        palette = PALETTE_DARK if dark else PALETTE_LIGHT
        layout = widget.create_pango_layout("")
        font = Pango.FontDescription.from_string("Sans 8")
        layout.set_font_description(font)

        def text(x, y, s, alpha=0.65, align="left"):
            layout.set_text(s, -1)
            tw, th = layout.get_pixel_size()
            if align == "right":
                x -= tw
            elif align == "center":
                x -= tw / 2
            cr.set_source_rgba(fg.red, fg.green, fg.blue, alpha)
            cr.move_to(x, y)
            PangoCairo.show_layout(cr, layout)
            return tw, th

        # Legend (always shown for >= 2 series; one series is named by its section).
        legend_h = 0
        names = list(self.series)
        if len(names) >= 2:
            x = 8
            for name in names:
                pts = self.series[name]
                last = self.fmt.format(pts[-1][1]) if pts else "n/a"
                label_text = f"{name}  {last}{self.unit and ' ' + self.unit}"
                layout.set_text(label_text, -1)
                tw, th = layout.get_pixel_size()
                if x + tw + 24 > w and x > 8:
                    x = 8
                    legend_h += th + 4
                cr.set_source_rgb(*_hex(palette[self.slots[name]]))
                cr.rectangle(x, legend_h + 4, 12, 3)
                cr.fill()
                text(x + 16, legend_h, label_text, alpha=0.85)
                x += tw + 32
            layout.set_text("Ag", -1)
            legend_h += layout.get_pixel_size()[1] + 6

        left, right, top, bottom = 46, 10, legend_h + 6, 18
        pw, ph = w - left - right, h - top - bottom
        if pw < 20 or ph < 20:
            return
        allpts = [p for s in self.series.values() for p in s]
        if not allpts:
            text(left + pw / 2, top + ph / 2 - 6, "waiting for data…", align="center")
            return
        now = time.monotonic()
        t0 = min(p[0] for p in allpts)
        span = max(now - t0, 10.0)
        vals = [p[1] for p in allpts]
        lo, hi = min(vals), max(vals)
        if self.y_min is not None:          # always include this floor (e.g. 0 RPM)
            lo = min(lo, self.y_min)
        pad = max((hi - lo) * 0.1, 1.0)
        lo, hi = lo - pad, hi + pad
        if self.y_min is not None:
            lo = max(lo, self.y_min)
        ticks = _nice_ticks(lo, hi)
        lo, hi = min(lo, ticks[0]), max(hi, ticks[-1])

        def X(t):
            return left + pw * (1 - (now - t) / span)

        def Y(v):
            return top + ph * (1 - (v - lo) / (hi - lo))

        # Grid + y labels (recessive).
        cr.set_line_width(1)
        for tv in ticks:
            y = round(Y(tv)) + 0.5
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.10)
            cr.move_to(left, y)
            cr.line_to(left + pw, y)
            cr.stroke()
            text(left - 6, y - 7, self.fmt.format(tv), align="right")
        # Time labels.
        text(left, top + ph + 3, f"-{fmt_duration(span)}")
        text(left + pw, top + ph + 3, "now", align="right")

        # Lines.
        cr.set_line_width(2)
        cr.set_line_join(1)  # round
        cr.set_line_cap(1)
        for name, pts in self.series.items():
            if not pts:
                continue
            cr.set_source_rgb(*_hex(palette[self.slots[name]]))
            for i, (t, v) in enumerate(pts):
                (cr.move_to if i == 0 else cr.line_to)(X(t), Y(v))
            if len(pts) == 1:
                cr.arc(X(pts[0][0]), Y(pts[0][1]), 3, 0, 2 * math.pi)
                cr.fill()
            else:
                cr.stroke()

        # Hover crosshair + tooltip.
        if self.hover_x is not None and left <= self.hover_x <= left + pw:
            t_hover = now - (1 - (self.hover_x - left) / pw) * span
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.35)
            cr.set_line_width(1)
            cr.move_to(round(self.hover_x) + 0.5, top)
            cr.line_to(round(self.hover_x) + 0.5, top + ph)
            cr.stroke()
            rows = [f"-{fmt_duration(now - t_hover)}"]
            dots = []
            for name, pts in self.series.items():
                if not pts:
                    continue
                t, v = min(pts, key=lambda p: abs(p[0] - t_hover))
                rows.append(f"{name}: {self.fmt.format(v)}{self.unit and ' ' + self.unit}")
                dots.append((X(t), Y(v), palette[self.slots[name]]))
            for x, y, col in dots:
                bg = ctx.get_background_color(Gtk.StateFlags.NORMAL)
                cr.set_source_rgba(bg.red, bg.green, bg.blue, 1)
                cr.arc(x, y, 5, 0, 2 * math.pi)
                cr.fill()
                cr.set_source_rgb(*_hex(col))
                cr.arc(x, y, 4, 0, 2 * math.pi)
                cr.fill()
            layout.set_text("\n".join(rows), -1)
            tw, th = layout.get_pixel_size()
            bx = self.hover_x + 10 if self.hover_x + 10 + tw + 12 < w else self.hover_x - tw - 22
            by = top + 4
            if dark:
                cr.set_source_rgba(0.95, 0.95, 0.95, 0.92)
            else:
                cr.set_source_rgba(0.1, 0.1, 0.1, 0.88)
            cr.rectangle(bx, by, tw + 12, th + 8)
            cr.fill()
            if dark:
                cr.set_source_rgb(0.1, 0.1, 0.1)
            else:
                cr.set_source_rgb(1, 1, 1)
            cr.move_to(bx + 6, by + 4)
            PangoCairo.show_layout(cr, layout)
