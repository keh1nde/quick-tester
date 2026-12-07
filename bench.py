#!/usr/bin/env python3
"""Reboot a Raspberry Pi 5 over SWD/GDB and classify the boot via UART.

Outcomes:
    booted - shell prompt seen
    panic  - panic handler finished printing
    hung   - neither marker seen before the deadline

Author: Kehinde Adeoso
"""
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import serial

PORT = "/dev/cu.usbmodem1102"   # find with: ls /dev/cu.usb*
BAUD = 115200
ELF = "kernel8.elf"

BOOT_MARKER = b"/$ "
PANIC_MARKER = b"[PANIC END]"
BOOT_TIMEOUT = 20.0     # seconds to wait for the kernel after GDB detaches
COMMAND_TIMEOUT = 10.0  # seconds to wait after sending a crash-test command
LOG_DIR = Path("logs")

GDB_CMD = [
    "aarch64-elf-gdb", "-batch", ELF,
    "-ex", "target extended-remote :3333",
    "-ex", "load",
    "-ex", "set $pc = 0x80000",
    "-ex", "monitor resume",
    "-ex", "detach",
]


def wait_for(port, markers, timeout):
    """Read until one of `markers` appears or `timeout` elapses.

    Returns (marker_or_None, bytes_received).
    """
    buf = bytearray()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        chunk = port.read(port.in_waiting or 1)  # blocks at most port.timeout
        if chunk:
            buf += chunk
            for m in markers:
                if m in buf:
                    return m, bytes(buf)
    return None, bytes(buf)


def classify(marker):
    if marker == PANIC_MARKER:
        return "panic"
    if marker == BOOT_MARKER:
        return "booted"
    return "hung"


def reset_pi():
    """Load the ELF and restart the core through OpenOCD/GDB."""
    try:
        result = subprocess.run(GDB_CMD, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"GDB timed out after {e.timeout}s; is OpenOCD running?") from e
    if result.returncode != 0:
        raise RuntimeError(f"GDB failed (exit {result.returncode}):\n{result.stderr}")
    return result


def run(port_name=PORT, crash_cmd=None):
    """Reboot the Pi and report the outcome.

    If `crash_cmd` is given (e.g. b"panic"), it is sent once the shell is up
    and the response is classified the same way.

    Returns {"outcome": str, "crash_data": str | None, "log": Path}.
    """
    log = bytearray()
    outcome, crash_data = "hung", None

    with serial.Serial(port_name, BAUD, timeout=0.1) as port:
        # Drop stale output so an old "/$ " can't count as a new boot.
        port.reset_input_buffer()

        reset_pi()

        markers = (BOOT_MARKER, PANIC_MARKER)
        marker, data = wait_for(port, markers, BOOT_TIMEOUT)
        log += data
        outcome = classify(marker)

        if outcome == "booted" and crash_cmd is not None:
            port.write(crash_cmd.rstrip(b"\r\n") + b"\r")
            port.flush()
            marker, data = wait_for(port, markers, COMMAND_TIMEOUT)
            log += data
            outcome = classify(marker)

        if outcome == "panic":
            crash_data = data.decode("utf-8", errors="replace")

    LOG_DIR.mkdir(exist_ok=True)
    log_path = LOG_DIR / f"run-{datetime.now():%Y%m%d-%H%M%S}.log"
    log_path.write_bytes(bytes(log))

    return {"outcome": outcome, "crash_data": crash_data, "log": log_path}


if __name__ == "__main__":
    cmd = sys.argv[1].encode() if len(sys.argv) > 1 else None
    res = run(crash_cmd=cmd)
    print(res["outcome"])
    if res["crash_data"] is not None:
        print("---- crash data ----")
        print(res["crash_data"])
    print(f"log: {res['log']}", file=sys.stderr)
    sys.exit({"booted": 0, "panic": 1, "hung": 2}[res["outcome"]])