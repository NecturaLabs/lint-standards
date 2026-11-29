# Managed by lint-standards rust. Do not edit; there is no project override. Update with: lint.py sync.
# shellcheck shell=bash
# Sourced by .lint/check.sh from the repository root, after .lint/lib.sh. Never exits.

if cargo=$(lint_tool cargo); then
  if "${cargo}" fmt --version >/dev/null 2>&1; then
    lint_step "rust: fmt" "${cargo}" fmt --all --check
  else
    lint_not_run "rust: fmt" rustfmt
  fi
  if "${cargo}" clippy --version >/dev/null 2>&1; then
    lint_step "rust: clippy" "${cargo}" clippy --workspace --all-targets --locked -- -D warnings
  else
    lint_not_run "rust: clippy" clippy
  fi
else
  lint_not_run "rust: fmt" cargo
  lint_not_run "rust: clippy" cargo
fi

# The lint tables live in the project's Cargo.toml (Cargo cannot include them); this fails when
# they fall behind .lint/cargo-lints.toml.
if python=$(lint_tool python3); then
  lint_step "rust: cargo lints" "${python}" .lint/check_cargo_lints.py
else
  lint_not_run "rust: cargo lints" python3
fi
