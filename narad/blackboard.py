"""NARAD Hub-and-Spoke Blackboard, ConflictTicket FSM, M0-M3 modes, 6 backends, FTS5 & RL export (S5.03)."""

from __future__ import annotations

import dataclasses
import enum
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import threading
from typing import Any

import jsonschema

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
TICKET_SCHEMA_PATH = REPO_ROOT / "schemas" / "ticket.schema.json"

CHIEF_ROLE = "chief_architect"
SPECIALIST_ROLES = frozenset(
    {
        "component_sch",
        "analog_pi",
        "layout_route",
        "si_mcad_thermal",
        "fw_twin_hil",
        "npi_fab_compliance",
        "qa_gatekeeper_ro",
    }
)
ALL_ROLES = SPECIALIST_ROLES | {CHIEF_ROLE}
READ_ONLY_ROLES = frozenset({"qa_gatekeeper_ro"})

ALLOWED_COMPUTE_BACKENDS = ("local", "docker", "ssh", "singularity", "daytona", "modal")
SKILL_TIERS = ("L0_DRAFT", "L1_SOLVER_PASSED", "L2_BENCH_PROVEN")

_HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,252}$")
_USER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9._-]{0,63}$")
_CRON_FIELD_RE = re.compile(r"^[0-9*/,?-]+$")
_TICKET_VALIDATOR: jsonschema.Draft202012Validator | None = None


def _get_ticket_validator() -> jsonschema.Draft202012Validator:
    global _TICKET_VALIDATOR
    if _TICKET_VALIDATOR is None:
        schema = json.loads(TICKET_SCHEMA_PATH.read_text(encoding="utf-8"))
        _TICKET_VALIDATOR = jsonschema.Draft202012Validator(schema)
    return _TICKET_VALIDATOR


class BlackboardError(RuntimeError):
    """Fail-closed blackboard, ticket FSM, authority, or memory error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class AuthorityMode(str, enum.Enum):
    M0_OFF = "M0"
    M1_COPILOT = "M1"
    M2_DIRECTOR = "M2"
    M3_AUTOPILOT = "M3"


# Actions paused per authority mode (fail-closed default: unknown action requires human pause).
_M2_PAUSE_ACTIONS = frozenset(
    {
        "arch_power",
        "floorplan_stackup",
        "fab_release",
        "fab_order_payment",
        "git_push",
        "permanent_delete",
        "nda_egress",
    }
)
_M3_PAUSE_ACTIONS = frozenset(
    {
        "fab_order_payment",
        "git_push",
        "permanent_delete",
        "nda_egress",
    }
)
_KNOWN_ACTIONS = _M2_PAUSE_ACTIONS | {
    "read_inspect",
    "run_drc",
    "run_erc",
    "run_spice",
    "place_move_unlocked",
    "route_unlocked",
    "generate_draft_report",
}


def evaluate_authority(mode: AuthorityMode, action: str) -> dict[str, Any]:
    """Determine whether NARAD may execute `action` autonomously or must pause for human sign-off."""
    act = action.strip()
    if mode == AuthorityMode.M0_OFF:
        return {"allowed": False, "pause_required": True, "mode": mode.value, "action": act, "reason": "M0_OFF"}
    if act not in _KNOWN_ACTIONS:
        return {"allowed": False, "pause_required": True, "mode": mode.value, "action": act, "reason": "UNKNOWN_NOT_SAFE"}
    if mode == AuthorityMode.M1_COPILOT:
        read_only = act in ("read_inspect", "run_drc", "run_erc", "run_spice")
        return {
            "allowed": read_only,
            "pause_required": not read_only,
            "mode": mode.value,
            "action": act,
            "reason": "M1_COPILOT_READ_ONLY" if read_only else "M1_REQUIRES_HUMAN",
        }
    if mode == AuthorityMode.M2_DIRECTOR:
        paused = act in _M2_PAUSE_ACTIONS
        return {
            "allowed": not paused,
            "pause_required": paused,
            "mode": mode.value,
            "action": act,
            "reason": "M2_DIRECTOR_GATE" if paused else "M2_AUTO",
        }
    paused = act in _M3_PAUSE_ACTIONS
    return {
        "allowed": not paused,
        "pause_required": paused,
        "mode": mode.value,
        "action": act,
        "reason": "M3_IRREVERSIBLE_GATE" if paused else "M3_AUTO",
    }


def validate_remote_burst_config(
    *,
    backend: str,
    host: str = "",
    user: str = "",
    port: int = 22,
    use_tailscale: bool = False,
    ssh_key_path: str = "",
    password_auth: bool = False,
) -> dict[str, Any]:
    """Validate one of 6 Hermes compute backends + 1-Click Remote SSH/Tailscale Burst security rules."""
    if backend not in ALLOWED_COMPUTE_BACKENDS:
        raise BlackboardError("INVALID_SCHEMA", f"Unsupported compute backend '{backend}' (allowed: {ALLOWED_COMPUTE_BACKENDS})")
    if backend != "ssh":
        return {"ok": True, "backend": backend, "remote_burst": False}
    if password_auth:
        raise BlackboardError("INVALID_SCHEMA", "Password SSH auth forbidden for remote burst; require key-only auth")
    if not _HOST_RE.match(host.strip()):
        raise BlackboardError("INVALID_SCHEMA", f"Invalid SSH/Tailscale hostname: {host!r}")
    if not _USER_RE.match(user.strip()):
        raise BlackboardError("INVALID_SCHEMA", f"Invalid SSH username: {user!r}")
    if not (1 <= int(port) <= 65535):
        raise BlackboardError("INVALID_SCHEMA", f"Invalid SSH port: {port}")
    if not ssh_key_path.strip():
        raise BlackboardError("INVALID_SCHEMA", "ssh_key_path required for key-only SSH/Tailscale burst")
    if use_tailscale and not (host.endswith(".ts.net") or host.startswith("100.")):
        raise BlackboardError("INVALID_SCHEMA", f"Tailscale host must be MagicDNS (*.ts.net) or 100.x CGNAT IP: {host!r}")
    return {
        "ok": True,
        "backend": "ssh",
        "remote_burst": True,
        "host": host.strip(),
        "user": user.strip(),
        "port": int(port),
        "use_tailscale": bool(use_tailscale),
        "key_only": True,
    }


def validate_cron_schedule(expr: str) -> str:
    """Strictly validate a 5-field cron expression for nightly DRC/stock/PCN/HIL sweeps."""
    parts = expr.strip().split()
    if len(parts) != 5 or not all(_CRON_FIELD_RE.match(p) for p in parts):
        raise BlackboardError("INVALID_SCHEMA", f"Invalid 5-field cron expression: {expr!r}")
    return " ".join(parts)


def promote_skill_tier(
    current_tier: str,
    target_tier: str,
    *,
    solver_receipt_sha256: str = "",
    bench_report_sha256: str = "",
) -> str:
    """Enforce L0_DRAFT -> L1_SOLVER_PASSED -> L2_BENCH_PROVEN proof gates."""
    if current_tier not in SKILL_TIERS or target_tier not in SKILL_TIERS:
        raise BlackboardError("INVALID_SCHEMA", f"Unknown skill tier: {current_tier!r} -> {target_tier!r}")
    if target_tier == "L1_SOLVER_PASSED":
        if not re.match(r"^[0-9a-f]{64}$", solver_receipt_sha256):
            raise BlackboardError("INVALID_SCHEMA", "L1_SOLVER_PASSED requires 64-hex solver_receipt_sha256")
        return target_tier
    if target_tier == "L2_BENCH_PROVEN":
        if current_tier != "L1_SOLVER_PASSED":
            raise BlackboardError("INVALID_SCHEMA", "Cannot promote directly to L2_BENCH_PROVEN without L1_SOLVER_PASSED")
        if not re.match(r"^[0-9a-f]{64}$", bench_report_sha256):
            raise BlackboardError("INVALID_SCHEMA", "L2_BENCH_PROVEN requires signed 64-hex bench_report_sha256")
        return target_tier
    return target_tier


def _sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


@dataclasses.dataclass
class ConflictTicket:
    ticket_id: str
    state: str
    owner_role: str
    cycle: int
    summary: str
    artifact_refs: list[str] = dataclasses.field(default_factory=list)
    entity_uuids: list[str] = dataclasses.field(default_factory=list)
    artifact_hashes: dict[str, str] = dataclasses.field(default_factory=dict)
    metric_history: list[float] = dataclasses.field(default_factory=list)
    flat_passes: int = 0
    qa_veto: bool = False
    qa_veto_reason: str = ""
    salvage_snapshot: dict[str, Any] | None = None

    def to_schema_dict(self) -> dict[str, Any]:
        doc = {
            "ticket_id": self.ticket_id,
            "state": self.state,
            "owner_role": self.owner_role,
            "cycle": self.cycle,
            "summary": self.summary,
            "artifact_refs": list(self.artifact_refs),
            "entity_uuids": list(self.entity_uuids),
        }
        _get_ticket_validator().validate(doc)
        return doc


class Blackboard:
    """Thread-safe hub-and-spoke Blackboard enforcing ConflictTicket FSM, write-locks, and human-lock immunity."""

    def __init__(self, artifact_root: pathlib.Path) -> None:
        self._artifact_root = pathlib.Path(os.path.realpath(str(artifact_root)))
        self._artifact_root.mkdir(parents=True, exist_ok=True)
        self._tickets: dict[str, ConflictTicket] = {}
        self._human_locked_uuids: set[str] = set()
        self._entity_claims: dict[str, str] = {}
        self._lock = threading.Lock()

    def set_human_lock(self, entity_uuid: str, *, locked: bool = True) -> None:
        with self._lock:
            if locked:
                self._human_locked_uuids.add(entity_uuid)
            else:
                self._human_locked_uuids.discard(entity_uuid)

    def _jail_artifact(self, ref: str) -> pathlib.Path:
        raw = pathlib.Path(ref)
        cand = raw if raw.is_absolute() else (self._artifact_root / raw)
        real = pathlib.Path(os.path.realpath(str(cand)))
        try:
            real.relative_to(self._artifact_root)
        except ValueError as exc:
            raise BlackboardError("SYMLINK_ESCAPE", f"Artifact '{real}' escapes root '{self._artifact_root}'") from exc
        if not real.is_file() or real.stat().st_size == 0:
            raise BlackboardError("INVALID_SCHEMA", f"Artifact missing or empty: {real}")
        return real

    def open_ticket(
        self,
        *,
        ticket_id: str,
        owner_role: str,
        summary: str,
        entity_uuids: list[str] | None = None,
    ) -> ConflictTicket:
        if owner_role not in ALL_ROLES:
            raise BlackboardError("INVALID_SCHEMA", f"Unknown blackboard role '{owner_role}'")
        with self._lock:
            if ticket_id in self._tickets:
                raise BlackboardError("INVALID_SCHEMA", f"Duplicate ticket_id '{ticket_id}'")
            t = ConflictTicket(
                ticket_id=ticket_id,
                state="OPEN",
                owner_role=owner_role,
                cycle=0,
                summary=summary,
                entity_uuids=list(entity_uuids or []),
            )
            t.to_schema_dict()
            self._tickets[ticket_id] = t
            return t

    def claim_ticket(self, ticket_id: str, role: str) -> ConflictTicket:
        if role not in ALL_ROLES:
            raise BlackboardError("INVALID_SCHEMA", f"Unknown role '{role}'")
        with self._lock:
            t = self._tickets[ticket_id]
            if t.state != "OPEN":
                raise BlackboardError("INVALID_SCHEMA", f"Cannot claim ticket in state '{t.state}'")
            # Read-only QA Gatekeeper cannot claim mutable entity tickets
            if role in READ_ONLY_ROLES and t.entity_uuids:
                raise BlackboardError("FORBIDDEN_PRINCIPAL", "qa_gatekeeper_ro is strictly read-only and cannot claim write tickets")
            for uid in t.entity_uuids:
                if uid in self._human_locked_uuids:
                    raise BlackboardError("KERNEL_LOCK_VIOLATION", f"Entity {uid} is human_locked and cannot be claimed by '{role}'")
                existing = self._entity_claims.get(uid)
                if existing is not None and existing != ticket_id:
                    raise BlackboardError("MERGE_CONFLICT", f"Entity {uid} already claimed by ticket '{existing}'")
            for uid in t.entity_uuids:
                self._entity_claims[uid] = ticket_id
            t.owner_role = role
            t.state = "CLAIMED"
            t.to_schema_dict()
            return t

    def attach_artifact(
        self,
        ticket_id: str,
        artifact_ref: str,
        *,
        metric_score: float | None = None,
    ) -> ConflictTicket:
        jailed = self._jail_artifact(artifact_ref)
        digest = _sha256_file(jailed)
        with self._lock:
            t = self._tickets[ticket_id]
            if t.state not in ("CLAIMED", "ARTIFACT_ATTACHED"):
                raise BlackboardError("INVALID_SCHEMA", f"Cannot attach artifact in state '{t.state}'")
            if t.cycle >= 5:
                raise BlackboardError("INVALID_SCHEMA", f"Ticket '{ticket_id}' exceeded max 5 cycles")
            t.cycle += 1

            # Stall detection: 2 consecutive flat passes (same metric OR same artifact SHA-256)
            is_flat = False
            if t.artifact_hashes and digest in t.artifact_hashes.values():
                is_flat = True
            if metric_score is not None and t.metric_history and metric_score == t.metric_history[-1]:
                is_flat = True
            t.flat_passes = (t.flat_passes + 1) if is_flat else 0

            rel = jailed.relative_to(self._artifact_root).as_posix()
            if rel not in t.artifact_refs:
                t.artifact_refs.append(rel)
            t.artifact_hashes[rel] = digest
            if metric_score is not None:
                t.metric_history.append(float(metric_score))

            if t.flat_passes >= 2:
                t.state = "STALLED_ESCALATED"
                t.salvage_snapshot = {
                    "ticket_id": t.ticket_id,
                    "cycle": t.cycle,
                    "last_artifacts": dict(t.artifact_hashes),
                    "metric_history": list(t.metric_history),
                    "reason": "TWO_CONSECUTIVE_FLAT_PASSES",
                }
                for uid in t.entity_uuids:
                    if self._entity_claims.get(uid) == ticket_id:
                        del self._entity_claims[uid]
            else:
                t.state = "ARTIFACT_ATTACHED"
            t.to_schema_dict()
            return t

    def record_qa_veto(self, ticket_id: str, role: str, reason: str) -> ConflictTicket:
        if role != "qa_gatekeeper_ro":
            raise BlackboardError("FORBIDDEN_PRINCIPAL", "Only qa_gatekeeper_ro may issue merge veto")
        with self._lock:
            t = self._tickets[ticket_id]
            t.qa_veto = True
            t.qa_veto_reason = reason.strip() or "QA veto"
            return t

    def clear_qa_veto(self, ticket_id: str, role: str) -> ConflictTicket:
        if role != "qa_gatekeeper_ro":
            raise BlackboardError("FORBIDDEN_PRINCIPAL", "Only qa_gatekeeper_ro may lift merge veto")
        with self._lock:
            t = self._tickets[ticket_id]
            t.qa_veto = False
            t.qa_veto_reason = ""
            return t

    def verify_ticket(self, ticket_id: str) -> ConflictTicket:
        with self._lock:
            t = self._tickets[ticket_id]
            if t.state != "ARTIFACT_ATTACHED":
                raise BlackboardError("INVALID_SCHEMA", f"Cannot verify ticket in state '{t.state}' (artifact required)")
            if not t.artifact_refs:
                raise BlackboardError("INVALID_SCHEMA", "Artifact-only verify: at least one verified artifact required")
            # Re-verify every artifact still exists and matches recorded SHA-256
            for rel in t.artifact_refs:
                p = self._jail_artifact(rel)
                if _sha256_file(p) != t.artifact_hashes.get(rel):
                    raise BlackboardError("INVALID_SCHEMA", f"Artifact tampered after attach: {rel}")
            t.state = "VERIFIED"
            t.to_schema_dict()
            return t

    def close_ticket(self, ticket_id: str) -> ConflictTicket:
        with self._lock:
            t = self._tickets[ticket_id]
            if t.state != "VERIFIED":
                raise BlackboardError("INVALID_SCHEMA", f"Artifact-only close: ticket must be VERIFIED (got '{t.state}')")
            if t.qa_veto:
                raise BlackboardError("FORBIDDEN_PRINCIPAL", f"Blocked by qa_gatekeeper_ro veto: {t.qa_veto_reason}")
            t.state = "CLOSED"
            for uid in t.entity_uuids:
                if self._entity_claims.get(uid) == ticket_id:
                    del self._entity_claims[uid]
            t.to_schema_dict()
            return t


class BlackboardMemoryFTS:
    """Real SQLite FTS5 partitioned memory: immutable standards vs mutable project ADRs."""

    def __init__(self, db_path: pathlib.Path) -> None:
        self._db_path = pathlib.Path(db_path).resolve()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path))
        try:
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(doc_id, partition, title, body)"
            )
            conn.commit()
        finally:
            conn.close()

    def add_entry(self, doc_id: str, partition: str, title: str, body: str) -> None:
        if partition not in ("immutable_standards", "project_adrs"):
            raise BlackboardError("INVALID_SCHEMA", f"Invalid memory partition '{partition}'")
        conn = sqlite3.connect(str(self._db_path))
        try:
            existing = conn.execute(
                "SELECT partition FROM memory_fts WHERE doc_id = ?", (doc_id,)
            ).fetchone()
            if existing is not None and existing[0] == "immutable_standards":
                raise BlackboardError("KERNEL_LOCK_VIOLATION", f"Standard '{doc_id}' is immutable")
            if existing is not None:
                conn.execute("DELETE FROM memory_fts WHERE doc_id = ?", (doc_id,))
            conn.execute(
                "INSERT INTO memory_fts (doc_id, partition, title, body) VALUES (?, ?, ?, ?)",
                (doc_id, partition, title, body),
            )
            conn.commit()
        finally:
            conn.close()

    def search(self, query: str, *, partition: str | None = None) -> list[dict[str, str]]:
        conn = sqlite3.connect(f"file:{self._db_path.as_posix()}?mode=ro", uri=True)
        try:
            if partition:
                rows = conn.execute(
                    "SELECT doc_id, partition, title, body FROM memory_fts WHERE memory_fts MATCH ? AND partition = ?",
                    (query, partition),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT doc_id, partition, title, body FROM memory_fts WHERE memory_fts MATCH ?",
                    (query,),
                ).fetchall()
            return [
                {"doc_id": r[0], "partition": r[1], "title": r[2], "body": r[3]}
                for r in rows
            ]
        finally:
            conn.close()


def append_rl_trajectory(
    jsonl_path: pathlib.Path,
    *,
    episode_id: str,
    step: int,
    action: str,
    reward: float,
    x_nm: int,
    y_nm: int,
    secret_to_redact: str | None = None,
) -> dict[str, Any]:
    """Append deterministic integer-nm RL trajectory record with SHA-256 digest."""
    if type(x_nm) is not int or type(y_nm) is not int:
        raise BlackboardError("INVALID_SCHEMA", "RL trajectory coordinates must be integer nm")
    clean_action = action.replace(secret_to_redact, "[REDACTED]") if secret_to_redact else action
    record = {
        "episode_id": episode_id,
        "step": int(step),
        "action": clean_action,
        "reward": float(reward),
        "x_nm": x_nm,
        "y_nm": y_nm,
    }
    raw = json.dumps(record, sort_keys=True, separators=(",", ":"))
    record["sha256"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")
    return record
