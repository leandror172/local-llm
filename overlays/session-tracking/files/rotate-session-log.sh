#!/bin/sh
# Rotate session-log.md: archive each spilled session entry into its own file, keeping the N most
# recent entries. A thin wrapper over `st-rotate` (session-arcs step 0.7, ARC-D17) — the rotation
# itself is the package's `sessiontracking.handoff.rotation`, which `st-handoff` also runs
# in-process at every handoff, so this script is for a MANUAL rotation only.
#
# Usage: .claude/tools/rotate-session-log.sh [--keep N] [--dry-run]
#   --keep N     Keep N most recent session entries (default: 1); N must be a non-negative integer
#   --dry-run    Show what would happen without writing any files
#
# Archive filename format: session-log-<date>-s<N>-<slug>.md (fallback: session-log-<date>-s<N>.md).
#
# The project root is derived from THIS script's location (.claude/tools/ -> two levels up), as the
# bash this replaced did, so it rotates its own repository from any working directory.
set -eu
_here="$(cd "$(dirname "$0")" && pwd)"
_root="$(cd "$_here/../.." && pwd)"

if command -v st-rotate >/dev/null 2>&1; then
  exec st-rotate --repo-root "$_root" "$@"
fi

echo "rotate-session-log: session-tracking is not installed. Install it with:" >&2
echo "  uv tool install --editable <llm-repo>/overlays/session-tracking" >&2
exit 127
