# lint/python

Strict Python: `ruff check` with every rule selected, preview rules included (`select = ["ALL"]`,
`preview = true`), `ruff format` (width 100, LF, double quotes), and pyright in strict mode, with the
checks strict leaves off that fit, as the type checker. Targets Python 3.11 and newer. Audited against the
vendors' documents on 2026-11-17, with ruff 0.17.3 (the sources and what each setting does are below).

Install with `lint.py install python --target <project>` (it adds `common` too). `MANIFEST` lists each
file, where it goes and whether it is **managed** (lint-standards owns it; `lint.py sync` rewrites it,
`lint.py check` fails when it differs) or a **seed** (installed once, then yours).

## Files

| File | Installed as | Kind | Does |
|---|---|---|---|
| `ruff.toml` | `.lint/ruff.toml` | managed | the rule set, formatter settings, test relaxations; each ignore has its reason beside it |
| `pyrightconfig.json` | `.lint/pyrightconfig.json` | managed | pyright `strict`, Python 3.11, `# type: ignore` off (use `# pyright: ignore[rule]`), and six checks that strict leaves off |
| `check.d/python.sh` | `.lint/check.d/python.sh` | managed | what `.lint/check.sh` runs: `ruff check`, `ruff format --check`, `pyright`, over the tracked `*.py` files |
| `project-ruff.toml` | `ruff.toml` | seed | `extend = ".lint/ruff.toml"`, plus the project's own excludes, first-party modules and `[lint.extend-per-file-ignores]` |
| `project-pyrightconfig.json` | `pyrightconfig.json` | seed | `extends` the managed file; the project's include and exclude |

A project adds a per-file ignore under `[lint.extend-per-file-ignores]`, never `[lint.per-file-ignores]`: a child
`ruff.toml` that sets `per-file-ignores` replaces the base's table, and with it the test relaxations below
([ruff settings](https://docs.astral.sh/ruff/settings/#lint_extend-per-file-ignores), read 2026-11-17; measured with
ruff 0.17.3: the two shipped test files reported 58 findings until the seed said `extend-`).

A project never edits the managed files: ruff's `extend` and pyright's `extends` layer the project's
file over them, so a project can raise `target-version`, add ignores for one path, or turn a rule
back on, and `lint.py sync` still keeps the base current.

## Running it

The runner finds a tool on `PATH`, else in the variable `LINT_<TOOL>`. On the development PC ruff is
only in a virtual environment:

```
export LINT_RUFF=/opt/tools/ruff-venv/bin/ruff
.lint/check.sh
```

Never download a tool from a check; a missing one is `NOT RUN` (exit 3, or a failure under `CI=true`).
Pin ruff in CI to an exact version (the rule set grows with each release and new rules fail the
build): `pip install --require-hashes -r requirements-lint.txt` with `ruff==<version>` and its wheel
hash, or the `astral-sh/ruff-action` with `version:` set.

## What the settings do, and why these ignores

| Setting | Value | What it does, and why |
|---|---|---|
| `required-version` | `>=0.17` | An older ruff stops with a message instead of running fewer rules, because the rules and keys below exist from that release ([settings](https://docs.astral.sh/ruff/settings/#required-version)). |
| `select` | `["ALL"]` | Every rule of every linter; the ignores below are the exceptions. |
| `[lint] preview` | `true` | Turns on the preview rules that `ALL` then selects. They catch what the stable set does not yet: on this bundle's own scripts they found unspecified file encodings (`PLW1514`), list literals in membership tests (`PLR6201`) and undocumented `raise`s (`DOC501`). Ruff documents preview as unstable (rules and fixes may change), so a project pins ruff, as the next section says; the set then moves only when the pin does ([preview](https://docs.astral.sh/ruff/preview/)). `explicit-preview-rules` stays off so a rule added in preview runs at once. |
| `[format] preview` | `false` | Preview formatting changes the layout between releases, so an upgrade would fail the format check on every file; the lint switch is separate ([preview](https://docs.astral.sh/ruff/preview/)). |
| `line-length`, `[format]` | 100, double quotes, spaces, LF | `ruff format`'s defaults except the width, which `.editorconfig` and the other bundles share. |
| `target-version` | `py311` | `tomllib`, PEP 604 unions and `except*` exist from 3.11; a project that needs newer syntax raises it. |
| `unsafe-fixes` | `false` | A fix that may change behaviour is never applied by `--fix`. |
| `[lint.pydocstyle] convention` | `google` | One docstring convention, which also switches off the `D` rules that contradict it (`D203`, `D213`, ...) ([Google style guide 3.8](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings), read 2026-11-17). |

Ignores, each with its reason beside it in `ruff.toml`:

- `COM812`, `ISC001`: the formatter owns trailing commas and string joining (ruff says so itself,
  [conflicting lint rules](https://docs.astral.sh/ruff/formatter/#conflicting-lint-rules)).
- `CPY001`: no copyright header on private tools.
- `RUF201`: asks for rule names where a config writes codes. Findings and `# noqa` comments print codes, so an
  ignore stays greppable from the finding.
- `T201`: our scripts print; that is their output.
- `S404`, `S603`, `S607`: scripts run `git`, `cargo` and the like by name with a fixed argument list; `S602`
  (`shell=True`) stays on.
- `EM101`, `EM102`, `TRY003`: a short message at the raise site reads better in a script.
- `DOC201`, `DOC402`: they ask for a "Returns:" or "Yields:" section even where the docstring starts with
  "Return" or "Yield". Google's guide, which `convention` follows, allows leaving the section out then ("It may
  also be omitted if the docstring starts with "Return", "Returns", "Yield", or "Yields" ... and the opening
  sentence is sufficient to describe the return value", section 3.8.3, read 2026-11-17). `DOC501`, the "Raises:"
  section, stays on.
- `PT009`, `PT027`: the stdlib-only scripts test with `unittest`; a pytest project removes these.
- Tests (`**/tests/**`, `test_*.py`, `*_test.py`, `conftest.py`) may assert, use literals, read private
  members, and skip docstrings. They keep their annotations: pyright strict has no per-file relaxation, so an
  unannotated test would fail it.

Rules that fight stdlib-only scripts but were left **on** because the cost is the point: `ANN`
(annotations, which pyright strict needs anyway), `D` (docstrings), `E501`, `C901` and the `PLR09xx`
size limits, `PTH` (pathlib), `BLE001` (blind `except`).

Pin ruff in CI, because the rule set, preview included, grows with each release.

## The type checker: pyright

Recommended: **pyright** in `strict` mode (`.lint/pyrightconfig.json`). It is the most complete of the
stable checkers, has the strictest mode out of the box, and installs without a Python environment
(`npm install -g pyright`, or `bunx pyright` in CI; this machine has node and bun), and reads one JSON
file with an `extends` key like the other tools here. Considered:

- mypy `--strict`: mature and pure Python (`pip install mypy`), but slower; the right choice only if node is unavailable.
- ty (Astral): fast, but still beta (0.0.x, no stable API, low conformance to the typing spec as of
  2026); revisit at 1.0.
- pyrefly (Meta): newer, strong conformance, also young.

What the file sets (every key checked against the configuration page, read 2026-11-17; the defaults table
there gives each rule's value in `standard` and `strict`):

| Setting | Value | Why |
|---|---|---|
| `typeCheckingMode` | `strict` | The strictest of the four modes. |
| `enableTypeIgnoreComments` | `false` | `# type: ignore` silences everything on its line; `# pyright: ignore[rule]` names the rule. |
| `reportUnnecessaryTypeIgnoreComment` | `error` | An ignore that no longer suppresses anything claims a problem that is gone. |
| `reportImplicitOverride` | `error` | An override says `@override`. (`reportShadowedImports` is a Pylance setting; pyright 1.1.412 rejects it as unrecognized.) |
| `deprecateTypingAliases` | `true` | `typing.List` and its kin are deprecated since 3.9 (PEP 585); the code targets 3.11. |
| `reportImportCycles`, `reportPropertyTypeMismatch`, `reportUnreachable`, `reportMissingSuperCall`, `reportUninitializedInstanceVariable` | `error` | Off in strict, each reports a real defect class (cycles slow analysis and hide layering mistakes; a setter that does not fit its getter; dead code; a base class left half set up; an instance variable no reader of the class can find). |

Left off although strict leaves them off too:

| Setting | Why |
|---|---|
| `reportImplicitStringConcatenation` | Contradicts the formatter and ruff: a long message is wrapped as adjacent literals, and ruff's `ISC003` forbids the `+` alternative. |
| `reportCallInDefaultInitializer` | Duplicates ruff's `B008` and `RUF009`, which `ALL` selects. |
| `reportUnusedCallResult` | Fires on calls whose result is ignored by design (`Path.write_text` returns a byte count, `subprocess.run` a `CompletedProcess` the script has already checked); the alternative is `_ = call()` on every such line. Not measured: see below. |

**Status:** run with pyright 1.1.412 over every Python file the bundles ship (`tests/lint-conformance-guard.sh`):
all pass, and every key above is accepted by that version (`reportShadowedImports` was not, and is gone).
`typing.override` needs Python 3.12 and the floor is 3.11, so shipped tests avoid overriding `setUp` and
`tearDown` (a `cached_property` fixture plus `addCleanup`, as in `lint/unity/test_check_project.py`).

## Sources

- ruff rules, settings and the formatter: https://docs.astral.sh/ruff/rules/ ,
  https://docs.astral.sh/ruff/settings/ , https://docs.astral.sh/ruff/formatter/ (formatter conflicts:
  https://docs.astral.sh/ruff/formatter/#conflicting-lint-rules)
- Docstring convention: https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings ,
  PEP 257 https://peps.python.org/pep-0257/
- Formatting and naming: PEP 8 https://peps.python.org/pep-0008/ ; typing: PEP 484
  https://peps.python.org/pep-0484/
- ruff preview: https://docs.astral.sh/ruff/preview/ (read 2026-11-17); `required-version` and
  `extend-per-file-ignores`: https://docs.astral.sh/ruff/settings/
- pyright configuration (`extends`, `typeCheckingMode`, the strict column of the defaults table):
  https://microsoft.github.io/pyright/#/configuration (source:
  https://github.com/microsoft/pyright/blob/main/docs/configuration.md, read 2026-11-17)
- ty: https://docs.astral.sh/ty/ ; mypy strict: https://mypy.readthedocs.io/en/stable/command_line.html#cmdoption-mypy-strict
