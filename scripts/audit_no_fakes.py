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


# Negative-assertion / regex-scanner lines in test files check for the ABSENCE of banned tokens.
NEGATIVE_ASSERT_RE = re.compile(
    r"(?:assert\s+not\b|assert\.ok\(\s*!|re\.compile\(|D-\d+\s+regression:|zero\s+`?node:vm)",
    re.I,
)


def _is_comment_line(norm: str, stripped: str) -> bool:
    if norm.endswith((".rs", ".ts", ".tsx", ".js", ".mjs", ".cjs")):
        return stripped.startswith(("//", "/*", "*"))
    if norm.endswith(".py"):
        return stripped.startswith("#")
    return False


def scan_lines(pairs: list[tuple[str, str]]) -> list[str]:
    """Scan (path, added_line) pairs and return violation descriptions."""
    hits: list[str] = []
    skip_self = {"scripts/audit_no_fakes.py", "scripts/verify_task.py"}
    for rel_path, line in pairs:
        norm = rel_path.replace("\\", "/")
        if norm in skip_self or norm.startswith("docs/") or norm.endswith(".md"):
            continue
        stripped = line.strip()
        if not stripped or _is_comment_line(norm, stripped):
            continue
        is_test_file = (
            norm.startswith("tests/")
            or "/tests/" in norm
            or norm.endswith((".test.mjs", ".test.ts", ".spec.ts"))
        )
        is_neg_assert = is_test_file and bool(NEGATIVE_ASSERT_RE.search(line))
        for rule_id, pat, desc in FORBIDDEN_PATTERNS:
            if is_neg_assert and rule_id in {"NODE_VM_SHIM", "DANGEROUS_HTML", "JS_EVAL", "MATH_RANDOM", "EXCEPT_PASS"}:
                continue
            if pat.search(line):
                hits.append(f"[{rule_id}] {norm}: {desc} -> {stripped[:100]}")
        if norm.endswith(".py") and not is_neg_assert and EXCEPT_PASS_RE.search(line):
            hits.append(f"[EXCEPT_PASS] {norm}: Silent except: pass -> {stripped[:100]}")
        if norm.endswith(".rs") and "/src/" in f"/{norm}" and "test" not in norm and RUST_UNWRAP_RE.search(line):
            hits.append(f"[RUST_UNWRAP] {norm}: .unwrap() in non-test Rust src/ -> {stripped[:100]}")
    return hits


def _rust_test_line_set(rel_path: str) -> set[int]:
    """Return 1-indexed line numbers inside `#[cfg(test)]` blocks at the end of a Rust file."""
    p = REPO_ROOT / rel_path
    if not p.is_file():
        return set()
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    in_cfg_test = False
    depth = 0
    saw_brace = False
    test_lines: set[int] = set()
    for i, raw in enumerate(lines, start=1):
        s = raw.strip()
        if not in_cfg_test and s.startswith("#[cfg(test)]"):
            in_cfg_test = True
            depth = 0
            saw_brace = False
            test_lines.add(i)
            continue
        if in_cfg_test:
            test_lines.add(i)
            depth += raw.count("{") - raw.count("}")
            if "{" in raw:
                saw_brace = True
            if saw_brace and depth <= 0:
                in_cfg_test = False
    return test_lines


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
    new_line_no = 0
    rust_test_cache: dict[str, set[int]] = {}
    hunk_re = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
    for raw in proc.stdout.splitlines():
        if raw.startswith("+++ b/"):
            current_file = raw[6:].strip()
        elif raw.startswith("@@ "):
            m = hunk_re.match(raw)
            new_line_no = int(m.group(1)) if m else 0
        elif raw.startswith("+") and not raw.startswith("+++"):
            norm = current_file.replace("\\", "/")
            if norm.endswith(".rs") and "/src/" in f"/{norm}":
                if norm not in rust_test_cache:
                    rust_test_cache[norm] = _rust_test_line_set(norm)
                if new_line_no in rust_test_cache[norm]:
                    new_line_no += 1
                    continue
            pairs.append((current_file, raw[1:]))
            new_line_no += 1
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
