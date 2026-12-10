# lint/python

Strict Python: `ruff check` with every rule selected, preview rules included (`select = ["ALL"]`,
`preview = true`), `ruff format` (width 100, LF, double quotes), and ty with every rule at error as the
type checker. Targets Python 3.11 and newer. Ruff audited against the vendors' documents on 2026-11-17, with
ruff 0.17.3; ty set up on 2026-12-03, with ty 1.0.0; both rechecked on 2026-12-10 with ruff 0.17.7 and ty 1.3.0 (the sources and what each setting does are below).

Install with `lint.py install python --target <project>` (it adds `common` too). `MANIFEST` lists each
file, where it goes and whether it is **managed** (lint-standards owns it; `lint.py sync` rewrites it,
`lint.py check` fails when it differs) or a **seed** (installed once, then yours).

## Files

| File | Installed as | Kind | Does |
|---|---|---|---|
| `ruff.toml` | `.lint/ruff.toml` | managed | the rule set, formatter settings, test relaxations; each ignore has its reason beside it |
| `ty.toml` | `.lint/ty/ty.toml` | managed | ty with every rule at error bar four, Python 3.11, `# type: ignore` off (use `# ty: ignore[rule]`); read by ty as its user-level configuration, under the project's `ty.toml` |
| `check.d/python.sh` | `.lint/check.d/python.sh` | managed | what `.lint/check.sh` runs: `ruff check`, `ruff format --check`, `ty check`, over the tracked `*.py` files |
| `project-ruff.toml` | `ruff.toml` | seed | `extend = ".lint/ruff.toml"`, plus the project's own excludes, first-party modules and `[lint.extend-per-file-ignores]` |
| `project-ty.toml` | `ty.toml` | seed | the project's own ty settings, merged over the managed file: its excludes, Python version, virtual environment, per-path rule overrides |

A project adds a per-file ignore under `[lint.extend-per-file-ignores]`, never `[lint.per-file-ignores]`: a child
`ruff.toml` that sets `per-file-ignores` replaces the base's table, and with it the test relaxations below
([ruff settings](https://docs.astral.sh/ruff/settings/#lint_extend-per-file-ignores), read 2026-11-17; measured with
ruff 0.17.3: the two shipped test files reported 58 findings until the seed said `extend-`).

A project never edits the managed files: ruff's `extend` and ty's merge of its own `ty.toml` over the managed
one layer the project's file over them, so a project can raise `target-version` or `python-version`, add
ignores for one path, or turn a rule back on, and `lint.py sync` still keeps the base current.

## Running it

The runner finds a tool on `PATH`, else in the variable `LINT_<TOOL>` (`LINT_RUFF`, `LINT_TY`). On the
development PC they are only in a virtual environment:

```
export LINT_RUFF=/opt/tools/lint-venv/bin/ruff LINT_TY=/opt/tools/lint-venv/bin/ty
.lint/check.sh
```

Never download a tool from a check; a missing one is `NOT RUN` (exit 3, or a failure under `CI=true`).
Pin ruff and ty in CI to exact versions (the rule sets grow with each release and new rules fail the
build): `pip install --require-hashes -r requirements-lint.txt` with `ruff==<version>` and `ty==<version>` (tested: ruff 0.17.7, ty 1.3.0) and
their wheel hashes, or the `astral-sh/ruff-action` with `version:` set for ruff and `uv tool install ty==<version>`
for ty. The bundle pins neither (no tool is installed from a check); `.lint/check.d/python.sh` fails a ty
older than 1.0, because the rule names in `ty.toml` need it.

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
  members, and skip docstrings. They keep their annotations: `ANN` is not relaxed for tests.

Rules that fight stdlib-only scripts but were left **on** because the cost is the point: `ANN`
(annotations, which the type checker needs), `D` (docstrings), `E501`, `C901` and the `PLR09xx`
size limits, `PTH` (pathlib), `BLE001` (blind `except`).

Pin ruff in CI, because the rule set, preview included, grows with each release.

## The type checker: ty

**ty** (Astral), 1.0.0, is the type checker. The owner chose it on 2026-12-03 in place of pyright: it is
production-stable from 1.0, written by the authors of ruff and `uv`, installs as one binary with `pip` or `uv`
(no node), and is fast enough to run on every save. It has no `strict` mode, so the strictness is the rule set:
**every rule at error** (`[rules] all = "error"`), which is to ty what `select = ["ALL"]` is to ruff, minus the
four rules in "Left off" below.

### How the project's settings layer over the base

ty reads one `ty.toml` or `[tool.ty]` table, and has no `extends` (`ty.toml` with `extends` fails with
`unknown field`; ty 1.0.0, probed). It has a second, documented layer: user-level configuration at
`$XDG_CONFIG_HOME/ty/ty.toml`, which ty merges under the project's: "If a string, number, or boolean is present in
both ..., ty uses the project-level value. If an array is present in both tables, ty merges the arrays, with the
project-level settings appearing later" ([configuration](https://docs.astral.sh/ty/configuration/), read
2026-12-03). The bundle uses it as the base layer: `.lint/check.d/python.sh` runs ty with
`XDG_CONFIG_HOME=<repository>/.lint`, which makes `.lint/ty/ty.toml` the user-level file, and the project's own
`ty.toml` (the seed) is the project level on top. That also keeps a developer's personal
`~/.config/ty/ty.toml` out of the gate. Measured: a project `ty.toml` that sets `redundant-cast = "ignore"` or
`src.exclude` takes effect over the managed `all = "error"`.

Consequences:

- Keep a project's ty settings in `ty.toml`, not in `[tool.ty]`: when both sit in one directory ty reads only
  `ty.toml`.
- The editor's language server does not set `XDG_CONFIG_HOME`, so it shows the project's `ty.toml` and ty's
  defaults, not the managed base; `.lint/check.sh` is the gate.
- ty resolves third-party imports from the project's `.venv`, `VIRTUAL_ENV` or `[environment] python`; with none of
  them a third-party import is an `import-not-found` error, as it was for pyright.
- `check.d/python.sh` passes the tracked `*.py` files with `--force-exclude`, the same files ruff checks, and
  honours the project's `[src] exclude`.

### What the managed file sets

| Setting | Value | Why |
|---|---|---|
| `[rules] all` | `error` | The strict set: ty leaves rules at `warn` or `ignore` by default, this turns each on, and a rule a later ty adds is on from the version the project pins. |
| `[environment] python-version` | `3.11` | The floor, as pyright's `pythonVersion` and ruff's `target-version`. Without it ty reads `project.requires-python`. A project that needs newer typing sets its own in `ty.toml` (measured: `type X = int` is an error at 3.11 and passes once the project sets 3.12). |
| `[analysis] respect-type-ignore-comments` | `false` | `# type: ignore` silences everything on its line whatever code it names; `# ty: ignore[rule]` names the rule. A `# type: ignore` stays an ordinary comment and the error under it shows. |
| `unsound-assignment`, `unsound-return`, `unsound-yield` | `ignore` | See "Left off". |
| `truthiness-test-of-none-union` | `ignore` | See "Left off". |

### Pyright's settings, and what enforces each now

Every pyright setting of the earlier bundle, then the other checks `strict` turned on, as measured with ty 1.0.0 and
ruff 0.17.3 on a probe project (a planted case per row). "Not enforced" means neither tool reports it.

| Pyright | Now | Level |
|---|---|---|
| `typeCheckingMode: strict` | `[rules] all = "error"` (ty has no strict mode) | error |
| `pythonVersion: 3.11` | `[environment] python-version = "3.11"` | |
| `enableTypeIgnoreComments: false` | `[analysis] respect-type-ignore-comments = false`; ruff `PGH003` (`blanket-type-ignore`) also reports a bare `# type: ignore` | |
| no blanket `# type: ignore` | `blanket-ignore-comment` for `# ty: ignore` without a rule (off in ty by default) | error |
| `reportUnnecessaryTypeIgnoreComment` | `unused-ignore-comment` (warn in ty by default); `unused-type-ignore-comment` is moot while `type: ignore` is not respected | error |
| `reportImplicitOverride` | `missing-override-decorator` (off in ty by default) | error |
| `deprecateTypingAliases` | ruff `UP006` (`non-pep585-annotation`) and `UP035` (`deprecated-import`); ty has no check for `typing.List`. ty's `deprecated` (warn by default) covers `@deprecated` items | error |
| `reportImportCycles` | **not enforced** | |
| `reportPropertyTypeMismatch` | **not enforced** (ty checks an assignment against the setter's type, not the setter against the getter) | |
| `reportUnreachable` | **not enforced** | |
| `reportMissingSuperCall` | **not enforced** | |
| `reportUninitializedInstanceVariable` | **not enforced** | |
| `reportDeprecated` | `deprecated` | error |
| `reportMissingTypeArgument` | `missing-type-argument` (off in ty by default) | error |
| `reportUnnecessaryCast` | `redundant-cast` (warn by default) | error |
| `reportUnnecessaryIsInstance`, `reportUnnecessaryComparison`, `reportUnnecessaryContains` | `redundant-condition` and `redundant-condition-strict` (off by default); they report a condition (`if`, `while`) that is always true or false, not the same test in a `return` | error |
| `reportPossiblyUnbound` | `possibly-unresolved-reference`, with `possibly-missing-attribute` and `possibly-missing-import` (off by default) | error |
| `reportUntypedFunctionDecorator` | `dynamic-function-decorator-return` (off by default) | error |
| `reportMissingParameterType`, `reportUnknownParameterType` | ruff `ANN001`-`ANN003`, `ANN201`-`ANN206`, `ANN401` | error |
| `reportUnknownArgumentType`, `reportUnknownMemberType`, `reportUnknownVariableType`, `reportUnknownLambdaType` | **not enforced**: ty does not report values of inferred-unknown type (its nearest rules, the `unsound-*` ones, are left off) | |
| `reportUnusedImport`, `reportUnusedVariable`, `reportDuplicateImport` | ruff `F401`, `F841`, `F811` | error |
| `reportUnusedClass`, `reportUnusedFunction` (private names never used) | **not enforced** | |
| `reportPrivateUsage` | ruff `SLF001` | error |
| `reportConstantRedefinition` | **not enforced** | |
| `reportMatchNotExhaustive` | **not enforced** | |
| `reportInconsistentConstructor`, `reportUntypedBaseClass`, `reportUntypedClassDecorator` | **not enforced** | |
| `reportUntypedNamedTuple` | ruff `UP014` | error |
| `reportTypeCommentUsage` | ruff `PYI033` | error |
| `reportAssertAlwaysTrue`, `reportInvalidStringEscapeSequence`, `reportSelfClsParameterName`, `reportUnsupportedDunderAll`, `reportUnusedExpression`, `reportWildcardImportFromLibrary` | ruff `F631`, `W605`, `N804` and `N805`, `F822`, `B018`, `F403` | error |
| `reportIncompatibleMethodOverride`, `reportIncompatibleVariableOverride` | `incompatible-method-override`, `incompatible-attribute-override`, `incompatible-mutable-override` | error |
| the `standard` checks (arguments, assignments, attributes, calls, indexing, operators, returns, optional access, abstract classes, overloads, TypedDict) | the rules ty has at error by default, such as `invalid-argument-type`, `invalid-assignment`, `missing-attribute`, `missing-union-attribute`, `invalid-explicit-return`, `not-subscriptable`, `unsupported-operator`, `no-matching-overload`, `abstract-class-instantiation`, `missing-typed-dict-key` | error |

Not enforced, with a tool that would: `reportImportCycles` (import-linter, `pylint`'s `R0401`),
`reportUnreachable` and unused private names (vulture), `reportMissingSuperCall` and
`reportUninitializedInstanceVariable` (`pylint`'s `W0231` and `W0201`). None is installed or adopted here; ruff has
no equivalent of any of them.

### Left off

Rules ty has that `all = "error"` would otherwise turn on, each measured on the 13 Python files this repository
ships (ruff, `lint.py` and the tools the bundles install):

| Rule | Why |
|---|---|
| `unsound-assignment`, `unsound-return`, `unsound-yield` | Stricter than pyright strict, which accepts an explicit `Any`. They report every `Any` that typeshed returns (an `argparse.Namespace` attribute, `json.load`) when it reaches a typed return, variable or yield: 5 findings in those files, none a defect, and each fix is a `cast` that hides the type further. |
| `truthiness-test-of-none-union` | `if value:` on `str \| None` is the idiom for "present and not empty": 3 findings in those files. ty's own rule text says it may flag code that treats `None` and the other falsy values alike on purpose. Pyright did not report it. |

Every other ty rule is on, including `division-by-zero` and the `possibly-*` rules that ty leaves off for false
positives, and `mismatched-*-name`; a project that finds one wrong for a path turns it off in its `ty.toml`
under `[[overrides]]` or `[rules]`, with the reason beside it.

### Moving a project from pyright

Run `lint.py migrate-ty --target <project>` (`--dry-run` first). It:

1. syncs the managed files (`.lint/ty/ty.toml` and the new `.lint/check.d/python.sh`);
2. installs the `ty.toml` seed when the project has none;
3. moves `pyrightconfig.json` and `.lint/pyrightconfig.json` to `.lint-backup/<UTC>/`, printing what the project's
   file said (`exclude`, `pythonVersion`) so it can be carried into `ty.toml` by hand;
4. removes each `# pyright: ignore[...]` comment from the tracked `*.py` files, printing each file, line and rules;
5. lists what is left: `# pyright:` file-level comments, `# type: ignore` comments (ty does not read them: the error
   shows) and every other mention of pyright in the tracked files.

Then, by hand:

- run `.lint/check.sh`; fix what ty reports. A finding that is not a defect gets `# ty: ignore[rule]` with the
  reason beside it. Do not run `ty check --add-ignore` over the project: it silences every finding at once;
- turn each remaining `# type: ignore[...]` into a fix or a `# ty: ignore[rule]`;
- remove `pyright` from the dev dependencies, the lockfile, `package.json`, the CI workflow and `[tool.pyright]`
  in `pyproject.toml`; add `ty==1.3.0` where ruff is pinned;
- carry `exclude`, `pythonVersion` and the virtual environment from the old `pyrightconfig.json` into `ty.toml`;
  an `exclude` entry such as `**/node_modules` is already a ty default;
- add `.lint-backup/` to `.gitignore` if it is not there.

**Status:** ty 1.3.0 (checked 2026-12-10; 1.0.0 on 2026-12-03) with this `ty.toml` over the 13 Python files of this repository (`lint.py` included): no findings.
Every key and rule name above is accepted by that version; the sample-project runs (a planted type error fails, a
clean project passes, `migrate-ty` from a pyright project) are in the commit that introduced ty. ruff was not
re-measured against `lint.py`, which is the installer and not a bundle file.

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
- ty: https://docs.astral.sh/ty/ , configuration files and user-level merge https://docs.astral.sh/ty/configuration/ ,
  settings https://docs.astral.sh/ty/reference/configuration/ , rules https://docs.astral.sh/ty/reference/rules/
  (also `ty explain rule`), suppression comments https://docs.astral.sh/ty/suppression/ (all read 2026-12-03,
  ty 1.0.0)
- pyright's strict column, for the mapping above: https://microsoft.github.io/pyright/#/configuration (source:
  https://github.com/microsoft/pyright/blob/main/docs/configuration.md, read 2026-12-03)
