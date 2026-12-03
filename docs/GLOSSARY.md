# Glossary

| Term | Meaning |
|---|---|
| AP | Application processor: the main CPU running Linux or ChromeOS. |
| BC1.2 | USB Battery Charging spec: SDP (500 mA), CDP (charging and data, 1.5 A), DCP (dedicated charger). |
| Board | Chromebook design codename (e.g. `magolor`). One EC build per board. |
| CBI | CrOS Board Info: EEPROM with board version, OEM, SKU, FW_CONFIG. |
| CC | USB-C Configuration Channel pins: attach, orientation, PD messages. |
| CCD | Closed Case Debugging through the security chip (Cr50, Ti50). |
| Chrome EC | Google's open-source EC firmware (`chromiumos/platform/ec`), Zephyr-based on newer boards. |
| cros_ec | Linux driver family; `/dev/cros_ec` is its character device. |
| Cutoff, ship mode | Battery disconnected until AC is applied. |
| DFP, UFP | USB data roles: host side, device side. |
| DRP | Dual-role port; toggles between source and sink until attached. |
| EC | Embedded Controller: power, battery, thermal, keyboard, lid, LEDs, USB-C. Runs whenever power is present. |
| EFS | Early Firmware Selection: EC RW verification through the security chip. |
| eSPI, LPC | x86 buses between EC and chipset; provide the memory map. |
| FW_CONFIG | CBI bit field of fitted options (touchscreen, backlight, stylus, ...). |
| G3, S5, S3, S0, S0ix | Power states: mechanical off, soft off, suspend to RAM, on, modern standby. |
| Hibernate (EC) | Lowest EC power state; wake on power button or AC. |
| Host command | AP to EC request: 16-bit command, version, payload, response. |
| Host event | EC to AP notification bit (lid, AC, battery, ...). |
| Memory map | 255-byte EC data window readable without a command (x86). |
| MKBP | Matrix Keyboard Protocol: EC event FIFO (mostly ARM). |
| Mux | USB-C signal multiplexer for USB and DisplayPort. |
| ODR | Sensor output data rate (mHz in EC commands). |
| PD | USB Power Delivery. |
| PDO | Power Data Object: one supply offer (fixed, battery, variable, PPS). |
| Port 80 | x86 I/O port for firmware progress codes. |
| PPS | Programmable Power Supply: adjustable-voltage PD supply. |
| PROCHOT | CPU throttle signal, asserted by the EC at the high threshold. |
| RO, RW | Read-only (factory) and read-write (updatable) EC images. |
| SBS | Smart Battery System register set of fuel gauges. |
| SCI, SMI | ACPI System Control Interrupt (OS), System Management Interrupt (firmware). |
| Sink, source | PD power roles: receives power, supplies power. |
| Sustainer | EC feature holding the battery between two percentages on AC. |
| Sysjump | EC jump from RO to RW. |
| TCPC, TCPM | USB-C port controller chip, port manager. |
| Tablet mode | Lid past the tablet-mode angle; keyboard and touchpad disabled. |
| uaccess | udev tag granting the local seat user access to a device. |
| VBUS | USB power line. |
| VCONN | Power for active cables on the unused CC pin. |
| vboot | ChromeOS verified boot. |
| WP | Write protect: hardware signal (screw, jumper, battery sense, CCD) plus flash flags. |
