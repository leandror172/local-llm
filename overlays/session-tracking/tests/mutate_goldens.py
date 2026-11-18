"""Mutation controls for the step-0.1 goldens — proof that each golden CAN fail.

Not collected by pytest (no `test_` prefix). Run through the wrapper:
    overlays/scripts/mutate-goldens.sh

Each mutation applies one plausible port drift to a scratch copy of the bash script, runs the
matching golden file against it, and compares the set of goldens that went red with the set
expected below. Exit 0 only when every mutation is caught by EXACTLY its expected goldens —
a mutation caught by nothing means a golden that cannot fail; one caught by an unexpected
golden means the goldens no longer say what this table claims.

Lifetime: Phase 0. Once step 0.7 turns the scripts into thin wrappers over the Python ports,
text mutations of the bash no longer reach the behaviour, and this tool is retired.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

OVERLAY = Path(__file__).resolve().parent.parent
HARVEST, ROTATE = "handoff-harvest.sh", "rotate-session-log.sh"
GOLDENS = {HARVEST: "test_harvest_golden.py", ROTATE: "test_rotate_golden.py"}

SHAPES_AND_HAZARD = {
    "test_shape1_merge_landing_after_a_handoff[bash]",
    "test_shape2_arc_merges_master_then_commits[bash]",
    "test_shape3_arc_moves_to_a_new_branch_after_the_old_one_merged[bash]",
    "test_newer_foreign_handoff_merged_in_becomes_the_boundary[bash]",
}

# (id, script, exact text replaced, replacement, goldens expected to go red)
MUTATIONS = [
    ("H1 listing gets --first-parent --no-merges (AB-D1)", HARVEST,
     'git log "$HANDOFF_SHA"..HEAD', 'git log --first-parent --no-merges "$HANDOFF_SHA"..HEAD',
     SHAPES_AND_HAZARD),
    ("H2 listing gets --no-merges only", HARVEST,
     'git log "$HANDOFF_SHA"..HEAD', 'git log --no-merges "$HANDOFF_SHA"..HEAD',
     SHAPES_AND_HAZARD),
    ("H3 boundary search gets --first-parent", HARVEST,
     "git log -n1 --format=%H --grep", "git log --first-parent -n1 --format=%H --grep",
     SHAPES_AND_HAZARD - {"test_shape2_arc_merges_master_then_commits[bash]"}),
    ("H4 boundary matched on the subject only", HARVEST,
     "HANDOFF_SHA=$(git log -n1 --format=%H --grep='^chore(session-handoff): session ' || true)",
     "HANDOFF_SHA=$(git log --format='%H %s' | grep -m1 '^[0-9a-f]* chore(session-handoff): "
     "session ' | cut -d' ' -f1 || true)",
     {"test_known_defect_boundary_matches_a_body_line[bash]"}),
    ("H5 fallback lists 19", HARVEST,
     "  git log -n 20 --format='%s'", "  git log -n 19 --format='%s'",
     {"test_no_handoff_falls_back_to_exactly_the_last_20[bash]"}),
    ("H6 listing in topological order", HARVEST,
     'git log "$HANDOFF_SHA"..HEAD', 'git log --topo-order "$HANDOFF_SHA"..HEAD',
     {"test_shape2_arc_merges_master_then_commits[bash]"}),
    ("R1 dry-run skips mkdir", ROTATE,
     'mkdir -p "$ARCHIVE_DIR"', '$DRY_RUN || mkdir -p "$ARCHIVE_DIR"',
     {"test_known_defect_dry_run_creates_the_archive_dir[bash]"}),
    ("R2 unterminated final line counted", ROTATE,
     'TOTAL_LINES=$(wc -l < "$SESSION_LOG")', "TOTAL_LINES=$(awk 'END{print NR}' \"$SESSION_LOG\")",
     {"test_unterminated_final_line_is_archived_not_lost[bash]"}),
    ("R3 edges stripped after truncation", ROTATE,
     "    | sed 's/^-//; s/-$//' \\\n    | cut -c1-40 \\",
     "    | cut -c1-40 \\\n    | sed 's/^-//; s/-$//' \\",
     {"test_archive_filename[bash-hyphen-at-40]"}),
    ("R4 title taken after the first marker", ROTATE,
     "sed 's/^.*Session [0-9]*: //'", "sed 's/^[^S]*Session [0-9]*: //'",
     {"test_known_defect_title_after_last_session_marker_number_from_first[bash]"}),
    ("R5 Unicode-aware lowercase", ROTATE,
     "tr '[:upper:]' '[:lower:]'",
     "python3 -c 'import sys;sys.stdout.write(sys.stdin.read().lower())'",
     {"test_archive_filename[bash-ascii-only-lowercase]"}),
    ("R6 CR stripped from the heading", ROTATE,
     'heading=$(sed -n "${ENTRY_LINES[$i]}p" "$SESSION_LOG")',
     'heading=$(sed -n "${ENTRY_LINES[$i]}p" "$SESSION_LOG" | tr -d "\\r")',
     {"test_crlf_bytes_are_preserved_and_the_cr_leaks_into_stdout[bash]",
      "test_a_lone_cr_is_not_a_line_break[bash]"}),
    ("R7 an existing archive is kept", ROTATE,
     '    sed -n "${ENTRY_LINES[$i]},${end_line}p"',
     '    [[ -e "$ARCHIVE_DIR/$archive_filename" ]] || sed -n "${ENTRY_LINES[$i]},${end_line}p"',
     {"test_existing_archive_with_the_same_name_is_overwritten[bash]"}),
]


def _red_goldens(workdir: Path, golden: str) -> set:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider",
         "--rootdir", str(workdir), str(workdir / "tests" / golden)],
        capture_output=True, text=True,
    )
    # Only the bash variants: these mutations edit the bash, and the golden files also run
    # the Python ports, which a bash mutation cannot affect.
    red = {
        line.split(" - ")[0].split("::", 1)[1]
        for line in proc.stdout.splitlines() if line.startswith("FAILED ")
    }
    return {test for test in red if "[bash" in test}


def main() -> int:
    drifted = 0
    with tempfile.TemporaryDirectory() as tmp:
        for index, (name, script, old, new, expected) in enumerate(MUTATIONS):
            workdir = Path(tmp) / str(index)
            shutil.copytree(OVERLAY / "files", workdir / "files")
            (workdir / "tests").mkdir()
            shutil.copy(OVERLAY / "tests" / GOLDENS[script], workdir / "tests")
            target = workdir / "files" / script
            source = target.read_text()
            if source.count(old) != 1:
                print(f"STALE  {name}: replaced text occurs {source.count(old)}x, not once")
                drifted += 1
                continue
            target.write_text(source.replace(old, new))
            red = _red_goldens(workdir, GOLDENS[script])
            if red == expected:
                print(f"caught {name}: {len(red)} red")
                continue
            drifted += 1
            print(f"DRIFT  {name}")
            for test in sorted(expected - red):
                print(f"         expected red, stayed green: {test}")
            for test in sorted(red - expected):
                print(f"         unexpectedly red:           {test}")
    print(f"{len(MUTATIONS) - drifted}/{len(MUTATIONS)} mutations caught by exactly their goldens")
    return 1 if drifted else 0


if __name__ == "__main__":
    sys.exit(main())
