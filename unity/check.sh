#!/usr/bin/env bash
# The one-command check: the shared lint checks, project rules, dotnet build and tests, Unity EditMode tests,
# the Linux player build and a smoke boot. Exits non-zero on the first failure. It needs the Unity editor; CI without
# one runs .lint/check.sh alone, which includes the dotnet checks.
#
# Environment:
#   UNITY                  Unity editor binary (default: Hub install of the pinned version)
#   {{ENV_PREFIX}}_SCRATCH    scratch root (default: .scratch/ in the repository); each run gets a private check.* directory under it; the 5 newest are kept
#   {{ENV_PREFIX}}_SKIP_BUILD set to 1 to stop after the tests (no player build or smoke boot)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(sed -n 's/^m_EditorVersion: //p' "${ROOT}/ProjectSettings/ProjectVersion.txt")"
UNITY="${UNITY:-${HOME}/Unity/Hub/Editor/${VERSION}/Editor/Unity}"
# The project's environment variables are named after it, so they are read and set through their names.
PREFIX="{{ENV_PREFIX}}"
SCRATCH_VAR="${PREFIX}_SCRATCH"
SCRATCH="${!SCRATCH_VAR:-${ROOT}/.scratch}"
SMOKE_TIMEOUT_S=120
READY_MARKER="${PREFIX}_READY"
UI_MARKER="${PREFIX}_UI"
mkdir -p "${SCRATCH}"
# Keep the newest runs for inspection; prune only the directories mktemp creates below.
KEEP_RUNS=5
find "${SCRATCH}" -mindepth 1 -maxdepth 1 -type d -name 'check.??????' -printf '%T@ %p\n' | sort -rn | tail -n +$((KEEP_RUNS + 1)) | cut -d' ' -f2- | xargs -r -d '\n' rm -rf --
OUT="$(mktemp -d "${SCRATCH}/check.XXXXXX")"
export "${SCRATCH_VAR}=${SCRATCH}" DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
START=${SECONDS}

# Workaround: the IL2CPP clang Unity downloads needs libncurses.so.6, which Arch ships only as
# libncursesw.so.6 (same ABI). A private symlink, used only by Unity runs, avoids a system change.
# Remove when the machine provides libncurses.so.6.
LIBSHIM="${SCRATCH}/libshim"
if [[ -e /usr/lib/libncursesw.so.6 ]] && ! ldconfig -p | grep -q 'libncurses\.so\.6 '; then
  mkdir -p "${LIBSHIM}"
  ln -sf /usr/lib/libncursesw.so.6 "${LIBSHIM}/libncurses.so.6"
  export LD_LIBRARY_PATH="${LIBSHIM}${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
fi

step() { printf '\n== %s (%ds)\n' "$1" $((SECONDS - START)); }
fail() {
  printf 'FAIL: %s\n' "$1" >&2
  exit 1
}

# Unity refuses a project another editor has open; say so instead of failing obscurely.
unity_batch() {
  local log="$1"
  shift
  if pgrep -f -- "-projectPath ${ROOT}( |$)" >/dev/null; then
    fail "another Unity editor has ${ROOT} open; close it first"
  fi
  "${UNITY}" -batchmode -nographics -projectPath "${ROOT}" -logFile "${log}" "$@" >/dev/null || {
    grep -E "error CS|Exception|error:" "${log}" | head -20 >&2 || true
    fail "Unity $* (log: ${log})"
  }
}

# The shared lint checks (.lint/check.sh, installed by lint.py): exit 3 means every step that ran passed but a tool was missing.
if [[ -x "${ROOT}/.lint/check.sh" ]]; then
  step "shared lint checks"
  rc=0
  "${ROOT}/.lint/check.sh" || rc=$?
  [[ ${rc} -eq 0 ]] || [[ ${rc} -eq 3 ]] || fail ".lint/check.sh exited ${rc}"
  [[ ${rc} -ne 3 ]] || printf 'warning: a lint tool is missing (NOT RUN above); CI treats that as a failure\n' >&2
fi

step "project checker and its tests"
python3 -I "${ROOT}/scripts/test_check_project.py" 2>&1 | tail -1
python3 -I "${ROOT}/scripts/check_project.py" "${ROOT}"

step "dotnet build and test (engine-free assemblies)"
dotnet test "${ROOT}/dotnet/{{NS}}.Tests/{{NS}}.Tests.csproj" -c Release \
  --results-directory "${OUT}/dotnet" --logger "trx;LogFileName=results.trx" 2>&1 | tail -3

step "Unity EditMode tests"
unity_batch "${OUT}/editmode.log" -runTests -testPlatform EditMode -testResults "${OUT}/editmode.xml"
python3 -I - "${OUT}/editmode.xml" <<'PY'
import sys, xml.etree.ElementTree as ET
run = ET.parse(sys.argv[1]).getroot()
total, failed = int(run.get("total", "0")), int(run.get("failed", "1"))
print(f"EditMode: total={total} passed={run.get('passed')} failed={failed} result={run.get('result')}")
sys.exit(0 if total > 0 and failed == 0 and run.get("result", "").startswith("Passed") else 1)
PY

SKIP_VAR="${PREFIX}_SKIP_BUILD"
if [[ ${!SKIP_VAR:-0} == 1 ]]; then
  step "done, build skipped"
  exit 0
fi

step "Linux player build"
# The editor method reads the output folder from <PREFIX>_BUILD_DIR.
export "${PREFIX}_BUILD_DIR=${OUT}/linux"
unity_batch "${OUT}/build.log" -quit -buildTarget StandaloneLinux64 -executeMethod "{{NS}}.Editor.BuildPlayer.Linux"
[[ -x "${OUT}/linux/{{NS}}.x86_64" ]] || fail "no player binary in ${OUT}/linux"

step "smoke boot"
"${OUT}/linux/{{NS}}.x86_64" -batchmode -nographics -logFile "${OUT}/smoke.log" >/dev/null 2>&1 &
PLAYER=$!
trap 'kill $PLAYER 2>/dev/null || true' EXIT
for _ in $(seq "${SMOKE_TIMEOUT_S}"); do
  grep -q "${READY_MARKER}" "${OUT}/smoke.log" 2>/dev/null && break
  kill -0 "${PLAYER}" 2>/dev/null || fail "player exited before ${READY_MARKER} (log: ${OUT}/smoke.log)"
  sleep 1
done
grep "${READY_MARKER}" "${OUT}/smoke.log" || fail "no ${READY_MARKER} within ${SMOKE_TIMEOUT_S}s (log: ${OUT}/smoke.log)"
grep "${UI_MARKER}" "${OUT}/smoke.log" || fail "the interface never built: no ${UI_MARKER} in ${OUT}/smoke.log"
if grep -nE "Exception|^Error|could not join" "${OUT}/smoke.log"; then
  fail "errors in the smoke log (${OUT}/smoke.log)"
fi

step "all checks passed; output in ${OUT}"
