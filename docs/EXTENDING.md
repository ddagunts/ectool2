# Extending ectool2

Adding a feature takes four small pieces, each in its own layer:

1. API method in `ectool2/ec.py`: pack the request, unpack the response.
2. Simulator handler in `ectool2/mock.py`, so `--demo` and tests work.
3. Tests: a round trip in `tests/test_ec.py`, plus a struct-size case.
4. Panel in `ectool2/gui/panels/*.py`, or use the API from the
   Raw panel or a script.

The worked example below adds EC_CMD_GET_COMMS_STATUS (0x09): "is the EC
still processing a command?". It's a tiny real command, so the pattern stands
out.

From the kernel header:

```c
#define EC_CMD_GET_COMMS_STATUS 0x0009

enum ec_comms_status {
	EC_COMMS_STATUS_PROCESSING = BIT(0),	/* Processing cmd */
};

struct ec_response_get_comms_status {
	uint32_t flags;		/* Mask of enum ec_comms_status */
} __ec_align4;
```

## 1. Protocol constants

`ectool2/protocol.py`:

```python
EC_CMD_GET_COMMS_STATUS = 0x0009
COMMS_STATUS_FLAGS = {0: "PROCESSING"}
```

`cmdtable.py` already knows the name (it's generated from the header).

## 2. API method

`ectool2/ec.py`, in a fitting section of `ChromeEC`:

```python
    def comms_status(self) -> dict:
        """EC_CMD_GET_COMMS_STATUS -> ec_response_get_comms_status (<I)."""
        flags = unpack("<I", self.cmd(P.EC_CMD_GET_COMMS_STATUS, 0, b"", 4))[0]
        return {"flags": flags,
                "processing": bool(flags & 1),
                "names": P.flag_names(flags, P.COMMS_STATUS_FLAGS)}
```

Conventions:

* Format strings start with `<` (little-endian, no padding). Mirror the
  C struct field by field, and check for `__ec_todo_unpacked`, which
  means natural alignment (add `x` pad bytes). See
  [PROTOCOL.md, Struct packing](PROTOCOL.md#struct-packing).
* Use `unpack()` (zero-pads short responses), not `struct.unpack`.
* Pass an explicit `insize` (the response struct size) when known.
* Return plain dicts with unit-suffixed keys (`_mv`, `_ma`, `_mah`, `_ms`,
  `_s`), plus decoded names next to raw numbers.
* For multiple versions use `self.best_version(cmd, highest_known)` and
  branch on it.
* State-changing methods get `@writes`. For a combined get/set method,
  check `self.read_only` only when a new value is passed:

  ```python
      @writes
      def frobnicate(self, level: int) -> None:
          """EC_CMD_FROBNICATE: set frob level 0-3."""
          self.cmd(P.EC_CMD_FROBNICATE, 0, struct.pack("<B", level), 0)
  ```

  Then add the name to the `expected` set in
  `tests/test_ec.py::test_every_writes_method_is_marked`.
* Only add a command to `READ_ONLY_COMMANDS` if it's read-only for every
  version and sub-command. GET_COMMS_STATUS qualifies.

## 3. Simulator handler

`ectool2/mock.py`: declare the highest supported version in
`MockEC.VERSIONS`, and add a handler named `_cmd_<code as 4 hex digits>`:

```python
    VERSIONS = {..., 0x09: 0, ...}

    def _cmd_0009(self, v, d):
        return struct.pack("<I", 0)        # never busy
```

Handlers receive the version and request bytes, and return response bytes.
Raise `_Fail(P.EC_RES_...)` to return an error code; use `self._need_unlocked()`
for operations a production EC would refuse. A `struct.error` from a short
request becomes INVALID_PARAM automatically.

## 4. Tests

`tests/test_ec.py`:

```python
def test_comms_status(ec):
    st = ec.comms_status()
    assert st["processing"] is False and st["names"] == "none"
```

`tests/test_struct_sizes.py`: add to `CASES`, which compares
`struct.calcsize` with the C compiler's `sizeof`:

```python
    ("struct ec_response_get_comms_status", "<I"),
```

Run `make test EC_HEADER=...` (see [TESTING.md](TESTING.md)).

## 5. A panel

Panels live in `ectool2/gui/panels/<category>.py`. Minimal version:

```python
class CommsStatus(Panel):
    ID = "comms"                       # stable: stored in users' "hidden" lists
    TITLE = "Comms Status"
    CATEGORY = "System"                # must be one of CATEGORIES
    ICON = "network-transmit-receive-symbolic"   # any icon in the theme; falls back if missing
    SUMMARY = "Whether the EC is busy processing a host command."
    COMMANDS = (P.EC_CMD_GET_COMMS_STATUS,)      # used for support probing
    HELP = """<b>Comms Status</b>

EC_CMD_GET_COMMS_STATUS reports whether the EC is still working on a
command (relevant for slow commands on some buses)."""

    def build(self):
        sec = self.section("Status", "Refreshes automatically.")
        self.kv = sec.add_widget(W.KVGrid())

    def refresh(self):
        self.fetch({"st": self.ec.comms_status}, self.update)

    def update(self, r):
        st = r.value_or_error("st")
        if not isinstance(st, dict):           # an exception: show it in place
            self.kv.set("Processing", W.describe_error(st))
            return
        self.kv.set("Processing", "yes" if st["processing"] else "no")
        self.kv.set("Flags", f"0x{st['flags']:08X}")
```

Register it in `ectool2/gui/panels/__init__.py`: import it and put it in
`PANELS` where it should appear in its category.

Hiding, search, probing, the help button, Manage features, `--list-panels`
and `--probe` use the class attributes.

### Panel API cheat-sheet

| Attribute | Purpose |
|---|---|
| `ID` | Stable id (config, `--panel`, `--hide`). Never rename once released. |
| `TITLE`, `SUMMARY`, `CATEGORY`, `ICON` | Sidebar and header. |
| `HELP` | Pango markup for the (?) popover / F1. Escape `&` as `&amp;`, `<` as `&lt;`. |
| `COMMANDS` | Tuple of command codes. Supported if any is supported. Empty + `MEMMAP=False` -> probe returns None ("can't tell", always shown). |
| `MEMMAP` | Also supported when the memory map is present. |
| `DANGER` | Sidebar warning icon; hidden by "Hide risky features". Set it if the panel has any risky control. |
| `AUTO_REFRESH`, `REFRESH_EVERY` | Periodic refresh while visible; every n-th tick. |
| `probe(cls, ec)` | Override (classmethod) for custom support logic. Runs in the worker. |

| Method | Use |
|---|---|
| `build()` | Create widgets once. Use `self.section(title, description)` -> `Section` with `.add_widget(w)`. |
| `refresh()` | Read the EC. Never call the EC directly from GTK code; go through `fetch`/`call`/`action`. |
| `self.fetch({key: fn}, done)` | Run several reads in the worker; `done(results)` on the main thread. `results[key]`, `.ok(key)`, `.err(key)`, `.value_or_error(key)`. Skipped while a previous fetch is pending. |
| `self.call(fn, done, error=None)` | One worker call. |
| `self.action(fn, confirm="...", success="...", then=None)` | State change: optional confirmation dialog, status message, error bar, then automatic refresh. |
| `self.show_error(exc)` | Error bar (colour by kind). |
| `self.temp(kelvin)` | Format in the user's unit. |
| `on_shown()` / `on_hidden()` | Visibility hooks (default `on_shown` refreshes). |
| `self.ec`, `self.config`, `self.window`, `self.app` | Accessors. |

### Widgets (`ectool2/gui/widgets.py`, imported as `W`)

| Widget / helper | |
|---|---|
| `W.Section(title, description)` | Framed group (`.content`, `.add_widget`, `.set_status(text)`). |
| `W.KVGrid()` | Key/value rows: `.set(key, value, unit="", tooltip=None)`, `.clear()`. |
| `W.Table(columns, height=..., mono_cols=())` | Sortable list: `.set_rows(rows)`, `.selected_row()`, `.view`. |
| `W.Graph(unit=..., points=..., y_min=None, fmt=None)` | Live line chart: `.add(series, value)` per sample, then `.commit()` once per refresh. |
| `W.TextLog(height=...)` | Monospace text: `.set_text`, `.append`. |
| `W.BitField` | Checkbox grid for flag masks. |
| `W.button(text, cb, danger=False, suggested=False, icon=None, tooltip=None)`, `W.spin`, `W.combo`, `W.entry`, `W.label`, `W.hbox`, `W.vbox` | Builders. |
| `W.confirm`, `W.message`, `W.ask_text`, `W.save_file_dialog` | Dialogs. |
| `W.fmt_temp`, `W.fmt_duration`, `W.fmt_bytes`, `W.hexdump`, `W.describe_error` | Formatting. |

### UI guidelines

* Explain in the section description what a control does and how long
  it lasts.
* Every risky action passes `confirm="..."` with the concrete consequence and
  how to undo it, and its button uses `danger=True`.
* Show the EC's real state after a change (`action()` refreshes)
  instead of echoing the requested value.
* Degrade per field: one failing read shows its error in place; the rest
  of the panel still works.
* Graphs: one unit per graph; series names stay stable (colour is assigned
  by first appearance).
* Update [FEATURES.md](FEATURES.md), [ECTOOL_MAPPING.md](ECTOOL_MAPPING.md),
  the `HIDING_FEATURES.md` id table and `CHANGELOG.md`.

## Other extension points

* Board-specific commands (0x3E00-0x3FFF): put constants and methods in
  a clearly named section and guard them with `supports()`; numbers are
  reused across vendors, so also check the board name when possible.
* Another device type (e.g. `cros_fp`): device discovery is in
  `transport.find_devices()` / `DEVICE_DESCRIPTIONS`.
* A new transport (e.g. a network bridge to another machine): subclass
  `Transport`. See [API.md](API.md#custom-transport).
* Report sections: add `grab("key", self.method)` in `ChromeEC.report()`
  and document the key in [CLI.md](CLI.md#the---dump-report).
