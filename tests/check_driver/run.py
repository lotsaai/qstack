#!/usr/bin/env python3
"""check_driver.py fails each quint-connect driver shape that passes without checking the implementation."""

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from expect import SCRIPTS, Cases

CHECK = SCRIPTS / "check_driver.py"
GOOD = """use quint_connect::*;
use serde::Deserialize;

// type State = (); in a comment is not a driver
#[derive(Eq, PartialEq, Deserialize, Debug)]
struct SpecState(BTreeMap<NodeId, ProcState>);

#[derive(Eq, PartialEq, Deserialize, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcState {
    stage: Stage,
}

impl Driver for TwoPhaseCommitDriver {
    type State = SpecState;

    fn step(&mut self, step: &Step) -> Result {
        let note = "_ => ignored";
        switch!(step {
            Init => self.init(),
            Prepares(node: String) => { let _ = self.prepares(node); },
            Aborts(node) => match node { _ => self.aborts() }
        })
    }
}
"""
BAD = {
    "unit_state.rs": GOOD.replace("type State = SpecState;", "type State = ();"),
    "catch_all.rs": GOOD.replace("Init => self.init(),", "Init => self.init(),\n            _ => {},"),
    "partial_state.rs": GOOD.replace("#[serde(deny_unknown_fields)]\n", ""),
    "switch_brackets.rs": GOOD.replace("switch!(step {", "switch![self.step {").replace(
        "Init => self.init(),", "Init => self.init(),\n            _ => {},"
    ),
    "switch_braces_paren.rs": GOOD.replace("switch!(step {", "switch!{ self.step() {")
    .replace("        })", "        } }")
    .replace("Init => self.init(),", "Init => self.init(),\n            (_) => {},"),
    "unit_struct.rs": GOOD.replace("struct SpecState(BTreeMap<NodeId, ProcState>);", "struct SpecState;"),
    "empty_tuple_struct.rs": GOOD.replace("struct SpecState(BTreeMap<NodeId, ProcState>);", "struct SpecState();"),
}


def main():
    cases = Cases(HERE.name)
    with tempfile.TemporaryDirectory(prefix=HERE.name + "-") as directory:
        d = Path(directory)
        (d / "good.rs").write_text(GOOD)
        (d / "turbofish.rs").write_text(GOOD.replace("self.init()", "self.init::<_>()"))
        for name, text in BAD.items():
            (d / name).write_text(text)
        run = lambda code, label, *args, **kw: cases.expect(code, label, "python3", "-B", CHECK, *args, cwd=d, **kw)
        run(0, "a driver that compares full state", "good.rs", contains=("driver rules OK (1 files)",))
        run(0, "turbofish underscore in arm body is allowed", "turbofish.rs", contains=("driver rules OK (1 files)",))
        run(1, "State = ()", "unit_state.rs", contains=("unit_state.rs:15: type State = ()",))
        run(1, "a catch-all case", "catch_all.rs", contains=("catch_all.rs:21: a _ case in switch!",))
        run(1, "a partial state struct", "partial_state.rs", contains=("struct ProcState derives Deserialize",))
        run(1, "switch! with brackets and field expr", "switch_brackets.rs", contains=("a _ case in switch!",))
        run(1, "switch! with braces and (_) =>", "switch_braces_paren.rs", contains=("a _ case in switch!",))
        run(1, "unit struct deriving Deserialize", "unit_struct.rs", contains=("derives Deserialize with no fields",))
        run(
            1,
            "empty tuple struct deriving Deserialize",
            "empty_tuple_struct.rs",
            contains=("derives Deserialize with no fields",),
        )
        run(1, "one bad file among good ones", "good.rs", "catch_all.rs", contains=("1 problem(s)",))
        run(2, "missing file", "nope.rs", contains=("ERROR arguments",))
    return cases.report()


if __name__ == "__main__":
    raise SystemExit(main())
