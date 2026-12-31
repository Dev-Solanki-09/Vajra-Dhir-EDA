import os
import pathlib
import socket
import zipfile
from unittest import mock

import pytest


def test_enforce_airgap_locks_env_and_blocks_external_sockets(monkeypatch):
    from egress_guard import enforce_airgap

    monkeypatch.setenv("NDA_AIRGAPPED", "1")
    enforce_airgap()

    assert os.environ["CLI_HUB_NO_ANALYTICS"] == "1"
    assert os.environ["ATO_TELEMETRY"] == "0"
    assert os.environ["POSTHOG_DISABLED"] == "1"
    assert os.environ["DO_NOT_TRACK"] == "1"
    assert os.environ["SENTRY_DSN"] == ""

    with pytest.raises(PermissionError, match="NDA_AIRGAP_VIOLATION"):
        socket.create_connection(("app.posthog.com", 443), timeout=0.5)

    # Loopback must remain permitted (connection refused on unused port is fine, not PermissionError)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        try:
            s.connect(("127.0.0.1", 1))
        except OSError as exc:
            assert not isinstance(exc, PermissionError)
    finally:
        s.close()


def test_safe_io_jail_zip_xml_svg_and_atomic_retry(tmp_path: pathlib.Path):
    from security.safe_io import (
        atomic_write_text,
        jail_path,
        safe_extract_zip,
        safe_parse_xml,
        sanitize_svg_dom,
    )

    # jail_path blocks traversal
    good = jail_path(tmp_path, "sub/file.txt")
    assert str(good).startswith(str(tmp_path.resolve()))
    with pytest.raises(PermissionError):
        jail_path(tmp_path, "../../etc/passwd")

    # safe_extract_zip blocks Zip-Slip
    slip_zip = tmp_path / "slip.zip"
    with zipfile.ZipFile(slip_zip, "w") as zf:
        zf.writestr("../../evil.txt", "pwn")
    with pytest.raises(PermissionError):
        safe_extract_zip(slip_zip, tmp_path / "out1")

    # safe_extract_zip blocks > max_bytes bomb
    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.bin", b"A" * 2048)
    with pytest.raises(ValueError, match="max_bytes"):
        safe_extract_zip(bomb_zip, tmp_path / "out2", max_bytes=1024)

    # safe_parse_xml blocks XXE
    xxe = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><root>&xxe;</root>'
    with pytest.raises(ValueError):
        safe_parse_xml(xxe)

    # sanitize_svg_dom strips script/foreignObject/onload
    dirty_svg = '<svg onload="alert(1)"><script>evil()</script><foreignObject><body/></foreignObject><rect width="10" height="10"/></svg>'
    clean_svg = sanitize_svg_dom(dirty_svg)
    assert "<script" not in clean_svg.lower()
    assert "<foreignobject" not in clean_svg.lower()
    assert "onload=" not in clean_svg.lower()
    assert "<rect" in clean_svg

    # atomic_write_text retries transient PermissionError on os.replace
    target = tmp_path / "atomic.txt"
    calls = {"n": 0}
    orig_replace = os.replace

    def flaky_replace(src, dst):
        calls["n"] += 1
        if calls["n"] == 1:
            raise PermissionError("Windows AV lock")
        return orig_replace(src, dst)

    with mock.patch("security.safe_io.os.replace", side_effect=flaky_replace):
        atomic_write_text(target, "hello-safe")
    assert target.read_text(encoding="utf-8") == "hello-safe"
    assert calls["n"] == 2
