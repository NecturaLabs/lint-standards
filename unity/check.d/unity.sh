# shellcheck shell=bash
# Managed by lint-standards unity. Do not edit; update with: lint.py sync.
# The cheap Unity checks of .lint/check.sh, sourced from the repository root with lib.sh loaded: `dotnet format` in verify
# mode (whitespace, code style and analyzers, as .editorconfig and dotnet/Directory.Build.props set them) and `dotnet build`
# of the engine-free assemblies, which Directory.Build.props turns into warnings as errors. The targets are the solution
# under dotnet/ when there is one, else every project directly under dotnet/<name>/ (the engine-free assemblies and the test
# project that references them). Unity's own generated projects at the root need the editor and are never built here.
# The Unity editor steps (EditMode tests, player build, smoke boot) stay in scripts/check.sh.

if ! unity_dotnet=$(lint_tool dotnet); then
  lint_not_run "unity: dotnet format" "dotnet"
  lint_not_run "unity: dotnet build" "dotnet"
else
  mapfile -d '' -t unity_targets < <(lint_files 'dotnet/*.sln' 'dotnet/*.slnx')
  [[ ${#unity_targets[@]} -gt 0 ]] || mapfile -d '' -t unity_targets < <(lint_files 'dotnet/*/*.csproj')
  if [[ ${#unity_targets[@]} -eq 0 ]]; then
    lint_not_run "unity: dotnet format" "a solution or project under dotnet/"
    lint_not_run "unity: dotnet build" "a solution or project under dotnet/"
  else
    for unity_target in "${unity_targets[@]}"; do
      lint_step "unity: dotnet format (${unity_target})" env DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 "${unity_dotnet}" format "${unity_target}" --verify-no-changes
      lint_step "unity: dotnet build (${unity_target})" env DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 "${unity_dotnet}" build "${unity_target}" -c Release --nologo
    done
  fi
fi
