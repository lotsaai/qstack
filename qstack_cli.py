#!/usr/bin/env python3
"""CLI installer and gate runner for qstack."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIN_QUINT = (0, 35, 0)  # the first release with the Veil backend and --proofs
MIN_JAVA = 21  # Quint 0.35+ bundles Apalache 0.62+ compiled for Java 21 (class file 65.0)
# Node 22.18+ (LTS) and 23.6+ enable unflagged TypeScript type stripping and Promise.withResolvers used by extensions/qstack.
MIN_NODE_LTS = (22, 18, 0)
MIN_NODE_CURRENT = (23, 6, 0)
MANIFEST_NAME = ".qstack-manifest.json"

# Skill, agent and doc cards refer to docs/, scripts/, templates/, examples/, third_party/ and NOTICE.md by relative paths.
# Installing these next to skills/ and agents/ in every target keeps those paths valid in a clone, a /plugin install
# and `qstack setup` alike.
LINKED_DIRS = ("docs", "scripts", "templates", "examples", "third_party")
LINKED_FILES = ("NOTICE.md", "LICENSE")
HARNESSES = {
    "claude": ("Claude Code", ".claude"),
    "codex": ("Codex / Agents", ".agents"),
    "cursor": ("Cursor", ".cursor"),
}

GATES = {
    "check-pins": ROOT / "scripts" / "check_spec_pins.sh",
    "quint-gate": ROOT / "scripts" / "quint_gate.py",
    "hazards": ROOT / "scripts" / "hazards.py",
    "trace-coverage": ROOT / "scripts" / "trace_coverage.sh",
    "check-assumes": ROOT / "scripts" / "check_assumes.py",
    "driver-rules": ROOT / "scripts" / "check_driver.py",
    "check-agreement": ROOT / "scripts" / "check_agreement.py",
    "check-anchors": ROOT / "scripts" / "check_anchors.py",
    "grade-findings": ROOT / "scripts" / "grade_findings.py",
    "scope": ROOT / "scripts" / "scope_check.py",
    "make-brief": ROOT / "scripts" / "make_brief.py",
    "check-brief": ROOT / "scripts" / "check_brief.py",
    "check-unit-table": ROOT / "scripts" / "check_unit_table.py",
    "parse-handback": ROOT / "scripts" / "parse_handback.py",
    "check-writings": ROOT / "scripts" / "check_writings.py",
    "check-hygiene": ROOT / "scripts" / "check_hygiene.py",
    "check-names": ROOT / "scripts" / "check_names.py",
    "check-census-fixes": ROOT / "scripts" / "check_census_fixes.py",
    "check-refusals": ROOT / "scripts" / "check_refusals.py",
    "freeze-tools": ROOT / "scripts" / "freeze_tools.py",
    "refuse-inline-python": ROOT / "scripts" / "refuse_inline_python.py",
}


def _check_cmd(label: str, cmd: list[str]) -> bool:
    exe = shutil.which(cmd[0])
    if not exe:
        print(f"  [missing] {label} ({cmd[0]} not on PATH)")
        return False
    try:
        out = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=5)
        first = (out.stdout or out.stderr).strip().splitlines()
        summary = first[0] if first else exe
        if out.returncode != 0:
            print(f"  [missing] {label}: {summary}")
            return False
        print(f"  [ok]      {label}: {summary}")
        return True
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"  [warn]    {label}: {exc}")
        return False


def _node_supported(version: tuple[int, int, int]) -> bool:
    return version >= MIN_NODE_CURRENT or (MIN_NODE_LTS <= version < (23, 0, 0))


def _check_node() -> None:
    if not _check_cmd("Node.js (runs quint)", ["node", "--version"]):
        return
    out = subprocess.run(["node", "--version"], check=False, capture_output=True, text=True, timeout=5).stdout
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", out)
    if not m or not _node_supported(tuple(map(int, m.groups()))):
        print(
            "  [missing] Node.js 22.18.0+ (or 23.6.0+) required for TypeScript extension type stripping "
            f"(found {out.strip() or 'no version'})"
        )


def _check_quint() -> None:
    if not _check_cmd("Quint", ["quint", "--version"]):
        return
    out = subprocess.run(["quint", "--version"], check=False, capture_output=True, text=True, timeout=5).stdout
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", out)
    if not m or tuple(map(int, m.groups())) < MIN_QUINT:
        print(f"  [missing] Quint {'.'.join(map(str, MIN_QUINT))} or later (found {out.strip() or 'no version'})")


def _check_veil() -> None:
    veil = Path(os.environ.get("QUINT_HOME", Path.home() / ".quint")) / "veil"
    if any(veil.glob("workspace-*/.quint-built")):
        print(f"  [ok]      Veil and Lean: built under {veil}")
    else:
        print(
            f"  [missing] Veil and Lean: not built under {veil}; run `quint veil install` first "
            "(the ~3-4 min cold build would otherwise hit quint-gate timeouts on a first `quint verify --backend veil`)"
        )


def _parse_java_major(output: str) -> int | None:
    m = re.search(r'"(\d+)(?:\.(\d+))?', output)
    if not m:
        return None
    major, minor = int(m.group(1)), m.group(2)
    return int(minor) if major == 1 and minor is not None else major


def _check_java() -> None:
    label = "Java (only for quint verify --backend tlc or apalache)"
    exe = shutil.which("java")
    if not exe:
        print(f"  [missing] {label} (java not on PATH)")
        return
    try:
        out = subprocess.run(["java", "-version"], check=False, capture_output=True, text=True, timeout=5)
        text = (out.stdout or out.stderr).strip()
        first = text.splitlines()
        summary = first[0] if first else exe
        if out.returncode != 0:
            print(f"  [missing] {label}: {summary}")
            return
        major = _parse_java_major(text)
        if major is None or major < MIN_JAVA:
            print(f"  [warn]    {label}: {summary} (Quint 0.35+ bundles Apalache 0.62+ requiring Java {MIN_JAVA}+)")
            return
        print(f"  [ok]      {label}: {summary}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"  [warn]    {label}: {exc}")


def cmd_doctor(_args: argparse.Namespace) -> int:
    print("Checking the Quint toolchain:")
    _check_node()
    _check_quint()
    _check_veil()
    _check_java()
    return 0


def _collect_tree_files(src: Path, prefix: str, out: dict[str, Path]) -> int:
    top_count = 0
    for item in sorted(src.iterdir()):
        if item.name.startswith(".") or item.name == "__pycache__" or item.name.endswith(".pyc"):
            continue
        top_count += 1
        rel = f"{prefix}/{item.name}"
        if item.is_dir():
            _collect_tree_files(item, rel, out)
        elif item.is_file():
            out[rel] = item
    return top_count


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _valid_manifest_rel(rel: str) -> bool:
    if not rel or rel.startswith("/") or "\\" in rel or "\0" in rel or rel == MANIFEST_NAME:
        return False
    parts = rel.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _load_manifest(dotdir: Path) -> tuple[dict[str, str], str | None]:
    manifest = dotdir / MANIFEST_NAME
    if manifest.is_symlink():
        return {}, f"{manifest} (symlink)"
    if manifest.exists() and not manifest.is_file():
        return {}, f"{manifest} (not a file)"
    if not manifest.exists():
        return {}, None
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return {}, f"{manifest} (invalid manifest)"
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        return {}, f"{manifest} (invalid manifest)"
    for k, v in files.items():
        if not isinstance(k, str) or not isinstance(v, str) or not _valid_manifest_rel(k):
            return {}, f"{manifest} (invalid manifest entry {k!r})"
    return files, None


def _find_conflicts(
    dotdir: Path, desired: dict[str, Path], owned: dict[str, str], manifest_error: str | None = None
) -> list[str]:
    conflicts: list[str] = []
    if dotdir.is_symlink():
        return [f"{dotdir} (symlink)"]
    if dotdir.exists() and not dotdir.is_dir():
        return [f"{dotdir} (exists and is not a directory)"]
    if manifest_error:
        conflicts.append(manifest_error)

    checked_dirs: set[Path] = set()
    for rel, src in desired.items():
        dst = dotdir / rel
        # Check every intermediate directory inside dotdir so we never write through a symlinked directory.
        cur = dotdir
        for part in Path(rel).parts[:-1]:
            cur = cur / part
            if cur in checked_dirs:
                continue
            checked_dirs.add(cur)
            if cur.is_symlink():
                conflicts.append(f"{cur} (symlink)")
                break
            if cur.exists() and not cur.is_dir():
                conflicts.append(f"{cur} (file where a directory is needed)")
                break
        if dst.is_symlink():
            conflicts.append(f"{dst} (symlink)")
        elif dst.is_dir():
            conflicts.append(f"{dst} (directory where a file is needed)")
        elif dst.exists():
            try:
                dst_hash = _sha256(dst)
                # Safe if unmodified from previous qstack install, or already byte-identical to source.
                if owned.get(rel) != dst_hash and dst_hash != _sha256(src):
                    reason = "modified since qstack install" if rel in owned else "existing non-qstack file"
                    conflicts.append(f"{dst} ({reason})")
            except OSError:
                conflicts.append(f"{dst} (unreadable existing file)")
    return conflicts


def _copy_atomic(src: Path, dst: Path) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.tmp-")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(src, tmp_path)
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _write_manifest(dotdir: Path, files: dict[str, str]) -> None:
    manifest = dotdir / MANIFEST_NAME
    if manifest.is_symlink():
        manifest.unlink()
    elif manifest.is_dir():
        shutil.rmtree(manifest)
    fd, tmp_name = tempfile.mkstemp(dir=dotdir, prefix=f".{MANIFEST_NAME}.tmp-")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"files": files}, indent=2) + "\n")
        os.replace(tmp_path, manifest)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _has_symlink_parent(dotdir: Path, rel: str) -> bool:
    cur = dotdir
    for part in Path(rel).parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def _install_target(dotdir: Path, desired: dict[str, Path], owned: dict[str, str]) -> None:
    if dotdir.is_symlink() or (dotdir.exists() and not dotdir.is_dir()):
        dotdir.unlink()
    dotdir.mkdir(parents=True, exist_ok=True)
    manifest_files: dict[str, str] = dict(owned)
    try:
        for rel, src in desired.items():
            cur = dotdir
            for part in Path(rel).parts[:-1]:
                cur = cur / part
                if cur.is_symlink() or (cur.exists() and not cur.is_dir()):
                    cur.unlink()
                cur.mkdir(exist_ok=True)
            dst = dotdir / rel
            if dst.is_symlink():
                dst.unlink()
            elif dst.is_dir():
                shutil.rmtree(dst)
            _copy_atomic(src, dst)
            manifest_files[rel] = _sha256(src)
        for stale in sorted(set(owned) - set(desired), reverse=True):
            if not _valid_manifest_rel(stale) or _has_symlink_parent(dotdir, stale):
                manifest_files.pop(stale, None)
                continue
            target = dotdir / stale
            if target.is_file() and not target.is_symlink():
                try:
                    if _sha256(target) != owned.get(stale):
                        # Preserve user-modified retired file on disk and drop manifest ownership.
                        manifest_files.pop(stale, None)
                        continue
                except OSError:
                    manifest_files.pop(stale, None)
                    continue
                target.unlink(missing_ok=True)
                parent = target.parent
                while parent != dotdir and not parent.is_symlink():
                    try:
                        parent.rmdir()
                    except OSError:
                        break
                    parent = parent.parent
            manifest_files.pop(stale, None)
    finally:
        if dotdir.is_dir() and not dotdir.is_symlink():
            _write_manifest(dotdir, manifest_files)


def cmd_setup(args: argparse.Namespace) -> int:
    base = Path(args.target).expanduser().resolve() if args.target else Path.home()
    skills_src = ROOT / "skills"
    agents_src = ROOT / "agents"
    if not skills_src.is_dir() or not agents_src.is_dir():
        print(f"Error: skills/ or agents/ not found under {ROOT}", file=sys.stderr)
        return 1

    selected = args.harness or ["all"]
    if "all" in selected:
        harness_keys = list(HARNESSES)
    else:
        harness_keys = list(dict.fromkeys(selected))
    targets = [(HARNESSES[k][0], base / HARNESSES[k][1]) for k in harness_keys]

    linked_dirs = [d for d in LINKED_DIRS if (ROOT / d).is_dir()]
    linked_files = [f for f in LINKED_FILES if (ROOT / f).is_file()]
    missing = [d for d in LINKED_DIRS if d not in linked_dirs] + [f for f in LINKED_FILES if f not in linked_files]

    desired: dict[str, Path] = {}
    n_skills = _collect_tree_files(skills_src, "skills", desired)
    n_agents = _collect_tree_files(agents_src, "agents", desired)
    for d in linked_dirs:
        _collect_tree_files(ROOT / d, d, desired)
    for f in linked_files:
        desired[f] = ROOT / f

    plans: list[tuple[str, Path, dict[str, str]]] = []
    all_conflicts: list[str] = []
    for name, dotdir in targets:
        owned, manifest_error = _load_manifest(dotdir)
        all_conflicts.extend(_find_conflicts(dotdir, desired, owned, manifest_error))
        plans.append((name, dotdir, owned))

    if all_conflicts and not args.force:
        print("Error: qstack setup refused to overwrite existing files or symlinks:", file=sys.stderr)
        for item in all_conflicts:
            print(f"  - {item}", file=sys.stderr)
        print("Re-run with --force to replace them, or limit targets with --harness.", file=sys.stderr)
        return 1

    print(f"Installing qstack from {ROOT} into {base}:")
    if missing:
        print(f"  [warn]    not found under {ROOT}; links to them will not resolve: {', '.join(missing)}")
    linked = ", ".join(linked_dirs + linked_files)
    for name, dotdir, owned in plans:
        _install_target(dotdir, desired, owned)
        print(f"  [installed] {name}: {n_skills} skills, {n_agents} agents, {linked} -> {dotdir}")

    print()
    cmd_doctor(args)
    print("\nReady. Launch your coding agent and invoke /qstack-mode.")
    return 0


def cmd_gate(args: argparse.Namespace) -> int:
    script = GATES[args.gate]
    cmd = ([sys.executable, str(script)] if script.suffix == ".py" else ["bash", str(script)]) + args.args
    return subprocess.call(cmd)


def main() -> int:
    parser = argparse.ArgumentParser(prog="qstack", description="qstack formal verification CLI")
    sub = parser.add_subparsers(dest="command")

    p_setup = sub.add_parser(
        "setup",
        help="Check solvers and install skills, agents and the files they link to for Claude Code, Codex, and Cursor",
    )
    p_setup.add_argument("--target", help="Workspace directory to install into (defaults to user home directory)")
    p_setup.add_argument(
        "--harness",
        action="append",
        choices=[*HARNESSES, "all"],
        help="Target harness to install into (repeatable; default: all)",
    )
    p_setup.add_argument(
        "--force",
        action="store_true",
        help="Replace conflicting non-qstack files or symlinks during setup",
    )
    p_setup.set_defaults(func=cmd_setup)

    p_doc = sub.add_parser("doctor", help="Check Node.js, Quint 0.35.0 or later, the Veil build and optional Java")
    p_doc.set_defaults(func=cmd_doctor)

    p_gate = sub.add_parser("gate", help="Run a mechanical qstack verification gate script")
    p_gate.add_argument("gate", choices=list(GATES))
    p_gate.add_argument("args", nargs=argparse.REMAINDER)
    p_gate.set_defaults(func=cmd_gate)

    args = parser.parse_args()
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
