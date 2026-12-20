#!/usr/bin/env python3
"""quint_gate.py on real quint runs: every outcome the gate must fail fails, including the ones quint exits 0 on."""

import hashlib
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from expect import SCRIPTS, Cases

GATE = SCRIPTS / "quint_gate.py"
SPECS = {
    "counter.qnt": """module counter {
  var n: int
  action init = n' = 0
  action step = n' = n + 1
  val nonneg = n >= 0
  val below3 = n < 3
  val reachedTwo = n == 2
  val reachedMinus = n == -1
}
""",
    # A declared observation that no trace reaches: quint exits 0 with [warning].
    "declared.qnt": """module declared {
  var n: int
  action init = n' = 0
  action step = n' = n + 1
  invariant nonneg = n >= 0
  observation reachedMinus = n == -1
}
""",
    # init is never enabled: quint prints [violation], then crashes.
    "noinit.qnt": """module noinit {
  var n: int
  action init = all { false, n' = 0 }
  action step = n' = n + 1
  val nonneg = n >= 0
}
""",
    # No step is ever enabled: quint prints [ok] on traces of the initial state alone.
    "nostep.qnt": """module nostep {
  var n: int
  action init = n' = 0
  action step = all { n > 5, n' = n + 1 }
  val nonneg = n >= 0
}
""",
    "broken.qnt": """module broken {
  var n: int
  action init = n' =
}
""",
}
BOUNDS = ("--max-steps=5", "--max-samples=20", "--seed=1")


def main():
    cases = Cases(HERE.name)
    with tempfile.TemporaryDirectory(prefix=HERE.name + "-") as directory:
        d = Path(directory)
        for name, text in SPECS.items():
            (d / name).write_text(text)
        (d / "PINS").write_text(
            "".join(f"{hashlib.sha256(text.encode()).hexdigest()}  {name}\n" for name, text in SPECS.items())
        )
        (d / "unpinned.qnt").write_text(SPECS["counter.qnt"].replace("counter", "unpinned"))

        def gate(code, label, *args, timeout="60", contains=(), absent=()):
            cmd = ("python3", "-B", GATE, "--pins", "PINS", "--timeout", timeout, *args)
            return cases.expect(code, label, *cmd, cwd=d, contains=contains, absent=absent)

        gate(0, "invariant holds", "run", "counter.qnt", "--invariant=nonneg", *BOUNDS, contains=("VERDICT PASS",))
        gate(
            1,
            "invariant violated",
            "run",
            "counter.qnt",
            "--invariant=below3",
            *BOUNDS,
            contains=("VERDICT VIOLATION below3",),
        )
        gate(
            0,
            "witness reached",
            "run",
            "counter.qnt",
            "--observation=reachedTwo",
            *BOUNDS,
            contains=("VERDICT OBSERVED",),
        )
        gate(
            1,
            "witness never reached",
            "run",
            "counter.qnt",
            "--observation=reachedMinus",
            *BOUNDS,
            contains=("VERDICT NOT_OBSERVED",),
        )
        gate(
            1,
            "declared observation unreached, quint exits 0",
            "run",
            "declared.qnt",
            *BOUNDS,
            contains=("[warning]", "VERDICT WARNING"),
        )
        gate(
            1,
            "empty exploration, quint exits 0",
            "run",
            "nostep.qnt",
            "--invariant=nonneg",
            *BOUNDS,
            contains=("[ok]", "VERDICT EMPTY"),
        )
        gate(
            1,
            "unsatisfiable init is not a violation",
            "run",
            "noinit.qnt",
            "--invariant=nonneg",
            *BOUNDS,
            contains=("[violation]", "VERDICT ERROR"),
        )
        gate(1, "parse error", "run", "broken.qnt", *BOUNDS, contains=("VERDICT ERROR",))
        gate(
            1,
            "unknown invariant name",
            "run",
            "counter.qnt",
            "--invariant=noSuchName",
            *BOUNDS,
            contains=("VERDICT ERROR",),
        )
        gate(
            1,
            "timeout kills quint",
            "run",
            "counter.qnt",
            "--invariant=nonneg",
            "--max-samples=100000000",
            "--max-steps=50",
            timeout="2",
            contains=("VERDICT TIMEOUT",),
        )
        gate(
            1,
            "two observations in one run",
            "run",
            "counter.qnt",
            "--observation=reachedTwo",
            "--observation",
            "reachedMinus",
            *BOUNDS,
            contains=("VERDICT REFUSED a second --observation",),
        )
        gate(
            1,
            "deprecated --witnesses",
            "run",
            "counter.qnt",
            "--witnesses",
            "reachedTwo",
            *BOUNDS,
            contains=("VERDICT REFUSED --witnesses",),
        )
        for flag in ("--trust-smt", "--state-constraints=x", "--inductive-invariant=x"):
            gate(
                1,
                f"refused {flag}",
                "verify",
                "counter.qnt",
                "--backend",
                "veil",
                flag,
                contains=(f"VERDICT REFUSED {flag.split('=')[0]}",),
            )
        gate(
            1,
            "spec not pinned",
            "run",
            "unpinned.qnt",
            "--invariant=nonneg",
            *BOUNDS,
            contains=("SPEC PIN MISSING", "VERDICT PIN_MISMATCH"),
            absent=("[ok]",),
        )
        gate(
            1,
            "required file not pinned",
            "--require",
            "Proof.lean",
            "run",
            "counter.qnt",
            "--invariant=nonneg",
            *BOUNDS,
            contains=("VERDICT PIN_MISMATCH",),
            absent=("[ok]",),
        )
        (d / "counter.qnt").write_text(SPECS["counter.qnt"].replace("n < 3", "n < 100"))
        gate(
            1,
            "weakened invariant stops at the pin check",
            "run",
            "counter.qnt",
            "--invariant=below3",
            *BOUNDS,
            contains=("SPEC PIN MISMATCH", "VERDICT PIN_MISMATCH"),
            absent=("[ok]",),
        )
        (d / "counter.qnt").write_text(SPECS["counter.qnt"])
        gate(
            1,
            "verify backend veil invariant violated (single invariant)",
            "verify",
            "counter.qnt",
            "--backend",
            "veil",
            "--invariants",
            "below3",
            contains=("VERDICT VIOLATION below3",),
        )
        gate(
            1,
            "verify backend veil invariant violated (multiple invariants)",
            "verify",
            "counter.qnt",
            "--backend",
            "veil",
            "--invariants",
            "nonneg",
            "below3",
            contains=("VERDICT VIOLATION",),
        )
        gate(
            0,
            "verify backend veil observation reached",
            "verify",
            "counter.qnt",
            "--backend",
            "veil",
            "--observation",
            "reachedTwo",
            contains=("VERDICT OBSERVED",),
        )
        gate(
            1,
            "verify backend veil unsatisfiable init is empty",
            "verify",
            "noinit.qnt",
            "--backend",
            "veil",
            "--invariants",
            "nonneg",
            contains=("[Veil] Explored 0 states.", "VERDICT EMPTY"),
        )
        gate(
            1,
            "verify backend veil no step enabled is empty",
            "verify",
            "nostep.qnt",
            "--backend",
            "veil",
            "--invariants",
            "nonneg",
            contains=("[Veil] Explored 1 states.", "VERDICT EMPTY"),
        )
        # Unit checks for quint verify verdict classification in classify().
        sys.path.insert(0, str(SCRIPTS))
        import quint_gate as qg

        for label, actual, expected in (
            (
                "classify-verify-is-violated",
                qg.classify(
                    "verify", "[violation] Found an issue\nerror: foo is violated\n  ✗ foo fails after 3 steps:\n", 1
                ),
                ("VIOLATION", ["foo"]),
            ),
            (
                "classify-verify-veil-violates",
                qg.classify(
                    "verify", "[violation] Found an issue\nerror: Veil found an execution that violates foo\n", 1
                ),
                ("VIOLATION", ["foo"]),
            ),
            (
                "classify-verify-counterexample-single-inv",
                qg.classify(
                    "verify", "[violation] Found an issue\nerror: found a counterexample\n", 1, ["--invariants", "foo"]
                ),
                ("VIOLATION", ["foo"]),
            ),
            (
                "classify-verify-counterexample-multi-inv",
                qg.classify(
                    "verify",
                    "[violation] Found an issue\nerror: found a counterexample\n",
                    1,
                    ["--invariants", "foo,bar"],
                ),
                ("VIOLATION", []),
            ),
            (
                "classify-verify-counterexample-multi-inv-space",
                qg.classify(
                    "verify",
                    "[violation] Found an issue\nerror: found a counterexample\n",
                    1,
                    ["--invariants", "foo", "bar"],
                ),
                ("VIOLATION", []),
            ),
            (
                "classify-verify-counterexample-temporal",
                qg.classify(
                    "verify",
                    "[violation] Found an issue\nerror: found a counterexample\n",
                    1,
                    ["--invariants", "foo", "--temporal", "t"],
                ),
                ("VIOLATION", []),
            ),
            (
                "classify-verify-observed",
                qg.classify("verify", "[observed] Trace found\n", 0),
                ("OBSERVED", []),
            ),
            (
                "classify-verify-noinit-crash",
                qg.classify("verify", "[violation] Found an issue\nerror: init is unsatisfiable\n", 1),
                ("ERROR", []),
            ),
        ):
            cases.count += 1
            if actual != expected:
                cases.failed.append(label)
                print(f"FAIL {label}: got {actual}, expected {expected}")
        gate(2, "no timeout", "--timeout", "0", "run", "counter.qnt", contains=("ERROR arguments",))
    return cases.report()


if __name__ == "__main__":
    raise SystemExit(main())
