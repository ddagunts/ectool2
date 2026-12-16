"""Chrome EC protocol constants.

Everything here is transcribed from the Linux kernel's copy of the EC
interface header, ``include/linux/platform_data/cros_ec_commands.h`` (itself a
copy of ``include/ec_commands.h`` in the ChromiumOS EC repository), plus a few
enums that only live in the EC repository (marked "EC repo").

All multi-byte values on the wire are little-endian and all EC structs are
``__packed`` (no implicit padding), which is why every ``struct`` format string
in this project starts with ``<``.

See docs/PROTOCOL.md for a narrative explanation.
"""

from .cmdtable import COMMAND_CODES, COMMAND_NAMES  # noqa: F401  (re-export)

# ---------------------------------------------------------------------------
# Host command codes used by name in this project.  The complete table (every
# command the kernel header knows about) is COMMAND_NAMES in cmdtable.py.
# ---------------------------------------------------------------------------
EC_CMD_PROTO_VERSION = 0x0000
EC_CMD_HELLO = 0x0001
EC_CMD_GET_VERSION = 0x0002
EC_CMD_GET_BUILD_INFO = 0x0004
EC_CMD_GET_CHIP_INFO = 0x0005
EC_CMD_GET_BOARD_VERSION = 0x0006
EC_CMD_READ_MEMMAP = 0x0007
EC_CMD_GET_CMD_VERSIONS = 0x0008
EC_CMD_GET_PROTOCOL_INFO = 0x000B
EC_CMD_GET_FEATURES = 0x000D
EC_CMD_GET_SKU_ID = 0x000E
EC_CMD_FLASH_INFO = 0x0010
EC_CMD_FLASH_READ = 0x0011
EC_CMD_FLASH_PROTECT = 0x0015
EC_CMD_FLASH_REGION_INFO = 0x0016
EC_CMD_FLASH_SPI_INFO = 0x0018
EC_CMD_PWM_GET_FAN_TARGET_RPM = 0x0020
EC_CMD_PWM_SET_FAN_TARGET_RPM = 0x0021
EC_CMD_PWM_GET_KEYBOARD_BACKLIGHT = 0x0022
EC_CMD_PWM_SET_KEYBOARD_BACKLIGHT = 0x0023
EC_CMD_PWM_SET_FAN_DUTY = 0x0024
EC_CMD_PWM_SET_DUTY = 0x0025
EC_CMD_PWM_GET_DUTY = 0x0026
EC_CMD_PWM_GET_FAN_DUTY = 0x0027
EC_CMD_LIGHTBAR_CMD = 0x0028
EC_CMD_LED_CONTROL = 0x0029
EC_CMD_VBOOT_HASH = 0x002A
EC_CMD_MOTION_SENSE_CMD = 0x002B
EC_CMD_FORCE_LID_OPEN = 0x002C
EC_CMD_CONFIG_POWER_BUTTON = 0x002D
EC_CMD_USB_CHARGE_SET_MODE = 0x0030
EC_CMD_RTC_GET_VALUE = 0x0044
EC_CMD_RTC_GET_ALARM = 0x0045
EC_CMD_RTC_SET_VALUE = 0x0046
EC_CMD_RTC_SET_ALARM = 0x0047
EC_CMD_PORT80_READ = 0x0048
EC_CMD_VSTORE_INFO = 0x0049
EC_CMD_VSTORE_READ = 0x004A
EC_CMD_THERMAL_SET_THRESHOLD = 0x0050
EC_CMD_THERMAL_GET_THRESHOLD = 0x0051
EC_CMD_THERMAL_AUTO_FAN_CTRL = 0x0052
EC_CMD_MKBP_INFO = 0x0061
EC_CMD_GET_KEYBOARD_ID = 0x0063
EC_CMD_TEMP_SENSOR_GET_INFO = 0x0070
EC_CMD_HOST_EVENT_GET_B = 0x0087
EC_CMD_HOST_EVENT_GET_SMI_MASK = 0x0088
EC_CMD_HOST_EVENT_GET_SCI_MASK = 0x0089
EC_CMD_HOST_EVENT_CLEAR = 0x008C
EC_CMD_HOST_EVENT_GET_WAKE_MASK = 0x008D
EC_CMD_HOST_EVENT_CLEAR_B = 0x008F
EC_CMD_SWITCH_ENABLE_BKLIGHT = 0x0090
EC_CMD_SWITCH_ENABLE_WIRELESS = 0x0091
EC_CMD_GPIO_SET = 0x0092
EC_CMD_GPIO_GET = 0x0093
EC_CMD_CHARGE_CONTROL = 0x0096
EC_CMD_CONSOLE_SNAPSHOT = 0x0097
EC_CMD_CONSOLE_READ = 0x0098
EC_CMD_BATTERY_CUT_OFF = 0x0099
EC_CMD_POWER_INFO = 0x009D
EC_CMD_I2C_PASSTHRU = 0x009E
EC_CMD_CHARGE_STATE = 0x00A0
EC_CMD_CHARGE_CURRENT_LIMIT = 0x00A1
EC_CMD_EXTERNAL_POWER_LIMIT = 0x00A2
EC_CMD_HOST_EVENT = 0x00A4
EC_CMD_HIBERNATION_DELAY = 0x00A8
EC_CMD_DEVICE_EVENT = 0x00AA
EC_CMD_SB_READ_WORD = 0x00B0
EC_CMD_SB_READ_BLOCK = 0x00B2
EC_CMD_I2C_PASSTHRU_PROTECT = 0x00B7
EC_CMD_REBOOT_EC = 0x00D2
EC_CMD_GET_PANIC_INFO = 0x00D3
EC_CMD_USB_PD_CONTROL = 0x0101
EC_CMD_USB_PD_PORTS = 0x0102
EC_CMD_USB_PD_POWER_INFO = 0x0103
EC_CMD_CHARGE_PORT_COUNT = 0x0105
EC_CMD_PD_CHARGE_PORT_OVERRIDE = 0x0114
EC_CMD_USB_PD_MUX_INFO = 0x011A
EC_CMD_PD_CHIP_INFO = 0x011B
EC_CMD_RWSIG_CHECK_STATUS = 0x011C
EC_CMD_GET_CROS_BOARD_INFO = 0x011F
EC_CMD_SET_CROS_BOARD_INFO = 0x0120
EC_CMD_GET_UPTIME_INFO = 0x0121
EC_CMD_ADC_READ = 0x0123
EC_CMD_ROLLBACK_INFO = 0x0124
EC_CMD_TYPEC_STATUS = 0x0133
# EC repo only (not in the kernel header): RGB keyboards.
EC_CMD_RGBKBD_SET_COLOR = 0x013A
EC_CMD_RGBKBD = 0x013B
EC_CMD_BATTERY_GET_STATIC = 0x0600
EC_CMD_BATTERY_GET_DYNAMIC = 0x0601


def command_name(code: int) -> str:
    """Human name for a host command code, e.g. 0x0002 -> 'GET_VERSION'."""
    name = COMMAND_NAMES.get(code)
    if name:
        return name
    if 0x3E00 <= code <= 0x3FFF:
        return f"BOARD_SPECIFIC+0x{code - 0x3E00:X}"
    if 0x0300 <= code <= 0x03FF:
        return f"CR51+0x{code - 0x0300:X}"
    return f"0x{code:04X}"


def parse_command(text: str) -> int:
    """Parse a command given as a name ('GET_VERSION', 'EC_CMD_GET_VERSION')
    or a number ('2', '0x02').  Raises ValueError."""
    t = text.strip()
    if not t:
        raise ValueError("empty command")
    up = t.upper()
    if up.startswith("EC_CMD_"):
        up = up[len("EC_CMD_"):]
    if up in COMMAND_CODES:
        return COMMAND_CODES[up]
    if up == "PORT80_LAST_BOOT":
        return 0x48
    value = int(t, 0)
    if not 0 <= value <= 0xFFFF:
        raise ValueError("command code must be 0..0xFFFF")
    return value


# ---------------------------------------------------------------------------
# Result codes (enum ec_status)
# ---------------------------------------------------------------------------
EC_RES_SUCCESS = 0
EC_RES_INVALID_COMMAND = 1
EC_RES_ERROR = 2
EC_RES_INVALID_PARAM = 3
EC_RES_ACCESS_DENIED = 4
EC_RES_INVALID_RESPONSE = 5
EC_RES_INVALID_VERSION = 6
EC_RES_INVALID_CHECKSUM = 7
EC_RES_IN_PROGRESS = 8
EC_RES_UNAVAILABLE = 9
EC_RES_TIMEOUT = 10
EC_RES_OVERFLOW = 11
EC_RES_INVALID_HEADER = 12
EC_RES_REQUEST_TRUNCATED = 13
EC_RES_RESPONSE_TOO_BIG = 14
EC_RES_BUS_ERROR = 15
EC_RES_BUSY = 16
EC_RES_INVALID_HEADER_VERSION = 17
EC_RES_INVALID_HEADER_CRC = 18
EC_RES_INVALID_DATA_CRC = 19
EC_RES_DUP_UNAVAILABLE = 20

RESULT_NAMES = {
    0: "SUCCESS",
    1: "INVALID_COMMAND",
    2: "ERROR",
    3: "INVALID_PARAM",
    4: "ACCESS_DENIED",
    5: "INVALID_RESPONSE",
    6: "INVALID_VERSION",
    7: "INVALID_CHECKSUM",
    8: "IN_PROGRESS",
    9: "UNAVAILABLE",
    10: "TIMEOUT",
    11: "OVERFLOW",
    12: "INVALID_HEADER",
    13: "REQUEST_TRUNCATED",
    14: "RESPONSE_TOO_BIG",
    15: "BUS_ERROR",
    16: "BUSY",
    17: "INVALID_HEADER_VERSION",
    18: "INVALID_HEADER_CRC",
    19: "INVALID_DATA_CRC",
    20: "DUP_UNAVAILABLE",
}

RESULT_HELP = {
    1: "the EC firmware does not implement this command",
    2: "generic failure reported by the EC",
    3: "the EC rejected one of the parameters",
    4: "the EC refused (often: system is locked / write protect is on)",
    6: "the EC does not support this version of the command",
    8: "accepted, still in progress",
    9: "no data available (yet)",
    10: "the EC timed out talking to a peripheral",
    11: "table or data overflow",
    14: "response larger than the host buffer",
    15: "bus error talking to a peripheral",
    16: "the EC is busy; retry",
}

# ---------------------------------------------------------------------------
# Feature bits (enum ec_feature_code), reported by EC_CMD_GET_FEATURES
# ---------------------------------------------------------------------------
FEATURE_NAMES = {
    0: ("LIMITED", "Limited image (another image may have more features)"),
    1: ("FLASH", "Flash probe/read/write/erase commands"),
    2: ("PWM_FAN", "Direct fan speed control"),
    3: ("PWM_KEYB", "Keyboard backlight control"),
    4: ("LIGHTBAR", "Google lightbar (Chromebook Pixel)"),
    5: ("LED", "LED control"),
    6: ("MOTION_SENSE", "Motion sensors / lid angle"),
    7: ("KEYB", "Keyboard is controlled by the EC"),
    8: ("PSTORE", "Persistent storage in EC flash"),
    9: ("PORT80", "BIOS POST code (port 80h) capture"),
    10: ("THERMAL", "Thermal management"),
    11: ("BKLIGHT_SWITCH", "Screen backlight on/off switch"),
    12: ("WIFI_SWITCH", "Wireless on/off switch"),
    13: ("HOST_EVENTS", "Host events (SCI/SMI/wake)"),
    14: ("GPIO", "GPIO commands"),
    15: ("I2C", "I2C passthrough"),
    16: ("CHARGER", "Charger control"),
    17: ("BATTERY", "Simple battery support"),
    18: ("SMART_BATTERY", "Smart Battery System protocol"),
    19: ("HANG_DETECT", "AP hang detection"),
    20: ("PMU", "Power information (pit only)"),
    21: ("SUB_MCU", "Downstream EC (e.g. PD MCU) present"),
    22: ("USB_PD", "USB Power Delivery"),
    23: ("USB_MUX", "USB mux control"),
    24: ("MOTION_SENSE_FIFO", "Motion sensor FIFO"),
    25: ("VSTORE", "Temporary secure vstore"),
    26: ("USBC_SS_MUX_VIRTUAL", "Virtual USB-C SS mux"),
    27: ("RTC", "Real-time clock"),
    28: ("FINGERPRINT", "Fingerprint sensor MCU"),
    29: ("TOUCHPAD", "Touchpad MCU"),
    30: ("RWSIG", "RW signature verification task"),
    31: ("DEVICE_EVENT", "Device events"),
    32: ("UNIFIED_WAKE_MASKS", "Unified wake masks (LPC/eSPI)"),
    33: ("HOST_EVENT64", "64-bit host events"),
    34: ("EXEC_IN_RAM", "Code runs from RAM"),
    35: ("CEC", "HDMI-CEC"),
    36: ("MOTION_SENSE_TIGHT_TIMESTAMPS", "Tight sensor timestamping"),
    37: ("REFINED_TABLET_MODE_HYSTERESIS", "Configurable tablet-mode lid angle"),
    39: ("SCP", "System Companion Processor"),
    40: ("ISH", "Integrated Sensor Hub"),
    41: ("TYPEC_CMD", "TCPMv2 TYPEC_* commands"),
    42: ("TYPEC_REQUIRE_AP_MODE_ENTRY", "AP directs alt-mode entry"),
    43: ("TYPEC_MUX_REQUIRE_AP_ACK", "Mux set needs AP ack"),
    44: ("S4_RESIDENCY", "S4 residency"),
    45: ("TYPEC_AP_MUX_SET", "AP directs mux sets"),
    46: ("TYPEC_AP_VDM_SEND", "AP composes VDMs"),
    47: ("SYSTEM_SAFE_MODE", "System safe mode panic recovery"),
    48: ("ASSERT_REBOOTS", "Reboot on assertion failure"),
    49: ("TOKENIZED_LOGGING", "Tokenized logging"),
    50: ("AMD_STB_DUMP", "AMD STB dump"),
    51: ("MEMORY_DUMP", "Memory dump commands"),
    52: ("TYPEC_DP2_1", "DisplayPort 2.1"),
    53: ("SCP_C1", "SCP core 1"),
    54: ("UCSI_PPM", "UCSI PPM"),
}

EC_FEATURE_FLASH = 1
EC_FEATURE_PWM_FAN = 2
EC_FEATURE_PWM_KEYB = 3
EC_FEATURE_LIGHTBAR = 4
EC_FEATURE_LED = 5
EC_FEATURE_MOTION_SENSE = 6
EC_FEATURE_PORT80 = 9
EC_FEATURE_THERMAL = 10
EC_FEATURE_HOST_EVENTS = 13
EC_FEATURE_GPIO = 14
EC_FEATURE_I2C = 15
EC_FEATURE_CHARGER = 16
EC_FEATURE_BATTERY = 17
EC_FEATURE_USB_PD = 22
EC_FEATURE_RTC = 27

# ---------------------------------------------------------------------------
# Host events (enum host_event_code).  Codes are 1-based; mask bit = code - 1.
# ---------------------------------------------------------------------------
HOST_EVENT_NAMES = {
    1: "LID_CLOSED",
    2: "LID_OPEN",
    3: "POWER_BUTTON",
    4: "AC_CONNECTED",
    5: "AC_DISCONNECTED",
    6: "BATTERY_LOW",
    7: "BATTERY_CRITICAL",
    8: "BATTERY",
    9: "THERMAL_THRESHOLD",
    10: "DEVICE",
    11: "THERMAL",
    12: "USB_CHARGER",
    13: "KEY_PRESSED",
    14: "INTERFACE_READY",
    15: "KEYBOARD_RECOVERY",
    16: "THERMAL_SHUTDOWN",
    17: "BATTERY_SHUTDOWN",
    18: "THROTTLE_START",
    19: "THROTTLE_STOP",
    20: "HANG_DETECT",
    21: "HANG_REBOOT",
    22: "PD_MCU",
    23: "BATTERY_STATUS",
    24: "PANIC",
    25: "KEYBOARD_FASTBOOT",
    26: "RTC",
    27: "MKBP",
    28: "USB_MUX",
    29: "MODE_CHANGE",
    30: "KEYBOARD_RECOVERY_HW_REINIT",
    31: "WOV",
    32: "INVALID",
}

# enum ec_host_event_action / ec_host_event_mask_type (EC_CMD_HOST_EVENT)
EC_HOST_EVENT_GET = 0
EC_HOST_EVENT_SET = 1
EC_HOST_EVENT_CLEAR = 2
HOST_EVENT_MASK_TYPES = [
    (0, "MAIN", "Raw event status (pending events)"),
    (1, "B", "Event copy B (used by firmware/OS)"),
    (2, "SCI_MASK", "Events that raise an ACPI SCI"),
    (3, "SMI_MASK", "Events that raise an SMI"),
    (4, "ALWAYS_REPORT_MASK", "Events always reported"),
    (5, "ACTIVE_WAKE_MASK", "Events that wake the AP from S0ix/S3/S5"),
    (6, "LAZY_WAKE_MASK_S0IX", "Wake events while in S0ix"),
    (7, "LAZY_WAKE_MASK_S3", "Wake events while in S3"),
    (8, "LAZY_WAKE_MASK_S5", "Wake events while in S5"),
]

# ---------------------------------------------------------------------------
# Memory map (EC_MEMMAP_*).  On x86 (LPC/eSPI) Chromebooks this 255-byte
# region is readable directly; elsewhere via EC_CMD_READ_MEMMAP.
# ---------------------------------------------------------------------------
EC_MEMMAP_SIZE = 255
EC_MEMMAP_TEXT_MAX = 8
EC_MEMMAP_TEMP_SENSOR = 0x00
EC_MEMMAP_FAN = 0x10
EC_MEMMAP_TEMP_SENSOR_B = 0x18
EC_MEMMAP_ID = 0x20
EC_MEMMAP_ID_VERSION = 0x22
EC_MEMMAP_THERMAL_VERSION = 0x23
EC_MEMMAP_BATTERY_VERSION = 0x24
EC_MEMMAP_SWITCHES_VERSION = 0x25
EC_MEMMAP_EVENTS_VERSION = 0x26
EC_MEMMAP_HOST_CMD_FLAGS = 0x27
EC_MEMMAP_SWITCHES = 0x30
EC_MEMMAP_HOST_EVENTS = 0x34
EC_MEMMAP_BATT_VOLT = 0x40
EC_MEMMAP_BATT_RATE = 0x44
EC_MEMMAP_BATT_CAP = 0x48
EC_MEMMAP_BATT_FLAG = 0x4C
EC_MEMMAP_BATT_COUNT = 0x4D
EC_MEMMAP_BATT_INDEX = 0x4E
EC_MEMMAP_BATT_DCAP = 0x50
EC_MEMMAP_BATT_DVLT = 0x54
EC_MEMMAP_BATT_LFCC = 0x58
EC_MEMMAP_BATT_CCNT = 0x5C
EC_MEMMAP_BATT_MFGR = 0x60
EC_MEMMAP_BATT_MODEL = 0x68
EC_MEMMAP_BATT_SERIAL = 0x70
EC_MEMMAP_BATT_TYPE = 0x78
EC_MEMMAP_ALS = 0x80
EC_MEMMAP_ACC_STATUS = 0x90
EC_MEMMAP_ACC_DATA = 0x92
EC_MEMMAP_GYRO_DATA = 0xA0

# Annotated regions, for the memory-map hex viewer.
MEMMAP_REGIONS = [
    (0x00, 0x10, "Temperature sensors 0-15 (K - 200)"),
    (0x10, 0x08, "Fan speeds 0-3 (u16 RPM)"),
    (0x18, 0x08, "Temperature sensors 16-23 (K - 200)"),
    (0x20, 0x02, "ID: 'E' 'C'"),
    (0x22, 0x01, "ID version"),
    (0x23, 0x01, "Thermal data version"),
    (0x24, 0x01, "Battery data version"),
    (0x25, 0x01, "Switches data version"),
    (0x26, 0x01, "Events data version"),
    (0x27, 0x01, "Host command interface flags"),
    (0x30, 0x01, "Switches"),
    (0x34, 0x08, "Host events (u64)"),
    (0x40, 0x04, "Battery voltage (mV)"),
    (0x44, 0x04, "Battery rate (mA)"),
    (0x48, 0x04, "Battery remaining capacity (mAh)"),
    (0x4C, 0x01, "Battery flags"),
    (0x4D, 0x01, "Battery count"),
    (0x4E, 0x01, "Battery index"),
    (0x50, 0x04, "Battery design capacity (mAh)"),
    (0x54, 0x04, "Battery design voltage (mV)"),
    (0x58, 0x04, "Battery last full charge capacity (mAh)"),
    (0x5C, 0x04, "Battery cycle count"),
    (0x60, 0x08, "Battery manufacturer"),
    (0x68, 0x08, "Battery model"),
    (0x70, 0x08, "Battery serial"),
    (0x78, 0x08, "Battery type"),
    (0x80, 0x04, "Ambient light sensors (2 x u16 lux)"),
    (0x90, 0x01, "Accelerometer status"),
    (0x92, 0x0E, "Accelerometer data"),
    (0xA0, 0x06, "Gyroscope data"),
]

EC_TEMP_SENSOR_ENTRIES = 16
EC_TEMP_SENSOR_B_ENTRIES = 8
EC_TEMP_SENSOR_NOT_PRESENT = 0xFF
EC_TEMP_SENSOR_ERROR = 0xFE
EC_TEMP_SENSOR_NOT_POWERED = 0xFD
EC_TEMP_SENSOR_NOT_CALIBRATED = 0xFC
EC_TEMP_SENSOR_OFFSET = 200

EC_FAN_SPEED_ENTRIES = 4
EC_FAN_SPEED_NOT_PRESENT = 0xFFFF
EC_FAN_SPEED_STALLED = 0xFFFE

EC_BATT_FLAG_AC_PRESENT = 0x01
EC_BATT_FLAG_BATT_PRESENT = 0x02
EC_BATT_FLAG_DISCHARGING = 0x04
EC_BATT_FLAG_CHARGING = 0x08
EC_BATT_FLAG_LEVEL_CRITICAL = 0x10
EC_BATT_FLAG_INVALID_DATA = 0x20
BATT_FLAG_NAMES = {
    0x01: "AC present",
    0x02: "Battery present",
    0x04: "Discharging",
    0x08: "Charging",
    0x10: "Level critical",
    0x20: "Invalid data",
}

SWITCH_NAMES = {
    0x01: "Lid open",
    0x02: "Power button pressed",
    0x04: "Write protect disabled",
    0x10: "Dedicated recovery switch",
}

HOST_CMD_FLAG_NAMES = {
    0x01: "LPC args supported",
    0x02: "LPC args protocol v2",
    0x04: "LPC args protocol v3 (packets)",
}

# ---------------------------------------------------------------------------
# Misc enums
# ---------------------------------------------------------------------------
IMAGE_NAMES = {0: "unknown", 1: "RO", 2: "RW", 3: "RW-B"}

TEMP_SENSOR_TYPES = {0: "CPU", 1: "Board", 2: "Case", 3: "Battery", 0xFF: "Ignored"}

# EC_TEMP_THRESH_*
TEMP_THRESHOLDS = ["warn", "high", "halt"]

# Charge control
CHARGE_CONTROL_MODES = {0: "NORMAL", 1: "IDLE", 2: "DISCHARGE"}
EC_CHARGE_CONTROL_CMD_SET = 0
EC_CHARGE_CONTROL_CMD_GET = 1
EC_CHARGE_CONTROL_FLAG_NO_IDLE = 0x01

# Charge state params (CS_PARAM_*)
CHARGE_STATE_PARAMS = [
    (0, "CHG_VOLTAGE", "Charger voltage limit", "mV"),
    (1, "CHG_CURRENT", "Charger current limit", "mA"),
    (2, "CHG_INPUT_CURRENT", "Charger input current limit", "mA"),
    (3, "CHG_STATUS", "Charger-specific status", ""),
    (4, "CHG_OPTION", "Charger-specific options", ""),
    (5, "LIMIT_POWER", "Power is limited (low battery + weak charger)", ""),
]

# LED control
LED_IDS = ["battery", "power", "adapter", "left", "right", "recovery_hw_reinit", "sysrq_debug"]
LED_COLORS = ["red", "green", "blue", "yellow", "white", "amber"]
EC_LED_FLAGS_QUERY = 0x01
EC_LED_FLAGS_AUTO = 0x02

# Lightbar (enum lightbar_command)
LIGHTBAR_CMD_OFF = 1
LIGHTBAR_CMD_ON = 2
LIGHTBAR_CMD_INIT = 3
LIGHTBAR_CMD_SET_BRIGHTNESS = 4
LIGHTBAR_CMD_SEQ = 5
LIGHTBAR_CMD_SET_RGB = 7
LIGHTBAR_CMD_GET_SEQ = 8
LIGHTBAR_CMD_DEMO = 9
LIGHTBAR_CMD_VERSION = 12
LIGHTBAR_CMD_GET_BRIGHTNESS = 13
LIGHTBAR_CMD_GET_RGB = 14
LIGHTBAR_CMD_GET_DEMO = 15
LIGHTBAR_CMD_SUSPEND = 20
LIGHTBAR_CMD_RESUME = 21
# EC repo: lightbar_msg_list.h
LIGHTBAR_SEQUENCES = ["ERROR", "S5", "S3", "S0", "S5S3", "S3S0", "S0S3", "S3S5",
                      "STOP", "RUN", "KONAMI", "TEST", "TAP", "PROGRAM"]

# RGB keyboard (EC repo: ec_commands.h; zone maps from platform2 rgbkbd/constants.cc)
# Key/LED ids are 1-based; ids the board does not map are ignored by the EC.
RGBKBD_MAX_KEY_COUNT = 128
RGBKBD_SUBCMD_CLEAR = 1
RGBKBD_SUBCMD_DEMO = 2
RGBKBD_SUBCMD_SET_SCALE = 3
RGBKBD_SUBCMD_GET_CONFIG = 4
RGBKBD_DEMOS = ["Off", "Flow", "Dot"]
RGBKBD_TYPE_UNKNOWN = 0
RGBKBD_TYPE_PER_KEY = 1
RGBKBD_TYPE_FOUR_ZONES_40_LEDS = 2
RGBKBD_TYPE_FOUR_ZONES_12_LEDS = 3
RGBKBD_TYPE_FOUR_ZONES_4_LEDS = 4
RGBKBD_TYPES = {
    RGBKBD_TYPE_UNKNOWN: "unknown",
    RGBKBD_TYPE_PER_KEY: "per-key",
    RGBKBD_TYPE_FOUR_ZONES_40_LEDS: "4 zones, 40 LEDs",
    RGBKBD_TYPE_FOUR_ZONES_12_LEDS: "4 zones, 12 LEDs",
    RGBKBD_TYPE_FOUR_ZONES_4_LEDS: "4 zones, 4 LEDs",
}
# Zones (left to right) as lists of key/LED ids, per keyboard type.  Per-key
# keyboards use the five column groups ChromeOS uses for its rainbow mode.
RGBKBD_ZONES = {
    RGBKBD_TYPE_PER_KEY: [
        [1, 2, 16, 17, 30, 31, 44, 46, 58, 60, 110, 111],
        [3, 4, 5, 18, 19, 20, 32, 33, 34, 47, 48, 49, 112, 113, 114],
        [6, 7, 8, 9, 21, 22, 23, 35, 36, 50, 61, 115, 116, 117, 118, 119],
        [10, 11, 12, 24, 25, 26, 37, 38, 39, 51, 52, 53, 120, 121, 122, 123],
        [13, 15, 27, 28, 29, 40, 41, 43, 54, 55, 57, 59, 62, 64, 79, 83, 84, 89],
    ],
    RGBKBD_TYPE_FOUR_ZONES_40_LEDS: [list(range(z * 10 + 1, z * 10 + 11)) for z in range(4)],
    RGBKBD_TYPE_FOUR_ZONES_12_LEDS: [list(range(z * 3 + 1, z * 3 + 4)) for z in range(4)],
    RGBKBD_TYPE_FOUR_ZONES_4_LEDS: [[1], [2], [3], [4]],
}
# ChromeOS rainbow preset colours (rgbkbd/constants.h).
RGBKBD_RAINBOW_4 = [(0xC5, 0x22, 0x1F), (0xEC, 0x6A, 0x08), (0x1B, 0xB3, 0x19),
                    (0x20, 0xB1, 0x89)]
RGBKBD_RAINBOW_5 = [(0xC5, 0x22, 0x1F), (0xEC, 0x6A, 0x08), (0x1B, 0xB3, 0x19),
                    (0x19, 0x37, 0xD2), (0x84, 0x20, 0xB4)]
# Key ids on per-key keyboards (Vell layout).
RGBKBD_KEY_NAMES = {
    1: "`~", 2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9",
    11: "0", 12: "-", 13: "=", 15: "Backspace", 16: "Tab", 17: "Q", 18: "W", 19: "E",
    20: "R", 21: "T", 22: "Y", 23: "U", 24: "I", 25: "O", 26: "P", 27: "[", 28: "]",
    29: "\\", 30: "Search/Launcher", 31: "A", 32: "S", 33: "D", 34: "F", 35: "G", 36: "H",
    37: "J", 38: "K", 39: "L", 40: ";", 41: "'", 43: "Enter", 44: "Left Shift", 46: "Z",
    47: "X", 48: "C", 49: "V", 50: "B", 51: "N", 52: "M", 53: ",", 54: ".", 55: "/",
    57: "Right Shift", 58: "Ctrl", 59: "Power", 60: "Left Alt", 61: "Space",
    62: "Right Alt", 64: "Right Ctrl", 79: "Left", 83: "Up", 84: "Down", 89: "Right",
    110: "Esc", 111: "T1 Back", 112: "T2 Refresh", 113: "T3 Full screen",
    114: "T4 Overview", 115: "T5 Snapshot", 116: "T6 Brightness down",
    117: "T7 Brightness up", 118: "T8 RGB backlight off", 119: "T9 Play/Pause",
    120: "T10 Mic mute",
}

# Motion sense
MOTIONSENSE_CMD_DUMP = 0
MOTIONSENSE_CMD_INFO = 1
MOTIONSENSE_CMD_EC_RATE = 2
MOTIONSENSE_CMD_SENSOR_ODR = 3
MOTIONSENSE_CMD_SENSOR_RANGE = 4
MOTIONSENSE_CMD_KB_WAKE_ANGLE = 5
MOTIONSENSE_CMD_DATA = 6
MOTIONSENSE_CMD_PERFORM_CALIB = 10
MOTIONSENSE_CMD_LID_ANGLE = 14
MOTIONSENSE_CMD_TABLET_MODE_LID_ANGLE = 17
EC_MOTION_SENSE_NO_VALUE = -1
LID_ANGLE_UNRELIABLE = 500
MOTIONSENSE_TYPES = ["accel", "gyro", "mag", "prox", "light", "activity", "baro", "sync"]
MOTIONSENSE_LOCATIONS = ["base", "lid", "camera"]
MOTIONSENSE_CHIPS = ["KXCJ9", "LSM6DS0", "BMI160", "SI1141", "SI1142", "SI1143", "KX022",
                     "L3GD20H", "BMA255", "BMP280", "OPT3001", "BH1730", "GPIO", "LIS2DH",
                     "LSM6DSM", "LIS2DE", "LIS2MDL", "LSM6DS3", "LSM6DSO", "LNG2DM"]

# USB charge port modes (EC repo: enum usb_charge_mode)
USB_CHARGE_MODES = ["disabled", "SDP2 (500 mA)", "CDP (1.5 A + data)", "DCP short (charge only)",
                    "enabled (board default)", "default"]

# Wireless switch flags
WIRELESS_NAMES = {0x01: "WLAN radio", 0x02: "Bluetooth radio", 0x04: "WWAN power",
                  0x08: "WLAN power"}

# Reboot (enum ec_reboot_cmd)
REBOOT_CMDS = [
    (0, "CANCEL", "Cancel a pending reboot", False),
    (1, "JUMP_RO", "Jump to the RO image without rebooting", True),
    (2, "JUMP_RW", "Jump to the active RW image without rebooting", True),
    (4, "COLD", "Cold-reboot the EC (on most Chromebooks this power-cycles the whole machine)", True),
    (5, "DISABLE_JUMP", "Disable image jumps until the next reboot", False),
    (6, "HIBERNATE", "Hibernate the EC (machine turns off; wake with power button / AC)", True),
    (7, "HIBERNATE_CLEAR_AP_OFF", "Hibernate and clear the AP_OFF flag", True),
    (8, "COLD_AP_OFF", "Cold-reboot the EC and do not boot the AP", True),
]
EC_REBOOT_FLAG_ON_AP_SHUTDOWN = 0x02
EC_REBOOT_FLAG_SWITCH_RW_SLOT = 0x04

# EC reset flags (EC repo: EC_RESET_FLAG_*), reported by GET_UPTIME_INFO
RESET_FLAG_NAMES = ["other", "reset-pin", "brownout", "power-on", "watchdog", "soft",
                    "hibernate", "rtc-alarm", "wake-pin", "low-battery", "sysjump", "hard",
                    "ap-off", "preserved", "usb-resume", "rdd", "rbox", "security",
                    "ap-watchdog", "stay-in-ro", "efs", "ap-idle", "initial-pwr"]

# Flash
FLASH_PROTECT_FLAGS = [
    (0x001, "RO_AT_BOOT", "RO protected when the EC boots"),
    (0x002, "RO_NOW", "RO protected now"),
    (0x004, "ALL_NOW", "Entire flash protected now (until reboot)"),
    (0x008, "GPIO_ASSERTED", "Hardware write-protect signal asserted"),
    (0x010, "ERROR_STUCK", "ERROR: a bank is stuck locked"),
    (0x020, "ERROR_INCONSISTENT", "ERROR: protection state inconsistent"),
    (0x040, "ALL_AT_BOOT", "Entire flash protected when the EC boots"),
    (0x080, "RW_AT_BOOT", "RW protected when the EC boots"),
    (0x100, "RW_NOW", "RW protected now"),
    (0x200, "ROLLBACK_AT_BOOT", "Rollback region protected at boot"),
    (0x400, "ROLLBACK_NOW", "Rollback region protected now"),
]
FLASH_REGIONS = [(0, "RO"), (1, "ACTIVE (RW)"), (2, "WP_RO"), (3, "UPDATE")]
EC_FLASH_INFO_ERASE_TO_0 = 0x01
EC_FLASH_INFO_SELECT_REQUIRED = 0x02

# Vboot hash
EC_VBOOT_HASH_GET = 0
EC_VBOOT_HASH_ABORT = 1
EC_VBOOT_HASH_START = 2
EC_VBOOT_HASH_RECALC = 3
EC_VBOOT_HASH_STATUS = {0: "none", 1: "done", 2: "busy"}
EC_VBOOT_HASH_OFFSET_RO = 0xFFFFFFFE
EC_VBOOT_HASH_OFFSET_ACTIVE = 0xFFFFFFFD
EC_VBOOT_HASH_OFFSET_UPDATE = 0xFFFFFFFC

# USB-PD
PD_ROLE_CTRL = ["no change", "toggle on (auto)", "toggle off", "force sink", "force source",
                "freeze"]
PD_MUX_CTRL = ["no change", "none", "USB", "DP", "dock (USB+DP)", "auto"]
PD_SWAP_CTRL = ["none", "data", "power", "vconn"]
PD_POWER_ROLES = ["disconnected", "source", "sink", "sink (not charging)"]
USB_CHG_TYPES = ["none", "PD", "Type-C", "proprietary", "BC1.2 DCP", "BC1.2 CDP", "BC1.2 SDP",
                 "other", "VBUS", "unknown", "dedicated"]
PD_MUX_FLAGS = {0x01: "USB", 0x02: "DP", 0x04: "polarity inverted", 0x08: "HPD IRQ",
                0x10: "HPD level", 0x20: "safe mode", 0x40: "TBT compat", 0x80: "USB4"}
PD_CC_STATES = ["none", "UFP none", "UFP audio accessory", "UFP debug accessory",
                "UFP attached", "DFP attached", "DFP debug accessory"]
TYPEC_POWER_ROLE = ["sink", "source"]
TYPEC_DATA_ROLE = ["UFP", "DFP", "disconnected"]
TYPEC_VCONN_ROLE = ["off", "source"]
TYPEC_POLARITY = ["CC1", "CC2", "CC1 (DTS)", "CC2 (DTS)"]
PD_CHARGE_OVERRIDE_OFF = -1
PD_CHARGE_OVERRIDE_DONT_CHARGE = -2

# I2C passthru
EC_I2C_FLAG_READ = 0x8000
EC_I2C_STATUS_NAK = 0x01
EC_I2C_STATUS_TIMEOUT = 0x02

# GPIO get subcommands
EC_GPIO_GET_BY_NAME = 0
EC_GPIO_GET_COUNT = 1
EC_GPIO_GET_INFO = 2

# Port 80 (EC repo: include/port80.h)
EC_PORT80_GET_INFO = 0
EC_PORT80_READ_BUFFER = 1
EC_PORT80_SIZE_MAX = 32
PORT_80_EVENT_RESUME = 0x1001
PORT_80_EVENT_RESET = 0x1002

# CBI (cros board info) tags; tags >= 6 come from the EC repo.
CBI_TAGS = [
    (0, "BOARD_VERSION", "int"),
    (1, "OEM_ID", "int"),
    (2, "SKU_ID", "int"),
    (3, "DRAM_PART_NUM", "str"),
    (4, "OEM_NAME", "str"),
    (5, "MODEL_ID", "int"),
    (6, "FW_CONFIG", "int"),
    (7, "PCB_SUPPLIER", "int"),
    (8, "SSFC", "int"),
    (9, "REWORK_ID", "int"),
]
CBI_GET_RELOAD = 0x01

# Panic data (EC repo: include/panic_defs.h)
PANIC_DATA_MAGIC = 0x21636E50  # "Pnc!"
PANIC_ARCH = {1: "Cortex-M", 2: "NDS32 N8", 3: "RISC-V RV32I"}
PANIC_FLAGS = {0x01: "frame valid", 0x02: "old console", 0x04: "old hostcmd",
               0x08: "old hostevent"}

# Device events
DEVICE_EVENTS = {0: "trackpad", 1: "DSP", 2: "WiFi", 3: "WLC"}

# Smart Battery System registers worth showing (SBS spec 1.1)
SB_WORD_REGS = [
    (0x08, "Temperature", "0.1 K"),
    (0x09, "Voltage", "mV"),
    (0x0A, "Current", "mA"),
    (0x0B, "AverageCurrent", "mA"),
    (0x0D, "RelativeStateOfCharge", "%"),
    (0x0E, "AbsoluteStateOfCharge", "%"),
    (0x0F, "RemainingCapacity", "mAh"),
    (0x10, "FullChargeCapacity", "mAh"),
    (0x11, "RunTimeToEmpty", "min"),
    (0x12, "AverageTimeToEmpty", "min"),
    (0x13, "AverageTimeToFull", "min"),
    (0x14, "ChargingCurrent", "mA"),
    (0x15, "ChargingVoltage", "mV"),
    (0x16, "BatteryStatus", "flags"),
    (0x17, "CycleCount", ""),
    (0x18, "DesignCapacity", "mAh"),
    (0x19, "DesignVoltage", "mV"),
    (0x1A, "SpecificationInfo", ""),
    (0x1B, "ManufactureDate", "date"),
    (0x1C, "SerialNumber", ""),
]
SB_BLOCK_REGS = [
    (0x20, "ManufacturerName"),
    (0x21, "DeviceName"),
    (0x22, "DeviceChemistry"),
    (0x23, "ManufacturerData"),
]


def flag_names(value: int, table: dict) -> str:
    """Render a bitmask using a {bit: name} table: 0x5 -> 'A, C'."""
    names = [name for bit, name in table.items() if value & bit]
    unknown = value & ~sum(table)
    if unknown:
        names.append(f"0x{unknown:X}")
    return ", ".join(names) if names else "none"


def host_event_names(mask: int) -> list:
    """List the names of the host events set in a 64-bit mask."""
    out = []
    for bit in range(64):
        if mask & (1 << bit):
            out.append(HOST_EVENT_NAMES.get(bit + 1, f"EVENT_{bit + 1}"))
    return out


def reset_flag_names(flags: int) -> list:
    return [RESET_FLAG_NAMES[i] if i < len(RESET_FLAG_NAMES) else f"bit{i}"
            for i in range(32) if flags & (1 << i)]


def kelvin_to_c(k: float) -> float:
    return k - 273.15
