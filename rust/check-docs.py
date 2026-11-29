#!/usr/bin/env python3
"""Checks that the maintained documentation still matches the repository.

Usage: tools/check-docs.py

Prints one `file:line: problem` per finding and exits 1 when there is any:

  - a file under docs/ that docs/README.md does not list, or an ADR that docs/adr/README.md does not
  - a path in backticks, or a relative link, in a maintained document, that names nothing in the
    repository
  - a source module under crates/*/src that the section of docs/architecture.md for its crate does
    not mention
  - a skill that differs between .claude/skills and its mirror .agents/skills
  - a file under tools/ that tools/README.md does not mention
  - a list item, table row or heading in docs/backlog.md, when there is one (the backlog is GitHub
    Issues; that file only points there)

The maintained documents are every Markdown file and the .codex agent files, except EXCLUDED below:
records, research, the changelog and the skill mirror. The check reads the files git knows about
(tracked, or untracked and not ignored), so a new document counts before it is committed. Standard
library only. Part of tools/check.sh.
"""

from __future__ import annotations

import posixpath
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

ROOT = Path(__file__).resolve().parent.parent

# Not kept true with the code, or checked another way: the changelog and the ADRs are history, the
# specs are dated research and handoffs, and .agents/skills is compared byte for byte with
# .claude/skills. Add any skill written for every repository (its paths are examples, not ours).
EXCLUDED = (
    "CHANGELOG.md",
    "docs/adr/",
    "docs/specs/",
    ".agents/skills/",
)

# A backticked token that starts with one of these is a path from the repository root.
ROOT_PREFIXES = (
    "crates/",
    "docs/",
    "tools/",
    "vendor/",
    "assets/",
    ".github/",
    ".claude/",
    ".agents/",
    ".codex/",
)
# Any other token with a slash is checked only when it names a file of these kinds: directory names
# such as `logs/` or `target/` are too often something that exists only at run time.
SOURCE_EXTENSIONS = (".rs", ".md", ".toml", ".yml", ".sh", ".py", ".ps1", ".svg")
BARE_NAME = re.compile(r"^[A-Za-z0-9_.-]+\.(rs|md|sh|py|yml|toml|ps1)$")

# Named in the documents but not in this repository: a file written at install time, made by a
# fixture, or kept in another repository. Add each such name with the reason in a comment.
EXTERNAL_NAMES: set[str] = set()

# Files the other checks read; without them the checks cannot run.
REQUIRED = ("docs/README.md", "docs/adr/README.md", "docs/architecture.md", "tools/README.md")

# A directory whose files are listed in a document of their own.
DELEGATED_DOCS = {"docs/adr": "docs/adr/README.md"}

NOT_A_MODULE = {"mod.rs", "lib.rs", "main.rs", "tests.rs"}

TOKEN = re.compile(r"`([^`\s]+)`")
LINK = re.compile(r"\]\(([^)\s]+)\)")
BRACES = re.compile(r"^(.*)\{([^{}]*)\}(.*)$")
LINE_SUFFIX = re.compile(r":\d+(?::\d+)?$")


def project_files() -> list[str]:
    """Return the files git knows about, tracked or untracked and not ignored."""
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    files = [f for f in out.splitlines() if f and "__pycache__/" not in f and (ROOT / f).exists()]
    return sorted(files)


def read(path: str) -> str:
    """Return the text of a file given relative to the repository root."""
    return (ROOT / path).read_text(encoding="utf-8")


def prose_lines(path: str) -> Iterator[tuple[int, str]]:
    """(line number, text) of the lines outside fenced code blocks."""
    fenced = False
    for number, line in enumerate(read(path).splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            yield number, line


def expand(token: str) -> list[str]:
    """`a/{b,c}.rs` as `a/b.rs` and `a/c.rs`; any other token as itself."""
    m = BRACES.match(token)
    if not m:
        return [token]
    return [m[1] + part + m[3] for part in m[2].split(",")]


def names(text: str, name: str) -> bool:
    """Whether `name` appears in `text` as a whole name, not inside a longer one."""
    return re.search(r"(?<![\w./-])" + re.escape(name) + r"(?![\w-])", text) is not None


@dataclass
class Project:
    """The files git knows about, with the sets the checks look names up in."""

    files: list[str]
    file_set: set[str] = field(init=False)
    dirs: set[str] = field(init=False)
    basenames: set[str] = field(init=False)
    problems: list[str] = field(default_factory=list[str])

    def __post_init__(self) -> None:
        """Derive the lookup sets from the file list."""
        self.file_set = set(self.files)
        self.dirs = set()
        for f in self.files:
            d = posixpath.dirname(f)
            while d:
                self.dirs.add(d)
                d = posixpath.dirname(d)
        self.basenames = {posixpath.basename(f) for f in self.files}

    def problem(self, path: str, line: int, message: str) -> None:
        """Record one finding."""
        self.problems.append(f"{path}:{line}: {message}")

    def exists(self, path: str) -> bool:
        """Report whether the path is a file or a directory of the project."""
        return path in self.file_set or path in self.dirs


def check_docs_listed(project: Project) -> None:
    """List each document under docs/ that docs/README.md or docs/adr/README.md misses."""
    docs_map = read("docs/README.md")
    listed = {
        t
        for t in LINK.findall(docs_map) + TOKEN.findall(docs_map)
        if not t.startswith(("http", "#"))
    }
    for f in project.files:
        if not f.startswith("docs/") or f == "docs/README.md":
            continue
        rel = f[len("docs/") :]
        delegate = next((d for d in DELEGATED_DOCS if f.startswith(d + "/")), None)
        if delegate:
            index = DELEGATED_DOCS[delegate]
            if f != index and not names(read(index), posixpath.basename(f)):
                project.problem(index, 1, f"{f} is not listed")
        elif not (rel in listed or any(t.endswith("/") and rel.startswith(t) for t in listed)):
            project.problem("docs/README.md", 1, f"{f} is not listed")


def crate_path_tails(files: list[str]) -> set[str]:
    """How the documents shorten a path inside a crate: every tail of a path below crates/."""
    tails: set[str] = set()
    for f in files:
        if f.startswith("crates/"):
            parts = f.split("/")[1:]
            tails.update("/".join(parts[i:]) for i in range(len(parts)))
    return tails


def token_problem(project: Project, token: str, here: str, crate_paths: set[str]) -> str | None:
    """Say what is wrong with one backticked token, or return None when it is fine."""
    if (
        token in EXTERNAL_NAMES
        or token.startswith(("-", "~", "/", "http"))
        or any(c in token for c in "*{}<>$|()=:,;")
    ):
        return None
    path = posixpath.normpath(token)
    relative = posixpath.normpath(posixpath.join(here, token))
    if token.startswith(("./", "../")):
        found = project.exists(relative)
    elif token.startswith(ROOT_PREFIXES):
        found = project.exists(path)
    elif "/" not in token:
        unknown = BARE_NAME.match(token) and token not in project.basenames
        return "names no file" if unknown else None
    elif token.endswith(SOURCE_EXTENSIONS):
        found = path in crate_paths or project.exists(relative)
    else:
        found = True
    return None if found else "names nothing"


def check_documents(project: Project) -> None:
    """Paths and links in the maintained documents name something in the repository."""
    crate_paths = crate_path_tails(project.files)
    documents = [
        f
        for f in project.files
        if (f.endswith(".md") or (f.startswith(".codex/agents/") and f.endswith(".toml")))
        and not f.startswith(EXCLUDED)
    ]
    for doc in documents:
        here = posixpath.dirname(doc)
        for number, line in prose_lines(doc):
            for target in LINK.findall(line):
                if target.startswith(("http", "mailto:", "#")):
                    continue
                if not project.exists(
                    posixpath.normpath(posixpath.join(here, target.split("#")[0]))
                ):
                    project.problem(doc, number, f"link to {target} names nothing")
            for written in TOKEN.findall(line):
                for token in expand(LINE_SUFFIX.sub("", written)):
                    message = token_problem(project, token, here, crate_paths)
                    if message:
                        project.problem(doc, number, f"`{written}` {message}")


def check_architecture(project: Project) -> None:
    """Every source module is in the section of the architecture document for its crate."""
    architecture = read("docs/architecture.md")
    crate_text = {
        section.split("\n", 1)[0].strip(): section
        for section in re.split(r"(?m)^## ", architecture)
    }
    crate_tokens = {
        title: {t for w in TOKEN.findall(text) for t in expand(w)}
        for title, text in crate_text.items()
    }
    modules = [f for f in project.files if re.match(r"crates/[^/]+/src/.+\.rs$", f)]
    base_count: dict[tuple[str, str], int] = {}
    for f in modules:
        key = (f.split("/")[1], posixpath.basename(f))
        base_count[key] = base_count.get(key, 0) + 1
    for f in modules:
        crate = f.split("/")[1]
        rel = f.split("/src/", 1)[1]
        base = posixpath.basename(f)
        if base in NOT_A_MODULE:
            continue
        written = crate_tokens.get(crate, set())
        named = rel in written or (base_count[crate, base] == 1 and base in written)
        if not named:
            project.problem("docs/architecture.md", 1, f"{f} is not mentioned under `## {crate}`")


def check_skill_mirror(project: Project) -> None:
    """The two copies of the skills are identical."""
    claude = {f[len(".claude/skills/") :] for f in project.files if f.startswith(".claude/skills/")}
    agents = {f[len(".agents/skills/") :] for f in project.files if f.startswith(".agents/skills/")}
    for rel in sorted(claude - agents):
        project.problem(f".agents/skills/{rel}", 1, "missing from the mirror of .claude/skills")
    for rel in sorted(agents - claude):
        project.problem(f".claude/skills/{rel}", 1, "missing, but .agents/skills has it")
    for rel in sorted(claude & agents):
        if (ROOT / ".claude/skills" / rel).read_bytes() != (
            ROOT / ".agents/skills" / rel
        ).read_bytes():
            project.problem(f".agents/skills/{rel}", 1, f"differs from .claude/skills/{rel}")


def check_tools_listed(project: Project) -> None:
    """Every file under tools/ is in tools/README.md."""
    tools_readme = read("tools/README.md")
    for f in project.files:
        if not f.startswith("tools/") or f == "tools/README.md":
            continue
        rel = f[len("tools/") :]
        top = rel.split("/")[0]
        if not (
            names(tools_readme, rel)
            or names(tools_readme, posixpath.basename(f))
            or ("/" in rel and names(tools_readme, top + "/"))
        ):
            project.problem("tools/README.md", 1, f"{f} is not mentioned")


def check_backlog_pointer(project: Project) -> None:
    """GitHub Issues is the sole backlog: docs/backlog.md, when there is one, stays a pointer."""
    if "docs/backlog.md" not in project.file_set:
        return
    for n, text in enumerate(read("docs/backlog.md").splitlines(), 1):
        if re.match(r"\s*([-*+]|\d+\.|\|)\s", text) or text.startswith("## "):
            project.problem(
                "docs/backlog.md", n, "tasks belong in GitHub Issues, not in this pointer file"
            )


def main() -> int:
    """Run every check and print each finding."""
    project = Project(project_files())
    missing = [f for f in REQUIRED if f not in project.file_set]
    if missing:
        for f in missing:
            print(f"{f}:1: missing; the documentation checks read it")
        return 1
    check_docs_listed(project)
    check_documents(project)
    check_architecture(project)
    check_skill_mirror(project)
    check_tools_listed(project)
    check_backlog_pointer(project)
    for line in project.problems:
        print(line)
    if project.problems:
        print(f"\ncheck-docs: {len(project.problems)} problem(s)", file=sys.stderr)
        return 1
    print("check-docs: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
