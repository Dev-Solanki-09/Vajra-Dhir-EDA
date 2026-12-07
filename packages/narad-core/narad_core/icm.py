"""
ICM-Architect (Interpretable Context Methodology) Engine for Narad v0.0.1.
Implements numbered stage sequencing, nested CONTEXT.md scoping, the 5 ICM
structural forms, and the zero-memory Walk Test validator.
"""

from __future__ import annotations

import pathlib
import re
from typing import Any, Dict, List, Sequence

ICM_FORMS = (
    "pipeline",
    "umbrella",
    "record_library",
    "knowledge_bundle",
    "context_map",
)

_STAGE_DIR_RE = re.compile(r"^(\d{2})_([a-z0-9_-]+)$")


def scaffold_icm_workspace(
    root: pathlib.Path,
    *,
    form: str = "pipeline",
    stages: Sequence[str] = ("spec", "schematic", "layout", "verify", "signoff"),
    goal: str = "Hardware engineering workflow",
) -> Dict[str, Any]:
    """Scaffolds a numbered ICM-compliant folder hierarchy with scoped CONTEXT.md files."""
    if form not in ICM_FORMS:
        raise ValueError(f"Unsupported ICM form '{form}'. Expected one of {ICM_FORMS}")
    root_path = pathlib.Path(root)
    root_path.mkdir(parents=True, exist_ok=True)

    stage_dirs: List[str] = []
    index_lines = [
        f"# ICM Workspace ({form})",
        "",
        f"Goal: {goal}",
        "",
        "## Stages",
    ]
    for idx, raw_name in enumerate(stages, start=1):
        slug = re.sub(r"[^a-z0-9_-]+", "_", raw_name.strip().lower()).strip("_") or f"stage_{idx}"
        dir_name = f"{idx:02d}_{slug}"
        stage_dirs.append(dir_name)
        sdir = root_path / dir_name
        sdir.mkdir(parents=True, exist_ok=True)
        prev_ref = stage_dirs[idx - 2] if idx > 1 else "ROOT"
        ctx_text = (
            f"# Stage {dir_name}\n\n"
            f"- Form: `{form}`\n"
            f"- Previous: `{prev_ref}`\n"
            f"- Goal: {goal}\n\n"
            "## Local Scope\n"
            f"Execute stage `{slug}` strictly using artifacts in `./` and upstream `{prev_ref}`.\n"
        )
        (sdir / "CONTEXT.md").write_text(ctx_text, encoding="utf-8")
        index_lines.append(f"- `{dir_name}/CONTEXT.md`")

    (root_path / "INDEX.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")
    return {"root": str(root_path), "form": form, "stages": stage_dirs}


def scoped_context_for_stage(root: pathlib.Path, stage_dir_name: str) -> Dict[str, Any]:
    """Loads ONLY the root INDEX.md and the requested stage's CONTEXT.md (narrow context)."""
    root_path = pathlib.Path(root)
    stage_path = root_path / stage_dir_name / "CONTEXT.md"
    if not stage_path.is_file():
        raise FileNotFoundError(f"Missing ICM stage CONTEXT.md: {stage_path}")
    index_path = root_path / "INDEX.md"
    index_body = index_path.read_text(encoding="utf-8") if index_path.is_file() else ""
    stage_body = stage_path.read_text(encoding="utf-8")
    return {
        "stage": stage_dir_name,
        "index_body": index_body,
        "stage_body": stage_body,
    }


def walk_test(root: pathlib.Path) -> Dict[str, Any]:
    """
    Zero-memory Walk Test validator: verifies an agent with no prior memory can
    navigate INDEX.md and every numbered NN_* stage folder via CONTEXT.md.
    """
    root_path = pathlib.Path(root)
    issues: List[str] = []
    if not (root_path / "INDEX.md").is_file():
        issues.append("Missing root INDEX.md")

    stage_dirs = sorted(
        [p.name for p in root_path.iterdir() if p.is_dir() and _STAGE_DIR_RE.match(p.name)]
    )
    if not stage_dirs:
        issues.append("No numbered NN_<stage> directories found")

    for idx, sname in enumerate(stage_dirs, start=1):
        m = _STAGE_DIR_RE.match(sname)
        if m and int(m.group(1)) != idx:
            issues.append(f"Non-contiguous stage numbering at {sname} (expected {idx:02d}_*)")
        ctx = root_path / sname / "CONTEXT.md"
        if not ctx.is_file() or not ctx.read_text(encoding="utf-8").strip():
            issues.append(f"Missing or empty {sname}/CONTEXT.md")

    return {"passed": len(issues) == 0, "stages": stage_dirs, "issues": issues}
