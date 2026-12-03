# Testing

ectool2 has three kinds of automated tests, and all of them run without
Chromebook hardware.

| Suite | File | Needs | What it proves |
|---|---|---|---|
| Unit / API | `tests/test_ec.py` | pytest | API <-> simulated EC round trips, kernel ioctl packing (with a fake kernel), error mapping, read-only enforcement, config handling, parsers |
| Struct layout | `tests/test_struct_sizes.py` | pytest, a C compiler, `cros_ec_commands.h` | every Python `struct` format matches the C `sizeof` (109 structs + 14 union members) |
| GUI smoke | `tests/gui_smoke.py` | GTK, a display (or `broadwayd`) | every panel builds, refreshes against the simulator and draws without exceptions; optional PNG per panel |

## Running

```bash
make test                                         # unit + struct (if a header is found)
make test EC_HEADER=/path/to/cros_ec_commands.h   # point at a header explicitly
make smoke                                        # headless GUI test via broadwayd
```

Or directly:

```bash
python3 -m pytest -q tests
ECTOOL2_EC_HEADER=~/src/linux/include/linux/platform_data/cros_ec_commands.h \
    python3 -m pytest -q tests/test_struct_sizes.py
```

The struct test skips (not fails) when there's no compiler or header.
It looks in `$ECTOOL2_EC_HEADER`, then `/usr/src/linux*/include/linux/platform_data/`
and `/usr/include/linux/platform_data/`. Any recent kernel source tree has the
header (`include/linux/platform_data/cros_ec_commands.h`).

How it works: it writes a C file that includes the header (with shims for
the kernel types and `BIT()` macros), prints `sizeof` of each struct, compiles
it with `cc`, and compares with `struct.calcsize`. This is how the two
padding bugs described in [PROTOCOL.md](PROTOCOL.md#struct-packing) were found.

### Headless GUI

GTK needs a display. `broadwayd` (part of GTK 3) is a virtual one:

```bash
broadwayd :7 &
GDK_BACKEND=broadway BROADWAY_DISPLAY=:7 python3 tests/gui_smoke.py /tmp/shots
```

prints `ok  <panel>` per panel and `all panels OK`. With an output directory
it also saves `/tmp/shots/<id>.png`. Live view: `http://localhost:8087`
(port 8080 + display number).

### Screenshots for the docs

```bash
GDK_BACKEND=broadway BROADWAY_DISPLAY=:7 python3 tools/screenshots.py
```

regenerates `docs/images/*.png` from demo mode.

## Manual testing on hardware

The simulator can't capture every firmware quirk. On a real machine, at
minimum:

1. `ectool2 --probe` and `ectool2 --dump` (read-only) and sanity-check the values
   against `ectool` / ChromeOS / `upower -d`.
2. Open every visible panel with read-only mode on: no errors except
   "not supported" ones.
3. Low-risk writes with read-only off: keyboard backlight, LED set/auto,
   fan duty then *Automatic*, charge sustainer on/off.
4. Check the Command Log for unexpected errors.

Please report results (board name, `--dump` without serials) so the
compatibility notes can grow.

## Writing tests

* Use the `ec` fixture (`ChromeEC(MockEC())`) for API tests.
* New command -> add a `MockEC` handler and a round-trip test, and a
  `CASES` entry with its struct format.
* New `@writes` method -> add it to `test_every_writes_method_is_marked`.
* Test failure paths too: `MockEC(locked=True)` (default) refuses
  privileged writes; raise `_Fail(code)` in a handler to simulate others.
* GUI logic that's pure (parsers, decoders) can be unit-tested by importing
  the panel module (`pytest.importorskip("gi")`).

## Linting

The code is pyflakes-clean:

```bash
python3 -m pyflakes ectool2 tests tools
```
