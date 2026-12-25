#!/bin/sh
# Emit the git commit subjects made since the last session-handoff commit — the seed for a
# handoff's "what was done". A thin wrapper over `st-harvest` (session-arcs step 0.7, ARC-D17);
# the session-handoff skill calls `st-harvest` directly.
#
# Usage: .claude/tools/handoff-harvest.sh        (arguments are ignored, as they always were)
#
# Boundary: the newest commit whose SUBJECT starts `chore(session-handoff): session `, skipping
# amends (titled `amend`, repeating an older handoff's handle) — they are not listed either; listed
# `--first-parent --no-merges`; with no boundary, the last 20 commits plus a note on stderr.
#
# The project root is derived from THIS script's location (.claude/tools/ -> two levels up), as the
# bash this replaced did, so it harvests its own repository from any working directory.
set -eu
_here="$(cd "$(dirname "$0")" && pwd)"
_root="$(cd "$_here/../.." && pwd)"

if command -v st-harvest >/dev/null 2>&1; then
  exec st-harvest --repo-root "$_root"
fi

echo "handoff-harvest: session-tracking is not installed. Install it with:" >&2
echo "  uv tool install --editable <llm-repo>/overlays/session-tracking" >&2
exit 127
