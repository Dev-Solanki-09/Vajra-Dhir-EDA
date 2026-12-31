"""Cross-OS runtime & project workspace filesystem, hgit 3-way merge, Hardware SemVer, and .vdz bundles (S3.01)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import stat
import subprocess
import tomllib
import unicodedata
import zipfile
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SCHEMA_V1_PATH = REPO_ROOT / "crates" / "vd-hw-ir" / "schema" / "v1_baseline.sql"
FIXED_ZIP_DATE = (2026, 1, 1, 0, 0, 0)
DEFAULT_MAX_VDZ_FILE_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_VDZ_TOTAL_BYTES = 256 * 1024 * 1024
_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")

VDZ_EXCLUDED_PREFIXES = (
    ".git/",
    ".vajra/cache/",
    ".vajra/worktrees/",
    "fab/out/",
)
VDZ_EXCLUDED_BASENAMES = ("board.db", "board.db-wal", "board.db-shm", "board.db.bak")

GITATTRIBUTES_CONTENT = """* text=auto eol=lf
*.bat text eol=crlf
*.ps1 text eol=crlf
*.kicad_pcb merge=kicad-pcb
*.step filter=lfs diff=lfs merge=lfs -text
*.stp filter=lfs diff=lfs merge=lfs -text
*.glb filter=lfs diff=lfs merge=lfs -text
*.bin filter=lfs diff=lfs merge=lfs -text
*.s2p filter=lfs diff=lfs merge=lfs -text
*.s4p filter=lfs diff=lfs merge=lfs -text
"""

GITIGNORE_CONTENT = """# Rebuildable Vajra runtime state (NEVER commit)
.vajra/
.history/
fab/out/
*.db
*.db-wal
*.db-shm
*.db.bak
*.tmp
__pycache__/
"""

PRE_COMMIT_HOOK = """#!/usr/bin/env python3
import json
import pathlib
import subprocess
import sys

def staged_files() -> list[str]:
    out = subprocess.check_output(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        text=True,
    )
    return [line.strip() for line in out.splitlines() if line.strip()]

def main() -> int:
    errors: list[str] = []
    for rel in staged_files():
        norm = rel.replace("\\\\", "/")
        if norm.startswith(".history/") or "/.history/" in norm:
            errors.append(f"FORBIDDEN_HISTORY_DIR: {rel}")
        if norm.startswith(".vajra/") or norm.endswith((".db", ".db-wal", ".db-shm")):
            errors.append(f"FORBIDDEN_RUNTIME_DB: {rel}")
        if norm.endswith(".json"):
            p = pathlib.Path(rel)
            if p.is_file():
                try:
                    json.loads(p.read_text(encoding="utf-8"))
                except Exception as exc:
                    errors.append(f"INVALID_JSON: {rel}: {exc}")
    if errors:
        sys.stderr.write("hgit pre-commit rejected:\\n" + "\\n".join(errors) + "\\n")
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
"""


@dataclasses.dataclass(frozen=True)
class MergeConflict:
    entity_uuid: str
    reason: str
    violet_ghost: bool
    base: dict[str, Any] | None
    ours: dict[str, Any] | None
    theirs: dict[str, Any] | None


@dataclasses.dataclass(frozen=True)
class ThreeWayMergeResult:
    ok: bool
    merged: dict[str, dict[str, Any]]
    conflicts: list[MergeConflict]


def resolve_vajra_home(explicit_home: pathlib.Path | None = None) -> pathlib.Path:
    """Resolve global runtime home (explicit -> VAJRA_HOME env -> ~/.vajra)."""
    if explicit_home is not None:
        return explicit_home.expanduser().resolve()
    env_home = os.environ.get("VAJRA_HOME", "").strip()
    if env_home:
        return pathlib.Path(env_home).expanduser().resolve()
    return (pathlib.Path.home() / ".vajra").resolve()


def _is_within(child: pathlib.Path, parent: pathlib.Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def ensure_global_runtime_layout(vajra_home: pathlib.Path | None = None) -> pathlib.Path:
    """Create the cross-OS ~/.vajra/ runtime layout idempotently."""
    home = resolve_vajra_home(vajra_home)
    for rel in (
        "vault/blocks",
        "vault/templates",
        "vault/step_cache",
        "engines/py314",
        "engines/py312-cad",
        "engines/narad-venv",
        "engines/sources",
        "engines/bin",
        "narad/skills",
        "narad/skins",
        "narad/trajectories",
        "narad/logs",
        "cache",
        "logs",
    ):
        (home / rel).mkdir(parents=True, exist_ok=True)

    settings = home / "settings.json"
    if not settings.exists():
        settings.write_text(
            json.dumps({"schema_version": 1, "telemetry": False, "profile": "core"}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    instances = home / "instances.json"
    if not instances.exists():
        instances.write_text(json.dumps({"instances": []}, indent=2) + "\n", encoding="utf-8", newline="\n")
        if os.name != "nt":
            os.chmod(instances, 0o600)
    return home


def _quantize_100nm(value: int) -> int:
    """Truncate-toward-zero rounding to nearest 100 nm matching crates/vd-types."""
    if value >= 0:
        return ((value + 50) // 100) * 100
    return -(((-value + 50) // 100) * 100)


def _nfc(val: Any) -> Any:
    if isinstance(val, str):
        return unicodedata.normalize("NFC", val)
    if isinstance(val, dict):
        return {unicodedata.normalize("NFC", str(k)): _nfc(v) for k, v in sorted(val.items())}
    if isinstance(val, list):
        return [_nfc(v) for v in val]
    return val


def init_project_workspace(
    project_dir: pathlib.Path,
    project_name: str,
    *,
    project_uuid: str,
    board_uuid: str,
    board_width_nm: int = 50_000_000,
    board_height_nm: int = 40_000_000,
    layers: int = 4,
    init_git: bool = True,
    forbid_inside: pathlib.Path | None = REPO_ROOT,
) -> pathlib.Path:
    """Scaffold an external user project workspace with Git hygiene, hooks, and board.toml."""
    if not project_name.strip():
        raise ValueError("INVALID_SCHEMA: project_name must be non-empty")
    if board_width_nm <= 0 or board_height_nm <= 0 or layers < 1:
        raise ValueError("INVALID_SCHEMA: board dimensions and layer count must be positive")

    target = project_dir.expanduser().resolve()
    if forbid_inside is not None and _is_within(target, forbid_inside):
        raise ValueError(f"PROJECT_INSIDE_CODE_REPO: refusing to create project inside {forbid_inside}")

    for rel in (
        "hw/src",
        "hw/libs",
        "locks",
        "icd",
        "sim",
        "mcad",
        "fw",
        "tests",
        "fab/out",
        "reviews",
        ".githooks",
        ".github/workflows",
        ".vajra/worktrees",
        ".vajra/cache",
    ):
        (target / rel).mkdir(parents=True, exist_ok=True)

    (target / ".gitattributes").write_text(GITATTRIBUTES_CONTENT, encoding="utf-8", newline="\n")
    (target / ".gitignore").write_text(GITIGNORE_CONTENT, encoding="utf-8", newline="\n")

    hook_path = target / ".githooks" / "pre-commit"
    hook_path.write_text(PRE_COMMIT_HOOK, encoding="utf-8", newline="\n")
    if os.name != "nt":
        os.chmod(hook_path, hook_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)

    board_toml = (
        f'schema_version = 1\n'
        f'project_uuid = "{project_uuid}"\n'
        f'project_name = "{project_name}"\n'
        f'version = "0.1.0"\n'
        f'nda_airgap = true\n\n'
        f'[board]\n'
        f'uuid = "{board_uuid}"\n'
        f'name = "main"\n'
        f'width_nm = {board_width_nm}\n'
        f'height_nm = {board_height_nm}\n'
        f'layers = {layers}\n'
        f'locked = false\n'
    )
    (target / "board.toml").write_text(board_toml, encoding="utf-8", newline="\n")
    (target / "locks" / "parts.lock.json").write_text(
        json.dumps({"schema_version": 1, "parts": {}}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (target / "hw" / "entities.json").write_text(
        json.dumps({"schema_version": 1, "components": [], "nets": [], "traces": [], "vias": []}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    if init_git and not (target / ".git").exists():
        subprocess.run(["git", "init", str(target)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(target), "config", "core.hooksPath", ".githooks"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(target), "config", "user.email", "hgit@vajra-dhir.local"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(target), "config", "user.name", "Vajra hgit"], check=True, capture_output=True)

    return target


def rebuild_board_db_from_git(
    project_dir: pathlib.Path,
    *,
    schema_path: pathlib.Path = SCHEMA_V1_PATH,
) -> pathlib.Path:
    """Rebuild .vajra/board.db cleanly from Git-tracked canonical files via atomic temp swap."""
    root = project_dir.resolve()
    board_meta = tomllib.loads((root / "board.toml").read_text(encoding="utf-8"))
    entities_path = root / "hw" / "entities.json"
    entities = json.loads(entities_path.read_text(encoding="utf-8")) if entities_path.is_file() else {}

    db_dir = root / ".vajra"
    db_dir.mkdir(parents=True, exist_ok=True)
    tmp_db = db_dir / "board.db.rebuild.tmp"
    final_db = db_dir / "board.db"
    for p in (tmp_db, pathlib.Path(f"{tmp_db}-wal"), pathlib.Path(f"{tmp_db}-shm")):
        if p.exists():
            p.unlink()

    schema_sql = schema_path.read_text(encoding="utf-8")
    conn = sqlite3.connect(str(tmp_db))
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(schema_sql)
        conn.execute("BEGIN IMMEDIATE;")
        conn.execute(
            "INSERT OR REPLACE INTO _tx_actor_ctx (singleton_id, actor, tx_id, updated_at) "
            "VALUES (1, 'system', 'rebuild-from-git', '2026-01-01T00:00:00Z')"
        )
        proj_uuid = str(board_meta["project_uuid"])
        conn.execute(
            "INSERT INTO projects (uuid, name, rev, nda_airgap, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                proj_uuid,
                str(board_meta["project_name"]),
                0,
                1 if bool(board_meta.get("nda_airgap", True)) else 0,
                "2026-01-01T00:00:00Z",
            ),
        )
        b = board_meta["board"]
        board_uuid = str(b["uuid"])
        conn.execute(
            "INSERT INTO boards (uuid, project_id, name, width_nm, height_nm, layers, locked) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                board_uuid,
                proj_uuid,
                str(b.get("name", "main")),
                int(b["width_nm"]),
                int(b["height_nm"]),
                int(b["layers"]),
                1 if bool(b.get("locked", False)) else 0,
            ),
        )
        for net in sorted(entities.get("nets", []), key=lambda x: str(x["uuid"])):
            conn.execute(
                "INSERT INTO nets (uuid, board_id, net_class_id, name) VALUES (?, ?, ?, ?)",
                (str(net["uuid"]), board_uuid, net.get("net_class_id"), str(net["name"])),
            )
        for comp in sorted(entities.get("components", []), key=lambda x: str(x["uuid"])):
            rot = int(comp.get("rotation_md", 0)) % 360000
            conn.execute(
                "INSERT INTO components (uuid, board_id, sheet_id, refdes, mpn, footprint, "
                "x_nm, y_nm, rotation_md, layer, locked) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(comp["uuid"]),
                    board_uuid,
                    comp.get("sheet_id"),
                    str(comp["refdes"]),
                    str(comp.get("mpn", "")),
                    str(comp.get("footprint", "")),
                    int(comp.get("x_nm", 0)),
                    int(comp.get("y_nm", 0)),
                    rot,
                    str(comp.get("layer", "F.Cu")),
                    1 if bool(comp.get("locked", False)) else 0,
                ),
            )
        for tr in sorted(entities.get("traces", []), key=lambda x: str(x["uuid"])):
            conn.execute(
                "INSERT INTO traces (uuid, board_id, net_id, layer, x1_nm, y1_nm, x2_nm, y2_nm, width_nm, locked) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(tr["uuid"]),
                    board_uuid,
                    str(tr["net_id"]),
                    str(tr["layer"]),
                    int(tr["x1_nm"]),
                    int(tr["y1_nm"]),
                    int(tr["x2_nm"]),
                    int(tr["y2_nm"]),
                    int(tr["width_nm"]),
                    1 if bool(tr.get("locked", False)) else 0,
                ),
            )
        for via in sorted(entities.get("vias", []), key=lambda x: str(x["uuid"])):
            conn.execute(
                "INSERT INTO vias (uuid, board_id, net_id, x_nm, y_nm, drill_nm, diameter_nm, backdrill_stub_nm, locked) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(via["uuid"]),
                    board_uuid,
                    str(via["net_id"]),
                    int(via["x_nm"]),
                    int(via["y_nm"]),
                    int(via["drill_nm"]),
                    int(via["diameter_nm"]),
                    int(via.get("backdrill_stub_nm", 0)),
                    1 if bool(via.get("locked", False)) else 0,
                ),
            )
        conn.execute("COMMIT;")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        conn.close()
        if tmp_db.exists():
            tmp_db.unlink()
        raise
    conn.close()

    for suffix in ("-wal", "-shm"):
        stale = pathlib.Path(f"{final_db}{suffix}")
        if stale.exists():
            stale.unlink()
    os.replace(tmp_db, final_db)
    return final_db


def canonical_board_hash_from_db(db_path: pathlib.Path) -> str:
    """Compute deterministic 100 nm-quantized SHA-256 over canonical HW-IR tables."""
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        payload: dict[str, list[dict[str, Any]]] = {}
        coord_cols = {"width_nm", "height_nm", "x_nm", "y_nm", "x1_nm", "y1_nm", "x2_nm", "y2_nm", "drill_nm", "diameter_nm", "backdrill_stub_nm"}
        for table in ("projects", "boards", "nets", "components", "traces", "vias"):
            rows = conn.execute(f"SELECT * FROM {table} ORDER BY uuid ASC").fetchall()
            norm_rows: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                for col in coord_cols:
                    if col in d and isinstance(d[col], int):
                        d[col] = _quantize_100nm(d[col])
                norm_rows.append(_nfc(d))
            payload[table] = norm_rows
    finally:
        conn.close()
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def hgit_three_way_merge(
    base: dict[str, dict[str, Any]],
    ours: dict[str, dict[str, Any]],
    theirs: dict[str, dict[str, Any]],
) -> ThreeWayMergeResult:
    """UUID-keyed 3-way hardware merge preserving human locks with Violet Ghost conflicts."""
    all_ids = sorted(set(base) | set(ours) | set(theirs))
    merged: dict[str, dict[str, Any]] = {}
    conflicts: list[MergeConflict] = []

    for uid in all_ids:
        b = base.get(uid)
        o = ours.get(uid)
        t = theirs.get(uid)

        if o == t:
            if o is not None:
                merged[uid] = dict(o)
            continue

        if o == b:
            # Theirs changed; respect human lock on base/ours if theirs tries to alter or delete
            if b is not None and bool(b.get("locked", False)):
                conflicts.append(
                    MergeConflict(
                        entity_uuid=uid,
                        reason="LOCKED_ENTITY_CONFLICT",
                        violet_ghost=True,
                        base=b,
                        ours=o,
                        theirs=t,
                    )
                )
                merged[uid] = dict(b)
            elif t is not None:
                merged[uid] = dict(t)
            continue

        if t == b:
            # Ours changed only
            if b is not None and bool(b.get("locked", False)) and o is None:
                conflicts.append(
                    MergeConflict(
                        entity_uuid=uid,
                        reason="LOCKED_ENTITY_DELETE_CONFLICT",
                        violet_ghost=True,
                        base=b,
                        ours=o,
                        theirs=t,
                    )
                )
                merged[uid] = dict(b)
            elif o is not None:
                merged[uid] = dict(o)
            continue

        # Both modified or delete-vs-modify divergence -> halt with conflict record
        locked_any = any(bool(item.get("locked", False)) for item in (b, o, t) if item is not None)
        conflicts.append(
            MergeConflict(
                entity_uuid=uid,
                reason="LOCKED_ENTITY_CONFLICT" if locked_any else "DIVERGENT_ENTITY_EDIT",
                violet_ghost=locked_any,
                base=b,
                ours=o,
                theirs=t,
            )
        )
        keeper = o if (o is not None and bool(o.get("locked", False))) else (b if b is not None else o)
        if keeper is not None:
            merged[uid] = dict(keeper)

    return ThreeWayMergeResult(ok=len(conflicts) == 0, merged=merged, conflicts=conflicts)


def bump_hw_semver(current: str, bump_kind: str) -> str:
    """Apply strict Hardware SemVer bump (major|minor|patch)."""
    m = _SEMVER_RE.match(current.strip())
    if not m:
        raise ValueError(f"INVALID_SCHEMA: malformed Hardware SemVer '{current}'")
    major, minor, patch = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if bump_kind == "major":
        return f"{major + 1}.0.0"
    if bump_kind == "minor":
        return f"{major}.{minor + 1}.0"
    if bump_kind == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"INVALID_SCHEMA: unknown bump kind '{bump_kind}'")


def _is_vdz_excluded(rel_posix: str, basename: str) -> bool:
    if any(rel_posix.startswith(prefix) for prefix in VDZ_EXCLUDED_PREFIXES):
        return True
    if rel_posix.startswith(".vajra/") and basename in VDZ_EXCLUDED_BASENAMES:
        return True
    return False


def _validate_archive_rel_path(rel: str) -> pathlib.PurePosixPath:
    if not rel or rel.startswith(("/", "\\")) or _WIN_DRIVE_RE.match(rel) or "\\" in rel or "\x00" in rel:
        raise ValueError(f"SYMLINK_ESCAPE: unsafe .vdz path '{rel}'")
    pure = pathlib.PurePosixPath(rel)
    if any(part in ("..", "", ".") for part in pure.parts):
        raise ValueError(f"SYMLINK_ESCAPE: traversal segment in .vdz path '{rel}'")
    return pure


def pack_vdz(
    project_dir: pathlib.Path,
    out_vdz: pathlib.Path,
    *,
    vd_version: str = "0.0.8",
) -> dict[str, Any]:
    """Create a deterministic, lossless .vdz archive excluding rebuildable caches and fab/out/."""
    root = project_dir.resolve()
    out_path = out_vdz.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    files_manifest: list[dict[str, Any]] = []

    entries: list[tuple[str, pathlib.Path]] = []
    for p in root.rglob("*"):
        if p.is_symlink():
            if not _is_within(p, root):
                raise ValueError(f"SYMLINK_ESCAPE: symlink escapes project root: {p}")
            continue
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if _is_vdz_excluded(rel, p.name):
            continue
        entries.append((rel, p))
    entries.sort(key=lambda item: item[0])

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel, p in entries:
            raw = p.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            zi = zipfile.ZipInfo(filename=rel, date_time=FIXED_ZIP_DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, raw)
            files_manifest.append({"path": rel, "bytes": len(raw), "sha256": sha})
        manifest = {
            "format": "vdz.v2",
            "vd_version": vd_version,
            "files": files_manifest,
        }
        mzi = zipfile.ZipInfo(filename="vdz_manifest.json", date_time=FIXED_ZIP_DATE)
        mzi.compress_type = zipfile.ZIP_DEFLATED
        mzi.external_attr = 0o644 << 16
        zf.writestr(mzi, json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    return {
        "ok": True,
        "vdz_path": str(out_path),
        "vdz_sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
        "file_count": len(files_manifest),
    }


def unpack_vdz(
    vdz_path: pathlib.Path,
    dest_dir: pathlib.Path,
    *,
    max_file_bytes: int = DEFAULT_MAX_VDZ_FILE_BYTES,
    max_total_bytes: int = DEFAULT_MAX_VDZ_TOTAL_BYTES,
) -> dict[str, Any]:
    """Safely extract and verify a .vdz bundle rejecting traversal, extra files, bombs, and tampering."""
    dest = dest_dir.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    total_written = 0

    with zipfile.ZipFile(vdz_path, "r") as zf:
        names = zf.namelist()
        if "vdz_manifest.json" not in names:
            raise ValueError("INVALID_SCHEMA: missing vdz_manifest.json")
        manifest = json.loads(zf.read("vdz_manifest.json").decode("utf-8"))
        manifest_files = manifest.get("files")
        if not isinstance(manifest_files, list):
            raise ValueError("INVALID_SCHEMA: vdz_manifest.json files must be a list")

        expected_names = {"vdz_manifest.json"}
        for entry in manifest_files:
            rel = str(entry["path"])
            _validate_archive_rel_path(rel)
            expected_names.add(rel)

        extras = set(names) - expected_names
        if extras:
            raise ValueError(f"INVALID_SCHEMA: unmanifested archive entries: {sorted(extras)}")

        for entry in manifest_files:
            rel = str(entry["path"])
            pure = _validate_archive_rel_path(rel)
            info = zf.getinfo(rel)
            if info.file_size > max_file_bytes:
                raise ValueError(f"INVALID_SCHEMA: .vdz entry exceeds max_file_bytes: {rel}")
            raw = zf.read(rel)
            if len(raw) > max_file_bytes:
                raise ValueError(f"INVALID_SCHEMA: .vdz decoded entry exceeds max_file_bytes: {rel}")
            total_written += len(raw)
            if total_written > max_total_bytes:
                raise ValueError("INVALID_SCHEMA: .vdz archive exceeds max_total_bytes")
            actual_sha = hashlib.sha256(raw).hexdigest()
            if actual_sha != str(entry["sha256"]):
                raise ValueError(f"SHA256_MISMATCH: checksum mismatch for {rel}")
            target = (dest / pathlib.Path(*pure.parts)).resolve()
            if not _is_within(target, dest):
                raise ValueError(f"SYMLINK_ESCAPE: extraction target escaped destination: {rel}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)

    return {
        "ok": True,
        "file_count": len(manifest_files),
        "vd_version": manifest.get("vd_version"),
        "total_bytes": total_written,
    }
