#!/usr/bin/env bash
# Installs lint and check bundles into a project: a thin wrapper that keeps the long-standing command
#   lint/install.sh <bundle>... [--target DIR] [--name NAME] [--package DIR]... [--only FILE,...]
#                   [--force] [--dry-run] [--list]
# working. Everything is done by lint.py (see lint/README.md), which also offers check, sync and status.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
die() {
  printf 'lint/install.sh: %s\n' "$*" >&2
  exit 2
}

bundles=()
while [ $# -gt 0 ] && [ "${1#-}" = "$1" ]; do
  bundles+=("$1")
  shift
done
[ "${#bundles[@]}" -gt 0 ] || die "usage: lint/install.sh <bundle>... [--target DIR] [--name NAME] [--package DIR]... [--only FILE,...] [--force] [--dry-run] [--list]"

for arg in "$@"; do
  [ "$arg" = --list ] && exec python3 "$here/lint.py" list "${bundles[0]}"
done
exec python3 "$here/lint.py" install "${bundles[@]}" "$@"
