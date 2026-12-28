#!/bin/sh
# Start in a folder containing only the exported text intended for review.
set -eu
plugin=$(CDPATH='' cd "$(dirname "$0")" && pwd)
cli=${CLAUDE_CODE_BIN:-claude}
if ! command -v "$cli" >/dev/null 2>&1; then
  echo "Claude Code is unavailable. Set CLAUDE_CODE_BIN to its trusted executable path." >&2
  exit 127
fi
case "$#:${1-}" in
  0:) set -- ;;
  1:--print) set -- --print --no-session-persistence ;;
  *) echo "Usage: sh review-only.sh [--print]" >&2; exit 2 ;;
esac
exec "$cli" --restricted --tools Read --strict-mcp-config --disallowedTools 'mcp__*' --plugin-dir "$plugin" "$@"
