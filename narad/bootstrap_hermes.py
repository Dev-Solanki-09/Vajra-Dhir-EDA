"""Isolation, pinning, config rendering, and integrity checks for unmodified hermes-agent v1.1.2."""

from __future__ import annotations

import dataclasses
import os
import pathlib
import re
import shutil
import subprocess
from typing import Any

from . import (
    PINNED_HERMES_COMMIT,
    PINNED_HERMES_REPO,
    PINNED_HERMES_TAG,
    PINNED_HERMES_VERSION,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
NARAD_DIR = pathlib.Path(__file__).resolve().parent
CONFIG_TEMPLATE_PATH = NARAD_DIR / "config.template.yaml"
SKIN_SOURCE_PATH = NARAD_DIR / "skin" / "vajra-darkroom.yaml"
SOUL_SOURCE_PATH = NARAD_DIR / "prompts" / "SOUL.md"
THIRD_PARTY_NOTICES_PATH = REPO_ROOT / "THIRD_PARTY_NOTICES.txt"

ALLOWED_COMPUTE_BACKENDS = frozenset({"local", "docker", "ssh", "singularity", "daytona", "modal"})
ALLOWED_PROVIDERS = frozenset({"ollama", "lmstudio", "openai", "anthropic", "gemini", "openrouter", "offline"})
_PINNED_TAG_RE = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


class NaradError(RuntimeError):
    """Fail-closed NARAD isolation, pin-integrity, or policy violation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclasses.dataclass(frozen=True)
class NaradPaths:
    vajra_home: pathlib.Path
    hermes_home: pathlib.Path
    hermes_source_dir: pathlib.Path
    narad_venv_dir: pathlib.Path
    narad_venv_python: pathlib.Path
    narad_venv_hermes: pathlib.Path


def _default_user_hermes_home() -> pathlib.Path:
    return (pathlib.Path.home() / ".hermes").expanduser().resolve()


def resolve_vajra_home(explicit: pathlib.Path | None = None) -> pathlib.Path:
    if explicit is not None:
        return explicit.expanduser().resolve()
    env_home = os.environ.get("VAJRA_HOME", "").strip()
    if env_home:
        return pathlib.Path(env_home).expanduser().resolve()
    portable = REPO_ROOT / ".vd-portable"
    if portable.is_dir():
        return portable.resolve()
    return (pathlib.Path.home() / ".vajra").expanduser().resolve()


def resolve_hermes_home(
    *,
    vajra_home: pathlib.Path | None = None,
    explicit_hermes_home: pathlib.Path | None = None,
) -> pathlib.Path:
    """Resolve isolated HERMES_HOME and strictly forbid touching user's ~/.hermes/."""
    user_hermes = _default_user_hermes_home()
    if explicit_hermes_home is not None:
        candidate = explicit_hermes_home.expanduser().resolve()
    else:
        v_home = resolve_vajra_home(vajra_home)
        candidate = (v_home / "narad").resolve()

    if candidate == user_hermes or _is_within(candidate, user_hermes):
        raise NaradError(
            "HOME_ISOLATION_VIOLATION",
            f"Refusing to point HERMES_HOME at user's ~/.hermes/ ({candidate})",
        )
    return candidate


def _is_within(child: pathlib.Path, parent: pathlib.Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def resolve_narad_paths(
    *,
    repo_root: pathlib.Path = REPO_ROOT,
    vajra_home: pathlib.Path | None = None,
    explicit_hermes_home: pathlib.Path | None = None,
) -> NaradPaths:
    v_home = resolve_vajra_home(vajra_home)
    h_home = resolve_hermes_home(vajra_home=v_home, explicit_hermes_home=explicit_hermes_home)

    src_candidates = [
        repo_root / ".vd-runtime" / "sources" / "hermes-agent",
        v_home / "engines" / "sources" / "hermes-agent",
    ]
    src_dir = next((p.resolve() for p in src_candidates if p.is_dir()), src_candidates[0].resolve())

    venv_candidates = [
        repo_root / ".vd-runtime" / "narad-venv",
        v_home / "engines" / "narad-venv",
    ]
    venv_dir = next((p.resolve() for p in venv_candidates if p.is_dir()), venv_candidates[0].resolve())

    if os.name == "nt":
        py_bin = venv_dir / "Scripts" / "python.exe"
        hermes_bin = venv_dir / "Scripts" / "hermes.exe"
    else:
        py_bin = venv_dir / "bin" / "python"
        hermes_bin = venv_dir / "bin" / "hermes"

    return NaradPaths(
        vajra_home=v_home,
        hermes_home=h_home,
        hermes_source_dir=src_dir,
        narad_venv_dir=venv_dir,
        narad_venv_python=py_bin,
        narad_venv_hermes=hermes_bin,
    )


def apply_isolated_env(
    paths: NaradPaths,
    *,
    base_env: dict[str, str] | None = None,
    nda_airgap: bool = False,
) -> dict[str, str]:
    """Construct subprocess env enforcing isolated HERMES_HOME and optional NDA airgap."""
    env = dict(os.environ if base_env is None else base_env)
    env["VAJRA_HOME"] = str(paths.vajra_home)
    env["HERMES_HOME"] = str(paths.hermes_home)
    env["HERMES_IGNORE_USER_CONFIG"] = "1"
    env["LC_NUMERIC"] = "C"
    env["PYTHONUTF8"] = "1"
    env["ATO_TELEMETRY"] = "0"
    if nda_airgap:
        env["NARAD_NDA_AIRGAP"] = "1"
        env["HERMES_DISABLE_TELEMETRY"] = "1"
    return env


def verify_upstream_checkout(
    source_dir: pathlib.Path,
    *,
    expected_commit: str = PINNED_HERMES_COMMIT,
) -> dict[str, Any]:
    """Verify unmodified upstream hermes-agent checkout is pinned cleanly at expected SHA."""
    if not (source_dir / ".git").exists():
        raise NaradError(
            "ENGINE_UNAVAILABLE",
            f"Unmodified {PINNED_HERMES_REPO} {PINNED_HERMES_TAG} checkout not found at {source_dir}",
        )
    head_proc = subprocess.run(
        ["git", "-C", str(source_dir), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    if head_proc.returncode != 0:
        raise NaradError("ENGINE_CRASHED", f"git rev-parse failed: {head_proc.stderr.strip()}")
    actual_commit = head_proc.stdout.strip()
    if actual_commit != expected_commit:
        raise NaradError(
            "TOOL_VERSION_MISMATCH",
            f"Upstream commit mismatch: expected {expected_commit}, got {actual_commit}",
        )

    status_proc = subprocess.run(
        ["git", "-C", str(source_dir), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    if status_proc.returncode != 0:
        raise NaradError("ENGINE_CRASHED", f"git status failed: {status_proc.stderr.strip()}")
    dirty_lines = [ln for ln in status_proc.stdout.splitlines() if ln.strip()]
    if dirty_lines:
        raise NaradError(
            "UPSTREAM_MODIFIED",
            f"Upstream hermes-agent checkout has {len(dirty_lines)} modified/untracked file(s): {dirty_lines[:5]}",
        )
    return {
        "ok": True,
        "repo": PINNED_HERMES_REPO,
        "tag": PINNED_HERMES_TAG,
        "commit": actual_commit,
        "dirty_files": 0,
    }


def render_config_yaml(
    *,
    vajra_home: pathlib.Path,
    hermes_home: pathlib.Path,
    provider: str = "offline",
    model: str = "local",
    supports_vision: bool = True,
    supports_vision_tool_messages: bool = True,
    compute_backend: str = "local",
    vd_port: int = 41900,
    vd_token: str = "${VD_NARAD_TOKEN}",
    egress_enabled: bool = False,
    aux_vision_provider: str | None = None,
    aux_vision_model: str | None = None,
) -> str:
    """Render config.yaml strictly enforcing #44299, #47742, #177635, and skills invariants."""
    if provider not in ALLOWED_PROVIDERS:
        raise NaradError("INVALID_SCHEMA", f"Unsupported NARAD provider '{provider}'")
    if compute_backend not in ALLOWED_COMPUTE_BACKENDS:
        raise NaradError("INVALID_SCHEMA", f"Unsupported compute backend '{compute_backend}'")
    if not (1 <= int(vd_port) <= 65535):
        raise NaradError("INVALID_SCHEMA", f"Invalid loopback port: {vd_port}")

    # Issue #44299: omit auxiliary.vision completely when main model supports vision natively;
    # populate ONLY when main model is text-only!
    aux_block = ""
    if not supports_vision:
        ap = aux_vision_provider or "ollama"
        am = aux_vision_model or "qwen2.5vl:7b"
        if ap not in ALLOWED_PROVIDERS:
            raise NaradError("INVALID_SCHEMA", f"Unsupported auxiliary.vision provider '{ap}'")
        aux_block = (
            "\nauxiliary:\n"
            "  vision:\n"
            f'    provider: "{ap}"\n'
            f'    model: "{am}"\n'
        )

    template = CONFIG_TEMPLATE_PATH.read_text(encoding="utf-8")
    rendered = template
    replacements = {
        "${HERMES_HOME}": hermes_home.as_posix(),
        "${VAJRA_HOME}": vajra_home.as_posix(),
        "${NARAD_PROVIDER}": provider,
        "${NARAD_MODEL}": model,
        "${NARAD_SUPPORTS_VISION}": "true" if supports_vision else "false",
        "${NARAD_TOOL_VISION}": "true" if supports_vision_tool_messages else "false",
        "${NARAD_COMPUTE_BACKEND}": compute_backend,
        "${VD_PORT}": str(int(vd_port)),
        "${VD_NARAD_TOKEN}": vd_token,
        "${NARAD_EGRESS_ENABLED}": "true" if egress_enabled else "false",
        "${AUX_VISION_BLOCK}": aux_block.rstrip("\n"),
    }
    for key, val in replacements.items():
        rendered = rendered.replace(key, val)
    return rendered.rstrip("\n") + "\n"


def provision_narad_home(
    paths: NaradPaths,
    *,
    provider: str = "offline",
    model: str = "local",
    supports_vision: bool = True,
    supports_vision_tool_messages: bool = True,
    compute_backend: str = "local",
    vd_port: int = 41900,
    egress_enabled: bool = False,
    overwrite_config: bool = False,
) -> dict[str, Any]:
    """Idempotently initialize isolated HERMES_HOME (~/.vajra/narad/) without touching ~/.hermes/."""
    h = paths.hermes_home
    for rel in ("skills", "skins", "trajectories", "logs", "attachments"):
        (h / rel).mkdir(parents=True, exist_ok=True)
    (paths.vajra_home / "vault" / "skills-verified").mkdir(parents=True, exist_ok=True)

    soul_dst = h / "SOUL.md"
    shutil.copy2(SOUL_SOURCE_PATH, soul_dst)

    skin_dst = h / "skins" / "vajra-darkroom.yaml"
    shutil.copy2(SKIN_SOURCE_PATH, skin_dst)

    cfg_dst = h / "config.yaml"
    if overwrite_config or not cfg_dst.exists():
        cfg_text = render_config_yaml(
            vajra_home=paths.vajra_home,
            hermes_home=paths.hermes_home,
            provider=provider,
            model=model,
            supports_vision=supports_vision,
            supports_vision_tool_messages=supports_vision_tool_messages,
            compute_backend=compute_backend,
            vd_port=vd_port,
            egress_enabled=egress_enabled,
        )
        cfg_dst.write_text(cfg_text, encoding="utf-8", newline="\n")

    return {
        "hermes_home": str(h),
        "config_yaml": str(cfg_dst),
        "soul_md": str(soul_dst),
        "skin_yaml": str(skin_dst),
    }


def jail_acp_root(target: pathlib.Path | str, allowed_root: pathlib.Path | str) -> pathlib.Path:
    """Strict realpath symlink jail for `narad acp`."""
    root_real = pathlib.Path(os.path.realpath(str(allowed_root)))
    raw = pathlib.Path(target)
    candidate = raw if raw.is_absolute() else (root_real / raw)
    cand_real = pathlib.Path(os.path.realpath(str(candidate)))
    try:
        cand_real.relative_to(root_real)
    except ValueError as exc:
        raise NaradError(
            "SYMLINK_ESCAPE",
            f"ACP path '{cand_real}' escapes allowed root '{root_real}'",
        ) from exc
    return cand_real


def validate_pinned_update_tag(target_tag: str) -> str:
    """Allow only immutable semver release tags (vX.Y.Z); block floating branches."""
    tag = target_tag.strip()
    if not _PINNED_TAG_RE.match(tag):
        raise NaradError(
            "INVALID_SCHEMA",
            f"Silent/floating updates are forbidden; expected immutable tag vX.Y.Z, got '{tag}'",
        )
    return tag


def check_egress_policy(*, nda_airgap: bool, provider: str) -> dict[str, Any]:
    """Enforce NDA Airgapped egress policy blocking cloud LLM providers."""
    cloud_providers = {"openai", "anthropic", "gemini", "openrouter"}
    if nda_airgap and provider in cloud_providers:
        raise NaradError(
            "EGRESS_BLOCKED_NDA",
            f"Provider '{provider}' blocked while NDA_AIRGAPPED mode is active",
        )
    return {
        "ok": True,
        "nda_airgap": nda_airgap,
        "provider": provider,
        "egress_hook": "hermes egress",
        "allowed": True,
    }


def check_third_party_attribution(notices_path: pathlib.Path = THIRD_PARTY_NOTICES_PATH) -> bool:
    """Confirm MIT upstream credit for NousResearch/hermes-agent v1.1.2 exists."""
    if not notices_path.is_file():
        return False
    text = notices_path.read_text(encoding="utf-8", errors="replace")
    return (
        PINNED_HERMES_REPO in text
        and PINNED_HERMES_VERSION in text
        and "MIT" in text
    )
