"""Sensor panels: motion sensors / lid angle, ADC channels."""

from __future__ import annotations

from ... import protocol as P
from ..panel import Panel
from .. import widgets as W


class Motion(Panel):
    ID = "motion"
    TITLE = "Motion Sensors & Lid"
    CATEGORY = "Sensors"
    ICON = "find-location-symbolic"
    SUMMARY = "Accelerometers, gyros, light sensors, lid angle, tablet and wake angles."
    COMMANDS = (P.EC_CMD_MOTION_SENSE_CMD,)
    HELP = """<b>Motion Sensors &amp; Lid</b>

<b>Lid angle</b>: from base and lid accelerometers. n/a when unreliable.
<b>Tablet-mode angle</b>: lid angle (with hysteresis) above which the EC
reports tablet mode.
<b>Keyboard wake angle</b>: keyboard wakes the machine only below this angle.
<b>ODR</b>: output data rate, mHz. <b>Range</b>: g or dps.
Raw accelerometer values: about 1024 per g."""

    def build(self):
        sec = self.section("Lid")
        self.kv = sec.add_widget(W.KVGrid())
        self.tab_angle = W.spin(0, 360, 200)
        self.tab_hys = W.spin(0, 45, 10)
        sec.add_widget(W.hbox(W.label("Tablet mode above"), self.tab_angle, W.label("° ±"),
                              self.tab_hys, W.label("°"),
                              W.button("Set", self.set_tablet)))
        self.wake = W.spin(0, 360, 180)
        sec.add_widget(W.hbox(W.label("Keyboard wake angle"), self.wake, W.label("°"),
                              W.button("Set", self.set_wake)))
        s = self.section("Sensors")
        self.table = s.add_widget(W.Table(["#", "Type", "Location", "Chip", "X", "Y", "Z",
                                           "ODR (mHz)", "Range"], height=170))
        self.info = {}
        self._loaded = False

    def refresh(self):
        ec = self.ec
        fns = {"dump": ec.motion_dump, "lid": ec.lid_angle, "tab": ec.tablet_mode_angle,
               "wake": ec.kb_wake_angle, "als": ec.als_memmap}
        if not self._loaded:
            def meta():
                d = ec.motion_dump()
                out = {}
                for i in range(d["count"]):
                    entry = {}
                    for key, fn in (("info", lambda i=i: ec.motion_info(i)),
                                    ("odr", lambda i=i: ec.motion_param(P.MOTIONSENSE_CMD_SENSOR_ODR, i)),
                                    ("range", lambda i=i: ec.motion_param(P.MOTIONSENSE_CMD_SENSOR_RANGE, i))):
                        try:
                            entry[key] = fn()
                        except Exception as e:  # noqa: BLE001
                            entry[key] = e
                    out[i] = entry
                return out
            fns["meta"] = meta
        self.fetch(fns, self.update)

    def update(self, r):
        if r.ok("meta"):
            self.info = r["meta"]
            self._loaded = True
        lid = r.value_or_error("lid")
        if isinstance(lid, Exception):
            self.kv.set("Lid angle", lid)
        else:
            self.kv.set("Lid angle", f"{lid}°" if lid is not None else "unreliable")
        tab = r.value_or_error("tab")
        self.kv.set("Tablet-mode threshold", f"{tab['lid_angle']}° ± {tab['hysteresis']}°"
                    if isinstance(tab, dict) else tab)
        self.kv.set("Keyboard wake angle", f"{r['wake']}°" if r.ok("wake") else r.err("wake"))
        als = r["als"]
        if als and any(als):
            self.kv.set("Ambient light (memmap)", f"{als[0]} lux")
        d = r.value_or_error("dump")
        if isinstance(d, dict):
            self.kv.set("Sensors", d["count"])
            rows = []
            for s in d["sensors"]:
                meta = self.info.get(s["sensor"], {})
                info = meta.get("info")
                info = info if isinstance(info, dict) else {}
                odr, rng = meta.get("odr"), meta.get("range")
                rows.append((s["sensor"], info.get("type", "?"), info.get("location", "?"),
                             info.get("chip", "?"), *s["data"],
                             odr if isinstance(odr, int) else "n/a",
                             rng if isinstance(rng, int) else "n/a"))
            self.table.set_rows(rows)
        else:
            self.kv.set("Sensors", d)

    def set_tablet(self):
        a, h = int(self.tab_angle.get_value()), int(self.tab_hys.get_value())
        self.action(lambda: self.ec.tablet_mode_angle(a, h), success="Tablet-mode threshold set")

    def set_wake(self):
        v = int(self.wake.get_value())
        self.action(lambda: self.ec.kb_wake_angle(v), success="Keyboard wake angle set")


class Adc(Panel):
    ID = "adc"
    TITLE = "ADC Channels"
    CATEGORY = "Sensors"
    ICON = "applications-science-symbolic"
    SUMMARY = "Raw ADC readings. Channels are board-specific."
    COMMANDS = (P.EC_CMD_ADC_READ,)
    HELP = """<b>ADC Channels</b>

EC_CMD_ADC_READ per channel, scaled by the board (usually mV or mA).
Channel meanings: <tt>adc_channels[]</tt> in the board's EC source."""

    def build(self):
        sec = self.section("Channels")
        self.table = sec.add_widget(W.Table(["Channel", "Value"], height=260))
        self.count = None

    def refresh(self):
        ec = self.ec

        def work():
            out = []
            limit = self.count if self.count is not None else 32
            for ch in range(limit):
                try:
                    out.append((ch, ec.adc_read(ch)))
                except Exception:  # noqa: BLE001
                    if self.count is None:
                        break
                    out.append((ch, "error"))
            return out

        def done(rows):
            if self.count is None:
                self.count = len(rows)
            self.table.set_rows(rows)
        if not self._pending:
            self._pending = True
            self.app.worker.submit(work, lambda rows: (setattr(self, "_pending", False), done(rows)),
                                   lambda e: (setattr(self, "_pending", False), self.show_error(e)))
