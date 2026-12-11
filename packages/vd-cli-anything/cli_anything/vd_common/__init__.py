"""Shared PEP-420 harness runtime utilities for Vajra-Dhīr CLI-Anything packages."""

from __future__ import annotations

from .repl_skin import build_repl_prompt, common_cli_options, run_repl
from .trajectory import append_trajectory, read_trajectory
from .vd_context_packer import (
    DEFAULT_MAX_TOKENS,
    estimate_tokens,
    pack_board_summary,
    pack_neighborhood_5mm,
    pack_rev_diff,
    pack_subsystem,
)
from .vd_harness_guard import StructuredRecoveryHint, VdGuardContext

__all__ = [
    "DEFAULT_MAX_TOKENS",
    "StructuredRecoveryHint",
    "VdGuardContext",
    "append_trajectory",
    "build_repl_prompt",
    "common_cli_options",
    "estimate_tokens",
    "pack_board_summary",
    "pack_neighborhood_5mm",
    "pack_rev_diff",
    "pack_subsystem",
    "read_trajectory",
    "run_repl",
]
