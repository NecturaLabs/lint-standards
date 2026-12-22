---
summary: Why each C++ and asset lint rule is there, where it comes from, what was left out and how tools/lint.sh runs.
status: current
area: tools
---
# Lint for C++ and assets

Seeded by lint-standards `unreal`; from here it is the project's own record: when a rule changes, change this file in
the same commit. `tools/lint.sh` is report-only: nothing is rewritten, and findings are fixed, not suppressed.

Verified on 2026-11-17: clang-format and clang-tidy 23.1.3 parse the shipped configs (`clang-format --dump-config`,
`clang-tidy --verify-config`); every engine symbol named below (by name, never by line) exists in the UnrealBuildTool,
DataValidation and engine sources of 5.8.4 and 5.9.0-preview-1. The rules were derived on 5.8 and are not tied to one release.

## 1. What runs

| Area | Chosen | Why |
|---|---|---|
| Format | `clang-format` with `.clang-format` (Epic's coding standard: tabs, Allman, no column limit) | The engine ships no repo-wide file, only module-local ones (`Engine/Source/Runtime/CorePreciseFP/.clang-format` carries the Unreal macros; ours is derived from it). |
| Static analysis | `clang-tidy` with `.clang-tidy`, fed by UnrealBuildTool's own compile database (`-Mode=GenerateClangDatabase`), plus the Clang Static Analyzer (clang-tidy's `clang-analyzer-*`) on a second database | UBT gives the exact includes and defines; the engine has no clang-tidy binary (its toolchain holds clang, lld and llvm tools only). |
| Compiler strictness | Per-module `bWarningsAsErrors` and `DeprecationWarningLevel = Error` in the `Build.cs` files; the other levels are applied by `tools/lint.sh` to `Source/` only (section 4) | UBT always passes `-Werror` and the engine's own headers trip the other levels, so they cannot fail the normal build. |
| Unreal prefixes, include order | A perl check inside `tools/lint.sh` (`names`, `includes`) | `readability-identifier-naming` takes one prefix per kind and has no per-base-class rule, so it cannot say "UObject-derived is `U`, AActor-derived is `A`, `bool` is `b`". |
| Assets and Blueprints | Epic's `DataValidation` plugin (`-run=DataValidation`), or a project commandlet named `UAssetLintCommandlet` when `Source/` has one | Epic ships no asset-naming or Blueprint-lint plugin; `DataValidation` is the framework Epic itself extends. |
| Docs | `tools/docs_index.py --check` | A stale `docs/INDEX.md` or a doc without `summary`, `status` and `area` front matter (or, where a tool owns its header, a `<!-- summary: ... -->` comment) fails (project-docs skill). |

## 2. The rules, their source, and what covers them

| Rule | Source | Covered by |
|---|---|---|
| Tabs, width 4; braces on their own line; no column limit | Epic's C++ coding standard ("Use tabs for whitespace at the beginning of a line", braces on a new line; it sets no line length) | `.clang-format`: `UseTab`, `BreakBeforeBraces: Custom`, `ColumnLimit: 0` |
| Keep `virtual` and `override` together | Same page: both keywords are required | `modernize-use-override` is off because it strips the `virtual`; `-Winconsistent-missing-override` covers a missing `override` |
| `nullptr`, `enum class`, no shadowing, `b` for bool, T/U/A/S/I/F/E prefixes, `#pragma once`, fine-grained includes, named constants over anonymous literals | Same page | `names`, `includes`, `modernize-use-nullptr`, `readability-magic-numbers`; shadowing is an error already from `BuildSettingsVersion.V2` up |
| C++20 | Same page; `BuildSettingsVersion.V4` | `.clang-format` `Standard: c++20`; keep the targets on the latest `BuildSettingsVersion` and `EngineIncludeOrderVersion` (V7 also turns on `ReturnType`, `Dangling` and `UnreachableCode` as errors) |
| Own header first, `.generated.h` last | UBT's `bEnforceIWYU` ("checks that source files include their matching header first"); UnrealHeaderTool requires `.generated.h` last. The Epic page states neither | `includes`. `SortIncludes: Never`, because a sort cannot keep these two |
| Asset prefixes `[Prefix]_[Name]_[Descriptor]_[Variant]` | Epic's "Recommended Asset Naming Conventions": BP_, WBP_, ABP_, M_, MI_, SM_, SK_, SKEL_, PHYS_, PM_, T_, DT_, CT_, E_, F_ (structure), FXS_/FXE_/FXF_, AS_/AM_/BS_, LS_ | A project validator (section 5). The page lists no prefix for sounds, fonts, levels, data assets, input assets or StateTree: a project chooses those and marks them as its own |
| The native analyzer | UBT's `StaticAnalyzer` target option runs `clang --analyze` | `lint.sh analyze` runs clang-tidy's `clang-analyzer-*`, a superset of UBT's default checkers |

### The tidy check set, and clang-tidy 23

`.clang-tidy` starts from `-*` and turns on `clang-diagnostic-*` (the compiler warnings of section 4; without it they are never
reported), `bugprone-*`, `clang-analyzer-*`, `performance-*` and a hand-picked set of `cppcoreguidelines`, `misc`, `modernize` and
`readability` checks. Each check that is off says why in the file. Checked against the clang-tidy 23 release notes:

- New in 23 and arriving with `bugprone-*` (kept): `bugprone-assignment-in-selection-statement`, `-missing-end-comparison`,
  `-unsafe-to-allow-exceptions` (quiet on a small `-fno-exceptions` sample; not run on an Unreal tree here).
- `bugprone-signed-bitwise` is off: it fires inside the engine's `GENERATED_BODY` in every UCLASS header.
- `bugprone-throwing-static-initialization` and `bugprone-derived-method-shadowing-base-method` are off: they fire on every
  `GENERATED_BODY` and `FName` static.
- `misc-static-initialization-cycle` (new in 23) is on: a cyclic initialisation of namespace-scope statics is a real start-up
  bug; it fires on a two-variable cycle in a sample, and has not been run on an Unreal tree here.
- Not added, because Unreal has its own idiom: `performance-use-std-move` and the `modernize-use-std-*` checks (MoveTemp, its
  containers and strings), `misc-include-cleaner` (fights CoreMinimal.h and the PCH), `misc-multiple-inheritance` (UINTERFACE),
  `readability-implicit-bool-conversion` (pointer tests), `cppcoreguidelines-missing-std-forward` and
  `-rvalue-reference-param-not-moved` (Forward and MoveTemp are not recognised).
- `misc-const-correctness.AnalyzeParameters` is a new option that defaults to true in 23; the shipped set keeps the default.
- clang-format 23 deprecates `BinPackArguments` and `BinPackParameters` for `PackArguments` and `PackParameters`; both were the
  base style's default, so the lines are gone. `Cpp11BracedListStyle: false` is spelled `Block`.

## 3. Rejected

| Option | Reason |
|---|---|
| `-StrictIncludes` | Does not exist in UnrealBuildTool. The no-PCH, non-unity compile of the database finds missing includes, and `bEnforceIWYU` is on by default. |
| `-Mode=IWYU` | Epic's include rewriter. It builds the engine chain with its own toolchain and is meant for `-Write`; too heavy for a routine check. |
| UBT `-StaticAnalyzer=Clang` as the runner | It compiles in a separate `Analyze` intermediate environment. The identical analysis runs per file from the database instead. |
| MSVC analyzers, PVS-Studio, `bStaticAnalyzerExtensions`, `StaticAnalyzerRulesets` | Windows only; this bundle is Linux-first. |
| Target-level `bWarningsAsErrors` | Applies to engine modules too. Module-level only. |
| clang-format `SortIncludes`, `InsertBraces`, a column limit | Sorting breaks "own header first, generated last"; `InsertBraces` rewrites code (the clang docs warn); Epic sets no limit. |
| `modernize-use-override`, `modernize-avoid-c-arrays`, `modernize-use-nodiscard`, `modernize-use-noexcept`, smart-pointer checks, `google-explicit-constructor` | Contradict Epic's standard or the Unreal idiom (`virtual ... override`, `UE_ARRAY_COUNT`, `TUniquePtr`, no exceptions) or fire only inside `GENERATED_BODY`. |
| Python validators (`unreal.EditorValidatorBase`) | `PythonScriptPlugin` is Beta; C++ is the rule carrier. |
| `cppcheck`, `include-what-you-use` binaries | Not Unreal-aware, and the NoPCH compile already finds the missing includes. |

## 4. Settings the project makes in its own files

These are not managed by the bundle: they are engine-side and belong in the project's `Build.cs`, `Target.cs` and `Config/`.

- **`*.Build.cs` of each game module** (after `PCHUsage`):
  `bWarningsAsErrors = true;` and `CppCompileWarningSettings.DeprecationWarningLevel = WarningLevel.Error;`. The five other levels
  (`UnsafeTypeCast`, `Unused`, `Shorten64To32`, `SwitchUnhandledEnumerator`, `InconsistentMissingOverride`) cannot all be `Error`
  in a module that includes engine headers such as EnhancedInput, Niagara, CommonUI or Core: they fail on the engine's own code.
  Measured on one real project; try them on yours first. `tools/lint.sh` appends them as clang flags to the compile database and
  reports them for `Source/` only, so they fail the lint run, not the build.
- **Targets**: the latest `BuildSettingsVersion` and `EngineIncludeOrderVersion`; consider `bWarnAboutMonolithicHeadersIncluded`
  and `NativePointerMemberBehaviorOverride` (both exist in the engine's TargetRules).
- **`Config/DefaultEditor.ini`**: `[/Script/DataValidation.EditorValidatorSubsystem]` takes `+ExcludedDirectories=(Path="/Game/<ThirdParty>")`
  for content the project does not own (`lint.sh` passes the paths of `LINT_ASSET_EXCLUDES` the same way), and
  `[/Script/DataValidation.DataValidationSettings]` `bValidateOnSave=True`.
- **The editor module** depends on `DataValidation` and `DeveloperSettings` if it adds validators.

## 5. Optional project validators

The engine's `-run=DataValidation` commandlet returns success whatever it found (`ProcessValidationResults` of the base class), so
`lint.sh assets` reads its log for `LogContentValidation`, `LogDataValidation`, `LogAssetLint` and `AssetCheck` errors and warnings
and requires the "Validated asset counts" line. A project that wants a failing exit code adds, in its editor module:

- `UAssetLintCommandlet : UDataValidationCommandlet`, run as `-run=AssetLint`, setting `bCaptureWarningsDuringValidationAsErrors`
  and returning non-zero on any error or warning. `lint.sh assets` uses it when a source file declares the class.
- `UAssetNamingValidator : UEditorValidatorBase` with the prefix rules as config data (`UDeveloperSettings`), so no prefix is in
  code. An asset takes the rule of its nearest class; an asset class with no rule fails, which forces a decision for every new
  asset type. Rule class paths are `/Script/<Module>.<Class>`; the structure rule is `/Script/CoreUObject.UserDefinedStruct`.
- `UBlueprintCompileValidator`: compiles each Blueprint in memory (`FKismetEditorUtilities::CompileBlueprint`, `SkipSave`) and
  turns the compiler messages into asset errors and warnings.

Limits: a Blueprint interface or a gameplay-ability Blueprint is a `UBlueprint` and gets `BP_`; the check cannot tell them apart.
Blueprint graph content (logic that belongs in C++) has no automated check; it stays a review item. The project's validators need
a build before `lint.sh assets` can use them, because the commandlet loads the built editor module.

## 6. Commands

```
tools/lint.sh                         # format includes names tidy analyze docs, on the files changed since the default branch
tools/lint.sh --all                   # same, every file
tools/lint.sh --all format includes names   # the CI subset: no engine, no compile database
tools/lint.sh --all tidy              # one check (tidy no longer runs the analyzer checks; analyze does)
tools/lint.sh all                     # everything including assets (the editor binaries must be built)
tools/lint.sh --no-cache --all        # every source, ignoring the clean results of earlier runs
tools/lint.sh --refresh-db tidy       # rebuild the compile database (also automatic after a build-file or header change, or a source add or remove)
UE_ROOT=/other/engine tools/lint.sh   # another engine
LINT_JOBS=4 tools/lint.sh             # parallelism (default: every hardware thread)
```

Raw equivalents: `clang-format --dry-run -Werror <files>`; `clang-tidy -p <db> <file.cpp>`; the database is
`Build.sh -Mode=GenerateClangDatabase -project=<uproject> <EditorTarget> Linux Development -OutputDir=<dir> "-Include=.../Source/..." -waitmutex`;
the assets run is `UnrealEditor-Cmd <uproject> -run=AssetLint -unattended -nullrhi -nosound -NoShaderCompile -stdout -abslog=<log>`.
Heavy jobs run under `systemd-run --user --scope` with a memory cap (`LINT_MEMORY_CAP`, `LINT_QUEUE_MEMORY_CAP`) and a low CPU weight.

## 7. How the speed was won (keep it when editing `lint.sh`)

- **Changed scope.** The files changed since the branch left the default branch (`git merge-base`, committed or not) plus untracked
  ones. A change to a `.uproject`, `*.Target.cs` or `*.Build.cs` checks every source, because the engine, plugins and module rules
  reach all of them.
- **A header dependency graph** (`lint_sources.py build`, from the compiler's `-MM -MF -` output): a changed `.cpp` is checked
  directly, a changed header selects the sources that include it, directly or transitively. A rebuild reruns the compiler only for
  sources whose file, recorded headers or command (response files compared by content) changed. A selector or graph failure fails the
  run rather than silently checking nothing.
- **Two compile databases.** UBT passes the engine's include paths as `-I`, so clang-tidy's matchers walk every engine header and
  `HeaderFilterRegex` only hides the output afterwards. The tidy database passes them as `-isystem` (clang-tidy 21 and later skip
  system-header nodes: LLVM issues 128150 and 151035); no project header shares a name with an engine one, so the search finds the
  same files. The analyzer database keeps `-I`: its MallocChecker assumes a function declared in a system header never takes
  ownership of a pointer, so `-isystem` reports a false leak at every engine call that adopts a `new` object.
- **One queue.** `tidy` and `analyze` run as one `xargs -P` queue over the selected sources, slowest first by the times of the last
  run, so the run does not end on a few stragglers. The queue is `tools/lint_job.sh`, a file of its own: `systemd-run` expands `$VAR`
  in its arguments and empties an inline `bash -c` script.
- **A source that does not compile** without the PCH fails the run: its errors point into engine headers the `Source/` filter
  drops, so nothing would check it. Usually an include the build's shared PCH hides.
- **Result cache.** Each source gets a content key per mode (`lint_sources.py keys`): its source and the project headers in the
  graph, its compile command with every response file by content, and the shared files (clang-tidy version, `.clang-tidy`,
  `lint.sh`, `lint_sources.py`, the engine's `Build.version`, the project plugins' sources). A clean check records its key and a later
  run skips it while the key matches. `--no-cache` checks everything. Engine headers are keyed by the engine version alone: an
  engine edited in place without a version change needs `--no-cache`.
- **Not adopted**: a PCH for tidy (about another 25 percent, with per-module plumbing), `clang-tidy-diff` (still analyzes the whole
  file), `run-clang-tidy` (same parallelism).

## 8. Hazards and unconfirmed

- **UBT writes into the project's `Intermediate/`.** A manual `GenerateClangDatabase` run on the real project overwrites its response
  files with NoPCH versions and invalidates the next build. `lint.sh` builds the database from a mirror under the scratch folder and
  maps paths back, so the project's `Intermediate/` is never written.
- **clang-tidy newer than the engine's clang.** The database drops the engine toolchain's builtin include directory so the system
  clang's own headers win; if the system package moves, run `--refresh-db`. Findings come from a NoPCH, non-unity parse; the shipped
  build uses shared PCHs.
- **The failure text of a failing asset is unverified** in this bundle (the log patterns of `lint.sh assets` come from the engine's
  category names); a project `UAssetLintCommandlet` removes the doubt by logging each failure itself and failing the exit code.
- Not verified on an Unreal tree here: the whole of `lint.sh tidy`, `analyze` and `assets` (they need a built engine and a project);
  the configs, the perl checks, format, the header graph, the cache keys, the changed scope and the queue's failure propagation are
  covered by tests that need no engine.
