"""Lighting panels: keyboard backlight / PWM, RGB keyboard, LEDs, lightbar."""

from __future__ import annotations

from gi.repository import GLib, Gdk, Gtk

from ... import protocol as P
from ..panel import Panel
from .. import widgets as W


class KbdLight(Panel):
    ID = "kbdlight"
    TITLE = "Keyboard Backlight & PWM"
    CATEGORY = "Lighting"
    ICON = "keyboard-brightness-symbolic"
    SUMMARY = "Keyboard backlight brightness and raw PWM channels."
    COMMANDS = (P.EC_CMD_PWM_GET_KEYBOARD_BACKLIGHT, P.EC_CMD_PWM_GET_DUTY)
    HELP = """<b>Keyboard Backlight &amp; PWM</b>

Backlight 0-100 %. The OS (<tt>chromeos::kbd_backlight</tt>) may override it.

<b>PWM channels</b> (EC_CMD_PWM_GET/SET_DUTY): raw duty 0-65535.
Type 1 keyboard light, 2 display light, 0 generic (board-specific index)."""

    def build(self):
        sec = self.section("Keyboard backlight")
        self.kv = sec.add_widget(W.KVGrid())
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.scale.set_size_request(320, -1)
        self.scale.set_value_pos(Gtk.PositionType.RIGHT)
        self._timer = None
        self._updating = False     # True while we set the slider from EC data
        self.scale.connect("value-changed", self.on_scale)
        presets = [W.button(f"{p}%", lambda p=p: self.scale.set_value(p))
                   for p in (0, 25, 50, 75, 100)]
        sec.add_widget(W.hbox(self.scale, *presets))
        pwm = self.section("PWM channels")
        self.ptype = W.combo(["0 generic", "1 keyboard light", "2 display light"], 1)
        self.pidx = W.spin(0, 15, 0)
        self.pduty = W.spin(0, 65535, 0, step=256)
        self.pout = W.label("", selectable=True)
        pwm.add_widget(W.hbox(W.label("Type"), self.ptype, W.label("Index"), self.pidx,
                              W.button("Read", self.pwm_read), self.pout))
        pwm.add_widget(W.hbox(W.label("Duty (0-65535)"), self.pduty,
                              W.button("Write", self.pwm_write)))

    def refresh(self):
        self.fetch({"kb": self.ec.kb_backlight}, self.update)

    def update(self, r):
        kb = r.value_or_error("kb")
        if isinstance(kb, dict):
            self.kv.set("Brightness", kb["percent"], "%")
            self.kv.set("Enabled", kb["enabled"])
            if self._timer is None and not self.scale.has_focus():
                self._updating = True
                self.scale.set_value(kb["percent"])
                self._updating = False
        else:
            self.kv.set("Backlight", kb)

    def on_scale(self, _w):
        if self._updating:
            return
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(150, self._apply)

    def _apply(self):
        self._timer = None
        pct = int(self.scale.get_value())
        self.action(lambda: self.ec.kb_backlight_set(pct))
        return False

    def pwm_read(self):
        t, i = self.ptype.get_active(), int(self.pidx.get_value())
        self.call(lambda: self.ec.pwm_get_duty(t, i),
                  lambda d: (self.pout.set_text(f"{d} ({100 * d / 65535:.1f} %)"),
                             self.pduty.set_value(d)))

    def pwm_write(self):
        t, i, d = self.ptype.get_active(), int(self.pidx.get_value()), int(self.pduty.get_value())
        self.action(lambda: self.ec.pwm_set_duty(t, i, d), success="PWM duty written")


def _rgba(color):
    r, g, b = color
    return Gdk.RGBA(r / 255, g / 255, b / 255, 1)


def _rgb(button):
    c = button.get_rgba()
    return tuple(int(round(v * 255)) for v in (c.red, c.green, c.blue))


def _color_button(color, title):
    cb = Gtk.ColorButton.new_with_rgba(_rgba(color))
    cb.set_title(title)
    return cb


class RgbKeyboard(Panel):
    ID = "rgbkbd"
    TITLE = "RGB Keyboard"
    CATEGORY = "Lighting"
    ICON = "input-keyboard-symbolic"
    SUMMARY = "RGB keyboard colours: whole keyboard, lighting zones, single keys, demos."
    COMMANDS = (P.EC_CMD_RGBKBD, P.EC_CMD_RGBKBD_SET_COLOR)
    AUTO_REFRESH = False
    HELP = """<b>RGB Keyboard</b>

Chromebooks with an RGB keyboard (EC_CMD_RGBKBD, RGBKBD_SET_COLOR).
<b>Per-key</b> keyboards (e.g. Vell) colour each key; <b>4-zone</b> keyboards
(e.g. Taniks 40 LEDs, Osiris 12, Mithrax 4) colour 4 zones, left to right.

The EC cannot report colours: the swatches show what this panel last
sent. Colours last until the EC reboots or resets the keyboard; on ChromeOS
the rgbkbd daemon may repaint them.

<b>Brightness</b> is the keyboard backlight (0 % = dark whatever the colour).
<b>Layout</b>: the type the EC reports; override it if detection fails.
<b>Key / LED ids</b> start at 1. Ids the board doesn't map are ignored.
<b>Scale</b>: per-LED R/G/B current scale (colour calibration), 255 = full.
Not stored; lost on EC reboot.
<b>Demo</b>: EC animation; any colour command stops it."""

    LAYOUTS = [("auto", "Auto (detected)")] + [
        (str(t), P.RGBKBD_TYPES[t]) for t in P.RGBKBD_ZONES]

    def build(self):
        self.detected = P.RGBKBD_TYPE_UNKNOWN
        self.kb_type = None          # layout in use (None until first refresh)
        self.zone_colors = {}
        self.zone_buttons = []

        sec = self.section("Keyboard", "The EC cannot report colours; swatches show "
                                       "what was last sent from here.")
        self.kv = sec.add_widget(W.KVGrid())
        self.layout = W.combo(self.LAYOUTS, 0)
        self.layout.connect("changed", lambda _c: self._set_layout())
        sec.add_widget(W.hbox(W.label("Layout"), self.layout))
        self.bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.bright.set_size_request(260, -1)
        self.bright.set_value_pos(Gtk.PositionType.RIGHT)
        self._bright_timer = None
        self._updating = False
        self.bright.connect("value-changed", self._on_bright)
        sec.add_widget(W.hbox(W.label("Brightness %"), self.bright))

        allk = self.section("Whole keyboard", "One colour for every key. Lasts until "
                                              "changed or EC reboot.")
        self.all_color = _color_button((0xFF, 0xFF, 0xD2), "Keyboard colour")
        allk.add_widget(W.hbox(
            self.all_color,
            W.button("Apply", lambda: self._clear(_rgb(self.all_color)), suggested=True),
            W.button("White", lambda: self._clear((0xFF, 0xFF, 0xD2))),
            W.button("Rainbow", self._rainbow),
            W.button("Off", lambda: self._clear((0, 0, 0)))))

        self.zone_sec = self.section("Lighting zones", "Picking a colour applies that zone. "
                                                       "Zones run left to right.")
        self.zone_box = W.hbox(spacing=8)
        self.zone_sec.add_widget(self.zone_box)

        key = self.section("Single key / LED", "Id 1-127: per-key keyboards use key ids, "
                                               "zoned keyboards LED ids.")
        self.key_id = W.spin(1, P.RGBKBD_MAX_KEY_COUNT - 1, 1)
        self.key_name = W.label("", dim=True)
        self.key_id.connect("value-changed", lambda _s: self._show_key_name())
        self.key_color = _color_button((0xFF, 0xFF, 0xFF), "Key colour")
        key.add_widget(W.hbox(W.label("Id"), self.key_id, self.key_color,
                              W.button("Set colour", self._set_key), self.key_name))
        self.scale = [W.spin(0, 255, 255, width=4) for _ in range(3)]
        key.add_widget(W.hbox(W.label("Scale R"), self.scale[0], W.label("G"), self.scale[1],
                              W.label("B"), self.scale[2],
                              W.button("Set scale", self._set_scale,
                                       tooltip="Per-LED current scale (colour calibration)")))

        demo = self.section("Demo", "Built-in EC animation. Runs until Off or a colour change.")
        self.demo = W.combo(P.RGBKBD_DEMOS, 1)
        demo.add_widget(W.hbox(self.demo, W.button("Run", lambda: self.action(
            lambda: self.ec.rgbkbd_demo(self.demo.get_active()),
            success=f"RGB demo: {self.demo.get_active_text()}"))))

    # --- reading ---------------------------------------------------------------
    def refresh(self):
        self.fetch({"cfg": self.ec.rgbkbd_config, "kb": self.ec.kb_backlight}, self.update)

    def update(self, r):
        cfg = r.value_or_error("cfg")
        if isinstance(cfg, dict):
            self.detected = cfg["type"]
            self.kv.set("Type", f"{cfg['name']} (type {cfg['type']})")
            if cfg["zones"]:
                self.kv.set("Zones", len(cfg["zones"]))
                per_key = cfg["type"] == P.RGBKBD_TYPE_PER_KEY
                self.kv.set("Keys in zones" if per_key else "LEDs", cfg["leds"])
        else:
            self.detected = P.RGBKBD_TYPE_UNKNOWN
            self.kv.set("Type", W.describe_error(cfg))
        kb = r.value_or_error("kb")
        if isinstance(kb, dict):
            self.kv.set("Backlight", f"{kb['percent']} %" + ("" if kb["enabled"] else ", off"))
            if self._bright_timer is None and not self.bright.has_focus():
                self._updating = True
                self.bright.set_value(kb["percent"])
                self._updating = False
        else:
            self.kv.set("Backlight", W.describe_error(kb))
        self._set_layout()

    def _set_layout(self):
        lid = self.layout.get_active_id()
        kb_type = self.detected if lid in (None, "auto") else int(lid)
        if kb_type == self.kb_type:
            return
        self.kb_type = kb_type
        for child in self.zone_box.get_children():
            child.destroy()
        zones = P.RGBKBD_ZONES.get(kb_type, [])
        if not zones:
            self.zone_box.pack_start(W.label(
                "Keyboard layout unknown: choose one under Layout to use zones.", dim=True),
                False, False, 0)
        palette = P.RGBKBD_RAINBOW_5 if len(zones) == 5 else P.RGBKBD_RAINBOW_4
        self.zone_buttons = []
        for i, keys in enumerate(zones):
            cb = _color_button(self.zone_colors.get(i, palette[i % len(palette)]),
                               f"Zone {i + 1}")
            cb.set_tooltip_text(f"Zone {i + 1}: ids {', '.join(map(str, keys))}")
            cb.connect("color-set", lambda b, i=i: self._set_zones({i: _rgb(b)}))
            self.zone_buttons.append(cb)
            self.zone_box.pack_start(W.vbox(W.label(f"Zone {i + 1}", xalign=0.5), cb, spacing=2),
                                     False, False, 0)
        if zones:
            apply_all = W.button("Apply all zones", lambda: self._set_zones(
                {i: _rgb(b) for i, b in enumerate(self.zone_buttons)}), suggested=True)
            apply_all.set_valign(Gtk.Align.END)
            self.zone_box.pack_start(apply_all, False, False, 12)
        self.zone_box.show_all()
        self._show_key_name()

    def _show_key_name(self):
        name = ""
        if self.kb_type == P.RGBKBD_TYPE_PER_KEY:
            name = P.RGBKBD_KEY_NAMES.get(int(self.key_id.get_value()), "")
        self.key_name.set_text(name)

    # --- writing ---------------------------------------------------------------
    def _clear(self, color):
        self.all_color.set_rgba(_rgba(color))
        self.action(lambda: self.ec.rgbkbd_clear(color), success="Keyboard colour set")

    def _set_zones(self, colors):
        kb_type = self.kb_type
        self.zone_colors.update(colors)
        names = ", ".join(str(i + 1) for i in sorted(colors))
        self.action(lambda: self.ec.rgbkbd_set_zones(kb_type, colors),
                    success=f"Zone {names} set" if len(colors) == 1 else "Zones set")

    def _rainbow(self):
        zones = P.RGBKBD_ZONES.get(self.kb_type)
        if not zones:
            self.app.status("Choose a keyboard layout first", error=True)
            return
        palette = P.RGBKBD_RAINBOW_5 if len(zones) == 5 else P.RGBKBD_RAINBOW_4
        colors = {i: palette[i % len(palette)] for i in range(len(zones))}
        for i, b in enumerate(self.zone_buttons):
            b.set_rgba(_rgba(colors[i]))
        self._set_zones(colors)

    def _set_key(self):
        key, color = int(self.key_id.get_value()), _rgb(self.key_color)
        self.action(lambda: self.ec.rgbkbd_set_color(key, [color]), success=f"Key {key} set")

    def _set_scale(self):
        key = int(self.key_id.get_value())
        scale = tuple(int(s.get_value()) for s in self.scale)
        self.action(lambda: self.ec.rgbkbd_set_scale(key, scale), success=f"Key {key} scale set")

    def _on_bright(self, _w):
        if self._updating:
            return
        if self._bright_timer:
            GLib.source_remove(self._bright_timer)
        self._bright_timer = GLib.timeout_add(150, self._apply_bright)

    def _apply_bright(self):
        self._bright_timer = None
        pct = int(self.bright.get_value())
        self.action(lambda: self.ec.kb_backlight_set(pct))
        return False


class Leds(Panel):
    ID = "leds"
    TITLE = "LEDs"
    CATEGORY = "Lighting"
    ICON = "display-brightness-symbolic"
    SUMMARY = "Battery, power and side LEDs. Manual colour or auto."
    COMMANDS = (P.EC_CMD_LED_CONTROL,)
    AUTO_REFRESH = False
    HELP = """<b>LEDs</b>

Supported colours and brightness range per LED.
<b>Set</b>: manual colour until Auto or EC reboot.
<b>Auto</b>: return control to the EC.
Missing LEDs are listed as not present."""

    def build(self):
        self.grid_sec = self.section("LEDs")
        self.rows_box = W.vbox(spacing=10)
        self.grid_sec.add_widget(self.rows_box)
        self.built = False

    def refresh(self):
        ec = self.ec

        def work():
            caps = {}
            for i, _name in enumerate(P.LED_IDS):
                try:
                    caps[i] = ec.led_query(i)
                except Exception as e:  # noqa: BLE001
                    caps[i] = e
            return caps
        self.call(work, self.update)

    def update(self, caps):
        for child in self.rows_box.get_children():
            child.destroy()
        for i, name in enumerate(P.LED_IDS):
            c = caps[i]
            if not isinstance(c, dict) or not any(c.values()):
                why = "not present" if not isinstance(c, dict) else "no colours"
                self.rows_box.pack_start(W.hbox(W.label(f"<b>{name}</b>", markup=True),
                                                W.label(why, dim=True)), False, False, 0)
                continue
            colors = [col for col, mx in c.items() if mx]
            combo = W.combo(colors, 0)
            level = W.spin(0, 255, 0)
            level.set_value(c[colors[0]])

            def on_color(cb, level=level, c=c):
                col = cb.get_active_text()
                if col:
                    level.get_adjustment().set_upper(c[col])
                    level.set_value(c[col])
            combo.connect("changed", on_color)
            caps_text = ", ".join(f"{col} (max {c[col]})" for col in colors)
            row = W.hbox(
                W.label(f"<b>{name}</b>", markup=True), W.label(caps_text, dim=True),
                combo, level,
                W.button("Set", lambda i=i, combo=combo, level=level: self.action(
                    lambda: self.ec.led_set(i, {combo.get_active_text(): int(level.get_value())}),
                    success=f"{P.LED_IDS[i]} LED set")),
                W.button("Off", lambda i=i: self.action(lambda: self.ec.led_set(i, {}))),
                W.button("Auto", lambda i=i: self.action(lambda: self.ec.led_auto(i),
                                                          success=f"{P.LED_IDS[i]} LED automatic"),
                         suggested=True), spacing=10)
            self.rows_box.pack_start(row, False, False, 0)
        self.rows_box.show_all()


class Lightbar(Panel):
    ID = "lightbar"
    TITLE = "Lightbar"
    CATEGORY = "Lighting"
    ICON = "weather-clear-symbolic"
    SUMMARY = "Four-segment lightbar (Chromebook Pixel)."
    COMMANDS = (P.EC_CMD_LIGHTBAR_CMD,)
    HELP = """<b>Lightbar</b>

Chromebook Pixel 2013 (link) and 2015 (samus) only.
<b>Sequence</b>: built-in animation (S0, S3, STOP, KONAMI, ...).
<b>Segment colours</b>: direct RGB per segment. Stop the sequence first,
or it repaints them."""

    def build(self):
        sec = self.section("State")
        self.kv = sec.add_widget(W.KVGrid())
        ctl = self.section("Control")
        ctl.add_widget(W.hbox(
            W.button("On", lambda: self.action(lambda: self.ec.lightbar_power(True))),
            W.button("Off", lambda: self.action(lambda: self.ec.lightbar_power(False))),
            W.button("Re-init", lambda: self.action(self.ec.lightbar_init))))
        self.bright = W.spin(0, 255, 128)
        ctl.add_widget(W.hbox(W.label("Brightness"), self.bright, W.button(
            "Set", lambda: self.action(lambda: self.ec.lightbar_set_brightness(
                int(self.bright.get_value()))))))
        self.seq = W.combo(P.LIGHTBAR_SEQUENCES, 3)
        ctl.add_widget(W.hbox(W.label("Sequence"), self.seq, W.button(
            "Run", lambda: self.action(lambda: self.ec.lightbar_set_seq(self.seq.get_active())))))
        ctl.add_widget(W.hbox(W.label("Demo mode"),
                              W.button("On", lambda: self.action(lambda: self.ec.lightbar_set_demo(True))),
                              W.button("Off", lambda: self.action(lambda: self.ec.lightbar_set_demo(False)))))
        seg = self.section("Segment colours")
        self.colors = []
        row = Gtk.Box(spacing=8)
        for i in range(4):
            cb = Gtk.ColorButton()
            cb.set_title(f"Segment {i}")
            self.colors.append(cb)
            row.pack_start(W.label(f"#{i}"), False, False, 0)
            row.pack_start(cb, False, False, 0)
        row.pack_start(W.button("Apply colours", self.apply_colors), False, False, 12)
        row.pack_start(W.button("Read", self.read_colors), False, False, 0)
        seg.add_widget(row)

    def refresh(self):
        ec = self.ec
        self.fetch({"ver": ec.lightbar_version, "bright": ec.lightbar_brightness,
                    "seq": ec.lightbar_seq, "demo": ec.lightbar_demo}, self.update)

    def update(self, r):
        v = r.value_or_error("ver")
        self.kv.set("Version", f"{v['num']} (flags 0x{v['flags']:X})" if isinstance(v, dict) else v)
        self.kv.set("Brightness", r.value_or_error("bright"))
        s = r.value_or_error("seq")
        self.kv.set("Sequence", (P.LIGHTBAR_SEQUENCES[s] if s < len(P.LIGHTBAR_SEQUENCES)
                                 else str(s)) if isinstance(s, int) else s)
        self.kv.set("Demo mode", r.value_or_error("demo"))

    def read_colors(self):
        def work():
            return [self.ec.lightbar_get_rgb(i) for i in range(4)]

        def show(cols):
            for cb, (r, g, b) in zip(self.colors, cols):
                cb.set_rgba(Gdk.RGBA(r / 255, g / 255, b / 255, 1))
        self.call(work, show)

    def apply_colors(self):
        vals = []
        for cb in self.colors:
            c = cb.get_rgba()
            vals.append((int(c.red * 255), int(c.green * 255), int(c.blue * 255)))

        def work():
            for i, (r, g, b) in enumerate(vals):
                self.ec.lightbar_set_rgb(i, r, g, b)
        self.action(work, success="Lightbar colours set")
