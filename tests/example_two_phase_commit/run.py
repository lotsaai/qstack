#!/usr/bin/env python3
"""The two-phase-commit example: its five checks pass, a weakened property stops at the pin check, and a re-pinned
model bug is caught by the bounded check and the proof."""

import hashlib
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from expect import SCRIPTS, Cases

SPEC = HERE.parents[1] / "examples" / "verify-two-phase-commit" / "spec"
PINNED = ("model.qnt", "props.qnt", "instance.qnt", "Proof.lean", "hazards.tsv", "APPROVED.tsv", "actions.txt")
BOUNDS = ("--max-steps=20", "--max-samples=10000", "--seed=1")


def gate(*args, timeout="600"):
    req = ("--require", "model.qnt", "--require", "props.qnt")
    return ("python3", "-B", SCRIPTS / "quint_gate.py", "--pins", "PINS", *req, "--timeout", timeout, *args)


def proof():
    args = ("verify", "props.qnt", "--backend", "veil", "--main", "props", "--invariants", "consistency")
    return gate(*args, "--proofs", "Proof.lean", timeout="1800")


def main():
    cases = Cases(HERE.name)
    with tempfile.TemporaryDirectory(prefix=HERE.name + "-") as directory:
        d = Path(directory) / "spec"
        shutil.copytree(SPEC, d)
        out = Path(directory) / "itf"
        out.mkdir()
        cases.expect(0, "pins", "bash", SCRIPTS / "check_spec_pins.sh", ".", "PINS", *PINNED, cwd=d)
        cases.expect(0, "assumes", "python3", "-B", SCRIPTS / "check_assumes.py", ".", "PINS", "APPROVED.tsv", cwd=d)
        cases.expect(0, "proof", *proof(), cwd=d, contains=("✓ consistency is proved", "VERDICT PASS"))
        cases.expect(
            0,
            "bounded check",
            *gate("run", "instance.qnt", "--invariant=consistency", *BOUNDS),
            cwd=d,
            contains=("VERDICT PASS",),
        )
        cases.expect(
            0,
            "bounded veil check",
            *gate(
                "verify",
                "instance.qnt",
                "--backend",
                "veil",
                "--main",
                "two_phase_commit_3",
                "--invariants",
                "consistency",
            ),
            cwd=d,
            contains=("VERDICT PASS",),
        )
        mbt = ("--mbt", "--max-steps=20", "--seed=1")
        cases.expect(
            0,
            "sampled traces",
            *gate(
                "run",
                "instance.qnt",
                "--invariant=consistency",
                *mbt,
                f"--out-itf={out}/sampled_{{seq}}.itf.json",
                "--n-traces=50",
                "--max-samples=50",
            ),
            cwd=d,
        )
        for name, samples in (("abortedReached", "10000"), ("allCommitted", "20000")):
            cases.expect(
                0,
                f"witness {name}",
                *gate(
                    "run",
                    "instance.qnt",
                    f"--observation={name}",
                    *mbt,
                    f"--out-itf={out}/{name}_{{seq}}.itf.json",
                    "--n-traces=1",
                    f"--max-samples={samples}",
                ),
                cwd=d,
                contains=("VERDICT OBSERVED",),
            )
        traces = sorted(str(p) for p in out.glob("*.itf.json"))
        cases.expect(
            0,
            "trace regression",
            "bash",
            SCRIPTS / "trace_coverage.sh",
            "actions.txt",
            *traces,
            cwd=d,
            contains=("trace coverage OK",),
        )
        cases.expect(
            0,
            "hazard regression",
            "python3",
            "-B",
            SCRIPTS / "hazards.py",
            "--pins",
            "PINS",
            "--spec",
            "instance.qnt",
            "--timeout",
            "600",
            "hazards.tsv",
            *BOUNDS,
            cwd=d,
            contains=("hazards OK",),
        )
        # Drill 1: a weakened property never reaches quint.
        props = (d / "props.qnt").read_text()
        (d / "props.qnt").write_text(
            props.replace("not(stages.get(p1) == Committed", "true or not(stages.get(p1) == Committed")
        )
        cases.expect(
            1,
            "weakened property",
            *gate("run", "instance.qnt", "--invariant=consistency", *BOUNDS),
            cwd=d,
            contains=("SPEC PIN MISMATCH", "VERDICT PIN_MISMATCH"),
            absent=("[ok]",),
        )
        (d / "props.qnt").write_text(props)
        # Drill 2: the hazard re-pinned as the model must fail both the bounded check and the proof.
        shutil.copyfile(d / "hazards" / "commit_without_votes.qnt", d / "model.qnt")
        (d / "PINS").write_text("".join(f"{hashlib.sha256((d / n).read_bytes()).hexdigest()}  {n}\n" for n in PINNED))
        cases.expect(
            1,
            "re-pinned bug, bounded check",
            *gate("run", "instance.qnt", "--invariant=consistency", *BOUNDS),
            cwd=d,
            contains=("VERDICT VIOLATION consistency",),
        )
        cases.expect(1, "re-pinned bug, proof", *proof(), cwd=d, contains=("VERDICT ERROR",), absent=("✓",))
    return cases.report()


if __name__ == "__main__":
    raise SystemExit(main())
