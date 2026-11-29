#!/usr/bin/env bash
# One tools/lint.sh queue job: clang-tidy on one source, its output to $scratch/out/<mode>/, and one line
# "<milliseconds> <mode> <source> <clean|dirty>" appended to $scratch/times.new.
#   tools/lint_job.sh <tidy|analyze> <source>   (env: db scratch analyzer root mirror, from tools/lint.sh)
# A file of its own, not an inline `bash -c` script: lint.sh runs the queue through systemd-run, which expands $VAR in
# its arguments.
set -uo pipefail
mode=$1 source=$2
: "${db:?}" "${scratch:?}" "${analyzer:?}" "${root:?}" "${mirror:?}"
start=$(date +%s%N)
if [[ ${mode} == tidy ]]; then
  config=(-p "${db}" "--checks=-clang-analyzer-*")
else
  config=(-p "${db}/analyzer" "--checks=-*,${analyzer}")
fi
log="${scratch}/out/${mode}/${source//\//_}.log"
clang-tidy "${config[@]}" --quiet --use-color=false "${source}" >"${log}" 2>&1
code=$?
# Clean: no finding in Source/, it compiled, and clang-tidy was not killed (its exit code is 1 for engine findings).
result=clean
if [[ ${code} -gt 1 ]] || grep -aqE "^(${root}|${mirror})/Source/.*: (warning|error): |^Error while processing " "${log}"; then
  result=dirty
fi
echo "$((($(date +%s%N) - start) / 1000000)) ${mode} ${source} ${result}" >>"${scratch}/times.new"
