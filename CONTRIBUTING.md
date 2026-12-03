# Contributing

Useful contributions:

1. Hardware reports: board name, what works, errors. Attach `--dump` output
   and the Command Log export.
2. Struct fixes. Wrong values usually mean a layout or version difference.
   Include the firmware version.
3. New EC features. See [docs/EXTENDING.md](docs/EXTENDING.md).
4. Docs: corrections, board-specific notes.

## Rules

- Python and PyGObject (GTK 3) only. No new runtime dependencies; the
  single-file `.pyz` must keep working.
- Layers: GUI, `ChromeEC`, `Transport`. Panels do not pack structs or call
  the transport. GTK code does not block on the EC.
- State-changing API methods carry `@writes`. Risky UI actions have a
  `confirm=` text stating the effect and the undo; the panel sets
  `DANGER = True`. No flash write or erase.
- Structs: little-endian `<` formats, a comment naming the C struct, an entry
  in `tests/test_struct_sizes.py`.
- Every new command gets a `MockEC` handler.
- Docs (`docs/FEATURES.md` and others) change in the same commit.

## Checks

```bash
make test EC_HEADER=/path/to/cros_ec_commands.h
make smoke                                        # "all panels OK"
python3 -m pyflakes ectool2 tests tools
python3 -m ectool2 --demo
```

## Style

- PEP 8, lines up to about 100 columns, `from __future__ import annotations`.
- Docstrings name the EC command and response struct.
- Dict keys carry units (`_mv`, `_ma`, `_ms`, ...).
- User-facing text: terse, facts only, no emoji or symbol glyphs, no
  em or en dashes, ranges as `75-80 %`, missing values as `n/a`. Terms:
  [docs/GLOSSARY.md](docs/GLOSSARY.md).

## License

Contributions are released under the BSD 3-Clause license in
[LICENSE](LICENSE).
