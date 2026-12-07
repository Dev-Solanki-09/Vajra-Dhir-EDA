"""
Lossless `.vdz` Shareable Hardware Archive Packager & KiCad 10 Round-Trip Guard (M-ACT-23).
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import zipfile
from typing import Any, Dict


def pack_vdz_bundle(project_dir: pathlib.Path, out_vdz: pathlib.Path, *, version: str = "0.0.8") -> Dict[str, Any]:
    out_vdz.parent.mkdir(parents=True, exist_ok=True)
    files_manifest: list[dict[str, Any]] = []
    with zipfile.ZipFile(out_vdz, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(project_dir.rglob("*")):
            if not p.is_file() or ".vd-worktrees" in p.parts:
                continue
            rel = p.relative_to(project_dir).as_posix()
            raw = p.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            zf.writestr(rel, raw)
            files_manifest.append({"path": rel, "bytes": len(raw), "sha256": sha})
        meta = {"format": "vdz.v1", "vd_version": version, "files": files_manifest}
        zf.writestr("vdz_manifest.json", json.dumps(meta, indent=2))
    return {"ok": True, "vdz_path": str(out_vdz), "file_count": len(files_manifest)}


def unpack_vdz_bundle(vdz_path: pathlib.Path, dest_dir: pathlib.Path) -> Dict[str, Any]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(vdz_path, "r") as zf:
        meta = json.loads(zf.read("vdz_manifest.json").decode("utf-8"))
        for entry in meta.get("files", []):
            rel = str(entry["path"])
            if ".." in rel or rel.startswith("/"):
                raise ValueError(f"Unsafe .vdz entry path: {rel}")
            raw = zf.read(rel)
            if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                raise ValueError(f"Checksum mismatch for {rel}")
            target = dest_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
    return {"ok": True, "file_count": len(meta.get("files", [])), "vd_version": meta.get("vd_version")}
