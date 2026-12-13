#!/usr/bin/env bash
# Get the test bench ready: check everything it needs, then run OpenOCD.
# Leave this terminal open and use run.py from a second one.
#
# Usage: ./start.sh
#
# @author Claude Sonnet 5.5
# @co-author Kehinde Adeoso
set -euo pipefail

cd "$(dirname "$0")"

fail() { echo "error: $*" >&2; exit 1; }

# 1. Command-line tools
for tool in aarch64-elf-gcc aarch64-elf-gdb aarch64-elf-addr2line openocd make; do
    command -v "$tool" >/dev/null || fail "$tool is not installed"
done

# 2. Python environment (created only if missing or incomplete)
[[ -x .venv/bin/python ]] || python3 -m venv .venv
.venv/bin/python -c 'import serial, pytest' 2>/dev/null ||
    .venv/bin/python -m pip install -q -r requirements.txt

# 3. Kernel: present, and on a branch that has the bench support
[[ -f kehinde-kernel/src/warm_reset.S ]] ||
    fail "kehinde-kernel/ is missing or on the wrong branch (need warm-reload-timer-quiesce)"
if [[ -n "$(git -C kehinde-kernel status --porcelain --untracked-files=no)" ]]; then
    echo "warning: the kernel has uncommitted changes (a planted bug left in?)"
fi

# 4. Debug Probe serial port, as set in bench.py
port="$(.venv/bin/python -B -c 'import bench; print(bench.PORT)')"
[[ -e "$port" ]] || fail "$port not found. Plug in the probe, check 'ls /dev/cu.usb*' and set PORT in bench.py"

# 5. OpenOCD
if lsof -nP -iTCP:3333 -sTCP:LISTEN >/dev/null 2>&1; then
    echo "OpenOCD is already running. Ready: .venv/bin/python run.py"
    exit 0
fi

echo "Checks passed. Make sure the Pi is powered."
echo "Once OpenOCD is listening on port 3333, run in another terminal: .venv/bin/python run.py"
exec openocd -f hardware/openocd/pi5.cfg
