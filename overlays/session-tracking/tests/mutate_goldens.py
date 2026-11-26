"""Mutation controls for session-tracking's goldens and guards — proof that each CAN fail.

Not collected by pytest (no `test_` prefix). Run through the wrapper:
    overlays/scripts/mutate-goldens.sh

Each mutation applies one plausible drift to a scratch copy of ONE implementation — a bash
script under files/, or a Python port under src/ — runs the matching golden file, and compares
the goldens that went red FOR THAT IMPLEMENTATION ([bash…] or [python…] variants) with the set
expected below. Exit 0 only when every mutation is caught by EXACTLY its expected goldens —
a mutation caught by nothing means a golden that cannot fail; one caught by an unexpected
golden means the goldens no longer say what this table claims.

Lifetime: the bash rows retire at step 0.7, when the scripts become thin wrappers. A golden that
a decision FLIPPED (AB-D1/D8/D9) holds the bash as a strict xfail, so a bash mutation shows only
when it makes the bash produce the new answer (an XPASS); guards that only the port must keep —
the boundary walking second parents — are therefore Python rows.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

OVERLAY = Path(__file__).resolve().parent.parent
HARVEST, ROTATE = "files/handoff-harvest.sh", "files/rotate-session-log.sh"
HARVEST_PY = "src/sessiontracking/handoff/harvest.py"
ROTATE_PY = "src/sessiontracking/handoff/rotation.py"
ROOTS = "src/sessiontracking/roots.py"
HANDOFF_CLI = "src/sessiontracking/handoff/cli.py"
RESUME_CLI = "src/sessiontracking/resume/cli.py"
FILEIO = "src/sessiontracking/fileio.py"
ORCHESTRATOR = "src/sessiontracking/handoff/orchestrator.py"
STEPS = "src/sessiontracking/resume/steps.py"
GITIO = "src/sessiontracking/handoff/gitio.py"
RUNLOG = "src/sessiontracking/handoff/runlog.py"
GOLDENS = {
    HARVEST: "test_harvest_golden.py", HARVEST_PY: "test_harvest_golden.py",
    ROTATE: "test_rotate_golden.py", ROTATE_PY: "test_rotate_golden.py",
}

SHAPES_AND_HAZARD = {
    "test_shape1_merge_landing_after_a_handoff[bash]",
    "test_shape2_arc_merges_master_then_commits[bash]",
    "test_shape3_arc_moves_to_a_new_branch_after_the_old_one_merged[bash]",
    "test_newer_foreign_handoff_merged_in_becomes_the_boundary[bash]",
}

# The store-seam tests parametrized over the four layouts (test_store_seam.py) — S rows reuse it.
SEAM_LAYOUTS = ("default", "external", "in-project", "external-via-symlink")
SEAM_TESTS = (
    "test_a_handoff_commits_to_the_store_and_nowhere_else",
    "test_a_dirty_tracking_file_is_refused_before_anything_is_written",
    "test_a_failed_rotation_rolls_the_store_back",
    "test_a_rejected_commit_rolls_the_store_back_to_head",
    "test_a_rotation_that_fails_part_way_leaves_no_archive_file",
    "test_a_hand_edit_to_an_archived_file_is_refused_before_anything_is_written",
)

# (id, overlay-relative file, exact text replaced, replacement, tests expected to go red
#  [, test file — default: the implementation's golden file])
MUTATIONS = [
    ("H1 listing gets --first-parent --no-merges (AB-D1)", HARVEST,
     'git log "$HANDOFF_SHA"..HEAD', 'git log --first-parent --no-merges "$HANDOFF_SHA"..HEAD',
     SHAPES_AND_HAZARD),
    # --no-merges alone gives the AB-D1 answer only where a merge brought nothing in — AB-D1's case.
    ("H2 listing gets --no-merges only", HARVEST,
     'git log "$HANDOFF_SHA"..HEAD', 'git log --no-merges "$HANDOFF_SHA"..HEAD',
     {"test_shape1_merge_landing_after_a_handoff[bash]",
      "test_newer_foreign_handoff_merged_in_becomes_the_boundary[bash]"}),
    # H3 (boundary search gets --first-parent) and H6 (topological listing) RETIRED at 0.3: on
    # flipped goldens the mutated bash still differs from the new answer, so its strict xfail
    # holds and nothing can go red. H3's guard is a Python row; H6 has none — a first-parent
    # chain has one order.
    ("H4 boundary matched on the subject only", HARVEST,
     "HANDOFF_SHA=$(git log -n1 --format=%H --grep='^chore(session-handoff): session ' || true)",
     "HANDOFF_SHA=$(git log --format='%H %s' | grep -m1 '^[0-9a-f]* chore(session-handoff): "
     "session ' | cut -d' ' -f1 || true)",
     {"test_a_body_line_quoting_a_handoff_is_not_a_boundary[bash]"}),
    ("H5 fallback lists 19", HARVEST,
     "  git log -n 20 --format='%s'", "  git log -n 19 --format='%s'",
     {"test_no_handoff_falls_back_to_exactly_the_last_20[bash]"}),
    # ---- the harvest PORT (step 0.3): the guards only the port must keep -------------
    ("P1 boundary search gets --first-parent (H3, on the port)", HARVEST_PY,
     'run_git(repo_root, "log", "--format=%H%x1f%s",',
     'run_git(repo_root, "log", "--first-parent", "--format=%H%x1f%s",',
     {"test_shape1_merge_landing_after_a_handoff[python]",
      "test_shape3_arc_moves_to_a_new_branch_after_the_old_one_merged[python]",
      "test_newer_foreign_handoff_merged_in_becomes_the_boundary[python]"}),
    ("P2 listing loses --first-parent", HARVEST_PY,
     'LIST_FLAGS = ("--first-parent", "--no-merges")', 'LIST_FLAGS = ("--no-merges",)',
     {"test_shape2_arc_merges_master_then_commits[python]",
      "test_shape3_arc_moves_to_a_new_branch_after_the_old_one_merged[python]",
      "test_fallback_lists_first_parent_non_merges[python]"}),
    ("P3 boundary trusts the --grep pre-filter (body lines)", HARVEST_PY,
     "        if subject.startswith(HANDOFF_PREFIX):", "        if True:",
     {"test_a_body_line_quoting_a_handoff_is_not_a_boundary[python]"}),
    ("P4 fallback lists 19", HARVEST_PY,
     '"-n", str(FALLBACK_COUNT)', '"-n", str(FALLBACK_COUNT - 1)',
     {"test_no_handoff_falls_back_to_exactly_the_last_20[python]"}),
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
    # ---- the tracking-root resolver and its guards (step 0.4; permanent, not Phase-0-only) ----
    ("T1 guard removed from st-handoff", HANDOFF_CLI,
     "        check_v1_register_fits(roots)\n", "",
     {"test_st_handoff_refuses_a_non_default_root_before_doing_anything"}, "test_roots.py"),
    ("T2 guard removed from st-resume", RESUME_CLI,
     "        check_v1_register_fits(roots)\n", "",
     {"test_st_resume_refuses_a_non_default_root_and_prints_nothing"}, "test_roots.py"),
    ("T3 git config read without --local", ROOTS,
     '"config", "--local", "--get"', '"config", "--get"',
     {"test_a_value_in_global_config_is_ignored"}, "test_roots.py"),
    # An EMPTY value falls through whether or not the environment is read, so T4 cannot redden
    # the empty-value tests — T5 is what they guard.
    ("T4 environment ignored", ROOTS,
     "    from_env = environ.get(ENV_VAR)\n", "    from_env = None\n",
     {"test_environment_wins_over_git_config", "test_git_config_is_not_read_when_the_environment_decides",
      "test_a_relative_value_is_refused_and_named[.tracking]", "test_a_relative_value_is_refused_and_named[../shared]",
      "test_an_unexpandable_tilde_is_refused_not_a_crash",
      "test_st_handoff_refuses_a_non_default_root_before_doing_anything",
      "test_st_handoff_reports_a_relative_value_without_a_traceback",
      "test_st_resume_refuses_a_non_default_root_and_prints_nothing"}, "test_roots.py"),
    ("T5 empty value treated as a path", ROOTS,
     "    if not value:\n        return None\n", "",
     {"test_an_empty_value_means_not_set_and_falls_through[]",
      "test_an_empty_value_means_not_set_and_falls_through[   ]",
      "test_an_empty_value_means_not_set_and_falls_through[\\t\\n]"}, "test_roots.py"),
    ("T6 is_default without resolve()", ROOTS,
     "return self.tracking.resolve() == (self.project / DEFAULT_DIRNAME).resolve()",
     "return self.tracking == self.project / DEFAULT_DIRNAME",
     {"test_v1_guard_accepts_the_default_however_it_is_spelled[sub/../.claude]"}, "test_roots.py"),
    ("T7 no ~ expansion", ROOTS,
     "path = Path(value).expanduser()", "path = Path(value)",
     {"test_a_leading_tilde_is_expanded", "test_an_unexpandable_tilde_is_refused_not_a_crash"}, "test_roots.py"),
    ("T8 relative value accepted", ROOTS,
     "    if not path.is_absolute():\n", "    if False:\n",
     {"test_a_relative_value_is_refused_and_named[.tracking]", "test_a_relative_value_is_refused_and_named[../shared]",
      "test_a_relative_git_config_value_names_git_config",
      "test_st_handoff_reports_a_relative_value_without_a_traceback",
      "test_st_resume_refuses_a_non_default_root_and_prints_nothing"}, "test_roots.py"),
    ("T9 st-resume writes the platform encoding", RESUME_CLI,
     "    use_utf8_output()\n", "",
     # Under the ASCII default, stdout is ASCII too: the read-side test needs UTF-8 output as well.
     {"test_st_resume_prints_characters_the_ansi_code_page_lacks",
      "test_st_resume_reads_utf8_tracking_files_under_a_non_utf8_default"}, "test_console.py"),
    ("T10 st-harvest writes the platform encoding", HARVEST_PY,
     "    use_utf8_output()\n", "",
     {"test_st_harvest_prints_a_subject_the_ansi_code_page_lacks"}, "test_console.py"),
    # ---- the one read path and one write path (step 0.5; permanent) ------------------------------
    ("F1 read_text in the platform encoding", FILEIO,
     "    return path.read_text(encoding=ENCODING)\n", "    return path.read_text()\n",
     {"test_utf8_survives_a_platform_default_that_is_not_utf8"}, "test_fileio.py"),
    ("F2 write_text in text mode", FILEIO,
     "    write_bytes(path, text.encode(ENCODING))\n", "    path.write_text(text)\n",
     {"test_utf8_survives_a_platform_default_that_is_not_utf8"}, "test_fileio.py"),
    ("F3 no confirm step", FILEIO,
     "        if _read_back(temp) != data:\n", "        if False:\n",
     {"test_a_read_back_that_differs_is_refused"}, "test_fileio.py"),
    ("F4 no cleanup on failure", FILEIO,
     "        temp.unlink(missing_ok=True)\n", "        pass\n",
     {"test_a_read_back_that_differs_is_refused",
      "test_a_failing_rename_leaves_the_target_and_removes_the_temp"}, "test_fileio.py"),
    ("F5 permission bits not copied", FILEIO,
     "            shutil.copymode(path, temp)\n", "            pass\n",
     {"test_permission_bits_survive_the_rename"}, "test_fileio.py"),
    ("F6 a direct write instead of the rename", FILEIO,
     "        os.replace(temp, path)\n", "        path.write_bytes(data)\n",
     {"test_write_creates_the_file_and_leaves_no_temp", "test_a_stale_temp_file_from_a_crash_is_replaced",
      "test_the_temp_file_sits_beside_the_target",
      "test_a_failing_rename_leaves_the_target_and_removes_the_temp"}, "test_fileio.py"),
    ("F7 the orchestrator writes around fileio", ORCHESTRATOR,
     "        fileio.write_text(repo_root / rel, text)\n", "        (repo_root / rel).write_text(text)\n",
     {"test_no_module_reads_or_writes_a_file_except_through_fileio"}, "test_fileio.py"),
    ("F8 resume reads the log around fileio", STEPS,
     "    return _extract_next_section(fileio.read_text(log))\n", "    return _extract_next_section(log.read_text())\n",
     {"test_st_resume_reads_utf8_tracking_files_under_a_non_utf8_default"}, "test_console.py"),
    ("F9 resume decodes command output in the platform encoding", STEPS,
     'capture_output=True, encoding="utf-8", errors="replace",', "capture_output=True, text=True,",
     {"test_st_resume_reads_utf8_tracking_files_under_a_non_utf8_default"}, "test_console.py"),
    ("F10 the git adapter decodes in the platform encoding", GITIO,
     '            encoding="utf-8",  # git', '            text=True,  # git',
     {"test_no_subprocess_output_is_decoded_in_the_platform_encoding"}, "test_fileio.py"),
    # ---- the store seam (step 0.6; permanent) ----------------------------------------------------
    # Each row is one way the orchestrator could again assume tracking root == project root.
    ("S1 the archive is rooted at the project again", ORCHESTRATOR,
     "        paths.append(roots.archive)   # follows the TRACKING root; the adapter roots it at the store\n",
     "        paths.append(roots.project / roots.archive.relative_to(roots.project))\n",
     {f"test_a_handoff_commits_to_the_store_and_nowhere_else[{layout}]"
      for layout in ("external", "external-via-symlink")}, "test_store_seam.py"),
    ("S2 the adapter roots paths without resolving them", GITIO,
     "                specs.append(path.resolve().relative_to(root).as_posix())\n",
     "                specs.append(path.relative_to(root).as_posix())\n",
     {f"{test}[external-via-symlink]" for test in SEAM_TESTS}, "test_store_seam.py"),
    ("S3 the adapter takes a relative path, as before 0.6", GITIO,
     '                raise StoreError(f"{path} is a relative path; the store at {root} takes absolute paths only")\n',
     "                specs.append(path.as_posix())\n                continue\n",
     {"test_a_relative_path_is_refused"}, "test_gitio.py"),
    ("S4 a path outside the store escapes the precondition", ORCHESTRATOR,
     "    except StoreError as exc:\n", "    except ZeroDivisionError as exc:\n",
     {"test_tracking_files_outside_the_store_are_refused_before_anything_is_written"}, "test_store_seam.py"),
    # Retargeted by AB-D12: the adapter refuses the relative paths, and _roll_back REPORTS that.
    ("S5 the rollback names register-relative paths", ORCHESTRATOR,
     "        undo = commit_paths if staged else _absolute(repo_root, touched)\n",
     "        undo = touched\n",
     {f"{test}[{layout}]" for test in ("test_a_failed_rotation_rolls_the_store_back",
                                       "test_a_rejected_commit_rolls_the_store_back_to_head",
                                       "test_a_rotation_that_fails_part_way_leaves_no_archive_file")
      for layout in SEAM_LAYOUTS}, "test_store_seam.py"),
    # Every test goes red, the dirty-file ones only because they name the refusal's CAUSE: a guard
    # that refuses every path for the wrong reason would otherwise pass them vacuously.
    ("S6 the orchestrator hands git register-relative paths", ORCHESTRATOR,
     "    return [repo_root / rel for rel in rels]\n", "    return [Path(rel) for rel in rels]\n",
     {f"{test}[{layout}]" for test in SEAM_TESTS for layout in SEAM_LAYOUTS}
     | {"test_tracking_files_outside_the_store_are_refused_before_anything_is_written"},
     "test_store_seam.py"),
    # ---- the rollback restores HEAD (AB-D12; permanent) -------------------------------------------
    ("S7 the rollback restores from the index again", GITIO,
     '        self._run(["checkout", "--no-overlay", "HEAD", "--", *self._pathspecs(paths)])\n',
     '        self._run(["checkout", "--", *self._pathspecs(paths)])\n',
     {f"test_a_rejected_commit_rolls_the_store_back_to_head[{layout}]" for layout in SEAM_LAYOUTS},
     "test_store_seam.py"),
    ("S8 the rollback leaves the staged archive in the index", ORCHESTRATOR,
     "        undo = commit_paths if staged else _absolute(repo_root, touched)\n",
     "        undo = _absolute(repo_root, touched)\n",
     {f"test_a_rejected_commit_rolls_the_store_back_to_head[{layout}]" for layout in SEAM_LAYOUTS},
     "test_store_seam.py"),
    ("S9 an untracked archive leftover survives the rollback", ORCHESTRATOR,
     "        for path in _listing(archive) - archived_before:\n            path.unlink()\n",
     "        pass\n",
     {f"test_a_rotation_that_fails_part_way_leaves_no_archive_file[{layout}]" for layout in SEAM_LAYOUTS},
     "test_store_seam.py"),
    ("S10 the precondition ignores archive/", ORCHESTRATOR,
     "    refusal = _precondition(git, [*_absolute(repo_root, touched), roots.archive])\n",
     "    refusal = _precondition(git, _absolute(repo_root, touched))\n",
     {f"test_a_hand_edit_to_an_archived_file_is_refused_before_anything_is_written[{layout}]"
      for layout in SEAM_LAYOUTS}, "test_store_seam.py"),
    ("S11 a failing rollback escapes run_handoff", ORCHESTRATOR,
     "    except Exception as exc:\n        return str(exc) or type(exc).__name__\n",
     "    except ZeroDivisionError as exc:\n        return str(exc) or type(exc).__name__\n",
     {"test_a_rollback_that_fails_is_reported_not_raised"}, "test_orchestrator.py"),
    ("S12 the report claims a failed rollback rolled back", RUNLOG,
     '    else:  # the rollback itself failed (AB-D12) — never claim otherwise\n        status = "failed — NOT rolled back"\n',
     '    else:\n        status = "rolled back"\n',
     {"test_format_report_failed_rollback_never_claims_rolled_back"}, "test_runlog.py"),
]


def _red_goldens(workdir: Path, golden: str, target: str, by_variant: bool) -> set:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider",
         "--rootdir", str(workdir), str(workdir / "tests" / golden)],
        capture_output=True, text=True,
    )
    red = {
        line.split(" - ")[0].split("::", 1)[1]
        for line in proc.stdout.splitlines() if line.startswith("FAILED ")
    }
    # The variant filter belongs to the GOLDEN files — the ones parametrized over implementations.
    # Keying it on the mutated file instead dropped every plain test of a port file (T10's first run).
    if not by_variant:
        return red
    # Judge only the mutated implementation's variants: a bash mutation cannot reach the port.
    variant = "[bash" if target.startswith("files/") else "[python"
    return {test for test in red if variant in test}


def main() -> int:
    drifted = 0
    with tempfile.TemporaryDirectory() as tmp:
        for index, (name, script, old, new, expected, *test_file) in enumerate(MUTATIONS):
            by_variant = not test_file  # the implementation's own golden file
            test_file = test_file[0] if test_file else GOLDENS[script]
            workdir = Path(tmp) / str(index)
            shutil.copytree(OVERLAY / "files", workdir / "files")
            shutil.copytree(OVERLAY / "src", workdir / "src")
            shutil.copy(OVERLAY / "pyproject.toml", workdir)  # pythonpath = ["src"]
            (workdir / "tests").mkdir()
            shutil.copy(OVERLAY / "tests" / test_file, workdir / "tests")
            shutil.copy(OVERLAY / "tests" / "conftest.py", workdir / "tests")  # the suite's isolation
            target = workdir / script
            source = target.read_text()
            if source.count(old) != 1:
                print(f"STALE  {name}: replaced text occurs {source.count(old)}x, not once")
                drifted += 1
                continue
            target.write_text(source.replace(old, new))
            red = _red_goldens(workdir, test_file, script, by_variant)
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
