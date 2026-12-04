"""KiCad CAS store, atomic file IO, coordinate conversion, and CST passthrough."""
from __future__ import annotations

import hashlib
import os
import pathlib
import sqlite3
import sys
import tempfile
import time
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from .sexpr import SAtom, SStr, _atom_or_str_val, _find_child, _head_tag


def _guard_no_pcbnew() -> None:
    if "pcbnew" in sys.modules:
        raise RuntimeError(
            "GPL_FIREWALL_VIOLATION: pcbnew must NEVER be imported in Ring 1"
        )


_guard_no_pcbnew()

DEFAULT_SUPPRESSION_WINDOW_SEC = 5.0
DEFAULT_CLI_TIMEOUT_SEC = 240.0
INSTALL_KICAD_CMD = (
    "Install KiCad 10 pack via Environment -> Resource Packs (or local KiCad 10)"
)


def _replace_with_retry(src: str, dest: pathlib.Path, attempts: int = 5) -> None:
    for idx in range(attempts):
        try:
            os.replace(src, dest)
            return
        except PermissionError:
            if idx == attempts - 1:
                raise
            time.sleep(0.03 * (idx + 1))


def new_uuidv7() -> str:
    """Return an immutable RFC 9562 UUIDv7 string (native in Python 3.14+)."""
    if hasattr(uuid, "uuid7"):
        return str(uuid.uuid7())
    # Fallback monotonic-prefix UUIDv7 construction for older Python runtimes
    ts_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rand_bytes = bytearray(os.urandom(10))
    rand_bytes[0] = (rand_bytes[0] & 0x0F) | 0x70
    rand_bytes[2] = (rand_bytes[2] & 0x3F) | 0x80
    raw = ts_ms.to_bytes(6, "big") + bytes(rand_bytes)
    return str(uuid.UUID(bytes=raw))


MAX_BOARD_COORD_NM = 10_000_000_000_000  # +/- 10 km bound within exact float64 & signed i64
_MM_SCALE = Decimal("1000000")


def mm_to_nm(mm: float | int | str | Decimal) -> int:
    """Convert millimeters (Decimal/str/float) to exact signed i64 nanometers with bounds guard."""
    if isinstance(mm, bool):
        raise ValueError(f"Invalid boolean coordinate: {mm!r}")
    try:
        dec = mm if isinstance(mm, Decimal) else Decimal(str(mm).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid millimeter coordinate {mm!r}: {exc}") from exc
    if not dec.is_finite():
        raise ValueError(f"Non-finite millimeter coordinate: {mm!r}")
    nm = int((dec * _MM_SCALE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if abs(nm) > MAX_BOARD_COORD_NM:
        raise OverflowError(f"Coordinate {nm} nm exceeds geometry kernel safety bound +/-{MAX_BOARD_COORD_NM} nm")
    return nm


def nm_to_mm_str(nm: int) -> str:
    """Format i64 nanometers as lossless 6-decimal mm string (zero round-trip drift)."""
    val = int(nm)
    if val == 0:
        return "0"
    neg = val < 0
    aval = abs(val)
    whole, frac = divmod(aval, 1_000_000)
    if frac == 0:
        out = str(whole)
    else:
        out = f"{whole}.{frac:06d}".rstrip("0")
    return f"-{out}" if neg else out


def deg_to_mdeg(deg: float) -> int:
    """Convert degrees to normalized signed i32 millidegrees [0, 360000)."""
    return round(float(deg) * 1000.0) % 360_000


def mdeg_to_deg_str(mdeg: int) -> str:
    """Format i32 millidegrees as lossless degree string."""
    val = int(mdeg) % 360_000
    if val == 0:
        return "0"
    whole, frac = divmod(val, 1000)
    if frac == 0:
        return str(whole)
    return f"{whole}.{frac:03d}".rstrip("0")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


class EchoSuppressionRing:
    """5-second SHA-256 Echo Suppression Ring preventing file-watcher reload loops."""

    def __init__(self, window_sec: float = DEFAULT_SUPPRESSION_WINDOW_SEC) -> None:
        self.window_sec = float(window_sec)
        self._records: dict[str, float] = {}

    def prune(self) -> None:
        now = time.monotonic()
        expired = [k for k, ts in self._records.items() if (now - ts) > self.window_sec]
        for k in expired:
            del self._records[k]

    def record_write(self, digest_hex: str) -> None:
        self.prune()
        self._records[digest_hex] = time.monotonic()

    def should_suppress(self, digest_hex: str) -> bool:
        self.prune()
        ts = self._records.get(digest_hex)
        return ts is not None and (time.monotonic() - ts) <= self.window_sec

    def active_count(self) -> int:
        self.prune()
        return len(self._records)


def write_text_atomic(
    path: pathlib.Path, content: str, echo_ring: EchoSuppressionRing | None = None
) -> str:
    """Atomically write UTF-8 text via temp file + fsync + os.replace and record SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = sha256_text(content)
    if echo_ring is not None:
        echo_ring.record_write(digest)
    fd, tmp_name = tempfile.mkstemp(prefix=".vd_kicad_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        _replace_with_retry(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise
    return digest


class CasStore:
    """Content-Addressed Artifact Store compatible with packages/cas-store/src/lib.rs."""

    def __init__(self, root_dir: pathlib.Path) -> None:
        self.root_dir = pathlib.Path(root_dir)

    def path_for_digest(self, digest: str) -> pathlib.Path:
        if len(digest) < 4:
            raise ValueError(f"Invalid SHA-256 digest: {digest}")
        return self.root_dir / "sha256" / digest[:2] / digest[2:4] / digest

    def put_bytes(self, data: bytes, ext: str = "") -> dict[str, Any]:
        digest = sha256_bytes(data)
        dest = self.path_for_digest(digest)
        if ext:
            norm_ext = ext if ext.startswith(".") else f".{ext}"
            dest = dest.with_name(f"{digest}{norm_ext}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            fd, tmp_name = tempfile.mkstemp(prefix=".vd_cas_", dir=str(dest.parent))
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                _replace_with_retry(tmp_name, dest)
            except Exception:
                if os.path.exists(tmp_name):
                    os.remove(tmp_name)
                raise
        return {
            "cas_uri": f"cas://sha256/{digest}",
            "sha256": digest,
            "size_bytes": len(data),
            "artifact_path": str(dest),
        }

    def put_file(self, src_path: pathlib.Path) -> dict[str, Any]:
        data = pathlib.Path(src_path).read_bytes()
        info = self.put_bytes(data, ext=pathlib.Path(src_path).suffix)
        info["source_name"] = pathlib.Path(src_path).name
        return info


# ============================================================================
# Deterministic KiCad S-Expression Parser & Emitter (Pure Python, Ring-1 Safe)
# ============================================================================




def _table_columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {str(r[1]) for r in con.execute(f"PRAGMA table_info({table})").fetchall()}


def ensure_external_id_map(con: sqlite3.Connection) -> None:
    """Ensure external_id_map and kicad_cst_passthrough exist in SQLite HW-IR database."""
    con.execute("""
        CREATE TABLE IF NOT EXISTS external_id_map (
            hwir_uuid        TEXT NOT NULL,
            entity_table     TEXT NOT NULL,
            external_system  TEXT NOT NULL CHECK(external_system IN ('kicad_sch','kicad_pcb','atopile','tscircuit','klayout_gds')),
            external_key     TEXT NOT NULL,
            last_sync_sha256 TEXT NOT NULL,
            PRIMARY KEY(hwir_uuid, external_system),
            UNIQUE(external_system, external_key)
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS kicad_cst_passthrough (
            board_id      TEXT NOT NULL,
            system        TEXT NOT NULL CHECK(system IN ('kicad_sch','kicad_pcb')),
            source_digest TEXT NOT NULL,
            raw_sexpr     TEXT NOT NULL,
            updated_at    TEXT NOT NULL,
            PRIMARY KEY(board_id, system)
        )
    """)
    con.commit()


def _store_cst_passthrough(con: sqlite3.Connection, board_id: str, system: str, digest: str, raw_text: str) -> None:
    con.execute(
        """
        INSERT INTO kicad_cst_passthrough (board_id, system, source_digest, raw_sexpr, updated_at)
        VALUES (?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        ON CONFLICT(board_id, system) DO UPDATE SET
            source_digest = excluded.source_digest,
            raw_sexpr = excluded.raw_sexpr,
            updated_at = excluded.updated_at
        """,
        (board_id, system, digest, raw_text),
    )


def _load_cst_passthrough(con: sqlite3.Connection, board_id: str, system: str) -> str | None:
    try:
        row = con.execute(
            "SELECT raw_sexpr FROM kicad_cst_passthrough WHERE board_id = ? AND system = ?",
            (board_id, system),
        ).fetchone()
        return str(row[0]) if row and row[0] else None
    except sqlite3.OperationalError:
        return None


def _get_or_bind_hwir_uuid(
    con: sqlite3.Connection,
    entity_table: str,
    external_system: str,
    external_key: str,
    candidate_uuid: str | None,
    digest: str,
) -> str:
    row = con.execute(
        "SELECT hwir_uuid FROM external_id_map WHERE external_system = ? AND external_key = ?",
        (external_system, external_key),
    ).fetchone()
    if row:
        return str(row[0])
    hwir_id = candidate_uuid or new_uuidv7()
    con.execute(
        """
        INSERT OR REPLACE INTO external_id_map (hwir_uuid, entity_table, external_system, external_key, last_sync_sha256)
        VALUES (?, ?, ?, ?, ?)
        """,
        (hwir_id, entity_table, external_system, external_key, digest),
    )
    return hwir_id


def _ensure_external_mapping(
    con: sqlite3.Connection,
    hwir_uuid: str,
    entity_table: str,
    external_system: str,
    external_key: str,
    digest: str,
) -> None:
    con.execute(
        """
        INSERT OR REPLACE INTO external_id_map (hwir_uuid, entity_table, external_system, external_key, last_sync_sha256)
        VALUES (?, ?, ?, ?, ?)
        """,
        (hwir_uuid, entity_table, external_system, external_key, digest),
    )


def _extract_fp_ref_and_val(fp_node: list) -> tuple[str, str]:
    ref = ""
    val = ""
    for item in fp_node[1:]:
        tag = _head_tag(item)
        if tag == "property" and len(item) >= 3:
            key = _atom_or_str_val(item[1])
            if key == "Reference":
                ref = _atom_or_str_val(item[2])
            elif key == "Value":
                val = _atom_or_str_val(item[2])
        elif tag == "fp_text" and len(item) >= 3:
            kind = _atom_or_str_val(item[1])
            if kind == "reference":
                ref = _atom_or_str_val(item[2])
            elif kind == "value":
                val = _atom_or_str_val(item[2])
    return ref, val


def _set_fp_at_and_lock(
    fp_node: list, x_nm: int, y_nm: int, rot_mdeg: int, side: str, locked: bool
) -> None:
    layer_name = "F.Cu" if side == "top" else "B.Cu"
    layer_node = _find_child(fp_node, "layer")
    if layer_node is not None and len(layer_node) >= 2:
        layer_node[1] = SStr(layer_name)

    at_node = _find_child(fp_node, "at")
    new_at: list[Any] = [
        SAtom("at"),
        SAtom(nm_to_mm_str(x_nm)),
        SAtom(nm_to_mm_str(y_nm)),
    ]
    if rot_mdeg % 360_000 != 0:
        new_at.append(SAtom(mdeg_to_deg_str(rot_mdeg)))
    if at_node is not None:
        at_node[:] = new_at
    else:
        fp_node.insert(2, new_at)

    # KiCad 8/10 uses `(locked yes)` (or bare `(locked)` in some files); normalize cleanly
    existing_locked = [
        idx for idx, it in enumerate(fp_node[1:], 1) if _head_tag(it) == "locked"
    ]
    for idx in reversed(existing_locked):
        fp_node.pop(idx)
    if locked:
        fp_node.insert(3, [SAtom("locked"), SAtom("yes")])


