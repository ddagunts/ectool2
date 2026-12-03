"""Thermal panels: temperatures/thresholds and fan control."""

from __future__ import annotations

from gi.repository import Gtk

from ... import protocol as P
from ..panel import Panel
from .. import widgets as W


class Thermal(Panel):
    ID = "thermal"
    TITLE = "Temperatures"
    CATEGORY = "Thermal"
    ICON = "power-profile-performance-symbolic"
    SUMMARY = "Temperature sensors, history, thermal thresholds."
    COMMANDS = (P.EC_CMD_TEMP_SENSOR_GET_INFO, P.EC_CMD_THERMAL_GET_THRESHOLD)
    MEMMAP = True
    DANGER = True
    HELP = """<b>Temperatures</b>

Readings: memory map, whole Kelvin. Names: EC_CMD_TEMP_SENSOR_GET_INFO.

<b>Thresholds</b> (EC_CMD_THERMAL_GET/SET_THRESHOLD v1)
<tt>warn   </tt> host event THROTTLE_START
<tt>high   </tt> EC asserts PROCHOT
<tt>halt   </tt> EC powers the machine off
<tt>release</tt> level clears here (0: at the trigger)
<tt>fan off, fan max</tt> fan curve for this sensor

0 means not used. Changes last until EC reboot."""

    def build(self):
        sec = self.section("Sensors")
        self.table = sec.add_widget(W.Table(
            ["#", "Name", "Type", "Temperature", "Status", "Warn", "High", "Halt", "Fan off",
             "Fan max"], height=200))
        self.table.view.get_selection().connect("changed", lambda *_: self.load_thresholds())
        g = self.section(f"Temperature history (°{self.config['temp_unit']})")
        self.graph = g.add_widget(W.Graph(unit=f"°{self.config['temp_unit']}",
                                          points=self.config["graph_points"]))
        ed = self.section("Edit thresholds for the selected sensor",
                          f"Values in °{self.config['temp_unit']}. 0 means \"not used\" "
                          "(for a release value: clears at the trigger temperature).")
        grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        self.spins = {}
        names = [("host0", "Warn"), ("host1", "High"), ("host2", "Halt"),
                 ("rel0", "Warn release"), ("rel1", "High release"), ("rel2", "Halt release"),
                 ("fan_off", "Fan off"), ("fan_max", "Fan max")]
        for i, (key, title) in enumerate(names):
            s = W.spin(0, 600, 0)
            self.spins[key] = s
            grid.attach(W.label(title, dim=True), (i % 4) * 2, i // 4, 1, 1)
            grid.attach(s, (i % 4) * 2 + 1, i // 4, 1, 1)
        ed.add_widget(grid)
        ed.add_widget(W.hbox(W.button("Apply thresholds", self.apply, danger=True),
                             W.button("Reload", self.load_thresholds)))
        self.names = {}
        self.thresholds = {}
        self._loaded_meta = False

    def refresh(self):
        ec = self.ec
        fns = {"temps": ec.temperatures}
        if not self._loaded_meta:
            def meta():
                names, thr = {}, {}
                for i in range(P.EC_TEMP_SENSOR_ENTRIES + P.EC_TEMP_SENSOR_B_ENTRIES):
                    try:
                        names[i] = ec.temp_sensor_info(i)
                    except Exception:  # noqa: BLE001
                        if i > 0 and i - 1 not in names:
                            break
                        continue
                    try:
                        thr[i] = ec.thermal_get_threshold(i)
                    except Exception:  # noqa: BLE001
                        pass
                return names, thr
            fns["meta"] = meta
        self.fetch(fns, self.update)

    def update(self, r):
        if r.ok("meta"):
            self.names, self.thresholds = r["meta"]
            self._loaded_meta = True
        temps = r.value_or_error("temps")
        if not isinstance(temps, list):
            self.show_error(temps)
            return
        rows = []
        for t in temps:
            i = t["index"]
            info = self.names.get(i, {})
            th = self.thresholds.get(i)

            def k(v):
                return self.temp(v) if v else "n/a"
            rows.append((i, info.get("name", f"sensor {i}"), info.get("type_name", "n/a"),
                         self.temp(t["kelvin"]), t["status"],
                         *(k(th["host"][j]) if th else "n/a" for j in range(3)),
                         k(th["fan_off"]) if th else "n/a", k(th["fan_max"]) if th else "n/a"))
            if t["kelvin"]:
                self.graph.add(info.get("name", f"#{i}"),
                               W.temp_to_display(t["kelvin"], self.config["temp_unit"]))
        self.graph.commit()
        self.table.set_rows(rows)
        if rows and self.table.selected_index() is None:
            self.table.view.get_selection().select_path(0)   # loads its thresholds

    def selected_sensor(self):
        row = self.table.selected_row()
        return int(row[0]) if row else None

    def load_thresholds(self):
        i = self.selected_sensor()
        if i is None:
            return
        unit = self.config["temp_unit"]

        def show(th):
            self.thresholds[i] = th
            vals = {"host0": th["host"][0], "host1": th["host"][1], "host2": th["host"][2],
                    "rel0": th["release"][0], "rel1": th["release"][1], "rel2": th["release"][2],
                    "fan_off": th["fan_off"], "fan_max": th["fan_max"]}
            for key, kelvin in vals.items():
                # 0 K = "not used"; shown as 0 in every unit (no real threshold is 0°).
                self.spins[key].set_value(round(W.temp_to_display(kelvin, unit)) if kelvin else 0)
        self.call(lambda: self.ec.thermal_get_threshold(i), show)

    def apply(self):
        i = self.selected_sensor()
        if i is None:
            W.message(self.window, "Select a sensor in the table first")
            return
        unit = self.config["temp_unit"]

        def k(key):
            v = self.spins[key].get_value()
            if v == 0:
                return 0                      # "not used"
            return max(0, W.temp_from_display(v, unit))
        cfg = {"host": [k("host0"), k("host1"), k("host2")],
               "release": [k("rel0"), k("rel1"), k("rel2")],
               "fan_off": k("fan_off"), "fan_max": k("fan_max")}
        summary = ", ".join(f"{n} {self.temp(v) if v else 'off'}" for n, v in
                            zip(("warn", "high", "halt"), cfg["host"]))
        self.action(lambda: self.ec.thermal_set_threshold(i, cfg),
                    title=f"Change thresholds of sensor {i}?",
                    confirm=f"New limits: {summary}; fan {self.temp(cfg['fan_off'])} to "
                            f"{self.temp(cfg['fan_max'])}. Setting these too high can let the "
                            "machine overheat. Changes last until the EC reboots.",
                    success="Thresholds updated",
                    then=lambda _: setattr(self, "_loaded_meta", False))


class Fans(Panel):
    ID = "fans"
    TITLE = "Fans"
    CATEGORY = "Thermal"
    ICON = "weather-windy-symbolic"
    SUMMARY = "Fan speed, target, duty. Automatic, fixed RPM or fixed duty."
    COMMANDS = (P.EC_CMD_PWM_GET_FAN_TARGET_RPM, P.EC_CMD_PWM_SET_FAN_TARGET_RPM,
                P.EC_CMD_PWM_SET_FAN_DUTY, P.EC_CMD_THERMAL_AUTO_FAN_CTRL)
    DANGER = True
    HELP = """<b>Fans</b>

<b>Automatic</b>: EC thermal loop sets the speed. Default.
<b>Fixed RPM</b>, <b>fixed duty</b>: override until Automatic or EC reboot.
The EC still enforces the high and halt thresholds.
Fan "All fans" uses the version 0 command for every fan."""

    def build(self):
        sec = self.section("Status")
        self.kv = sec.add_widget(W.KVGrid())
        g = self.section("Fan speed history (rpm)")
        self.graph = g.add_widget(W.Graph(unit="rpm", points=self.config["graph_points"], y_min=0))
        ctl = self.section("Control")
        self.fan = W.combo([("all", "All fans")], 0)
        ctl.add_widget(W.hbox(W.label("Fan"), self.fan))
        self.rpm = W.spin(0, 10000, 3000, step=100)
        self.duty = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.duty.set_value(50)
        self.duty.set_size_request(240, -1)
        ctl.add_widget(W.hbox(W.button("Automatic", self.set_auto, suggested=True),
                              W.label("Thermal control by the EC (recommended)", dim=True)))
        ctl.add_widget(W.hbox(W.button("Set RPM", self.set_rpm), self.rpm, W.label("rpm", dim=True)))
        ctl.add_widget(W.hbox(W.button("Set duty", self.set_duty), self.duty,
                              W.label("%", dim=True)))
        self.nfans = -1

    def fan_index(self):
        fid = self.fan.get_active_id()
        return None if fid in (None, "all") else int(fid)

    def refresh(self):
        ec = self.ec
        self.fetch({"fans": ec.fan_speeds, "target": ec.fan_target_rpm,
                    "duty": lambda: ec.fan_get_duty(0), "auto": lambda: ec.fan_is_auto(0)},
                   self.update)

    def update(self, r):
        fans = r.value_or_error("fans")
        if isinstance(fans, list):
            if len(fans) != self.nfans:
                self.nfans = len(fans)
                self.fan.remove_all()
                self.fan.append("all", "All fans")
                for f in fans:
                    self.fan.append(str(f["index"]), f"Fan {f['index']}")
                self.fan.set_active(0)
            if not fans:
                self.kv.set("Fans", "no fan reported by the EC (fanless design?)")
            for f in fans:
                self.kv.set(f"Fan {f['index']}", "STALLED" if f["stalled"] else f["rpm"],
                            "" if f["stalled"] else "rpm")
                self.graph.add(f"fan {f['index']}", 0 if f["stalled"] else f["rpm"])
            self.graph.commit()
        else:
            self.kv.set("Fans", fans)
        self.kv.set("Target (fan 0)", r.value_or_error("target"),
                    "rpm" if r.ok("target") else "")
        self.kv.set("Duty (fan 0)", r.value_or_error("duty"), "%" if r.ok("duty") else "")
        a = r.value_or_error("auto")
        self.kv.set("Control (fan 0)", ("automatic" if a else "manual") if isinstance(a, bool)
                    else "unknown (needs newer firmware)")

    def set_auto(self):
        idx = self.fan_index()
        self.action(lambda: self.ec.fan_auto(idx), success="Fan returned to automatic control")

    def set_rpm(self):
        idx, rpm = self.fan_index(), int(self.rpm.get_value())
        self.action(lambda: self.ec.fan_set_rpm(rpm, idx),
                    confirm="The fan will stop. The machine relies on throttling to stay cool "
                            "and may shut down under load." if rpm == 0 else None,
                    success=f"Fan target {rpm} rpm")

    def set_duty(self):
        idx, pct = self.fan_index(), int(self.duty.get_value())
        self.action(lambda: self.ec.fan_set_duty(pct, idx),
                    confirm="The fan will stop. The machine relies on throttling to stay cool "
                            "and may shut down under load." if pct == 0 else None,
                    success=f"Fan duty {pct} %")
