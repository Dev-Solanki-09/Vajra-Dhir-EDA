import json
import pathlib
import subprocess
import sys


def test_gitignore_rules_for_third_party_and_caches():
    for sample in (
        "third_party/atopile",
        ".harvest/sample",
        ".vd-cache/sample",
        ".vd-history/sample",
        ".ai-sync/private/sample",
    ):
        res = subprocess.run(["git", "check-ignore", "-v", sample], capture_output=True, text=True)
        assert res.returncode == 0, f"Expected {sample} to be gitignored"

    for tracked in (
        "third_party/MANIFEST.lock.json",
        "third_party/patches/.gitkeep",
        "third_party/fonts/Inter.ttf",
    ):
        res = subprocess.run(["git", "check-ignore", "-q", tracked], capture_output=True, text=True)
        assert res.returncode != 0, f"Expected {tracked} NOT to be gitignored"


def test_manifest_lock_covers_211_plus_catalog_and_passes_compat():
    manifest_path = pathlib.Path("third_party/MANIFEST.lock.json")
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = data["entries"]
    assert len(entries) >= 184, f"Expected >= 184 entries (18 Tier-1 + 6 Sims + >160 Tier-2), got {len(entries)}"
    tiers = {e["tier"] for e in entries}
    assert "tier1" in tiers and "sim" in tiers and "tier2" in tiers
    for e in entries:
        assert e["domain"] in {"core", "physics", "sim", "silicon", "industrial", "re", "enterprise", "hil"}
        assert e["integration_mode"] in {"in_process", "subprocess", "wasm", "harvest_extract"}
        assert e["spdx"]
        assert isinstance(e["posthog_strip"], bool)

    compat = subprocess.run(["node", "scripts/check-agpl3-compat.mjs"], capture_output=True, text=True)
    assert compat.returncode == 0, compat.stderr


def test_bootstrap_monolith_dry_run_and_posthog_strip(tmp_path: pathlib.Path):
    res = subprocess.run(
        [sys.executable, "scripts/bootstrap-monolith.py", "--dry-run", "--tier1"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    assert "[DRY-RUN]" in res.stdout

    # Test PostHog neutralization helper
    import importlib.util
    spec = importlib.util.spec_from_file_location("bootstrap_monolith", "scripts/bootstrap-monolith.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    dirty = tmp_path / "analytics.py"
    dirty.write_text('import posthog\nURL = "https://app.posthog.com/e"\nposthog.capture("ev")\n', encoding="utf-8")
    mod.strip_posthog_telemetry(tmp_path)
    cleaned = dirty.read_text(encoding="utf-8")
    assert "app.posthog.com" not in cleaned
    assert "posthog.capture" not in cleaned


def test_ofl_fonts_have_valid_sfnt_headers():
    font_dir = pathlib.Path("third_party/fonts")
    for name in ("Inter.ttf", "JetBrainsMono.ttf", "NewComputerModern.otf"):
        fp = font_dir / name
        assert fp.is_file(), f"Missing bundled OFL font: {fp}"
        hdr = fp.read_bytes()[:4]
        assert hdr in (b"\x00\x01\x00\x00", b"OTTO"), f"Invalid SFNT/OTF magic on {fp}: {hdr!r}"
