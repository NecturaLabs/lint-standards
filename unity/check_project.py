#!/usr/bin/env python3
"""Project rules no stock tool enforces.

They are file headers, assembly boundaries, magic numbers, ignore-rule comments, LFS coverage and
file length. Exits 1 on any error.

Usage: check_project.py [repo_root]
"""

import json
import re
import subprocess
import sys
from pathlib import Path

# The placeholder sits on this one line, so a long project name cannot change how the rest formats.
NS = "{{NS}}"
CORE, PROTOCOL, SETTINGS = f"{NS}.Core", f"{NS}.Protocol", f"{NS}.Settings"
INPUT_SYSTEM, UNITY_UI = "Unity.InputSystem", "UnityEngine.UI"
ENGINE_FREE = {CORE, PROTOCOL, f"{NS}.Server", f"{NS}.Session", SETTINGS}
# Allowed references per assembly; the client never sees the server.
ALLOWED_REFERENCES: dict[str, set[str]] = {
    CORE: set(),
    PROTOCOL: {CORE},
    f"{NS}.Server": {CORE, PROTOCOL},
    f"{NS}.Session": {CORE, PROTOCOL},
    SETTINGS: {CORE},
    f"{NS}.Client": {CORE, PROTOCOL, INPUT_SYSTEM},
    # The interface is client-side presentation: it reads settings and the protocol, never the
    # server.
    f"{NS}.UI": {CORE, PROTOCOL, SETTINGS, INPUT_SYSTEM, UNITY_UI},
}
REQUIRED_RSP_FLAGS = ("-warnaserror+", "-nullable:enable")
MAX_FILE_LINES = 800  # quality standard C6
MAX_DOC_LINES = 700  # quality standard D4
CODE_ROOTS = ("Assets/Scripts", "Assets/Tests")

NUMBER = re.compile(
    r"(?<![\w.])(?:0[xX][0-9A-Fa-f_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)[fFdDmMuUlL]*\b"
)
ALLOWED_NUMBERS = {"0", "1"}
CONST_LINE = re.compile(r"\bconst\b")
ENUM_MEMBER = re.compile(r"^\s*\w+\s*=\s*-?[\w]+,?\s*$")


def strip_comments_and_strings(source: str) -> str:
    """Blank out comments, string literals and char literals, keeping the line count."""
    source = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), source, flags=re.DOTALL)
    source = re.sub(r"//[^\n]*", "", source)
    source = re.sub(r'\$?@?"(?:[^"\\\n]|\\.)*"', '""', source)
    return re.sub(r"'(?:[^'\\\n]|\\.)'", "''", source)


def check_headers(root: Path, errors: list[str]) -> None:
    """Report each C# file that does not open with a header comment."""
    for base in CODE_ROOTS:
        errors.extend(
            f"{path.relative_to(root)}:1: missing header comment saying what the file owns (C4)"
            for path in sorted((root / base).rglob("*.cs"))
            if not path.read_text(encoding="utf-8").startswith("// ")
        )


def check_magic_numbers(root: Path, errors: list[str]) -> None:
    """Report each numeric literal other than 0 and 1 that is not a constant or an enum member."""
    for path in sorted((root / "Assets/Scripts").rglob("*.cs")):
        lines = strip_comments_and_strings(path.read_text(encoding="utf-8")).splitlines()
        for number, line in enumerate(lines, 1):
            if CONST_LINE.search(line) or ENUM_MEMBER.match(line):
                continue
            for match in NUMBER.finditer(line):
                literal = re.sub(r"[fFdDmMuUlL_]", "", match.group())
                if literal not in ALLOWED_NUMBERS:
                    errors.append(
                        f"{path.relative_to(root)}:{number}: magic number {match.group()}; "
                        "name it as a constant with its unit (C3)"
                    )


def check_assemblies(root: Path, errors: list[str]) -> None:
    """Check each assembly definition against the engine-free list, reference map and flags."""
    for path in sorted((root / "Assets").rglob("*.asmdef")):
        rel = path.relative_to(root)
        asm = json.loads(path.read_text(encoding="utf-8"))
        name = asm["name"]
        if asm.get("autoReferenced", True):
            errors.append(
                f"{rel}: autoReferenced must be false so no assembly depends on {name} by accident"
            )
        if name in ENGINE_FREE and not asm.get("noEngineReferences", False):
            errors.append(
                f"{rel}: {name} must set noEngineReferences: it runs on dedicated servers"
            )
        allowed = ALLOWED_REFERENCES.get(name)
        if allowed is not None:
            errors.extend(
                f"{rel}: {name} may not reference {reference}; allowed: {sorted(allowed) or 'none'}"
                for reference in set(asm.get("references", [])) - allowed
            )
        rsp = path.parent / "csc.rsp"
        flags = rsp.read_text(encoding="utf-8").split() if rsp.exists() else []
        errors.extend(
            f"{rel}: {path.parent.relative_to(root)}/csc.rsp lacks {flag} (C1, C2)"
            for flag in REQUIRED_RSP_FLAGS
            if flag not in flags
        )


def check_gitignore(root: Path, errors: list[str]) -> None:
    """Report each .gitignore rule that has no comment naming its tool and reason."""
    path = root / ".gitignore"
    commented = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            commented = False
        elif stripped.startswith("#"):
            commented = True
        elif not commented:
            errors.append(
                f".gitignore:{number}: rule '{stripped}' "
                "has no comment naming its tool and reason (G3)"
            )


def check_lfs(root: Path, errors: list[str]) -> None:
    """Report each binary file that is committed outside Git LFS."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
        ).stdout

    for line in git("ls-files", "--eol").splitlines():
        info, _, name = line.partition("\t")
        if info.split()[0] == "i/-text":
            errors.append(
                f"{name}: binary file committed outside Git LFS; "
                "add its type to .gitattributes (AS1)"
            )


def check_lengths(root: Path, warnings: list[str]) -> None:
    """Warn about C# files and documents that grew past their line limit."""
    for base in CODE_ROOTS:
        for path in sorted((root / base).rglob("*.cs")):
            count = len(path.read_text(encoding="utf-8").splitlines())
            if count > MAX_FILE_LINES:
                warnings.append(
                    f"{path.relative_to(root)}: {count} lines; "
                    "review its responsibility before it grows (C6)"
                )
    for path in sorted((root / "docs").rglob("*.md")):
        count = len(path.read_text(encoding="utf-8").splitlines())
        if count > MAX_DOC_LINES:
            warnings.append(f"{path.relative_to(root)}: {count} lines; review a split (D4)")


def run(root: Path) -> tuple[list[str], list[str]]:
    """Run every check under `root` and return its errors and warnings."""
    errors: list[str] = []
    warnings: list[str] = []
    check_headers(root, errors)
    check_magic_numbers(root, errors)
    check_assemblies(root, errors)
    check_gitignore(root, errors)
    check_lfs(root, errors)
    check_lengths(root, warnings)
    return errors, warnings


def main() -> int:
    """Run the checks on the repository given as the first argument, else the one above."""
    root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
    errors, warnings = run(root)
    for warning in warnings:
        print(f"warning: {warning}")
    for error in errors:
        print(f"error: {error}")
    print(f"check_project: {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
