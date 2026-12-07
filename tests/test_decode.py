"""Decoder tests: no Pi, ELF or toolchain needed."""
from pathlib import Path

import pytest

import decode.decode as decode_mod
from decode.decode import (
    classify_far,
    decode,
    exception_class,
    parse_panic,
    signature,
)

CRASH_LOG = Path(__file__).parent / "fixtures" / "crash_log.log"


@pytest.fixture
def crash_text():
    return CRASH_LOG.read_text(errors="replace")


@pytest.fixture
def no_addr2line(monkeypatch):
    """Stub out symbolize so decode() runs without an ELF or addr2line."""
    monkeypatch.setattr(decode_mod, "symbolize", lambda *a, **k: ("??", "??:0"))


def test_fixture_is_exception(crash_text):
    fields = parse_panic(crash_text)
    assert fields is not None, f"no panic block in {CRASH_LOG}"
    assert fields["kind"] == "exception"
    assert int(fields["FAR"], 16) == 0x0A00000100000000


def test_prompt_only_is_none():
    assert parse_panic("/$ ") is None


def test_begin_without_end_is_none():
    text = "[PANIC BEGIN]\nESR=0x96000044\nFAR=0x0\nELR=0x80000\n"
    assert parse_panic(text) is None


@pytest.mark.parametrize("esr, ec", [
    (0x96000044, 0x25),  # data abort
    (0x86000004, 0x21),  # instruction abort
], ids=["data-abort", "instr-abort"])
def test_exception_class(esr, ec):
    assert exception_class(esr)[0] == ec


@pytest.mark.parametrize("far, region", [
    (1 << 39, "outside address space"),
    (0x100000000, "heap"),
    (0x80000, "other"),
], ids=["outside", "heap", "other"])

def test_classify_far(far, region):
    assert classify_far(far) == region


def test_signature(crash_text):
    assert signature(parse_panic(crash_text)) == "EC0x25@0x83d70"