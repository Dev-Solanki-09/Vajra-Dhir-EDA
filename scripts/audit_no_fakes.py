"""Zero-fake diff and snippet scanner enforcing Vajra-Dhir EDA anti-hallucination rules."""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]

# Patterns checked on added lines (or explicit text passed to scan_lines).
FORBIDDEN_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("ZERO_SEED_ED25519", re.compile(r"3b6a27bcceb6a42d62a3a8d02a6f0d73653215771de243a63ac048a18b59da29"), "Compromised zero-seed Ed25519 key"),
    ("NODE_VM_SHIM", re.compile(r"\bnode:vm\b"), "Forbidden node:vm browser shim"),
    ("DANGEROUS_HTML", re.compile(r"dangerouslySetInnerHTML|\.innerHTML\s*="), "Forbidden raw HTML sink"),
    ("SHELL_TRUE", re.compile(r"shell\s*=\s*True"), "Forbidden subprocess shell=True"),
    ("JS_EVAL", re.compile(r"\beval\s*\(|new\s+Function\s*\("), "Forbidden dynamic eval/Function"),
    ("MATH_RANDOM", re.compile(r"\bMath\.random\s*\("), "Forbidden Math.random() for IDs/logic"),
    ("PY_SKIP", re.compile(r"@?pytest\.mark\.skip\b|pytest\.skip\s*\("), "Forbidden pytest skip in ci-real"),
    ("HARDCODED_PATH", re.compile(r"(?:[A-Za-z]:\\Users\\|/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/)"), "Hardcoded user OS path"),
    ("NOT_IMPL", re.compile(r"\bNotImplementedError\b|\bTODO\b|\bFIXME\b"), "Unfinished placeholder marker"),
]

RUST_UNWRAP_RE = re.compile(r"\.unwrap\s*\(")
EXCEPT_PASS_RE = re.compile(r"except[^:\n]*:\s*pass\b")


def scan_lines(pairs: list[tuple[str, str]]) -> list[str]:
    """Scan (path, added_line) pairs and return violation descriptions."""
    hits: list[str] = []
    skip_self = {"scripts/audit_no_fakes.py", "scripts/verify_task.py"}
    for rel_path, line in pairs:
        norm = rel_path.replace("\\", "/")
        if norm in skip_self or norm.startswith("docs/") or norm.endswith(".md"):
            continue
        stripped = line.strip()
        if not stripped:
            continue
        for rule_id, pat, desc in FORBIDDEN_PATTERNS:
            if pat.search(line):
                hits.append(f"[{rule_id}] {norm}: {desc} -> {stripped[:100]}")
        if norm.endswith(".py") and EXCEPT_PASS_RE.search(line):
            hits.append(f"[EXCEPT_PASS] {norm}: Silent except: pass -> {stripped[:100]}")
        if norm.endswith(".rs") and "/src/" in f"/{norm}" and "test" not in norm and RUST_UNWRAP_RE.search(line):
            hits.append(f"[RUST_UNWRAP] {norm}: .unwrap() in non-test Rust src/ -> {stripped[:100]}")
    return hits


def scan_git_diff(base_ref: str = "HEAD") -> list[str]:
    proc = subprocess.run(
        ["git", "diff", "-U0", base_ref],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git diff failed for base_ref={base_ref!r}: {proc.stderr.strip()}")
    pairs: list[tuple[str, str]] = []
    current_file = ""
    for raw in proc.stdout.splitlines():
        if raw.startswith("+++ b/"):
            current_file = raw[6:].strip()
        elif raw.startswith("+") and not raw.startswith("+++"):
            pairs.append((current_file, raw[1:]))
    return scan_lines(pairs)


def main() -> int:
    base_ref = "HEAD"
    if "--base" in sys.argv:
        idx = sys.argv.index("--base")
        if idx + 1 >= len(sys.argv):
            print("FAIL: --base requires a git ref argument")
            return 2
        base_ref = sys.argv[idx + 1]
    try:
        hits = scan_git_diff(base_ref)
    except RuntimeError as exc:
        print(f"FAIL: {exc}")
        return 2
    if hits:
        print(f"FAIL: audit_no_fakes found {len(hits)} violation(s) against {base_ref}:")
        for h in hits[:40]:
            print(f"  - {h}")
        return 1
    print(f"PASS: audit_no_fakes clean (0 violations in git diff {base_ref})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
