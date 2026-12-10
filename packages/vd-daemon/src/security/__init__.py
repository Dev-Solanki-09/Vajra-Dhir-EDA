"""Security & safe I/O primitives for Vajra-Dhir EDA."""

from .safe_io import (
    atomic_replace,
    atomic_write_text,
    jail_path,
    safe_extract_zip,
    safe_parse_xml,
    sanitize_svg_dom,
)

__all__ = [
    "atomic_replace",
    "atomic_write_text",
    "jail_path",
    "safe_extract_zip",
    "safe_parse_xml",
    "sanitize_svg_dom",
]
