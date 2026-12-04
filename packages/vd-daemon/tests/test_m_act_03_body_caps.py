"""M-ACT-03 (M-CRIT-14) regression tests: bounded Content-Length (413 before allocation) & invalid Content-Length (400)."""

from __future__ import annotations

import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time

_TEST_TOKEN = "vd-m-act-03-token"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _raw_request(port: int, lines: list[str]) -> tuple[int, str]:
    payload = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(payload)
        chunks: list[bytes] = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
            raw = b"".join(chunks)
            if b"\r\n\r\n" in raw:
                head_b, _, body_b = raw.partition(b"\r\n\r\n")
                cl = 0
                for ln in head_b.decode("latin1").split("\r\n")[1:]:
                    if ln.lower().startswith("content-length:"):
                        cl = int(ln.split(":", 1)[1].strip())
                if len(body_b) >= cl:
                    break
        raw = b"".join(chunks)
    head = raw.partition(b"\r\n\r\n")[0].decode("latin1")
    status = int(head.split("\r\n")[0].split()[1])
    return status, raw.decode("utf-8", errors="replace")


def test_oversized_and_invalid_content_length_rejected_before_read() -> None:
    port = _free_port()
    with tempfile.TemporaryDirectory(prefix="vd_m_act_03_", ignore_cleanup_errors=True) as tmp_dir:
        env = dict(os.environ)
        env["VD_DB_DIR"] = str(pathlib.Path(tmp_dir) / "db")
        env["VD_SESSION_TOKEN"] = _TEST_TOKEN

        proc = subprocess.Popen(
            [sys.executable, "packages/vd-daemon/src/daemon.py", str(port)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            for _ in range(80):
                try:
                    st, _ = _raw_request(port, [
                        "GET /api/v1/health HTTP/1.1",
                        f"Host: 127.0.0.1:{port}",
                        "Connection: close",
                    ])
                    if st == 200:
                        break
                except Exception:
                    time.sleep(0.1)
            else:
                raise TimeoutError("vd-daemon failed to start")

            st_413, body_413 = _raw_request(port, [
                "POST /api/v1/patch HTTP/1.1",
                f"Host: 127.0.0.1:{port}",
                f"X-VD-Token: {_TEST_TOKEN}",
                "Content-Length: 52428800",
                "Connection: close",
            ])
            assert st_413 == 413
            assert "PAYLOAD_TOO_LARGE" in body_413

            st_put_413, _ = _raw_request(port, [
                "PUT /api/v1/settings HTTP/1.1",
                f"Host: 127.0.0.1:{port}",
                f"X-VD-Token: {_TEST_TOKEN}",
                "Content-Length: 52428800",
                "Connection: close",
            ])
            assert st_put_413 == 413

            st_bad, _ = _raw_request(port, [
                "POST /api/v1/patch HTTP/1.1",
                f"Host: 127.0.0.1:{port}",
                f"X-VD-Token: {_TEST_TOKEN}",
                "Content-Length: -5",
                "Connection: close",
            ])
            assert st_bad == 400
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
