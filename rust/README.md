# lint/rust

Strict Rust for application code: rustfmt on stable options, clippy `all`, `pedantic` and `cargo`
plus a vetted set of nursery and restriction lints, `unsafe_code` denied, no `unwrap`, `expect`,
`panic` or `print` outside tests, cargo-deny for licences, advisories, bans and sources.

Install with `lint.py install rust --target <project>` (it adds `common` too); `MANIFEST` lists each
file, where it goes and whether it is **managed** (lint-standards owns it; `lint.py sync` rewrites it,
`lint.py check` fails when it differs), a **seed** (installed once, then yours) or an editorconfig
**fragment** (appended to the common `.editorconfig`).

## Managed files

| File | Installed as | Does |
|---|---|---|
| `rustfmt.toml` | `rustfmt.toml` | stable rustfmt options only (edition and style edition 2024, width 100, LF, field and `?` shorthand, upper-case hex digits); everything else is rustfmt's default, the Rust Style Guide. No project override. |
| `cargo-lints.toml` | `.lint/cargo-lints.toml` | the canonical `[lints.rust]` and `[lints.clippy]` tables, each lint with its reason. |
| `check_cargo_lints.py` | `.lint/check_cargo_lints.py` | fails when the project's `Cargo.toml` falls behind that table (below). Python 3.11+, stdlib only. |
| `check.d/rust.sh` | `.lint/check.d/rust.sh` | what `.lint/check.sh` runs: `cargo fmt --all --check`, `cargo clippy --workspace --all-targets --locked -- -D warnings`, `python3 .lint/check_cargo_lints.py`. A missing cargo, rustfmt or clippy is reported as NOT RUN. |
| `editorconfig` | appended to `.editorconfig` | Rust's own rules (`*.rs`: 4 spaces, 100 columns). The universal rules are in the common bundle. |

### How the lint tables work

Cargo cannot include a lint table from a file, so the tables are copied into the project's
`Cargo.toml` once, as `[workspace.lints.rust]` and `[workspace.lints.clippy]` (a single crate:
`[lints.rust]`, `[lints.clippy]`), and every member crate gets `[lints]` with `workspace = true`.
From then on `check_cargo_lints.py` is the guard:

- every lint in `cargo-lints.toml` must be in the project at the same or a stricter level
  (`allow` < `warn` < `deny` < `forbid`); a group (`all`, `pedantic`, `cargo`, `rust_2018_idioms`) at
  the same `priority`;
- lints the managed table does not name are free: add what the project needs;
- a weaker or missing lint passes only when it is named in `[workspace.metadata.lint-exceptions]`
  (or `[package.metadata.lint-exceptions]`) with a non-empty reason, as `unwrap_used = "scripts"`; each
  exception honoured is printed, so it stays visible;
- every workspace member (and the root package) must inherit with `workspace = true` or carry a table
  that passes on its own; an excluded member is skipped.

```
python3 .lint/check_cargo_lints.py [--managed FILE] [path to Cargo.toml or its directory]
```

Exit 0 fine, 1 behind (each line says what to add), 2 unreadable input.

### What each setting does

Audited 2026-11-17 against rustfmt 1.11.0, clippy 1.100 and rustc 1.100.0 (`rustfmt --help=config`, `rustc -W help`, and
clippy's lint list for 1.100).

| Setting | Value | What it does, and why |
|---|---|---|
| rustfmt `edition`, `style_edition` | 2024 | Parses as 2024 and formats by the 2024 Style Guide, for crates still on an older edition too. |
| rustfmt `max_width`, `newline_style` | 100, Unix | The width every bundle shares; LF. |
| rustfmt `use_field_init_shorthand`, `use_try_shorthand` | true | `Point { x, y }` and `?` over `try!`: both are the Style Guide's preferred spelling and rustfmt rewrites them. |
| rustfmt `hex_literal_case` | `Upper` | The Style Guide allows either case but says "Projects should use the same case for all literals" ([expressions, hexadecimal literals](https://doc.rust-lang.org/style-guide/expressions.html#hexadecimal-literals), read 2026-11-17); the option is stable in rustfmt 1.11.0 and checked with `rustfmt --check`. |
| rustfmt, everything else | default | `use_small_heuristics`, `imports_granularity` and the like are either the Style Guide's default or unstable (nightly only). `match_block_trailing_comma` is stable but contradicts the Style Guide, so it is not set. |
| rustc lints | the table | Every lint `rustc -W help` lists as allowed by default is either set in `cargo-lints.toml` or named there with the reason it is not (library documentation, unstable lints, edition migration, FFI). `unsafe_op_in_unsafe_fn` was added: it is a warning only from edition 2024. |
| clippy `all`, `pedantic`, `cargo` | warn | The default groups plus the two that need no cherry-picking ([lints](https://doc.rust-lang.org/clippy/lints.html): pedantic is strict and opinionated, but its lints do not contradict each other). |
| clippy `nursery` | chosen lints | Seven of the 52 nursery lints are left out, each with its reason in the file. |
| clippy `restriction` | chosen lints | Clippy's own guidance is to cherry-pick restriction lints. Added in the audit: `mutex_integer`, `host_endian_bytes`, `cognitive_complexity` (threshold in `clippy.toml`). The 2026-11-17 pass over all 135 restriction lints of clippy 1.100 names, in a comment in the table, which are off because a pair contradicts, because only one kind of crate needs them, or because they fire on correct code. None of those counts was measured on a code base; no Rust project could be built offline for the audit. |
| cargo-deny `[advisories]` | `yanked = "deny"`, `unmaintained = "all"`, `unsound = "all"`, `unused-ignored-advisory = "deny"` | Stricter than the defaults (`warn`, `all`, `workspace`, `warn`; [advisories config](https://embarkstudios.github.io/cargo-deny/checks/advisories/cfg.html), read 2026-11-17): a yanked crate is withdrawn by its author, an unsound dependency is unsound for the workspace too, and a stale ignore stays out. |
| cargo-deny `[licenses]` | `confidence-threshold = 0.9`, a permissive allow list, `private.ignore` | Stricter than the default 0.8; everything not in `allow` is denied in the current format ([licenses config](https://embarkstudios.github.io/cargo-deny/checks/licenses/cfg.html), read 2026-11-17). `unused-allowed-license` stays at `warn`: the list is a policy written before the tree, and a dependency update that drops its last user of a licence is no risk. |
| cargo-deny `[bans]` | `wildcards = "deny"`, `multiple-versions = "warn"` | A wildcard version accepts anything. Duplicate versions come from the dependencies' own pins, which only an upstream release fixes (the reason clippy's `multiple_crate_versions` is allowed), so they are reported; a project with a small tree sets `deny` and lists `skip` entries with reasons ([bans config](https://embarkstudios.github.io/cargo-deny/checks/bans/cfg.html), read 2026-11-17). |
| cargo-deny `[sources]` | unknown registry and git `deny` | Only crates.io, unless the project allows a source by name. |

## Seeds (yours after install)

| File | Installed as | Adapt |
|---|---|---|
| `clippy.toml` | `clippy.toml` | `cognitive-complexity-threshold` (25, clippy's default), `doc-valid-idents` (product and library names), `avoid-breaking-exported-api` (true for published crates), disallowed methods and types for the project's own rules. The `allow-*-in-tests` keys are what make `unwrap_used`, `expect_used`, `panic` and `print_*` apply to production code only; without them every test is a finding. |
| `deny.toml` | `deny.toml` | licence allow list and exceptions, advisory ignores (each with a reason and, where known, an expiry), banned crates. |
| `check.sh` | `tools/check.sh` | runs `.lint/check.sh` first, then the source checks, the tests and cargo-deny. Exit 3: all that ran passed, a tool was missing. CI (`CI=true`) treats a missing cargo-deny as a failure. |
| `check-source-headers.py`, `check-numeric-literals.py`, `check-ui-colors.py`, `check-docs.py` | `tools/` | set each script's constants: `SCOPES` (the crates whose numbers must be named; the UI sources to scan), `THEME` and `CONSTRUCTOR` (the one file that may build colours, and the UI toolkit's colour constructors, egui's `Color32` as the example), `EXCLUDED` and `EXTERNAL_NAMES` (documents not checked, and names that live outside the repository). Drop `check-ui-colors.py` for a project without a UI. A script with a `--selftest` runs it first in `tools/check.sh`, and a failing self-test stops the run. |
| `pre-commit`, `install-hooks.sh` | `tools/hooks/pre-commit`, `tools/install-hooks.sh` | a git hook that runs clippy and the tests when Rust changes; `tools/install-hooks.sh` sets `core.hooksPath`. |

## Things to know

- The `cargo` clippy group reports `cargo_common_metadata` for a package without description, licence,
  repository, keywords and categories. Set `publish = false` on private crates (clippy then skips it).
- Pin the toolchain in one place (`rust-toolchain.toml` or the CI setup action); clippy's lint set
  changes between releases, and a new release can add findings. The table was checked against clippy
  1.100 (every name exists, none deprecated).
- Suppress with `#[expect(lint, reason = "...")]`, never a bare `#[allow]`: `allow_attributes` and
  `allow_attributes_without_reason` are on, and `expect` fails once the finding is gone.
- Lints considered and left out, each with its reason, are in comments in `cargo-lints.toml`.
- Not run by `check.d/rust.sh`, worth adding per project: `RUSTDOCFLAGS="-D warnings" cargo doc
  --no-deps --workspace` (rustdoc lints), `cargo deny check` (it is in the seed `tools/check.sh`).

## Sources

- Clippy lint list, groups and levels: https://rust-lang.github.io/rust-clippy/master/ and
  https://doc.rust-lang.org/clippy/lints.html (restriction and nursery are to be cherry-picked, not
  enabled as groups); configuration: https://doc.rust-lang.org/clippy/lint_configuration.html
- rustc lints by default level: https://doc.rust-lang.org/rustc/lints/listing/allowed-by-default.html
- Cargo `[lints]`, priorities and workspace inheritance:
  https://doc.rust-lang.org/cargo/reference/manifest.html#the-lints-section and
  https://doc.rust-lang.org/cargo/reference/workspaces.html#the-lints-table
- rustfmt options and their stability: https://rust-lang.github.io/rustfmt/ (`rustfmt --help=config`
  marks unstable ones); the style: https://doc.rust-lang.org/style-guide/
- cargo-deny: https://embarkstudios.github.io/cargo-deny/
- EditorConfig: https://editorconfig.org/
