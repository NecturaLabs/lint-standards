# shellcheck shell=bash
# Managed by lint-standards unreal. Do not edit; update with: lint.py sync.
# Unreal C++ steps of .lint/check.sh, sourced from the repository root with lib.sh loaded. It runs the subset CI can run
# (no engine, no compile database): clang-format, the include-order check and the Unreal name-prefix check on every C++
# file. The compile-database steps, clang-tidy and the analyzer, run only where a database already exists, and never
# under CI. The asset check needs the editor and stays a manual `tools/lint.sh assets`.

if [[ ! -f tools/lint.sh ]]; then
  lint_not_run "unreal: format, includes, names" "tools/lint.sh"
else
  if ! clang_format=$(lint_tool clang-format); then
    lint_not_run "unreal: format, includes, names" "clang-format"
  elif ! lint_tool perl >/dev/null; then
    lint_not_run "unreal: format, includes, names" "perl"
  else
    # lint.sh calls the tools by name, so a LINT_CLANG_FORMAT install is put first on its PATH.
    lint_step "unreal: format, includes, names" env "PATH=$(dirname "${clang_format}"):${PATH}" bash tools/lint.sh --all format includes names
  fi

  # tidy and analyze run the engine's build tool for the database and then clang-tidy over the changed sources. CI has
  # neither the engine nor the time, so it skips them without a record; locally a missing database is reported.
  if [[ ${CI:-} != true ]]; then
    if [[ -f "$(bash tools/lint.sh --print-db)" ]] && lint_tool clang-tidy >/dev/null; then
      lint_step "unreal: tidy, analyze (changed sources)" bash tools/lint.sh tidy analyze
    else
      lint_not_run "unreal: tidy, analyze" "compile database or clang-tidy"
    fi
  fi
fi
