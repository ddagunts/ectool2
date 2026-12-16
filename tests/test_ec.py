"""Tests for the EC API, transport and config, using the simulated EC.

Run:  python3 -m pytest tests/
"""

import errno
import json
import os
import struct

import pytest

from ectool2 import protocol as P
from ectool2 import transport as T
from ectool2.config import Config
from ectool2.ec import READ_ONLY_COMMANDS, ChromeEC
from ectool2.mock import MockEC
from ectool2.transport import EcResultError, ReadOnlyError


@pytest.fixture
def ec():
    return ChromeEC(MockEC())


# --------------------------------------------------------------- transport
def test_ioctl_numbers_match_kernel_abi():
    # _IOWR(0xEC, 0, struct cros_ec_command)  -> sizeof == 20
    assert T.CROS_EC_DEV_IOCXCMD == 0xC014EC00
    # _IOWR(0xEC, 1, struct cros_ec_readmem)  -> sizeof == 264
    assert T.CROS_EC_DEV_IOCRDMEM == 0xC108EC01


class FakeKernel:
    """Stands in for fcntl.ioctl on /dev/cros_ec."""

    def __init__(self, result=0, payload=b"\x11\x22\x33"):
        self.result = result
        self.payload = payload
        self.seen = None

    def ioctl(self, fd, req, buf, mutate):
        assert req == T.CROS_EC_DEV_IOCXCMD and mutate
        version, command, outsize, insize, _ = struct.unpack_from("<5I", buf)
        self.seen = (version, command, bytes(buf[20:20 + outsize]), insize)
        assert len(buf) >= 20 + max(outsize, insize)
        struct.pack_into("<I", buf, 16, self.result)
        buf[20:20 + len(self.payload)] = self.payload
        return len(self.payload)


def make_dev(monkeypatch, kernel):
    dev = T.CrosEcDevice.__new__(T.CrosEcDevice)
    T.Transport.__init__(dev)
    dev.fd, dev.path, dev._direct_memmap = 99, "/dev/fake", True
    monkeypatch.setattr(T.fcntl, "ioctl", kernel.ioctl)
    return dev


def test_xcmd_packs_header_and_returns_payload(monkeypatch):
    k = FakeKernel()
    dev = make_dev(monkeypatch, k)
    out = dev.command(0x0123, 1, b"\xAA\xBB", insize=8)
    assert out == b"\x11\x22\x33"
    assert k.seen == (1, 0x0123, b"\xAA\xBB", 8)
    assert dev.log.snapshot()[-1].ok


def test_xcmd_reports_ec_result(monkeypatch):
    dev = make_dev(monkeypatch, FakeKernel(result=P.EC_RES_INVALID_COMMAND))
    with pytest.raises(EcResultError) as ei:
        dev.command(0x55, 0, b"", 4)
    assert ei.value.unsupported
    assert "INVALID_COMMAND" in str(ei.value)


def test_xcmd_eproto_becomes_result_error(monkeypatch):
    def boom(*a):
        raise OSError(errno.EPROTO, "proto")
    dev = make_dev(monkeypatch, FakeKernel())
    monkeypatch.setattr(T.fcntl, "ioctl", boom)
    with pytest.raises(EcResultError):
        dev.command(2, 0, b"", 4)


def test_open_error_messages_are_helpful():
    with pytest.raises(T.EcTransportError) as ei:
        T.CrosEcDevice("/dev/definitely_not_cros_ec")
    assert "does not exist" in str(ei.value)


def test_readmem_falls_back_to_host_command():
    m = MockEC()
    m._readmem = lambda o, s: (_ for _ in ()).throw(T.EcTransportError("no", errno.ENOTTY))
    data = m.readmem(P.EC_MEMMAP_ID, 2)
    assert data == b"EC"


# ------------------------------------------------------------------- reads
def test_identity(ec):
    assert ec.hello()
    v = ec.get_version()
    assert v["image"] == "RW" and v["rw"].startswith("demo")
    assert ec.max_response == 248
    assert ec.chip_info()["vendor"] == "ite"
    assert "FLASH" in [f[1] for f in ec.feature_list()]


def test_cmd_versions(ec):
    assert ec.cmd_versions(P.EC_CMD_CHARGE_CONTROL) == 0b1111
    assert ec.cmd_versions(P.EC_CMD_LIGHTBAR_CMD) == 0
    assert ec.best_version(P.EC_CMD_USB_PD_CONTROL, 2) == 2
    assert not ec.supports(0x3FFF)


def test_battery_and_power(ec):
    b = ec.battery_memmap()
    assert b["present"] and b["ac"]
    assert b["design_capacity_mah"] == 4810
    assert b["model"] == "L19M3PD"
    d = ec.battery_dynamic(0)
    assert d["full_mah"] == 4602
    s = ec.battery_static(0)
    assert s["cycle_count"] == 87


def test_thermal(ec):
    temps = ec.temperatures()
    assert len(temps) == 5 and all(t["status"] == "ok" for t in temps)
    assert 250 < temps[0]["kelvin"] < 400
    assert ec.temp_sensor_info(0)["name"] == "TCPU"
    th = ec.thermal_get_threshold(0)
    assert th["host"] == [358, 368, 378]


def test_usb_pd(ec):
    assert ec.pd_ports() == 2
    st = ec.typec_status(0)
    assert st["connected"] and st["tc_state"] == "Attached.SNK"
    assert len(st["source_pdos"]) == 4
    pw = ec.pd_power_info(0)
    assert pw["type"] == "PD" and pw["voltage_max_mv"] == 20000
    assert ec.pd_control(0)["state"] == "SNK_READY"


def test_misc_reads(ec):
    assert ec.gpio_count() == len(MockEC.GPIOS)
    assert ec.gpio_info(1)["name"] == "LID_OPEN"
    assert ec.gpio_get("AC_PRESENT") == 1
    assert ec.i2c_xfer(0, 0x50, b"\x00", 3) == bytes([0x50, 0x51, 0x52])
    with pytest.raises(T.EcError):
        ec.i2c_xfer(0, 0x33, b"\x00", 1)       # NAK
    assert "snapshot" in ec.console_read()
    h = ec.port80_history()
    assert h["codes"][:3] == [0x10, 0x11, 0x12]
    assert ec.flash_info()["flash_size"] == 512 * 1024
    assert len(ec.flash_read(0, 1000)) == 1000
    assert ec.lid_angle() is not None
    assert ec.motion_info(3)["type"] == "light"
    assert ec.uptime_info()["reset_flag_names"] == ["power-on", "sysjump"]
    assert ec.cbi_get(2) == struct.pack("<I", 0x2A)


def test_report_is_json_serialisable(ec):
    rep = ec.report()
    json.dumps(rep, default=str)
    assert rep["version"]["image"] == "RW"


# ------------------------------------------------------------------ writes
def test_charge_control_roundtrip(ec):
    ec.charge_control_set(0, 75, 80)
    c = ec.charge_control_get()
    assert (c["sustain_lower"], c["sustain_upper"]) == (75, 80)
    ec.charge_control_set(1)
    assert ec.charge_control_get()["mode_name"] == "IDLE"
    with pytest.raises(EcResultError):
        ec.charge_control_set(0, 90, 80)       # lower > upper rejected by "EC"


def test_fan_control(ec):
    ec.fan_set_duty(40, 0)
    assert ec.fan_get_duty(0) == 40
    assert ec.fan_is_auto(0) is False
    ec.fan_auto(0)
    assert ec.fan_is_auto(0) is True


def test_locked_ec_refuses(ec):
    with pytest.raises(EcResultError) as ei:
        ec.gpio_set("EN_PP5000", 0)
    assert ei.value.result == P.EC_RES_ACCESS_DENIED


def test_flash_protect_only_writable(ec):
    p = ec.flash_protect()
    assert p["flags"] & 0x8                       # GPIO asserted
    with pytest.raises(EcResultError):
        ec.flash_protect_set(0x1, 0)              # RO_AT_BOOT not writable while RO_NOW
    ec.flash_protect_set(0x4, 0x4)                # ALL_NOW is
    assert ec.flash_protect()["flags"] & 0x4


def test_rgbkbd_config_and_zones(ec):
    m = ec.t
    cfg = ec.rgbkbd_config()
    assert cfg["type"] == P.RGBKBD_TYPE_FOUR_ZONES_40_LEDS
    assert len(cfg["zones"]) == 4 and cfg["leds"] == 40
    ec.rgbkbd_set_zones(cfg["type"], {0: (255, 0, 0), 3: (0, 0, 255)})
    assert m.rgbkbd[1] == m.rgbkbd[10] == (255, 0, 0)
    assert m.rgbkbd[11] == (0xFF, 0xFF, 0xD2)               # zone 1 untouched
    assert m.rgbkbd[31] == m.rgbkbd[40] == (0, 0, 255)
    with pytest.raises(ValueError):
        ec.rgbkbd_set_zones(cfg["type"], {4: (1, 2, 3)})
    with pytest.raises(ValueError):
        ec.rgbkbd_set_zones(P.RGBKBD_TYPE_UNKNOWN, {0: (1, 2, 3)})


def test_rgbkbd_clear_demo_scale(ec):
    m = ec.t
    ec.rgbkbd_demo(2)
    assert m.rgbkbd_demo == 2
    ec.rgbkbd_clear((1, 2, 3))
    assert m.rgbkbd_demo == 0 and set(m.rgbkbd) == {(1, 2, 3)}
    ec.rgbkbd_set_scale(5, (10, 20, 30))
    assert m.rgbkbd_scale[5] == (10, 20, 30)
    with pytest.raises(ValueError):
        ec.rgbkbd_demo(3)
    with pytest.raises(ValueError):
        ec.rgbkbd_clear((256, 0, 0))


def test_rgbkbd_set_color_packs_and_splits(ec):
    m = ec.t
    m.rgbkbd_leds = set(range(128))
    ec.max_request = 32                       # room for 10 colours per command
    n = len(m.log.snapshot())
    ec.rgbkbd_set_color(100, [(i, 0, 255 - i) for i in range(28)])
    sent = [t for t in m.log.snapshot()[n:] if t.command == P.EC_CMD_RGBKBD_SET_COLOR]
    assert [(t.request[0], t.request[1], len(t.request)) for t in sent] == [
        (100, 10, 32), (110, 10, 32), (120, 8, 26)]
    assert m.rgbkbd[100] == (0, 0, 255) and m.rgbkbd[127] == (27, 0, 228)
    with pytest.raises(ValueError):
        ec.rgbkbd_set_color(127, [(0, 0, 0)] * 2)  # past key 127


def test_rgbkbd_set_keys_groups_runs(ec):
    m = ec.t
    n = len(m.log.snapshot())
    ec.rgbkbd_set_keys({5: (1, 1, 1), 3: (2, 2, 2), 4: (3, 3, 3), 9: (4, 4, 4)})
    sent = [t for t in m.log.snapshot()[n:] if t.command == P.EC_CMD_RGBKBD_SET_COLOR]
    assert [(t.request[0], t.request[1]) for t in sent] == [(3, 3), (9, 1)]
    assert m.rgbkbd[3:6] == [(2, 2, 2), (3, 3, 3), (1, 1, 1)]


def test_rgbkbd_zone_maps_are_sane():
    for kb_type, zones in P.RGBKBD_ZONES.items():
        ids = [k for z in zones for k in z]
        assert len(ids) == len(set(ids)) and all(0 < k < P.RGBKBD_MAX_KEY_COUNT for k in ids)
        assert kb_type in P.RGBKBD_TYPES
    assert set(P.RGBKBD_KEY_NAMES) <= {k for z in P.RGBKBD_ZONES[P.RGBKBD_TYPE_PER_KEY]
                                       for k in z}


# --------------------------------------------------------------- read-only
def test_read_only_blocks_writes_before_sending():
    m = MockEC()
    ec = ChromeEC(m, read_only=True)
    n = len(m.log.snapshot())
    for fn in (lambda: ec.fan_set_rpm(0), lambda: ec.kb_backlight_set(1),
               lambda: ec.rgbkbd_clear((1, 2, 3)), lambda: ec.rgbkbd_set_color(1, [(1, 2, 3)]),
               lambda: ec.reboot_ec(4), lambda: ec.battery_cutoff(),
               lambda: ec.hibernation_delay(10), lambda: ec.pd_control(0, role=3),
               lambda: ec.i2c_xfer(0, 0x50, b"\x00\x01\x02", 0),
               lambda: ec.raw(P.EC_CMD_REBOOT_EC, 0, b"\x04\x00")):
        with pytest.raises(ReadOnlyError):
            fn()
    assert len(m.log.snapshot()) == n          # nothing reached the EC
    # Reads still work, including read-shaped raw commands and I2C reads.
    assert ec.raw(P.EC_CMD_HELLO, 0, struct.pack("<I", 1), 4) == struct.pack("<I", 0x01020305)
    assert ec.i2c_xfer(0, 0x50, b"\x00", 1) == b"\x50"
    assert ec.hibernation_delay()["hibernate_delay_s"] == 3600


def test_every_writes_method_is_marked():
    """State-changing methods must carry the @writes marker."""
    expected = {"charge_state_set_param", "charge_control_set", "charge_current_limit",
                "external_power_limit", "battery_cutoff", "thermal_set_threshold",
                "fan_set_rpm", "fan_set_duty", "fan_auto", "kb_backlight_set", "pwm_set_duty",
                "led_auto", "led_set", "lightbar_power", "lightbar_init",
                "lightbar_set_brightness", "lightbar_set_seq", "lightbar_set_demo",
                "lightbar_set_rgb", "motion_calibrate", "charge_port_override", "pd_set",
                "wireless_set", "backlight_enable", "force_lid_open", "config_power_button",
                "usb_charge_mode", "rtc_set", "rtc_set_alarm", "host_event_set",
                "host_event_clear", "flash_protect_set", "gpio_set", "reboot_ec", "cbi_set",
                "rgbkbd_set_color", "rgbkbd_set_keys", "rgbkbd_set_zones", "rgbkbd_clear",
                "rgbkbd_demo", "rgbkbd_set_scale"}
    marked = {n for n in dir(ChromeEC) if getattr(getattr(ChromeEC, n), "writes", False)}
    assert expected == marked


def test_read_only_allowlist_has_no_obvious_writers():
    for code in (P.EC_CMD_REBOOT_EC, P.EC_CMD_BATTERY_CUT_OFF, P.EC_CMD_GPIO_SET,
                 P.EC_CMD_FLASH_PROTECT, P.EC_CMD_PWM_SET_FAN_DUTY, P.EC_CMD_I2C_PASSTHRU,
                 P.EC_CMD_SET_CROS_BOARD_INFO, P.EC_CMD_CHARGE_CONTROL, 0x0012, 0x0013):
        assert code not in READ_ONLY_COMMANDS, P.command_name(code)


# ------------------------------------------------------------- protocol misc
def test_parse_command():
    assert P.parse_command("GET_VERSION") == 2
    assert P.parse_command("ec_cmd_hello") == 1
    assert P.parse_command("0x0601") == 0x601
    assert P.parse_command("PORT80_LAST_BOOT") == 0x48
    with pytest.raises(ValueError):
        P.parse_command("NOT_A_COMMAND")


def test_names():
    assert P.command_name(0x3E05) == "BOARD_SPECIFIC+0x5"
    assert P.host_event_names((1 << 1) | (1 << 3)) == ["LID_OPEN", "AC_CONNECTED"]
    assert P.flag_names(0x05, P.BATT_FLAG_NAMES) == "AC present, Discharging"


# ------------------------------------------------------------------- config
def test_config_roundtrip(tmp_path):
    path = os.path.join(tmp_path, "sub", "config.json")
    c = Config(path)
    c.set_hidden("lightbar", True)
    c.set_hidden("gpio", True)
    c["refresh_ms"] = 750
    c.save()
    c2 = Config(path)
    assert c2.is_hidden("lightbar") and c2.is_hidden("gpio")
    assert c2["refresh_ms"] == 750
    c2.set_hidden("gpio", False)
    assert c2["hidden"] == ["lightbar"]


def test_config_ignores_garbage(tmp_path):
    path = os.path.join(tmp_path, "config.json")
    with open(path, "w") as f:
        f.write('{"hidden": "oops", "refresh_ms": 500, "unknown_key": 1}')
    c = Config(path)
    assert c["hidden"] == [] and c["refresh_ms"] == 500
    with open(path, "w") as f:
        f.write("{not json")
    c = Config(path)
    assert c.load_error and c["refresh_ms"] == 2000


# ---------------------------------------------------------------- GUI helpers
def test_pdo_decoding():
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from ectool2.gui.panels.power import decode_pdo
    assert decode_pdo(0x0002D12C).startswith("Fixed 9.0 V @ 3.00 A (27.0 W)")
    assert decode_pdo(0x00064145).startswith("Fixed 20.0 V @ 3.25 A")
    assert decode_pdo(0xC0DC3264).startswith("PPS")


def test_raw_payload_parser():
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from ectool2.gui.panels.advanced import parse_payload
    assert parse_payload("01 02 ff") == b"\x01\x02\xff"
    assert parse_payload("0x01,0x02") == b"\x01\x02"
    assert parse_payload("struct <HB 300 4") == struct.pack("<HB", 300, 4)
    assert parse_payload("") == b""


# ---------------------------------------------------------------------- CLI
def test_cli_config_only_flags_exit_without_gui(tmp_path, monkeypatch, capsys):
    pytest.importorskip("gi")
    from ectool2 import __main__ as cli
    import ectool2.gui.app as app_mod
    monkeypatch.setattr(app_mod, "run", lambda *a, **k: pytest.fail("GUI must not start"))
    cfg = str(tmp_path / "c.json")
    assert cli.main(["--config", cfg, "--hide", "gpio,lightbar"]) == 0
    assert Config(cfg).is_hidden("gpio")
    assert cli.main(["--config", cfg, "--show", "gpio,nope"]) == 0
    assert not Config(cfg).is_hidden("gpio")
    assert "unknown panel id(s): nope" in capsys.readouterr().err
    assert cli.main(["--config", cfg, "--reset-config"]) == 0
    assert Config(cfg)["hidden"] == []


def test_cli_probe_and_dump_demo(tmp_path, capsys):
    pytest.importorskip("gi")
    from ectool2 import __main__ as cli
    cfg = str(tmp_path / "c.json")
    assert cli.main(["--config", cfg, "--demo", "--probe"]) == 0
    out = capsys.readouterr().out
    assert "battery" in out and "lightbar" in out
    assert cli.main(["--config", cfg, "--demo", "--dump"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["_device"] == "demo" and rep["battery"]["cycle_count"] == 87
    assert cli.main(["--config", cfg, "-d", "/dev/definitely_missing", "--probe"]) == 2
