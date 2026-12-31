"""Strict, zero-fake, zero-mock S5.00 verification suite for narad/ + unmodified hermes-agent v1.1.2."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from narad import (  # noqa: E402
    PINNED_HERMES_COMMIT,
    PINNED_HERMES_TAG,
    PINNED_HERMES_VERSION,
)
from narad.bootstrap_hermes import (  # noqa: E402
    NaradError,
    check_egress_policy,
    check_third_party_attribution,
    jail_acp_root,
    provision_narad_home,
    render_config_yaml,
    resolve_hermes_home,
    resolve_narad_paths,
    validate_pinned_update_tag,
    verify_upstream_checkout,
)
from narad.cli import run_doctor  # noqa: E402


def _run_narad(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "narad.cli", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_narad_version_and_live_doctor_on_unmodified_hermes(tmp_path: pathlib.Path) -> None:
    user_hermes = (pathlib.Path.home() / ".hermes").expanduser().resolve()
    hermes_existed_before = user_hermes.exists()

    # 1. Exact version banner
    ver = _run_narad("--version")
    assert ver.returncode == 0, ver.stderr
    assert ver.stdout.strip() == f"NARAD (hermes-agent {PINNED_HERMES_VERSION})"

    # 2. Live doctor in isolated VAJRA_HOME
    v_home = tmp_path / "vajra_home"
    doc = _run_narad("--vajra-home", str(v_home), "doctor", "--json")
    assert doc.returncode == 0, f"narad doctor failed:\nSTDOUT: {doc.stdout}\nSTDERR: {doc.stderr}"
    report = json.loads(doc.stdout)
    assert report["ok"] is True
    assert report["version"] == "NARAD (hermes-agent 1.1.2)"
    assert report["pinned_tag"] == PINNED_HERMES_TAG
    assert report["pinned_commit"] == PINNED_HERMES_COMMIT
    assert report["errors"] == []

    checks = report["checks"]
    assert checks["user_hermes_untouched"] is True
    assert checks["upstream"]["ok"] is True
    assert checks["upstream"]["commit"] == PINNED_HERMES_COMMIT
    assert checks["upstream"]["dirty_files"] == 0
    assert checks["mit_attribution_present"] is True
    assert checks["config_verified"] is True

    rt = checks["runtime"]
    expected_hermes_home = (v_home / "narad").resolve()
    assert pathlib.Path(rt["active_hermes_home"]).resolve() == expected_hermes_home
    assert rt["skin_name"] == "vajra-darkroom"
    assert rt["agent_name"] == "NARAD Agent"
    assert rt["prompt_symbol"] == "narad>"
    assert rt["egress_module_present"] is True
    assert rt["acp_module_present"] is True
    # Confirm real unmodified source checkout loaded (not a mock/stub)
    assert "hermes-agent" in rt["hermes_constants_file"].replace("\\", "/")

    # 3. Verify ~/.hermes was never created or touched
    assert user_hermes.exists() == hermes_existed_before
    assert check_third_party_attribution() is True

    # 4. Live serve --check validates loopback-only & webapp disabled
    srv = _run_narad("--vajra-home", str(v_home), "serve", "--check", "--port", "41955")
    assert srv.returncode == 0, srv.stderr
    srv_data = json.loads(srv.stdout)
    assert srv_data["bind"] == "127.0.0.1"
    assert srv_data["port"] == 41955
    assert srv_data["webapp_enabled"] is False


def test_narad_delegates_live_egress_and_acp_subcommands(tmp_path: pathlib.Path) -> None:
    v_home = tmp_path / "vajra_deleg"

    eg = _run_narad("--vajra-home", str(v_home), "egress", "--help")
    assert eg.returncode == 0, f"narad egress --help failed: {eg.stderr}\n{eg.stdout}"
    assert "iron-proxy" in (eg.stdout + eg.stderr).lower() or "egress" in (eg.stdout + eg.stderr).lower()

    acp = _run_narad("--vajra-home", str(v_home), "acp", "--version")
    assert acp.returncode == 0, f"narad acp --version failed: {acp.stderr}\n{acp.stdout}"
    assert (acp.stdout + acp.stderr).strip() != ""


def test_narad_config_44299_47742_and_doctor_tamper_detection(tmp_path: pathlib.Path) -> None:
    v_home = tmp_path / "vajra_cfg"
    h_home = v_home / "narad"

    # #44299: supports_vision=True MUST omit auxiliary.vision completely
    cfg_native = render_config_yaml(
        vajra_home=v_home,
        hermes_home=h_home,
        provider="ollama",
        model="qwen2.5vl:7b",
        supports_vision=True,
        supports_vision_tool_messages=False,  # #47742 user-msg fallback flag preserved
        compute_backend="docker",
        egress_enabled=True,
    )
    assert "auxiliary:" not in cfg_native
    assert "supports_vision_tool_messages: false" in cfg_native
    assert "enabled: false" in cfg_native  # webapp.enabled
    assert "creation_nudge_interval: 0" in cfg_native
    assert "max_skill_chars: 50000" in cfg_native
    assert 'home_mode: "profile"' in cfg_native
    assert "docker_mount_cwd_to_workspace: false" in cfg_native

    # #44299: supports_vision=False MUST populate auxiliary.vision
    cfg_text_only = render_config_yaml(
        vajra_home=v_home,
        hermes_home=h_home,
        provider="openai",
        model="text-only-model",
        supports_vision=False,
        aux_vision_provider="ollama",
        aux_vision_model="qwen2.5vl:7b",
    )
    assert "auxiliary:" in cfg_text_only
    assert "vision:" in cfg_text_only
    assert 'model: "qwen2.5vl:7b"' in cfg_text_only

    # Invalid provider, backend, and port fail closed
    with pytest.raises(NaradError, match="INVALID_SCHEMA"):
        render_config_yaml(vajra_home=v_home, hermes_home=h_home, provider="evil_cloud")
    with pytest.raises(NaradError, match="INVALID_SCHEMA"):
        render_config_yaml(vajra_home=v_home, hermes_home=h_home, compute_backend="telnet")
    with pytest.raises(NaradError, match="INVALID_SCHEMA"):
        render_config_yaml(vajra_home=v_home, hermes_home=h_home, vd_port=99999)

    # Doctor MUST detect tampered config.yaml violations and fail closed!
    paths = resolve_narad_paths(vajra_home=v_home)
    prov = provision_narad_home(paths, overwrite_config=True)
    cfg_path = pathlib.Path(prov["config_yaml"])
    good_cfg = cfg_path.read_text(encoding="utf-8")

    tamper_cases = [
        ("webapp:\n  enabled: false", "webapp:\n  enabled: true", "webapp.enabled"),
        ("auto_update: false", "auto_update: true", "auto_update"),
        ("creation_nudge_interval: 0", "creation_nudge_interval: 15", "creation_nudge_interval"),
        ("max_skill_chars: 50000", "max_skill_chars: 15000", "max_skill_chars"),
        ('home_mode: "profile"', 'home_mode: "shared"', "home_mode"),
        (
            "supports_vision: true",
            "supports_vision: true\nauxiliary:\n  vision:\n    provider: ollama\n    model: x",
            "auxiliary.vision",
        ),
    ]
    for old, new, expected_hint in tamper_cases:
        assert old in good_cfg, f"Missing marker {old!r}"
        cfg_path.write_text(good_cfg.replace(old, new, 1), encoding="utf-8")
        res = run_doctor(vajra_home=v_home)
        assert res["ok"] is False, f"Doctor failed to reject tampered {expected_hint}!"
        assert any(expected_hint in err for err in res["errors"]), res["errors"]


def test_narad_adversarial_isolation_jail_update_egress_and_dirty_upstream(tmp_path: pathlib.Path) -> None:
    user_hermes = (pathlib.Path.home() / ".hermes").expanduser().resolve()

    # 1. Refuse HERMES_HOME pointing at ~/.hermes or inside ~/.hermes
    with pytest.raises(NaradError, match="HOME_ISOLATION_VIOLATION"):
        resolve_hermes_home(explicit_hermes_home=user_hermes)
    with pytest.raises(NaradError, match="HOME_ISOLATION_VIOLATION"):
        resolve_hermes_home(explicit_hermes_home=user_hermes / "nested")

    cli_iso = _run_narad("--hermes-home", str(user_hermes), "doctor")
    assert cli_iso.returncode == 1
    assert "HOME_ISOLATION_VIOLATION" in cli_iso.stderr

    # 2. ACP realpath symlink jail blocks traversal
    ws = tmp_path / "ws"
    ws.mkdir()
    assert jail_acp_root(ws / "sub", ws) == (ws / "sub").resolve()
    with pytest.raises(NaradError, match="SYMLINK_ESCAPE"):
        jail_acp_root("../escape", ws)
    cli_esc = _run_narad("--vajra-home", str(tmp_path / "vh"), "acp", "--root", str(ws), "--target", "../escape", "--version")
    assert cli_esc.returncode == 1
    assert "SYMLINK_ESCAPE" in cli_esc.stderr

    # 3. Update command allows only immutable vX.Y.Z tags
    assert validate_pinned_update_tag("v1.1.3") == "v1.1.3"
    for bad_tag in ("main", "HEAD", "latest", "1.1.3", "v1.1", "v1.1.2;rm -rf /"):
        with pytest.raises(NaradError, match="INVALID_SCHEMA"):
            validate_pinned_update_tag(bad_tag)
    upd_bad = _run_narad("update", "--target-tag", "main")
    assert upd_bad.returncode == 1
    upd_ok = _run_narad("update", "--target-tag", "v1.1.3")
    assert upd_ok.returncode == 0
    assert json.loads(upd_ok.stdout)["auto_update"] is False

    # 4. NDA airgap egress policy blocks cloud providers, allows local/offline
    for cloud in ("openai", "anthropic", "gemini", "openrouter"):
        with pytest.raises(NaradError, match="EGRESS_BLOCKED_NDA"):
            check_egress_policy(nda_airgap=True, provider=cloud)
    assert check_egress_policy(nda_airgap=True, provider="ollama")["ok"] is True
    assert check_egress_policy(nda_airgap=True, provider="offline")["ok"] is True
    assert check_egress_policy(nda_airgap=False, provider="openai")["ok"] is True

    # 5. Dirty upstream git checkout MUST fail closed with UPSTREAM_MODIFIED
    fake_up = tmp_path / "fake_upstream"
    fake_up.mkdir()
    subprocess.run(["git", "init", str(fake_up)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(fake_up), "config", "user.email", "t@local"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(fake_up), "config", "user.name", "t"], check=True, capture_output=True)
    (fake_up / "README.md").write_text("clean\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(fake_up), "add", "README.md"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(fake_up), "commit", "-m", "init"], check=True, capture_output=True)
    head_sha = subprocess.check_output(["git", "-C", str(fake_up), "rev-parse", "HEAD"], text=True).strip()

    assert verify_upstream_checkout(fake_up, expected_commit=head_sha)["ok"] is True
    with pytest.raises(NaradError, match="TOOL_VERSION_MISMATCH"):
        verify_upstream_checkout(fake_up, expected_commit="0" * 40)
    (fake_up / "README.md").write_text("tampered\n", encoding="utf-8")
    with pytest.raises(NaradError, match="UPSTREAM_MODIFIED"):
        verify_upstream_checkout(fake_up, expected_commit=head_sha)
