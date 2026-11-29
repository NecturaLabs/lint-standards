#!/usr/bin/env python3
"""Build the compile database's header graph for tools/lint.sh and key each source by content."""

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any


def dependencies(entry: dict[str, str]) -> tuple[str, list[str]]:
    """Return the source and its headers for one compile database entry, from `-MM`.

    Raises:
        RuntimeError: the compiler fails; its error output is the message.
    """
    command = shlex.split(entry["command"])
    args: list[str] = []
    skip = False
    for arg in command:
        if skip:
            skip = False
            continue
        if arg in {"-o", "-MF", "-MT", "-MQ"}:
            skip = True
        elif arg not in {"-MD", "-MMD"}:
            args.append(arg)
    # The final -MF overrides any nested response file's output path, so the dependencies come back
    # on stdout.
    result = subprocess.run(
        [*args, "-MM", "-MF", "-"],
        cwd=entry["directory"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    # Project paths contain no spaces; a continuation joins each makefile rule before its target is
    # removed.
    rule = result.stdout.replace("\\\n", "").split(":", 1)[1]
    return entry["file"], rule.split()


def expand(text: str, cache: dict[str, str]) -> str:
    """Return a command with each response file replaced by a digest of its content.

    Nested response files are included: database rebuilds renumber the files, so their names say
    nothing.
    """

    def by_content(match: re.Match[str]) -> str:
        path = match.group(1)
        if path not in cache:
            cache[path] = hashlib.sha256(
                expand(Path(path).read_text(encoding="utf-8"), cache).encode()
            ).hexdigest()
        return cache[path]

    return re.sub(r'@"([^"]+)"', by_content, text)


def _recorded(out: Path, commands_out: Path) -> tuple[dict[str, list[str]], dict[str, str], float]:
    """Return the headers and commands of the last build and when it was written, else empty."""
    if out.exists() and commands_out.exists():
        try:
            return (
                json.loads(out.read_text(encoding="utf-8")),
                json.loads(commands_out.read_text(encoding="utf-8")),
                out.stat().st_mtime,
            )
        except ValueError:
            pass
    return {}, {}, 0.0


def _write(path: Path, data: dict[str, Any], started: float) -> None:
    """Replace `path` with `data` as JSON, stamped with the build's start.

    A file edited while the graph was built then counts as changed next time.
    """
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)
    os.utime(path, (started, started))


def build(database: Path) -> None:
    """Rebuild `dependencies.json` next to the database, rescanning only changed sources."""
    started = time.time()
    entries = json.loads(database.read_text(encoding="utf-8"))
    first_source = Path(entries[0]["file"])
    root = Path(*first_source.parts[: first_source.parts.index("Source")])
    out = database.parent / "dependencies.json"
    commands_out = database.parent / "dependencies-commands.json"
    # A source keeps its recorded headers while neither it nor any of them changed since the graph
    # was written and its command (include paths, defines) is the same, so a database rebuilt for
    # one header rescans only that header's users.
    previous, previous_commands, since = _recorded(out, commands_out)
    cache: dict[str, str] = {}
    commands = {
        Path(entry["file"]).relative_to(root).as_posix(): hashlib.sha256(
            expand(entry["command"], cache).encode()
        ).hexdigest()
        for entry in entries
    }

    def unchanged(source: str) -> bool:
        files = [source, *previous.get(source, [])]
        return (
            source in previous
            and previous_commands.get(source) == commands[source]
            and all(
                (root / path).is_file() and (root / path).stat().st_mtime <= since for path in files
            )
        )

    relative: dict[str, list[str]] = {}
    stale: list[dict[str, str]] = []
    for entry in entries:
        source = Path(entry["file"]).relative_to(root).as_posix()
        if unchanged(source):
            relative[source] = previous[source]
        else:
            stale.append(entry)
    with ThreadPoolExecutor(int(sys.argv[3])) as pool:
        built = list(pool.map(dependencies, stale))
    for built_source, deps in built:
        source = Path(built_source).relative_to(root).as_posix()
        relative[source] = sorted(
            {
                Path(dep).relative_to(root).as_posix()
                for dep in deps
                if Path(dep).is_relative_to(root) and Path(dep).suffix in {".h", ".hpp", ".inl"}
            }
        )
    _write(commands_out, commands, started)
    _write(out, relative, started)
    print(f"lint: header graph rebuilt {len(stale)} of {len(entries)} sources")


def outdated(database: Path) -> bool:
    """Report whether the graph is missing or older than the database or any project source."""
    graph = database.parent / "dependencies.json"
    if not graph.exists() or database.stat().st_mtime > graph.stat().st_mtime:
        return True
    first_source = Path(json.loads(database.read_text(encoding="utf-8"))[0]["file"])
    root = Path(*first_source.parts[: first_source.parts.index("Source")])
    newest = max(
        (
            path.stat().st_mtime
            for path in root.joinpath("Source").rglob("*")
            if path.suffix in {".cpp", ".h", ".hpp", ".inl"}
        ),
        default=0,
    )
    return newest > graph.stat().st_mtime


def select(database: Path, changed: list[str]) -> list[str]:
    """Return the changed `.cpp` files and every source that includes a changed file."""
    graph = json.loads((database.parent / "dependencies.json").read_text(encoding="utf-8"))
    changed_set = set(changed)
    direct = {path for path in changed_set if path.endswith(".cpp")}
    dependents = {source for source, deps in graph.items() if not changed_set.isdisjoint(deps)}
    return sorted(direct | dependents)


def keys(database: Path, graph_file: Path, root: Path, shared: list[str]) -> None:
    """Print one content key per source: `<key> <source>`.

    A key covers the source's command and response files, its source and project headers, and the
    shared files (tool version, config, engine version, plugin headers). An unchanged key gives
    unchanged lint results.
    """
    graph = json.loads(graph_file.read_text(encoding="utf-8"))
    digests: dict[str | Path, str] = {}
    responses: dict[str, str] = {}

    def digest(path: str | Path) -> str:
        if path not in digests:
            digests[path] = (
                hashlib.sha256(Path(path).read_bytes()).hexdigest()
                if Path(path).is_file()
                else "missing"
            )
        return digests[path]

    common = hashlib.sha256(
        "".join(f"{path}\0{digest(path)}\0" for path in shared).encode()
    ).hexdigest()
    for entry in json.loads(database.read_text(encoding="utf-8")):
        source = Path(entry["file"]).relative_to(root).as_posix()
        if source not in graph:
            continue
        parts = [common, expand(entry["command"], responses), source, digest(root / source)]
        parts += [f"{header}\0{digest(root / header)}" for header in graph[source]]
        print(hashlib.sha256("\0".join(parts).encode()).hexdigest(), source)


def main() -> None:
    """Run the sub-command named by the first argument.

    Raises:
        SystemExit: with the usage text for an unknown command, or with the exit code of `outdated`.
    """
    command = sys.argv[1]
    database = Path(sys.argv[2]).resolve()
    if command == "build":
        build(database)
    elif command == "keys":
        keys(database, Path(sys.argv[3]), Path(sys.argv[4]).resolve(), sys.argv[5:])
    elif command == "outdated":
        raise SystemExit(0 if outdated(database) else 1)
    elif command == "select":
        root = Path(sys.argv[3]).resolve()
        for source in select(database, sys.argv[4:]):
            print(
                Path(source).relative_to(root).as_posix() if Path(source).is_absolute() else source
            )
    else:
        raise SystemExit(
            "usage: lint_sources.py build <compile_commands.json> <jobs> "
            "| outdated <compile_commands.json> "
            "| select <compile_commands.json> <root> [changed ...] "
            "| keys <compile_commands.json> <dependencies.json> <root> [shared file ...]"
        )


if __name__ == "__main__":
    main()
