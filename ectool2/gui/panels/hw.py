"""Hardware panels: GPIO, I2C, host events, RTC."""

from __future__ import annotations

import datetime
import time


from ... import protocol as P
from ..panel import Panel
from .. import widgets as W


class Gpio(Panel):
    ID = "gpio"
    TITLE = "GPIOs"
    CATEGORY = "Hardware"
    ICON = "network-wired-symbolic"
    SUMMARY = "EC GPIO names and levels. Set outputs on unlocked systems."
    COMMANDS = (P.EC_CMD_GPIO_GET,)
    DANGER = True
    HELP = """<b>GPIOs</b>

Named EC GPIOs and their current level. Flags: raw EC GPIO bits.
<b>Set</b> (EC_CMD_GPIO_SET): refused unless the system is unlocked.
Wrong pins can cut power rails."""

    def build(self):
        bar = W.hbox()
        self.filter = W.entry("", 24, placeholder="Filter by name…")
        self.filter.connect("changed", lambda *_: self.render())
        bar.pack_start(self.filter, False, False, 0)
        self.body.pack_start(bar, False, False, 0)
        self.table = W.Table(["#", "Name", "Value", "Flags"], height=360)
        self.body.pack_start(self.table, True, True, 0)
        s = self.section("Get / set by name")
        self.name = W.entry("", 24, placeholder="GPIO name")
        self.result = W.label("", selectable=True)
        s.add_widget(W.hbox(self.name, W.button("Read", self.read_one), self.result))
        s.add_widget(W.hbox(W.button("Set high", lambda: self.set_one(1), danger=True),
                            W.button("Set low", lambda: self.set_one(0), danger=True),
                            W.label("(requires an unlocked system)", dim=True)))
        self.table.view.connect("row-activated", self.on_row)
        self.rows = []

    def on_row(self, *_):
        row = self.table.selected_row()
        if row:
            self.name.set_text(row[1])

    def refresh(self):
        ec = self.ec

        def work():
            n = ec.gpio_count()
            return [ec.gpio_info(i) for i in range(n)]

        if self._pending:
            return
        self._pending = True

        def done(rows):
            self._pending = False
            self.rows = rows
            self.render()

        def err(e):
            self._pending = False
            self.show_error(e)
            self.table.set_rows([("", "Listing needs GPIO_GET v1; use 'Get by name' below", "", "")])
        self.app.worker.submit(work, done, err)

    def render(self):
        f = self.filter.get_text().strip().lower()
        self.table.set_rows([(g["index"], g["name"], g["value"], f"0x{g['flags']:08X}")
                             for g in self.rows if f in g["name"].lower()])

    def read_one(self):
        name = self.name.get_text().strip()
        self.call(lambda: self.ec.gpio_get(name), lambda v: self.result.set_text(f"{name} = {v}"))

    def set_one(self, value):
        name = self.name.get_text().strip()
        if not name:
            return
        self.action(lambda: self.ec.gpio_set(name, value),
                    title=f"Drive {name} {'high' if value else 'low'}?",
                    confirm="Changing EC GPIOs can cut power rails or reset parts of the board.",
                    success=f"{name} set to {value}")


class I2c(Panel):
    ID = "i2c"
    TITLE = "I2C Passthrough"
    CATEGORY = "Hardware"
    ICON = "network-transmit-receive-symbolic"
    SUMMARY = "Transfers on the EC I2C buses: battery, charger, sensors, TCPCs."
    COMMANDS = (P.EC_CMD_I2C_PASSTHRU,)
    DANGER = True
    AUTO_REFRESH = False
    HELP = """<b>I2C Passthrough</b>

Write then read (repeated start) on an EC I2C port. 7-bit addresses.
Example: fuel gauge 0x0B, register 0x0D (state of charge): write <tt>0d</tt>, read 2.
Protected buses return ACCESS_DENIED.
<b>Scan</b>: 1-byte read at 0x08-0x77.
Read-only mode: at most 2 bytes written, then a read."""

    def build(self):
        s = self.section("Transfer")
        self.port = W.spin(0, 15, 0)
        self.addr = W.entry("0x0b", 6, mono=True)
        self.wdata = W.entry("", 30, placeholder="hex bytes to write, e.g. 0d", mono=True)
        self.rlen = W.spin(0, 128, 2)
        s.add_widget(W.hbox(W.label("Port"), self.port, W.label("Address (7-bit)"), self.addr))
        s.add_widget(W.hbox(W.label("Write"), self.wdata, W.label("then read"), self.rlen,
                            W.label("bytes"), W.button("Transfer", self.xfer, suggested=True)))
        self.out = s.add_widget(W.TextLog(height=140))
        sc = self.section("Bus tools")
        self.prot = W.label("", selectable=True)
        sc.add_widget(W.hbox(W.button("Scan bus", self.scan),
                             W.button("Is port protected?", self.protected), self.prot))

    def _addr(self):
        return int(self.addr.get_text().strip(), 16 if not self.addr.get_text().strip()
                   .lower().startswith("0x") else 0)

    def xfer(self):
        try:
            port, addr = int(self.port.get_value()), self._addr()
            data = bytes.fromhex(self.wdata.get_text().replace("0x", "").replace(",", " "))
        except ValueError:
            W.message(self.window, "Invalid input", "Address and data must be hex.", error=True)
            return
        n = int(self.rlen.get_value())
        writes = len(data) > 2 or (data and n == 0)
        self.action(lambda: self.ec.i2c_xfer(port, addr, data, n),
                    confirm=f"Write {data.hex(' ')} to 0x{addr:02X} on port {port}? Writing to "
                            "the wrong device or register can misconfigure hardware."
                    if writes else None,
                    then=lambda d: self.out.append(
                        f"port {port} addr 0x{addr:02X} wr [{data.hex(' ')}] rd {n}: "
                        f"{d.hex(' ') if d else '(no data)'}\n"))

    def scan(self):
        port = int(self.port.get_value())
        if not W.confirm(self.window, f"Scan I2C port {port}?",
                         "Reads one byte from every address 0x08-0x77. Some devices react to "
                         "reads. Continue?", "Scan", danger=False):
            return

        def work():
            found = []
            for a in range(0x08, 0x78):
                try:
                    self.ec.i2c_xfer(port, a, b"", 1)
                    found.append(a)
                except Exception:  # noqa: BLE001
                    pass
            return found
        self.call(work, lambda f: self.out.append(
            f"port {port}: devices at {', '.join(f'0x{a:02X}' for a in f) or 'none'}\n"))

    def protected(self):
        port = int(self.port.get_value())
        self.call(lambda: self.ec.i2c_protect_status(port),
                  lambda p: self.prot.set_text(f"port {port}: {'protected' if p else 'not protected'}"))


class HostEvents(Panel):
    ID = "hostevents"
    TITLE = "Host Events"
    CATEGORY = "Hardware"
    ICON = "mail-unread-symbolic"
    SUMMARY = "Pending EC to OS events and the SCI, SMI and wake masks."
    COMMANDS = (P.EC_CMD_HOST_EVENT, P.EC_CMD_HOST_EVENT_GET_B)
    MEMMAP = True
    DANGER = True
    HELP = """<b>Host Events</b>

EC to OS event bits (lid, AC, battery, thermal, PD, ...).
<tt>MAIN       </tt> pending for the OS
<tt>B          </tt> copy for firmware
<tt>SCI_MASK   </tt> raise an ACPI SCI
<tt>SMI_MASK   </tt> raise an SMI
<tt>*_WAKE_MASK</tt> wake from S0ix, S3, S5
Masks are reprogrammed by firmware and the kernel on boot and suspend."""

    def build(self):
        types = [t for t in P.HOST_EVENT_MASK_TYPES]
        self.types = types
        self.table = W.Table(["#", "Event"] + [n for _, n, _ in types], height=420)
        self.body.pack_start(self.table, True, True, 0)
        ed = self.section("Edit")
        self.mtype = W.combo([(str(i), f"{n}: {d}") for i, n, d in types], 5)
        self.event = W.combo([(str(c), f"{c} {n}") for c, n in P.HOST_EVENT_NAMES.items()], 1)
        ed.add_widget(W.hbox(self.mtype))
        ed.add_widget(W.hbox(self.event, W.button("Set bit", lambda: self.edit(True)),
                             W.button("Clear bit", lambda: self.edit(False))))
        ed.add_widget(W.hbox(W.button("Clear all pending (MAIN)", self.clear_main),
                             W.button("Clear B", self.clear_b)))
        self.values = {}

    def refresh(self):
        ec = self.ec
        fns = {f"m{i}": (lambda i=i: ec.host_event_get(i)) for i, _n, _d in self.types}
        self.fetch(fns, self.update)

    def update(self, r):
        self.values = {i: r[f"m{i}"] for i, _n, _d in self.types if r.ok(f"m{i}")}
        rows = []
        for code, name in P.HOST_EVENT_NAMES.items():
            bit = 1 << (code - 1)
            cells = []
            for i, _n, _d in self.types:
                if i in self.values:
                    cells.append("●" if self.values[i] & bit else "")
                else:
                    cells.append("n/a")
            rows.append((code, name, *cells))
        self.table.set_rows(rows)

    def edit(self, set_bit):
        mtype = int(self.mtype.get_active_id())
        code = int(self.event.get_active_id())
        if mtype not in self.values:
            W.message(self.window, "This mask can't be read on this EC")
            return
        bit = 1 << (code - 1)
        if mtype in (0, 1):
            if set_bit:
                W.message(self.window, "Pending events can only be cleared")
                return
            self.action(lambda: self.ec.host_event_clear(mtype, bit))
            return
        new = (self.values[mtype] | bit) if set_bit else (self.values[mtype] & ~bit)
        self.action(lambda: self.ec.host_event_set(mtype, new),
                    confirm=f"Set {P.HOST_EVENT_MASK_TYPES[mtype][1]} to 0x{new:X}? Wrong "
                            "masks can stop lid/power events reaching the OS or prevent wake.",
                    success="Mask updated")

    def clear_main(self):
        v = self.values.get(0, 0xFFFFFFFFFFFFFFFF)
        self.action(lambda: self.ec.host_event_clear(0, v or 0xFFFFFFFF),
                    success="Pending events cleared")

    def clear_b(self):
        v = self.values.get(1, 0xFFFFFFFFFFFFFFFF)
        self.action(lambda: self.ec.host_event_clear(1, v or 0xFFFFFFFF), success="B cleared")


class Rtc(Panel):
    ID = "rtc"
    TITLE = "Real-Time Clock"
    CATEGORY = "Hardware"
    ICON = "alarm-symbolic"
    SUMMARY = "EC clock, sync to system time, wake alarm."
    COMMANDS = (P.EC_CMD_RTC_GET_VALUE,)
    HELP = """<b>Real-Time Clock</b>

EC RTC, seconds since 1970 UTC. Mostly ARM boards.
<b>Alarm</b>: wake in N seconds, from suspend or S5 where supported.
Also exposed as <tt>/dev/rtcN</tt> (<tt>cros-ec-rtc</tt>)."""

    def build(self):
        s = self.section("Clock")
        self.kv = s.add_widget(W.KVGrid())
        s.add_widget(W.hbox(W.button("Set EC clock to system time", self.sync)))
        a = self.section("Wake alarm")
        self.alarm = W.spin(1, 30 * 86400, 600, step=60)
        a.add_widget(W.hbox(W.label("Wake in"), self.alarm, W.label("seconds"),
                            W.button("Set alarm", self.set_alarm),
                            W.button("Clear alarm", lambda: self.action(
                                lambda: self.ec.rtc_set_alarm(0), success="Alarm cleared"))))

    def refresh(self):
        self.fetch({"t": self.ec.rtc_get, "a": self.ec.rtc_get_alarm}, self.update)

    def update(self, r):
        t = r.value_or_error("t")
        if isinstance(t, int):
            dt = datetime.datetime.fromtimestamp(t, datetime.timezone.utc)
            self.kv.set("EC time (UTC)", dt.strftime("%Y-%m-%d %H:%M:%S"))
            self.kv.set("EC time (local)", dt.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"))
            self.kv.set("Offset from system clock", f"{t - int(time.time()):+d} s")
        else:
            self.kv.set("EC time", t)
        a = r.value_or_error("a")
        self.kv.set("Alarm", ("in " + W.fmt_duration(a)) if isinstance(a, int) and a else
                    "not set" if isinstance(a, int) else a)

    def sync(self):
        self.action(lambda: self.ec.rtc_set(int(time.time())), success="EC clock synchronised")

    def set_alarm(self):
        n = int(self.alarm.get_value())
        self.action(lambda: self.ec.rtc_set_alarm(n), success=f"Alarm set for {W.fmt_duration(n)}")

