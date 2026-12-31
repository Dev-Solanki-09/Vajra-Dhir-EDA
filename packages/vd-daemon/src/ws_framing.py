"""
RFC-6455 Compliant WebSocket Framing Codec & /ws/sync Upgrade Handler.
Supports single and fragmented continuation frames, Ping/Pong heartbeat, Close frames,
masked client frames, and bounded payload sizes.
"""

from __future__ import annotations
import logging

import base64
import hashlib
import json
import socket
import struct
import threading
import urllib.parse
from typing import Any, Callable, Optional

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_WS_PAYLOAD_BYTES = 1_048_576


class WebSocketProtocolError(ValueError):
    """Raised on malformed, unmasked, or oversized RFC-6455 frames."""


def compute_ws_accept(sec_websocket_key: str) -> str:
    raw = hashlib.sha1((sec_websocket_key.strip() + _WS_GUID).encode("utf-8")).digest()
    return base64.b64encode(raw).decode("ascii")


def encode_ws_frame(opcode: int, payload: bytes = b"", *, fin: bool = True) -> bytes:
    """Encodes a server-to-client unmasked RFC-6455 frame."""
    first = (0x80 if fin else 0x00) | (opcode & 0x0F)
    n = len(payload)
    if n < 126:
        hdr = bytes([first, n])
    elif n < 65536:
        hdr = bytes([first, 126]) + struct.pack("!H", n)
    else:
        hdr = bytes([first, 127]) + struct.pack("!Q", n)
    return hdr + payload


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("WebSocket socket closed mid-frame")
        buf.extend(chunk)
    return bytes(buf)


def read_ws_frame(
    sock: socket.socket,
    *,
    max_payload_bytes: int = MAX_WS_PAYLOAD_BYTES,
    require_masked: bool = False,
) -> tuple[bool, int, bytes]:
    """Reads a single RFC-6455 frame and returns `(fin, opcode, unmasked_payload)`."""
    hdr = _recv_exact(sock, 2)
    fin = bool(hdr[0] & 0x80)
    opcode = hdr[0] & 0x0F
    masked = bool(hdr[1] & 0x80)
    if require_masked and not masked:
        raise WebSocketProtocolError("RFC-6455 client frames must be masked")
    plen = hdr[1] & 0x7F
    if plen == 126:
        plen = struct.unpack("!H", _recv_exact(sock, 2))[0]
    elif plen == 127:
        plen = struct.unpack("!Q", _recv_exact(sock, 8))[0]
    if plen > max_payload_bytes:
        try:
            sock.sendall(encode_ws_frame(0x8, struct.pack("!H", 1009) + b"Message Too Big"))
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 76)
        raise WebSocketProtocolError(f"WebSocket payload {plen} > max {max_payload_bytes}")
    mask_key = _recv_exact(sock, 4) if masked else b""
    payload = bytearray(_recv_exact(sock, plen)) if plen else bytearray()
    if masked:
        for i in range(len(payload)):
            payload[i] ^= mask_key[i & 3]
    return fin, opcode, bytes(payload)


def read_ws_message(
    sock: socket.socket,
    *,
    max_payload_bytes: int = MAX_WS_PAYLOAD_BYTES,
    require_masked: bool = False,
) -> Optional[tuple[int, bytes]]:
    """
    Reads one complete WebSocket message (reassembling RFC-6455 continuation fragments `0x0`),
    transparently replying to control Ping (`0x9`) frames with Pong (`0xA`) and stopping on Close (`0x8`).
    """
    msg_opcode: Optional[int] = None
    chunks: list[bytes] = []
    total_len = 0

    while True:
        fin, opcode, payload = read_ws_frame(
            sock,
            max_payload_bytes=max_payload_bytes,
            require_masked=require_masked,
        )
        if opcode == 0x8:  # Close
            try:
                sock.sendall(encode_ws_frame(0x8, payload[:125]))
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 110)
            return None
        if opcode == 0x9:  # Ping -> immediate Pong even inside fragmented stream
            sock.sendall(encode_ws_frame(0xA, payload[:125]))
            continue
        if opcode == 0xA:  # Unsolicited Pong
            continue

        if opcode == 0x0:
            if msg_opcode is None:
                raise WebSocketProtocolError("Unexpected RFC-6455 continuation frame without initial opcode")
        elif opcode in (0x1, 0x2):
            if msg_opcode is not None:
                raise WebSocketProtocolError("Interleaved non-control frame inside fragmented message")
            msg_opcode = opcode
        else:
            raise WebSocketProtocolError(f"Unsupported RFC-6455 opcode {opcode:#x}")

        total_len += len(payload)
        if total_len > max_payload_bytes:
            try:
                sock.sendall(encode_ws_frame(0x8, struct.pack("!H", 1009) + b"Message Too Big"))
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 133)
            raise WebSocketProtocolError(f"Fragmented message {total_len} > max {max_payload_bytes}")
        chunks.append(payload)
        if fin:
            return (msg_opcode, b"".join(chunks))


def handle_ws_sync_upgrade(
    handler: Any,
    parsed_url: urllib.parse.ParseResult,
    *,
    register_ws_client: Callable[..., Any],
    unregister_ws_client: Callable[..., Any],
    shutdown_event: threading.Event,
    host: str,
    default_port: int,
) -> None:
    qs = urllib.parse.parse_qs(parsed_url.query)
    tab_id = (qs.get("tab_id") or [""])[0].strip() or None
    ws_key = handler.headers.get("Sec-WebSocket-Key")
    if not ws_key:
        handler.send_response(400)
        handler._send_cors()
        handler.end_headers()
        handler.wfile.write(b"Missing Sec-WebSocket-Key")
        return

    handler.send_response(101, "Switching Protocols")
    handler.send_header("Upgrade", "websocket")
    handler.send_header("Connection", "Upgrade")
    handler.send_header("Sec-WebSocket-Accept", compute_ws_accept(ws_key))
    handler.end_headers()

    sock = handler.connection
    register_ws_client(sock, tab_id=tab_id)
    try:
        bound_port = handler.server.server_address[1] if getattr(handler, "server", None) else default_port
        hello = json.dumps({"type": "hello", "bind_addr": f"{host}:{bound_port}", "tab_id": tab_id}).encode("utf-8")
        sock.sendall(encode_ws_frame(0x1, hello))
        sock.settimeout(15.0)
        while not shutdown_event.is_set():
            try:
                msg = read_ws_message(sock)
                if msg is None:
                    break
            except TimeoutError:
                try:
                    sock.sendall(encode_ws_frame(0x9, b""))
                except Exception:
                    break
                continue
    except (EOFError, OSError, WebSocketProtocolError):
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 185)
    finally:
        unregister_ws_client(sock, tab_id=tab_id)
