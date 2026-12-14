# quick-tester

An automated hardware test bench for [kehinde-kernel](https://github.com/keh1nde/kehinde-kernel), a bare-metal AArch64 kernel, running on a Raspberry Pi 5.

One command builds the kernel, loads it into the Pi's RAM over SWD, watches the serial output, decides pass or fail, and decodes a crash down to the source line:

```
$ python run.py --crash crash_data
panic
log: logs/run-20261206-223653.log
---- crash report ----
kind:      exception, EC 0x25 (data abort)
ELR:       0x83d70  cmd_crash_data()  src/shell/shell.cpp:325
FAR:       0xa00000100000000  outside address space
signature: EC0x25@0x83d70
```

## How it works

```
Mac ── USB ── Debug Probe ── SWD ────> Pi 5   (load and start the kernel)
Mac <─ USB ── Debug Probe <── UART ─ Pi 5   (watch what it prints)
```

1. **Build:** a clean `TEST_MODE=1` build of the kernel.
2. **Load:** GDB writes the ELF into RAM through OpenOCD, starts it and detaches. No SD card swapping or power cycling between runs.
3. **Capture:** the serial output is read until a marker appears or time runs out, and saved under `logs/`.
4. **Decide:** `/$ ` means booted, `[PANIC END]` means panic, neither means hung.
5. **Decode:** the exception class comes from `ESR`, the source line from `ELR` with `addr2line`, and the memory region from `FAR`.

When a run hangs, `run.py` also pauses the CPU over SWD and reports the source line it was stopped on.

The signature (exception class and `ELR`) is the same each time the same build hits the same bug.

## Requirements

**Hardware**

- Raspberry Pi 5 with a microSD card
- Raspberry Pi Debug Probe (used for both SWD and serial)

**Tools:** `aarch64-elf-gcc`, `aarch64-elf-gdb`, `aarch64-elf-binutils` (for `addr2line`), `openocd` and `make`. Developed on macOS with OpenOCD 0.12.0 and GDB 17.2.

**Python:** 3.13, with the packages in `requirements.txt`.

## Setup

### 1. Wiring

| From | To |
|---|---|
| Debug Probe **D** port | Pi 5 3-pin debug connector, between the HDMI ports |
| Debug Probe **U** port, RX | Pi header pin 8 (GPIO 14, TX) |
| Debug Probe **U** port, TX | Pi header pin 10 (GPIO 15, RX) |
| Debug Probe **U** port, GND | Pi header pin 6 |

No power wire runs between the probe and the Pi.

### 2. SD card

The card holds a tiny "parking stub" that only waits, so the debugger can load the real kernel. Loading over a normally booted system was blocked by the firmware's memory protection.

Build it:

```bash
aarch64-elf-gcc -c hardware/stub/stub.S -o stub.o
aarch64-elf-ld -Ttext=0x80000 stub.o -o stub.elf
aarch64-elf-objcopy -O binary stub.elf kernel8.img
truncate -s 512 kernel8.img
```

Copy `kernel8.img` to the card's boot partition, next to the Raspberry Pi firmware files, and put these lines in `config.txt`:

```ini
kernel=kernel8.img
enable_jtag_gpio=1
enable_rp1_uart=1
pciex4_reset=0
```

### 3. Project

Run everything from the project root.

```bash
git clone -b warm-reload-timer-quiesce https://github.com/keh1nde/kehinde-kernel.git
```

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

Find your serial device with `ls /dev/cu.usb*`. The name depends on which USB port the probe is plugged into. If it differs from `PORT` in `bench.py`, change it there (the tests use that value) or pass `--port` to `run.py`.

## Usage

Power the Pi, then run the startup script and leave it running. It checks the tools, Python environment, kernel branch and serial port, then starts OpenOCD:

```bash
./start.sh
```

In a second terminal, with no other program reading the serial port:

```bash
python run.py
```

| Option | Effect |
|---|---|
| `--crash CMD` | Send a shell command after boot, such as `crash_data` or `crash_inst` |
| `--no-build` | Test the existing build |
| `--port DEVICE` | Serial device to read |

| Exit code | Meaning |
|---|---|
| 0 | Booted |
| 1 | Panic |
| 2 | Hung: no marker before the timeout |
| 3 | Build or bench error, so nothing was tested |

## Tests

Parsing and decoding tests, no hardware needed:

```bash
python -m pytest -m "not hardware"
```

Hardware tests (boot, and a decoded data abort), with a JUnit XML report:

```bash
python -m pytest -m hardware --junitxml=reports/results.xml
```

## Kernel support

The `warm-reload-timer-quiesce` branch adds what the bench needs:

- A fixed-format panic block, wrapped in `[PANIC BEGIN]` / `[PANIC END]` when built with `TEST_MODE=1`
- `crash_data` and `crash_inst` shell commands for testing the bench
- Debug symbols (`-g`)
- A reset of CPU state at entry, so a reload without a power cycle behaves

That last one took the most debugging. A reloaded kernel first hung on a timer interrupt left over from the previous run, then crashed on stale cache and TLB state.

## Layout

```
start.sh            check the bench and start OpenOCD
run.py              entry point
bench.py            load over SWD, capture serial output
decode/decode.py    parse and decode panic reports
tests/              pytest tests and a captured crash log
hardware/openocd/   OpenOCD configuration for the Pi 5
hardware/stub/      parking stub source
docs/               project proposal
```

## Limitations and future work

- A reload is not a cold boot. Power-cycle for a final check.
- FIQ, SError and lower-EL exceptions have no handlers, so they show up as `hung`.
- `crash_inst` has no source line: `ELR` holds the bad address that was jumped to.
- If a kernel without the warm reset is loaded, the Pi may need a power cycle.
- Not implemented: QEMU and TFTP load paths, Docker, shell tests (bats, shellcheck), a polling daemon, automatic power cycling and GitHub reporting.

## AI assistance

Claude (Anthropic) was used on this project. It wrote the kernel's warm-reset routine and panic reporting code, advised on the harness design and debugging, wrote `start.sh` and the hang location step, and drafted this README.
