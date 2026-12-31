"""NARAD Presence Cursor enforcing immediate gesture_active yield, human_locked immunity, and Ctrl+Z undo (S5.03)."""

from __future__ import annotations

import dataclasses
import threading
from typing import Any


class PresenceError(RuntimeError):
    """Fail-closed presence cursor violation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclasses.dataclass(frozen=True)
class EntityPos:
    entity_uuid: str
    x_nm: int
    y_nm: int
    locked: bool = False


@dataclasses.dataclass(frozen=True)
class MoveOutcome:
    applied: bool
    yielded: bool
    reason: str
    entity_uuid: str
    x_nm: int
    y_nm: int


class PresenceCursor:
    """Thread-safe live canvas cursor with integer nm coordinates, gesture yield, lock immunity, and undo."""

    def __init__(self, entities: list[EntityPos] | None = None) -> None:
        self._lock = threading.Lock()
        self._gesture_active = False
        self._focus_uuid: str | None = None
        self._entities: dict[str, EntityPos] = {e.entity_uuid: e for e in (entities or [])}
        self._undo_stack: list[tuple[str, EntityPos, EntityPos]] = []

    def set_gesture_active(self, active: bool) -> None:
        with self._lock:
            self._gesture_active = bool(active)

    def is_gesture_active(self) -> bool:
        with self._lock:
            return self._gesture_active

    def get_entity(self, entity_uuid: str) -> EntityPos:
        with self._lock:
            return self._entities[entity_uuid]

    def agent_move(self, entity_uuid: str, new_x_nm: int, new_y_nm: int) -> MoveOutcome:
        """Attempt an agent mutation on an entity with strict integer-nm, gesture yield, and lock guards."""
        if type(new_x_nm) is not int or type(new_y_nm) is not int:
            raise PresenceError("INVALID_SCHEMA", "PresenceCursor coordinates must be signed integer nm")
        with self._lock:
            if entity_uuid not in self._entities:
                raise PresenceError("INVALID_SCHEMA", f"Unknown entity '{entity_uuid}'")
            ent = self._entities[entity_uuid]
            if ent.locked:
                raise PresenceError("KERNEL_LOCK_VIOLATION", f"Entity {entity_uuid} is human_locked; agent mutation denied")
            if self._gesture_active:
                # Immediately yield to human pointer/drag gesture without mutating state
                return MoveOutcome(
                    applied=False,
                    yielded=True,
                    reason="GESTURE_ACTIVE_YIELD",
                    entity_uuid=entity_uuid,
                    x_nm=ent.x_nm,
                    y_nm=ent.y_nm,
                )
            updated = EntityPos(entity_uuid=entity_uuid, x_nm=new_x_nm, y_nm=new_y_nm, locked=ent.locked)
            self._entities[entity_uuid] = updated
            self._focus_uuid = entity_uuid
            self._undo_stack.append((entity_uuid, ent, updated))
            return MoveOutcome(
                applied=True,
                yielded=False,
                reason="APPLIED",
                entity_uuid=entity_uuid,
                x_nm=updated.x_nm,
                y_nm=updated.y_nm,
            )

    def undo(self) -> EntityPos | None:
        """Single Ctrl+Z restores exact pre-mutation integer nm coordinates."""
        with self._lock:
            if not self._undo_stack:
                return None
            uid, before, _after = self._undo_stack.pop()
            self._entities[uid] = before
            self._focus_uuid = uid
            return before

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "gesture_active": self._gesture_active,
                "focus_uuid": self._focus_uuid,
                "undo_depth": len(self._undo_stack),
                "entities": {
                    k: {"x_nm": v.x_nm, "y_nm": v.y_nm, "locked": v.locked}
                    for k, v in sorted(self._entities.items())
                },
            }
