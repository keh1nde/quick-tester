#!/usr/bin/env python3
"""Decode kehinde-kernel panic reports from UART logs.

Usage: python3 decode.py <logfile> [kernel8.elf]
"""
import subprocess
import sys
from pathlib import Path

BEGIN = "[PANIC BEGIN]"
END = "[PANIC END]"

VA_LIMIT = 1 << 39
HEAP_START = 0x1_0000_0000
HEAP_END = 0x1_0010_0000

EC_NAMES = {
    0x00: "unknown reason",
    0x01: "trapped WFI/WFE",
    0x07: "SIMD/FP access",
    0x0E: "illegal execution state",
    0x15: "SVC (AArch64)",
    0x18: "trapped MSR/MRS",
    0x20: "instruction abort (lower EL)",
    0x21: "instruction abort",
    0x22: "PC alignment fault",
    0x24: "data abort (lower EL)",
    0x25: "data abort",
    0x26: "SP alignment fault",
    0x2F: "SError",
    0x3C: "BRK",
}


def parse_panic(text):
    """Return the key=value lines of the last panic block, or None if there isn't one."""
    if isinstance(text, (bytes, bytearray)):
        text = text.decode("utf-8", errors="replace")
    end = text.rfind(END)
    if end == -1:
        return None
    begin = text.rfind(BEGIN, 0, end)
    if begin == -1:
        return None

    fields = {}
    for line in text[begin + len(BEGIN):end].splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip():
            fields[key.strip()] = value.strip()
    return fields


def exception_class(esr):
    """Return (EC, name) from an ESR_EL1 value."""
    ec = (esr >> 26) & 0x3F
    return ec, EC_NAMES.get(ec, "unknown")


def symbolize(addr, elf, kernel_dir=None):
    """Return (function, 'file:line') for addr; unknown parts come back as '??'."""
    elf = Path(elf)
    root = Path(kernel_dir or elf.resolve().parent).resolve()

    out = subprocess.run(
        ["aarch64-elf-addr2line", "-f", "-C", "-e", str(elf), f"{addr:#x}"],
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()

    func = out[0].strip() if out else "??"
    loc = out[1].strip() if len(out) > 1 else "??:0"
    loc = loc.split(" (discriminator")[0]

    path, _, line = loc.rpartition(":")
    if path and path != "??" and Path(path).is_absolute():
        try:
            path = str(Path(path).resolve().relative_to(root))
        except ValueError:
            pass  # outside the kernel folder (e.g. a toolchain header): keep it absolute
        loc = f"{path}:{line}"
    return func, loc


def classify_far(far):
    if far >= VA_LIMIT:
        return "outside address space"
    if HEAP_START <= far < HEAP_END:
        return "heap"
    return "other"


def _addr(fields, key):
    """Parse a hex field ('0x81234' or '81234'); None if missing or unparseable."""
    value = fields.get(key)
    if value is None:
        return None
    try:
        return int(value, 16)
    except ValueError:
        return None


def signature(fields):
    """Return a stable bug ID: EC + ELR for exceptions, CALLER for software panics."""
    esr, elr = _addr(fields, "ESR"), _addr(fields, "ELR")
    if esr is not None:
        ec, _ = exception_class(esr)
        where = f"{elr:#x}" if elr is not None else "??"
        return f"EC{ec:#04x}@{where}"
    caller = _addr(fields, "CALLER")
    if caller is not None:
        return f"SW@{caller:#x}"
    return f"SW@{fields.get('CALLER', '??')}"


def decode(text, elf, kernel_dir=None):
    """Return a report dict for the last panic in text, or None if there's no panic."""
    fields = parse_panic(text)
    if fields is None:
        return None

    report = {"fields": fields, "signature": signature(fields)}

    esr = _addr(fields, "ESR")
    if esr is not None:
        report["kind"] = "exception"
        report["ec"], report["ec_name"] = exception_class(esr)
    else:
        report["kind"] = "software"

    far = _addr(fields, "FAR")
    if far is not None:
        report["far"] = far
        report["far_region"] = classify_far(far)

    for key in ("ELR", "CALLER"):
        addr = _addr(fields, key)
        if addr is not None:
            report[key.lower()] = addr
            report[f"{key.lower()}_symbol"] = symbolize(addr, elf, kernel_dir)

    return report


def format_report(r):
    lines = []
    if r["kind"] == "exception":
        lines.append(f"kind:      exception, EC {r['ec']:#04x} ({r['ec_name']})")
    else:
        lines.append("kind:      software panic")
    for key in ("elr", "caller"):
        if key in r:
            func, loc = r[f"{key}_symbol"]
            lines.append(f"{key.upper() + ':':<10} {r[key]:#x}  {func}  {loc}")
    if "far" in r:
        lines.append(f"FAR:       {r['far']:#x}  {r['far_region']}")
    lines.append(f"signature: {r['signature']}")
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    text = Path(sys.argv[1]).read_text(errors="replace")
    elf = sys.argv[2] if len(sys.argv) > 2 else "kernel8.elf"
    report = decode(text, elf)
    if report is None:
        sys.exit("no panic block found")
    print(format_report(report))