# lint/unity

Lint for a Unity C# project. The code Unity compiles is only checked by Unity, so the rules that matter are enforced on the
**engine-free assemblies**: the plain C# projects under `dotnet/` that compile the same sources outside the editor, with warnings
as errors, nullable references, every compiler warning and every .NET analyzer rule. Installed by `lint.py install unity`; see
`lint/README.md` for the model (managed, seed, fragment).

## Files

| Bundle file | Installed as | Kind | Does |
|---|---|---|---|
| `Directory.Build.props` | `dotnet/Directory.Build.props` | managed | C# 9 (what Unity compiles), nullable, `WarningLevel` 9999, strict compiler mode, warnings as errors, code style on build, `AnalysisLevel` `latest-all`, NuGet audit of the whole graph |
| `check.d/unity.sh` | `.lint/check.d/unity.sh` | managed | what `.lint/check.sh` runs: `dotnet format --verify-no-changes` and `dotnet build` of the solution under `dotnet/`, else of each project directly under `dotnet/<name>/`; NOT RUN when `dotnet` or a target is missing |
| `editorconfig` | `.editorconfig` (fragment) | fragment | the C# section: style, naming, extra IDE rules, and the analyzer severities turned off with their reasons (the universal whitespace rules are in the common part) |
| `check.sh` | `scripts/check.sh` | seed | the one command: `.lint/check.sh`, project rules, dotnet tests, Unity EditMode tests, the Linux player build and a smoke boot. Needs the Unity editor (pinned from `ProjectSettings/ProjectVersion.txt`) |
| `check_project.py`, `test_check_project.py` | `scripts/` | seed | project rules no stock tool enforces (file headers, assembly boundaries, magic numbers, comments on ignore rules, LFS coverage, file length), with their test |

## What to adapt

- **The assembly map** in `scripts/check_project.py`: `ENGINE_FREE` and `ALLOWED_REFERENCES` are an example architecture
  (`<Name>.Core`, `.Protocol`, `.Server`, `.Session`, `.Settings`, `.Client`, `.UI`: the client never sees the server). Rename,
  remove or add assemblies to match yours; `CODE_ROOTS` and the size limits are at the top.
- **The engine-free projects**: `dotnet/<Name>.<Assembly>/<Name>.<Assembly>.csproj` compiling `$(AssetsRoot)Scripts/<Assembly>/**/*.cs`
  with `EnableDefaultCompileItems` off (the managed props set it), and `dotnet/<Name>.Tests/<Name>.Tests.csproj` that runs
  the tests under `Assets/Tests` with NUnit 3, the version Unity's Test Framework ships. `scripts/check.sh` runs that test project.
- **The editor method** `<Name>.Editor.BuildPlayer.Linux` that `check.sh` calls: write it; it reads the output folder from
  `<PREFIX>_BUILD_DIR` and builds the Linux player. The smoke boot waits for the log lines `<PREFIX>_READY` and `<PREFIX>_UI`.
- **A sub-folder's own settings** (a test project that needs a different `TargetFramework`, an assembly that must target
  `net10.0`): a `Directory.Build.props` in that folder importing the managed one first:
  `<Import Project="$([MSBuild]::GetPathOfFileAbove('Directory.Build.props', '$(MSBuildThisFileDirectory)../'))" />`.
- **More analyzer exceptions** go below the managed fragment in a nested `.editorconfig` (no `root = true`) next to the code they
  concern, each with its reason, never as a `#pragma warning disable` without one.
- **`AnalysisLevel`**: `latest-all` follows the SDK, so a new SDK can add a warning that fails the build. To freeze the rule set,
  override it in a sub-folder props with the SDK's version, for example `10.0-all`, and raise it on purpose.
- `LangVersion` 9.0 is the C# version Unity's own generated projects use; raise it only if the editor's does.
- Two Unity-specific limits: `IDE0005` (unused usings) is not enabled, because on build it needs `GenerateDocumentationFile`,
  which would add a warning for every public member without an XML comment; and the Unity-generated `.csproj` at the repository
  root are never built by the checks (they need the editor).

## Disabled checks and why

All are in the `editorconfig` fragment, each with its reason above it. `latest-all` turns every CA rule on as a build warning; these
are off. The first ten are library-design rules (the Framework Design Guidelines) that fired on a real project's engine-free
assemblies and that game code breaks on purpose. The other three are not tested here: they are known idioms of Unity code.

| Rule | Off because |
|---|---|
| CA1515 | the assemblies are referenced across assembly definitions and by test projects, so their types must be public |
| CA1062 | nullable reference types are on; a runtime check on every public entry point would cost on hot paths and repeat the compiler |
| CA1815 | plain-data structs get Equals and operators where they are keyed or compared, not on every struct |
| CA1028 | enums use byte or ushort for the wire format and memory layout |
| CA2225 | math types are used through operators; named alternates would duplicate them |
| CA1002, CA1819 | hot simulation APIs take and return `List<T>` and arrays so they do not allocate and copy per frame |
| CA1030 | a method named Fire or Raise is a command, not the raiser of an event |
| CA1003 | events use `Action` and `Func`, as Unity's APIs do |
| CA1724 | a type may share a name with a class library namespace; it only clashes where both are imported |
| CA2007 | Unity's synchronization context runs continuations on the main thread, which game code relies on (not tested here) |
| CA1051 | serialized and inspector-visible fields are public in Unity code (not tested here) |
| CA1707, in `Assets/Tests/**` only | test names read as `Method_State_Result` (not tested here) |

On the one real project this was measured on (five engine-free assemblies and their tests), the remaining rules found: an unused private field
(CA1823, IDE0051), a `string.Contains(char)` call without a `StringComparison` (CA1307), and naming violations of its own
`.editorconfig` (IDE1006). Those are the project's to fix; they are real.

## What the settings do, and what is left off (audit 2026-11-17, .NET SDK 10.0.113)

| Setting | Value | What it does, and why |
|---|---|---|
| `TreatWarningsAsErrors` | `true` | Every warning, compiler and analyzer, fails the build ([compiler options](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/compiler-options/errors-warnings)). |
| `AnalysisLevel` | `latest-all` | Every code-quality rule at warning, on the newest rule set the SDK ships ([analysis levels](https://learn.microsoft.com/en-us/dotnet/core/project-sdk/msbuild-props#analysislevel)). |
| `EnforceCodeStyleInBuild` | `true` | The IDE (style) rules whose severity is set in `.editorconfig` run on `dotnet build`, not only in the editor. |
| `WarningLevel` 9999, `Features` `strict`, `Nullable` | on | Every compiler warning wave, the compiler's strict mode, nullable references. |
| `NuGetAudit`, `NuGetAuditMode` `all`, `NuGetAuditLevel` `low` | on (added) | Checks the whole dependency graph for known vulnerabilities, transitive packages included; for a project older than net10.0 the default is direct packages only ([auditing packages](https://learn.microsoft.com/en-us/nuget/concepts/auditing-packages), read 2026-11-17). |
| `WarningsNotAsErrors` | `NU1900` to `NU1905` | The audit's warnings stay warnings: the same page advises it for projects that set `TreatWarningsAsErrors`, so a vulnerability published tomorrow, or an unreachable audit source, does not break an unrelated build. |
| IDE rules at `warning` | `IDE0004`, `IDE0010`, `IDE0072`, `IDE0100`, `IDE0110` (added) | A redundant cast, a switch that misses enum members, a comparison with `true`, a discard that discards nothing: each reports a likely bug. Measured on a fixture assembly: `IDE0004`, `IDE0010` and `IDE0100` failed the build on a planted defect; `IDE0072` and `IDE0110` were not triggered by it. |

Left off, although stricter: `dotnet_analyzer_diagnostic.category-Style.severity = warning` (all style rules). Measured on
a clean fixture it fails the build at once: `IDE0005` asks for `GenerateDocumentationFile` (which would warn on every
public member, CS1591) and `IDE0032` asks for auto-properties, which serialized Unity fields cannot be; the style
rules that report bugs are named one by one above instead.

## Sources

- Code analysis in .NET, analysis modes and levels: https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/overview
- `AnalysisLevel`, `AnalysisMode`, `EnableNETAnalyzers`, `EnforceCodeStyleInBuild`: https://learn.microsoft.com/en-us/dotnet/core/project-sdk/msbuild-props
- Code-quality rules (CA): https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/quality-rules/
- Code-style rules (IDE): https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/style-rules/
- `dotnet format`: https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-format
- .NET runtime coding style: https://github.com/dotnet/runtime/blob/main/docs/coding-guidelines/coding-style.md
- C# compiler options (`WarningLevel`, `Features`, `LangVersion`): https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/compiler-options/errors-warnings

## Verified, and not

Verified without Unity (`bash tests/lint-unreal-unity-guard.sh`): the settings fail a fixture assembly with an unused field, a bad
name and a culture-less string call and pass a clean one, under `dotnet build` and `dotnet format --verify-no-changes`; the `check.d`
script passes and fails them and reports NOT RUN without `dotnet` or a target; `test_check_project.py` passes. Not run anywhere in this
repository: `scripts/check.sh` (it needs a Unity editor), and the settings on any project other than the one they were measured on.
