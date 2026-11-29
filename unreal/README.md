# lint/unreal

Lint for an Unreal Engine C++ project on Linux: Epic's coding standard through `clang-format` and `clang-tidy` (fed by
UnrealBuildTool's own compile database), the Unreal type, `b`-prefix and include-order rules, the engine's asset validation,
and the docs index. Installed by `lint.py install unreal`; see `lint/README.md` for the model (managed, seed, fragment).

## Files

| Bundle file | Installed as | Kind | Does |
|---|---|---|---|
| `clang-format` | `.clang-format` | managed | Epic's style: tabs, Allman braces, no column limit, the Unreal macros |
| `clang-tidy` | `.clang-tidy` | managed | the check set, `WarningsAsErrors: '*'`, Epic's PascalCase naming |
| `check.d/unreal.sh` | `.lint/check.d/unreal.sh` | managed | what `.lint/check.sh` runs: `tools/lint.sh --all format includes names` (needs no engine), and tidy and analyze on the changed sources where a compile database already exists (never under `CI=true`; reported NOT RUN when there is none) |
| `editorconfig` | `.editorconfig` (fragment) | fragment | tabs, four wide, for C++, C# build files and the `.uproject` and `.uplugin` descriptors the editor writes with tabs |
| `lint.sh` | `tools/lint.sh` | seed | the runner: `format includes names tidy analyze assets docs`, report-only; `--all`, `--changed`, `--refresh-db`, `--no-cache`, `--print-db` |
| `lint_job.sh` | `tools/lint_job.sh` | seed | one clang-tidy job of the queue (a file of its own, because `systemd-run` expands `$VAR` in an inline script) |
| `lint_sources.py`, `lint_sources_test.py` | `tools/` | seed | the header dependency graph, the changed-source selection and the clean-source cache keys, with their test |
| `clang-tidy-tests` | `Source/<Name>Tests/.clang-tidy` | seed | the test module's override: `InheritParentConfig: true`, magic numbers off |
| `lint-rules.md` | `docs/lint-rules.md` | seed | why each rule is there, its source, what was left out, how the runner is fast |
| `tools/docs_index.py` (from `skills/project-docs/scripts/`) | `tools/docs_index.py` | seed | writes and checks `docs/INDEX.md`; the `docs` check runs it |
| `gitattributes` | `.gitattributes` | seed | LF line endings, language-aware diffs and Git LFS for Unreal packages and binary media (run `git lfs install` once per clone) |

The runner needs `bash`, `git`, `python3`, `perl`, `rsync`, `flock`, `clang-format` and `clang-tidy` (23 or newer; the configs
were verified with 23.1.3), and for `tidy`, `analyze` and `assets` an Unreal Engine checkout (Linux). `systemd-run --user` caps
memory when there is a user session; without one the jobs just run.

## What to adapt

- **The engine**: `UE_ROOT` (default `$HOME/UnrealEngine`). Nothing in the bundle names an engine version.
- **Scratch**: `<PREFIX>_SCRATCH` (default: `$RUNNER_TEMP`, else `$TMPDIR`, else `tmp/` in the repository, which must be
  git-ignored). The compile database, the mirror of the project UBT builds from, logs and caches go there.
- **Memory and parallelism**: `LINT_MEMORY_CAP` (24G, the database build and the editor), `LINT_QUEUE_MEMORY_CAP` (32G, the
  clang-tidy queue), `LINT_JOBS` (every hardware thread), `LINT_CPU_WEIGHT` (20).
- **The changed scope** is measured from `LINT_BASE`, default the repository's default branch (`origin/HEAD`, else `origin/main`,
  `origin/master`, `main`, `master`).
- **Third-party content** the asset check must skip: `LINT_ASSET_EXCLUDES="/Game/ThirdParty /Game/Marketplace"`.
- **Project rules** go into the seeds, not the managed files: a banned class or a naming rule is one more `fail` in the perl
  block of `tools/lint.sh`; a check you turn off for one module goes into that module's `.clang-tidy`
  (`InheritParentConfig: true`); the `*Tests` override is the example.
- **The engine side** (warning levels in `Build.cs`, `DefaultEditor.ini`, optional asset validators) is in `docs/lint-rules.md`
  section 4 and 5; the bundle does not touch the project's engine files.
- **Python** in an Unreal project (editor scripts, tools) is the `python` bundle's job: install it too. This bundle ships no
  `ruff.toml` and the runner has no python check.
- **The CI job** runs `.lint/check.sh` (or `tools/lint.sh --all format includes names` directly) on a host with clang-format 23;
  it needs no engine. Pin the clang version in CI to the one the configs were verified with.
- After installing, run `python3 tools/docs_index.py` once and give each doc under `docs/` its `summary`, `status` and `area`
  front matter, or remove the `docs` check from the default list in `tools/lint.sh`.
- The test module is assumed to be `Source/<Name>Tests`; move `.clang-tidy` if it is named otherwise.

## Disabled checks and why

Every one is also commented in `.clang-tidy`. (assumed) marks a reason nobody recorded when the set was chosen: the usual one for Unreal code, not measured here.

| Check | Reason |
|---|---|
| `bugprone-easily-swappable-parameters` | (assumed) Fires on every function with two parameters of one type, which Unreal APIs are full of. |
| `bugprone-exception-escape` | Unreal builds without exceptions. |
| `bugprone-narrowing-conversions` | Covered, with the Unreal-specific levels, by the compiler flags `lint.sh` adds (`-Wimplicit-float-conversion`, `-Wshorten-64-to-32`), which `clang-diagnostic-*` reports. |
| `bugprone-reserved-identifier` | (assumed) Engine macros and UHT output use reserved patterns. |
| `bugprone-unchecked-optional-access` | (assumed) Unreal uses `TOptional`, not `std::optional`; the check only knows the latter. |
| `bugprone-macro-parentheses` | (assumed) Fires inside engine and reflection macros. |
| `bugprone-signed-bitwise` | New in clang-tidy 23; fires inside `GENERATED_BODY` in every UCLASS header. |
| `bugprone-derived-method-shadowing-base-method`, `bugprone-throwing-static-initialization` | New and noisy: fire on every `GENERATED_BODY` and `FName` static. |
| `clang-analyzer-optin.performance.Padding` | (assumed) Struct padding advice that reflected types cannot act on. |
| `performance-enum-size` | (assumed) `enum class : uint8` is Unreal's reflection requirement, not a size choice. |
| `performance-no-int-to-ptr` | (assumed) Handle types. |
| not enabled: `modernize-use-override` | Strips `virtual` from `virtual ... override`, which Epic's standard requires together. |
| not enabled: `modernize-avoid-c-arrays`, `-use-nodiscard`, `-use-noexcept`, smart-pointer checks, `google-explicit-constructor` | Contradict Epic's idiom (`UE_ARRAY_COUNT`, `TUniquePtr`, no exceptions) or fire only inside `GENERATED_BODY`. |
| not enabled: `performance-use-std-move`, `modernize-use-std-*`, `misc-include-cleaner`, `misc-multiple-inheritance`, `readability-implicit-bool-conversion`, `cppcoreguidelines-missing-std-forward`, `-rvalue-reference-param-not-moved` | Unreal has MoveTemp and its own containers, CoreMinimal.h and the PCH, UINTERFACE multiple inheritance, pointer tests, and Forward. |
| clang-format `SortIncludes`, `InsertBraces`, a column limit | A sort breaks "own header first, `.generated.h` last"; `InsertBraces` rewrites code; Epic sets no limit. |
| the `python` check of the older bundle | Python is the python bundle's. |
| `check_art_sources.py` of the older bundle | It enforced one project's art pipeline (Blender exporters, provenance files), not a lint rule. |

## Audit, 2026-11-17

Against the [clang-tidy check list](https://clang.llvm.org/extra/clang-tidy/checks/list.html) and
[clang-format style options](https://clang.llvm.org/docs/ClangFormatStyleOptions.html) for LLVM 23.1.3 (the version the
configs run with here): the check set is `bugprone-*`, `clang-analyzer-*`, `performance-*`, `clang-diagnostic-*` and
named `cppcoreguidelines`, `misc`, `modernize` and `readability` checks, `WarningsAsErrors: '*'`, and every check left
out of those groups is listed with its reason above. **Not raised in this audit:** the remaining `misc-*`,
`readability-*`, `cert-*` and `hicpp-*` checks, because their effect on Unreal code (reflection macros, `TArray` and
`FString` instead of the standard containers, `GENERATED_BODY`) can only be measured on an engine checkout, which this
repository does not have; each is a candidate for the first project that runs `tools/lint.sh tidy` and records the
findings per check. The clang-format file has no option left that makes it stricter: `ColumnLimit: 0`, `SortIncludes: Never`
and `InsertBraces` are off for the reasons in the table above.

## Sources

- Epic's C++ coding standard: https://dev.epicgames.com/documentation/en-us/unreal-engine/epic-cplusplus-coding-standard-for-unreal-engine
- Epic's asset naming conventions: https://dev.epicgames.com/documentation/en-us/unreal-engine/recommended-asset-naming-conventions-in-unreal-engine-projects
- The engine's own `Engine/Source/Runtime/CorePreciseFP/.clang-format` (the one repo file with the Unreal macros)
- clang-format options: https://clang.llvm.org/docs/ClangFormatStyleOptions.html
- clang-tidy checks: https://clang.llvm.org/extra/clang-tidy/checks/list.html
- clang-tidy 23 release notes: https://releases.llvm.org/23.1.0/tools/clang/tools/extra/docs/ReleaseNotes.html
- clang-format 23 release notes: https://releases.llvm.org/23.1.0/tools/clang/docs/ReleaseNotes.html
- LLVM issues behind the `-isystem` database: https://github.com/llvm/llvm-project/issues/128150 and https://github.com/llvm/llvm-project/issues/151035
- UnrealBuildTool `-Mode=GenerateClangDatabase`, `ModuleRules`, `TargetRules`: the engine's `Engine/Source/Programs/UnrealBuildTool`
- DataValidation: the engine's `Engine/Plugins/Editor/DataValidation`

## Verified, and not

Verified without an engine: the configs parse and format a fixture (clang-format and clang-tidy 23.1.3), the perl checks, the
changed scope, the `--print-db` and failure paths, the header graph, the keys, and the `check.d` script (`bash tests/lint-unreal-unity-guard.sh`).
Not run anywhere in this repository: the compile-database build, `tidy`, `analyze` and `assets` against a real engine; they are
the design of a real project's runner, carried over with its project names removed and its memory cap and plugin copy generalised.
