# common

Installed with every other bundle (`lint.py install` always adds it). It holds what every repository
needs whatever its language: one `.editorconfig`, one `.shellcheckrc`, and the runner that the other
bundles plug their checks into.

| File | Installed as | Kind | Does |
|---|---|---|---|
| `editorconfig` | `.editorconfig` | managed, composed | whitespace rules for every language we write; each stack bundle's `editorconfig` fragment is appended under a `# --- <bundle>` line |
| `shellcheckrc` | `.shellcheckrc` | managed | ShellCheck with every optional check on, minus three that conflict with how the scripts work |
| `check.sh` | `.lint/check.sh` | managed | the runner (below) |
| `lib.sh` | `.lint/lib.sh` | managed | the helper functions for the `check.d` scripts |
| `check.d/common.sh` | `.lint/check.d/common.sh` | managed | ShellCheck and shfmt over the tracked shell files, editorconfig-checker over every tracked file, and the two opt-in CI checks below |
| `ci_runner_guard.py` | `.lint/ci_runner_guard.py` | managed | the runner guard of the opt-in CI checks below |

The model, the commands and the record are in [`../README.md`](../README.md). To change a rule for one
project: a nested `.editorconfig` (without `root = true`) for whitespace, a
`# shellcheck disable=SCxxxx` comment with its reason for shell. Never edit the managed files.

## The runner

`.lint/check.sh` runs from the repository root whatever the working directory. It reads `.lint/bundles`
and sources `.lint/check.d/<bundle>.sh` for each recorded bundle, in record order, with the bundle's
package directories in the array `LINT_PACKAGES` (`.` when it has none). A bundle without a script is
reported as skipped. It prints one line per step:

```
PASS     common: shellcheck
NOT RUN  common: shfmt (shfmt missing)
FAIL     rust: clippy
```

| Exit | Meaning |
|---|---|
| 0 | every step ran and passed |
| 1 | a step failed, the record is missing, or (under `CI=true`) a tool is missing |
| 3 | every step that ran passed, but a tool was missing so a step did not run |

Tools are found in `<package>/node_modules/.bin`, then `PATH`, then `LINT_<TOOL>` (upper-case, `-` as `_`;
for example `LINT_RUFF=/opt/tools/ruff-venv/bin/ruff`). Nothing is downloaded: a missing tool is
reported, never installed. Locally, when a lint-standards checkout is named (`LINT_STANDARDS`, or `AGENTIC_SETUP/lint`),
the runner also runs `lint.py check` and prints
`WARN lint configs behind lint-standards: run lint.py sync` when the managed files differ; the warning
never changes the exit code, and is skipped under `CI=true`.

### The check.d contract

A `check.d` script is sourced, never run, and never calls `exit`. It only calls:

| Function | Does |
|---|---|
| `lint_tool <name> [<pkg dir>]` | prints the tool's absolute path and returns 0, or returns 1 and prints nothing |
| `lint_step <label> <command...>` | runs the command, shows its output, records `PASS` or `FAIL <label>` |
| `lint_not_run <label> <tool>` | records `NOT RUN <label> (<tool> missing)`; a failure under `CI=true` |
| `lint_files <pathspec...>` | the tracked files matching the git pathspecs, NUL-separated (use `xargs -0` or `mapfile -d ''`); deleted files and `.lint-backup/` are left out |
| `lint_shell_files` | tracked `*.sh` and `*.bash` files plus tracked files with a `sh` or `bash` shebang, NUL-separated |

A label names the bundle and the step: `rust: clippy`, `typescript(web): biome`. For example:

```bash
if tool=$(lint_tool ruff); then
  lint_step "python: ruff check" "$tool" check .
else
  lint_not_run "python: ruff check" ruff
fi
```

Limits: shebangs are read only for tracked files whose name has no dot (hooks and tools; `.sh` and
`.bash` are found by name), so a script named `run.py` with a shell shebang is not found. The
`<pkg>/node_modules/.bin` lookup is per package: a hoisted workspace root is found through `PATH`.

## CI hygiene (opt-in)

Two checks of `check.d/common.sh` run only when the project asks for them with a file of its own. Neither
file is installed or managed: create it to turn the check on, delete it to turn it off.

**Test registry**, `.lint/test-registry`. Every tracked script test (`*_test.py`, `*_test.sh`,
`*_unit.py`, at any depth) must be listed in it, or the step `common: test registry` fails and names
each unlisted file, so no test is silently skipped or run by accident. One repository-relative path
per line, as `git ls-files` prints it; blank lines and `#` comments (a whole line, or after a space) are
ignored. The registry says what a test is for, and the project's own test script is what runs it:

```
# Run by tools/test.sh
tools/audio_test.py
tools/lib_test.sh        # needs bash 5
# Started by hand: it launches the game
tools/play_unit.py
```

Only tracked files are seen, so `git add` a new test before the check can ask for it. A name that
matches by accident (`not_a_test.sh`) is listed too. A listed path that no longer exists is not
reported.

**CI runner guard**, `.lint/ci-self-hosted` (an empty file). The step `common: ci runner guard` runs the
managed `.lint/ci_runner_guard.py` over `.github/workflows/*.y*ml` and fails every `runs-on` that does
not require `self-hosted` on every branch it can take, printing `path:line`. It reads the scalar, flow
list (also over several lines), block list, `group:` with `labels:` and `fromJSON('...')` spellings; a
matrix value or a `cond && 'self-hosted' || 'ubuntu-latest'` expression fails, because one branch could
reach a hosted runner. For a repository that must never fall back to a hosted runner (private, with its
own runners). A repository that falls back on purpose, as with an organisation variable that switches
to hosted runners, leaves the flag file out. Run by hand: `python3 -I .lint/ci_runner_guard.py [PATH...]`.

## Choices and their sources

### `.editorconfig`

- Keys: only those of the [EditorConfig specification 0.17.2](https://spec.editorconfig.org/):
  `indent_style`, `indent_size`, `tab_width`, `end_of_line`, `charset`, `trim_trailing_whitespace`,
  `insert_final_newline`, `root`. `max_line_length` is not in the specification, so it is left to each
  language's formatter (rustfmt, Biome, ruff) rather than set here. The specification (0.17.2, still the current
  version on 2026-11-17) also defines `spelling_language`; no spell checker runs here, so it is not set.
- `charset = utf-8` without a BOM (the specification calls `utf-8-bom` discouraged), `end_of_line = lf`,
  a final newline and no trailing whitespace everywhere. Exceptions: Markdown keeps trailing spaces
  (two of them are a hard line break), diffs and patches carry the whitespace of what they patch, and
  Windows batch files need CRLF.
- 4 spaces by default: the [Rust Style Guide](https://doc.rust-lang.org/style-guide/#indentation-and-line-width)
  ("Each level of indentation must be 4 spaces"), [PEP 8](https://peps.python.org/pep-0008/#indentation) for Python, the .NET and
  Kotlin conventions, and [sqlfluff's default](https://docs.sqlfluff.com/en/stable/configuration/default_configuration.html)
  (`indent_unit = space`, `tab_space_size = 4`) for SQL.
- 2 spaces for web and data files (JavaScript, TypeScript, JSX, CSS, HTML, JSON, YAML, TOML, XML, SVG,
  Svelte, Astro, MSBuild files) and Markdown. Biome's own default is tabs, so the typescript bundle's
  Biome config must say `indentStyle = space`, `indentWidth = 2` (or read this file); Prettier and
  ESLint stylistic rules are set to match.
- Tabs for Makefiles, which require them ([GNU make manual](https://www.gnu.org/software/make/manual/make.html#Recipe-Syntax)),
  and for Lua, which is [StyLua's default](https://github.com/JohnnyMorganz/StyLua#configuration)
  (`indent_type = "Tabs"`, width 4; StyLua reads `.editorconfig`). Unreal's tabs for C++ come from the
  unreal bundle's fragment.
- Dockerfiles: 4 spaces for continuation lines.
- Glob forms used are in the specification's [glob table](https://spec.editorconfig.org/#glob-expressions):
  `{a,b}` alternatives, a name without `/` matches at any depth.

### shfmt (the `[*.{sh,bash}]` keys)

[shfmt](https://github.com/mvdan/sh/blob/master/cmd/shfmt/shfmt.1.scd) reads `.editorconfig` when it is
given no formatting flags, which is how `check.d/common.sh` runs it (`shfmt -d FILE...`: a diff and a
non-zero exit when a file differs). Keys, verified against shfmt 3.14.1:

| Key | Value | Why |
|---|---|---|
| `indent_style`, `indent_size` | space, 2 | [Google Shell Style Guide](https://google.github.io/styleguide/shellguide.html#s5.1-indentation): "Indent 2 spaces. No tabs." |
| `switch_case_indent` | true | the guide indents `case` alternatives. shfmt now also accepts `case_indent`, and prefers it when both are set; the older spelling is read by every release, so a pinned older shfmt formats the same |
| `binary_next_line` | true | the guide splits long pipelines with the operator on the new line |
| `simplify` | true | shfmt's own simplifications (`$((x))`, `[[ ]]` operands) |
| `space_redirects` | false | `>file`, as shfmt's default |
| `function_next_line` | false | `name() {` on one line, as shfmt's default |

`keep_padding` is deprecated by shfmt and is not set. A `.sh` file with no shebang is parsed as POSIX
shell, so a bash script needs a bash shebang.

### `.shellcheckrc`

[ShellCheck 0.11.0](https://github.com/koalaman/shellcheck/blob/master/shellcheck.1.md#rc-files)
reads `.shellcheckrc` from the script's directory upward. `external-sources=true` follows `source`
statements; `source-path=SCRIPTDIR` looks for them beside the script. `enable=all` turns on every
[optional check](https://github.com/koalaman/shellcheck/wiki/Optional) (`shellcheck --list-optional`
lists them). Severity is not limited: ShellCheck's default reports style findings too.

Optional checks are
[subjective by design](https://github.com/koalaman/shellcheck/wiki/Optional) (read 2026-11-17: eleven of them,
and "some may conflict with each other"), so each one left off needs a conflict, not a preference. On the
2026-11-17 audit the bundle had four off, each a preference, and measured over the 15 shell scripts it ships
(hits in brackets); two of them are now on and their findings fixed in the shipped scripts:

| Check | Setting | Measured | Why |
|---|---|---|---|
| `require-variable-braces` (SC2250) | **on** (was off) | 397 | `"${var}"` is what [Google's Shell Style Guide](https://google.github.io/styleguide/shellguide.html#s5.6-variable-expansion) prefers ("Prefer brace-quoting all other variables"), and ShellCheck fixes every hit itself (`shellcheck -f diff`). Preference was the only reason it was off. |
| `require-double-brackets` (SC2292) | **on** (was off) | 63 | Reported only for bash and ksh scripts, never for a `#!/bin/sh` script, so the old reason (a script that runs under `sh` must use `[ ]`) was no conflict; Google's guide prefers `[[ ]]` ([test, `[ … ]`, and `[[ … ]]`](https://google.github.io/styleguide/shellguide.html#s6.3-tests)). ShellCheck fixes every hit. |
| `check-extra-masked-returns` (SC2312) | off | 24 | Reports a command whose exit status is lost in a command substitution inside an argument, in a process substitution or on the left of a pipe. 19 of the 24 are `mapfile -d '' -t files < <(cmd)` and `cmd \| while read`, where bash gives no status without `wait $!` and temporary files, so ShellCheck's fix ("invoke separately") does not apply. |
| `check-set-e-suppressed` (SC2310, SC2311) | off | 6 | Reports every function called in an `if`, `&&` or `\|\|` because `set -e` is ignored there. Branching on a function's status is how a function is used as a test (every `lint_tool` call is one), and the suggested fix, calling it on its own line, makes the script exit instead of branch. |

Kept on, and worth knowing: `add-default-case` (every `case` has a `*)` arm), `avoid-negated-conditions`,
`avoid-nullary-conditions` (`[[ -n $x ]]` over `[[ $x ]]`), `check-unassigned-uppercase`,
`deprecate-which`, `quote-safe-variables` and `useless-use-of-cat`.

### Tools and where they come from

Nothing here installs a tool. ShellCheck, shfmt and
[editorconfig-checker](https://github.com/editorconfig-checker/editorconfig-checker) (`editorconfig-checker`
with no arguments checks every file git tracks; it reads `.editorconfig-checker.json` for a project's
excludes) are looked up as described above. The checker runs with `-disable-indent-size`: with it on, the shipped files draw
reports on the continuation lines of docstrings, comments, YAML flow maps and shell here-documents (the checker
counts leading spaces, not indentation levels; 2026-11-17: reports in 7 of the shipped files, none of them an indentation
mistake), and the formatters (shfmt, ruff, Biome, clang-format, `dotnet format`) own indent size. Tabs against spaces
is still checked. Verified with ShellCheck 0.11.0, shfmt 3.14.1 and
editorconfig-checker 4.0.2. Pin them in CI by version and checksum, as a CI workflow should for
ShellCheck.
