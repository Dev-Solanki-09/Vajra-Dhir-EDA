"""Click + prompt_toolkit REPL skin with non-TTY interactive prompt degradation only."""

from __future__ import annotations

import contextlib
import functools
import io
import shlex
import sys
from typing import Any, Callable, Optional, TextIO, TypeVar

import click

_F = TypeVar("_F", bound=Callable[..., Any])


def build_repl_prompt(*, project: str = "vajra", rev_id: Optional[int] = None, dry_run: bool = False) -> str:
    rev_tag = f" r{rev_id}" if rev_id is not None else ""
    mode_tag = " [dry-run]" if dry_run else ""
    return f"cli-anything({project}{rev_tag}{mode_tag})> "


def common_cli_options(fn: _F) -> _F:
    """Attach standard --json, --dry-run, --base-rev, and --preview-png Click options."""

    @click.option("--json", "json_out", is_flag=True, default=False, help="Emit structured JSON output.")
    @click.option("--dry-run", is_flag=True, default=False, help="Execute inside SQLite SAVEPOINT + temp dir.")
    @click.option("--base-rev", type=int, default=None, help="Optimistic concurrency check against expected rev_id.")
    @click.option("--preview-png", type=click.Path(dir_okay=False), default=None, help="Optional PNG preview output path.")
    @functools.wraps(fn)
    def _wrapped(*args: Any, **kwargs: Any) -> Any:
        return fn(*args, **kwargs)

    return _wrapped  # type: ignore[return-value]


def _is_interactive_tty(in_stream: TextIO, out_stream: TextIO) -> bool:
    in_tty = getattr(in_stream, "isatty", None)
    out_tty = getattr(out_stream, "isatty", None)
    return bool(in_tty and in_tty() and out_tty and out_tty())


def _dispatch_line(
    group: click.Group,
    raw_line: str,
    *,
    obj: Any,
    out_stream: TextIO,
    outputs: Optional[list[str]],
) -> int:
    stripped = raw_line.strip()
    if not stripped or stripped.startswith("#"):
        return 0
    if stripped.lower() in {"exit", "quit", ":q"}:
        return -1

    tokens = shlex.split(stripped)
    buf = io.StringIO()
    exit_code = 0
    try:
        with contextlib.redirect_stdout(buf):
            group.main(args=tokens, obj=obj, standalone_mode=False)
    except click.exceptions.Exit as exc:
        exit_code = int(exc.exit_code)
    except click.ClickException as exc:
        buf.write(f"Error: {exc.format_message()}\n")
        exit_code = int(exc.exit_code)
    except SystemExit as exc:
        code = exc.code
        exit_code = int(code) if isinstance(code, int) else 1

    rendered = buf.getvalue()
    if rendered:
        out_stream.write(rendered)
        if outputs is not None:
            outputs.append(rendered)
    return exit_code


def run_repl(
    group: click.Group,
    *,
    obj: Any = None,
    stdin: Optional[TextIO] = None,
    stdout: Optional[TextIO] = None,
    prompt_text: Optional[str] = None,
    outputs: Optional[list[str]] = None,
) -> int:
    """Run Click command REPL; degrades ONLY prompt input layer on non-TTY streams."""
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout
    prompt = prompt_text or build_repl_prompt()

    if _is_interactive_tty(in_stream, out_stream):
        from prompt_toolkit import PromptSession

        session: PromptSession[str] = PromptSession()
        while True:
            try:
                raw_line = session.prompt(prompt)
            except (EOFError, KeyboardInterrupt):
                break
            rc = _dispatch_line(group, raw_line, obj=obj, out_stream=out_stream, outputs=outputs)
            if rc == -1:
                break
            if rc != 0:
                return rc
        return 0

    for raw_line in in_stream:
        rc = _dispatch_line(group, raw_line, obj=obj, out_stream=out_stream, outputs=outputs)
        if rc == -1:
            break
        if rc != 0:
            return rc
    return 0
