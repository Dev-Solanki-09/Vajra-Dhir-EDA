"""M-ACT-10 TDD Suite: Narad Agent v0.0.1 (hermes-agent + icm-architect hybrid)."""

from __future__ import annotations

import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_NARAD_PARENT = _ROOT / "packages" / "narad-core"
if str(_NARAD_PARENT) not in sys.path:
    sys.path.insert(0, str(_NARAD_PARENT))


def test_narad_version_and_notice() -> None:
    import narad_core

    assert narad_core.__version__ == "0.0.1"
    notice = (_NARAD_PARENT / "NOTICE").read_text(encoding="utf-8")
    assert "hermes-agent" in notice
    assert "icm-architect" in notice


def test_memory_and_skill_writes_pause_for_human_approval(tmp_path: pathlib.Path) -> None:
    from narad_core.memory import MemoryManager
    from narad_core.skills import SkillRegistry

    mem = MemoryManager(workspace=tmp_path, db_path=tmp_path / "mem.db", write_approval=True)
    res = mem.propose_curated_write("MEMORY.md", "Use 4-layer JLCPCB 7628 stackup")
    assert res["status"] == "APPROVAL_REQUIRED"
    assert not (tmp_path / "MEMORY.md").exists()

    # Approving commits the write
    approved = mem.approve_write(res["approval_id"], human_confirmed=True)
    assert approved["status"] == "APPLIED"
    assert "7628" in (tmp_path / "MEMORY.md").read_text(encoding="utf-8")

    # FTS5 indexing redacts secrets
    mem.index_episode("ep1", "User key sk-proj-1234567890abcdefghijklmnop for buck design")
    hits = mem.search_fts("buck")
    assert len(hits) == 1
    assert "sk-proj-" not in hits[0]["content"]

    skills = SkillRegistry(roots=[tmp_path / "skills"], write_approval=True)
    s_res = skills.propose_skill_write("buck-check", "---\nname: buck-check\n---\nCheck SW node.")
    assert s_res["status"] == "APPROVAL_REQUIRED"
    assert not (tmp_path / "skills" / "buck-check" / "SKILL.md").exists()


def test_loop_oscillation_detector_and_budget_cap(tmp_path: pathlib.Path) -> None:
    from narad_core.loop import NaradLoop, ToolCall

    budget_file = tmp_path / "budget.json"
    budget_file.write_text('{"limits": {"session_cost_cap_usd": 0.05, "per_turn_cost_cap_usd": 0.05}}', encoding="utf-8")

    calls = 0

    def _exec(tc: ToolCall) -> dict:
        nonlocal calls
        calls += 1
        return {"ok": True, "echo": tc.name}

    loop = NaradLoop(max_turns=8, budget_path=budget_file)
    # 3 identical tool calls -> oscillation halt
    out = loop.run_tool_sequence(
        [ToolCall("hw_inspect", {"refdes": "U2"})] * 5,
        executor=_exec,
    )
    assert out["status"] == "OSCILLATION_DETECTED"
    assert calls < 5

    # Budget exceeded pre-call halt
    out_b = loop.run_tool_sequence(
        [ToolCall("hw_inspect", {"refdes": "U1"})],
        executor=_exec,
        estimated_cost_usd=0.10,
    )
    assert out_b["status"] == "BUDGET_EXCEEDED"


def test_icm_architect_scaffold_scoped_context_and_walk_test(tmp_path: pathlib.Path) -> None:
    from narad_core.icm import scaffold_icm_workspace, scoped_context_for_stage, walk_test

    ws = tmp_path / "icm_ws"
    scaffold_icm_workspace(
        ws,
        form="pipeline",
        stages=["spec", "schematic", "layout", "verify"],
        goal="Design USB-C PD 12V->3.3V Buck",
    )
    assert (ws / "01_spec" / "CONTEXT.md").is_file()
    assert (ws / "04_verify" / "CONTEXT.md").is_file()

    wt = walk_test(ws)
    assert wt["passed"] is True
    assert len(wt["stages"]) == 4

    ctx = scoped_context_for_stage(ws, "02_schematic")
    assert "02_schematic" in ctx["stage"]
    assert "04_verify" not in ctx["stage_body"]

    # Break walk test by removing a stage CONTEXT.md
    (ws / "03_layout" / "CONTEXT.md").unlink()
    wt_bad = walk_test(ws)
    assert wt_bad["passed"] is False


def test_airgap_provider_routing_and_isolated_subagent() -> None:
    from narad_core.providers import route_provider
    from narad_core.subagents import delegate_task

    with pytest.raises(PermissionError, match="NDA_AIRGAP_VIOLATION"):
        route_provider(dlp_tier="NDA_AIRGAPPED", provider="openai", base_url="https://api.openai.com/v1")

    local = route_provider(dlp_tier="NDA_AIRGAPPED", provider="ollama")
    assert local["endpoint"] == "http://127.0.0.1:11434"

    sub = delegate_task(
        role="verification_agent",
        task="Run offline DRC",
        depth=1,
        max_depth=2,
        runner=lambda r, t: {"ok": True, "role": r, "summary": t},
    )
    assert sub["ok"] is True and sub["role"] == "verification_agent"
    with pytest.raises(RecursionError):
        delegate_task(role="verification_agent", task="Too deep", depth=3, max_depth=2, runner=lambda r, t: {})
