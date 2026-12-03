"""ectool2: a graphical control panel for the ChromeOS Embedded Controller.

Package layout:
    protocol.py   constants and enums from the EC interface header
    cmdtable.py   generated command code -> name table
    transport.py  /dev/cros_ec ioctl transport, errors, transaction log
    ec.py         ChromeEC: one Python method per EC operation
    mock.py       simulated EC for --demo and the test-suite
    config.py     persistent preferences (hidden panels, refresh, ...)
    gui/          GTK 3 user interface (app.py, panel.py, panels/*)

See docs/ARCHITECTURE.md.
"""

__version__ = "1.0.0"
