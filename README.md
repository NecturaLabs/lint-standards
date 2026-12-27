# lint-standards

Project-neutral lint, format and check configuration, one bundle per stack (`common`, `python`,
`typescript`, `eslint`, `rust`, `unity`, `unreal`), installed into the repositories that use it. CI
sees only a repository, so each project holds its own copy under `.lint/`; `lint.py` installs it and
keeps it in step with this repository. Python 3.11 or newer, standard library only.

Fetch it fresh whenever you set a project up or audit one, then install or sync:

```sh
git clone --depth 1 https://github.com/NecturaLabs/lint-standards /tmp/lint-standards
python3 /tmp/lint-standards/lint.py install common python --target .   # a new project
python3 /tmp/lint-standards/lint.py sync --target .                    # one that has .lint/bundles
.lint/check.sh                                                         # run every check
```

```
lint.py install <bundle>... --target DIR [--name NAME] [--package DIR]... [--only FILE,...] [--force] [--dry-run]
lint.py check   --target DIR              # exit 1 and list each managed file that is missing or different
lint.py sync    --target DIR [--dry-run]  # rewrite the managed files of the recorded bundles
lint.py status  --root DIR                # every repository under DIR with a record: in step or behind
lint.py migrate-ty --target DIR [--dry-run]  # move a Python project's type check from pyright to ty
lint.py list    [<bundle>]
```

`install.sh <bundle>... [options] [--list]` is a thin wrapper over `lint.py install` for the old
command line. Exit codes: 0 fine, 1 drift or a refusal, 2 usage. The version is in `VERSION`.

## The model

Every file of a bundle is one of:

- **managed**: lint-standards owns it. A project never edits it; `sync` rewrites it and `check` fails when
  it differs. Its first line says so wherever the format allows a comment.
- **seed**: installed once as a starting point, then the project's own. `sync` never rewrites it.

A project changes a managed base with the tool's own extension mechanism, so its file holds only what is
the project's (the **override**):

| Tool | Managed base | Project override (a seed) |
|---|---|---|
| EditorConfig | `.editorconfig` (common, plus each bundle's fragment) | a nested `<dir>/.editorconfig` without `root = true` |
| shellcheck | `.shellcheckrc` | a `# shellcheck disable=SCxxxx` directive with its reason, at the line |
| shfmt | the `[*.{sh,bash}]` keys in `.editorconfig` | none |
| Biome | `.lint/biome.jsonc` | `<pkg>/biome.json` with `"extends"` |
| TypeScript | `.lint/tsconfig.json` | `<pkg>/tsconfig.json` with `"extends"` |
| ESLint | `.lint/eslint.config.js` | `<pkg>/eslint.config.js` importing and spreading it |
| ruff | `.lint/ruff.toml` | `ruff.toml` with `extend = ".lint/ruff.toml"` |
| ty | `.lint/ty/ty.toml`, which `.lint/check.d/python.sh` gives ty as its user-level configuration (ty has no `extends`) | `ty.toml`, which ty merges over the base |
| rustfmt | `rustfmt.toml` | none |
| Cargo lints | `.lint/cargo-lints.toml`, checked by `.lint/check_cargo_lints.py` | the `[workspace.lints]` tables in `Cargo.toml` |
| clippy, cargo-deny | none | `clippy.toml`, `deny.toml` seeds |
| clang-format, clang-tidy | `.clang-format`, `.clang-tidy` | a nested `.clang-tidy` with `InheritParentConfig: true` |
| .NET | `dotnet/Directory.Build.props`, `.editorconfig` fragment | a `Directory.Build.props` in a sub-folder importing the parent |

## MANIFEST

`<bundle>/MANIFEST` has one tab-separated line per file: `source  destination  mode  kind`.
Blank lines and `#` comment lines are ignored.

- `mode`: `x` (executable) or `-`.
- `kind`: `managed`; `seed`; `fragment` (appended to the composed `.editorconfig`: the destination is
  `.editorconfig`, and a `root = true` line in the fragment is dropped); `package-seed` (a seed installed
  into each package directory: the destination is relative to the package).
- A line with three columns is read as kind `seed`.
- A `source` starting with `@` is relative to the lint-standards root (to share a script, for example
  `@shared/docs_index.py`), otherwise to the bundle directory.
- Placeholders in any file: `{{NAME}}` (from `--name`, default the recorded name, else the target
  directory's), `{{SLUG}}` (`project-name`), `{{ENV_PREFIX}}` (`PROJECT_NAME`), `{{NS}}` (`ProjectName`),
  and `{{LINT}}`, the relative path from the file's package to `.lint` (`.lint`, or `../.lint` for the
  package `web`).
- Placeholders in a destination: only `{{SLUG}}`, `{{ENV_PREFIX}}` and `{{NS}}`, which are path-safe
  (`Source/{{NS}}Tests/.clang-tidy`). `{{NAME}}` is free text and is refused there.
- Two bundles may not install the same destination, except that a managed file wins over a seed (so an
  old three-column bundle that still lists `.editorconfig` yields to the composed one).

## What `lint.py` does

- `install` always adds `common`. A managed file is written; one that exists and differs is reported
  and skipped (exit 1) unless `--force`, which moves it to `.lint-backup/<UTC>/` first. The exception
  is a file that equals what the *previously recorded* bundles produced, such as the `.editorconfig`
  before a new fragment: it is updated without `--force`. A seed is never overwritten (`--force` backs
  it up and replaces it). Installing more bundles later merges them into the record, keeping order and
  packages. `--package DIR` (repeatable) names the package directories for the bundles on that command
  line, except `common`; run the command once per bundle to give them different packages. With `--only`
  just those files are written, but the record still lists the bundle, so `check` reports what was left
  out. Add `.lint-backup/` to the project's `.gitignore`.
- `sync` rewrites missing and differing managed files (and a lost executable bit) of the recorded
  bundles, keeping a backup of what it replaced, and prints each; it never touches a seed and never
  commits. `--dry-run` prints without writing.
- `migrate-ty` moves a project that has the python bundle from pyright to ty: it syncs the managed files, installs
  the `ty.toml` seed, moves `pyrightconfig.json` and `.lint/pyrightconfig.json` to `.lint-backup/`, removes the
  `# pyright: ignore[...]` comments from the tracked `*.py` files, and lists what is left to do by hand. See
  [python](python/README.md). `--dry-run` writes nothing.
- `check` and `status` write nothing. `status` prints one line per repository directly under `--root`
  that has a record, and exits 1 if any is behind.
- `--dry-run` writes nothing at all, the record included.

### The record

`.lint/bundles` is written by `lint.py` and read by `.lint/check.sh`: tab-separated, one fact per line.

```
# lint-standards record: written by lint.py, read by .lint/check.sh. Do not edit by hand.
version	1.0.0
name	Demo App
bundle	common
bundle	rust
bundle	typescript	web
```

A bundle line's extra fields are its package directories, relative to the root (none means `.`): where
its seeds go and where its checks run.

## The runner

`.lint/check.sh` (managed, from `common`) runs each recorded bundle's `.lint/check.d/<bundle>.sh` and
prints one `PASS`, `FAIL` or `NOT RUN (<tool> missing)` line per step. Exit 0: all ran and passed. 1: a
step failed (under `CI=true` a missing tool is a failure). 3: all that ran passed but a tool was
missing. A project's own check script (for example `tools/check.sh`) runs `.lint/check.sh` first and
then its own checks and tests; CI calls the same two. How tools are found, the drift warning and the
`check.d` helper functions are in [common/README.md](common/README.md).

## Conformance

Every file a bundle ships (managed files, seeds, check scripts and `@`-sourced scripts) must pass the checks the bundles
themselves ship, with every bundle installed into one project. `tests/conformance.sh` installs them all into
a sandbox and runs `.lint/check.sh` over the shipped files (shellcheck, shfmt, editorconfig-checker, ruff, ty, Biome,
`tsc` and ESLint), then plants a defect per tool to prove each step can fail. CI runs it on every push and pull request.
It leaves out the Rust, Unreal and .NET steps. A new or stricter rule lands together with the fixes it needs in the
shipped files.

## Tool versions

`tools/` names the versions the bundles are checked with: `package.json` (Biome, ESLint, Prettier), `tsc/package.json`
(TypeScript), `requirements.txt` (ruff, ty) and `Dockerfile` (shellcheck, shfmt, editorconfig-checker, Bun). Dependabot
looks every weekday and proposes every new version, major ones too. `.github/workflows/check.yml` merges the proposal by
itself once the conformance check passes with it, then checks `main` again. One that fails stays open: its fix goes on
that branch or on `main`.

Three things stay manual:

- Dependabot passes over `typescript` in `tools/package.json`. It is an alias for TypeScript 6, which typescript-eslint
  needs until it supports 7.
- After a Biome update, run `typescript/gen-biome.py` and read the diff: new rules join the base only that way.
- A version in a bundle's README or in a comment is the one somebody tried on the date beside it.

## Bundles

| Bundle | Covers | README |
|---|---|---|
| common | every repository: EditorConfig, shell (shellcheck, shfmt), the runner, opt-in CI checks (test registry, self-hosted runner guard) | [common](common/README.md) |
| rust | Rust: rustfmt, clippy lints, cargo-deny | [rust](rust/README.md) |
| typescript | TypeScript, JavaScript, JSX, CSS, JSON with Biome and `tsc` | [typescript](typescript/README.md) |
| eslint | type-aware TypeScript rules, Svelte and Astro | [eslint](eslint/README.md) |
| python | Python with ruff and ty | [python](python/README.md) |
| unreal | Unreal C++: clang-format, clang-tidy, asset and docs checks | [unreal](unreal/README.md) |
| unity | Unity C#: analyzers, project checks | [unity](unity/README.md) |

Not covered yet: SQL (sqlfluff),
Markdown (markdownlint-cli2 or rumdl), YAML (yamllint), TOML (taplo), GitHub Actions (actionlint,
zizmor), Dockerfiles (hadolint), Kotlin (ktlint), Lua (stylua, selene).

After installing a bundle, adapt what its README marks as the project's (crate or assembly names, source
paths, every allow or exception), then run `.lint/check.sh` once and fix what it reports. The
`project-setup` skill offers the bundles during setup.
