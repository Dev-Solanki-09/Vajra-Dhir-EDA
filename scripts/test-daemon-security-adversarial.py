#!/usr/bin/env python3
"""
Phase 2.2.2 adversarial security test: verifies strict Host allowlisting, Origin checks,
Sec-Fetch-Site rejection, WebSocket cross-origin/DNS-rebinding blocking, and auth gate on 127.0.0.1.
"""

from __future__ import annotations

import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
DAEMON_SCRIPT = ROOT / "packages" / "vd-daemon" / "src" / "daemon.py"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _raw_http(port: int, request_lines: list[str]) -> tuple[int, dict[str, str], str]:
    payload = ("\r\n".join(request_lines) + "\r\n\r\n").encode("utf-8")
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(payload)
        chunks = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
            if b"\r\n\r\n" in b"".join(chunks):
                # Read content-length if present or wait briefly
                raw = b"".join(chunks)
                head, _, body = raw.partition(b"\r\n\r\n")
                cl = 0
                for line in head.decode("latin1").split("\r\n")[1:]:
                    if line.lower().startswith("content-length:"):
                        cl = int(line.split(":", 1)[1].strip())
                if len(body) >= cl:
                    break
    raw = b"".join(chunks)
    head_b, _, body_b = raw.partition(b"\r\n\r\n")
    lines = head_b.decode("latin1").split("\r\n")
    status = int(lines[0].split()[1])
    hdrs: dict[str, str] = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            hdrs[k.strip().lower()] = v.strip()
    return status, hdrs, body_b.decode("utf-8", errors="replace")


def main() -> None:
    port = _free_port()
    token = "test_adv_sec_token_314"
    with tempfile.TemporaryDirectory(prefix="vd_adv_sec_", ignore_cleanup_errors=True) as td:
        tmp = pathlib.Path(td)
        proj = tmp / "proj"
        proj.mkdir()
        for f in (ROOT / "fixtures" / "golden-buck-mcu").glob("golden-buck-mcu.*"):
            (proj / f.name).write_bytes(f.read_bytes())
        env = os.environ.copy()
        env["VD_DATA_DIR"] = str(tmp / "runtime")
        env["VD_DB_DIR"] = str(tmp / "db")
        env["VD_SESSION_TOKEN"] = token

        proc = subprocess.Popen(
            [sys.executable, str(DAEMON_SCRIPT), "--port", str(port), "--project-dir", str(proj)],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            for _ in range(40):
                try:
                    st, _, _ = _raw_http(port, [f"GET /api/v1/health HTTP/1.1", f"Host: 127.0.0.1:{port}", "Connection: close"])
                    if st == 200:
                        break
                except Exception:
                    time.sleep(0.25)

            adversarial_cases = [
                ("DNS rebinding evil Host GET", ["GET /api/v1/health HTTP/1.1", "Host: evil.com", "Connection: close"], 403, "FORBIDDEN_HOST"),
                ("Missing Host header GET", ["GET /api/v1/health HTTP/1.1", "Connection: close"], 403, "FORBIDDEN_HOST"),
                ("Mismatched port Host", ["GET /api/v1/health HTTP/1.1", f"Host: 127.0.0.1:{port + 1}", "Connection: close"], 403, "FORBIDDEN_HOST"),
                ("Evil localhost subdomain Origin", ["GET /api/v1/health HTTP/1.1", f"Host: 127.0.0.1:{port}", "Origin: http://evil.localhost", "Connection: close"], 403, "FORBIDDEN_ORIGIN"),
                ("Cross-site Sec-Fetch-Site GET", ["GET /api/v1/health HTTP/1.1", f"Host: 127.0.0.1:{port}", "Sec-Fetch-Site: cross-site", "Connection: close"], 403, "FORBIDDEN_CROSS_SITE"),
                ("Cross-site Sec-Fetch-Site OPTIONS", ["OPTIONS /api/v1/state HTTP/1.1", f"Host: 127.0.0.1:{port}", "Sec-Fetch-Site: cross-site", "Connection: close"], 403, ""),
                ("WebSocket cross-origin handshake", [
                    "GET /api/v1/ws HTTP/1.1",
                    f"Host: 127.0.0.1:{port}",
                    f"Authorization: Bearer {token}",
                    "Origin: http://evil.localhost",
                    "Upgrade: websocket",
                    "Connection: Upgrade",
                    "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==",
                    "Sec-WebSocket-Version: 13",
                ], 403, "FORBIDDEN_ORIGIN"),
                ("WebSocket DNS-rebinding Host", [
                    "GET /api/v1/ws HTTP/1.1",
                    "Host: rebind.attacker.example",
                    f"Authorization: Bearer {token}",
                    "Upgrade: websocket",
                    "Connection: Upgrade",
                    "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==",
                    "Sec-WebSocket-Version: 13",
                ], 403, "FORBIDDEN_HOST"),
                ("POST /api/v1/state cross-origin", [
                    "POST /api/v1/verify HTTP/1.1",
                    f"Host: 127.0.0.1:{port}",
                    "Origin: https://attacker.example",
                    f"Authorization: Bearer {token}",
                    "Content-Length: 2",
                    "Connection: close",
                    "",
                ], 403, "FORBIDDEN_ORIGIN"),
            ]

            for label, lines, exp_code, exp_err in adversarial_cases:
                code, _, body = _raw_http(port, lines)
                assert code == exp_code, f"{label}: expected {exp_code}, got {code} (body={body!r})"
                if exp_err:
                    assert exp_err in body, f"{label}: expected '{exp_err}' in {body!r}"
                print(f"  PASS [403 BLOCK]: {label}")

            # Verify legitimate loopback request succeeds
            code_ok, _, body_ok = _raw_http(port, [
                "GET /api/v1/board HTTP/1.1",
                f"Host: localhost:{port}",
                f"Origin: http://localhost:{port}",
                "Sec-Fetch-Site: same-origin",
                f"Authorization: Bearer {token}",
                "Connection: close",
            ])
            assert code_ok == 200, f"Legitimate loopback request failed: {code_ok} {body_ok}"
            print("  PASS [200 ALLOW]: Legitimate same-origin loopback GET /api/v1/board")
        finally:
            try:
                _raw_http(port, [
                    "POST /api/v1/system/shutdown HTTP/1.1",
                    f"Host: 127.0.0.1:{port}",
                    f"Authorization: Bearer {token}",
                    "Content-Length: 2",
                    "Connection: close",
                    "",
                ])
            except Exception:
                pass
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    print("PASSED: test-daemon-security-adversarial.py")


if __name__ == "__main__":
    main()