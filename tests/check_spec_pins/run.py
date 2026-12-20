#!/usr/bin/env python3
"""check_spec_pins.sh fails on every edit, removal or unpinned file it was written for."""

import hashlib
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from expect import SCRIPTS, Cases

PINS = SCRIPTS / "check_spec_pins.sh"


def pin(directory, out, *names):
    lines = (f"{hashlib.sha256((directory / n).read_bytes()).hexdigest()}  {n}\n" for n in names)
    (directory / out).write_text("".join(lines))


def main():
    cases = Cases(HERE.name)
    with tempfile.TemporaryDirectory(prefix=HERE.name + "-") as directory:
        d = Path(directory)
        (d / "lease.qnt").write_text("module lease {}\n")
        (d / "lease props.qnt").write_text("module props {}\n")
        (d / "back\\nslash.qnt").write_text("module backslash {}\n")
        pin(d, "PINS", "lease.qnt", "lease props.qnt")
        pin(d, "PINS_BS", "lease.qnt", "back\\nslash.qnt")
        (d / "EMPTY").write_text("")
        (d / "MALFORMED").write_text("not-a-sha  lease.qnt\n")
        run = lambda code, label, *args, **kw: cases.expect(code, label, "bash", PINS, *args, cwd=d, **kw)
        run(0, "pins match", ".", "PINS", contains=("spec pins OK (2 files)",))
        run(0, "required files are pinned", ".", "PINS", "lease.qnt", "lease props.qnt")
        run(0, "required file with backslash escape", ".", "PINS_BS", "back\\nslash.qnt")
        run(1, "required file is not pinned", ".", "PINS", "proofs.lean", contains=("SPEC PIN MISSING",))
        run(1, "empty pin file", ".", "EMPTY")
        run(1, "malformed pin file", ".", "MALFORMED", contains=("SPEC PIN MISMATCH",))
        run(1, "pin file is absent", ".", "NOPE", "lease.qnt")
        run(2, "too few arguments", ".")
        (d / "lease.qnt").write_text("module lease {}\n// weakened\n")
        run(1, "pinned file was edited", ".", "PINS", contains=("SPEC PIN MISMATCH",))
        pin(d, "PINS2", "lease props.qnt")
        (d / "lease props.qnt").rename(d / "gone.qnt")
        run(1, "pinned file was removed", ".", "PINS2")
        shasum_bin = shutil.which("shasum")
        awk_bin = shutil.which("awk")
        if shasum_bin and awk_bin:
            fb_bin = d / "fallback-bin"
            fb_bin.mkdir()
            (fb_bin / "shasum").symlink_to(shasum_bin)
            (fb_bin / "awk").symlink_to(awk_bin)
            pin(d, "PINS_FB", "gone.qnt")
            cases.expect(
                0,
                "shasum fallback when sha256sum is absent",
                "env",
                f"PATH={fb_bin}",
                shutil.which("bash") or "/bin/bash",
                PINS,
                ".",
                "PINS_FB",
                cwd=d,
                contains=("spec pins OK (1 files)",),
            )
    return cases.report()


if __name__ == "__main__":
    raise SystemExit(main())
