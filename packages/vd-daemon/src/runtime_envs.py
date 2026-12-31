"""Dual-Python runtime resolver: core py314 (>=3.14,<3.15) + secondary py312-cad venv."""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
from typing import Optional

_IS_WINDOWS = os.name == "nt"


def _venv_python_path(venv_dir: pathlib.Path) -> pathlib.Path:
    if _IS_WINDOWS:
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def resolve_cad_python(data_dir: pathlib.Path) -> Optional[pathlib.Path]:
    """Return the existing py312-cad Python executable if provisioned, else None."""
    cand = _venv_python_path(pathlib.Path(data_dir) / "py312-cad")
    return cand if cand.is_file() else None


def ensure_py312_cad_venv(data_dir: pathlib.Path, *, offline: bool = False) -> pathlib.Path:
    """Ensure `.vd-runtime/py312-cad/` exists via `uv venv --python 3.12` (or return path)."""
    data_path = pathlib.Path(data_dir)
    venv_dir = data_path / "py312-cad"
    py_bin = _venv_python_path(venv_dir)
    if py_bin.is_file():
        return py_bin
    if offline:
        raise FileNotFoundError(f"Offline mode: py312-cad venv missing at {py_bin}")
    uv_bin = shutil.which("uv")
    if not uv_bin:
        raise RuntimeError("uv binary is required to provision py312-cad venv")
    data_path.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [uv_bin, "venv", "--python", "3.12", str(venv_dir)],
        check=True,
        capture_output=True,
        text=True,
    )
    return py_bin


def current_core_python() -> pathlib.Path:
    return pathlib.Path(sys.executable)
