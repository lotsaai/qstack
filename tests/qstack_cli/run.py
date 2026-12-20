#!/usr/bin/env python3
"""Exercise qstack_cli.py: gates pass their arguments and exit code through, and doctor reports the toolchain."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE.parents[1] / "qstack_cli.py"
checks = 0


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def invoke(*args, code, contains=(), label="", env=None):
    global checks
    result = subprocess.run(
        [sys.executable, "-B", str(CLI), *map(str, args)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )
    output = result.stdout + result.stderr
    require(result.returncode == code, f"{label}: expected exit {code}, got {result.returncode}: {output}")
    for fragment in contains:
        require(fragment in output, f"{label}: missing {fragment!r} in {output}")
    checks += 1
    return output


def main():
    global checks
    with tempfile.TemporaryDirectory(prefix="qstack-cli-") as directory:
        scratch = Path(directory)
        # quint_gate refuses the flag before it reads pins or runs quint, so no quint is needed here.
        invoke(
            "gate",
            "quint-gate",
            "--pins",
            "PINS",
            "--timeout",
            "5",
            "run",
            "spec.qnt",
            "--trust-smt",
            code=1,
            contains=("VERDICT REFUSED --trust-smt",),
            label="quint-gate-refused",
        )
        invoke("gate", "quint-gate", "run", code=2, contains=("ERROR arguments",), label="quint-gate-usage")
        invoke("gate", "trace-coverage", code=2, contains=("Usage: trace_coverage.sh",), label="shell-gate-usage")
        # doctor: a quint older than 0.35.0 and a Veil that was never built are reported missing.
        bin_dir = scratch / "bin"
        bin_dir.mkdir()
        (bin_dir / "quint").write_text("#!/usr/bin/env bash\necho 0.34.2\n")
        (bin_dir / "quint").chmod(0o755)
        (bin_dir / "java").write_text("#!/usr/bin/env bash\necho 'openjdk version \"17.0.19\" 2026-04-21' >&2\n")
        (bin_dir / "java").chmod(0o755)
        quint_home = scratch / "quint-home"
        env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", QUINT_HOME=str(quint_home))
        invoke(
            "doctor",
            code=0,
            env=env,
            label="doctor-old-quint-no-veil-old-java",
            contains=(
                "[missing] Quint 0.35.0 or later (found 0.34.2)",
                f"[missing] Veil and Lean: not built under {quint_home / 'veil'}; run `quint veil install` first",
                '[warn]    Java (only for quint verify --backend tlc or apalache): openjdk version "17.0.19"',
                "requiring Java 21+",
            ),
        )
        (bin_dir / "java").write_text("#!/usr/bin/env bash\necho 'java version \"1.8.0_422\"' >&2\n")
        invoke(
            "doctor",
            code=0,
            env=env,
            label="doctor-java-1-8",
            contains=(
                '[warn]    Java (only for quint verify --backend tlc or apalache): java version "1.8.0_422"',
                "requiring Java 21+",
            ),
        )
        (bin_dir / "java").write_text("#!/usr/bin/env bash\necho 'openjdk version \"21.0.5\" 2024-10-15' >&2\n")
        (bin_dir / "quint").write_text("#!/usr/bin/env bash\necho 0.35.0\n")
        (bin_dir / "node").write_text("#!/usr/bin/env bash\necho v20.19.0\n")
        (bin_dir / "node").chmod(0o755)
        (quint_home / "veil" / "workspace-0").mkdir(parents=True)
        (quint_home / "veil" / "workspace-0" / ".quint-built").write_text("digest")
        output = invoke(
            "doctor",
            code=0,
            env=env,
            label="doctor-old-node",
            contains=("[ok]      Veil and Lean", "[missing] Node.js 22.18.0+"),
        )
        require("[missing] Quint" not in output, f"doctor-old-node: quint 0.35.0 reported missing: {output}")
        (bin_dir / "node").write_text("#!/usr/bin/env bash\necho v23.2.0\n")
        invoke("doctor", code=0, env=env, label="doctor-node-23-2", contains=("[missing] Node.js 22.18.0+",))
        (bin_dir / "node").write_text("#!/usr/bin/env bash\necho v22.18.0\n")
        out_ok = invoke(
            "doctor", code=0, env=env, label="doctor-node-22-18", contains=("[ok]      Node.js", "[ok]      Java")
        )
        require("[missing] Node.js" not in out_ok, f"doctor-node-22-18: node 22.18.0 reported missing: {out_ok}")

        # setup: --harness limits targets, preserves non-qstack files in subdirs, refuses collisions/symlinks unless --force.
        ws = scratch / "workspace"
        ws.mkdir()
        invoke("setup", "--target", ws, "--harness", "claude", code=0, env=env, label="setup-claude-only")
        require((ws / ".claude" / "third_party" / "quint" / "LICENSE").is_file(), "third_party not installed")
        require(not (ws / ".agents").exists(), "--harness claude created .agents")
        require(not (ws / ".cursor").exists(), "--harness claude created .cursor")
        docs_check = subprocess.run(
            [
                sys.executable,
                "-B",
                str(HERE.parents[1] / ".mise" / "tasks" / "docs" / "check"),
                "--root",
                str(ws / ".claude"),
                "--links-only",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        require(
            docs_check.returncode == 0,
            f"docs/check on installed .claude failed: {docs_check.stdout}{docs_check.stderr}",
        )

        # Pre-existing user files in matching subdirectories must survive re-install.
        user_brief = ws / ".claude" / "templates" / "briefs" / "custom-user.md"
        user_brief.write_text("# User custom template\n")
        invoke("setup", "--target", ws, "--harness", "claude", code=0, env=env, label="setup-reinstall-preserves-user")
        require(user_brief.read_text() == "# User custom template\n", "user file in templates/briefs was wiped")

        # Colliding non-qstack file and symlink dir must refuse without --force and not crash on rmtree(symlink).
        (ws / ".claude" / "LICENSE").write_text("user custom license\n")
        invoke(
            "setup",
            "--target",
            ws,
            "--harness",
            "claude",
            code=1,
            env=env,
            contains=("refused to overwrite", "LICENSE"),
            label="setup-refuses-user-license",
        )
        require(
            (ws / ".claude" / "LICENSE").read_text() == "user custom license\n", "LICENSE was overwritten on refusal"
        )

        # Replace skills/qstack-mode with a symlink to a directory: must refuse cleanly, then succeed with --force.
        import shutil

        qmode = ws / ".claude" / "skills" / "qstack-mode"
        shutil.rmtree(qmode)
        ext_dir = scratch / "ext-skill"
        ext_dir.mkdir()
        (ext_dir / "keep.txt").write_text("do not delete\n")
        qmode.symlink_to(ext_dir)
        invoke(
            "setup",
            "--target",
            ws,
            "--harness",
            "claude",
            code=1,
            env=env,
            contains=("refused to overwrite", "qstack-mode (symlink)"),
            label="setup-refuses-symlink-dir",
        )
        invoke(
            "setup", "--target", ws, "--harness", "claude", "--force", code=0, env=env, label="setup-force-symlink-dir"
        )
        require(not qmode.is_symlink() and (qmode / "SKILL.md").is_file(), "force did not replace symlink with dir")
        require((ext_dir / "keep.txt").read_text() == "do not delete\n", "symlink target contents were modified")

        # Symlinked dotdir itself must refuse without --force and unlink cleanly (preserving target) with --force.
        sym_ws = scratch / "sym-ws"
        sym_ws.mkdir()
        real_claude = scratch / "real-claude"
        real_claude.mkdir()
        (real_claude / "keep.txt").write_text("keep me\n")
        (sym_ws / ".claude").symlink_to(real_claude)
        invoke(
            "setup",
            "--target",
            sym_ws,
            "--harness",
            "claude",
            code=1,
            env=env,
            contains=("refused to overwrite", ".claude (symlink)"),
            label="setup-refuses-symlink-dotdir",
        )
        invoke(
            "setup",
            "--target",
            sym_ws,
            "--harness",
            "claude",
            "--force",
            code=0,
            env=env,
            label="setup-force-symlink-dotdir",
        )
        require(
            not (sym_ws / ".claude").is_symlink() and (real_claude / "keep.txt").read_text() == "keep me\n",
            "symlink dotdir target touched",
        )

        # Malformed or path-escaping manifest must be refused without --force and never delete outside dotdir.
        outside = scratch / "outside-victim.txt"
        outside.write_text("untouched\n")
        manifest_path = sym_ws / ".claude" / ".qstack-manifest.json"
        manifest_path.write_text('{"files": {"../outside-victim.txt": "' + "0" * 64 + '"}}\n')
        invoke(
            "setup",
            "--target",
            sym_ws,
            "--harness",
            "claude",
            code=1,
            env=env,
            contains=("refused to overwrite", "invalid manifest entry"),
            label="setup-refuses-escaping-manifest",
        )
        require(outside.read_text() == "untouched\n", "escaping manifest deleted outside file")
        invoke(
            "setup",
            "--target",
            sym_ws,
            "--harness",
            "claude",
            "--force",
            code=0,
            env=env,
            label="setup-force-replaces-bad-manifest",
        )
        require(outside.read_text() == "untouched\n", "force install deleted escaping manifest entry")

        # Symlinked manifest must refuse without --force and never write through symlink under --force.
        sym_manifest_target = scratch / "manifest-target.json"
        sym_manifest_target.write_text("do not overwrite\n")
        manifest_path.unlink()
        manifest_path.symlink_to(sym_manifest_target)
        invoke(
            "setup",
            "--target",
            sym_ws,
            "--harness",
            "claude",
            code=1,
            env=env,
            contains=("refused to overwrite", ".qstack-manifest.json (symlink)"),
            label="setup-refuses-symlink-manifest",
        )
        invoke(
            "setup",
            "--target",
            sym_ws,
            "--harness",
            "claude",
            "--force",
            code=0,
            env=env,
            label="setup-force-symlink-manifest",
        )
        require(
            not manifest_path.is_symlink() and sym_manifest_target.read_text() == "do not overwrite\n",
            "wrote through symlinked manifest",
        )

        # Partial failure during _install_target must still persist hashes of files copied so far.
        sys.path.insert(0, str(CLI.parent))
        import qstack_cli

        partial_dot = scratch / "partial" / ".claude"
        partial_src1 = scratch / "src1.txt"
        partial_src2 = scratch / "src2.txt"
        partial_src1.write_text("one\n")
        partial_src2.write_text("two\n")
        orig_copy = qstack_cli._copy_atomic
        calls = 0

        def flaky_copy(src, dst):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated disk full")
            return orig_copy(src, dst)

        qstack_cli._copy_atomic = flaky_copy
        try:
            try:
                qstack_cli._install_target(partial_dot, {"a.txt": partial_src1, "b.txt": partial_src2}, {})
            except OSError:
                pass
        finally:
            qstack_cli._copy_atomic = orig_copy
        owned_partial, m_err = qstack_cli._load_manifest(partial_dot)
        require(
            m_err is None and "a.txt" in owned_partial and "b.txt" not in owned_partial,
            "partial manifest not preserved",
        )
        checks += 1

        # User-modified retired file must be preserved on disk and dropped from manifest ownership.
        stale_dot = scratch / "stale" / ".claude"
        qstack_cli._install_target(stale_dot, {"a.txt": partial_src1, "b.txt": partial_src2}, {})
        owned_before, _ = qstack_cli._load_manifest(stale_dot)
        (stale_dot / "b.txt").write_text("user edited retired file\n")
        qstack_cli._install_target(stale_dot, {"a.txt": partial_src1}, owned_before)
        owned_after, _ = qstack_cli._load_manifest(stale_dot)
        require(
            (stale_dot / "b.txt").read_text() == "user edited retired file\n", "user-modified stale file was deleted"
        )
        require("b.txt" not in owned_after and "a.txt" in owned_after, "retired file remained in manifest")
        checks += 1
    print(f"PASS qstack_cli: {checks} CLI checks")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"ERROR self-test: {exc}", file=sys.stderr)
        raise SystemExit(1)
