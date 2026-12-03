"""Advanced panels: raw host commands, memory map, command browser, command
log, ectool passthrough and kernel (sysfs/debugfs) interfaces."""

from __future__ import annotations

import datetime
import glob
import os
import shlex
import shutil
import struct
import subprocess
import time

from gi.repository import Gtk

from ... import protocol as P
from ...ec import READ_ONLY_COMMANDS
from ..panel import Panel
from .. import widgets as W

RAW_PRESETS = [
    ("GET_VERSION", "GET_VERSION", 0, "", 128),
    ("HELLO", "HELLO", 0, "d0 c0 b0 a0", 4),
    ("GET_PROTOCOL_INFO", "GET_PROTOCOL_INFO", 0, "", 12),
    ("GET_FEATURES", "GET_FEATURES", 0, "", 8),
    ("CHARGE_STATE get_state", "CHARGE_STATE", 0, "00 00000000 00000000", 20),
    ("Fan target RPM", "PWM_GET_FAN_TARGET_RPM", 0, "", 4),
    ("Keyboard backlight", "PWM_GET_KEYBOARD_BACKLIGHT", 0, "", 2),
    ("Read memmap 0x40+16", "READ_MEMMAP", 0, "40 10", 16),
    ("USB-PD power info port 0", "USB_PD_POWER_INFO", 0, "00", 16),
    ("Uptime info", "GET_UPTIME_INFO", 0, "", 44),
]


def parse_payload(text: str) -> bytes:
    """Accepts hex ('01 02 ff', '0102ff', '0x01,0x02') or a struct spec
    ('struct <HB 300 4')."""
    t = text.strip()
    if not t:
        return b""
    if t.startswith("struct "):
        parts = shlex.split(t[7:])
        fmt, vals = parts[0], [int(v, 0) for v in parts[1:]]
        return struct.pack(fmt, *vals)
    t = t.replace("0x", "").replace(",", " ").replace(":", " ")
    return bytes.fromhex(t)


class Raw(Panel):
    ID = "raw"
    TITLE = "Raw Host Command"
    CATEGORY = "Advanced"
    ICON = "utilities-terminal-symbolic"
    SUMMARY = "Any host command with any payload. Raw response."
    DANGER = True
    AUTO_REFRESH = False
    HELP = """<b>Raw Host Command</b>

<b>Command</b>: name (<tt>GET_VERSION</tt>) or number (<tt>0x02</tt>).
<b>Payload</b>: hex (<tt>01 02 ff</tt>) or <tt>struct &lt;HB 300 4</tt>.
<b>Response size</b>: maximum bytes accepted.
<b>Decode</b>: struct format, e.g. <tt>&lt;IHH</tt>.
Layouts: <tt>include/linux/platform_data/cros_ec_commands.h</tt>.
Read-only mode allows only commands on the read-only list.
No other checks."""

    def build(self):
        s = self.section("Request")
        self.cmd = W.entry("GET_VERSION", 28, mono=True)
        comp = Gtk.EntryCompletion()
        store = Gtk.ListStore(str)
        for name in sorted(P.COMMAND_CODES):
            store.append([name])
        comp.set_model(store)
        comp.set_text_column(0)
        comp.set_minimum_key_length(1)
        comp.set_match_func(lambda c, key, it, _d: key.upper().replace("EC_CMD_", "") in
                            c.get_model()[it][0], None)
        self.cmd.set_completion(comp)
        self.cmd.connect("changed", lambda *_: self.describe())
        self.ver = W.spin(0, 31, 0)
        self.insize = W.spin(0, 65535, 256)
        self.payload = W.entry("", 50, placeholder="hex bytes, or: struct <HB 1 2", mono=True)
        self.cmdinfo = W.label("", dim=True, selectable=True)
        self.preset = W.combo([], -1)
        self.fill_presets()
        self.preset.connect("changed", self._preset_changed)
        s.add_widget(W.hbox(W.label("Preset"), self.preset,
                            W.button("Save as preset…", self.save_preset,
                                     tooltip="Save the current request (raw_presets in the settings file)")))
        s.add_widget(W.hbox(W.label("Command"), self.cmd, W.label("Version"), self.ver,
                            W.button("Supported versions?", self.versions)))
        s.add_widget(self.cmdinfo)
        s.add_widget(W.hbox(W.label("Payload"), self.payload))
        s.add_widget(W.hbox(W.label("Response size"), self.insize, W.label("bytes", dim=True),
                            W.button("Send", self.send, suggested=True)))
        o = self.section("Response")
        self.kv = o.add_widget(W.KVGrid())
        self.decode = W.entry("", 20, placeholder="e.g. <IHH", mono=True)
        self.decoded = W.label("", selectable=True, wrap=True)
        o.add_widget(W.hbox(W.label("Decode as"), self.decode, W.button("Decode", self.do_decode)))
        o.add_widget(self.decoded)
        self.hex = o.add_widget(W.TextLog(height=200))
        self.last = b""
        self.describe()

    def presets(self):
        """Built-in presets followed by the user's (config key raw_presets)."""
        out = list(RAW_PRESETS)
        for p in self.config["raw_presets"]:
            try:
                out.append((f"{p['name']} (saved)", p["command"], int(p.get("version", 0)),
                            p.get("data", ""), int(p.get("insize", 256))))
            except (KeyError, TypeError, ValueError, AttributeError):
                continue      # ignore malformed hand-edited entries
        return out

    def fill_presets(self):
        self.preset.remove_all()
        for i, p in enumerate(self.presets()):
            self.preset.append(str(i), p[0])

    def _preset_changed(self, combo):
        if combo.get_active_id() is not None:
            self.load_preset(int(combo.get_active_id()))

    def save_preset(self):
        name = W.ask_text(self.window, "Save raw command preset", "Preset name:",
                          self.cmd.get_text().strip())
        if not name:
            return
        entry = {"name": name, "command": self.cmd.get_text().strip(),
                 "version": int(self.ver.get_value()), "data": self.payload.get_text().strip(),
                 "insize": int(self.insize.get_value())}
        self.config["raw_presets"] = [p for p in self.config["raw_presets"]
                                      if p.get("name") != name] + [entry]
        self.config.save()
        self.fill_presets()

    def load_preset(self, i):
        name, cmd, ver, payload, insize = self.presets()[i]
        self.cmd.set_text(cmd)
        self.ver.set_value(ver)
        self.payload.set_text(payload)
        self.insize.set_value(insize)

    def set_command(self, code):
        self.cmd.set_text(P.COMMAND_NAMES.get(code, f"0x{code:04X}"))

    def describe(self):
        try:
            code = P.parse_command(self.cmd.get_text())
            ro = "read-only" if code in READ_ONLY_COMMANDS else "may change state"
            self.cmdinfo.set_text(f"0x{code:04X} {P.command_name(code)}, {ro}")
        except ValueError:
            self.cmdinfo.set_text("unknown command name")

    def versions(self):
        try:
            code = P.parse_command(self.cmd.get_text())
        except ValueError as e:
            W.message(self.window, str(e), error=True)
            return
        self.call(lambda: self.ec.cmd_versions(code), lambda m: self.cmdinfo.set_text(
            f"0x{code:04X} {P.command_name(code)}: " +
            (", ".join(f"v{v}" for v in range(32) if m & (1 << v)) or "NOT supported")))

    def send(self):
        try:
            code = P.parse_command(self.cmd.get_text())
            data = parse_payload(self.payload.get_text())
        except (ValueError, struct.error) as e:
            W.message(self.window, "Invalid request", str(e), error=True)
            return
        ver, insize = int(self.ver.get_value()), int(self.insize.get_value())
        confirm = None
        if code not in READ_ONLY_COMMANDS:
            confirm = (f"{P.command_name(code)} is not known to be read-only. Raw commands bypass "
                       "ectool2's safety checks. Send it?")
        start = time.perf_counter()

        def done(resp):
            ms = (time.perf_counter() - start) * 1000
            self.last = resp
            self.kv.set("Result", "SUCCESS")
            self.kv.set("Length", len(resp), "bytes")
            self.kv.set("Round trip", f"{ms:.1f}", "ms")
            self.hex.set_text(W.hexdump(resp))
            if self.decode.get_text().strip():
                self.do_decode()

        def fail(e):
            self.kv.set("Result", W.describe_error(e) if not hasattr(e, "result") else
                        f"{P.RESULT_NAMES.get(e.result, e.result)} ({e.result})")
            self.kv.set("Length", 0, "bytes")
            self.hex.set_text("")
        if confirm and self.config["confirm_dangerous"] and not W.confirm(
                self.window, "Send raw command?", confirm, "Send"):
            return
        self.call(lambda: self.ec.raw(code, ver, data, insize), done, error=fail)

    def do_decode(self):
        fmt = self.decode.get_text().strip()
        try:
            size = struct.calcsize(fmt)
            vals = struct.unpack_from(fmt, self.last.ljust(size, b"\0"))
            self.decoded.set_text(", ".join(f"{v} (0x{v:X})" if isinstance(v, int) else repr(v)
                                            for v in vals))
        except struct.error as e:
            self.decoded.set_text(f"struct error: {e}")


class Memmap(Panel):
    ID = "memmap"
    TITLE = "Memory Map"
    CATEGORY = "Advanced"
    ICON = "accessories-calculator-symbolic"
    SUMMARY = "255-byte EC memory map: battery, temperatures, fans, switches, events."
    MEMMAP = True
    HELP = """<b>Memory Map</b>

255-byte EC shared memory (x86 LPC/eSPI): temperatures, fans, battery,
switches, host events. Raw bytes and decoded fields."""

    def build(self):
        self.table = W.Table(["Offset", "Size", "Field", "Hex", "Value"], height=330,
                             mono_cols=(0, 3))
        self.body.pack_start(self.table, True, True, 0)
        h = self.section("Hex dump")
        self.hex = h.add_widget(W.TextLog(height=300))

    def refresh(self):
        self.fetch({"raw": lambda: self.ec.memmap(0, P.EC_MEMMAP_SIZE)}, self.update)

    def update(self, r):
        raw = r.value_or_error("raw")
        if not isinstance(raw, bytes):
            self.show_error(raw)
            return
        self.hex.set_text(W.hexdump(raw))
        rows = []
        for off, size, name in P.MEMMAP_REGIONS:
            chunk = raw[off:off + size]
            if size in (1, 2, 4, 8) and "ID:" not in name:
                val = int.from_bytes(chunk, "little")
                shown = str(val)
            else:
                shown = chunk.split(b"\0")[0].decode("ascii", "replace") if name.startswith(
                    ("Battery m", "Battery s", "Battery t", "ID")) else ""
            rows.append((f"0x{off:02X}", size, name, chunk.hex(" "), shown))
        self.table.set_rows(rows)


class Commands(Panel):
    ID = "commands"
    TITLE = "Supported Commands"
    CATEGORY = "Advanced"
    ICON = "view-list-bullet-symbolic"
    SUMMARY = "Known host commands and the versions this EC supports."
    AUTO_REFRESH = False
    HELP = """<b>Supported Commands</b>

EC_CMD_GET_CMD_VERSIONS for every command in the kernel header.
Double-click a row to open it in Raw Host Command."""

    def build(self):
        bar = W.hbox(W.button("Probe all commands", self.probe_all, suggested=True))
        self.only = Gtk.CheckButton(label="Only supported")
        self.only.set_active(True)
        self.only.connect("toggled", lambda *_: self.render())
        bar.pack_start(self.only, False, False, 0)
        self.count = W.label("", dim=True)
        bar.pack_start(self.count, False, False, 0)
        self.body.pack_start(bar, False, False, 0)
        self.table = W.Table(["Code", "Name", "Versions", "Read-only"], height=480, mono_cols=(0,))
        self.table.view.connect("row-activated", self.open_raw)
        self.body.pack_start(self.table, True, True, 0)
        self.data = []

    def on_shown(self):
        if not self.data:
            self.probe_all()

    def probe_all(self):
        self.app.status("Probing commands…")
        self.call(self.ec.supported_commands, self.done)

    def done(self, data):
        self.data = data
        n = sum(1 for _c, _n, m in data if m)
        self.count.set_text(f"{n} of {len(data)} known commands supported")
        self.app.status(f"{n} commands supported")
        self.render()

    def render(self):
        rows = []
        for code, name, mask in self.data:
            if self.only.get_active() and not mask:
                continue
            rows.append((f"0x{code:04X}", name,
                         ", ".join(f"v{v}" for v in range(32) if mask & (1 << v)) or "n/a",
                         "yes" if code in READ_ONLY_COMMANDS else ""))
        self.table.set_rows(rows)

    def open_raw(self, *_):
        row = self.table.selected_row()
        if row:
            self.app.open_raw(int(row[0], 16))


class CommandLog(Panel):
    ID = "log"
    TITLE = "Command Log"
    CATEGORY = "Advanced"
    ICON = "document-properties-symbolic"
    SUMMARY = "Host commands sent by ectool2: timing, result, bytes."
    HELP = """<b>Command Log</b>

Last 2000 transactions: command, version, request and response bytes,
result, time. Memory map reads appear as READ_MEMMAP."""

    def build(self):
        bar = W.hbox(W.button("Clear", lambda: (self.ec.log.clear(), self.refresh_now())),
                     W.button("Export…", self.export))
        self.errors_only = Gtk.CheckButton(label="Errors only")
        self.errors_only.connect("toggled", lambda *_: self.refresh_now())
        bar.pack_start(self.errors_only, False, False, 0)
        self.body.pack_start(bar, False, False, 0)
        self.table = W.Table(["#", "Time", "Command", "Ver", "Out", "In", "Result", "ms"],
                             height=340)
        self.table.view.get_selection().connect("changed", lambda *_: self.detail())
        self.body.pack_start(self.table, True, True, 0)
        self.text = W.TextLog(height=180)
        self.body.pack_start(self.text, False, False, 0)
        self.serial = -1
        self.entries = []

    def refresh(self):
        log = self.ec.log
        if log.serial == self.serial:
            return
        self.serial = log.serial
        self.entries = log.snapshot()
        rows = []
        for i, t in enumerate(self.entries):
            if self.errors_only.get_active() and t.ok:
                continue
            res = t.error or P.RESULT_NAMES.get(t.result, str(t.result))
            rows.append((i, datetime.datetime.fromtimestamp(t.when).strftime("%H:%M:%S.%f")[:-3],
                         P.command_name(t.command) + (" (memmap)" if t.kind == "memmap" else ""),
                         t.version, len(t.request), len(t.response), res, f"{t.elapsed_ms:.2f}"))
        rows.reverse()
        self.table.set_rows(rows[:1000])

    def detail(self):
        row = self.table.selected_row()
        if not row:
            return
        t = self.entries[int(row[0])]
        self.text.set_text(f"{P.command_name(t.command)} (0x{t.command:04X}) v{t.version}\n"
                           f"request ({len(t.request)} bytes):\n{W.hexdump(t.request)}\n\n"
                           f"response ({len(t.response)} bytes):\n{W.hexdump(t.response)}\n"
                           + (f"\nerror: {t.error}\n" if t.error else ""))

    def export(self):
        path = W.save_file_dialog(self.window, "Export command log", "ec-command-log.txt")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            for t in self.ec.log.snapshot():
                f.write(f"{t.when:.3f} {P.command_name(t.command)} v{t.version} "
                        f"out={t.request.hex()} in={t.response.hex()} "
                        f"result={t.error or t.result} {t.elapsed_ms:.2f}ms\n")
        self.app.status(f"Exported to {path}")


class Ectool(Panel):
    ID = "ectool"
    TITLE = "ectool Passthrough"
    CATEGORY = "Advanced"
    ICON = "utilities-terminal-symbolic"
    SUMMARY = "Runs the ectool CLI, if installed."
    DANGER = True
    AUTO_REFRESH = False
    COMMON = ["version", "battery", "chargestate show", "temps all", "tempsinfo all", "pwmgetfanrpm all",
              "usbpdpower", "typecstatus 0", "console", "uptimeinfo", "flashprotect", "inventory",
              "hostevent get", "motionsense", "led battery query", "chargecontrol"]
    HELP = """<b>ectool Passthrough</b>

Runs <tt>ectool</tt> with the given arguments. 30 s timeout.
Same permissions on /dev/cros_ec required.
Not covered by read-only mode."""

    def build(self):
        s = self.section("Command")
        self.path = W.entry(shutil.which("ectool") or "", 30, placeholder="/usr/sbin/ectool")
        s.add_widget(W.hbox(W.label("ectool binary"), self.path))
        self.args = Gtk.ComboBoxText.new_with_entry()
        for c in self.COMMON:
            self.args.append_text(c)
        self.args.get_child().set_width_chars(40)
        self.args.get_child().connect("activate", lambda *_: self.run())
        s.add_widget(W.hbox(W.label("ectool"), self.args, W.button("Run", self.run, suggested=True),
                            W.button("help", lambda: self.run("help"))))
        self.dev = Gtk.CheckButton(label="Pass --name for the selected device (cros_pd, cros_fp, ...)")
        s.add_widget(self.dev)
        self.out = W.TextLog(height=420)
        self.body.pack_start(self.out, True, True, 0)

    def run(self, forced=None):
        exe = self.path.get_text().strip()
        if not exe or not os.path.exists(exe):
            W.message(self.window, "ectool not found",
                      "Install ectool (ChromiumOS EC repo, or the distribution's "
                      "ectool or fw-ectool package), or enter its path.", error=True)
            return
        args = shlex.split(forced or self.args.get_active_text() or "")
        if self.dev.get_active() and self.app.device_path:
            args = [f"--name={os.path.basename(self.app.device_path)}"] + args
        if self.config["read_only"] and args and not W.confirm(
                self.window, "Read-only mode is on",
                "ectool commands are not checked by read-only mode. Run anyway?", "Run"):
            return

        def work():
            p = subprocess.run([exe] + args, capture_output=True, text=True, timeout=30)
            return p.returncode, p.stdout, p.stderr

        def done(res):
            code, out, err = res
            self.out.append(f"$ ectool {' '.join(shlex.quote(a) for a in args)}\n{out}{err}"
                            f"[exit {code}]\n\n")
        self.out.append("")
        self.call(work, done)


class Kernel(Panel):
    ID = "kernel"
    TITLE = "Kernel Interfaces"
    CATEGORY = "Advanced"
    ICON = "preferences-system-symbolic"
    SUMMARY = "cros_ec driver files in sysfs and debugfs."
    AUTO_REFRESH = False
    HELP = """<b>Kernel Interfaces</b>

Files from the cros_ec drivers:
<tt>/sys/class/chromeos/cros_ec/</tt>
<tt>/sys/kernel/debug/cros_ec/</tt> (root, debugfs)
<tt>power_supply</tt>, <tt>hwmon</tt>, <tt>leds</tt>, <tt>iio</tt>
Read independently of /dev/cros_ec."""

    PATTERNS = ["/sys/class/chromeos/*/*", "/sys/kernel/debug/cros_ec/*",
                "/sys/kernel/debug/cros_pd/*"]

    def build(self):
        bar = W.hbox(W.button("Rescan", self.refresh_now))
        self.body.pack_start(bar, False, False, 0)
        self.table = W.Table(["File", "Value"], height=280)
        self.table.view.get_selection().connect("changed", lambda *_: self.show())
        self.body.pack_start(self.table, True, True, 0)
        self.text = W.TextLog(height=260)
        self.body.pack_start(self.text, False, False, 0)
        self.files = {}
        self.extra = W.label("", dim=True, wrap=True, selectable=True)
        self.body.pack_start(self.extra, False, False, 0)

    def refresh(self):
        def work():
            files = {}
            for pat in self.PATTERNS:
                for p in sorted(glob.glob(pat)):
                    if os.path.isdir(p) or os.path.basename(p) in ("uevent", "power", "subsystem"):
                        continue
                    try:
                        with open(p, "rb") as f:
                            files[p] = f.read(65536).decode("utf-8", "replace")
                    except OSError as e:
                        files[p] = f"<{e.strerror}>"
            related = []
            for cls in ("power_supply", "hwmon", "leds", "iio/devices"):
                for d in sorted(glob.glob(f"/sys/class/{cls}/*") +
                                glob.glob(f"/sys/bus/{cls}/*")):
                    try:
                        name = open(os.path.join(d, "name")).read().strip() if os.path.exists(
                            os.path.join(d, "name")) else os.path.basename(d)
                    except OSError:
                        name = os.path.basename(d)
                    real = os.path.realpath(d)
                    if "cros" in real or "cros" in name or "GOOG" in real:
                        related.append(f"{d}  ({name})")
            return files, related

        def done(res):
            self.files, related = res
            self.table.set_rows([(p, v.strip().split("\n")[0][:80]) for p, v in self.files.items()]
                                or [("(nothing found)", "is the cros_ec driver loaded?")])
            self.extra.set_text("Related devices: " + ("; ".join(related) if related else "none"))
        self.call(work, done)

    def show(self):
        row = self.table.selected_row()
        if row and row[0] in self.files:
            self.text.set_text(self.files[row[0]])
