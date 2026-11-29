#!/usr/bin/env python3
"""Guard the theme boundary: runtime UI colours are defined only in the theme file.

Set the three constants below for the project: SCOPES (the UI sources to scan), THEME (the one file
that may build colours) and CONSTRUCTOR (the UI toolkit's colour constructors; egui's `Color32` is
the example). Test modules, test functions and files under `tests/` are skipped. Standard library
only; `--selftest` tests the scanner.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The placeholder sits on this one line, so a long project name cannot change how the rest formats.
SLUG = "{{SLUG}}"
SCOPES = (f"crates/{SLUG}-app/src/",)  # the UI sources to scan
THEME = f"crates/{SLUG}-app/src/theme.rs"  # the only file that defines colours
CONSTRUCTOR = re.compile(r"\bColor32\s*::\s*from_(?:rgb\w*|gray|hex)\s*\(")
TEST_ITEM = re.compile(
    r"#\s*\[\s*cfg\s*\(\s*test\s*\)\s*\]"
    r"(?:\s*#\[[^]]*\])*\s*(?:pub(?:\([^)]*\))?\s+)?"
    r"(?:async\s+)?(?:mod|fn)\s+\w+\b"
)
RAW_STRING = re.compile(r'r(#{0,255})"')
CHAR_LITERAL = re.compile(r"'(?:\\(?:u\{[0-9a-fA-F_]+\}|x[0-9a-fA-F]{2}|.)|[^\\'\n])'")


def _after_block_comment(source: str, start: int) -> int:
    """Return the offset after the (nested) block comment that opens at `start`."""
    depth = 1
    i = start + 2
    while i < len(source) and depth:
        if source.startswith("/*", i):
            depth += 1
            i += 2
        elif source.startswith("*/", i):
            depth -= 1
            i += 2
        else:
            i += 1
    return i


def _after_string(source: str, start: int) -> int:
    """Return the offset after the string literal that opens at `start`."""
    i = start + 1
    while i < len(source):
        if source[i] == "\\":
            i += 2
        elif source[i] == '"':
            return i + 1
        else:
            i += 1
    return i


def code_only(source: str) -> str:
    """Blank Rust comments and literals, preserving offsets and line numbers."""
    spans: list[tuple[int, int]] = []
    i = 0
    while i < len(source):
        start = i
        if source.startswith("//", i):
            end = source.find("\n", i)
            i = len(source) if end < 0 else end
        elif source.startswith("/*", i):
            i = _after_block_comment(source, i)
        elif raw := RAW_STRING.match(source, i):
            delimiter = '"' + raw[1]
            end = source.find(delimiter, raw.end())
            i = len(source) if end < 0 else end + len(delimiter)
        elif source[i] == '"':
            i = _after_string(source, i)
        elif char := CHAR_LITERAL.match(source, i):
            i = char.end()
        else:
            i += 1
            continue
        spans.append((start, i))
    chars = list(source)
    for start, end in spans:
        chars[start:end] = ["\n" if c == "\n" else " " for c in source[start:end]]
    return "".join(chars)


def runtime_code(source: str) -> str:
    """Exclude each test-only function/module body, never the remainder of its file."""
    code = code_only(source)
    chars = list(code)
    for item in TEST_ITEM.finditer(code):
        start = item.end()
        nesting = 0
        while start < len(code):
            c = code[start]
            if c in "([":
                nesting += 1
            elif c in ")]":
                nesting -= 1
            elif c in "{;" and nesting == 0:
                break
            start += 1
        if start == len(code) or code[start] == ";":
            continue
        depth = 1
        end = start + 1
        while end < len(code) and depth:
            depth += (code[end] == "{") - (code[end] == "}")
            end += 1
        chars[item.start() : end] = ["\n" if c == "\n" else " " for c in code[item.start() : end]]
    return "".join(chars)


def violations(name: str, source: str) -> list[tuple[int, str]]:
    """Return (line, constructor) for each colour constructor outside the theme and tests."""
    if name == THEME or not name.startswith(SCOPES) or not name.endswith(".rs"):
        return []
    if "/tests/" in name or name.endswith("/tests.rs"):
        return []
    runtime = runtime_code(source)
    return [
        (source.count("\n", 0, m.start()) + 1, m.group()[:-1].strip())
        for m in CONSTRUCTOR.finditer(runtime)
    ]


def check() -> int:
    """Print each runtime colour constructor outside the theme file and return 1 if any."""
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", *SCOPES],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
    ).stdout
    names = set(out.decode("utf-8").split("\0"))
    failed = False
    for name in sorted(names):
        path = ROOT / name
        if not name.endswith(".rs") or not path.is_file():
            continue
        for lineno, constructor in violations(name, path.read_text(encoding="utf-8")):
            print(f"{name}:{lineno}: {constructor} belongs in the theme file or a test")
            failed = True
    return int(failed)


TEST_MODULE_THEN_COLOUR = (
    "#[cfg(test)]\nmod tests { fn helper() { Color32::from_gray(4); } }\nColor32::from_rgb(1,2,3)"
)
SELFTEST_P = SCOPES[0] + "views/synthetic.rs"
# (file name, source, the violations `violations` must report).
SELFTEST_CASES: list[tuple[str, str, list[tuple[int, str]]]] = [
    (SELFTEST_P, "Color32::from_rgb(1, 2, 3)", [(1, "Color32::from_rgb")]),
    (SELFTEST_P, '\nColor32::from_hex("#fff")', [(2, "Color32::from_hex")]),
    (SELFTEST_P, "#[cfg(test)]\nmod tests { fn check() { Color32::from_gray(4); } }", []),
    (SCOPES[0] + "widgets/tests.rs", "Color32::from_rgb(1,2,3)", []),
    ("crates/other/src/main.rs", "Color32::from_rgb(1,2,3)", []),
    (THEME, "Color32::from_rgb(1,2,3)", []),
    (
        SELFTEST_P,
        "#[cfg(test)]\nfn helper() {}\nColor32::from_rgb(1,2,3)",
        [(3, "Color32::from_rgb")],
    ),
    (
        SELFTEST_P,
        TEST_MODULE_THEN_COLOUR,
        [(3, "Color32::from_rgb")],
    ),
    (SELFTEST_P, '/* outer /* nested */ Color32::from_gray(4) */\n"Color32::from_gray(4)"', []),
    (
        SELFTEST_P,
        'r##"#[cfg(test)] mod tests { }"##;\nColor32::from_gray(4)',
        [(2, "Color32::from_gray")],
    ),
    (
        SELFTEST_P,
        "#[cfg(test)] fn check() { let brace = '}'; }\nColor32::from_gray(4)",
        [(2, "Color32::from_gray")],
    ),
]


def selftest() -> int:
    """Run `violations` over the SELFTEST_CASES.

    Raises:
        AssertionError: a case gives other violations than wanted (`assert` vanishes under -O).
    """
    for name, source, wanted in SELFTEST_CASES:
        got = violations(name, source)
        if got != wanted:
            message = f"{name} {source!r}: wanted {wanted}, got {got}"
            raise AssertionError(message)
    print("UI colour guard self-test passed")
    return 0


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else check())
