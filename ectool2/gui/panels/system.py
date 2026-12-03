"""System panels: overview, identity, uptime, feature flags."""

from __future__ import annotations

from gi.repository import GLib, Gtk

from ... import protocol as P
from ..panel import Panel
from .. import widgets as W


class Tile(Gtk.Box):
    """Headline number with a caption (used on the overview)."""

    def __init__(self, caption):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.get_style_context().add_class("ec-tile")
        self.set_size_request(170, -1)
        self.value = W.label("n/a", markup=True)
        self.caption = W.label(caption, css=["ec-tile-caption"])
        self.detail = W.label("", dim=True, wrap=True)
        for w in (self.caption, self.value, self.detail):
            self.pack_start(w, False, False, 0)

    def set(self, value, detail=""):
        self.value.set_markup(f"<span size='xx-large' weight='bold'>"
                              f"{GLib.markup_escape_text(str(value))}</span>")
        self.detail.set_text(detail)


class Overview(Panel):
    ID = "overview"
    TITLE = "Overview"
    CATEGORY = "System"
    ICON = "computer-symbolic"
    SUMMARY = "Main EC readings."
    HELP = """<b>Overview</b>

Main EC readings. A tile shows n/a when the EC does not report that value.
Read only."""

    def build(self):
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(5)
        flow.set_row_spacing(12)
        flow.set_column_spacing(12)
        self.tiles = {}
        for key, caption in [("battery", "Battery"), ("power", "Battery power"),
                             ("temp", "Hottest sensor"), ("fan", "Fan"),
                             ("lid", "Lid angle"), ("kb", "Keyboard backlight"),
                             ("ac", "External power"), ("uptime", "EC uptime")]:
            t = Tile(caption)
            self.tiles[key] = t
            flow.add(t)
        self.body.pack_start(flow, False, False, 0)
        sec = self.section("Firmware")
        self.kv = sec.add_widget(W.KVGrid())

    def refresh(self):
        ec = self.ec
        self.fetch({
            "version": ec.get_version,
            "chip": ec.chip_info,
            "batt": ec.battery_memmap,
            "bdyn": lambda: ec.battery_dynamic(0),
            "temps": ec.temperatures,
            "fans": ec.fan_speeds,
            "lid": ec.lid_angle,
            "kb": ec.kb_backlight,
            "uptime": ec.uptime_info,
            "switches": ec.switches,
            "protect": ec.flash_protect,
        }, self.update)

    def update(self, r):
        t = self.tiles
        b = r["batt"]
        if b and b["present"] and b["last_full_mah"]:
            pct = 100 * b["remaining_mah"] / b["last_full_mah"]
            state = "charging" if b["charging"] else "discharging" if b["discharging"] else "idle"
            t["battery"].set(f"{pct:.0f}%", state)
            watts = b["voltage_mv"] * b["rate_ma"] / 1e6
            t["power"].set(f"{watts:.1f} W", f"{b['rate_ma']} mA @ {b['voltage_mv'] / 1000:.2f} V")
            t["ac"].set("Connected" if b["ac"] else "Battery", "")
        elif r["bdyn"]:
            d = r["bdyn"]
            if d["full_mah"] > 0:
                t["battery"].set(f"{100 * d['remaining_mah'] / d['full_mah']:.0f}%", "")
            t["power"].set(f"{d['voltage_mv'] * d['current_ma'] / 1e6:.1f} W", "")
        else:
            t["battery"].set("n/a", "no battery data")
        temps = r["temps"] or []
        valid = [x for x in temps if x["kelvin"]]
        if valid:
            hottest = max(valid, key=lambda x: x["kelvin"])
            t["temp"].set(self.temp(hottest["kelvin"]), f"sensor {hottest['index']} of {len(temps)}")
        fans = r["fans"] or []
        if fans:
            f = fans[0]
            t["fan"].set("stalled" if f["stalled"] else f"{f['rpm']} rpm",
                         f"{len(fans)} fan(s)")
        else:
            t["fan"].set("n/a", "no fan")
        lid = r.value_or_error("lid")
        t["lid"].set(f"{lid}°" if isinstance(lid, int) else "n/a",
                     "unreliable (closed / tablet)" if lid is None and r.ok("lid") else "")
        kb = r["kb"]
        t["kb"].set(f"{kb['percent']}%" if kb else "n/a", "" if kb else "not controllable")
        up = r["uptime"]
        t["uptime"].set(W.fmt_duration(up["uptime_ms"] / 1000) if up else "n/a",
                        ", ".join(up["reset_flag_names"]) if up else "")
        v = r["version"]
        if v:
            self.kv.set("Running image", v["image"])
            self.kv.set("RO version", v["ro"])
            self.kv.set("RW version", v["rw"])
        c = r["chip"]
        if c:
            self.kv.set("Chip", f"{c['vendor']} {c['name']} (rev {c['revision']})")
        sw = r["switches"]
        if sw:
            self.kv.set("Lid", "open" if sw["lid_open"] else "closed")
            self.kv.set("Hardware write protect", "disabled" if sw["wp_disabled"] else "enabled")
        fp = r["protect"]
        if fp:
            self.kv.set("Flash protection", P.flag_names(fp["flags"],
                        {b: n for b, n, _ in P.FLASH_PROTECT_FLAGS}))
        self.kv.set("Device", self.app.device_label)


class Identity(Panel):
    ID = "info"
    TITLE = "Version & Identity"
    CATEGORY = "System"
    ICON = "dialog-information-symbolic"
    SUMMARY = "Firmware versions, chip, board, protocol, build."
    COMMANDS = (P.EC_CMD_GET_VERSION,)
    AUTO_REFRESH = False
    HELP = """<b>Version &amp; Identity</b>

<b>RO / RW version</b>: read-only (factory) and read-write (updatable) firmware images.
<b>Running image</b>: normally RW. RO after a failed RW check or in recovery.
<b>Board version</b>, <b>SKU ID</b>: hardware revision and configuration.
<b>Protocol</b>: host command protocol versions, max request and response size.
<b>Hello test</b>: sends EC_CMD_HELLO; the EC must add 0x01020304 to the value."""

    def build(self):
        sec = self.section("Firmware")
        self.kv = sec.add_widget(W.KVGrid())
        sec2 = self.section("Hardware")
        self.hw = sec2.add_widget(W.KVGrid())
        sec3 = self.section("Host interface")
        self.proto = sec3.add_widget(W.KVGrid())
        sec3.add_widget(W.hbox(W.button("Hello test", self.hello)))

    def hello(self):
        self.call(self.ec.hello, lambda ok: W.message(
            self.window, "EC answered correctly" if ok else "EC answered with a wrong value",
            "EC_CMD_HELLO round trip " + ("succeeded." if ok else "returned an unexpected value."),
            error=not ok))

    def refresh(self):
        ec = self.ec
        self.fetch({
            "version": ec.get_version, "build": ec.build_info, "chip": ec.chip_info,
            "board": ec.board_version, "sku": ec.sku_id, "proto": ec.protocol_info,
            "kbid": ec.keyboard_id, "mkbp": ec.mkbp_info, "memmap": ec.memmap_id,
            "rwsig": ec.rwsig_status, "rollback": ec.rollback_info,
        }, self.update)

    def update(self, r):
        v = r.value_or_error("version")
        if isinstance(v, dict):
            self.kv.set("Running image", v["image"])
            self.kv.set("RO version", v["ro"])
            self.kv.set("RW version", v["rw"])
        else:
            self.kv.set("Version", v)
        self.kv.set("Build", r.value_or_error("build"))
        rb = r.value_or_error("rollback")
        self.kv.set("Rollback", rb if not isinstance(rb, dict) else
                    f"region {rb['id']}, min version {rb['rollback_min_version']}, "
                    f"RW version {rb['rw_rollback_version']}")
        self.kv.set("RW signature status", r.value_or_error("rwsig"))
        c = r.value_or_error("chip")
        self.hw.set("Chip", c if not isinstance(c, dict) else
                    f"{c['vendor']} {c['name']} (revision {c['revision']})")
        self.hw.set("Board version", r.value_or_error("board"))
        sku = r.value_or_error("sku")
        self.hw.set("SKU ID", f"{sku} (0x{sku:X})" if isinstance(sku, int) else sku)
        kb = r.value_or_error("kbid")
        self.hw.set("Keyboard ID", f"0x{kb:08X}" if isinstance(kb, int) else kb)
        m = r.value_or_error("mkbp")
        self.hw.set("Keyboard matrix", m if not isinstance(m, dict) else
                    f"{m['rows']} rows x {m['cols']} columns (MKBP)")
        p = r.value_or_error("proto")
        if isinstance(p, dict):
            self.proto.set("Protocol versions", ", ".join(f"v{x}" for x in p["versions"]))
            self.proto.set("Max request", p["max_request"], "bytes")
            self.proto.set("Max response", p["max_response"], "bytes")
            self.proto.set("IN_PROGRESS supported", p["in_progress_supported"])
        else:
            self.proto.set("Protocol", p)
        mm = r.value_or_error("memmap")
        if isinstance(mm, dict):
            self.proto.set("Memory map", "present" if mm["valid"] else "not present (non-LPC EC)")
            if mm["valid"]:
                self.proto.set("Memmap versions",
                               f"id {mm['id_version']}, thermal {mm['thermal_version']}, "
                               f"battery {mm['battery_version']}, switches "
                               f"{mm['switches_version']}, events {mm['events_version']}")
                self.proto.set("Host command flags",
                               P.flag_names(mm["host_cmd_flags"], P.HOST_CMD_FLAG_NAMES))
        else:
            self.proto.set("Memory map", mm)
        self.proto.set("Device", self.app.device_label)
        self.proto.set("Transport", self.app.transport_label)


class Uptime(Panel):
    ID = "uptime"
    TITLE = "Uptime & Resets"
    CATEGORY = "System"
    ICON = "document-open-recent-symbolic"
    SUMMARY = "EC uptime, reset causes, recent AP resets."
    COMMANDS = (P.EC_CMD_GET_UPTIME_INFO,)
    HELP = """<b>Uptime &amp; Resets</b>

<b>Uptime</b>: time since the EC started. The EC keeps running while the AP is off.

<b>EC reset flags</b>
<tt>power-on   </tt> power applied
<tt>sysjump    </tt> jumped RO to RW (normal)
<tt>soft, hard </tt> commanded reboot
<tt>watchdog   </tt> EC firmware hung
<tt>hibernate  </tt> woke from EC hibernate
<tt>reset-pin  </tt> external reset
<tt>brownout   </tt> supply voltage too low

<b>Recent AP resets</b>: last AP resets by the EC, with the board-specific
cause code (<tt>chipset_shutdown_reason</tt>)."""

    def build(self):
        sec = self.section("EC")
        self.kv = sec.add_widget(W.KVGrid())
        sec2 = self.section("Recent AP resets")
        self.table = sec2.add_widget(W.Table(["#", "Cause code", "When (EC time)", "Ago"], height=140))

    def refresh(self):
        self.fetch({"up": self.ec.uptime_info}, self.update)

    def update(self, r):
        up = r.value_or_error("up")
        if not isinstance(up, dict):
            self.kv.set("Uptime", up)
            return
        self.kv.set("Uptime", W.fmt_duration(up["uptime_ms"] / 1000))
        self.kv.set("AP resets since EC boot", up["ap_resets"])
        self.kv.set("EC reset flags", f"{', '.join(up['reset_flag_names']) or 'none'} "
                                      f"(0x{up['reset_flags']:08X})")
        rows = []
        for i, e in enumerate(up["ap_reset_log"]):
            ago = (up["uptime_ms"] - e["time_ms"]) / 1000
            rows.append((i + 1, f"0x{e['cause']:04X}", W.fmt_duration(e["time_ms"] / 1000),
                         W.fmt_duration(ago) + " ago" if ago >= 0 else "?"))
        self.table.set_rows(rows)


class Features(Panel):
    ID = "features"
    TITLE = "EC Feature Flags"
    CATEGORY = "System"
    ICON = "view-list-symbolic"
    SUMMARY = "Feature bits reported by the EC firmware."
    COMMANDS = (P.EC_CMD_GET_FEATURES,)
    AUTO_REFRESH = False
    HELP = """<b>EC Feature Flags</b>

64-bit feature mask from EC_CMD_GET_FEATURES. Panel support is decided from
EC_CMD_GET_CMD_VERSIONS, not from these flags."""

    def build(self):
        self.only = Gtk.CheckButton(label="Only show features this EC has")
        self.only.set_active(True)
        self.only.connect("toggled", lambda *_: self.refresh_now())
        self.body.pack_start(self.only, False, False, 0)
        self.table = W.Table(["Bit", "Feature", "Description", "Present"], height=420)
        self.body.pack_start(self.table, True, True, 0)

    def refresh(self):
        self.fetch({"mask": self.ec.features}, self.update)

    def update(self, r):
        mask = r.value_or_error("mask")
        if not isinstance(mask, int):
            self.show_error(mask)
            return
        rows = []
        for bit, (name, desc) in sorted(P.FEATURE_NAMES.items()):
            present = bool(mask & (1 << bit))
            if self.only.get_active() and not present:
                continue
            rows.append((bit, name, desc, "yes" if present else "no"))
        for bit in range(64):
            if mask & (1 << bit) and bit not in P.FEATURE_NAMES:
                rows.append((bit, f"FEATURE_{bit}", "(unknown to ectool2)", "yes"))
        self.table.set_rows(rows)
