"""Windows-resilient atomic I/O, path jailing, Zip-Slip protection, XXE-safe XML, and SVG DOM sanitization."""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import time
import unicodedata
import xml.etree.ElementTree as StdET
import zipfile
from typing import Union

try:
    import defusedxml.ElementTree as DefusedET
except ImportError:  # pragma: no cover
    DefusedET = None  # type: ignore[assignment]


def normalize_fs_path(path: Union[str, pathlib.Path]) -> str:
    """Cross-OS path normalization (`\\\\?\\` long-path on Windows; UTF-8 NFC POSIX paths elsewhere)."""
    raw = str(pathlib.Path(path).resolve())
    if sys.platform == "win32":
        if len(raw) >= 240 and not raw.startswith("\\\\?\\"):
            if raw.startswith("\\\\"):
                return "\\\\?\\UNC\\" + raw[2:]
            return "\\\\?\\" + raw
        return raw
    return unicodedata.normalize("NFC", raw)


def jail_path(root: Union[str, pathlib.Path], target: Union[str, pathlib.Path]) -> pathlib.Path:
    """Resolve `target` strictly inside `root`, raising PermissionError on traversal."""
    root_resolved = pathlib.Path(root).resolve()
    cand = (root_resolved / pathlib.Path(target)).resolve()
    if cand != root_resolved and root_resolved not in cand.parents:
        raise PermissionError(f"Path traversal blocked: '{target}' escapes '{root_resolved}'")
    return cand


def atomic_replace(src: Union[str, pathlib.Path], dst: Union[str, pathlib.Path], *, retries: int = 8) -> None:
    """Replace `dst` with `src`, retrying transient Windows EACCES/PermissionError locks."""
    delay = 0.02
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == retries - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 2.0, 0.5)


def atomic_write_text(path: Union[str, pathlib.Path], text: str, *, encoding: str = "utf-8") -> pathlib.Path:
    """Atomically write UTF-8 text with fsync and Windows-safe os.replace retry."""
    dest = pathlib.Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_vd_", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        atomic_replace(tmp_name, dest)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return dest


def safe_extract_zip(
    zip_path: Union[str, pathlib.Path],
    dest: Union[str, pathlib.Path],
    *,
    max_bytes: int = 500 * 1024 * 1024,
) -> list[pathlib.Path]:
    """Extract a ZIP archive safely with Zip-Slip and decompression-bomb limits."""
    dest_root = pathlib.Path(dest).resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    extracted: list[pathlib.Path] = []
    total_bytes = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            total_bytes += max(0, info.file_size)
            if total_bytes > max_bytes:
                raise ValueError(f"Archive exceeds max_bytes limit ({total_bytes} > {max_bytes})")
            out_path = jail_path(dest_root, info.filename)
            if info.is_dir():
                out_path.mkdir(parents=True, exist_ok=True)
                continue
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src_fh, open(out_path, "wb") as dst_fh:
                while True:
                    chunk = src_fh.read(65536)
                    if not chunk:
                        break
                    dst_fh.write(chunk)
            extracted.append(out_path)
    return extracted


def safe_parse_xml(data: Union[str, bytes]) -> StdET.Element:
    """Parse XML safely, blocking DTD/ENTITY expansion and XXE attacks."""
    raw = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
    upper = raw.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("XXE/DTD declarations are forbidden in safe_parse_xml")
    if DefusedET is not None:
        return DefusedET.fromstring(raw)
    return StdET.fromstring(raw)


def sanitize_svg_dom(svg_text: str) -> str:
    """Strip <script>, <foreignObject>, and on* event handler attributes from SVG XML."""
    root = safe_parse_xml(svg_text)
    blocked_tags = {"script", "foreignobject"}

    def _local_name(tag: str) -> str:
        return tag.split("}", 1)[-1].lower()

    def _clean(elem: StdET.Element) -> None:
        for attr in list(elem.attrib):
            if attr.lower().startswith("on") or attr.lower() in ("href", "xlink:href") and str(elem.attrib[attr]).strip().lower().startswith("javascript:"):
                del elem.attrib[attr]
        for child in list(elem):
            if _local_name(child.tag) in blocked_tags:
                elem.remove(child)
            else:
                _clean(child)

    _clean(root)
    return StdET.tostring(root, encoding="unicode")
