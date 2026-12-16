"""High-level Chrome EC API.

:class:`ChromeEC` wraps a :class:`~ectool2.transport.Transport` and exposes one
Python method per EC operation.  Each method packs the request struct, sends
the host command, and unpacks the response into plain Python values (mostly
``dict``s with documented keys) so the GUI, the ``--dump`` report and the tests
can all share it.

Conventions
-----------
* Methods that change EC state are decorated with :func:`writes`.  When the
  instance is in read-only mode they raise :class:`ReadOnlyError` before
  anything is sent to the EC.
* Struct formats are written next to the C struct they implement, so they can
  be checked against ``cros_ec_commands.h`` (tests/test_struct_sizes.py does
  this automatically with a C compiler when one is available).
* Unsupported commands raise :class:`EcResultError` whose ``unsupported``
  property is True; callers usually show "not supported" for those.
"""

from __future__ import annotations

import functools
import struct
import time

from . import protocol as P
from .transport import EcError, EcResultError, ReadOnlyError, Transport

# Commands that never change EC state.  In read-only mode the raw command
# console only allows these.  (Some take a sub-command; those are listed in
# READ_ONLY_SUBCOMMAND_CHECKS below.)
READ_ONLY_COMMANDS = {
    0x0000, 0x0001, 0x0002, 0x0003, 0x0004, 0x0005, 0x0006, 0x0007, 0x0008, 0x0009,
    0x000B, 0x000D, 0x000E, 0x0010, 0x0011, 0x0016, 0x0018, 0x0020, 0x0022, 0x0026,
    0x0027, 0x0040, 0x0041, 0x0044, 0x0045, 0x0048, 0x0049, 0x004A, 0x0051, 0x0060,
    0x0061, 0x0063, 0x0065, 0x0070, 0x0087, 0x0088, 0x0089, 0x008D, 0x0093, 0x0097,
    0x0098, 0x009C, 0x009D, 0x00B0, 0x00B2, 0x00BB, 0x00C1, 0x00D3, 0x0102, 0x0103,
    0x0105, 0x0112, 0x0113, 0x0115, 0x0116, 0x011A, 0x011B, 0x011C, 0x011F, 0x0121,
    0x0123, 0x0124, 0x0130, 0x012C, 0x012E, 0x0133, 0x0134, 0x0403, 0x0407, 0x0409,
    0x0501, 0x0600, 0x0601,
}


def writes(fn):
    """Mark an EC method as state-changing (blocked in read-only mode)."""

    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        if self.read_only:
            raise ReadOnlyError(
                f"'{fn.__name__}' would change EC state, but read-only mode is on "
                "(Preferences > Read-only mode)")
        return fn(self, *args, **kwargs)

    wrapper.writes = True
    return wrapper


def cstr(raw: bytes) -> str:
    """Decode a NUL-terminated C string."""
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


def unpack(fmt: str, data: bytes, offset: int = 0) -> tuple:
    """struct.unpack_from that zero-pads short responses.

    Older EC firmware sometimes returns a shorter (older) version of a
    response struct; padding lets us parse what is there."""
    need = struct.calcsize(fmt) + offset
    if len(data) < need:
        data = bytes(data) + bytes(need - len(data))
    return struct.unpack_from(fmt, data, offset)


class ChromeEC:
    """The Embedded Controller, one method per operation."""

    def __init__(self, transport: Transport, read_only: bool = False):
        self.t = transport
        self.read_only = read_only
        self._versions: dict = {}
        self._features = None
        self.max_request = 0xFC
        self.max_response = 0xFC
        self.protocol = None
        try:
            info = self.protocol_info()
            self.protocol = info
            if info["max_request"] > 8:
                self.max_request = info["max_request"] - 8
            if info["max_response"] > 8:
                self.max_response = info["max_response"] - 8
        except EcError:
            pass  # protocol v2 EC: keep the conservative defaults

    # ------------------------------------------------------------------ plumbing
    @property
    def log(self):
        return self.t.log

    def cmd(self, command: int, version: int = 0, data: bytes = b"", insize: int | None = None):
        return self.t.command(command, version, data,
                              self.max_response if insize is None else insize)

    def raw(self, command: int, version: int = 0, data: bytes = b"", insize: int | None = None):
        """Send an arbitrary host command (Raw Command panel)."""
        if self.read_only and command not in READ_ONLY_COMMANDS:
            raise ReadOnlyError(
                f"{P.command_name(command)} is not on the read-only allow-list; "
                "turn off read-only mode to send it")
        return self.cmd(command, version, data, insize)

    def memmap(self, offset: int, size: int) -> bytes:
        return self.t.readmem(offset, size)

    def cmd_versions(self, command: int) -> int:
        """Bitmask of versions the EC supports for ``command`` (0 = unsupported).
        Cached."""
        if command in self._versions:
            return self._versions[command]
        mask = 0
        try:
            resp = self.cmd(P.EC_CMD_GET_CMD_VERSIONS, 1, struct.pack("<H", command), 4)
            mask = unpack("<I", resp)[0]
        except EcResultError as e:
            if e.result == P.EC_RES_INVALID_PARAM:
                mask = 0
            elif command <= 0xFF:
                try:
                    resp = self.cmd(P.EC_CMD_GET_CMD_VERSIONS, 0, struct.pack("<B", command), 4)
                    mask = unpack("<I", resp)[0]
                except EcResultError:
                    mask = 0
        self._versions[command] = mask
        return mask

    def supports(self, command: int, version: int | None = None) -> bool:
        mask = self.cmd_versions(command)
        return bool(mask) if version is None else bool(mask & (1 << version))

    def best_version(self, command: int, highest: int) -> int:
        """Highest supported version of ``command`` that is <= ``highest``.
        Falls back to 0 when the EC can't tell us."""
        mask = self.cmd_versions(command)
        for v in range(highest, -1, -1):
            if mask & (1 << v):
                return v
        return 0

    # ---------------------------------------------------------------- identity
    def hello(self) -> bool:
        """EC_CMD_HELLO: the EC adds 0x01020304 to whatever we send."""
        val = 0xA0B0C0D0
        out = unpack("<I", self.cmd(P.EC_CMD_HELLO, 0, struct.pack("<I", val), 4))[0]
        return out == (val + 0x01020304) & 0xFFFFFFFF

    def protocol_info(self) -> dict:
        """EC_CMD_GET_PROTOCOL_INFO -> ec_response_get_protocol_info (<IHHI)."""
        versions, req, resp, flags = unpack("<IHHI", self.t.command(P.EC_CMD_GET_PROTOCOL_INFO, 0, b"", 12))
        return {"versions": [v for v in range(32) if versions & (1 << v)],
                "max_request": req, "max_response": resp,
                "in_progress_supported": bool(flags & 1)}

    def get_version(self) -> dict:
        """EC_CMD_GET_VERSION -> ec_response_get_version (<32s32s32sI)."""
        ro, rw, _res, image = unpack("<32s32s32sI", self.cmd(P.EC_CMD_GET_VERSION, 0, b"", 100))
        return {"ro": cstr(ro), "rw": cstr(rw), "image": P.IMAGE_NAMES.get(image, str(image))}

    def build_info(self) -> str:
        return cstr(self.cmd(P.EC_CMD_GET_BUILD_INFO))

    def chip_info(self) -> dict:
        vendor, name, rev = unpack("<32s32s32s", self.cmd(P.EC_CMD_GET_CHIP_INFO, 0, b"", 96))
        return {"vendor": cstr(vendor), "name": cstr(name), "revision": cstr(rev)}

    def board_version(self) -> int:
        return unpack("<H", self.cmd(P.EC_CMD_GET_BOARD_VERSION, 0, b"", 2))[0]

    def sku_id(self) -> int:
        return unpack("<I", self.cmd(P.EC_CMD_GET_SKU_ID, 0, b"", 4))[0]

    def features(self) -> int:
        """EC_CMD_GET_FEATURES: 64-bit mask of enum ec_feature_code (cached)."""
        if self._features is None:
            lo, hi = unpack("<II", self.cmd(P.EC_CMD_GET_FEATURES, 0, b"", 8))
            self._features = lo | (hi << 32)
        return self._features

    def has_feature(self, bit: int) -> bool | None:
        try:
            return bool(self.features() & (1 << bit))
        except EcError:
            return None

    def feature_list(self) -> list:
        mask = self.features()
        return [(bit,) + P.FEATURE_NAMES.get(bit, (f"FEATURE_{bit}", ""))
                for bit in range(64) if mask & (1 << bit)]

    def uptime_info(self) -> dict:
        """EC_CMD_GET_UPTIME_INFO -> ec_response_uptime_info (<III + 4 x <HHI)."""
        data = self.cmd(P.EC_CMD_GET_UPTIME_INFO, 0, b"", 44)
        ms, ap_resets, flags = unpack("<III", data)
        log = []
        for i in range(4):
            cause, _res, when = unpack("<HHI", data, 12 + 8 * i)
            if cause or when:
                log.append({"cause": cause, "time_ms": when})
        return {"uptime_ms": ms, "ap_resets": ap_resets, "reset_flags": flags,
                "reset_flag_names": P.reset_flag_names(flags), "ap_reset_log": log}

    def keyboard_id(self) -> int:
        return unpack("<I", self.cmd(P.EC_CMD_GET_KEYBOARD_ID, 0, b"", 4))[0]

    def mkbp_info(self) -> dict:
        rows, cols, _ = unpack("<IIB", self.cmd(P.EC_CMD_MKBP_INFO, 0, b"", 9))
        return {"rows": rows, "cols": cols}

    def rwsig_status(self) -> int:
        return unpack("<I", self.cmd(P.EC_CMD_RWSIG_CHECK_STATUS, 0, b"", 4))[0]

    def rollback_info(self) -> dict:
        rid, minv, rwv = unpack("<iii", self.cmd(P.EC_CMD_ROLLBACK_INFO, 0, b"", 12))
        return {"id": rid, "rollback_min_version": minv, "rw_rollback_version": rwv}

    def memmap_id(self) -> dict:
        """Memory-map identity block (0x20..0x27)."""
        raw = self.memmap(P.EC_MEMMAP_ID, 8)
        return {"id": raw[0:2], "valid": raw[0:2] == b"EC", "id_version": raw[2],
                "thermal_version": raw[3], "battery_version": raw[4],
                "switches_version": raw[5], "events_version": raw[6],
                "host_cmd_flags": raw[7]}

    def supported_commands(self, progress=None) -> list:
        """Probe every known command with GET_CMD_VERSIONS.

        Returns a list of (code, name, version_mask).  ``progress(i, n)`` is
        called as we go."""
        codes = sorted(P.COMMAND_NAMES)
        out = []
        for i, code in enumerate(codes):
            if progress:
                progress(i, len(codes))
            out.append((code, P.COMMAND_NAMES[code], self.cmd_versions(code)))
        return out

    # ------------------------------------------------------------------ battery
    def battery_memmap(self) -> dict:
        """Battery data from the memory map (0x40..0x7F)."""
        raw = self.memmap(P.EC_MEMMAP_BATT_VOLT, 0x40)
        volt, rate, cap = unpack("<III", raw)
        flag, count, index = raw[0x0C], raw[0x0D], raw[0x0E]
        dcap, dvlt, lfcc, ccnt = unpack("<IIII", raw, 0x10)
        return {
            "voltage_mv": volt, "rate_ma": rate, "remaining_mah": cap,
            "flags": flag, "flag_names": P.flag_names(flag, P.BATT_FLAG_NAMES),
            "count": count, "index": index,
            "design_capacity_mah": dcap, "design_voltage_mv": dvlt,
            "last_full_mah": lfcc, "cycle_count": ccnt,
            "manufacturer": cstr(raw[0x20:0x28]), "model": cstr(raw[0x28:0x30]),
            "serial": cstr(raw[0x30:0x38]), "type": cstr(raw[0x38:0x40]),
            "present": bool(flag & P.EC_BATT_FLAG_BATT_PRESENT),
            "ac": bool(flag & P.EC_BATT_FLAG_AC_PRESENT),
            "charging": bool(flag & P.EC_BATT_FLAG_CHARGING),
            "discharging": bool(flag & P.EC_BATT_FLAG_DISCHARGING),
            "critical": bool(flag & P.EC_BATT_FLAG_LEVEL_CRITICAL),
        }

    def battery_static(self, index: int = 0) -> dict:
        """EC_CMD_BATTERY_GET_STATIC -> ec_response_battery_static_info."""
        d = self.cmd(P.EC_CMD_BATTERY_GET_STATIC, 0, struct.pack("<B", index), 40)
        dcap, dvolt, mfr, model, serial, btype, cycles = unpack("<HH8s8s8s8sI", d)
        return {"design_capacity_mah": dcap, "design_voltage_mv": dvolt,
                "manufacturer": cstr(mfr), "model": cstr(model), "serial": cstr(serial),
                "type": cstr(btype), "cycle_count": cycles}

    def battery_dynamic(self, index: int = 0) -> dict:
        """EC_CMD_BATTERY_GET_DYNAMIC -> ec_response_battery_dynamic_info (<7h)."""
        d = self.cmd(P.EC_CMD_BATTERY_GET_DYNAMIC, 0, struct.pack("<B", index), 14)
        v, i, rem, full, flags, dv, dc = unpack("<7h", d)
        return {"voltage_mv": v, "current_ma": i, "remaining_mah": rem, "full_mah": full,
                "flags": flags & 0xFFFF, "desired_voltage_mv": dv, "desired_current_ma": dc}

    def sb_read_word(self, reg: int) -> int:
        return unpack("<H", self.cmd(P.EC_CMD_SB_READ_WORD, 0, struct.pack("<B", reg), 2))[0]

    def sb_read_block(self, reg: int) -> bytes:
        return self.cmd(P.EC_CMD_SB_READ_BLOCK, 0, struct.pack("<B", reg), 32)

    # ----------------------------------------------------------------- charging
    def charge_state(self) -> dict:
        """EC_CMD_CHARGE_STATE / CHARGE_STATE_CMD_GET_STATE (<5i)."""
        d = self.cmd(P.EC_CMD_CHARGE_STATE, 0, struct.pack("<BII", 0, 0, 0), 20)
        ac, v, i, iin, soc = unpack("<5i", d)
        return {"ac": bool(ac), "chg_voltage_mv": v, "chg_current_ma": i,
                "chg_input_current_ma": iin, "soc_pct": soc}

    def charge_state_get_param(self, param: int) -> int:
        d = self.cmd(P.EC_CMD_CHARGE_STATE, 0, struct.pack("<BII", 1, param, 0), 4)
        return unpack("<I", d)[0]

    @writes
    def charge_state_set_param(self, param: int, value: int) -> None:
        self.cmd(P.EC_CMD_CHARGE_STATE, 0, struct.pack("<BII", 2, param, value & 0xFFFFFFFF), 0)

    def charge_control_get(self) -> dict:
        """EC_CMD_CHARGE_CONTROL v2+ GET -> ec_response_charge_control (<IbbBB)."""
        ver = self.best_version(P.EC_CMD_CHARGE_CONTROL, 3)
        if ver < 2:
            raise EcResultError(P.EC_CMD_CHARGE_CONTROL, ver, P.EC_RES_INVALID_VERSION)
        d = self.cmd(P.EC_CMD_CHARGE_CONTROL, ver,
                     struct.pack("<IBBbb", 0, P.EC_CHARGE_CONTROL_CMD_GET, 0, 0, 0), 8)
        mode, lower, upper, flags, _ = unpack("<IbbBB", d)
        return {"version": ver, "mode": mode,
                "mode_name": P.CHARGE_CONTROL_MODES.get(mode, str(mode)),
                "sustain_lower": lower, "sustain_upper": upper,
                "no_idle": bool(flags & P.EC_CHARGE_CONTROL_FLAG_NO_IDLE)}

    @writes
    def charge_control_set(self, mode: int, lower: int = -1, upper: int = -1,
                           no_idle: bool = False) -> None:
        """Set charge mode (NORMAL/IDLE/DISCHARGE) and the battery sustainer
        window [lower, upper] in percent (-1, -1 disables the sustainer)."""
        ver = self.best_version(P.EC_CMD_CHARGE_CONTROL, 3)
        if ver >= 2:
            flags = P.EC_CHARGE_CONTROL_FLAG_NO_IDLE if (no_idle and ver >= 3) else 0
            data = struct.pack("<IBBbb", mode, P.EC_CHARGE_CONTROL_CMD_SET, flags, lower, upper)
        else:
            data = struct.pack("<I", mode)
        self.cmd(P.EC_CMD_CHARGE_CONTROL, ver, data, 0)

    @writes
    def charge_current_limit(self, ma: int) -> None:
        """EC_CMD_CHARGE_CURRENT_LIMIT: cap battery charge current (mA).
        Lasts until the next EC reset / AC change on most boards."""
        self.cmd(P.EC_CMD_CHARGE_CURRENT_LIMIT, 0, struct.pack("<I", ma), 0)

    @writes
    def external_power_limit(self, ma: int = 0xFFFF, mv: int = 0xFFFF) -> None:
        """EC_CMD_EXTERNAL_POWER_LIMIT v1; 0xFFFF clears a limit."""
        self.cmd(P.EC_CMD_EXTERNAL_POWER_LIMIT, 1, struct.pack("<HH", ma, mv), 0)

    @writes
    def battery_cutoff(self, at_shutdown: bool = False) -> None:
        """EC_CMD_BATTERY_CUT_OFF: ship mode.  The machine loses battery power
        (immediately, or when it next shuts down) until AC is connected."""
        if at_shutdown:
            self.cmd(P.EC_CMD_BATTERY_CUT_OFF, 1, struct.pack("<B", 1), 0)
        else:
            self.cmd(P.EC_CMD_BATTERY_CUT_OFF, 0, b"", 0)

    def power_info(self) -> dict:
        d = self.cmd(P.EC_CMD_POWER_INFO, 0, b"", 12)
        usb_type, vac, vsys, isys, ilim = unpack("<IHHHH", d)
        return {"usb_dev_type": usb_type, "voltage_ac_mv": vac, "voltage_system_mv": vsys,
                "current_system_ma": isys, "usb_current_limit_ma": ilim}

    def hibernation_delay(self, seconds: int = 0) -> dict:
        """EC_CMD_HIBERNATION_DELAY.  seconds=0 only reads; >0 sets the delay
        (time in G3 before the EC hibernates)."""
        if seconds and self.read_only:
            raise ReadOnlyError("setting the hibernation delay changes EC state")
        d = self.cmd(P.EC_CMD_HIBERNATION_DELAY, 0, struct.pack("<I", seconds), 12)
        g3, remaining, delay = unpack("<III", d)
        return {"time_g3_s": g3, "time_remaining_s": remaining, "hibernate_delay_s": delay}

    # ------------------------------------------------------------------ thermal
    def temperatures(self) -> list:
        """All temperature sensors from the memory map.

        Returns a list of dicts: index, raw, kelvin (None if not valid), status."""
        out = []
        raw = self.memmap(P.EC_MEMMAP_TEMP_SENSOR, P.EC_TEMP_SENSOR_ENTRIES)
        version = self.memmap(P.EC_MEMMAP_THERMAL_VERSION, 1)[0]
        if version >= 2:
            raw += self.memmap(P.EC_MEMMAP_TEMP_SENSOR_B, P.EC_TEMP_SENSOR_B_ENTRIES)
        for i, v in enumerate(raw):
            if v == P.EC_TEMP_SENSOR_NOT_PRESENT:
                continue
            status = {P.EC_TEMP_SENSOR_ERROR: "error",
                      P.EC_TEMP_SENSOR_NOT_POWERED: "not powered",
                      P.EC_TEMP_SENSOR_NOT_CALIBRATED: "not calibrated"}.get(v, "ok")
            kelvin = v + P.EC_TEMP_SENSOR_OFFSET if status == "ok" else None
            out.append({"index": i, "raw": v, "kelvin": kelvin, "status": status})
        return out

    def temp_sensor_info(self, index: int) -> dict:
        d = self.cmd(P.EC_CMD_TEMP_SENSOR_GET_INFO, 0, struct.pack("<B", index), 33)
        name, stype = unpack("<32sB", d)
        return {"name": cstr(name), "type": stype,
                "type_name": P.TEMP_SENSOR_TYPES.get(stype, str(stype))}

    def thermal_get_threshold(self, sensor: int) -> dict:
        """EC_CMD_THERMAL_GET_THRESHOLD v1 -> struct ec_thermal_config (<8I),
        all values in Kelvin."""
        d = self.cmd(P.EC_CMD_THERMAL_GET_THRESHOLD, 1, struct.pack("<I", sensor), 32)
        v = unpack("<8I", d)
        return {"host": list(v[0:3]), "release": list(v[3:6]),
                "fan_off": v[6], "fan_max": v[7]}

    @writes
    def thermal_set_threshold(self, sensor: int, cfg: dict) -> None:
        vals = list(cfg["host"]) + list(cfg["release"]) + [cfg["fan_off"], cfg["fan_max"]]
        self.cmd(P.EC_CMD_THERMAL_SET_THRESHOLD, 1, struct.pack("<I8I", sensor, *vals), 0)

    # --------------------------------------------------------------------- fans
    def fan_speeds(self) -> list:
        """Fan RPMs from the memory map: list of (index, rpm|'stalled')."""
        raw = self.memmap(P.EC_MEMMAP_FAN, 2 * P.EC_FAN_SPEED_ENTRIES)
        out = []
        for i, rpm in enumerate(unpack("<4H", raw)):
            if rpm == P.EC_FAN_SPEED_NOT_PRESENT:
                continue
            out.append({"index": i, "rpm": None if rpm == P.EC_FAN_SPEED_STALLED else rpm,
                        "stalled": rpm == P.EC_FAN_SPEED_STALLED})
        return out

    def fan_target_rpm(self) -> int:
        return unpack("<I", self.cmd(P.EC_CMD_PWM_GET_FAN_TARGET_RPM, 0, b"", 4))[0]

    def fan_get_duty(self, index: int = 0) -> int:
        return unpack("<I", self.cmd(P.EC_CMD_PWM_GET_FAN_DUTY, 0, struct.pack("<B", index), 4))[0]

    @writes
    def fan_set_rpm(self, rpm: int, index: int | None = None) -> None:
        """Fixed fan RPM (disables automatic control).  index=None: all fans."""
        if index is None:
            self.cmd(P.EC_CMD_PWM_SET_FAN_TARGET_RPM, 0, struct.pack("<I", rpm), 0)
        else:
            self.cmd(P.EC_CMD_PWM_SET_FAN_TARGET_RPM, 1, struct.pack("<IB", rpm, index), 0)

    @writes
    def fan_set_duty(self, percent: int, index: int | None = None) -> None:
        """Fixed fan PWM duty 0-100 % (disables automatic control)."""
        if index is None:
            self.cmd(P.EC_CMD_PWM_SET_FAN_DUTY, 0, struct.pack("<I", percent), 0)
        else:
            self.cmd(P.EC_CMD_PWM_SET_FAN_DUTY, 1, struct.pack("<IB", percent, index), 0)

    @writes
    def fan_auto(self, index: int | None = None) -> None:
        """Return fan(s) to automatic thermal control."""
        if index is None:
            self.cmd(P.EC_CMD_THERMAL_AUTO_FAN_CTRL, 0, b"", 0)
        else:
            self.cmd(P.EC_CMD_THERMAL_AUTO_FAN_CTRL, 1, struct.pack("<B", index), 0)

    def fan_is_auto(self, index: int = 0) -> bool:
        """THERMAL_AUTO_FAN_CTRL v2 GET (newer firmware only)."""
        d = self.cmd(P.EC_CMD_THERMAL_AUTO_FAN_CTRL, 2, struct.pack("<BBB", index, 1, 0), 1)
        return bool(unpack("<B", d)[0])

    # ---------------------------------------------------------- backlight / PWM
    def kb_backlight(self) -> dict:
        pct, enabled = unpack("<BB", self.cmd(P.EC_CMD_PWM_GET_KEYBOARD_BACKLIGHT, 0, b"", 2))
        return {"percent": pct, "enabled": bool(enabled)}

    @writes
    def kb_backlight_set(self, percent: int) -> None:
        self.cmd(P.EC_CMD_PWM_SET_KEYBOARD_BACKLIGHT, 0, struct.pack("<B", percent), 0)

    def pwm_get_duty(self, pwm_type: int, index: int = 0) -> int:
        """EC_CMD_PWM_GET_DUTY: 0..65535 (0xFFFF = 100 %).
        pwm_type: 0 generic, 1 keyboard light, 2 display light."""
        d = self.cmd(P.EC_CMD_PWM_GET_DUTY, 0, struct.pack("<BB", pwm_type, index), 2)
        return unpack("<H", d)[0]

    @writes
    def pwm_set_duty(self, pwm_type: int, index: int, duty: int) -> None:
        self.cmd(P.EC_CMD_PWM_SET_DUTY, 0, struct.pack("<HBB", duty, pwm_type, index), 0)

    # --------------------------------------------------------------------- LEDs
    def _led(self, led_id: int, flags: int, brightness=(0,) * 6) -> list:
        d = self.cmd(P.EC_CMD_LED_CONTROL, 1,
                     struct.pack("<BB6B", led_id, flags, *brightness), 6)
        return list(unpack("<6B", d))

    def led_query(self, led_id: int) -> dict:
        """Max brightness per colour ({color: max}); 0 = colour not present."""
        rng = self._led(led_id, P.EC_LED_FLAGS_QUERY)
        return {c: rng[i] for i, c in enumerate(P.LED_COLORS)}

    @writes
    def led_auto(self, led_id: int) -> None:
        self._led(led_id, P.EC_LED_FLAGS_AUTO)

    @writes
    def led_set(self, led_id: int, brightness: dict) -> None:
        """brightness: {color_name: value}; colours not given are off."""
        vals = [int(brightness.get(c, 0)) for c in P.LED_COLORS]
        self._led(led_id, 0, vals)

    # ----------------------------------------------------------------- lightbar
    def _lb(self, sub: int, args: bytes = b"", insize: int = 0) -> bytes:
        return self.cmd(P.EC_CMD_LIGHTBAR_CMD, 0, struct.pack("<B", sub) + args, insize)

    def lightbar_version(self) -> dict:
        num, flags = unpack("<II", self._lb(P.LIGHTBAR_CMD_VERSION, insize=8))
        return {"num": num, "flags": flags}

    def lightbar_brightness(self) -> int:
        return self._lb(P.LIGHTBAR_CMD_GET_BRIGHTNESS, insize=1)[0]

    def lightbar_seq(self) -> int:
        return self._lb(P.LIGHTBAR_CMD_GET_SEQ, insize=1)[0]

    def lightbar_demo(self) -> bool:
        return bool(self._lb(P.LIGHTBAR_CMD_GET_DEMO, insize=1)[0])

    def lightbar_get_rgb(self, led: int) -> tuple:
        return tuple(unpack("<BBB", self._lb(P.LIGHTBAR_CMD_GET_RGB, struct.pack("<B", led), 3)))

    @writes
    def lightbar_power(self, on: bool) -> None:
        self._lb(P.LIGHTBAR_CMD_ON if on else P.LIGHTBAR_CMD_OFF)

    @writes
    def lightbar_init(self) -> None:
        self._lb(P.LIGHTBAR_CMD_INIT)

    @writes
    def lightbar_set_brightness(self, value: int) -> None:
        self._lb(P.LIGHTBAR_CMD_SET_BRIGHTNESS, struct.pack("<B", value))

    @writes
    def lightbar_set_seq(self, seq: int) -> None:
        self._lb(P.LIGHTBAR_CMD_SEQ, struct.pack("<B", seq))

    @writes
    def lightbar_set_demo(self, on: bool) -> None:
        self._lb(P.LIGHTBAR_CMD_DEMO, struct.pack("<B", 1 if on else 0))

    @writes
    def lightbar_set_rgb(self, led: int, r: int, g: int, b: int) -> None:
        """led 0-3, or 4 for all segments."""
        self._lb(P.LIGHTBAR_CMD_SET_RGB, struct.pack("<BBBB", led, r, g, b))

    # ------------------------------------------------------------ RGB keyboard
    # The EC cannot report the colours it shows: these are write-only, apart
    # from the keyboard type.  Brightness is the normal keyboard backlight
    # (kb_backlight_set).
    def _rgbkbd(self, sub: int, args: bytes = b"") -> bytes:
        """EC_CMD_RGBKBD: ec_params_rgbkbd is subcmd + a 4-byte union (<B4s)."""
        return self.cmd(P.EC_CMD_RGBKBD, 0, struct.pack("<B4s", sub, args), 1)

    def rgbkbd_config(self) -> dict:
        """RGBKBD_SUBCMD_GET_CONFIG -> ec_response_rgbkbd (<B): keyboard type,
        plus its zones (lists of key/LED ids) when the layout is known."""
        kb_type = unpack("<B", self._rgbkbd(P.RGBKBD_SUBCMD_GET_CONFIG))[0]
        zones = P.RGBKBD_ZONES.get(kb_type, [])
        return {"type": kb_type, "name": P.RGBKBD_TYPES.get(kb_type, f"#{kb_type}"),
                "zones": zones, "leds": sum(len(z) for z in zones)}

    @staticmethod
    def _rgb(color) -> tuple:
        r, g, b = (int(c) for c in color)
        if not all(0 <= c <= 255 for c in (r, g, b)):
            raise ValueError(f"colour components must be 0-255, got {color!r}")
        return r, g, b

    @writes
    def rgbkbd_set_color(self, start_key: int, colors) -> None:
        """EC_CMD_RGBKBD_SET_COLOR: colours [(r, g, b), ...] for keys
        start_key, start_key + 1, ...  Split to fit the EC's request size."""
        colors = [self._rgb(c) for c in colors]
        if start_key < 0 or start_key + len(colors) > P.RGBKBD_MAX_KEY_COUNT:
            raise ValueError(f"keys {start_key}..{start_key + len(colors) - 1} outside "
                             f"0..{P.RGBKBD_MAX_KEY_COUNT - 1}")
        per_call = max(1, min(P.RGBKBD_MAX_KEY_COUNT, (self.max_request - 2) // 3))
        for i in range(0, len(colors), per_call):
            chunk = colors[i:i + per_call]
            data = struct.pack("<BB", start_key + i, len(chunk))
            data += b"".join(struct.pack("<BBB", *c) for c in chunk)
            self.cmd(P.EC_CMD_RGBKBD_SET_COLOR, 0, data, 0)

    @writes
    def rgbkbd_set_keys(self, colors: dict) -> None:
        """Set {key_id: (r, g, b)}; adjacent ids go out in one command."""
        run_start, run = None, []
        for key in sorted(colors):
            if run and key != run_start + len(run):
                self.rgbkbd_set_color(run_start, run)
                run = []
            if not run:
                run_start = key
            run.append(colors[key])
        if run:
            self.rgbkbd_set_color(run_start, run)

    @writes
    def rgbkbd_set_zones(self, kb_type: int, colors: dict) -> None:
        """Set {zone_index: (r, g, b)} using the zone map of ``kb_type``."""
        zones = P.RGBKBD_ZONES.get(kb_type)
        if not zones:
            raise ValueError(f"no zone layout known for keyboard type {kb_type}")
        keys = {}
        for zone, color in colors.items():
            if not 0 <= zone < len(zones):
                raise ValueError(f"zone {zone} outside 0..{len(zones) - 1}")
            keys.update({k: color for k in zones[zone]})
        self.rgbkbd_set_keys(keys)

    @writes
    def rgbkbd_clear(self, color=(0, 0, 0)) -> None:
        """RGBKBD_SUBCMD_CLEAR: every key to one colour (default off)."""
        self._rgbkbd(P.RGBKBD_SUBCMD_CLEAR, struct.pack("<BBB", *self._rgb(color)))

    @writes
    def rgbkbd_demo(self, demo: int) -> None:
        """RGBKBD_SUBCMD_DEMO: 0 off, 1 flow, 2 dot (runs until changed)."""
        if not 0 <= demo < len(P.RGBKBD_DEMOS):
            raise ValueError(f"demo must be 0..{len(P.RGBKBD_DEMOS) - 1}")
        self._rgbkbd(P.RGBKBD_SUBCMD_DEMO, struct.pack("<B", demo))

    @writes
    def rgbkbd_set_scale(self, key: int, scale) -> None:
        """RGBKBD_SUBCMD_SET_SCALE: per-LED current scale (r, g, b), 0-255
        each.  Calibration for colour balance; not saved by the EC."""
        if not 0 <= key < P.RGBKBD_MAX_KEY_COUNT:
            raise ValueError(f"key must be 0..{P.RGBKBD_MAX_KEY_COUNT - 1}")
        self._rgbkbd(P.RGBKBD_SUBCMD_SET_SCALE, struct.pack("<BBBB", key, *self._rgb(scale)))

    # ------------------------------------------------------------ motion sense
    def _ms_version(self) -> int:
        return self.best_version(P.EC_CMD_MOTION_SENSE_CMD, 3)

    def motion_dump(self) -> dict:
        """MOTIONSENSE_CMD_DUMP: module flags and the latest sample of each sensor."""
        ver = self._ms_version()
        d = self.cmd(P.EC_CMD_MOTION_SENSE_CMD, ver, struct.pack("<BB", P.MOTIONSENSE_CMD_DUMP, 16))
        module_flags, count = unpack("<BB", d)
        sensors = []
        for i in range(count):
            if 2 + 8 * (i + 1) > len(d):
                break
            flags, num, x, y, z = unpack("<BB3h", d, 2 + 8 * i)
            sensors.append({"sensor": num, "flags": flags, "data": (x, y, z)})
        return {"module_flags": module_flags, "count": count, "sensors": sensors}

    def motion_info(self, sensor: int) -> dict:
        ver = self._ms_version()
        d = self.cmd(P.EC_CMD_MOTION_SENSE_CMD, ver, struct.pack("<BB", P.MOTIONSENSE_CMD_INFO, sensor))
        stype, loc, chip = unpack("<BBB", d)
        info = {"type": _name(P.MOTIONSENSE_TYPES, stype), "location": _name(P.MOTIONSENSE_LOCATIONS, loc),
                "chip": _name(P.MOTIONSENSE_CHIPS, chip)}
        if ver >= 3 and len(d) >= 16:
            # info_3 is an *unpacked* inner struct: 1 pad byte after 'chip'.
            fmin, fmax, fifo = unpack("<III", d, 4)
            info.update(min_freq_mhz=fmin, max_freq_mhz=fmax, fifo_max=fifo)
        return info

    def motion_data(self, sensor: int) -> tuple:
        ver = self._ms_version()
        d = self.cmd(P.EC_CMD_MOTION_SENSE_CMD, ver, struct.pack("<BB", P.MOTIONSENSE_CMD_DATA, sensor), 8)
        _flags, _num, x, y, z = unpack("<BB3h", d)
        return (x, y, z)

    def lid_angle(self) -> int | None:
        """Lid angle in degrees, or None when unreliable (e.g. lid closed / tablet)."""
        ver = max(self._ms_version(), 2)
        d = self.cmd(P.EC_CMD_MOTION_SENSE_CMD, ver, struct.pack("<B", P.MOTIONSENSE_CMD_LID_ANGLE), 2)
        val = unpack("<H", d)[0]
        return None if val == P.LID_ANGLE_UNRELIABLE else val

    def kb_wake_angle(self, value: int | None = None) -> int:
        """Read (value=None) or set the keyboard wake angle in degrees."""
        if value is not None and self.read_only:
            raise ReadOnlyError("setting the keyboard wake angle changes EC state")
        v = P.EC_MOTION_SENSE_NO_VALUE if value is None else value
        d = self.cmd(P.EC_CMD_MOTION_SENSE_CMD, self._ms_version(),
                     struct.pack("<Bh", P.MOTIONSENSE_CMD_KB_WAKE_ANGLE, v), 4)
        return unpack("<i", d)[0]

    def motion_param(self, subcmd: int, sensor: int, value: int | None = None,
                     roundup: bool = False) -> int:
        """EC_RATE / SENSOR_ODR / SENSOR_RANGE: read (value=None) or set."""
        if value is not None and self.read_only:
            raise ReadOnlyError("changing a motion sensor parameter changes EC state")
        v = P.EC_MOTION_SENSE_NO_VALUE if value is None else value
        d = self.cmd(P.EC_CMD_MOTION_SENSE_CMD, self._ms_version(),
                     struct.pack("<BBBHi", subcmd, sensor, 1 if roundup else 0, 0, v), 4)
        return unpack("<i", d)[0]

    def tablet_mode_angle(self, lid_angle: int | None = None, hysteresis: int | None = None) -> dict:
        if lid_angle is not None and self.read_only:
            raise ReadOnlyError("changing the tablet-mode threshold changes EC state")
        la = P.EC_MOTION_SENSE_NO_VALUE if lid_angle is None else lid_angle
        hy = P.EC_MOTION_SENSE_NO_VALUE if hysteresis is None else hysteresis
        d = self.cmd(P.EC_CMD_MOTION_SENSE_CMD, self._ms_version(),
                     struct.pack("<Bhh", P.MOTIONSENSE_CMD_TABLET_MODE_LID_ANGLE, la, hy), 4)
        a, h = unpack("<HH", d)
        return {"lid_angle": a, "hysteresis": h}

    @writes
    def motion_calibrate(self, sensor: int) -> dict:
        d = self.cmd(P.EC_CMD_MOTION_SENSE_CMD, self._ms_version(),
                     struct.pack("<BBB", P.MOTIONSENSE_CMD_PERFORM_CALIB, sensor, 1), 8)
        temp, x, y, z = unpack("<h3h", d)
        return {"temp": temp, "offset": (x, y, z)}

    def als_memmap(self) -> tuple:
        return unpack("<HH", self.memmap(P.EC_MEMMAP_ALS, 4))

    # ------------------------------------------------------------------ USB-PD
    def pd_ports(self) -> int:
        return unpack("<B", self.cmd(P.EC_CMD_USB_PD_PORTS, 0, b"", 1))[0]

    def charge_port_count(self) -> int:
        return unpack("<B", self.cmd(P.EC_CMD_CHARGE_PORT_COUNT, 0, b"", 1))[0]

    def pd_control(self, port: int, role: int = 0, mux: int = 0, swap: int = 0) -> dict:
        """EC_CMD_USB_PD_CONTROL.  With role/mux/swap all 0 this only reads."""
        if (role or mux or swap) and self.read_only:
            raise ReadOnlyError("changing USB-PD role/mux/swap changes EC state")
        ver = self.best_version(P.EC_CMD_USB_PD_CONTROL, 2)
        d = self.cmd(P.EC_CMD_USB_PD_CONTROL, ver, struct.pack("<BBBB", port, role, mux, swap), 41)
        if ver == 0:
            enabled, rflags, pol, state = unpack("<BBBB", d)
            out = {"enabled": enabled, "role": rflags, "polarity": pol, "state": str(state)}
        else:
            enabled, rflags, pol, state = unpack("<BBB32s", d)
            out = {"enabled": enabled, "role": rflags, "polarity": pol, "state": cstr(state)}
            if ver >= 2:
                cc, dp, _r, cflags, speed, gen = unpack("<6B", d, 35)
                out.update(cc_state=cc, dp_mode=dp, control_flags=cflags,
                           cable_speed=speed, cable_gen=gen)
        e, r = out["enabled"], out["role"]
        out.update(
            comms=bool(e & 1), connected=bool(e & 2), pd_capable=bool(e & 4),
            power_role="source" if r & 1 else "sink", data_role="DFP" if r & 2 else "UFP",
            vconn=bool(r & 4), partner_dr_power=bool(r & 8), partner_dr_data=bool(r & 0x10),
            partner_usb_comm=bool(r & 0x20), partner_ext_powered=bool(r & 0x40))
        return out

    def pd_power_info(self, port: int) -> dict:
        """EC_CMD_USB_PD_POWER_INFO; port 0xFF = the active charging port."""
        d = self.cmd(P.EC_CMD_USB_PD_POWER_INFO, 0, struct.pack("<B", port), 16)
        role, ctype, dualrole, _r, vmax, vnow, imax, ilim, pmax = unpack("<BBBBHHHHI", d)
        return {"role": _name(P.PD_POWER_ROLES, role), "role_code": role,
                "type": _name(P.USB_CHG_TYPES, ctype), "dualrole": bool(dualrole),
                "voltage_max_mv": vmax, "voltage_now_mv": vnow,
                "current_max_ma": imax, "current_lim_ma": ilim, "max_power_uw": pmax}

    def typec_status(self, port: int) -> dict:
        """EC_CMD_TYPEC_STATUS (TCPMv2 firmware)."""
        d = self.cmd(P.EC_CMD_TYPEC_STATUS, 0, struct.pack("<B", port), 108)
        f = unpack("<12B32sIHH7I7I", d)
        (pd_en, dev, sop, nsrc, prole, drole, vrole, nsnk, pol, cc, dp, mux) = f[0:12]
        return {
            "pd_enabled": bool(pd_en), "connected": bool(dev), "sop_capable": bool(sop),
            "power_role": _name(P.TYPEC_POWER_ROLE, prole), "data_role": _name(P.TYPEC_DATA_ROLE, drole),
            "vconn": _name(P.TYPEC_VCONN_ROLE, vrole), "polarity": _name(P.TYPEC_POLARITY, pol),
            "cc_state": _name(P.PD_CC_STATES, cc), "dp_pin": dp, "mux": mux,
            "mux_names": P.flag_names(mux, P.PD_MUX_FLAGS),
            "tc_state": cstr(f[12]), "events": f[13],
            "sop_revision": f[14], "sop_prime_revision": f[15],
            "source_pdos": list(f[16:16 + min(nsrc, 7)]),
            "sink_pdos": list(f[23:23 + min(nsnk, 7)]),
        }

    def pd_mux_info(self, port: int) -> dict:
        flags = unpack("<B", self.cmd(P.EC_CMD_USB_PD_MUX_INFO, 0, struct.pack("<B", port), 1))[0]
        return {"flags": flags, "names": P.flag_names(flags, P.PD_MUX_FLAGS)}

    def pd_chip_info(self, port: int) -> dict:
        ver = self.best_version(P.EC_CMD_PD_CHIP_INFO, 1)
        d = self.cmd(P.EC_CMD_PD_CHIP_INFO, ver, struct.pack("<BB", port, 0), 30)
        vid, pid, did, fw = unpack("<HHHQ", d)
        out = {"vendor_id": vid, "product_id": pid, "device_id": did, "fw_version": fw}
        if ver >= 1:
            out["min_fw_version"] = unpack("<Q", d, 14)[0]
        return out

    @writes
    def charge_port_override(self, port: int) -> None:
        """Pick the charge port: 0..N-1, -1 = automatic, -2 = don't charge."""
        self.cmd(P.EC_CMD_PD_CHARGE_PORT_OVERRIDE, 0, struct.pack("<h", port), 0)

    @writes
    def pd_set(self, port: int, role: int = 0, mux: int = 0, swap: int = 0) -> dict:
        return self.pd_control(port, role, mux, swap)

    # --------------------------------------------------- switches / power misc
    def switches(self) -> dict:
        raw = self.memmap(P.EC_MEMMAP_SWITCHES, 1)[0]
        return {"raw": raw, "lid_open": bool(raw & 1), "power_button": bool(raw & 2),
                "wp_disabled": bool(raw & 4), "recovery": bool(raw & 0x10),
                "names": P.flag_names(raw, P.SWITCH_NAMES)}

    def wireless(self) -> dict:
        """SWITCH_ENABLE_WIRELESS v1 with empty masks = read current state."""
        d = self.cmd(P.EC_CMD_SWITCH_ENABLE_WIRELESS, 1, struct.pack("<BBBB", 0, 0, 0, 0), 2)
        now, suspend = unpack("<BB", d)
        return {"now": now, "suspend": suspend}

    @writes
    def wireless_set(self, now_flags: int, now_mask: int,
                     suspend_flags: int = 0, suspend_mask: int = 0) -> dict:
        d = self.cmd(P.EC_CMD_SWITCH_ENABLE_WIRELESS, 1,
                     struct.pack("<BBBB", now_flags, now_mask, suspend_flags, suspend_mask), 2)
        now, suspend = unpack("<BB", d)
        return {"now": now, "suspend": suspend}

    @writes
    def backlight_enable(self, on: bool) -> None:
        self.cmd(P.EC_CMD_SWITCH_ENABLE_BKLIGHT, 0, struct.pack("<B", 1 if on else 0), 0)

    @writes
    def force_lid_open(self, on: bool) -> None:
        self.cmd(P.EC_CMD_FORCE_LID_OPEN, 0, struct.pack("<B", 1 if on else 0), 0)

    @writes
    def config_power_button(self, pulse: bool) -> None:
        self.cmd(P.EC_CMD_CONFIG_POWER_BUTTON, 0, struct.pack("<B", 1 if pulse else 0), 0)

    @writes
    def usb_charge_mode(self, port: int, mode: int, inhibit_charge: bool = False) -> None:
        self.cmd(P.EC_CMD_USB_CHARGE_SET_MODE, 0,
                 struct.pack("<BB", port, (mode & 0x7F) | (0x80 if inhibit_charge else 0)), 0)

    # ---------------------------------------------------------------------- RTC
    def rtc_get(self) -> int:
        return unpack("<I", self.cmd(P.EC_CMD_RTC_GET_VALUE, 0, b"", 4))[0]

    @writes
    def rtc_set(self, t: int) -> None:
        self.cmd(P.EC_CMD_RTC_SET_VALUE, 0, struct.pack("<I", t), 0)

    def rtc_get_alarm(self) -> int:
        """Seconds until the RTC alarm fires (0 = no alarm)."""
        return unpack("<I", self.cmd(P.EC_CMD_RTC_GET_ALARM, 0, b"", 4))[0]

    @writes
    def rtc_set_alarm(self, seconds: int) -> None:
        """Alarm in N seconds (0 clears).  Wakes the machine from S3/S5 if
        the board supports it."""
        self.cmd(P.EC_CMD_RTC_SET_ALARM, 0, struct.pack("<I", seconds), 0)

    # -------------------------------------------------------------- host events
    def host_events_memmap(self) -> int:
        return unpack("<Q", self.memmap(P.EC_MEMMAP_HOST_EVENTS, 8))[0]

    def host_event_get(self, mask_type: int) -> int:
        """EC_CMD_HOST_EVENT GET (falls back to the legacy 32-bit commands)."""
        if self.supports(P.EC_CMD_HOST_EVENT):
            d = self.cmd(P.EC_CMD_HOST_EVENT, 0,
                         struct.pack("<BBHQ", P.EC_HOST_EVENT_GET, mask_type, 0, 0), 8)
            return unpack("<Q", d)[0]
        legacy = {0: None, 1: P.EC_CMD_HOST_EVENT_GET_B, 2: P.EC_CMD_HOST_EVENT_GET_SCI_MASK,
                  3: P.EC_CMD_HOST_EVENT_GET_SMI_MASK, 5: P.EC_CMD_HOST_EVENT_GET_WAKE_MASK}
        if mask_type == 0:
            return self.host_events_memmap()
        cmd = legacy.get(mask_type)
        if cmd is None:
            raise EcResultError(P.EC_CMD_HOST_EVENT, 0, P.EC_RES_INVALID_COMMAND)
        return unpack("<I", self.cmd(cmd, 0, b"", 4))[0]

    @writes
    def host_event_set(self, mask_type: int, value: int) -> None:
        self.cmd(P.EC_CMD_HOST_EVENT, 0,
                 struct.pack("<BBHQ", P.EC_HOST_EVENT_SET, mask_type, 0, value), 0)

    @writes
    def host_event_clear(self, mask_type: int, value: int) -> None:
        if self.supports(P.EC_CMD_HOST_EVENT):
            self.cmd(P.EC_CMD_HOST_EVENT, 0,
                     struct.pack("<BBHQ", P.EC_HOST_EVENT_CLEAR, mask_type, 0, value), 0)
        elif mask_type == 0:
            self.cmd(P.EC_CMD_HOST_EVENT_CLEAR, 0, struct.pack("<I", value & 0xFFFFFFFF), 0)
        elif mask_type == 1:
            self.cmd(P.EC_CMD_HOST_EVENT_CLEAR_B, 0, struct.pack("<I", value & 0xFFFFFFFF), 0)
        else:
            raise EcResultError(P.EC_CMD_HOST_EVENT, 0, P.EC_RES_INVALID_COMMAND)

    def device_events(self, param: int = 0, mask: int = 0) -> int:
        """EC_CMD_DEVICE_EVENT: 0 current, 1 enabled, 2 set enabled (mask)."""
        if param == 2 and self.read_only:
            raise ReadOnlyError("setting device-event mask changes EC state")
        d = self.cmd(P.EC_CMD_DEVICE_EVENT, 0, struct.pack("<IB", mask, param), 4)
        return unpack("<I", d)[0]

    # ------------------------------------------------------------------ console
    def console_read(self, max_chunks: int = 256) -> str:
        """Snapshot and read the EC console buffer (like `ectool console`)."""
        self.cmd(P.EC_CMD_CONSOLE_SNAPSHOT, 0, b"", 0)
        v1 = self.supports(P.EC_CMD_CONSOLE_READ, 1)
        chunks = []
        for _ in range(max_chunks):
            if v1:
                d = self.cmd(P.EC_CMD_CONSOLE_READ, 1, struct.pack("<B", 0))
            else:
                d = self.cmd(P.EC_CMD_CONSOLE_READ, 0, b"")
            text = cstr(d)
            if not text:
                break
            chunks.append(text)
        return "".join(chunks)

    # -------------------------------------------------------------------- flash
    def flash_info(self) -> dict:
        ver = self.best_version(P.EC_CMD_FLASH_INFO, 2)
        if ver >= 2:
            d = self.cmd(P.EC_CMD_FLASH_INFO, 2, struct.pack("<HBB", 16, 0, 0))
            size, flags, ideal, total, ndesc = unpack("<IIIHH", d)
            banks = []
            for i in range(min(ndesc, 16)):
                if 16 + 8 * (i + 1) > len(d):
                    break
                cnt, size_e, wr_e, er_e, pr_e = unpack("<HBBBB", d, 16 + 8 * i)
                banks.append({"count": cnt, "sector_size": 1 << size_e, "write_size": 1 << wr_e,
                              "erase_size": 1 << er_e, "protect_size": 1 << pr_e})
            return {"version": 2, "flash_size": size, "flags": flags, "write_ideal_size": ideal,
                    "banks_total": total, "banks": banks}
        d = self.cmd(P.EC_CMD_FLASH_INFO, ver, b"", 24)
        size, wb, eb, pb, ideal, flags = unpack("<6I", d)
        out = {"version": ver, "flash_size": size, "write_block_size": wb,
               "erase_block_size": eb, "protect_block_size": pb}
        if ver >= 1:
            out.update(write_ideal_size=ideal, flags=flags)
        return out

    def flash_protect(self) -> dict:
        """EC_CMD_FLASH_PROTECT v1 with an empty mask = read status."""
        d = self.cmd(P.EC_CMD_FLASH_PROTECT, 1, struct.pack("<II", 0, 0), 12)
        flags, valid, writable = unpack("<III", d)
        return {"flags": flags, "valid": valid, "writable": writable}

    @writes
    def flash_protect_set(self, mask: int, flags: int) -> dict:
        d = self.cmd(P.EC_CMD_FLASH_PROTECT, 1, struct.pack("<II", mask, flags), 12)
        flags, valid, writable = unpack("<III", d)
        return {"flags": flags, "valid": valid, "writable": writable}

    def flash_region_info(self, region: int) -> dict:
        d = self.cmd(P.EC_CMD_FLASH_REGION_INFO, 1, struct.pack("<I", region), 8)
        off, size = unpack("<II", d)
        return {"offset": off, "size": size}

    def flash_spi_info(self) -> dict:
        d = self.cmd(P.EC_CMD_FLASH_SPI_INFO, 0, b"", 8)
        jedec, _r, mfr, sr1, sr2 = unpack("<3sB2sBB", d)
        return {"jedec": jedec.hex(), "mfr_dev_id": mfr.hex(), "sr1": sr1, "sr2": sr2}

    def flash_read(self, offset: int, size: int, progress=None, cancel=None) -> bytes:
        """Read EC flash in max_response-sized chunks."""
        chunk = max(16, self.max_response)
        out = bytearray()
        pos = 0
        while pos < size:
            if cancel and cancel():
                raise EcError("cancelled")
            n = min(chunk, size - pos)
            out += self.cmd(P.EC_CMD_FLASH_READ, 0, struct.pack("<II", offset + pos, n), n)
            pos += n
            if progress:
                progress(pos, size)
        return bytes(out)

    def vboot_hash(self, start_offset: int | None = None, wait: float = 10.0) -> dict:
        """Get the current EC vboot hash, or (start_offset given) compute a
        new one for EC_VBOOT_HASH_OFFSET_RO / _ACTIVE / _UPDATE and wait."""
        def req(cmd, offset=0):
            d = self.cmd(P.EC_CMD_VBOOT_HASH, 0,
                         struct.pack("<BBBBII64s", cmd, 0, 0, 0, offset, 0, b""), 76)
            status, htype, dsize, _, off, size, digest = unpack("<BBBBII64s", d)
            return {"status": P.EC_VBOOT_HASH_STATUS.get(status, str(status)),
                    "hash_type": "SHA-256" if htype == 0 else str(htype),
                    "offset": off, "size": size, "digest": digest[:dsize].hex()}

        if start_offset is None:
            return req(P.EC_VBOOT_HASH_GET)
        req(P.EC_VBOOT_HASH_START, start_offset)
        deadline = time.monotonic() + wait
        while True:
            res = req(P.EC_VBOOT_HASH_GET)
            if res["status"] != "busy" or time.monotonic() > deadline:
                return res
            time.sleep(0.1)

    # --------------------------------------------------------------------- GPIO
    def gpio_count(self) -> int:
        d = self.cmd(P.EC_CMD_GPIO_GET, 1, struct.pack("<B32s", P.EC_GPIO_GET_COUNT, b""), 1)
        return d[0]

    def gpio_info(self, index: int) -> dict:
        d = self.cmd(P.EC_CMD_GPIO_GET, 1,
                     struct.pack("<BB31s", P.EC_GPIO_GET_INFO, index, b""), 40)
        # get_info is an *unpacked* inner struct: 3 pad bytes before flags.
        val, name, flags = unpack("<B32s3xI", d)
        return {"index": index, "name": cstr(name), "value": val, "flags": flags}

    def gpio_get(self, name: str) -> int:
        d = self.cmd(P.EC_CMD_GPIO_GET, 0, struct.pack("<32s", name.encode()), 1)
        return d[0]

    @writes
    def gpio_set(self, name: str, value: int) -> None:
        """Only works on unlocked / developer-mode systems."""
        self.cmd(P.EC_CMD_GPIO_SET, 0, struct.pack("<32sB", name.encode(), 1 if value else 0), 0)

    # ---------------------------------------------------------------------- I2C
    def i2c_xfer(self, port: int, addr7: int, write: bytes = b"", read_len: int = 0) -> bytes:
        """I2C passthrough: optional write, then optional read (repeated start).

        In read-only mode only "register read" shaped transfers (<= 2 written
        bytes followed by a read) are allowed."""
        write = bytes(write)
        if self.read_only and not (read_len > 0 and len(write) <= 2):
            raise ReadOnlyError("I2C writes are blocked in read-only mode")
        msgs = []
        if write:
            msgs.append(struct.pack("<HH", addr7 & 0x3FF, len(write)))
        if read_len:
            msgs.append(struct.pack("<HH", (addr7 & 0x3FF) | P.EC_I2C_FLAG_READ, read_len))
        if not msgs:
            raise ValueError("nothing to transfer")
        data = struct.pack("<BB", port, len(msgs)) + b"".join(msgs) + write
        d = self.cmd(P.EC_CMD_I2C_PASSTHRU, 0, data, 2 + read_len)
        status, _n = unpack("<BB", d)
        if status & P.EC_I2C_STATUS_NAK:
            raise EcError(f"I2C NAK from 0x{addr7:02X} on port {port}")
        if status & P.EC_I2C_STATUS_TIMEOUT:
            raise EcError(f"I2C timeout talking to 0x{addr7:02X} on port {port}")
        return bytes(d[2:2 + read_len])

    def i2c_protect_status(self, port: int) -> bool:
        d = self.cmd(P.EC_CMD_I2C_PASSTHRU_PROTECT, 0, struct.pack("<BB", port, 0), 1)
        return bool(d[0])

    # ------------------------------------------------------------- ADC / port80
    def adc_read(self, channel: int) -> int:
        d = self.cmd(P.EC_CMD_ADC_READ, 0, struct.pack("<B", channel), 4)
        return unpack("<i", d)[0]

    def port80_last_boot(self) -> int:
        return unpack("<H", self.cmd(P.EC_CMD_PORT80_READ, 0, b"", 2))[0]

    def port80_history(self) -> dict:
        """POST codes captured by the EC (oldest first)."""
        d = self.cmd(P.EC_CMD_PORT80_READ, 1,
                     struct.pack("<HII", P.EC_PORT80_GET_INFO, 0, 0), 12)
        writes_, hist_size, last_boot = unpack("<III", d)
        history = []
        for off in range(0, hist_size, P.EC_PORT80_SIZE_MAX):
            n = min(P.EC_PORT80_SIZE_MAX, hist_size - off)
            d = self.cmd(P.EC_CMD_PORT80_READ, 1,
                         struct.pack("<HII", P.EC_PORT80_READ_BUFFER, off, n), 2 * n)
            history.extend(unpack(f"<{n}H", d))
        head = writes_
        tail = head - hist_size if head > hist_size else 0
        codes = [history[i % hist_size] for i in range(tail, head)] if hist_size else []
        return {"writes": writes_, "history_size": hist_size, "last_boot": last_boot,
                "codes": codes}

    # ------------------------------------------------------------- panic/reboot
    def panic_info(self) -> dict:
        """EC_CMD_GET_PANIC_INFO: saved crash data from the last EC panic."""
        d = self.cmd(P.EC_CMD_GET_PANIC_INFO, 0, b"")
        out = {"raw": d, "present": len(d) > 0}
        if len(d) >= 12:
            arch, sver, flags = d[0], d[1], d[2]
            size, magic = unpack("<II", d, len(d) - 8)
            out.update(arch=P.PANIC_ARCH.get(arch, f"arch {arch}"), struct_version=sver,
                       flags=P.flag_names(flags, P.PANIC_FLAGS), struct_size=size,
                       magic_ok=magic == P.PANIC_DATA_MAGIC,
                       words=list(unpack(f"<{(len(d) - 12) // 4}I", d, 4)))
        return out

    @writes
    def reboot_ec(self, cmd: int, flags: int = 0) -> None:
        """EC_CMD_REBOOT_EC.  The EC may never answer (it rebooted), so a
        transport error afterwards is expected and swallowed."""
        try:
            self.cmd(P.EC_CMD_REBOOT_EC, 0, struct.pack("<BB", cmd, flags), 0)
        except EcResultError:
            raise
        except EcError:
            pass

    # ---------------------------------------------------------------------- CBI
    def cbi_get(self, tag: int, reload: bool = False) -> bytes:
        return self.cmd(P.EC_CMD_GET_CROS_BOARD_INFO, 0,
                        struct.pack("<II", tag, P.CBI_GET_RELOAD if reload else 0))

    @writes
    def cbi_set(self, tag: int, data: bytes, flag: int = 0) -> None:
        self.cmd(P.EC_CMD_SET_CROS_BOARD_INFO, 0,
                 struct.pack("<III", tag, flag, len(data)) + bytes(data), 0)

    # ------------------------------------------------------------------- vstore
    def vstore_info(self) -> dict:
        locked, count = unpack("<IB", self.cmd(P.EC_CMD_VSTORE_INFO, 0, b"", 5))
        return {"slot_locked": locked, "slot_count": count}

    def vstore_read(self, slot: int) -> bytes:
        return self.cmd(P.EC_CMD_VSTORE_READ, 0, struct.pack("<B", slot), 64)

    # ------------------------------------------------------------------- report
    def report(self) -> dict:
        """Everything readable, for `ectool2 --dump` and bug reports."""
        out = {}

        def grab(key, fn, *a):
            try:
                out[key] = fn(*a)
            except Exception as e:  # noqa: BLE001 - report everything
                out[key] = f"<{type(e).__name__}: {e}>"

        grab("protocol", self.protocol_info)
        grab("version", self.get_version)
        grab("build_info", self.build_info)
        grab("chip", self.chip_info)
        grab("board_version", self.board_version)
        grab("sku_id", self.sku_id)
        grab("features", lambda: [f[1] for f in self.feature_list()])
        grab("uptime", self.uptime_info)
        grab("memmap_id", lambda: {k: (v.decode() if isinstance(v, bytes) else v)
                                   for k, v in self.memmap_id().items()})
        grab("battery", self.battery_memmap)
        grab("battery_dynamic", self.battery_dynamic, 0)
        grab("charge_state", self.charge_state)
        grab("charge_control", self.charge_control_get)
        grab("temperatures", self.temperatures)
        grab("fans", self.fan_speeds)
        grab("fan_target_rpm", self.fan_target_rpm)
        grab("kb_backlight", self.kb_backlight)
        grab("rgbkbd", lambda: self.rgbkbd_config() if self.supports(P.EC_CMD_RGBKBD) else None)
        grab("switches", self.switches)
        grab("lid_angle", self.lid_angle)
        grab("pd_ports", self.pd_ports)
        grab("flash_info", self.flash_info)
        grab("flash_protect", self.flash_protect)
        grab("host_events", lambda: P.host_event_names(self.host_events_memmap()))
        grab("hibernation", self.hibernation_delay)
        grab("rtc", self.rtc_get)
        return out


def _name(table, index):
    return table[index] if 0 <= index < len(table) else f"#{index}"
