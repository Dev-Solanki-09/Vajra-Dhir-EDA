import os
import pathlib
import socket
import struct
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
ws_framing = __import__("ws_framing")


def _build_masked_frame(opcode: int, payload: bytes, *, fin: bool = True) -> bytes:
    mask_key = os.urandom(4)
    first = (0x80 if fin else 0x00) | (opcode & 0x0F)
    n = len(payload)
    if n < 126:
        hdr = bytes([first, 0x80 | n])
    else:
        hdr = bytes([first, 0x80 | 126]) + struct.pack("!H", n)
    masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    return hdr + mask_key + masked


def test_ws_fragmented_message_and_ping_pong_and_close() -> None:
    s_srv, s_cli = socket.socketpair()
    try:
        # Send fragment 1 (FIN=0, TEXT), interleaved PING (FIN=1, 0x9), fragment 2 (FIN=1, CONT 0x0), then CLOSE
        f1 = _build_masked_frame(0x1, b'{"hello":', fin=False)
        f_ping = _build_masked_frame(0x9, b"hb", fin=True)
        f2 = _build_masked_frame(0x0, b'"world"}', fin=True)
        f_close = _build_masked_frame(0x8, b"\x03\xe8", fin=True)
        s_cli.sendall(f1 + f_ping + f2 + f_close)

        msg = ws_framing.read_ws_message(s_srv, require_masked=True)
        assert msg == (0x1, b'{"hello":"world"}')

        # Client must receive Pong frame triggered during fragmentation
        fin, op, pong_data = ws_framing.read_ws_frame(s_cli)
        assert fin is True and op == 0xA and pong_data == b"hb"

        # Subsequent read encounters CLOSE -> returns None cleanly
        assert ws_framing.read_ws_message(s_srv, require_masked=True) is None
    finally:
        s_srv.close()
        s_cli.close()


def test_ws_rejects_unmasked_or_oversized_frames() -> None:
    s_srv, s_cli = socket.socketpair()
    try:
        s_cli.sendall(ws_framing.encode_ws_frame(0x1, b"unmasked"))
        with pytest.raises(ws_framing.WebSocketProtocolError, match="must be masked"):
            ws_framing.read_ws_message(s_srv, require_masked=True)
    finally:
        s_srv.close()
        s_cli.close()

    s_srv2, s_cli2 = socket.socketpair()
    try:
        s_cli2.sendall(_build_masked_frame(0x1, b"x" * 200))
        with pytest.raises(ws_framing.WebSocketProtocolError, match="> max"):
            ws_framing.read_ws_message(s_srv2, max_payload_bytes=64, require_masked=True)
    finally:
        s_srv2.close()
        s_cli2.close()
