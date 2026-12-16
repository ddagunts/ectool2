"""Cross-check every Python struct format in ectool2/ec.py against the real C
structs, by compiling the kernel's cros_ec_commands.h with a C compiler.

Skipped automatically when no compiler or header is available.  Point
ECTOOL2_EC_HEADER at a cros_ec_commands.h to run it, e.g.::

    ECTOOL2_EC_HEADER=/usr/src/linux/include/linux/platform_data/cros_ec_commands.h \
        python3 -m pytest tests/test_struct_sizes.py
"""

import glob
import os
import shutil
import struct
import subprocess
import tempfile

import pytest

# (C type, Python struct format used in ec.py / transport.py)
CASES = [
    ("struct ec_response_get_version", "<32s32s32sI"),
    ("struct ec_response_get_chip_info", "<32s32s32s"),
    ("struct ec_response_board_version", "<H"),
    ("struct ec_params_get_cmd_versions_v1", "<H"),
    ("struct ec_response_get_cmd_versions", "<I"),
    ("struct ec_response_get_protocol_info", "<IHHI"),
    ("struct ec_response_get_features", "<II"),
    ("struct ec_response_flash_info", "<IIII"),
    ("struct ec_response_flash_info_1", "<6I"),
    ("struct ec_params_flash_info_2", "<HBB"),
    ("struct ec_response_flash_info_2", "<IIIHH"),
    ("struct ec_flash_bank", "<HBBBB2x"),
    ("struct ec_params_flash_read", "<II"),
    ("struct ec_params_flash_protect", "<II"),
    ("struct ec_response_flash_protect", "<III"),
    ("struct ec_params_flash_region_info", "<I"),
    ("struct ec_response_flash_region_info", "<II"),
    ("struct ec_response_flash_spi_info", "<3sB2sBB"),
    ("struct ec_response_pwm_get_fan_rpm", "<I"),
    ("struct ec_params_pwm_set_fan_target_rpm_v0", "<I"),
    ("struct ec_params_pwm_set_fan_target_rpm_v1", "<IB"),
    ("struct ec_response_pwm_get_keyboard_backlight", "<BB"),
    ("struct ec_params_pwm_set_keyboard_backlight", "<B"),
    ("struct ec_params_pwm_set_fan_duty_v0", "<I"),
    ("struct ec_params_pwm_set_fan_duty_v1", "<IB"),
    ("struct ec_params_pwm_set_duty", "<HBB"),
    ("struct ec_params_pwm_get_duty", "<BB"),
    ("struct ec_response_pwm_get_duty", "<H"),
    ("struct ec_params_pwm_get_fan_duty", "<B"),
    ("struct ec_response_pwm_get_fan_duty", "<I"),
    ("struct ec_params_led_control", "<BB6B"),
    ("struct ec_response_led_control", "<6B"),
    ("struct ec_params_vboot_hash", "<BBBBII64s"),
    ("struct ec_response_vboot_hash", "<BBBBII64s"),
    ("struct ec_response_motion_sensor_data", "<BB3h"),
    ("struct ec_params_force_lid_open", "<B"),
    ("struct ec_params_config_power_button", "<B"),
    ("struct ec_params_usb_charge_set_mode", "<BB"),
    ("struct ec_response_rtc", "<I"),
    ("struct ec_params_port80_read", "<HII"),
    ("struct ec_response_port80_last_boot", "<H"),
    ("struct ec_response_vstore_info", "<IB"),
    ("struct ec_params_thermal_get_threshold_v1", "<I"),
    ("struct ec_thermal_config", "<8I"),
    ("struct ec_params_thermal_set_threshold_v1", "<I8I"),
    ("struct ec_params_auto_fan_ctrl_v1", "<B"),
    ("struct ec_params_auto_fan_ctrl_v2", "<BBB"),
    ("struct ec_response_mkbp_info", "<IIB"),
    ("struct ec_response_keyboard_id", "<I"),
    ("struct ec_params_temp_sensor_get_info", "<B"),
    ("struct ec_response_temp_sensor_get_info", "<32sB"),
    ("struct ec_params_host_event", "<BBHQ"),
    ("struct ec_response_host_event", "<Q"),
    ("struct ec_params_switch_enable_wireless_v1", "<BBBB"),
    ("struct ec_response_switch_enable_wireless_v1", "<BB"),
    ("struct ec_params_gpio_set", "<32sB"),
    ("struct ec_params_gpio_get", "<32s"),
    ("struct ec_params_gpio_get_v1", "<BB31s"),
    ("struct ec_response_gpio_get_v1", "<B32s3xI"),
    ("struct ec_params_charge_control", "<IBBbb"),
    ("struct ec_response_charge_control", "<IbbBB"),
    ("struct ec_params_console_read_v1", "<B"),
    ("struct ec_params_battery_cutoff", "<B"),
    ("struct ec_response_power_info", "<IHHHH"),
    ("struct ec_params_i2c_passthru_msg", "<HH"),
    ("struct ec_params_i2c_passthru", "<BB"),
    ("struct ec_response_i2c_passthru", "<BB"),
    ("struct ec_params_charge_state", "<BII"),
    ("struct ec_response_charge_state", "<5i"),
    ("struct ec_params_current_limit", "<I"),
    ("struct ec_params_external_power_limit_v1", "<HH"),
    ("struct ec_params_hibernation_delay", "<I"),
    ("struct ec_response_hibernation_delay", "<III"),
    ("struct ec_params_device_event", "<IB"),
    ("struct ec_response_device_event", "<I"),
    ("struct ec_params_sb_rd", "<B"),
    ("struct ec_response_sb_rd_word", "<H"),
    ("struct ec_params_reboot_ec", "<BB"),
    ("struct ec_params_usb_pd_control", "<BBBB"),
    ("struct ec_response_usb_pd_control", "<BBBB"),
    ("struct ec_response_usb_pd_control_v1", "<BBB32s"),
    ("struct ec_response_usb_pd_control_v2", "<BBB32s6B"),
    ("struct ec_response_usb_pd_ports", "<B"),
    ("struct ec_params_usb_pd_power_info", "<B"),
    ("struct ec_response_usb_pd_power_info", "<BBBBHHHHI"),
    ("struct ec_response_charge_port_count", "<B"),
    ("struct ec_params_charge_port_override", "<h"),
    ("struct ec_params_usb_pd_mux_info", "<B"),
    ("struct ec_response_usb_pd_mux_info", "<B"),
    ("struct ec_params_pd_chip_info", "<BB"),
    ("struct ec_response_pd_chip_info", "<HHHQ"),
    ("struct ec_response_pd_chip_info_v1", "<HHHQQ"),
    ("struct ec_response_rwsig_check_status", "<I"),
    ("struct ec_params_get_cbi", "<II"),
    ("struct ec_params_set_cbi", "<III"),
    ("struct ec_response_uptime_info", "<III" + "HHI" * 4),
    ("struct ec_params_adc_read", "<B"),
    ("struct ec_response_adc_read", "<i"),
    ("struct ec_response_rollback_info", "<iii"),
    ("struct ec_params_typec_status", "<B"),
    ("struct ec_response_typec_status", "<12B32sIHH7I7I"),
    ("struct ec_params_battery_static_info", "<B"),
    ("struct ec_response_battery_static_info", "<HH8s8s8s8sI"),
    ("struct ec_params_battery_dynamic_info", "<B"),
    ("struct ec_response_battery_dynamic_info", "<7h"),
    ("struct ec_params_i2c_passthru_protect", "<BB"),
    ("struct ec_response_i2c_passthru_protect", "<B"),
    # ioctl structs
    ("struct cros_ec_command", "<5I"),
    ("struct cros_ec_readmem", "<II255s1x"),
]

# Sub-command parameter layouts (union members inside packed structs), as
# (expression giving a size, python format)
UNION_CASES = [
    ("sizeof(((struct ec_params_motion_sense *)0)->dump) + 1", "<BB"),
    ("sizeof(((struct ec_params_motion_sense *)0)->info) + 1", "<BB"),
    ("sizeof(((struct ec_params_motion_sense *)0)->kb_wake_angle) + 1", "<Bh"),
    ("sizeof(((struct ec_params_motion_sense *)0)->sensor_odr) + 1", "<BBBHi"),
    ("sizeof(((struct ec_params_motion_sense *)0)->tablet_mode_threshold) + 1", "<Bhh"),
    ("sizeof(((struct ec_params_motion_sense *)0)->perform_calib) + 1", "<BBB"),
    ("sizeof(((struct ec_response_motion_sense *)0)->info_3)", "<BBBxIII"),
    ("sizeof(((struct ec_response_motion_sense *)0)->lid_angle)", "<H"),
    ("sizeof(((struct ec_response_motion_sense *)0)->tablet_mode_threshold)", "<HH"),
    ("sizeof(((struct ec_response_motion_sense *)0)->perform_calib)", "<h3h"),
    ("sizeof(((struct ec_response_port80_read *)0)->get_info)", "<III"),
    ("offsetof(struct ec_response_typec_status, source_cap_pdos)", "<12B32sIHH"),
    ("offsetof(struct ec_response_uptime_info, recent_ap_reset)", "<III"),
    ("offsetof(struct ec_response_usb_pd_control_v2, cc_state)", "<BBB32s"),
]

# Structs only the EC repo's ec_commands.h has (not the kernel header):
# (guard macro, C type, python format).  Skipped when the guard is missing.
EC_REPO_CASES = [
    ("EC_CMD_RGBKBD", "struct ec_params_rgbkbd", "<B4s"),
    ("EC_CMD_RGBKBD", "struct ec_response_rgbkbd", "<B"),
    ("EC_CMD_RGBKBD", "struct ec_params_rgbkbd_set_color", "<BB"),
]

SHIM = r"""
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#define __packed __attribute__((packed))
#define __aligned(x) __attribute__((aligned(x)))
#define BIT(n) (1UL << (n))
#define BIT_ULL(n) (1ULL << (n))
#define GENMASK(h, l) (((~0UL) << (l)) & (~0UL >> (sizeof(long) * 8 - 1 - (h))))
#define DECLARE_FLEX_ARRAY(T, name) struct { struct { } __empty_##name; T name[]; }
typedef uint8_t __u8; typedef uint16_t __u16; typedef uint32_t __u32; typedef uint64_t __u64;
typedef int8_t __s8; typedef int16_t __s16; typedef int32_t __s32; typedef int64_t __s64;
"""


def _find_header():
    env = os.environ.get("ECTOOL2_EC_HEADER")
    if env and os.path.exists(env):
        return env
    pats = ["/usr/src/linux*/include/linux/platform_data/cros_ec_commands.h",
            "/usr/include/linux/platform_data/cros_ec_commands.h"]
    for pat in pats:
        hits = glob.glob(pat)
        if hits:
            return sorted(hits)[-1]
    return None


@pytest.fixture(scope="module")
def c_sizes():
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    header = _find_header()
    if not cc or not header:
        pytest.skip("needs a C compiler and cros_ec_commands.h (set ECTOOL2_EC_HEADER)")
    with tempfile.TemporaryDirectory() as tmp:
        inc = os.path.join(tmp, "inc", "linux")
        os.makedirs(inc)
        for name in ("bits.h", "types.h"):
            open(os.path.join(inc, name), "w").close()
        lines = [SHIM, f'#include "{header}"', """
struct cros_ec_command { uint32_t version, command, outsize, insize, result; uint8_t data[]; };
struct cros_ec_readmem { uint32_t offset; uint32_t bytes; uint8_t buffer[EC_MEMMAP_SIZE]; };
int main(void) {"""]
        for ctype, _ in CASES:
            lines.append(f'  printf("%zu\\n", sizeof({ctype}));')
        for expr, _ in UNION_CASES:
            lines.append(f'  printf("%zu\\n", (size_t)({expr}));')
        for guard, ctype, _ in EC_REPO_CASES:
            lines.append(f'#ifdef {guard}\n  printf("%zu\\n", sizeof({ctype}));\n'
                         f'#else\n  printf("0\\n");\n#endif')
        lines.append("  return 0; }")
        src = os.path.join(tmp, "sizes.c")
        with open(src, "w") as f:
            f.write("\n".join(lines))
        exe = os.path.join(tmp, "sizes")
        subprocess.run([cc, "-std=gnu11", "-w", "-I", os.path.join(tmp, "inc"), src, "-o", exe],
                       check=True, capture_output=True)
        out = subprocess.run([exe], check=True, capture_output=True, text=True).stdout.split()
    return [int(x) for x in out]


@pytest.mark.parametrize("i", range(len(CASES)), ids=[c for c, _ in CASES])
def test_struct_size(c_sizes, i):
    ctype, fmt = CASES[i]
    assert struct.calcsize(fmt) == c_sizes[i], f"{ctype}: python {fmt!r}"


@pytest.mark.parametrize("i", range(len(UNION_CASES)), ids=[e for e, _ in UNION_CASES])
def test_union_layout(c_sizes, i):
    expr, fmt = UNION_CASES[i]
    assert struct.calcsize(fmt) == c_sizes[len(CASES) + i], f"{expr}: python {fmt!r}"


@pytest.mark.parametrize("i", range(len(EC_REPO_CASES)), ids=[c for _, c, _ in EC_REPO_CASES])
def test_ec_repo_struct_size(c_sizes, i):
    guard, ctype, fmt = EC_REPO_CASES[i]
    size = c_sizes[len(CASES) + len(UNION_CASES) + i]
    if not size:
        pytest.skip(f"{guard} not in this header (EC repo only)")
    assert struct.calcsize(fmt) == size, f"{ctype}: python {fmt!r}"
