# _vault-root.sh — shared VAULT_ROOT resolution for vault-os shell scripts.
#
# Priority:
#   1. $VAULT_OS_VAULT_ROOT (explicit override)
#   2. $PWD when it looks like a vault (wiki/, .obsidian/, or .vault-meta/)
#   3. script-relative ../ (legacy in-vault layout)

resolve_vault_root() {
  local script_file="${1:-${BASH_SOURCE[1]:-${BASH_SOURCE[0]}}}"
  if [ -n "${VAULT_OS_VAULT_ROOT:-}" ]; then
    printf '%s' "$VAULT_OS_VAULT_ROOT"
  elif [ -d "$PWD/wiki" ] || [ -d "$PWD/.obsidian" ] || [ -d "$PWD/.vault-meta" ]; then
    printf '%s' "$PWD"
  else
    cd "$(dirname "$script_file")/.." && pwd
  fi
}
