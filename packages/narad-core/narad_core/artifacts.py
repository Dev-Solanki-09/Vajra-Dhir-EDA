"""
Structured Artifacts & Google-Docs-Style Inline Comments for Narad v0.0.1.
Inline comments steer the next Narad agent turn without mutating locked HW-IR.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import OrderedDict
from typing import Any, Dict, List, Optional

MAX_ARTIFACTS = 128


class ArtifactStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: OrderedDict[str, Dict[str, Any]] = OrderedDict()

    def create(self, *, title: str, kind: str = "plan", content: str = "") -> Dict[str, Any]:
        aid = f"art-{uuid.uuid4().hex[:12]}"
        rec = {
            "artifact_id": aid,
            "title": str(title).strip() or "Untitled Artifact",
            "kind": str(kind).strip() or "plan",
            "content": str(content),
            "comments": [],
            "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        with self._lock:
            self._items[aid] = rec
            while len(self._items) > MAX_ARTIFACTS:
                self._items.popitem(last=False)
        return dict(rec)

    def add_comment(self, artifact_id: str, *, anchor: str, author: str, comment: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            rec = self._items.get(artifact_id)
            if rec is None:
                return None
            rec["comments"].append({
                "comment_id": f"cmt-{uuid.uuid4().hex[:8]}",
                "anchor": str(anchor or "doc"),
                "author": str(author or "engineer"),
                "comment": str(comment),
                "resolved": False,
                "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            })
            return dict(rec)

    def list_all(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(v) for v in self._items.values()]

    def get(self, artifact_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            rec = self._items.get(artifact_id)
            return dict(rec) if rec is not None else None
