#!/bin/bash
# The split dry run — the session-arcs Phase 2 Exit's measurement (docs/plans/session-arcs-build.md).
# Renders a schema-1 repository's tracking files into a SCRATCH schema-2 repository through the real
# launchers, and counts in st-resume's output the reading-guide rows each arc's summary shows.
# Reads the source and the baseline; writes nothing outside the scratch repository.
#   split-dryrun.sh --split TABLE.yaml [--source DIR] [--baseline DIR] [--keep DIR]
# Exit 0 = every expected count met; 1 = a count differs; 2 = refused.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 -u "$HERE/../session-tracking/tests/split_dryrun.py" "$@"
