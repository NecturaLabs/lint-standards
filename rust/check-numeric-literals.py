#!/usr/bin/env python3
"""Flag numeric literals in rules code that have neither a name nor a comment.

Every meaningful number should be a named constant with its unit. This checks the crates listed in
SCOPES, where the rules live (a UI takes its sizes, times and colours from theme tokens, which
`check-ui-colors.py` and review guard). A literal passes when it is

- 0 or 1 (integer or float, any suffix), or part of a tuple index or a range bound written as a
  tuple/field access such as `.0`;
- in a `const` or `static` item (not a `const fn`), or in an attribute;
- on a line that carries a comment (the comment says what the number is);
- after the first line that starts with `#[cfg(test)]`, where the unit tests go, or anywhere in a
  file that carries the inner attribute `#![cfg(test)]` (a file of test support or tests).

Strings, raw strings, characters, lifetimes and comments are skipped by a small scanner, not a
regular expression, so digits inside a message or a query never count. Standard library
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
SCOPES = (f"crates/{SLUG}-core/src/",)  # the crates whose numbers must be named
ALLOWED = {"0", "1", "0.0", "1.0"}
SUFFIX = re.compile(r"_?(?:u8|u16|u32|u64|u128|usize|i8|i16|i32|i64|i128|isize|f32|f64)$")
NUMBER = re.compile(r"\d[\w]*(?:\.\d[\w]*)?(?:[eE][+-]?\d+)?")


RAW_STRING_OPEN = re.compile(r'r(#*)"')
CHARACTER = re.compile(r"'(?:\\.[^']*|[^\\'])'")
IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
# A `const` or `static` item, `NAME: Type = ...`; never a `const fn` or `const { .. }` block.
CONST_ITEM = re.compile(r"(pub(\([^)]*\))? )?(const|static) (mut )?[A-Z_][A-Z0-9_]*\s*:")
# A const generic parameter on a line of its own (`const N: usize,`) looks like an item but ends the
# line with a comma or closes the parameter list.
GENERIC_PARAMETER_END = (",", ">", ">(", ">()")
TEST_ATTRIBUTE = "#[cfg(test)]"


class _Scanner:
    """Walks Rust source once and collects the numeric literals outside strings and comments."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text
        self.size = len(text)
        self.pos = 0
        self.line = 1
        self.found: list[tuple[int, str]] = []
        self.commented: set[int] = set()
        # The line of the first `#[cfg(test)]` that opens a line of code, not one in a string or
        # comment; the unit tests start there.
        self.test_line: int | None = None

    def run(self) -> list[tuple[int, str, bool]]:
        """Return every literal as (line, value, line has a comment)."""
        while self.pos < self.size:
            self._step()
        return [(line, value, line in self.commented) for line, value in self.found]

    def _step(self) -> None:
        text, pos = self.text, self.pos
        char = text[pos]
        if char == "\n":
            self.line += 1
            self.pos += 1
        elif text.startswith("//", pos):
            self._line_comment()
        elif text.startswith("/*", pos):
            self._block_comment()
        elif char == "r" and self._starts_raw_string():
            self._raw_string()
        elif char == '"':
            self._string()
        elif char == "'":
            # A character literal ('a', '\n', '\u{1f}') or a lifetime ('a, 'static).
            match = CHARACTER.match(text, pos)
            self.pos = match.end() if match else pos + 1
        elif char == "#" and self._opens_tests():
            self.test_line = self.line
            self.pos += len(TEST_ATTRIBUTE)
        elif char.isdigit() and not self._continues_name():
            self._number()
        elif char.isalpha() or char == "_":
            match = IDENTIFIER.match(text, pos)
            self.pos = match.end() if match else pos + 1
        else:
            self.pos += 1

    def _opens_tests(self) -> bool:
        """Report whether `pos` holds the first `#[cfg(test)]` and only blanks precede it."""
        if self.test_line is not None or not self.text.startswith(TEST_ATTRIBUTE, self.pos):
            return False
        line_start = self.text.rfind("\n", 0, self.pos) + 1
        return not self.text[line_start : self.pos].strip()

    def _line_comment(self) -> None:
        self.commented.add(self.line)
        end = self.text.find("\n", self.pos)
        self.pos = self.size if end < 0 else end

    def _block_comment(self) -> None:
        text, depth = self.text, 0
        while self.pos < self.size:
            if text.startswith("/*", self.pos):
                depth += 1
                self.pos += 2
            elif text.startswith("*/", self.pos):
                depth -= 1
                self.pos += 2
                if depth == 0:
                    return
            else:
                if text[self.pos] == "\n":
                    self.line += 1
                self.commented.add(self.line)
                self.pos += 1

    def _starts_raw_string(self) -> bool:
        before = self.text[self.pos - 1] if self.pos else ""
        return RAW_STRING_OPEN.match(self.text, self.pos) is not None and not (
            before.isalnum() or before == "_"
        )

    def _raw_string(self) -> None:
        match = RAW_STRING_OPEN.match(self.text, self.pos)
        if match is None:
            self.pos += 1
            return
        hashes = len(match.group(1))
        end = self.text.find('"' + "#" * hashes, self.pos + 2 + hashes)
        end = self.size if end < 0 else end + 1 + hashes
        self.line += self.text.count("\n", self.pos, end)
        self.pos = end

    def _string(self) -> None:
        text = self.text
        self.pos += 1
        while self.pos < self.size and text[self.pos] != '"':
            if text[self.pos] == "\\":
                self.pos += 1
            if self.pos < self.size and text[self.pos] == "\n":
                self.line += 1
            self.pos += 1
        self.pos += 1

    def _continues_name(self) -> bool:
        """Report whether the digit at `pos` belongs to a name or a field access, not a literal."""
        if not self.pos:
            return False
        before = self.text[self.pos - 1]
        after_field_dot = before == "." and self.text[max(self.pos - 2, 0) : self.pos - 1] != "."
        return before.isalnum() or before == "_" or after_field_dot

    def _number(self) -> None:
        match = NUMBER.match(self.text, self.pos)
        if match is None:
            self.pos += 1
            return
        self.found.append((self.line, match.group()))
        self.pos = match.end()


def _exempt_lines(lines: list[str]) -> set[int]:
    """Return the numbers of the lines inside a `const` or `static` item or an attribute."""
    exempt: set[int] = set()
    in_item = in_attribute = False
    for number, raw in enumerate(lines, 1):
        stripped = raw.strip()
        if CONST_ITEM.match(stripped) and not stripped.endswith(GENERIC_PARAMETER_END):
            in_item = True
        if stripped.startswith(("#[", "#![")):
            in_attribute = True
        if in_item or in_attribute:
            exempt.add(number)
        if in_item and stripped.endswith(";"):
            in_item = False
        if in_attribute and stripped.endswith("]"):
            in_attribute = False
    return exempt


def unnamed(text: str) -> list[tuple[int, str]]:
    """Return the literals of `text` outside tests that need a name or a comment."""
    head = [line.strip() for line in text.split("\n")]
    head = [line for line in head if line and not line.startswith("//")]
    if head and head[0] == "#![cfg(test)]":
        return []
    scanner = _Scanner(text)
    literals = scanner.run()
    tests_from = scanner.test_line
    exempt = _exempt_lines(text.split("\n"))
    found: list[tuple[int, str]] = []
    for line, value, has_comment in literals:
        if tests_from is not None and line >= tests_from:
            break
        plain = SUFFIX.sub("", value.replace("_", ""))
        if has_comment or line in exempt or plain in ALLOWED:
            continue
        found.append((line, value))
    return found


def check() -> int:
    """Print each unnamed literal of the in-scope sources and return 1 when there are any."""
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
    bad = 0
    for name in sorted(set(files)):
        if not name.endswith(".rs") or not name.startswith(SCOPES) or not (ROOT / name).is_file():
            continue
        text = (ROOT / name).read_text(encoding="utf-8")
        for line, value in unnamed(text):
            print(
                f"{name}:{line}: {value}: "
                "name this number as a const (with its unit), or comment it"
            )
            bad += 1
    return int(bool(bad))


# Rust source and the literals `unnamed` must report for it.
SELFTEST_CASES: list[tuple[str, list[str]]] = [
    ("let a = 0; let b = 1u8; let c = 1.0; let d = 0.0f32;", []),
    ("let a = x.take(2000);", ["2000"]),
    ("//! docs\n#![cfg(test)]\nlet a = x.take(2000);", []),
    ("let a = 2 + 3;", ["2", "3"]),
    ("let a = x.take(2000); // lines kept", []),
    ("const LIMIT: usize = 2000;", []),
    ("pub(crate) static T: [u8; 2] = [\n 3,\n 4,\n];\nlet x = 5;", ["5"]),
    ('#[expect(clippy::x, reason = "see 42")]\nfn f() {}', []),
    ('let m = "status 404 on 12 lines"; let r = r#"first: 50"#;', []),
    ('let m = "multi \\\n line 77";\nlet x = 9;', ["9"]),
    ('let q = r"\n 500 \n"; let y = 8;', ["8"]),
    ("let c = 'a'; let d = '\\n'; let e: &'static str = \"\"; let z = 6;", ["6"]),
    ("let t = pair.0 + pair.1; let r = &x[0..1];", []),
    ("let r = &x[2..4];", ["2", "4"]),
    ("let big = 0x7f_u8; let f = 1e3;", ["0x7f_u8", "1e3"]),
    ("/* 100 */ let a = 7;\nlet b = 8; /* 9\n 10 */", []),
    ("/* 100 */\nlet a = 7;", ["7"]),
    ("let ok = 1;\n#[cfg(test)]\nmod tests { fn t() { assert_eq!(f(), 42); } }", []),
    ("let v = x7 + y_8;", []),
    ("let \u00e9t\u00e9 = 3;", ["3"]),
    (
        "pub const fn damage(level: u32) -> u32 {\n    let base = level * 37 + 12\n    base\n}",
        ["37", "12"],
    ),
    ("const fn f() -> u32 { 7 }", ["7"]),
    ("pub static mut COUNT: u32 = 40;", []),
    ('let s = "#[cfg(test)]"; let n = 5;', ["5"]),
    ("let n = 5; // see #[cfg(test)] below\nlet m = 6;", ["6"]),
    ('let s = r#"\n#[cfg(test)]\n"#;\nlet n = 5;', ["5"]),
    ("/*\n#[cfg(test)]\n*/\nlet n = 5;", ["5"]),
    ('let s = "\n#[cfg(test)]\n";\nlet n = 5;', ["5"]),
    ("fn f<\n    const N: usize,\n>() {\n    let n = 9;\n}", ["9"]),
    ("pub(in crate::rules) const FOO: u32 = 40;", []),
    ("let a = 3;\n    #[cfg(test)]\nmod tests { fn t() { let b = 4; } }", ["3"]),
]


def selftest() -> int:
    """Run `unnamed` over the SELFTEST_CASES.

    Raises:
        AssertionError: a case gives other literals than wanted (an `assert` would vanish under -O).
    """
    for source, wanted in SELFTEST_CASES:
        got = [value for _, value in unnamed(source)]
        if got != wanted:
            message = f"{source!r}: wanted {wanted}, got {got}"
            raise AssertionError(message)
    print("numeric literal check self-test passed")
    return 0


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else check())
