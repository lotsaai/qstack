#!/usr/bin/env python3
"""trace_coverage.sh fails on a missing action, an empty or non-MBT trace, and on real `quint run --mbt` output
that never takes a required action."""

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from expect import SCRIPTS, Cases

COV = SCRIPTS / "trace_coverage.sh"
SPEC = """module counter {
  var n: int

  action init = n' = 0
  action inc = n' = n + 1
  action reset = all { n > 100, n' = 0 }
  action step = any { inc, reset }

  invariant nonneg = n >= 0
}
"""


def main():
    cases = Cases(HERE.name)
    with tempfile.TemporaryDirectory(prefix=HERE.name + "-") as directory:
        d = Path(directory)
        files = {
            "actions": "init\nacquire\nexpire\n",
            "actions-no-nl": "init\nacquire\nreset",
            "none": "",
            "a.itf.json": '{"states":[{"mbt::actionTaken":"init"},{"mbt::actionTaken":"acquire"}]}',
            "b.itf.json": '{"states":[{"mbt::actionTaken":"init"},{"mbt::actionTaken":"expire"}]}',
            "nombt.itf.json": '{"states":[{"mbt::actionTaken":"init"},{"holder":"n1"}]}',
            "empty.itf.json": '{"states":[]}',
            "bad.itf.json": "not json",
            "counter.qnt": SPEC,
            "inc-only": "init\ninc\n",
            "with-reset": "init\ninc\nreset\n",
        }
        for name, text in files.items():
            (d / name).write_text(text)
        run = lambda code, label, *args, **kw: cases.expect(code, label, "bash", COV, *args, cwd=d, **kw)
        run(0, "every required action occurs", "actions", "a.itf.json", "b.itf.json")
        run(
            1,
            "last action without trailing newline is checked",
            "actions-no-nl",
            "a.itf.json",
            "b.itf.json",
            contains=("TRACE COVERAGE FAIL",),
        )
        run(1, "an action never occurs", "actions", "a.itf.json", contains=("TRACE COVERAGE FAIL",))
        run(1, "trace has no states", "actions", "empty.itf.json")
        run(1, "trace was not generated with mbt", "actions", "a.itf.json", "b.itf.json", "nombt.itf.json")
        run(2, "trace is not JSON", "actions", "bad.itf.json")
        run(2, "no required actions listed", "none", "a.itf.json")
        run(2, "no traces given", "actions")
        # Real quint output: reset needs n > 100, which 4 steps never reach.
        cases.expect(
            0,
            "quint run --mbt writes traces",
            "quint",
            "run",
            "counter.qnt",
            "--mbt",
            "--out-itf=out_{seq}.itf.json",
            "--n-traces=3",
            "--max-steps=4",
            "--max-samples=3",
            "--seed=1",
            cwd=d,
        )
        traces = sorted(p.name for p in d.glob("out_*.itf.json"))
        run(0, "real traces cover init and inc", "inc-only", *traces)
        run(1, "real traces never take reset", "with-reset", *traces, contains=("0  reset",))
    return cases.report()


if __name__ == "__main__":
    raise SystemExit(main())
