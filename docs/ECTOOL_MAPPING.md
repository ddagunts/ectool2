# ectool equivalents

Sub-command sets differ between ectool versions (ChromiumOS, Framework
`fw-ectool`, DHowett's `ectool`); check `ectool help`. Commands not listed:
Raw Host Command or ectool Passthrough.

| ectool | ectool2 | Notes |
|---|---|---|
| `version` | Version & Identity | |
| `chipinfo` | Version & Identity > Chip | |
| `boardversion` | Version & Identity > Board version | |
| `hello` | Version & Identity > Hello test | |
| `protoinfo` | Version & Identity > Protocol | |
| `inventory`, `getfeatures` | EC Feature Flags | |
| `cmdversions CMD` | Raw > Supported versions?; Supported Commands | |
| `uptimeinfo` | Uptime & Resets | |
| `battery` | Battery | |
| `chargestate show` | Charging > Charger state | |
| `chargestate param N [V]` | Charging > Charger parameters | |
| `chargecontrol normal\|idle\|discharge` | Charging > Charge mode | |
| `chargecontrol normal LOWER UPPER` | Charging > Charge limit | |
| `chargecurrentlimit MA` | Charging > Current limits | |
| `extpwrlimit` | Charging > External power limit | |
| `batterycutoff [at-shutdown]` | Charging > Battery cutoff | |
| `sbreadword`, `sbreadblock` | Battery > Smart Battery registers | |
| `powerinfo` | Power & Switches > Power info | |
| `switches` | Power & Switches > Switches | |
| `wireless FLAGS [MASK ...]` | Power & Switches > Wireless radios | checkboxes |
| `backlight 0\|1` | Power & Switches > Backlight | |
| `forcelidopen 0\|1` | Power & Switches > Force lid open | |
| power button config | Power & Switches > Power button | |
| `usbchargemode PORT MODE` | Power & Switches > USB-A charge port mode | |
| `hibdelay [SEC]` | Power & Switches > Hibernation | |
| `usbpd PORT ...` | USB-C / Power Delivery > Controls | |
| `usbpdpower` | USB-C / Power Delivery > Ports | |
| `typecstatus PORT` | USB-C / Power Delivery > Selected port | PDOs decoded |
| `usbpdmuxinfo` | USB-C / Power Delivery > Mux column | |
| `pdchipinfo PORT` | USB-C / Power Delivery > TCPC chip | |
| `chargeoverride PORT\|off\|dontcharge` | USB-C / Power Delivery > Charge port | |
| `temps all` | Temperatures | |
| `tempsinfo all` | Temperatures > Name, Type | |
| `thermalget`, `thermalset` | Temperatures > threshold editor | display unit |
| `pwmgetfanrpm [all]` | Fans > Status | |
| `pwmsetfanrpm [IDX] RPM` | Fans > Set RPM | |
| `pwmsetfanduty [IDX] PCT` | Fans > Set duty | |
| `autofanctrl [IDX]` | Fans > Automatic | |
| `pwmgetnumfans` | Fans > Status | one row per fan |
| `pwmgetkblight`, `pwmsetkblight PCT` | Keyboard Backlight | |
| `pwmgetduty`, `pwmsetduty` | Keyboard Backlight > PWM channels | |
| `led NAME query\|auto\|off\|COLOR\|COLOR=N...` | LEDs | |
| `rgbkbd KEY RGB [RGB...]` | RGB Keyboard > Single key / LED, Lighting zones | colour picker instead of 0xRRGGBB |
| `rgbkbd clear RGB` | RGB Keyboard > Whole keyboard | |
| `rgbkbd demo N` | RGB Keyboard > Demo | |
| `rgbkbd scale KEY RGB` | RGB Keyboard > Single key / LED > Scale | |
| `rgbkbd getconfig` | RGB Keyboard > Keyboard > Type | |
| `lightbar ...` | Lightbar | |
| `motionsense`, `motionsense info N` | Motion Sensors > Sensors | |
| `motionsense lid_angle` | Motion Sensors > Lid angle; Overview | |
| `motionsense kb_wake [ANGLE]` | Motion Sensors > Keyboard wake angle | |
| `motionsense tablet_mode_angle [A H]` | Motion Sensors > Tablet-mode angle | |
| `motionsense odr\|range N [V]` | Motion Sensors (read); Raw (set) | |
| `motionsense calibrate N` | Motion Sensors | |
| `adcread CH` | ADC Channels | all channels |
| `console` | EC Console Log | |
| `flashinfo`, `flashspiinfo` | Flash > Geometry | |
| `flashprotect [enable\|disable\|now ...]` | Flash > Write protection | writable flags only |
| `flashread OFF SIZE FILE` | Flash > Dump flash to file | |
| `flashwrite`, `flasherase` | not implemented; ectool Passthrough or `flashrom -p ec` | |
| `echash [ro\|rw\|update]` | Flash > Image hash | |
| `rwsigstatus` | Version & Identity > RW signature status | |
| `rollbackinfo` | Version & Identity > Rollback | |
| `port80read` | POST Codes | |
| `panicinfo` | Panic / Crash Info | |
| `reboot_ec [RO\|RW\|cold\|hibernate\|disable-jump\|cold-ap-off] [at-shutdown\|switch-slot]` | Reboot & Hibernate | |
| `cbi get TAG`, `cbi set TAG VAL SIZE` | Board Info (CBI) | |
| `gpioget [NAME]` | GPIOs | |
| `gpioset NAME 0\|1` | GPIOs > Set high, Set low | |
| `i2cxfer PORT ADDR NREAD [BYTES...]` | I2C Passthrough > Transfer | |
| `i2cread`, `i2cwrite` | I2C Passthrough > Transfer | |
| `i2cprotect PORT [status]` | I2C Passthrough > Is port protected? | |
| `eventget`, `eventgetb`, `eventclear`, `eventclearb` | Host Events | |
| `eventgetscimask`, `eventsetscimask`, `...smimask`, `...wakemask` | Host Events > Edit | |
| `hostevent get\|set\|clear` | Host Events | newer ectool |
| `rtcget`, `rtcset`, `rtcgetalarm`, `rtcsetalarm` | Real-Time Clock | |
| `kbinfo`, `kbpress`, `keyscan`, `kbfactorytest` | Raw | keyboard id in Version & Identity |
| `pdlog`, `infopddev`, `typecdiscovery` | Raw, ectool Passthrough | |
| `fp...` | Switch device to `/dev/cros_fp`; Raw, ectool Passthrough | |
| `cec...` | Raw, ectool Passthrough | |
| `--name=cros_pd` | `-d /dev/cros_pd`, Switch device | |
| `--interface=lpc\|dev\|i2c` | n/a; kernel driver (`dev`) only | |

## Differences

| Topic | ectool | ectool2 |
|---|---|---|
| Access | Kernel device, or direct LPC I/O (`--interface=lpc`, root) | Kernel device only |
| Command versions | Fixed per sub-command | Highest supported version negotiated (e.g. CHARGE_CONTROL v3, USB_PD_CONTROL v2, FLASH_INFO v2) |
| Units | Raw values, Kelvin | C, F or K; %, mAh, W; enum names |
| Read-only mode | none | yes |
