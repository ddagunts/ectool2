# Architecture

ectool2 is about 8,000 lines of pure Python in four layers. Each layer only
talks to the one below it.

```
+------------------------------------------------------------------+
|  GUI  (ectool2/gui/)                                             |
|   app.py       window, sidebar, menus, dialogs, timers           |
|   panels/*.py  31 Panel subclasses (one page each)               |
|   panel.py     Panel base: header, help, error bar, fetch/action |
|   widgets.py   Section, KVGrid, Table, Graph, dialogs, formatters|
|   worker.py    background thread for all EC calls                |
+------------------------------------------------------------------+
|  API  (ectool2/ec.py)        ChromeEC: one method per operation, |
|                              version negotiation, read-only mode |
+------------------------------------------------------------------+
|  Transport  (ectool2/transport.py, ectool2/mock.py)              |
|   CrosEcDevice  ioctl on /dev/cros_ec                            |
|   MockEC        simulated EC for --demo and tests                |
|   TransactionLog                                                 |
+------------------------------------------------------------------+
|  Protocol data  (ectool2/protocol.py, ectool2/cmdtable.py)       |
|   constants, enums, names, struct notes; no logic                |
+------------------------------------------------------------------+
          |
          v  ioctl(CROS_EC_DEV_IOCXCMD / IOCRDMEM)
   Linux cros_ec_chardev -> cros_ec core -> LPC/eSPI/I2C/SPI -> EC
```

## Modules

| File | Role |
|---|---|
| `ectool2/__main__.py` | Command-line parsing; `--probe`, `--dump`, `--list-panels`; starts the GUI. |
| `ectool2/__init__.py` | Version. |
| `ectool2/protocol.py` | Everything from `cros_ec_commands.h` that the rest needs: command codes, result codes, feature bits, host events, memmap offsets, enums (images, LEDs, PD roles, reboot commands, CBI tags...), and name helpers. Pure data. |
| `ectool2/cmdtable.py` | Generated code<->name table of all ~180 host commands (`tools/gen_cmdtable.py`). |
| `ectool2/transport.py` | Error classes, transaction log, abstract `Transport`, the real `CrosEcDevice`, device discovery and friendly open errors. |
| `ectool2/mock.py` | `MockEC`: implements the EC side of the commands ectool2 uses, with a live simulated memory map (battery charging, fan following temperature, ...). |
| `ectool2/ec.py` | `ChromeEC`: request packing, response unpacking, version selection, read-only enforcement, `report()`. |
| `ectool2/config.py` | Settings (`Config`), defaults, essentials list. |
| `ectool2/gui/app.py` | `App`: main window, sidebar (filter/headers/search/context menu), connection page, menu, preferences, manage-features dialog, device chooser, report saving, shortcuts, auto-refresh timer. |
| `ectool2/gui/panel.py` | `Panel` base class. |
| `ectool2/gui/widgets.py` | Reusable widgets and formatters. |
| `ectool2/gui/worker.py` | `Worker`, `Results`, `gather`. |
| `ectool2/gui/panels/__init__.py` | `CATEGORIES`, `PANELS` (sidebar order), `PANELS_BY_ID`. |
| `ectool2/gui/panels/{system,power,thermal,lights,sensors,firmware,hw,advanced}.py` | The panels, grouped by category. |

## Data flow of a refresh

```
GLib timeout (refresh_ms)                                   main thread
  +- App._tick -> current_panel.auto_tick()
        +- Panel.refresh()
              +- self.fetch({"batt": ec.battery_memmap, "temps": ec.temperatures, ...}, done)
                    +- Worker.submit(gather(fns))  ------------->  worker thread
                                                                  each fn -> ChromeEC -> Transport
                                                                  -> ioctl -> kernel -> EC
                    <-------- GLib.idle_add(_deliver) -----------  Results(values, errors)
              done(results)  <- updates widgets               main thread
```

* One worker thread runs EC calls in order. The EC handles one command
  at a time anyway, and a single queue keeps ordering obvious.
* `gather()` runs several independent reads and keeps each outcome, so
  one unsupported command doesn't blank the whole panel.
* `Panel.fetch` sets `_pending`. If a refresh is still running when the
  next tick fires, the tick is skipped, so a slow bus never queues up work.
* `Worker.generation` is bumped on reconnect. Results from the old
  connection are dropped instead of being applied to new widgets.
* The `Transport` holds an `RLock` around each transfer, so API calls are
  also safe from other threads (e.g. scripts).

## Actions (writes)

```
button -> Panel.action(fn, confirm="...", success="...")
           +- confirm dialog (if confirm_dangerous)
           +- worker: fn()  -> ChromeEC.@writes method -> ReadOnlyError if read-only
                ok  -> status bar, then Panel.refresh_now()   (show the real new state)
                err -> Panel.show_error(exc) -> coloured InfoBar
```

The InfoBar colour encodes the kind of error: warning for read-only
refusals, info for "EC doesn't support this", error otherwise.

## Panel lifecycle

1. Probe (after connect, in the worker): `cls.probe(ec)` for every
   panel class returns True / False / None. The default implementation
   checks `COMMANDS` via `ec.supports()` (GET_CMD_VERSIONS, cached) and
   `MEMMAP` via the memmap identifier.
2. Sidebar filter: `App.is_visible(id)` = not hidden by the user, and
   not (`hide_unsupported` and probe == False). Search overrides both.
3. Build: on first selection, `Panel.__init__` builds the header and
   calls `build()`. The instance is cached in `App.panels`.
4. Shown: `on_shown()` -> `refresh_now()`.
5. Ticks: `auto_tick()` every interval while visible, if `AUTO_REFRESH`;
   `REFRESH_EVERY = n` refreshes every n-th tick.
6. Hidden: `on_hidden()` (e.g. Console stops following).

On reconnect all panel instances are discarded and rebuilt lazily.

## Version negotiation

Many commands have several versions with different structs. `ChromeEC`:

* `cmd_versions(code)`: bitmask from GET_CMD_VERSIONS (v1 with 16-bit code,
  fallback v0), cached per connection. INVALID_PARAM means "unknown command",
  so 0.
* `best_version(code, highest)`: highest supported version <= the newest
  ectool2 understands.
* Methods then pack/unpack the matching struct. `unpack()` zero-pads short
  responses because some firmware returns an older, shorter struct.

## Memory map

On LPC/eSPI ECs a 255-byte window is readable without a command
(`CROS_EC_DEV_IOCRDMEM`). `Transport.readmem` tries that first and falls
back to `EC_CMD_READ_MEMMAP` when the ioctl isn't supported (ENOTTY). ARM ECs
have neither, so panels prefer commands when available (e.g.
BATTERY_GET_DYNAMIC) and treat memmap fields as optional.

## Read-only mode

Two mechanisms, both in `ec.py`, so they protect the GUI, scripts and
`--dump` equally:

* `@writes` decorator on every state-changing method. A unit test
  (`test_every_writes_method_is_marked`) fails if the list of marked methods
  changes unexpectedly.
* `READ_ONLY_COMMANDS` allow-list for `raw()`.

Combined get/set methods check inline (only when a new value is given).

## The simulated EC

`MockEC` subclasses `Transport` and answers at the byte level: it
receives the same packed request the real EC would and returns a packed
response. So `--demo` and the tests exercise the real packing/unpacking code
in `ec.py`. It models:

* realistic identity (ITE chip, v2.0 versions), protocol v3
* memmap with temperatures that drift, a fan that follows the CPU
  temperature (or the manual RPM or duty), a battery that charges from 63 %
  and honours charge mode, sustainer and current limit, switches, host
  events, ALS
* per-command version masks (GET_CMD_VERSIONS)
* state for charge control, fans, thresholds, LEDs, PD ports (2 ports, one
  65 W PD charger), GPIOs, CBI, RTC, console, port 80, flash (512 KiB),
  host event masks, motion sensors
* `locked=True` (default) refuses GPIO set, battery cutoff, reboot and CBI
  writes with ACCESS_DENIED, like a production machine
* the lightbar is deliberately unsupported, to exercise the "unsupported"
  paths

## Design decisions

| Decision | Why |
|---|---|
| Pure Python, PyGObject/GTK 3 | Installed or one package away everywhere; no compiler; zipapp-able. |
| Kernel ioctl only (no direct LPC I/O) | Works on all buses, no root I/O-port access, safe concurrent use with the kernel driver. |
| Explicit `struct` formats instead of ctypes structs | Easy to compare with the C header; verified by `tests/test_struct_sizes.py`. |
| One method per EC operation returning dicts | Same API for GUI, CLI and scripts; easy to JSON-dump. |
| Panels are self-describing classes | Hiding, probing, search, help and docs all come from the same metadata. |
| Lazy panel construction | Fast startup; hidden panels cost nothing. |
| No flash writing | Risk/benefit; existing tools handle board quirks. |
| Fixed graph colour slots | A series keeps its colour when others appear/disappear; palette checked for colour-vision deficiencies, separate light and dark variants. |
