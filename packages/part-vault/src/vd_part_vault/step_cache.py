"""Sparse 3D STEP model cache fetching only active BOM models."""

from __future__ import annotations

import pathlib
import shutil
from typing import Iterable, List


class StepCache:
    """Resolves and caches only active BOM `.step` files (~5 MB/board vs 5 GB full library)."""

    def __init__(
        self,
        cache_dir: str | pathlib.Path,
        source_roots: Iterable[str | pathlib.Path] = (),
    ) -> None:
        self.cache_dir = pathlib.Path(cache_dir)
        self.source_roots = [pathlib.Path(r) for r in source_roots]
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def verify_step_magic(step_path: pathlib.Path) -> bool:
        if not step_path.is_file():
            return False
        head = step_path.read_bytes()[:64]
        return b"ISO-10303-21;" in head

    def resolve_project_steps(self, step_rel_paths: Iterable[str]) -> List[pathlib.Path]:
        resolved: List[pathlib.Path] = []
        for raw_rel in step_rel_paths:
            clean_rel = raw_rel.replace("${KICAD10_3DMODEL_DIR}/", "").lstrip("/\\")
            if not clean_rel:
                continue
            cached = (self.cache_dir / clean_rel).resolve()
            if self.cache_dir.resolve() not in cached.parents:
                continue
            if cached.is_file() and self.verify_step_magic(cached):
                resolved.append(cached)
                continue
            for root in self.source_roots:
                src = (root / clean_rel).resolve()
                if root.resolve() in src.parents and src.is_file() and self.verify_step_magic(src):
                    cached.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, cached)
                    resolved.append(cached)
                    break
        return resolved
