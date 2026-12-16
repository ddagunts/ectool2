"""Registry of all feature panels, in sidebar order.

To add a panel: write a Panel subclass (see docs/EXTENDING.md) and list it
here.  Its CATEGORY decides the sidebar group; categories appear in the
order of CATEGORIES.
"""

from .advanced import CommandLog, Commands, Ectool, Kernel, Memmap, Raw
from .firmware import Cbi, Console, Flash, Panic, Port80, Reboot
from .hw import Gpio, HostEvents, I2c, Rtc
from .lights import KbdLight, Leds, Lightbar, RgbKeyboard
from .power import Battery, Charging, PowerSwitches, UsbPd
from .sensors import Adc, Motion
from .system import Features, Identity, Overview, Uptime
from .thermal import Fans, Thermal

CATEGORIES = ["System", "Power", "Thermal", "Lighting", "Sensors", "Firmware", "Hardware",
              "Advanced"]

PANELS = [
    Overview, Identity, Uptime, Features,
    Battery, Charging, PowerSwitches, UsbPd,
    Thermal, Fans,
    KbdLight, RgbKeyboard, Leds, Lightbar,
    Motion, Adc,
    Console, Flash, Port80, Panic, Reboot, Cbi,
    Gpio, I2c, HostEvents, Rtc,
    Raw, Memmap, Commands, CommandLog, Ectool, Kernel,
]

PANELS_BY_ID = {p.ID: p for p in PANELS}

assert len(PANELS_BY_ID) == len(PANELS), "duplicate panel IDs"
assert all(p.CATEGORY in CATEGORIES for p in PANELS), "unknown panel category"
