# Mechanical gates: interfaces and limits

These adapted repository checks provide no solver, project model or end-to-end acceptance runner. Use the project's resource guard. The commands below define interfaces; they are not results from an installed project.

Requirements: Bash with associative arrays and `mapfile`, GNU grep at `/usr/bin/grep`, GNU coreutils with `sha256sum` and `readlink -f`; awk, sed, diff and jq; `quint` 0.35.0 or later on `PATH` for the Quint and hazard gates; Python 3 for the Quint gate, hazard, assume, driver, scope, document, agreement, anchor, brief, hand-back, unit-table, writing-comparison, hygiene, name, census-correction and refusal checks, the tool freeze and the inline-Python hook; Git for the scope audit, the hygiene scan and the tool freeze. Platform compatibility has not been exercised for this package. See [the Quint gate](#quint-gate) for what a passing run means.

## Pin check

```sh
bash scripts/check_spec_pins.sh PROJECT_ROOT SPEC_PINS [FILE...]
```

Resolve the sha256sum manifest `SPEC_PINS` relative to `PROJECT_ROOT` unless absolute. The coordinator supplies a trusted, nonempty manifest covering the model, the properties, instance modules, the hazard list and variants, the approved-assume list and, once accepted, the proof file. Each `FILE`, named as the manifest names it, must be listed in it. `sha256sum --check --strict --quiet` compares listed bytes; it cannot approve specification changes. Never let workers update their reference manifest. Exit 0 means every named file is pinned and every listed hash agrees; 1 a mismatch, a removed file or an unpinned `FILE`; 2 usage.

## Quint gate

```sh
python3 scripts/quint_gate.py [--root ROOT] --pins SPEC_PINS [--require FILE]... --timeout SECONDS run|verify QUINT_ARG...
qstack gate quint-gate --pins SPEC_PINS --timeout 600 run model.qnt --invariant=Safety --max-steps=20 --seed=1
qstack gate quint-gate --pins SPEC_PINS --timeout 1800 verify props.qnt --backend veil --main props --invariants Safety --proofs Proof.lean
```

The gate runs quint itself, in `ROOT`, in this order:

1. It refuses `--trust-smt`, `--state-constraints`, `--inductive-invariant`, the deprecated `--witnesses` and a second `--observation`. quint stops at the first observation a trace reaches and exits 0, so a second one is never checked.
2. It runs the [pin check](#pin-check) on every `.qnt` and `.lean` file in the quint arguments and on each `--require FILE`. Name imported modules with `--require`.
3. It runs quint and kills it with its children after `--timeout` seconds. Veil's model checker ignores `--max-steps` on an infinite state space, so the timeout is required.

It decides by exit code and the leading tag of quint's output, never by a substring. It prints quint's output, then one line:

```text
VERDICT <kind> [violated invariants]
```

| Kind | Meaning | Exit |
|---|---|---|
| `PASS` | `[ok]` and exit 0. For `run`, the longest trace also takes a step past its initial state. | 0 |
| `OBSERVED` | `run` or `verify` with one `--observation`: `[observed]` and exit 0 | 0 |
| `VIOLATION` | `[violation]` with a real counterexample/violation error line (`error: Invariant violated`, `error: found a counterexample`, `error: <name> is violated`, or `error: Veil found an execution that violates <name>`) | 1 |
| `WARNING` | `[warning]`: a declared observation no trace reached. quint exits 0. | 1 |
| `NOT_OBSERVED` | `[not observed]`: the one `--observation` was never reached | 1 |
| `EMPTY` | `[ok]` on traces of the initial state alone (or `[Veil] Explored 0/1 states.` for `verify --backend veil` explicit-state checks): no step was ever enabled. quint exits 0. | 1 |
| `TIMEOUT` | The gate killed quint | 1 |
| `ERROR` | Anything else: a nonzero exit, `error:`, a `✗` proof line, no tag or more than one, no trace statistics. An `init` that is never enabled prints `[violation]` and then crashes; it is an error, not a violation. | 1 |
| `REFUSED` | A refused flag. quint never runs. | 1 |
| `PIN_MISMATCH` | The pin check failed. quint never runs. | 1 |

A `run` result is a bounded check: report it with its instance, `--max-steps`, `--max-samples` and seed. Only a `verify --backend veil --proofs` result is proved. The gate does not read the proof file: the proof file audits its own extra theorems with `#guard_msgs in #print axioms`, and an error there fails the whole run.

## Hazard gate

```sh
python3 scripts/hazards.py [--root ROOT] --pins SPEC_PINS --spec SPEC.qnt --timeout SECONDS HAZARDS.tsv QUINT_ARG...
```

`HAZARDS.tsv` rows are `VARIANT<TAB>REPLACES<TAB>violates|loses<TAB>NAME`. `VARIANT` is a copy of the pinned file `REPLACES` with one hazard in it. A weakened variant must violate its invariant. An over-restricted variant must lose its observation. Each row runs `quint run SPEC.qnt --invariant=NAME` or `--observation=NAME` through the [Quint gate](#quint-gate), in a scratch copy of every pinned file with `VARIANT`'s bytes in place of `REPLACES`, with the shared `QUINT_ARG`s and the same refusals. Every other file, the properties included, is the pinned one, so a variant cannot carry a weakened property. The hazard list, every variant, every replaced file and `SPEC.qnt` must be pinned. A row passes only on `VIOLATION` naming its invariant or on `NOT_OBSERVED`. A pass, a timeout, an error or an unsatisfiable `init` fails it. An empty list fails. A lost witness is a bounded result: name the bounds in the `QUINT_ARG`s.

## Approved assumes

```sh
python3 scripts/check_assumes.py PROJECT_ROOT SPEC_PINS APPROVED.tsv
```

`APPROVED.tsv` rows are `FILE<TAB>ASSUME_NAME`, one per `assume` the property owner approved. It must be pinned, and the pin check runs first. Every `.qnt` file listed in the manifest is scanned; an `assume` missing from the list fails, and an anonymous `assume _ = ...` fails because it cannot be approved by name. Comments and strings are skipped. The scan is lexical, not a Quint parser.

## Trace coverage

```sh
bash scripts/trace_coverage.sh ACTIONS_FILE TRACE.itf.json...
```

Counts each required action, one per line of `ACTIONS_FILE`, in ITF traces written by `quint run --mbt --out-itf`. Exit 0 means every action occurs; 1 an action never occurs, a trace has no states or a state has no `mbt::actionTaken`; 2 usage or a trace that is not JSON. It counts actions only, not boundary conditions; cover those with observations.

## Driver rules

```sh
python3 scripts/check_driver.py DRIVER.rs...
qstack gate driver-rules DRIVER.rs...
```

Fails a quint-connect driver that can pass without checking the implementation: `type State = ()`, a `_` case at the top of a `switch!` body, and a struct with named fields that derives `Deserialize` without `#[serde(deny_unknown_fields)]`, so a state struct must take every spec variable it is given. The scan is lexical: a catch-all in a hand-written `match` and enum variants are not checked. The full rules, including those no script checks, are in [driver rules](driver-rules.md).

## Finding record and danger grade

```sh
python3 scripts/grade_findings.py findings.tsv [--write graded-findings.tsv]
qstack gate grade-findings findings.tsv
```

Read-only on its input. It validates the [finding record](../templates/finding-record.tsv) header, required
fields, enumerations, the fixed forms of structured fields (free text there is refused), counts and their kind,
preconditions, the three repair arms with their reference kind, the independent reviewer, the `real_but_narrow` and
`undetermined` verdicts and the lower reading of ambiguous facts, and rejects stored tier, grade or route values that
disagree with [danger grading](danger-grading.md). It compares literal long options and leading environment
assignments of the actual launch command against the documented default, which must name the same executable;
positional arguments and short options are ignored. An `unknown` launch or fact yields an `unknown` tier or grade
and the route `await_facts`, never `tier0`. `--write` fills the computed fields in a new output file, never the input. Exit zero establishes record consistency, not exposure-gate acceptance: evidence, command
semantics, the confirmation of the private-routing markers (`cross_request_data:`, `availability:`; an unmarked
service-ending impact is refused) and agreement with the reference arm remain manual, and a pending finding stays
on hold.

<a id="deductive-proof-acceptance"></a>

## Veil proof acceptance

```sh
qstack gate quint-gate --pins SPEC_PINS --require model.qnt --timeout 1800 verify props.qnt --backend veil --main props --invariants Safety --proofs Proof.lean
```

A design-model claim is "proved" only through `quint verify --backend veil --proofs`, run by the [Quint gate](#quint-gate), with every gate below holding. Missing evidence is incomplete; one passing gate cannot offset another's failure.

| Gate | Required evidence |
|---|---|
| Pinned statement | The model, the properties module, every imported module and the proof file are in the pin manifest, and the pin check passes before quint runs. `--invariants` names exactly the properties the property owner approved. `--proofs` rebuilds its obligations from the current `.qnt`, so an edited invariant or an added `assume` would still prove without the pin. |
| Approved premises | Every `assume` in the pinned `.qnt` files is listed by the [approved-assume check](#approved-assumes). No other premise exists. |
| Kernel check | `VERDICT PASS`: exit 0, `[ok]` and no `✗` line. Lean's kernel checks every obligation. A `sorry`, `--trust-smt` or a build error fails the run. |
| Audited extra theorems | Every theorem in the proof file beyond the generated obligations, witnesses included, carries `#guard_msgs in #print axioms <name>` whose expected text lists only `propext`, `Classical.choice` and `Quot.sound`. An error anywhere in the proof file fails the whole run, so the audit fails closed. |
| Result identity | Record the pin manifest hash, the quint, Veil and Lean versions, the command and the raw output. A result counts only for those bytes and tools. |

Keep S4 calibration, non-vacuity and S5 attacks as stage prerequisites. A proof does not replace the [hazard gate](#hazard-gate) or the [witness gate](#witness-gate). A bounded run is "checked" with its instance and bounds, never "proved".

Only after all gates pass, report "the design model's properties are proved under the listed assumes." Describe implementation evidence as validation against the model, not as a proof of the code.

## Witness gate

A witness is a Quint observation: a state predicate the property talks about, which a passing model must reach.

- **Bounded witness.** Run each witness as its own `quint run --observation=<name>` through the [Quint gate](#quint-gate). Only `OBSERVED` passes. `NOT_OBSERVED`, `WARNING`, `EMPTY`, a timeout or an error fails. Report it as checked, with its instance, `--max-steps`, `--max-samples` and seed. The gate refuses a second `--observation`, because quint stops at the first one reached and exits 0.
- **Every-size witness.** State the witness as a theorem in the pinned proof file: for every instance the module's assumptions accept, some reachable state satisfies the predicate. Prove beside it that the assumptions hold, so the theorem is not vacuous. Audit both with `#guard_msgs in #print axioms`, as in [Veil proof acceptance](#deductive-proof-acceptance). A `sorry` witness fails the audit on `sorryAx`, and deleting the audit line breaks the pin.

The every-size proof unfolds names that Veil generates (`Init`, `Next`, `NextAct`, `<action>.ext.tr`, `Assumptions`). A Veil upgrade may rename them. A witness that needs a step for each participant needs induction over the participant set.

## Write-scope audit

```sh
QSTACK_PROJECT_ROOT=PROJECT_ROOT python3 scripts/scope_check.py ROLE path/to/output
QSTACK_PROJECT_ROOT=PROJECT_ROOT python3 scripts/scope_check.py --all
```

Role cards live in `PROJECT_ROOT/agents/<role>.md`, begin with YAML front matter, and declare unquoted globs in this restricted form:

```yaml
writable:
  - assigned/output/*
  - handoff/assigned-role.md
```

Supply canonical project-relative POSIX paths. Globs follow Python `fnmatch`; `*` can span slashes. `--all` reads Git's tracked and untracked status and checks whether a declared role may own each changed path,
both the source and the destination of a rename. It cannot identify the writer. Optional `QSTACK_MAIN_GLOBS` names a coordinator-owned file with one additional pattern per line; no file means no implicit coordinator grants. The audit neither resolves symlinks or traversal nor polices live writes. It does not replace a sandbox. The inherited Git rename and path parser requires canonical simple paths. Exit zero means only that the supplied paths or changed-path union match declared patterns.

## Document check

qstack's own repository check, run during development of qstack and not installed with the plugin:

```sh
mise run docs:check [--root DIR] [--links-only] [--expect-version X.Y.Z]
```

Read-only. Exit zero means zero errors in these checks:

| Check | Scope |
|---|---|
| Links | Every local link, image and `#anchor` in every `.md` file under the root resolves inside the root; anchors follow GitHub heading slugs or explicit HTML anchors. |
| Ledger | `bugs/verified-bugs.csv` has the expected header and unique `VS-NNN` ids; `violated_spec` is one of the seven pillars; `method` is one of the [method classes](exposure-gate.md#method-classes); no row citing a listed shell model is `model_check`; a row with a named `human_verifier` states a real-engine run in `evidence`. An empty ledger passes. |
| Vocabularies | The pillar table in `bugs/README.md` and the method-class table list the same names as the check. |
| Versions | The six version manifests carry one `MAJOR.MINOR.PATCH` version. |

`--links-only` checks an installed tree such as `<base>/.claude`. The real-engine test is a keyword match on the evidence text and the shell-model list is kept by hand in the script; neither judges evidence.

## Coordination and hygiene checks

```sh
python3 scripts/make_brief.py FIELDS --out BRIEF.md [--template FILE] [--force]
python3 scripts/check_brief.py BRIEF.md [--template FILE] [--hand-written]
python3 scripts/parse_handback.py REPLY [--brief BRIEF.md] [--ref OUTPUT COLUMN TABLE ID] [--changed FILE --tree DIR --sibling BRIEF.md]
python3 scripts/check_unit_table.py UNITS.tsv (--plan PLAN | --no-plan) [--final] [--briefs DIR]
python3 scripts/check_writings.py COMPARE.tsv --a A.tsv --b B.tsv [--base a|b]
python3 scripts/check_hygiene.py [ROOT] [--deny FILE] [--untracked] [--commits BASE..HEAD]
```

The brief generator and read-only checks of the coordinator's task briefs, workers' hand-back blocks, the unit table,
the comparison of two writings of a key unit and the repository itself (`qstack gate make-brief`, `check-brief`,
`parse-handback`, `check-unit-table`, `check-writings`, `check-hygiene`). The generator writes only its `--out` file. Their rules, interfaces and limits are in the
[rule registry](rule-registry.md#coordination-and-hygiene-checks); each prints `--help`. They check form and
consistency with the named logs and files, not whether the work is right.

Before a push, run the hygiene check with `--commits` on the range the push publishes, for example
`--commits origin/main..HEAD`. A push carries every commit of the range, so a file cleaned in the working tree
still goes out in the older commit that holds it; the check scans every file version a commit of the range adds or
changes and every commit message, and fails on a range with no commits. Keep data and tool changes in separate
commits, so that one can be replaced without the other.

## Name check

```sh
python3 scripts/check_names.py SOURCE TABLE.tsv --column NAME [--column NAME] [--id-column NAME] [--allow FILE]
```

Read-only. At acceptance, a table whose sentences name code (property clauses, instance sentences, census rows)
is refused when a class, function or field it names does not exist in the source tree at the pinned revision. The
index holds identifiers of code only, not of comments, docstrings (a string that is a whole statement) or
documents; a `//` or `/*` inside a string literal of C-like code does not start a comment. Names match whole, so an
abbreviated class name that is a prefix of a real one is missing. `--help` lists the word shapes taken as code
names. A CamelCase product or model name needs an entry in the `--allow` file (`name`, `reason`); every entry must
be used. The check does not verify that a named method belongs to the named class.

## Census corrections

```sh
python3 scripts/check_census_fixes.py FIXES.tsv --table NAME=PATH [--table NAME=PATH] [--source SOURCE]
python3 scripts/check_census_fixes.py --template
```

A correction of a census row, found by a second census, a second pass or a review, is recorded with who made it,
which row of which table (`row_key`), the field, the wrong and the right value, its kind (`missed_write`,
`not_shared`, `wrong_subsystem`, `wrong_access`, `wrong_site`, `wrong_condition`, `wrong_lifetime`), what found it
and `path:line` evidence. With `--table`, the table must now hold the right value (a recorded correction that was
never applied fails), a missed row must exist and a removed row must be gone (a `missed_write` cannot have the
right value `(removed)`); with `--source`, every cited line must exist in a file inside the source tree, a range
running upwards. See [S0 census](../skills/qstack-s0-census/SKILL.md#2-procedure) step 4.

## Refusal record

```sh
python3 scripts/check_refusals.py REFUSALS.tsv [--docs DOC_ROOT]
```

The two questions of the refusal rule for every refused or ineffective operation of a check on real code, with the
documentation read; see [checks derived from a clause](contracts.md#refusal-record).

## Frozen tool copies

```sh
python3 scripts/freeze_tools.py DEST --rev COMMIT [--path scripts --path templates]
python3 scripts/freeze_tools.py --verify DEST [--root REPO]
```

Tasks that run while the toolkit itself is being changed use a read-only copy of the scripts and templates of one
commit, never the live worktree: a template or grader changed under running tasks makes one task's output fail
the new check and another hand in two formats. The copy carries a SHA-256 manifest (`FREEZE.sha256`, the
`sha256sum` format that [the pin check](#pin-check) also reads) and the commit it came from (`FREEZE.txt`); it is
written next to `DEST` and renamed into place, and a second freeze of other content into the same `DEST` is
refused. Briefs name `DEST/scripts/...` and `DEST/templates/...`; a task moves to a new version only through a new
brief naming a new copy. `--verify` checks the hashes, that no file was added or removed, that nothing is
writable and, with `--root`, that the copy still equals its commit. The read-only mode is a marker, not a lock:
the manifest is what proves the copy unchanged.

## Inline Python hook

Project rules forbid running Python code written inline in an agent's shell (`python3 -c ...`, `python3 -` with a
here-document or a pipe) outside the project's resource guard. A sentence in every brief did not stop it: three
agents each typed `python3 -` once in one evening. [`scripts/refuse_inline_python.py`](../scripts/refuse_inline_python.py)
refuses such a command before it runs. It reads the command with the shell's quoting rules (quotes, backslashes,
line continuations, comments, `2>/dev/null` style redirections, here-documents with quoted or escaped delimiters,
nested substitutions) and finds the interpreter behind `env` (also `env -S` and its option clusters), `nice`,
`timeout`, `taskset`, `sudo`, `xargs`, `flock`, `uv run` (also after global options) and similar wrappers, after
`;`, `&&`, `|` and newlines, and inside `bash -c` (also after `--rcfile FILE`), `eval`, `find -exec`, `coproc`,
`$(...)`, backticks, `<(...)` and here-documents a shell reads. `python3 -- -` and a program read from a file
descriptor (`/dev/stdin`, `/dev/fd/N`, `/proc/self/fd/N`) are refused like `python3 -`. A script file (also after
a here-document on standard input), `-m MODULE`, `--version` and everything run by the guard pass; a command that
cannot be read (an unclosed quote) is refused when it names a Python interpreter.

Install it for Claude Code as a `PreToolUse` hook on the Bash tool, in the project's `.claude/settings.json` or the
user's `~/.claude/settings.json`, with the absolute path of the installed script and the project's guard:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "python3 /ABSOLUTE/PATH/scripts/refuse_inline_python.py --guard compute/guard.sh --hint 'bash compute/guard.sh ROLE MEM /usr/bin/python3 -B FILE ARGS'"
          }
        ]
      }
    ]
  }
}
```

The hook reads the tool call as JSON on standard input; exit 2 refuses the call and shows the reason to the agent,
exit 0 lets it run, and unreadable input exits 1, which is reported and does not block. A harness with another
pre-command hook can call `refuse_inline_python.py --guard GUARD --command 'TEXT'` and refuse on exit 2. Try it
with `--command 'python3 -'` (exit 2) and `--command 'python3 tool.py'` (exit 0) after installing.

Under pi and omp, the package's extension (`extensions/qstack`) runs the same script on every `bash` tool call and
blocks the call on exit 2, with the script's message as the reason. It is off unless `QSTACK_PYTHON_GUARD` is set in
the agent's environment, for example in the project's `mise.toml` `[env]`: guard path suffixes separated by `:`
(`compute/guard.sh`), or an empty value to refuse all inline Python. `QSTACK_PYTHON_HINT` is passed as `--hint`. Like
the Claude Code hook, an exit other than 2 (no `python3`, a timeout after 10 seconds) lets the call run. The `eval`
tool's Python cells are not shell commands and are not checked.

**Limits.** The hook reads text; it does not run a shell, and no list of patterns can close what follows. It
knows the options of the wrappers named above, of bash and env and of the Python interpreter, and nothing else:
a program it does not model that starts another program (`su -c`, `script -c`, `ssh`, `parallel`, `make`, awk's
`system()`, `perl -e` and the like) passes. So do commands a shell reads from a pipe (`echo ... | bash`), scripts
written first and run later, aliases and functions, variables that expand to a command (`$CMD -c ...`), a program
file that is a link to standard input or a FIFO, and a here-document body that no shell reads. Of the ways past
the 0.125.0 parser, those that came from reading the shell wrongly (quotes, comments, continuations,
descriptor numbers, here-documents, substitutions) were closed by reading it
with the shell's rules, those that came from a modelled program's options were closed for that program, and the
rest of that class is the limit above. It is a guard rail for a habit, not a sandbox.
