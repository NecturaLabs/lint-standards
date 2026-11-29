#!/usr/bin/env python3
"""Require an explanatory header comment in each maintained Rust source file.

Covers workspace crate sources and integration tests; excludes generated build
output and vendored dependencies. Standard library only.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# crates/<crate>/<src|tests>/<file>.rs
MIN_PATH_PARTS = 4


def is_source(name: str) -> bool:
    """Report whether the path is a maintained crate source or integration test."""
    parts = Path(name).parts
    return (
        len(parts) >= MIN_PATH_PARTS
        and parts[0] == "crates"
        and parts[2] in {"src", "tests"}
        and name.endswith(".rs")
    )


def has_header(content: str) -> bool:
    """Report whether the first code-bearing line of the file is a comment."""
    # Crate-level inner attributes can precede the module documentation.
    in_attribute = False
    for line in content.lstrip("\ufeff").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(("//", "/*")):
            return True
        if stripped.startswith("#!["):
            in_attribute = not stripped.endswith("]")
            continue
        if in_attribute:
            if stripped.endswith("]"):
                in_attribute = False
            continue
        return False
    return False


def check() -> int:
    """Print each source file without a header comment and return 1 when there are any."""
    files = (
        subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "crates"],
            cwd=ROOT,
            check=True,
            stdout=subprocess.PIPE,
        )
        .stdout.decode("utf-8")
        .split("\0")
    )
    missing = [
        name
        for name in sorted(set(files))
        if is_source(name)
        and (ROOT / name).is_file()
        and not has_header((ROOT / name).read_text(encoding="utf-8"))
    ]
    for name in missing:
        print(f"{name}:1: add a source header comment explaining this module")
    return int(bool(missing))


def expect(label: str, *, ok: bool) -> None:
    """Fail the self-test with `label` unless `ok`.

    Raises:
        AssertionError: `ok` is false (an `assert` would vanish under `python -O`).
    """
    if not ok:
        raise AssertionError(label)


def selftest() -> int:
    """Check `is_source` and `has_header` against known paths and contents."""
    attribute_first = (
        '#![expect(\n  unsafe_code,\n  reason = "reviewed"\n)]\n//! Audited renderer.\n'
    )
    expect("app source", ok=is_source("crates/example-app/src/ui/mod.rs"))
    expect("integration test", ok=is_source("crates/example-core/tests/operations.rs"))
    expect("vendored source", ok=not is_source("vendor/example/src/mod.rs"))
    expect("build output", ok=not is_source("crates/example-core/target/build/output.rs"))
    expect("doc comment", ok=has_header("\n//! Module responsibility.\nfn main() {}"))
    expect("block comment", ok=has_header("/* Module responsibility. */\nuse std::fs;"))
    expect("byte order mark", ok=has_header("\ufeff// Module responsibility.\nmod foo;"))
    expect("comment after an attribute", ok=has_header(attribute_first))
    expect(
        "comment after code behind an attribute",
        ok=not has_header("#![expect(unsafe_code)]\nuse std::fs;\n// Too late."),
    )
    expect("comment after code", ok=not has_header("\nuse std::fs;\n// Too late."))
    expect("empty file", ok=not has_header(""))
    print("Rust header guard self-test passed")
    return 0


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else check())
