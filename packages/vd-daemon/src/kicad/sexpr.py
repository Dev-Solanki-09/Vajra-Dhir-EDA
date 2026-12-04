"""KiCad S-expression tokenizer, parser, and lossless formatter."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class SStr:
    value: str


@dataclass(frozen=True)
class SAtom:
    value: str


SExprNode = SStr | SAtom | list


def tokenize_sexpr(text: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "(":
            tokens.append(("LPAREN", "("))
            i += 1
            continue
        if ch == ")":
            tokens.append(("RPAREN", ")"))
            i += 1
            continue
        if ch == '"':
            i += 1
            buf: list[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt == "n":
                        buf.append("\n")
                    elif nxt == "r":
                        buf.append("\r")
                    elif nxt == "t":
                        buf.append("\t")
                    else:
                        buf.append(nxt)
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            tokens.append(("STR", "".join(buf)))
            continue
        j = i
        while j < n and text[j] not in ' \t\r\n()"':
            j += 1
        tokens.append(("ATOM", text[i:j]))
        i = j
    return tokens


def parse_sexpr(text: str) -> list[Any]:
    tokens = tokenize_sexpr(text)
    stack: list[list[Any]] = [[]]
    for kind, val in tokens:
        if kind == "LPAREN":
            new_list: list[Any] = []
            stack[-1].append(new_list)
            stack.append(new_list)
        elif kind == "RPAREN":
            if len(stack) == 1:
                raise ValueError("Unexpected ')' in S-expression")
            stack.pop()
        elif kind == "STR":
            stack[-1].append(SStr(val))
        else:
            stack[-1].append(SAtom(val))
    if len(stack) != 1:
        raise ValueError("Unclosed '(' in S-expression")
    return stack[0]


def _quote_sstr(s: str) -> str:
    escaped = (
        s.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _atom_or_str_val(node: Any) -> str:
    if isinstance(node, (SStr, SAtom)):
        return node.value
    return str(node)


def _head_tag(node: Any) -> str | None:
    if isinstance(node, list) and node and isinstance(node[0], SAtom):
        return node[0].value
    return None


def _find_child(node: list, tag: str) -> list | None:
    for item in node[1:]:
        if _head_tag(item) == tag:
            return item
    return None


def _find_children(node: list, tag: str) -> list[list]:
    return [item for item in node[1:] if _head_tag(item) == tag]


def _find_property(node: list, key: str) -> list | None:
    for item in node[1:]:
        if (
            _head_tag(item) == "property"
            and len(item) >= 3
            and _atom_or_str_val(item[1]) == key
        ):
            return item
    return None


def _is_compact_list(node: list) -> bool:
    if len(node) <= 8 and all(not isinstance(x, list) for x in node):
        return True
    tag = _head_tag(node)
    if tag in (
        "at",
        "xy",
        "pts",
        "stroke",
        "fill",
        "effects",
        "font",
        "size",
        "drill",
        "layers",
        "net",
        "uuid",
        "start",
        "end",
        "mid",
        "teardrops",
        "property",
        "pin",
    ):
        return (
            all(not isinstance(x, list) or _is_compact_list(x) for x in node[1:])
            and len(node) <= 10
        )
    return False


def format_sexpr(node: Any, indent: int = 0) -> str:
    if isinstance(node, SStr):
        return _quote_sstr(node.value)
    if isinstance(node, SAtom):
        return node.value
    if not isinstance(node, list):
        return str(node)
    if not node:
        return "()"
    if _is_compact_list(node):
        return "(" + " ".join(format_sexpr(x, indent) for x in node) + ")"
    pad = "\t" * indent
    child_pad = "\t" * (indent + 1)
    parts: list[str] = ["(" + format_sexpr(node[0], indent)]
    i = 1
    while i < len(node):
        item = node[i]
        if not isinstance(item, list):
            parts.append(" " + format_sexpr(item, indent))
            i += 1
        else:
            break
    while i < len(node):
        parts.append("\n" + child_pad + format_sexpr(node[i], indent + 1))
        i += 1
    parts.append("\n" + pad + ")")
    return "".join(parts)


