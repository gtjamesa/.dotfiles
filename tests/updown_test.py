"""Run with: uv run --with pytest pytest tests"""
import argparse
import socket
import subprocess
import sys
import time
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "shell/bin/updown"

sys.dont_write_bytecode = True  # keep __pycache__ out of shell/bin
loader = SourceFileLoader("updown", str(SCRIPT))
updown = module_from_spec(spec_from_loader("updown", loader))
sys.modules["updown"] = updown
loader.exec_module(updown)


def listen(port=0):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port))
    s.listen(64)
    return s


@pytest.mark.parametrize("spec, expected", [
    ("192.168.40.3", ("192.168.40.3", "192.168.40.3", None)),
    ("192.168.40.3:8006", ("192.168.40.3:8006", "192.168.40.3", 8006)),
    ("pve=192.168.40.3:8006", ("pve", "192.168.40.3", 8006)),
    ("::1", ("::1", "::1", None)),
    ("[::1]", ("[::1]", "::1", None)),
    ("[::1]:22", ("[::1]:22", "::1", 22)),
])
def test_parse_target(spec, expected):
    t = updown.parse_target(spec)
    assert (t.name, t.host, t.port) == expected


@pytest.mark.parametrize("spec", ["", ":80", "host:", "host:0", "host:65536", "host:http", "=host", "pve="])
def test_parse_target_rejects(spec):
    with pytest.raises(argparse.ArgumentTypeError):
        updown.parse_target(spec)


@pytest.mark.parametrize("seconds, expected", [
    (0.9, "0s"), (59, "59s"), (321, "5m 21s"), (7500, "2h 5m"), (100000, "1d 3h"),
])
def test_fmt_duration(seconds, expected):
    assert updown.fmt_duration(seconds) == expected


def feed(results, max_fails=2):
    """Apply one check per second, from t=100; returns the target and each update's result."""
    t = updown.Target("x", "x")
    return t, [t.update(ok, "", 100 + i, max_fails) for i, ok in enumerate(results)]


def test_single_failure_is_not_an_outage():
    t, changes = feed([True, False, True, False, True])
    assert changes == [0, None, None, None, None]
    assert t.online and not t.cycled


def test_outage_is_backdated_to_first_failure():
    t, changes = feed([True, True, True, False, False, False, True])
    assert changes == [0, None, None, None, 3, None, 3]
    assert t.outages == [3]
    assert t.cycled


def test_starting_offline_counts_as_seen_offline():
    t, changes = feed([False, False, True])
    assert changes == [None, 0, 2]
    assert t.cycled


def test_check_tcp_open_then_refused():
    s = listen()
    t = updown.Target("x", "127.0.0.1", s.getsockname()[1])
    assert updown.check(t, 1)[0]
    s.close()
    assert updown.check(t, 1) == (False, "refused")


def test_check_icmp_localhost():
    ok, latency = updown.check(updown.Target("x", "127.0.0.1"), 1)
    assert ok and latency.endswith("ms")


def test_check_dns_failure():
    assert updown.check(updown.Target("x", "nope.invalid"), 1) == (False, "dns")


def test_wait_exits_after_offline_then_online():
    s = listen()
    port = s.getsockname()[1]
    p = subprocess.Popen([SCRIPT, "--wait", "--interval", "0.1", f"svc=127.0.0.1:{port}"],
                         stdout=subprocess.PIPE, text=True)
    try:
        assert " svc  online" in p.stdout.readline()
        time.sleep(0.5)
        assert p.poll() is None  # already online is not enough
        s.close()
        assert "▼ svc  offline  refused · was up" in p.stdout.readline()
        s = listen(port)
        assert "▲ svc  online" in p.stdout.readline()
        assert p.wait(5) == 0
    finally:
        p.kill()
        s.close()
