#!/usr/bin/env python3
"""Installs, checks and syncs the shared lint bundles in `<bundle>/` (Python 3.11+, stdlib only).

    lint.py install <bundle>... --target DIR [--name NAME] [--package DIR]... [--only FILE,...] [--force] [--dry-run]
    lint.py check   --target DIR            exit 1 and list each managed file that is missing or different
    lint.py sync    --target DIR [--dry-run]  rewrite the managed files of the recorded bundles
    lint.py status  --root DIR              every repository under DIR with a .lint/bundles: in step or behind
    lint.py list    [<bundle>]

Each bundle's MANIFEST has one tab-separated line per file: `source  destination  mode  kind`.
mode is `x` (executable) or `-`; kind is `managed` (lint-standards owns it, sync rewrites it), `seed`
(installed once, then the project's own), `fragment` (appended to the composed .editorconfig) or
`package-seed` (a seed installed into each package directory, with {{LINT}} filled with the package's
relative path to `.lint`). A destination may contain {{SLUG}}, {{ENV_PREFIX}} and {{NS}}. A line
with three columns is a `seed`. A source starting with `@` is
relative to the lint-standards root, otherwise to the bundle directory. The record `.lint/bundles` in
the target says which bundles are installed and where their packages are. Exit codes: 0 fine,
1 drift or refused, 2 usage. See README.md.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import posixpath
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

LINT_DIR = Path(__file__).resolve().parent
ROOT = LINT_DIR
RECORD = ".lint/bundles"
RECORD_HEADER = "# lint-standards record: written by lint.py, read by .lint/check.sh. Do not edit by hand.\n"
KINDS = ("managed", "seed", "fragment", "package-seed")
ROOT_TRUE = re.compile(r"^\s*root\s*=\s*true\s*$", re.IGNORECASE)


class UsageError(Exception):
    """A bad argument or a malformed bundle: exit 2."""


@dataclass
class Entry:
    src: str
    dest: str
    exec: bool
    kind: str


@dataclass
class Record:
    version: str = ""
    name: str = ""
    bundles: dict[str, list[str]] = field(default_factory=dict)  # name -> package dirs, in install order


@dataclass
class Want:
    bundle: str
    src: str
    dest: str
    text: str
    exec: bool
    kind: str


# --- bundles and the record -------------------------------------------------------------------


def bundle_names() -> list[str]:
    return sorted(p.parent.name for p in LINT_DIR.glob("*/MANIFEST"))


def manifest(bundle: str) -> list[Entry]:
    path = LINT_DIR / bundle / "MANIFEST"
    if not path.is_file():
        raise UsageError(f"unknown bundle '{bundle}' ({', '.join(bundle_names())})")
    entries = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        cols = line.split("\t")
        if len(cols) == 3:
            cols.append("seed")
        if len(cols) != 4 or cols[2] not in ("x", "-") or cols[3] not in KINDS:
            raise UsageError(f"{path}:{n}: expected 'source<TAB>destination<TAB>x|-<TAB>{'|'.join(KINDS)}'")
        if cols[1].startswith("/") or ".." in cols[1].split("/"):
            raise UsageError(f"{path}:{n}: destination '{cols[1]}' must stay inside the project")
        entries.append(Entry(cols[0], cols[1], cols[2] == "x", cols[3]))
    return entries


def current_version() -> str:
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip() or "unknown"
    except OSError:
        return "unknown"


def read_record(target: Path) -> Record | None:
    path = target / RECORD
    if not path.is_file():
        return None
    rec = Record()
    for line in path.read_text(encoding="utf-8").splitlines():
        cols = line.split("\t")
        if cols[0] == "version" and len(cols) > 1:
            rec.version = cols[1]
        elif cols[0] == "name" and len(cols) > 1:
            rec.name = cols[1]
        elif cols[0] == "bundle" and len(cols) > 1:
            rec.bundles[cols[1]] = cols[2:]
    return rec


def write_record(target: Path, rec: Record) -> None:
    lines = [RECORD_HEADER, f"version\t{rec.version}\n", f"name\t{rec.name}\n"]
    lines += ["\t".join(["bundle", b, *pk]) + "\n" for b, pk in rec.bundles.items()]
    path = target / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8")


def clean_package(p: str) -> str:
    q = posixpath.normpath(p)
    if q.startswith("/") or q == ".." or q.startswith("../"):
        raise UsageError(f"--package '{p}' must be a directory inside the target")
    return q


# --- rendering --------------------------------------------------------------------------------


def names_from(name: str) -> dict[str, str]:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    ns = "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9]+", name) if w)
    if not slug or not ns:
        raise UsageError(f"--name '{name}' has no letters or digits")
    return {"NAME": name, "SLUG": slug, "ENV_PREFIX": slug.upper().replace("-", "_"), "NS": ns}


PATH_KEYS = ("SLUG", "ENV_PREFIX", "NS")  # path-safe by construction; {{NAME}} is free text, never a path


def place(bundle: str, dest: str, name: str) -> str:
    """The destination with its placeholders filled, for example Source/{{NS}}Tests/.clang-tidy."""
    values = names_from(name)
    for key in PATH_KEYS:
        dest = dest.replace("{{" + key + "}}", values[key])
    if "{{" in dest:
        raise UsageError(f"bundle '{bundle}': destination '{dest}' may use only " + ", ".join("{{" + k + "}}" for k in PATH_KEYS))
    return dest


def render(bundle: str, entry: Entry, name: str, package: str = ".") -> str:
    base = ROOT / entry.src[1:] if entry.src.startswith("@") else LINT_DIR / bundle / entry.src
    try:
        text = base.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise UsageError(f"bundle '{bundle}': cannot read source '{entry.src}': {e}") from e
    values = names_from(name) | {"LINT": posixpath.relpath(".lint", package)}
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def wanted(bundles: dict[str, list[str]], name: str) -> list[Want]:
    """Every file the recorded bundles put in a project, with the .editorconfig fragments composed in."""
    wants: dict[str, Want] = {}
    fragments: list[tuple[str, Entry]] = []
    for bundle, packages in bundles.items():
        for e in manifest(bundle):
            if e.kind == "fragment":
                fragments.append((bundle, e))
                continue
            dest = place(bundle, e.dest, name)
            targets = [(dest, ".")]
            if e.kind == "package-seed":
                targets = [(posixpath.normpath(posixpath.join(p, dest)), p) for p in packages or ["."]]
            for dest, pkg in targets:
                w = Want(bundle, e.src, dest, render(bundle, e, name, pkg), e.exec, e.kind)
                prior = wants.get(dest)
                if prior is None:
                    wants[dest] = w
                elif not (prior.kind == "managed" and w.kind == "seed"):  # a legacy seed of a composed file yields
                    raise UsageError(f"bundles '{prior.bundle}' and '{bundle}' both install '{dest}'")
    for bundle, e in fragments:
        base = wants.get(place(bundle, e.dest, name))
        if base is None or base.kind != "managed":
            raise UsageError(f"bundle '{bundle}': fragment target '{e.dest}' is not a managed file of a recorded bundle")
        frag = "\n".join(ln for ln in render(bundle, e, name).splitlines() if not ROOT_TRUE.match(ln)).strip("\n")
        base.text = base.text.rstrip("\n") + f"\n\n# --- {bundle}\n{frag}\n"
    return list(wants.values())


# --- writing ----------------------------------------------------------------------------------


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def mode_ok(w: Want, out: Path) -> bool:
    return not w.exec or os.access(out, os.X_OK)


def backup(target: Path, dest: str, stamp: str) -> None:
    to = target / ".lint-backup" / stamp / dest
    to.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(target / dest, to)


def put(target: Path, w: Want) -> None:
    out = target / w.dest
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(w.text, encoding="utf-8")
    out.chmod(0o755 if w.exec else 0o644)


def drift(target: Path, wants: list[Want]) -> list[tuple[str, str]]:
    """(state, dest) for each managed file that is missing or different."""
    found = []
    for w in (w for w in wants if w.kind == "managed"):
        have = read_text(target / w.dest)
        if have is None:
            found.append(("missing", w.dest))
        elif have != w.text:
            found.append(("differs", w.dest))
        elif not mode_ok(w, target / w.dest):
            found.append(("differs (not executable)", w.dest))
    return found


# --- commands ---------------------------------------------------------------------------------


def target_dir(arg: str) -> Path:
    t = Path(arg)
    if not t.is_dir():
        raise UsageError(f"target '{arg}' is not a directory")
    return t.resolve()


def cmd_install(a: argparse.Namespace) -> int:
    target = target_dir(a.target)
    names = list(dict.fromkeys(["common", *a.bundles]))
    for b in names:
        manifest(b)  # unknown bundle or bad MANIFEST: exit 2 before anything is written
    packages = [clean_package(p) for p in a.package]
    old = read_record(target) or Record()
    name = a.name or old.name or target.name
    new = Record(current_version(), name, dict(old.bundles))
    for b in names:
        merged = list(new.bundles.get(b, []))
        merged += [p for p in packages if b != "common" and p not in merged]
        new.bundles[b] = merged
    only = set(a.only.split(",")) if a.only else None
    previous = {w.dest: w.text for w in wanted(old.bundles, old.name or name)}
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    done = skipped = refused = 0
    for w in wanted(new.bundles, name):
        if w.bundle not in names or (only is not None and w.src not in only and w.dest not in only):
            continue
        have = read_text(target / w.dest)
        verb = None
        if have is None:
            verb = "install"
        elif have == w.text:
            if not mode_ok(w, target / w.dest):
                verb = "chmod"
        elif w.kind == "managed" and have == previous.get(w.dest):
            verb = "update"  # our own earlier rendering, for example an .editorconfig before a new fragment
        elif a.force:
            verb = "replace"
        elif w.kind == "managed":
            print(f"refuse   {w.dest} (differs from the bundle; --force backs it up and replaces it)")
            refused += 1
            continue
        else:
            print(f"skip     {w.dest} (exists; --force replaces it after a backup)")
            skipped += 1
            continue
        if verb is None:
            continue
        if a.dry_run:
            print(f"would {verb}  {w.dest}")
            continue
        if verb == "replace":
            backup(target, w.dest, stamp)
        put(target, w)
        print(f"{verb:<8} {w.dest}")
        done += 1
    if not a.dry_run:
        write_record(target, new)
    packs = ", ".join(f"{b}({' '.join(p)})" for b, p in new.bundles.items() if p)
    print(f"\n{done} written, {skipped} skipped, {refused} refused. Name: {name}" + (f". Packages: {packs}" if packs else ""))
    print("Next: read the lint-standards README (each bundle has its own) for what to adapt (paths, thresholds, allows), then run .lint/check.sh once.")
    return 1 if refused else 0


def load(target_arg: str) -> tuple[Path, Record, list[Want]]:
    target = target_dir(target_arg)
    rec = read_record(target)
    if rec is None:
        raise SystemExit(f"lint.py: {target} has no {RECORD}: nothing installed (lint.py install <bundle> --target DIR)")
    return target, rec, wanted(rec.bundles, rec.name or target.name)


def cmd_check(a: argparse.Namespace) -> int:
    target, _, wants = load(a.target)
    found = drift(target, wants)
    for state, dest in found:
        print(f"{state:<9} {dest}")
    if found:
        print(f"\n{len(found)} managed file(s) out of step: run lint.py sync --target {target}")
        return 1
    print("lint configs in step")
    return 0


def cmd_sync(a: argparse.Namespace) -> int:
    target, rec, wants = load(a.target)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    changed = 0
    for state, dest in drift(target, wants):
        w = next(x for x in wants if x.dest == dest)
        print(f"{'would sync' if a.dry_run else 'sync'}  {dest} ({state})")
        changed += 1
        if a.dry_run:
            continue
        if state != "missing" and read_text(target / dest) != w.text:
            backup(target, dest, stamp)
        put(target, w)
    if not a.dry_run and rec.version != current_version():
        rec.version = current_version()
        write_record(target, rec)
    print(f"{changed} managed file(s) {'would change' if a.dry_run else 'rewritten'}; seeds are never touched")
    return 0


def cmd_status(a: argparse.Namespace) -> int:
    root = Path(a.root)
    if not root.is_dir():
        raise UsageError(f"root '{a.root}' is not a directory")
    behind = 0
    repos = sorted({p.parent.parent for p in [*root.glob(RECORD), *root.glob("*/" + RECORD)]})
    for repo in repos:
        rec = read_record(repo) or Record()
        try:
            found = drift(repo, wanted(rec.bundles, rec.name or repo.name))
        except UsageError as e:
            found = [("error", str(e))]
        state = f"behind ({len(found)}: {', '.join(d for _, d in found)})" if found else "in step"
        behind += bool(found)
        print(f"{repo.name:<28} {state:<12} v{rec.version or '?'}  {' '.join(rec.bundles)}")
    if not repos:
        print(f"no repository with a {RECORD} under {root}")
    return 1 if behind else 0


def cmd_list(a: argparse.Namespace) -> int:
    if not a.bundle:
        print("\n".join(bundle_names()))
        return 0
    for e in manifest(a.bundle):
        print(f"{e.src} -> {e.dest}  [{e.kind}{', executable' if e.exec else ''}]")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="lint.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("install", help="install bundles (common is always added)")
    i.add_argument("bundles", nargs="+")
    i.add_argument("--target", default=".")
    i.add_argument("--name", help="project name for {{NAME}} and friends (default: the record's, else the directory's)")
    i.add_argument("--package", action="append", default=[], help="package directory for the named bundles' package seeds and checks; repeatable")
    i.add_argument("--only", help="comma-separated sources or destinations to install")
    i.add_argument("--force", action="store_true", help="back up and replace what differs")
    i.add_argument("--dry-run", action="store_true")
    i.set_defaults(run=cmd_install)
    for cmd, run, text in (("check", cmd_check, "list managed files that differ"), ("sync", cmd_sync, "rewrite managed files")):
        c = sub.add_parser(cmd, help=text)
        c.add_argument("--target", default=".")
        if cmd == "sync":
            c.add_argument("--dry-run", action="store_true")
        c.set_defaults(run=run)
    s = sub.add_parser("status", help="report every repository under --root that has a record")
    s.add_argument("--root", required=True)
    s.set_defaults(run=cmd_status)
    ls = sub.add_parser("list", help="list a bundle's files, or the bundles")
    ls.add_argument("bundle", nargs="?")
    ls.set_defaults(run=cmd_list)
    return p


def main(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    try:
        return args.run(args)
    except UsageError as e:
        print(f"lint.py: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
