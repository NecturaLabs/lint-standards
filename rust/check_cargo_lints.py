#!/usr/bin/env python3
# Managed by lint-standards rust. Do not edit; project changes go in Cargo.toml (extra lints) or
# its lint-exceptions table (weaker ones, with a reason). Update with: lint.py sync.
"""Checks that a Cargo.toml carries the managed lint table (.lint/cargo-lints.toml).

Cargo cannot include lint tables from a file, so each project keeps them in its own Cargo.toml and
this script fails when they fall behind the managed table:

  * every managed lint must be present at the same or a stricter level (allow < warn < deny <
    forbid), and a managed group (a lint with a priority) at the same priority;
  * lints the managed table does not name are free;
  * a weaker or missing lint is accepted only when it is named in
    [workspace.metadata.lint-exceptions] (else [package.metadata.lint-exceptions]) with a non-empty
    reason; each one honoured is printed.

Lints come from [workspace.lints.*] (else [lints.*]); a crate with `[lints] workspace = true` takes
the workspace's. For a workspace, every member (and the root package) must inherit or carry its own.

Usage: check_cargo_lints.py [--managed FILE] [Cargo.toml or its directory, default .]
Exit: 0 fine, 1 the table is behind, 2 unreadable input.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path
from typing import Any

LEVELS = {"allow": 0, "warn": 1, "deny": 2, "forbid": 3}
TO_FIX = "To fix:"


class UsageError(Exception):
    """The input cannot be read; exit 2."""


def load(path: Path) -> dict[str, Any]:
    """Reads a TOML file.

    Raises:
        UsageError: the file cannot be read or is not valid TOML.
    """
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except OSError as err:
        message = f"cannot read {path}: {err.strerror}"
        raise UsageError(message) from err
    except tomllib.TOMLDecodeError as err:
        message = f"{path} is not valid TOML: {err}"
        raise UsageError(message) from err


def parse(value: object) -> tuple[str, int]:
    """Returns (level, priority) of a lint value.

    Raises:
        ValueError: the level is not allow, warn, deny or forbid.
        TypeError: the priority is not an integer.
    """
    level, priority = (value, 0) if isinstance(value, str) else (None, 0)
    if isinstance(value, dict):
        level, priority = value.get("level"), value.get("priority", 0)
    if level not in LEVELS:
        message = f"unknown level {level!r} (use allow, warn, deny or forbid)"
        raise ValueError(message)
    if not isinstance(priority, int) or isinstance(priority, bool):
        message = f"priority {priority!r} is not an integer"
        raise TypeError(message)
    return level, priority


def show(value: object) -> str:
    """Spells a lint value as it is written in Cargo.toml."""
    level, priority = parse(value)
    if priority:
        return "{ " + f'level = "{level}", priority = {priority}' + " }"
    return f'"{level}"'


def difference(want: object, have: object) -> str | None:
    """Says how a project's lint value falls short of the managed one, or None when it does not."""
    want_level, want_priority = parse(want)
    try:
        level, priority = parse(have)
    except (TypeError, ValueError) as err:
        return str(err)
    if LEVELS[level] < LEVELS[want_level]:
        return f'level "{level}" is weaker than the managed "{want_level}"'
    if want_priority and priority != want_priority:
        return f"priority {priority} differs from the managed {want_priority}"
    return None


def fix_text(name: str, want: object, section: str, *, missing: bool, excused: bool) -> str:
    """Tells what to write so the lint passes."""
    fix = f"add to [{section}]: {name} = {show(want)}" if missing else f"set {name} = {show(want)}"
    if excused:
        return f"the lint-exceptions entry for {name} needs a non-empty reason string; else {fix}"
    return f"{fix}; or name it in lint-exceptions with a reason"


def check_tables(
    label: str, section: str, tables: tuple[dict[str, Any], dict[str, Any]], managed: dict[str, Any]
) -> list[str]:
    """Compares one lint table with the managed one; returns its report lines (FAIL ones fail)."""
    lints, exceptions = tables
    reasons = {key.rsplit("::", 1)[-1]: reason for key, reason in exceptions.items()}
    out = []
    for tool, wanted in managed.items():
        have_tool = lints.get(tool, {})
        for name, want in wanted.items():
            missing = name not in have_tool
            problem = "missing" if missing else difference(want, have_tool[name])
            if problem is None:
                if name in reasons:
                    out.append(f"note: {label}: exception for {name} is not needed")
                continue
            reason = reasons.get(name)
            if isinstance(reason, str) and reason.strip():
                out.append(f"exception: {label}: {tool}.{name} ({problem}): {reason.strip()}")
                continue
            fix = fix_text(
                name, want, f"{section}.{tool}", missing=missing, excused=name in reasons
            )
            out.append(f"FAIL {label}: [{section}.{tool}] {name}: {problem}. {TO_FIX} {fix}")
    return out


def own_tables(doc: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Returns a manifest's [lints] and its exceptions (workspace metadata wins over package)."""
    workspace = doc.get("workspace", {}).get("metadata", {}).get("lint-exceptions")
    package = doc.get("package", {}).get("metadata", {}).get("lint-exceptions", {})
    return doc.get("lints", {}), workspace or package


def inherits(doc: dict[str, Any]) -> bool:
    """Tells whether a manifest takes its lints from the workspace."""
    return doc.get("lints", {}).get("workspace") is True


def members(root: Path, doc: dict[str, Any]) -> list[Path]:
    """Lists the manifests of a workspace root: itself when it is a package, then its members."""
    workspace = doc["workspace"]
    excluded = {(root.parent / pattern).resolve() for pattern in workspace.get("exclude", [])}
    found = [root] if "package" in doc else []
    for pattern in workspace.get("members", []):
        for directory in sorted(root.parent.glob(pattern)):
            manifest = directory / "Cargo.toml"
            if manifest.is_file() and directory.resolve() not in excluded:
                found.append(manifest)
    return found


def check_member(
    manifest: Path, member: dict[str, Any], managed: dict[str, Any], *, workspace_has_lints: bool
) -> list[str]:
    """Checks one workspace member: it inherits, or carries its own passing table."""
    if inherits(member):
        if workspace_has_lints:
            return []
        return [f"FAIL {manifest}: has [lints] workspace = true but there is no [workspace.lints]"]
    if member.get("lints"):
        return check_tables(str(manifest), "lints", own_tables(member), managed)
    advice = "give its Cargo.toml a [lints] table with `workspace = true`"
    return [f"FAIL {manifest}: no lints. {TO_FIX} {advice}"]


def check_manifest(path: Path, managed: dict[str, Any]) -> list[str]:
    """Checks a manifest (and, for a workspace root, its members); returns the report lines."""
    doc = load(path)
    if "workspace" not in doc:
        if inherits(doc):
            return [f"note: {path}: inherits the workspace lints; check the workspace root"]
        return check_tables(str(path), "lints", own_tables(doc), managed)
    workspace_lints = doc["workspace"].get("lints")
    out = []
    if workspace_lints is not None:
        tables = (workspace_lints, own_tables(doc)[1])
        out += check_tables(str(path), "workspace.lints", tables, managed)
    manifests = members(path, doc)
    for manifest in manifests:
        member = doc if manifest == path else load(manifest)
        has_lints = workspace_lints is not None
        out += check_member(manifest, member, managed, workspace_has_lints=has_lints)
    if workspace_lints is None and not manifests:
        out.append(
            f"FAIL {path}: no [workspace.lints] tables. {TO_FIX} copy the managed ones from "
            ".lint/cargo-lints.toml"
        )
    return out


def main(argv: list[str]) -> int:
    """Runs the check; returns the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    default = Path(__file__).resolve().with_name("cargo-lints.toml")
    parser.add_argument("--managed", type=Path, default=default)
    parser.add_argument("target", nargs="?", type=Path, default=Path())
    args = parser.parse_args(argv)
    manifest = args.target / "Cargo.toml" if args.target.is_dir() else args.target
    try:
        out = check_manifest(manifest, load(args.managed).get("lints", {}))
    except UsageError as err:
        sys.stderr.write(f"check_cargo_lints: {err}\n")
        return 2
    lines = [*out]
    failed = any(line.startswith("FAIL") for line in out)
    if failed:
        lines.append(
            f"\ncheck_cargo_lints: {manifest} is behind {args.managed}. Add the lints above, or "
            'for a deliberate difference add `lint_name = "why"` under '
            "[workspace.metadata.lint-exceptions] (or [package.metadata.lint-exceptions])."
        )
    else:
        lines.append(f"check_cargo_lints: {manifest} carries every managed lint")
    sys.stdout.write("\n".join(lines) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
