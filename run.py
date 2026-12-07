#!/usr/bin/env python3
"""Build the kernel, reboot the Pi 5 and report how it went."""
import argparse
import subprocess
import sys
from pathlib import Path

from bench import PORT, run as run_bench
from decode.decode import decode, format_report

KERNEL_DIR = Path(__file__).resolve().parent / "kehinde-kernel"
ELF = KERNEL_DIR / "kernel8.elf"
EXIT_CODES = {"booted": 0, "panic": 1, "hung": 2}
ERROR_EXIT = 3


def build():
    make = ["make", "-C", str(KERNEL_DIR)]
    subprocess.run([*make, "clean"], check=True)
    subprocess.run([*make, "BOARD=PI5", "TEST_MODE=1"], check=True)


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--crash", metavar="CMD",
                    help="shell command to send once booted, e.g. panic")
    ap.add_argument("--no-build", action="store_true",
                    help="test the existing ELF without rebuilding")
    ap.add_argument("--port", default=PORT,
                    help=f"serial device (default: {PORT})")
    return ap.parse_args()


def main():
    args = parse_args()
    try:
        if not args.no_build:
            build()

        crash_cmd = args.crash.encode() if args.crash is not None else None
        result = run_bench(ELF, args.port, crash_cmd)

        print(result["outcome"])
        print(f"log: {result['log']}")

        if result["crash_data"] is not None:
            report = decode(result["crash_data"], ELF, kernel_dir=KERNEL_DIR)
            print("---- crash report ----")
            # No [PANIC BEGIN] block found: show the raw output instead.
            print(format_report(report) if report else result["crash_data"])

        return EXIT_CODES[result["outcome"]]

    except (subprocess.CalledProcessError, RuntimeError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return ERROR_EXIT


if __name__ == "__main__":
    sys.exit(main())