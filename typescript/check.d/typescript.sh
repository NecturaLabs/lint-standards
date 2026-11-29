# Managed by lint-standards typescript. Do not edit; project changes go in <package>/biome.json and <package>/tsconfig.json. Update with: lint.py sync.
# shellcheck shell=bash
# Sourced by .lint/check.sh from the repository root, after .lint/lib.sh. Never exits. For each package
# in LINT_PACKAGES: `biome ci` (lint, format and import order) and `tsc --noEmit`. The tools come from
# the package's node_modules/.bin, then PATH, then LINT_BIOME and LINT_TSC.

# biome.json is looked up from the working directory. --error-on-warnings also fails the rules of a
# framework domain that a project switched on (they default to warn); --no-errors-on-unmatched keeps
# a package without JS or JSON files from failing.
lint_biome() { (cd "$1" && "$2" ci --error-on-warnings --no-errors-on-unmatched .); }
lint_tsc() { (cd "$1" && "$2" --noEmit --project tsconfig.json); }

for pkg in "${LINT_PACKAGES[@]:-.}"; do
  label="typescript"
  [[ ${pkg} == . ]] || label="typescript(${pkg})"

  if biome=$(lint_tool biome "${pkg}"); then
    lint_step "${label}: biome" lint_biome "${pkg}" "${biome}"
  else
    lint_not_run "${label}: biome" biome
  fi

  if tsc=$(lint_tool tsc "${pkg}"); then
    lint_step "${label}: tsc" lint_tsc "${pkg}" "${tsc}"
  else
    lint_not_run "${label}: tsc" tsc
  fi
done
