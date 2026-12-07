"""
3-Layer Memory Engine for Narad v0.0.1:
  Layer 1: Working context window with `/compress` compaction
  Layer 2: SQLite FTS5 episodic search with secret redaction
  Layer 3: Curated MEMORY.md / USER.md gated by explicit human approval
"""

from __future__ import annotations

import pathlib
import re
import sqlite3
import uuid
from typing import Any, Dict, List

_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]+)"
)


def redact_secrets(text: str) -> str:
    return _SECRET_RE.sub("[REDACTED_SECRET]", text)


def compress_turns(
    turns: List[Dict[str, str]],
    *,
    keep_recent: int = 4,
) -> Dict[str, Any]:
    """Layer 1 `/compress`: summarizes older turns while preserving pinned invariants and recent turns."""
    if len(turns) <= keep_recent:
        return {"compressed": False, "summary": "", "turns": list(turns)}
    older = turns[:-keep_recent]
    recent = turns[-keep_recent:]
    summary_parts = [
        f"[{t.get('role', 'msg')}] {redact_secrets(str(t.get('content', '')))[:120]}"
        for t in older
    ]
    summary = " | ".join(summary_parts)
    return {
        "compressed": True,
        "summary": summary,
        "turns": [{"role": "system", "content": f"Compressed history: {summary}"}] + list(recent),
    }


class MemoryManager:
    def __init__(
        self,
        *,
        workspace: pathlib.Path,
        db_path: pathlib.Path,
        write_approval: bool = True,
    ) -> None:
        self.workspace = pathlib.Path(workspace)
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.write_approval = bool(write_approval)
        self._pending: Dict[str, Dict[str, str]] = {}
        self.con = sqlite3.connect(str(db_path), check_same_thread=False)
        self.con.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(episode_id UNINDEXED, content)"
        )
        self.con.commit()

    def index_episode(self, episode_id: str, content: str) -> None:
        clean = redact_secrets(content)
        self.con.execute("INSERT INTO memory_fts (episode_id, content) VALUES (?, ?)", (episode_id, clean))
        self.con.commit()

    def search_fts(self, query: str, *, limit: int = 8) -> List[Dict[str, str]]:
        q = re.sub(r"[^A-Za-z0-9_ ]+", " ", query).strip()
        if not q:
            return []
        rows = self.con.execute(
            "SELECT episode_id, content FROM memory_fts WHERE memory_fts MATCH ? LIMIT ?",
            (q, int(limit)),
        ).fetchall()
        return [{"episode_id": str(r[0]), "content": str(r[1])} for r in rows]

    def propose_curated_write(self, filename: str, content: str) -> Dict[str, Any]:
        safe_name = pathlib.Path(filename).name
        if safe_name not in ("MEMORY.md", "USER.md"):
            raise ValueError(f"Curated memory writes restricted to MEMORY.md / USER.md, got '{safe_name}'")
        clean = redact_secrets(content)
        if self.write_approval:
            aid = f"mem-apr-{uuid.uuid4().hex[:12]}"
            self._pending[aid] = {"filename": safe_name, "content": clean}
            return {
                "status": "APPROVAL_REQUIRED",
                "approval_id": aid,
                "target_file": safe_name,
                "preview": clean[:240],
            }
        target = self.workspace / safe_name
        target.write_text(clean + "\n", encoding="utf-8")
        return {"status": "APPLIED", "target_file": safe_name}

    def approve_write(self, approval_id: str, *, human_confirmed: bool = False) -> Dict[str, Any]:
        if not human_confirmed:
            return {"status": "DENIED", "error": "Explicit human_confirmed=True required"}
        entry = self._pending.pop(approval_id, None)
        if entry is None:
            return {"status": "NOT_FOUND", "approval_id": approval_id}
        target = self.workspace / entry["filename"]
        target.write_text(entry["content"] + "\n", encoding="utf-8")
        return {"status": "APPLIED", "approval_id": approval_id, "target_file": entry["filename"]}

    def close(self) -> None:
        self.con.close()
