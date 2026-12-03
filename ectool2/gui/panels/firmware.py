"""Firmware panels: console, flash, POST codes, panic info, reboot, CBI."""

from __future__ import annotations

import threading
import time

from gi.repository import GLib, Gtk

from ... import protocol as P
from ..panel import Panel
from .. import widgets as W


class Console(Panel):
    ID = "console"
    TITLE = "EC Console Log"
    CATEGORY = "Firmware"
    ICON = "utilities-terminal-symbolic"
    SUMMARY = "EC debug console output."
    COMMANDS = (P.EC_CMD_CONSOLE_READ,)
    AUTO_REFRESH = False
    HELP = """<b>EC Console Log</b>

EC console ring buffer: power state changes, charger and PD events, errors.
<b>Follow</b>: re-read every refresh interval.
The buffer holds a few KiB. Console commands need a UART (SuzyQ, servo)."""

    def build(self):
        bar = W.hbox(W.button("Read", self.refresh_now, suggested=True))
        self.follow = Gtk.CheckButton(label="Follow")
        self.follow.connect("toggled", lambda *_: self.refresh_now())
        self.filter = W.entry("", 24, placeholder="Filter lines…")
        self.filter.connect("changed", lambda *_: self.render())
        bar.pack_start(self.follow, False, False, 0)
        bar.pack_start(self.filter, False, False, 0)
        bar.pack_start(W.button("Save…", self.save), False, False, 0)
        bar.pack_start(W.button("Clear view", lambda: (setattr(self, "text", ""), self.render())),
                       False, False, 0)
        self.body.pack_start(bar, False, False, 0)
        self.log = W.TextLog(height=480)
        self.body.pack_start(self.log, True, True, 0)
        self.text = ""

    def auto_tick(self):
        if self.follow.get_active() and not self._pending:
            self.refresh()

    def refresh(self):
        self.fetch({"text": self.ec.console_read}, self.update)

    def update(self, r):
        t = r.value_or_error("text")
        if isinstance(t, str):
            self.text = t.replace("\r\n", "\n").replace("\r", "\n")
            self.render()
        else:
            self.show_error(t)

    def render(self):
        f = self.filter.get_text().strip().lower()
        text = self.text if not f else "\n".join(
            line for line in self.text.split("\n") if f in line.lower())
        self.log.set_text(text or "(console buffer empty)")
        GLib.idle_add(lambda: self.log.append("", scroll=True) and False)

    def save(self):
        path = W.save_file_dialog(self.window, "Save EC console log", "ec-console.txt")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.text)
            self.app.status(f"Saved {path}")


class Flash(Panel):
    ID = "flash"
    TITLE = "Flash & Write Protect"
    CATEGORY = "Firmware"
    ICON = "media-flash-symbolic"
    SUMMARY = "Flash geometry, regions, write protection, image hashes, dumps."
    COMMANDS = (P.EC_CMD_FLASH_INFO, P.EC_CMD_FLASH_PROTECT)
    DANGER = True
    AUTO_REFRESH = False
    HELP = """<b>Flash &amp; Write Protect</b>

<b>Regions</b>: RO, ACTIVE (RW), WP_RO, UPDATE.

<b>Protection flags</b>
<tt>RO_AT_BOOT   </tt> protect RO on every boot (stored in flash)
<tt>RO_NOW       </tt> RO protected now
<tt>ALL_NOW      </tt> whole flash protected until reboot
<tt>GPIO_ASSERTED</tt> hardware WP signal on
With hardware WP on, RO_AT_BOOT cannot be cleared.

<b>Hash</b>: SHA-256 of RO, RW or the update slot, computed by the EC.
<b>Dump</b>: read flash to a file.
No write or erase. Use <tt>flashrom -p ec</tt> or <tt>ectool flashwrite</tt>."""

    def build(self):
        info = self.section("Geometry")
        self.kv = info.add_widget(W.KVGrid())
        reg = self.section("Regions")
        self.regions = reg.add_widget(W.Table(["Region", "Offset", "Size"], height=120))
        prot = self.section("Write protection")
        self.ptable = prot.add_widget(W.Table(["Flag", "Meaning", "Set", "Valid", "Writable"],
                                              height=230))
        self.pchecks = {}
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(4)
        for bit, name, desc in P.FLASH_PROTECT_FLAGS:
            cb = Gtk.CheckButton(label=name)
            cb.set_tooltip_text(desc)
            cb.set_sensitive(False)
            self.pchecks[bit] = cb
            flow.add(cb)
        prot.add_widget(W.label("Writable flags (tick to set, untick to clear):", dim=True))
        prot.add_widget(flow)
        prot.add_widget(W.hbox(W.button("Apply protection", self.apply_protect, danger=True)))
        h = self.section("Image hash (SHA-256)")
        self.hkv = h.add_widget(W.KVGrid())
        h.add_widget(W.hbox(W.button("Hash RO", lambda: self.hash(P.EC_VBOOT_HASH_OFFSET_RO)),
                            W.button("Hash RW (active)",
                                     lambda: self.hash(P.EC_VBOOT_HASH_OFFSET_ACTIVE)),
                            W.button("Hash update slot",
                                     lambda: self.hash(P.EC_VBOOT_HASH_OFFSET_UPDATE))))
        d = self.section("Dump flash to file")
        self.dump_what = W.combo([("all", "Entire flash"), ("0", "RO region"),
                                  ("1", "Active RW region"), ("3", "Update RW region")], 0)
        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(True)
        self.cancel_flag = threading.Event()
        d.add_widget(W.hbox(self.dump_what, W.button("Dump…", self.dump),
                            W.button("Cancel", self.cancel_flag.set)))
        d.add_widget(self.progress)
        self.info = None
        self.region_info = {}

    def refresh(self):
        ec = self.ec
        fns = {"info": ec.flash_info, "prot": ec.flash_protect, "spi": ec.flash_spi_info,
               "hash": ec.vboot_hash}
        for num, _name in P.FLASH_REGIONS:
            fns[f"r{num}"] = (lambda n=num: ec.flash_region_info(n))
        self.fetch(fns, self.update)

    def update(self, r):
        info = r.value_or_error("info")
        if isinstance(info, dict):
            self.info = info
            self.kv.set("Flash size", W.fmt_bytes(info["flash_size"]))
            if "banks" in info:
                self.kv.set("Banks", "; ".join(
                    f"{b['count']} x {W.fmt_bytes(b['sector_size'])} sectors "
                    f"(write {b['write_size']} B, erase {W.fmt_bytes(b['erase_size'])}, "
                    f"protect {W.fmt_bytes(b['protect_size'])})" for b in info["banks"]))
            else:
                self.kv.set("Write block", info["write_block_size"], "bytes")
                self.kv.set("Erase block", info["erase_block_size"], "bytes")
                self.kv.set("Protect block", info["protect_block_size"], "bytes")
            if "write_ideal_size" in info:
                self.kv.set("Ideal write size", info["write_ideal_size"], "bytes")
            if "flags" in info:
                fl = []
                if info["flags"] & P.EC_FLASH_INFO_ERASE_TO_0:
                    fl.append("erases to 0")
                if info["flags"] & P.EC_FLASH_INFO_SELECT_REQUIRED:
                    fl.append("select required")
                self.kv.set("Flags", ", ".join(fl) or "none")
        else:
            self.kv.set("Flash info", info)
        spi = r["spi"]
        if spi:
            self.kv.set("SPI flash JEDEC id", spi["jedec"])
        rows = []
        for num, name in P.FLASH_REGIONS:
            v = r.value_or_error(f"r{num}")
            if isinstance(v, dict):
                self.region_info[num] = v
                rows.append((name, f"0x{v['offset']:08X}", W.fmt_bytes(v["size"])))
            else:
                rows.append((name, W.describe_error(v), ""))
        self.regions.set_rows(rows)
        p = r.value_or_error("prot")
        if isinstance(p, dict):
            self.ptable.set_rows([(name, desc, "yes" if p["flags"] & bit else "no",
                                   "yes" if p["valid"] & bit else "no",
                                   "yes" if p["writable"] & bit else "no")
                                  for bit, name, desc in P.FLASH_PROTECT_FLAGS])
            for bit, cb in self.pchecks.items():
                cb.set_active(bool(p["flags"] & bit))
                cb.set_sensitive(bool(p["writable"] & bit))
            self.prot = p
        h = r.value_or_error("hash")
        self.show_hash(h)

    def show_hash(self, h):
        if isinstance(h, dict):
            self.hkv.set("Status", h["status"])
            self.hkv.set("Range", f"0x{h['offset']:X} + {W.fmt_bytes(h['size'])}")
            self.hkv.set("Digest", h["digest"] or "n/a")
        else:
            self.hkv.set("Hash", h)

    def hash(self, which):
        self.app.status("Hashing… (can take a few seconds)")
        self.call(lambda: self.ec.vboot_hash(which), self.show_hash)

    def apply_protect(self):
        p = getattr(self, "prot", None)
        if not p:
            return
        mask = flags = 0
        for bit, cb in self.pchecks.items():
            if p["writable"] & bit and bool(p["flags"] & bit) != cb.get_active():
                mask |= bit
                if cb.get_active():
                    flags |= bit
        if not mask:
            W.message(self.window, "Nothing to change")
            return
        names = ", ".join(("+" if flags & b else "-") + n for b, n, _ in P.FLASH_PROTECT_FLAGS
                          if mask & b)
        self.action(lambda: self.ec.flash_protect_set(mask, flags),
                    title="Change EC flash protection?",
                    confirm=f"Changes: {names}. Some protection can only be removed by "
                            "disabling hardware write protect and rebooting the EC.",
                    success="Flash protection updated")

    def dump(self):
        what = self.dump_what.get_active_id()
        if what == "all":
            if not self.info:
                return
            off, size = 0, self.info["flash_size"]
        else:
            reg = self.region_info.get(int(what))
            if not reg:
                W.message(self.window, "Region info unavailable on this EC")
                return
            off, size = reg["offset"], reg["size"]
        path = W.save_file_dialog(self.window, "Save EC flash dump", f"ec-{what}.bin")
        if not path:
            return
        self.cancel_flag.clear()
        start = time.monotonic()

        def progress(done, total):
            GLib.idle_add(lambda: self.progress.set_fraction(done / total) or
                          self.progress.set_text(f"{W.fmt_bytes(done)} / {W.fmt_bytes(total)}")
                          or False)

        def work():
            data = self.ec.flash_read(off, size, progress, self.cancel_flag.is_set)
            with open(path, "wb") as f:
                f.write(data)
            return len(data)

        self.call(work, lambda n: self.app.status(
            f"Saved {W.fmt_bytes(n)} to {path} in {time.monotonic() - start:.1f}s"))


class Port80(Panel):
    ID = "port80"
    TITLE = "POST Codes (Port 80)"
    CATEGORY = "Firmware"
    ICON = "system-run-symbolic"
    SUMMARY = "Firmware boot progress codes captured by the EC."
    COMMANDS = (P.EC_CMD_PORT80_READ,)
    AUTO_REFRESH = False
    HELP = """<b>POST Codes (Port 80)</b>

Boot progress codes written to I/O port 0x80 by x86 firmware, recorded by
the EC. Meanings: coreboot <tt>post_codes.h</tt>.
<tt>(RESET)</tt> and <tt>(S3 to S0)</tt> mark reboots and resumes."""

    def build(self):
        sec = self.section("Summary")
        self.kv = sec.add_widget(W.KVGrid())
        h = self.section("History (oldest first)")
        self.log = h.add_widget(W.TextLog(height=260, wrap=True))

    def refresh(self):
        self.fetch({"hist": self.ec.port80_history, "last": self.ec.port80_last_boot}, self.update)

    def update(self, r):
        h = r.value_or_error("hist")
        last = r.value_or_error("last")
        self.kv.set("Last code of previous boot",
                    f"0x{last:02X}" if isinstance(last, int) else last)
        if isinstance(h, dict):
            self.kv.set("Codes written", h["writes"])
            self.kv.set("History size", h["history_size"])
            out = []
            for c in h["codes"]:
                if c == P.PORT_80_EVENT_RESUME:
                    out.append("\n(S3 to S0)\n")
                elif c == P.PORT_80_EVENT_RESET:
                    out.append("\n(RESET)\n")
                else:
                    out.append(f"{c:02x}")
            self.log.set_text(" ".join(out).replace(" \n", "\n").replace("\n ", "\n") or "(none)")
        else:
            self.kv.set("History", h)


class Panic(Panel):
    ID = "panic"
    TITLE = "Panic / Crash Info"
    CATEGORY = "Firmware"
    ICON = "dialog-error-symbolic"
    SUMMARY = "Register dump from the last EC crash."
    COMMANDS = (P.EC_CMD_GET_PANIC_INFO,)
    AUTO_REFRESH = False
    HELP = """<b>Panic / Crash Info</b>

Registers saved by the EC at its last crash. Empty: no crash since the EC
last lost power. Resolve the PC with <tt>addr2line</tt> and the matching
<tt>ec.RW.elf</tt>."""

    def build(self):
        sec = self.section("Panic data")
        self.kv = sec.add_widget(W.KVGrid())
        self.dump = sec.add_widget(W.TextLog(height=240))

    def refresh(self):
        self.fetch({"p": self.ec.panic_info, "up": self.ec.uptime_info}, self.update)

    def update(self, r):
        p = r.value_or_error("p")
        up = r["up"]
        if up:
            self.kv.set("Last EC reset flags", ", ".join(up["reset_flag_names"]))
        if not isinstance(p, dict):
            self.kv.set("Panic info", p)
            return
        if not p["present"]:
            self.kv.set("Panic info", "none saved (no crash since power-on)")
            self.dump.set_text("")
            return
        self.kv.set("Architecture", p.get("arch"))
        self.kv.set("Struct version", p.get("struct_version"))
        self.kv.set("Flags", p.get("flags"))
        self.kv.set("Magic valid", p.get("magic_ok"))
        words = p.get("words", [])
        lines = [f"word[{i:2d}] = 0x{w:08X}" for i, w in enumerate(words)]
        self.dump.set_text("\n".join(lines) + "\n\n" + W.hexdump(p["raw"]))


class Reboot(Panel):
    ID = "reboot"
    TITLE = "Reboot & Hibernate"
    CATEGORY = "Firmware"
    ICON = "system-reboot-symbolic"
    SUMMARY = "EC reboot, RO and RW jumps, hibernate."
    COMMANDS = (P.EC_CMD_REBOOT_EC,)
    DANGER = True
    AUTO_REFRESH = False
    HELP = """<b>Reboot &amp; Hibernate</b>

On most Chromebooks an EC reboot also resets the AP immediately.

<tt>COLD        </tt> full EC reboot, machine resets
<tt>COLD_AP_OFF </tt> EC reboots, machine stays off
<tt>HIBERNATE   </tt> machine off; wake with power button or AC
<tt>JUMP_RO/RW  </tt> switch image without reset (often refused)
<tt>DISABLE_JUMP</tt> refuse jumps until reboot
<tt>CANCEL      </tt> cancel a deferred reboot

<b>At AP shutdown</b>: defer until the OS shuts down."""

    def build(self):
        sec = self.section("Options")
        self.at_shutdown = Gtk.CheckButton(label="Defer until the OS shuts down (at AP shutdown)")
        self.switch_slot = Gtk.CheckButton(label="Switch RW slot (A/B) on reboot")
        sec.add_widget(self.at_shutdown)
        sec.add_widget(self.switch_slot)
        acts = self.section("Actions")
        for code, name, desc, dangerous in P.REBOOT_CMDS:
            acts.add_widget(W.hbox(W.button(name, lambda c=code, n=name, d=desc, x=dangerous:
                                            self.do(c, n, d, x), danger=dangerous),
                                   W.label(desc, dim=True)))

    def do(self, code, name, desc, dangerous):
        flags = 0
        if self.at_shutdown.get_active():
            flags |= P.EC_REBOOT_FLAG_ON_AP_SHUTDOWN
        if self.switch_slot.get_active():
            flags |= P.EC_REBOOT_FLAG_SWITCH_RW_SLOT
        when = "when the OS next shuts down" if flags & P.EC_REBOOT_FLAG_ON_AP_SHUTDOWN else "NOW"
        self.action(lambda: self.ec.reboot_ec(code, flags),
                    title=f"{name} the EC {when}?",
                    confirm=f"{desc}. Unsaved work may be lost." if dangerous else None,
                    ok_label=name.replace("_", " ").title(),
                    success=f"Sent {name}")


class Cbi(Panel):
    ID = "cbi"
    TITLE = "Board Info (CBI)"
    CATEGORY = "Firmware"
    ICON = "x-office-spreadsheet-symbolic"
    SUMMARY = "CrOS Board Info EEPROM: board, SKU, OEM, FW_CONFIG."
    COMMANDS = (P.EC_CMD_GET_CROS_BOARD_INFO,)
    DANGER = True
    AUTO_REFRESH = False
    HELP = """<b>Board Info (CBI)</b>

EEPROM fields read through the EC: board version, OEM, SKU, DRAM part,
model, FW_CONFIG. Firmware and the OS configure hardware from these.
Writes usually need hardware WP off. Integers: little-endian, 1-4 bytes.
Wrong values can break booting."""

    def build(self):
        sec = self.section("Fields")
        self.table = sec.add_widget(W.Table(["Tag", "Name", "Value", "Raw"], height=260,
                                            mono_cols=(3,)))
        ed = self.section("Write a field")
        self.tag = W.combo([(str(t), f"{t} {n}") for t, n, _k in P.CBI_TAGS], 0)
        self.value = W.entry("", 24, placeholder="number or text")
        ed.add_widget(W.hbox(self.tag, self.value, W.button("Write", self.write, danger=True)))

    def refresh(self):
        ec = self.ec

        def work():
            rows = []
            for tag, name, kind in P.CBI_TAGS:
                try:
                    raw = ec.cbi_get(tag)
                    if kind == "int":
                        val = int.from_bytes(raw[:8], "little")
                        shown = f"{val} (0x{val:X})"
                    else:
                        shown = raw.split(b"\0")[0].decode("ascii", "replace")
                    rows.append((tag, name, shown, raw.hex()))
                except Exception as e:  # noqa: BLE001
                    rows.append((tag, name, "not set" if "INVALID_PARAM" in str(e) or
                                 "UNAVAILABLE" in str(e) else W.describe_error(e), ""))
            return rows
        self.call(work, self.table.set_rows)

    def write(self):
        tag = int(self.tag.get_active_id())
        kind = dict((t, k) for t, _n, k in P.CBI_TAGS)[tag]
        text = self.value.get_text().strip()
        try:
            if kind == "int":
                v = int(text, 0)
                n = max(1, (v.bit_length() + 7) // 8)
                data = v.to_bytes(n, "little")
            else:
                data = text.encode() + b"\0"
        except ValueError:
            W.message(self.window, "Invalid value", "Enter a number (e.g. 3 or 0x1F).", error=True)
            return
        self.action(lambda: self.ec.cbi_set(tag, data),
                    title="Write CrOS Board Info?",
                    confirm=f"Tag {tag} will be set to {data.hex()}. Wrong board information "
                            "can stop the machine from booting correctly.",
                    ok_label="Write", success="CBI written")

