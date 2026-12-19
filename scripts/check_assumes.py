#!/usr/bin/env python3
"""Fail when a pinned Quint file declares an `assume` that the pinned approval list does not name."""

import re
import sys
from pathlib import Path

from quint_gate import Parser, check_pins, pinned_files

# Comments and strings are blanked first, so `assume` inside them is not read as a declaration.
NOISE = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', re.DOTALL)
ASSUME = re.compile(r"\bassume\s+([A-Za-z_][A-Za-z_0-9]*)\s*=")


def declared(text):
    """Yield (line number, name) for each assume, line numbers kept by blanking noise to its newlines."""
    code = NOISE.sub(lambda m: "\n" * m.group().count("\n"), text)
    for match in ASSUME.finditer(code):
        yield code.count("\n", 0, match.start()) + 1, match.group(1)


def main():
    parser = Parser(
        description=__doc__,
        epilog=(
            "PINS is sha256sum output; APPROVED is a TSV of FILE<TAB>ASSUME_NAME, one assume the property owner "
            "approved per line, with FILE named as PINS names it. APPROVED must itself be listed in PINS, and "
            "the pin check runs first. Every .qnt file listed in PINS is read. An anonymous `assume _ = ...` "
            "fails: it cannot be approved by name. Lexical scan, not a Quint parser. Exit 0: every assume is "
            "approved; 1: an unapproved assume or a failed pin check; 2: usage or unreadable input."
        ),
    )
    parser.add_argument("root", type=Path, metavar="ROOT")
    parser.add_argument("pins", metavar="PINS", help="relative to ROOT or absolute")
    parser.add_argument("approved", metavar="APPROVED", help="named as PINS names it")
    args = parser.parse_args()
    status = check_pins(args.root, args.pins, [args.approved])
    if status:
        return status
    try:
        pinned = pinned_files(args.root, args.pins)
        approved = set()
        for no, line in enumerate((args.root / args.approved).read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            fields = [cell.strip() for cell in line.split("\t")]
            if len(fields) != 2 or not fields[0] or not fields[1]:
                parser.error(f"{args.approved}:{no}: expected FILE<TAB>ASSUME_NAME")
            approved.add(tuple(fields))
        found = [
            (name, no, assume)
            for name in pinned
            if name.endswith(".qnt")
            for no, assume in declared((args.root / name).read_text(encoding="utf-8"))
        ]
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))
    bad = [(name, no, assume) for name, no, assume in found if assume == "_" or (name, assume) not in approved]
    for name, no, assume in bad:
        reason = "anonymous assume; name it so it can be approved" if assume == "_" else "not in the approval list"
        print(f"FAIL  {name}:{no}: assume {assume}: {reason}", file=sys.stderr)
    if bad:
        print(f"ASSUMES FAIL: {len(bad)} unapproved assume(s); a ticket to the property owner is required")
        return 1
    print(f"assumes OK ({len(found)} approved)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
