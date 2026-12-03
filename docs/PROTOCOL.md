# The EC host command protocol (as ectool2 uses it)

Reference for developers who want to understand or extend how ectool2 talks
to the EC. Authoritative sources:

* Kernel header: `include/linux/platform_data/cros_ec_commands.h`
* Kernel UAPI: `include/uapi/linux/cros_ec_chardev.h` (older:
  `drivers/platform/chrome/cros_ec_dev.h`)
* EC firmware: `include/ec_commands.h` in `chromiumos/platform/ec`

## Host commands

Every operation is a host command:

| Part | Size | Notes |
|---|---|---|
| command | 16 bit | e.g. `0x0002` GET_VERSION. Ranges: `0x0000-0x00FF` core, `0x0100-` PD/Type-C, `0x0400` fingerprint, `0x0600` battery, `0x3E00-0x3FFF` board-specific, `0x4000+` passthru to PD MCU (`EC_CMD_PASSTHRU_OFFSET`) |
| version | 0-31 | Selects the struct layout. Supported versions: GET_CMD_VERSIONS. |
| request | <= max_request | packed little-endian struct |
| response | <= max_response | packed little-endian struct |
| result | 16 bit | `EC_RES_*` (see [TROUBLESHOOTING.md](TROUBLESHOOTING.md#ec-result-codes)) |

Protocol v3 (all current ECs) frames these with an 8-byte header and a
checksum; the kernel does the framing, so user space only deals with
command/version/payload/result.

## The kernel interface

`/dev/cros_ec` (and `cros_pd`, `cros_fp`, ...) is provided by
`cros_ec_chardev`. Two ioctls:

```c
struct cros_ec_command {          /* followed by data[] */
    __u32 version;
    __u32 command;
    __u32 outsize;   /* request bytes in data[] */
    __u32 insize;    /* max response bytes we accept */
    __u32 result;    /* EC_RES_* (out) */
    __u8  data[];
};
#define CROS_EC_DEV_IOCXCMD   _IOWR(0xEC, 0, struct cros_ec_command)   /* 0xC014EC00 */

struct cros_ec_readmem {
    __u32 offset;
    __u32 bytes;
    __u8  buffer[EC_MEMMAP_SIZE];   /* 255 */
};
#define CROS_EC_DEV_IOCRDMEM  _IOWR(0xEC, 1, struct cros_ec_readmem)    /* 0xC108EC01 */
```

How `CrosEcDevice` uses them (`ectool2/transport.py`):

* Allocates `20 + max(outsize, insize)` bytes, packs the header as `<5I`,
  copies the request after it, `ioctl(fd, IOCXCMD, buf, True)`.
* Return value = number of response bytes. `result` field = EC
  result code. Non-zero result -> `EcResultError`.
* Kernel errors become `OSError`; `EPROTO` (EC answered with an error the
  kernel didn't pass through) maps to `EC_RES_ERROR`; others become
  `EcTransportError` with the errno.
* The kernel clamps `insize` to the EC's maximum response size.
  Requests larger than `max_request` fail with EMSGSIZE/EINVAL.
* `IOCRDMEM` fails with `ENOTTY` on ECs without a memory map (ARM, I2C/SPI
  attached). ectool2 then falls back to `EC_CMD_READ_MEMMAP` (0x07), and if
  that's unsupported too, memmap-based values are unavailable.

## Size limits

`EC_CMD_GET_PROTOCOL_INFO` returns `max_request_packet_size` and
`max_response_packet_size` *including* the 8-byte v3 header, so usable
payload = value - 8. Before it's known, or on protocol-v2 ECs, ectool2 uses
`0xFC` (252). Typical values: 0xF4-0x220 bytes. Large reads (flash, console,
CBI) are chunked accordingly.

## Version discovery

```
EC_CMD_GET_CMD_VERSIONS (0x08)
  v1 request:  <H  cmd (16-bit)
  v0 request:  <B  cmd (8-bit, legacy)
  response:    <I  version_mask   (bit n = version n supported)
```

An unknown command answers `INVALID_PARAM` (not INVALID_COMMAND), which
ectool2 treats as mask 0. INVALID_COMMAND / INVALID_VERSION on a real call
means unsupported (`EcResultError.unsupported`).

## Struct packing

Almost every struct in the header is `__ec_align*` / `__packed`, so it has
no padding: Python format `<...` with exact sizes. But structs marked
`__ec_todo_unpacked` keep natural C alignment, and padding appears. Two
real examples ectool2 hit (caught by `tests/test_struct_sizes.py`):

| Struct | Naive | Correct | Why |
|---|---|---|---|
| `ec_response_gpio_get_v1.get_info` | `<B32sI` (37 B) | `<B32s3xI` (40 B) | 3 padding bytes before the `uint32_t flags` |
| `ec_response_motion_sense` `info_3` | `<BBBIII` (15 B) | `<BBBxIII` (16 B), at offset 4 of the response union | padding before `uint32_t`, union alignment |

Other pitfalls:

* Unions: many motion-sense / lightbar / PD responses are unions; the
  sub-command decides the layout. Some have a leading byte or padding before
  the union.
* Signed fields: sustainer limits are `int8_t` (-1 = off); thresholds
  are `uint32_t` Kelvin; battery rate is signed in some structs.
* Strings: fixed-size, NUL-padded (`cstr()` decodes).
* Short responses: older firmware may return an older, shorter struct
  for the same version; `unpack()` zero-pads.
* "No value" sentinels: `EC_MOTION_SENSE_NO_VALUE = -1` for "read only";
  0xFFFF for "no limit" in EXTERNAL_POWER_LIMIT; `EC_LED_COLOR_COUNT` etc.

When adding a command, write the format next to the C struct in a comment and
add a `sizeof` case to `tests/test_struct_sizes.py`. See [TESTING.md](TESTING.md).

## Sub-command multiplexing

Some commands take a sub-command byte and behave like many commands:

| Command | Sub-commands used by ectool2 |
|---|---|
| `MOTION_SENSE_CMD` (0x2B) | DUMP, INFO, EC_RATE, SENSOR_ODR, SENSOR_RANGE, KB_WAKE_ANGLE, DATA, PERFORM_CALIB, LID_ANGLE, TABLET_MODE_LID_ANGLE |
| `LIGHTBAR_CMD` (0x28) | VERSION, GET/SET_BRIGHTNESS, SEQ/GET_SEQ, DEMO/GET_DEMO, GET/SET_RGB, ON/OFF/INIT |
| `CHARGE_STATE` (0xA0) | GET_STATE, GET_PARAM, SET_PARAM |
| `CHARGE_CONTROL` (0x96) | v2+: SET / GET (v1 has no GET) |
| `HOST_EVENT` (0xA4) | GET / SET / CLEAR x mask type (MAIN, B, SCI, SMI, ALWAYS_REPORT, ACTIVE_WAKE, LAZY_WAKE_S0IX/S3/S5) |
| `GPIO_GET` (0x93) v1 | GET_BY_NAME, GET_COUNT, GET_INFO |
| `PORT80_READ` (0x48) v1 | GET_INFO, READ_BUFFER |
| `FLASH_PROTECT` (0x15) v1 | mask/flags. Empty mask = read |
| `CONSOLE_READ` (0x98) v1 | READ_NEXT / READ_RECENT, after CONSOLE_SNAPSHOT |
| `THERMAL_AUTO_FAN_CTRL` (0x52) | v0 all fans, v1 one fan, v2 GET |

Read-only mode treats these per method (e.g. `kb_wake_angle()` vs
`kb_wake_angle(30)`), and the raw allow-list contains only commands that are
read-only for every sub-command.

## Memory map layout (x86)

| Offset | Size | Content |
|---|---|---|
| 0x00 | 16 | temperature sensors 0-15: value + 200 = K; 0xFF not present, 0xFE error, 0xFD not powered, 0xFC not calibrated |
| 0x10 | 8 | fans 0-3 rpm (`<H`); 0xFFFF none, 0xFFFE stalled |
| 0x18 | 8 | temperature sensors 16-23 (if THERMAL_VERSION >= 2) |
| 0x20 | 2 | `'E' 'C'` identifier |
| 0x22-0x27 | 6 | ID version, thermal/battery/switches/events versions, host command flags |
| 0x30 | 1 | switches (lid, power button, WP disabled, kbd recovery, dedicated recovery, fake dev) |
| 0x34 | 8 | host events (64-bit) |
| 0x40-0x7F | | battery: volt, rate, cap, flags, count, index, design cap, design volt, LFCC, cycle count, manufacturer[8], model[8], serial[8], type[8] |
| 0x80 | 4 | ambient light sensors |
| 0x90 | 2+ | accelerometer status + data |
| 0xA0 | | gyro data |

## Result codes

See [TROUBLESHOOTING.md, EC result codes](TROUBLESHOOTING.md#ec-result-codes)
and `RESULT_NAMES` / `RESULT_HELP` in `protocol.py`.

## Regenerating the command table

```bash
make regen-cmdtable EC_HEADER=/path/to/linux/include/linux/platform_data/cros_ec_commands.h
```

`tools/gen_cmdtable.py` extracts every `#define EC_CMD_X 0xNNNN`, skipping
ranges/markers (`*_BASE`, `*_LAST`, ACPI ones) and resolving duplicate codes
in favour of the current name.
