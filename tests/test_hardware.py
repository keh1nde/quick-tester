"""Hardware tests: need the Pi 5 connected over serial and the debug probe."""
import pytest

from bench import PORT, run as run_bench
from decode.decode import decode
from run import ELF, KERNEL_DIR, build

pytestmark = pytest.mark.hardware


@pytest.fixture(scope="session")
def kernel():
    """Clean-build the kernel once for the whole session."""
    build()
    return ELF


def _bench(elf, record_property, crash_cmd=None):
    result = run_bench(elf, PORT, crash_cmd)
    log = result["log"].resolve()
    record_property("log", str(log))  # shows up as a <property> in the XML
    return result, log


def test_boots(kernel, record_property):
    result, log = _bench(kernel, record_property)
    assert result["outcome"] == "booted", (
        f"expected booted, got {result['outcome']}; see {log}"
    )


def test_data_abort_is_decoded(kernel, record_property):
    result, log = _bench(kernel, record_property, b"crash_data")
    assert result["outcome"] == "panic", (
        f"expected panic, got {result['outcome']}; see {log}"
    )

    report = decode(result["crash_data"], kernel, kernel_dir=KERNEL_DIR)
    assert report is not None, f"no [PANIC BEGIN]...[PANIC END] block; see {log}"

    ec = report.get("ec")
    assert ec == 0x25, (
        f"expected EC 0x25 (data abort), got "
        f"{'none (software panic)' if ec is None else hex(ec)}; see {log}"
    )

    func = report.get("elr_symbol", ("??", "??:0"))[0]
    assert "cmd_crash_data" in func, (
        f"expected ELR in cmd_crash_data, got {func}; see {log}"
    )