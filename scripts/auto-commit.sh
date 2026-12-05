#!/usr/bin/env bash
# auto-commit.sh — shared auto-commit hook for Claude PostToolUse and Cursor afterFileEdit.
#
# Single source of truth so Claude Code and Cursor hooks enforce the same guards:
#   - S2: per-vault opt-out via .vault-meta/auto-commit.disabled
#   - H3: defer commit if any wiki-lock is held, or if wiki-lock.sh fails (log to hook.log)
#   - B1+H1: explicit `--` pathspecs on add, diff, and commit so unrelated staged
#     user changes are never swept into a "wiki: auto-commit" commit.

set -u

[ -e .git ] || exit 0
[ -f .vault-meta/auto-commit.disabled ] && exit 0

if [ -x scripts/wiki-lock.sh ]; then
  LOCK_RC=0
  LOCK_LIST="$(bash scripts/wiki-lock.sh list 2>/dev/null)" || LOCK_RC=$?
  if [ "$LOCK_RC" != "0" ]; then
    mkdir -p .vault-meta 2>/dev/null || true
    printf '%s wiki-lock list failed rc=%s; deferred auto-commit\n' \
      "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$LOCK_RC" >> .vault-meta/hook.log 2>/dev/null || true
    exit 0
  fi
  if [ -n "$LOCK_LIST" ]; then
    exit 0
  fi
fi

PATHS=()
for p in wiki/ .raw/ .vault-meta/; do
  [ -e "$p" ] && PATHS+=("$p")
done
[ "${#PATHS[@]}" -eq 0 ] && exit 0

git add -- "${PATHS[@]}" 2>/dev/null || exit 0
if ! git diff --cached --quiet -- "${PATHS[@]}"; then
  git commit -m "wiki: auto-commit $(date '+%Y-%m-%d %H:%M')" -- "${PATHS[@]}" 2>/dev/null || true
fi
exit 0
