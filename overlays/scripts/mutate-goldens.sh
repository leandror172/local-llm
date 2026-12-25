#!/bin/bash
# Mutation controls for session-tracking's step-0.1 goldens (session-arcs build, Phase 0).
# Applies each plausible port drift to a scratch copy of the bash scripts and checks that
# exactly the expected goldens go red. Exit 0 = every golden shown able to fail.
# Bash rows retire at step 0.7 (the scripts become thin wrappers); port and root-guard rows stay.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$HERE/../session-tracking/tests/mutate_goldens.py" "$@"
