"""A simulated Chrome EC, used by ``ectool2 --demo`` and the test-suite.

It implements the *EC side* of every host command the GUI uses: it decodes
request structs exactly as EC firmware would and encodes responses the same
way, maintains a live memory map (battery slowly (dis)charging, temperatures
drifting, fan following a curve), and refuses state-changing commands that a
real locked EC would refuse.

It is deliberately written from the EC's point of view (separately from
ec.py) so the two sides cross-check each other in tests.
"""

from __future__ import annotations

import math
import random
import struct
import time

from . import protocol as P
from .transport import Transport


def _s(text: str, n: int) -> bytes:
    return text.encode()[: n - 1].ljust(n, b"\0")


class MockEC(Transport):
    name = "mock"
    description = "Simulated EC (demo mode)"

    # (code -> highest version) for GET_CMD_VERSIONS
    VERSIONS = {
        0x00: 0, 0x01: 0, 0x02: 0, 0x04: 0, 0x05: 0, 0x06: 0, 0x07: 0, 0x08: 1, 0x0B: 0,
        0x0D: 0, 0x0E: 0, 0x10: 2, 0x11: 0, 0x15: 1, 0x16: 1, 0x20: 0, 0x21: 1, 0x22: 0,
        0x23: 0, 0x24: 1, 0x25: 0, 0x26: 0, 0x27: 0, 0x29: 1, 0x2A: 0, 0x2B: 3, 0x2C: 0, 0x2D: 0,
        0x30: 0, 0x44: 0, 0x45: 0, 0x46: 0, 0x47: 0, 0x48: 1, 0x50: 1, 0x51: 1, 0x52: 2,
        0x63: 0, 0x70: 0, 0x90: 0, 0x91: 1, 0x92: 0, 0x93: 1, 0x96: 3, 0x97: 0, 0x98: 1,
        0x99: 1, 0x9E: 0, 0xA0: 0, 0xA1: 0, 0xA2: 1, 0xA4: 0, 0xA8: 0, 0xAA: 0, 0xB7: 0,
        0xD2: 0, 0xD3: 0, 0x101: 2, 0x102: 0, 0x103: 0, 0x105: 0, 0x114: 0, 0x11A: 0,
        0x11B: 1, 0x11F: 0, 0x120: 0, 0x121: 0, 0x123: 0, 0x124: 0, 0x133: 0,
        0x13A: 0, 0x13B: 0,
        0x600: 0, 0x601: 0,
    }

    TEMP_NAMES = ["TCPU", "Charger", "Memory", "Ambient", "SOC"]
    GPIOS = [("EC_WP_L", 1), ("LID_OPEN", 1), ("POWER_BUTTON_L", 1), ("AC_PRESENT", 1),
             ("EN_PP5000", 1), ("PCH_SYS_PWROK", 1), ("EC_KB_BL_EN", 1), ("USB_A0_ILIM_SEL", 0),
             ("CCD_MODE_ODL", 1), ("EC_ENTERING_RW", 0)]

    def __init__(self, seed: int = 1, locked: bool = True):
        super().__init__()
        self.description = "Simulated EC (demo mode)"
        self.rng = random.Random(seed)
        self.start = time.monotonic()
        self.locked = locked
        self.mem = bytearray(P.EC_MEMMAP_SIZE + 1)
        # Mutable EC state.
        self.ac = True
        self.soc = 63.0
        self.charge_mode = 0
        self.sustain = (-1, -1)
        self.current_limit = None
        self.fan_mode = "auto"          # auto | rpm | duty
        self.fan_target = 0
        self.fan_duty = 0
        self.fan_rpm = 2400.0
        self.kb_light = 40
        # RGB keyboard: 4 zones of 10 LEDs (ids 1-40), like Taniks.
        self.rgbkbd_type = P.RGBKBD_TYPE_FOUR_ZONES_40_LEDS
        self.rgbkbd_leds = set(range(1, 41))
        self.rgbkbd = [(0xFF, 0xFF, 0xD2)] * P.RGBKBD_MAX_KEY_COUNT
        self.rgbkbd_scale = [(0xFF, 0xFF, 0xFF)] * P.RGBKBD_MAX_KEY_COUNT
        self.rgbkbd_demo = 0
        self.leds = {i: "auto" for i in range(len(P.LED_IDS))}
        self.thresholds = {i: [[358, 368, 378], [348, 0, 0], 318, 358] for i in range(5)}
        self.rtc_base = int(time.time())
        self.rtc_alarm = 0
        self.rtc_alarm_set_at = 0.0
        # Pending: AC_CONNECTED (4) and INTERFACE_READY (14); mask bit = code - 1.
        self.host_events = (1 << 3) | (1 << 13)
        self.masks = {2: 0x1C01FFFF, 3: 0x0, 4: 0x0, 5: 0x1A00001F, 6: 0x1A00001F,
                      7: 0x1A00001F, 8: 0x0}
        self.flash_flags = 0x0B          # RO_AT_BOOT | RO_NOW | GPIO_ASSERTED
        self.hib_delay = 3600
        self.console = [
            "--- UART initialized after sysjump ---",
            "[0.004100 init buttons]",
            "[0.005200 Inits done]",
            "[0.120000 power state 0 = G3, in 0x0000]",
            "[0.420000 AC on]",
            "[0.531000 Battery 63% / 4h:12m to empty]",
            "[1.020000 power state 1 = S5, in 0x0001]",
            "[2.300100 power state 3 = S0, in 0x0003]",
            "[2.410000 KB init state: --]",
            "[2.904000 PD:C0 Src Caps rcvd]",
        ]
        self.console_pos = 0
        self.lid_open = True
        self.wireless = 0x0F
        self.lightbar = {"on": True, "brightness": 128, "seq": 3, "demo": False,
                         "rgb": [[0x33, 0x69, 0xE8], [0xD5, 0x0F, 0x25],
                                 [0xEE, 0xB2, 0x11], [0x00, 0x99, 0x25]]}
        self.charge_override = -1
        self.port80 = [0x10, 0x11, 0x12, 0x20, 0x21, 0x30, 0x34, 0x3F, 0x40, 0x50,
                       0x60, 0x61, 0x80, 0x90, 0xA0, 0xA7, 0xB0, 0xC0, 0xE0, 0xFF, 0x1001,
                       0x10, 0x30, 0xFF]
        self.kb_wake = 180
        self.tablet = (200, 10)
        self.flash = bytearray(self.rng.getrandbits(8) for _ in range(4096)) * 128  # 512 KiB
        self._init_memmap()

    # -------------------------------------------------------------- memmap
    def _init_memmap(self):
        m = self.mem
        m[0x20:0x22] = b"EC"
        m[0x22] = 1
        m[0x23] = 2      # thermal version: second temp bank valid
        m[0x24] = 1
        m[0x25] = 1
        m[0x26] = 1
        m[0x27] = 0x07
        for i in range(16):
            m[i] = P.EC_TEMP_SENSOR_NOT_PRESENT
        for i in range(8):
            m[0x18 + i] = P.EC_TEMP_SENSOR_NOT_PRESENT
        struct.pack_into("<4H", m, 0x10, 0, 0xFFFF, 0xFFFF, 0xFFFF)
        struct.pack_into("<IIII", m, 0x50, 4810, 11550, 4602, 87)
        m[0x60:0x68] = _s("SMP", 8)
        m[0x68:0x70] = _s("L19M3PD", 8)
        m[0x70:0x78] = _s("0B2C", 8)
        m[0x78:0x80] = _s("LION", 8)
        m[0x4D] = 1
        self._tick()

    def _tick(self):
        t = time.monotonic() - self.start
        m = self.mem
        cpu = 318 + 12 * math.sin(t / 9.0) + self.rng.uniform(-1.5, 1.5)
        temps = [cpu, 306 + 3 * math.sin(t / 23), 309 + 2 * math.sin(t / 17 + 1), 300.5,
                 cpu - 4]
        for i, k in enumerate(temps):
            m[i] = max(0, min(0xFB, int(round(k)) - P.EC_TEMP_SENSOR_OFFSET))
        # Fan.
        if self.fan_mode == "auto":
            target = 0 if cpu < 315 else 1800 + (cpu - 315) * 220
        elif self.fan_mode == "rpm":
            target = self.fan_target
        else:
            target = self.fan_duty * 62
        self.fan_rpm += (target - self.fan_rpm) * 0.35
        rpm = int(self.fan_rpm + self.rng.uniform(-25, 25)) if self.fan_rpm > 50 else 0
        struct.pack_into("<H", m, 0x10, max(0, rpm))
        self.fan_target_reported = int(target)
        # Battery.
        charging = self.ac and self.charge_mode == 0 and self.soc < 100
        lo, hi = self.sustain
        if charging and hi >= 0 and self.soc >= hi:
            charging = False
        discharging = (not self.ac) or self.charge_mode == 2
        if charging:
            self.soc = min(100.0, self.soc + 0.02)
            rate = 1450 if self.current_limit is None else min(1450, self.current_limit)
        elif discharging:
            self.soc = max(0.0, self.soc - 0.01)
            rate = 820 + int(self.rng.uniform(-60, 60))
        else:
            rate = 0
        lfcc = 4602
        cap = int(lfcc * self.soc / 100)
        volt = int(10800 + 2400 * self.soc / 100)
        flags = P.EC_BATT_FLAG_BATT_PRESENT
        if self.ac:
            flags |= P.EC_BATT_FLAG_AC_PRESENT
        if charging:
            flags |= P.EC_BATT_FLAG_CHARGING
        if discharging:
            flags |= P.EC_BATT_FLAG_DISCHARGING
        if self.soc < 5:
            flags |= P.EC_BATT_FLAG_LEVEL_CRITICAL
        struct.pack_into("<III", m, 0x40, volt, rate, cap)
        m[0x4C] = flags
        self.batt = {"volt": volt, "rate": rate, "cap": cap, "lfcc": lfcc,
                     "charging": charging, "discharging": discharging}
        # Switches and events.
        m[0x30] = (0x01 if self.lid_open else 0)
        struct.pack_into("<Q", m, 0x34, self.host_events)
        struct.pack_into("<HH", m, 0x80, 120 + int(20 * math.sin(t / 5)), 0)

    def _readmem(self, offset, size):
        self._tick()
        return bytes(self.mem[offset:offset + size]).ljust(size, b"\0")

    # -------------------------------------------------------------- dispatch
    def _xfer(self, command, version, data, insize):
        self._tick()
        mask = self.versions_mask(command)
        if not mask:
            return P.EC_RES_INVALID_COMMAND, b""
        if not mask & (1 << version):
            return P.EC_RES_INVALID_VERSION, b""
        handler = getattr(self, f"_cmd_{command:04x}", None)
        if handler is None:
            return P.EC_RES_INVALID_COMMAND, b""
        try:
            res = handler(version, data)
        except _Fail as f:
            return f.code, b""
        except struct.error:
            return P.EC_RES_INVALID_PARAM, b""
        if res is None:
            res = b""
        if len(res) > insize:
            return P.EC_RES_RESPONSE_TOO_BIG, b""
        return P.EC_RES_SUCCESS, bytes(res)

    def versions_mask(self, command):
        if command not in self.VERSIONS:
            return 0
        return (1 << (self.VERSIONS[command] + 1)) - 1

    def _need_unlocked(self):
        if self.locked:
            raise _Fail(P.EC_RES_ACCESS_DENIED)

    # -------------------------------------------------------------- identity
    def _cmd_0000(self, v, d):
        return struct.pack("<I", 3)

    def _cmd_0001(self, v, d):
        return struct.pack("<I", (struct.unpack_from("<I", d)[0] + 0x01020304) & 0xFFFFFFFF)

    def _cmd_0002(self, v, d):
        return struct.pack("<32s32s32sI", _s("demo_v2.0.25000-abcdef1", 32),
                           _s("demo_v2.0.25311-1234567", 32), b"", 2)

    def _cmd_0004(self, v, d):
        return b"demo_v2.0.25311-1234567 demo-board 2026-11-30 12:00:00 builder@ectool2\0"

    def _cmd_0005(self, v, d):
        return struct.pack("<32s32s32s", _s("ite", 32), _s("it83202bx", 32), _s("cx", 32))

    def _cmd_0006(self, v, d):
        return struct.pack("<H", 3)

    def _cmd_0007(self, v, d):
        off, size = struct.unpack_from("<BB", d)
        return bytes(self.mem[off:off + size]).ljust(size, b"\0")

    def _cmd_0008(self, v, d):
        cmd = struct.unpack_from("<H" if v == 1 else "<B", d)[0]
        mask = self.versions_mask(cmd)
        if not mask:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        return struct.pack("<I", mask)

    def _cmd_000b(self, v, d):
        return struct.pack("<IHHI", 1 << 3, 256, 256, 1)

    def _cmd_000d(self, v, d):
        bits = [1, 2, 3, 5, 6, 9, 10, 11, 12, 13, 14, 15, 16, 17, 22, 27, 33]
        mask = sum(1 << b for b in bits)
        return struct.pack("<II", mask & 0xFFFFFFFF, mask >> 32)

    def _cmd_000e(self, v, d):
        return struct.pack("<I", 0x2A)

    def _cmd_0121(self, v, d):
        ms = int((time.monotonic() - self.start) * 1000) + 3_600_000
        log = struct.pack("<HHI", 0x0B, 0, 1200) + struct.pack("<HHI", 0x05, 0, 2_400_000)
        return struct.pack("<III", ms, 2, 0x0408) + log + bytes(16)

    def _cmd_0063(self, v, d):
        return struct.pack("<I", 0x0000_0001)

    def _cmd_0124(self, v, d):
        return struct.pack("<iii", 1, 0, 0)

    # -------------------------------------------------------------- battery
    def _cmd_0600(self, v, d):
        return struct.pack("<HH8s8s8s8sI", 4810, 11550, _s("SMP", 8), _s("L19M3PD", 8),
                           _s("0B2C", 8), _s("LION", 8), 87)

    def _cmd_0601(self, v, d):
        b = self.batt
        cur = b["rate"] if b["charging"] else -b["rate"]
        return struct.pack("<7h", b["volt"], cur,
                           b["cap"], b["lfcc"], self.mem[0x4C], 13200, 2000)

    def _cmd_00a0(self, v, d):
        sub = d[0]
        if sub == 0:
            b = self.batt
            return struct.pack("<5i", int(self.ac), 13200 if b["charging"] else 0,
                               b["rate"] if b["charging"] else 0, 3250 if self.ac else 0,
                               int(self.soc))
        param = struct.unpack_from("<I", d, 1)[0]
        values = {0: 13200, 1: 2000, 2: 3250, 3: 0x0000, 4: 0x8000, 5: 0}
        if sub == 1:
            if param not in values:
                raise _Fail(P.EC_RES_INVALID_PARAM)
            return struct.pack("<I", values[param])
        raise _Fail(P.EC_RES_ACCESS_DENIED)

    def _cmd_0096(self, v, d):
        if v < 2:
            self.charge_mode = struct.unpack_from("<I", d)[0]
            return b""
        mode, cmd, flags, lo, hi = struct.unpack_from("<IBBbb", d)
        if cmd == P.EC_CHARGE_CONTROL_CMD_GET:
            return struct.pack("<IbbBB", self.charge_mode, self.sustain[0], self.sustain[1], 0, 0)
        if mode > 2:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        if (lo, hi) != (-1, -1) and not (0 <= lo <= hi <= 100):
            raise _Fail(P.EC_RES_INVALID_PARAM)
        self.charge_mode, self.sustain = mode, (lo, hi)
        return b""

    def _cmd_00a1(self, v, d):
        self.current_limit = struct.unpack_from("<I", d)[0]

    def _cmd_00a2(self, v, d):
        struct.unpack_from("<HH", d)

    def _cmd_0099(self, v, d):
        self._need_unlocked()

    def _cmd_00a8(self, v, d):
        secs = struct.unpack_from("<I", d)[0]
        if secs:
            self.hib_delay = secs
        return struct.pack("<III", 0, 0, self.hib_delay)

    # -------------------------------------------------------------- thermal / fan
    def _cmd_0070(self, v, d):
        i = d[0]
        if i >= len(self.TEMP_NAMES):
            raise _Fail(P.EC_RES_ERROR)
        types = [0, 1, 1, 2, 0]
        return struct.pack("<32sB", _s(self.TEMP_NAMES[i], 32), types[i])

    def _cmd_0051(self, v, d):
        i = struct.unpack_from("<I", d)[0]
        if i not in self.thresholds:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        h, r, off, mx = self.thresholds[i]
        return struct.pack("<8I", *h, *r, off, mx)

    def _cmd_0050(self, v, d):
        i, *vals = struct.unpack_from("<I8I", d)
        if i not in self.thresholds:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        self.thresholds[i] = [vals[0:3], vals[3:6], vals[6], vals[7]]

    def _cmd_0020(self, v, d):
        return struct.pack("<I", self.fan_target_reported)

    def _cmd_0021(self, v, d):
        self.fan_target = struct.unpack_from("<I", d)[0]
        self.fan_mode = "rpm"

    def _cmd_0024(self, v, d):
        pct = struct.unpack_from("<I", d)[0]
        if pct > 100:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        self.fan_duty = pct
        self.fan_mode = "duty"

    def _cmd_0027(self, v, d):
        if d[0] != 0:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        return struct.pack("<I", self.fan_duty if self.fan_mode == "duty"
                           else min(100, int(self.fan_rpm / 62)))

    def _cmd_0052(self, v, d):
        if v == 2:
            idx, cmd, set_auto = struct.unpack_from("<BBB", d)
            if cmd == 1:
                return struct.pack("<B", int(self.fan_mode == "auto"))
            if set_auto:
                self.fan_mode = "auto"
            return b""
        self.fan_mode = "auto"

    def _cmd_0022(self, v, d):
        return struct.pack("<BB", self.kb_light, 1)

    def _cmd_0023(self, v, d):
        pct = d[0]
        if pct > 100:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        self.kb_light = pct

    def _cmd_0026(self, v, d):
        ptype, idx = struct.unpack_from("<BB", d)
        if ptype == 1:
            return struct.pack("<H", self.kb_light * 0xFFFF // 100)
        if ptype == 2:
            return struct.pack("<H", 0xC000)
        raise _Fail(P.EC_RES_INVALID_PARAM)

    def _cmd_0025(self, v, d):
        duty, ptype, idx = struct.unpack_from("<HBB", d)
        if ptype == 1:
            self.kb_light = duty * 100 // 0xFFFF
            return b""
        raise _Fail(P.EC_RES_INVALID_PARAM)

    # -------------------------------------------------------------- LEDs / lightbar
    def _cmd_0029(self, v, d):
        led, flags, *bright = struct.unpack_from("<BB6B", d)
        caps = {0: [0, 0, 0, 0, 1, 1], 1: [0, 0, 0, 0, 1, 0]}
        if led not in caps:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        if flags & P.EC_LED_FLAGS_QUERY:
            return struct.pack("<6B", *caps[led])
        self.leds[led] = "auto" if flags & P.EC_LED_FLAGS_AUTO else bright
        return struct.pack("<6B", *caps[led])

    def _cmd_0028(self, v, d):
        raise _Fail(P.EC_RES_INVALID_COMMAND)  # no lightbar on this "board"

    # -------------------------------------------------------------- RGB keyboard
    def _cmd_013a(self, v, d):
        start, n = struct.unpack_from("<BB", d)
        if start + n > P.RGBKBD_MAX_KEY_COUNT or len(d) < 2 + 3 * n:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        self.rgbkbd_demo = 0
        for i in range(n):
            if start + i in self.rgbkbd_leds:       # unmapped ids: silently ignored
                self.rgbkbd[start + i] = tuple(d[2 + 3 * i:5 + 3 * i])

    def _cmd_013b(self, v, d):
        sub = d[0]
        if sub == P.RGBKBD_SUBCMD_CLEAR:
            self.rgbkbd_demo = 0
            self.rgbkbd = [tuple(d[1:4])] * P.RGBKBD_MAX_KEY_COUNT
        elif sub == P.RGBKBD_SUBCMD_DEMO:
            if d[1] >= len(P.RGBKBD_DEMOS):
                raise _Fail(P.EC_RES_INVALID_PARAM)
            self.rgbkbd_demo = d[1]
        elif sub == P.RGBKBD_SUBCMD_SET_SCALE:
            if d[1] >= P.RGBKBD_MAX_KEY_COUNT:
                raise _Fail(P.EC_RES_INVALID_PARAM)
            self.rgbkbd_scale[d[1]] = tuple(d[2:5])
        elif sub == P.RGBKBD_SUBCMD_GET_CONFIG:
            return struct.pack("<B", self.rgbkbd_type)
        else:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        return b""

    # -------------------------------------------------------------- motion
    def _cmd_002b(self, v, d):
        sub = d[0]
        t = time.monotonic() - self.start
        if sub == P.MOTIONSENSE_CMD_DUMP:
            out = struct.pack("<BB", 1, 4)
            for i in range(4):
                g = int(1024 * math.sin(t / 7 + i))
                out += struct.pack("<BB3h", 0, i, g + self.rng.randint(-8, 8),
                                   self.rng.randint(-20, 20), 1024 - abs(g) // 4)
            return out
        if sub == P.MOTIONSENSE_CMD_INFO:
            s = d[1]
            table = [(0, 0, 2), (1, 0, 2), (0, 1, 13), (4, 1, 10)]
            if s >= len(table):
                raise _Fail(P.EC_RES_INVALID_PARAM)
            out = struct.pack("<BBB", *table[s])
            if v >= 3:
                out += struct.pack("<xIII", 12500, 1600000, 64)
            return out
        if sub == P.MOTIONSENSE_CMD_DATA:
            return struct.pack("<BB3h", 0, d[1], self.rng.randint(-30, 30),
                               self.rng.randint(-30, 30), 1024)
        if sub == P.MOTIONSENSE_CMD_LID_ANGLE:
            return struct.pack("<H", int(110 + 5 * math.sin(t / 13)))
        if sub == P.MOTIONSENSE_CMD_KB_WAKE_ANGLE:
            val = struct.unpack_from("<h", d, 1)[0]
            if val != -1:
                self.kb_wake = val
            return struct.pack("<i", self.kb_wake)
        if sub in (P.MOTIONSENSE_CMD_EC_RATE, P.MOTIONSENSE_CMD_SENSOR_ODR,
                   P.MOTIONSENSE_CMD_SENSOR_RANGE):
            _s_num, _round, _res, val = struct.unpack_from("<BBHi", d, 1)
            defaults = {2: 100, 3: 12500, 4: 4}
            return struct.pack("<i", defaults[sub] if val == -1 else val)
        if sub == P.MOTIONSENSE_CMD_TABLET_MODE_LID_ANGLE:
            a, h = struct.unpack_from("<hh", d, 1)
            if a != -1:
                self.tablet = (a, h)
            return struct.pack("<HH", *self.tablet)
        raise _Fail(P.EC_RES_INVALID_PARAM)

    # -------------------------------------------------------------- PD
    def _cmd_0102(self, v, d):
        return struct.pack("<B", 2)

    def _cmd_0105(self, v, d):
        return struct.pack("<B", 2)

    def _cmd_0101(self, v, d):
        port, role, mux, swap = struct.unpack_from("<BBBB", d)
        if port > 1:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        if role or mux or swap:
            pass  # accepted
        if port == 0:
            enabled, rflags, state, cc = 0x07, 0x2A, "SNK_READY", 5
        else:
            enabled, rflags, state, cc = 0x01, 0x00, "SNK_DISCONNECTED", 0
        if v == 0:
            return struct.pack("<BBBB", enabled, rflags, 0, 0)
        out = struct.pack("<BBB32s", enabled, rflags, 0, _s(state, 32))
        if v >= 2:
            out += struct.pack("<6B", cc, 0, 0, 0, 0, 0)
        return out

    def _cmd_0103(self, v, d):
        port = d[0]
        if port == 0xFF:
            port = 0
        if port == 0 and self.ac:
            return struct.pack("<BBBBHHHHI", 2, 1, 1, 0, 20000, 19870, 3250, 3250, 65_000_000)
        if port > 1:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        return struct.pack("<BBBBHHHHI", 0, 0, 1, 0, 0, 0, 0, 0, 0)

    def _cmd_0133(self, v, d):
        port = d[0]
        if port > 1:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        if port == 0:
            pdos = [0x0801912C, 0x0002D12C, 0x0004B12C, 0x00064145]
            return struct.pack("<12B32sIHH7I7I", 1, 1, 1, len(pdos), 0, 0, 0, 1, 0, 4, 0, 1,
                               _s("Attached.SNK", 32), 0, 0x300, 0, *pdos, 0, 0, 0,
                               0x3601912C, 0, 0, 0, 0, 0, 0)
        return struct.pack("<12B32sIHH7I7I", 1, 0, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0,
                           _s("Unattached.SNK", 32), 0, 0, 0, *([0] * 14))

    def _cmd_011a(self, v, d):
        return struct.pack("<B", 0x01 if d[0] == 0 else 0)

    def _cmd_011b(self, v, d):
        out = struct.pack("<HHHQ", 0x1D5C, 0x5094, 0x0001, 0x0B21)
        if v >= 1:
            out += struct.pack("<Q", 0x0A00)
        return out

    def _cmd_0114(self, v, d):
        port = struct.unpack_from("<h", d)[0]
        if port < -2 or port > 1:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        self.charge_override = port

    # -------------------------------------------------------------- switches etc
    def _cmd_0091(self, v, d):
        now_f, now_m, sus_f, sus_m = struct.unpack_from("<BBBB", d)
        self.wireless = (self.wireless & ~now_m) | (now_f & now_m)
        return struct.pack("<BB", self.wireless, 0x00)

    def _cmd_0090(self, v, d):
        pass

    def _cmd_002c(self, v, d):
        pass

    def _cmd_002d(self, v, d):
        pass

    def _cmd_0030(self, v, d):
        port, mode = struct.unpack_from("<BB", d)
        if port > 1:
            raise _Fail(P.EC_RES_ERROR)

    # -------------------------------------------------------------- RTC
    def _cmd_0044(self, v, d):
        return struct.pack("<I", self.rtc_base + int(time.monotonic() - self.start))

    def _cmd_0046(self, v, d):
        self.rtc_base = struct.unpack_from("<I", d)[0] - int(time.monotonic() - self.start)

    def _cmd_0045(self, v, d):
        if not self.rtc_alarm:
            return struct.pack("<I", 0)
        left = self.rtc_alarm - (time.monotonic() - self.rtc_alarm_set_at)
        return struct.pack("<I", max(0, int(left)))

    def _cmd_0047(self, v, d):
        self.rtc_alarm = struct.unpack_from("<I", d)[0]
        self.rtc_alarm_set_at = time.monotonic()

    # -------------------------------------------------------------- host events
    def _cmd_00a4(self, v, d):
        action, mtype, _r, value = struct.unpack_from("<BBHQ", d)
        if mtype > 8:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        if action == 0:
            if mtype in (0, 1):
                return struct.pack("<Q", self.host_events)
            return struct.pack("<Q", self.masks[mtype])
        if action == 1:
            if mtype in (0, 1):
                raise _Fail(P.EC_RES_ACCESS_DENIED)
            self.masks[mtype] = value
            return b""
        if action == 2:
            self.host_events &= ~value
            return b""
        raise _Fail(P.EC_RES_INVALID_PARAM)

    def _cmd_00aa(self, v, d):
        mask, param = struct.unpack_from("<IB", d)
        return struct.pack("<I", 0 if param == 0 else 0x3)

    # -------------------------------------------------------------- console
    def _cmd_0097(self, v, d):
        t = time.monotonic() - self.start
        self.console.append(f"[{t + 3600:.6f} snapshot requested by host]")
        self.console_pos = 0

    def _cmd_0098(self, v, d):
        if self.console_pos >= len(self.console):
            return b"\0"
        line = self.console[self.console_pos] + "\r\n"
        self.console_pos += 1
        return line.encode() + b"\0"

    # -------------------------------------------------------------- flash
    def _cmd_0010(self, v, d):
        if v >= 2:
            return struct.pack("<IIIHH", len(self.flash), 0, 256, 1, 1) + \
                struct.pack("<HBBBB2x", 128, 12, 2, 12, 12)
        out = struct.pack("<IIII", len(self.flash), 4, 4096, 4096)
        if v == 1:
            out += struct.pack("<II", 256, 0)
        return out

    def _cmd_0011(self, v, d):
        off, size = struct.unpack_from("<II", d)
        if off + size > len(self.flash):
            raise _Fail(P.EC_RES_INVALID_PARAM)
        return bytes(self.flash[off:off + size])

    def _cmd_0015(self, v, d):
        mask, flags = struct.unpack_from("<II", d)
        writable = 0x0001 if not (self.flash_flags & 0x02) else 0x0004
        if mask:
            if mask & ~writable:
                raise _Fail(P.EC_RES_ACCESS_DENIED)
            self.flash_flags = (self.flash_flags & ~mask) | (flags & mask)
        return struct.pack("<III", self.flash_flags, 0x07FF, writable)

    def _cmd_0016(self, v, d):
        region = struct.unpack_from("<I", d)[0]
        table = {0: (0, 0x40000), 1: (0x40000, 0x40000), 2: (0, 0x40000), 3: (0x40000, 0x40000)}
        if region not in table:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        return struct.pack("<II", *table[region])

    def _cmd_002a(self, v, d):
        cmd, htype, nsize, _r, off, size, _n = struct.unpack_from("<BBBBII64s", d)
        digest = bytes(range(32)) + bytes(32)
        return struct.pack("<BBBBII64s", 1, 0, 32, 0, 0x40000, 0x3F000, digest)

    # -------------------------------------------------------------- GPIO / I2C / ADC
    def _cmd_0093(self, v, d):
        if v == 0:
            name = d[:32].split(b"\0")[0].decode()
            for n, val in self.GPIOS:
                if n == name:
                    return struct.pack("<B", val)
            raise _Fail(P.EC_RES_ERROR)
        sub = d[0]
        if sub == P.EC_GPIO_GET_COUNT:
            return struct.pack("<B", len(self.GPIOS))
        if sub == P.EC_GPIO_GET_INFO:
            i = d[1]
            if i >= len(self.GPIOS):
                raise _Fail(P.EC_RES_ERROR)
            n, val = self.GPIOS[i]
            return struct.pack("<B32s3xI", val, _s(n, 32), 0x0002 if i % 2 else 0x0100)
        if sub == P.EC_GPIO_GET_BY_NAME:
            return self._cmd_0093(0, d[1:])
        raise _Fail(P.EC_RES_INVALID_PARAM)

    def _cmd_0092(self, v, d):
        self._need_unlocked()

    def _cmd_009e(self, v, d):
        port, nmsgs = struct.unpack_from("<BB", d)
        if port > 3:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        read_total = 0
        addr = None
        for i in range(nmsgs):
            af, ln = struct.unpack_from("<HH", d, 2 + 4 * i)
            addr = af & 0x3FF
            if af & P.EC_I2C_FLAG_READ:
                read_total += ln
        if addr not in (0x0B, 0x50):
            return struct.pack("<BB", P.EC_I2C_STATUS_NAK, 0)
        return struct.pack("<BB", 0, nmsgs) + bytes((addr + i) & 0xFF for i in range(read_total))

    def _cmd_00b7(self, v, d):
        return struct.pack("<B", 1)

    def _cmd_0123(self, v, d):
        ch = d[0]
        vals = [3300, 1210, 450, 19870]
        if ch >= len(vals):
            raise _Fail(P.EC_RES_INVALID_PARAM)
        return struct.pack("<i", vals[ch] + self.rng.randint(-5, 5))

    # -------------------------------------------------------------- port80
    def _cmd_0048(self, v, d):
        if v == 0:
            return struct.pack("<H", 0xFF)
        sub = struct.unpack_from("<H", d)[0]
        if sub == P.EC_PORT80_GET_INFO:
            return struct.pack("<III", len(self.port80), 256, 0xFF)
        off, n = struct.unpack_from("<II", d, 2)
        buf = self.port80 + [0] * (256 - len(self.port80))
        return struct.pack(f"<{n}H", *buf[off:off + n])

    # -------------------------------------------------------------- panic / reboot / cbi
    def _cmd_00d3(self, v, d):
        return b""  # no panic recorded

    def _cmd_00d2(self, v, d):
        cmd, flags = struct.unpack_from("<BB", d)
        if cmd not in (0, 1, 2, 4, 5, 6, 7, 8):
            raise _Fail(P.EC_RES_INVALID_PARAM)
        self._need_unlocked()

    def _cmd_011f(self, v, d):
        tag, flag = struct.unpack_from("<II", d)
        table = {0: struct.pack("<B", 3), 1: struct.pack("<B", 2), 2: struct.pack("<I", 0x2A),
                 3: b"K4UBE3D4AA-MGCL\0", 6: struct.pack("<I", 0x00010203)}
        if tag not in table:
            raise _Fail(P.EC_RES_INVALID_PARAM)
        return table[tag]

    def _cmd_0120(self, v, d):
        self._need_unlocked()


class _Fail(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code
