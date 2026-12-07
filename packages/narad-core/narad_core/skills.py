"""
Progressive `agentskills.io` SKILL.md Registry for Narad v0.0.1.
Loads metadata index first, injects full SKILL.md bodies on demand, and gates
all SKILL.md mutations behind explicit human write approval.
"""

from __future__ import annotations

import pathlib
import re
import uuid
from typing import Any, Dict, List, Optional, Sequence


def _parse_frontmatter(raw: str) -> tuple[Dict[str, str], str]:
    text = raw.lstrip("\ufeff")
    if not text.startswith("---"):
        return {}, text
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, flags=re.DOTALL)
    if not m:
        return {}, text
    meta: Dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.strip().startswith("#"):
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    return meta, m.group(2).strip()


class SkillRegistry:
    def __init__(self, *, roots: Sequence[pathlib.Path], write_approval: bool = True) -> None:
        self.roots = [pathlib.Path(r) for r in roots]
        self.write_approval = bool(write_approval)
        self._pending: Dict[str, Dict[str, Any]] = {}

    def list_index(self) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        seen: set[str] = set()
        for root in self.roots:
            if not root.is_dir():
                continue
            for md in sorted(root.glob("*/SKILL.md")):
                meta, body = _parse_frontmatter(md.read_text(encoding="utf-8", errors="replace"))
                sid = meta.get("name") or md.parent.name
                if sid in seen:
                    continue
                seen.add(sid)
                out.append({
                    "id": sid,
                    "description": meta.get("description") or body[:160],
                    "path": str(md),
                })
        return out

    def load_body(self, skill_id: str) -> Optional[str]:
        for item in self.list_index():
            if item["id"] == skill_id:
                _, body = _parse_frontmatter(pathlib.Path(item["path"]).read_text(encoding="utf-8", errors="replace"))
                return body
        return None

    def propose_skill_write(self, skill_id: str, markdown: str) -> Dict[str, Any]:
        slug = re.sub(r"[^a-z0-9_-]+", "-", skill_id.strip().lower()).strip("-")
        if not slug:
            raise ValueError("Invalid skill_id")
        target_root = self.roots[0]
        target_file = target_root / slug / "SKILL.md"
        if self.write_approval:
            aid = f"skill-apr-{uuid.uuid4().hex[:12]}"
            self._pending[aid] = {"target": target_file, "markdown": markdown}
            return {
                "status": "APPROVAL_REQUIRED",
                "approval_id": aid,
                "skill_id": slug,
                "target_path": str(target_file),
            }
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(markdown, encoding="utf-8")
        return {"status": "APPLIED", "skill_id": slug, "target_path": str(target_file)}

    def approve_skill_write(self, approval_id: str, *, human_confirmed: bool = False) -> Dict[str, Any]:
        if not human_confirmed:
            return {"status": "DENIED", "error": "Explicit human_confirmed=True required"}
        entry = self._pending.pop(approval_id, None)
        if entry is None:
            return {"status": "NOT_FOUND", "approval_id": approval_id}
        target: pathlib.Path = entry["target"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(entry["markdown"], encoding="utf-8")
        return {"status": "APPLIED", "approval_id": approval_id, "target_path": str(target)}
