#!/usr/bin/env bash
# Installs every bundle into one throwaway project and runs `.lint/check.sh` over the shipped files with the
# tool versions named in tools/. Then breaks one file per tool, to prove that each step can fail.
#   tests/conformance.sh        needs shellcheck, shfmt, editorconfig-checker, ruff and ty on PATH, and
#                               `bun install` done in tools/
# A missing tool fails here, unlike in a project. Not covered: Rust, Unreal and .NET steps, which need a Cargo
# project, an engine and a C# project.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
sandbox=$(mktemp -d "${TMPDIR:-/tmp}/lint-conformance.XXXXXX")
trap 'rm -rf -- "${sandbox}"' EXIT
project=${sandbox}/project
failed=0

steps=(
  "common: shellcheck" "common: shfmt" "common: editorconfig"
  "python: ruff check" "python: ruff format" "python: ty"
  "typescript: biome" "typescript: tsc" "eslint: eslint"
)

mkdir -p "${project}/src"
git -C "${project}" init -q
if ! python3 -I "${root}/lint.py" install common rust python typescript eslint unreal unity \
  --target "${project}" --name "Demo App" >"${sandbox}/install.log"; then
  cat "${sandbox}/install.log"
  exit 1
fi
printf 'export {};\n' >"${project}/src/index.ts"
cp "${root}/tools/package.json" "${project}/package.json"
ln -s "${root}/tools/node_modules" "${project}/node_modules"
printf '/node_modules\n' >>"${project}/.git/info/exclude"
# Only the bundles whose steps need nothing but files.
printf 'version\t0\nname\tDemo App\n' >"${project}/.lint/bundles"
printf 'bundle\t%s\n' common python typescript eslint >>"${project}/.lint/bundles"
git -C "${project}" add -A

# result <step>: PASS, FAIL or NOT, as the runner's last summary has it.
result() { sed -n '/^=== lint summary/,$p' "${sandbox}/check.log" | awk -v step="$1" 'index($0, " " step) { print $1; exit }'; }

run_checks() {
  (cd "${project}" && env -u CI -u AGENTIC_SETUP -u LINT_STANDARDS bash .lint/check.sh) >"${sandbox}/check.log" 2>&1 || true
}

report() { # <description> <wanted> <found>
  if [[ $2 == "$3" ]]; then
    printf 'PASS  %s\n' "$1"
  else
    printf 'FAIL  %s: wanted %s, got %s\n' "$1" "$2" "${3:-nothing}"
    failed=1
  fi
}

run_checks
for step in "${steps[@]}"; do
  report "${step} accepts the shipped files" PASS "$(result "${step}")"
done
if ((failed)); then
  cat "${sandbox}/check.log"
fi

# defect <file> <text to append> <step>: the step must refuse the file with the text in it.
defect() {
  cp -- "${project}/$1" "${sandbox}/original"
  printf '%s' "$2" >>"${project}/$1"
  git -C "${project}" add -A
  run_checks
  report "$3 refuses a defect in $1" FAIL "$(result "$3")"
  cp -- "${sandbox}/original" "${project}/$1"
  git -C "${project}" add -A
}
# shellcheck disable=SC2016 # the defect is the unquoted $1 itself
defect .lint/lib.sh $'\nlint_defect() { echo $1; }\n' "common: shellcheck"
defect .lint/lib.sh $'\nif true;then echo 1;fi\n' "common: shfmt"
defect .lint/lib.sh $'# trailing space \n' "common: editorconfig"
defect .lint/ci_runner_guard.py $'import os\n' "python: ruff check"
defect .lint/ci_runner_guard.py $'x = {  "a":1 }\n' "python: ruff format"
defect .lint/ci_runner_guard.py $'\nDEFECT: int = "a"\n' "python: ty"
defect .lint/eslint.config.js $'var x = 1\n' "typescript: biome"
defect src/index.ts $'export const x: number = "a";\n' "typescript: tsc"
defect src/index.ts $'export const p = Promise.resolve(1);\np.then(String);\n' "eslint: eslint"

exit "${failed}"
