#!/usr/bin/env bash
# Usage: tools/check.sh
#
# The local part of CI: the managed lint runner (.lint/check.sh: rustfmt, clippy with warnings
# denied, the lint-table check, shellcheck and the other recorded bundles), then this project's own
# source checks, the full test suite and cargo-deny. Run it before every commit; it must pass before
# a change is considered done. Exit 3 means everything that ran passed but a tool was missing.
set -euo pipefail

cd "$(dirname "$0")/.."

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

missing=0
step ".lint/check.sh"
lint_status=0
.lint/check.sh || lint_status=$?
case ${lint_status} in
  0) ;;
  3) missing=1 ;;
  *) exit "${lint_status}" ;;
esac

# Source checks installed beside this script; each one that has a self-test runs it first, and a
# failing self-test stops the run.
for check in check-source-headers check-numeric-literals check-ui-colors check-docs; do
  if [[ -f "tools/${check}.py" ]]; then
    step "tools/${check}.py"
    if grep -q '"--selftest"' "tools/${check}.py"; then python3 "tools/${check}.py" --selftest; fi
    python3 "tools/${check}.py"
  fi
done

step "cargo test --workspace"
# The tests may run git. Give them the identity CI uses and nothing else, so the user's own git
# configuration (signing, hooks paths, aliases, default branch, autocrlf) cannot change results.
test_gitconfig="$(mktemp "${TMPDIR:-/tmp}/check-gitconfig.XXXXXX")"
trap 'rm -f "$test_gitconfig"' EXIT
git config --file "${test_gitconfig}" user.name "CI"
git config --file "${test_gitconfig}" user.email "ci@example.invalid"
git config --file "${test_gitconfig}" init.defaultBranch main
# Every test binary runs even after one fails, so one run reports every failure, as in CI.
GIT_CONFIG_GLOBAL="${test_gitconfig}" GIT_CONFIG_NOSYSTEM=1 cargo test --workspace --locked --no-fail-fast

if command -v cargo-deny >/dev/null; then
  step "cargo deny check"
  cargo deny check
elif [[ ${CI:-} == true ]]; then
  printf 'cargo-deny is not installed and CI=true\n' >&2
  exit 1
else
  printf '(cargo-deny not installed; CI runs it)\n'
  missing=1
fi

if [[ ${missing} -eq 1 ]]; then
  printf '\n\033[1;33mAll checks that ran passed; a tool was missing (see above).\033[0m\n'
  exit 3
fi
printf '\n\033[1;32mAll checks passed.\033[0m\n'
