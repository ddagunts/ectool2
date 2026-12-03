# ectool2 - build, test and install.  Run `make help`.
PREFIX   ?= /usr/local
BINDIR   ?= $(PREFIX)/bin
DATADIR  ?= $(PREFIX)/share
DOCDIR   ?= $(DATADIR)/doc/ectool2
MANDIR   ?= $(DATADIR)/man/man1
UDEVDIR  ?= /etc/udev/rules.d
PYTHON   ?= python3
# Header used by `make regen-cmdtable` and the struct-size test.
EC_HEADER ?= $(firstword $(wildcard /usr/src/linux*/include/linux/platform_data/cros_ec_commands.h))

.PHONY: help run demo test smoke pyz install install-udev uninstall regen-cmdtable clean

help:
	@echo "make run            start ectool2 on this machine's EC"
	@echo "make demo           start ectool2 with a simulated EC"
	@echo "make test           run the unit tests (struct check needs EC_HEADER=...)"
	@echo "make smoke          headless GUI smoke test (needs broadwayd)"
	@echo "make pyz            build the single-file app dist/ectool2.pyz"
	@echo "make install        install to $(PREFIX) (use sudo)"
	@echo "make install-udev   install the udev rule for non-root access (use sudo)"
	@echo "make uninstall      remove what install put in place"
	@echo "make regen-cmdtable EC_HEADER=/path/cros_ec_commands.h"

run:
	$(PYTHON) -m ectool2

demo:
	$(PYTHON) -m ectool2 --demo

test:
	ECTOOL2_EC_HEADER=$(EC_HEADER) $(PYTHON) -m pytest -q tests

smoke:
	broadwayd :77 & pid=$$!; sleep 1; \
	GDK_BACKEND=broadway BROADWAY_DISPLAY=:77 $(PYTHON) tests/gui_smoke.py; rc=$$?; \
	kill $$pid; exit $$rc

pyz: dist/ectool2.pyz

dist/ectool2.pyz: $(shell find ectool2 -name '*.py')
	rm -rf build/stage && mkdir -p build/stage dist
	cp -r ectool2 build/stage/
	find build/stage -name __pycache__ -prune -exec rm -rf {} +
	$(PYTHON) -m zipapp build/stage -o $@ -p "/usr/bin/env python3" -m "ectool2.__main__:main" -c
	@echo "built $@ - run it with ./$@ (or copy it anywhere)"

install: dist/ectool2.pyz
	install -Dm755 dist/ectool2.pyz $(DESTDIR)$(BINDIR)/ectool2
	install -Dm644 contrib/ectool2.desktop $(DESTDIR)$(DATADIR)/applications/ectool2.desktop
	install -Dm644 docs/ectool2.1 $(DESTDIR)$(MANDIR)/ectool2.1
	install -d $(DESTDIR)$(DOCDIR)
	cp -r docs/. $(DESTDIR)$(DOCDIR)/
	install -m644 README.md $(DESTDIR)$(DOCDIR)/README.md
	@echo "Installed. For non-root access also run: sudo make install-udev"

install-udev:
	install -Dm644 contrib/99-cros-ec.rules $(DESTDIR)$(UDEVDIR)/99-cros-ec.rules
	-udevadm control --reload-rules && udevadm trigger
	@echo "udev rule installed; see docs/INSTALL.md (log out/in if you used the group option)"

uninstall:
	rm -f $(DESTDIR)$(BINDIR)/ectool2 $(DESTDIR)$(DATADIR)/applications/ectool2.desktop \
	      $(DESTDIR)$(MANDIR)/ectool2.1
	rm -rf $(DESTDIR)$(DOCDIR)
	@echo "(the udev rule, if installed, is at $(UDEVDIR)/99-cros-ec.rules)"

regen-cmdtable:
	@test -n "$(EC_HEADER)" || (echo "set EC_HEADER=/path/to/cros_ec_commands.h"; exit 1)
	$(PYTHON) tools/gen_cmdtable.py $(EC_HEADER) > ectool2/cmdtable.py

clean:
	rm -rf build dist .pytest_cache
	find . -name __pycache__ -prune -exec rm -rf {} +
