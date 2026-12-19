#!/usr/bin/env python3
"""Fail a quint-connect driver that can pass without comparing state or handling every action."""

import re
import sys
from pathlib import Path

from quint_gate import Parser

# Comments, strings and char literals are blanked first; newlines are kept for line numbers.
NOISE = re.compile(
    r"//[^\n]*|/\*.*?\*/|r(#*)\".*?\"\1|b?\"(?:\\.|[^\"\\])*\"|b?'(?:\\.|[^\\'\n])'",
    re.DOTALL,
)
UNIT_STATE = re.compile(r"\btype\s+State\s*=\s*\(\s*\)\s*;")
SWITCH = re.compile(r"\bswitch!\s*([(\[{])")
STRUCT = re.compile(r"((?:#\s*\[[^\]]*\]\s*)+)(?:pub(?:\s*\([^)]*\))?\s+)?struct\s+([A-Za-z_][A-Za-z_0-9]*)[^;{(]*\{")
EMPTY_STRUCT = re.compile(
    r"((?:#\s*\[[^\]]*\]\s*)+)(?:pub(?:\s*\([^)]*\))?\s+)?struct\s+([A-Za-z_][A-Za-z_0-9]*)"
    r"(?:\s*<[^>]*>)?\s*(?:;|\(\s*\)\s*;)"
)


def blank(text):
    return NOISE.sub(lambda m: "\n" * m.group().count("\n"), text)


def _strip_outer_parens(text, base):
    """Strip whitespace and balanced outer parentheses, returning (stripped, start_offset)."""
    start, end = 0, len(text)
    while start < end:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if end - start >= 2 and text[start] == "(" and text[end - 1] == ")":
            depth, matched = 0, True
            for k in range(start, end):
                if text[k] == "(":
                    depth += 1
                elif text[k] == ")":
                    depth -= 1
                    if depth == 0 and k < end - 1:
                        matched = False
                        break
            if matched and depth == 0:
                start += 1
                end -= 1
                continue
        break
    return text[start:end], base + start


def catch_all_arms(code):
    """Yield the offset of each `_` case at the top level of a switch! body."""
    for match in SWITCH.finditer(code):
        i, outer_depth = match.end(), 1
        while outer_depth > 0 and i < len(code):
            ch = code[i]
            if ch == "{" and outer_depth == 1:
                break
            if ch in "([":
                outer_depth += 1
            elif ch in ")]}":
                outer_depth -= 1
            i += 1
        if i >= len(code) or code[i] != "{":
            continue
        i += 1
        brace_depth, paren_depth, bracket_depth = 1, 0, 0
        in_pattern, pat_start = True, i
        while brace_depth > 0 and i < len(code):
            ch = code[i]
            if in_pattern:
                if code.startswith("=>", i) and brace_depth == 1 and paren_depth == 0 and bracket_depth == 0:
                    pat, offset = _strip_outer_parens(code[pat_start:i], pat_start)
                    if pat == "_" or re.match(r"^_\s+if\b", pat):
                        yield offset
                    in_pattern = False
                    i += 2
                    continue
                if ch == "{":
                    brace_depth += 1
                elif ch == "}":
                    brace_depth -= 1
                elif ch == "(":
                    paren_depth += 1
                elif ch == ")":
                    paren_depth -= 1
                    if paren_depth < 0:
                        break
                elif ch == "[":
                    bracket_depth += 1
                elif ch == "]":
                    bracket_depth -= 1
                    if bracket_depth < 0:
                        break
                i += 1
            else:
                if ch == "," and brace_depth == 1 and paren_depth == 0 and bracket_depth == 0:
                    in_pattern = True
                    pat_start = i + 1
                elif ch == "{":
                    brace_depth += 1
                elif ch == "}":
                    brace_depth -= 1
                    if brace_depth == 0:
                        break
                    if (
                        brace_depth == 1
                        and paren_depth == 0
                        and bracket_depth == 0
                        and not re.match(r"\belse\b", code[i + 1 :].lstrip())
                    ):
                        in_pattern = True
                        pat_start = i + 1
                elif ch == "(":
                    paren_depth += 1
                elif ch == ")":
                    paren_depth -= 1
                    if paren_depth < 0:
                        break
                elif ch == "[":
                    bracket_depth += 1
                elif ch == "]":
                    bracket_depth -= 1
                    if bracket_depth < 0:
                        break
                i += 1


def problems(code):
    def line(offset):
        return code.count("\n", 0, offset) + 1

    for match in UNIT_STATE.finditer(code):
        yield line(match.start()), "type State = () compares no state"
    for offset in catch_all_arms(code):
        yield line(offset), "a _ case in switch! accepts unmapped actions"
    for match in STRUCT.finditer(code):
        attributes, name = match.groups()
        if "Deserialize" in attributes and "deny_unknown_fields" not in attributes:
            yield line(match.start(2)), f"struct {name} derives Deserialize without #[serde(deny_unknown_fields)]"
    for match in EMPTY_STRUCT.finditer(code):
        attributes, name = match.groups()
        if "Deserialize" in attributes:
            yield line(match.start(2)), f"struct {name} derives Deserialize with no fields"


def main():
    parser = Parser(
        description=__doc__,
        epilog=(
            "Scans Rust files for `type State = ()`, a `_` case in a switch! body, and a struct with named "
            "fields that derives Deserialize without #[serde(deny_unknown_fields)], so a state struct must "
            "cover every spec variable it is given. Lexical scan, not a Rust parser: a catch-all in a "
            "hand-written match and enum variants are not checked. Exit 0: no problem; 1: a problem; "
            "2: usage or unreadable file."
        ),
    )
    parser.add_argument("files", nargs="+", type=Path, metavar="FILE.rs")
    args = parser.parse_args()
    found = 0
    for path in args.files:
        try:
            code = blank(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError) as exc:
            parser.error(str(exc))
        for no, message in sorted(problems(code)):
            found += 1
            print(f"FAIL  {path}:{no}: {message}", file=sys.stderr)
    if found:
        print(f"DRIVER RULES FAIL: {found} problem(s)")
        return 1
    print(f"driver rules OK ({len(args.files)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
