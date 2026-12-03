"""Power panels: battery, charging, power & switches, USB-C / PD."""

from __future__ import annotations

from gi.repository import Gtk

from ... import protocol as P
from ..panel import Panel
from .. import widgets as W


def decode_pdo(pdo: int) -> str:
    """Human-readable USB-PD Power Data Object."""
    kind = pdo >> 30
    if kind == 0:  # fixed
        mv, ma = ((pdo >> 10) & 0x3FF) * 50, (pdo & 0x3FF) * 10
        extra = []
        if pdo & (1 << 29):
            extra.append("dual-role power")
        if pdo & (1 << 27):
            extra.append("unconstrained")
        if pdo & (1 << 26):
            extra.append("USB comms")
        if pdo & (1 << 25):
            extra.append("dual-role data")
        return f"Fixed {mv / 1000:.1f} V @ {ma / 1000:.2f} A ({mv * ma / 1e6:.1f} W)" + \
            (f"  [{', '.join(extra)}]" if extra else "")
    if kind == 1:  # battery
        return (f"Battery {((pdo >> 10) & 0x3FF) * 50 / 1000:.1f}-"
                f"{((pdo >> 20) & 0x3FF) * 50 / 1000:.1f} V, {(pdo & 0x3FF) * 250 / 1000:.1f} W")
    if kind == 2:  # variable
        return (f"Variable {((pdo >> 10) & 0x3FF) * 50 / 1000:.1f}-"
                f"{((pdo >> 20) & 0x3FF) * 50 / 1000:.1f} V @ {(pdo & 0x3FF) * 10 / 1000:.2f} A")
    # augmented (PPS)
    return (f"PPS {((pdo >> 8) & 0xFF) * 100 / 1000:.1f}-{((pdo >> 17) & 0xFF) * 100 / 1000:.1f} V"
            f" @ {(pdo & 0x7F) * 50 / 1000:.2f} A")


class Battery(Panel):
    ID = "battery"
    TITLE = "Battery"
    CATEGORY = "Power"
    ICON = "battery-good-symbolic"
    SUMMARY = "Charge level, health, power, pack data."
    COMMANDS = (P.EC_CMD_BATTERY_GET_DYNAMIC, P.EC_CMD_BATTERY_GET_STATIC)
    MEMMAP = True
    HELP = """<b>Battery</b>

Source: memory map (x86) or EC_CMD_BATTERY_GET_STATIC/DYNAMIC. Read only.

<b>Health</b>: last full charge / design capacity.
<b>Rate</b>: pack current. <b>Power</b>: voltage x rate, positive when charging.
<b>Smart Battery registers</b>: raw SBS values from the fuel gauge
(EC_CMD_SB_READ_*, not on all boards)."""

    def build(self):
        top = self.section("Charge")
        self.level = Gtk.LevelBar()
        self.level.set_min_value(0)
        self.level.set_max_value(100)
        self.level.set_size_request(-1, 18)
        top.add_widget(self.level)
        self.kv = top.add_widget(W.KVGrid())
        g = self.section("Battery power (W, positive when charging)")
        self.graph = g.add_widget(W.Graph(unit="W", points=self.config["graph_points"],
                                          fmt="{:.1f}"))
        info = self.section("Pack")
        self.pack = info.add_widget(W.KVGrid())
        sb = self.section("Smart Battery registers",
                          "Raw values from the battery fuel gauge (only some boards allow this).")
        sb.add_widget(W.hbox(W.button("Read registers", self.read_sbs)))
        self.sb_table = sb.add_widget(W.Table(["Reg", "Name", "Value", "Unit"], height=200))

    def refresh(self):
        ec = self.ec
        self.fetch({"m": ec.battery_memmap, "d": lambda: ec.battery_dynamic(0),
                    "s": lambda: ec.battery_static(0)}, self.update)

    def update(self, r):
        m, d, s = r["m"], r["d"], r["s"]
        kv, pk = self.kv, self.pack
        if m and m["present"]:
            full = m["last_full_mah"] or 1
            pct = 100 * m["remaining_mah"] / full
            signed = m["rate_ma"] if m["charging"] else -m["rate_ma"] if m["discharging"] else 0
            watts = m["voltage_mv"] * signed / 1e6
            self.level.set_value(max(0, min(100, pct)))
            kv.set("State of charge", f"{pct:.1f} %")
            kv.set("Status", m["flag_names"])
            kv.set("Remaining", m["remaining_mah"], "mAh")
            kv.set("Voltage", f"{m['voltage_mv'] / 1000:.3f}", "V")
            kv.set("Rate", f"{signed:+d}", "mA")
            kv.set("Power", f"{watts:+.2f}", "W")
            if m["discharging"] and m["rate_ma"]:
                kv.set("Time to empty", W.fmt_duration(3600 * m["remaining_mah"] / m["rate_ma"]))
            elif m["charging"] and m["rate_ma"]:
                kv.set("Time to full", W.fmt_duration(
                    3600 * max(0, full - m["remaining_mah"]) / m["rate_ma"]))
            else:
                kv.set("Time estimate", "n/a")
            self.graph.add("power", watts)
            self.graph.commit()
            pk.set("Manufacturer", m["manufacturer"])
            pk.set("Model", m["model"])
            pk.set("Serial", m["serial"])
            pk.set("Chemistry", m["type"])
            pk.set("Design capacity", m["design_capacity_mah"], "mAh")
            pk.set("Last full charge", m["last_full_mah"], "mAh")
            if m["design_capacity_mah"]:
                pk.set("Health", f"{100 * m['last_full_mah'] / m['design_capacity_mah']:.1f} %")
            pk.set("Design voltage", f"{m['design_voltage_mv'] / 1000:.2f}", "V")
            pk.set("Cycle count", m["cycle_count"])
            pk.set("Battery count", m["count"])
        elif d:
            full = d["full_mah"] or 1
            pct = 100 * d["remaining_mah"] / full
            watts = d["voltage_mv"] * d["current_ma"] / 1e6
            self.level.set_value(max(0, min(100, pct)))
            kv.set("State of charge", f"{pct:.1f} %")
            kv.set("Remaining", d["remaining_mah"], "mAh")
            kv.set("Voltage", f"{d['voltage_mv'] / 1000:.3f}", "V")
            kv.set("Current", f"{d['current_ma']:+d}", "mA")
            kv.set("Power", f"{watts:+.2f}", "W")
            kv.set("Desired (charger request)", f"{d['desired_voltage_mv']} mV / "
                                                 f"{d['desired_current_ma']} mA")
            kv.set("Flags", f"0x{d['flags']:04X}")
            self.graph.add("power", watts)
            self.graph.commit()
        else:
            kv.set("Battery", "not present" if m else r.err("m") or r.err("d"))
        if s:
            pk.set("Manufacturer", s["manufacturer"])
            pk.set("Model", s["model"])
            pk.set("Serial", s["serial"])
            pk.set("Chemistry", s["type"])
            pk.set("Design capacity", s["design_capacity_mah"], "mAh")
            pk.set("Design voltage", f"{s['design_voltage_mv'] / 1000:.2f}", "V")
            pk.set("Cycle count", s["cycle_count"])

    def read_sbs(self):
        ec = self.ec

        def work():
            rows = []
            for reg, name, unit in P.SB_WORD_REGS:
                try:
                    v = ec.sb_read_word(reg)
                    if unit == "0.1 K":
                        shown = f"{v} ({self.temp(v / 10)})"
                    elif unit == "mA":
                        shown = str(v - 65536 if v >= 32768 else v)
                    elif unit == "date":
                        shown = f"{1980 + (v >> 9)}-{(v >> 5) & 0xF:02d}-{v & 0x1F:02d}"
                    elif unit == "flags":
                        shown = f"0x{v:04X}"
                    else:
                        shown = str(v)
                except Exception as e:  # noqa: BLE001
                    shown = W.describe_error(e)
                rows.append((f"0x{reg:02X}", name, shown, unit))
            for reg, name in P.SB_BLOCK_REGS:
                try:
                    raw = ec.sb_read_block(reg)
                    n = raw[0] if raw and raw[0] < len(raw) else len(raw)
                    txt = raw[1:1 + n].decode("ascii", "replace") if raw else ""
                    shown = txt if txt.isprintable() else raw.hex()
                except Exception as e:  # noqa: BLE001
                    shown = W.describe_error(e)
                rows.append((f"0x{reg:02X}", name, shown, "text"))
            return rows

        self.call(work, self.sb_table.set_rows)


class Charging(Panel):
    ID = "charging"
    TITLE = "Charging & Limits"
    CATEGORY = "Power"
    ICON = "ac-adapter-symbolic"
    SUMMARY = "Charge mode, charge limit, current limits, charger parameters."
    COMMANDS = (P.EC_CMD_CHARGE_STATE, P.EC_CMD_CHARGE_CONTROL, P.EC_CMD_CHARGE_CURRENT_LIMIT)
    DANGER = True
    HELP = """<b>Charging &amp; Limits</b>

<b>Charge mode</b> (EC_CMD_CHARGE_CONTROL)
<tt>Normal   </tt> charge as usual
<tt>Idle     </tt> run from AC, do not charge
<tt>Discharge</tt> run from battery with AC connected
Usually reset to Normal on AC unplug or EC reboot.

<b>Charge limit</b>: keeps the battery between Lower and Upper percent while
on AC. Needs CHARGE_CONTROL v2 or newer. -1 / -1 disables it.

<b>Charge current limit</b>: cap on battery charge current (mA). Lasts until
the next AC change or EC reset.
<b>External power limit</b>: cap on adapter input.

<b>Battery cutoff</b>: disconnects the battery. The machine turns off and
does not power on until AC is connected."""

    def build(self):
        st = self.section("Charger state")
        self.kv = st.add_widget(W.KVGrid())

        cc = self.section("Charge mode",
                          "Normal: charge. Idle: hold charge on AC. "
                          "Discharge: run from battery on AC.")
        row = Gtk.Box(spacing=12)
        self.mode_buttons = {}
        group = None
        for mode, name in P.CHARGE_CONTROL_MODES.items():
            rb = Gtk.RadioButton.new_with_label_from_widget(group, name.capitalize())
            group = group or rb
            self.mode_buttons[mode] = rb
            row.pack_start(rb, False, False, 0)
        row.pack_start(W.button("Apply mode", self.apply_mode, suggested=True), False, False, 12)
        cc.add_widget(row)

        sus = self.section("Charge limit (battery sustainer)",
                           "Keep the battery between two percentages while on AC.")
        self.sus_lo = W.spin(-1, 100, -1)
        self.sus_hi = W.spin(-1, 100, -1)
        sus.add_widget(W.hbox(W.label("Lower %"), self.sus_lo, W.label("Upper %"), self.sus_hi,
                              W.button("Apply", self.apply_sustain, suggested=True)))
        sus.add_widget(W.hbox(W.label("Presets:", dim=True),
                              W.button("Max lifespan 55-60 %", lambda: self.preset(55, 60)),
                              W.button("Balanced 75-80 %", lambda: self.preset(75, 80)),
                              W.button("Off (charge to 100 %)", lambda: self.preset(-1, -1))))
        self.sus_status = sus

        lim = self.section("Current limits")
        self.cur_limit = W.spin(0, 20000, 2000, step=64)
        lim.add_widget(W.hbox(W.label("Battery charge current limit"), self.cur_limit,
                              W.label("mA", dim=True),
                              W.button("Apply", lambda: self.action(
                                  lambda: self.ec.charge_current_limit(int(self.cur_limit.get_value())),
                                  success="Charge current limit set")),
                              W.button("Remove limit", lambda: self.action(
                                  lambda: self.ec.charge_current_limit(0xFFFFFFFF),
                                  success="Charge current limit removed"),
                                  tooltip="Sends the maximum value, which lifts the limit")))
        self.ext_ma = W.spin(0, 65535, 3000, step=100)
        self.ext_mv = W.spin(0, 65535, 20000, step=1000)
        lim.add_widget(W.hbox(W.label("External power limit"), self.ext_ma, W.label("mA", dim=True),
                              self.ext_mv, W.label("mV", dim=True),
                              W.button("Apply", lambda: self.action(
                                  lambda: self.ec.external_power_limit(int(self.ext_ma.get_value()),
                                                                       int(self.ext_mv.get_value())),
                                  success="External power limit set")),
                              W.button("Clear", lambda: self.action(
                                  self.ec.external_power_limit, success="External power limit cleared"))))

        params = self.section("Charger parameters (CHARGE_STATE)",
                              "Charger-chip values. Setting them is for debugging only.")
        self.ptable = params.add_widget(W.Table(["Param", "Name", "Value", "Unit"], height=170))
        self.pval = W.spin(0, 0xFFFFFFFF, 0, step=1)
        params.add_widget(W.hbox(W.label("Set selected to"), self.pval,
                                 W.button("Set", self.set_param, danger=True)))

        cut = self.section("Battery cutoff (ship mode)",
                           "The machine loses power and stays off until a charger is connected.")
        cut.add_widget(W.hbox(
            W.button("Cut off at next shutdown", lambda: self.cutoff(True), danger=True),
            W.button("Cut off NOW", lambda: self.cutoff(False), danger=True)))

    def refresh(self):
        ec = self.ec
        fns = {"state": ec.charge_state, "ctl": ec.charge_control_get}
        if self._tick % 5 == 0:
            for num, name, _d, _u in P.CHARGE_STATE_PARAMS:
                fns[f"p{num}"] = (lambda n=num: ec.charge_state_get_param(n))
        self.fetch(fns, self.update)

    def update(self, r):
        s = r.value_or_error("state")
        if isinstance(s, dict):
            self.kv.set("AC present", s["ac"])
            self.kv.set("Charge voltage", s["chg_voltage_mv"], "mV")
            self.kv.set("Charge current", s["chg_current_ma"], "mA")
            self.kv.set("Input current limit", s["chg_input_current_ma"], "mA")
            self.kv.set("State of charge (display)", s["soc_pct"], "%")
        else:
            self.kv.set("Charger", s)
        c = r.value_or_error("ctl")
        if isinstance(c, dict):
            self.kv.set("Charge mode", c["mode_name"])
            lo, hi = c["sustain_lower"], c["sustain_upper"]
            self.kv.set("Sustainer", "off" if (lo, hi) == (-1, -1) or hi < 0 else f"{lo}-{hi} %")
            if not getattr(self, "_loaded_ctl", False):
                self._loaded_ctl = True
                if c["mode"] in self.mode_buttons:
                    self.mode_buttons[c["mode"]].set_active(True)
                self.sus_lo.set_value(lo)
                self.sus_hi.set_value(hi)
            self.sus_status.set_status(None)
        else:
            self.kv.set("Charge mode", c)
            self.sus_status.set_status("Reading the sustainer needs CHARGE_CONTROL v2+ "
                                       f"({W.describe_error(c)}). Setting the mode may still work.")
        rows = []
        for num, name, desc, unit in P.CHARGE_STATE_PARAMS:
            if f"p{num}" in r.values or f"p{num}" in r.errors:
                v = r.value_or_error(f"p{num}")
                rows.append((num, f"{name} ({desc})",
                             v if isinstance(v, int) else W.describe_error(v), unit))
        if rows:
            self.ptable.set_rows(rows)

    def apply_mode(self):
        mode = next(m for m, b in self.mode_buttons.items() if b.get_active())
        cur = (int(self.sus_lo.get_value()), int(self.sus_hi.get_value()))
        self.action(lambda: self.ec.charge_control_set(mode, *cur),
                    confirm="Discharge mode drains the battery while plugged in."
                    if mode == 2 else None,
                    success=f"Charge mode set to {P.CHARGE_CONTROL_MODES[mode]}")

    def preset(self, lo, hi):
        self.sus_lo.set_value(lo)
        self.sus_hi.set_value(hi)
        self.apply_sustain()

    def apply_sustain(self):
        lo, hi = int(self.sus_lo.get_value()), int(self.sus_hi.get_value())
        if (lo < 0) != (hi < 0) or (lo >= 0 and lo > hi):
            W.message(self.window, "Invalid range", "Lower must not exceed upper. -1 for both disables the limit.",
                      error=True)
            return
        mode = next(m for m, b in self.mode_buttons.items() if b.get_active())
        self.action(lambda: self.ec.charge_control_set(mode, lo, hi),
                    success="Sustainer disabled" if lo < 0 else f"Battery held at {lo}-{hi} %")

    def set_param(self):
        row = self.ptable.selected_row()
        if not row:
            W.message(self.window, "Select a parameter first")
            return
        num, value = int(row[0]), int(self.pval.get_value())
        self.action(lambda: self.ec.charge_state_set_param(num, value),
                    confirm=f"Write {value} to charger parameter {row[1]}? Wrong values can stop "
                            "charging until the EC resets.", title="Set charger parameter")

    def cutoff(self, at_shutdown):
        self.action(lambda: self.ec.battery_cutoff(at_shutdown),
                    title="Cut off the battery?",
                    confirm=("The battery will be disconnected "
                             + ("when the machine next shuts down" if at_shutdown else "IMMEDIATELY")
                             + ". The machine will not power on again until a charger is "
                               "connected. Unsaved work will be lost."),
                    ok_label="Cut off battery", success="Battery cutoff requested")


class PowerSwitches(Panel):
    ID = "power"
    TITLE = "Power & Switches"
    CATEGORY = "Power"
    ICON = "system-shutdown-symbolic"
    SUMMARY = "Switches, radios, backlight, lid, USB-A ports, hibernation."
    COMMANDS = (P.EC_CMD_SWITCH_ENABLE_WIRELESS, P.EC_CMD_HIBERNATION_DELAY,
                P.EC_CMD_USB_CHARGE_SET_MODE, P.EC_CMD_FORCE_LID_OPEN)
    MEMMAP = True
    HELP = """<b>Power &amp; Switches</b>

<b>Switches</b>: lid, power button, hardware write protect, recovery switch.
<b>Wireless</b>: EC power control for WLAN, Bluetooth and WWAN. Board-dependent.
<b>Display backlight</b>: EC backlight enable signal.
<b>Force lid open</b>: ignore the lid switch.
<b>Power button pulse</b>: send a pulse to the AP instead of the button level.
<b>USB charge port mode</b>: USB-A port power mode. Port numbers are board-specific.
<b>Hibernation delay</b>: time in G3 on battery before the EC hibernates."""

    def build(self):
        sw = self.section("Switches")
        self.kv = sw.add_widget(W.KVGrid())

        wl = self.section("Wireless radios (EC power control)")
        self.radio_checks = {}
        row = Gtk.Box(spacing=12)
        for bit, name in P.WIRELESS_NAMES.items():
            cb = Gtk.CheckButton(label=name)
            self.radio_checks[bit] = cb
            row.pack_start(cb, False, False, 0)
        row.pack_start(W.button("Apply", self.apply_wireless), False, False, 12)
        wl.add_widget(row)

        misc = self.section("Display, lid and power button")
        misc.add_widget(W.hbox(W.label("Display backlight"),
                               W.button("On", lambda: self.action(lambda: self.ec.backlight_enable(True))),
                               W.button("Off", lambda: self.action(
                                   lambda: self.ec.backlight_enable(False),
                                   confirm="The screen turns off. The On button on this page "
                                           "turns it back on."))))
        misc.add_widget(W.hbox(W.label("Force lid open"),
                               W.button("Enable", lambda: self.action(lambda: self.ec.force_lid_open(True))),
                               W.button("Disable", lambda: self.action(lambda: self.ec.force_lid_open(False)))))
        misc.add_widget(W.hbox(W.label("Power button mode"),
                               W.button("Pulse", lambda: self.action(lambda: self.ec.config_power_button(True))),
                               W.button("Level (default)",
                                        lambda: self.action(lambda: self.ec.config_power_button(False)))))

        usb = self.section("USB-A charge port mode")
        self.usb_port = W.spin(0, 15, 0)
        self.usb_mode = W.combo(P.USB_CHARGE_MODES, 4)
        self.usb_inhibit = Gtk.CheckButton(label="Inhibit charging")
        usb.add_widget(W.hbox(W.label("Port"), self.usb_port, W.label("Mode"), self.usb_mode,
                              self.usb_inhibit, W.button("Apply", self.apply_usb)))

        hib = self.section("Hibernation")
        self.hkv = hib.add_widget(W.KVGrid())
        self.hib = W.spin(1, 7 * 86400, 3600, step=60)
        hib.add_widget(W.hbox(W.label("Hibernate after"), self.hib, W.label("seconds in G3", dim=True),
                              W.button("Set", lambda: self.action(
                                  lambda: self.ec.hibernation_delay(int(self.hib.get_value())),
                                  success="Hibernation delay set"))))

        pi = self.section("Power info", "EC_CMD_POWER_INFO. Few boards implement it.")
        self.pkv = pi.add_widget(W.KVGrid())

    def refresh(self):
        ec = self.ec
        self.fetch({"sw": ec.switches, "wl": ec.wireless, "hib": ec.hibernation_delay,
                    "pi": ec.power_info}, self.update)

    def update(self, r):
        s = r.value_or_error("sw")
        if isinstance(s, dict):
            self.kv.set("Lid", "open" if s["lid_open"] else "closed")
            self.kv.set("Power button", "pressed" if s["power_button"] else "released")
            self.kv.set("Hardware write protect", "disabled" if s["wp_disabled"] else "enabled")
            self.kv.set("Dedicated recovery switch", s["recovery"])
            self.kv.set("Raw switches byte", f"0x{s['raw']:02X}")
        else:
            self.kv.set("Switches", s)
        w = r.value_or_error("wl")
        if isinstance(w, dict):
            if not getattr(self, "_wl_loaded", False):
                self._wl_loaded = True
                for bit, cb in self.radio_checks.items():
                    cb.set_active(bool(w["now"] & bit))
            self.kv.set("Radios enabled now", P.flag_names(w["now"], P.WIRELESS_NAMES))
            self.kv.set("Radios enabled in suspend", P.flag_names(w["suspend"], P.WIRELESS_NAMES))
        else:
            self.kv.set("Radios", w)
        h = r.value_or_error("hib")
        if isinstance(h, dict):
            self.hkv.set("Hibernation delay", W.fmt_duration(h["hibernate_delay_s"]))
            self.hkv.set("Time in G3", W.fmt_duration(h["time_g3_s"]))
            self.hkv.set("Time until hibernate", W.fmt_duration(h["time_remaining_s"]))
        else:
            self.hkv.set("Hibernation", h)
        p = r.value_or_error("pi")
        if isinstance(p, dict):
            for k, v in p.items():
                self.pkv.set(k.replace("_", " "), v)
        else:
            self.pkv.set("Power info", p)

    def apply_wireless(self):
        flags = sum(bit for bit, cb in self.radio_checks.items() if cb.get_active())
        self.action(lambda: self.ec.wireless_set(flags, 0xFF),
                    success="Radio power updated")

    def apply_usb(self):
        port = int(self.usb_port.get_value())
        mode = self.usb_mode.get_active()
        inhibit = self.usb_inhibit.get_active()
        self.action(lambda: self.ec.usb_charge_mode(port, mode, inhibit),
                    success=f"USB port {port} mode set")


class UsbPd(Panel):
    ID = "usbpd"
    TITLE = "USB-C / Power Delivery"
    CATEGORY = "Power"
    ICON = "drive-removable-media-symbolic"
    SUMMARY = "USB-C port state, contracts, source capabilities, roles, charge port."
    COMMANDS = (P.EC_CMD_USB_PD_PORTS, P.EC_CMD_USB_PD_POWER_INFO, P.EC_CMD_TYPEC_STATUS)
    HELP = """<b>USB-C / Power Delivery</b>

Per port: attach state, power role (source / sink), data role (DFP / UFP),
negotiated voltage and current. Select a port for details and the partner's
source capabilities (PDOs).

<b>Controls</b> (EC_CMD_USB_PD_CONTROL)
<tt>Power role</tt> force sink or source, toggle, freeze
<tt>Mux       </tt> USB, DP, dock
<tt>Swap      </tt> data, power or VCONN role swap
<tt>Charge port</tt> automatic, a given port, or none

Overrides reset on unplug or EC reboot."""

    def build(self):
        top = self.section("Ports")
        self.table = top.add_widget(W.Table(
            ["Port", "Attached", "Power role", "Data role", "Polarity", "State", "Voltage",
             "Current", "Max power", "Type", "Mux"], height=140))
        self.table.view.get_selection().connect("changed", lambda *_: self.show_details())
        det = self.section("Selected port")
        self.kv = det.add_widget(W.KVGrid())
        self.pdos = det.add_widget(W.Table(["#", "Source capability (PDO)", "Raw"], height=140,
                                           mono_cols=(2,)))
        ctl = self.section("Controls", "Apply to the selected port.")
        self.role = W.combo(P.PD_ROLE_CTRL, 0)
        self.mux = W.combo(P.PD_MUX_CTRL, 0)
        ctl.add_widget(W.hbox(W.label("Power role"), self.role, W.label("Mux"), self.mux,
                              W.button("Apply", self.apply_ctrl)))
        ctl.add_widget(W.hbox(W.label("Request swap:"),
                              W.button("Data", lambda: self.swap(1)),
                              W.button("Power", lambda: self.swap(2)),
                              W.button("VCONN", lambda: self.swap(3))))
        self.charge_port = W.combo([("-1", "Automatic"), ("-2", "Don't charge")], 0)
        ctl.add_widget(W.hbox(W.label("Charge from"), self.charge_port,
                              W.button("Apply", self.apply_charge_port)))
        self.ports = 0
        self.details = {}

    def refresh(self):
        ec = self.ec

        def work():
            n = ec.pd_ports()
            ports = []
            for p in range(n):
                entry = {"port": p}
                for key, fn in (("ctl", ec.pd_control), ("pwr", ec.pd_power_info),
                                ("tc", ec.typec_status), ("mux", ec.pd_mux_info),
                                ("chip", ec.pd_chip_info)):
                    try:
                        entry[key] = fn(p)
                    except Exception as e:  # noqa: BLE001
                        entry[key] = e
                ports.append(entry)
            return ports

        if not self._pending:
            self._pending = True

            def done(ports):
                self._pending = False
                self.update(ports)

            def err(e):
                self._pending = False
                self.show_error(e)
            self.app.worker.submit(work, done, err)

    def update(self, ports):
        if len(ports) != self.ports:
            self.ports = len(ports)
            self.charge_port.remove_all()
            self.charge_port.append("-1", "Automatic")
            self.charge_port.append("-2", "Don't charge")
            for p in range(len(ports)):
                self.charge_port.append(str(p), f"Port {p}")
            self.charge_port.set_active(0)
        rows = []
        for e in ports:
            c, pw, tc, mux = e["ctl"], e["pwr"], e["tc"], e["mux"]
            okc = isinstance(c, dict)
            okp = isinstance(pw, dict)
            okt = isinstance(tc, dict)
            attached = tc["connected"] if okt else c["connected"] if okc else "?"
            rows.append((
                e["port"], "yes" if attached is True else "no" if attached is False else "?",
                pw["role"] if okp else (c["power_role"] if okc else "?"),
                tc["data_role"] if okt else (c["data_role"] if okc else "?"),
                tc["polarity"] if okt else (f"CC{c['polarity'] + 1}" if okc else "?"),
                tc["tc_state"] if okt else (c["state"] if okc else "?"),
                f"{pw['voltage_now_mv'] / 1000:.2f} V" if okp else "n/a",
                f"{pw['current_lim_ma']} mA" if okp else "n/a",
                f"{pw['max_power_uw'] / 1e6:.1f} W" if okp else "n/a",
                pw["type"] if okp else "n/a",
                mux["names"] if isinstance(mux, dict) else "n/a"))
        self.details = {e["port"]: e for e in ports}
        self.table.set_rows(rows)
        self.show_details()

    def selected_port(self):
        row = self.table.selected_row()
        return int(row[0]) if row else (0 if self.ports else None)

    def show_details(self):
        p = self.selected_port()
        e = self.details.get(p)
        if not e:
            return
        kv = self.kv
        kv.set("Port", p)
        c, tc, chip, pw = e["ctl"], e["tc"], e["chip"], e["pwr"]
        if isinstance(c, dict):
            kv.set("PD communication", c["comms"])
            kv.set("Partner is PD capable", c["pd_capable"])
            kv.set("VCONN", c["vconn"])
            kv.set("Partner", ", ".join(n for n, f in (
                ("dual-role power", c["partner_dr_power"]), ("dual-role data", c["partner_dr_data"]),
                ("USB comms", c["partner_usb_comm"]), ("externally powered", c["partner_ext_powered"]))
                if f) or "n/a")
        else:
            kv.set("PD control", c)
        if isinstance(pw, dict):
            kv.set("Negotiated", f"{pw['voltage_now_mv']} mV now, max {pw['voltage_max_mv']} mV, "
                                 f"{pw['current_max_ma']} mA max, limit {pw['current_lim_ma']} mA")
            kv.set("Dual-role capable", pw["dualrole"])
        if isinstance(tc, dict):
            kv.set("CC state", tc["cc_state"])
            kv.set("DP pin mode", tc["dp_pin"] or "n/a")
            kv.set("PD revision", f"0x{tc['sop_revision']:04X}" if tc["sop_revision"] else "n/a")
            self.pdos.set_rows([(i + 1, decode_pdo(x), f"0x{x:08X}")
                                for i, x in enumerate(tc["source_pdos"])])
        else:
            kv.set("Type-C status", tc)
            self.pdos.set_rows([])
        if isinstance(chip, dict):
            kv.set("TCPC chip", f"VID 0x{chip['vendor_id']:04X} PID 0x{chip['product_id']:04X} "
                                f"dev 0x{chip['device_id']:04X} fw 0x{chip['fw_version']:X}")

    def apply_ctrl(self):
        p = self.selected_port()
        role, mux = self.role.get_active(), self.mux.get_active()
        if p is None or (role == 0 and mux == 0):
            return
        self.action(lambda: self.ec.pd_set(p, role, mux, 0),
                    confirm="Changing the power role or mux can disconnect the device on this "
                            "port or stop charging." if role else None,
                    success=f"Port {p} updated")

    def swap(self, kind):
        p = self.selected_port()
        if p is None:
            return
        self.action(lambda: self.ec.pd_set(p, 0, 0, kind),
                    success=f"{P.PD_SWAP_CTRL[kind]} swap requested on port {p}")

    def apply_charge_port(self):
        port = int(self.charge_port.get_active_id())
        self.action(lambda: self.ec.charge_port_override(port),
                    confirm="The machine will not charge from any port." if port == -2 else None,
                    success="Charge port set")
