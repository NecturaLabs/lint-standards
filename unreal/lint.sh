#!/usr/bin/env bash
# Lints the C++ and the project assets of an Unreal project. Report-only: nothing is rewritten.
#   tools/lint.sh [--all|--changed] [--refresh-db] [--no-cache] [check ...]
#   tools/lint.sh --print-db     prints where the compile database goes (the runner looks there), then exits
# Checks: format includes names tidy analyze assets docs. Default: format includes names tidy analyze docs, on the files
# changed since the branch left the repository's default branch (LINT_BASE overrides), committed or not (--all for every
# file). "all" runs every check including assets, on every file. The CI subset needs no engine and no compile database:
#   tools/lint.sh --all format includes names
# Details and the reasons for each rule: docs/lint-rules.md
#
# Environment (all optional):
#   UE_ROOT                   the engine checkout (default: $HOME/UnrealEngine); needed by tidy, analyze and assets
#   LINT_BASE                 the ref the changed scope is measured from (default: origin/HEAD's branch, else origin/main,
#                             origin/master, main, master)
#   LINT_JOBS                 clang-tidy jobs (default: every hardware thread)
#   LINT_MEMORY_CAP           memory cap of the compile-database and editor jobs, a systemd size (default 24G)
#   LINT_QUEUE_MEMORY_CAP     memory cap of the clang-tidy queue (default 32G)
#   LINT_CPU_WEIGHT           systemd CPUWeight of those jobs, so the desktop keeps the processor (default 20)
#   LINT_TARGET               the editor target the compile database is built for (default: the *Editor.Target.cs in Source/)
#   LINT_ASSET_EXCLUDES       space-separated content paths the assets check skips, such as "/Game/ThirdParty"
#   {{ENV_PREFIX}}_SCRATCH   where the database, logs and caches go (default: $RUNNER_TEMP or $TMPDIR, else tmp/ in
#                             the repository, which must be git-ignored; never the system's /tmp)
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
engine=${UE_ROOT:-${HOME}/UnrealEngine}
scratch_var="{{ENV_PREFIX}}_SCRATCH"
slug="{{SLUG}}"
scratch=${!scratch_var:-${RUNNER_TEMP:-${TMPDIR:-${root}/tmp}}/${slug}-ue}/lint
# Every hardware thread: more jobs than that is the only thing slower (16 jobs beat 8 by 18 % on 75 sources of a real
# project); the heaviest source peaks near 2.3 GB.
jobs=${LINT_JOBS:-$(nproc)}
memory_cap=${LINT_MEMORY_CAP:-24G}
queue_cap=${LINT_QUEUE_MEMORY_CAP:-32G}
db="${scratch}/db"
mirror="${scratch}/mirror"
project="" target="" lock_fd="" have_scope=0

scope=changed refresh=0 cache=1 checks=()
for arg in "$@"; do
  case ${arg} in
    --all) scope=all ;;
    --changed) scope=changed ;;
    --refresh-db) refresh=1 ;;
    --no-cache) cache=0 ;;
    --print-db)
      echo "${db}/compile_commands.json"
      exit 0
      ;;
    all) scope=all checks+=(format includes names tidy analyze assets docs) ;;
    format | includes | names | tidy | analyze | assets | docs) checks+=("${arg}") ;;
    *)
      echo "usage: tools/lint.sh [--all|--changed] [--refresh-db] [--no-cache] [format|includes|names|tidy|analyze|assets|docs|all ...]" >&2
      exit 2
      ;;
  esac
done
[[ ${#checks[@]} -gt 0 ]] || checks=(format includes names tidy analyze docs)
mkdir -p "${scratch}"

# The one *.uproject and the editor target of this repository. Only the checks that run the engine need them.
find_project() {
  [[ -z ${project} ]] || return 0
  local found=("${root}"/*.uproject) targets=("${root}"/Source/*Editor.Target.cs)
  if [[ ${#found[@]} -ne 1 ]] || [[ ! -f ${found[0]} ]]; then
    echo "lint: expected exactly one *.uproject in ${root}" >&2
    exit 1
  fi
  project=${found[0]}
  target=${LINT_TARGET:-}
  if [[ -z ${target} ]]; then
    [[ -f ${targets[0]} ]] || {
      echo "lint: no Source/*Editor.Target.cs in ${root} (set LINT_TARGET)" >&2
      exit 1
    }
    target=$(basename "${targets[0]}" .Target.cs)
  fi
}
need_engine() {
  [[ -x "${engine}/Engine/Build/BatchFiles/Linux/Build.sh" ]] || {
    echo "lint: no Unreal Engine at ${engine} (set UE_ROOT)" >&2
    exit 1
  }
}

# Admits one engine job of this project at a time, across every checkout: a flock on a file named after the project, held
# until this script exits. It is the same file a project's own build and test tools can take, so they exclude each other.
lock() {
  [[ -z ${lock_fd} ]] || return 0
  local dir=${XDG_RUNTIME_DIR:-${RUNNER_TEMP:-${TMPDIR:-${root}/tmp}}} name
  find_project
  name=$(basename "${project}" .uproject)
  mkdir -p "${dir}"
  exec {lock_fd}>"${dir}/${name,,}-unreal.lock"
  flock -n "${lock_fd}" || {
    echo "lint: waiting for another ${name} build, test, commandlet or lint" >&2
    flock "${lock_fd}"
  }
  if command -v systemd-run >/dev/null && systemd-run --user --scope -q true 2>/dev/null; then have_scope=1; fi
}

# Runs a command with a hard memory cap (`lint_scope 24G cmd...`) in a systemd scope: MemoryHigh at four fifths of it so
# the kernel slows a job that swells before the cap's OOM kill, and a low CPU weight so the desktop keeps the processor.
# Without a user systemd (CI, another OS) the command just runs. The lock descriptor is closed for the command: Unreal
# forks servers that outlive the job and, with it inherited, would keep the lock until they exit.
lint_scope() {
  local cap=$1
  shift
  (
    [[ -z ${lock_fd} ]] || exec {lock_fd}>&-
    if [[ ${have_scope} == 1 ]]; then
      exec systemd-run --user --scope -q -p CPUWeight="${LINT_CPU_WEIGHT:-20}" -p MemoryHigh="$((${cap%G} * 4 / 5))G" -p MemoryMax="${cap}" "$@"
    fi
    exec "$@"
  )
}

# The ref the changed scope is measured from: LINT_BASE, else the repository's default branch.
base_ref() {
  local ref
  if [[ -n ${LINT_BASE:-} ]]; then
    echo "${LINT_BASE}"
    return
  fi
  if ref=$(git -C "${root}" symbolic-ref -q --short refs/remotes/origin/HEAD 2>/dev/null); then
    echo "${ref}"
    return
  fi
  for ref in origin/main origin/master main master; do
    if git -C "${root}" rev-parse -q --verify "${ref}" >/dev/null; then
      echo "${ref}"
      return
    fi
  done
  echo HEAD
}

# The C++ files this run covers, one per line, repo-relative.
files() {
  if [[ ${scope} == all ]]; then
    {
      git -C "${root}" ls-files 'Source/*'
      git -C "${root}" ls-files -o --exclude-standard 'Source/*'
    }
  else
    # Changed means against where the branch left the default branch, committed or not, so a run after a commit still
    # sees its files.
    local base
    base=$(git -C "${root}" merge-base HEAD "$(base_ref)" 2>/dev/null || echo HEAD)
    # The engine, plugins, include order and module rules reach every source: a change to them checks them all (an engine
    # upgrade can pass on its own files while another source no longer compiles without the PCH).
    if ! git -C "${root}" diff --quiet "${base}" -- '*.uproject' 'Source/*.Target.cs' '*.Build.cs'; then
      echo "lint: the engine or module rules changed, so every source is checked" >&2
      scope=all files
      return
    fi
    {
      git -C "${root}" diff --name-only "${base}" -- Source
      git -C "${root}" ls-files -o --exclude-standard 'Source/*'
    }
  fi | grep -E '\.(cpp|h|hpp|inl)$' | grep -v '\.generated\.h$' | sort -u | while read -r f; do [[ -f "${root}/${f}" ]] && echo "${f}"; done
}

# Compile database for the editor target, from UnrealBuildTool, so every include path and define is the real one.
# It is generated from a mirror of the project: UBT writes its NoPCH response files and UHT output into the project's
# Intermediate, which would otherwise invalidate the next real build. Paths are mapped back to the repository after.
build_db() {
  need_engine
  # The mirror's Intermediate goes too: UnrealBuildTool only regenerates UnrealHeaderTool output into a clean one.
  # The header graph survives the rebuild: lint_sources.py rescans only the sources whose files or command changed.
  mkdir -p "${scratch}/graph" && find "${db}" -maxdepth 1 -name 'dependencies*.json' -exec mv -t "${scratch}/graph" {} + 2>/dev/null || true
  rm -rf "${scratch}/raw" "${db}" "${mirror}/Intermediate" "${mirror}/Plugins" && mkdir -p "${mirror}" "${scratch}/raw" "${db}"
  find "${scratch}/graph" -name 'dependencies*.json' -exec mv -t "${db}" {} +
  rsync -a --delete "${root}/Source" "${root}/Config" "${project}" "${mirror}/"
  # The committed (and untracked, not ignored) plugin sources the project builds with; a git-ignored plugin is optional
  # and stays out, so the database does not depend on it. Binaries, Intermediate and Content are not needed to compile.
  git -C "${root}" ls-files -z -c -o --exclude-standard -- Plugins \
    | rsync -a --from0 --files-from=- --exclude Binaries --exclude Intermediate --exclude Content "${root}/" "${mirror}/"
  lint_scope "${memory_cap}" "${engine}/Engine/Build/BatchFiles/Linux/Build.sh" -Mode=GenerateClangDatabase -project="${mirror}/$(basename "${project}")" "${target}" Linux Development \
    -OutputDir="${scratch}/raw" "-Include=.../mirror/Source/..." -waitmutex >"${scratch}/db.log" 2>&1 \
    || {
      tail -20 "${scratch}/db.log" >&2
      exit 1
    }
  python3 -I - "${scratch}/raw/compile_commands.json" "${db}" "${mirror}" "${root}" "${engine}" <<'PY'
import json, os, re, sys
src, out, mirror, root, engine = sys.argv[1:]
engine = os.path.realpath(engine)
counter = iter(range(1000000))
# Two databases. UBT passes the engine's include paths as -I, so clang-tidy's matchers walk every engine header (most of
# its time) and the extra warnings below fire there; as -isystem they are skipped (clang-tidy 21+, LLVM #128150 and
# #151035), and no project header shares a name with an engine one, so the search finds the same files. The analyzer
# keeps -I (analyzer/): its MallocChecker assumes a function declared in a system header never takes ownership of a
# pointer, which would report a leak at every engine call that adopts a `new` object (a Slate style setter taking one).
def write(folder, engine_system):
    entries = json.load(open(src))
    os.makedirs(f"{folder}/rsp", exist_ok=True)
    for e in entries:
        def system(m):
            path = os.path.realpath(os.path.join(e["directory"], m.group(1)))
            return f'-isystem"{m.group(1)}"' if path == engine or path.startswith(engine + "/") else m.group(0)
        def remap_rsp(m):
            copy = f"{folder}/rsp/{next(counter)}.rsp"
            text = re.sub(r'@"([^"]+\.rsp)"', remap_rsp, open(m.group(1)).read())
            if engine_system:
                text = re.sub(r'^-I"([^"]*)"', system, text, flags=re.M)
            open(copy, "w").write(text.replace(mirror + "/Source", root + "/Source"))
            return f'@"{copy}"'
        cmd = re.sub(r'@"([^"]+\.rsp)"', remap_rsp, e["command"])
        # The system clang-tidy is newer than the engine's bundled clang: its own builtin headers must win.
        e["command"] = re.sub(r"-isystem \S+/lib/clang/\d+/include ", "", cmd)
        # The levels the Build.cs files cannot turn on (engine headers trip them): reported here for Source/ only.
        e["command"] += " -Wno-error -Wfloat-conversion -Wimplicit-float-conversion -Wimplicit-int-conversion -Wc++11-narrowing -Wunused -Wshorten-64-to-32 -Wswitch-enum -Winconsistent-missing-override"
        e["file"] = e["file"].replace(mirror + "/Source", root + "/Source")
    json.dump(entries, open(f"{folder}/compile_commands.json", "w"), indent=1)
write(out, True)
write(f"{out}/analyzer", False)
PY
}
need_db() {
  find_project
  # The compile database, tidy and analyze share Unreal state with builds; format, includes, names and docs need no lock.
  lock
  # Stale when a build file or a header changed (UnrealHeaderTool output), a source was added or removed, or this script
  # (which writes the database) changed.
  if [[ ${refresh} == 1 ]] || [[ ! -f "${db}/compile_commands.json" ]] \
    || [[ -n "$(find "${root}/Source" "${project}" "${root}/tools/lint.sh" \( -name '*.Build.cs' -o -name '*.Target.cs' -o -name '*.uproject' -o -name '*.h' -o -name lint.sh \) -newer "${db}/compile_commands.json" | head -1)" ]] \
    || [[ "$(find "${root}/Source" -name '*.cpp' | wc -l)" != "$(python3 -I -c 'import json, sys; print(len(json.load(open(sys.argv[1]))))' "${db}/compile_commands.json")" ]]; then
    # --refresh-db means once per run, not once per check that needs the database.
    echo "lint: building the compile database"
    build_db
    refresh=0
  fi
}

# Checks no formatter or clang-tidy option covers: include order and the Unreal type and bool prefixes. A rule of the
# project's own (a banned class, a naming rule) goes into this seed as one more `fail` below.
read -r -d '' perl_checks <<'PERL' || true
use strict;
use warnings;
my ($check, @files) = @ARGV;
my $bad = 0;
sub fail { my ($f, $l, $m) = @_; print "$f:$l: $m\n"; $bad++; }
for my $f (@files) {
  open my $fh, '<', $f or die "$f: $!";
  my @lines = <$fh>;
  close $fh;
  my $header = $f =~ /\.(h|hpp)$/;
  if ($check eq 'includes') {
    my @inc;
    for my $i (0 .. $#lines) { push @inc, [$i + 1, $1] if $lines[$i] =~ /^\s*#\s*include\s+[<"]([^>"]+)[>"]/; }
    fail($f, 1, 'header has no #pragma once') if $header && !grep { /^\s*#\s*pragma\s+once/ } @lines;
    my ($gen) = grep { $_->[1] =~ /\.generated\.h$/ } @inc;
    fail($f, $gen->[0], '.generated.h must be the last include') if $gen && $inc[-1] != $gen;
    (my $own = $f) =~ s/\.cpp$/.h/;
    if ($f =~ /\.cpp$/ && -e $own && @inc) {
      my ($base) = $own =~ m{([^/]+)$};
      fail($f, $inc[0][0], "the first include must be \"$base\"") unless $inc[0][1] =~ m{(^|/)\Q$base\E$};
    }
    next;
  }
  for my $i (0 .. $#lines) {
    my $l = $lines[$i];
    my $n = $i + 1;
    next if $l =~ m{^\s*//};
    my $reflected = 0;
    for my $k (1 .. 6) {
      if ($i - $k >= 0 && $lines[$i - $k] =~ /^\s*(UCLASS|USTRUCT|UINTERFACE)\b/) { $reflected = $1; last; }
    }
    if ($l =~ /^\s*(class|struct)\s+(?:\w+_API\s+)?(\w+)\s*(?:final\s*)?(?::\s*(?:public|protected|private)?\s*(\w+))?\s*(\{|$|,)/ && $l !~ /^[^{]*;\s*$/) {
      my ($kind, $name, $base) = ($1, $2, $3);
      if ($reflected eq 'UCLASS') {
        fail($f, $n, "UCLASS $name must start with U or A") unless $name =~ /^[UA][A-Z]/;
        fail($f, $n, "$name derives from $base: the prefix must match") if $base && $base =~ /^[UA][A-Z]/ && substr($base, 0, 1) ne substr($name, 0, 1);
      } elsif ($reflected eq 'USTRUCT') {
        fail($f, $n, "USTRUCT $name must start with F") unless $name =~ /^F[A-Z]/;
      } elsif ($reflected eq 'UINTERFACE') {
        fail($f, $n, "UINTERFACE $name must start with U") unless $name =~ /^U[A-Z]/;
      } elsif ($name !~ /^[FTSIE][A-Z]/ && $name !~ /^[A-Z]{2,}$/) {
        fail($f, $n, "$kind $name must start with F, T, S or I");
      }
    }
    if ($l =~ /^\s*enum\s+(?:class\s+)?(\w+)/ && $l !~ /^[^{]*;\s*$/) {
      my $name = $1;
      fail($f, $n, "enum $name must start with E") unless $name =~ /^E[A-Z]/;
    }
    if ($l =~ /\b(?:bool|uint8)\s+(\w+)\s*(?:;|=|,|\)|\{|:\s*1\b|\[)/ && $l !~ /\boperator\b/) {
      my $name = $1;
      my $isbool = $l =~ /\bbool\s+\Q$name\E/ || $l =~ /\buint8\s+\Q$name\E\s*:\s*1\b/;
      fail($f, $n, "bool $name must start with b") if $isbool && $name !~ /^b[A-Z0-9]/;
    }
  }
}
exit($bad ? 1 : 0);
PERL

# The sources tidy and analyze check, into fs: every one with --all, else the changed ones and the dependents of each
# changed header (headers are checked through their dependents). selected=0 when the selection failed.
select_sources() {
  selected=1
  if python3 "${root}/tools/lint_sources.py" outdated "${db}/compile_commands.json"; then
    echo "lint: building the header dependency graph"
    python3 "${root}/tools/lint_sources.py" build "${db}/compile_commands.json" "${jobs}"
  fi
  mapfile -t fs < <(files)
  if [[ ${scope} == changed ]]; then
    if python3 "${root}/tools/lint_sources.py" select "${db}/compile_commands.json" "${root}" "${fs[@]}" >"${scratch}/changed-sources.txt"; then
      mapfile -t fs <"${scratch}/changed-sources.txt"
    else
      selected=0 fs=()
    fi
  fi
  mapfile -t fs < <(printf '%s\n' "${fs[@]}" | grep '\.cpp$' || true)
}

# tidy and analyze are one clang-tidy queue over the selected sources: tidy runs every configured check but the
# analyzer's on the -isystem database, analyze runs the configured clang-analyzer-* checks (a superset of the default
# checkers UBT's -StaticAnalyzer=Clang runs) on the -I one. One queue keeps every job slot busy to the end; the sources
# go slowest first, by the times of the last run (unknown ones first), so a few long ones do not run on alone.
queued=0
clang_tidy_queue() {
  queued=1
  rm -rf "${scratch}/out" && mkdir -p "${scratch}/out/tidy" "${scratch}/out/analyze" && touch "${scratch}/times.txt" "${scratch}/passed.txt"
  # Nothing selected (or the selection failed) means nothing to ask clang-tidy, which a host without it may lack.
  [[ ${#fs[@]} -gt 0 ]] || return 0
  command -v clang-tidy >/dev/null || {
    echo "lint: clang-tidy not found" >&2
    exit 1
  }
  local modes=() analyzer c
  analyzer=$(cd "${root}" && clang-tidy --list-checks | { grep -oE 'clang-analyzer-[^ ]+' || true; } | paste -sd, -)
  for c in "${checks[@]}"; do
    case ${c} in tidy) modes+=(tidy) ;; analyze) modes+=(analyze) ;; *) ;; esac
  done
  if [[ -z ${analyzer} ]] && [[ " ${modes[*]} " == *" analyze "* ]]; then
    echo "lint: .clang-tidy enables no clang-analyzer-* check, so analyze has nothing to run" >&2
    exit 1
  fi
  # A source whose content key matches its last clean run is not checked again (--no-cache checks it anyway). The key
  # covers the source, its project headers, its command and response files, and the files below.
  local shared=()
  clang-tidy --version >"${scratch}/clang-tidy.version"
  mapfile -t shared < <(
    printf '%s\n' "${scratch}/clang-tidy.version" "${root}/.clang-tidy" "${root}/tools/lint.sh" "${root}/tools/lint_sources.py" \
      "${engine}/Engine/Build/Build.version"
    find "${root}/Plugins" -path '*/Source/*' -type f 2>/dev/null | sort
  )
  {
    python3 "${root}/tools/lint_sources.py" keys "${db}/compile_commands.json" "${db}/dependencies.json" "${root}" "${shared[@]}" | sed 's/^/tidy /'
    python3 "${root}/tools/lint_sources.py" keys "${db}/analyzer/compile_commands.json" "${db}/dependencies.json" "${root}" "${shared[@]}" | sed 's/^/analyze /'
  } >"${scratch}/keys.txt"
  for c in "${modes[@]}"; do for f in "${fs[@]}"; do printf '%s %s\n' "${c}" "${f}"; done; done \
    | awk -v cache="${cache}" -v skipped="${scratch}/skipped.txt" '
      FILENAME == ARGV[1] { t[$2 " " $3] = $1; next }
      FILENAME == ARGV[2] { key[$1 " " $3] = $2; next }
      FILENAME == ARGV[3] { passed[$1 " " $3] = $2; next }
      cache && ($0 in key) && passed[$0] == key[$0] { print > skipped; next }
      { print (($0 in t) ? t[$0] : 1e12), $0 }' "${scratch}/times.txt" "${scratch}/keys.txt" "${scratch}/passed.txt" - \
    | sort -rn | cut -d' ' -f2- >"${scratch}/queue.txt"
  touch "${scratch}/skipped.txt"
  [[ ! -s "${scratch}/skipped.txt" ]] || echo "lint: $(wc -l <"${scratch}/skipped.txt") of $((${#fs[@]} * ${#modes[@]})) checks skipped: unchanged since they passed"
  rm -f "${scratch}/skipped.txt"
  : >"${scratch}/times.new"
  # Capped and at low CPU weight like the other heavy jobs, so the desktop stays responsive. The queue runs a script of its
  # own (tools/lint_job.sh), not an inline `bash -c`: systemd-run expands $VAR in its arguments.
  (cd "${root}" && export db scratch analyzer root mirror && lint_scope "${queue_cap}" xargs -r -a "${scratch}/queue.txt" -L1 -P "${jobs}" "${root}/tools/lint_job.sh") || true
  # The newest time of each source wins; sources outside this run keep theirs.
  awk '{ t[$2 " " $3] = $1 } END { for (k in t) print t[k], k }' "${scratch}/times.txt" "${scratch}/times.new" >"${scratch}/times.tmp"
  mv "${scratch}/times.tmp" "${scratch}/times.txt"
  # A clean check records its key; a dirty one drops its old record; sources outside this run keep theirs.
  awk 'FILENAME == ARGV[1] { key[$1 " " $3] = $2; next }
    FILENAME == ARGV[2] { ran[$2 " " $3] = $4; next }
    { k = $1 " " $3; if (!(k in ran)) print }
    END { for (k in ran) if (ran[k] == "clean" && (k in key)) { split(k, p, " "); print p[1], key[k], p[2] } }' \
    "${scratch}/keys.txt" "${scratch}/times.new" "${scratch}/passed.txt" >"${scratch}/passed.tmp"
  mv "${scratch}/passed.tmp" "${scratch}/passed.txt"
}
# The findings of one mode, in Source/ only (engine and plugin headers are not ours to fix).
report() {
  local log="${scratch}/$1.log" txt="${scratch}/$1.txt"
  cat "${scratch}/out/$1"/*.log >"${log}" 2>/dev/null || : >"${log}"
  # A source that does not compile is checked by nothing, and its error usually points into an engine header the filter
  # drops, so the failure itself is the finding (most often an include the build's PCH hides).
  {
    grep -aE "^(${root}|${mirror})/Source/.*: (warning|error): " "${log}"
    grep -aoE "^Error while processing (${root}|${mirror})/Source/[^ ]+\.cpp" "${log}" | sed -E "s/^Error while processing (.*)/\1:1:1: error: does not compile without the PCH; its errors are in $1.log [clang-diagnostic-error]/"
  } | sed -E "s#^(${root}|${mirror})/##" | sort -u >"${txt}" || true
  head -30 "${txt}"
  [[ "$(wc -l <"${txt}")" -le 30 ]] || echo "  ... $(($(wc -l <"${txt}") - 30)) more in ${txt}"
  sed -E 's/.*\[([^]]+)\]$/\1/; s/,-warnings-as-errors//' "${txt}" | sort | uniq -c | sort -rn | sed 's/^/  /'
  [[ ! -s ${txt} ]] || fail "$1"
}

status=0
fail() {
  echo "lint: $1 FAILED" >&2
  status=1
}
need_tool() { command -v "$1" >/dev/null || {
  echo "lint: $1 not found" >&2
  fail "${check}"
  return 1
}; }

for check in "${checks[@]}"; do
  echo "== ${check} =="
  case ${check} in
    format)
      need_tool clang-format || continue
      mapfile -t fs < <(files)
      # One line per violation; clang-format's own output repeats the source line and a caret under it.
      [[ ${#fs[@]} -eq 0 ]] || (
        cd "${root}" && clang-format --dry-run -Werror "${fs[@]}" 2>&1 | grep -aE ': (error|warning): ' | sed 's/: error: code should be clang-formatted.*/: not clang-formatted/' | sort -u
        exit "${PIPESTATUS[0]}"
      ) || fail format
      ;;
    includes | names)
      need_tool perl || continue
      mapfile -t fs < <(files)
      [[ ${#fs[@]} -eq 0 ]] || (cd "${root}" && perl -e "${perl_checks}" -- "${check}" "${fs[@]}") || fail "${check}"
      ;;
    tidy | analyze)
      [[ ${queued} == 1 ]] || {
        need_db
        select_sources
        clang_tidy_queue
      }
      [[ ${selected} == 1 ]] || fail "${check}"
      report "${check}"
      ;;
    docs) python3 "${root}/tools/docs_index.py" --check || fail docs ;;
    assets)
      find_project
      need_engine
      lock
      # Without a project AssetLint commandlet the engine's DataValidation exits 0 whatever it finds, so its log is read.
      cmdlet=DataValidation
      grep -rqs "class.*UAssetLintCommandlet" "${root}/Source" && cmdlet=AssetLint
      log="${scratch}/assets.log"
      excludes=() asset_dirs=()
      read -ra asset_dirs <<<"${LINT_ASSET_EXCLUDES:-}"
      for dir in "${asset_dirs[@]}"; do
        excludes+=("-ini:Editor:[/Script/DataValidation.EditorValidatorSubsystem]:+ExcludedDirectories=(Path=\"${dir}\")")
      done
      lint_scope "${memory_cap}" "${engine}/Engine/Binaries/Linux/UnrealEditor-Cmd" "${project}" -run="${cmdlet}" -unattended -nosplash -nullrhi -nosound -NoShaderCompile \
        -stdout -FullStdOutLogOutput -abslog="${log}" "${excludes[@]}" >"${scratch}/assets.out" 2>&1 \
        || {
          echo "commandlet exited non-zero"
          fail assets
        }
      grep -aE '(LogContentValidation|LogDataValidation|LogAssetLint|AssetCheck): (Error|Warning)' "${log}" | sed -E 's/^\[[^]]*\]\[[^]]*\]//' && fail assets
      grep -aq 'Validated asset counts' "${log}" || {
        echo "no validation summary in ${log}: the commandlet did not run"
        fail assets
      }
      grep -aE 'Starting to validate|Validated asset counts' "${log}" | sed -E 's/^\[[^]]*\]\[[^]]*\]//'
      ;;
    *) ;;
  esac
done
exit "${status}"
