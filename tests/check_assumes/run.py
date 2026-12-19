#!/usr/bin/env python3
"""check_assumes.py fails on an assume the property owner did not approve, and on an unpinned approval list."""

import hashlib
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from expect import SCRIPTS, Cases

CHECK = SCRIPTS / "check_assumes.py"
FILES = {
    "model.qnt": """module model {
  const N: int
  assume Positive = N > 0
  // assume Commented = N > 1
  val note = "assume Quoted = true"
  /* assume Blocked =
     N > 2 */
  var n: int
}
""",
    "added.qnt": "module added {\n  const N: int\n  assume Positive = N > 0\n  assume Small = N < 4\n}\n",
    "anonymous.qnt": "module anonymous {\n  const N: int\n  assume _ = N > 0\n}\n",
    "APPROVED": "# file\tassume\nmodel.qnt\tPositive\n",
    "APPROVED-WS": " # file\tassume\n model.qnt \t Positive \n",
    "APPROVED-ALL": "model.qnt\tPositive\nadded.qnt\tPositive\nadded.qnt\tSmall\nanonymous.qnt\t_\n",
    "MALFORMED": "model.qnt Positive\n",
}


def pin(d, out, *names):
    (d / out).write_text("".join(f"{hashlib.sha256((d / n).read_bytes()).hexdigest()}  {n}\n" for n in names))


def main():
    cases = Cases(HERE.name)
    with tempfile.TemporaryDirectory(prefix=HERE.name + "-") as directory:
        d = Path(directory)
        for name, text in FILES.items():
            (d / name).write_text(text)
        pin(d, "PINS", "model.qnt", "APPROVED")
        pin(d, "PINS-WS", "model.qnt", "APPROVED-WS")
        pin(d, "PINS-ADDED", "model.qnt", "added.qnt", "APPROVED")
        pin(d, "PINS-ALL", "model.qnt", "added.qnt", "APPROVED-ALL")
        pin(d, "PINS-ANON", "anonymous.qnt", "APPROVED-ALL")
        pin(d, "PINS-UNPINNED", "model.qnt")
        pin(d, "PINS-MALFORMED", "model.qnt", "MALFORMED")
        run = lambda code, label, *args, **kw: cases.expect(
            code, label, "python3", "-B", CHECK, ".", *args, cwd=d, **kw
        )
        run(
            0,
            "approved assume; comments and strings ignored",
            "PINS",
            "APPROVED",
            contains=("assumes OK (1 approved)",),
        )
        run(
            0,
            "approved TSV cells tolerate leading/trailing whitespace",
            "PINS-WS",
            "APPROVED-WS",
            contains=("assumes OK (1 approved)",),
        )
        run(1, "an added assume is not approved", "PINS-ADDED", "APPROVED", contains=("added.qnt:4: assume Small",))
        run(0, "the owner approved it", "PINS-ALL", "APPROVED-ALL")
        run(1, "an anonymous assume cannot be approved", "PINS-ANON", "APPROVED-ALL", contains=("anonymous assume",))
        run(1, "the approval list is not pinned", "PINS-UNPINNED", "APPROVED", contains=("SPEC PIN MISSING",))
        run(2, "a malformed approval line", "PINS-MALFORMED", "MALFORMED", contains=("expected FILE<TAB>",))
        (d / "APPROVED").write_text(FILES["APPROVED"] + "added.qnt\tSmall\n")
        run(1, "an approval added after pinning", "PINS-ADDED", "APPROVED", contains=("SPEC PIN MISMATCH",))
    return cases.report()


if __name__ == "__main__":
    raise SystemExit(main())
