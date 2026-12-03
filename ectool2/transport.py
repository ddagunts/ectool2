"""Transports: how bytes get to the Embedded Controller.

The only real transport is :class:`CrosEcDevice`, which talks to the kernel's
``cros_ec_chardev`` driver through ``/dev/cros_ec`` (or ``/dev/cros_pd``,
``/dev/cros_fp``, ...).  The kernel takes care of the wire protocol (LPC,
eSPI, SPI, I2C, packet v2/v3, checksums); we only hand it a command number, a
version, the request payload and the size of the buffer for the response.

ioctl ABI (``include/linux/platform_data/cros_ec_chardev.h``)::

    struct cros_ec_command {          /* 20-byte header */
        uint32_t version;
        uint32_t command;
        uint32_t outsize;             /* request payload bytes          */
        uint32_t insize;              /* max response payload bytes     */
        uint32_t result;              /* EC result code (enum ec_status) */
        uint8_t  data[];              /* max(outsize, insize) bytes      */
    };
    struct cros_ec_readmem {
        uint32_t offset;
        uint32_t bytes;
        uint8_t  buffer[EC_MEMMAP_SIZE];   /* 255, padded to 264 total */
    };
    #define CROS_EC_DEV_IOCXCMD   _IOWR(0xEC, 0, struct cros_ec_command)
    #define CROS_EC_DEV_IOCRDMEM  _IOWR(0xEC, 1, struct cros_ec_readmem)

The XCMD ioctl returns the number of response bytes the EC actually sent and
puts the EC's result code in ``result``.  See docs/PROTOCOL.md.
"""

from __future__ import annotations

import collections
import errno
import fcntl
import glob
import os
import struct
import threading
import time
from dataclasses import dataclass, field

from . import protocol as P

# --- ioctl numbers ----------------------------------------------------------
_IOC_WRITE = 1
_IOC_READ = 2


def _iowr(ioc_type: int, nr: int, size: int) -> int:
    return ((_IOC_READ | _IOC_WRITE) << 30) | (size << 16) | (ioc_type << 8) | nr


CROS_EC_CMD_HEADER = struct.Struct("<5I")          # version, command, outsize, insize, result
CROS_EC_READMEM_SIZE = 8 + P.EC_MEMMAP_SIZE + 1      # 263 bytes rounded up to 4-byte alignment
CROS_EC_DEV_IOCXCMD = _iowr(0xEC, 0, CROS_EC_CMD_HEADER.size)       # 0xC014EC00
CROS_EC_DEV_IOCRDMEM = _iowr(0xEC, 1, CROS_EC_READMEM_SIZE)         # 0xC108EC01

# Largest payload the kernel accepts in one ioctl (EC_MAX_MSG_BYTES).
EC_MAX_MSG_BYTES = 64 * 1024


# --- errors -----------------------------------------------------------------
class EcError(Exception):
    """Base class for everything that can go wrong talking to the EC."""


class EcTransportError(EcError):
    """The kernel/ioctl failed (no EC answer at all)."""

    def __init__(self, message: str, err: int | None = None):
        super().__init__(message)
        self.errno = err


class EcResultError(EcError):
    """The EC answered, but with a non-success result code."""

    def __init__(self, command: int, version: int, result: int):
        self.command = command
        self.version = version
        self.result = result
        name = P.RESULT_NAMES.get(result, f"result {result}")
        hint = P.RESULT_HELP.get(result)
        msg = f"{P.command_name(command)} v{version}: EC returned {name}"
        if hint:
            msg += f" ({hint})"
        super().__init__(msg)

    @property
    def unsupported(self) -> bool:
        """True when the failure just means "this EC doesn't do that"."""
        return self.result in (P.EC_RES_INVALID_COMMAND, P.EC_RES_INVALID_VERSION)


class ReadOnlyError(EcError):
    """Raised when a state-changing command is attempted in read-only mode."""


def is_unsupported(exc: BaseException) -> bool:
    return isinstance(exc, EcResultError) and exc.unsupported


# --- transaction log ----------------------------------------------------------
@dataclass
class Transaction:
    """One host command round trip, kept for the Command Log panel."""
    when: float
    command: int
    version: int
    request: bytes
    response: bytes = b""
    result: int | None = None
    error: str | None = None
    elapsed_ms: float = 0.0
    kind: str = "cmd"          # "cmd" or "memmap"

    @property
    def ok(self) -> bool:
        return self.error is None and self.result in (None, 0)


@dataclass
class TransactionLog:
    maxlen: int = 2000
    entries: collections.deque = field(default_factory=collections.deque)
    serial: int = 0           # bumps on every append, so viewers can poll cheaply

    def __post_init__(self):
        self.entries = collections.deque(maxlen=self.maxlen)
        self._lock = threading.Lock()

    def add(self, t: Transaction) -> None:
        with self._lock:
            self.entries.append(t)
            self.serial += 1

    def snapshot(self) -> list:
        with self._lock:
            return list(self.entries)

    def clear(self) -> None:
        with self._lock:
            self.entries.clear()
            self.serial += 1


# --- transports ---------------------------------------------------------------
class Transport:
    """Abstract transport.  Subclasses implement :meth:`_xfer` and optionally
    :meth:`_readmem`."""

    name = "abstract"
    description = ""

    def __init__(self):
        self.log = TransactionLog()
        self._lock = threading.RLock()

    # Subclass API ------------------------------------------------------------
    def _xfer(self, command: int, version: int, data: bytes, insize: int) -> tuple:
        """Return (result_code, response_bytes)."""
        raise NotImplementedError

    def _readmem(self, offset: int, size: int) -> bytes:
        """Direct memory-map read; raise EcTransportError if unsupported."""
        raise EcTransportError("direct memory-map reads not supported", errno.ENOTTY)

    def close(self) -> None:
        pass

    # Public API ----------------------------------------------------------------
    def command(self, command: int, version: int = 0, data: bytes = b"",
                insize: int = 256) -> bytes:
        """Send a host command; return the response payload.

        Raises EcResultError if the EC answers with a failure code and
        EcTransportError if the kernel could not deliver the command.
        """
        data = bytes(data)
        t = Transaction(time.time(), command, version, data)
        start = time.perf_counter()
        try:
            with self._lock:
                result, resp = self._xfer(command, version, data, insize)
        except EcError as e:
            t.error = str(e)
            raise
        except OSError as e:
            t.error = os.strerror(e.errno) if e.errno else str(e)
            raise EcTransportError(f"{P.command_name(command)}: {t.error}", e.errno) from e
        finally:
            t.elapsed_ms = (time.perf_counter() - start) * 1000
            self.log.add(t)
        t.result = result
        t.response = resp
        if result != P.EC_RES_SUCCESS:
            raise EcResultError(command, version, result)
        return resp

    def readmem(self, offset: int, size: int) -> bytes:
        """Read the EC memory map (EC_MEMMAP_*).  Uses the direct ioctl when
        available, otherwise falls back to EC_CMD_READ_MEMMAP."""
        t = Transaction(time.time(), P.EC_CMD_READ_MEMMAP, 0,
                        struct.pack("<BB", offset, size), kind="memmap")
        start = time.perf_counter()
        try:
            with self._lock:
                data = self._readmem(offset, size)
            t.response = data
            t.result = 0
            return data
        except EcTransportError:
            t.error = "direct read unsupported; using EC_CMD_READ_MEMMAP"
        finally:
            t.elapsed_ms = (time.perf_counter() - start) * 1000
            self.log.add(t)
        return self.command(P.EC_CMD_READ_MEMMAP, 0, struct.pack("<BB", offset, size), size)


class CrosEcDevice(Transport):
    """Talk to the EC through the kernel character device (``/dev/cros_ec``)."""

    name = "cros_ec_dev"

    def __init__(self, path: str = "/dev/cros_ec"):
        super().__init__()
        self.path = path
        self.description = path
        self._direct_memmap = True
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
        except OSError as e:
            raise EcTransportError(_open_error_message(path, e), e.errno) from e

    def close(self) -> None:
        if getattr(self, "fd", None) is not None:
            os.close(self.fd)
            self.fd = None

    def _xfer(self, command, version, data, insize):
        insize = max(0, min(int(insize), EC_MAX_MSG_BYTES))
        outsize = len(data)
        buf = bytearray(CROS_EC_CMD_HEADER.size + max(outsize, insize))
        CROS_EC_CMD_HEADER.pack_into(buf, 0, version, command, outsize, insize, 0xFF)
        buf[CROS_EC_CMD_HEADER.size:CROS_EC_CMD_HEADER.size + outsize] = data
        try:
            received = fcntl.ioctl(self.fd, CROS_EC_DEV_IOCXCMD, buf, True)
        except OSError as e:
            # Some older kernels report EC failures as -EPROTO / -EINVAL
            # without filling in .result.
            if e.errno == errno.EPROTO:
                raise EcResultError(command, version, P.EC_RES_ERROR) from e
            raise
        result = CROS_EC_CMD_HEADER.unpack_from(buf, 0)[4]
        received = max(0, min(received, insize))
        return result, bytes(buf[CROS_EC_CMD_HEADER.size:CROS_EC_CMD_HEADER.size + received])

    def _readmem(self, offset, size):
        if not self._direct_memmap:
            raise EcTransportError("direct memory-map reads not supported", errno.ENOTTY)
        buf = bytearray(CROS_EC_READMEM_SIZE)
        struct.pack_into("<II", buf, 0, offset, size)
        try:
            n = fcntl.ioctl(self.fd, CROS_EC_DEV_IOCRDMEM, buf, True)
        except OSError as e:
            if e.errno in (errno.ENOTTY, errno.EINVAL, errno.EOPNOTSUPP):
                self._direct_memmap = False
                raise EcTransportError("direct memory-map reads not supported", e.errno) from e
            raise EcTransportError(f"memmap read failed: {os.strerror(e.errno)}", e.errno) from e
        if n <= 0:
            # cmd_readmem() returns 0 / negative for "nothing" - treat as zeros.
            return bytes(size)
        return bytes(buf[8:8 + size])


def _open_error_message(path: str, e: OSError) -> str:
    if e.errno == errno.ENOENT:
        return (f"{path} does not exist. Is this a Chromebook with the cros_ec driver loaded? "
                "Try: sudo modprobe cros_ec_lpcs (x86) and check `dmesg | grep -i cros`.")
    if e.errno in (errno.EACCES, errno.EPERM):
        return (f"Permission denied opening {path}. Install the udev rule from "
                "contrib/99-cros-ec.rules (recommended) or run as root. See docs/INSTALL.md.")
    return f"Cannot open {path}: {os.strerror(e.errno)}"


def find_devices() -> list:
    """List the cros_ec character devices present on this machine.

    Typical names: cros_ec (main EC), cros_pd (USB-PD MCU), cros_fp
    (fingerprint MCU), cros_ish (Intel sensor hub), cros_scp, cros_tp.
    """
    found = sorted(glob.glob("/dev/cros_*"))
    # Main EC first.
    found.sort(key=lambda p: (p != "/dev/cros_ec", p))
    return found


DEVICE_DESCRIPTIONS = {
    "cros_ec": "Main embedded controller",
    "cros_pd": "USB Power Delivery MCU",
    "cros_fp": "Fingerprint sensor MCU",
    "cros_ish": "Integrated Sensor Hub",
    "cros_scp": "System Companion Processor",
    "cros_tp": "Touchpad MCU",
}


def describe_device(path: str) -> str:
    base = os.path.basename(path)
    return DEVICE_DESCRIPTIONS.get(base, "ChromeOS EC-compatible device")
