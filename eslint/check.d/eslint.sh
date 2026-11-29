# Managed by lint-standards eslint. Do not edit; project changes go in <package>/eslint.config.js. Update with: lint.py sync.
# shellcheck shell=bash
# Sourced by .lint/check.sh from the repository root, after .lint/lib.sh. Never exits. For each package
# in LINT_PACKAGES: `eslint --max-warnings 0`; `svelte-check` or `astro check` when package.json names
# svelte or astro (they type-check the files tsc cannot read); `prettier --check` on .svelte and .astro
# files when the package has a Prettier config. tsc itself is not run here: this bundle goes with
# lint/typescript, whose check runs `tsc --noEmit`. The tools come from the package's
# node_modules/.bin, then PATH, then LINT_ESLINT, LINT_SVELTE_CHECK, LINT_ASTRO and LINT_PRETTIER.

lint_eslint() { (cd "$1" && "$2" --max-warnings 0 .); }
lint_svelte_check() { (cd "$1" && "$2" --tsconfig ./tsconfig.json --fail-on-warnings); }
lint_astro_check() { (cd "$1" && "$2" check); }
# Prettier formats only what Biome cannot: --no-error-on-unmatched-pattern lets a package have just one of the two.
lint_prettier() { (cd "$1" && "$2" --check --no-error-on-unmatched-pattern "**/*.svelte" "**/*.astro"); }

for pkg in "${LINT_PACKAGES[@]:-.}"; do
  label="eslint"
  [[ ${pkg} == . ]] || label="eslint(${pkg})"

  if eslint=$(lint_tool eslint "${pkg}"); then
    lint_step "${label}: eslint" lint_eslint "${pkg}" "${eslint}"
  else
    lint_not_run "${label}: eslint" eslint
  fi

  if grep -q '"svelte"' "${pkg}/package.json" 2>/dev/null; then
    if svelte_check=$(lint_tool svelte-check "${pkg}"); then
      lint_step "${label}: svelte-check" lint_svelte_check "${pkg}" "${svelte_check}"
    else
      lint_not_run "${label}: svelte-check" svelte-check
    fi
  fi

  if grep -q '"astro"' "${pkg}/package.json" 2>/dev/null; then
    if astro=$(lint_tool astro "${pkg}"); then
      lint_step "${label}: astro check" lint_astro_check "${pkg}" "${astro}"
    else
      lint_not_run "${label}: astro check" astro
    fi
  fi

  if compgen -G "${pkg}/.prettierrc*" >/dev/null || compgen -G "${pkg}/prettier.config.*" >/dev/null; then
    if prettier=$(lint_tool prettier "${pkg}"); then
      lint_step "${label}: prettier" lint_prettier "${pkg}" "${prettier}"
    else
      lint_not_run "${label}: prettier" prettier
    fi
  fi
done
