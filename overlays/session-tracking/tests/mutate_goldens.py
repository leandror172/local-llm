"""Mutation controls for session-tracking's goldens and guards — proof that each CAN fail.

Not collected by pytest (no `test_` prefix). Run through the wrapper:
    overlays/scripts/mutate-goldens.sh

Each mutation applies one plausible drift to a scratch copy of ONE file — a wrapper script under
files/, or a module under src/ — runs the matching test file, and compares the tests that went red
(for a golden file, in the variants that file's code runs in) with the set expected below. Exit 0 only when every mutation is caught by EXACTLY its expected goldens —
a mutation caught by nothing means a golden that cannot fail; one caught by an unexpected
golden means the goldens no longer say what this table claims.

Since step 0.7 the scripts under files/ are thin wrappers that exec the ports, so the goldens run
two variants of ONE implementation — in-process ([python…]) and through the wrapper ([wrapper…]).
A port mutation is judged on both; a wrapper mutation on the wrapper variants, or on
test_wrappers.py. The bash rows (H, R) retired with the bash; R1–R7 returned as Q1–Q7 on the port.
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
ARC = "src/sessiontracking/arc.py"
# arc.py anchors that occur once in the CODE — each also has a near-twin in a docstring.
ARC_CREATED_CHECK = "if isinstance(self.created, datetime) or not isinstance(self.created, date):"
ARC_DUMP_LINE = ('    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, '
                 'default_flow_style=False, width=float("inf"))\n')
ARC_TEXT_FIELDS = ("branch", "title", "phase", "ticket")
ARC_RETYPED_KEY_NAMES = {f"test_an_unknown_field_yaml_retypes_is_refused_not_crashed_on[{case}]"
                         for case in ("bool-key", "bool-and-str-keys", "int-key")}
REGISTRY_IO = "src/sessiontracking/register/registry_io.py"
SCHEMA = "src/sessiontracking/register/schema.py"
LOCATOR = "src/sessiontracking/register/locator.py"
REGION = "src/sessiontracking/resume/region.py"
PAYLOAD = "src/sessiontracking/handoff/payload.py"
GUARDS = "src/sessiontracking/handoff/guards.py"
VERIFIER = "src/sessiontracking/handoff/verifier.py"


def _ids(test: str, *cases: str) -> set:
    return {f"{test}[{case}]" for case in cases}


V2_LEAVES_ROOT = "test_a_file_that_could_leave_the_tracking_root_is_refused"
V2_ARC_SEGMENT = "test_an_arc_role_needs_exactly_one_whole_arc_segment"
V2_SHARED = "test_a_shared_role_has_no_placeholder"
V2_ARC_NAME = "test_instantiate_refuses_a_name_that_is_not_one_folder"
#: Every test of schema 2's rules — what removing the validator turns red, and nothing else.
V2_RULE_TESTS = (
    _ids("test_a_bad_scope_is_refused", "empty", "null", "number", "yes-is-bool", "capitalised",
         "unknown", "list")
    | _ids(V2_LEAVES_ROOT, "posix-absolute", "windows-drive", "windows-drive-relative", "backslash",
           "unc-like", "dotdot-first", "dotdot-inside", "dot", "empty-segment", "trailing-slash")
    | _ids("test_a_file_that_is_not_a_path_is_refused", "empty", "null", "number", "list")
    | _ids("test_a_role_that_is_not_a_mapping_is_refused", "null", "list", "string")
    | _ids(V2_SHARED, "arc-placeholder", "stray-brace", "other-placeholder")
    | _ids(V2_ARC_SEGMENT, "no-placeholder", "placeholder-plus-suffix", "two-placeholders",
           "part-of-a-segment", "format-conversion", "format-attribute", "empty-braces",
           "doubled-braces", "wrong-case", "other-placeholder")
    | {"test_a_missing_scope_is_refused", "test_every_v2_refusal_names_the_file"}
)
ARC_DUPLICATED = "test_a_duplicated_arc_marker_is_refused"
ARC_NAMES_MARKER = "test_an_arc_refusal_names_the_marker_it_looked_for"
EVERY_PREFIX_COUNTED = "test_every_prefix_the_locator_can_find_is_counted"
#: What v11's verifier — a marker invariant that sees `ref:` only — lets through (step 1.3).
ARC_MARKER_REFUSALS = (
    _ids("test_a_payload_that_duplicates_an_arc_marker_is_rejected", "open", "close")
    | {"test_a_payload_that_drops_an_arc_marker_is_rejected"}
    | _ids("test_a_payload_that_adds_an_arc_marker_to_a_shared_block_is_rejected", "open", "close")
    | _ids(EVERY_PREFIX_COUNTED, "open-arc", "close-arc")
)
# ---- fetch with hash (step 1.4): tests/test_region_fetch.py, by what each one needs to succeed ----
FETCH_ARC_NAMES = _ids("test_an_arc_name_that_is_not_one_folder_is_refused",
                       "dotdot", "nested", "empty", "dot", "template", "leading-space")
FETCH_ARC_ROLE = _ids("test_an_arc_role_is_fetched_from_the_named_arc", "P3", "handoff")
#: Every test that fetches from a schema-2 register and expects the region back.
FETCH_V2_OK = FETCH_ARC_ROLE | {
    "test_a_schema_2_file_is_joined_to_the_tracking_root_at_the_default_root",
    "test_rendering_runs_a_schema_2_register_since_step_2_1",
    "test_a_shared_role_may_be_fetched_with_an_arc_named",
}
#: The two tests step 3.2 inverted (they read a schema-2 register from a plain folder named by the environment
#: and by git config; now the fetch refuses that folder as no tracking store). What they proved moved to
#: tests/test_resume_store_check.py, as two positive stories against a real store.
FETCH_NO_STORE = {
    "test_a_plain_folder_named_by_the_environment_is_refused_by_the_fetch_as_no_tracking_store",
    "test_a_plain_folder_named_by_git_config_is_refused_by_the_fetch_as_no_tracking_store",
}
#: Every test that fetches from a schema-1 register and expects the region back.
FETCH_V1_OK = {
    "test_a_region_is_printed_as_a_base_line_then_its_interior_byte_for_byte",
    "test_a_field_role_prints_its_value", "test_an_empty_block_has_a_base_of_its_own",
    "test_the_fetch_needs_no_resume_config", "test_the_base_follows_the_region_and_nothing_else",
    "test_crlf_on_disk_gives_the_base_of_the_lf_text",
    "test_a_schema_1_file_is_joined_to_the_project_root",
    "test_the_same_folder_is_fetched_from_when_it_is_the_default_root",
}
# ---- the handoff's concurrency guards (step 1.5): tests/test_handoff_guards.py ----
STALE_REFUSED = "test_two_sessions_in_one_checkout_the_second_is_refused"
STALE_RETRY = "test_the_refused_session_fetches_again_and_goes_through"
STALE_AT_PROMOTE = "test_a_base_gone_stale_between_stage_and_promote_is_refused_at_promote"
STALE_IN_MEMORY = "test_a_base_that_is_not_the_regions_is_refused_and_blamed_on_the_payload"
BASE_FORMAT = _ids("test_a_base_that_is_not_16_lowercase_hex_is_a_validation_error",
                   "uppercase", "15-digits", "17-digits", "not-hex", "prefixed")
BASE_ON_NON_REPLACE = _ids("test_a_base_on_a_block_that_does_not_replace_is_a_validation_error", "append", "log-entry")
REAL_GIT_GUARDS = "test_the_guards_trip_on_a_real_detached_worktree_and_a_real_other_branch"
LAYOUT_VALUES = _ids("test_a_layout_value_that_is_not_one_folder_name_is_refused",
                     "yaml-bool", "number", "empty", "null", "two-segments", "backslash", "parent", "here",
                     "placeholder", "leading-space", "drive", "list", "no-is-bool")
ROLE_FENCED = "test_a_role_may_not_point_into_what_the_handoff_owns"
SCHEMA2 = "src/sessiontracking/handoff/schema2.py"
# ---- tasks in a schema-2 register (step 1.7, slice A): tests/test_register_tasks.py ----
TASK_KEY_REFUSED = "test_a_key_that_is_not_a_task_key_is_refused_and_says_what_to_write"
TASK_KEY_NOT_TEXT = ("no-is-bool", "on-is-bool", "a-number", "list", "mapping")
TASK_KEY_BAD_TEXT = ("leading-digit", "lowercase", "mixed-case", "hyphen", "an-id-not-a-key", "seven", "empty",
                     "leading-space", "trailing-space", "newline", "not-ascii")
TASK_KEY_NULL = _ids("test_a_key_stated_with_no_value_is_refused_not_defaulted", "no-value", "tilde", "null")
TASK_KEY_STATED = "test_the_register_states_the_key"
TASK_LOCATOR = "test_a_checkoff_role_whose_locator_is_not_a_checklist_is_refused"
TASK_APPEND = "test_an_append_role_on_a_task_file_files_tasks"
TASK_ARC_NAME = _ids("test_a_task_file_is_never_derived_from_a_name_that_is_not_one_folder",
                     "parent", "two-segments", "empty", "here", "placeholder", "leading-space", "none")
TASK_SCHEMA_1 = _ids("test_schema_1_finds_its_task_file_by_name_not_here",
                     "task_files", "every_task_file", "is_task_append")
ROLLBACK = "test_a_failed_handoff_leaves_the_store_at_head"
ROLLBACK_BEFORE_ADD = _ids(ROLLBACK, "arc-first-before-add", "arc-later-before-add",
                           "no-arc-first-before-add", "no-arc-later-before-add")
ROLLBACK_AT_COMMIT = _ids(ROLLBACK, "arc-first-at-commit", "arc-later-at-commit",
                          "no-arc-first-at-commit", "no-arc-later-at-commit")
ARC_WRITES = "test_an_arc_handoff_writes_its_entry_its_region_and_its_boundary_in_one_commit"
ARC_SECOND = "test_an_arcs_second_handoff_takes_the_next_number_and_moves_the_boundary"
OFF_BRANCH = "test_an_arc_handoff_off_its_bound_branch_is_refused_and_nothing_is_staged"
MOVED_BRANCH = "test_a_branch_change_between_stage_and_promote_is_refused_and_the_run_waits"
DETACHED = "test_a_detached_head_is_refused_before_the_arc_is_even_looked_up"
FORGOTTEN_ARC = "test_a_no_arc_handoff_on_an_open_arcs_branch_is_refused_and_says_the_flag"
UNREADABLE_ARC = "test_an_arc_file_that_cannot_be_read_stops_a_no_arc_handoff"
REPEATED = "test_a_promote_repeated_after_a_crash_reports_the_commit_it_already_made"
ENTRY = "src/sessiontracking/entry.py"
ENTRY_REFUSED = "test_an_entry_this_package_will_not_read_is_refused_and_says_which_file"
SLUG_SAFE = "test_a_slug_is_safe_in_a_file_name_on_every_platform_and_never_too_long"
# ---- a run's name is its own (step 1.6, slice A): tests/test_runlog.py, tests/test_handoff_guards.py ----
RUN_NAME_LINE = '    handle = f"{prefix}-{timestamp}-{suffix()}"\n'
RUN_NAME_WITHOUT_SUFFIX = '    handle = f"{prefix}-{timestamp}"\n'
RUN_NEVER_NESTED = _ids("test_a_run_is_never_moved_into_a_directory_that_already_exists",
                        "success", "failed", "aborted")
# ---- tasks in a schema-2 handoff (step 1.7, slice B): tests/test_handoff_v2_tasks.py ----
TASKS_PY = "src/sessiontracking/handoff/tasks.py"
V2T = "test_handoff_v2_tasks.py"
T_OWN = "test_an_arc_files_a_task_to_its_own_file"
T_SHARED = "test_an_arc_files_a_general_task_to_the_shared_file_under_its_own_key"
T_NO_ARC = "test_outside_any_arc_a_task_takes_the_registers_key"
T_OTHER_KEY = "test_the_register_states_another_key_and_t_is_then_refused"
T_KEY = "test_a_task_under_another_key_is_refused_and_says_whose_key"
T_DONE = "test_a_done_task_is_filed_by_the_same_rules"
T_NO_ID = "test_a_task_line_with_no_id_where_a_checkoff_looks_is_refused"
T_NO_ID_ALL = _ids(T_NO_ID, "none", "lowercase", "no-number", "key-too-long", "dotted", "past-the-window")
T_STRADDLE = "test_an_id_straddling_the_window_is_read_as_the_locator_reads_it"
T_TWO_IDS = "test_a_task_line_with_two_ids_in_the_window_is_refused"
T_PAST = "test_a_second_id_past_the_window_is_description"
T_NO_LINE = "test_a_task_block_with_no_task_line_is_refused"
T_AROUND = "test_lines_around_a_task_line_are_not_checked"
T_TAKEN = "test_an_id_already_on_any_task_line_of_any_task_file_is_refused"
T_TAKEN_ALL = _ids(T_TAKEN, "own-file-open", "shared-file-done", "another-arcs-file")
T_REPEATS = "test_ids_the_files_already_repeat_do_not_refuse_a_new_one"
T_GAP = "test_a_gap_in_the_numbers_is_allowed"
T_TWICE = "test_an_id_filed_twice_in_one_payload_is_refused"
T_TAKEN_LATE = "test_an_id_taken_between_stage_and_promote_is_refused_at_promote"
T_FLIP = "test_a_checkoff_is_flipped_in_whichever_task_file_holds_it"
T_NO_ARC_FLIPS = "test_a_session_outside_any_arc_checks_off_an_arcs_task"
T_NOWHERE = "test_a_checkoff_no_task_file_holds_open_is_refused"
T_NOWHERE_ALL = _ids(T_NOWHERE, "already-done", "never-filed", "longer-than-an-open-id")
T_TWO_FILES = "test_a_checkoff_open_in_two_task_files_is_refused_naming_both"
T_TWO_LINES = "test_a_checkoff_open_twice_in_one_file_is_the_same_refusal"
T_FILED_AND_CHECKED = "test_a_checkoff_of_a_task_this_payload_files_is_refused"
T_CLOSED_LATE = "test_a_checkoff_done_by_hand_between_stage_and_promote_is_refused_at_promote"
T_ONE_PASS = "test_an_append_and_a_checkoff_in_one_file_are_one_pass"
T_THREE_FILES = "test_an_arc_files_to_both_files_and_checks_off_in_a_third"
T_ARC_NONE = "test_a_task_filed_to_an_arc_with_no_task_file_is_refused_naming_st_arc_start"
T_ARC_NONE_SHARED = "test_an_arc_with_no_task_file_still_files_to_the_shared_file_and_checks_off"
T_ARC_FILE_LATE = "test_an_arc_task_file_removed_between_stage_and_promote_is_refused_at_promote"
T_SHARED_MISSING = _ids("test_a_missing_shared_task_file_is_refused_when_the_handoff_works_tasks", "filing", "checkoff")
T_SHARED_LATE = "test_a_shared_task_file_removed_between_stage_and_promote_is_refused_at_promote"
T_ODD_FOLDER = "test_a_folder_under_arcs_that_cannot_be_an_arc_is_refused_not_crashed_on"
T_DIRTY = "test_an_uncommitted_change_to_another_arcs_task_file_refuses_a_checkoff"
T_ROLLBACK = _ids("test_a_failed_handoff_restores_every_task_file_it_wrote", "before-add", "at-commit")
T_MERGE_SHARED = "test_two_arcs_filing_to_the_shared_file_conflict_at_merge"
T_MERGE_OWN = "test_two_arcs_filing_to_their_own_files_merge_cleanly"
T_MERGE_CHECKOFF = "test_a_cross_arc_checkoff_merges_cleanly_and_the_task_stays_closed"
T_MERGE_ADJACENT = "test_a_cross_arc_checkoff_next_to_the_append_conflicts"
T_TOP_KEY = _ids("test_a_schema_2_register_with_a_top_level_key_nothing_reads_is_refused",
                 "hyphen", "typo", "yaml-bool-key", "a-layout-key-at-the-top")
T_EVERY_KEY = "test_every_key_a_schema_2_register_may_carry_loads"
T_V1_KEYS = "test_schema_1_does_not_read_its_top_level_keys"
T_CLI_KEY = "test_the_handoff_refuses_the_register_before_anything_else"
T_NO_TASK_FILE = "test_a_register_with_no_task_file_refuses_a_checkoff"
T_DIRTY_NO_WORK = "test_an_uncommitted_task_file_does_not_stop_a_handoff_with_no_task_work"
T_SHARED_NO_WORK = "test_a_missing_shared_task_file_does_not_stop_a_handoff_with_no_task_work"
T_DIRTY_FILING = "test_an_uncommitted_change_to_another_task_file_refuses_a_filing"
T_PREFIX = "test_an_id_is_matched_whole_never_as_a_prefix"
T_NO_ARCS = "test_a_repository_with_no_arcs_folder_files_and_checks_off"
T_ARC_TO_MISSING_SHARED = "test_an_arc_filing_to_a_missing_shared_task_file_is_refused_as_the_shared_files"
# ---- an amend under schema 2 (step 1.7, slice C; AB-D21 (6)): tests/test_handoff_v2_amend.py ----
V2A = "test_handoff_v2_amend.py"
A_WRITES = "test_an_arc_amend_files_and_checks_off_in_one_commit_titled_by_the_newest_entry"
A_NO_ARC = "test_an_amend_outside_any_arc_is_titled_by_the_entry_latest_names"
A_HIGHEST = "test_an_amend_is_titled_by_the_arcs_highest_entry"
A_AT_PROMOTE = "test_the_entry_an_amend_is_titled_by_is_read_at_promote"
A_NON_TASK = "test_a_non_task_append_is_amended_too"
A_TWO = "test_two_amends_to_one_entry_both_commit"
A_REPEATED = "test_a_repeated_amend_promote_reports_its_commit_and_that_it_was_an_amend"
A_BOUNDARY = "test_an_amend_leaves_the_harvest_boundary_where_the_handoff_put_it"
A_REPLACE = "test_an_amend_may_not_replace_a_region"
A_CHECKOFF_BLOCK = "test_an_amend_checks_off_through_checkoffs_not_a_block"
A_NO_ENTRY_SECTION = "test_an_amend_writes_no_entry"
A_TITLE = "test_an_amend_has_no_title_of_its_own_and_a_blank_one_is_none"
A_PHASE = "test_an_amend_does_not_set_a_phase"
A_NOTHING = _ids("test_an_amend_that_would_change_nothing_is_refused", "empty", "a-blank-block", "empty-checkoffs")
A_ARC_SCOPED = "test_an_arc_scoped_block_in_an_amend_needs_the_arc"
A_FLAG = "test_amend_beside_a_handle_is_refused_and_the_run_waits"
A_GUARDS = "test_an_amend_is_refused_at_stage_where_a_handoff_is"
A_MOVED = "test_a_branch_change_between_an_amends_stage_and_promote_is_refused_and_the_run_waits"
A_CLOSED_LATE = "test_an_arc_closed_between_an_amends_stage_and_promote_is_refused"
A_NO_ENTRY = _ids("test_an_amend_with_no_entry_yet_to_name_is_refused", "arc", "no-arc")
A_ENTRY_GONE = "test_an_entry_removed_between_an_amends_stage_and_promote_is_refused_at_promote"
A_STALE = "test_an_amend_refuses_a_stale_latest"
A_TASK_RULES = "test_an_amend_meets_the_task_rules_of_a_handoff"
A_BARE = "test_an_amend_filing_to_an_arc_with_no_task_file_is_refused_naming_st_arc_start"
A_CROSS = "test_an_amend_checks_off_in_another_arcs_file_from_outside_any_arc"
A_PRECONDITION = "test_an_amend_is_refused_by_the_precondition"
A_ROLLBACK = _ids("test_a_failed_amend_leaves_the_store_at_head", "before-add", "at-commit")
A_DETACHED_LATE = "test_a_detached_head_between_an_amends_stage_and_promote_is_refused_and_the_run_waits"
A_BOUND_LATE = "test_an_arc_bound_to_the_branch_between_an_amends_stage_and_promote_is_refused"
#: Every test that promotes an amend through to its commit, or asserts a stage's `amend` — what an
#: amend run as a handoff breaks (the handoff then builds an entry from a payload that has none).
A_PROMOTED = ({A_WRITES, A_NO_ARC, A_HIGHEST, A_AT_PROMOTE, A_NON_TASK, A_TWO, A_REPEATED, A_BOUNDARY, A_FLAG,
               A_ENTRY_GONE, A_CROSS} | _ids(A_TITLE, "blank", "spaces") | A_ROLLBACK)
# ---- the KEY-N prefix rule (step 1.8, slice A; ARC-D13 (2)): tests/test_live_key_examples.py ----
LIVE_KEY_TESTS = "test_live_key_examples.py"
LIVE_KEY_NOT = "test_a_key_continued_on_its_left_or_not_followed_by_a_number_is_not"
LIVE_KEY_IS = "test_a_key_then_a_hyphen_and_a_digit_is_an_id_prefix"
# ---- a new arc's key and name (step 1.8, slice A; ARC-D13, AB-D22): tests/test_arc_keys.py ----
ARC_KEYS = "src/sessiontracking/arcs/keys.py"
SCAFFOLD = "src/sessiontracking/arcs/scaffold.py"
KT = "test_arc_keys.py"
KR_EVERY = "test_every_local_branch_remote_tracking_ref_and_the_working_tree_is_read"
KR_MANY = "test_one_arc_yaml_on_many_refs_is_one_record_naming_each_ref"
KR_REMOTE = "test_a_remote_tracking_ref_is_read_without_its_local_branch"
KR_WT = "test_the_working_tree_arcs_folder_is_read_too"
KR_BOTH = "test_an_arc_seen_on_a_ref_and_in_the_working_tree_names_both_working_tree_first"
KR_STUB = "test_a_folder_without_arc_yaml_is_a_folder_in_use_that_holds_no_key"
KR_FOLDERS = "test_every_folder_names_where_it_was_seen"
#: The scan's cost (step 2.2): one `for-each-ref`, one batch for the folders, one for the records.
K_THREE = "test_the_refs_are_read_in_three_git_processes_however_many_there_are"
K_TAKEN = "test_a_key_another_arc_holds_is_refused"
K_WHERE = "test_the_refusal_names_where_the_key_was_seen"
K_NAME = "test_an_arc_folder_name_in_use_is_refused"
K_GPT = "test_gpt_is_refused_because_tracked_text_says_gpt_5"
K_SCAN = "test_the_scan_counts_tracked_text_only_with_the_locators_boundary"
K_FIVE = "test_up_to_five_lines_are_shown_and_none_is_called_more"
K_RES_TASK = "test_the_registers_task_key_is_reserved"
K_RES_T = "test_a_one_letter_task_key_is_refused_by_format_not_as_reserved"
K_RES_S = "test_the_no_arc_handle_letter_is_reserved_in_either_case"
K_FORMAT = _ids("test_a_malformed_key_is_refused_before_anything_is_read",
                "lowercase", "one-letter", "hyphen", "digit-first", "seven", "empty")
K_NAME_FORMAT = _ids("test_a_name_that_is_not_one_folder_is_refused", "parent", "nested", "empty", "template")
K_U_REFUSES = "test_an_unreadable_arc_yaml_on_any_ref_refuses_naming_the_ref_and_the_file"
K_U_UTF8 = "test_a_file_that_is_not_utf_8_is_unreadable_too"
K_U_WT = "test_an_unreadable_arc_yaml_in_the_working_tree_names_the_working_tree"
KR_UNFETCHED = "test_a_ref_only_on_the_unfetched_remote_is_not_seen"
K_U_REPORTED = "test_an_unreadable_arc_yaml_is_reported_by_the_reader_not_raised"
K_TREE = "test_an_arc_yaml_that_is_a_folder_is_unreadable"
K_SPACE = "test_a_folder_name_with_a_space_and_no_arc_yaml_is_a_folder_in_use"
K_SPACE_MISSING = "test_a_missing_request_whose_path_has_a_space_is_none"
K_NOT_WHOLE = "test_output_that_is_not_whole_answers_is_refused"
K_FEWER = "test_fewer_answers_than_requests_is_refused"
K_LAYOUT = "test_the_arcs_folder_is_the_layouts"
K_SCHEMA1 = "test_a_schema_1_register_is_refused_as_one"
# ---- the scaffold (step 1.8, slice A; AB-D22 (2)): tests/test_arc_scaffold.py ----
ST = "test_arc_scaffold.py"
S_GOLDEN = "test_the_scaffold_is_arc_yaml_and_one_file_per_arc_file"
S_CHECKLIST_ONLY = "test_a_file_with_only_a_checklist_role_is_its_title"
S_SHARED = "test_shared_roles_add_nothing"
S_MARKERS = "test_markers_are_arc_markers_and_the_verifier_counts_them"
S_SHARED_ANY = "test_a_shared_role_of_any_locator_is_not_the_scaffolds"
S_REFUSED = "test_an_arc_role_the_scaffold_cannot_satisfy_is_refused"
S_REFUSED_ALL = _ids(S_REFUSED, "field", "structural", "structural-matching-a-scaffold-heading")
#: Every scaffold test that builds from ARC_ROLES and expects no refusal.
S_BUILDS = {S_GOLDEN, "test_its_arc_yaml_reads_back_as_the_meta", S_SHARED, "test_the_layout_names_the_arcs_folder",
            "test_the_output_is_byte_stable", "test_the_input_register_is_not_changed",
            "test_every_arc_role_is_found_in_the_scaffold",
            "test_the_task_files_are_the_scaffolds_and_its_append_role_files_tasks", S_MARKERS,
            "test_two_roles_on_one_block_make_one_marker_pair", S_SHARED_ANY}
# ---- an amend is not harvest's subject boundary (AB-D21 (6)) ----
HA_BETWEEN = "test_work_between_a_handoff_and_its_amend_is_still_listed"
HA_AT_HEAD = "test_an_amend_at_head_lists_the_work_before_it"
HA_TWICE = "test_every_amend_of_one_session_is_skipped"
HA_TITLED = "test_a_handoff_titled_amend_is_a_boundary"
HA_UNPAIRED = "test_an_amend_no_older_handoff_names_is_the_boundary_as_before"
HA_SUFFIX = "test_a_title_that_only_ends_in_amend_is_a_title"
HA_NO_ARC = "test_without_an_arc_work_between_a_handoff_and_its_amend_is_still_listed"
HA_FALLBACK = "test_on_the_arcs_fallback_work_between_a_handoff_and_its_amend_is_still_listed"
# ---- st-arc (step 1.8, slice B; AB-D22): tests/test_arc_{start,adopt_bind,list,engine}.py ----
LIFECYCLE = "src/sessiontracking/arcs/lifecycle.py"
ARC_GITOPS = "src/sessiontracking/arcs/gitops.py"
LISTING = "src/sessiontracking/arcs/listing.py"
ARC_CLI = "src/sessiontracking/arcs/cli.py"
SST, SAB, SLT, SEN = "test_arc_start.py", "test_arc_adopt_bind.py", "test_arc_list.py", "test_arc_engine.py"
TS_MAIN = "test_start_branches_from_the_remotes_default_switches_and_commits_the_scaffold"
TS_FROM = "test_from_branch_and_title_are_taken"
TS_SUB = "test_start_from_a_subfolder_works_on_the_work_trees_top"
TS_NODEF = "test_without_a_remote_default_branch_start_asks_for_from"
TS_AHEAD = "test_a_local_default_branch_ahead_of_the_remote_is_refused_naming_both"
TS_BEHIND = "test_a_local_default_branch_behind_the_remote_is_no_reason_to_refuse"
TS_NOREF = "test_from_a_ref_that_names_no_commit_is_refused"
TS_EXISTS = "test_a_branch_that_exists_is_refused"
TS_BADNAME = "test_a_branch_name_git_would_refuse_is_refused_first"
TS_DIRTY = _ids("test_uncommitted_changes_to_tracked_files_are_refused_in_place", "unstaged", "staged")
TS_UNTRACKED = "test_an_untracked_file_does_not_stop_an_in_place_start"
TS_KEY = "test_the_key_checks_run_before_anything_is_created"
TS_TEXT = "test_the_key_checks_run_again_on_the_branch_points_own_text"
TS_NAME = "test_a_name_in_use_is_refused"
TS_UNBORN = "test_an_unborn_branch_is_refused_in_place"
TS_REF1 = "test_a_branch_point_whose_register_is_schema_1_is_refused_and_undone"
TS_REJECT = "test_a_rejected_commit_leaves_the_checkout_as_it_was"
TS_REJECTS = _ids(TS_REJECT, "on-a-branch", "detached")
TS_WT = "test_with_worktree_the_arc_is_committed_inside_a_sibling_worktree"
TS_WTEXISTS = "test_a_worktree_folder_that_exists_is_refused"
TS_WTPARENT = "test_a_worktree_whose_parent_folder_is_missing_is_refused"
TS_WTSHARED = "test_with_worktree_a_tracking_root_every_worktree_shares_is_refused"
TS_WTREJECT = "test_a_rejected_commit_leaves_no_worktree_and_no_branch"
TS_MOVED = "test_a_branch_that_moved_during_the_command_is_left_in_place_and_said"
TS_WTREF1 = "test_with_worktree_a_schema_1_branch_point_is_refused_and_undone"
A_MAIN = "test_adopt_makes_the_current_branch_an_arc_and_moves_nothing"
A_DETACHED = "test_adopt_on_a_detached_head_is_refused"
A_UNBORN = "test_adopt_on_an_unborn_branch_is_refused"
A_BOUND = "test_adopt_on_a_branch_an_open_arc_is_bound_to_is_refused_naming_it"
A_CLOSEDOK = "test_a_closed_arc_bound_here_does_not_stop_adopt"
A_DEFAULT = "test_adopt_on_the_remotes_default_branch_warns"
A_KEYS = "test_adopt_runs_the_new_arc_checks"
A_STAGED = "test_a_file_someone_staged_stays_staged_and_out_of_the_adopt_commit"
A_REJECT = "test_a_rejected_adopt_commit_leaves_everything_as_it_was"
B_MOVES = "test_bind_moves_the_arc_to_this_branch_writing_only_its_branch"
B_DETACHED = "test_bind_on_a_detached_head_is_refused"
#: step 3.4 slice B round 3 (G8): bind after `git checkout --orphan` (the register loads in-repo)
B_UNBORN = "test_bind_on_an_unborn_branch_is_refused"
B_NOTHERE = "test_bind_an_arc_this_branch_does_not_hold_is_refused_saying_where_it_is"
B_LOOSE = "test_an_uncommitted_arc_yaml_is_not_on_the_branch_either"
B_CLOSED = "test_bind_a_closed_arc_is_refused"
B_ALREADY = "test_bind_an_arc_already_bound_here_changes_nothing"
B_OTHER = "test_bind_on_a_branch_another_open_arc_is_bound_to_is_refused_naming_it"
B_UNMERGED = "test_bind_is_refused_while_the_recorded_branch_holds_commits_this_one_lacks"
B_REMOTE = "test_a_remote_tracking_copy_of_the_recorded_branch_counts_too"
B_DIRTY = "test_bind_with_uncommitted_changes_to_the_arc_yaml_is_refused"
B_BADNAME = "test_bind_a_name_that_is_not_one_folder_is_refused"
B_STAGED = "test_a_file_someone_staged_stays_staged_and_out_of_the_bind_commit"
B_REJECT = "test_a_rejected_bind_commit_leaves_everything_as_it_was"
L_DISAGREE = "test_when_refs_disagree_the_later_bind_is_shown_and_the_rest_flagged"
L_OWN = "test_a_record_on_its_own_branch_outranks_one_elsewhere"
L_WT = "test_with_no_record_on_its_own_branch_the_working_trees_is_shown"
L_GONE = "test_a_bound_branch_that_is_gone_is_said_to_be"
L_FAR = "test_an_arc_on_a_remote_tracking_ref_only_is_listed_its_branch_not_local"
L_UNREADABLE = "test_an_unreadable_arc_yaml_is_listed_with_its_reason"
L_HUMAN = "test_the_human_table_has_one_line_per_arc_and_flags_what_it_must"
L_EMPTY = "test_a_schema_2_repository_with_no_arcs_says_so"
E_ADOPT_HARVEST = "test_an_adopted_arcs_first_harvest_is_the_work_since_the_last_legacy_handoff"
E_NOARC_HARVEST = "test_a_harvest_outside_any_arc_does_not_list_an_arc_commands_commit"
E_SCHEMA1 = "test_every_subcommand_refuses_a_schema_1_register"
TS_NOREG = "test_a_branch_point_with_no_register_is_refused_and_undone"
TS_HOOK = "test_a_post_checkout_hook_that_fails_is_undone_too"
TS_WTLOCKED = "test_a_worktree_git_cannot_create_leaves_nothing_and_says_failed"
B_OTHER_UNREADABLE = "test_bind_with_another_arcs_arc_yaml_unreadable_is_refused"
B_UNREADABLE = "test_bind_an_unreadable_arc_yaml_is_refused_with_its_reason"
E_OUTSIDE_ROOT = _ids("test_an_outside_root_that_is_no_store_is_refused", "list", "adopt")
E_SCAFFOLD = _ids("test_a_register_the_scaffold_cannot_satisfy_is_the_setups_error_and_nothing_stays", "adopt", "start")
# ---- st-arc close (step 1.8, slice C; AB-D22 (3)): tests/test_arc_close.py, test_arc_exit.py ----
CLOSING = "src/sessiontracking/arcs/closing.py"
TC, TX = "test_arc_close.py", "test_arc_exit.py"
C_MOVES = "test_close_moves_each_open_task_whole_to_the_shared_backlog_keeping_its_id"
C_ONE = "test_close_is_one_commit_of_its_own_three_files"
C_PRINTS = "test_close_prints_every_arc_region_by_scope_with_the_base_a_fetch_gives"
C_NOFILE = "test_an_arc_with_no_task_file_closes_with_nothing_moved"
C_NOOPEN = "test_an_arc_with_no_open_task_closes_with_nothing_moved"
C_NOROLE_OK = "test_with_nothing_to_move_a_register_with_no_shared_task_role_still_closes"
C_BYPROP = "test_a_shared_append_role_on_another_file_is_not_a_destination"
C_STAGED = "test_a_staged_file_stays_staged_and_out_of_the_close_commit"
C_REJECT = "test_a_rejected_close_commit_leaves_both_task_files_and_arc_yaml_as_at_head"
C_PROOF_CALLED = "test_a_move_that_would_not_conserve_is_refused_as_a_tool_bug_before_anything_is_written"
C_DETACHED = "test_close_on_a_detached_head_is_refused"
C_ELSEWHERE = "test_close_on_a_branch_the_arc_is_not_bound_to_is_refused_saying_how_to_move_it"
C_NOTHERE = "test_close_where_the_arc_is_not_committed_is_refused_saying_where_it_is"
C_TWICE = "test_closing_a_closed_arc_is_refused"
C_UNREADABLE = "test_an_unreadable_arc_yaml_is_refused_with_its_reason"
C_BADNAME = "test_a_name_that_is_not_one_folder_is_refused"
C_DIRTY = "test_an_uncommitted_change_to_a_file_close_writes_is_refused"
C_NODEST = "test_open_tasks_and_no_shared_task_append_role_is_refused"
C_SEVERAL = "test_two_shared_task_append_roles_are_refused_naming_both"
C_NOSHARED = "test_open_tasks_and_no_shared_task_file_is_refused"
C_CLASH = "test_a_moved_id_the_shared_file_already_holds_is_refused"
C_AFTER_ARC = "test_after_a_close_an_arc_handoff_is_refused_by_the_closed_arc_guard"
C_AFTER_NOARC = "test_after_a_close_a_no_arc_handoff_on_its_branch_is_allowed_and_checks_off_a_moved_task"
C_LIST = "test_after_a_close_list_shows_it_closed"
C_KEY = "test_after_a_close_its_key_stays_taken"
C_REOPEN = "test_a_reopened_arc_hands_off_as_its_next_entry"
C_EXTENT = "test_a_task_extent_is_its_line_and_the_indented_body_under_it"
C_FIXTURE = "test_the_extent_rule_on_the_fixture_is_what_close_moves"
C_REAL = "test_the_real_move_is_conserved"
C_LEAD = "test_a_region_whose_interior_lacks_its_last_newline_is_appended_on_a_line_of_its_own"
C_CLAUSE = "test_each_clause_of_the_proof_refuses_a_doctored_move"
C_DIRTY_ALL = _ids(C_DIRTY, "arc-yaml", "arc-tasks", "shared-tasks")
C_DIRTY_TASKS = _ids(C_DIRTY, "arc-tasks", "shared-tasks")
C_DIRTY_NOMOVE = _ids("test_an_uncommitted_arc_yaml_is_refused_when_nothing_moves", "no-task-file", "no-open-task")
C_NOREGION = "test_a_shared_task_file_without_the_append_region_is_refused_in_closes_words"
#: Every close that MOVES and commits, and every test that needs one to.
C_MOVING = {C_MOVES, C_ONE, C_PRINTS, C_BYPROP, C_STAGED, C_REJECT, C_AFTER_ARC, C_AFTER_NOARC, C_LIST, C_KEY,
            C_REOPEN, C_TWICE}
X_CLOSE = "test_close_after_the_merge_back_takes_a_bind_then_moves_the_open_tasks[shared-filing]"
# ---- AB-D23: a handoff refuses an arc that has moved on elsewhere (test_arc_exit.py) ----
MO_CLOSED = "test_the_stale_worktree_of_a_closed_arc_is_refused_naming_the_ref_that_closed_it[shared-filing]"
MO_BOUND = "test_the_stale_worktree_of_an_arc_bound_onward_is_refused[shared-filing]"
MO_REOPENED = "test_an_arc_reopened_by_hand_on_a_branch_holding_its_close_takes_a_handoff[shared-filing]"
MO_OLDER = _ids("test_after_a_bind_the_older_records_on_the_branches_it_left_refuse_nothing",
                "shared-filing", "own-files-only")
MO_FETCHED = "test_news_on_a_remote_counts_only_once_it_is_fetched[shared-filing]"
MO_PROMOTE = "test_a_run_staged_before_the_close_landed_is_refused_at_promote_and_waits[shared-filing]"
MO_AMEND = "test_an_amend_from_the_stale_worktree_is_refused_too[shared-filing]"
MO_FIELDS = _ids("test_news_that_changes_neither_status_nor_branch_refuses_nothing",
                 "shared-filing-title", "shared-filing-phase", "shared-filing-last-handoff-head")
#: Every fixture the guard must refuse.
MO_REFUSED = {MO_CLOSED, MO_BOUND, MO_FETCHED, MO_PROMOTE, MO_AMEND}
# ---- T-154 (a): `close` and `bind` ask too (test_arc_exit.py); (c): the reader (test_arc_elsewhere.py) ----
ELSEWHERE, TE = "src/sessiontracking/arcs/elsewhere.py", "test_arc_elsewhere.py"
NC_CLOSED = ("test_close_on_the_stale_branch_of_an_arc_closed_elsewhere_is_refused_and_commits_nothing"
             "[shared-filing]")
NC_BOUND = "test_close_on_the_stale_branch_of_an_arc_bound_onward_is_refused[shared-filing]"
NC_REFUSED = {NC_CLOSED, NC_BOUND}
NB_REFUSED = "test_bind_on_a_branch_that_lacks_the_bind_made_elsewhere_is_refused_and_commits_nothing[shared-filing]"
NB_CONTROL = "test_bind_after_merging_the_bind_made_elsewhere_moves_the_arc_on[shared-filing]"
NB_UNCHANGED = "test_bind_where_the_arc_is_already_bound_is_unchanged_whatever_other_refs_say[shared-filing]"
#: Tests that close alpha on main and are in no set above: with MO3 that close is refused.
X_AFTER = "test_after_the_close_main_takes_a_no_arc_handoff_again_and_finds_a_moved_task[shared-filing]"
X_MERGED = "test_once_the_close_is_merged_in_the_closed_arc_guard_answers_not_the_refs[shared-filing]"
TR = "test_resume_arc.py"
TS = "test_resume_recent_sessions.py"
RS_ALL = "test_every_source_is_read_and_the_entries_are_newest_first_by_their_timestamp"
RS_COUNT = "test_count_keeps_the_newest_across_every_source"
RS_DEFAULT = "test_without_a_count_five_are_shown"
RS_NUMBER = "test_an_arcs_newest_entry_is_its_highest_number_not_its_last_name"
RS_ONELINE = "test_a_summary_of_several_lines_is_one_line_and_a_correction_made_in_place_is_shown"
RS_BROKEN = "test_an_entry_that_cannot_be_read_is_said_and_the_others_are_listed"
RS_WT = "test_an_open_arcs_working_tree_copy_is_read_when_its_branch_is_gone"
RS_OWN = "test_in_an_arcs_own_summary_the_view_is_printed_too"
RS_SCHEMA1 = "test_under_a_schema_1_register_the_step_yields_nothing"
RS_ONCE = "test_with_both_views_in_one_summary_the_refs_are_scanned_once"
RS_CLOSED = "test_a_closed_arc_this_checkout_does_not_hold_is_not_read"
RS_UNCOMMITTED = "test_the_arc_whose_branch_is_checked_out_is_read_from_the_working_tree"
ARCVIEWS, TV = "src/sessiontracking/resume/arcviews.py", "test_resume_arcs_view.py"
# step 2.3 — the two counting step kinds (test_resume_count_steps.py)
RESUME_CONFIG, TCS = "src/sessiontracking/resume/config.py", "test_resume_count_steps.py"
CS_NO_ARC = "test_with_no_arc_named_an_arcs_count_is_skipped_whole"
CS_ABSENT = "test_an_absent_block_prints_the_fallback_not_zero"
CS_ARC_PREFIX = "test_an_arcs_block_is_found_under_the_arc_prefix_only"
CS_CHECKOFF = "test_a_checkoff_role_counts_the_open_lines_of_its_whole_file"
CS_APPEND = "test_an_append_role_counts_the_open_lines_of_its_block"
CS_ZERO = "test_a_block_with_nothing_open_prints_zero_not_the_fallback"
CS_OPTIONS = "test_the_shared_presentation_options_apply"
CS_ARC = "test_an_arcs_summary_counts_the_shared_file_and_the_named_arcs_own"
CS_ARC_NO_FILE = "test_an_arc_with_no_task_file_prints_the_fallback"
CS_MISSING = "test_a_missing_task_file_is_a_wrong_path_in_the_register"
CS_ON_REF = "test_an_arc_read_from_its_branch_has_its_tasks_counted_there"
CS_SHARED_HERE = "test_the_shared_count_is_this_checkouts_own_when_the_arc_is_read_from_its_branch"
CS_KEY = "test_the_key_placeholder_needs_a_role_that_has_a_block_key"
CS_TYPE = "test_a_role_that_is_neither_a_block_nor_a_checklist_is_refused"
CK_COUNT = "test_the_ref_blocks_of_tracked_markdown_are_counted_once_each"
CK_ADDED = "test_a_block_added_to_a_tracked_file_counts_before_it_is_committed"
CK_CRLF = "test_a_file_with_windows_line_ends_is_counted"
CK_ONE = "test_the_tracked_files_are_searched_in_one_git_process"
CK_NO_REPO = "test_a_folder_that_is_no_repository_prints_the_fallback"
CK_IN_THE_DOCS = {CK_COUNT, CK_ADDED, CK_CRLF, CK_ONE}  # every test that counts the `docs` repository
CC_UNKNOWN = "test_a_line_naming_a_placeholder_its_step_does_not_fill_is_refused_at_load"
CC_NO_KEY = "test_the_ref_key_count_has_no_key_to_name"
CC_NO_COUNT = "test_a_line_without_the_count_is_refused_at_load"
CC_NO_ROLE = "test_a_task_count_without_a_role_is_refused"
CC_NO_LINE = "test_a_counting_step_without_a_line_is_refused"
CC_NOT_TEXT = "test_a_line_that_is_not_text_is_refused"
CC_VERSION = "test_the_schema_version_did_not_move"
# step 2.4 — the watch list, end to end (test_watch_list.py): no source change, so every row is a
# mutation of code an earlier step built, judged on this scenario
TWL = "test_watch_list.py"
W_NEW = "test_a_new_arc_starts_with_an_empty_watch_list_of_its_own"
W_NO_ARC = "test_a_summary_for_no_arc_shows_the_shared_list_and_no_arcs"
W_BOTH = "test_one_handoff_rewrites_both_lists_in_one_commit"
W_STALE = "test_a_shared_list_another_session_rewrote_is_not_overwritten"
W_ELSEWHERE = "test_from_another_branch_the_arcs_list_is_its_branchs_and_the_shared_list_is_this_checkouts"
W_TWO = "test_two_arcs_merge_cleanly_when_each_writes_its_own_list"
W_CLOSE = "test_closing_an_arc_prints_its_watch_list_with_the_base_a_promotion_needs"
# step 2.3 — what the counting steps count (test_resume_counts.py; the local coder's four functions)
COUNTS, TCN = "src/sessiontracking/resume/counts.py", "test_resume_counts.py"
CN_SHARES_ITS_LINE = _ids("test_a_marker_with_other_text_on_its_line_is_not_a_block",
                          "prose-before", "prose-after", "quoted", "backticks", "in-a-task", "block-on-one-line")
CN_OTHER_BLANKS = "test_no_other_blank_character_may_share_the_markers_line"
CN_NEWLINE_ONLY = _ids("test_a_line_ends_at_a_newline_and_nowhere_else",
                       "line-separator", "form-feed", "record-separator", "bare-carriage-return")
CN_AROUND = "test_spaces_tabs_and_a_carriage_return_around_the_marker_are_allowed"
CN_SPELLING = "test_only_the_locators_spelling_of_the_marker_is_counted"
CN_LOCATORS_OWN = "test_the_count_is_the_locators_own"
CN_EXACT_COUNT = "test_only_the_exact_count_placeholder_satisfies_the_check"
CN_NO_OTHER_BRACE = "test_no_other_brace_means_anything"
AV_LIST = "test_open_arcs_are_listed_with_their_branchs_state_and_closed_ones_are_not"
AV_ONE = "test_one_commit_ahead_is_said_as_one"
AV_REMOTE = "test_a_branch_left_only_as_a_remote_tracking_copy_is_named_as_that"
AV_NODEFAULT = "test_without_a_remote_default_branch_no_state_is_derived"
AV_NAMED = "test_with_an_arc_named_the_list_is_skipped_whole"
AV_NONE = "test_with_no_open_arc_the_steps_fallback_is_printed"
AV_DISAGREE = "test_refs_that_disagree_on_where_an_arc_is_are_flagged"
AV_BOUNDARY = "test_refs_that_differ_only_in_the_harvest_boundary_are_not_flagged"
AV_UNREADABLE = "test_a_record_that_cannot_be_read_is_said"
AV_SCHEMA1 = "test_under_a_schema_1_register_the_step_yields_nothing"
ARCWHERE, TW = "src/sessiontracking/resume/arcwhere.py", "test_resume_arc_where.py"
RC_ON = "test_on_the_arcs_bound_branch_the_first_line_says_so_and_nothing_warns"
RC_OTHER = "test_on_another_branch_bind_is_offered_and_a_merged_previous_branch_warns_nothing"
RC_AHEAD = "test_a_previous_branch_with_commits_this_one_lacks_is_warned_about_with_their_number"
RC_REMOTE = "test_a_remote_tracking_copy_of_the_previous_branch_is_counted_too_and_one_commit_is_singular"
RC_NOT = "test_a_branch_that_is_not_the_arcs_previous_one_is_not_counted"
RC_DETACHED = "test_on_a_detached_head_it_is_reported_and_the_summary_is_still_printed"
RC_CLOSED = "test_a_closed_arc_is_said_to_be_closed_and_is_offered_no_bind"
RC_REF = "test_an_arc_read_from_its_branch_gets_the_line_the_warning_and_then_where_it_was_read"
#: Every fixture a warning line is expected in.
RC_WARNED = {RC_AHEAD, RC_REMOTE, RC_DETACHED, RC_REF}
RC_ALL = RC_WARNED | {RC_ON, RC_OTHER, RC_NOT, RC_CLOSED}
ARCREF, TF = "src/sessiontracking/resume/arcref.py", "test_resume_arc_ref.py"
RB_READ = "test_an_arc_not_in_the_working_tree_is_read_from_its_bound_branch_and_says_so"
RB_REMOTE = "test_with_the_local_branch_gone_its_remote_tracking_copy_is_read"
RB_LOCAL = "test_the_local_branch_is_read_before_its_remote_tracking_copy"
RB_COPY = "test_a_ref_holding_the_arc_under_another_branchs_name_is_not_read"
RB_TWO = "test_two_branches_each_naming_itself_are_both_said_and_neither_is_read"
RB_HERE = "test_an_arc_in_the_working_tree_is_read_from_there_whatever_other_refs_hold"
RB_BROKEN = "test_a_newest_entry_on_the_ref_that_cannot_be_read_is_said_and_the_summary_goes_on"
RA_SUMMARY = "test_an_arc_summary_shows_the_shared_regions_and_the_named_arcs_and_no_other_arcs"
RA_FLAG = "test_the_arc_flag_says_the_same_as_the_positional_name"
RA_TWO = "test_two_different_arc_names_are_refused"
RA_NO_ENTRY = "test_an_arc_with_no_entry_yet_prints_the_steps_fallback"
RA_BROKEN = "test_a_newest_entry_that_cannot_be_read_is_said_in_its_place_and_the_summary_goes_on"
RA_ABSENT = "test_an_arc_that_is_not_in_this_checkout_is_refused_naming_its_file"
RA_UNREADABLE = "test_an_arc_whose_record_cannot_be_read_is_refused"
RA_NO_ARC = {"test_without_an_arc_the_steps_of_arc_roles_are_skipped_whole_and_next_is_the_no_arc_entrys",
             "test_without_an_arc_and_without_an_entry_outside_any_arc_the_fallback_is_printed"}
# the Phase 2 Exit's finding 1 — an arc's Next under `log_next` (test_resume_arc_next.py)
TAN = "test_resume_arc_next.py"
N_HEAD = "test_an_arcs_last_session_is_its_newest_entrys_heading_then_the_arcs_next"
N_REF = "test_an_arc_read_from_its_branch_has_its_next_read_from_there_too"
N_WT = "test_the_working_tree_is_read_when_it_holds_the_arc"
N_LACKS = _ids("test_a_role_the_register_lacks_is_refused_saying_what_to_name", "arc-named", "no-arc")
N_SHARED = _ids("test_a_role_that_is_not_arc_scoped_is_refused_saying_what_to_name", "arc-named", "no-arc")
N_NONE = "test_a_register_with_no_arc_scoped_role_is_told_to_add_one"
N_NO_ROLE = "test_with_no_role_an_arcs_last_session_says_its_next_is_not_shown_and_what_to_add"
N_NO_ROLE_NO_ENTRY = "test_with_no_role_and_no_entry_yet_an_arc_still_says_its_next_is_not_shown"
N_NO_ROLE_NO_ARC = "test_with_no_role_and_no_arc_the_no_arc_entrys_own_next_is_shown"
N_NO_ARC = "test_with_no_arc_named_the_arcs_next_role_is_checked_not_read"
N_EMPTY = "test_an_empty_next_region_as_start_scaffolds_it_shows_the_heading_alone"
N_BLANK = "test_a_next_region_of_blank_lines_only_is_an_empty_one"
N_NEXT_ALONE = "test_no_entry_yet_but_a_next_shows_the_next_lines_alone"
N_FALLBACK = "test_no_entry_and_no_next_prints_the_steps_fallback"
N_BROKEN = "test_an_entry_that_cannot_be_read_is_said_in_the_headings_place_and_the_next_still_follows"
N_SECTION = "test_the_section_is_the_heading_then_the_next_when_the_region_has_content"
N_IN_PLACE = "test_the_regions_lines_are_not_changed_in_place"
#: Every refusal of a role that is not an arc's Next role.
N_REFUSED = N_LACKS | N_SHARED | {N_NONE}
EL_CLOSED = "test_a_ref_that_closed_the_arc_in_a_commit_head_lacks_is_news"
EL_BOUND = "test_a_ref_that_bound_the_arc_onward_in_a_commit_head_lacks_is_news"
EL_OLDER = "test_a_differing_record_whose_last_change_is_in_heads_history_is_not_news"
EL_BUSY = "test_a_ref_with_commits_head_lacks_but_an_older_record_is_not_news"
EL_FIELDS = "test_news_that_changes_neither_status_nor_branch_is_not_news"
EL_JUNK = _ids("test_a_record_that_cannot_be_read_on_another_ref_is_not_news", "not-yaml", "not-a-record")
EL_ORDER = "test_news_is_listed_in_ref_order_one_row_per_ref"
EL_TWO = _ids("test_with_no_differing_record_it_starts_two_git_processes_however_many_refs",
              "one-ref-beside", "twelve-refs-beside")
EL_TWO_MORE = "test_each_ref_that_is_news_costs_three_more_plus_one_read_of_heads_history"
# T-154 (b), AB-D24: a leftover is not news; an undo is
EL_REBASE = "test_the_pre_rebase_copy_of_a_branch_landed_by_rebase_is_not_news"
EL_SQUASH = "test_the_branch_a_squash_merge_left_behind_is_not_news"
EL_UNDO = "test_a_ref_that_saw_the_bind_and_bound_the_arc_back_is_news"
EL_OWN_UNDO = "test_a_ref_holding_the_state_head_itself_left_and_came_back_from_is_not_news"
EL_SAYS = "test_says_names_each_ref_and_where_its_record_puts_the_arc"
#: Its fixture is a ref that CLOSED the arc: with no news there is no ref to name (EL2, EL3).
EL_LEFTOVER = "test_leftover_names_the_first_ref_and_leaves_the_deleting_to_the_user"
# ---- step 3.1: `st-tracking init --external` (test_tracking_init.py, test_store_layout.py) ----
STORE_INIT = "src/sessiontracking/store/init.py"
STORE_LAYOUT = "src/sessiontracking/store/layout.py"
STORE_CLI = "src/sessiontracking/store/cli.py"
TXI, TXL = "test_tracking_init.py", "test_store_layout.py"
XS_TWO_NAMES = "test_two_projects_named_alike_never_share_one_git_data"
XS_NEVER_TAKES = "test_a_fresh_history_never_takes_git_data_that_exists"
XS_FOREIGN = "test_a_non_empty_folder_that_is_no_store_is_refused_and_left_alone"
XS_SECOND_RUN = "test_a_second_run_adopts_and_writes_nothing_in_the_store"
XS_COMMIT_FAILS = "test_a_commit_that_fails_leaves_the_pointer_unset_and_the_same_command_completes_it"
XS_FRESH_COMMIT_FAILS = "test_a_fresh_history_that_fails_at_its_commit_is_completed_by_the_same_command"
XS_FRESH_INIT_FAILS = "test_a_fresh_history_whose_git_init_fails_is_completed_by_the_same_command"
XS_OWN_DATA = "test_a_store_made_with_its_own_git_data_is_adopted_without_naming_it_again"
XS_OTHER_DATA = "test_adopting_with_another_git_data_is_refused_and_the_data_stays"
XS_DATA_IN_FOLDER = "test_git_data_inside_the_folder_is_refused"
XS_DATA_IN_PROJECT = "test_git_data_inside_the_project_is_refused"
XS_LINKED = "test_from_a_linked_worktree_the_git_data_is_named_after_the_main_checkout"
XS_IN_REPO = "test_a_project_that_tracks_in_repo_is_refused"
XS_INSIDE = "test_a_folder_inside_the_project_is_refused_and_not_made"
XS_OTHER_WORKTREE = "test_a_folder_inside_another_worktree_of_the_clone_is_refused"
XS_GONE = "test_git_data_gone_is_refused_in_the_sentence_of_3_2_and_nothing_changes"
XS_FRESH = "test_a_fresh_history_commits_every_file_of_the_folder_but_the_ignored_ones"
XS_HIDDEN = "test_a_fresh_history_leaves_out_a_file_the_user_hides"
XS_HIDDEN_ALL = _ids(XS_HIDDEN, "by-the-stores-gitignore", "by-one-with-a-bom-and-no-last-newline", "by-a-global-ignore")
XS_FRESH_PRESENT = "test_a_fresh_history_where_the_history_is_there_is_refused"
XS_POINTER_ELSEWHERE = "test_a_pointer_naming_another_existing_folder_is_refused_before_anything_is_made"
XS_ENV = "test_session_tracking_root_in_the_environment_is_warned_about"
XS_REPO_NAME = "test_the_repo_name_is_read_off_the_common_dir"
XS_LINKED_NAME = "test_a_linked_worktree_reports_the_main_checkouts_common_dir_so_the_name_is_the_same"
XS_FALLBACK = "test_on_windows_without_localappdata_it_falls_back_to_appdata_local_in_the_home"
XS_IN_REPO_SUBFOLDER = "test_from_a_subfolder_the_in_repo_register_at_the_top_is_found"
XS_DEAD_POINTER = "test_the_dead_pointer_file_is_removed_only_while_it_is_still_the_one_planned"
XS_DEAD_POINTER_REMOVED = "test_the_dead_pointer_file_is_removed_when_it_is_unchanged"
XS_ABSENT = "test_an_absent_folder_becomes_a_store_whose_git_data_lives_outside_it"
XS_EMPTY = "test_an_empty_folder_becomes_a_store_the_same_way"
XS_SECOND_CLONE = "test_a_second_clone_adopts_the_folder_and_its_history_where_it_is"
XS_MOVED = "test_the_moved_folder_is_adopted_at_its_new_place_with_its_history"
XS_REPOINTED = "test_a_pointer_naming_a_folder_that_is_gone_is_repointed_with_a_warning"
XS_RELATIVE = "test_a_relative_path_is_a_usage_error"
XS_LINKED_OTHER = "test_a_linked_worktree_of_another_repository_is_refused_and_left_alone"
XS_OWN_WORK_TREE = "test_a_checkout_whose_git_data_names_its_own_work_tree_is_refused_and_left_alone"
GOLDENS = {
    HARVEST: "test_harvest_golden.py", HARVEST_PY: "test_harvest_golden.py",
    ROTATE: "test_rotate_golden.py", ROTATE_PY: "test_rotate_golden.py",
}

def _both(test: str) -> set:
    """A golden as BOTH variants that run the port: in-process, and through the wrapper (0.7).
    A parametrized id spells the variant slot ``{impl}``: ``test_x[{impl}-case]``."""
    if "{impl}" in test:
        return {test.format(impl=impl) for impl in ("python", "wrapper")}
    return {f"{test}[{impl}]" for impl in ("python", "wrapper")}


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
#
# Retired at step 0.7 with the bash they mutated: H1, H2, H4, H5 (harvest) and R1–R7 (rotation).
# R1–R7 were the rotation goldens' ONLY controls, so each returns as a Q row on the port.
# ---- step 3.4 slice A: the handoff against an external store (test_handoff_external.py, test_store_usable.py) ----
STORE_USABLE = "src/sessiontracking/store/usable.py"
TXH, TSU = "test_handoff_external.py", "test_store_usable.py"
XH_NO_ARC = "test_a_no_arc_handoff_commits_in_the_store_and_leaves_the_project_untouched"
XH_HEAD = "test_an_arc_handoff_records_the_projects_head_not_the_stores"
XH_HARVEST = "test_harvest_lists_exactly_the_project_commits_made_after_the_handoff"
XH_ON_MAIN = "test_an_arc_handoff_on_the_projects_main_is_refused_though_the_store_sits_on_the_arcs_branch"
XH_DETACHED = _ids("test_a_detached_project_head_is_refused", "arc", "no-arc")
XH_CRASH = "test_a_promote_repeated_after_a_crash_answers_committed_and_makes_no_second_commit"
XH_DIRTY = "test_a_dirty_tracking_file_in_the_store_is_refused_before_anything_is_written"
XH_REJECTED = "test_a_commit_the_store_rejects_rolls_the_store_back_to_head"
XH_AMEND = "test_an_amend_commits_in_the_store_too"
XH_STAGE_REFUSED = "test_an_unusable_store_is_refused_at_stage_and_nothing_is_staged"
XH_PROMOTE_REFUSED = "test_an_unusable_store_is_refused_at_promote_and_the_run_waits"
XH_BREAKS = ("folder-gone", "git-data-gone", "not-a-store", "store-detached")
XH_ABORT = "test_an_external_run_is_aborted_in_the_clones_git_folder"
XH_PROMOTE_DETACHED = "test_a_promote_from_a_detached_project_head_is_refused_and_the_run_waits"
XH_WORKTREE = "test_a_linked_worktree_stages_and_promotes_into_the_one_clone_folder"
XH_OTHER_WORKTREE = "test_a_run_staged_in_one_worktree_is_promoted_from_another"
XH_IN_REPO = "test_an_in_repo_root_still_commits_to_the_project_and_keeps_its_runs_under_the_root"
XH_SAME_ADAPTER = "test_under_an_in_repo_root_the_store_adapter_is_the_project_adapter_itself"
XH_STORE_ADAPTER = "test_under_an_external_root_the_store_adapter_runs_in_the_store"
XH_D23_SKIPPED = "test_ab_d23_is_not_asked_under_an_external_root"
XH_D23_ASKED = "test_ab_d23_is_still_asked_under_an_in_repo_root"
XH_RUNS = "test_an_external_roots_runs_go_to_the_clones_git_folder_and_an_in_repo_roots_stay_under_it"
XH_RUNS_WORKTREE = "test_every_worktree_of_a_clone_names_the_same_runs_folder"
XH_RUNS_NO_CLONE = "test_an_external_root_outside_any_clone_is_refused_in_words"
XH_RUNS_NO_GIT = "test_an_in_repo_root_runs_no_git_to_find_its_runs_folder"
#: Every test of test_handoff_external.py that stages an arc handoff on `alpha` from the main checkout.
XH_ARC_STAGES = ({XH_HEAD, XH_HARVEST, XH_CRASH, XH_AMEND, XH_ABORT, XH_PROMOTE_DETACHED}
                 | _ids(XH_PROMOTE_REFUSED, *XH_BREAKS))
XH_EVERY = ({XH_NO_ARC, XH_HEAD, XH_HARVEST, XH_ON_MAIN, XH_CRASH, XH_DIRTY, XH_REJECTED, XH_AMEND, XH_ABORT,
             XH_PROMOTE_DETACHED, XH_WORKTREE, XH_OTHER_WORKTREE, XH_IN_REPO, XH_SAME_ADAPTER, XH_STORE_ADAPTER,
             XH_D23_SKIPPED, XH_D23_ASKED, XH_RUNS, XH_RUNS_WORKTREE, XH_RUNS_NO_CLONE, XH_RUNS_NO_GIT}
            | XH_DETACHED | _ids(XH_STAGE_REFUSED, *XH_BREAKS) | _ids(XH_PROMOTE_REFUSED, *XH_BREAKS))
SU_STALE = _ids("test_a_folder_that_is_not_there_is_a_stale_pointer_named_by_its_source",
                "$SESSION_TRACKING_ROOT", "git config sessiontracking.root")
SU_IN_REPO = "test_an_in_repo_root_is_never_asked_even_when_its_folder_is_missing"
SU_NO_STORE = _ids("test_every_other_kind_is_not_a_tracking_store_and_says_how_one_is_made",
                   "EMPTY", "NOT_A_FOLDER", "REPOSITORY", "UNREADABLE_POINTER", "FOREIGN")
SU_DETACHED = "test_a_store_on_a_detached_head_is_refused"
SU_UNTAKEN = "test_git_data_git_will_not_take_is_said_in_words_not_a_traceback"
# step 3.4 round 2: a pointer set by hand at git data that is not a store's own, or inside another work tree
STORE_OWNERSHIP = "src/sessiontracking/store/ownership.py"
XH_LINKED_ELSEWHERE = _ids("test_a_pointer_at_another_repositorys_linked_worktree_is_refused_and_it_is_left_alone",
                           "committed", "unborn")
XH_OWN_WORK_TREE = "test_a_pointer_at_a_checkout_whose_git_data_names_its_work_tree_is_refused_and_it_is_left_alone"
XH_ANOTHER_WORK_TREE = "test_a_root_inside_another_work_tree_of_the_clone_is_refused_with_where_to_run_instead"
XH_ROUND_2 = XH_LINKED_ELSEWHERE | {XH_OWN_WORK_TREE, XH_ANOTHER_WORK_TREE}

# ---- step 3.4 slice B: st-arc against an external store (test_arc_external.py) ----
TXA = "test_arc_external.py"
XA_START = "test_start_in_place_switches_the_project_and_commits_the_scaffold_in_the_store"
XA_WORKTREE = "test_start_with_a_worktree_is_allowed_and_the_arc_lands_in_the_one_store"
XA_ADOPT = "test_adopt_makes_the_projects_branch_an_arc_and_commits_in_the_store"
XA_ADOPT_MAIN = "test_adopt_on_the_projects_default_branch_is_allowed_with_its_warning"
XA_CLOSE = "test_close_moves_the_open_task_to_the_shared_file_in_the_store"
XA_BIND = "test_bind_moves_the_arc_to_the_projects_current_branch_writing_only_the_store"
XA_LIST = "test_list_reads_the_arcs_from_the_folder_and_the_branches_from_the_project"
XA_HANDOFF = "test_a_started_arc_takes_a_handoff_and_harvest_follows_its_last_handoff_head"
XA_STORE_DIRTY = "test_an_uncommitted_change_in_the_store_does_not_stop_an_in_place_start"
XA_UNDO_START = _ids("test_a_commit_the_store_rejects_undoes_the_in_place_start_in_both_repositories",
                     "on-a-branch", "detached")
XA_UNDO_WORKTREE = "test_a_commit_the_store_rejects_removes_the_new_worktree_and_its_branch"
XA_UNDO_BIND, XA_UNDO_CLOSE = sorted(_ids("test_a_rewrite_the_store_rejects_leaves_the_store_at_head", "bind", "close"))
XA_UNUSABLE = "test_a_store_that_cannot_be_used_is_refused_before_anything_changes"
XA_KINDS = ("folder-gone", "git-data-gone", "not-a-store", "store-detached")
XA_COMMANDS = ("list", "adopt", "start")
XA_UNUSABLE_ALL = {f"{XA_UNUSABLE}[{kind}-{command}]" for kind in XA_KINDS for command in XA_COMMANDS}
XA_PROJECT_DIRTY = "test_an_uncommitted_change_in_the_project_refuses_an_in_place_start"
XA_BIND_UNMERGED = "test_bind_is_refused_while_the_projects_old_branch_holds_commits_the_new_one_lacks"
XA_KEY_STORE = "test_a_key_already_filed_in_the_stores_task_file_is_refused_naming_the_store"
XA_KEY_PROJECT = "test_a_key_spelled_in_the_projects_text_is_refused_naming_the_project"
XA_KEY_AGAIN = "test_with_a_worktree_the_key_is_checked_again_on_the_branch_points_project_text"
XA_SAME_ADAPTER = "test_under_an_in_repo_root_the_store_adapter_is_the_project_adapter_itself"
XA_STORE_ADAPTER = "test_under_an_external_root_the_store_adapter_runs_in_the_store"
XA_REFS_HOLD = "test_refs_hold_arcs_only_while_the_tracking_files_are_in_the_project"
XA_SCAN_NO_GIT = "test_under_an_external_root_a_checkouts_scan_reads_the_folder_and_runs_no_git"
XA_D23_SKIP_BIND, XA_D23_SKIP_CLOSE = sorted(_ids("test_ab_d23_is_not_asked_under_an_external_root", "bind", "close"))
XA_D23_ASKED = _ids("test_ab_d23_is_still_asked_under_an_in_repo_root", "bind", "close")
# step 3.4 slice B, round 2 (the review's fixes): the tests added to test_arc_external.py
XB_STORE_BRANCH = "test_a_branch_of_the_arcs_name_only_the_store_has_is_no_obstacle"
XB_ENV_WORKTREE = "test_start_with_a_worktree_runs_when_the_environment_names_the_store"
XB_UNDO_ADOPT = "test_an_adopt_the_store_rejects_leaves_both_repositories_as_they_were"
XB_PROJECT_BRANCH = "test_a_branch_only_the_project_has_is_refused_by_name"
XB_UNBORN_ADOPT, XB_UNBORN_START = sorted(
    _ids("test_on_an_unborn_project_branch_adopt_and_the_in_place_start_are_refused", "adopt", "start"))
XB_UNCOMMITTED = "test_an_arc_the_store_has_not_committed_is_refused_naming_the_file_and_the_store"
XB_UNCOMMITTED_BIND = _ids(XB_UNCOMMITTED, "no-such-arc-bind", "uncommitted-folder-bind")
XB_UNCOMMITTED_CLOSE = _ids(XB_UNCOMMITTED, "no-such-arc-close", "uncommitted-folder-close")
XB_KEYS_EXTERNAL = "test_under_an_external_root_the_key_checks_cannot_be_told_to_read_refs"
XB_KEYS_IN_REPO = "test_in_repo_two_adapters_over_the_one_repository_still_read_the_refs_and_grep_once"
# step 3.4 slice B, round 3 (the second review's G1–G7): the tests added to test_arc_external.py
XB_UNBORN_BIND = _ids("test_bind_on_an_unborn_project_branch_is_refused_as_adopt_is",
                      "old-branch-there", "old-branch-deleted")
XB_DIRTY = "test_an_uncommitted_change_to_a_tracking_file_the_command_rewrites_refuses_it"
XB_DIRTY_BIND = _ids(XB_DIRTY, "bind-its-record")
XB_DIRTY_CLOSE_RECORD = _ids(XB_DIRTY, "close-its-record")
XB_DIRTY_CLOSE_TASKS = _ids(XB_DIRTY, "close-its-task-file", "close-the-shared-task-file")
XB_DIRTY_CLOSE = XB_DIRTY_CLOSE_RECORD | XB_DIRTY_CLOSE_TASKS
#: Every test whose verdict is `then_the_store_made_one_commit` (the store's branch, refs and history after a commit).
XB_ONE_STORE_COMMIT = {XA_START, XA_WORKTREE, XA_ADOPT, XA_CLOSE, XA_BIND, XA_STORE_DIRTY, XB_STORE_BRANCH,
                       XB_ENV_WORKTREE}
#: Every test that starts in place under the external root and expects it to commit.
XA_STARTS_IN_PLACE = {XA_START, XA_HANDOFF, XA_STORE_DIRTY, XB_STORE_BRANCH}
#: Every test that runs a successful `st-arc adopt` under the external root (itself, or as its given).
XA_ADOPTS = ({XA_ADOPT, XA_ADOPT_MAIN, XA_CLOSE, XA_BIND, XA_LIST, XA_UNDO_BIND, XA_UNDO_CLOSE, XA_SCAN_NO_GIT,
              XA_D23_SKIP_BIND, XA_D23_SKIP_CLOSE, XA_BIND_UNMERGED, XB_KEYS_EXTERNAL}
             | XB_UNBORN_BIND | XB_DIRTY_BIND | XB_DIRTY_CLOSE)
XA_EVERY = ({XA_START, XA_WORKTREE, XA_HANDOFF, XA_STORE_DIRTY, XA_UNDO_WORKTREE, XA_PROJECT_DIRTY, XA_KEY_STORE,
             XA_KEY_PROJECT, XA_KEY_AGAIN, XA_SAME_ADAPTER, XA_STORE_ADAPTER, XA_REFS_HOLD,
             XB_STORE_BRANCH, XB_ENV_WORKTREE, XB_UNDO_ADOPT, XB_PROJECT_BRANCH, XB_UNBORN_ADOPT, XB_UNBORN_START,
             XB_KEYS_IN_REPO}
            | XA_ADOPTS | XA_UNDO_START | XA_UNUSABLE_ALL | XA_D23_ASKED | XB_UNCOMMITTED_BIND | XB_UNCOMMITTED_CLOSE)
#: Every external test that reads arcs (a start or adopt runs the key checks; list scans; bind and close of
#: an arc the store has not committed ask where arcs are read): all but the refusals of an unusable store,
#: the in-process pins that read no arc, the in-repo controls, and an adopt refused before its key checks.
XA_READS_ARCS = (XA_EVERY - XA_UNUSABLE_ALL - {XA_SAME_ADAPTER, XA_STORE_ADAPTER} - XA_D23_ASKED
                 - {XB_UNBORN_ADOPT, XB_KEYS_IN_REPO})

# ---- step 3.4 slice C: st-resume against an external store (test_resume_external.py) ----
TXR = "test_resume_external.py"
XR_ON_BRANCH = "test_an_open_arc_on_the_checked_out_branch_is_listed_with_how_far_that_branch_is_ahead"
XR_OTHER_BRANCH = "test_an_open_arc_bound_to_another_branch_is_listed_while_the_project_is_on_main"
XR_BRANCH_GONE = "test_an_open_arc_whose_branch_is_gone_is_listed_from_the_store_as_having_no_branch"
XR_CLOSED = "test_a_closed_arc_is_not_listed"
XR_TWO = "test_two_open_arcs_are_listed_by_name_each_with_its_own_branchs_state"
XR_STARTED = "test_a_just_started_arc_is_not_said_to_be_merged"
XR_MERGED = "test_an_arc_whose_branch_was_merged_is_said_to_be_merged_only_where_that_can_be_told"
XR_RECENT = "test_recent_sessions_lists_both_arcs_handoffs_newest_first_from_a_branch_that_is_neither_arcs"
XR_ARC = "test_an_arcs_own_summary_on_its_branch_shows_its_status_its_last_session_and_the_recent_sessions"
XR_ARC_FROM_MAIN = "test_an_arcs_own_summary_from_another_branch_reads_the_arc_where_the_layout_keeps_it"
XR_NO_SUCH = "test_a_summary_for_an_arc_the_folder_does_not_hold_is_refused_in_the_words_true_for_the_layout"
XR_FORCED = "test_told_that_refs_hold_arcs_under_an_external_root_each_reader_hands_a_store_path_to_the_projects_adapter"
XR_NO_REF_READ = "test_under_an_external_root_no_ref_is_read_for_an_arc_the_store_does_not_hold"
XR_REFS_READ_IN_REPO = "test_in_repo_the_refs_are_still_read_for_an_arc_the_working_tree_does_not_hold"
XR_ONCE = "test_one_summary_asks_whether_refs_hold_arcs_once_and_of_the_real_roots"
XR_EXT, XR_IN = "external", "in-repo"
#: The seven stories of the open-arc list; the ones whose line carries a state counted against the default branch.
XR_ARC_LIST = (XR_ON_BRANCH, XR_OTHER_BRANCH, XR_BRANCH_GONE, XR_CLOSED, XR_TWO, XR_STARTED, XR_MERGED)
XR_STATED = (XR_ON_BRANCH, XR_OTHER_BRANCH, XR_TWO, XR_STARTED, XR_MERGED)


def _xr(layout: str, *tests: str) -> set:
    """Each story of test_resume_external.py in ONE layout."""
    return {f"{test}[{layout}]" for test in tests}


#: Every external story that renders a view with NO arc named, and the two that render one for an arc.
XR_VIEWS_NO_ARC = _xr(XR_EXT, *XR_ARC_LIST, XR_RECENT)
XR_VIEWS_FOR_AN_ARC = _xr(XR_EXT, XR_ARC, XR_ARC_FROM_MAIN)
XR_FORCED_ALL = _ids(XR_FORCED, "the-arc-list", "recent-sessions", "an-arc-not-in-the-folder")
XR_ONCE_ALL = _ids(XR_ONCE, "no-arc", "an-arc")
# step 3.4 C2 (the review's fixes): the mirror controls (B2), the default's pin (C1), the two "no repository"
# characterizations (C6) — none parametrized
XR_MIRROR_MERGED = "test_told_that_no_ref_holds_an_arc_in_repo_a_merged_branch_is_said_as_counted"
XR_MIRROR_RECENT = ("test_told_that_no_ref_holds_an_arc_in_repo_an_open_arcs_entries_are_read_from_the_folder_not_its"
                    "_branch")
XR_DEFAULT = "test_a_context_built_without_the_answer_lists_an_arc_that_is_on_a_ref_only"
XR_NO_REPO_LIST = "test_from_a_folder_that_is_no_repository_the_arc_list_prints_its_fallback_over_an_open_arc"
XR_NO_REPO_RECENT = "test_from_a_folder_that_is_no_repository_recent_sessions_still_lists_the_stores_entries"
#: Every story that ends in `then_nothing_was_written` run from the project, in both layouts (22).
XR_STORIES = (_xr(XR_EXT, *XR_ARC_LIST, XR_RECENT, XR_ARC, XR_ARC_FROM_MAIN, XR_NO_SUCH)
              | _xr(XR_IN, *XR_ARC_LIST, XR_RECENT, XR_ARC, XR_ARC_FROM_MAIN, XR_NO_SUCH))

# ---- step 3.2: st-resume asks whether its store can be used (test_resume_store_check.py) ----
TXU = "test_resume_store_check.py"
XU_KINDS_READ = ("git-data-gone", "a-repository", "dot-git-no-pointer", "a-plain-copy", "another-repositorys-work-tree",
                 "core-worktree-set", "detached-head", "git-data-git-will-not-take")
XU_KINDS_EMPTY = ("folder-gone", "empty-folder", "a-file", "plain-folder-without-them")
XU_WARNED = "test_a_store_a_handoff_would_refuse_still_gives_the_whole_summary_under_one_warning_line"
XU_NOTHING = "test_a_store_with_nothing_to_read_is_refused_in_the_store_checks_words_not_file_not_found"
XU_NO_FETCH = "test_a_region_is_not_fetched_from_a_store_a_handoff_would_refuse"
XU_T185 = "test_from_a_linked_work_tree_an_in_repo_root_named_by_its_absolute_path_is_refused"
XU_T185_MAIN = "test_from_the_main_checkout_the_same_root_is_read_with_no_warning_line"
XU_V1_UNUSABLE = "test_a_schema_1_register_in_a_store_a_handoff_would_refuse_keeps_its_own_refusal"
XU_V1_T185 = "test_a_schema_1_register_whose_root_is_in_another_work_tree_says_schema_1_as_before_step_3_2"
XU_BY_FLAG = "test_a_register_that_is_not_there_is_refused_in_the_stores_words_when_resume_yaml_is_given_by_flag"
XU_UNPARSEABLE = ("test_a_resume_yaml_that_cannot_be_parsed_in_a_store_whose_only_fault_is_a_detached_head_is_refused"
                  "_in_the_stores_words")
XU_OTHER = "test_under_a_store_a_handoff_would_refuse_the_summarys_other_refusals_keep_their_own_words"
XU_T185_TWO_ARCS = "test_from_a_linked_work_tree_naming_two_arcs_keeps_its_own_refusal_as_before_step_3_2"
XU_CONTROLS = "test_a_usable_store_and_an_in_repo_root_print_no_warning_line"
XU_NO_PROJECT = "test_for_a_project_folder_that_is_not_there_a_root_that_is_gone_is_refused_in_the_store_checks_words"
XU_ONCE = "test_one_command_asks_the_store_once"
# the fix round (K1-K9, 2026-12-11)
#: The once-test's stores: one nothing refuses (K4: every later ask is reached), then two a handoff refuses.
XU_ONCE_KINDS = ("usable", "the-loads-succeed", "a-load-fails")
XU_ONE_LINE = "test_a_sentence_on_two_lines_still_gives_one_warning_line"
XU_REGION_LACKS = "test_a_region_the_store_lacks_is_refused_in_the_stores_words_before_any_fetch"
XU_NO_GIT = "test_an_in_repo_root_is_answered_without_running_git"
XU_NOT_SWALLOWED = "test_a_chain_that_raises_anything_else_is_not_swallowed"
XU_LOOP_IN_REPO = "test_an_in_repo_default_root_that_is_a_symlink_loop_is_a_project_not_tracked"  # renamed, step 4.2
XU_LOOP_EXTERNAL = "test_an_external_root_that_is_a_symlink_loop_still_says_file_not_found"
XU_EMPTY_UNLISTED = "test_an_empty_root_that_can_be_searched_but_not_listed_still_says_file_not_found"
XU_FILES_UNLISTED = "test_a_root_holding_the_files_that_can_be_searched_but_not_listed_prints_as_before"
XU_NOT_UTF8 = "test_a_usable_store_whose_branch_name_is_not_utf8_prints_as_before"

# ---- Phase 3 Exit, step 0b: st-harvest --arc asks whether its store can be used (test_harvest_store_check.py) ----
THS = "test_harvest_store_check.py"
HS_NOTHING = _ids("test_a_store_with_nothing_to_read_is_refused_in_the_store_checks_words_not_file_not_found",
                  "folder-gone", "empty-folder", "a-file", "plain-folder-without-them")
HS_T185 = "test_from_a_linked_work_tree_an_in_repo_root_named_by_its_absolute_path_is_refused"
HS_STILL = _ids("test_a_store_a_handoff_would_refuse_still_gives_the_same_list_under_one_warning_line",
                "git-data-gone", "a-repository", "dot-git-no-pointer", "a-plain-copy", "another-repositorys-work-tree",
                "core-worktree-set", "detached-head", "git-data-git-will-not-take", "an-extension-no-git-knows")
HS_SAME_LINE = _ids("test_the_warning_line_is_the_first_line_st_resume_prints_for_the_same_store",
                    "git-data-gone", "detached-head")
HS_OWN = "test_under_a_store_a_handoff_would_refuse_harvests_own_notes_and_refusals_follow_the_warning_line"
HS_OWN_ALL = _ids(HS_OWN, "records-no-handoff-yet", "not-in-the-store", "a-name-that-is-no-folder")
HS_EXTERNAL_GIT = "test_under_a_usable_store_an_arc_harvest_adds_only_the_store_chains_git_processes"
HS_ONCE = "test_one_command_asks_the_store_once_with_arc_and_never_without"
HS_FOLD = "test_the_warning_line_folds_a_sentence_that_holds_a_line_break"
HS_SWALLOW = "test_a_chain_that_raises_anything_else_is_not_swallowed"
HS_NO_ARC = "test_without_arc_a_store_whose_folder_is_gone_changes_nothing"
HS_NO_ARC_GIT = "test_without_arc_harvest_starts_the_git_processes_it_started_before_whatever_the_store"
HS_NOT_UTF8 = "test_a_usable_store_whose_branch_name_is_not_utf8_says_as_before"
HS_UNLISTED = "test_a_root_holding_the_files_that_cannot_be_listed_says_as_before"
HS_SCHEMA_1 = "test_a_schema_1_register_in_a_store_a_handoff_would_refuse_keeps_its_own_refusal"
HS_SCHEMA_1_T185 = "test_a_schema_1_register_whose_root_is_in_another_work_tree_says_schema_1"
HS_LOOP = "test_a_pointer_at_a_symlink_loop_still_says_file_not_found"
# step 0c (2026-12-15): the review's blind verdicts mended — findings 1, 2 and 5 of 3-exit-0b-harvest-review-2.md
HS_PARSE = "test_under_a_finding_a_register_that_does_not_parse_is_refused_in_the_stores_sentence"
HS_PARSE_CONTROL = "test_without_a_finding_a_register_that_does_not_parse_is_refused_in_its_own_words"
HS_T185_WORDS = "test_a_store_only_warned_of_in_a_folder_named_with_the_t185_words_is_listed_not_refused"
HS_LISTS = _ids("test_a_usable_store_and_an_in_repo_root_list_the_work_since_the_handoff_and_nothing_else",
                "external", "in-repo")
HS_NO_SUCH = "test_an_arc_the_store_does_not_hold_is_refused_in_harvests_own_words"
HS_NO_HANDOFF = "test_an_arc_with_no_handoff_yet_says_so_and_falls_back_to_the_last_commits"
#: The kinds of HS_STILL whose builder points the root AWAY from the folder the story's first run read.
HS_STILL_REPOINTED = _ids("test_a_store_a_handoff_would_refuse_still_gives_the_same_list_under_one_warning_line",
                          "a-repository", "a-plain-copy", "another-repositorys-work-tree", "core-worktree-set")
#: Every `!` line the file reads: the nine kinds, the same line as st-resume, harvest's own answers, the fold — and,
#: since step 0c, the store in a folder named with the T-185 words.
HS_EVERY_WARNING = HS_STILL | HS_SAME_LINE | HS_OWN_ALL | {HS_FOLD, HS_T185_WORDS}

# ---- Phase 3 Exit, step 1: the Exit's own test (test_store_exit.py; each clause's world built ONCE per run) ----
TEX = "test_store_exit.py"
EX_APPLIER = "src/sessiontracking/handoff/applier.py"
EX_ARCVIEWS = "src/sessiontracking/resume/arcviews.py"
EX_DISKS = ("case-sensitive", "case-insensitive")
EX_STORE_HISTORY = _ids("test_the_stores_history_is_exactly_the_commits_the_cycle_made", *EX_DISKS)
EX_PROJECT = _ids("test_no_command_gave_the_project_a_file_or_a_commit", *EX_DISKS)
EX_CHECKOFF = _ids("test_the_checkoff_ticked_the_task_in_the_stores_arc_task_file", *EX_DISKS)
EX_HEAD = _ids("test_last_handoff_head_is_the_projects_head_at_handoff_2", *EX_DISKS)
EX_HARVEST_CYCLE = _ids("test_harvest_after_handoff_1_listed_exactly_the_project_commit_made_since", *EX_DISKS)
EX_SUMMARY = _ids("test_the_summary_after_handoff_2_shows_what_it_wrote_newest_first", *EX_DISKS)
EX_RESENT = _ids("test_the_first_payload_sent_again_is_refused_for_its_stale_base_and_the_store_is_as_it_was",
                 *EX_DISKS)
EX_RUNS = _ids("test_every_run_directory_lies_in_the_clones_git_folder_and_the_store_holds_no_local", *EX_DISKS)
EX_CLOSE = _ids("test_closing_moved_the_open_task_to_the_shared_task_file_in_the_store", *EX_DISKS)
EX_MOVED_REFUSED = "test_after_the_move_each_command_is_refused_naming_the_pointer_and_the_mend"
EX_OLD_PATH = "test_after_each_refused_command_nothing_is_at_the_old_path"
EX_EIGHT = ("summary", "arc-summary", "region", "stage", "promote", "list", "start", "harvest")
EX_ADOPTED = "test_init_adopts_the_moved_folder_and_warns_naming_both_paths"
EX_MOVED_HARVEST = "test_after_adopting_harvest_lists_exactly_the_project_commit_made_since_the_new_handoff"
EX_SAME_SUMMARY = "test_after_the_remedy_the_summary_equals_the_one_from_before"
EX_STAGED_PROMOTED = "test_after_the_remedy_the_run_staged_before_the_break_is_promoted"
EX_NEW_HANDOFF = "test_after_the_remedy_a_new_handoff_commits_in_the_store"
EX_WRITER = "test_with_the_git_data_gone_each_writer_is_refused_in_the_stores_sentence"
EX_WRITERS = _ids(EX_WRITER, "stage", "promote", "list", "start")
EX_READERS = _ids("test_with_the_git_data_gone_each_summary_prints_as_before_under_one_warning_line",
                  "summary", "arc-summary")
EX_REGION = "test_with_the_git_data_gone_region_prints_no_region_under_its_own_lead_in"
EX_GONE_HARVEST = "test_with_the_git_data_gone_harvest_lists_as_before_under_the_summarys_line"
EX_GONE_UNCHANGED = "test_while_the_git_data_is_gone_the_store_files_the_project_and_the_staged_run_stay_as_they_were"
EX_INIT_REFUSED = "test_init_without_the_flag_refuses_naming_the_fresh_history_command"
EX_PUT_BACK = "test_with_the_git_data_put_back_the_history_is_whole"
EX_FRESH = "test_a_fresh_history_is_one_commit_holding_every_file_of_the_store"
EX_COPY_STAGE = "test_a_stage_beside_a_copy_is_refused_naming_the_copy_and_its_original"
EX_COPY_NOTHING = "test_a_stage_refused_for_a_copy_stages_nothing_and_leaves_the_store_as_it_was"
EX_COPY_SUMMARY = "test_the_summary_beside_a_copy_says_once_that_a_handoff_would_be_refused_naming_it"
EX_COPY_PROMOTE = "test_a_copy_that_arrives_after_the_stage_stops_the_promote_and_the_run_waits"
EX_COPY_SAME_RUN = "test_with_the_copy_moved_away_the_same_run_commits"
EX_NOTES_HANDOFF = "test_beside_an_unrelated_file_the_handoff_commits_with_no_warning"
EX_NOTES_FILE = "test_beside_an_unrelated_file_the_file_stays_byte_for_byte_and_untracked"


def _xu(test: str, kinds: tuple, *commands: str) -> set:
    """``test`` of test_resume_store_check.py for every kind × command named (`<kind>-<command>` ids)."""
    return {f"{test}[{kind}-{command}]" for kind in kinds for command in commands}


#: The two summaries (`st-resume`, `st-resume <arc>`), and the fetch, by the ids the file gives them.
XU_SUMMARIES = ("summary", "arc-summary")
XU_COMMANDS = (*XU_SUMMARIES, "region")
#: K8: every state the chain cannot be asked about (it raises there) — the previous engine's ending pinned.
# Not XU_LOOP_IN_REPO since step 4.2: a `.claude` that is a symlink loop holds no register, the project is NOT TRACKED,
# and it is refused before the store is asked.
XU_UNASKABLE = (_ids(XU_LOOP_EXTERNAL, *XU_COMMANDS)
                | _ids(XU_EMPTY_UNLISTED, *XU_COMMANDS) | _ids(XU_FILES_UNLISTED, *XU_COMMANDS)
                | _ids(XU_NOT_UTF8, *XU_COMMANDS))

# ---- T-190: every command takes the work tree's TOP; paths compared by IDENTITY (test_project_identity.py) ----------
# Every prediction written before the rows' first run.
TPI = "test_project_identity.py"
TPI_SYMLINK = "test_a_top_named_through_a_symlink_keeps_the_spelling_it_was_given"
TPI_WORKING_FOLDER = "test_a_working_folder_below_the_top_ends_as_the_top"
TPI_FLAG_SUB = "test_a_subdirectory_named_by_the_flag_ends_as_the_top"
TPI_CASE = "test_a_letter_case_door_ends_as_the_true_case"
TPI_S1_DEFAULT = "test_a_schema_1_project_named_below_its_top_ends_as_the_top"
TPI_S1_CONFIG = "test_a_schema_1_root_named_another_way_is_still_the_default"
TPI_RELATIVE = "test_a_relative_flag_ends_as_the_top_it_names"
TPI_WORKTREE = "test_a_worktree_started_below_the_top_is_the_tops_sibling"
TPI_HANDOFF = "test_a_schema_1_handoff_named_below_its_top_commits_as_through_the_top"
TPI_INIT = "test_an_init_door_in_another_case_ends_as_the_true_case"
#: The six letter-case doors (flag, working folder, root value) x the two configured roots, by their ids.
TPI_EVERY_CASE = _ids(TPI_CASE, *(f"{door}-{root}" for door in ("flag", "working-folder", "root-value")
                                   for root in ("git-config", "environment")))
#: The schema-1 doors through which the project or its value is spelled in another case.
TPI_S1_CASE = _ids(TPI_S1_CONFIG, "working-folder-in-another-case", "root-value-in-another-case")
#: Every door the FLAG names below the top, in each world that has one (schema 2 x 3 roots; schema 1 x 2).
TPI_EVERY_FLAG_SUB = (_ids(TPI_FLAG_SUB, "default-root", "git-config", "environment") | _ids(TPI_S1_DEFAULT, "flag")
                      | _ids(TPI_S1_CONFIG, "flag-below-the-top"))
#: Every door that runs from below the top with NO flag (schema 2 x 3 roots; schema 1 at the default).
TPI_EVERY_WORKING_FOLDER = (_ids(TPI_WORKING_FOLDER, "default-root", "git-config", "environment")
                            | _ids(TPI_S1_DEFAULT, "working-folder"))

TPE = "test_process_environment.py"
TPE_EVERY_START = "test_every_process_the_engine_starts_gets_the_clean_environment"
# ---- step 3.3, the conflicted copies: tests/test_conflicts.py and tests/test_conflicted_copies.py ----
CONFLICTS = "src/sessiontracking/conflicts.py"
TCF, TCC = "test_conflicts.py", "test_conflicted_copies.py"
CF_LAYOUTS = ("external", "in-repo")
CF_NAME = "test_a_name_is_a_copy_only_with_the_stem_a_separator_more_and_the_same_extension"
CF_OWNED = "test_the_owned_files_are_the_shared_ones_then_the_no_arc_sessions_then_each_arcs_by_name"
CF_EVERY = "test_every_copy_is_found_shared_first_then_the_sessions_then_the_arcs_by_name"
CF_ORIGINAL = "test_a_name_that_matches_more_than_one_owned_file_has_one_original"
CF_TRACKED = "test_a_file_git_tracks_is_no_copy_and_one_it_ignores_still_is"
CF_BESIDE = "test_beside_one_owned_file_only_its_own_copies_are_found"
CF_ASKED = "test_git_is_asked_once_and_only_when_a_name_matches"
CF_UNANSWERED = _ids("test_what_git_cannot_answer_is_raised_and_never_read_as_untracked", "every-copy", "beside-one-file")
CF_UNLISTED = "test_a_folder_that_cannot_be_listed_shows_no_copy_and_hides_none_elsewhere"
CF_ADAPTER = "test_the_adapter_takes_each_name_literally_and_answers_for_gits_index"
CF_USES = "test_a_copy_refuses_the_command_that_uses_its_original"
CF_SAID = "test_each_sentence_names_the_copies_and_hands_the_choice_to_the_user"
CF_WHOSE = "test_only_a_warning_says_whose_files_they_are_and_no_copy_gives_no_warning"
CF_NOT_UTF8 = "test_a_name_that_is_not_utf_8_is_looked_up_and_said_in_text_any_output_can_print"
# …and the fix round's
CF_CLOSEST = "test_the_original_is_the_longest_name_that_is_no_copy_itself"
CF_NO_SCHEMA_1 = "test_a_register_of_schema_1_has_no_copy"
CF_SPELLED = "test_a_file_git_tracks_is_no_copy_however_its_path_is_spelled"
CF_SPELLINGS = ("as-git-spells-them", "the-root-in-another-case", "the-arcs-folder-in-another-case")
CF_SAME_NAME = "test_a_tracked_file_of_the_same_name_excuses_no_copy_in_another_folder"
CF_ON_DISK = "test_an_arc_and_its_file_are_known_by_what_they_are_on_disk_not_by_their_spelling"
CF_ITS_NUMBER = "test_a_name_is_compared_only_with_the_entries_that_carry_its_number"
CF_NOT_ANOTHERS = "test_beside_one_file_git_is_not_asked_about_another_files_copy"
CF_ANY_NAME = "test_the_adapter_finds_a_tracked_name_whatever_it_holds_and_no_file_outside_its_repository"
CF_PRINTABLE = "test_an_original_and_an_arc_whose_names_are_not_utf_8_are_said_in_text_any_output_can_print"


def _cf(test: str, *cases: str) -> set:
    """``test``'s ids for each of ``cases`` in both layouts; with no case, the layouts alone."""
    return {f"{test}[{case}{'-' if case else ''}{layout}]" for case in (cases or ("",)) for layout in CF_LAYOUTS}


CF_REFUSED = _cf("test_a_handoff_is_refused_for_a_copy_of_a_file_it_uses_and_nothing_is_staged",
                 "arc-shared-file", "arc-its-own-file", "arc-its-record", "arc-its-entry", "no-arc-shared-file",
                 "no-arc-latest", "no-arc-entry")
CF_WARNED = _cf("test_a_handoff_goes_on_and_warns_of_a_copy_of_a_file_it_does_not_use",
                "arc-another-arcs-file", "arc-every-kind", "no-arc-every-kind")
CF_WAITS = _cf("test_a_copy_that_arrives_after_the_stage_leaves_the_run_waiting_until_it_is_dealt_with",
               "handoff-shared-file", "handoff-the-arcs-entry", "amend-shared-file")
CF_AMEND = {"test_an_amend_is_refused_at_its_stage_too_and_goes_through_once_the_copy_is_moved_out"}
CF_COMMITTED = _cf("test_a_promote_that_was_already_committed_still_says_so_over_a_copy")
CF_TWO_ARCS = _cf("test_one_copy_warns_the_other_arc_and_stops_its_own")
CF_ARC_REFUSED = "test_st_arc_is_refused_for_a_copy_of_a_file_it_uses_and_commits_nothing"
CF_ARC_WARNED = "test_st_arc_goes_on_and_warns_of_every_other_copy"
CF_TERMINAL = {"test_close_says_its_warning_in_the_text_for_a_terminal_too"}
CF_SUMMARY = "test_the_summary_opens_with_what_a_handoff_from_here_would_meet"
CF_SUMMARY_CASES = ("an-arcs-both", "an-arcs-refusal-alone", "an-arcs-warning-alone", "no-arc-both")
CF_UNDER_A_FINDING = {"test_under_a_store_a_handoff_cannot_use_the_copies_are_not_looked_for"}
CF_NO_GIT = {"test_where_git_cannot_answer_the_summary_goes_on_without_the_line_and_a_fetch_is_refused"}
CF_REGION = _cf("test_a_region_is_refused_for_a_copy_of_its_own_file", "shared", "an-arcs")
CF_REGION_AS_BEFORE = "test_a_region_is_fetched_as_before_over_anything_else"
CF_CANNOT_SAY = "test_a_command_that_writes_is_refused_when_git_cannot_say_whether_a_file_is_tracked"
CF_COST = "test_looking_for_copies_costs_one_git_process_and_only_where_a_name_matches"
CF_SCHEMA_1 = {"test_under_register_schema_1_nothing_is_looked_for"}
# …and the fix round's
CF_ADVICE = _cf("test_doing_what_the_refusal_says_lets_the_same_run_go_through", "handoff", "amend")
CF_FIRST = {"test_a_refused_promote_names_what_to_deal_with_first_and_lists_no_warning"}
CF_FAILS = {"test_a_promote_that_fails_in_its_transaction_still_says_its_warning"}
CF_TICK = _cf("test_a_tick_in_another_arcs_task_file_that_has_a_copy_is_refused_at_stage_and_at_promote", "handoff", "amend")
CF_TICK_NO_ARC = {"test_a_tick_in_an_arcs_task_file_is_refused_outside_any_arc_too"}
CF_TICK_WARNED = _ids("test_a_tick_beside_a_copy_of_a_file_it_does_not_edit_goes_on_and_warns",
                      "a-tick-in-its-own-file", "a-copy-of-another-file-of-that-arc")
CF_SEARCH_REFUSES = "test_a_tick_the_search_refuses_is_refused_in_the_searchs_own_words"
CF_TICK_NOWHERE = _ids(CF_SEARCH_REFUSES, "no-such-task", "a-folder-that-is-no-arcs", "not-utf-8", "unreadable")
CF_TWO_TICKS = "test_one_tick_among_others_is_enough_to_refuse_the_handoff"
CF_DISK_ONCE = "test_the_disk_is_asked_about_a_folder_once_and_only_where_git_spells_a_path_otherwise"
CF_AHEAD = "test_tasks_are_searched_for_ahead_only_where_a_tick_may_meet_a_copy"
CF_OTHER_BRANCH = "test_an_arc_on_a_branch_of_another_name_is_refused_for_its_own_files_copy"
CF_LETTER_CASE = _cf("test_an_arc_named_in_another_letter_case_is_refused_for_its_own_files_copy")
CF_BOTH_WARNINGS = {"test_adopt_says_both_its_warnings"}
CF_ONE_LINE = {"test_the_summary_says_a_copy_whose_name_holds_a_line_break_on_one_line"}
CF_GONE = {"test_a_copy_is_refused_though_its_original_is_gone"}
CF_GOES_ON = "test_where_git_cannot_say_a_command_that_writes_new_files_goes_on_with_its_message"
CF_NO_GIT_AT_ALL = {"test_with_no_git_on_the_path_the_summary_goes_on_and_a_fetch_is_refused"}
CF_OUTSIDE = "test_a_copy_in_another_arcs_folder_outside_the_repository_only_warns"
CF_OUTSIDE_ALL = _ids(CF_OUTSIDE, "handoff", "close", "adopt")
CF_BEFORE = "test_st_arc_looks_for_copies_before_it_commits"


TFH = "test_fresh_history_copies.py"
FH_COPY = "test_a_conflicted_copy_is_left_out_of_a_fresh_history_and_named"
FH_LEFT_OUT = _ids(FH_COPY, "a-shared-file", "spaces", "a-name-that-reads-as-a-pattern", "an-arcs-file", "an-entry")
FH_LETTER_CASE = "test_a_copy_is_left_out_where_the_register_spells_its_folder_in_another_letter_case"
FH_STILL_SAID = "test_after_it_the_commands_still_speak_of_the_copy_until_the_user_decides"
FH_AGAIN = "test_the_same_command_after_a_failed_commit_still_leaves_the_copy_out"
FH_UNREADABLE = "test_a_register_that_cannot_be_read_is_said_and_every_file_is_committed"
FH_NO_REGISTER = "test_without_a_register_every_file_is_committed_as_before"

# ---- T-175, the wording slice: what the commands SAY under an external store (test_wording_external.py) --------------
# Every prediction written before the rows' first run.
TWD = "test_wording_external.py"
WD_CONSOLE = "src/sessiontracking/console.py"
WD_EXT, WD_IN = "external", "in-repo"
WD_KEY = "test_a_key_another_arc_holds_is_refused_naming_where_that_arc_was_seen"
WD_NAME = "test_a_name_another_arc_holds_is_refused_naming_where_that_folder_was_seen"
WD_RECORD = "test_a_record_that_cannot_be_read_refuses_a_new_arc_and_says_how_to_mend_it"
WD_TABLE = "test_the_table_of_list_says_where_each_arc_was_seen_and_what_was_read"
WD_JSON = "test_the_json_of_list_says_where_each_arc_was_seen_and_what_was_read"
WD_HELP = "test_the_help_of_st_arc_says_what_list_shows"
WD_CLOSE = "test_close_tells_the_terminal_where_its_commit_is"
WD_SAME_JSON = "test_a_command_that_commits_answers_the_same_json_in_both_layouts"
WD_BIND = "test_bind_past_an_unmerged_branch_is_refused_saying_what_binding_now_would_do"
WD_OFF = "test_close_off_the_arcs_branch_is_refused_saying_why_it_runs_there"
WD_FROM = "test_a_from_that_names_no_commit_still_says_the_projects_refs_were_read"
WD_STORE = "test_a_store_a_handoff_refuses_is_said_in_the_users_words_by_every_command"
WD_T185 = "test_from_a_linked_work_tree_the_region_of_another_work_trees_root_is_not_printed_and_says_why"
WD_FOLD = "test_a_text_is_folded_onto_one_line_at_its_line_breaks_and_nowhere_else"
WD_ONE_WARNING_LINE = "test_a_reason_that_holds_a_line_break_still_gives_one_warning_line"  # row XU25's
WD_IDENTITY = "test_the_arcs_view_still_leaves_the_checkouts_own_record_out_of_a_disagreement"
#: The five stories of `st-arc` that name the place an arc was seen and end with the note of what was read.
WD_READERS = (WD_KEY, WD_NAME, WD_RECORD, WD_TABLE, WD_JSON)


def _wd(layout: str, *tests: str) -> set:
    """Each story of test_wording_external.py in ONE layout."""
    return {f"{test}[{layout}]" for test in tests}


#: The family's stores, by their ids: those "not a tracking store" words; those over which NOTHING loads (the summary
#: is refused, and so is `--region` at its register); those whose files still load (the summary prints, `--region`
#: refuses at the finding).
WD_NOT_A_STORE = ("a-plain-copy", "an-empty-folder", "a-file", "a-repository", "dot-git-no-pointer")
WD_NOTHING_LOADS = ("another-repositorys-work-tree", "an-empty-folder", "a-file", "a-repository", "folder-gone")
WD_STILL_LOADS = ("a-work-tree-of-its-own", "a-plain-copy", "dot-git-no-pointer", "an-extension-no-git-knows",
                  "a-detached-head", "git-data-gone")
WD_EVERY_STORE = _ids(WD_STORE, *WD_NOTHING_LOADS, *WD_STILL_LOADS)
# item 2b — found after the ruling and approved the same day (AB-D30): a test file and rows (WDB) of its own
TWDB = "test_wording_external_2b.py"
WDB_VIEW = "test_the_arcs_view_says_where_a_record_that_cannot_be_read_was_seen"
# T-205 — the pins the review of the wording slice asked for, and two more their own reviews found: a test file and
# rows (WP) of its own
TWP = "test_wording_pins.py"
WP_NAME = "test_a_name_only_the_working_tree_holds_is_refused_naming_that_place_by_the_layout"
WP_KEY = "test_a_key_only_the_working_tree_holds_is_refused_naming_that_place_by_the_layout"
WP_SEEN = "test_the_seen_column_of_a_record_only_the_working_tree_holds_follows_the_layout"
WP_JSON_SEEN = "test_the_json_seen_of_a_record_only_the_working_tree_holds_follows_the_layout"
WP_EMPTY_TABLE = "test_the_table_of_an_empty_listing_ends_with_the_layouts_note"
WP_EMPTY_JSON = "test_the_json_of_an_empty_listing_holds_the_layouts_note"
WP_TODAY = "test_a_command_that_commits_answers_todays_json"
WP_EDITED_JSON = "test_the_json_of_an_arc_edited_by_hand_says_where_the_other_record_was_seen"
WP_EDITED_TABLE = "test_the_table_of_an_arc_edited_by_hand_says_where_the_other_record_was_seen"
WP_SHOWN_FROM = "test_the_table_of_a_committed_draft_edited_by_hand_says_where_the_shown_record_is_from"
WP_NO_RECORD = "test_a_name_taken_by_a_folder_with_no_record_is_refused_with_the_layouts_note"


def _wp_in_both_layouts(test: str, command: str) -> set:
    """One command's two cases of a story of test_wording_pins.py that runs per layout AND per command."""
    return _ids(test, f"{WD_EXT}-{command}", f"{WD_IN}-{command}")


# ---- T-194 / T-195 (test_paths_git_is_handed.py): the spelling git is handed, and a top as git prints it ----------
TGP = "test_paths_git_is_handed.py"
GP_S1 = "test_the_schema_1_writers_end_as_their_true_case_control"
GP_S2 = "test_the_schema_2_writers_end_as_their_true_case_control"
GP_ROOT_DOORS = ("root-below-true-case-parents", "root-and-parents-in-another-case")
GP_GONE = "test_a_file_gone_from_disk_is_seen_under_its_folders_other_spelling"
GP_CELL = "test_a_dirty_file_is_seen_and_staged_whatever_the_folder_is_called"
GP_DEFAULT = "test_a_default_root_handoff_commits_its_files_as_the_index_spells_them"
GP_ABSENT = "test_a_part_that_is_not_on_disk_is_handed_as_given"
GP_UNHELD = "test_a_file_in_a_folder_git_holds_nothing_of_is_staged_as_the_disk_spells_it"
GP_TWICE = "test_one_folder_the_index_holds_twice_gives_each_file_its_own_spelling"
GP_ROLLBACK = "test_a_rejected_commit_of_a_new_file_is_unstaged_under_the_spelling_it_was_staged"
GP_SWITCH = "test_a_switch_forgets_what_the_index_held"
GP_INDEX_UTF8 = "test_a_name_in_the_index_that_is_not_utf_8_does_not_stop_the_adapter"
GP_ONCE = "test_git_lists_its_index_once_per_adapter_and_only_for_a_read_on_a_ref"
GP_HARVEST = "test_harvest_asks_git_nothing_about_an_external_root"
GP_CONTROL = "test_where_letter_case_tells_files_apart_two_spellings_stay_two_files_and_git_is_asked_nothing_more"
GP_DOT_DOT = "test_a_top_named_by_dot_dot_gets_its_worktree_beside_it"
GP_SPACE = "test_a_top_whose_name_ends_in_white_space_is_not_its_neighbour"
GP_INIT = "test_init_run_in_a_top_whose_name_ends_in_a_space_points_that_clone"
GP_TOP_UTF8 = "test_a_top_whose_name_is_not_utf_8_works_with_the_flag"
# T-194's fix round, part 1 (AB-D31): the rule measured with several paths in one call, and a read on a ref
GP_MP_SEE = "test_one_call_naming_several_paths_sees_stages_and_commits_them_all"
GP_MP_UNDO = "test_one_call_naming_several_paths_is_undone_whole"
GP_STRAY = "test_a_handoff_with_a_stray_in_the_recased_sessions_folder_is_refused_as_its_control"
GP_SUBC = "test_a_handoff_below_a_recased_sessions_folder_commits_its_new_entry"
GP_TWOSP = "test_an_index_holding_the_tasks_under_another_spelling_commits_each_handoff_whole"
GP_A2 = "test_an_arc_on_a_branch_that_spells_the_folder_as_the_register_is_seen_and_its_key_refused"
GP_ROOT = "test_the_root_itself_is_handed_as_a_dot_and_sees_a_change_anywhere_below_it"
GP_LITERAL_ENV = "test_an_inherited_literal_pathspecs_setting_does_not_silence_a_changed_file"
GP_C2 = "test_an_external_stores_adapter_sees_and_stages_a_file_named_in_another_case"
GP_STORE_DOOR = "test_an_arc_named_in_another_case_under_an_external_store_ends_as_its_true_case_control"
GP_TRANSACTION = "test_a_staging_transaction_and_its_undo_start_no_listing_of_the_index"
GP_COMMANDS = "test_a_command_that_reads_refs_lists_the_index_once_per_adapter_and_again_after_a_switch"
GP_X3 = "test_one_file_the_index_holds_under_two_spellings_reads_dirty_until_the_index_is_mended"
# T-194's fix round, part 2 (AB-D31 (4), (5); the pins of T-195's sites; the readers of another ref)
GP_PREMISE = "test_the_true_case_story_is_the_story_it_names"
GP_GIT_DATA_INIT = "test_init_names_the_store_after_a_clone_whose_git_data_ends_in_a_space"
GP_GIT_DATA_RUNS = "test_a_run_under_an_external_root_lands_in_the_clones_git_data_whose_name_ends_in_a_space"
GP_READERS = "test_the_readers_of_another_ref_answer_through_the_commands_as_before_t_194"
GP_ARC_NAME_DOOR = _ids(GP_S2, "arc-named-in-another-case")
GP_WHITE = _ids(GP_SPACE, "space", "newline")
# T-194's fix round, part 3 (the second review's E1-E6, D1; contract 4.1-4.3)
GP_SUBCS = _ids(GP_SUBC, "in-repo", "external-store")
GP_E1 = "test_an_arc_whose_branch_holds_only_the_index_spelling_is_seen_and_its_key_refused"
GP_E3 = "test_a_read_on_a_ref_asks_both_spellings_in_one_git_process"
GP_E4 = "test_a_ref_holding_the_folder_under_both_spellings_gives_the_folders_and_names_of_both"
GP_E2 = "test_a_failed_git_step_says_the_arguments_git_was_given"
GP_BIND_CLOSE = "test_bind_and_close_start_the_git_processes_of_the_engine_before_t_194"
GP_REGION = "test_a_region_fetch_names_the_arc_as_its_folder_spells_it"
GP_FILE_ENTRY = "test_a_file_in_the_arcs_folder_does_not_rename_the_arc_typed"
TNA = "test_paths_not_ascii.py"
GN_HELD = _ids("test_a_held_name_outside_ascii_handed_in_another_case_is_seen_staged_undone_and_committed",
               "a-file-part", "a-folder-part", "a-circled-letter")
GN_LISTED = "test_a_pure_ascii_path_lists_no_folder_and_a_part_outside_ascii_lists_its_own_once"
GN_NOT_ON_DISK = "test_a_part_that_is_not_on_disk_stays_as_given"
GN_CONTROL = "test_on_a_disk_that_tells_letter_case_apart_nothing_is_looked_up"
GP_SWITCHES = _ids(GP_SWITCH, "switch", "switch_detached", "switch-whose-post-checkout-hook-fails")
#: The probe worlds where git's index and the disk spell the sessions folder apart (W7: the index holds nothing).
GP_MP_DIFFER = ("W1", "W2", "W4", "W6")
#: The cells of the probe where git's index and the disk spell the folder differently (index-disk-given).
GP_INDEX_IS_NOT_THE_DISK = _ids(GP_CELL, *(f"{index}-{disk}-{given}" for index, disk in
                                           ((".claude", ".Claude"), (".Claude", ".claude"))
                                           for given in (".claude", ".Claude", ".CLAUDE")))
#: The cells where the caller names the folder otherwise than git's index does.
GP_GIVEN_IS_NOT_THE_INDEX = _ids(GP_CELL, *(f"{index}-{disk}-{given}" for index in (".claude", ".Claude")
                                           for disk in (".claude", ".Claude")
                                           for given in (".claude", ".Claude", ".CLAUDE") if given != index))


# ---- T-171 (AB-D26, AB-D33): a checkout finds its own `.tracking/` — tests/test_tracking_folder_found.py ----
TLF = "test_tracking_folder_found.py"
LF_LOOKUP = "test_the_lookup_takes_the_folder_that_holds_a_register"
LF_READ = "test_a_checkout_holding_only_tracking_is_read_there_by_every_reader"
LF_HANDOFF = "test_a_handoff_from_a_checkout_holding_only_tracking_writes_there_alone"
LF_WORKTREE = "test_a_worktree_started_from_a_tracking_checkout_hands_off_in_its_own_tracking"
LF_BRANCH_POINT = "test_start_from_a_branch_point_that_keeps_tracking_puts_the_arc_in_its_tracking"
LF_SCHEMA_1_POINT = "test_start_from_a_tracking_checkout_at_a_schema_1_branch_point_is_refused_and_undone"
LF_PLACES = "test_the_line_is_said_once_and_first_at_each_place_a_command_warns"
LF_EVERY_PLACE = ("a-handoff-outside-any-arc", "an-arcs-handoff", "an-arcs-amend", "start", "start-in-a-worktree",
                  "adopt", "bind", "bind-unchanged", "close")
LF_SUMMARY = "test_the_summary_opens_with_the_line_before_every_other"
LF_SUMMARIES = ("no-arc", "an-arc", "an-arc-beside-a-copy")
LF_ORDER = "test_the_line_comes_before_the_copies_and_the_default_branch_warnings"
LF_UNREAD_FOLDER = "test_a_promoted_handoff_leaves_the_unread_folder_as_it_was"
LF_NOT_SAID = "test_the_line_is_not_said_where_one_register_is_read"
LF_SILENT = "test_the_commands_that_stay_silent_print_what_they_print_without_the_unread_register"
LF_INIT = "test_init_refuses_a_checkout_that_tracks_in_either_folder"
LF_REFUSED = "test_a_schema_1_register_in_tracking_is_refused_in_the_words_of_how_it_was_taken"
LF_REFUSING = ("st-resume", "st-rotate", "st-handoff")
LF_WORKTREE_SENTENCE = "test_with_worktree_a_root_a_setting_names_in_the_project_is_refused_in_its_new_last_sentence"
LF_CONFIG = "test_resumes_config_messages_name_the_register_and_resume_yaml_it_read"
LF_COST = "test_a_tracking_checkout_starts_the_git_processes_of_its_claude_twin"
LF_CONTEXT_DEFAULT = "test_a_context_built_without_the_files_it_loaded_names_the_default_roots"
#: The lookup's cases whose root is the `.tracking/` it FOUND (no setting).
LF_FOUND = ("B3-tracking", "B4-tracking-and-claude-schema-1", "B5-both", "B6-tracking-schema-1", "B7-both-schema-1",
            "B10-one-that-does-not-parse", "an-empty-environment-falls-through", "an-empty-git-config-falls-through",
            "a-claude-without-a-register-beside-it", "a-folder-where-claudes-register-goes",
            "a-symlink-loop-where-claudes-register-goes", "trackings-register-a-link-to-claudes")
#: Those of them where `.claude/` holds a register too.
LF_FOUND_BESIDE_CLAUDE = ("B4-tracking-and-claude-schema-1", "B5-both", "B7-both-schema-1",
                          "B10-one-that-does-not-parse", "an-empty-environment-falls-through",
                          "an-empty-git-config-falls-through")
#: And those where `.claude/` is there without one.
LF_FOUND_BESIDE_NO_REGISTER = ("a-claude-without-a-register-beside-it", "a-folder-where-claudes-register-goes",
                               "a-symlink-loop-where-claudes-register-goes")
LF_AS_BEFORE = "test_where_no_tracking_folder_is_found_each_command_answers_as_before"
LF_NAMED = "test_a_register_named_explicitly_silences_the_line"
LF_OWN_NAMED = "test_the_roots_own_register_named_in_another_spelling_keeps_the_line"
LF_START_OF = "test_start_speaks_of_the_checkout_it_was_run_in"
LF_LINKED_PROJECT = "test_the_line_is_said_in_a_checkout_reached_through_a_symlink"
LF_SHUT = "test_a_tracking_folder_that_cannot_be_opened_is_refused_by_every_command"
LF_SHUT_UNASKED = "test_where_a_setting_names_the_root_a_tracking_that_cannot_be_opened_is_not_asked"
LF_SHUT_CLAUDE = "test_a_claude_that_cannot_be_opened_is_passed_over_without_a_line"
LF_INIT_TAKES = "test_init_makes_a_store_for_a_clone_whose_claude_holds_no_register"
LF_NAMED_REFUSED = "test_a_schema_1_register_named_explicitly_is_refused_by_the_file_that_was_named"
LF_SUBFOLDER = "test_a_register_named_from_a_subfolder_is_named_as_the_file_it_is"
LF_KNOWS_ITS_FILE = "test_a_loaded_register_knows_its_file_and_so_does_an_arcs_own"
LF_LINKS = ("tracking_a_link_to_claude", "claudes_register_a_link_to_trackings")
LF_ONE_FILE = "trackings-register-a-link-to-claudes"
LF_DISK_FAILS = "test_whatever_keeps_the_register_from_being_told_is_refused_in_the_systems_words"
LF_INIT_ADOPTS = "test_init_adopts_beside_a_tracking_that_cannot_be_opened_where_a_setting_names_the_root"
LF_OWN_REFUSED = "test_the_roots_own_schema_1_register_named_explicitly_is_refused_as_the_roots_own"
LF_EVERY_SHUT = {f"{LF_SHUT}[{command}-{folder}]" for folder in ("the-folder", "its-handoff-folder")
                 for command in ("summary", "region", "list", "handoff", "rotate", "harvest-for-an-arc", "init")}


def _lf_refused(*hows: str) -> set:
    """The refusal family's cases for each command and each of ``hows`` (`git-config`, `environment`, `found`)."""
    return {f"{LF_REFUSED}[{command}-{how}]" for command in LF_REFUSING for how in hows}


def _lf_named_refused(*hows: str) -> set:
    """The refusal of a register NAMED, for each command that takes one and each of ``hows`` (`git-config`, `found`)."""
    return {f"{LF_NAMED_REFUSED}[{command}-{how}]" for command in ("st-resume", "st-resume-region", "st-handoff")
            for how in hows}


def _lf_config(messages: tuple, states: tuple) -> set:
    return {f"{LF_CONFIG}[{message}-{state}]" for message in messages for state in states}


LF_NO_SUCH_ROLE, LF_NO_ARC_ROLE = ("a-role-no-register-defines",), ("no-arc-scoped-role",)
LF_BOTH_MESSAGES = LF_NO_SUCH_ROLE + LF_NO_ARC_ROLE
# ---- row 4.7: init seeds the starter into a store it creates; T-183 (test_store_starter.py) ----
STORE_STARTER = "src/sessiontracking/store/starter.py"
TSS = "test_store_starter.py"
SD_SUMMARY = "test_a_new_store_prints_its_summary_and_an_empty_region_at_once"
SD_ARC = "test_an_arc_starts_and_its_first_handoff_writes_both_kinds_of_region_and_a_task_in_each_file"
SD_OUTSIDE = "test_a_handoff_outside_any_arc_files_a_task_and_the_next_one_ticks_it"
SD_NOTHING = "test_init_seeds_nothing_into_a_store_it_adopts_or_gives_a_fresh_history"
SD_ADOPTED = _ids(SD_NOTHING, "adopted-with-a-register", "adopted-without-one")
SD_FRESH = _ids(SD_NOTHING, "fresh-history-with-a-register", "fresh-history-without-one")
SD_FINISHED = "test_an_interrupted_creation_is_finished_by_the_same_command"
SD_WRITTEN = "test_a_starter_file_an_interrupted_creation_lacks_is_written"
SD_REFUSED = "test_an_unborn_store_holding_more_than_inits_own_files_is_refused_and_left_as_it_was"
SD_STRAY = "test_a_stray_file_in_the_starter_folder_is_not_seeded"
SD_LACKS = "test_a_starter_file_the_package_lacks_stops_init_before_anything_changes"
SD_EXTERNAL = "test_under_an_external_store_a_project_path_with_a_space_shows_its_commits_and_its_dirty_file"
SD_SCHEMA_1 = "test_under_schema_1_in_repo_the_git_steps_run_with_no_shell"
SD_NO_COMMIT = "test_a_project_with_no_commit_still_prints_the_fallback"
SD_NOT_UTF8 = "test_a_subject_that_is_not_utf8_is_shown_with_a_replacement_character"
#: The re-run that finishes an interrupted creation (status `adopted`, the starter seeded).
SD_COMPLETED = {SD_FINISHED, SD_WRITTEN}
# row 4.7's mends (after review)
SD_IGNORED = "test_under_a_global_ignore_of_md_and_yaml_files_init_an_arc_and_a_handoff_all_commit"
SD_UNREADABLE = "test_a_starter_path_that_cannot_be_read_is_refused_and_left_as_it_was"
SD_NOT_LISTED = "test_a_starter_path_git_does_not_list_is_refused_all_the_same"
SD_HIDDEN = _ids(SD_NOT_LISTED, "an-edited-file-its-gitignore-hides", "an-empty-folder")
SD_NO_SHELL = "test_the_git_steps_hand_git_an_argument_list_and_no_shell"
SD_NO_GIT = "test_a_git_that_cannot_be_started_gives_the_steps_fallback"
SD_PACKAGE_DATA = "test_the_package_data_rule_covers_every_starter_file"
# ---- st-tracking install (steps 4.1, 4.6): tests/test_install_placements.py (pure), test_install_command.py ----
INSTALL = "src/sessiontracking/install/"
IN_PLACEMENTS, IN_HARNESSES, IN_RULES, IN_STEPS = (f"{INSTALL}{name}.py" for name in (
    "placements", "harnesses", "rules", "steps"))
IN_COMMAND, IN_TRACKING, IN_PROFILE, IN_CHOOSE, IN_CHECK, IN_REPOSITORY = (f"{INSTALL}{name}.py" for name in (
    "command", "tracking", "profile", "choose", "check", "repository"))
TIP, TIC = "test_install_placements.py", "test_install_command.py"
IN_CHOICE = "test_each_choice_places_exactly_these_paths"
IN_IDENTITY = {"test_two_paths_an_identity_calls_one_file_are_one_placement_serving_both",
               "test_a_claude_md_that_links_to_agents_md_is_one_placement"}
IN_BLOCK = "test_the_block_is_added_or_replaced_and_everything_else_keeps_its_bytes"
IN_BROKEN = "test_a_broken_block_is_refused_in_its_own_words_naming_the_file"
IN_IMPORTS = "test_the_direct_imports_are_read_outside_fences_and_code_spans"
IN_BACKUP = "test_a_backup_is_the_first_free_name_and_never_an_earlier_one"
IN_RULES_LAND = "test_the_rules_block_lands_in_each_rules_file_and_nothing_else_moves"
IN_SECOND_RUN = "test_a_second_run_changes_no_byte_and_no_mtime"
IN_INTERRUPTED = ("test_a_creation_stopped_before_its_register_leaves_the_checkout_as_it_was_and_the_same_command_"
                  "completes_it")
IN_REFUSAL = "test_each_refusal_is_said_in_its_own_words_and_changes_nothing"
IN_HARNESS = "test_with_no_harness_named_the_harnesses_are_recorded_found_or_asked"
IN_NO_CHOICE = "test_with_no_harness_to_take_the_install_is_refused_with_the_commands_to_choose_from"
IN_CHECK_STATE = "test_the_check_answers_each_state_and_the_registers_contract"
IN_STORE_SENTENCE = "test_a_store_that_cannot_be_used_is_said_in_the_store_checks_own_sentence"
IN_DRY_RUN = "test_a_dry_run_answers_what_an_install_would_do_and_writes_nothing"
IN_SKILL_TWICE = "test_a_skill_replaced_twice_keeps_both_earlier_copies"
IN_ON_TRACKING = "test_a_repository_on_tracking_gets_no_tracking_file"
TIR = "test_install_repository.py"
IR_GIT = "test_git_that_gives_no_answer_where_a_repository_lies_is_refused_in_its_own_words"
IR_REFUSAL = "test_each_refusal_is_said_in_its_own_words_and_changes_nothing"
IR_CUT = "test_a_write_cut_off_leaves_the_old_state_and_the_same_command_completes_it"
IR_SAME = "test_what_the_check_calls_the_same_an_install_leaves_with_no_backup"
IR_NOT_UTF8_SKILL = "test_a_skill_that_is_not_utf8_is_replaced_and_kept_byte_for_byte"
IR_BACKUP_NAMED = "test_a_failure_after_a_backup_names_the_backup_and_the_rerun_keeps_a_second"
IR_IGNORED_WARNED = "test_a_rules_file_git_ignores_is_installed_and_named_in_the_warnings_not_in_the_commit"
IR_IGNORED_ADDED = "test_a_rules_file_git_ignores_is_left_out_of_the_printed_command_which_commits_the_rest"
IR_SUBFOLDER = ("test_from_a_subfolder_of_a_path_with_a_space_and_a_quote_the_printed_command_commits_every_placed_"
                "file")
IR_TWICE = "test_a_second_run_before_the_commit_names_every_file_and_a_third_after_it_none"
IR_EDITED = "test_a_rules_file_the_user_edited_is_named_in_words_that_stay_true"
IR_BAK = "test_a_backup_in_the_repository_is_named_as_one_not_to_commit"
IR_WARNED = "test_what_the_checkout_holds_is_said_in_the_warnings_and_the_install_goes_on"
IR_PROJECT = "test_every_answer_names_the_project_it_took"
IR_OWN_BRANCH = "test_a_register_only_the_checked_out_branch_holds_is_made_again_where_the_work_tree_lost_it"
IR_NO_TERMINAL = "test_with_stdin_a_terminal_and_stderr_captured_nothing_is_asked_and_the_answer_comes_at_once"
IR_CANNOT_READ = _ids(IR_REFUSAL, "a-file-that-cannot-be-read", "a-file-that-cannot-be-read-checked",
                      "a-file-that-cannot-be-read-dry-run")
IN_LEVEL_STORY = "test_level_project_places_the_skills_in_the_repository_and_the_next_command_commits_them"
IN_NEW_REPO = "test_a_new_repository_gets_tracking_rules_and_skills_and_resumes_and_hands_off_once_committed"
IN_CHECK_RECORDED = "test_a_check_with_no_harness_named_checks_the_harnesses_recorded"
IN_OFFERED = "test_the_commands_offered_repeat_the_command_as_given"
IN_NOT_WARNED = "test_a_claude_md_that_imports_agents_md_and_holds_no_block_is_not_warned_of"
IN_CLAUDE_ALONE = "test_claude_code_alone_adds_no_block_to_a_claude_md_whose_import_holds_one"
IN_A_FOLDER = "test_a_claude_md_that_is_a_folder_is_refused_as_one_when_no_harness_is_named"
IN_WHITE_SPACE = "test_a_codex_home_of_white_space_is_not_set"
IN_ROLE_NOT_UTF8 = "test_a_role_file_that_is_not_utf8_is_a_role_that_does_not_resolve"
IN_DANGLING = "test_a_dangling_backup_link_is_skipped_for_the_next_free_name"
IN_SETTINGS = "test_a_claude_folder_of_settings_alone_is_no_v11_layout"
IN_LAST_LOOK = "test_a_new_file_is_written_only_where_nothing_is_when_it_is_written"
#: The check worlds that say the other-branches sentence (every one with a register to check).
IN_SAYS_BRANCHES = _ids(IN_CHECK_STATE, "installed", "a-skill-edited", "line-ends-aside", "the-block-by-its-whole-text",
                        "a-shared-block-renamed-away", "an-arc-control", "an-arc-block-renamed-away", "a-store",
                        "a-claude-md-that-imports-agents-md")
#: The mends after review 4.1-2, part 2 (what a harness reads): test_install_reads.py (TIRD) and the families added.
TIRD = "test_install_reads.py"
IN_GUARD_BOTH = "test_a_claude_md_that_imports_agents_md_and_holds_a_block_of_its_own_gets_todays_and_both_are_named"
IN_READS = "test_what_a_harness_reads_is_each_file_once_with_what_it_holds"
IN_NO_IMPORT = "test_a_harness_that_follows_no_import_reads_its_rules_file_alone"
IN_PLANS = "test_the_rules_go_into_every_file_a_harness_reads_that_holds_them_else_into_one"
IN_HOME_PLANS = "test_zero_footprint_rules_go_into_the_home_files_and_never_into_the_repository"
IN_ENTRY_REFUSED = "test_a_rules_file_of_the_harnesses_own_that_cannot_be_used_is_refused"
IN_SENTENCE = "test_the_read_twice_sentence_names_each_file_and_the_version_it_holds"
IN_R2 = "test_after_an_install_no_harness_reads_an_old_block_and_the_check_and_a_second_run_agree"
IN_OUTSIDE = "test_an_old_block_outside_the_repository_counts_for_nothing_is_said_and_never_written"
IN_SAID = "test_where_a_harness_will_not_read_what_was_placed_is_said_never_refused"
IN_CHECK_SPEAKS = "test_a_check_says_nothing_of_a_file_that_holds_no_block_yet"
IN_CONFIG = "test_claude_config_dir_holds_claude_codes_home_rules_and_skills"
IN_LINK = "test_a_rules_file_written_through_a_link_outside_the_repository_is_named"
IR_RERUN = "test_a_rerun_after_a_failure_names_what_the_first_run_wrote_too"
IR_COMMITTED = "test_once_the_register_is_committed_the_tracking_files_are_the_users_work_in_progress"
#: The check worlds built on an install in a new repository with both harnesses.
IN_CHECKS_AFTER_AN_INSTALL = _ids(IN_CHECK_STATE, "installed", "a-skill-edited", "line-ends-aside",
                                  "the-block-by-its-whole-text", "a-shared-block-renamed-away", "an-arc-control",
                                  "an-arc-block-renamed-away", "a-claude-md-that-imports-agents-md")
#: What drops an import that holds the block from Claude Code's placements reddens in TIC (IN12, IN76).
IN_IMPORT_NOT_PLACED = (_ids(IN_RULES_LAND, "claude-md-imports-agents-md")
                        | {IN_CLAUDE_ALONE, IN_NOT_WARNED, IN_SECOND_RUN, IN_CHECK_RECORDED, IN_LEVEL_STORY}
                        | IN_CHECKS_AFTER_AN_INSTALL)
#: The same drift, over TIRD's R2 worlds.
IN_R2_BY_IMPORT = _ids(IN_R2, "C-L1-both-one-block", "C-L2-the-imported-v11-block-is-replaced", "F2-an-imported-docs-file",
                       "F9b-an-escaped-space", "C-L7-two-hops", "F5-dot-claude-imports-agents-md")
IN_READS_PY, IN_NOTICES = f"{INSTALL}reads.py", f"{INSTALL}notices.py"
IN_NO_SPANS = ("    spans = [span for start, line in _lines_with_offsets(text) if not _inside(start, fenced)\n"
               "             for span in _code_spans(line, start)]\n", "    spans = []\n")
IN_ENTRIES_ONLY = ("    holders = _held_in_ground(reads, profile, folders)\n    if holders:\n",
                   "    holders = [fact for fact in reads if fact.version is not None and fact.via is None]\n    if holders:\n")
IN_EVERY_PROBLEM = ("if fact.via is None and fact.problem is not None), None)", "if fact.problem is not None), None)")
IN_NO_DOT_CLAUDE = ("repository_rules=(\"CLAUDE.md\", \".claude/CLAUDE.md\"),", "repository_rules=(\"CLAUDE.md\",),")
IN_NOT_SAID_OUTSIDE = ("    return tuple(_outside(harness, fact, profile, folders) for harness in harnesses\n",
                       "    return tuple(_outside(harness, fact, profile, folders) for harness in ()\n")
IN_MARKER_IN_CODE_TAKEN = ("    if found is not None:\n        line =", "    if False:\n        line =")
IN_SKILLS_AT_HOME = ("    if harness.skills_follow_config:\n", "    if False:\n")
IN_REGISTER_FIRST = ("    return (Placement(IGNORE, None, tracking / IGNORE_FILE), *starter, register)\n",
                     "    return (Placement(IGNORE, None, tracking / IGNORE_FILE), register, *starter)\n")


#: The last mends (4.1-5: N1–N13) and K3's list: the tests they added.
IR_FOLDER_LINK = "test_a_folder_link_out_of_the_repository_is_named_and_the_command_next_prints_commits_the_link"
IR_LINK_INSIDE = "test_an_uncommitted_link_to_a_file_of_the_repository_is_named_in_next_and_is_no_write_outside"
IR_HOME_LINK = "test_a_home_folder_reached_through_a_link_is_no_write_outside"
IR_CLAUDE_LINK = "test_a_claude_folder_linked_out_of_a_new_repository_is_no_store_and_the_install_is_in_repo"
IR_MERGED = "test_a_branch_whose_register_this_branch_already_holds_in_its_history_does_not_stop_the_install"
IR_WAYS_ON = "test_a_new_repository_beside_a_home_block_is_refused_and_each_way_on_it_names_works"
IR_LOOP = "test_a_link_loop_on_the_way_to_a_placement_is_a_folder_refused_naming_it"
IR_GIT_AFTER = "test_git_failing_after_the_writes_is_an_install_whose_next_says_what_is_not_known"
IR_ZF_NEXT = "test_a_zero_footprint_install_where_no_store_is_says_so_and_what_makes_one"
IR_MEND_CMD = "test_a_differs_check_names_the_command_that_mends_it_and_that_command_does"
IR_ONE_FILE = "test_where_the_home_folder_is_the_repository_one_file_is_never_said_to_be_at_two_levels"
IR_PUBLISHED = "test_a_checkout_that_holds_its_register_asks_no_other_branch"
IR_TILDE = "test_a_codex_home_with_a_tilde_is_read_below_the_home_folder"
IR_SETTING_ROOT = "test_a_root_a_setting_names_is_no_new_tracking_folder_of_the_install"
IR_TAKES_BACK = "test_a_rules_file_a_rule_takes_back_is_no_file_git_ignores"
IN_ON_ITS_OWN = "test_in_a_clone_on_a_store_the_agents_md_claude_code_reads_on_its_own_is_said"
IN_CAP_HOME = "test_the_32_kib_cap_is_said_of_project_docs_only"
IN_READ_THROUGH = "test_the_files_read_through_are_the_chain_of_importers_in_the_repository"
IN_CONSTANTS = "test_every_constant_the_install_defines_is_read_somewhere"
IN_HELP = "test_install_help_says_what_is_placed_where_and_the_harness_default"
IR_N7 = _ids(IR_REFUSAL, "N7-a-new-repository-beside-a-home-block", "N7-the-same-checked", "N7-the-same-dry-run",
             "N7-any-harnesss-home-file", "N7-before-the-harnesses-are-asked")
#: The SAID worlds that name `--profile in-repo` beside a block at home (N7 turns them into refusals without it).
IN_SAID_AT_HOME = _ids(IN_SAID, "the-rules-at-home-and-in-the-repository", "todays-text-at-home-is-read-twice-and-that-is-all",
                       "an-old-block-at-home-is-named-with-its-remedy", "an-earlier-text-of-v12-at-home",
                       "no-remedy-that-cannot-be-followed")
IR_HOLDS_CONTROL = "test_beside_a_home_block_a_repository_that_holds_its_register_needs_no_profile_named"
# check 4.1-5 (D-1, D01, D02): the install commands a sentence prints name the repository; two drifts given a test
IN_OUTSIDE_THROUGH = ("test_an_old_block_outside_the_repository_reached_through_the_new_claude_mds_import_is_said_and_"
                      "never_written")
IN_ON_ITS_OWN_IMPORTS = _ids(IN_ON_ITS_OWN, "D02-and-what-agents-md-imports")
IN_NAMING_THE_TOP = "    if options.repo_root is not None or project is None:\n        return options.command\n"
IN_HOLDERS_LINE = ("    holders = _held_in_ground(_read_through_the_import(harness, shared, folders, read, identity), profile, "
                   "folders)\n")
IN_BOTH_LEVELS_OLD = "    old = [fact for fact in held if not holds_todays_block(fact.text, fact.path, text)]\n"


# ---- step 4.2, contract 1 (agent 4.2-2): `st-handoff --draft` and the stage's mends; every set predicted before its run
DRAFT_PY = "src/sessiontracking/handoff/draft.py"
TDR = "test_handoff_draft.py"
DR_LAYOUTS = ("in-repo", "arc", "external")
DR_UNEDITED = _ids("test_a_draft_staged_unedited_is_refused_and_filled_commits_leaving_every_region_file_as_it_was",
                   *DR_LAYOUTS)
DR_REFUSED = "test_a_draft_is_refused_in_its_own_words_and_writes_nothing"
DR_ONE_REGION = _ids("test_one_region_edited_is_the_only_region_written", *DR_LAYOUTS)
DR_TASKS = _ids("test_a_task_filed_with_the_next_id_and_a_checkoff_of_an_open_id_both_land", *DR_LAYOUTS)
DR_AMEND = _ids("test_an_amend_draft_holds_the_task_block_alone_and_files_a_task", *DR_LAYOUTS)
DR_DIRTY = _ids("test_an_uncommitted_tracking_file_warns_the_draft_and_refuses_the_stage_by_name", *DR_LAYOUTS)
DR_NOT_WRITTEN = _ids("test_a_dirty_file_the_payload_does_not_write_does_not_stop_its_handoff", *DR_LAYOUTS)
DR_SINCE = "test_a_draft_staged_after_a_commit_warns_of_the_commits_its_seed_lacks"
DR_REGISTER = _ids("test_a_draft_refused_after_its_register_changed_says_to_draft_again", "a-role-removed",
                   "a-newer-schema")
DR_HEAD = "test_the_head_lines_are_read_by_no_parser"
DR_LEFT = _ids("test_a_region_left_as_it_was_is_not_refused_when_another_handoff_wrote_it_but_an_edited_one_is",
               *DR_LAYOUTS)
DR_MARKER = "test_a_block_marker_the_author_wrote_is_the_authors_error_and_one_the_region_held_is_not"
DR_ARC_BASE = "test_an_arc_block_with_no_base_names_the_fetch_with_its_arc_and_it_runs_as_printed"
DR_RUN_FOLDER = "test_a_refused_stage_leaves_its_reason_in_its_run_folder"
DR_PROMOTE = _ids("test_a_failed_promote_says_where_the_text_is_and_its_remedy_stages_it_as_printed", *DR_LAYOUTS)
DR_NOT_A_FILE = "test_a_payload_that_is_not_a_file_is_one_sentence_not_a_traceback"
DR_AMEND_REMEDY = _ids("test_an_amends_draft_and_its_failed_promote_say_what_an_amend_needs_and_stage_it_as_one",
                      *DR_LAYOUTS)
DR_SUBJECT = "test_a_seeded_subject_that_quotes_a_marker_is_left_out_with_a_warning"
DR_NO_STAMP = "test_a_draft_is_refused_in_its_own_words_and_writes_nothing[a-file-with-no-stamp]"
DR_SHAPES = "test_every_region_survives_its_own_round_trip_or_the_draft_names_the_line"
DR_SHAPES_REFUSED = ("a role line", "a form feed", "a vertical tab", "U+0085", "U+2028")
DR_SHAPES_KEPT = _ids(DR_SHAPES, "plain", "empty", "no final newline", "ends in a blank line", "starts with a blank line",
                      "a line ---", "a code fence", "a frontmatter-like line", "a ### summary line",
                      "trailing spaces and a tab", "a nested block", "an arc marker quoted", "its own marker quoted",
                      "CRLF line ends on disk", "a lone CR", "a field role")
#: Every test whose staged draft ends with its EMPTY task block — refused when that block is not left out.
DR_EMPTY_TASK_BLOCK = (DR_UNEDITED | {f"{DR_REFUSED}[a-pending-run]"} | DR_ONE_REGION | DR_AMEND | DR_DIRTY
                       | DR_NOT_WRITTEN | {DR_SINCE, DR_HEAD} | DR_LEFT | {f"{DR_MARKER}[a-nested-block-kept]"}
                       | DR_PROMOTE | DR_SHAPES_KEPT | DR_AMEND_REMEDY | {DR_SUBJECT})
# ---- step 4.2, the review's mends (agent 4.2-5): their tests in test_handoff_draft.py; sets predicted before the run
DR_OWN_IDS = _ids("test_open_task_ids_lists_each_open_lines_own_id_never_one_it_only_mentions", "in-repo", "arc")
DR_KIND_FULL, DR_KIND_AMEND = sorted(_ids(
    "test_a_draft_staged_as_the_other_kind_is_refused_in_one_sentence_whose_stage_runs_as_printed",
    "a-handoffs-draft-staged-with-amend", "an-amends-draft-staged-without"))
DR_TASK_BLOCK = "test_the_drafts_task_block_is_its_own_files_or_left_out_never_another"
DR_BLOCK_THERE, DR_BLOCK_MISSING = (f"{DR_TASK_BLOCK}[an-arcs-block-there]",
                                    _ids(DR_TASK_BLOCK, "an-arcs-block-missing", "the-shared-block-missing"))
DR_COUNTED = "test_a_handoff_committed_since_the_draft_is_no_commit_its_seed_lacks"
DR_OVERLAPS = "test_two_roles_on_overlapping_spans_warn_and_a_handoff_editing_one_of_them_commits"
DR_SCHEMA_1_STAMP = "test_a_schema_1_refusal_of_a_stamped_payload_says_nothing_of_a_draft"
DR_WAITING = "test_a_payload_that_is_not_a_file_names_the_waiting_run_and_its_commands_run_as_printed"
DR_GIT_ADD = _ids("test_the_uncommitted_paths_are_named_as_git_add_takes_them_in_the_repository_named", *DR_LAYOUTS)
DR_SEED_LINE = "test_the_seeds_head_line_is_one_sentence_naming_harvests_choice_and_the_bullets_written"
DR_KEPT_INPUT = "test_a_failed_runs_input_restaged_as_printed_stays_in_its_folder"
DR_MARKER_LINE = "test_a_marker_refusal_names_the_payload_files_own_line"
DR_ROUND_TRIP_LINE = "test_a_round_trip_refusal_names_the_tracking_files_own_line"
DR_MALFORMED = "test_an_arc_blocks_malformed_base_names_the_fetch_with_its_arc_and_it_runs_as_printed"
DR_FLAGS = "test_the_commands_a_draft_prints_carry_the_repo_root_and_the_registry_it_was_given"
DR_REGISTER_ROLES = _ids("test_a_draft_refused_after_its_register_changed_says_to_draft_again", "a-role-removed",
                         "a-role-made-nomodel", "a-base-on-a-role-made-append")
DR_NOT_UTF8 = _ids(DR_REFUSED, "context-not-utf8", "tasks-not-utf8", "arc-context-not-utf8")
#: The mends' tests that stage a draft whose EMPTY task block is left out (DR_EMPTY_TASK_BLOCK's kin).
DR_EMPTY_TASK_BLOCK = DR_EMPTY_TASK_BLOCK | {DR_KIND_FULL, DR_COUNTED, DR_WAITING, DR_KEPT_INPUT, DR_FLAGS} | DR_GIT_ADD \
    | _ids(DR_OVERLAPS, "equal", "nested", "partial")
# ---- step 4.2, contract 2: `st-resume --out` (tests/test_resume_out.py) -------------------------------------------------
TRO = "test_resume_out.py"
RO_STORY = _ids("test_out_writes_what_the_summary_prints_and_says_where_each_part_is",
                "schema-1", "in-repo", "arc", "external")
RO_STORY_ON_AN_ARC = _ids("test_out_writes_what_the_summary_prints_and_says_where_each_part_is", "arc", "external")
RO_COPIES = _ids("test_the_files_out_writes_are_no_conflicted_copies_and_its_bang_lines_are_repeated", "arc", "external")
RO_HANDOFF = _ids("test_a_handoff_after_out_commits_without_its_file", "in-repo", "arc", "external")
RO_HANDOFF_ON_AN_ARC = _ids("test_a_handoff_after_out_commits_without_its_file", "arc", "external")
RO_REGION = "test_out_with_region_is_refused_in_one_sentence_and_nothing_is_written"
RO_NO_ROOT = "test_out_never_makes_the_tracking_root_and_says_it_could_not_write"
RO_ROWS = "test_a_schema_1_summary_names_each_section_by_its_title_or_by_its_kind"
#: 4.2-5 (mend 13, C11): only the engine's own `!` lines are repeated.
RO_BANG = "test_out_repeats_the_engines_own_bang_lines_never_a_regions_line_that_starts_with_one"
# ---- step 4.2, contract 2: a project that is not tracked (tests/test_not_tracked.py) -----------------------------------
TNT = "test_not_tracked.py"
NT_STATES = ("bare", "settings-only", "empty-tracking")
NT_COMMANDS = ("summary", "arc-summary", "region", "out", "draft", "stage", "promote", "abort", "list", "start",
               "adopt", "bind", "close", "harvest", "arc-harvest", "rotate")


def _nt(*commands: str) -> set:
    """The family's cases for ``commands``, in every state that is not tracked."""
    return _ids("test_every_reading_command_says_the_project_is_not_tracked",
                *(f"{state}-{command}" for state in NT_STATES for command in commands))


NT_CONTROL = "test_a_tracked_project_answers_as_before"
NT_REMEDIES = _ids("test_each_remedy_the_sentence_prints_starts_tracking_when_run_as_printed", "install", "init")
NT_RESUME_YAML = "test_a_resume_yaml_naming_a_register_elsewhere_does_not_track_the_project"

# ---- step 4.2, the last mends (agent 4.2-10): four new test files, each with rows of its own ------------------------
TDM = "test_handoff_draft_mends.py"
DM_LAYOUTS = ("in-repo", "arc", "external")
DM_SINCE = "test_the_stage_says_of_the_commits_since_a_draft_what_harvest_would_credit_now"
DM_REWRITES = _ids(DM_SINCE, *(f"{move}-{layout}" for move in ("the-last-commit-amended", "a-rebase", "a-reset")
                               for layout in DM_LAYOUTS), "another-branch-in-repo")
DM_REWRITES_ON_AN_ARC = _ids(DM_SINCE, *(f"{move}-{layout}" for move in ("the-last-commit-amended", "a-rebase", "a-reset")
                                         for layout in ("arc", "external")))
DM_HAND = "test_a_tracking_file_changed_by_hand_is_named_by_the_rule_that_seeds"
DM_OWN = "test_a_handoffs_own_commit_is_never_named_even_beside_a_newer_one_merged"
DM_LOG = _ids("test_a_history_git_cannot_list_is_a_warning_and_the_run_is_staged", *DM_LAYOUTS)
DM_NOT_SEEDED = "test_a_payload_with_no_seeded_what_was_done_is_told_nothing_of_the_commits_since"
DM_HARVEST_FLAGS = "test_the_harvest_the_stage_prints_runs_from_the_folder_the_stage_was_run_in"
DM_WAITING = _ids("test_with_a_run_waiting_a_missing_payload_names_its_promote_and_its_abort_and_no_draft",
                  *(f"{layout}-{remedy}" for layout in DM_LAYOUTS for remedy in ("--id", "--abort")))
DM_EDITED = _ids("test_with_an_edited_draft_there_a_missing_payload_names_that_file_and_its_stage", *DM_LAYOUTS)
DM_NEW_DRAFT = "test_with_no_run_and_no_edited_draft_a_missing_payload_leads_to_a_new_draft"
DM_NO_BLOCK = _ids("test_an_amend_with_no_task_block_is_drafted_while_a_task_can_be_checked_off",
                   *(f"{state}-{layout}" for layout in ("arc", "external")
                     for state in ("the-block-missing", "the-file-empty", "the-file-gone")))
DM_SHARED_OPEN = "test_outside_an_arc_the_shared_files_open_tasks_are_enough_for_an_amend"
DM_NEITHER = _ids("test_an_amend_with_no_task_block_and_no_task_to_check_off_is_refused_saying_both", "in-repo", "arc")
DM_INDEX = _ids("test_a_damaged_index_warns_the_draft_and_refuses_the_stage_in_gits_own_words", "in-repo", "external")
DM_CUT = _ids("test_a_handoffs_draft_cut_down_to_its_task_block_is_staged_as_the_amend_it_is", *DM_LAYOUTS)
DM_ALONE = "test_a_draft_staged_unedited_after_its_register_changed_is_told_that_alone"
DM_REGION = _ids("test_a_region_no_draft_can_hold_is_refused_by_its_line_and_its_file_by_full_path", "the-entrys-header",
                 "its-own-header", "a-malformed-header", "another-roles-header")
DM_HEADERS = DM_REGION - {"test_a_region_no_draft_can_hold_is_refused_by_its_line_and_its_file_by_full_path"
                          "[another-roles-header]"}
DM_UTF8 = "test_a_tracking_file_that_is_not_utf8_is_named_by_its_full_path"
DM_MARKER = "test_a_marker_is_refused_by_every_line_of_the_payload_that_holds_it"
DM_COUNT = "test_the_drafts_json_counts_the_bullets_it_wrote"
DM_SPACE = "test_an_uncommitted_name_with_a_space_is_printed_as_git_add_takes_it"
TRW = "test_resume_out_warnings.py"
RW = "test_out_repeats_the_engines_warning_from_wherever_it_is_printed"
RW_ALL = _ids(RW, "header", "header-external", "recent-sessions", "recent-sessions-external", "open-arcs-unreadable",
              "open-arcs-unreadable-external", "open-arcs-disagree", "copies", "two-registers", "store")
RW_ONE_OFF = "test_a_views_line_keeps_its_mark_on_the_line_it_prints_first_and_no_other_line_gains_one"
TNM = "test_not_tracked_mends.py"
NM_OUTSIDE = _ids("test_outside_any_repository_the_cause_is_said_and_no_command_is_offered", "summary", "region", "out",
                  "draft", "stage", "promote", "abort", "list", "harvest", "rotate")
NM_WHERE = _ids("test_where_a_repository_lies_the_register_is_what_is_missing", "a-repository", "a-broken-git")
# 4.2-12: the old branch's story runs in one checkout and in a linked work tree; 4.2-14: the one way the sentence names
NM_OLD = _ids("test_an_old_branch_of_a_tracked_project_is_told_the_way_that_runs_there", "one-checkout", "linked")
NM_NO_WORK_TREE = _ids("test_where_no_work_tree_is_the_cause_is_said_whatever_names_the_folder", "a-bare-repository",
                       "repo-root-from-a-repository")
NM_WAY = "test_the_way_the_sentence_names_runs_as_printed"
TXW = "test_tracking_init_worktrees.py"
XW_REFUSED = _ids("test_a_register_in_another_work_tree_refuses_init_and_is_named", "main-.tracking", "main-.claude",
                  "linked-.tracking", "linked-.claude")
XW_GOES_ON = _ids("test_init_goes_on_where_no_other_work_tree_holds_a_register", "no-register", "a-work-tree-gone",
                  "a-branch-not-checked-out")
XW_RERUN = "test_a_re_run_that_leaves_the_pointer_as_it_is_answers_as_before"
XW_SHUT = "test_this_work_trees_own_folder_that_cannot_be_opened_is_judged_as_before"
# 4.2-12: the guard asks only where the clone has no pointer yet, and its refusal names a way out that runs as printed
XW_MOVED = "test_a_store_moved_is_adopted_at_its_new_place_whatever_another_work_tree_holds"
XW_REMOVED = _ids("test_removing_the_work_tree_the_refusal_names_lets_init_run_again", "a-store-to-make",
                  "a-creation-to-finish")
# 4.2-14: git keeps a locked work tree too; the pointer set by hand is the way on from every work tree (4.2-13 K1)
XW_GIT_KEEPS = _ids("test_git_keeps_the_work_trees_the_sentence_says_it_keeps_and_init_stays_refused", "not-committed",
                    "locked")
XW_MAIN = "test_the_main_work_trees_register_offers_no_removal_and_the_pointer_set_by_hand_goes_on"
XW_CLEARED = _ids("test_a_pointer_cleared_as_init_says_meets_the_other_work_tree_and_the_pointer_set_by_hand_goes_on",
                  "the-old-store", "a-new-store")
# 4.2-12: a code commit whose subject looks like a handoff's, named where the seed is by files
DM_LOOKS = "test_a_code_commit_whose_subject_looks_like_a_handoffs_is_named_exactly_where_harvest_lists_it"
DM_LOOKS_BY_FILES = _ids(DM_LOOKS, "on-an-arc", "external")


# ---- T-232, ground A (agent T-232-1A): tests/test_handoff_draft_pins.py, tests/test_gitio_names.py ----
PA_PINS, PA_NAMES = "test_handoff_draft_pins.py", "test_gitio_names.py"
PA_BULLETS = "test_what_was_done_lists_every_commit_harvest_credits_the_newest_first"
PA_NOTES = "test_the_json_carries_what_harvest_said_beside_its_list"
PA_AFTER = "test_after_a_handoff_the_seed_starts_at_its_commit"
PA_UNBORN = "test_a_branch_with_no_commit_still_gets_its_draft_with_gits_own_words"
PA_NO_SEED = "test_an_amends_draft_names_no_seed"
PA_ORDER = "test_on_an_arc_the_arcs_own_regions_come_before_the_shared_ones"
PA_SPANS = "test_each_section_spans_from_its_role_line_to_the_line_before_the_next"
PA_BYTES = "test_the_json_counts_the_drafts_bytes_not_its_characters"
PA_NEXT_ID = "test_the_next_task_id_is_one_past_the_highest_not_the_first_free"
PA_SIDE_BY_SIDE = "test_an_arcs_draft_and_one_outside_any_arc_lie_side_by_side"
PA_CLEAN = _ids("test_a_draft_of_a_clean_world_and_its_stage_warn_of_nothing", *DR_LAYOUTS)
PA_ALONE = "test_a_draft_warns_of_an_uncommitted_session_or_record_though_no_region_lives_there"
PA_FILE_GONE = "test_each_region_whose_file_is_gone_is_left_out_by_its_role_and_its_file"
PA_LEADS_OUT = "test_a_tracking_path_that_leads_out_of_the_repository_is_said_by_the_draft"
PA_ONE_EDIT = "test_an_edited_draft_is_refused_for_its_edit_and_for_nothing_else"
PA_SPACES = _ids("test_a_task_block_of_spaces_alone_is_left_out", "in-repo", "arc")
PA_LAST = "test_an_untouched_last_region_counts_as_left_as_it_was_only_past_two_blank_lines"
PA_SECOND = "test_the_second_of_two_sessions_on_one_arc_is_told_the_fetch_takes_the_arc"
PA_RUN_FOLDER = "test_a_stage_refused_over_an_uncommitted_file_leaves_its_whole_reason_and_the_whole_payload"
PA_NO_RUN_FOLDER = "test_a_payload_refused_by_its_own_text_leaves_no_run_folder_in_the_clone_of_a_store"
PA_NO_TRACE = "test_a_draft_refused_off_its_arcs_branch_leaves_no_file_and_no_folder"
PA_UNQUOTED = _ids("test_a_name_git_quoted_is_read_as_the_disk_spells_it", "a-letter-outside-ascii", "a-double-quote",
                   "a-tab")
PA_NEVER_NONE = "test_a_change_git_listed_is_never_named_as_none"
PA_INSIDE = _ids("test_a_name_inside_a_path_asked_or_around_it_is_that_paths", "a-file-below-the-folder-asked",
                 "a-folder-git-lists-whole-above-the-file-asked")
PA_CASE = "test_a_name_in_another_case_is_the_path_asked_only_where_the_disk_says_so"
#: The rows-only decisions: existing tests that see one, by the cases that do.
PA_SINCE_ALL = _ids(DM_SINCE, "another-branch-in-repo", *(
    f"{move}-{layout}" for layout in DM_LAYOUTS
    for move in ("nothing", "a-code-commit", "the-last-commit-amended", "a-rebase", "a-reset", "another-handoff-credited-it")))
PA_HAND_ALL = _ids(DM_HAND, "outside-an-arc", "on-an-arc", "on-an-arc-whose-record-is-orphaned")
PA_LOOKS_ALL = _ids(DM_LOOKS, "on-an-arc", "external", "outside-an-arc", "on-an-arc-whose-record-is-orphaned")
PA_NOT_LISTED = "test_a_history_git_cannot_list_is_a_warning_and_the_run_is_staged"
PA_UNEDITED_IN_REPO = _ids("test_a_draft_staged_unedited_is_refused_and_filled_commits_leaving_every_region_file_as_it_was",
                           "in-repo", "arc")
PA_TASK_FILE_GONE = _ids("test_an_amend_with_no_task_block_is_drafted_while_a_task_can_be_checked_off", "the-file-gone-arc",
                         "the-file-gone-external")
PA_REPLACED = "test_a_second_draft_over_an_untouched_one_replaces_it_and_says_so"
PA_TWO_NAMES = "test_the_two_draft_names_are_never_taken_for_a_conflicted_copy_while_a_planted_one_is"
PA_OTHER_KIND = "test_a_draft_staged_as_the_other_kind_is_refused_in_one_sentence_whose_stage_runs_as_printed"
PA_EDITED_ON_AN_ARC = _ids("test_with_an_edited_draft_there_a_missing_payload_names_that_file_and_its_stage", "arc", "external")
PA_CUT_ON_AN_ARC = _ids("test_a_handoffs_draft_cut_down_to_its_task_block_is_staged_as_the_amend_it_is", "arc", "external")


# ---- the cloud review's mends (slice A of PR 95; 2026-12-24) — test_cloud_review_mends.py -------------------------
CR_TESTS = "test_cloud_review_mends.py"
CR_ORCHESTRATOR = "src/sessiontracking/handoff/orchestrator.py"
CR_GITIO = "src/sessiontracking/handoff/gitio.py"
CR_INIT = "src/sessiontracking/store/init.py"
CR_SCHEMA = "src/sessiontracking/register/schema.py"
CR_KEYS = "src/sessiontracking/arcs/keys.py"
CR_FIRST = _ids("test_a_first_handoff_commits_whatever_its_archive_folder_holds", "no-archive-folder",
                "an-empty-archive-folder", "an-archive-holding-an-empty-folder")
CR_ROTATES = _ids("test_a_handoff_that_rotates_into_an_archive_with_no_file_commits_what_it_rotated",
                  "ignores-letter-case", "tells-letter-case-apart")
CR_REFUSED = _ids("test_a_commit_refused_over_an_empty_archive_leaves_the_tracking_files_as_they_were",
                  "ignores-letter-case", "tells-letter-case-apart")
CR_KEY = "test_a_key_the_tracked_text_spells_is_refused_whatever_the_session_inherits"
CR_FRESH = "test_a_fresh_history_leaves_a_conflicted_copy_out_whatever_the_session_inherits"
CR_INHERITS = ("with-literal-pathspecs-inherited", "with-nothing-inherited")
CR_ARC = "test_an_arc_is_not_named_with_a_character_git_reads_as_a_pattern"
CR_LAYOUT = "test_a_registers_layout_names_no_folder_with_a_character_git_reads_as_a_pattern"
CR_BRACKET_ALONE = {"test_a_closing_bracket_alone_is_still_a_name"}


def _cr_named(character: str) -> set:
    """The tests that name a folder with ``character`` (`a-star`, `a-question-mark`, `a-bracket`)."""
    return _ids(CR_ARC, f"start-{character}", f"adopt-{character}") | _ids(CR_LAYOUT, character)


# ---- T-262, family NT (agent T-262-rows): the measured decisions of a project that is not tracked, and had no row ----
PBN_LOOKED = "(Roots(project, project / name).registry) for name in IN_REPO_DIRNAMES)"
PBN_WHOLE_SENTENCE = _nt(*NT_COMMANDS) | {NT_RESUME_YAML}
PBN_SCHEMA_1 = _ids(E_SCHEMA1, "start", "start-worktree", "adopt", "bind", "close", "list", "list-json")
PBN_ROTATE_REFUSED = '        print(f"st-rotate: {exc}", file=sys.stderr)\n        return 2\n'
PBN_ROTATE_EXIT_1 = '        print(f"st-rotate: {exc}", file=sys.stderr)\n        return 1\n'


# ---- T-262, family O (agent T-262-rows): `st-resume --out` — decisions that tests already see, now with rows ----
PBO_REFUSED = {RO_REGION, RO_NO_ROOT, "test_a_summary_that_is_refused_is_refused_alike_with_out_and_writes_nothing"}
PBO_PLAIN = "test_a_schema_1_summary_still_reads_role_files_from_the_project_root"
PBO_SETTING = _ids(NT_CONTROL, "unusable-store-summary") \
    | _ids("test_each_remedy_the_sentence_prints_starts_tracking_when_run_as_printed", "init")


# ---- T-262, family HA (agent T-262-rows): harvest's own decisions, seen by a test and by no row ----
PBH_ARC, PBH_PORT = "test_harvest_arc.py", "test_harvest.py"
PBH_GIT_FAILS = "test_port_writes_gits_stderr_verbatim_and_returns_its_code"
PBH_NO_ANCESTOR = "test_a_boundary_that_is_no_longer_an_ancestor_falls_back_and_says_so"
#: What `--arc` says before it falls back, in each of the ways a record cannot be used.
PBH_FALLS_BACK = {PBH_NO_ANCESTOR, "test_with_no_legacy_boundary_either_it_is_the_last_twenty_and_both_notes",
                  "test_a_recorded_commit_this_clone_does_not_have_falls_back_the_same_way",
                  "test_an_arc_that_has_never_handed_off_uses_the_legacy_boundary_and_says_so", HA_FALLBACK}
#: The arc's listings that hold more than one subject.
PBH_IN_ORDER = {"test_an_arcs_harvest_is_the_work_since_its_last_handoff_newest_first",
                "test_only_a_commit_that_touches_nothing_else_is_dropped",
                "test_only_what_a_handoff_writes_is_dropped_not_everything_under_the_tracking_root",
                "test_what_a_merge_brought_in_is_not_the_arcs_work"}


# ---- T-262, family HB (agent T-262-rows): the harvest's exit codes, its notes, its order, its setting ----
PBK_ARC = "test_harvest_arc.py"
PBK_NOT_AN_ARC = {"test_an_arc_under_schema_1_is_refused"} | _ids("test_an_arc_that_is_not_there_is_refused_and_named",
                                                                  "unknown", "two-segments")
PBK_BOTH_NOTES = "test_with_no_legacy_boundary_either_it_is_the_last_twenty_and_both_notes"
PBK_NEVER = "test_an_arc_that_has_never_handed_off_uses_the_legacy_boundary_and_says_so"
PBK_LAST_20 = _both("test_no_handoff_falls_back_to_exactly_the_last_20") \
    | _both("test_fallback_lists_first_parent_non_merges")
#: The stories whose store or register cannot be used: `st-harvest --arc` refuses before it looks for the arc.
PBK_REFUSED = HS_NOTHING | {HS_PARSE, HS_PARSE_CONTROL, HS_T185, HS_SCHEMA_1, HS_SCHEMA_1_T185, HS_LOOP}
#: The stories a setting alone makes tracked: the register lies in a store, none in the project.
PBK_BY_ITS_SETTING = (HS_NOTHING | HS_STILL | HS_SAME_LINE | HS_OWN_ALL
                      | {HS_PARSE, HS_PARSE_CONTROL, HS_T185_WORDS, HS_NO_SUCH, HS_NO_HANDOFF, HS_SCHEMA_1, HS_LOOP,
                         HS_EXTERNAL_GIT, HS_FOLD, HS_SWALLOW}
                      | _ids("test_a_usable_store_and_an_in_repo_root_list_the_work_since_the_handoff_and_nothing_else",
                             "external")
                      | _ids(HS_ONCE, "usable-with-arc", "the-load-succeeds-with-arc", "the-load-fails-with-arc"))
#: What only the arc's own record tells a draft and its stage: the subject rule answers otherwise there.
PBK_BY_THE_RECORD = _ids(DM_SINCE, "another-handoff-credited-it-external") | _ids(DM_HAND, "on-an-arc") \
    | DM_LOOKS_BY_FILES | {DM_COUNT}
# ---- T-262, cut L (agent T-262-tests): what `st-resume --out`'s answer lists (tests/test_resume_out_listing.py) ----
PBL_OUT = "test_resume_out_listing.py"
PBL_LISTED = "test_every_part_is_listed_with_its_lines_and_its_name"
PBL_NAMES = _ids(PBL_LISTED, "the-parts-no-step-prints")
# ---- T-262, cut F: what `st-resume --out` refuses, and the name of its file (tests/test_resume_out_refusals.py) ----------
PBF_REFUSALS = "test_resume_out_refusals.py"
PBF_CANNOT_WRITE = "test_a_summary_that_cannot_be_written_is_refused_naming_its_file_and_why"


# ---- T-262, cut S1 (agent T-262-tests): harvest's two notes, each whole, in the order it says them ----
PBS_SEED = "test_harvest_seed.py"
PBS_PRINTED = "test_harvest_prints_the_arcs_whole_note_then_that_no_handoff_was_found"
PBS_HELD = "test_the_seed_holds_the_arcs_whole_note_then_that_no_handoff_was_found"
PBS_NEVER, PBS_NOT_HERE = "it-records-no-handoff", "its-commit-is-not-here"
# ---- T-262, cut S2 (agent T-262-tests): where harvest's notes reach — a draft's seed, and a harvest git stops ----
PBG_REACH = "test_harvest_notes_reach.py"
PBG_IN_THE_DRAFT = _ids("test_a_drafts_seed_says_first_why_the_arcs_record_was_not_used",
                        "a-handoff-by-subject", "no-handoff-at-all")
PBG_BEFORE_GIT = _ids("test_where_git_lists_nothing_harvests_notes_come_before_gits_words", "no-arc", "an-arc")


# ---- T-262, cut U1 (agent T-262-tests): what counts as a register, and as a repository, where nothing is tracked ----
PBU_PINS = "test_not_tracked_pins.py"
PBU_A_FOLDER = "test_a_register_that_is_a_folder_is_no_register"
PBU_A_GIT = "test_where_a_git_lies_that_git_will_not_take_the_register_is_what_is_missing"


# ---- T-262, cut U2 (agent T-262-tests): a project its setting alone tracks — test_tracked_by_setting_pins.py ----
PBV_TESTS = "test_tracked_by_setting_pins.py"
PBV_OWN_WORDS = "test_where_a_setting_alone_tracks_the_project_the_refusal_is_the_commands_own"
# a person's slip in a hand-written line (T-282, T-283, T-284)
SLP_TESTS, SLP_CHECK = "test_config_slips.py", "src/sessiontracking/install/check.py"
SLP_ARC = 'test_a_handoff_on_an_arc_is_refused_by_a_file_that_would_set_its_number_and_is_no_entry'
SLP_NO_ARC = 'test_outside_an_arc_it_is_refused_as_no_entry_and_never_told_to_write_it_in_latest'
SLP_PASSES = 'test_a_file_that_does_not_set_the_number_stops_nothing'
SLP_CUT_OFF = 'test_a_write_cut_off_stays_a_skipped_number'
SLP_TICKS = 'test_a_checkoffs_line_that_is_no_bracketed_list_is_refused_and_shown_its_form'
SLP_SCHEMAS = 'test_either_schema_reads_no_tick_as_none_and_refuses_the_slip'
SLP_ROLE = 'test_a_slip_in_a_role_is_refused_at_load_naming_the_file_and_the_role'
SLP_NO_LOCATOR = 'test_a_role_with_no_locator_is_refused_by_each_command_that_reads_regions_and_by_no_other'
SLP_FOLDER = 'test_a_folder_no_arc_can_be_named_as_is_named_by_the_check_and_is_not_this_packages_bug'
SLP_CHECKLIST = 'test_a_step_that_names_a_checklist_role_is_refused_in_words'
SLP_VALUE = 'test_a_value_a_step_would_misread_is_refused_at_load_naming_the_file_and_the_step'
SLP_PRINTED = 'test_the_role_block_an_unknown_role_is_told_to_add_loads_as_printed'
SLP_BOM = 'test_a_byte_order_mark_in_the_newest_entry_is_named_since_an_editor_does_not_show_it'
SLP_DENIED = 'test_an_entry_the_disk_will_not_give_is_refused_in_words'
SLP_OLD_RUN = 'test_a_run_an_older_version_staged_with_the_slip_is_refused_at_promote_and_the_way_out_works'
SLP_COMMITTED = 'test_such_a_run_that_is_committed_already_says_so_and_asks_for_nothing_again'
SLP_OLD_RUN_V1 = 'test_on_the_v11_layout_such_a_run_is_refused_in_words_too'
SLP_V1_WHOLE = 'test_a_role_of_schema_1_that_is_not_whole_is_refused_where_regions_are_read'
SLP_OUTSIDE = 'test_a_slip_outside_the_steps_values_is_refused_too'
SLP_BLANK = 'test_a_key_left_blank_takes_its_default_as_it_did'
SLP_TITLE = 'test_a_blank_title_is_the_persons_slip_not_this_packages_bug'

MUTATIONS = [
    # ---- the harvest PORT (step 0.3): the guards only the port must keep -------------
    ("P1 boundary search gets --first-parent (H3, on the port)", HARVEST_PY,
     'run_git(repo_root, "log", "--format=%H%x1f%s",',
     'run_git(repo_root, "log", "--first-parent", "--format=%H%x1f%s",',
     _both("test_shape1_merge_landing_after_a_handoff")
     | _both("test_shape3_arc_moves_to_a_new_branch_after_the_old_one_merged")
     | _both("test_newer_foreign_handoff_merged_in_becomes_the_boundary")),
    ("P2 listing loses --first-parent", HARVEST_PY,
     'LIST_FLAGS = ("--first-parent", "--no-merges")', 'LIST_FLAGS = ("--no-merges",)',
     _both("test_shape2_arc_merges_master_then_commits")
     | _both("test_shape3_arc_moves_to_a_new_branch_after_the_old_one_merged")
     | _both("test_fallback_lists_first_parent_non_merges")),
    ("P3 boundary trusts the --grep pre-filter (body lines)", HARVEST_PY,
     "        if subject.startswith(HANDOFF_PREFIX):", "        if True:",
     _both("test_a_body_line_quoting_a_handoff_is_not_a_boundary")),
    ("P4 fallback lists 19", HARVEST_PY,
     '"-n", str(FALLBACK_COUNT)', '"-n", str(FALLBACK_COUNT - 1)',
     _both("test_no_handoff_falls_back_to_exactly_the_last_20")),
    # ---- the rotation PORT (step 0.7): R1–R7, re-aimed at rotation.py ----------------
    ("Q1 dry-run skips mkdir (R1)", ROTATE_PY,
     "    archive_dir.mkdir(parents=True, exist_ok=True)\n",
     "    dry_run or archive_dir.mkdir(parents=True, exist_ok=True)\n",
     _both("test_known_defect_dry_run_creates_the_archive_dir")),
    ("Q2 an unterminated final line is dropped (R2, inverted: the port keeps it, AB-D8)", ROTATE_PY,
     "    if parts[-1]:\n        lines.append(parts[-1])\n", "    pass\n",
     _both("test_unterminated_final_line_is_archived_not_lost")),
    ("Q3 edges stripped after truncation (R3)", ROTATE_PY,
     '    slug = re.sub(rb"-+", b"-", slug).strip(b"-")[:SLUG_MAX]  # strip after collapse = one each\n',
     '    slug = re.sub(rb"-+", b"-", slug)[:SLUG_MAX].strip(b"-")\n',
     _both("test_archive_filename[{impl}-hyphen-at-40]")),
    ("Q4 title taken after the first marker (R4)", ROTATE_PY,
     '    title = re.sub(rb"^.*Session [0-9]*: ", b"", heading, count=1)\n',
     '    title = re.sub(rb"^.*?Session [0-9]*: ", b"", heading, count=1)\n',
     _both("test_known_defect_title_after_last_session_marker_number_from_first")),
    ("Q5 Unicode-aware lowercase (R5)", ROTATE_PY,
     '    slug = re.sub(rb"[^a-z0-9]", b"-", title.lower())\n',
     '    slug = re.sub(rb"[^a-z0-9]", b"-", title.decode("utf-8").lower().encode("utf-8"))\n',
     _both("test_archive_filename[{impl}-ascii-only-lowercase]")),
    # R6 was `tr -d "\\r"`: EVERY CR, not a trailing one — the lone-CR golden's CR is mid-line.
    ("Q6 CR stripped from the heading (R6)", ROTATE_PY,
     '        heading = lines[start_line].rstrip(b"\\n")\n',
     '        heading = lines[start_line].rstrip(b"\\n").replace(b"\\r", b"")\n',
     _both("test_crlf_bytes_are_preserved_and_the_cr_leaks_into_stdout")
     | _both("test_a_lone_cr_is_not_a_line_break")),
    ("Q7 an existing archive is kept (R7)", ROTATE_PY,
     "            fileio.write_bytes(archive_dir / name, entry_bytes)\n",
     "            (archive_dir / name).exists() or fileio.write_bytes(archive_dir / name, entry_bytes)\n",
     _both("test_existing_archive_with_the_same_name_is_overwritten")),
    # ---- the wrappers (step 0.7; permanent) — judged by test_wrappers.py --------------
    ("W1 the rotate wrapper roots at the caller's directory", ROTATE,
     '_root="$(cd "$_here/../.." && pwd)"', '_root="$PWD"',
     {"test_the_rotate_wrapper_rotates_its_own_repository_from_any_directory",
      "test_the_rotate_wrapper_passes_its_arguments_through",
      "test_the_done_line_prints_the_integer_it_parsed"}
     # 4.2-3m (ruling 4): the caller's folder holds no register — st-rotate refuses it before it reads --keep
     | {f"test_an_invalid_keep_is_refused_before_anything_is_touched[{case}]"
        for case in ("negative", "empty", "missing", "not-a-number", "a-flag")}, "test_wrappers.py"),
    ("W2 the harvest wrapper roots at the caller's directory", HARVEST,
     '_root="$(cd "$_here/../.." && pwd)"', '_root="$PWD"',
     {"test_the_harvest_wrapper_harvests_its_own_repository_from_any_directory",
      "test_the_harvest_wrapper_ignores_arguments_as_the_bash_did"}, "test_wrappers.py"),
    # Dropped arguments: an invalid --keep is never seen, so the rotation runs (and the done-line
    # test stays green — default keep 1 prints the same line as `--keep 01`).
    ("W3 the rotate wrapper drops its arguments", ROTATE,
     '  exec st-rotate --repo-root "$_root" "$@"', '  exec st-rotate --repo-root "$_root"',
     {"test_the_rotate_wrapper_passes_its_arguments_through"}
     | {f"test_an_invalid_keep_is_refused_before_anything_is_touched[{case}]"
        for case in ("negative", "empty", "missing", "not-a-number", "a-flag")}, "test_wrappers.py"),
    ("W4 the harvest wrapper forwards its arguments", HARVEST,
     '  exec st-harvest --repo-root "$_root"', '  exec st-harvest --repo-root "$_root" "$@"',
     {"test_the_harvest_wrapper_ignores_arguments_as_the_bash_did"}, "test_wrappers.py"),
    ("W5 the rotate wrapper exits 0 with no engine", ROTATE, "exit 127", "exit 0",
     {"test_without_an_engine_the_wrapper_says_how_to_install_it[rotate]"}, "test_wrappers.py"),
    ("W6 the harvest wrapper exits 0 with no engine", HARVEST, "exit 127", "exit 0",
     {"test_without_an_engine_the_wrapper_says_how_to_install_it[harvest]"}, "test_wrappers.py"),
    # ---- the tracking-root resolver and its guards (step 0.4; permanent, not Phase-0-only) ----
    ("T1 guard removed from st-handoff", HANDOFF_CLI,
     "        check_v1_register_fits(roots, register)\n", "",
     {"test_st_handoff_refuses_a_non_default_root_before_doing_anything",
      "test_st_handoff_refuses_a_schema_1_register_found_at_a_non_default_root"}, "test_roots.py"),
    ("T2 guard removed from st-resume", RESUME_CLI,
     "    check_v1_register_fits(roots, register)\n", "",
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
      "test_st_handoff_refuses_a_schema_1_register_found_at_a_non_default_root",
      "test_st_handoff_reports_a_relative_value_without_a_traceback",
      "test_st_resume_refuses_a_non_default_root_and_prints_nothing"}, "test_roots.py"),
    ("T5 empty value treated as a path", ROOTS,
     "    if not value:\n        return None\n", "",
     {"test_an_empty_value_means_not_set_and_falls_through[]",
      "test_an_empty_value_means_not_set_and_falls_through[   ]",
      "test_an_empty_value_means_not_set_and_falls_through[\\t\\n]"}, "test_roots.py"),
    # re-anchored by T-190 (`is_default` asks `roots.same_folder`): the same drift — the raw spelling compared
    ("T6 is_default without resolve()", ROOTS,
     "return same_folder(self.tracking, self.project / DEFAULT_DIRNAME)",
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
    ("T11 guard removed from st-rotate", ROTATE_PY,
     '    check_default_root(roots, "st-rotate")\n', "    pass\n",   # 4.2-5: re-anchored (`_roots_to_rotate`)
     {"test_st_rotate_refuses_a_non_default_root"}, "test_wrappers.py"),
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
    # F9 re-anchored by row 4.7 (T-183): its test reaches git_log, which now runs through `run_git`, not `run_shell`
    ("F9 resume decodes command output in the platform encoding", STEPS,
     'capture_output=True, encoding="utf-8",\n                                  errors="replace", env=git_environment())',
     "capture_output=True, text=True,\n                                  env=git_environment())",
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
    # re-anchored by T-190 (the adapter places a path by identity, `roots.relative_parts`): the drift is the same —
    # the path compared with the root by its raw spelling, never resolved
    ("S2 the adapter roots paths without resolving them", GITIO,
     "            parts = relative_parts(path, root)\n",
     "            parts = path.relative_to(root).parts if path.is_relative_to(root) else None\n",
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
     '        self._run(self._pathspec_call(["checkout", "--no-overlay", "HEAD"], paths))\n',
     '        self._run(self._pathspec_call(["checkout"], paths))\n',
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
    # ---- arc.yaml (step 1.1; ARC-D8, ARC-D13, AB-D14) ---------------------------------------------
    # Every set below was MEASURED before it was written here. A14's set has no key test: with the
    # type check gone, validate_key's own non-str message still advises quoting, so the tests pin the
    # OUTCOME (the user is told to quote a retyped key), not the order the contract checks in.
    ("A1 key matched with match, not fullmatch", ARC,
     "if not KEY_PATTERN.fullmatch(key):", "if not KEY_PATTERN.match(key):",
     {f"test_a_malformed_key_is_refused[{case}]" for case in ("seven-chars", "hyphen", "trailing-newline")},
     "test_arc.py"),
    ("A2 unknown fields passed through", ARC, "    if unknown_fields:\n", "    if False:\n",
     {"test_a_worktree_field_is_refused", "test_every_unknown_field_is_named_in_sorted_order",
      "test_every_parse_refusal_names_its_source[unknown-field]"} | ARC_RETYPED_KEY_NAMES, "test_arc.py"),
    ("A3 a timestamp passes as a date", ARC, ARC_CREATED_CHECK,
     "if not isinstance(self.created, date):",
     {"test_created_as_a_timestamp_is_refused",
      "test_a_created_that_is_not_a_calendar_date_is_refused[timestamp]",
      "test_a_created_refusal_asks_for_yyyy_mm_dd_not_for_quotes[timestamp]"}, "test_arc.py"),
    ("A4 created never checked as a date", ARC, ARC_CREATED_CHECK,
     "if isinstance(self.created, datetime):",
     {"test_created_as_a_string_is_refused_by_the_meta",
      "test_a_created_that_is_not_a_calendar_date_is_refused[integer]",
      "test_a_required_field_cannot_be_none[created]"}, "test_arc.py"),  # the type loop skips created
    ("A5 safe_load's ValueError escapes (2026-13-01)", ARC,
     "except (yaml.YAMLError, ValueError) as exc:", "except yaml.YAMLError as exc:",
     {"test_a_created_that_is_not_a_calendar_date_is_refused[month-13]",
      "test_every_parse_refusal_names_its_source[value-error-in-safe-load]"}, "test_arc.py"),
    ("A6 refusals lose their source", ARC,
     '    except ArcError as exc:\n        raise ArcError(f"{source}: {exc}") from exc\n',
     "    except ArcError:\n        raise\n",
     {f"test_a_created_that_is_not_a_calendar_date_is_refused[{case}]" for case in (
         "timestamp", "month-13", "feb-30-quoted", "basic-format-quoted", "integer", "unpadded",
         "arabic-indic-digits", "word")}
     | {f"test_every_parse_refusal_names_its_source[{case}]" for case in (
         "malformed-yaml", "value-error-in-safe-load", "not-a-mapping", "unknown-field",
         "missing-field", "bad-key", "bad-status")}
     | ARC_RETYPED_KEY_NAMES | {"test_a_load_refusal_names_the_file"}
     | {f"test_a_null_branch_is_refused_not_written_back_unloadable[{case}]" for case in ("empty", "tilde", "null")},
     "test_arc.py"),
    ("A7 fromisoformat's ValueError escapes (2026-02-30)", ARC,
     '        except ValueError as exc:\n            raise ArcError(f"created {created!r}: not',
     '        except KeyError as exc:\n            raise ArcError(f"created {created!r}: not',
     {"test_a_created_that_is_not_a_calendar_date_is_refused[feb-30-quoted]"}, "test_arc.py"),
    # On Python 3.10 fromisoformat itself refuses '20261203', so only the message test sees A8; on
    # >= 3.11 (likely the work machine) it ACCEPTS that, and the date-refusal test would go red too.
    ("A8 no DATE_PATTERN before fromisoformat", ARC,
     "        if not DATE_PATTERN.fullmatch(created):\n", "        if False:\n",
     {"test_a_created_refusal_asks_for_yyyy_mm_dd_not_for_quotes[quoted-basic-format]"}, "test_arc.py"),
    ("A9 dump wraps long lines", ARC, ARC_DUMP_LINE, ARC_DUMP_LINE.replace(', width=float("inf")', ""),
     {"test_a_long_value_stays_on_one_line"}, "test_arc.py"),
    ("A10 dump sorts the fields", ARC, ARC_DUMP_LINE,
     ARC_DUMP_LINE.replace("sort_keys=False", "sort_keys=True"),
     {"test_a_full_meta_dumps_one_field_per_line_in_field_order", "test_absent_optional_fields_are_left_out",
      "test_a_key_yaml_would_retype_is_written_quoted", "test_write_goes_through_the_one_write_path",
      "test_write_then_load_round_trips"}, "test_arc.py"),
    ("A11 dump escapes non-ASCII", ARC, ARC_DUMP_LINE,
     ARC_DUMP_LINE.replace("allow_unicode=True", "allow_unicode=False"),
     {"test_a_full_meta_dumps_one_field_per_line_in_field_order", "test_non_ascii_is_written_as_is_not_escaped",
      "test_write_goes_through_the_one_write_path", "test_write_then_load_round_trips"}, "test_arc.py"),
    ("A12 commit id matched with match, not fullmatch", ARC,
     "not HEAD_PATTERN.fullmatch(self.last_handoff_head)", "not HEAD_PATTERN.match(self.last_handoff_head)",
     {f"test_anything_but_a_full_lowercase_commit_id_is_refused[{case}]"
      for case in ("41", "63", "65", "trailing-newline")}, "test_arc.py"),
    ("A13 a blank value passes as non-empty", ARC,
     "            if not value.strip():\n", "            if not value:\n",
     {f"test_a_blank_text_field_is_refused[{field}-blank]" for field in ARC_TEXT_FIELDS}, "test_arc.py"),
    ("A14 no type check (YAML's retyped values get through)", ARC,
     "            if not isinstance(value, str):\n", "            if False:\n",
     {f"test_a_text_field_that_is_not_a_string_is_refused_with_advice_to_quote[{field}]"
      for field in ("status", "branch", "title", "phase", "ticket", "last_handoff_head")}
     | {f"test_an_unquoted_value_yaml_retypes_is_refused_with_advice_to_quote[{field}-{value}]"
        for field in ARC_TEXT_FIELDS
        for value in ("123", "1.0", "0777", "0x1F", ".inf", "2026-12-03", "2026-12-03 10:00:00", "NO")}
     | {"test_the_type_refusal_names_the_type"},
     "test_arc.py"),
    # Found after the 1.1 gate, not by it: every round-trip test began from a valid ArcMeta. Only
    # `branch` reaches the guard — key, status and created are refused by their own later checks.
    ("A20 a null required field accepted (dumped as a file the next load refuses)", ARC,
     "                if field in REQUIRED:", "                if False:",
     {"test_a_required_field_cannot_be_none[branch]"}
     | {f"test_a_null_branch_is_refused_not_written_back_unloadable[{case}]" for case in ("empty", "tilde", "null")},
     "test_arc.py"),
    ("A15 load reads around fileio", ARC,
     "        text = fileio.read_text(path)\n", '        text = Path(path).read_text(encoding="utf-8")\n',
     {"test_load_reads_through_the_one_read_path"}, "test_arc.py"),
    ("A16 write goes around fileio", ARC,
     "    fileio.write_text(path, dump_arc(meta))\n",
     '    Path(path).write_text(dump_arc(meta), encoding="utf-8")\n',
     {"test_write_goes_through_the_one_write_path"}, "test_arc.py"),
    ("A17 unknown names not stringified (an `on:` key crashes the refusal)", ARC,
     "sorted(str(k) for k in data if k not in FIELDS)", "sorted(k for k in data if k not in FIELDS)",
     ARC_RETYPED_KEY_NAMES, "test_arc.py"),
    ("A18 missing fields passed through", ARC, "    if missing_fields:\n", "    if False:\n",
     {f"test_a_missing_required_field_is_named[{field}]" for field in ("key", "status", "branch", "created")}
     | {"test_every_missing_required_field_is_named",
        "test_every_parse_refusal_names_its_source[missing-field]"}, "test_arc.py"),
    ("A19 any status accepted", ARC, "        if self.status not in STATUSES:\n", "        if False:\n",
     {f"test_a_status_outside_open_and_closed_is_refused[{status}]" for status in ("Open", "OPEN", "merged", "done")}
     | {"test_every_parse_refusal_names_its_source[bad-status]"}, "test_arc.py"),
    # ---- register schema 2 (step 1.2; ARC-D6, ARC-D9) — every set measured before it was written ----
    ("V1 a non-integer version accepted (`version: true` is schema 1)", REGISTRY_IO,
     "    if type(version) is not int:", "    if False:",
     _ids("test_a_version_that_is_not_an_integer_is_refused", "bool", "float-2", "string", "float-1"),
     "test_register_schema.py"),
    # The fail-closed gate: without it, resume prints the project-root file and the handoff runs.
    ("V2 the fail-closed gate removed (a v2 register reaches v1 consumers)", REGISTRY_IO,
     "    if version not in schemas:", "    if False:",
     {"test_a_v2_register_is_refused_by_default", "test_the_v2_refusal_is_not_the_unknown_schema_refusal"},
     # st-handoff left this row at step 1.6: it opts into schema 2 (HANDOFF_SCHEMAS); st-resume's
     # summary at step 2.1 (SUMMARY_SCHEMAS) — its wrong-root hazard is row B10b's now.
     "test_register_schema.py"),
    ("V3 schema 2 never validated", REGISTRY_IO,
     '        validate_v2(data["roles"], source=str(path), layout=layout)\n', "        pass\n",
     V2_RULE_TESTS - _ids("test_a_role_that_is_not_a_mapping_is_refused", "null", "list", "string"),  # the loader's own (AB-D45)
     "test_register_schema.py"),
    ("V4 a drive path counts as relative", SCHEMA,
     '    if file.startswith("/") or windows.drive or windows.root:', '    if file.startswith("/"):',
     _ids(V2_LEAVES_ROOT, "windows-drive", "windows-drive-relative"), "test_register_schema.py"),
    ("V5 '.' and '..' segments allowed", SCHEMA,
     '        if segment in ("", ".", ".."):', '        if segment == "":',
     _ids(V2_LEAVES_ROOT, "dotdot-first", "dotdot-inside", "dot"), "test_register_schema.py"),
    ("V6 braces allowed inside a segment", SCHEMA,
     '        if segment != ARC_SEGMENT and ("{" in segment or "}" in segment):', "        if False:",
     _ids(V2_ARC_SEGMENT, "placeholder-plus-suffix") | _ids(V2_SHARED, "stray-brace", "other-placeholder"),
     "test_register_schema.py"),
    ("V7 two {arc} segments allowed", SCHEMA,
     '        if scope == "arc" and placeholders != 1:', '        if scope == "arc" and placeholders == 0:',
     _ids(V2_ARC_SEGMENT, "two-placeholders"), "test_register_schema.py"),
    ("V8 a shared role may hold {arc}", SCHEMA,
     '        if scope == "shared" and placeholders:', "        if False:",
     _ids(V2_SHARED, "arc-placeholder"), "test_register_schema.py"),
    ("V9 any arc name accepted", SCHEMA, "    _require_arc_name(arc)\n    roles = {}\n", "    roles = {}\n",
     _ids(V2_ARC_NAME, "empty", "leading-space", "trailing-space", "slash", "backslash", "dot", "dotdot",
          "placeholder", "colon", "newline", "nul", "none", "int"), "test_register_schema.py"),
    ("V10 instantiate takes a v1 register", SCHEMA,
     '    if register.version != 2:\n        raise RegistryError(\n            f"arcs need register schema 2;',
     '    if False:\n        raise RegistryError(\n            f"arcs need register schema 2;',
     {"test_instantiate_refuses_a_v1_register"}, "test_register_schema.py"),
    ("V11 instantiate edits its input", SCHEMA, "        role = dict(role)\n", "        pass\n",
     {"test_instantiate_does_not_touch_its_input"}, "test_register_schema.py"),
    ("V12 a missing scope passes", SCHEMA,
     "        if type(scope) is not str or scope not in SCOPES:",
     "        if scope is not None and (type(scope) is not str or scope not in SCOPES):",
     {"test_a_missing_scope_is_refused"} | _ids("test_a_bad_scope_is_refused", "null"),
     "test_register_schema.py"),
    # ---- arc: markers (step 1.3; ARC-D7, AB-D16) — K: the locator's prefix, M: the marker invariant ----
    ("K1 the locator ignores the role's scope (every block is ref:, as in v11)", LOCATOR,
     '    return ARC_PREFIX if role.get("scope") == "arc" else REF_PREFIX\n', "    return REF_PREFIX\n",
     {"test_an_arc_scoped_role_is_found_by_arc_markers", "test_an_arc_scoped_role_does_not_see_a_ref_block",
      "test_one_key_under_both_prefixes_is_two_blocks",
      "test_a_role_from_a_written_v2_register_is_located_by_its_scope"}
     | _ids(ARC_DUPLICATED, "open", "close") | _ids(ARC_NAMES_MARKER, "not-found", "duplicated"),
     "test_locator.py"),
    ("K2 any scoped role gets arc: markers (a shared file's ref: blocks go unfound)", LOCATOR,
     'role.get("scope") == "arc" else', 'role.get("scope") else',
     _ids("test_a_role_that_is_not_arc_scoped_keeps_ref_markers", "shared")
     | {"test_one_key_under_both_prefixes_is_two_blocks",
        "test_a_role_from_a_written_v2_register_is_located_by_its_scope"}, "test_locator.py"),
    # The seam with step 1.2: a role that reaches the locator without its scope is a ref: role.
    ("K7 instantiate hands on an arc role without its scope", SCHEMA,
     "        roles[name] = role\n",
     '        roles[name] = {k: v for k, v in role.items() if k != "scope"}\n',
     {"test_a_role_from_a_written_v2_register_is_located_by_its_scope"}, "test_locator.py"),
    ("K3 a duplicated block marker is not refused", LOCATOR,
     "    if text.count(open_marker) > 1 or text.count(close_marker) > 1:", "    if False:",
     {"test_ref_block_duplicate_open_marker_raises", "test_a_ref_refusal_reads_as_it_did_in_v11"}
     | _ids(ARC_DUPLICATED, "open", "close") | _ids(ARC_NAMES_MARKER, "duplicated"), "test_locator.py"),
    ("K4 a duplicated CLOSE marker is not refused", LOCATOR,
     "    if text.count(open_marker) > 1 or text.count(close_marker) > 1:",
     "    if text.count(open_marker) > 1:",
     _ids(ARC_DUPLICATED, "close"), "test_locator.py"),
    ("K5 the not-found refusal prints a ref: marker whatever it searched for", LOCATOR,
     'f"{prefix} block {open_marker} not found in {file_path} "',
     'f"ref block <!-- ref:{key} --> not found in {file_path} "',
     _ids(ARC_NAMES_MARKER, "not-found"), "test_locator.py"),
    ("K6 the duplicated refusal prints a ref: marker whatever it searched for", LOCATOR,
     'f"{prefix} block {open_marker} duplicated in {file_path}: "',
     'f"ref block <!-- ref:{key} --> duplicated in {file_path}: "',
     _ids(ARC_NAMES_MARKER, "duplicated"), "test_locator.py"),
    # M1 is v11's REGEX: an arc: marker a payload drops or duplicates passes silently (ARC-D7).
    ("M1 the marker invariant counts ref: markers only (v11's regex)", VERIFIER,
     '    r"<!-- /?(?:%s):[^>]+ -->" % "|".join(re.escape(prefix) for prefix in MARKER_PREFIXES))',
     '    r"<!-- /?ref:[^>]+ -->")',
     ARC_MARKER_REFUSALS, "test_verifier.py"),
    ("M2 the marker invariant removed", VERIFIER,
     "    if original_markers != modified_markers:", "    if False:",
     ARC_MARKER_REFUSALS | _ids(EVERY_PREFIX_COUNTED, "open-ref", "close-ref")
     | {"test_a_payload_that_duplicates_a_ref_marker_names_it"}, "test_verifier.py"),
    ("M3 a duplicated marker is refused without being named (set difference)", VERIFIER,
     "        gained = sorted((modified_markers - original_markers).elements())",
     "        gained = sorted(set(modified_markers) - set(original_markers))",
     _ids("test_a_payload_that_duplicates_an_arc_marker_is_rejected", "open", "close")
     | {"test_a_payload_that_duplicates_a_ref_marker_names_it"}, "test_verifier.py"),
    ("M4 every HTML comment counts as a block marker", VERIFIER,
     '    r"<!-- /?(?:%s):[^>]+ -->" % "|".join(re.escape(prefix) for prefix in MARKER_PREFIXES))',
     '    r"<!-- [^>]+ -->")',
     _ids("test_a_comment_that_is_not_a_block_marker_is_not_counted", "plain", "overlay-version",
          "longer-prefix", "prefix-inside-a-word", "no-colon"), "test_verifier.py"),
    # ---- fetch with hash (step 1.4; ARC-D12, ARC-D17) — B: the base, the root, the refusals ----
    ("B1 the base is of the STRIPPED interior (a trailing-newline change goes unseen)", LOCATOR,
     "hashlib.sha256(region.interior.encode(", "hashlib.sha256(region.interior.strip().encode(",
     FETCH_ARC_ROLE | {"test_a_region_is_printed_as_a_base_line_then_its_interior_byte_for_byte",
                       "test_the_base_is_the_sha256_of_the_interior_cut_to_16_hex",
                       "test_a_schema_2_file_is_joined_to_the_tracking_root_at_the_default_root"},
     "test_region_fetch.py"),
    # B2 is what step 1.2's gate exists to prevent: a schema-2 path read against the project root.
    ("B2 a schema-2 file: is joined to the PROJECT root", ROOTS,
     "    return roots.project if register.version == 1 else roots.tracking\n", "    return roots.project\n",
     FETCH_V2_OK | {"test_an_arc_whose_file_is_missing_names_the_file"}, "test_region_fetch.py"),
    ("B3 a schema-1 file: is joined to the TRACKING root", ROOTS,
     "    return roots.project if register.version == 1 else roots.tracking\n", "    return roots.tracking\n",
     FETCH_V1_OK | {"test_an_absent_block_is_an_error_here", "test_a_missing_file_is_refused_and_named"},
     "test_region_fetch.py"),
    ("B4 an arc role without --arc is not caught before its path is joined", REGION,
     '    if arc is None and role.get("scope") == "arc":\n', "    if False:\n",
     {"test_an_arc_role_without_an_arc_says_to_pass_one"}, "test_region_fetch.py"),
    ("B5 any locator type may be fetched", REGION, "    if kind not in FETCHABLE:\n", "    if False:\n",
     _ids("test_a_role_with_no_region_to_replace_is_refused_by_its_locator_type",
          "log-entry-structural", "tasks-checkoff-checklist"), "test_region_fetch.py"),
    ("B6 the fetch runs schema 1 only", REGION, "FETCH_SCHEMAS = (1, 2)\n", "FETCH_SCHEMAS = (1,)\n",
     FETCH_V2_OK | FETCH_ARC_NAMES | {"test_an_arc_role_without_an_arc_says_to_pass_one",
                                      "test_an_arc_whose_file_is_missing_names_the_file"},
     "test_region_fetch.py"),
    # B7 re-pointed at step 3.2: the test it ran (a moved schema-1 folder) now has a store finding, so `cli._fetch`
    # refuses "schema 1" itself and `region.fetch_region` is never reached — in test_region_fetch.py the row was
    # caught by nothing. Its pin is now the in-repo control with NO finding (same drift, same guard).
    ("B7 the fetch skips the root guard", REGION, "    check_v1_register_fits(roots, register)\n", "",
     _ids("test_a_schema_1_register_at_an_in_repo_root_that_is_not_the_default_keeps_its_own_refusal", "region"),
     "test_resume_store_check.py"),
    ("B8 the root guard refuses schema 2 as well (v11's guard)", ROOTS,
     "    if register.version == 1:\n        _refuse_unless_default", "    if True:\n        _refuse_unless_default",
     _ids("test_v1_guard_lets_a_schema_2_register_live_at_any_root", ".tracking", "../elsewhere")
     | {"test_v1_guard_needs_the_register_itself_not_a_copy_of_its_roles"},  # .version is never read
     "test_roots.py"),
    ("B9 the root guard refuses schema 2 as well — seen from the fetch", ROOTS,
     "    if register.version == 1:\n        _refuse_unless_default", "    if True:\n        _refuse_unless_default",
     FETCH_NO_STORE, "test_region_fetch.py"),  # step 3.2: they now say "schema 1" where the store's words are due
    # B10 (`--arc` accepted without `--region`) retired at step 2.1: the summary takes an arc. What it
    # guarded is these two rows now — predicted before their first run.
    ("B10a an arc named under schema 1 renders the whole project's summary", RESUME_CLI,
     "        if arc is not None:\n            instantiate(register, arc)  # refuses: arcs need register schema 2\n", "",
     {"test_an_arc_named_for_the_summary_of_a_schema_1_register_is_refused"}, "test_region_fetch.py"),
    ("B10b the summary joins a schema-2 file to the project root", RESUME_CLI,
     "    root = register_root(roots, register)\n", "    root = roots.project\n",
     {"test_st_resume_runs_a_v2_register_since_step_2_1_and_reads_the_tracking_root"}, "test_register_schema.py"),
    ("B11 a missing file reaches the read", REGION, "    if not target.exists():\n", "    if False:\n",
     {"test_a_missing_file_is_refused_and_named", "test_an_arc_whose_file_is_missing_names_the_file"},
     "test_region_fetch.py"),
    # B12 re-anchored at step 3.2 (`_fetch` asks the store between the two lines); the two FETCH_NO_STORE tests
    # stay red under it — the resume.yaml load fails before the store is asked.
    ("B12 the fetch honours resume.yaml (and so its `registry:`)", RESUME_CLI,
     "    registry_path = Path(args.registry) if args.registry else roots.registry\n",
     "    registry_path = _resolve_registry(args, roots, load_resume_config(roots.resume_config))\n",
     FETCH_V1_OK | FETCH_V2_OK - {"test_rendering_runs_a_schema_2_register_since_step_2_1"} | FETCH_NO_STORE
     | {"test_an_arc_role_without_an_arc_says_to_pass_one", "test_an_arc_whose_file_is_missing_names_the_file",
        "test_a_schema_1_register_at_a_non_default_root_is_refused", "test_naming_an_arc_under_a_schema_1_register_is_refused",
        "test_an_unknown_role_is_refused_and_the_roles_are_listed", "test_an_absent_block_is_an_error_here",
        # not test_a_missing_register_is_refused since step 4.2: that project is NOT TRACKED, refused before any load
        "test_a_missing_file_is_refused_and_named"}
     | FETCH_ARC_NAMES
     | _ids("test_a_role_with_no_region_to_replace_is_refused_by_its_locator_type",
            "log-entry-structural", "tasks-checkoff-checklist"), "test_region_fetch.py"),
    # ---- the handoff's concurrency guards (step 1.5; ARC-D12, ARC-D14, AB-D18) ----
    # G1 is v11: a second session's replace erases the first's — single-writer assumption #1.
    ("G1 a stale base is never refused", ORCHESTRATOR, "    if now != base:\n", "    if False:\n",
     {STALE_REFUSED, STALE_RETRY, STALE_AT_PROMOTE, STALE_IN_MEMORY}, "test_handoff_guards.py"),
    ("G2 a stale base is blamed on the tool", ORCHESTRATOR,
     'def __init__(self, message, *, kind="payload"):', 'def __init__(self, message, *, kind="internal"):',
     {STALE_REFUSED, STALE_AT_PROMOTE, STALE_IN_MEMORY}, "test_handoff_guards.py"),
    # Since step 1.6 `validate` reads the register's schema before anything else, so the
    # needs-the-register-itself test no longer depends on this line.
    ("G3 schema 2 demands no base", PAYLOAD, "    if register.version == 2:\n", "    if False:\n",
     {"test_schema_2_demands_a_base_for_every_block_that_replaces"}, "test_handoff_guards.py"),
    ("G4 any string is accepted as a base", PAYLOAD,
     "        elif not _BASE.fullmatch(base):\n", "        elif False:\n",
     BASE_FORMAT, "test_handoff_guards.py"),
    ("G5 a base is accepted on a block that does not replace", PAYLOAD,
     '        if mode != "replace":\n', "        if False:\n",
     BASE_ON_NON_REPLACE, "test_handoff_guards.py"),
    ("G6 a malformed role header is read as content (v11)", PAYLOAD,
     "    if _ROLE_HEADER_START.match(line):\n", "    if False:\n",
     _ids("test_a_role_header_with_anything_else_after_the_name_is_refused", "no-space", "no-value",
          "empty-value", "capitalised", "bare-hash", "trailing-word", "equals"), "test_handoff_guards.py"),
    # Anchored on schema 1's constructor since step 1.6 (schema 2's is Y11); the schema-2
    # satisfied-by-a-base test left this row with it.
    ("G7 the parsed bases never reach the payload (schema 1)", PAYLOAD,
     "        bases=bases,\n    )\n", "    )\n",
     {"test_a_role_header_may_carry_a_base", STALE_REFUSED, STALE_RETRY, STALE_AT_PROMOTE, STALE_IN_MEMORY}
     | BASE_FORMAT | BASE_ON_NON_REPLACE,
     "test_handoff_guards.py"),
    ("G8 the current branch is read with rev-parse --abbrev-ref (detached answers 'HEAD')", GITIO,
     '["git", "symbolic-ref", "--quiet", "--short", "HEAD"]', '["git", "rev-parse", "--abbrev-ref", "HEAD"]',
     {"test_a_detached_head_has_no_current_branch", "test_each_worktree_reports_its_own_branch_or_none",
      "test_a_branch_with_no_commit_yet_is_still_a_branch", REAL_GIT_GUARDS}, "test_handoff_guards.py"),
    ("G9 an arc may hand off from any branch", GUARDS, "    if branch != meta.branch:\n", "    if False:\n",
     _ids("test_off_the_arcs_bound_branch_the_handoff_is_refused", "another", "longer", "other-case", "shorter")
     | {REAL_GIT_GUARDS}, "test_handoff_guards.py"),
    ("G10 an arc's detached HEAD gets the wrong-branch message", GUARDS,
     '    if branch is None:\n        raise BranchError(f"{_NO_BRANCH} (or let Codex',
     '    if False:\n        raise BranchError(f"{_NO_BRANCH} (or let Codex',
     {"test_an_arc_handoff_on_a_detached_head_is_refused_with_the_create_then_bind_message", REAL_GIT_GUARDS},
     "test_handoff_guards.py"),
    ("G11 a no-arc handoff may commit on a detached HEAD", GUARDS,
     '    if branch is None:\n        raise BranchError(f"{_NO_BRANCH}, then hand off',
     '    if False:\n        raise BranchError(f"{_NO_BRANCH}, then hand off',
     {"test_a_no_arc_handoff_on_a_detached_head_is_refused_without_mentioning_bind", REAL_GIT_GUARDS},
     "test_handoff_guards.py"),
    ("G12 a second stage reuses the first's run directory (v11)", RUNLOG,
     "        run_dir.mkdir()\n", "        run_dir.mkdir(exist_ok=True)\n",
     {"test_one_name_handed_out_twice_still_refuses_the_second_stage"}, "test_handoff_guards.py"),
    # ---- a run's name is its own (step 1.6, slice A; AB-D19 (7)) ----
    # N1/N2 are step 1.5's name: unique only to the second.
    ("N1 a run's name has no random suffix (1.5's name)", RUNLOG, RUN_NAME_LINE, RUN_NAME_WITHOUT_SUFFIX,
     {"test_create_run_dir_path_shape", "test_the_default_suffix_is_six_hex_digits",
      "test_two_runs_in_the_same_second_get_directories_of_their_own",
      "test_a_run_with_no_session_number_is_named_without_one"}, "test_runlog.py"),
    ("N2 a run's name has no random suffix — seen from two sessions", RUNLOG,
     RUN_NAME_LINE, RUN_NAME_WITHOUT_SUFFIX,
     {"test_two_sessions_staging_in_the_same_second_each_get_a_run_of_their_own",
      "test_two_failed_stages_in_one_second_leave_two_run_directories"}, "test_handoff_guards.py"),
    # N3 is v11's rename: shutil.move, which moves INTO an existing directory.
    ("N3 a run is moved into a directory that already exists (v11's shutil.move)", RUNLOG,
     "    if new_path.exists():\n        raise RunCollisionError(\n"
     '            f"{new_path.name} already exists — {run_dir.name} was left where it is")\n'
     "    run_dir.rename(new_path)\n",
     "    import shutil\n    shutil.move(str(run_dir), str(new_path))\n",
     RUN_NEVER_NESTED, "test_runlog.py"),
    # ---- the payload under register schema 2 (step 1.6, slice C; AB-D19 (3)) ----
    # Y1 is schema 1's rule: a frontmatter key nothing reads is skipped.
    ("Y1 schema 2 skips a frontmatter key it does not consume (schema 1's rule)", PAYLOAD,
     "        if key not in _V2_FRONTMATTER:\n", "        if False:\n",
     _ids("test_a_frontmatter_line_schema_2_does_not_consume_is_refused", "typo"), "test_payload_v2.py"),
    ("Y2 the summary is not required", PAYLOAD, "    if not entry.summary:\n", "    if False:\n",
     _ids("test_a_required_slot_that_is_missing_is_named", "no-summary", "blank-summary"), "test_payload_v2.py"),
    ("Y3 an arc's entry may carry a next", PAYLOAD,
     "    if arc is not None and entry.next:\n", "    if False:\n",
     {"test_an_arcs_entry_may_not_carry_a_next"}, "test_payload_v2.py"),
    ("Y4 a no-arc entry needs no next", PAYLOAD,
     "    if arc is None and not entry.next:\n", "    if False:\n",
     {"test_a_no_arc_entry_must_carry_its_next"}, "test_payload_v2.py"),
    ("Y5 an arc-scoped role is accepted with no arc", PAYLOAD,
     'for role in payload.blocks if register.get(role, {}).get("scope") == "arc")',
     "for role in payload.blocks if False)",
     {"test_an_arc_scoped_role_needs_an_arc"}, "test_payload_v2.py"),
    ("Y6 a phase is accepted outside an arc", PAYLOAD,
     "    if payload.phase is not None and arc is None:\n", "    if False:\n",
     {"test_a_phase_updates_an_arc_and_is_refused_outside_one"}, "test_payload_v2.py"),
    ("Y8 a payload is validated whatever schema it was parsed for", PAYLOAD,
     "    if payload.schema != register.version:\n", "    if False:\n",
     {"test_validation_follows_the_registers_schema_not_the_payloads"}, "test_payload_v2.py"),
    ("Y9 a base on the entry is ignored", PAYLOAD,
     '    if "log-entry" in payload.bases:\n', "    if False:\n",
     {"test_a_base_on_the_entry_is_refused"}, "test_payload_v2.py"),
    ("Y10 a schema-2 handoff may carry no entry", PAYLOAD,
     "    if entry is None:\n        return [", "    if False:\n        return [",
     {"test_every_schema_2_handoff_writes_an_entry"}, "test_payload_v2.py"),
    ("Y11 the parsed bases never reach the payload (schema 2)", PAYLOAD,
     "        bases=bases,\n        schema=2,\n", "        schema=2,\n",
     {"test_a_schema_2_payload_is_parsed_into_its_title_phase_slots_and_blocks",
      "test_an_arc_scoped_role_needs_an_arc", "test_a_shared_role_is_fine_with_or_without_an_arc",
      "test_a_base_on_the_entry_is_refused",
      # Missed by the first prediction: its payload carries a based block to be otherwise valid.
      "test_every_schema_2_handoff_writes_an_entry"}, "test_payload_v2.py"),
    # ---- the register's layout block (step 1.6; ARC-D3, AB-D20 (5)) ----
    # L1 is step 1.2's rule: an arc role's file may sit anywhere under the root.
    ("L1 an arc role may sit anywhere (step 1.2's rule)", SCHEMA,
     "    if segments[:2] != [layout.arcs, ARC_SEGMENT] or len(segments) < 3:\n", "    if False:\n",
     _ids("test_an_arc_role_must_sit_under_the_layouts_arc_folder", "no-parent", "another-parent", "deeper",
          "another-case", "the-folder-itself") | {"test_the_rule_follows_the_block_not_the_default"},
     "test_register_layout.py"),
    ("L2 an arc role may point at the arc's entries or its arc.yaml", SCHEMA,
     "    if inside[0] == sessions or inside == [ARC_FILE]:\n", "    if False:\n",
     _ids(ROLE_FENCED, "arc-entries", "arc-entries-case", "arc-metadata", "arc-metadata-case")
     | {"test_the_fence_follows_the_block", "test_the_fence_ignores_case_in_the_blocks_own_names_too"},
     "test_register_layout.py"),
    ("L3 a shared role may sit in the arcs folder or the sessions folder", SCHEMA,
     "        if segments[0].casefold() in (arcs, sessions):\n", "        if False:\n",
     _ids(ROLE_FENCED, "latest", "no-arc-entries", "no-arc-entries-deeper", "the-arcs-folder",
          "one-arcs-folder-as-shared")
     | {"test_the_fence_follows_the_block", "test_the_fence_ignores_case_in_the_blocks_own_names_too"},
     "test_register_layout.py"),
    ("L4 the fence tells a role's folders apart by case (Linux's rule)", SCHEMA,
     "    inside = [segment.casefold() for segment in segments[2:]]\n", "    inside = segments[2:]\n",
     _ids(ROLE_FENCED, "arc-entries-case", "arc-metadata-case"), "test_register_layout.py"),
    ("L5 the fence tells the block's own names apart by case", SCHEMA,
     "    arcs, sessions = layout.arcs.casefold(), layout.sessions.casefold()\n",
     "    arcs, sessions = layout.arcs, layout.sessions\n",
     {"test_the_fence_ignores_case_in_the_blocks_own_names_too"}, "test_register_layout.py"),
    ("L6 the two folders may differ by case alone", SCHEMA,
     "    if layout.arcs.casefold() == layout.sessions.casefold():\n", "    if layout.arcs == layout.sessions:\n",
     _ids("test_the_two_folders_must_differ_even_where_case_does_not_count", "same-but-for-case"),
     "test_register_layout.py"),
    ("L7 the two folders may be one", SCHEMA,
     "    if layout.arcs.casefold() == layout.sessions.casefold():\n", "    if False:\n",
     _ids("test_the_two_folders_must_differ_even_where_case_does_not_count", "same", "same-but-for-case",
          "arcs-takes-the-default", "sessions-takes-the-default"), "test_register_layout.py"),
    ("L8 an unknown layout key is not refused", SCHEMA,
     '    if unknown:\n        raise RegistryError(f"{where}: unknown key(s)',
     '    if False:\n        raise RegistryError(f"{where}: unknown key(s)',
     _ids("test_an_unknown_layout_key_is_refused", "singular", "typo", "retyped-key"), "test_register_layout.py"),
    ("L9 a layout value is whatever YAML made of it", SCHEMA,
     "        if not _is_one_folder_name(value):\n", "        if False:\n",
     LAYOUT_VALUES, "test_register_layout.py"),
    ("L10 one arc's register sheds the layout", SCHEMA,
     "version=register.version, layout=register.layout, task_key=register.task_key,\n",
     "version=register.version, task_key=register.task_key,\n",
     {"test_one_arcs_register_keeps_the_layout"}, "test_register_layout.py"),
    # L11 is the silence the rule exists for: a declared role nothing consumes.
    ("L11 a role schema 2 no longer consumes is ignored", SCHEMA,
     "        if name in RETIRED_ROLES:\n", "        if False:\n",
     _ids("test_a_role_schema_2_no_longer_consumes_is_refused_not_ignored",
          "log-entry", "header-current-session", "header-current-layer"), "test_register_layout.py"),
    ("L12 the loader drops the block it parsed", REGISTRY_IO,
     'version=version, layout=layout, task_key=task_key, loaded_from=path)\n',
     'version=version, task_key=task_key, loaded_from=path)\n',
     {"test_the_block_renames_both_folders", "test_a_key_left_out_keeps_its_default",
      "test_one_arcs_register_keeps_the_layout", "test_the_code_derives_its_paths_from_the_block",
      "test_a_role_and_the_code_agree_on_where_an_arc_is"}, "test_register_layout.py"),
    ("L13 the code derives arc paths under schema 1", SCHEMA,
     '    if register.version != 2:\n        raise RegistryError(\n            f"arcs and session entries need',
     '    if False:\n        raise RegistryError(\n            f"arcs and session entries need',
     {"test_schema_1_has_no_arcs_and_no_entry_folders"}, "test_register_layout.py"),
    ("L14 a path is derived from any arc name", SCHEMA,
     '    _require_arc_name(arc)\n    return f"{layout.arcs}/{arc}"\n', '    return f"{layout.arcs}/{arc}"\n',
     _ids("test_a_path_is_never_derived_from_a_name_that_is_not_one_folder",
          "parent", "two-segments", "empty", "here", "placeholder", "leading-space"), "test_register_layout.py"),
    # ---- tasks in a schema-2 register (step 1.7, slice A; AB-D21 (2), (3)) — predicted before the first run ----
    ("J1 the task key is never validated", SCHEMA,
     "    if type(raw) is str and TASK_KEY_PATTERN.fullmatch(raw):\n", "    if True:\n",
     _ids(TASK_KEY_REFUSED, *TASK_KEY_NOT_TEXT, *TASK_KEY_BAD_TEXT) | TASK_KEY_NULL
     | {"test_the_key_refusal_names_the_file"}, "test_register_tasks.py"),
    ("J2 a task key is any text", SCHEMA,
     "    if type(raw) is str and TASK_KEY_PATTERN.fullmatch(raw):\n", "    if type(raw) is str:\n",
     _ids(TASK_KEY_REFUSED, *TASK_KEY_BAD_TEXT) | {"test_the_key_refusal_names_the_file"}, "test_register_tasks.py"),
    ("J3 a task key is matched as a prefix (match, not fullmatch)", SCHEMA,
     "TASK_KEY_PATTERN.fullmatch(raw):", "TASK_KEY_PATTERN.match(raw):",
     _ids(TASK_KEY_REFUSED, "mixed-case", "hyphen", "an-id-not-a-key", "seven", "trailing-space", "newline"),
     "test_register_tasks.py"),
    ("J4 a task key may be seven characters", SCHEMA,
     'TASK_KEY_PATTERN = re.compile(r"[A-Z][A-Z0-9]{0,5}")', 'TASK_KEY_PATTERN = re.compile(r"[A-Z][A-Z0-9]{0,6}")',
     _ids(TASK_KEY_REFUSED, "seven"), "test_register_tasks.py"),
    # J5 is the silence AB-D21 (2) would otherwise allow: `task_key:` left empty mints under T. `or`
    # also swallows every falsy value — `NO` loads as False (missed by the first prediction).
    ("J5 a task key stated with no value takes the default", REGISTRY_IO,
     'data.get("task_key", DEFAULT_TASK_KEY)', 'data.get("task_key") or DEFAULT_TASK_KEY',
     TASK_KEY_NULL | _ids(TASK_KEY_REFUSED, "empty", "no-is-bool"), "test_register_tasks.py"),
    ("J6 the loader drops the key it parsed", REGISTRY_IO,
     'version=version, layout=layout, task_key=task_key, loaded_from=path)\n',
     'version=version, layout=layout, loaded_from=path)\n',
     _ids(TASK_KEY_STATED, "one-letter", "letters", "a-digit", "six", "quoted")
     | {"test_one_arcs_register_keeps_the_key"}, "test_register_tasks.py"),
    ("J7 one arc's register sheds the key", SCHEMA,
     "version=register.version, layout=register.layout, task_key=register.task_key,\n",
     "version=register.version, layout=register.layout,\n",
     {"test_one_arcs_register_keeps_the_key"}, "test_register_tasks.py"),
    ("J8 a schema-1 register has a task key", SCHEMA,
     "        self.task_key = (DEFAULT_TASK_KEY if task_key is None else task_key) if version == 2 else None\n",
     "        self.task_key = DEFAULT_TASK_KEY if task_key is None else task_key\n",
     {"test_schema_1_does_not_read_the_key",
      "test_a_register_built_in_code_has_the_default_key_under_schema_2_and_none_under_1"}, "test_register_tasks.py"),
    ("J9 a checkoff role's locator is not checked", SCHEMA,
     '    if role.get("write_mode") == CHECKOFF and not (isinstance(locator, dict) and locator.get("type") == CHECKLIST):\n',
     "    if False:\n",
     _ids(TASK_LOCATOR, "ref-block", "none", "a-word", "no-type", "capitalised", "list"), "test_register_tasks.py"),
    ("J10 a checkoff role's locator need only be a mapping", SCHEMA,
     '    if role.get("write_mode") == CHECKOFF and not (isinstance(locator, dict) and locator.get("type") == CHECKLIST):\n',
     '    if role.get("write_mode") == CHECKOFF and not isinstance(locator, dict):\n',
     _ids(TASK_LOCATOR, "ref-block", "no-type", "capitalised"), "test_register_tasks.py"),
    ("J11 a scope may have any number of checkoff roles", SCHEMA,
     "        if len(names) > 1:\n", "        if False:\n",
     _ids("test_a_second_checkoff_role_in_a_scope_is_refused", "shared", "arc")
     | {"test_two_checkoff_roles_on_one_file_are_still_two"}, "test_register_tasks.py"),
    # J12 is what AB-D21 (3) rules out: a task file found by a role NAME (schema 1's collector).
    ("J12 the task file is found by a role's name", SCHEMA,
     'register.items() if role.get("write_mode") == CHECKOFF]', 'register.items() if name == "tasks-checkoff"]',
     {"test_the_one_per_scope_rule_is_per_scope", "test_a_role_named_like_a_task_role_is_not_one",
      "test_one_arcs_register_has_the_shared_task_file_and_its_own",
      "test_a_register_as_loaded_has_only_the_shared_task_file", "test_a_task_file_carries_what_the_locator_takes",
      "test_a_task_file_is_a_copy", "test_the_shared_task_file_comes_first_whatever_the_registers_order",
      "test_every_task_file_is_the_shared_one_then_each_arcs_in_the_order_given",
      "test_every_task_file_with_no_arcs_is_the_shared_one", "test_every_task_file_follows_the_layout",
      "test_every_task_file_without_an_arc_task_role_is_the_shared_one",
      "test_every_task_file_refuses_one_arcs_register",
      "test_one_arcs_register_with_no_arc_task_role_is_not_refused"}
     | _ids(TASK_APPEND, "as-loaded", "one-arcs"), "test_register_tasks.py"),
    ("J13 a register as loaded yields its arc task file, {arc} and all", SCHEMA,
     "_task_roles(register) if not _names_every_arc(role))", "_task_roles(register))",
     {"test_a_register_as_loaded_has_only_the_shared_task_file"}, "test_register_tasks.py"),
    ("J14 every_task_file takes one arc's register", SCHEMA,
     "        _require_every_arc(name, role)\n", "",
     {"test_every_task_file_refuses_one_arcs_register"}, "test_register_tasks.py"),
    ("J15 every_task_file takes any arc name", SCHEMA,
     "    for arc in arcs:\n        _require_arc_name(arc)\n", "",
     TASK_ARC_NAME, "test_register_tasks.py"),
    ("J16 the shared task file is not put first", SCHEMA,
     '    return sorted(roles, key=lambda item: SCOPES.index(item[1]["scope"]))\n', "    return roles\n",
     {"test_the_shared_task_file_comes_first_whatever_the_registers_order"}, "test_register_tasks.py"),
    ("J17 a task file hands out the register's own mapping", SCHEMA,
     "    return tuple(TaskFile(name, dict(role)) for", "    return tuple(TaskFile(name, role) for",
     {"test_a_task_file_is_a_copy"}, "test_register_tasks.py"),
    ("J18 every_task_file hands out the register's own shared mapping", SCHEMA,
     "            tasks.append(TaskFile(name, dict(role)))\n", "            tasks.append(TaskFile(name, role))\n",
     {"test_a_task_file_is_a_copy"}, "test_register_tasks.py"),
    ("J19 a task append is any append role", SCHEMA,
     '    return spec.get("write_mode") == APPEND and spec["file"] in checkoff_files\n',
     '    return spec.get("write_mode") == APPEND\n',
     {"test_an_append_role_on_another_file_does_not", "test_with_no_task_file_nothing_files_tasks",
      "test_a_role_named_like_a_task_role_is_not_one"}, "test_register_tasks.py"),
    ("J20 a task append is any role on a task file", SCHEMA,
     '    return spec.get("write_mode") == APPEND and spec["file"] in checkoff_files\n',
     '    return spec["file"] in checkoff_files\n',
     {"test_a_role_on_a_task_file_that_does_not_append_does_not"}, "test_register_tasks.py"),
    ("J21 task files by write_mode under schema 1", SCHEMA,
     '    if register.version != 2:\n        raise RegistryError(\n            f"task files by write_mode',
     '    if False:\n        raise RegistryError(\n            f"task files by write_mode',
     TASK_SCHEMA_1, "test_register_tasks.py"),
    # ---- the schema-2 handoff (step 1.6, slice D): tests/test_handoff_v2.py ----
    ("D1 an arc hands off from any branch (the bound-branch guard is not called)", SCHEMA2,
     "    check_bound_branch(meta, branch, arc=arc)\n", "", {OFF_BRANCH, MOVED_BRANCH}, "test_handoff_v2.py"),
    ("D2 a detached HEAD is noticed only after the arc's file was read", SCHEMA2,
     "    check_arc_on_a_branch(branch, arc=arc)  # before arc.yaml is read\n", "",
     _ids(DETACHED, "an-arc-whose-folder-is-missing"), "test_handoff_v2.py"),
    ("D3 a no-arc handoff commits on a detached HEAD", SCHEMA2,
     "        check_on_a_branch(branch)\n", "", _ids(DETACHED, "no-arc"), "test_handoff_v2.py"),
    ("D4 a forgotten --arc mints an sN on the arc's branch", SCHEMA2,
     "        _refuse_a_forgotten_arc(base, register, branch)\n", "",
     {FORGOTTEN_ARC, UNREADABLE_ARC}, "test_handoff_v2.py"),
    ("D5 a closed arc still claims its branch", SCHEMA2,
     '        if meta.status == "open" and meta.branch == branch:\n', "        if meta.branch == branch:\n",
     {"test_a_closed_arc_does_not_claim_its_branch"}, "test_handoff_v2.py"),
    ("D6 a closed arc takes a handoff", SCHEMA2, '    if meta.status != "open":\n', "    if False:\n",
     {"test_a_handoff_to_a_closed_arc_is_refused"}, "test_handoff_v2.py"),
    ("D7 an arc file that cannot be read is skipped", SCHEMA2,
     "        except ArcError as exc:\n            raise ArcRefusal(\n                f\"{exc} — it cannot be read",
     "        except ArcError as exc:\n            continue\n            raise ArcRefusal(\n                f\"{exc} — it cannot be read",
     {UNREADABLE_ARC}, "test_handoff_v2.py"),
    # D8 is exclusivity on the file NAME alone: 144-bar.md beside 144-foo.md.
    ("D8 LATEST is trusted over the entries already in the folder", SCHEMA2,
     "    if taken >= number:\n", "    if False:\n",
     {"test_a_latest_behind_an_entry_already_there_is_refused_whatever_the_new_title",
      "test_the_same_refusal_at_promote_when_the_entry_arrived_after_the_stage"}, "test_handoff_v2.py"),
    ("D9 an entry may hold a block marker", SCHEMA2, "    if markers:\n", "    if False:\n",
     _ids("test_a_block_marker_in_the_entry_is_refused_at_stage", "title", "summary"), "test_handoff_v2.py"),
    ("D11 the payload's phase never reaches arc.yaml", SCHEMA2,
     "phase=payload.phase or target.meta.phase))", "phase=target.meta.phase))",
     {ARC_WRITES, ARC_SECOND}, "test_handoff_v2.py"),
    ("D12 a handoff with no phase erases the arc's", SCHEMA2,
     "phase=payload.phase or target.meta.phase))", "phase=payload.phase))",
     {ARC_SECOND}, "test_handoff_v2.py"),
    # D13: an untracked path in the pathspec makes git abort the WHOLE restore.
    ("D13 a rollback before `add` names paths git has never seen", SCHEMA2,
     "_roll_back(git, commit_paths if staged else known, created)", "_roll_back(git, commit_paths, created)",
     ROLLBACK_BEFORE_ADD, "test_handoff_v2.py"),
    ("D14 a rollback leaves the files the transaction created", SCHEMA2,
     "        for path in created:\n            path.unlink(missing_ok=True)\n", "",
     ROLLBACK_BEFORE_ADD, "test_handoff_v2.py"),
    ("D15 a rollback restores nothing from HEAD", SCHEMA2,
     "        if known_to_git:\n            git.restore_head(known_to_git)\n", "",
     ROLLBACK_BEFORE_ADD | ROLLBACK_AT_COMMIT, "test_handoff_v2.py"),
    ("D16 the sessions folder is outside the precondition", SCHEMA2,
     "    guarded = [*_absolute(target.base, sorted(files)), target.sessions]\n",
     "    guarded = [*_absolute(target.base, sorted(files))]\n",
     {"test_a_stray_file_in_the_sessions_folder_is_refused_not_counted"}, "test_handoff_v2.py"),
    ("D17 the arc's arc.yaml is outside the precondition", SCHEMA2,
     "    return guarded + ([target.arc_file] if target.arc_file else [])\n", "    return guarded\n",
     {"test_an_arc_on_a_branch_with_no_commit_yet_is_refused_by_the_precondition"}, "test_handoff_v2.py"),
    ("D18 a promote does not look for its own commit first", HANDOFF_CLI,
     '    if entry is not None:\n        print(json.dumps(_result_v2(handle, "committed", promote_run_dir(run_dir)',
     '    if False:\n        print(json.dumps(_result_v2(handle, "committed", promote_run_dir(run_dir)',
     {REPEATED}, "test_handoff_v2.py"),
    ("D19 the commit does not carry its run", SCHEMA2,
     '\\n\\n{TRAILER}: {handle}\\n"\n', '"\n',
     {ARC_WRITES, REPEATED, "test_the_trailer_holds_the_runs_whole_handle_even_when_id_was_a_prefix"},
     "test_handoff_v2.py"),
    ("D20 the trailer holds whatever --id was given", HANDOFF_CLI,
     "    handle = _handle_from_run_dir(run_dir)  # the run's own name", "    handle = args.id  # the run's own name",
     {"test_the_trailer_holds_the_runs_whole_handle_even_when_id_was_a_prefix"}, "test_handoff_v2.py"),
    # D21 is AB-D8's shape: --grep also matches a body line that only quotes the trailer.
    ("D21 a commit that quotes the run counts as the run's commit", GITIO,
     '            if handle in (value.strip() for value in values.split("\\x1e")):\n', "            if record.strip():\n",
     {"test_a_commit_that_only_quotes_the_run_is_not_the_runs_commit"}, "test_handoff_v2.py"),
    ("D22 a branch refusal at promote consumes the run", HANDOFF_CLI,
     "print(json.dumps(_result_v2(handle, schema2.status_of(e), run_dir, roots, reason=str(e))))",
     "print(json.dumps(_result_v2(handle, schema2.status_of(e), mark_run_failed(run_dir), roots, reason=str(e))))",
     {MOVED_BRANCH}, "test_handoff_v2.py"),
    ("D23 the entry keeps the clock's microseconds", SCHEMA2,
     "        else moment.replace(microsecond=0)\n", "        else moment\n", {ARC_WRITES}, "test_handoff_v2.py"),
    ("D24 --arc is accepted beside --id", HANDOFF_CLI,
     "    if args.arc is not None and not (args.payload or args.draft):\n", "    if False:\n",   # re-anchored by 4.2-2 (main split)
     {"test_an_arc_named_with_a_handle_is_refused"}, "test_handoff_v2.py"),
    # D25 inverted with its test (step 3.4, round 2): the refusal it pinned named Phase 3 as its owner.
    ("D25 st-handoff never asks whether the register it read sits in a usable store", HANDOFF_CLI,
     "        check_v1_register_fits(roots, register)\n        # Schema 2 at any root; schema 1 only at the in-repo "
     "default by now, where it asks nothing.\n        check_usable_store(roots)\n",
     "        check_v1_register_fits(roots, register)\n",
     {"test_a_tracking_root_outside_the_repository_that_is_no_store_is_refused_and_says_how_to_make_one"},
     "test_handoff_v2.py"),
    ("D26 st-rotate rotates a schema-2 repository", ROTATE_PY,
     "    if roots.registry.exists() and load_register(roots.registry, schemas=(1, 2)).version == 2:\n",
     "    if False:\n",   # 4.2-5: re-anchored (`_roots_to_rotate`)
     _ids("test_rotation_is_schema_1s_and_refuses_a_schema_2_repository", "schema-2")
     | {"test_rotation_refuses_a_register_it_cannot_read"},   # added with that test: no load, no refusal
     "test_handoff_v2.py"),
    ("D27 an arc refusal is reported as a tool bug", SCHEMA2,
     '    if isinstance(exc, ArcRefusal):\n        return "arc_error"\n', "",
     {FORGOTTEN_ARC, UNREADABLE_ARC, "test_a_handoff_to_a_closed_arc_is_refused"}
     | _ids("test_an_arc_that_is_not_there_is_the_authors_to_fix_not_a_tool_bug", "unknown", "two-segments", "parent"),
     "test_handoff_v2.py"),
    # D28 is AB-D15's own reason for the slug: git merges identical changes cleanly.
    ("D28 LATEST holds the bare number", SCHEMA2,
     "            _write_latest(target.latest, entry_path.stem)\n", "            _write_latest(target.latest, str(number))\n",
     {"test_a_no_arc_handoff_writes_its_entry_and_latest",
      "test_a_no_arc_number_continues_from_latest_with_no_entry_file_before_it",
      "test_two_branches_minting_one_number_conflict_at_merge"}, "test_handoff_v2.py"),
    ("D29 the fetch an arc's stale base names is the one without the arc", SCHEMA2,
     "        if target.arc is None:\n            raise\n", "        if True:\n            raise\n",
     # re-derived by 4.2-2: a failed promote's reason now names `--arc <arc>` in its remedy (T-227 (b)), so the
     # second test's `--arc` assertion holds under the drift
     {"test_schema_2_refuses_a_replace_block_with_no_base_and_one_gone_stale"}, "test_handoff_v2.py"),
    ("D30 --arc is silently dropped under schema 1", HANDOFF_CLI,
     '    elif args.arc is not None:\n        raise RegistryError("--arc needs register schema 2',   # re-anchored by 4.2-2
     '    elif False:\n        raise RegistryError("--arc needs register schema 2',
     {"test_an_arc_named_under_schema_1_is_refused_before_anything_is_read"}, "test_handoff_guards.py"),
    # ---- harvest from an arc's recorded boundary (step 1.6, slice E; ARC-D2, AB-D19 (5)) ----
    ("X1 the handoff's own commit is credited as work", HARVEST_PY,
     "        if files and all(dropped(name) for name in files):\n            continue\n", "",
     {"test_an_arcs_harvest_is_the_work_since_its_last_handoff_newest_first",
      "test_the_boundary_does_not_depend_on_what_any_commit_is_called",
      "test_only_a_commit_that_touches_nothing_else_is_dropped",
      "test_what_a_merge_brought_in_is_not_the_arcs_work",
      "test_harvest_finds_the_arc_where_the_registers_layout_puts_it",
      "test_an_arc_is_found_from_a_subfolder_with_no_repo_root",
      "test_only_what_a_handoff_writes_is_dropped_not_everything_under_the_tracking_root",
      "test_the_folders_dropped_are_the_layouts_not_the_default_names"}, "test_harvest_arc.py"),
    ("X2 a commit that changes no file is dropped with the handoffs", HARVEST_PY,
     "        if files and all(", "        if all(",
     {"test_only_a_commit_that_touches_nothing_else_is_dropped"}, "test_harvest_arc.py"),
    ("X3 the layout's folders are matched as bare prefixes", HARVEST_PY,
     '(f"{base}{register.layout.arcs}/", f"{base}{shared_sessions_folder(register)}/")',
     '(f"{base}{register.layout.arcs}", f"{base}{shared_sessions_folder(register)}")',
     {"test_only_what_a_handoff_writes_is_dropped_not_everything_under_the_tracking_root"}, "test_harvest_arc.py"),
    # X9 is the rule as first built (AB-D19 (5)): 159 commits of real work in five repositories.
    ("X9 everything under the tracking root is dropped (the rule as first built)", HARVEST_PY,
     "    return lambda name: name in files or name.startswith(folders)\n",
     "    return lambda name: name.startswith(base)\n",
     {"test_only_what_a_handoff_writes_is_dropped_not_everything_under_the_tracking_root",
      "test_the_folders_dropped_are_the_layouts_not_the_default_names"}, "test_harvest_arc.py"),
    ("X10 a commit to a shared role's file alone is credited as work", HARVEST_PY,
     "    return lambda name: name in files or name.startswith(folders)\n",
     "    return lambda name: name.startswith(folders)\n",
     {"test_only_what_a_handoff_writes_is_dropped_not_everything_under_the_tracking_root"}, "test_harvest_arc.py"),
    # X4: `git log <sha>..HEAD` does not fail on a commit a rebase left behind.
    ("X4 the record is used without asking whether it is an ancestor", HARVEST_PY,
     "    if not is_ancestor(roots.project, sha):\n", "    if False:\n",   # re-anchored by 4.2-2 (recorded_seed)
     {"test_a_boundary_that_is_no_longer_an_ancestor_falls_back_and_says_so",
      "test_with_no_legacy_boundary_either_it_is_the_last_twenty_and_both_notes",
      "test_a_recorded_commit_this_clone_does_not_have_falls_back_the_same_way", HA_FALLBACK}, "test_harvest_arc.py"),
    ("X5 an arc's listing follows second parents (AB-D1 undone)", HARVEST_PY,
     '"log", *LIST_FLAGS,\n                     "--name-only"', '"log",\n                     "--name-only"',
     {"test_what_a_merge_brought_in_is_not_the_arcs_work"}, "test_harvest_arc.py"),
    ("X6 harvest looks under arcs/ whatever the register's layout says", HARVEST_PY,
     "load_arc(roots.tracking / arc_metadata_file(register, arc))",
     'load_arc(roots.tracking / "arcs" / arc / "arc.yaml")',
     # The schema-1 refusal missed by the first prediction: "arcs need schema 2" is said by the
     # layout lookup this mutation removes, so a schema-1 repository gets "no such file" instead.
     {"test_harvest_finds_the_arc_where_the_registers_layout_puts_it", "test_an_arc_under_schema_1_is_refused",
      "test_the_folders_dropped_are_the_layouts_not_the_default_names"}
     | _ids("test_an_arc_that_is_not_there_is_refused_and_named", "two-segments"), "test_harvest_arc.py"),
    ("X7 the seam: the boundary a handoff records is not the one harvest reads", SCHEMA2,
     "target.meta, last_handoff_head=head, phase=", "target.meta, phase=",
     {"test_the_boundary_a_handoff_records_is_the_one_harvest_reads", ARC_WRITES, ARC_SECOND},
     "test_handoff_v2.py"),
    # ---- found by the second advisor review: guards that no test could make fail ----
    # re-anchored by T-190 (harvest's `_project` asks `roots.git_work_tree_top`): the same drift — no top asked
    ("X8 an arc is looked up from the folder the command runs in", HARVEST_PY,
     "        return git_work_tree_top(given)\n",
     "        return given\n",
     {"test_an_arc_is_found_from_a_subfolder_with_no_repo_root",
      "test_outside_any_repository_an_arc_harvest_says_so"}, "test_harvest_arc.py"),
    # ---- an amend is not the subject boundary (AB-D21 (6)); predictions written before the run ----
    ("HA1 no amend is ever recognised", HARVEST_PY,
     "        if title == AMEND_TITLE and handle in seen:\n", "        if False:\n",
     _both(HA_BETWEEN) | _both(HA_AT_HEAD) | _both(HA_TWICE) | _both(HA_TITLED)),
    ("HA2 no amend is ever recognised (schema-2 subjects, no arc and --arc's fallback)", HARVEST_PY,
     "        if title == AMEND_TITLE and handle in seen:\n", "        if False:\n",
     {HA_NO_ARC, HA_FALLBACK}, "test_harvest_arc.py"),
    ("HA3 the title alone makes an amend (no pairing with an older handle)", HARVEST_PY,
     "        if title == AMEND_TITLE and handle in seen:\n", "        if title == AMEND_TITLE:\n",
     _both(HA_TITLED) | _both(HA_UNPAIRED)),
    ("HA4 the pairing reads NEWER handoffs, not older", HARVEST_PY,
     "    for sha, subject in reversed(handoffs):\n", "    for sha, subject in handoffs:\n",
     _both(HA_BETWEEN) | _both(HA_AT_HEAD) | _both(HA_TWICE) | _both(HA_TITLED)),
    ("HA5 a title that only ends in amend is an amend", HARVEST_PY,
     "if title == AMEND_TITLE and", "if title.endswith(AMEND_TITLE) and", _both(HA_SUFFIX)),
    ("HA6 an amend's own commit is listed as work", HARVEST_PY,
     "            if sha not in boundary.amends and not subject.startswith(ARC_COMMAND_PREFIX)]\n",
     "            if not subject.startswith(ARC_COMMAND_PREFIX)]\n",  # anchor moved at 1.8 slice B
     _both(HA_BETWEEN) | _both(HA_AT_HEAD) | _both(HA_TWICE) | _both(HA_TITLED)),
    ("HA7 an amend is still the boundary (classified, but not skipped)", HARVEST_PY,
     "    newest = next((sha for sha, _ in handoffs if sha not in amends), None)\n",
     "    newest = next((sha for sha, _ in handoffs), None)\n",
     _both(HA_BETWEEN) | _both(HA_AT_HEAD) | _both(HA_TWICE) | _both(HA_TITLED)),
    # HA8/HA9: the seam — each engine's wording of an amend is what harvest reads (X7's precedent).
    ("HA8 schema 1 words an amend differently from what harvest reads", ORCHESTRATOR,
     'return f"chore(session-handoff): session {session_number} — amend"',
     'return f"chore(session-handoff): session {session_number} — amended"',
     _both(HA_BETWEEN) | _both(HA_AT_HEAD) | _both(HA_TWICE) | _both(HA_TITLED), "test_harvest_golden.py"),
    ("HA9 schema 2 words an amend differently from what harvest reads", SCHEMA2,
     'AMEND_TITLE = "amend"', 'AMEND_TITLE = "amended"', {HA_NO_ARC, HA_FALLBACK}, "test_harvest_arc.py"),
    ("D31 the entry is written over whatever holds its name", SCHEMA2,
     "        fileio.create_text(entry_path, text)\n", "        fileio.write_text(entry_path, text)\n",
     {"test_an_entry_that_appears_under_the_same_name_mid_transaction_is_not_overwritten"}, "test_handoff_v2.py"),
    ("D32 promote reports every refusal as a plain failure", HANDOFF_CLI,
     '(("[payload]", "payload_error"), ("[internal]", "internal_tool_bug"),',
     '(("[payload]", "failed"), ("[internal]", "failed"),',
     {"test_two_sessions_on_one_arc_the_second_to_promote_is_refused_as_the_authors",
      "test_a_verify_failure_at_promote_is_reported_as_the_tools"}, "test_handoff_v2.py"),
    ("D33 st-rotate crashes on a register it cannot read", ROTATE_PY,
     "    except (RootError, RegistryError) as exc:\n", "    except RootError as exc:\n",
     {"test_rotation_refuses_a_register_it_cannot_read"}, "test_handoff_v2.py"),
    ("F11 a new file is created over an existing one", FILEIO,
     "os.O_WRONLY | os.O_CREAT | os.O_EXCL |", "os.O_WRONLY | os.O_CREAT | os.O_TRUNC |",
     {"test_create_refuses_a_name_that_is_taken_and_leaves_the_file_as_it_was"}, "test_fileio.py"),
    ("F12 a create that failed leaves its file behind", FILEIO,
     "        path.unlink(missing_ok=True)\n", "",
     {"test_a_create_that_does_not_read_back_removes_the_file_it_made"}, "test_fileio.py"),
    # ---- session entries (step 1.6, slice B; AB-D15, AB-D19 (6), AB-D20) ----
    # E1 is v11's archive slug: cut AFTER the strip, so a dash that lands on the cut survives.
    ("E1 the slug keeps a dash that lands on the cut (v11's archive name)", ENTRY,
     "    return dashed[:SLUG_MAX].rstrip(\"-\")\n", "    return dashed[:SLUG_MAX]\n",
     # "2" missed by the first prediction: sixty five-character words put a dash on the cut too.
     _ids(SLUG_SAFE, "2", "3") | {"test_the_cut_is_at_slug_max_exactly_and_leaves_no_dash"}, "test_entry.py"),
    ("E2 the slug is never cut", ENTRY,
     "    return dashed[:SLUG_MAX].rstrip(\"-\")\n", "    return dashed\n",
     # "3" missed by the first prediction: uncut, that title is 44 characters.
     _ids(SLUG_SAFE, "1", "2", "3") | {"test_the_cut_is_at_slug_max_exactly_and_leaves_no_dash"}, "test_entry.py"),
    ("E3 accents are separators, not folded (v11)", ENTRY,
     "    unaccented = \"\".join(char for char in decomposed if not unicodedata.combining(char))\n",
     "    unaccented = title.lower()\n",
     _ids("test_letters_outside_ascii_are_unaccented_or_become_a_separator",
          "accents", "dotted-i", "compatibility"), "test_entry.py"),
    # E4 is the miss that mints a number twice: a hand-renamed entry not counted.
    ("E4 only a well-formed entry name has a number", ENTRY,
     '_LEADING_NUMBER = re.compile(r"([0-9]+)(?=[-.]|$)")', '_LEADING_NUMBER = re.compile(r"([0-9]+)(?=-[a-z0-9-]+\\.md$|\\.md$)")',
     _ids("test_a_name_that_merely_starts_like_an_entrys_still_counts",
          "003-Fix.MD", "003-fix.md.st-tmp", "003-fix.txt", "003.bak")
     | _ids("test_the_number_is_read_back_from_a_file_name_or_a_stem", "003-fix-the-parser-3", "144-144")
     | {"test_a_hand_renamed_entry_still_holds_its_number"}, "test_entry.py"),
    ("E5 entry numbers are compared as text", ENTRY,
     "    return max((number_of(path.name) or 0 for path in sessions.iterdir() if path.is_file()), default=0)\n",
     "    return number_of(max((p.name for p in sessions.iterdir() if p.is_file() and number_of(p.name)), default=\"\")) or 0\n",
     {"test_the_highest_number_is_compared_as_a_number"}, "test_entry.py"),
    ("E6 a directory counts as an entry", ENTRY,
     "for path in sessions.iterdir() if path.is_file()), default=0)", "for path in sessions.iterdir()), default=0)",
     {"test_the_highest_number_is_compared_as_a_number"}, "test_entry.py"),
    # E7 is what LATEST exists to stop: minting from the text of an unresolved merge.
    ("E7 LATEST is read by its first number, whatever else it holds", ENTRY,
     "    match = _LATEST_LINE.fullmatch(line)\n", "    match = re.search(r\"([0-9]+)\", line)\n",
     _ids("test_a_latest_that_is_not_one_entry_stem_is_refused_and_named", "two-lines", "words", "unresolved-merge"),
     "test_entry.py"),
    ("E8 a timestamp with no offset is accepted", ENTRY,
     "        if self.written.utcoffset() is None:\n", "        if False:\n",
     _ids(ENTRY_REFUSED, "written-no-offset", "written-quoted-no-offset") | {"test_an_entry_that_exists_is_valid"},
     "test_entry.py"),
    ("E9 an unknown frontmatter field is ignored", ENTRY,
     "    if unknown:\n", "    if False:\n",
     _ids(ENTRY_REFUSED, "unknown-field", "unknown-key-yaml-retypes"), "test_entry.py"),
    ("E10 a handle is any text", ENTRY,
     "        if not (ARC_HANDLE.fullmatch(self.handle) or NO_ARC_HANDLE.fullmatch(self.handle)):\n", "        if False:\n",
     _ids(ENTRY_REFUSED, "handle-a-comment-ate", "handle-lowercase-key", "handle-number-zero",
          "handle-padded-number", "handle-bare-s") | {"test_an_entry_that_exists_is_valid"}, "test_entry.py"),
    ("E11 an indented --- closes the frontmatter (the payload parser's rule)", ENTRY,
     "        if lines[index].rstrip() == _FENCE:\n", "        if lines[index].strip() == _FENCE:\n",
     _ids(ENTRY_REFUSED, "indented-fence-does-not-close")
     | _ids("test_what_is_written_reads_back_equal", "dashes-in-summary")
     | {"test_a_hand_written_entry_is_read"}, "test_entry.py"),
    ("E12 the summary is written as a plain or quoted value, not a block", ENTRY,
     ' | {"summary": _Block(entry.summary)}', "",
     {"test_the_summary_is_always_a_block_a_person_can_edit",
      "test_the_file_is_frontmatter_then_a_blank_line_then_the_body"}, "test_entry.py"),
    ("E14 the title is written as a block too", ENTRY,
     ' | {"summary": _Block(entry.summary)}', ' | {"summary": _Block(entry.summary), "title": _Block(entry.title)}',
     {"test_only_the_summary_is_a_block", "test_the_file_is_frontmatter_then_a_blank_line_then_the_body"},
     "test_entry.py"),
    ("E13 the timestamp is written in PyYAML's spelling", ENTRY,
     "_Dumper.add_representer(datetime, _represent_timestamp)\n", "",
     {"test_the_file_is_frontmatter_then_a_blank_line_then_the_body"}, "test_entry.py"),
    ("N4 a run with no session number is named as if it had one", RUNLOG,
     '    prefix = "handoff" if session_number is None else f"session-{session_number}"\n',
     '    prefix = f"session-{session_number}"\n',
     {"test_a_run_with_no_session_number_is_named_without_one"}, "test_runlog.py"),
    # ---- tasks in a schema-2 handoff (step 1.7, slice B; AB-D21 (1), (4), (5)) — predicted before the first run ----
    ("C1 a task line with no id is not refused", TASKS_PY,
     "    ids = task_ids_on(line, TASK_ID_SHAPE)\n    if not ids:\n", "    ids = task_ids_on(line, TASK_ID_SHAPE)\n    if False:\n",
     T_NO_ID_ALL, V2T),
    ("C2 a task line may carry two ids in the window", TASKS_PY, "    if len(ids) > 1:\n", "    if False:\n",
     {T_TWO_IDS}, V2T),
    ("C3 the filing key is not checked", TASKS_PY, "    if _key_of(ids[0]) != key:\n", "    if False:\n",
     {T_OTHER_KEY, T_DONE} | _ids(T_KEY, "arc-files-t", "arc-files-another-arcs", "no-arc-files-an-arcs"), V2T),
    ("C4 outside an arc the key is always T", SCHEMA2,
     "    return target.meta.key if target.meta else target.register.task_key\n",
     '    return target.meta.key if target.meta else "T"\n', {T_OTHER_KEY}, V2T),
    # C5 is ARC-D6 item 5's own reason: a general task filed by an arc under the shared file's key.
    ("C5 a task filed to the shared file takes the register's key, not the arc's", TASKS_PY,
     "for task in _tasks_in_block(register[role][\"file\"], role, content, key, arc)]",
     "for task in _tasks_in_block(register[role][\"file\"], role, content, "
     "key if register[role][\"scope\"] == \"arc\" else register.task_key, arc)]",
     {T_SHARED, T_THREE_FILES, T_ARC_NONE_SHARED, T_MERGE_SHARED} | _ids(T_KEY, "arc-files-t", "arc-files-another-arcs")
     | _ids(T_TWICE, "two-files"), V2T),
    ("C6 an id already in a task file is filed again", TASKS_PY, "        if holders:\n", "        if False:\n",
     T_TAKEN_ALL | {T_DONE, T_TAKEN_LATE}, V2T),
    ("C7 a done task's id may be filed again", TASKS_PY,
     "    return any(names_task(match.group(), task_id) for match in task_lines(text))\n",
     "    return any(names_task(match.group(), task_id) for match in task_lines(text, marks=\" \"))\n",
     _ids(T_TAKEN, "shared-file-done"), V2T),
    ("C8 the uniqueness check reads the shared task file only", SCHEMA2,
     "    tasks.refuse_ids_taken(filed, book, texts)\n", "    tasks.refuse_ids_taken(filed, book[:1], texts)\n",
     _ids(T_TAKEN, "own-file-open", "another-arcs-file") | {T_DONE}, V2T),
    ("C9 one payload may file an id twice", TASKS_PY, "        if count > 1:\n", "        if False:\n",
     _ids(T_TWICE, "one-block", "two-files") | {T_STRADDLE}, V2T),
    ("C10 a task block with no task line files nothing, silently", TASKS_PY, "    if not lines:\n", "    if False:\n",
     {T_NO_LINE}, V2T),
    # C11 is schema 1's reach: the one task file a role names.
    ("C11 a checkoff is looked for in the shared task file only", SCHEMA2,
     "        task = tasks.holder_of(task_id, book, texts, filed)\n",
     "        task = tasks.holder_of(task_id, book[:1], texts, filed)\n",
     _ids(T_FLIP, "own-file", "another-arcs-file") | T_NOWHERE_ALL | T_ROLLBACK
     | {T_NO_ARC_FLIPS, T_TWO_FILES, T_CLOSED_LATE, T_ONE_PASS, T_THREE_FILES, T_ARC_NONE_SHARED, T_SHARED_LATE,
        T_DIRTY, T_MERGE_CHECKOFF, T_MERGE_ADJACENT, T_STRADDLE, T_PREFIX}, V2T),
    ("C12 a checkoff open in several places takes the first", TASKS_PY, "    if total > 1:\n", "    if False:\n",
     {T_TWO_FILES, T_TWO_LINES}, V2T),
    ("C13 a file counts once however many open lines name the id", TASKS_PY,
     "    counts = [(task, len(open_task_lines_naming(text_of(task.file), task_id))) for task in book]\n",
     "    counts = [(task, min(1, len(open_task_lines_naming(text_of(task.file), task_id)))) for task in book]\n",
     {T_TWO_LINES}, V2T),
    ("C14 a checkoff open nowhere is not refused here", TASKS_PY, "    if not found:\n", "    if False:\n",
     T_NOWHERE_ALL | {T_CLOSED_LATE}, V2T),
    ("C15 a checkoff of a task this payload files goes to the search", TASKS_PY,
     "    if task_id in {task.task_id for task in filed}:\n", "    if False:\n", {T_FILED_AND_CHECKED}, V2T),
    ("C16 one file's edits are verified one at a time", SCHEMA2,
     "[(region, content) for _, region, content in items])\n",
     "[(region, content) for _, region, content in items[:1]])\n", {T_ONE_PASS, T_THREE_FILES, T_NO_ARCS}, V2T),
    # C17 is AB-D21's trap: an append and a checkoff landing in one file, collected apart.
    ("C17 a checkoff's edits replace an append's in the same file", SCHEMA2,
     "    return _grouped([*blocks, *checkoffs]), texts\n", "    return {**_grouped(blocks), **_grouped(checkoffs)}, texts\n",
     {T_ONE_PASS, T_THREE_FILES, T_NO_ARCS}, V2T),
    ("C18 a task file is read without asking whether it is there", SCHEMA2,
     "        if is_task_append(target.register, role):\n            tasks.require_task_file(",
     "        if False:\n            tasks.require_task_file(", {T_ARC_NONE, T_ARC_FILE_LATE, T_ARC_TO_MISSING_SHARED}, V2T),
    ("C19 an arc folder with no task file is searched", TASKS_PY,
     "    return [task for task in every if (base / task.file).is_file()]\n", "    return list(every)\n",
     T_TAKEN_ALL | _ids(T_FLIP, "own-file", "shared-file", "another-arcs-file") | T_NOWHERE_ALL | T_ROLLBACK
     | {T_OWN, T_SHARED, T_NO_ARC, T_OTHER_KEY, T_DONE, T_STRADDLE, T_PAST, T_AROUND, T_REPEATS, T_GAP, T_TAKEN_LATE,
        T_NO_ARC_FLIPS, T_TWO_FILES, T_TWO_LINES, T_FILED_AND_CHECKED, T_CLOSED_LATE, T_ONE_PASS, T_THREE_FILES,
        T_ARC_NONE_SHARED, T_ARC_FILE_LATE, T_SHARED_LATE, T_DIRTY, T_MERGE_SHARED, T_MERGE_OWN, T_MERGE_CHECKOFF,
        T_MERGE_ADJACENT, T_DIRTY_FILING, T_PREFIX}, V2T),
    ("C20 a missing shared task file is passed over like an arc's", TASKS_PY,
     "        if task.spec[\"scope\"] == \"shared\":\n            require_task_file(",
     "        if False:\n            require_task_file(", T_SHARED_MISSING | {T_SHARED_LATE}, V2T),
    ("C21 a folder no arc can have under arcs/ crashes the search", TASKS_PY,
     "    except RegistryError as exc:\n", "    except ZeroDivisionError as exc:\n", {T_ODD_FOLDER}, V2T),
    # C22 and C23 are AB-D21's other trap: touched / guarded / known fixed before the search.
    ("C22 the precondition covers the block files only", SCHEMA2,
     "    if _works_tasks(target, payload):\n        files |=", "    if False:\n        files |=", {T_DIRTY, T_DIRTY_FILING}, V2T),
    ("C23 the commit and the rollback name the block files only", SCHEMA2,
     "    region_paths = _absolute(target.base, sorted(modified_by_file))\n",
     "    region_paths = _absolute(target.base, sorted({target.register[r][\"file\"] for r in payload.blocks}))\n",
     _ids(T_FLIP, "own-file", "shared-file", "another-arcs-file") | T_ROLLBACK
     | {T_THREE_FILES, T_MERGE_CHECKOFF, T_MERGE_ADJACENT, T_PREFIX}, V2T),
    ("C24 a task-files refusal at stage is reported as a tool bug", SCHEMA2,
     "    if isinstance(exc, (TrackingRefusal, tasks.TaskFilesRefusal)):\n", "    if isinstance(exc, TrackingRefusal):\n",
     {T_ARC_NONE, T_ODD_FOLDER, T_ARC_TO_MISSING_SHARED} | T_SHARED_MISSING, V2T),
    ("C25 promote does not know the task refusals (they escape the transaction)", SCHEMA2,
     '           tasks.TaskRefusal: "task refused", tasks.TaskFilesRefusal: "task files"}\n', "}\n",
     {T_TAKEN_LATE, T_CLOSED_LATE, T_ARC_FILE_LATE, T_SHARED_LATE}, V2T),
    # ---- one definition of a task line's id: the locator's, read by the filing check too ----
    ("I1 the filing check reads the whole line, not the checkoff's window", LOCATOR,
     "    return [match.group() for match in _bounded(shape).finditer(line[:TASK_ID_WINDOW])]\n",
     "    return [match.group() for match in _bounded(shape).finditer(line)]\n",
     {T_STRADDLE, T_PAST} | _ids(T_NO_ID, "past-the-window"), V2T),
    ("I2 an upper-case X is not a done mark", LOCATOR, 'OPEN, OPEN_OR_DONE = " ", " xX"', 'OPEN, OPEN_OR_DONE = " ", " x"',
     {T_DONE}, V2T),
    ("I3 a checkoff matches a done line too", LOCATOR,
     "    return [match for match in task_lines(text, marks=OPEN) if names_task(match.group(), task_id)]\n",
     "    return [match for match in task_lines(text) if names_task(match.group(), task_id)]\n",
     _ids(T_NOWHERE, "already-done") | {T_CLOSED_LATE, T_MERGE_CHECKOFF}, V2T),
    # ---- a schema-2 register's top-level keys ----
    ("U1 an unknown top-level key is not refused", SCHEMA, "    if unknown:\n        hints =", "    if False:\n        hints =",
     T_TOP_KEY | {T_CLI_KEY}, V2T),
    ("U2 the loader never asks about top-level keys", REGISTRY_IO,
     "        refuse_unknown_keys_v2(data, source=str(path))\n", "", T_TOP_KEY | {T_CLI_KEY}, V2T),
    ("U3 a near-miss key gets no hint", SCHEMA,
     'if key.replace("-", "_") in REGISTER_KEYS_V2]', "if False]", _ids("test_a_schema_2_register_with_a_top_level_key_nothing_reads_is_refused", "hyphen") | {T_CLI_KEY}, V2T),
    ("U4 a schema-1 register is asked too", REGISTRY_IO,
     "    if version == 2:\n        refuse_unknown_keys_v2(data, source=str(path))\n",
     "    refuse_unknown_keys_v2(data, source=str(path))\n    if version == 2:\n", {T_V1_KEYS}, V2T),
    ("U5 the keys a register may carry leave out layout and task_key", SCHEMA,
     'REGISTER_KEYS_V2 = ("version", "roles", "layout", "task_key")', 'REGISTER_KEYS_V2 = ("version", "roles")',
     T_TOP_KEY | {T_EVERY_KEY, T_CLI_KEY, T_OTHER_KEY}, V2T),
    # ---- found by the advisor review after the first commit: guards no row could make fail ----
    ("C26 an empty set of task files is searched like any other", TASKS_PY, "    if not book:\n", "    if False:\n",
     {T_NO_TASK_FILE}, V2T),
    ("C27 every task file is guarded, task work or not", SCHEMA2,
     "    if _works_tasks(target, payload):\n        files |=", "    if True:\n        files |=",
     {T_DIRTY_NO_WORK, T_SHARED_NO_WORK}, V2T),
    ("C28 the task files are listed for every handoff", SCHEMA2,
     "    book = tasks.existing_task_files(target.base, target.loaded) if filed or payload.checkoffs else []\n",
     "    book = tasks.existing_task_files(target.base, target.loaded)\n", {T_SHARED_NO_WORK}, V2T),
    ("C29 a repository with no arcs folder crashes the search", TASKS_PY,
     "    return sorted(entry.name for entry in folder.iterdir() if entry.is_dir()) if folder.is_dir() else []\n",
     "    return sorted(entry.name for entry in folder.iterdir() if entry.is_dir())\n", {T_NO_ARCS}, V2T),
    ("C30 a missing shared task file is blamed on the arc", SCHEMA2,
     '                                    arc=target.arc if spec["scope"] == "arc" else None)\n',
     "                                    arc=target.arc)\n", {T_ARC_TO_MISSING_SHARED}, V2T),
    ("C31 a filing alone guards only its own files", SCHEMA2,
     "    return bool(payload.checkoffs) or any(is_task_append(target.register, role) for role in payload.blocks)\n",
     "    return bool(payload.checkoffs)\n", {T_DIRTY_FILING}, V2T),
    ("I4 an id is matched as a bare substring (the boundary rule gone)", LOCATOR,
     '    return re.compile(rf"(?<![{_ID_INTERNAL}]){pattern}(?![{_ID_INTERNAL}])")\n', "    return re.compile(pattern)\n",
     {T_PREFIX} | _ids(T_NO_ID, "key-too-long", "dotted"), V2T),
    ("I5 the same, judged by the locator's own tests", LOCATOR,
     '    return re.compile(rf"(?<![{_ID_INTERNAL}]){pattern}(?![{_ID_INTERNAL}])")\n', "    return re.compile(pattern)\n",
     {"test_checklist_word_boundary_no_substring_match"}, "test_locator.py"),
    ("I6 a checkoff reads the whole line, not the window", LOCATOR,
     "    return _bounded(re.escape(task_id)).search(line[:TASK_ID_WINDOW]) is not None\n",
     "    return _bounded(re.escape(task_id)).search(line) is not None\n", {T_STRADDLE}, V2T),
    ("I7 the same, judged by the locator's own tests", LOCATOR,
     "    return _bounded(re.escape(task_id)).search(line[:TASK_ID_WINDOW]) is not None\n",
     "    return _bounded(re.escape(task_id)).search(line) is not None\n",
     {"test_checklist_id_in_description_of_other_task_not_matched"}, "test_locator.py"),
    # ---- slice B's tests that only the crash row C19 could fail (added in slice C) ----
    # C32 is slice B's own hazard: the register as loaded, whose arc files are still templates.
    ("C32 an arc's block is located through the register as loaded", SCHEMA2,
     "        spec = target.register[role]\n", "        spec = target.loaded[role]\n",
     {T_OWN, T_DONE, T_STRADDLE, T_TWO_IDS, T_PAST, T_NO_LINE, T_AROUND, T_GAP, T_PREFIX, T_TAKEN_LATE,
      T_FILED_AND_CHECKED, T_ONE_PASS, T_THREE_FILES, T_ARC_NONE, T_ARC_FILE_LATE, T_DIRTY_FILING, T_MERGE_OWN,
      T_MERGE_ADJACENT, T_MERGE_CHECKOFF} | T_NO_ID_ALL | T_TAKEN_ALL | T_ROLLBACK
     | _ids(T_TWICE, "one-block", "two-files") | _ids("test_a_missing_shared_task_file_is_refused_when_the_handoff_works_tasks", "filing"),
     V2T),
    # C33 is the rule AB-D21 (1) rejected: N minted as the next number, so no gaps.
    ("C33 a new id must be the next number of its key", TASKS_PY,
     "    for task in filed:\n        holders = [",
     "    for task in filed:\n"
     "        key, number = task.task_id.rsplit(\"-\", 1)\n"
     "        used = [int(n) for held in book for n in __import__(\"re\").findall("
     "rf\"(?<![A-Za-z0-9]){key}-([0-9]+)\", text_of(held.file))]\n"
     "        if int(number) > max(used, default=0) + 1:\n"
     "            raise TaskRefusal(f\"task {task.task_id} leaves a gap\")\n"
     "        holders = [",
     {T_GAP, T_MERGE_SHARED, T_MERGE_OWN, T_MERGE_CHECKOFF, T_MERGE_ADJACENT}, V2T),
    ("C34 every line of a task block is held to the id rule", TASKS_PY,
     "    lines = [match.group() for match in task_lines(content)]\n",
     "    lines = [line for line in content.splitlines() if line.strip()]\n", {T_AROUND, T_NO_LINE}, V2T),
    # C35 is AB-D21's measured reason: llm, expenses and career-search already repeat ids.
    ("C35 uniqueness is checked over whole files, not over the ids a handoff adds", TASKS_PY,
     "    for task in filed:\n        holders = [",
     "    for held in book:\n"
     "        ids = [i for m in task_lines(text_of(held.file)) for i in task_ids_on(m.group(), TASK_ID_SHAPE)]\n"
     "        if filed and len(ids) != len(set(ids)):\n"
     "            raise TaskRefusal(f\"{held.file} repeats an id\")\n"
     "    for task in filed:\n        holders = [",
     {T_OWN, T_SHARED, T_NO_ARC, T_OTHER_KEY, T_DONE, T_STRADDLE, T_PAST, T_AROUND, T_REPEATS, T_GAP, T_PREFIX,
      T_TAKEN_LATE, T_FILED_AND_CHECKED, T_ONE_PASS, T_THREE_FILES, T_ARC_NONE_SHARED, T_ARC_FILE_LATE, T_DIRTY_FILING,
      T_MERGE_SHARED, T_MERGE_OWN, T_MERGE_CHECKOFF, T_MERGE_ADJACENT, T_NO_ARCS} | T_TAKEN_ALL | T_ROLLBACK, V2T),
    # ---- an amend under schema 2 (step 1.7, slice C; AB-D21 (6)) — predicted before the first run ----
    ("Z1 an amend's replace block loses its own refusal", PAYLOAD,
     '        elif mode == "replace":\n', "        elif False:\n", {A_REPLACE}, V2A),
    ("Z2 an amend's blocks are checked as a handoff's", PAYLOAD,
     "    errors = _amend_block_errors(payload, register)\n", "    errors = _role_errors(payload, register)\n",
     {A_REPLACE, A_CHECKOFF_BLOCK}, V2A),
    ("Z3 a checkoff written as a block loses its own refusal", PAYLOAD,
     '        elif mode == "checkoff":\n', "        elif False:\n", {A_CHECKOFF_BLOCK}, V2A),
    ("Z4 an amend may carry a log-entry", PAYLOAD,
     "    if payload.entry is not None:\n", "    if False:\n", {A_NO_ENTRY_SECTION}, V2A),
    ("Z5 an amend may carry a title", PAYLOAD,
     "    if payload.session_title.strip():\n", "    if False:\n", _ids(A_TITLE, "a-title"), V2A),
    ("Z6 the session_title KEY is refused, a blank one too", PAYLOAD,
     "    if payload.session_title.strip():\n", '    if "session_title" in payload.raw:\n',
     _ids(A_TITLE, "blank", "spaces"), V2A),
    ("Z7 an amend may carry a phase", PAYLOAD,
     "    if payload.phase is not None:\n", "    if False:\n", {A_PHASE}, V2A),
    ("Z8 an amend that changes nothing is staged", PAYLOAD,
     "    if not payload.checkoffs and not any(", "    if False and not any(", A_NOTHING, V2A),
    ("Z9 a blank block counts as a change", PAYLOAD,
     "not any(content.strip() for content in payload.blocks.values())", "not payload.blocks",
     _ids("test_an_amend_that_would_change_nothing_is_refused", "a-blank-block"), V2A),
    ("Z10 an amend's arc-scoped block needs no arc", PAYLOAD,
     "    errors.extend(_arc_role_errors(payload, register, arc))\n    if payload.entry is not None:",
     "    if payload.entry is not None:", {A_ARC_SCOPED}, V2A),
    ("Z11 --amend is taken beside --id and --abort", HANDOFF_CLI,
     "    if args.amend and not (args.payload or args.draft):\n", "    if False:\n", {A_FLAG}, V2A),   # re-anchored by 4.2-2
    ("Z12 the stage does not record the mode", HANDOFF_CLI,
     "        fileio.write_text(run_dir / MODE_FILE, AMEND_MODE)\n",   # 4.2-5: re-anchored (`_ingested`)
     "        pass\n", A_PROMOTED | {A_MOVED, A_DETACHED_LATE, A_BOUND_LATE}, V2A),
    ("Z13 the promote does not read the mode", HANDOFF_CLI,
     "    if _staged_as_amend(run_dir):\n        report = schema2.amend(",
     # A_MOVED's own refusal comes first and holds; its LAST promote runs the amend as a handoff.
     "    if False:\n        report = schema2.amend(", A_PROMOTED | {A_MOVED}, V2A),
    # Z14 is the control AB-D21 (6) asks for: an amend that moves the boundary loses the work between.
    ("Z14 an amend records the arc's boundary, as a handoff does", SCHEMA2,
     "        _write_all(target.base, modified_by_file)\n        git.add(written)\n",
     "        _write_all(target.base, modified_by_file)\n"
     "        if target.arc_file:\n"
     "            _write_meta(target.arc_file, replace(target.meta, last_handoff_head=git.head()))\n"
     "            written.append(target.arc_file)\n"
     "        git.add(written)\n",
     {A_WRITES, A_NON_TASK, A_BOUNDARY}, V2A),
    ("Z15 an amend's rollback restores nothing", SCHEMA2,
     "_roll_back(git, written, [])", "_roll_back(git, [], [])", A_ROLLBACK, V2A),
    ("Z16 an amend's commit does not carry its run", SCHEMA2,
     '\\n\\n{TRAILER}: {handle}\\n"\n', '"\n', {A_WRITES, A_TWO, A_REPEATED}, V2A),
    ("Z17 an amend is titled by the number the next handoff would mint", SCHEMA2,
     "    number = next_number(target) - 1\n", "    number = next_number(target)\n",
     {A_WRITES, A_NO_ARC, A_HIGHEST, A_AT_PROMOTE, A_TWO, A_REPEATED, A_ENTRY_GONE} | A_NO_ENTRY, V2A),
    ("Z18 an amend with no entry to name is not refused", SCHEMA2,
     "    if number < 1:\n", "    if False:\n", A_NO_ENTRY | {A_ENTRY_GONE}, V2A),
    ("Z19 nothing to amend is not a tracking refusal", SCHEMA2,
     "class NothingToAmend(TrackingRefusal):", "class NothingToAmend(Exception):", A_NO_ENTRY | {A_ENTRY_GONE}, V2A),
    ("Z20 promote does not know nothing-to-amend (it escapes the transaction)", SCHEMA2,
     ' NothingToAmend: "nothing to amend",', "", {A_ENTRY_GONE}, V2A),
    # Z21–Z33: the handoff's guards and task rules, shown able to fail an AMEND's tests.
    ("Z21 the sessions folder is outside an amend's precondition", SCHEMA2,
     "    guarded = [*_absolute(target.base, sorted(files)), target.sessions]\n",
     "    guarded = [*_absolute(target.base, sorted(files))]\n", _ids(A_PRECONDITION, "a-stray-entry"), V2A),
    ("Z22 arc.yaml is outside an amend's precondition", SCHEMA2,
     "    return guarded + ([target.arc_file] if target.arc_file else [])\n", "    return guarded\n",
     _ids(A_PRECONDITION, "arc-yaml"), V2A),
    ("Z23 an amend guards only its block files", SCHEMA2,
     "    if _works_tasks(target, payload):\n        files |=", "    if False:\n        files |=",
     _ids(A_PRECONDITION, "another-arcs-task-file"), V2A),
    ("Z24 an amend runs off its arc's bound branch", SCHEMA2,
     "    check_bound_branch(meta, branch, arc=arc)\n", "", _ids(A_GUARDS, "off-its-branch") | {A_MOVED}, V2A),
    ("Z25 a closed arc takes an amend", SCHEMA2, '    if meta.status != "open":\n', "    if False:\n",
     _ids(A_GUARDS, "closed") | {A_CLOSED_LATE}, V2A),
    ("Z26 a forgotten --arc is not noticed for an amend", SCHEMA2,
     "        _refuse_a_forgotten_arc(base, register, branch)\n", "", _ids(A_GUARDS, "forgotten-arc") | {A_BOUND_LATE},
     V2A),
    ("Z27 a no-arc amend runs on a detached HEAD", SCHEMA2,
     "        check_on_a_branch(branch)\n", "", _ids(A_GUARDS, "detached-no-arc") | {A_DETACHED_LATE}, V2A),
    ("Z28 an amend trusts a stale LATEST", SCHEMA2, "    if taken >= number:\n", "    if False:\n", {A_STALE}, V2A),
    ("Z29 an amend's filing key is not checked", TASKS_PY, "    if _key_of(ids[0]) != key:\n", "    if False:\n",
     _ids(A_TASK_RULES, "wrong-key"), V2A),
    ("Z30 an amend files an id already taken", TASKS_PY, "        if holders:\n", "        if False:\n",
     _ids(A_TASK_RULES, "id-taken"), V2A),
    ("Z31 an amend's checkoff open nowhere is not refused", TASKS_PY, "    if not found:\n", "    if False:\n",
     _ids(A_TASK_RULES, "checkoff-nowhere"), V2A),
    ("Z32 an amend reads an arc's task file without asking whether it is there", SCHEMA2,
     "        if is_task_append(target.register, role):\n            tasks.require_task_file(",
     "        if False:\n            tasks.require_task_file(", {A_BARE}, V2A),
    ("Z33 a result never says it was an amend", HANDOFF_CLI,
     '        "amend": _staged_as_amend(run_dir),\n', '        "amend": False,\n',
     {A_WRITES, A_NO_ARC, A_REPEATED, A_FLAG, A_MOVED, A_DETACHED_LATE, A_BOUND_LATE} | A_ROLLBACK, V2A),
    # Z34/Z35: the boundary test's other half — the amend's own commit is not listed — able to fail.
    # The amend touches tasks.md, a SHARED role's file: under X10 it alone is credited.
    ("Z34 an amend's commit to a shared task file is credited as work", HARVEST_PY,
     "    return lambda name: name in files or name.startswith(folders)\n",
     "    return lambda name: name.startswith(folders)\n", {A_BOUNDARY}, V2A),
    ("Z35 no handoff commit is dropped from an arc's harvest", HARVEST_PY,
     "        if files and all(dropped(name) for name in files):\n            continue\n", "", {A_BOUNDARY}, V2A),
    # ---- the KEY-N prefix rule (step 1.8, slice A; ARC-D13 (2)) — predicted before the first run ----
    # The git tests of test_live_key_examples.py skip in the scratch copy (no work tree); the rule's own run.
    ("LK1 a key continued on its left is still an id prefix", LOCATOR,
     '    return re.compile(rf"(?<![{_ID_INTERNAL}]){re.escape(key)}-[0-9]")\n',
     '    return re.compile(rf"{re.escape(key)}-[0-9]")\n',
     _ids(LIVE_KEY_NOT, "letter-before", "digit-before", "dot-before"), LIVE_KEY_TESTS),
    ("LK2 the key scan spells its own boundary, without the dot", LOCATOR,
     '    return re.compile(rf"(?<![{_ID_INTERNAL}]){re.escape(key)}-[0-9]")\n',
     '    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(key)}-[0-9]")\n',
     _ids(LIVE_KEY_NOT, "dot-before"), LIVE_KEY_TESTS),
    ("LK3 the digit after the hyphen is not required", LOCATOR,
     '    return re.compile(rf"(?<![{_ID_INTERNAL}]){re.escape(key)}-[0-9]")\n',
     '    return re.compile(rf"(?<![{_ID_INTERNAL}]){re.escape(key)}-")\n',
     _ids(LIVE_KEY_NOT, "no-digit"), LIVE_KEY_TESTS),
    # ---- a new arc's key and name (step 1.8, slice A) — predicted before the first run ----
    ("AK1 a symbolic ref is read as a place of its own", GITIO,
     "        return [name for name, _, target in refs if not target]\n",
     "        return [name for name, _, target in refs]\n", {KR_MANY}, KT),
    ("AK2 remote-tracking refs are not read", GITIO,
     '"--format=%(refname)%00%(symref)", "refs/heads", "refs/remotes"]', '"--format=%(refname)%00%(symref)", "refs/heads"]',
     # K_THREE (step 2.2): its control names the arc that only a remote-tracking ref holds.
     {KR_EVERY, KR_MANY, KR_REMOTE, KR_FOLDERS, K_WHERE, K_THREE} | _ids(K_TAKEN, "remote-tracking-only")
     | _ids(K_NAME, "remote-tracking-only"),
     KT),
    ("AK3 the working tree's arcs are not read", ARC_KEYS,
     "on_refs_seen + _sightings_in_working_tree(arcs_folder))",  # re-anchored at step 3.4 slice B
     "on_refs_seen)",
     {KR_EVERY, KR_MANY, KR_WT, KR_BOTH, KR_FOLDERS, K_U_WT, K_SPACE} | _ids(K_TAKEN, "working-tree-only")
     | _ids(K_NAME, "working-tree-only"), KT),
    ("AK4 a closed arc's key is free again", ARC_KEYS,
     "        if record.meta.key == key:\n", '        if record.meta.key == key and record.meta.status == "open":\n',
     _ids(K_TAKEN, "closed-arc"), KT),
    ("AK5 a folder name differing by case alone is new", ARC_KEYS,
     "        if folder.name.casefold() == name.casefold():\n", "        if folder.name == name:\n",
     _ids(K_NAME, "case-alone", "working-tree-only"), KT),
    ("AK6 a folder without arc.yaml is no name in use", ARC_KEYS,
     "    folders = _grouped((s.name, s.where) for s in sightings)\n",
     "    folders = _grouped((s.name, s.where) for s in sightings if s.meta or s.reason)\n",
     {KR_STUB, KR_FOLDERS, K_SPACE} | _ids(K_NAME, "no-arc-yaml"), KT),
    ("AK7 an unreadable arc.yaml is passed over", ARC_KEYS,
     "    for item in scan.unreadable:\n", "    for item in ():\n", {K_U_REFUSES, K_U_WT}, KT),
    ("AK8 the tracked-text rule is not run", ARC_KEYS,
     "    refuse_key_in_tracked_text(key, roots=roots, project=project, store=store)\n\n\n", "\n\n", {K_GPT, K_FIVE}, KT),
    ("AK9 grep's lines are not held to the locator's boundary", ARC_KEYS,
     "            if pattern.search(text)]", "            ]", {K_SCAN, K_GPT}, KT),
    ("AK10 the register's task_key is not reserved", ARC_KEYS,
     "    if key == register.task_key:\n", "    if False:\n", {K_RES_TASK}, KT),
    ("AK11 the handle letter is reserved in lower case only", ARC_KEYS,
     "    if key.casefold() == HANDLE_LETTER:\n", "    if key == HANDLE_LETTER:\n", _ids(K_RES_S, "upper"), KT),
    ("AK12 the key's format is not checked first", ARC_KEYS,
     "    refuse_malformed_key(key)\n    refuse_malformed_name", "    refuse_malformed_name",
     K_FORMAT | {K_RES_T}, KT),
    ("AK13 the arc's name is not checked", ARC_KEYS,
     "    refuse_malformed_name(name, register)\n    refuse_reserved_key", "    refuse_reserved_key",
     K_NAME_FORMAT | {K_SCHEMA1}, KT),  # the schema check lives in the name check
    ("AK14 a blob that is not UTF-8 is read with replacements", ARC_KEYS,
     "        text = content.decode(fileio.ENCODING)\n", '        text = content.decode(fileio.ENCODING, errors="replace")\n',
     {K_U_UTF8}, KT),
    ("AK15 another arc's key is never asked about", ARC_KEYS,
     "    refuse_key_of_another_arc(key, scan, on_refs=on_refs)\n", "",  # re-anchored at T-175
     _ids(K_TAKEN, "open-arc", "closed-arc", "remote-tracking-only", "working-tree-only") | {K_WHERE, K_LAYOUT}, KT),
    # Re-anchored at step 2.2: the folders are found by parsing each ref's raw tree, not `ls-tree`.
    ("AK16 a file beside the arc folders is read as one", GITIO,
     " if mode == _TREE_MODE]", "]", {KR_FOLDERS}, KT),
    ("AK17 binary files are grepped", GITIO,
     '"grep", "-z", "-n", "--no-column", "-I", ', '"grep", "-z", "-n", "--no-column", ', {K_SCAN, K_GPT}, KT),   # re-anchored by the U4 mend (a flag stands before `grep`)
    ("AK18 untracked files are grepped", GITIO,
     'pattern, "--", ":/"],', 'pattern, "--untracked", "--", ":/"],', {K_SCAN, K_GPT}, KT),   # re-anchored by the U4 mend (the line was reflowed)
    ("AK19 an ambiguous object is read as a header", GITIO,
     "        if header.rsplit(\" \", 1)[-1] in _NOT_FOUND:\n", '        if header.endswith(" missing"):\n',
     {"test_a_missing_or_ambiguous_object_is_none_and_keeps_its_place"}, KT),
    # AK20–AK27, LK4: the advisor's review of slice A — predicted before their first run.
    ("AK20 the scan fetches first (it must read refs as they are)", GITIO,
     '        listing = self._run(["for-each-ref", "--format=%(refname)%00%(symref)", "refs/heads", "refs/remotes"])\n',
     '        self._run(["fetch", "-q", "--all"])\n'
     '        listing = self._run(["for-each-ref", "--format=%(refname)%00%(symref)", "refs/heads", "refs/remotes"])\n',
     # feat/unfetched was born orphan (the bare remote's HEAD names an unborn branch): no oficina on it.
     # K_THREE (step 2.2): the fetch is a fourth git process.
     {KR_EVERY, KR_UNFETCHED, KR_FOLDERS, K_THREE}, KT),
    ("LK4 the KEY-N prefix is bounded on the right too, as a task id is", LOCATOR,
     '    return re.compile(rf"(?<![{_ID_INTERNAL}]){re.escape(key)}-[0-9]")\n',
     '    return re.compile(rf"(?<![{_ID_INTERNAL}]){re.escape(key)}-[0-9]+(?![{_ID_INTERNAL}])")\n',
     _ids(LIVE_KEY_IS, "letter-after", "in-parens"), LIVE_KEY_TESTS),
    ("AK21 an arc.yaml that is a folder is read as a file", ARC_KEYS,
     '    if kind != "blob":\n', "    if False:\n", {K_TREE}, KT),
    ("AK22 the arcs folder is spelled, not the layout's", ARC_KEYS,
     "roots.tracking / register.layout.arcs, on_refs=on_refs)",  # re-anchored at step 3.4 slice B round 2, and T-175
     'roots.tracking / "arcs", on_refs=on_refs)', {K_LAYOUT}, KT),
    ("AK23 a schema-1 register is refused as a bad name", ARC_KEYS,
     "    if register.version != 2:\n", "    if False:\n", {K_SCHEMA1}, KT),
    ("AK24 a missing request is told by its word count (the local model's rule)", GITIO,
     "        if header.rsplit(\" \", 1)[-1] in _NOT_FOUND:\n", '        if len(header.split(" ")) < 3:\n',
     {K_SPACE_MISSING, K_U_REPORTED, K_U_REFUSES, K_U_UTF8, K_TREE, K_SPACE}, KT),
    ("AK25 output that ends inside a header ends the answers", GITIO,
     '            raise ValueError(f"cat-file --batch output ends inside a header at byte {at}")\n',
     "            break\n", _ids(K_NOT_WHOLE, "no-newline-after-the-header"), KT),
    ("AK26 the newline after an object is not checked", GITIO,
     '        if output[at + size:at + size + 1] != b"\\n":\n', "        if False:\n",
     _ids(K_NOT_WHOLE, "cut-short", "no-newline-after-the-content"), KT),
    ("AK27 fewer answers than requests are taken", GITIO,
     "        if len(answers) != len(specs):\n", "        if False:\n", {K_FEWER}, KT),
    # ---- the scaffold (step 1.8, slice A) — predicted before the first run ----
    ("AS1 the scaffold writes ref: markers in an arc file (the proof refuses its own output)", SCAFFOLD,
     'prefixes = {spec["locator"]["key"]: marker_prefix(spec) for', 'prefixes = {spec["locator"]["key"]: "ref" for',
     S_BUILDS | S_REFUSED_ALL, ST),
    ("AS2 no proof", SCAFFOLD, "    _prove(roles, files)\n", "", S_REFUSED_ALL, ST),
    ("AS3 any region a locator finds will do", SCAFFOLD,
     '    if (region.kind, region.interior) != (REF_BLOCK, ""):\n', "    if False:\n",
     _ids(S_REFUSED, "structural-matching-a-scaffold-heading"), ST),
    ("AS4 two roles on one block make two pairs (the proof refuses its own output)", SCAFFOLD,
     '    prefixes = {spec["locator"]["key"]: marker_prefix(spec) for spec in specs if _is_block(spec)}\n'
     '    return f"# {name}\\n" + "".join(_block(key, prefix) for key, prefix in prefixes.items())\n',
     '    prefixes = [(spec["locator"]["key"], marker_prefix(spec)) for spec in specs if _is_block(spec)]\n'
     '    return f"# {name}\\n" + "".join(_block(key, prefix) for key, prefix in prefixes)\n',
     S_BUILDS | S_REFUSED_ALL, ST),
    ("AS5 a checklist role's file is not made", SCAFFOLD,
     '    return list(dict.fromkeys(spec["file"] for spec in roles.values()))\n',
     '    return list(dict.fromkeys(spec["file"] for spec in roles.values() if _is_block(spec)))\n',
     {S_CHECKLIST_ONLY}, ST),
    ("AS6 a file has no title", SCAFFOLD,
     '    return f"# {name}\\n" + "".join(', '    return "" + "".join(', {S_GOLDEN, S_CHECKLIST_ONLY, S_SHARED_ANY}, ST),
    ("AS7 shared roles are scaffolded too", SCAFFOLD,
     '    return {role: spec for role, spec in own.items() if spec["scope"] == "arc"}\n',
     "    return dict(own)\n", {S_GOLDEN, S_SHARED, S_MARKERS, S_SHARED_ANY}, ST),
    # ---- st-arc (step 1.8, slice B) — every set predicted BEFORE the first run ----
    # start (test_arc_start.py)
    ("SS1 start does not switch to the new branch", LIFECYCLE,
     "    here.project.switch(plan.branch)\n", "",
     {TS_MAIN, TS_FROM, TS_BEHIND, TS_REF1, TS_TEXT, TS_NOREG} | _ids(TS_HOOK, "in-place"), SST),
    ("SS2 rollback does not switch back", LIFECYCLE,
     "    undo.push(f\"switch back to {came_from[1]}\", lambda: _return_to(here.project, came_from))\n", "",
     TS_REJECTS | {TS_REF1, TS_TEXT, TS_NOREG} | _ids(TS_HOOK, "in-place"), SST),
    ("SS3 rollback leaves the new branch", LIFECYCLE,
     "    git.delete_branch(branch)\n", "    pass\n",
     TS_REJECTS | {TS_REF1, TS_WTREJECT, TS_WTREF1, TS_TEXT, TS_NOREG, TS_WTLOCKED} | _ids(TS_HOOK, "in-place", "worktree"),
     SST),
    ("SS4 a branch that moved is deleted anyway", LIFECYCLE,
     "    if tip != commit:\n", "    if False:\n", {TS_MOVED}, SST),
    ("SS5 rollback leaves the worktree", LIFECYCLE,
     "    undo.push(f\"remove the worktree {path}\", lambda: _remove_worktree_if_there(here.project, path))\n", "",
     {TS_WTREJECT, TS_WTREF1, TS_MOVED} | _ids(TS_HOOK, "worktree"), SST),
    ("SS6 rollback leaves the new files staged", LIFECYCLE,
     "    undo.push(\"unstage the new files\", lambda: checkout.store.unstage_new(paths))\n", "", TS_REJECTS, SST),
    ("SS7 rollback leaves the folders it made", LIFECYCLE,
     "        undo.push(f\"remove the folder {folder}\", lambda folder=folder: _remove_if_empty(folder))\n", "",
     TS_REJECTS, SST),
    ("SS8 the branch point's register is not checked for schema 2", LIFECYCLE,
     "    if checkout.register.version != 2:\n        raise BranchRefusal(",
     "    if False:\n        raise BranchRefusal(", {TS_REF1, TS_WTREF1}, SST),
    ("SS9 the new checkout is not checked again", LIFECYCLE,
     "    _check_new(there, plan.key, plan.name)\n", "", {TS_TEXT}, SST),
    ("SS10 uncommitted tracked changes are not refused in place", LIFECYCLE,
     "        _refuse_tracked_changes(here.project)\n", "", TS_DIRTY, SST),
    ("SS11 untracked files count as changes", ARC_GITOPS,
     '"status", "--porcelain", "--untracked-files=no"', '"status", "--porcelain", "--untracked-files=all"',
     {TS_UNTRACKED} | TS_REJECTS, SST),
    ("SS12 an unborn branch is not refused in place", LIFECYCLE,
     "        _refuse_an_unborn_branch(here.project, \"start\")\n", "", {TS_UNBORN}, SST),
    ("SS13 a local default branch ahead of the remote is not refused", LIFECYCLE,
     "    if ahead:\n        raise BranchRefusal(", "    if False:\n        raise BranchRefusal(", {TS_AHEAD}, SST),
    ("SS14 ahead is measured the wrong way round", LIFECYCLE,
     'git.count_missing(f"refs/heads/{local}", from_=ref)', 'git.count_missing(ref, from_=f"refs/heads/{local}")',
     {TS_AHEAD, TS_BEHIND}, SST),
    ("SS15 no remote default branch is not refused", LIFECYCLE,
     "    if commit is None:\n        raise BranchRefusal(\n            f\"no default branch",
     "    if False:\n        raise BranchRefusal(\n            f\"no default branch", {TS_NODEF}, SST),
    ("SS16 --from is ignored", LIFECYCLE,
     "    if from_ref is not None:\n", "    if False:\n",
     {TS_FROM, TS_NODEF, TS_AHEAD, TS_NOREF, TS_REF1, TS_WTREF1, TS_TEXT, TS_NOREG}, SST),
    ("SS17 a branch that exists is not refused", LIFECYCLE,
     '    if git.commit_of(f"refs/heads/{branch}") is not None:\n', "    if False:\n", {TS_EXISTS}, SST),
    ("SS18 branch names are not checked", LIFECYCLE,
     "    if not git.is_branch_name(branch):\n", "    if False:\n",
     _ids(TS_BADNAME, "dot-dot", "leading-dash", "lock-suffix", "previous-branch"), SST),
    ("SS19 a name is checked only as --branch (@{-1} passes)", ARC_GITOPS,
     ' \\\n            and self._answers(["check-ref-format", f"refs/heads/{name}"]).returncode == 0', "",
     _ids(TS_BADNAME, "previous-branch"), SST),
    ("SS20 a name is checked only as a ref (a leading dash passes)", ARC_GITOPS,
     'return self._answers(["check-ref-format", "--branch", name]).returncode == 0 \\\n            and ',
     "return ", _ids(TS_BADNAME, "leading-dash"), SST),
    ("SS21 a worktree folder that exists is not refused", LIFECYCLE,
     "    if path.exists():\n        raise CheckoutRefusal(", "    if False:\n        raise CheckoutRefusal(", {TS_WTEXISTS}, SST),
    ("SS22 a worktree folder's missing parent is not refused", LIFECYCLE,
     "    if not path.parent.is_dir():\n", "    if False:\n", {TS_WTPARENT}, SST),
    ("SS23 a shared tracking root is not refused for --worktree", LIFECYCLE,
     "        _refuse_a_shared_root(here.roots)\n", "        pass\n", _ids(TS_WTSHARED, "git-config", "environment"), SST),
    ("SS24 a root set in git config is not seen as shared", LIFECYCLE,
     # re-anchored at step 3.4 slice B: the setting is Roots.source; drift = only the environment's is seen
     "    if roots.source is not None and not roots.is_external:\n",
     '    if roots.source == "$SESSION_TRACKING_ROOT" and not roots.is_external:\n',
     _ids(TS_WTSHARED, "git-config"), SST),
    ("SS25 a root set in the environment is not seen as shared", LIFECYCLE,
     # re-anchored at step 3.4 slice B: drift = only the git config's is seen
     "    if roots.source is not None and not roots.is_external:\n",
     '    if roots.source == "git config sessiontracking.root" and not roots.is_external:\n',
     _ids(TS_WTSHARED, "environment"), SST),
    ("SS26 start records no harvest boundary", LIFECYCLE,
     "                   last_handoff_head=there.project.head())\n", "                   last_handoff_head=None)\n",
     {TS_MAIN, TS_FROM, TS_WT}, SST),
    ("SS27 a detached checkout is returned to as a branch", LIFECYCLE,
     '    return ("branch", branch) if branch else ("detached", git.head())\n', '    return ("branch", branch)\n',
     _ids(TS_REJECT, "detached"), SST),
    ("SS28 the checks run only once something was created", LIFECYCLE,
     "    _check_new(here, key, name)\n    point = branch_point(here.project, from_ref)\n",
     "    point = branch_point(here.project, from_ref)\n", {TS_KEY, TS_NAME}, SST),
    # SS29 and SE9 re-anchored by T-190 (`_project_root` asks `roots.git_work_tree_top`; same drifts)
    ("SS29 the repository is the folder st-arc runs in", ARC_CLI,
     "        return git_work_tree_top(Path.cwd())\n", "        return Path.cwd()\n", {TS_SUB}, SST),
    # adopt and bind (test_arc_adopt_bind.py)
    ("SB1 rollback leaves the new files staged (adopt)", LIFECYCLE,
     "    undo.push(\"unstage the new files\", lambda: checkout.store.unstage_new(paths))\n", "", {A_REJECT}, SAB),
    ("SB2 rollback leaves the folders it made (adopt)", LIFECYCLE,
     "        undo.push(f\"remove the folder {folder}\", lambda folder=folder: _remove_if_empty(folder))\n", "",
     {A_REJECT}, SAB),
    ("SB3 the commit takes the whole index", ARC_GITOPS,
     'self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))',
     'self._step(["commit", "-q", "-m", message])', {A_STAGED, B_STAGED}, SAB),
    ("SB4 a detached HEAD is not refused", LIFECYCLE,
     "    if branch is None:\n        raise BranchRefusal(f\"this checkout has no branch",
     "    if False:\n        raise BranchRefusal(f\"this checkout has no branch", {A_DETACHED, B_DETACHED}, SAB),
    ("SB5 adopt on an unborn branch is not refused", LIFECYCLE,  # re-anchored at step 3.4 round 3 (one helper)
     "    branch = _current_branch_with_a_commit(here.project, \"adopt\")\n",
     "    branch = _require_a_branch(here.project, \"adopt\")\n", {A_UNBORN}, SAB),
    ("SB6 an open arc bound here is not refused", LIFECYCLE,
     "        if meta.status == \"open\" and meta.branch == branch:\n", "        if False:\n", {A_BOUND, B_OTHER}, SAB),
    ("SB7 a closed arc bound here refuses too", LIFECYCLE,
     "        if meta.status == \"open\" and meta.branch == branch:\n", "        if meta.branch == branch:\n",
     {A_CLOSEDOK}, SAB),
    ("SB8 adopt on the default branch does not warn", LIFECYCLE,
     '    if ref is None or ref != f"refs/remotes/{REMOTE}/{branch}":\n', "    if True:\n", {A_DEFAULT}, SAB),
    ("SB9 adopt warns on any branch", LIFECYCLE,
     '    if ref is None or ref != f"refs/remotes/{REMOTE}/{branch}":\n', "    if ref is None:\n", {A_MAIN}, SAB),
    ("SB10 adopt records a harvest boundary (adopt file)", LIFECYCLE,
     "created=today(), title=title))", "created=today(), title=title, last_handoff_head=here.project.head()))",
     {A_MAIN}, SAB),
    ("SB11 bind does not ask whether the arc is committed here", LIFECYCLE,  # re-anchored at slice C: close's twin
     "def _require_committed_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:\n"
     "    if here.store.is_committed(arc_file):\n",
     "def _require_committed_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:\n"
     "    if True:\n",
     {B_NOTHERE, B_LOOSE}, SAB),
    ("SB12 bind takes an arc.yaml with uncommitted changes", LIFECYCLE,
     "    if not git.is_clean([arc_file]):\n", "    if False:\n", {B_DIRTY}, SAB),
    ("SB13 bind takes a closed arc", LIFECYCLE,
     "    if meta.status != \"open\":\n        raise ArcCommandRefusal(\n            f\"arc '{name}' is closed",
     "    if False:\n        raise ArcCommandRefusal(\n            f\"arc '{name}' is closed", {B_CLOSED}, SAB),
    ("SB14 bind does not notice it is already bound here", LIFECYCLE,
     "    if meta.branch == branch:\n        return Outcome(\"unchanged\"",
     "    if False:\n        return Outcome(\"unchanged\"", {B_ALREADY}, SAB),
    ("SB15 bind ignores an unmerged recorded branch", LIFECYCLE,
     "    ahead = [(ref, count) for ref, count in ahead if count]\n", "    ahead = []\n", {B_UNMERGED, B_REMOTE}, SAB),
    ("SB16 a remote-tracking copy of the recorded branch is not looked at", LIFECYCLE,
     '    return ref.startswith("refs/remotes/") and len(parts) == 4 and parts[3] == branch\n',
     "    return False\n", {B_REMOTE}, SAB),
    ("SB17 unmerged is measured the wrong way round", LIFECYCLE,
     "    ahead = [(ref, git.count_missing(ref)) for ref in", '    ahead = [(ref, git.count_missing("HEAD", from_=ref)) for ref in',
     {B_MOVES, B_UNMERGED, B_REMOTE}, SAB),
    ("SB18 bind rewrites more than branch:", LIFECYCLE,
     "replace(meta, branch=branch),", "replace(meta, branch=branch, phase=None),", {B_MOVES}, SAB),
    ("SB19 a rejected bind is not restored", LIFECYCLE,
     "    undo.push(f\"restore {path}\", lambda: checkout.store.restore_head([path]))\n", "", {B_REJECT}, SAB),
    ("SB20 a bad arc name is the setup's error", LIFECYCLE,
     "        raise ArcCommandRefusal(f\"{exc} — bind takes the arc's FOLDER name.\") from exc\n",
     "        raise\n", {B_BADNAME}, SAB),
    ("SB21 adopt runs no new-arc checks", LIFECYCLE,
     "    _check_new(here, key, name)\n    _refuse_an_open_arc_bound_here(here, branch)\n",
     "    _refuse_an_open_arc_bound_here(here, branch)\n", {A_KEYS}, SAB),
    # list (test_arc_list.py)
    ("SL1 a later bind does not outrank (rule 2 off)", LISTING,
     "    latest = [record for record in own\n"
     "              if all(other is record or contains(_own_ref(other), _own_ref(record)) for other in own)]\n",
     "    latest = own\n", {L_DISAGREE, L_HUMAN}, SLT),
    ("SL2 a record anywhere is the arc's own word (rule 1 off)", LISTING,
     "    own = [record for record in records if _own_ref(record) in record.where]\n", "    own = list(records)\n",
     {L_OWN}, SLT),
    ("SL3 the working tree is not preferred (rule 3 off)", LISTING,
     "    return next((record for record in pool if WORKING_TREE in record.where), pool[0])\n",
     "    return pool[0]\n", {L_WT}, SLT),
    ("SL4 every bound branch is said to exist", LISTING,
     "rows.append(ArcRow(shown, others, shown.meta.branch in local_branches))",
     "rows.append(ArcRow(shown, others, True))", {L_GONE, L_FAR, L_HUMAN, L_WT}, SLT),
    ("SL5 the JSON leaves out the unreadable files", ARC_CLI,
     "        return as_json(rows, scan.unreadable, on_refs=on_refs), 0\n",  # SL5, SL6 re-anchored at T-175
     "        return as_json(rows, (), on_refs=on_refs), 0\n", {L_UNREADABLE}, SLT),
    ("SL6 the table leaves out the unreadable files", ARC_CLI,
     "    return as_table(rows, scan.unreadable, on_refs=on_refs), 0\n",
     "    return as_table(rows, (), on_refs=on_refs), 0\n", {L_HUMAN}, SLT),
    ("SL7 an empty listing does not say no arcs", LISTING,
     '["no arcs" if not unreadable else "no readable arcs"]', '["no readable arcs"]', {L_EMPTY}, SLT),
    ("SL8 a disagreement is not flagged", LISTING,
     "        others = tuple(record for record in records if record is not shown)\n", "        others = ()\n",
     {L_DISAGREE, L_OWN, L_WT, L_HUMAN}, SLT),
    # the engine after st-arc (test_arc_engine.py)
    ("SE1 the legacy listing keeps an arc command's commit", HARVEST_PY,
     "            if sha not in boundary.amends and not subject.startswith(ARC_COMMAND_PREFIX)]\n",
     "            if sha not in boundary.amends]\n", {E_ADOPT_HARVEST, E_NOARC_HARVEST}, SEN),
    ("SE2 st-arc words its commits differently from what harvest reads", LIFECYCLE,
     'SUBJECT_PREFIX = "chore(session-arc): "', 'SUBJECT_PREFIX = "chore(arc): "',
     {E_ADOPT_HARVEST, E_NOARC_HARVEST}, SEN),
    ("SE3 st-arc does not check the register's schema itself", LIFECYCLE,
     "    if register.version != 2:\n        raise RegistryError(\n            f\"arcs need register schema 2;",
     "    if False:\n        raise RegistryError(\n            f\"arcs need register schema 2;",
     _ids(E_SCHEMA1, "bind", "list", "list-json", "close"), SEN),  # start/adopt: keys.py refuses it too
    ("SE4 --repo-root is not taken after the subcommand", ARC_CLI,
     "commands.add_parser(name, parents=[common], **kw)", "commands.add_parser(name, **kw)",
     _ids("test_repo_root_names_the_repository_from_anywhere", "after-it"), SEN),
    ("SE5 a register the scaffold cannot satisfy is a tool bug", ARC_CLI,  # re-anchored at slice C (NotBuiltYet gone)
     "_SETUP = (RegistryError, RootError, ScaffoldRefusal, NotARepository)",
     "_SETUP = (RegistryError, RootError, NotARepository)", E_SCAFFOLD, SEN),
    ("SE6 adopt records a harvest boundary (its first harvest is not the legacy one)", LIFECYCLE,
     "created=today(), title=title))", "created=today(), title=title, last_handoff_head=here.project.head()))",
     {E_ADOPT_HARVEST}, SEN),
    # the advisor's review of slice B — each predicted before its first run
    ("SS30 the switch's undo is pushed after the switch", LIFECYCLE,
     "    undo.push(f\"switch back to {came_from[1]}\", lambda: _return_to(here.project, came_from))\n"
     "    here.project.switch(plan.branch)\n",
     "    here.project.switch(plan.branch)\n"
     "    undo.push(f\"switch back to {came_from[1]}\", lambda: _return_to(here.project, came_from))\n",
     _ids(TS_HOOK, "in-place"), SST),
    ("SS31 the worktree's undo is pushed after the add", LIFECYCLE,
     "    undo.push(f\"remove the worktree {path}\", lambda: _remove_worktree_if_there(here.project, path))\n"
     "    here.project.add_worktree(path, plan.branch)\n",
     "    here.project.add_worktree(path, plan.branch)\n"
     "    undo.push(f\"remove the worktree {path}\", lambda: _remove_worktree_if_there(here.project, path))\n",
     _ids(TS_HOOK, "worktree"), SST),
    ("SS32 switching back trusts git's exit code", LIFECYCLE,
     "    try:\n        git.switch(name) if kind == \"branch\" else git.switch_detached(name)\n"
     "    except GitStepError:\n        if _where(git) != where:\n            raise\n",
     "    git.switch(name) if kind == \"branch\" else git.switch_detached(name)\n",
     _ids(TS_HOOK, "in-place"), SST),
    ("SS33 a branch point with no register is the setup's error", LIFECYCLE,
     "        raise BranchRefusal(f\"the branch point {point.label} has no register this can read: {exc}\") from exc\n",
     "        raise\n", {TS_NOREG}, SST),
    ("SS34 a worktree that was never made is removed anyway", LIFECYCLE,
     "    if path.exists():\n        git.remove_worktree(path)\n", "    git.remove_worktree(path)\n",
     {TS_WTLOCKED}, SST),
    ("SB22 another arc's unreadable arc.yaml is skipped", LIFECYCLE,
     "        except ArcError as exc:\n            raise ArcCommandRefusal(f\"{exc} — it cannot be read, so it cannot be shown NOT",
     "        except ArcError as exc:\n            continue\n            raise ArcCommandRefusal(f\"{exc} — it cannot be read, so it cannot be shown NOT",
     {B_OTHER_UNREADABLE}, SAB),
    ("SB23 bind's own unreadable arc.yaml is a tool bug", LIFECYCLE,
     "        raise ArcCommandRefusal(f\"{exc} — it cannot be read, so the arc cannot be bound.",
     "        raise\n        raise ArcCommandRefusal(f\"{exc} — it cannot be read, so the arc cannot be bound.",
     {B_UNREADABLE}, SAB),
    ("SB24 bind on an unborn branch is not refused", LIFECYCLE,  # step 3.4 round 3 (G8): XB28's in-repo twin
     '    branch = _current_branch_with_a_commit(here.project, "bind")\n',
     '    branch = _require_a_branch(here.project, "bind")\n', {B_UNBORN}, SAB),
    ("SE7 an outside root that is no store is not refused", LIFECYCLE,
     # re-pointed at step 3.4 slice B with its inverted test: the "Phase 3" refusal is gone, the store check took its place
     "    check_v1_register_fits(roots, register)\n    check_usable_store(roots)\n    return Checkout.of(",
     "    check_v1_register_fits(roots, register)\n    return Checkout.of(", E_OUTSIDE_ROOT, SEN),
    ("SE8 the arcs folder is spelled, not the layout's", LIFECYCLE,
     "        return self.roots.tracking / self.register.layout.arcs\n", "        return self.roots.tracking / \"arcs\"\n",
     {"test_the_arcs_folder_is_the_layouts"}, SEN),
    ("SE9 outside any repository the cwd is taken for one", ARC_CLI,
     "        return git_work_tree_top(Path.cwd())\n", "        return work_tree_top(Path.cwd())\n",
     {"test_outside_any_repository_st_arc_says_so"}, SEN),
    # ---- st-arc close (step 1.8, slice C) — every set predicted BEFORE the first run ----
    # the extent (locator.open_task_extents)
    ("CL1 an indented line is not a task's body", LOCATOR,
     '    return line[:1] in (" ", "\\t") and not _MARKER_IN_LINE.search(line)\n', "    return False\n",
     _ids(C_EXTENT, "indented-body-nested-bullet-nested-checklist", "blank-inside-the-body", "trailing-blanks-stay",
          "marker-line-ends-it", "indented-marker-line-ends-it", "tab-indent", "eof-without-newline-in-the-body")
     | {C_FIXTURE, C_REAL, C_MOVES, C_PRINTS, C_AFTER_NOARC}, TC),
    ("CL2 a blank line ends the body", LOCATOR,
     "        if line.strip() and not _is_body_line(line):\n", "        if not _is_body_line(line):\n",
     _ids(C_EXTENT, "blank-inside-the-body") | {C_FIXTURE, C_REAL, C_MOVES, C_PRINTS}, TC),
    ("CL3 trailing blank lines go with the task", LOCATOR,
     "        if line.strip():\n            end = line_end\n", "        end = line_end\n",
     _ids(C_EXTENT, "trailing-blanks-stay", "rule-stays") | {C_FIXTURE, C_REAL, C_MOVES, C_PRINTS}, TC),
    ("CL4 an indented marker line is body", LOCATOR,
     '    return line[:1] in (" ", "\\t") and not _MARKER_IN_LINE.search(line)\n',
     '    return line[:1] in (" ", "\\t")\n', _ids(C_EXTENT, "indented-marker-line-ends-it"), TC),
    ("CL5 AB-D22's rule as first stated: only a task line, heading or marker ends the body", LOCATOR,
     '    return line[:1] in (" ", "\\t") and not _MARKER_IN_LINE.search(line)\n',
     '    return not re.match(r"- \\[[ xX]\\]|#", line) and not _MARKER_IN_LINE.search(line)\n',
     _ids(C_EXTENT, "rule-stays", "prose-at-column-0-ends-it", "plain-bullet-ends-it", "in-progress-neighbour-ends-it")
     | {C_FIXTURE, C_REAL, C_MOVES, C_PRINTS}, TC),
    # the move (closing.py)
    ("CC1 a region's unfinished last line is not finished first", CLOSING,
     '    lead = "\\n" if region.interior and not region.interior.endswith("\\n") else ""\n', '    lead = ""\n',
     {C_LEAD}, TC),
    ("CC2 a task cut at the end of a file is not finished", CLOSING,
     'chunk if chunk.endswith("\\n") else chunk + "\\n" for chunk in chunks', "chunk for chunk in chunks",
     {C_LEAD}, TC),
    ("CC3 any shared append role is a destination (not only a task file's)", CLOSING,
     '    return [role for role, spec in register.items() if spec.get("scope") == "shared" and is_task_append(register, role)]\n',
     '    return [role for role, spec in register.items() if spec.get("scope") == "shared" and spec.get("write_mode") == "append"]\n',
     C_MOVING | C_DIRTY_TASKS | {C_CLASH, C_NOSHARED, C_NODEST, C_PROOF_CALLED, C_NOREGION}, TC),
    ("CC4 an arc's task append is a destination too (no scope)", CLOSING,
     '    return [role for role, spec in register.items() if spec.get("scope") == "shared" and is_task_append(register, role)]\n',
     '    return [role for role, spec in register.items() if is_task_append(register, role)]\n',
     C_MOVING | C_DIRTY_TASKS | {C_CLASH, C_NOSHARED, C_NODEST, C_SEVERAL, C_PROOF_CALLED, C_NOREGION}, TC),
    ("CC5 of several destinations the first is taken", LIFECYCLE,
     "    if len(roles) > 1:\n        raise RegistryError(", "    if False:\n        raise RegistryError(", {C_SEVERAL}, TC),
    ("CC6 no destination is not refused", LIFECYCLE,
     "    if not roles:\n        raise RegistryError(", "    if False:\n        raise RegistryError(", {C_NODEST}, TC),
    ("CC7 a moved id the shared file holds is not refused", LIFECYCLE,
     "        if task_id in held:\n", "        if False:\n", {C_CLASH}, TC),
    ("CC8 a missing shared task file is not refused", LIFECYCLE,
     "    if not path.is_file():\n        raise RegistryError(", "    if False:\n        raise RegistryError(",
     {C_NOSHARED}, TC),
    ("CC9 uncommitted changes are not refused", LIFECYCLE,
     "    if len(dirty) == 1:\n        raise CheckoutRefusal(", "    if False:\n        raise CheckoutRefusal(",
     C_DIRTY_ALL | C_DIRTY_NOMOVE, TC),
    ("CC10 the precondition does not cover the task files", LIFECYCLE,
     "    _require_clean_to_close(here.store, [arc_tasks, shared])\n",
     "    _require_clean_to_close(here.store, [])\n", C_DIRTY_TASKS, TC),
    ("CC11 close runs on any branch", LIFECYCLE,
     "    if meta.branch != branch:\n        raise ArcCommandRefusal(", "    if False:\n        raise ArcCommandRefusal(",
     {C_ELSEWHERE}, TC),
    ("CC12 a closed arc closes again", LIFECYCLE,
     "    if meta.status != \"open\":\n        raise ArcCommandRefusal(\n            f\"arc '{name}' is already closed",
     "    if False:\n        raise ArcCommandRefusal(\n            f\"arc '{name}' is already closed", {C_TWICE}, TC),
    ("CC13 a detached HEAD is not refused by close itself", LIFECYCLE,
     '    if branch is None:\n        raise BranchRefusal("this checkout has no branch',
     '    if False:\n        raise BranchRefusal("this checkout has no branch', {C_DETACHED}, TC),
    ("CC14 close does not ask whether the arc is committed here", LIFECYCLE,
     "def _require_the_arc_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:\n"
     "    if here.store.is_committed(arc_file):\n",
     "def _require_the_arc_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:\n"
     "    if True:\n", {C_NOTHERE}, TC),
    ("CC15 close's unreadable arc.yaml is a tool bug", LIFECYCLE,
     '        raise ArcCommandRefusal(f"{exc} — it cannot be read, so the arc cannot be closed.',
     '        raise\n        raise ArcCommandRefusal(f"{exc} — it cannot be read, so the arc cannot be closed.',
     {C_UNREADABLE}, TC),
    ("CC16 close's bad arc name is the setup's error", LIFECYCLE,
     '        raise ArcCommandRefusal(f"{exc} — close takes the arc\'s FOLDER name.") from exc\n', "        raise\n",
     {C_BADNAME}, TC),
    ("CC17 a rejected close is not restored", LIFECYCLE,
     "    undo.push(f\"restore {', '.join(map(str, written))}\", lambda: here.store.restore_head(written))\n", "",
     {C_REJECT}, TC),
    ("CC18 the close commit takes the whole index", ARC_GITOPS,
     'self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))',
     'self._step(["commit", "-q", "-m", message])', {C_STAGED}, TC),
    ("CC19 close rewrites more of arc.yaml than its status", LIFECYCLE,
     'replace(meta, status="closed")', 'replace(meta, status="closed", phase=None)', {C_MOVES}, TC),
    ("CC20 close does not set status: closed", LIFECYCLE,
     'replace(meta, status="closed")', "meta",
     {C_MOVES, C_ONE, C_AFTER_ARC, C_AFTER_NOARC, C_LIST, C_REOPEN, C_TWICE, C_NOFILE, C_NOOPEN, C_NOROLE_OK}, TC),
    ("CC21 close prints shared regions too (not found by scope)", CLOSING,
     '            if spec.get("scope") == "arc" and (spec.get("locator") or {}).get("type") == REF_BLOCK]\n',
     '            if (spec.get("locator") or {}).get("type") == REF_BLOCK]\n', {C_PRINTS}, TC),
    ("CC22 an empty region is not said to be empty", ARC_CLI,
     '"empty": region.interior == "" if region.error is None else None', '"empty": False', {C_PRINTS, C_NOFILE}, TC),
    ("CC23 what close prints is read before the move", LIFECYCLE,
     "    if path in texts:\n        return texts[path]\n", "", {C_PRINTS}, TC),
    ("CC24 a region whose file is gone is a tool bug", CLOSING,
     "    if text is None:\n", "    if False:\n", {C_NOFILE}, TC),
    ("CC25 the proof is never run", LIFECYCLE,
     "    closing.prove_conserved(arc_before, arc_after, shared_before, shared_after, spec)\n", "",
     {C_PROOF_CALLED}, TC),
    # the advisor's review of slice C — predicted before their first run
    ("CC26 arc.yaml is not in the precondition", LIFECYCLE,
     "    _require_clean_to_close(here.store, [arc_file])\n", "", _ids(C_DIRTY, "arc-yaml") | C_DIRTY_NOMOVE, TC),
    ("CC27 a shared task file with no region is a tool bug", LIFECYCLE,
     "    except LocatorError as exc:\n", "    except ImportError as exc:\n", {C_NOREGION}, TC),
    # the proof (closing.prove_conserved) — one row per clause
    ("CP1 the shared file may change anywhere (a)", CLOSING,
     "    if (after[:now.start] != before[:was.start] or after[now.end:] != before[was.end:]\n"
     "            or not now.interior.startswith(was.interior)):\n", "    if False:\n",
     _ids(C_CLAUSE, "a-line-outside-the-region", "a-byte-of-the-old-interior"), TC),
    ("CP2 the arc file may change more than lose lines (b)", CLOSING,
     "    if pending is not None:\n", "    if False:\n", _ids(C_CLAUSE, "an-edited-line"), TC),
    ("CP3 lost and gained lines are not compared (c)", CLOSING,
     "    if Counter(gained) != Counter(lost):\n", "    if False:\n", _ids(C_CLAUSE, "lost-is-not-gained") | {C_PROOF_CALLED}, TC),
    ("CP4 markers are not counted (d)", CLOSING,
     "    if was != now:\n", "    if False:\n", _ids(C_CLAUSE, "a-marker-moved"), TC),
    ("CP5 an open task may stay behind (e)", CLOSING,
     "    if left:\n", "    if False:\n", _ids(C_CLAUSE, "nothing-moved"), TC),
    ("CP6 a done task may move (f)", CLOSING,
     "    if _done_lines(arc_before) != _done_lines(arc_after):\n", "    if False:\n",
     _ids(C_CLAUSE, "a-done-task-moved"), TC),
    # the exit story (one row: each reruns the whole scenario)
    ("CX1 close runs on any branch (the exit story)", LIFECYCLE,
     "    if meta.branch != branch:\n        raise ArcCommandRefusal(", "    if False:\n        raise ArcCommandRefusal(",
     {X_CLOSE}, TX),
    # AB-D23 — one row per part of the rule; predicted before their first run. (2) is the
    # branch-only witness, the fetched close on alpha itself the status-only one. Since T-154 (a) the
    # rule is `arcs/elsewhere.py`'s and `close` and `bind` ask it too, so a drift in the rule reddens
    # their fixtures as well — MO3 most of all: every close on main then meets alpha's older record.
    ("MO1 only the status is compared", ELSEWHERE,
     "    return (theirs.status, theirs.branch) != (ours.status, ours.branch)\n",
     "    return theirs.status != ours.status\n", {MO_BOUND, NC_BOUND, NB_REFUSED}, TX),
    ("MO2 only the branch is compared", ELSEWHERE,
     "    return (theirs.status, theirs.branch) != (ours.status, ours.branch)\n",
     "    return theirs.branch != ours.branch\n", {MO_FETCHED}, TX),
    ("MO3 the ancestor test is inverted", ELSEWHERE,
     '    return last is None or not git.contains(last, "HEAD")\n', '    return last is None or git.contains(last, "HEAD")\n',
     # Re-derived at AB-D24: an older differing record that the inverted test lets through is then a
     # LEFTOVER by its text, so the controls stay green; only real news goes unseen.
     MO_REFUSED | NC_REFUSED | {NB_REFUSED}, TX),
    ("MO4 a record that differs in nothing is news too", ELSEWHERE,
     "              if _moves_the_arc(theirs, meta) and _is_news(git, ref, arc_file)]\n",
     "              if _is_news(git, ref, arc_file)]\n", MO_FIELDS, TX),
    # MO5 (the ref's tip asked about, not the record's last change) retired from this file at AB-D24:
    # the busy sibling it reddened is a leftover by its text now. The distinction is EL5's, whose
    # witness is HEAD's own undo.
    ("MO6 the handoff never asks", SCHEMA2,
     "        _refuse_an_arc_moved_on_elsewhere(git, arc, meta, arc_file)\n", "        pass\n", MO_REFUSED, TX),
    # T-154 (a) — predicted before their first run
    ("MO7 close never asks", LIFECYCLE,
     "    _refuse_closing_an_arc_moved_on_elsewhere(name, _news_elsewhere(here, arc_file, meta))\n", "", NC_REFUSED, TX),
    ("MO8 bind never asks", LIFECYCLE,
     "    _refuse_binding_an_arc_moved_on_elsewhere(name, _news_elsewhere(here, arc_file, meta))\n", "", {NB_REFUSED}, TX),
    ("MO9 bind asks before it answers `unchanged`", LIFECYCLE,
     "    if meta.branch == branch:\n",
     "    _refuse_binding_an_arc_moved_on_elsewhere(name, _news_elsewhere(here, arc_file, meta))\n    if meta.branch == branch:\n",
     {NB_UNCHANGED}, TX),
    ("MO10 the handoff's refusal names no other remedy", SCHEMA2,
     " {leftover(news)} ({NOT_FETCHED}.)", " ({NOT_FETCHED}.)", {MO_CLOSED}, TX),
    ("MO11 close's refusal names no other remedy", LIFECYCLE,
     'or bound to the branch to close it on. {elsewhere.leftover(news)} "', 'or bound to the branch to close it on. "',
     {NC_CLOSED}, TX),
    ("MO12 bind's refusal names no other remedy", LIFECYCLE,
     "`status: open`). {elsewhere.leftover(news)} ({NOT_FETCHED}.)", "`status: open`). ({NOT_FETCHED}.)",
     {NB_REFUSED}, TX),
    # step 2.1 slice A — the arc's summary (test_resume_arc.py); predicted before their first run
    ("RA1 the newest entry is the last by NAME", STEPS,
     "    newest = sessions / max(entries)[1]\n", "    newest = sessions / max(name for _, name in entries)\n",
     {RA_SUMMARY, RA_BROKEN}, TR),
    # Re-derived 2026-12-09 (finding 1): under an arc the entry's own Next is no longer shown, so the arc
    # summary went green; the no-arc entry gained a Gotchas section, which a Next run on to the end shows.
    ("RA2 Next runs on to the end of the entry", STEPS,
     '        if line.startswith("### "):\n            break\n        section.append(line)\n', "        section.append(line)\n",
     {"test_without_an_arc_the_steps_of_arc_roles_are_skipped_whole_and_next_is_the_no_arc_entrys"}, TR),
    ("RA3 an arc role's step is not skipped when no arc is named", STEPS,
     '    return (ctx.register.get(step.role) or {}).get("scope") == "arc"\n', "    return False\n", RA_NO_ARC, TR),
    ("RA4 an arc's Next is read from the sessions outside any arc", RESUME_CLI,
     "                  sessions=root / arc_sessions_folder(register, arc), arc_on_ref=on_ref, loaded_from=loaded)\n",
     "                  sessions=root / shared_sessions_folder(register), arc_on_ref=on_ref, loaded_from=loaded)\n",
     {RA_SUMMARY, RA_FLAG, RA_NO_ENTRY, RA_BROKEN}, TR),
    ("RA5 an entry that cannot be read takes the summary down", STEPS,
     "    except (EntryError, UnicodeDecodeError) as exc:\n", "    except UnicodeDecodeError as exc:\n", {RA_BROKEN}, TR),
    # Re-derived at slice B: an arc that is not here is no longer this guard's — it goes to the refs.
    # ...and at slice C the record is always read (the first line needs it): the drift left is the
    # refusal turning into a crash.
    ("RA6 a record that cannot be read is not refused in the summary's words", RESUME_CLI,
     "    except (ArcError, UnicodeDecodeError) as exc:\n        raise ArcSummaryRefusal(",
     "    except UnicodeDecodeError as exc:\n        raise ArcSummaryRefusal(", {RA_UNREADABLE}, TR),
    ("RA7 two arc names: the positional one wins silently", RESUME_CLI,
     "and args.arc_name != args.arc:\n", "and False:\n", {RA_TWO}, TR),
    ("RA8 --arc is not looked at for the summary", RESUME_CLI,
     "    return args.arc_name if args.arc_name is not None else args.arc\n", "    return args.arc_name\n", {RA_FLAG}, TR),
    ("RA9 a schema-2 file is joined to the project root", RESUME_CLI,
     "    root = register_root(roots, register)\n", "    root = roots.project\n",
     {RA_SUMMARY, RA_FLAG, RA_NO_ENTRY, RA_BROKEN, RA_ABSENT, RA_UNREADABLE} | RA_NO_ARC, TR),
    ("RA10 any numbered file is an entry", STEPS,
     'if name.endswith(".md") and number_of(name)]', "if number_of(name)]",
     {RA_SUMMARY, RA_BROKEN}, TR),
    # step 2.1 slice B — an arc read from its ref (test_resume_arc_ref.py); predicted before their first run
    ("RB1 any ref that holds the arc is read as its branch", ARCREF,
     "    own = [(ref, meta) for ref, meta in records if names_branch(ref, meta.branch)]\n", "    own = list(records)\n",
     {RB_COPY}, TF),
    ("RB2 a remote-tracking copy counts beside the local branch", ARCREF,
     "    chosen = local or own\n", "    chosen = own\n", {RB_LOCAL}, TF),
    ("RB3 of several refs the first is read", ARCREF,
     "    if len(chosen) == 1:\n", "    if chosen:\n", {RB_TWO}, TF),
    ("RB4 a remote-tracking copy is not the branch", ARCREF,
     '    return ref.startswith("refs/remotes/") and len(parts) == 4 and parts[3] == branch\n', "    return False\n",
     {RB_REMOTE}, TF),
    ("RB5 shared regions are read from the ref too", STEPS,
     '    if ctx.arc_on_ref is not None and role.get("scope") == "arc":\n', "    if ctx.arc_on_ref is not None:\n",
     {RB_READ}, TF),
    ("RB6 the refs are asked even when the arc is in the working tree", RESUME_CLI,
     "    if arc_file.is_file():\n        meta = _record(fileio.read_text,", "    if False:\n        meta = _record(fileio.read_text,",
     {RB_HERE}, TF),
    ("RB7 the summary does not say it was read from a ref", RESUME_CLI,
     "    if ctx.arc_on_ref is not None:\n        lines.append(", "    if False:\n        lines.append(",
     {RB_READ, RB_REMOTE, RB_LOCAL}, TF),
    ("RB8 the working tree's entries are listed, not the ref's", STEPS,
     "    names = on_ref.files_in(sessions) if on_ref is not None else _files_in(sessions)\n",
     "    names = _files_in(sessions)\n", {RB_READ, RB_REMOTE, RB_LOCAL, RB_BROKEN}, TF),
    # step 2.1 slice C — which arc, and where this checkout stands (test_resume_arc_where.py);
    # predicted before their first run
    ("RC1 a closed arc is described like an open one", ARCWHERE,
     '    if meta.status != "open":\n', "    if False:\n", {RC_CLOSED}, TW),
    ("RC2 the arc's own branch is not recognised", ARCWHERE,
     "    if branch == meta.branch:\n", "    if False:\n", {RC_ON}, TW),
    ("RC3 a detached HEAD is described as a branch", ARCWHERE,
     "    if branch is None:\n", "    if False:\n", {RC_DETACHED}, TW),
    ("RC4 nothing warns of commits left behind", ARCWHERE,
     "    return [here] + _commits_left_behind(git, meta.branch)\n", "    return [here]\n", RC_WARNED, TW),
    ("RC5 every branch is counted, not the arc's", ARCWHERE,
     "        if not names_branch(ref, branch):\n            continue\n", "", {RC_NOT}, TW),
    ("RC6 the commits are counted the wrong way round", ARCWHERE,
     'f"HEAD..{ref}"', 'f"{ref}..HEAD"', RC_WARNED, TW),
    ("RC7 a branch with nothing to leave behind warns too", ARCWHERE,
     "        if count:\n", "        if True:\n", {RC_OTHER, RC_NOT, RC_REMOTE}, TW),
    ("RC8 one commit is said as `1 commits`", ARCWHERE,
     'commits = "1 commit" if count == 1 else f"{count} commits"', 'commits = f"{count} commits"',
     {RC_REMOTE, RC_DETACHED, RC_REF}, TW),
    ("RC9 the summary does not open with the arc", RESUME_CLI,
     "    lines = list(ctx.header)\n", "    lines = []\n", RC_ALL, TW),
    # step 2.2 slice A — the open-arc list (test_resume_arcs_view.py); predicted before their first run
    ("AV1 closed arcs are listed", ARCVIEWS,
     '        if row.shown.meta.status != "open":\n            continue\n', "",
     {AV_LIST, AV_NODEFAULT, AV_NONE, AV_BOUNDARY, AV_DISAGREE}, TV),
    ("AV2 ahead is counted the wrong way round", ARCVIEWS,
     'f"{default}..{ref}"', 'f"{ref}..{default}"', {AV_LIST, AV_ONE, AV_REMOTE, AV_BOUNDARY}, TV),
    ("AV3 a remote-tracking copy of the branch is not looked for", ARCVIEWS,
     "    return next((ref for ref in refs if names_branch(ref, branch)), None)\n", "    return None\n", {AV_REMOTE}, TV),
    ("AV4 the list is printed in an arc's own summary", STEPS,
     '    return step.kind == "arcs" and ctx.arc is not None\n', "    return False\n", {AV_NAMED}, TV),
    ("AV5 any difference between two records is a disagreement", ARCVIEWS,
     "                 if (other.meta.status, other.meta.branch) != (shown.status, shown.branch)\n",
     "                 if other.meta != shown\n", {AV_BOUNDARY}, TV),
    ("AV6 a disagreement is not flagged", ARCVIEWS,
     "        lines.extend(_disagreement(row))\n", "", {AV_DISAGREE}, TV),
    ("AV7 an unreadable record is not said", ARCVIEWS,
     "for item in scan.unreadable)", "for item in ())", {AV_UNREADABLE}, TV),
    ("AV8 a schema-1 register is asked for its arcs", STEPS,
     '    if getattr(ctx.register, "version", 1) != 2:\n        return ""\n    from .arcviews import open_arc_lines',
     "    from .arcviews import open_arc_lines", {AV_SCHEMA1}, TV),
    ("AV9 a branch with no local copy is not said to be one", ARCVIEWS,
     '("" if ref.startswith(HEADS) else " (no local branch)")', '""', {AV_REMOTE}, TV),
    # Re-anchored at step 3.4 slice C: the phrase moved into `_state`, where an external root also says the count.
    ("AV10 a merged branch is said as 0 ahead", ARCVIEWS,
     "    if ahead == 0 and refs_hold_arcs:\n", "    if False:\n",
     {AV_LIST, AV_BOUNDARY}, TV),
    # step 2.2 slice B — recent sessions (test_resume_recent_sessions.py); predicted before their first run
    ("SV1 the oldest entries come first", ARCVIEWS,
     "    entries.sort(key=lambda entry: entry.written, reverse=True)\n", "    entries.sort(key=lambda entry: entry.written)\n",
     {RS_ALL, RS_COUNT, RS_DEFAULT, RS_NUMBER, RS_ONELINE, RS_BROKEN, RS_WT, RS_OWN, RS_ONCE}, TS),
    # Re-anchored at step 3.4 slice C: the choice of a ref moved into `_ref_holding_its_entries`.
    ("SV2 no arc is read from its branch", ARCVIEWS,
     '    return _branch_ref(refs, meta.branch) if meta.status == "open" and meta.branch != current else None\n',
     "    return None\n", {RS_ALL, RS_COUNT, RS_DEFAULT, RS_NUMBER, RS_BROKEN, RS_WT, RS_OWN, RS_ONCE}, TS),
    ("SV3 a closed arc is read from its branch too", ARCVIEWS,
     'if meta.status == "open" and meta.branch != current else None', "if meta.branch != current else None",
     {RS_CLOSED}, TS),
    ("SV4 a source's newest entries are its last by NAME", ARCVIEWS,
     "((number_of(name), name) for name in names", "((name, name) for name in names", {RS_NUMBER}, TS),
    ("SV5 a summary keeps its line breaks", ARCVIEWS,
     "{' '.join(entry.summary.split())}", "{entry.summary.strip()}", {RS_ONELINE}, TS),
    ("SV6 an entry that cannot be read is dropped without a word", ARCVIEWS,
     "for entry in entries[:count]] + unreadable\n", "for entry in entries[:count]]\n", {RS_BROKEN}, TS),
    ("SV7 count is applied to each source only", ARCVIEWS,
     "for entry in entries[:count]] + unreadable\n", "for entry in entries] + unreadable\n",
     {RS_COUNT, RS_DEFAULT, RS_NUMBER, RS_OWN, RS_ONCE}, TS),
    ("SV8 each view scans the refs for itself", ARCVIEWS,
     '    if "arcs" not in memo:\n', "    if True:\n", {RS_ONCE}, TS),
    ("SV9 a schema-1 register is asked for its entries", STEPS,
     '    if getattr(ctx.register, "version", 1) != 2:\n        return ""\n    from .arcviews import DEFAULT_RECENT',
     "    from .arcviews import DEFAULT_RECENT", {RS_SCHEMA1}, TS),
    ("SV10 the default count is not five", ARCVIEWS,
     "DEFAULT_RECENT = 5\n", "DEFAULT_RECENT = 3\n", {RS_DEFAULT}, TS),
    ("SV11 the checked-out arc is read from its ref", ARCVIEWS,
     'if meta.status == "open" and meta.branch != current else None', 'if meta.status == "open" else None',
     {RS_UNCOMMITTED}, TS),
    # step 2.3 — the counting steps' wiring (test_resume_count_steps.py); predicted before their first run
    ("CS1 an arc's count is not skipped when no arc is named", STEPS,
     '    if step.kind not in ("region", "open_tasks") or not step.role or ctx.arc is not None:\n',
     '    if step.kind != "region" or not step.role or ctx.arc is not None:\n', {CS_NO_ARC}, TCS),
    ("CS2 an absent block is counted as an empty one", STEPS,
     "        return locate(role, text).interior\n    except LocatorError:\n        return None\n",
     '        return locate(role, text).interior\n    except LocatorError:\n        return ""\n',
     {CS_ABSENT, CS_ARC_PREFIX}, TCS),
    ("CS3 a checkoff role is located like a block", STEPS,
     '    if text is None or role["locator"]["type"] == "checklist":\n', "    if text is None:\n", {CS_CHECKOFF}, TCS),
    ("CS4 an append role counts its whole file", STEPS,
     "        return locate(role, text).interior\n    except LocatorError:\n        return None\n",
     "        locate(role, text)\n        return text\n    except LocatorError:\n        return None\n",
     {CS_APPEND, CS_ZERO, CS_OPTIONS}, TCS),
    ("CS5 an arc with no task file takes the summary down", STEPS,
     "    if of_the_arc:\n        return None\n    raise StepError(", "    raise StepError(", {CS_ARC_NO_FILE}, TCS),
    ("CS6 a missing shared task file prints the fallback", STEPS,
     "    if of_the_arc:\n        return None\n", "    if True:\n        return None\n", {CS_MISSING}, TCS),
    ("CS7 an arc on a ref has its tasks read from the working tree", STEPS,
     "    if of_the_arc and ctx.arc_on_ref is not None:\n        return ctx.arc_on_ref.read(target)\n", "",
     {CS_ON_REF}, TCS),
    ("CS8 the shared task file is read from the ref too", STEPS,
     "    if of_the_arc and ctx.arc_on_ref is not None:\n        return ctx.arc_on_ref.read(target)\n",
     "    if ctx.arc_on_ref is not None:\n        return ctx.arc_on_ref.read(target)\n", {CS_SHARED_HERE}, TCS),
    ("CS9 {key} is left in the sentence of a role that has none", STEPS,
     '    if "{key}" in step.line:\n', "    if False:\n", {CS_KEY}, TCS),
    ("CS10 a role of any locator is counted", STEPS,
     '    if located_as != "checklist":\n', "    if False:\n", {CS_TYPE}, TCS),
    ("CS11 the block key is not given to the sentence", STEPS,
     '        return {"key": role["locator"]["key"]}\n', "        return {}\n",
     {CS_APPEND, CS_ZERO, CS_OPTIONS, CS_ARC, CS_ON_REF}, TCS),
    ("CK1 a marker in any tracked file is a key", STEPS,
     '        if path.endswith(".md"):\n', "        if True:\n", CK_IN_THE_DOCS, TCS),
    ("CK2 a folder that is no repository holds zero keys", STEPS,
     "    except (subprocess.CalledProcessError, FileNotFoundError):\n        return None\n    keys: Set[str] = set()",
     "    except (subprocess.CalledProcessError, FileNotFoundError):\n        return set()\n    keys: Set[str] = set()",
     {CK_NO_REPO}, TCS),
    ("CK3 every line that holds a marker is a key", STEPS,
     "            keys |= ref_keys_in(line)\n", "            keys.add(line)\n", CK_IN_THE_DOCS, TCS),
    ("CK4 git is asked twice", STEPS,
     '        hits = SubprocessGit(repo_root).grep_tracked(f"<!-- {REF_PREFIX}:")\n',
     '        SubprocessGit(repo_root).current_branch()\n'
     '        hits = SubprocessGit(repo_root).grep_tracked(f"<!-- {REF_PREFIX}:")\n', {CK_ONE}, TCS),
    ("CG1 a line is not checked when the config loads", RESUME_CONFIG,
     "        check_line(line, LINE_PLACEHOLDERS[kind])\n", "        pass\n",
     {CC_UNKNOWN, CC_NO_KEY} | _ids(CC_NO_COUNT, "open_tasks", "ref_keys"), TCS),
    ("CG2 the ref-key count may name {key}", RESUME_CONFIG,
     '"ref_keys": ("count",)}', '"ref_keys": ("count", "key")}', {CC_NO_KEY}, TCS),
    ("CG3 a task count needs no role", RESUME_CONFIG,
     '    if kind == "open_tasks" and not raw.get("role"):\n', "    if False:\n", {CC_NO_ROLE}, TCS),
    ("CG4 a counting step with no line is not told so", RESUME_CONFIG,
     "    if line is None:\n", "    if False:\n", _ids(CC_NO_LINE, "open_tasks", "ref_keys"), TCS),
    ("CG5 a line that is not text reaches the check", RESUME_CONFIG,
     "    if not isinstance(line, str):\n", "    if False:\n", _ids(CC_NOT_TEXT, "int", "list", "dict"), TCS),
    ("CG6 resume.yaml version 2 loads", RESUME_CONFIG,
     "    if version == SUPPORTED_RESUME_SCHEMA:\n", "    if version in (SUPPORTED_RESUME_SCHEMA, 2):\n",
     {CC_VERSION}, TCS),
    # step 2.3 — what is counted (test_resume_counts.py); predicted before their first run. CN12 and CN13 are
    # two of the three defects the coder's first attempt delivered; CN4 and CN5 the two its second did.
    ("CN1 a marker anywhere in a line is a key", COUNTS,
     "_REF_KEY_LINE_PATTERN.fullmatch(line.strip(_AROUND_A_MARKER))", "_REF_KEY_LINE_PATTERN.search(line)",
     CN_SHARES_ITS_LINE | CN_NEWLINE_ONLY
     | _ids(CN_OTHER_BLANKS, "form-feed-after", "vertical-tab-before", "no-break-space-after", "wide-space-before"),
     TCN),
    ("CN2 a carriage return is not set aside", COUNTS,
     '_AROUND_A_MARKER = " \\t\\r"\n', '_AROUND_A_MARKER = " \\t"\n', _ids(CN_AROUND, "carriage-return", "all-three"), TCN),
    ("CN3 a key may hold a dot", COUNTS,
     "(?P<key>[a-z0-9-]+) -->", "(?P<key>[a-z0-9.-]+) -->",
     _ids("test_a_key_outside_the_key_characters_is_not_counted", "dot"), TCN),
    ("CN4 any blank character may share the marker's line", COUNTS,
     "line.strip(_AROUND_A_MARKER)", "line.strip()",
     _ids(CN_OTHER_BLANKS, "form-feed-after", "vertical-tab-before", "no-break-space-after", "wide-space-before"), TCN),
    ("CN5 a line ends wherever Python cuts one", COUNTS,
     'text.split("\\n")', "text.splitlines()",
     CN_NEWLINE_ONLY | _ids(CN_OTHER_BLANKS, "form-feed-after", "vertical-tab-before"), TCN),
    ("CN6 a done task is counted", COUNTS,
     "task_lines(text, marks=OPEN)", "task_lines(text)",
     {"test_open_tasks_are_the_unchecked_lines_at_the_start_of_a_line", "test_text_without_a_task_line_counts_zero"}
     | _ids(CN_LOCATORS_OWN, "mixed", "none-open"), TCN),
    ("CN7 a sentence without the count is accepted", COUNTS,
     "    if COUNT not in placeholders:\n", "    if False:\n",
     {"test_a_template_without_the_count_is_refused"}
     | _ids(CN_EXACT_COUNT, "empty", "no-braces", "capital", "spaced"), TCN),
    ("CN8 the last unknown placeholder is the one named", COUNTS,
     "    for placeholder in placeholders:\n", "    for placeholder in reversed(placeholders):\n",
     {"test_the_first_unknown_placeholder_is_the_one_named"}, TCN),
    ("CN9 the sentence is a str.format template", COUNTS,
     "    return _PLACEHOLDER_PATTERN.sub(replace_placeholder, template)\n", "    return template.format(**values)\n",
     {"test_a_placeholder_with_no_value_stays_as_written"}
     | _ids(CN_NO_OTHER_BRACE, "empty-braces", "positional", "doubled", "lone-braces", "format-spec", "capital"), TCN),
    ("CN10 a filled-in value is filled again", COUNTS,
     "    return _PLACEHOLDER_PATTERN.sub(replace_placeholder, template)\n",
     "    return _PLACEHOLDER_PATTERN.sub(replace_placeholder, _PLACEHOLDER_PATTERN.sub(replace_placeholder, template))\n",
     _ids("test_a_filled_in_value_is_not_filled_again", "key-first", "count-first"), TCN),
    ("CN11 an arc's marker is a ref key", COUNTS,
     'rf"<!-- {REF_PREFIX}:(?P<key>', 'r"<!-- (?:ref|arc):(?P<key>', {"test_an_arc_marker_is_not_a_ref_key"}, TCN),
    ("CN12 the marker's spacing is free", COUNTS,
     'rf"<!-- {REF_PREFIX}:(?P<key>[a-z0-9-]+) -->"', 'rf"<!--\\s*{REF_PREFIX}:(?P<key>[a-z0-9-]+)\\s*-->"',
     _ids(CN_SPELLING, "no-spaces", "no-space-at-end", "no-space-at-start", "two-spaces-at-start", "two-spaces-at-end"),
     TCN),
    ("CN13 the placeholders a step fills are listed without commas", COUNTS,
     "{', '.join(", "{' '.join(", {"test_a_placeholder_the_step_does_not_fill_is_refused_by_name"}, TCN),
    # step 2.4 — the watch list (test_watch_list.py); predicted before their first run. WL1–WL4 are the
    # mutations of RA3, RB5, G1 and CC21, shown to reach this scenario too.
    ("WL1 an arc's watch list is asked for when no arc is named", STEPS,
     '    return (ctx.register.get(step.role) or {}).get("scope") == "arc"\n', "    return False\n",
     {W_NO_ARC} | _ids(W_TWO, "own-lists-only"), TWL),
    ("WL2 the shared watch list is read from the arc's branch", STEPS,
     '    if ctx.arc_on_ref is not None and role.get("scope") == "arc":\n', "    if ctx.arc_on_ref is not None:\n",
     {W_ELSEWHERE}, TWL),
    ("WL3 a shared watch list written against an old read is overwritten", ORCHESTRATOR,
     "    if now != base:\n", "    if False:\n", {W_STALE}, TWL),
    ("WL4 close prints the shared lists too", CLOSING,
     '            if spec.get("scope") == "arc" and (spec.get("locator") or {}).get("type") == REF_BLOCK]\n',
     '            if (spec.get("locator") or {}).get("type") == REF_BLOCK]\n', {W_CLOSE}, TWL),
    ("WL5 an arc's watch list is scaffolded under the ref prefix", LOCATOR,
     '    return ARC_PREFIX if role.get("scope") == "arc" else REF_PREFIX\n', "    return REF_PREFIX\n", {W_NEW}, TWL),
    ("WL6 an arc's handoff drops what it says of a shared list", SCHEMA2,
     '        spec = target.register[role]\n        if is_task_append(target.register, role):\n',
     '        spec = target.register[role]\n        if spec["scope"] != "arc":\n            continue\n'
     '        if is_task_append(target.register, role):\n',
     {W_BOTH, W_STALE} | _ids(W_TWO, "shared-list-too"), TWL),
    ("WL7 an arc's handoff drops what it says of the arc's own list", SCHEMA2,
     '        spec = target.register[role]\n        if is_task_append(target.register, role):\n',
     '        spec = target.register[role]\n        if spec["scope"] == "arc":\n            continue\n'
     '        if is_task_append(target.register, role):\n',
     {W_BOTH, W_ELSEWHERE, W_CLOSE} | _ids(W_TWO, "own-lists-only"), TWL),
    # the Phase 2 Exit's finding 1 — under an arc `log_next` shows the arc's Next region
    # (test_resume_arc_next.py; NX8 on test_resume_arc.py); predicted before their first run
    ("NX1 the step's role is not checked", STEPS,
     "    next_role = _require_an_arc_next_role(ctx, step.role) if step.role else None\n",
     "    next_role = ctx.register.get(step.role) if step.role else None\n", N_REFUSED, TAN),
    ("NX2 a shared role passes for an arc's Next", STEPS,
     '    if role is not None and role.get("scope") == "arc":\n        return role\n',
     "    if role is not None:\n        return role\n", N_SHARED, TAN),
    ("NX3 the role is checked only when an arc is named", STEPS,
     "    next_role = _require_an_arc_next_role(ctx, step.role) if step.role else None\n",
     "    next_role = _require_an_arc_next_role(ctx, step.role) if step.role and ctx.arc is not None else None\n",
     _ids("test_a_role_the_register_lacks_is_refused_saying_what_to_name", "no-arc")
     | _ids("test_a_role_that_is_not_arc_scoped_is_refused_saying_what_to_name", "no-arc") | {N_NONE}, TAN),
    ("NX4 the arc's Next region is not read", STEPS,
     "    return arc_next_section(heading, _role_interior(ctx, step.role, next_role).splitlines())\n",
     "    return arc_next_section(heading, [])\n", {N_HEAD, N_REF, N_WT, N_NEXT_ALONE, N_BROKEN}, TAN),
    ("NX5 the arc's Next has a reader of its own, the working tree's", STEPS,
     "_role_interior(ctx, step.role, next_role)", '_region_interior(next_role, ctx.files_root / next_role["file"])',
     {N_REF}, TAN),
    ("NX6 with no role an arc's Next is dropped without a word", STEPS,
     '        return "\\n".join([*([heading] if heading is not None else []), _next_not_shown(ctx)])\n',
     '        return "" if heading is None else heading\n', {N_NO_ROLE, N_NO_ROLE_NO_ENTRY}, TAN),
    ("NX7 with no arc named the arc's path is taken", STEPS,
     '    if ctx.arc is None:\n        return "" if newest is None else', '    if False:\n        return "" if newest is None else',
     {N_NO_ARC, N_NO_ROLE_NO_ARC}, TAN),
    ("NX8 under an arc the entry's own Next is shown too", STEPS,
     "    heading = None if newest is None else newest.heading\n",
     '    heading = None if newest is None else "\\n".join([newest.heading, *newest.own_next])\n', {RA_SUMMARY}, TR),
    ("NX9 a line of spaces is content", STEPS,
     "    while trimmed_lines and not trimmed_lines[-1].strip():\n", "    while trimmed_lines and not trimmed_lines[-1]:\n",
     {N_BLANK} | _ids(N_SECTION, "blank-region", "neither-blank", "trailing-blanks-shed-inner-kept"), TAN),
    ("NX10 every blank line of the Next is dropped", STEPS,
     "        output_lines.extend(trimmed_lines)\n", "        output_lines.extend(line for line in trimmed_lines if line.strip())\n",
     _ids(N_SECTION, "trailing-blanks-shed-inner-kept", "leading-blank-kept"), TAN),
    ("NX11 the region's lines are trimmed in place", STEPS,
     "    trimmed_lines = list(next_lines)\n", "    trimmed_lines = next_lines\n", {N_IN_PLACE}, TAN),
    ("NX12 an empty Next region still prints its title line", STEPS,
     '    if trimmed_lines:\n        output_lines.append("### Next")\n', '    if True:\n        output_lines.append("### Next")\n',
     {N_EMPTY, N_BLANK, N_FALLBACK} | _ids(N_SECTION, "empty-region", "blank-region", "neither", "neither-blank"), TAN),
    ("NX13 the refusal does not say which roles to name", STEPS,
     "role that holds an arc's Next — {_arc_scoped_roles(ctx)}.\"", "role that holds an arc's Next.\"",
     N_REFUSED, TAN),
    ("NX14 every role is offered as an arc's", STEPS,
     '    names = sorted(name for name, role in ctx.register.items() if role.get("scope") == "arc")\n',
     "    names = sorted(ctx.register)\n", N_REFUSED | {N_NO_ROLE, N_NO_ROLE_NO_ENTRY}, TAN),
    # T-154 (c) — the reader itself (test_arc_elsewhere.py); predicted before their first run
    # T-154 (b), AB-D24 — predicted before their first run
    ("EL10 a leftover is never recognised", ELSEWHERE,
     "    return [(ref, theirs) for ref, theirs in unseen if not _is_a_leftover(git.file_states(ref, arc_file), ours)]\n",
     "    return unseen\n", {EL_REBASE, EL_SQUASH, EL_TWO_MORE}, TE),
    ("EL11 a ref that undid a move is a leftover too", ELSEWHERE,
     "    return not any(state in theirs for state in later)\n", "    return True\n", {EL_UNDO}, TE),
    ("EL12 every state HEAD has held counts as later", ELSEWHERE,
     "    later = ours[:ours.index(theirs[0])]\n", "    later = ours\n", {EL_REBASE, EL_SQUASH}, TE),
    ("EL13 the commit test is dropped: the text alone decides", ELSEWHERE,
     "              if _moves_the_arc(theirs, meta) and _is_news(git, ref, arc_file)]\n    if not unseen:",
     "              if _moves_the_arc(theirs, meta)]\n    if not unseen:", {EL_OWN_UNDO, EL_TWO_MORE}, TE),
    ("EL9 the other remedy is worded as an order", ELSEWHERE,
     "That is the user's decision — ask them, and delete nothing without their confirmation.", "Delete it.",
     {EL_LEFTOVER}, TE),
    ("EL1 only the status is compared", ELSEWHERE,
     "    return (theirs.status, theirs.branch) != (ours.status, ours.branch)\n",
     "    return theirs.status != ours.status\n", {EL_BOUND, EL_UNDO, EL_ORDER, EL_TWO_MORE, EL_SAYS}, TE),
    ("EL2 only the branch is compared", ELSEWHERE,
     "    return (theirs.status, theirs.branch) != (ours.status, ours.branch)\n",
     "    return theirs.branch != ours.branch\n", {EL_CLOSED, EL_ORDER, EL_TWO_MORE, EL_SAYS, EL_LEFTOVER}, TE),
    ("EL3 the ancestor test is inverted", ELSEWHERE,
     '    return last is None or not git.contains(last, "HEAD")\n', '    return last is None or git.contains(last, "HEAD")\n',
     # Re-derived at AB-D24: EL_OLDER and EL_BUSY left — let through, they are leftovers by their text.
     {EL_CLOSED, EL_BOUND, EL_UNDO, EL_OWN_UNDO, EL_ORDER, EL_TWO_MORE, EL_SAYS, EL_LEFTOVER}, TE),
    ("EL4 a record that differs in nothing is news too", ELSEWHERE,
     "              if _moves_the_arc(theirs, meta) and _is_news(git, ref, arc_file)]\n",
     "              if _is_news(git, ref, arc_file)]\n", {EL_FIELDS, EL_TWO_MORE} | EL_TWO, TE),
    ("EL5 the ref's tip is asked about, not the record's last change", ELSEWHERE,
     "    last = git.last_commit_changing(ref, arc_file)\n", "    last = ref\n", {EL_OWN_UNDO, EL_TWO_MORE}, TE),
    ("EL6 a record that is not one is not caught", ELSEWHERE,
     "    except (UnicodeDecodeError, ArcError):\n", "    except UnicodeDecodeError:\n", EL_JUNK, TE),
    ("EL7 one cat-file per ref", ELSEWHERE,
     '    for ref, found in zip(refs, git.objects_on_refs([(ref, arc_file) for ref in refs])):\n',
     '    for ref, found in zip(refs, [git.objects_on_refs([(ref, arc_file)])[0] for ref in refs]):\n',
     EL_TWO | {EL_TWO_MORE}, TE),
    ("EL8 a remote-tracking ref keeps its full name", ELSEWHERE,
     '    for prefix in ("refs/heads/", "refs/remotes/"):\n', '    for prefix in ("refs/heads/",):\n',
     {"test_short_is_the_name_git_merge_takes[refs/remotes/origin/feat/x-origin/feat/x]"}, TE),
    # step 3.1 — `st-tracking init --external`; every set predicted before its first run
    ("XS1 git data that exists is taken", STORE_INIT,
     "    if os.path.lexists(data):\n", "    if False:\n", {XS_TWO_NAMES, XS_NEVER_TAKES}, TXI),
    ("XS2 a non-empty folder passes for an empty one", STORE_LAYOUT,
     "    return Folder(folder, FolderKind.FOREIGN, entries=entries) if entries else Folder(folder, FolderKind.EMPTY)\n",
     "    return Folder(folder, FolderKind.EMPTY)\n", {XS_FOREIGN}, TXI),
    ("XS3 git init runs on the adopt path too", STORE_INIT,
     "    if planned.runs_git_init:\n        planned.folder.mkdir", "    if True:\n        planned.folder.mkdir",
     {XS_SECOND_RUN}, TXI),
    ("XS4 the pointer is set before the store is made", STORE_INIT,   # re-anchored by row 4.7 (`made`)
     '        made = _make_the_store(planned)\n        commits = int(_git(planned.folder, "rev-list", "--count", '
     '"HEAD").strip())\n        _set_the_pointer(clone, planned)\n',
     '        _set_the_pointer(clone, planned)\n        made = _make_the_store(planned)\n        commits = '
     'int(_git(planned.folder, "rev-list", "--count", "HEAD").strip())\n',
     {XS_COMMIT_FAILS, XS_FRESH_COMMIT_FAILS}, TXI),
    ("XS5 --git-data is ignored", STORE_CLI,
     '                            git_data=_absolute(args.git_data, "--git-data"),\n',
     "                            git_data=None,\n",
     {XS_OWN_DATA, XS_OTHER_DATA, XS_TWO_NAMES, XS_NEVER_TAKES, XS_DATA_IN_FOLDER, XS_DATA_IN_PROJECT,
      "test_a_relative_path_is_a_usage_error[git-data]"}, TXI),
    ("XS6 <repo> is the work tree's own folder name", STORE_INIT,
     "        return repo_name(self.common_dir)\n", "        return self.top.name\n", {XS_LINKED}, TXI),
    ("XS7 a clone that tracks in-repo is pointed away", STORE_INIT,   # re-anchored by row 4.7: a 2nd `if registry`
     "    registry = _register_in_repo(clone, environ)\n    if registry.is_file():\n",
     "    registry = _register_in_repo(clone, environ)\n    if False:\n", {XS_IN_REPO, XS_IN_REPO_SUBFOLDER}, TXI),
    ("XS8 a folder inside the repository is taken", STORE_INIT,
     "    tree = clone.work_tree_holding(external)\n    if tree is not None:\n",
     "    tree = clone.work_tree_holding(external)\n    if False:\n",
     _ids(XS_INSIDE, "inside", "itself") | {XS_OTHER_WORKTREE}, TXI),
    ("XS9 git data that is gone passes for present", STORE_LAYOUT,
     "    if pointer is None or _exists(pointer.target):\n", "    if True:\n",   # + KEEPS_HIDDEN: row 4.7's mends
     {XS_GONE, XS_FRESH, XS_FRESH_COMMIT_FAILS, XS_FRESH_INIT_FAILS, XS_NEVER_TAKES} | XS_HIDDEN_ALL, TXI),
    ("XS10 a lost history is replaced without the flag", STORE_INIT,
     "        if not fresh:\n            raise HistoryMissing(", "        if False:\n            raise HistoryMissing(",
     {XS_GONE}, TXI),
    ("XS11 --fresh-history over a present history is taken as an adopt", STORE_INIT,
     "        if fresh:\n            raise FolderRefusal(_nothing_to_replace(folder))\n        return Decision.adopt(data)\n",
     "        return Decision.adopt(data)\n", {XS_FRESH_PRESENT}, TXI),
    ("XS12 an unborn store's files are left untracked without a word", STORE_INIT,
     "    _refuse_an_unborn_store_holding_files(folder, starter)\n", "", {XS_FRESH_COMMIT_FAILS}, TXI),   # row 4.7
    ("XS13 a fresh history commits only the .gitignore", STORE_INIT,   # re-anchored by row 4.7 (`Made`)
     "    if planned.action == FRESH_HISTORY:\n        copies, warnings = _copies_to_leave_out(planned.folder)\n"
     "        return Made(files=_commit_everything_but(copies, planned.folder), warnings=warnings)\n", "",
     {XS_FRESH, XS_FRESH_COMMIT_FAILS, XS_FRESH_INIT_FAILS} | XS_HIDDEN_ALL, TXI),
    ("XS14 an existing .gitignore is not completed", STORE_INIT,
     "    if missing:\n", "    if False:\n", {XS_FRESH}, TXI),
    ("XS15 a pointer naming another existing folder is re-pointed", STORE_INIT,
     "    if not os.path.lexists(current):\n", "    if True:\n", {XS_POINTER_ELSEWHERE}, TXI),
    ("XS16 $SESSION_TRACKING_ROOT is not warned about", STORE_INIT,
     "    if value is None or not value.strip():\n", "    if True:\n", {XS_ENV}, TXI),
    ("XS17 <repo> is always the common dir's own name", STORE_LAYOUT,
     "    if common_dir.name == DOT_GIT:\n        return common_dir.parent.name\n", "",
     _ids(XS_REPO_NAME, "clone", "spaces") | {XS_LINKED_NAME}, TXL),
    ("XS18 the data home ignores the platform", STORE_LAYOUT,
     '    if os_name == "nt":\n', "    if False:\n",
     {"test_on_windows_the_git_data_goes_under_localappdata"} | _ids(XS_FALLBACK, "unset", "empty", "whitespace"),
     TXL),
    ("XS19 the pointer reader follows a symlink", STORE_LAYOUT,
     "        st = os.lstat(dot_git)\n", "        st = os.stat(dot_git)\n",
     {"test_a_symlink_to_a_pointer_file_is_not_one"}, TXL),
    # step 3.1, second batch (after review) — predicted before their first run
    ("XS20 the dead pointer file is removed without the re-check", STORE_INIT,
     "    if read_gitdir_file(dot_git) != expected or os.path.lexists(expected.target):\n", "    if False:\n",
     _ids(XS_DEAD_POINTER, "line-changed", "target-back"), TXI),
    ("XS21 the store's first branch follows init.defaultBranch", STORE_INIT,
     '"init", "-q", "-b", "main", f"--separate-git-dir', '"init", "-q", f"--separate-git-dir', {XS_ABSENT}, TXI),
    ("XS22 --fresh-history over no store makes one", STORE_INIT,
     "        if fresh:\n            raise FolderRefusal(_nothing_to_replace(folder))\n        return Decision.create(",
     "        return Decision.create(", {"test_a_fresh_history_with_no_store_is_refused"}, TXI),
    ("XS23 the pointer never names this folder already", STORE_INIT,   # re-anchored by T-190 (`same_folder`)
     "    if same_folder(current, external):\n", "    if False:\n",
     {XS_SECOND_RUN, XS_FRESH, XS_FRESH_INIT_FAILS, XS_OWN_DATA} | XS_HIDDEN_ALL, TXI),
    ("XS24 a re-pointed clone is not told", STORE_INIT,
     "        return POINTER_REPOINTED, raw, [f\"", "        return POINTER_REPOINTED, raw, [] if True else [f\"",
     {XS_REPOINTED, XS_MOVED}, TXI),
    ("XS25 git data git will not take is adopted", STORE_INIT,
     "    if done.returncode != 0:\n        said = (done.stderr or done.stdout).strip()\n        raise GitDataRefusal(",
     "    if False:\n        said = (done.stderr or done.stdout).strip()\n        raise GitDataRefusal(",
     {"test_a_pointer_file_naming_data_git_will_not_take_is_refused"}, TXI),
    ("XS26 a non-empty folder passes for an empty one (layout)", STORE_LAYOUT,
     "    return Folder(folder, FolderKind.FOREIGN, entries=entries) if entries else Folder(folder, FolderKind.EMPTY)\n",
     "    return Folder(folder, FolderKind.EMPTY)\n",
     {"test_a_non_empty_folder_with_no_dot_git_is_foreign_and_lists_what_it_holds"}, TXL),
    ("XS27 git data that is gone passes for present (layout)", STORE_LAYOUT,
     "    if pointer is None or _exists(pointer.target):\n", "    if True:\n",
     {"test_missing_git_data_names_the_path_that_is_gone", "test_a_store_whose_data_is_gone"}, TXL),
    ("XS28 a file passes for a folder", STORE_INIT,
     "    if folder.kind is FolderKind.NOT_A_FOLDER:\n", "    if False:\n",
     {"test_a_file_where_the_folder_should_be_is_refused"}, TXI),
    ("XS29 a repository with its git data inside is taken", STORE_INIT,
     "    if folder.kind is FolderKind.REPOSITORY:\n", "    if False:\n",
     {"test_a_folder_holding_its_own_git_data_is_refused"}, TXI),
    ("XS30 a .git file that is no pointer is taken", STORE_INIT,
     "    if folder.kind is FolderKind.UNREADABLE_POINTER:\n", "    if False:\n",
     {"test_a_dot_git_file_that_is_no_pointer_is_refused"}, TXI),
    ("XS31 an unusable pointer value escapes as a setup error", STORE_INIT,
     "    except RootError as exc:\n        raise PointerRefusal(", "    except ZeroDivisionError as exc:\n        raise PointerRefusal(",
     {"test_a_pointer_value_that_cannot_be_used_is_refused"}, TXI),
    ("XS32 the project is the folder init runs from", STORE_INIT,
     "    root = Path(path_git_printed(top.stdout))\n", "    root = Path(start)\n", {XS_IN_REPO_SUBFOLDER}, TXI),
    ("XS33 --repo-root is ignored", STORE_CLI,
     "    start = Path(args.repo_root).absolute() if args.repo_root else Path.cwd()\n", "    start = Path.cwd()\n",
     {"test_repo_root_names_the_project"}, TXI),
    ("XS34 a status the CLI answers with is not documented", STORE_CLI,
     "1     ``history_missing``         the store's git data is gone (see ``--fresh-history``)\n", "",
     {"test_the_cli_documents_exactly_the_statuses_it_answers_with"}, TXI),
    ("XS35 a path option is read without AB-D11", STORE_CLI,
     "    path = interpret_root_value(raw, Path.cwd(), source=flag)\n", "    path = Path(raw).expanduser()\n",
     _ids(XS_RELATIVE, "external", "git-data"), TXI),
    ("XS36 outside a work tree is not noticed", STORE_INIT,
     "    if top is None or top.returncode != 0 or not top.stdout.strip():\n", "    if top is None:\n",
     {"test_outside_any_work_tree_is_a_usage_error"}, TXI),
    # XS37 re-anchored by row 4.7: the seeded sentence names no register; XS_FRESH's `next` names it
    ("XS37 the next step names the in-repo register", STORE_INIT,
     "    registry = Roots(clone.top, folder).registry\n", "    registry = Roots.in_repo_default(clone.top).registry\n",
     {XS_FRESH}, TXI),
    ("XS38 the folder must not exist yet", STORE_INIT,
     "        planned.folder.mkdir(parents=True, exist_ok=True)\n", "        planned.folder.mkdir(parents=True)\n",
     {XS_EMPTY, XS_FRESH, XS_FRESH_INIT_FAILS, XS_FRESH_COMMIT_FAILS} | XS_HIDDEN_ALL, TXI),
    ("XS39 adopt plans a git init", STORE_INIT,
     "        return cls(ADOPTED, git_data, runs_git_init=False, first_commit=False)\n",
     "        return cls(ADOPTED, git_data, runs_git_init=True, first_commit=False)\n",
     {XS_SECOND_RUN, XS_SECOND_CLONE, XS_OWN_DATA, XS_MOVED}, TXI),
    ("XS40 a removed pointer file is never explained", STORE_INIT,
     '    if planned.replaces is None or os.path.lexists(planned.folder / DOT_GIT):\n        return ""\n',
     '    if True:\n        return ""\n',
     {"test_a_failure_that_leaves_no_pointer_file_says_how_to_put_the_old_one_back"}, TXI),
    ("XS41 the dead pointer file is never removed", STORE_INIT,
     "    dot_git.unlink()\n", "    pass\n",
     {XS_DEAD_POINTER_REMOVED, XS_FRESH, XS_FRESH_COMMIT_FAILS, XS_FRESH_INIT_FAILS} | XS_HIDDEN_ALL, TXI),
    # step 3.1, review round — a folder whose git data is not a store's own; predicted before their first run
    # XS42 re-anchored in step 3.4 round 2: the detection moved to store/ownership.py, the refusal stayed here
    ("XS42 another repository's linked work tree is adopted", STORE_INIT,
     "    if linked is not None:\n", "    if False:\n",
     _ids(XS_LINKED_OTHER, "committed", "unborn", "unborn-fresh-history"), TXI),
    ("XS43 git data that names its own work tree is adopted", STORE_INIT,
     "    if value:\n        raise FolderRefusal(", "    if False:\n        raise FolderRefusal(", {XS_OWN_WORK_TREE}, TXI),
    # ---- step 3.4 slice A — predicted before their first run ----
    ("XH1 the stage reads the branch from the store", HANDOFF_CLI,
     "        return schema2.admitted(text, roots, register, args.arc, amend=args.amend, git=repos.project)\n",
     "        return schema2.admitted(text, roots, register, args.arc, amend=args.amend, git=repos.store)\n",   # 4.2-2
     {XH_HEAD, XH_HARVEST, XH_ON_MAIN, XH_CRASH, XH_AMEND, XH_ABORT, XH_PROMOTE_DETACHED, XH_WORKTREE}
     | XH_DETACHED | _ids(XH_PROMOTE_REFUSED, *XH_BREAKS), TXH),
    ("XH2 the promote reads the branch from the store", HANDOFF_CLI,
     "register, arc, repos.project.current_branch(), git=repos.project)",
     "register, arc, repos.store.current_branch(), git=repos.project)",
     {XH_HEAD, XH_HARVEST, XH_CRASH, XH_AMEND, XH_PROMOTE_DETACHED, XH_WORKTREE}, TXH),
    ("XH3 AB-D23 is asked under an external root", SCHEMA2,
     "    if not roots.is_external:\n        _refuse_an_arc_moved_on_elsewhere(",
     "    if True:\n        _refuse_an_arc_moved_on_elsewhere(",
     XH_ARC_STAGES | {XH_WORKTREE, XH_D23_SKIPPED}, TXH),
    ("XH4 last_handoff_head is the store's HEAD", SCHEMA2,
     "    head = (git if project_git is None else project_git).head()\n", "    head = git.head()\n",
     {XH_HEAD, XH_HARVEST, XH_WORKTREE}, TXH),
    ("XH5 the run's commit is looked for in the project", HANDOFF_CLI,
     "    entry = schema2.committed_entry(repos.store, handle)\n",
     "    entry = schema2.committed_entry(repos.project, handle)\n", {XH_CRASH}, TXH),
    ("XH6 the clean-tree precondition asks the project", SCHEMA2,
     "    refusal = _refusal_to_start(git, target, payload)\n    if refusal:\n        return _fail(run_dir, refusal, "
     "verify_ok=False, edits=[], rolled_back=False)\n\n    try:\n        number = next_number(target)",
     "    refusal = _refusal_to_start(project_git or git, target, payload)\n    if refusal:\n        return "
     "_fail(run_dir, refusal, verify_ok=False, edits=[], rolled_back=False)\n\n    try:\n        number = "
     "next_number(target)",
     {XH_NO_ARC, XH_HEAD, XH_HARVEST, XH_CRASH, XH_DIRTY, XH_REJECTED, XH_AMEND, XH_WORKTREE, XH_OTHER_WORKTREE}, TXH),
    ("XH7 the handoff's files are added in the project", SCHEMA2,
     "        git.add(commit_paths)\n", "        (project_git or git).add(commit_paths)\n",
     {XH_NO_ARC, XH_HEAD, XH_HARVEST, XH_CRASH, XH_REJECTED, XH_AMEND, XH_WORKTREE, XH_OTHER_WORKTREE}, TXH),
    ("XH8 the handoff commits in the project", SCHEMA2,
     "        git.commit(_commit_message(entry.handle, entry.title, handle))\n",
     "        (project_git or git).commit(_commit_message(entry.handle, entry.title, handle))\n",
     {XH_NO_ARC, XH_HEAD, XH_HARVEST, XH_CRASH, XH_AMEND, XH_WORKTREE, XH_OTHER_WORKTREE}, TXH),
    ("XH9 the rollback restores the project", SCHEMA2,
     "_roll_back(git, commit_paths if staged else known, created)",
     "_roll_back(project_git or git, commit_paths if staged else known, created)", {XH_REJECTED}, TXH),
    ("XH10 the run directories stay under an external store", RUNLOG,
     "    if not roots.is_external:\n        return roots.handoff_runs\n",
     "    if True:\n        return roots.handoff_runs\n",
     {XH_NO_ARC, XH_HEAD, XH_AMEND, XH_ABORT, XH_WORKTREE, XH_OTHER_WORKTREE, XH_RUNS, XH_RUNS_WORKTREE,
      XH_RUNS_NO_CLONE} | _ids(XH_PROMOTE_REFUSED, "folder-gone"), TXH),
    ("XH11 is_external inverted", ROOTS,   # re-anchored by T-190 (`is_external` asks `roots.relative_parts`)
     "        return relative_parts(self.tracking, self.project) is None\n",
     "        return relative_parts(self.tracking, self.project) is not None\n",
     (XH_EVERY - {XH_ON_MAIN} - XH_DETACHED) | XH_ROUND_2, TXH),
    ("XH12 st-handoff never asks whether a register it read sits in a usable store", HANDOFF_CLI,
     "        check_v1_register_fits(roots, register)\n        # Schema 2 at any root; schema 1 only at the in-repo "
     "default by now, where it asks nothing.\n        check_usable_store(roots)\n",
     "        check_v1_register_fits(roots, register)\n",
     _ids(XH_STAGE_REFUSED, "git-data-gone", "not-a-store", "store-detached")
     | _ids(XH_PROMOTE_REFUSED, "git-data-gone", "not-a-store", "store-detached") | XH_ROUND_2, TXH),
    ("XH13 a register that cannot be read is reported before the store is asked", HANDOFF_CLI,
     "    except RegistryError:\n        check_usable_store(roots)\n        raise\n", "    except RegistryError:\n        raise\n",
     _ids(XH_STAGE_REFUSED, "folder-gone") | _ids(XH_PROMOTE_REFUSED, "folder-gone"), TXH),
    ("XH14 a folder that is not there passes for no store", STORE_USABLE,
     "    elif folder.kind == FolderKind.ABSENT:\n        return _build_stale_pointer_reason(folder.path, source)\n", "",
     SU_STALE | {SU_IN_REPO}, TSU),
    ("XH15 git data gone passes for a store (the sentence)", STORE_USABLE,
     "        return history_missing_message(folder.path, folder.pointer.target)\n", "        return None\n",
     {"test_git_data_gone_is_step_3_2s_sentence_word_for_word"}, TSU),
    ("XH16 git data gone passes for a store (the handoff)", STORE_USABLE,
     "        return history_missing_message(folder.path, folder.pointer.target)\n", "        return None\n",
     _ids(XH_STAGE_REFUSED, "git-data-gone") | _ids(XH_PROMOTE_REFUSED, "git-data-gone"), TXH),
    ("XH17 a folder that is no store passes", STORE_USABLE,
     "        return _build_not_a_store_reason(folder.path, source, folder.kind)\n", "        return None\n",
     SU_NO_STORE, TSU),
    ("XH18 a store whose git data is there is refused", STORE_USABLE,
     "    if folder.kind == FolderKind.STORE:\n        return None\n", "    if False:\n        return None\n",
     {"test_a_store_whose_git_data_is_there_has_no_reason_to_refuse", "test_a_usable_external_store_passes",
      SU_DETACHED, SU_UNTAKEN}, TSU),
    ("XH19 a store on a detached HEAD passes", STORE_USABLE,
     "    if answer.returncode == 0:\n        return None\n", "    if answer.returncode in (0, DETACHED):\n        return None\n",
     {SU_DETACHED}, TSU),
    ("XH20 a store on a detached HEAD takes a handoff", STORE_USABLE,
     "    if answer.returncode == 0:\n        return None\n", "    if answer.returncode in (0, DETACHED):\n        return None\n",
     _ids(XH_STAGE_REFUSED, "store-detached") | _ids(XH_PROMOTE_REFUSED, "store-detached"), TXH),
    ("XH21 git data git will not take passes", STORE_USABLE,
     "    said = on_one_line(answer.stderr or answer.stdout)",  # re-anchored at T-175 (git's words are folded there)
     "    return None\n    said = on_one_line(answer.stderr or answer.stdout)",
     {SU_UNTAKEN}, TSU),
    # XH22 and XH31 re-anchored at step 3.2: the chain moved into `store_finding` (same drifts, same red sets).
    ("XH22 an in-repo root is asked whether it is a store", STORE_USABLE,
     "    if not roots.is_external:\n        return None\n", "", {SU_IN_REPO}, TSU),
    ("XH23 an in-repo root runs git to find its runs folder", RUNLOG,
     "    if not roots.is_external:\n        return roots.handoff_runs\n",
     "    read_git_common_dir(roots.project)\n    if not roots.is_external:\n        return roots.handoff_runs\n",
     {XH_RUNS_NO_GIT}, TXH),
    ("XH24 a worktree's own git dir, not the clone's common dir", ROOTS,
     '["git", "rev-parse", "--git-common-dir"],', '["git", "rev-parse", "--git-dir"],',
     {XH_WORKTREE, XH_OTHER_WORKTREE, XH_RUNS_WORKTREE}, TXH),
    ("XH25 an in-repo root gets a second adapter", HANDOFF_CLI,
     "SubprocessGit(roots.tracking) if roots.is_external else project)", "SubprocessGit(roots.tracking) if True else project)",
     {XH_SAME_ADAPTER}, TXH),
    ("XH26 AB-D23 is skipped in-repo too", SCHEMA2,
     "    if not roots.is_external:\n        _refuse_an_arc_moved_on_elsewhere(",
     "    if False:\n        _refuse_an_arc_moved_on_elsewhere(", {XH_D23_ASKED}, TXH),
    ("XH27 the amend's transaction is handed the project's adapter", HANDOFF_CLI,
     "schema2.amend(target, payload, git=repos.store,", "schema2.amend(target, payload, git=repos.project,",
     {XH_AMEND}, TXH),
    # ---- step 3.4 round 2 — predicted before their first run ----
    ("XS44 the shared detection never sees a linked work tree (init)", STORE_OWNERSHIP,
     "    if git_dir is None or common_dir is None or git_dir == common_dir:\n", "    if True:\n",
     _ids(XS_LINKED_OTHER, "committed", "unborn", "unborn-fresh-history"), TXI),
    ("XS45 the shared detection never sees core.worktree (init)", STORE_OWNERSHIP,
     "    return value if value else None\n", "    return None\n", {XS_OWN_WORK_TREE}, TXI),
    ("XH28 the shared detection never sees a linked work tree (handoff)", STORE_OWNERSHIP,
     "    if git_dir is None or common_dir is None or git_dir == common_dir:\n", "    if True:\n",
     XH_LINKED_ELSEWHERE, TXH),
    ("XH29 the shared detection never sees core.worktree (handoff)", STORE_OWNERSHIP,
     "    return value if value else None\n", "    return None\n", {XH_OWN_WORK_TREE}, TXH),
    ("XH30 the usable-store check never asks whose git data it is", STORE_USABLE,
     "              or _foreign_git_data_reason(roots.tracking, source)\n", "", XH_LINKED_ELSEWHERE | {XH_OWN_WORK_TREE},
     TXH),
    ("XH31 a root inside another work tree is told to run init", STORE_USABLE,
     "    another_work_tree = _another_work_tree_reason(roots, source)\n", "    another_work_tree = None\n",
     {XH_ANOTHER_WORK_TREE}, TXH),
    # ---- step 3.4 slice B: st-arc against an external store — predicted before their first run ----
    # the PROJECT's calls, each handed the store's adapter (TXA's fixtures make the two answer differently)
    ("XA1 the new branch is created in the store", LIFECYCLE,
     "    came_from = _where(here.project)\n    _create_branch(here.project, plan, undo)\n",
     "    came_from = _where(here.project)\n    _create_branch(here.store, plan, undo)\n",
     XA_STARTS_IN_PLACE | XA_UNDO_START, TXA),
    ("XA2 the checkout switched is the store", LIFECYCLE,
     "    here.project.switch(plan.branch)\n", "    here.store.switch(plan.branch)\n",
     XA_STARTS_IN_PLACE | XA_UNDO_START, TXA),
    ("XA3 the worktree is added from the store", LIFECYCLE,
     "    here.project.add_worktree(path, plan.branch)\n", "    here.store.add_worktree(path, plan.branch)\n",
     {XA_WORKTREE, XA_UNDO_WORKTREE, XA_KEY_AGAIN, XB_ENV_WORKTREE}, TXA),
    ("XA4 the switch back (or to the detached commit) is asked of the store", LIFECYCLE,
     "lambda: _return_to(here.project, came_from))", "lambda: _return_to(here.store, came_from))", XA_UNDO_START, TXA),
    ("XA5 the worktree is removed through the store", LIFECYCLE,
     "lambda: _remove_worktree_if_there(here.project, path))", "lambda: _remove_worktree_if_there(here.store, path))",
     {XA_UNDO_WORKTREE, XA_KEY_AGAIN}, TXA),
    ("XA6 the undo of the project's new branch is dropped", LIFECYCLE,
     '    undo.push(f"delete the branch {plan.branch}", lambda: _delete_if_unmoved(git, plan.branch, plan.point.commit))\n',
     "", XA_UNDO_START | {XA_UNDO_WORKTREE, XA_KEY_AGAIN}, TXA),
    ("XA7 the undo of the project's switch is dropped", LIFECYCLE,
     '    undo.push(f"switch back to {came_from[1]}", lambda: _return_to(here.project, came_from))\n', "",
     XA_UNDO_START, TXA),
    ("XA8 the branch point is read from the store", LIFECYCLE,
     "    point = branch_point(here.project, from_ref)\n", "    point = branch_point(here.store, from_ref)\n",
     XA_STARTS_IN_PLACE | XA_UNDO_START | {XA_WORKTREE, XA_UNDO_WORKTREE, XA_KEY_AGAIN, XA_PROJECT_DIRTY,
                                           XB_ENV_WORKTREE, XB_PROJECT_BRANCH, XB_UNBORN_START}, TXA),
    ("XA9 the old branch's missing commits are counted in the store", LIFECYCLE,
     "    _refuse_an_unmerged_branch(here.project, here.roots, name, meta.branch, branch)\n",  # re-anchored at T-175
     "    _refuse_an_unmerged_branch(here.store, here.roots, name, meta.branch, branch)\n", {XA_BIND_UNMERGED}, TXA),
    ("XA10 the changes in the way of an in-place start are the store's", LIFECYCLE,
     "        _refuse_tracked_changes(here.project)\n", "        _refuse_tracked_changes(here.store)\n",
     {XA_PROJECT_DIRTY, XA_STORE_DIRTY}, TXA),
    # Re-anchored at round 3: adopt asks "the current branch, which has a commit" in ONE call (G7), so XA11 also
    # carries XB7's question (is the branch unborn); XB7 retired.
    ("XA11 adopt asks the store for its current branch and whether it has a commit", LIFECYCLE,
     '    branch = _current_branch_with_a_commit(here.project, "adopt")\n',
     '    branch = _current_branch_with_a_commit(here.store, "adopt")\n',
     {XA_ADOPT, XA_CLOSE, XA_LIST, XA_UNDO_CLOSE, XA_D23_SKIP_CLOSE, XA_BIND_UNMERGED, XB_UNBORN_ADOPT} | XB_DIRTY_CLOSE,
     TXA),
    ("XA12 close runs on the store's current branch", LIFECYCLE,
     "    branch = _branch_to_close_on(here.project)\n", "    branch = _branch_to_close_on(here.store)\n",
     {XA_CLOSE, XA_UNDO_CLOSE, XA_D23_SKIP_CLOSE} | XB_DIRTY_CLOSE, TXA),
    ("XA13 list says which branches exist from the store", ARC_CLI,
     "    local = [ref[len(HEADS):] for ref in here.project.branch_refs() if ref.startswith(HEADS)]\n",
     "    local = [ref[len(HEADS):] for ref in here.store.branch_refs() if ref.startswith(HEADS)]\n", {XA_LIST}, TXA),
    ("XA14 last_handoff_head is the store's HEAD", LIFECYCLE,
     "last_handoff_head=there.project.head())", "last_handoff_head=there.store.head())",
     {XA_START, XA_WORKTREE, XA_HANDOFF, XA_STORE_DIRTY, XB_ENV_WORKTREE}, TXA),
    # the STORE's calls, each handed the project's adapter
    ("XA15 bind asks the project whether the arc is committed", LIFECYCLE,
     "def _require_committed_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:\n"
     "    if here.store.is_committed(arc_file):\n",
     "def _require_committed_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:\n"
     "    if here.project.is_committed(arc_file):\n",
     {XA_BIND, XA_UNDO_BIND, XA_D23_SKIP_BIND, XA_BIND_UNMERGED} | XB_UNCOMMITTED_BIND | XB_DIRTY_BIND, TXA),
    ("XA16 close asks the project whether the arc is committed", LIFECYCLE,
     "def _require_the_arc_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:\n"
     "    if here.store.is_committed(arc_file):\n",
     "def _require_the_arc_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:\n"
     "    if here.project.is_committed(arc_file):\n",
     {XA_CLOSE, XA_UNDO_CLOSE, XA_D23_SKIP_CLOSE} | XB_UNCOMMITTED_CLOSE | XB_DIRTY_CLOSE, TXA),
    ("XA17 bind's clean check asks the project", LIFECYCLE,
     "    _require_unchanged(here.store, arc_file)\n", "    _require_unchanged(here.project, arc_file)\n",
     {XA_BIND, XA_UNDO_BIND, XA_D23_SKIP_BIND, XA_BIND_UNMERGED} | XB_DIRTY_BIND, TXA),
    ("XA18 close's clean check asks the project", LIFECYCLE,
     "    _require_clean_to_close(here.store, [arc_file])\n", "    _require_clean_to_close(here.project, [arc_file])\n",
     {XA_CLOSE, XA_UNDO_CLOSE, XA_D23_SKIP_CLOSE} | XB_DIRTY_CLOSE, TXA),
    ("XA19 the new files are staged in the project", LIFECYCLE,
     "    checkout.store.stage(paths)\n", "    checkout.project.stage(paths)\n",
     XA_STARTS_IN_PLACE | XA_ADOPTS | XA_UNDO_START | {XA_WORKTREE, XA_UNDO_WORKTREE, XB_ENV_WORKTREE, XB_UNDO_ADOPT},
     TXA),
    ("XA20 the new files are committed in the project", LIFECYCLE,
     "    checkout.store.commit_paths(message, paths)\n", "    checkout.project.commit_paths(message, paths)\n",
     XA_STARTS_IN_PLACE | XA_ADOPTS | XA_UNDO_START | {XA_WORKTREE, XA_UNDO_WORKTREE, XB_ENV_WORKTREE, XB_UNDO_ADOPT},
     TXA),
    ("XA21 the new files are unstaged in the project", LIFECYCLE,
     'lambda: checkout.store.unstage_new(paths))', 'lambda: checkout.project.unstage_new(paths))',
     XA_UNDO_START | {XA_UNDO_WORKTREE, XB_UNDO_ADOPT}, TXA),
    ("XA22 a rejected bind is restored in the project", LIFECYCLE,
     "lambda: checkout.store.restore_head([path]))", "lambda: checkout.project.restore_head([path]))",
     {XA_UNDO_BIND}, TXA),
    ("XA23 a rejected close is restored in the project", LIFECYCLE,
     "lambda: here.store.restore_head(written))", "lambda: here.project.restore_head(written))", {XA_UNDO_CLOSE}, TXA),
    ("XA24 start and adopt report the project's HEAD as their commit", LIFECYCLE,
     "    checkout.store.commit_paths(message, paths)\n    return checkout.store.head()\n",
     "    checkout.store.commit_paths(message, paths)\n    return checkout.project.head()\n",
     {XA_START, XA_WORKTREE, XA_ADOPT, XA_STORE_DIRTY, XB_STORE_BRANCH, XB_ENV_WORKTREE}, TXA),
    ("XA25 bind reports the project's HEAD as its commit", LIFECYCLE,
     "    checkout.store.commit_paths(message, [path])\n    return checkout.store.head()\n",
     "    checkout.store.commit_paths(message, [path])\n    return checkout.project.head()\n",
     {XA_BIND, XA_D23_SKIP_BIND}, TXA),
    ("XA26 close reports the project's HEAD as its commit", LIFECYCLE,
     "    here.store.commit_paths(message, written)\n    return here.store.head()\n",
     "    here.store.commit_paths(message, written)\n    return here.project.head()\n",
     {XA_CLOSE, XA_D23_SKIP_CLOSE}, TXA),
    # the usable-store check (5.2)
    ("XA27 st-arc never asks whether a register it read sits in a usable store", LIFECYCLE,
     "    check_v1_register_fits(roots, register)\n    check_usable_store(roots)\n    return Checkout.of(",
     "    check_v1_register_fits(roots, register)\n    return Checkout.of(",
     {f"{XA_UNUSABLE}[{kind}-{command}]" for kind in XA_KINDS[1:] for command in XA_COMMANDS}, TXA),
    ("XA28 a register that cannot be read is reported before the store is asked", LIFECYCLE,
     "    except RegistryError:\n        check_usable_store(roots)\n        raise\n", "    except RegistryError:\n        raise\n",
     {f"{XA_UNUSABLE}[folder-gone-{command}]" for command in XA_COMMANDS}, TXA),
    # where arcs are read (5.3)
    ("XA29 refs are said to hold arcs under an external root", ARC_KEYS,
     "    return not roots.is_external\n", "    return True\n", XA_READS_ARCS, TXA),
    # XA30 (records_on_refs reads the refs whatever it is told) retired at round 2: the reader lost `on_refs` —
    # no production caller passed it; the one place that asks AB-D23 (XA32) decides before the reader is reached.
    ("XA31 scan_arcs reads the refs whatever it is told", ARC_KEYS,
     "_sightings_on_refs(git, arcs_folder) if on_refs else []", "_sightings_on_refs(git, arcs_folder)",
     XA_READS_ARCS - {XA_REFS_HOLD} - XB_UNCOMMITTED_BIND - XB_UNCOMMITTED_CLOSE, TXA),
    # AB-D23 (5.4)
    # Re-anchored at round 2: bind and close ask in ONE place (`_news_elsewhere`), so XA32 and XA33 are one
    # row, and XA34 and XA35 another; XA33 and XA35 retired.
    ("XA32 AB-D23 is asked under an external root (bind and close)", LIFECYCLE,
     "    if not refs_hold_arcs(here.roots):\n        return []\n    return elsewhere.news_elsewhere(",
     "    if False:\n        return []\n    return elsewhere.news_elsewhere(",
     {XA_BIND, XA_UNDO_BIND, XA_D23_SKIP_BIND, XA_CLOSE, XA_UNDO_CLOSE, XA_D23_SKIP_CLOSE} | XB_DIRTY_CLOSE_TASKS, TXA),
    ("XA34 AB-D23 is skipped in-repo too (bind and close)", LIFECYCLE,
     "    if not refs_hold_arcs(here.roots):\n        return []\n    return elsewhere.news_elsewhere(",
     "    if True:\n        return []\n    return elsewhere.news_elsewhere(", XA_D23_ASKED, TXA),
    # the KEY-N scan reads both repositories (5.5)
    ("XA36 the key scan reads the project alone", ARC_KEYS,
     "    if not roots.is_external:\n        return tracked_key_prefixes(project, key)\n",
     "    if True:\n        return tracked_key_prefixes(project, key)\n",
     {XA_KEY_STORE, XA_KEY_PROJECT, XA_KEY_AGAIN, XB_KEYS_EXTERNAL}, TXA),
    ("XA37 the key scan reads the store alone", ARC_KEYS,
     "    return (_named(tracked_key_prefixes(project, key), IN_THE_PROJECT)\n",
     "    return (_named([], IN_THE_PROJECT)\n", {XA_KEY_PROJECT, XA_KEY_AGAIN}, TXA),
    # --worktree (5.6)
    ("XA38 --worktree is refused under an external root", LIFECYCLE,
     "    if roots.source is not None and not roots.is_external:\n", "    if roots.source is not None:\n",
     {XA_WORKTREE, XA_UNDO_WORKTREE, XA_KEY_AGAIN, XB_ENV_WORKTREE}, TXA),
    ("XA39 --worktree is allowed under a configured root inside the project", LIFECYCLE,
     "    if roots.source is not None and not roots.is_external:\n", "    if roots.source is not None and roots.is_external:\n",
     _ids(TS_WTSHARED, "git-config", "environment"), SST),
    ("XA40 the key checks are not run again in the new checkout", LIFECYCLE,
     "    _check_new(there, plan.key, plan.name)\n", "", {XA_KEY_AGAIN}, TXA),
    # the two adapters (5.1)
    ("XA41 an in-repo root gets a second adapter", LIFECYCLE,
     "ArcGit(roots.tracking) if roots.is_external else project)", "ArcGit(roots.tracking) if True else project)",
     {XA_SAME_ADAPTER} | XA_D23_ASKED, TXA),
    ("XA42 an external root gets no adapter of its own", LIFECYCLE,
     "ArcGit(roots.tracking) if roots.is_external else project)", "ArcGit(roots.tracking) if False else project)",
     XA_READS_ARCS - {XA_REFS_HOLD, XA_PROJECT_DIRTY, XB_PROJECT_BRANCH, XB_UNBORN_START} | {XA_STORE_ADAPTER}, TXA),
    # added after the review — predicted before their first run
    # Re-anchored at round 3 (G7): bind's current branch and its unborn check are one call.
    ("XA43 bind asks the store for its current branch and whether it has a commit", LIFECYCLE,
     '    branch = _current_branch_with_a_commit(here.project, "bind")\n',
     '    branch = _current_branch_with_a_commit(here.store, "bind")\n', {XA_BIND} | XB_UNBORN_BIND, TXA),
    ("XA44 where the project was is asked of the store", LIFECYCLE,
     "    came_from = _where(here.project)\n    _create_branch(here.project, plan, undo)\n",
     "    came_from = _where(here.store)\n    _create_branch(here.project, plan, undo)\n",
     _ids("test_a_commit_the_store_rejects_undoes_the_in_place_start_in_both_repositories", "detached"), TXA),
    ("XA45 adopt's default-branch warning asks the store", LIFECYCLE,
     "    warnings = _warnings_here(here, _default_branch_warnings(here.project, branch, name))\n",
     "    warnings = _warnings_here(here, _default_branch_warnings(here.store, branch, name))\n", {XA_ADOPT_MAIN}, TXA),
    # ---- step 3.4 slice B, round 2 (the review's fixes) — predicted before their first run ----
    # an arc the store has not committed (bind, close): the store's sentence externally, the refs' in-repo
    ("XB1 bind tells an external store's uncommitted arc to merge a branch", LIFECYCLE,
     '    if not refs_hold_arcs(here.roots):\n        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="bind")\n',
     '    if False:\n        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="bind")\n',
     XB_UNCOMMITTED_BIND, TXA),
    ("XB2 close tells an external store's uncommitted arc to check a branch out", LIFECYCLE,
     '    if not refs_hold_arcs(here.roots):\n        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="close")\n',
     '    if False:\n        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="close")\n',
     XB_UNCOMMITTED_CLOSE, TXA),
    ("XB3 bind says the store's sentence in-repo too", LIFECYCLE,
     '    if not refs_hold_arcs(here.roots):\n        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="bind")\n',
     '    if True:\n        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="bind")\n',
     {B_NOTHERE, B_LOOSE}, SAB),
    ("XB4 close says the store's sentence in-repo too", LIFECYCLE,
     '    if not refs_hold_arcs(here.roots):\n        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="close")\n',
     '    if True:\n        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="close")\n',
     {C_NOTHERE}, TC),
    # the adapter calls the first round left with no discriminating test or row
    ("XB5 whether the new branch's name is taken is asked of the store", LIFECYCLE,
     "    _refuse_a_branch_name(here.project, branch)\n", "    _refuse_a_branch_name(here.store, branch)\n",
     {XB_PROJECT_BRANCH, XB_STORE_BRANCH}, TXA),
    ("XB6 start asks the store whether the branch is unborn", LIFECYCLE,
     '        _refuse_an_unborn_branch(here.project, "start")\n', '        _refuse_an_unborn_branch(here.store, "start")\n',
     {XB_UNBORN_START}, TXA),
    # XB7 (adopt asks the store whether the branch is unborn) retired at round 3: merged into XA11.
    ("XB8 bind's rewrite is staged in the project", LIFECYCLE,
     "    checkout.store.stage([path])\n", "    checkout.project.stage([path])\n",
     {XA_BIND, XA_UNDO_BIND, XA_D23_SKIP_BIND}, TXA),
    ("XB9 bind's rewrite is committed in the project", LIFECYCLE,
     "    checkout.store.commit_paths(message, [path])\n", "    checkout.project.commit_paths(message, [path])\n",
     {XA_BIND, XA_UNDO_BIND, XA_D23_SKIP_BIND}, TXA),
    ("XB10 close's files are staged in the project", LIFECYCLE,
     "    here.store.stage(written)\n", "    here.project.stage(written)\n",
     {XA_CLOSE, XA_UNDO_CLOSE, XA_D23_SKIP_CLOSE}, TXA),
    ("XB11 close's files are committed in the project", LIFECYCLE,
     "    here.store.commit_paths(message, written)\n", "    here.project.commit_paths(message, written)\n",
     {XA_CLOSE, XA_UNDO_CLOSE, XA_D23_SKIP_CLOSE}, TXA),
    ("XB12 close asks the project whether the two task files are clean", LIFECYCLE,
     "    _require_clean_to_close(here.store, [arc_tasks, shared])\n",
     "    _require_clean_to_close(here.project, [arc_tasks, shared])\n", {XA_CLOSE, XA_UNDO_CLOSE} | XB_DIRTY_CLOSE_TASKS,
     TXA),
    ("XB13 the key checks are handed the two adapters swapped", LIFECYCLE,
     "                  project=checkout.project, store=checkout.store)\n",
     "                  project=checkout.store, store=checkout.project)\n",
     {XA_KEY_STORE, XA_KEY_PROJECT, XA_KEY_AGAIN}, TXA),
    # the refusal verdict sees the store's history (the reviewer's control: files alone stayed green)
    ("XB14 an in-place start leaves a stray commit in the store before it refuses or begins", LIFECYCLE,
     "        _refuse_tracked_changes(here.project)\n",
     '        here.store._step(["commit", "-q", "--allow-empty", "--no-verify", "-m", "stray"])\n'
     "        _refuse_tracked_changes(here.project)\n",
     {XA_PROJECT_DIRTY, XA_START, XA_STORE_DIRTY, XB_STORE_BRANCH} | XA_UNDO_START, TXA),
    # check_new_arc's one input: the two decisions taken from adapter identity again
    ("XB15 the ref scan is decided by whether the two adapters are one object", ARC_KEYS,
     # re-anchored at T-175: the answer is asked once, on its own line (it also words the three refusals)
     "    on_refs = refs_hold_arcs(roots)  #", "    on_refs = store is project  #",
     {XB_KEYS_IN_REPO}, TXA),
    ("XB16 how many repositories are grepped is decided by whether the two adapters are one object", ARC_KEYS,
     "    if not roots.is_external:\n        return tracked_key_prefixes(project, key)\n",
     "    if store is project:\n        return tracked_key_prefixes(project, key)\n",
     {XB_KEYS_IN_REPO}, TXA),
    # the store's commit names its paths: what the user had staged in the store stays staged and out of it
    ("XB17 the store's commit takes the whole index", ARC_GITOPS,
     'self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))',
     'self._step(["commit", "-q", "-m", message])', {XA_STORE_DIRTY}, TXA),
    # ---- step 3.4 slice B, round 3 (the second review's G1–G7) — predicted before their first run ----
    # G1: "the store made ONE commit" is said of the store's whole git state (each st-arc commit goes through here)
    ("XB18 every store commit also puts a second commit on a side ref", ARC_GITOPS,
     '        self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))\n',
     '        self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))\n'
     '        _x = self._step(["commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "a second store commit"]).strip()\n'
     '        self._step(["update-ref", "refs/heads/side", _x])\n', XB_ONE_STORE_COMMIT, TXA),
    ("XB19 every store commit also leaves a stray branch", ARC_GITOPS,
     '        self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))\n',
     '        self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))\n'
     '        self._step(["branch", "-f", "stray"])\n', XB_ONE_STORE_COMMIT, TXA),
    ("XB20 every store commit leaves the store on another branch", ARC_GITOPS,
     '        self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))\n',
     '        self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))\n'
     '        self._step(["switch", "-q", "-C", "elsewhere"])\n',
     # a given's adopt leaves the store on `elsewhere`, so a later bind or close starts AND ends there (green); in-repo
     # the switch moves the project, and close then runs on the wrong branch before AB-D23 is asked
     XB_ONE_STORE_COMMIT - {XA_CLOSE, XA_BIND}
     | _ids("test_ab_d23_is_still_asked_under_an_in_repo_root", "close"), TXA),
    # G2: an empty folder left in the store is seen
    ("XB21 the undo leaves the folders it made in the store", LIFECYCLE,
     '        undo.push(f"remove the folder {folder}", lambda folder=folder: _remove_if_empty(folder))\n', "",
     XA_UNDO_START | {XA_UNDO_WORKTREE, XB_UNDO_ADOPT}, TXA),
    # G4: "the project got no file" is asked of every work tree of the project (a worktree start writes in the new one)
    ("XB22 a stray file is written into the checkout's project after the store's commit", LIFECYCLE,
     "    checkout.store.commit_paths(message, paths)\n    return checkout.store.head()\n",
     "    checkout.store.commit_paths(message, paths)\n"
     "    (checkout.roots.project / \"stray.txt\").write_text(\"x\", encoding=\"utf-8\")\n"
     "    return checkout.store.head()\n",
     # every verdict of "no file" after an adopt or start that committed — the givens' adopts included
     {XA_START, XA_WORKTREE, XA_ADOPT, XA_ADOPT_MAIN, XA_CLOSE, XA_BIND, XA_LIST, XA_STORE_DIRTY, XB_STORE_BRANCH,
      XB_ENV_WORKTREE}, TXA),
    # G5: two choices with no row of their own
    ("XB23 the worktree start's branch is created in the store", LIFECYCLE,
     "    _create_branch(here.project, plan, undo)\n    # Pushed BEFORE the step, as the switch's",
     "    _create_branch(here.store, plan, undo)\n    # Pushed BEFORE the step, as the switch's",
     {XA_WORKTREE, XB_ENV_WORKTREE, XA_UNDO_WORKTREE, XA_KEY_AGAIN}, TXA),
    ("XB24 a checkout's scan reads the refs under an external root", LIFECYCLE,
     "on_refs=refs_hold_arcs(self.roots))", "on_refs=True)", {XA_LIST, XA_SCAN_NO_GIT}, TXA),
    # G6: the store-side clean checks, each answering "clean" regardless
    ("XB25 bind's clean check passes a dirty arc.yaml in the store", LIFECYCLE,
     "    if not git.is_clean([arc_file]):\n", "    if False:\n", XB_DIRTY_BIND, TXA),
    ("XB26 close's clean check of arc.yaml is not made in the store", LIFECYCLE,
     "    _require_clean_to_close(here.store, [arc_file])\n", "", XB_DIRTY_CLOSE_RECORD, TXA),
    ("XB27 close's clean check of the two task files is not made in the store", LIFECYCLE,
     "    _require_clean_to_close(here.store, [arc_tasks, shared])\n", "", XB_DIRTY_CLOSE_TASKS, TXA),
    # G7: bind on an unborn project branch
    ("XB28 bind is not refused on an unborn project branch", LIFECYCLE,
     '    branch = _current_branch_with_a_commit(here.project, "bind")\n',
     '    branch = _require_a_branch(here.project, "bind")\n', XB_UNBORN_BIND, TXA),
    # ---- step 3.4 slice C: st-resume against an external store (test_resume_external.py) — XR1–XR18 as built:
    # ---- seventeen of the eighteen sets predicted before their first run; XR16's gained one member after its
    # ---- first run (said there). Step 3.4 C2 (the review's fixes) re-derived every XR set for the five tests it
    # ---- added and wrote XR19–XR26 — every C2 set written, and snapshotted, before its first run (each row's
    # ---- own comment says what joined and why) ----
    # the one answer (5.1): asked once in cli, carried to each reader
    ("XR1 st-resume takes refs to hold arcs without asking", RESUME_CLI,
     "    arcs_on_refs = refs_hold_arcs(roots)", "    arcs_on_refs = True",
     # every external summary and the refusal crash; the spy of refs is reached; the answer is never asked.
     # The forced-answer controls stay green: the crash they expect is what the mutation gives.
     # C2: + both mirrors — told nothing, in-repo `cli` hands on True: "merged" said, the branch's entry read.
     XR_VIEWS_NO_ARC | XR_VIEWS_FOR_AN_ARC | _xr(XR_EXT, XR_NO_SUCH) | {XR_NO_REF_READ} | XR_ONCE_ALL
     | {XR_MIRROR_MERGED, XR_MIRROR_RECENT}, TXR),
    ("XR2 refs are said to hold arcs under an external root (the answer itself)", ARC_KEYS,
     "    return not roots.is_external\n", "    return True\n",
     # as XA29: st-arc's own key checks crash too, so every external story fails at its first `given`
     # C2: + the two "no repository" stories — external worlds, so they too die in their `st-arc` given.
     XR_VIEWS_NO_ARC | XR_VIEWS_FOR_AN_ARC | _xr(XR_EXT, XR_NO_SUCH) | {XR_NO_REF_READ} | XR_ONCE_ALL | XR_FORCED_ALL
     | {XR_NO_REPO_LIST, XR_NO_REPO_RECENT}, TXR),
    ("XR3 st-resume takes refs to hold no arc, in-repo too", RESUME_CLI,
     "    arcs_on_refs = refs_hold_arcs(roots)", "    arcs_on_refs = False",
     # in-repo: an arc on a ref only is unseen (list, sessions, its own summary), zero ahead is no longer
     # "merged", the refusal is the store's; externally nothing moves but the pins of WHO is asked
     _xr(XR_IN, XR_OTHER_BRANCH, XR_TWO, XR_MERGED, XR_RECENT, XR_ARC_FROM_MAIN, XR_NO_SUCH)
     | {XR_REFS_READ_IN_REPO} | XR_FORCED_ALL | XR_ONCE_ALL, TXR),
    ("XR4 the open-arc list scans the refs whatever it is told", ARCVIEWS,
     "{} if memo is None else memo, on_refs=refs_hold_arcs)", "{} if memo is None else memo, on_refs=True)",
     _xr(XR_EXT, *XR_ARC_LIST) | _ids(XR_ONCE, "no-arc"), TXR),
    ("XR5 recent sessions scans the refs whatever it is told", ARCVIEWS,
     "_scan_and_refs(git, arcs_folder, memo, on_refs=refs_hold_arcs)", "_scan_and_refs(git, arcs_folder, memo, on_refs=True)",
     # with no arc named the list ran first and its folder-only scan is in the summary's memo: only the arc's
     # own summary (the list skipped) reaches this scan
     _xr(XR_EXT, XR_RECENT, XR_ARC, XR_ARC_FROM_MAIN) | _ids(XR_ONCE, "an-arc"), TXR),
    ("XR6 the project's summary is not told the answer", RESUME_CLI,
     "files_root=root, refs_hold_arcs=arcs_on_refs,\n                       sessions=root / shared_sessions_folder",
     "files_root=root, refs_hold_arcs=True,\n                       sessions=root / shared_sessions_folder",
     # C2: + both mirrors — the context is handed True whatever `cli` was told.
     XR_VIEWS_NO_ARC | _ids(XR_ONCE, "no-arc") | {XR_MIRROR_MERGED, XR_MIRROR_RECENT}, TXR),
    ("XR7 an arc's summary is not told the answer", RESUME_CLI,
     "files_root=root, arc=arc, refs_hold_arcs=arcs_on_refs,\n", "files_root=root, arc=arc, refs_hold_arcs=True,\n",
     XR_VIEWS_FOR_AN_ARC | _ids(XR_ONCE, "an-arc"), TXR),
    ("XR8 the open-arc list is handed the in-repo answer by its step", STEPS,
     "ctx.register.layout.arcs, ctx.memo,\n                          refs_hold_arcs=ctx.refs_hold_arcs)",   # 4.2-10
     "ctx.register.layout.arcs, ctx.memo,\n                          refs_hold_arcs=True)",
     # C2: + the list's mirror ("merged" said at zero ahead).
     _xr(XR_EXT, *XR_ARC_LIST) | _ids(XR_ONCE, "no-arc") | {XR_MIRROR_MERGED}, TXR),
    ("XR9 recent sessions is handed the in-repo answer by its step", STEPS,
     "\n                                ctx.memo, refs_hold_arcs=ctx.refs_hold_arcs)\n",   # re-anchored by 4.2-10
     "\n                                ctx.memo, refs_hold_arcs=True)\n",
     # C2: + the recent sessions' mirror (the arc's branch read).
     _xr(XR_EXT, XR_RECENT, XR_ARC, XR_ARC_FROM_MAIN) | _ids(XR_ONCE, "an-arc") | {XR_MIRROR_RECENT}, TXR),
    # recent sessions (5.3): the ref of an open arc's branch is not a place its entries are
    ("XR10 under an external root an open arc on another branch is read from that branch's ref", ARCVIEWS,
     "    if not refs_hold_arcs:\n        return None\n    return _branch_ref(",
     "    if False:\n        return None\n    return _branch_ref(",
     # C2: + the recent sessions' mirror — the guard gone, in-repo the arc's branch is chosen whatever it is told.
     _xr(XR_EXT, XR_RECENT, XR_ARC_FROM_MAIN) | {XR_MIRROR_RECENT}, TXR),
    ("XR11 in-repo no arc is read from its branch's ref", ARCVIEWS,
     "    if not refs_hold_arcs:\n        return None\n    return _branch_ref(",
     "    if True:\n        return None\n    return _branch_ref(",
     _xr(XR_IN, XR_RECENT, XR_ARC_FROM_MAIN), TXR),
    # an arc that is not in the folder (5.4)
    ("XR12 an arc the store lacks is looked for on the project's refs", ARCREF,
     "    if not refs_hold_arcs:\n        raise _not_in_the_store(arc, arc_file)\n",
     "    if False:\n        raise _not_in_the_store(arc, arc_file)\n",
     _xr(XR_EXT, XR_NO_SUCH) | {XR_NO_REF_READ}, TXR),
    ("XR13 in-repo an arc the working tree lacks is refused as a store's, unread", ARCREF,
     "    if not refs_hold_arcs:\n        raise _not_in_the_store(arc, arc_file)\n",
     "    if True:\n        raise _not_in_the_store(arc, arc_file)\n",
     _xr(XR_IN, XR_ARC_FROM_MAIN, XR_NO_SUCH) | {XR_REFS_READ_IN_REPO} | _ids(XR_FORCED, "an-arc-not-in-the-folder"),
     TXR),
    # zero ahead (5.5)
    ("XR14 merged is said at zero ahead under an external root", ARCVIEWS,
     "    if ahead == 0 and refs_hold_arcs:\n", "    if ahead == 0:\n",
     # C2: + the list's mirror (zero ahead, told no ref holds an arc).
     _xr(XR_EXT, XR_TWO, XR_STARTED, XR_MERGED) | {XR_MIRROR_MERGED}, TXR),
    ("XR15 merged is not said at zero ahead in-repo", ARCVIEWS,
     "    if ahead == 0 and refs_hold_arcs:\n", "    if False:\n", _xr(XR_IN, XR_MERGED), TXR),
    # the derived state (5.2): asked of the PROJECT, and asked at all
    ("XR16 the open-arc list asks the tracking root for the branches and the default branch", STEPS,
     "open_arc_lines(ctx.repo_root, ctx.files_root / ctx.register.layout.arcs",
     "open_arc_lines(ctx.files_root, ctx.files_root / ctx.register.layout.arcs",
     # a store has no branch of the arc's name and no origin/HEAD: every arc reads "no current branch" — which
     # is what the branch-gone story expects, so it stays green. In-repo the adapter is rooted in the tracking
     # folder: the arcs folder's pathspec no longer finds an arc on a ref.
     # NOT predicted, added after the first run (2026-12-10): the forced-answer control of the list goes red too
     # — the adapter is now rooted in the store, so the store path it is handed is inside it and no StoreError
     # is raised: the control's crash IS "a store path reached the PROJECT's adapter".
     # C2: + the default's pin (in-repo, the arc on a ref only: as XR_OTHER_BRANCH in-repo) and the "no
     # repository" list — the adapter rooted in the STORE, which IS a repository: no `except`, the arc is listed
     # with "no current branch" instead of the fallback.
     _xr(XR_EXT, *XR_STATED) | _xr(XR_IN, XR_OTHER_BRANCH, XR_TWO) | _ids(XR_FORCED, "the-arc-list")
     | {XR_DEFAULT, XR_NO_REPO_LIST}, TXR),
    ("XR17 the arc's header asks the tracking root where the checkout stands", RESUME_CLI,
     "    ctx.header = where_lines(roots.project, arc, meta)\n", "    ctx.header = where_lines(root, arc, meta)\n",
     XR_VIEWS_FOR_AN_ARC, TXR),
    ("XR18 the default branch is asked of nothing", ARCVIEWS,
     "    default = _default_branch(git)\n", "    default = None\n",
     # C2: + the list's mirror and the default's pin — both lines carry a state.
     _xr(XR_EXT, *XR_STATED) | _xr(XR_IN, *XR_STATED) | {XR_MIRROR_MERGED, XR_DEFAULT}, TXR),
    # step 3.4 C2 — B2: a SECOND, path-derived answer handed to the two later readers; only the mirror sees it
    # (forced the other way, external, the scan raises before either reader)
    ("XR19 `_state` is handed an answer derived from where the arcs folder lies", ARCVIEWS,
     "        lines.append(_arc_line(git, row, refs, default, refs_hold_arcs=refs_hold_arcs))",
     "        lines.append(_arc_line(git, row, refs, default,"
     " refs_hold_arcs=arcs_folder.resolve().is_relative_to(project.resolve())))",
     {XR_MIRROR_MERGED}, TXR),
    ("XR20 the ref of an arc's entries is chosen on an answer derived from where the arcs folder lies", ARCVIEWS,
     "        ref = _ref_holding_its_entries(meta, refs, current, refs_hold_arcs=refs_hold_arcs)",
     "        ref = _ref_holding_its_entries(meta, refs, current,"
     " refs_hold_arcs=arcs_folder.resolve().is_relative_to(Path(git.repo_root).resolve()))",
     {XR_MIRROR_RECENT}, TXR),
    # C1: the default of `steps.Context(refs_hold_arcs=…)` — only a context built without the keyword reads it
    ("XR21 a context built without the answer takes no ref to hold an arc", STEPS,
     "arc_on_ref=None, refs_hold_arcs: bool = True,", "arc_on_ref=None, refs_hold_arcs: bool = False,",
     {XR_DEFAULT}, TXR),
    # C6: the two "no repository" answers of `arcviews`, made to re-raise (a traceback, exit 1)
    ("XR22 the open-arc list does not answer for a project that is no repository", ARCVIEWS,
     "    except (subprocess.CalledProcessError, FileNotFoundError):\n        return []\n    default = _default_branch(git)",
     "    except (subprocess.CalledProcessError, FileNotFoundError):\n        raise\n    default = _default_branch(git)",
     {XR_NO_REPO_LIST}, TXR),
    ("XR23 recent sessions does not answer for a project that is no repository", ARCVIEWS,
     "        return [(name, None) for name in here]  # no repository: this checkout is all there is\n",
     "        raise\n", {XR_NO_REPO_RECENT}, TXR),
    # B1: "nothing was written" sees the clone's git folder, its config, and what is beside an external store. Each
    # drift is written so it cannot raise (a plain folder has no `.git`; `git config` there fails quietly).
    ("XR24 st-resume makes a folder in the clone's git folder", RESUME_CLI,
     "    root = register_root(roots, register)\n",
     "    root = register_root(roots, register)\n    _g = roots.project / \".git\"; _g.is_dir() and (_g / \"session-tracking\""
     " / \"handoff-runs\" / \"stray\").mkdir(parents=True, exist_ok=True)\n",
     # every story, both layouts (in-repo the clone's git folder is listed too); the plain folder has no `.git`
     XR_STORIES, TXR),
    ("XR25 st-resume sets a key in the clone's git config", RESUME_CLI,
     # The mutation imports what it calls. T-190 took `import subprocess` out of resume/cli.py, and from then on
     # the bare call was a NameError that reddened every test reaching the line — 11 more than this set. Found by
     # the whole-table run of 2026-12-12: the row's anchor still matched, so no stale scan could say so.
     "    root = register_root(roots, register)\n",
     "    root = register_root(roots, register)\n    import subprocess\n    subprocess.run([\"git\", \"-C\", str(roots.project), \"config\", \"--local\","
     " \"st.stray\", \"1\"], capture_output=True)\n",
     XR_STORIES, TXR),
    ("XR26 st-resume writes a file beside the tracking root", RESUME_CLI,
     "    root = register_root(roots, register)\n",
     "    root = register_root(roots, register)\n    (root.parent / \"stray.txt\").write_bytes(b\"\")\n",
     # in-repo the file is the project's (its status); external it is beside the store — the two "no repository"
     # stories' root is the world's store too
     XR_STORIES | {XR_NO_REPO_LIST, XR_NO_REPO_RECENT}, TXR),
    # Re-anchored at step 3.4 slice C: the phrase moved into `_state` (AV10) and the choice of a ref into
    # `_ref_holding_its_entries` (SV2) — same drifts, same red sets.
    # ---- step 3.2: st-resume asks whether its store can be used (the user's rulings of 2026-12-11) ----
    # Predicted before their first run. The summary path (`_render`):
    # Fix round (2026-12-11): XU1, XU2, XU9 re-anchored (their lines changed: the reader's guard, the fold); XU1,
    # XU2, XU3, XU9, XU15 gained the new tests their drifts reach — re-derived before any row ran.
    ("XU1 the summary ignores the store's finding", RESUME_CLI,
     "    finding = _store_finding_for_a_reader(roots)  # ONCE per command, before anything loads (step 3.2)\n",
     "    finding = None\n",
     _xu(XU_WARNED, XU_KINDS_READ, *XU_SUMMARIES) | _xu(XU_NOTHING, XU_KINDS_EMPTY, *XU_SUMMARIES)
     | _ids(XU_T185, *XU_SUMMARIES) | {XU_BY_FLAG, XU_UNPARSEABLE} | _ids(XU_NO_PROJECT, *XU_SUMMARIES)
     | _xu(XU_ONCE, XU_ONCE_KINDS, *XU_SUMMARIES) | _ids(XU_ONE_LINE, *XU_SUMMARIES)
     | _ids(XU_NOT_SWALLOWED, "summary"), TXU),
    ("XU2 the warning line loses its lead-in", RESUME_CLI,  # XU2, XU25 re-anchored at T-175: the fold is console's
     "    return [] if finding is None else [EngineWarning(WARNING_LEAD_IN + on_one_line(finding.reason))]\n",  # 4.2-10
     "    return [] if finding is None else [EngineWarning(on_one_line(finding.reason))]\n",
     _xu(XU_WARNED, XU_KINDS_READ, *XU_SUMMARIES) | _ids(XU_ONE_LINE, *XU_SUMMARIES), TXU),
    # the project's summary has no header, so only the arc's summary can see where the line went
    ("XU3 the warning line goes after the arc's header", RESUME_CLI,
     "    lines = list(ctx.header)\n", "    lines, warning = [*ctx.header, *warning], []\n",
     _xu(XU_WARNED, XU_KINDS_READ, "arc-summary") | _ids(XU_ONE_LINE, "arc-summary"), TXU),
    ("XU4 a resume.yaml that fails to load is not refused in the store's sentence", RESUME_CLI,
     "    except ResumeConfigError:\n        _refuse_with(finding)\n", "    except ResumeConfigError:\n",
     _xu(XU_NOTHING, XU_KINDS_EMPTY, *XU_SUMMARIES) | _ids(XU_NO_PROJECT, *XU_SUMMARIES) | {XU_UNPARSEABLE}, TXU),
    ("XU5 a register that fails to load is not refused in the store's sentence", RESUME_CLI,
     "    except RegistryError:\n        _refuse_with(finding)\n", "    except RegistryError:\n",
     {XU_BY_FLAG} | _xu(XU_NOTHING, XU_KINDS_EMPTY, "region") | _ids(XU_NO_PROJECT, "region"), TXU),
    ("XU6 every refusal of the summary is replaced by the store's sentence, not only the loads", RESUME_CLI,
     "    ctx = _build_context(args, roots, loaded, _arc_named(args), finding=finding)\n",
     "    try:\n        ctx = _build_context(args, roots, loaded, _arc_named(args), finding=finding)\n"
     "    except (ArcSummaryRefusal, ArcRefRefusal):\n        _refuse_with(finding)\n        raise\n",
     _ids(XU_OTHER, "an-arc-the-store-does-not-hold", "two-arcs-named") | _ids(XU_T185_TWO_ARCS, "summary"), TXU),
    ("XU7 a root in another work tree is printed under a warning line, not refused (T-185)", RESUME_CLI,
     "    _refuse_another_work_trees_root(finding)\n", "", _ids(XU_T185, *XU_SUMMARIES), TXU),
    ("XU8 T-185 is refused before the schema-1 check", RESUME_CLI,
     "    register = _fitting_register(roots, loaded.registry, schemas=SUMMARY_SCHEMAS, finding=finding)\n"
     "    _refuse_another_work_trees_root(finding)\n",
     "    _refuse_another_work_trees_root(finding)\n"
     "    register = _fitting_register(roots, loaded.registry, schemas=SUMMARY_SCHEMAS, finding=finding)\n",
     _ids(XU_V1_T185, "summary"), TXU),
    # the two members added in the fix round (K3) are refused there too: the summary refuses before instantiate
    # and before the render
    ("XU15 the summary refuses every finding instead of printing under a warning line", RESUME_CLI,
     "    if finding is not None and finding.in_another_work_tree:\n", "    if finding is not None:\n",
     _xu(XU_WARNED, XU_KINDS_READ, *XU_SUMMARIES) | _ids(XU_OTHER, "an-arc-the-store-does-not-hold")
     | _ids(XU_OTHER, "an-arc-name-that-is-no-folder", "a-step-that-cannot-run") | _ids(XU_ONE_LINE, *XU_SUMMARIES),
     TXU),
    # the fix round (B1, K2/K3): a `try` one statement too wide replaces a refusal that is not a load
    ("XU16 an arc name that is no folder is refused in the store's sentence (RegistryError caught around the context)",
     RESUME_CLI,
     "    ctx = _build_context(args, roots, loaded, _arc_named(args), finding=finding)\n",
     "    try:\n        ctx = _build_context(args, roots, loaded, _arc_named(args), finding=finding)\n"
     "    except RegistryError:\n        _refuse_with(finding)\n        raise\n",
     _ids(XU_OTHER, "an-arc-name-that-is-no-folder"), TXU),
    ("XU17 a step that cannot run is refused in the store's sentence (StepError caught around the render)",
     RESUME_CLI,
     # re-anchored by step 4.2's `--out` (the summary is a `Summary` of sections now): the same drift
     "    return Summary(roots, ctx.arc, _render_all(config, ctx, warning=warning))\n",
     "    try:\n        return Summary(roots, ctx.arc, _render_all(config, ctx, warning=warning))\n"
     "    except StepError:\n        _refuse_with(finding)\n        raise\n",
     _ids(XU_OTHER, "a-step-that-cannot-run"), TXU),
    # the fix round (K9): the `!` line is ONE line
    ("XU25 the warning line keeps the reason's line breaks", RESUME_CLI,
     # Since T-175 (item 10) git's two lines are folded where the store's sentence is made, so no store of
     # test_resume_store_check.py hands the `!` line a reason that holds a line break: the same drift reddened
     # nothing there (measured by the builder). The `!` line's OWN fold is pinned by a direct test in the wording
     # file, and this row runs that file (re-pointed by the main session, 2026-12-12; the drift is unchanged).
     "    return [] if finding is None else [EngineWarning(WARNING_LEAD_IN + on_one_line(finding.reason))]\n",  # 4.2-10
     "    return [] if finding is None else [EngineWarning(WARNING_LEAD_IN + finding.reason)]\n",
     {WD_ONE_WARNING_LINE}, TWD),
    # `--region` (`_fetch`):
    ("XU9 the fetch does not ask the store", RESUME_CLI,
     "    _refuse_a_fetch_under(_store_finding_for_a_reader(roots), roots=roots, registry_path=registry_path)\n", "",
     _ids(XU_NO_FETCH, *XU_KINDS_READ) | _xu(XU_NOTHING, XU_KINDS_EMPTY, "region") | _ids(XU_T185, "region")
     | _ids(XU_NO_PROJECT, "region") | _xu(XU_ONCE, XU_ONCE_KINDS, "region")
     | _ids(XU_REGION_LACKS, "a-role-the-register-lacks", "an-arc-role-of-an-arc-not-there")
     | _ids(XU_NOT_SWALLOWED, "region"), TXU),
    # the fix round (B2, K4): a second ask on a usable store, where every later ask is reached. D4c through `cli`'s
    # own name; D4a in `region.py` through `check_usable_store` — `store.usable`'s name. An UNGUARDED second ask
    # also raises in the K8 states whose fetch gets that far.
    ("XU18 the fetch asks the store again, inside region.fetch_region (check_usable_store)", REGION,
     "    check_v1_register_fits(roots, register)\n",
     "    check_v1_register_fits(roots, register)\n    from sessiontracking.store.usable import check_usable_store\n"
     "    check_usable_store(roots)\n",
     _ids(XU_ONCE, "usable-region") | _ids(XU_FILES_UNLISTED, "region") | _ids(XU_NOT_UTF8, "region"), TXU),
    ("XU19 the fetch asks the store again, through cli's own name", RESUME_CLI,
     "    return fetch_region(roots, registry_path, args.region, arc).render()\n",
     "    store_finding(roots)\n    return fetch_region(roots, registry_path, args.region, arc).render()\n",
     # not XU_LOOP_IN_REPO since step 4.2: that project is NOT TRACKED, refused before the store is asked
     _ids(XU_ONCE, "usable-region") | _ids(XU_LOOP_EXTERNAL, "region")
     | _ids(XU_EMPTY_UNLISTED, "region") | _ids(XU_FILES_UNLISTED, "region") | _ids(XU_NOT_UTF8, "region"), TXU),
    # the fix round (B5, K6): fetch, THEN refuse — the loads and the schema-1 fit kept before the fetch
    ("XU21 the fetch fetches under a finding and refuses after", RESUME_CLI,
     "    _refuse_a_fetch_under(_store_finding_for_a_reader(roots), roots=roots, registry_path=registry_path)\n"
     "    return fetch_region(roots, registry_path, args.region, arc).render()\n",
     # T-175: the replacement words the finding as a fetch does, as the line it replaces now does — the same drift
     "    finding = _store_finding_for_a_reader(roots)\n    if finding is not None:\n"
     "        finding = _as_a_fetch_says_it(finding)\n"
     "        _fitting_register(roots, registry_path, schemas=FETCH_SCHEMAS, finding=finding)\n"
     "    fetched = fetch_region(roots, registry_path, args.region, arc).render()\n"
     "    _refuse_with(finding)\n    return fetched\n",
     _ids(XU_REGION_LACKS, "a-role-the-register-lacks", "an-arc-role-of-an-arc-not-there"), TXU),
    # the fix round (D-1, G1-F1, G1-F2, K8): the reader's guard — removed, catching too little, catching too much
    ("XU22 the reader asks the chain unguarded", RESUME_CLI,
     "    try:\n        return store_finding(roots)\n    except (OSError, RuntimeError, UnicodeDecodeError):\n"
     "        return None\n",
     "    return store_finding(roots)\n",
     XU_UNASKABLE, TXU),
    ("XU23 the reader's guard lets a UnicodeDecodeError through", RESUME_CLI,
     "    except (OSError, RuntimeError, UnicodeDecodeError):\n", "    except (OSError, RuntimeError):\n",
     _ids(XU_NOT_UTF8, *XU_COMMANDS), TXU),
    ("XU24 the reader's guard swallows every error", RESUME_CLI,
     "    except (OSError, RuntimeError, UnicodeDecodeError):\n", "    except Exception:\n",
     _ids(XU_NOT_SWALLOWED, "summary", "region"), TXU),
    ("XU10 the fetch refuses the finding before the schema-1 check", RESUME_CLI,
     "        _fitting_register(roots, registry_path, schemas=FETCH_SCHEMAS, finding=said)\n", "",  # re-anchored at T-175
     _ids(XU_V1_UNUSABLE, "region") | _ids(XU_V1_T185, "region"), TXU),
    # the chain (`store.usable.store_finding`), seen from st-resume; XU14 from the check itself:
    ("XU11 an in-repo root is asked whether it is a store (the in-repo worlds' own st-arc refuses)", STORE_USABLE,
     "    if not roots.is_external:\n        return None\n", "",
     # the in-repo worlds WITH arcs fail in their builder: the real `st-arc start` asks the same chain; since the fix
     # round K5's structural pin sees it directly (git run for an in-repo root)
     _ids(XU_CONTROLS, "in-repo-summary", "in-repo-arc-summary", "in-repo-region")
     | _ids(XU_T185_MAIN, *XU_SUMMARIES, "region") | _ids(XU_T185, *XU_SUMMARIES, "region") | {XU_NO_GIT}, TXU),
    # the fix round (B3, K5): the first git question asked BEFORE the in-repo guard, its answer thrown away in-repo —
    # no output moves; only the structural pin sees the git process
    ("XU20 an in-repo root runs git before it is answered", STORE_USABLE,
     "    if not roots.is_external:\n        return None\n    source = roots.source or UNKNOWN_SOURCE\n"
     "    another_work_tree = _another_work_tree_reason(roots, source)\n",
     "    source = roots.source or UNKNOWN_SOURCE\n    another_work_tree = _another_work_tree_reason(roots, source)\n"
     "    if not roots.is_external:\n        return None\n",
     {XU_NO_GIT}, TXU),
    ("XU12 the another-work-tree question is asked after the classification", STORE_USABLE,
     "    another_work_tree = _another_work_tree_reason(roots, source)\n    if another_work_tree is not None:\n"
     "        return StoreFinding(another_work_tree, in_another_work_tree=True)\n"
     "    reason = (unusable_store_reason(classify_folder(roots.tracking), source=source)\n",
     "    classified = unusable_store_reason(classify_folder(roots.tracking), source=source)\n"
     "    if classified is not None:\n        return StoreFinding(classified)\n"
     "    another_work_tree = _another_work_tree_reason(roots, source)\n    if another_work_tree is not None:\n"
     "        return StoreFinding(another_work_tree, in_another_work_tree=True)\n"
     "    reason = (unusable_store_reason(classify_folder(roots.tracking), source=source)\n",
     _ids(XU_T185, *XU_SUMMARIES, "region"), TXU),
    ("XU13 a finding never says it is another work tree's", STORE_USABLE,
     "        return StoreFinding(another_work_tree, in_another_work_tree=True)\n",
     "        return StoreFinding(another_work_tree)\n", _ids(XU_T185, *XU_SUMMARIES), TXU),
    ("XU14 check_usable_store no longer refuses a finding", STORE_USABLE,
     "        raise StoreUnusable(finding.reason)\n", "        pass\n", {SU_IN_REPO, SU_DETACHED, SU_UNTAKEN}, TSU),
    # ---- T-190 (test_project_identity.py): the spelling comparison put back at each C-site --------------------------
    ("TI1 is_default compares the resolved spellings (C1)", ROOTS,
     "        return same_folder(self.tracking, self.project / DEFAULT_DIRNAME)\n",
     "        return self.tracking.resolve() == (self.project / DEFAULT_DIRNAME).resolve()\n", TPI_S1_CASE, TPI),
    # a case door misread as external: st-resume warns/refuses, and schema 1's handoff and st-arc meet T-185's refusal
    ("TI2 is_external compares the resolved spellings (C2)", ROOTS,
     "        return relative_parts(self.tracking, self.project) is None\n",
     "        return not self.tracking.resolve().is_relative_to(self.project.resolve())\n",
     TPI_EVERY_CASE | TPI_S1_CASE, TPI),
    ("TI3 init's 'inside' compares the resolved spellings (C3: C4 and C6)", STORE_INIT,
     "    return relative_parts(path, root) is not None\n",
     "    return Path(path).resolve() == Path(root).resolve() or Path(root).resolve() in Path(path).resolve().parents\n",
     _ids(TPI_INIT, "store-inside-the-project", "project-in-another-case", "git-data-inside-the-store"), TPI),
    ("TI4 init's --git-data is compared with the store's by spelling (C7, the git data)", STORE_INIT,
     "    if explicit is not None and not same_folder(explicit, data):\n",
     "    if explicit is not None and not Path(explicit).resolve() == Path(data).resolve():\n",
     _ids(TPI_INIT, "its-git-data-again"), TPI),
    ("TI5 init's pointer is compared with --external by spelling (C7, the pointer)", STORE_INIT,
     "    if same_folder(current, external):\n", "    if Path(current).resolve() == Path(external).resolve():\n",
     _ids(TPI_INIT, "the-store-again"), TPI),
    ("TI6 the adapter's pathspec compares the resolved spellings (C9)", GITIO,
     "            parts = relative_parts(path, root)\n",
     "            parts = path.resolve().relative_to(root).parts if path.resolve().is_relative_to(root) else None\n",
     TPI_EVERY_CASE, TPI),
    ("TI7 harvest's drop filter compares the resolved spellings (C10)", HARVEST_PY,
     "    if roots.is_external:\n",
     "    if not roots.tracking.resolve().is_relative_to(roots.project.resolve()):\n",
     TPI_EVERY_CASE, TPI),
    # ---- T-190: the normalization skipped at each derivation site ----------------------------------------------------
    ("TI8 st-handoff takes --repo-root as given (D2)", HANDOFF_CLI,
     "    repo_root = work_tree_top(Path(args.repo_root)) if args.repo_root else _default_repo_root()\n",
     "    repo_root = Path(args.repo_root).absolute() if args.repo_root else _default_repo_root()\n",
     TPI_EVERY_FLAG_SUB | {TPI_HANDOFF}, TPI),
    ("TI9 st-handoff with no flag takes the working folder (D1)", HANDOFF_CLI,
     "    return work_tree_top(Path.cwd())\n", "    return Path.cwd()\n", TPI_EVERY_WORKING_FOLDER, TPI),
    ("TI10 st-arc takes --repo-root as given (D3, and so worktree_path's project)", ARC_CLI,
     "        return work_tree_top(Path(repo_root))\n", "        return Path(repo_root).absolute()\n",
     TPI_EVERY_FLAG_SUB | {TPI_WORKTREE}, TPI),
    ("TI11 st-arc with no flag takes the working folder (D3)", ARC_CLI,
     "        return git_work_tree_top(Path.cwd())\n", "        return Path.cwd()\n", TPI_EVERY_WORKING_FOLDER, TPI),
    # the flag as given, NOT made absolute — st-resume as it was (T-184's traceback comes back with `.` and `..`)
    ("TI12 st-resume takes --repo-root as given (D5, D6)", RESUME_CLI,
     "    return work_tree_top(Path(args.repo_root) if args.repo_root else Path.cwd())\n",
     "    return Path(args.repo_root) if args.repo_root else work_tree_top(Path.cwd())\n",
     TPI_EVERY_FLAG_SUB | _ids(TPI_RELATIVE, "dot", "dot-dot"), TPI),
    ("TI13 st-resume with no flag takes the working folder (D4)", RESUME_CLI,
     "    return work_tree_top(Path(args.repo_root) if args.repo_root else Path.cwd())\n",
     "    return work_tree_top(Path(args.repo_root)) if args.repo_root else Path.cwd()\n",
     TPI_EVERY_WORKING_FOLDER, TPI),
    # plain st-harvest prints the same from a subfolder (git log is repo-wide); with --arc a configured root is still
    # found from `sub`, so only the default root's and schema 1's arc harvest move
    ("TI14 st-harvest takes --repo-root as given (D7, D8)", HARVEST_PY,
     "    return work_tree_top(given)\n", "    return given\n",
     # Since T-194 (4.2) the drop filter no longer asks git for the top a second time, so a configured root shows
     # the drift too: every id of the flag-sub test reddens, not the default root alone.
     # Since step 4.2 plain st-harvest asks whether the project is tracked: from `sub` taken as the project, the default
     # root's and schema 1's plain harvest find no register there and say so — two more.
     TPI_EVERY_FLAG_SUB | _ids(TPI_WORKING_FOLDER, "default-root") | _ids(TPI_S1_DEFAULT, "working-folder"), TPI),
    ("TI15 st-rotate takes --repo-root, or the working folder, as given (D9, D10)", ROTATE_PY,
     "    roots = resolve_roots(work_tree_top(project))\n", "    roots = resolve_roots(project.absolute())\n",
     _ids(TPI_FLAG_SUB, "default-root") | _ids(TPI_WORKING_FOLDER, "default-root") | _ids(TPI_S1_DEFAULT, "flag",
     "working-folder") | _ids(TPI_S1_CONFIG, "flag-below-the-top"), TPI),
    ("TI16 a top is spelled as git answers it, not as given", ROOTS,
     "    return Path(path).absolute() if same_folder(path, top) else Path(top)\n", "    return Path(top)\n",
     {TPI_SYMLINK}, TPI),
    # the consumer copy: the schema-1 adapter rooted at the flag as given while the roots hang off the top
    ("TI17 the schema-1 handoff's git adapter keeps --repo-root as given (D2')", HANDOFF_CLI,
     "    git = SubprocessGit(repo_root)\n",
     "    git = SubprocessGit(Path(args.repo_root).absolute() if args.repo_root else repo_root)\n",
     {TPI_HANDOFF}, TPI),
    # ---- every process start passes the clean environment (T-177's guard, T-200): a source scan, so one mechanism —
    # four ways to lose it, each reddening the one test that reads the real source
    ("GE1 the question which folder is the project loses its environment", ROOTS,
     '                            encoding="utf-8", env=git_environment())\n', '                            encoding="utf-8")\n',
     {TPE_EVERY_START}, TPE),
    ("GE2 the adapter's commands are given the inherited environment", GITIO,
     "            check=True, env=git_environment(),\n", "            check=True, env=os.environ,\n",
     {TPE_EVERY_START}, TPE),
    ("GE3 a run: step loses its environment", STEPS,
     'errors="replace", env=git_environment(),\n', 'errors="replace",\n', {TPE_EVERY_START}, TPE),
    ("GE4 a starter is imported by its bare name", HARVEST_PY,
     "import subprocess\n", "import subprocess\nfrom subprocess import run\n", {TPE_EVERY_START}, TPE),
    # ---- step 3.3: the conflicted copies. CF1-CF31, CF58, CF62-CF79, CF102, CF104 and CF105 the module (and `SubprocessGit.tracked`) in
    # ---- test_conflicts.py; CF32-CF57, CF59-CF61, CF80-CF101, CF103 and CF106-CF110 the commands, through their launchers, in
    # ---- test_conflicted_copies.py (about half a minute a row) ----
    ("CF1 no separator has to follow the stem", CONFLICTS,
     "    return len(inserted) >= 2 and inserted[0] in SEPARATORS\n", "    return len(inserted) >= 2\n",
     _ids(CF_NAME, "no-separator", "a-character-that-is-no-separator") | {CF_EVERY} | _ids(CF_ASKED, "only-near-misses"), TCF),
    ("CF2 a separator with nothing after it is enough", CONFLICTS,
     "    return len(inserted) >= 2 and", "    return len(inserted) >= 1 and",
     _ids(CF_NAME, "nothing-after-the-separator"), TCF),
    ("CF3 the stem's case does not count", CONFLICTS,
     "not (name.startswith(stem) and", "not (name.lower().startswith(stem.lower()) and",
     _ids(CF_NAME, "other-case"), TCF),
    ("CF4 the extension is not compared", CONFLICTS,
     "not (name.startswith(stem) and name.endswith(extension))", "not name.startswith(stem)",
     _ids(CF_NAME, "other-extension", "other-case-extension"), TCF),
    ("CF5 the engine's temporary file may be a copy", CONFLICTS,
     "    if name.endswith(fileio.TMP_SUFFIX) or not (", "    if not (",
     _ids(CF_NAME, "temporary-file-no-extension"), TCF),
    ("CF6 a file a role owns may be a copy of another's", CONFLICTS,
     " for name in _file_names(folder) if name not in owned_by_name]", " for name in _file_names(folder)]",
     _ids(CF_ORIGINAL, "an-owned-file-is-no-copy"), TCF),
    ("CF7 an entry is never a copy either", CONFLICTS,
     "{file.path.name for file in singles}", "{file.path.name for file in owned}",
     _ids(CF_ORIGINAL, "an-entrys-copy-is-an-entry-too", "two-copies-of-one-entry") | {CF_EVERY, CF_ITS_NUMBER, CF_PRINTABLE}
     | _ids(CF_CLOSEST, "a-tracked-entry", "not-another-copy"), TCF),
    ("CF8 of several entries the original may be a copy itself", CONFLICTS,
     "(file for file in found.originals if file.path not in copies)", "(file for file in found.originals)",
     _ids(CF_ORIGINAL, "two-copies-of-one-entry") | _ids(CF_CLOSEST, "not-another-copy"), TCF),
    ("CF9 of several files the shortest name is the original", CONFLICTS,
     "    return max((file for", "    return min((file for",
     _ids(CF_ORIGINAL, "the-closest-owned-file") | {CF_BESIDE}
     | _ids(CF_CLOSEST, "a-tracked-entry"), TCF),
    ("CF10 a tracked file is a copy too", CONFLICTS,
     "[found for found in look_alikes if found.path not in tracked]", "look_alikes",
     _ids(CF_TRACKED, "committed", "staged") | {CF_NOT_UTF8, CF_SAME_NAME}
     | _ids(CF_CLOSEST, "a-tracked-entry") | _ids(CF_SPELLED, *CF_SPELLINGS), TCF),
    ("CF11 what git cannot answer is read as untracked", CONFLICTS,
     "        raise CopiesUnknown(_unknown_message(_as_copies(look_alikes), exc)) from exc\n", "        tracked = set()\n",
     CF_UNANSWERED, TCF),
    ("CF12 git is asked though no name matches", CONFLICTS,
     "    if not look_alikes:\n        return []\n    try:\n        tracked", "    try:\n        tracked",
     _ids(CF_ASKED, "no-file-at-all", "only-near-misses") | {CF_NOT_ANOTHERS}, TCF),
    ("CF13 the copies are ordered by path alone", CONFLICTS,
     "key=lambda copy: (copy.owner, copy.path))", "key=lambda copy: copy.path)", {CF_EVERY, CF_SAME_NAME} | _ids(CF_SPELLED, *CF_SPELLINGS), TCF),
    ("CF14 an arc's arc.yaml is not owned", CONFLICTS,
     "OwnedFile(root / arc_metadata_file(own, arc), owner),", "", {CF_OWNED, CF_EVERY}, TCF),
    ("CF15 sessions/LATEST is not owned", CONFLICTS,
     "[OwnedFile(sessions / LATEST, NO_ARC_SESSIONS), *_entries", "[*_entries", {CF_OWNED, CF_EVERY}, TCF),
    ("CF16 every file in a sessions folder is an entry", CONFLICTS,
     " for name in _file_names(sessions)\n            if number_of(name) is not None]\n",
     " for name in _file_names(sessions)]\n", {CF_OWNED}, TCF),
    ("CF17 a folder that cannot be an arc's stops the search", CONFLICTS,
     "    except RegistryError:\n        return []\n", "    except RegistryError:\n        raise\n", {CF_OWNED}, TCF),
    ("CF18 a command's single files do not count", CONFLICTS,
     "copy.owner in owners or copy.original in files", "copy.owner in owners",
     _ids(CF_USES, "one-file", "an-arc-and-one-file"), TCF),
    ("CF19 a command's owners do not count", CONFLICTS,
     "copy.owner in owners or copy.original in files", "copy.original in files",
     _ids(CF_USES, "a-handoff-for-alpha", "a-handoff-outside-any-arc", "an-arc-and-one-file"), TCF),
    ("CF20 a handoff outside any arc does not use the no-arc sessions", CONFLICTS,
     "    return SHARED, (NO_ARC_SESSIONS if arc is None else owner_of_arc(arc, copies, root, loaded))\n",
     "    return SHARED, owner_of_arc(arc or '', copies, root, loaded)\n",
     _ids(CF_USES, "a-handoff-outside-any-arc"), TCF),
    ("CF21 an arc's handoff uses the no-arc sessions too", CONFLICTS,
     "    return SHARED, (NO_ARC_SESSIONS if arc is None else owner_of_arc(arc, copies, root, loaded))\n",
     "    return SHARED, NO_ARC_SESSIONS, *([] if arc is None else [owner_of_arc(arc, copies, root, loaded)])\n",
     _ids(CF_USES, "a-handoff-for-alpha"), TCF),
    ("CF22 two copies are named before the rest is counted", CONFLICTS,
     "NAMED_AT_MOST = 3\n", "NAMED_AT_MOST = 2\n", _ids(CF_SAID, "three", "five") | {CF_WHOSE}, TCF),
    ("CF23 the sentence says to delete the copy", CONFLICTS,
     "then move the \"\n              \"copy out of the folder", "then delete the \"\n              \"copy",
     _ids(CF_SAID, "one", "three", "five"), TCF),
    ("CF24 a warning does not say whose files they are", CONFLICTS,
     "with_owner=True)", "with_owner=False)", {CF_WHOSE, CF_PRINTABLE}, TCF),
    ("CF25 a name that is not UTF-8 is printed as it is", CONFLICTS,
     "    return name.encode(fileio.ENCODING, \"backslashreplace\").decode(fileio.ENCODING)\n", "    return name\n",
     {CF_NOT_UTF8, CF_PRINTABLE}, TCF),
    ("CF26 the copies beside one file are also those of a file with a longer name", CONFLICTS,
     "[copy for copy in _untracked(root, beside) if copy.original == owned]", "_untracked(root, beside)", {CF_BESIDE}, TCF),
    ("CF27 a folder may be a copy", CONFLICTS,
     " for entry in listing if _is_a_file(entry))", " for entry in listing)", {CF_EVERY}, TCF),
    ("CF28 a folder that cannot be listed stops the search", CONFLICTS,
     "if _is_a_file(entry))\n    except OSError:\n", "if _is_a_file(entry))\n    except FileNotFoundError:\n",
     _ids(CF_UNLISTED, "arcs/beta/sessions"), TCF),
    ("CF62 an arcs folder that cannot be listed stops the search", CONFLICTS,
     "        return arcs_on_disk(root, loaded)\n    except OSError:\n        return []\n",
     "        return arcs_on_disk(root, loaded)\n    except OSError:\n        raise\n",
     _ids(CF_UNLISTED, "arcs"), TCF),
    ("CF29 git reads a name as a pathspec", GITIO,
     "{_as_no_pattern(name)}", "{name}", {CF_ANY_NAME}, TCF),
    ("CF30 a symlink is asked about as the file it points at", GITIO,
     "        files = {Path(path) for path in paths}\n", "        files = {Path(path).resolve() for path in paths}\n",
     {CF_ADAPTER, CF_DISK_ONCE}, TCF),
    ("CF31 git's answer must be UTF-8", GITIO,
     "errors=\"surrogateescape\",  # a name", " # a name", {CF_NOT_UTF8}, TCF),
    # the handoff
    ("CF32 the handoff looks for no copy", SCHEMA2,
     "    return target, unread_register_warnings(roots, register) + _conflict_warnings(target, payload)\n",
     "    return target, unread_register_warnings(roots, register) + ()\n",
     CF_REFUSED | CF_WARNED | CF_WAITS | CF_AMEND | CF_TWO_ARCS | _ids(CF_CANNOT_SAY, "handoff")
     | _ids(CF_COST, "handoff-external", "handoff-in-repo") | CF_ADVICE | CF_FIRST | CF_FAILS | CF_TICK | CF_TICK_WARNED
     | _ids(CF_AHEAD, "that-copy") | _ids(CF_OTHER_BRANCH, "handoff") | CF_LETTER_CASE | _ids(CF_OUTSIDE, "handoff")
     | CF_TICK_NO_ARC
     | _ids(CF_TWO_TICKS, "first-of-two", "last-of-two"), TCC),
    ("CF33 a promote refused for a copy ends the run", HANDOFF_CLI,
     "print(json.dumps(_result_v2(handle, schema2.status_of(e), run_dir, roots, reason=str(e))))",
     "print(json.dumps(_result_v2(handle, schema2.status_of(e), mark_run_failed(run_dir), roots, reason=str(e))))",
     CF_WAITS | CF_ADVICE | CF_FIRST | CF_TICK, TCC),
    ("CF34 a run already committed is asked about copies", HANDOFF_CLI,
     "    if entry is not None:\n        print(json.dumps(_result_v2(handle, \"committed\", promote_run_dir(run_dir)",
     "    if False:\n        print(json.dumps(_result_v2(handle, \"committed\", promote_run_dir(run_dir)",
     CF_COMMITTED, TCC),
    ("CF35 the refusal is no tracking error", SCHEMA2,
     "class ConflictRefusal(TrackingRefusal):\n", "class ConflictRefusal(Exception):\n",
     CF_REFUSED | CF_WAITS | CF_AMEND | CF_TWO_ARCS | _ids(CF_CANNOT_SAY, "handoff")
     | CF_ADVICE | CF_FIRST | CF_TICK | _ids(CF_OTHER_BRANCH, "handoff") | CF_LETTER_CASE | CF_TICK_NO_ARC
     | _ids(CF_TWO_TICKS, "first-of-two", "last-of-two"), TCC),
    ("CF36 the stage keeps its warnings to itself", HANDOFF_CLI,
     "run_dir, roots, report=report,\n                                warnings=warnings)))", "run_dir, roots, report=report)))",
     CF_WARNED | CF_TICK_WARNED | _ids(CF_OUTSIDE, "handoff"), TCC),
    ("CF37 the promote keeps its warnings to itself", HANDOFF_CLI,
     "entry=report.entry, warnings=warnings)))", "entry=report.entry)))", 
     CF_WARNED | CF_TWO_ARCS | CF_TICK_WARNED | CF_FIRST, TCC),
    ("CF38 what git cannot say ends the handoff in a traceback", SCHEMA2,
     "        raise ConflictRefusal(str(exc)) from exc\n", "        raise\n", _ids(CF_CANNOT_SAY, "handoff"), TCC),
    # st-arc
    ("CF39 bind is refused for no copy", LIFECYCLE,
     "warnings_of(_copies_allowing(here, files=[arc_file]))", "warnings_of(_copies_here(here))",
     _cf(CF_ARC_REFUSED, "bind-its-record", "bind-already-bound-here"), TCC),
    ("CF40 bind is refused for any file of the arc", LIFECYCLE,
     "warnings_of(_copies_allowing(here, files=[arc_file]))", "warnings_of(_copies_allowing(here, arc=name))",
     _cf(CF_ARC_WARNED, "bind-another-file-of-the-arc"), TCC),
    ("CF41 close is refused for its record alone", LIFECYCLE,
     "    copies = _copies_allowing(here, arc=name)\n", "    copies = _copies_allowing(here, files=[arc_file])\n",
     _cf(CF_ARC_REFUSED, "close-another-file-of-the-arc", "close-an-entry") | _ids(CF_OTHER_BRANCH, "close"), TCC),
    ("CF42 close moves tasks beside a copy of the shared task file", LIFECYCLE,
     "    _refuse_for(partition(copies, files=[path])[0])\n", "",
     _cf(CF_ARC_REFUSED, "close-the-shared-tasks") | CF_GONE, TCC),
    ("CF43 close is refused for the shared task file though no task moves", LIFECYCLE,
     "    copies = _copies_allowing(here, arc=name)\n",
     "    copies = _copies_allowing(here, arc=name, files=[here.roots.tracking / 'tasks.md'])\n",
     _cf(CF_ARC_WARNED, "close-no-task-moves"), TCC),
    ("CF44 start keeps its warnings to itself", LIFECYCLE,
     " warnings=plan.warnings,", "", _cf(CF_ARC_WARNED, "start", "start-in-a-worktree") | _ids(CF_GOES_ON, "start"), TCC),
    ("CF45 adopt looks for no copy", LIFECYCLE,
     "    warnings += _copy_warnings(here)\n", "", 
     _cf(CF_ARC_WARNED, "adopt") | CF_BOTH_WARNINGS | _ids(CF_GOES_ON, "adopt") | _ids(CF_OUTSIDE, "adopt")
     | _ids(CF_BEFORE, "adopt"), TCC),
    ("CF46 a bind that changes nothing keeps its warnings to itself", LIFECYCLE,
     "meta.key, branch, warnings=warnings,\n", "meta.key, branch,\n", _cf(CF_ARC_WARNED, "bind-already-bound-here"), TCC),
    ("CF47 a bind that commits keeps its warnings to itself", LIFECYCLE,
     "        warnings=warnings, next=f\"hand off", "        next=f\"hand off",
     _cf(CF_ARC_WARNED, "bind-another-file-of-the-arc", "bind-every-other-kind"), TCC),
    ("CF48 close leaves its warnings out of the JSON", ARC_CLI,
     "\"warnings\": list(closed.warnings), ", "\"warnings\": [], ",
     _cf(CF_ARC_WARNED, "close-no-task-moves", "close-every-other-kind") | _ids(CF_OUTSIDE, "close"), TCC),
    ("CF49 close leaves its warnings out of the text for a terminal", ARC_CLI,
     "    lines += [f\"! {warning}\" for warning in closed.warnings]\n", "", CF_TERMINAL, TCC),
    ("CF50 what git cannot say is reported as a defect of st-arc", LIFECYCLE,
     "        raise CheckoutRefusal(str(exc)) from exc\n", "        raise\n", _ids(CF_CANNOT_SAY, "close", "bind"), TCC),
    # st-resume
    ("CF51 the summary looks for no copy", RESUME_CLI,
     "*_warning_lines(finding), *_copy_lines(ctx, finding)]", "*_warning_lines(finding)]",
     _cf(CF_SUMMARY, *CF_SUMMARY_CASES) | _ids(CF_COST, "summary-external", "summary-in-repo") | CF_ONE_LINE
     | CF_LETTER_CASE, TCC),
    ("CF52 the summary looks for copies under a store finding", RESUME_CLI,
     "    if finding is not None:\n        return []\n    copies", "    copies",
     CF_UNDER_A_FINDING, TCC),
    ("CF53 the summary looks for copies under schema 1", CONFLICTS,
     "    if loaded.version == 1:\n        return []\n", "", CF_SCHEMA_1, TCC),
    ("CF54 the summary speaks for a handoff outside any arc, whatever arc it names", RESUME_CLI,
     "owners_a_handoff_uses(ctx.arc, copies", "owners_a_handoff_uses(None, copies",
     _cf(CF_SUMMARY, "an-arcs-both", "an-arcs-warning-alone") | CF_LETTER_CASE, TCC),
    ("CF55 a summary is refused where git cannot answer", RESUME_CLI,
     "    except CopiesUnknown:\n        return []\n", "    except CopiesUnknown:\n        raise\n",
     CF_NO_GIT | CF_NO_GIT_AT_ALL, TCC),
    ("CF56 the summary looks through one arc's register", RESUME_CLI,
     "conflicted_copies(ctx.files_root, ctx.loaded_register)", "conflicted_copies(ctx.files_root, ctx.register)",
     # Since T-194 (AB-D31 (4)) an arc typed in another letter case is named by its folder before the context is
     # built, so the one arc's register finds its copy too: the letter-case test no longer tells this drift apart.
     _cf(CF_SUMMARY, "an-arcs-both"), TCC),
    ("CF57 the fetch looks for no copy", REGION,
     "    _refuse_a_conflicted_copy(roots, register, target)\n", "", 
     CF_REGION | CF_NO_GIT | _ids(CF_COST, "region") | CF_LETTER_CASE | CF_GONE | CF_NO_GIT_AT_ALL | CF_OUTSIDE_ALL, TCC),
    ("CF58 the finders look for copies under schema 1", CONFLICTS,
     "    if loaded.version == 1:\n        return []\n", "", {CF_NO_SCHEMA_1}, TCF),
    ("CF59 the fetch is refused for any copy", REGION,
     "copies_beside(roots.tracking, loaded, target)",
     "__import__('sessiontracking.conflicts', fromlist=['x']).conflicted_copies(roots.tracking, loaded)",
     _cf(CF_REGION_AS_BEFORE, "copies-of-other-files") | CF_GONE, TCC),
    ("CF60 what git cannot say ends the fetch in a traceback", REGION,
     "        raise RegionFetchError(str(exc)) from exc\n    if copies:", "        raise\n    if copies:", 
     CF_NO_GIT | CF_NO_GIT_AT_ALL, TCC),
    # step 3.3 as first built refused every writer, and the fetch, for a folder that cannot be listed
    ("CF61 a command is stopped by another arc's folder it cannot list", CONFLICTS,
     "if _is_a_file(entry))\n    except OSError:\n        return []\n",
     "if _is_a_file(entry))\n    except FileNotFoundError:\n        return []\n"
     "    except OSError as exc:\n        raise CopiesUnknown(str(exc)) from exc\n",
     _ids("test_another_arcs_folder_that_cannot_be_listed_stops_no_command", "handoff", "adopt"), TCC),
    # the fix round: what a copy is, and what git is asked (test_conflicts.py)
    ("CF63 git is asked for the name in its own letter case alone", GITIO,
     ":(top,icase,glob)", ":(top,glob)", _ids(CF_SPELLED, *CF_SPELLINGS), TCF),
    ("CF64 git is asked from the tracking root, not from its repository's top", GITIO,
     ":(top,icase,glob)", ":(icase,glob)", _ids(CF_SPELLED, "the-root-in-another-case"), TCF),
    ("CF65 a name in another letter case is the same file on every disk", GITIO,
     "\n            if path.name == file.name or _same_directory_entry(path, file)}\n", "}\n", {CF_SAME_NAME}, TCF),
    ("CF66 a tracked file of that name in any folder will do", GITIO,
     "    place = lru_cache(maxsize=None)(folder_identity)\n", "    place = lambda folder: None\n",
     {CF_SAME_NAME, CF_ANY_NAME, CF_DISK_ONCE}, TCF),
    ("CF67 a symlink is the file it points at", GITIO,
     "os.path.samestat(os.lstat(a), os.lstat(b))", "os.path.samestat(os.stat(a), os.stat(b))", {CF_SAME_NAME}, TCF),
    ("CF68 two folders are compared by their spelling", GITIO,
     "    place = lru_cache(maxsize=None)(folder_identity)\n", "    place = lambda folder: folder\n",
     _ids(CF_SPELLED, "the-root-in-another-case", "the-arcs-folder-in-another-case") | {CF_DISK_ONCE}, TCF),
    ("CF69 the environment may make every pathspec literal", GITIO,
     "[\"git\", \"--no-literal-pathspecs\", \"ls-files\",", "[\"git\", \"ls-files\",", {CF_ANY_NAME}, TCF),
    ("CF70 a backslash in a name is git's escape", GITIO,
     "glob.escape(name.replace(\"\\\\\", \"\\\\\\\\\"))", "glob.escape(name)", {CF_ANY_NAME}, TCF),
    ("CF71 the one owned file is known by its spelling", CONFLICTS,
     "    owned = _the_one_that_is(original, [file.path for found in look_alikes for file in found.originals])\n",
     "    owned = original\n", {CF_ON_DISK}, TCF),
    ("CF72 an arc is known by the spelling the command gave", CONFLICTS,
     "    folder = _the_one_that_is(arcs / arc, [arcs / copy.owner.arc for copy in copies if copy.owner.arc])\n",
     "    folder = None\n", {CF_ON_DISK}, TCF),
    ("CF73 an arc's name is printed as it is", CONFLICTS,
     "{_printable(self.arc)}", "{self.arc}", {CF_PRINTABLE}, TCF),
    ("CF74 an original's name is printed as it is", CONFLICTS,
     "{_shown(copy.original)}", "{copy.original}", {CF_PRINTABLE}, TCF),
    ("CF75 a name is compared with every entry", CONFLICTS,
     "*entries.get(_leading_digits(name), ())", "*(file for group in entries.values() for file in group)",
     {CF_ITS_NUMBER}, TCF),
    ("CF76 a name's number is the one an entry's name carries", CONFLICTS,
     "    return name[:len(name) - len(name.lstrip(\"0123456789\"))]\n", "    return str(number_of(name) or \"\")\n",
     _ids(CF_CLOSEST, "an-entry-without-a-title"), TCF),
    ("CF77 beside one file git is asked about every look-alike", CONFLICTS,
     "[found for found in look_alikes if owned in [file.path for file in found.originals]]", "look_alikes",
     {CF_NOT_ANOTHERS}, TCF),
    ("CF78 a tilde separates too", CONFLICTS,
     "SEPARATORS = \" -_.(\"\n", "SEPARATORS = \" -_.(~\"\n", _ids(CF_NAME, "a-character-that-is-no-separator"), TCF),
    ("CF79 the sentence does not say to commit the right version", CONFLICTS,
     "put it in the owned file and commit that, then", "put it in the owned file, then",
     _ids(CF_SAID, "one", "three", "five"), TCF),
    # the fix round: the commands (test_conflicted_copies.py)
    ("CF80 a tick's file is not one the handoff uses", SCHEMA2,
     "owners=owners, files=_files_ticked(target, payload, elsewhere))", "owners=owners)",
     CF_TICK | CF_TICK_NO_ARC | _ids(CF_AHEAD, "that-copy") | _ids(CF_TWO_TICKS, "first-of-two", "last-of-two"), TCC),
    ("CF81 a tick is refused for any copy elsewhere", SCHEMA2,
     "files=_files_ticked(target, payload, elsewhere))", "files=[copy.original for copy in elsewhere if payload.checkoffs])",
     CF_TICK_WARNED | CF_TICK_NOWHERE | _ids(CF_AHEAD, "that-copy", "a-copy-of-another-file"), TCC),
    ("CF82 every tick is searched for ahead", SCHEMA2,
     "        if not partition(copies, files=[target.base / task.file for task in book])[0]:\n            return []\n", "",
     _ids(CF_AHEAD, "a-copy-of-another-file"), TCC),
    ("CF83 a task the search refuses ends the handoff in a traceback", SCHEMA2,
     "    except (tasks.TaskRefusal, tasks.TaskFilesRefusal, OSError, UnicodeDecodeError):\n",
     "    except (tasks.TaskFilesRefusal, OSError, UnicodeDecodeError):\n", _ids(CF_SEARCH_REFUSES, "no-such-task"), TCC),
    ("CF84 the handoff's arc is judged by its branch", SCHEMA2,
     "owners_a_handoff_uses(target.arc, copies", "owners_a_handoff_uses(target.meta.branch if target.meta else None, copies",
     _ids(CF_OTHER_BRANCH, "handoff"), TCC),
    ("CF85 the arc to close is judged by its branch", LIFECYCLE,
     "    copies = _copies_allowing(here, arc=name)\n", "    copies = _copies_allowing(here, arc=branch)\n",
     _ids(CF_OTHER_BRANCH, "close"), TCC),
    ("CF86 a promote that fails keeps its warnings to itself", HANDOFF_CLI,
     "_result_v2(handle, status, failed, roots, report=report, warnings=warnings,", "_result_v2(handle, status, failed, roots, report=report,",   # 4.2-2
     CF_FAILS, TCC),
    ("CF87 bind says it has nothing to do before it looks at its own record's copy", LIFECYCLE,
     "    warnings = _warnings_here(here, warnings_of(_copies_allowing(here, files=[arc_file])))\n"
     "    _require_unchanged(here.store, arc_file)\n    meta = _open_record(name, arc_file)\n",
     "    _require_unchanged(here.store, arc_file)\n    meta = _open_record(name, arc_file)\n"
     "    warnings = _warnings_here(here, warnings_of(_copies_allowing(here, files=[] if meta.branch == branch "
     "else [arc_file])))\n",
     _cf(CF_ARC_REFUSED, "bind-already-bound-here") | _ids(CF_CANNOT_SAY, "bind"), TCC),
    ("CF88 adopt looks for copies after its commit", LIFECYCLE,
     "    warnings += _copy_warnings(here)\n"
     "    files = scaffold_arc(here.register, name, ArcMeta(key=key, status=\"open\", branch=branch,\n"
     "                                                       created=today(), title=title))\n"
     "    message = f\"{SUBJECT_PREFIX}adopt {name} ({key})\"\n"
     "    return _transaction(lambda undo: Outcome(\n"
     "        \"committed\", name, key, branch, _commit_new_files(here, files, message, undo), warnings=warnings,\n",
     "    files = scaffold_arc(here.register, name, ArcMeta(key=key, status=\"open\", branch=branch,\n"
     "                                                       created=today(), title=title))\n"
     "    message = f\"{SUBJECT_PREFIX}adopt {name} ({key})\"\n"
     "    return _transaction(lambda undo: Outcome(\n"
     "        \"committed\", name, key, branch, _commit_new_files(here, files, message, undo),\n"
     "        warnings=warnings + _copy_warnings(here),\n", _ids(CF_BEFORE, "adopt"), TCC),
    ("CF89 adopt says one of its two warnings", LIFECYCLE,
     "    warnings += _copy_warnings(here)\n", "    warnings = _copy_warnings(here) or warnings\n", CF_BOTH_WARNINGS, TCC),
    ("CF90 adopt is refused for a copy of a shared file", LIFECYCLE,
     "    warnings += _copy_warnings(here)\n",
     "    warnings += warnings_of(_copies_allowing(here, files=[here.roots.tracking / 'context.md']))\n",
     _cf(CF_ARC_WARNED, "adopt") | CF_BOTH_WARNINGS | _ids(CF_GOES_ON, "adopt"), TCC),
    ("CF91 start is refused for a copy in the no-arc sessions", LIFECYCLE,
     "title, today, _warnings_here(here, _copy_warnings(here)))",
     "title, today, _warnings_here(here, warnings_of(_copies_allowing(here, files=[here.roots.tracking / "
     "'sessions/LATEST']))))",
     _cf(CF_ARC_WARNED, "start") | _ids(CF_GOES_ON, "start"), TCC),
    ("CF92 bind is refused for a copy in the no-arc sessions", LIFECYCLE,
     "_copies_allowing(here, files=[arc_file])", "_copies_allowing(here, files=[arc_file, here.roots.tracking / 'sessions/LATEST'])",
     _cf(CF_ARC_WARNED, "bind-every-other-kind"), TCC),
    ("CF93 close is refused for a copy in the no-arc sessions", LIFECYCLE,
     "_copies_allowing(here, arc=name)", "_copies_allowing(here, arc=name, files=[here.roots.tracking / 'sessions/LATEST'])",
     _cf(CF_ARC_WARNED, "close-every-other-kind"), TCC),
    ("CF94 a close that moves tasks is refused for another shared file", LIFECYCLE,
     "partition(copies, files=[path])", "partition(copies, files=[path, here.roots.tracking / 'context.md'])",
     _cf(CF_ARC_WARNED, "close-every-other-kind") | CF_GONE, TCC),
    ("CF95 the shared task file's copy is looked at once the file is there", LIFECYCLE,
     "    _refuse_for(partition(copies, files=[path])[0])\n    if not path.is_file():\n",
     "    _refuse_for(partition(copies, files=[path])[0] if path.is_file() else [])\n    if not path.is_file():\n", CF_GONE, TCC),
    ("CF96 start and adopt are refused where git cannot say", LIFECYCLE,
     "        return (str(exc),)\n", "        raise CheckoutRefusal(str(exc)) from exc\n",
     _ids(CF_GOES_ON, "start", "adopt"), TCC),
    ("CF97 one git process per name", GITIO,
     "        listing = subprocess.run(\n"
     "            [\"git\", \"--no-literal-pathspecs\", \"ls-files\", \"-z\", \"--\", *specs], cwd=self.repo_root,\n"
     "            capture_output=True, encoding=\"utf-8\",\n"
     "            errors=\"surrogateescape\",  # a name that is not UTF-8, as `pathlib` spells it\n"
     "            check=True, env=git_environment())\n"
     "        return [name for name in listing.stdout.split(\"\\0\") if name]\n",
     "        return [name for spec in specs for name in subprocess.run(\n"
     "            [\"git\", \"--no-literal-pathspecs\", \"ls-files\", \"-z\", \"--\", spec], cwd=self.repo_root,\n"
     "            capture_output=True, encoding=\"utf-8\", errors=\"surrogateescape\",\n"
     "            check=True, env=git_environment()).stdout.split(\"\\0\") if name]\n",
     _ids(CF_COST, "handoff-external", "handoff-in-repo", "close", "bind", "summary-external", "summary-in-repo", "region"), TCC),
    ("CF98 a git that cannot be started ends the command in a traceback", CONFLICTS,
     "    except (subprocess.CalledProcessError, OSError) as exc:\n", "    except subprocess.CalledProcessError as exc:\n",
     CF_NO_GIT_AT_ALL, TCC),
    ("CF99 a file outside the repository is an error", GITIO,
     "        self._parts_below(file for file in files if not file.is_absolute())", "        self._parts_below(files)",
     CF_OUTSIDE_ALL, TCC),
    ("CF100 the fetch looks for a copy once the file is there", REGION,
     "    _refuse_a_conflicted_copy(roots, register, target)\n", "    if target.exists():\n        _refuse_a_conflicted_copy(roots, register, target)\n",
     CF_GONE | CF_OUTSIDE_ALL, TCC),
    ("CF101 a copy's line is printed with the breaks its name holds", RESUME_CLI,
     "    return [EngineWarning(on_one_line(line))\n            for line in [*said,",   # T-175; re-anchored by 4.2-10
     "    return [EngineWarning(line)\n            for line in [*said,", CF_ONE_LINE, TCC),
    ("CF102 a symlink is no file", CONFLICTS,
     " or (entry.is_symlink() and os.path.isfile(entry.path))\n", "\n", {CF_SAME_NAME}, TCF),
    ("CF103 start looks for copies after its commit", LIFECYCLE,
     "title, today, _warnings_here(here, _copy_warnings(here)))\n    if worktree is None:\n"
     "        _refuse_an_unborn_branch(here.project, \"start\")\n        _refuse_tracked_changes(here.project)\n"
     "        return _transaction(lambda undo: _start_in_place(here, plan, undo))\n",
     "title, today, () if worktree is None else _warnings_here(here, _copy_warnings(here)))\n    if worktree is None:\n"
     "        _refuse_an_unborn_branch(here.project, \"start\")\n        _refuse_tracked_changes(here.project)\n"
     "        return replace(_transaction(lambda undo: _start_in_place(here, plan, undo)), "
     "warnings=_warnings_here(here, _copy_warnings(here)))\n",
     _ids(CF_BEFORE, "start"), TCC),
    # after the fix round's own review
    ("CF104 a path git lists as it is spelled is looked up on disk all the same", GITIO,
     "        as_spelled = files.intersection(listed)\n", "        as_spelled = set()\n", {CF_DISK_ONCE}, TCF),
    ("CF105 a folder is looked up on disk once per file in it", GITIO,
     "    place = lru_cache(maxsize=None)(folder_identity)\n", "    place = folder_identity\n", {CF_DISK_ONCE}, TCF),
    ("CF106 only the first task ticked is looked for", SCHEMA2,
     "filed).file for task_id in payload.checkoffs]", "filed).file for task_id in payload.checkoffs[:1]]",
     _ids(CF_TWO_TICKS, "last-of-two"), TCC),
    ("CF107 only the last task ticked is looked for", SCHEMA2,
     "filed).file for task_id in payload.checkoffs]", "filed).file for task_id in payload.checkoffs[-1:]]",
     _ids(CF_TWO_TICKS, "first-of-two"), TCC),
    ("CF108 a folder that is no arc's ends the check ahead in a traceback", SCHEMA2,
     "    except (tasks.TaskRefusal, tasks.TaskFilesRefusal, OSError, UnicodeDecodeError):\n",
     "    except (tasks.TaskRefusal, OSError, UnicodeDecodeError):\n",
     _ids(CF_SEARCH_REFUSES, "a-folder-that-is-no-arcs"), TCC),
    ("CF109 a task file that cannot be read ends the check ahead in a traceback", SCHEMA2,
     "    except (tasks.TaskRefusal, tasks.TaskFilesRefusal, OSError, UnicodeDecodeError):\n",
     "    except (tasks.TaskRefusal, tasks.TaskFilesRefusal, UnicodeDecodeError):\n",
     _ids(CF_SEARCH_REFUSES, "unreadable"), TCC),
    ("CF110 a task file that is not UTF-8 ends the check ahead in a traceback", SCHEMA2,
     "    except (tasks.TaskRefusal, tasks.TaskFilesRefusal, OSError, UnicodeDecodeError):\n",
     "    except (tasks.TaskRefusal, tasks.TaskFilesRefusal, OSError):\n",
     _ids(CF_SEARCH_REFUSES, "not-utf-8"), TCC),
    # ---- T-201: a fresh history leaves conflicted copies out (test_fresh_history_copies.py) ----
    ("FH1 a fresh history commits the copies too", STORE_INIT,
     '    _git(folder, "--no-literal-pathspecs", "add", "--all", "--", ".", *left_out)\n',
     '    _git(folder, "--no-literal-pathspecs", "add", "--all")\n',   # re-anchored by the U4 mend
     FH_LEFT_OUT | {FH_STILL_SAID, FH_AGAIN, FH_LETTER_CASE}, TFH),
    ("FH2 the copies are left out without a word", STORE_INIT,
     "planned.warnings + made.warnings, ", "planned.warnings, ",   # re-anchored by row 4.7 (`made`)
     FH_LEFT_OUT | {FH_AGAIN, FH_UNREADABLE, FH_LETTER_CASE}, TFH),
    ("FH3 a name's characters are a pattern", STORE_INIT,
     ":(top,exclude,icase,literal)", ":(top,exclude,icase)", _ids(FH_COPY, "a-name-that-reads-as-a-pattern"), TFH),
    ("FH4 a register that cannot be read ends the command", STORE_INIT,
     "    except (RegistryError, CopiesUnknown) as exc:\n        return (), (f\"{NOT_LOOKED_FOR}",
     "    except CopiesUnknown as exc:\n        return (), (f\"{NOT_LOOKED_FOR}", {FH_UNREADABLE}, TFH),
    ("FH5 a folder with no register is warned about", STORE_INIT,
     "    if not registry.is_file():\n        return (), ()\n", "", {FH_NO_REGISTER}, TFH),
    ("FH6 a folder is excluded in the register's letter case alone", STORE_INIT,
     ":(top,exclude,icase,literal)", ":(top,exclude,literal)", {FH_LETTER_CASE}, TFH),
    # ---- T-175, the wording slice (test_wording_external.py). Every prediction written before the first run. ----
    # the two definitions: the note of what was read, and the name the folder is printed by
    ("WD1 the note says the refs were read whatever was read", ARC_KEYS,
     "    return NOT_FETCHED if on_refs else NO_BRANCH_READ\n", "    return NOT_FETCHED\n", _wd(WD_EXT, *WD_READERS), TWD),
    ("WD2 the note says no branch was read where the refs were", ARC_KEYS,
     "    return NOT_FETCHED if on_refs else NO_BRANCH_READ\n", "    return NO_BRANCH_READ\n", _wd(WD_IN, *WD_READERS), TWD),
    ("WD3 the folder is printed as the working tree under a store", ARC_KEYS,
     "    folder = WORKING_TREE if on_refs else TRACKING_STORE\n", "    folder = WORKING_TREE\n",
     _wd(WD_EXT, *WD_READERS), TWD),
    ("WD4 the folder is printed as the tracking store in-repo", ARC_KEYS,
     "    folder = WORKING_TREE if on_refs else TRACKING_STORE\n", "    folder = TRACKING_STORE\n",
     _wd(WD_IN, *WD_READERS), TWD),
    # each refusal of the key checks takes both from them
    ("WD5 the key refusal prints the place's identity", ARC_KEYS,
     '({_places(record.where, on_refs=on_refs)}) "', "({', '.join(record.where)}) \"", _ids(WD_KEY, WD_EXT), TWD),
    ("WD6 the key refusal keeps the in-repo note", ARC_KEYS,
     "Choose another key. ({note_of_what_was_read(on_refs=on_refs)}.)", "Choose another key. ({NOT_FETCHED}.)",
     _ids(WD_KEY, WD_EXT), TWD),
    ("WD7 the name refusal prints the place's identity", ARC_KEYS,
     "({_places(folder.where, on_refs=on_refs)})", "({', '.join(folder.where)})", _ids(WD_NAME, WD_EXT), TWD),
    ("WD8 the name refusal keeps the in-repo note", ARC_KEYS,
     'not started again. "\n                f"({note_of_what_was_read(on_refs=on_refs)}.)")',
     'not started again. "\n                f"({NOT_FETCHED}.)")', _ids(WD_NAME, WD_EXT), TWD),
    ("WD9 the unreadable-record refusal prints the place's identity", ARC_KEYS,
     "({_places(item.where, on_refs=on_refs)}) cannot be read", "({', '.join(item.where)}) cannot be read",
     _ids(WD_RECORD, WD_EXT), TWD),
    ("WD10 the unreadable-record refusal keeps the in-repo note", ARC_KEYS,
     'then try again. "\n            f"({note_of_what_was_read(on_refs=on_refs)}.)")',
     'then try again. "\n            f"({NOT_FETCHED}.)")', _ids(WD_RECORD, WD_EXT), TWD),
    ("WD11 an unreadable record's remedy is the in-repo one under a store", ARC_KEYS,
     '    if on_refs:\n        return ("Fix or remove it there', '    if True:\n        return ("Fix or remove it there',
     _ids(WD_RECORD, WD_EXT), TWD),
    ("WD12 an unreadable record's remedy is the store's in-repo", ARC_KEYS,
     '    if on_refs:\n        return ("Fix or remove it there', '    if False:\n        return ("Fix or remove it there',
     _ids(WD_RECORD, WD_IN), TWD),
    ("WD13 E2: the refusal says a stale branch can be deleted", ARC_KEYS,
     "(a stale branch is the user's to delete — ask them; a remote-tracking \"",
     '(a stale branch can be deleted; a remote-tracking "', _ids(WD_RECORD, WD_IN), TWD),
    # `st-arc list`: the note on the table and on the JSON apart, and each place it prints
    ("WD14 the table's note is the in-repo one whatever was read", LISTING,
     '    lines.append(f"({note_of_what_was_read(on_refs=on_refs)}.)")\n',
     '    lines.append(f"({note_of_what_was_read(on_refs=True)}.)")\n', _ids(WD_TABLE, WD_EXT), TWD),
    ("WD15 the JSON's note is the in-repo one whatever was read", LISTING,
     '        "note": note_of_what_was_read(on_refs=on_refs),\n', '        "note": note_of_what_was_read(on_refs=True),\n',
     _ids(WD_JSON, WD_EXT), TWD),
    ("WD16 the SEEN column prints the place's identity", LISTING,
     '", ".join(_seen(row.shown.where, on_refs)))', '", ".join(row.shown.where))', _ids(WD_TABLE, WD_EXT), TWD),
    ("WD17 the table's line of an unreadable record prints the place's identity", LISTING,
     "cannot be read ({', '.join(_seen(item.where, on_refs))}): \"", "cannot be read ({', '.join(item.where)}): \"",
     _ids(WD_TABLE, WD_EXT), TWD),
    ("WD18 the JSON's `seen` of an arc is the place's identity", LISTING,
     '"seen": _seen(row.shown.where, on_refs),', '"seen": list(row.shown.where),', _ids(WD_JSON, WD_EXT), TWD),
    ("WD19 the JSON's `seen` of an unreadable record is the place's identity", LISTING,
     '"seen": _seen(item.where, on_refs),', '"seen": list(item.where),', _ids(WD_JSON, WD_EXT), TWD),
    ("WD20 list words its listing as under a store, in-repo", ARC_CLI,
     "    on_refs = refs_hold_arcs(here.roots)   #", "    on_refs = False   #", _wd(WD_IN, WD_TABLE, WD_JSON), TWD),
    ("WD21 the help line of list says every ref again", ARC_CLI,
     'help="every arc, and where it was seen"', 'help="every arc on every ref"', {WD_HELP}, TWD),
    # close: the terminal's line by layout; the JSON left alone
    ("WD22 close says its commit is on the branch under a store", LIFECYCLE,
     "    return _closed_on_its_branch if refs_hold_arcs(roots) else _closed_in_the_store\n",
     "    return _closed_on_its_branch\n", _ids(WD_CLOSE, WD_EXT), TWD),
    ("WD23 close says its commit is in the tracking store, in-repo", LIFECYCLE,
     "    return _closed_on_its_branch if refs_hold_arcs(roots) else _closed_in_the_store\n",
     "    return _closed_in_the_store\n", _ids(WD_CLOSE, WD_IN), TWD),
    ("WD24 close's JSON gains the terminal's line", ARC_CLI,
     '        "commit": closed.commit,\n', '        "commit": closed.commit, "headline": closed.headline,\n',
     {WD_SAME_JSON}, TWD),
    # bind past an unmerged branch: the harm by layout, E1, and the note that stays
    ("WD25 bind names the in-repo harm under a store", LIFECYCLE,
     '    if refs_hold_arcs(roots):\n        return "two branches could mint',
     '    if True:\n        return "two branches could mint', _ids(WD_BIND, WD_EXT), TWD),
    ("WD26 bind names the store's harm in-repo", LIFECYCLE,
     '    if refs_hold_arcs(roots):\n        return "two branches could mint',
     '    if False:\n        return "two branches could mint', _ids(WD_BIND, WD_IN), TWD),
    ("WD27 E1: bind tells its reader to delete the branch", LIFECYCLE,
     'the branch is a leftover — ask the user before deleting "', 'delete "', _ids(WD_BIND, WD_EXT, WD_IN), TWD),
    ("WD28 bind's unmerged refusal says no branch was read (it reads the project's refs)", LIFECYCLE,
     "it), then bind. ({NOT_FETCHED}.)", "it), then bind. ({NO_BRANCH_READ}.)", _ids(WD_BIND, WD_EXT, WD_IN), TWD),
    ("WD29 a --from that names no commit says no branch was read (it reads the project's refs)", LIFECYCLE,
     "names no commit here ({NOT_FETCHED})", "names no commit here ({NO_BRANCH_READ})", _ids(WD_FROM, WD_EXT, WD_IN), TWD),
    # close off the arc's branch: the reason by layout
    ("WD30 close gives the in-repo reason under a store", LIFECYCLE,
     '    if refs_hold_arcs(roots):\n        return "where its tasks and entries are current"',
     '    if True:\n        return "where its tasks and entries are current"', _ids(WD_OFF, WD_EXT), TWD),
    ("WD31 close gives the store's reason in-repo", LIFECYCLE,
     '    if refs_hold_arcs(roots):\n        return "where its tasks and entries are current"',
     '    if False:\n        return "where its tasks and entries are current"', _ids(WD_OFF, WD_IN), TWD),
    # the store check: items 8-11
    ("WD32 a store whose git data is another repository's says a handoff would commit there", STORE_USABLE,
     'A_COMMIT_WOULD_GO_THERE = "a commit of the tracking files would go into that repository. "',
     'A_COMMIT_WOULD_GO_THERE = "a handoff would commit the tracking files into that repository. "',
     _ids(WD_STORE, "another-repositorys-work-tree", "a-work-tree-of-its-own"), TWD),
    ("WD33 a folder that is no store is said twice", STORE_USABLE,
     'cannot be used: it is {kind.value}. "', 'is {kind.value}: it is not a tracking store. "',
     _ids(WD_STORE, *WD_NOT_A_STORE), TWD),
    ("WD34 git's words keep their line break in the store's sentence", STORE_USABLE,
     "    said = on_one_line(answer.stderr or answer.stdout) or", "    said = (answer.stderr or answer.stdout).strip() or",
     _ids(WD_STORE, "an-extension-no-git-knows"), TWD),
    ("WD35 the fold collapses every run of white space, not the line breaks alone", WD_CONSOLE,
     '    return " ".join(line.strip() for line in text.splitlines() if line.strip())\n',
     '    return " ".join(text.split())\n', _ids(WD_FOLD, "spaces-inside-a-line-stay"), TWD),
    ("WD36 a detached store says to check out its branch and run again", STORE_USABLE,
     "Check out its branch first (", "Check out its branch (", _ids(WD_STORE, "a-detached-head"), TWD),
    # item 12: `--region` says why a reader is refused — at the finding, and after a failed load; the summary does not
    ("WD37 a refused region says the store's sentence alone", RESUME_CLI,
     "    return replace(finding, reason=REGION_LEAD_IN + finding.reason)\n", "    return finding\n",
     WD_EVERY_STORE | {WD_T185}, TWD),
    ("WD38 a region refused at its register says the store's sentence alone", RESUME_CLI,
     "finding=said)\n        raise StoreUnusable(said.reason)\n", "finding=finding)\n        raise StoreUnusable(said.reason)\n",
     _ids(WD_STORE, *WD_NOTHING_LOADS), TWD),
    ("WD39 a region refused at the finding says the store's sentence alone", RESUME_CLI,
     "        raise StoreUnusable(said.reason)\n", "        raise StoreUnusable(finding.reason)\n",
     _ids(WD_STORE, *WD_STILL_LOADS) | {WD_T185}, TWD),
    ("WD40 a summary refused at a load says the region is not printed", RESUME_CLI,
     "    if finding is not None:\n        raise StoreUnusable(finding.reason)\n\n\ndef _load_resume_config",
     "    if finding is not None:\n        raise StoreUnusable(REGION_LEAD_IN + finding.reason)\n\n\ndef _load_resume_config",
     _ids(WD_STORE, *WD_NOTHING_LOADS), TWD),
    ("WD41 a summary refused for another work tree's root says the region is not printed", RESUME_CLI,
     "    if finding is not None and finding.in_another_work_tree:\n        raise StoreUnusable(finding.reason)\n",
     "    if finding is not None and finding.in_another_work_tree:\n"
     "        raise StoreUnusable(REGION_LEAD_IN + finding.reason)\n", {WD_T185}, TWD),
    # item 2, the place's IDENTITY: the arcs view's comparison
    ("WD42 the arcs view names the checkout's own record in a disagreement", ARCVIEWS,
     "                 for where in other.where if where != WORKING_TREE]\n", "                 for where in other.where]\n",
     _ids(WD_IDENTITY, WD_IN), TWD),
    # ---- item 2b (found after the ruling, approved the same day — AB-D30): rows and a test file of its own ----
    ("WDB1 the arcs view prints the place's identity for a record that cannot be read", ARCVIEWS,
     '    seen = ", ".join(printed_places(item.where, on_refs=refs_hold_arcs))\n', '    seen = ", ".join(item.where)\n',
     _ids(WDB_VIEW, WD_EXT), TWDB),
    ("WDB2 the arcs view prints the tracking store for it in-repo", ARCVIEWS,
     "printed_places(item.where, on_refs=refs_hold_arcs))", "printed_places(item.where, on_refs=False))",
     _ids(WDB_VIEW, WD_IN), TWDB),
    # ---- T-205, the pins for the wording slice (test_wording_pins.py). Every prediction written before the first run. ----
    # story A: a record ONE place holds is printed by the layout — each row chooses the place by COUNTING the places.
    # WP1's set also holds story E's in-repo cases (its folder is seen in one place too), and WP3's story D's second
    # world (there the SHOWN record is the working tree's alone).
    ("WP1 the name refusal chooses the place by counting the places", ARC_KEYS,
     "({_places(folder.where, on_refs=on_refs)})", "({_places(folder.where, on_refs=len(folder.where) > 1)})",
     _ids(WP_NAME, f"{WD_IN}-start", f"{WD_IN}-adopt") | _ids(WP_NO_RECORD, f"{WD_IN}-start", f"{WD_IN}-adopt"), TWP),
    ("WP2 the key refusal chooses the place by counting the places", ARC_KEYS,
     '({_places(record.where, on_refs=on_refs)}) "', '({_places(record.where, on_refs=len(record.where) > 1)}) "',
     _ids(WP_KEY, WD_IN), TWP),
    ("WP3 the table's SEEN chooses the place by counting the places", LISTING,
     '", ".join(_seen(row.shown.where, on_refs)))', '", ".join(_seen(row.shown.where, len(row.shown.where) > 1)))',
     _ids(WP_SEEN, WD_IN) | _ids(WP_SHOWN_FROM, WD_IN), TWP),
    ("WP4 the JSON's seen of a row chooses the place by counting the places", LISTING,
     '"seen": _seen(row.shown.where, on_refs),', '"seen": _seen(row.shown.where, len(row.shown.where) > 1),',
     _ids(WP_JSON_SEEN, WD_IN), TWP),
    # story B: an empty listing's note follows the layout — each row lets the ROWS choose it
    ("WP5 the table's note is the store's when the listing is empty", LISTING,
     '    lines.append(f"({note_of_what_was_read(on_refs=on_refs)}.)")\n',
     '    lines.append(f"({note_of_what_was_read(on_refs=on_refs and bool(rows))}.)")\n',
     _ids(WP_EMPTY_TABLE, WD_IN), TWP),
    ("WP6 the JSON's note is the store's when the listing is empty", LISTING,
     '        "note": note_of_what_was_read(on_refs=on_refs),\n',
     '        "note": note_of_what_was_read(on_refs=on_refs and bool(rows)),\n',
     _ids(WP_EMPTY_JSON, WD_IN), TWP),
    ("WP7 the table's note is the refs' when a store's listing is empty", LISTING,
     '    lines.append(f"({note_of_what_was_read(on_refs=on_refs)}.)")\n',
     '    lines.append(f"({note_of_what_was_read(on_refs=on_refs or not rows)}.)")\n',
     _ids(WP_EMPTY_TABLE, WD_EXT), TWP),
    ("WP8 the JSON's note is the refs' when a store's listing is empty", LISTING,
     '        "note": note_of_what_was_read(on_refs=on_refs),\n',
     '        "note": note_of_what_was_read(on_refs=on_refs or not rows),\n',
     _ids(WP_EMPTY_JSON, WD_EXT), TWP),
    # story C: a command that commits answers today's JSON — each row moves ONE value, in both layouts at once
    ("WP9 start words its next step another way", LIFECYCLE,
     "f\"this checkout is now on branch '{plan.branch}'. Hand off with \"",
     "f\"this checkout has moved to branch '{plan.branch}'. Hand off with \"",
     _wp_in_both_layouts(WP_TODAY, "start"), TWP),
    ("WP10 bind answers the branch the arc was bound to before", LIFECYCLE,
     '"committed", name, meta.key, branch, _commit_rewrite(', '"committed", name, meta.key, meta.branch, _commit_rewrite(',
     _wp_in_both_layouts(WP_TODAY, "bind"), TWP),
    ("WP11 adopt words its next step with a capital letter", LIFECYCLE,
     'warnings=warnings,\n        next=f"hand off with', 'warnings=warnings,\n        next=f"Hand off with',
     _wp_in_both_layouts(WP_TODAY, "adopt"), TWP),
    ("WP12 close words what stays of a closed arc another way", ARC_CLI,
     'stays, and its key stays taken.")', 'stays, and its key stays reserved.")',
     _wp_in_both_layouts(WP_TODAY, "close"), TWP),
    # story D (asked for by the review of this file, R1): a record the working tree DISAGREES with — the same counting,
    # at the three places that print a disagreement
    ("WP13 the JSON's seen of the OTHER record chooses the place by counting the places", LISTING,
     '"seen": _seen(other.where, on_refs)}', '"seen": _seen(other.where, len(other.where) > 1)}',
     _ids(WP_EDITED_JSON, WD_IN), TWP),
    ("WP14 the disagreement line chooses the OTHER record's place by counting the places", LISTING,
     "{', '.join(_seen(other.where, on_refs))}", "{', '.join(_seen(other.where, len(other.where) > 1))}",
     _ids(WP_EDITED_TABLE, WD_IN), TWP),
    ("WP15 the disagreement line chooses the SHOWN record's place by counting the places", LISTING,
     "shown from {', '.join(_seen(row.shown.where, on_refs))}",
     "shown from {', '.join(_seen(row.shown.where, len(row.shown.where) > 1))}",
     _ids(WP_SHOWN_FROM, WD_IN), TWP),
    # story E (asked for by the second review of this file, F1): the name refusal's note follows the layout where NO
    # arc can be read — each row lets the scan's readable arcs choose it
    ("WP16 the name refusal's note is the store's when no arc can be read", ARC_KEYS,
     'not started again. "\n                f"({note_of_what_was_read(on_refs=on_refs)}.)")',
     'not started again. "\n                f"({note_of_what_was_read(on_refs=on_refs and bool(scan.arcs))}.)")',
     _ids(WP_NO_RECORD, f"{WD_IN}-start", f"{WD_IN}-adopt"), TWP),
    ("WP17 the name refusal's note is the refs' when a store holds no arc that can be read", ARC_KEYS,
     'not started again. "\n                f"({note_of_what_was_read(on_refs=on_refs)}.)")',
     'not started again. "\n                f"({note_of_what_was_read(on_refs=on_refs or not scan.arcs)}.)")',
     _ids(WP_NO_RECORD, f"{WD_EXT}-start", f"{WD_EXT}-adopt"), TWP),
    # ---- T-194, T-195 (test_paths_git_is_handed.py): one row per decision of the contract a test can tell apart.
    # Re-derived in T-194's fix round, part 1 (AB-D31; every set written before the first run, 2026-12-13 22:13). The
    # index's spelling (spelling_git_holds) is now what a read on a ref asks beside the given one, and harvest's name:
    ("GP1 the exact spelling is not looked for first", GITIO,
     "    if given in spellings:\n        return parts\n", "    if False:\n        return parts\n", {GP_TWICE}, TGP),
    ("GP2 a spelling in another letter case is taken without asking whether it is the same file", GITIO,
     "for spelled in spellings if _same_directory_entry(root / spelled, here)),", "for spelled in spellings if True),",
     {GP_ABSENT}, TGP),
    # GP3 kept: below a folder git holds nothing of, the disk's name is now what a ref read asks beside the given
    # spelling (a new arc's folder, as its commit will hold it) — pinned by the unheld test's `name_git_holds`
    ("GP3 below a folder git holds nothing of, the last part is taken as given, not as the disk lists it", GITIO,
     "    return (*parent, name_on_disk(root.joinpath(*parts[:-1]), parts[-1]))\n",
     "    return (*parent, parts[-1])\n", _ids(GP_UNHELD, "arcs/ALPHA", "ARCS/ALPHA"), TGP),
    ("GP4 a part that is not on disk is not handed as given", GITIO,
     "_same_directory_entry(folder / other, folder / name)), name)\n",
     "_same_directory_entry(folder / other, folder / name)), name.lower())\n",
     # (not the premise's name no folder answers to since part 3: `keys.arc_name_as_its_folder_spells` keeps a name
     # as typed unless the entry is a FOLDER, so a lower-cased miss reaches no answer)
     {GP_ABSENT}, TGP),
    ("GP5 git is asked what its index holds for every path", GITIO,
     # (and, since part 3, the A2 world's process list: `subfolders` asks the folder's spellings once PER REF — run)
     "        if self._held is None:\n", "        if True:\n", {GP_ONCE, GP_E3} | _ids(GP_COMMANDS, "ignores-letter-case"),
     TGP),
    ("GP6 a switch keeps what the index held", ARC_GITOPS,
     '        self.forget_the_index()\n        self._step(["switch", "-q", "--no-guess", branch])\n',
     '        self._step(["switch", "-q", "--no-guess", branch])\n',
     # (not the commands' count: `st-arc start` lists again through the NEW checkout's adapter that
     # `lifecycle._branch_point_checkout` builds after its switch — read in the code, and this row's run)
     _ids(GP_SWITCH, "switch", "switch-whose-post-checkout-hook-fails"), TGP),
    ("GP7 a detaching switch keeps what the index held", ARC_GITOPS,
     '        self.forget_the_index()\n        self._step(["switch", "-q", "--detach", commit])\n',
     '        self._step(["switch", "-q", "--detach", commit])\n', _ids(GP_SWITCH, "switch_detached"), TGP),
    ("GP8 every disk is taken to ignore letter case", GITIO,
     '    return _same_directory_entry(root / ".git", root / ".GIT")\n', "    return True\n",
     {GP_CONTROL, GP_BIND_CLOSE} | _ids(GP_COMMANDS, "tells-letter-case-apart") | _ids(GP_E2, "tells-letter-case-apart"),
     TGP),
    ("GP16 a ref is asked under the spelling the disk lists, not the one git's index holds", GITIO,
     "    in_the_index = _spelling_in_the_index(parts, root, held)\n", "    in_the_index = None\n",
     # (not the switch cases: a switch that empties a folder re-creates it as the new index spells it, so the disk
     # follows the index there — `ls -a` after a switch, 2026-12-13)
     {GP_TWICE}, TGP),
    ("GP17 the listing of the index must be UTF-8", GITIO,
     '                                 encoding="utf-8", errors="surrogateescape", check=True, env=git_environment())\n',
     '                                 encoding="utf-8", check=True, env=git_environment())\n', {GP_INDEX_UTF8}, TGP),
    # AB-D31 (1): every pathspec under letter-case magic, `--no-literal-pathspecs` first, the root a plain `.`
    ("GP18 the letter-case magic is dropped: a pathspec is the path as given", GITIO,
     '    return f":(top,icase,literal){spelled}" if any_letter_case and parts else spelled\n', "    return spelled\n",
     # (not the arc-name doors since part 2: the name is spelled as its folder before any path is built, so git is
     # handed the true case there; and the absent-part test since it asks git, C7 — run 2026-12-14)
     _ids(GP_S1, *GP_ROOT_DOORS) | _ids(GP_S2, *GP_ROOT_DOORS) | GP_GIVEN_IS_NOT_THE_INDEX
     | _ids(GP_DEFAULT, ".Claude") | {GP_ABSENT, GP_GONE, GP_TWICE, GP_INDEX_UTF8, GP_LITERAL_ENV, GP_C2, GP_TWOSP, GP_X3, GP_TRANSACTION}
     | GP_SUBCS | {GP_E1} | _ids(GP_E2, "ignores-letter-case")
     | _ids(GP_UNHELD, "arcs/ALPHA", "ARCS/ALPHA") | _ids(GP_ROLLBACK, "a-folder-git-holds", "a-folder-git-holds-nothing-of")
     | {GP_READERS} | _ids(GP_STRAY, "in-repo-control-disk-as-the-index")
     | _ids(GP_MP_SEE, *(f"{world}-{paths}" for world in GP_MP_DIFFER for paths in ("A-files", "B-folder")))
     | _ids(GP_MP_UNDO, *(f"{world}-{paths}" for world in GP_MP_DIFFER for paths in ("A-files", "B-folder"))), TGP),
    ("GP19 --no-literal-pathspecs is not put before the subcommand", GITIO,
     '        flags = ["--no-literal-pathspecs"] if blind else ["--literal-pathspecs"] if literal else []\n',
     '        flags = [] if blind else ["--literal-pathspecs"] if literal else []\n',
     {GP_LITERAL_ENV} | _ids(GP_E2, "ignores-letter-case"), TGP),
    ("GP20 the root is handed under the magic, followed by a dot", GITIO,
     '    return f":(top,icase,literal){spelled}" if any_letter_case and parts else spelled\n',
     '    return f":(top,icase,literal){spelled}" if any_letter_case else spelled\n', {GP_ROOT}, TGP),
    ("GP24 a pathspec call lists the index", GITIO,
     "        parts = self._parts_below(paths)\n        blind",
     "        parts = [self._as_git_holds(each) for each in self._parts_below(paths)]\n        blind",
     # (and, since part 3, the failed step's message: it echoes `.claude/new.md`, the index's spelling, not the
     # `.CLAUDE/new.md` git was handed — run)
     {GP_TRANSACTION, GP_ONCE} | _ids(GP_E2, "ignores-letter-case"), TGP),
    # AB-D31 (2): a read on a ref asks under the given spelling AND the index's, the two deduplicated
    ("GP21 a ref is asked under the index's spelling alone", GITIO,
     "        return tuple(dict.fromkeys((given, held)))\n", "        return (held,)\n",
     {GP_A2, GP_READERS, GP_E1, GP_E3, GP_E4}, TGP),
    ("GP22 a ref is asked under the given spelling alone", GITIO,
     "        return tuple(dict.fromkeys((given, held)))\n", "        return (given,)\n",
     # (not the counts: the index's spelling is still computed, so the listing still happens — measured)
     # (not the arc-name door since part 2: the name reaches the refs as its folder spells it)
     GP_SWITCHES | {GP_INDEX_UTF8, GP_E1, GP_E4} | _ids(GP_S2, *GP_ROOT_DOORS), TGP),
    ("GP23 the two spellings of a ref read are not deduplicated", GITIO,
     "        return tuple(dict.fromkeys((given, held)))\n", "        return (given, held)\n", {GP_A2}, TGP),
    ("GP25 a switch forgets the index only after its step", ARC_GITOPS,
     '        self.forget_the_index()\n        self._step(["switch", "-q", "--no-guess", branch])\n',
     '        self._step(["switch", "-q", "--no-guess", branch])\n        self.forget_the_index()\n',
     _ids(GP_SWITCH, "switch-whose-post-checkout-hook-fails"), TGP),
    ("GP26 only a .git FOLDER says the disk ignores letter case", GITIO,
     '    return _same_directory_entry(root / ".git", root / ".GIT")\n',
     '    return (root / ".git").is_dir() and _same_directory_entry(root / ".git", root / ".GIT")\n',
     # (not the external door since part 2: the arc is named as its folder spells it; and since part 3 the SUBC world
     # in an EXTERNAL store, the second review's E6: the store's `.git` is a file, its new entry left out)
     {GP_C2} | _ids(GP_SUBC, "external-store"), TGP),
    # 4.2, harvest reads git's names:
    ("GP9 harvest spells the tracking root's name as the caller did", HARVEST_PY,
     "    root = SubprocessGit(roots.project).name_git_holds(roots.tracking)\n",
     "    root = roots.tracking.relative_to(roots.project).as_posix()\n",
     _ids(GP_S2, "root-below-true-case-parents", "root-and-parents-in-another-case"), TGP),
    ("GP10 harvest asks git for the top again before it calls a root external", HARVEST_PY,
     "    if roots.is_external:\n        return lambda name: False\n",
     "    if Roots(work_tree_top(roots.project), roots.tracking).is_external:\n        return lambda name: False\n",
     {GP_HARVEST}, TGP),
    # 4.3-4.5, a top as git prints it:
    ("GP11 the top git prints loses its white space", ROOTS,
     "    top = path_git_printed(answer.stdout)\n", "    top = answer.stdout.strip()\n", GP_WHITE, TGP),
    ("GP12 init's top loses its white space", STORE_INIT,
     "    root = Path(path_git_printed(top.stdout))\n", "    root = Path(top.stdout.strip())\n", {GP_INIT}, TGP),
    ("GP13 a path git printed is stripped of every white space", ROOTS,
     '    return answer[:-1] if answer.endswith("\\n") else answer\n', "    return answer.strip()\n",
     GP_WHITE | {GP_INIT, GP_GIT_DATA_INIT, GP_GIT_DATA_RUNS}, TGP),
    ("GP14 a top must be UTF-8", ROOTS,
     '                            errors="surrogateescape",  # a top whose name is not UTF-8, as `pathlib` spells it\n',
     "", {GP_TOP_UTF8}, TGP),
    ("GP15 a top given with a .. part keeps it", ROOTS,
     '    if ".." in Path(path).parts:\n', "    if False:\n", {GP_DOT_DOT}, TGP),
    # T-194's fix round, part 2 (2026-12-14; every set written before the first run). AB-D31 (4): an arc is named by
    # its folder — at each of the four boundaries that take a name, the name as typed:
    # (re-anchored in part 3: the lookup moved from `arcs/cli` into `lifecycle.bind` / `close`, contract 4.1)
    ("GP27 st-arc bind / close carry the arc's name as typed", LIFECYCLE,
     "    return here, arc_name_as_its_folder_spells(here.roots, here.register, name)\n",
     "    return here, name\n", GP_ARC_NAME_DOOR | {GP_STORE_DOOR}, TGP),
    ("GP28 st-handoff stages and writes --arc as typed", HANDOFF_CLI,
     "        return _stage_v2(_arc_as_its_folder_spells(args, roots, register), roots, register, repos)\n",   # 4.2-2
     "        return _stage_v2(args, roots, register, repos)\n",
     # the store door stays green: the stage's refusal prints git's own names (4.2-5, mend 9), whatever was typed
     GP_ARC_NAME_DOOR, TGP),
    ("GP29 st-resume names the arc as typed", RESUME_CLI,
     "    return _arc_context(roots, register, arc_name_as_its_folder_spells(roots, register, arc), date, root=root,\n",
     "    return _arc_context(roots, register, arc, date, root=root,\n", GP_ARC_NAME_DOOR | {GP_STORE_DOOR}, TGP),
    ("GP30 st-harvest --arc names the arc as typed", HARVEST_PY,
     "    arc = arc_name_as_its_folder_spells(roots, register, arc)\n", "", GP_ARC_NAME_DOOR, TGP),
    ("GP31 a name no folder answers to is not kept as typed", ARC_KEYS,
     # (re-anchored in part 3: the name the disk lists is kept only for a FOLDER, 4.3)
     "    return listed if (arcs / listed).is_dir() else name\n",
     "    return listed if (arcs / listed).is_dir() else name.lower()\n", _ids(GP_PREMISE, "schema-2"), TGP),
    # T-195's sites (the review's C1, A1): exactly ONE newline off what git printed, at each site
    ("GP32 a path git printed loses every trailing newline", ROOTS,
     '    return answer[:-1] if answer.endswith("\\n") else answer\n', '    return answer.rstrip("\\n")\n',
     _ids(GP_SPACE, "newline"), TGP),
    ("GP33 the clone's common dir (where an external root's runs land) is stripped", ROOTS,
     "    common_dir = Path(path_git_printed(result.stdout))\n", "    common_dir = Path(result.stdout.strip())\n",
     {GP_GIT_DATA_RUNS}, TGP),
    ("GP34 the clone's common dir st-tracking init names the store after is stripped", STORE_INIT,
     '    common = (root / path_git_printed(_git(root, "rev-parse", "--git-common-dir"))).resolve()\n',
     '    common = (root / _git(root, "rev-parse", "--git-common-dir").strip()).resolve()\n', {GP_GIT_DATA_INIT}, TGP),
    # contract 4.5: each reader of ANOTHER ref asked under ONE spelling alone — the index's
    ("GP35 ArcOnRef.read asks a ref under the index's spelling alone", ARCREF,
     "        found = self.git.objects_on_refs([(self.ref, path)])[0]\n",
     "        found = self.git.objects_on_refs([(self.ref, Path(self.git.repo_root) / self.git.name_git_holds(path))])[0]\n",
     {GP_READERS}, TGP),
    ("GP36 ArcOnRef.name asks a ref under the index's spelling alone", ARCREF,
     "        spellings = self.git.spellings_on_a_ref(path)\n", "        spellings = (self.git.name_git_holds(path),)\n",
     {GP_READERS}, TGP),
    ("GP37 ArcOnRef.files_in asks a ref under the index's spelling alone", ARCREF,
     '        specs = [f"{spelled}/" for spelled in self.git.spellings_on_a_ref(folder)]\n',
     '        specs = [f"{self.git.name_git_holds(folder)}/"]\n', {GP_READERS, GP_E3}, TGP),
    ("GP38 SubprocessGit.files_in asks a ref under the index's spelling alone", GITIO,
     "                for tries in self._on_refs(folders)]\n",
     "                for tries in self._on_refs([(ref, Path(self.repo_root) / self.name_git_holds(folder))\n"
     "                                            for ref, folder in folders])]\n", {GP_READERS, GP_E4}, TGP),
    ("GP39 the recent-sessions view reads a ref's entries under the index's spelling alone", ARCVIEWS,
     "for spec, answer in filter(None, git.objects_on_refs(wanted))]",
     "for spec, answer in filter(None, git.objects_on_refs([(ref, Path(git.repo_root) / git.name_git_holds(path))"
     " for ref, path in wanted]))]", {GP_READERS}, TGP),
    ("GP40 AB-D23 reads the arc's record on every ref under the index's spelling alone", ELSEWHERE,
     "git.objects_on_refs([(ref, arc_file) for ref in refs])",
     "git.objects_on_refs([(ref, Path(git.repo_root) / git.name_git_holds(arc_file)) for ref in refs])",
     {GP_READERS}, TGP),
    ("GP41 the last change of a ref's record is looked for under the index's spelling alone", GITIO,
     '        listing = self._run(self._pathspec_call(["log", "-1", "--format=%H", ref], [path], literal=True))\n',
     '        listing = self._run(["--literal-pathspecs", "log", "-1", "--format=%H", ref, "--",'
     " self.name_git_holds(path)])\n", {GP_READERS}, TGP),
    ("GP42 a ref's states of the record are looked for under the index's spelling alone", GITIO,
     '        listing = self._run(self._pathspec_call(["log", "-m", "--no-renames", "--format=", "--raw", "--no-abbrev",'
     ' ref],\n                                                [path], literal=True))\n',
     '        listing = self._run(["--literal-pathspecs", "log", "-m", "--no-renames", "--format=", "--raw",'
     ' "--no-abbrev", ref, "--", self.name_git_holds(path)])\n', {GP_READERS}, TGP),
    # T-194's fix round, part 3 (2026-12-14; every set written before the first run): the second review's drifts D8,
    # D2, D3, D4 and their twins, verbatim where the review wrote them, and the decisions of contract 4.1-4.3.
    ("GP43 a folder found on a ref is named under the GIVEN spelling, not the one that ref holds (D8)", GITIO,
     '                found.extend((ref, f"{spelled}/{name}") for name in names[oid])\n',
     '                found.extend((ref, f"{tries[0][0]}/{name}") for name in names[oid])\n', {GP_E1, GP_E4}, TGP),
    ("GP44 a failed git step prints the plain paths, not the arguments git was given (D2)", ARC_GITOPS,
     '            raise GitStepError(f"`git {\' \'.join(args)}` failed: {said}")\n',
     '            plain = [a.replace(":(top,icase,literal)", "") for a in args if a != "--no-literal-pathspecs"]\n'
     '            raise GitStepError(f"`git {\' \'.join(plain)}` failed: {said}")\n',
     _ids(GP_E2, "ignores-letter-case"), TGP),
    ("GP45 the second spelling of a ref read is asked in a cat-file of its own (D3)", GITIO,
     '        answers = iter(self.read_objects([f"{ref}:{spelled}" for ref, spellings in asked for spelled in spellings]))\n'
     "        return [[(spelled, next(answers)) for spelled in spellings] for _, spellings in asked]\n",
     '        firsts = self.read_objects([f"{ref}:{spellings[0]}" for ref, spellings in asked])\n'
     '        more = [f"{ref}:{spelled}" for ref, spellings in asked for spelled in spellings[1:]]\n'
     "        rest = iter(self.read_objects(more) if more else [])\n"
     "        return [[(spellings[0], first), *((spelled, next(rest)) for spelled in spellings[1:])]\n"
     "                for (_, spellings), first in zip(asked, firsts)]\n", {GP_E3}, TGP),
    ("GP46 subfolders stops at the first spelling a ref holds (D4)", GITIO,
     '                found.extend((ref, f"{spelled}/{name}") for name in names[oid])\n',
     '                found.extend((ref, f"{spelled}/{name}") for name in names[oid])\n                break\n',
     {GP_E4}, TGP),
    ("GP47 files_in reads a ref under the first spelling alone (D4's twin)", GITIO,
     '        return [list(dict.fromkeys(name for _, answer in tries if answer is not None and answer[1] == "tree"\n',
     '        return [list(dict.fromkeys(name for _, answer in tries[:1] if answer is not None and answer[1] == "tree"\n',
     {GP_E4}, TGP),
    ("GP48 files_in names a file the ref holds under both spellings twice", GITIO,
     '        return [list(dict.fromkeys(name for _, answer in tries if answer is not None and answer[1] == "tree"\n',
     '        return [list(list(name for _, answer in tries if answer is not None and answer[1] == "tree"\n',
     {GP_E4}, TGP),
    ("GP49 ArcOnRef.files_in lists each spelling in an ls-tree of its own", ARCREF,
     '        listing = self.git._run(["--literal-pathspecs", "ls-tree", "-z", self.ref, "--", *specs])\n',
     '        listing = type("Listing", (), {"stdout": "".join(self.git._run(["--literal-pathspecs", "ls-tree", "-z",'
     ' self.ref, "--", spec]).stdout for spec in specs)})\n', {GP_E3}, TGP),
    ("GP50 st-arc bind looks the arc's name up in arcs/cli again (one git config more)", ARC_CLI,
     "    return _written(lifecycle.bind(project, args.name))\n",
     '    return _written(lifecycle.bind(project, (__import__("sessiontracking.roots", fromlist=["resolve_roots"])'
     ".resolve_roots(project), args.name)[1]))\n", {GP_BIND_CLOSE}, TGP),
    ("GP51 st-resume --region --arc keeps the arc's name as typed", REGION,
     "    arc = None if arc is None else arc_name_as_its_folder_spells(roots, register, arc)\n", "", {GP_REGION}, TGP),
    ("GP52 a FILE in the arcs folder renames the arc typed (D1)", ARC_KEYS,
     "    return listed if (arcs / listed).is_dir() else name\n", "    return listed\n", {GP_FILE_ENTRY}, TGP),
    # ---- AB-D31 (5) (test_paths_not_ascii.py): a part holding a letter outside ASCII, spelled as the disk lists it
    ("GN1 no part is spelled as the disk lists it before the magic", GITIO,
     "        spelled = [outside_ascii_as_the_disk_lists(Path(self.repo_root), each) for each in parts] if blind else"
     " parts\n", "        spelled = parts\n", GN_HELD | {GN_LISTED}, TNA),
    ("GN2 a pure-ASCII part is looked up too", GITIO,
     "        outside_ascii = not part.isascii()\n", "        outside_ascii = True\n", {GN_LISTED}, TNA),
    ("GN5 only an isalpha() letter outside ASCII is looked up (a folded character like the circled a is not)", GITIO,
     "        outside_ascii = not part.isascii()\n",
     "        outside_ascii = any(not letter.isascii() and letter.isalpha() for letter in part)\n",
     _ids("test_a_held_name_outside_ascii_handed_in_another_case_is_seen_staged_undone_and_committed",
          "a-circled-letter"), TNA),
    ("GN3 a listed name that differs in letter case is taken without the identity check", GITIO,
     "other.lower() == name.lower() and _same_directory_entry(folder / other, folder / name)), name)",
     "other.lower() == name.lower()), name)", _ids(GN_NOT_ON_DISK, "kelvin-sign"), TNA),
    ("GN4 the disk is asked on a disk that tells letter case apart too", GITIO,
     "for each in parts] if blind else parts\n", "for each in parts]\n", {GN_CONTROL}, TNA),
    # ---- Phase 3 Exit, step 0b: st-harvest --arc asks whether its store can be used (the user's ruling of 2026-12-14).
    # ---- Every set written before its row's first run (2026-12-14).
    # ---- RE-DERIVED in step 0c (2026-12-15), before any run, for its three tests and the whole-world snapshot: HS1
    # ---- gains the parse and T-185-words stories, HS3 the parse story, HS6 and HS9 the T-185-words story (through
    # ---- HS_EVERY_WARNING); each other row walked through the three and through the widened verdict, unchanged.
    # HS1 + parse (no finding: the parser's words) + t185-words (no `!` line)
    ("HS1 st-harvest --arc never asks the store", HARVEST_PY,
     "    finding = _store_finding_for_a_reader(roots)  # ONCE per command, before anything loads (step 0b)\n",
     "    finding = None\n",
     HS_NOTHING | {HS_T185} | HS_STILL | HS_SAME_LINE | HS_OWN_ALL | {HS_EXTERNAL_GIT, HS_FOLD, HS_SWALLOW}
     | _ids(HS_ONCE, "usable-with-arc", "the-load-succeeds-with-arc", "the-load-fails-with-arc")
     | {HS_PARSE, HS_T185_WORDS}, THS),
    # asked on the legacy path too — without --arc, and a second time on --arc's fallback
    ("HS2 the store is asked without --arc", HARVEST_PY,
     "    try:\n        seed = legacy_seed(repo_root)\n",   # re-anchored by 4.2-2: the boundary is chosen in legacy_seed
     "    for line in _warning_lines(_store_finding_for_a_reader(resolve_roots(repo_root))):\n"
     "        print(line, file=err)\n    try:\n        seed = legacy_seed(repo_root)\n",
     # 4.2-3m: + the in-repo pin of plain harvest — the drift resolves the roots there too (a `config` process)
     {HS_NO_ARC, HS_NO_ARC_GIT, "test_in_repo_harvest_without_arc_starts_the_git_processes_it_started_before"}
     | _ids(HS_OWN, "records-no-handoff-yet")
     | _ids(HS_ONCE, "usable-without-arc", "the-load-succeeds-without-arc", "the-load-fails-without-arc",
            "usable-with-arc", "the-load-succeeds-with-arc"), THS),
    # HS3 + parse (step 0c): a register that does not parse under a finding says the parser's words
    ("HS3 a register that fails to load is refused in its own words (File not found), not the store's", HARVEST_PY,
     "    except RegistryError:\n        _refuse_with(finding)\n", "    except RegistryError:\n", HS_NOTHING | {HS_PARSE},
     THS),
    ("HS4 a root in another work tree is listed under a warning line, not refused (T-185)", HARVEST_PY,
     "    _refuse_another_work_trees_root(finding)\n", "", {HS_T185}, THS),
    # no real store hands the line a sentence holding a line break (T-175 folds git's where it is made): the direct pin
    ("HS5 the warning line keeps the sentence's line breaks", HARVEST_PY,
     "[WARNING_LEAD_IN + on_one_line(finding.reason)]", "[WARNING_LEAD_IN + finding.reason]", {HS_FOLD}, THS),
    ("HS6 the warning line goes to stdout", HARVEST_PY,
     "        print(line, file=err)\n", "        print(line, file=out)\n", HS_EVERY_WARNING, THS),
    ("HS7 the warning line comes after harvest's own notes and refusals", HARVEST_PY,
     "    for line in _warning_lines(finding):\n        print(line, file=err)\n"
     "    return _harvest_from_the_record(roots, register, arc, out, err)\n",
     "    done = _harvest_from_the_record(roots, register, arc, out, err)\n"
     "    for line in _warning_lines(finding):\n        print(line, file=err)\n    return done\n",
     HS_OWN_ALL | {HS_FOLD}, THS),
    ("HS8 the reader's guard lets a UnicodeDecodeError through", HARVEST_PY,
     "    except (OSError, RuntimeError, UnicodeDecodeError):\n", "    except (OSError, RuntimeError):\n",
     {HS_NOT_UTF8}, THS),
    ("HS9 the lead-in is reworded in harvest alone", HARVEST_PY,
     'WARNING_LEAD_IN = "! a handoff would be refused here — "',
     'WARNING_LEAD_IN = "! a handoff would be refused from here — "', HS_EVERY_WARNING, THS),
    # a second, UNGUARDED ask on the arc's record path: more processes, and a raise where the chain cannot be asked
    ("HS10 the store is asked again once the register is in hand", HARVEST_PY,
     "    — after a note on ``err`` — when its record cannot be used and the legacy boundary must be.\"\"\"\n",   # 4.2-2
     "    — after a note on ``err`` — when its record cannot be used and the legacy boundary must be.\"\"\"\n"
     "    store_finding(roots)\n",
     _ids(HS_ONCE, "usable-with-arc", "the-load-succeeds-with-arc") | {HS_EXTERNAL_GIT, HS_NOT_UTF8, HS_UNLISTED}, THS),
    ("HS11 the reader's guard swallows every error", HARVEST_PY,
     "    except (OSError, RuntimeError, UnicodeDecodeError):\n", "    except Exception:\n", {HS_SWALLOW}, THS),
    # HS12 re-derived for the schema-1/T-185 test added after its first run (unfitted, T-185 refuses first there)
    ("HS12 a schema-1 register is not fitted to the root before the finding is read", HARVEST_PY,
     "    check_v1_register_fits(roots, register)\n", "", {HS_SCHEMA_1, HS_SCHEMA_1_T185}, THS),
    # added after the advisor's review, sets written before their first run: the guard removed (XU22's twin), and 4.2's
    # items 2 and 3 swapped (XU8's twin)
    ("HS13 the reader asks the chain unguarded", HARVEST_PY,
     "    try:\n        return store_finding(roots)\n    except (OSError, RuntimeError, UnicodeDecodeError):\n"
     "        return None\n",
     "    return store_finding(roots)\n", {HS_NOT_UTF8, HS_UNLISTED, HS_LOOP}, THS),
    ("HS14 T-185 is refused before the schema-1 check", HARVEST_PY,
     "    check_v1_register_fits(roots, register)\n    _refuse_another_work_trees_root(finding)\n",
     "    _refuse_another_work_trees_root(finding)\n    check_v1_register_fits(roots, register)\n",
     {HS_SCHEMA_1_T185}, THS),
    # ---- step 0c (2026-12-15): the review's drifts D1, D2, D3, D3a and D14 (its tools/drift.py), every set written before
    # ---- the first run; the test file's sha256 and the time are in the mender's report. D2, D3 and D3a write on a path
    # ---- a story's FIRST run takes too: a story that runs the command before its snapshot already holds the write
    # ---- (`then_nothing_was_written` says so) — unless its builder then points the root elsewhere (D3's beside-folder).
    ("HS15 a failed load under a finding is refused in the store's words only when the file is missing", HARVEST_PY,
     "    except RegistryError:\n        _refuse_with(finding)\n        raise\n",
     "    except RegistryError as exc:\n        _refuse_with(finding if \"File not found\" in str(exc) else None)\n"
     "        raise\n", {HS_PARSE}, THS),
    # the warned path, past the load: only the stories with no first run before their snapshot
    ("HS16 st-harvest --arc makes a folder in the clone's git folder", HARVEST_PY,
     "    for line in _warning_lines(finding):\n",
     "    (roots.project / \".git\" / \"session-tracking\" / \"stray\").mkdir(parents=True, exist_ok=True)\n"
     "    for line in _warning_lines(finding):\n", HS_LISTS | {HS_NO_SUCH, HS_NO_HANDOFF}, THS),
    # HS16's stories, and those whose root was pointed elsewhere after the first run (the unlisted one: a plain copy)
    ("HS17 st-harvest --arc makes a folder beside the tracking root", HARVEST_PY,
     "    for line in _warning_lines(finding):\n",
     "    (roots.tracking.parent / \"stray beside the store\").mkdir(exist_ok=True)\n"
     "    for line in _warning_lines(finding):\n",
     HS_LISTS | {HS_NO_SUCH, HS_NO_HANDOFF, HS_UNLISTED, HS_T185_WORDS} | HS_STILL_REPOINTED, THS),
    # every --arc story with no first run, the two linked-tree ones among them (their tree is `work/proj-side`)
    ("HS18 st-harvest --arc writes a stray file into the work tree it runs for", HARVEST_PY,
     "    try:\n        roots, register, finding = _the_register_as_the_store_allows(project)\n",
     "    (project / \"stray.txt\").write_text(\"x\\n\", encoding=\"utf-8\")\n"
     "    try:\n        roots, register, finding = _the_register_as_the_store_allows(project)\n",
     HS_NOTHING | HS_LISTS | {HS_PARSE, HS_PARSE_CONTROL, HS_T185, HS_SCHEMA_1_T185, HS_NO_SUCH, HS_NO_HANDOFF,
                              HS_SCHEMA_1, HS_LOOP}, THS),
    ("HS19 T-185 is decided by the sentence's words, not the finding's flag", HARVEST_PY,
     "    if finding is not None and finding.in_another_work_tree:\n",
     "    if finding is not None and \"another work tree of this repository\" in finding.reason:\n",
     {HS_T185_WORDS}, THS),
    # ---- Phase 3 Exit, step 1: the Exit's own test. Every set written before the row's first run (2026-12-15) but
    # ---- EX3's and EX30's, re-derived after it (the reason beside each). A world is built once, so a drift on a step
    # ---- every world takes reddens more than one clause: each set is walked through all six worlds.
    # the cycle
    ("EX1 an amend's commit is titled otherwise", SCHEMA2,
     'AMEND_TITLE = "amend"\n', 'AMEND_TITLE = "amended"\n', EX_STORE_HISTORY, TEX),
    ("EX2 the runs folder is the project's top, not its git folder", RUNLOG,
     "    return read_git_common_dir(roots.project) / CLONE_RUNS\n", "    return roots.project / CLONE_RUNS\n",
     EX_PROJECT | EX_RUNS | EX_RESENT | {EX_COPY_PROMOTE}, TEX),
    # a checkoff written as `[X]` fails the verifier's own `[x]`: handoff 2's STAGE is refused, and the cycle after it
    # moves (the resend is stale anyway — handoff 1 changed its regions). RE-DERIVED after its first run (2026-12-15):
    # EX_RUNS added — handoff 2's promote is never reached, and the run-directory claim reddens on that premise.
    ("EX3 a checkoff ticks `[X]`", EX_APPLIER,
     'flipped_interior = region.interior.replace("[ ]", "[x]", 1)',
     'flipped_interior = region.interior.replace("[ ]", "[X]", 1)',
     EX_STORE_HISTORY | EX_CHECKOFF | EX_HEAD | EX_SUMMARY | EX_RUNS, TEX),
    ("EX4 last_handoff_head is the store's HEAD (XH4's drift)", SCHEMA2,
     "    head = (git if project_git is None else project_git).head()\n", "    head = git.head()\n",
     EX_HEAD | EX_HARVEST_CYCLE | {EX_MOVED_HARVEST, EX_GONE_HARVEST}, TEX),
    ("EX5 the recent sessions oldest first", EX_ARCVIEWS,
     "entries.sort(key=lambda entry: entry.written, reverse=True)",
     "entries.sort(key=lambda entry: entry.written, reverse=False)", EX_SUMMARY, TEX),
    # the resend also files ZA-1 and ZA-2, which the files hold: refused all the same, in other words, `-failed`
    ("EX6 a stale base is never refused (G1's drift)", ORCHESTRATOR,
     "    if now != base:\n", "    if False:\n", EX_RESENT, TEX),
    ("EX7 the clone's runs folder loses its session-tracking folder", RUNLOG,
     'CLONE_RUNS = Path("session-tracking") / "handoff-runs"', 'CLONE_RUNS = Path("handoff-runs")',
     EX_RUNS | {EX_COPY_PROMOTE}, TEX),
    ("EX8 close moves no open task", LIFECYCLE,
     "    if not moved:\n        return _ClosePlan({}, (), None)\n    role = _destination(",
     "    if True:\n        return _ClosePlan({}, (), None)\n    role = _destination(", EX_CLOSE, TEX),
    # the folder moved
    ("EX9 the stale pointer's sentence loses the mend", STORE_USABLE,
     'f"If the folder moved, `st-tracking init --external <new path>` adopts it at its new place; "',
     'f"If the folder moved, adopt it at its new place; "', _ids(EX_MOVED_REFUSED, *EX_EIGHT), TEX),
    ("EX10 harvest's failed load is refused in its own words (HS3's drift)", HARVEST_PY,
     "    except RegistryError:\n        _refuse_with(finding)\n", "    except RegistryError:\n",
     _ids(EX_MOVED_REFUSED, "harvest"), TEX),
    ("EX11 a re-pointed clone's pointer is not rewritten", STORE_INIT,
     "    if planned.pointer != POINTER_UNCHANGED:\n", "    if planned.pointer == POINTER_SET:\n",
     _ids(EX_SAME_SUMMARY, "adopted") | _ids(EX_STAGED_PROMOTED, "adopted") | _ids(EX_NEW_HANDOFF, "adopted")
     | {EX_MOVED_HARVEST}, TEX),
    ("EX12 a re-pointed clone is not told (XS24's drift)", STORE_INIT,
     "        return POINTER_REPOINTED, raw, [f\"", "        return POINTER_REPOINTED, raw, [] if True else [f\"",
     {EX_ADOPTED}, TEX),
    # the git data deleted
    ("EX13 a lost history is replaced without the flag (XS10's drift)", STORE_INIT,
     "        if not fresh:\n            raise HistoryMissing(", "        if False:\n            raise HistoryMissing(",
     {EX_INIT_REFUSED, EX_PUT_BACK}, TEX),
    ("EX14 a fresh history commits only the .gitignore (XS13's drift)", STORE_INIT,   # re-anchored by row 4.7
     "    if planned.action == FRESH_HISTORY:\n        copies, warnings = _copies_to_leave_out(planned.folder)\n"
     "        return Made(files=_commit_everything_but(copies, planned.folder), warnings=warnings)\n", "",
     {EX_FRESH} | _ids(EX_STAGED_PROMOTED, "fresh-history") | _ids(EX_NEW_HANDOFF, "fresh-history"), TEX),
    ("EX15 the lost history's sentence is reworded", STORE_LAYOUT,
     'return (f"tracking history missing at {git_data}', 'return (f"tracking history lost at {git_data}',
     EX_WRITERS | EX_READERS | {EX_REGION}, TEX),
    ("EX16 the summary's warning line loses its lead-in (XU2's drift)", RESUME_CLI,   # re-anchored by 4.2-10
     "    return [] if finding is None else [EngineWarning(WARNING_LEAD_IN + on_one_line(finding.reason))]\n",
     "    return [] if finding is None else [EngineWarning(on_one_line(finding.reason))]\n",
     EX_READERS | {EX_GONE_HARVEST}, TEX),
    ("EX17 the region's lead-in is reworded", RESUME_CLI,
     'REGION_LEAD_IN = "the region is not printed: " + A_HANDOFF_WOULD_BE_REFUSED',
     'REGION_LEAD_IN = "no region is printed: " + A_HANDOFF_WOULD_BE_REFUSED',
     {EX_REGION} | _ids(EX_MOVED_REFUSED, "region"), TEX),
    ("EX18 harvest's warning line goes to stdout (HS6's drift)", HARVEST_PY,
     "        print(line, file=err)\n", "        print(line, file=out)\n", {EX_GONE_HARVEST}, TEX),
    ("EX19 st-handoff never asks whether a register it read sits in a usable store (XH12's drift)", HANDOFF_CLI,
     "        check_v1_register_fits(roots, register)\n        # Schema 2 at any root; schema 1 only at the in-repo "
     "default by now, where it asks nothing.\n        check_usable_store(roots)\n",
     "        check_v1_register_fits(roots, register)\n",
     _ids(EX_WRITER, "stage", "promote") | {EX_GONE_UNCHANGED}, TEX),
    # a planted copy
    ("EX20 a copy is named in other words", CONFLICTS,
     "{_shown(copy.path)} is a copy of {_shown(copy.original)}", "{_shown(copy.path)} duplicates {_shown(copy.original)}",
     {EX_COPY_STAGE, EX_COPY_SUMMARY, EX_COPY_PROMOTE}, TEX),
    ("EX21 a promote refused for a copy fails the run", HANDOFF_CLI,
     "        # The run stays -pending: its payload is not wrong",
     "        mark_run_failed(run_dir)\n        # The run stays -pending: its payload is not wrong",
     {EX_COPY_PROMOTE, EX_COPY_SAME_RUN, EX_NOTES_HANDOFF}, TEX),   # the control then commits as ZA#2
    ("EX22 the clean-tree precondition asks the whole store, untracked files too", GITIO,
     '        result = self._run(self._pathspec_call(["status", "--porcelain"], paths))\n',
     '        result = self._run(["status", "--porcelain"])\n', {EX_NOTES_HANDOFF}, TEX),
    ("EX23 the handoff adds every file of the store", GITIO,
     '        self._run(self._pathspec_call(["add"], paths))\n', '        self._run(["add", "-A"])\n',
     {EX_NOTES_FILE}, TEX),
    # the families: every handoff after a remedy, and every promote the file reads
    ("EX24 a handoff's subject loses its dash", SCHEMA2,
     'return f"{SUBJECT_PREFIX}{entry} — {title}', 'return f"{SUBJECT_PREFIX}{entry}: {title}',
     EX_STORE_HISTORY | _ids(EX_NEW_HANDOFF, "adopted", "put-back", "fresh-history"), TEX),
    ("EX25 a promote's answer names its entry under another key", HANDOFF_CLI,
     '        "entry": entry,\n', '        "entry_handle": entry,\n',
     _ids(EX_STAGED_PROMOTED, "adopted", "put-back", "fresh-history")
     | _ids(EX_NEW_HANDOFF, "adopted", "put-back", "fresh-history") | {EX_COPY_SAME_RUN, EX_NOTES_HANDOFF}, TEX),
    ("EX26 the store chain makes the tracking root it is asked about", STORE_USABLE,
     "    if not roots.is_external:\n        return None\n",
     "    roots.tracking.mkdir(parents=True, exist_ok=True)\n    if not roots.is_external:\n        return None\n",
     _ids(EX_MOVED_REFUSED, *EX_EIGHT) | _ids(EX_OLD_PATH, *EX_EIGHT) | {EX_ADOPTED, EX_MOVED_HARVEST}
     | _ids(EX_SAME_SUMMARY, "adopted") | _ids(EX_STAGED_PROMOTED, "adopted") | _ids(EX_NEW_HANDOFF, "adopted"), TEX),
    # a fresh history over the clone's own pointer is refused as "another existing folder": the data stays gone
    ("EX27 the pointer never names this folder already (XS23's drift)", STORE_INIT,
     "    if same_folder(current, external):\n", "    if False:\n",
     {EX_FRESH} | _ids(EX_SAME_SUMMARY, "fresh-history") | _ids(EX_STAGED_PROMOTED, "fresh-history")
     | _ids(EX_NEW_HANDOFF, "fresh-history"), TEX),
    # re-anchored after its first run (2026-12-15): it mutated the LEGACY listing (`boundary.sha`), which `--arc`
    # does not take, and reddened nothing; the arc's record path lists through `_subjects_since` — the set unchanged
    ("EX28 harvest lists the boundary commit too", HARVEST_PY,
     '"--format=%x1e%s%x1f", f"{sha}..HEAD", *_not_held_by(after))',   # re-anchored by 4.2-10
     '"--format=%x1e%s%x1f", f"{sha}~1..HEAD", *_not_held_by(after))',
     EX_HARVEST_CYCLE | {EX_MOVED_HARVEST, EX_GONE_HARVEST}, TEX),
    ("EX29 the summary's copy line loses its lead-in", RESUME_CLI,
     "    said = [WARNING_LEAD_IN + refusal_sentence(refusing)] if refusing else []\n",
     "    said = [refusal_sentence(refusing)] if refusing else []\n", {EX_COPY_SUMMARY}, TEX),
    # CF32's drift: the stage beside the copy goes through (a run staged); the promote beside the copy commits; the
    # summary asks its own check. RE-DERIVED after its first run (2026-12-15): copy-same-run added — the run is no
    # longer -pending when it is promoted again, so that promote finds no run to promote.
    ("EX30 the handoff looks for no copy (CF32's drift)", SCHEMA2,
     "    return target, unread_register_warnings(roots, register) + _conflict_warnings(target, payload)\n",
     "    return target, unread_register_warnings(roots, register) + ()\n",
     {EX_COPY_STAGE, EX_COPY_NOTHING, EX_COPY_PROMOTE, EX_COPY_SAME_RUN}, TEX),
    # step 2, after the file's review (2026-12-15), sets written before their first run: the close claim asks the
    # store clean after it (close is the cycle's last step, so no later clean check trips over what it left), and the
    # fresh-history claim asks the COMMIT, not the index
    ("EX31 close commits the arc's record alone, the task files it moved left uncommitted", LIFECYCLE,
     "    written = [*plan.texts, arc_file]\n", "    written = [arc_file]\n", EX_CLOSE, TEX),
    ("EX32 a fresh history commits the .gitignore alone, every other file left staged", STORE_INIT,
     '    _git(folder, "commit", "-q", "-m", FRESH_SUBJECT.format(count=count))\n',
     '    _git(folder, "commit", "-q", "-m", FRESH_SUBJECT.format(count=count), "--", IGNORE_FILE)\n',
     {EX_FRESH} | _ids(EX_STAGED_PROMOTED, "fresh-history") | _ids(EX_NEW_HANDOFF, "fresh-history"), TEX),
    # T-171 (AB-D26, AB-D33) — every set predicted before the first run (see the build report, section 4)
    ("LF1 the lookup is never made: no setting means `.claude`", ROOTS,
     "    return in_repo_roots(project)\n", "    return Roots.in_repo_default(project)\n",
     _ids(LF_LOOKUP, *LF_FOUND) | _ids(LF_READ, "summary", "an-arcs-summary", "region", "list", "harvest-for-an-arc",
                                        "rotate")
     | {LF_HANDOFF, LF_WORKTREE, LF_BRANCH_POINT, LF_SCHEMA_1_POINT, LF_UNREAD_FOLDER, LF_SILENT}
     | _ids(LF_PLACES, *LF_EVERY_PLACE) | _ids(LF_SUMMARY, *LF_SUMMARIES) | _ids(LF_ORDER, "adopt", "start", "an-arcs-handoff")
     | _ids(LF_NOT_SAID, "one_register_in_tracking", "tracking_beside_a_claude_of_settings",
            "claudes_register_a_link_to_trackings") | _lf_refused("found") | _lf_named_refused("found")
     | _lf_config(LF_BOTH_MESSAGES, ("under-a-found-tracking", "named-by-resume-yaml"))
     | _lf_config(LF_NO_ARC_ROLE, ("named-by-flags",)) | _ids(LF_COST, "summary", "list", "an-arcs-stage")
     # RE-DERIVED twice on 2026-12-15: `init` takes its refusal of a folder that cannot be opened from
     # `resolve_roots`, so a lookup never made silences all fourteen
     | {LF_OWN_NAMED, LF_LINKED_PROJECT, LF_SHUT_CLAUDE, LF_DISK_FAILS} | _ids(LF_OWN_REFUSED, "st-resume", "st-resume-region", "st-handoff")
     | LF_EVERY_SHUT
     | _ids(LF_START_OF, "both-from-a-point-with-one", "one-from-a-point-with-both"), TLF),
    ("LF2 the lookup is made before the settings", ROOTS,
     "    project = Path(project)\n    from_env = environ.get(ENV_VAR)\n",
     "    project = Path(project)\n    if in_repo_roots(project).tracking.name == TRACKING_DIRNAME:\n"
     "        return in_repo_roots(project)\n    from_env = environ.get(ENV_VAR)\n",
     _ids(LF_LOOKUP, "B12-git-config-names-claude", "B13-git-config-names-tracking",
          "B13-the-environment-names-tracking", "B14-git-config-names-a-store")
     | _ids(LF_NOT_SAID, "both_with_the_environment_naming_tracking", "both_with_git_config_naming_claude")
     | _lf_refused("git-config", "environment") | _ids(LF_WORKTREE_SENTENCE, "tracking")
     # RE-DERIVED after its first run (2026-12-15): a lookup made first returns before `git config` is read, so the
     # `.tracking/` checkout starts one git process fewer than its twin — the cost family says so for all three
     | _ids(LF_COST, "summary", "list", "an-arcs-stage")
     | _ids(LF_AS_BEFORE, "setting-claude-summary", "setting-tracking-summary") | {LF_SHUT_UNASKED, LF_INIT_ADOPTS}
     | _lf_named_refused("git-config"), TLF),
    ("LF3 a `.tracking` folder is taken without a register in it", ROOTS,
     "    return next((found for found in looked if _holds_a_register(found)), Roots.in_repo_default(project))\n",
     "    return next((found for found in looked if found.tracking.is_dir()), Roots.in_repo_default(project))\n",
     _ids(LF_LOOKUP, "B8-a-tracking-folder-without-one", "B11-a-folder-where-it-goes", "a-dangling-link-where-it-goes",
          "a-device-where-it-goes") | {LF_DISK_FAILS, LF_INIT_ADOPTS} | LF_EVERY_SHUT, TLF),
    ("LF4 `.claude` is preferred when both folders hold a register", ROOTS,
     "    return next((found for found in looked if _holds_a_register(found)), Roots.in_repo_default(project))\n",
     "    claude = Roots.in_repo_default(project)\n"
     "    return next((found for found in looked if _holds_a_register(found) and not _is_a_file(claude.registry)),"
     " claude)\n",
     _ids(LF_LOOKUP, LF_ONE_FILE, *LF_FOUND_BESIDE_CLAUDE) | _ids(LF_PLACES, *LF_EVERY_PLACE) | _ids(LF_SUMMARY, *LF_SUMMARIES)
     | _ids(LF_ORDER, "adopt", "start", "an-arcs-handoff") | {LF_UNREAD_FOLDER, LF_SILENT} | _ids(LF_INIT, "both")
     | {LF_OWN_NAMED, LF_LINKED_PROJECT, LF_SHUT_CLAUDE} | _ids(LF_START_OF, "both-from-a-point-with-one")
     | _ids(LF_NOT_SAID, "claudes_register_a_link_to_trackings") | _lf_named_refused("found"), TLF),
    ("LF5 a found root is given a source", ROOTS,
     "    looked = (Roots(Path(project), Path(project) / name) for name in IN_REPO_DIRNAMES[:-1])\n",
     "    looked = (Roots(Path(project), Path(project) / name, FROM_GIT_CONFIG) for name in IN_REPO_DIRNAMES[:-1])\n",
     _ids(LF_LOOKUP, *LF_FOUND) | {LF_WORKTREE} | _ids(LF_PLACES, *LF_EVERY_PLACE) | _ids(LF_SUMMARY, *LF_SUMMARIES)
     | _ids(LF_ORDER, "adopt", "start", "an-arcs-handoff") | _lf_refused("found") | _lf_named_refused("found")
     | {LF_OWN_NAMED, LF_LINKED_PROJECT} | _ids(LF_START_OF, "both-from-a-point-with-one")
     | _ids(LF_OWN_REFUSED, "st-resume", "st-resume-region", "st-handoff"), TLF),
    ("LF6 init asks `.claude` alone whether the clone tracks in-repo", STORE_INIT,
     "        return in_repo_roots(clone.top).registry\n", "        return Roots.in_repo_default(clone.top).registry\n",
     _ids(LF_INIT, "tracking-alone", "both", "from-a-subfolder")
     | _ids(LF_SHUT, "init-the-folder", "init-its-handoff-folder"), TLF),
    ("LF7 the line is said where a setting named the root", ROOTS,
     "    if roots.source is not None or roots.tracking != Path(roots.project) / TRACKING_DIRNAME:\n",
     "    if roots.tracking != Path(roots.project) / TRACKING_DIRNAME:\n",
     _ids(LF_LOOKUP, "B13-git-config-names-tracking", "B13-the-environment-names-tracking")
     | _ids(LF_NOT_SAID, "both_with_the_environment_naming_tracking")
     | _ids(LF_AS_BEFORE, "setting-tracking-summary"), TLF),
    ("LF8 the line is said where `.tracking` alone holds a register", ROOTS,
     "    return unread if _is_another_file(unread, roots.registry) else None\n", "    return unread\n",
     _ids(LF_LOOKUP, "B3-tracking", "B6-tracking-schema-1", LF_ONE_FILE, *LF_FOUND_BESIDE_NO_REGISTER)
     | _ids(LF_READ, "summary", "an-arcs-summary") | {LF_WORKTREE, LF_SHUT_CLAUDE}
     | _ids(LF_NOT_SAID, "one_register_in_tracking", "tracking_beside_a_claude_of_settings", *LF_LINKS)
     | _ids(LF_START_OF, "one-from-a-point-with-both") | _lf_config(LF_NO_ARC_ROLE, ("under-a-found-tracking",)), TLF),
    ("LF9 a handoff's stage and promote do not say the line", SCHEMA2,
     "    return target, unread_register_warnings(roots, register) + _conflict_warnings(target, payload)\n",
     "    return target, _conflict_warnings(target, payload)\n",
     _ids(LF_PLACES, "a-handoff-outside-any-arc", "an-arcs-handoff", "an-arcs-amend") | _ids(LF_ORDER, "an-arcs-handoff")
     | {LF_OWN_NAMED}, TLF),
    ("LF10 start does not say the line", LIFECYCLE,
     "title, today, _warnings_here(here, _copy_warnings(here)))", "title, today, _copy_warnings(here))",
     _ids(LF_PLACES, "start", "start-in-a-worktree") | _ids(LF_ORDER, "start")
     | _ids(LF_START_OF, "both-from-a-point-with-one"), TLF),
    ("LF11 adopt does not say the line", LIFECYCLE,
     "    warnings = _warnings_here(here, _default_branch_warnings(here.project, branch, name))\n",
     "    warnings = _default_branch_warnings(here.project, branch, name)\n",
     _ids(LF_PLACES, "adopt") | _ids(LF_ORDER, "adopt"), TLF),
    ("LF12 bind does not say the line, in either answer", LIFECYCLE,
     "    warnings = _warnings_here(here, warnings_of(_copies_allowing(here, files=[arc_file])))\n",
     "    warnings = warnings_of(_copies_allowing(here, files=[arc_file]))\n", _ids(LF_PLACES, "bind", "bind-unchanged"),
     TLF),
    ("LF13 a bind that changes nothing does not say the line", LIFECYCLE,
     "meta.key, branch, warnings=warnings,\n",
     "meta.key, branch, warnings=warnings[len(unread_register_warnings(here.roots, here.register)):],\n",
     _ids(LF_PLACES, "bind-unchanged"), TLF),
    ("LF14 close does not say the line", LIFECYCLE,
     "tuple(regions), _warnings_here(here, warnings_of(copies)), say_closed", "tuple(regions), warnings_of(copies), say_closed",
     _ids(LF_PLACES, "close"), TLF),
    ("LF15 the summary does not say the line", RESUME_CLI,
     "    warning = [*unread, *_warning_lines", "    warning = [*_warning_lines",
     _ids(LF_SUMMARY, *LF_SUMMARIES) | {LF_LINKED_PROJECT}, TLF),
    ("LF16 st-arc says the line after its other warnings", LIFECYCLE,
     "    return unread_register_warnings(here.roots, here.register) + said\n",
     "    return said + unread_register_warnings(here.roots, here.register)\n",
     _ids(LF_ORDER, "adopt", "start"), TLF),
    ("LF17 the summary says the line after the copies' lines", RESUME_CLI,
     "[*unread, *_warning_lines(finding), *_copy_lines(ctx, finding)]",
     "[*_warning_lines(finding), *_copy_lines(ctx, finding), *unread]",
     _ids(LF_SUMMARY, "an-arc-beside-a-copy"), TLF),
    ("LF18 the handoff says the line after the copies' warning", SCHEMA2,
     "    return target, unread_register_warnings(roots, register) + _conflict_warnings(target, payload)\n",
     "    return target, _conflict_warnings(target, payload) + unread_register_warnings(roots, register)\n",
     _ids(LF_ORDER, "an-arcs-handoff"), TLF),
    ("LF19 a found root's refusal is said in the setting's words", ROOTS,
     "    return _a_found_roots_refusal(roots, why) if named is None else",
     "    return _a_settings_refusal(roots, why) if named is None else", _lf_refused("found")
     | _ids(LF_OWN_REFUSED, "st-resume", "st-resume-region", "st-handoff"), TLF),
    ("LF20 a setting's refusal is said in the found root's words", ROOTS,
     "        return _a_settings_refusal(roots, why)\n", "        return _a_found_roots_refusal(roots, why)\n",
     _lf_refused("git-config", "environment") | _lf_named_refused("git-config"), TLF),
    ("LF21 a role no register defines: the old literal for the register", STEPS,
     "not define. Either add it to {register}:", "not define. Either add it to .claude/handoff/registry.yaml:",
     _lf_config(LF_NO_SUCH_ROLE, ("under-a-found-tracking", "under-an-external-store", "named-by-flags",
                                  "named-by-resume-yaml")) | {LF_SUBFOLDER}, TLF),
    ("LF22 a role no register defines: the old literal for resume.yaml", STEPS,
     "...or drop the step from {resume_config} if", "...or drop the step from .claude/resume.yaml if",
     _lf_config(LF_NO_SUCH_ROLE, ("under-a-found-tracking", "under-an-external-store", "named-by-flags",
                                  "named-by-resume-yaml")) | {LF_SUBFOLDER}, TLF),
    ("LF23 no arc-scoped role: the old literal for the register", STEPS,
     "add one to {config_files_named(ctx)[0]}", "add one to .claude/handoff/registry.yaml",
     _lf_config(LF_NO_ARC_ROLE, ("under-a-found-tracking", "under-an-external-store", "named-by-flags",
                                 "named-by-resume-yaml")), TLF),
    ("LF24 the files named are the root's defaults, not the ones loaded", RESUME_CLI,
     "    loaded = LoadedFiles(registry_path, config_path)\n",
     "    loaded = LoadedFiles(roots.registry, roots.resume_config)\n",
     _lf_config(LF_BOTH_MESSAGES, ("named-by-flags", "named-by-resume-yaml")) | {LF_SUBFOLDER, LF_NAMED}
     | _ids(LF_NAMED_REFUSED, "st-resume-found", "st-resume-git-config"), TLF),
    ("LF25 a file inside the project is named by its absolute path", STEPS,
     '    return str(Path(path).absolute()) if parts is None else "/".join(parts)\n',
     "    return str(Path(path).absolute())\n",
     _lf_config(LF_BOTH_MESSAGES, ("under-claude", "under-a-found-tracking", "named-by-flags", "named-by-resume-yaml"))
     | {LF_SUBFOLDER}, TLF),
    ("LF26 --worktree's refusal keeps its old last sentence", LIFECYCLE,
     'f"{TRACKING_DIRNAME}/ or {DEFAULT_DIRNAME}/, or an external tracking store "',
     'f"{DEFAULT_DIRNAME}/, or an external tracking store "', _ids(LF_WORKTREE_SENTENCE, "claude", "tracking"), TLF),
    # added with the file's last test (after LF1–LF26 ran): a context built without the files it loaded
    ("LF27 a context built without the files it loaded names nothing", STEPS,
     "    if ctx.loaded_from is None:\n        return UNNAMED_REGISTER, UNNAMED_RESUME_CONFIG\n",
     "    if False:\n        return UNNAMED_REGISTER, UNNAMED_RESUME_CONFIG\n", {LF_CONTEXT_DEFAULT}, TLF),
    # added after the final review (predicted before their first run): the stage and the promote each say the line on
    # their own channel (CF36's and CF37's anchors), and a silent command made to speak
    ("LF28 the stage keeps its warnings to itself", HANDOFF_CLI,
     "run_dir, roots, report=report,\n                                warnings=warnings)))", "run_dir, roots, report=report)))",
     _ids(LF_PLACES, "a-handoff-outside-any-arc", "an-arcs-handoff", "an-arcs-amend") | _ids(LF_ORDER, "an-arcs-handoff")
     | {LF_OWN_NAMED}, TLF),
    ("LF29 the promote keeps its warnings to itself", HANDOFF_CLI,
     "entry=report.entry, warnings=warnings)))", "entry=report.entry)))",
     _ids(LF_PLACES, "a-handoff-outside-any-arc", "an-arcs-handoff", "an-arcs-amend") | _ids(LF_ORDER, "an-arcs-handoff")
     | {LF_OWN_NAMED}, TLF),
    ("LF30 --region says the line too", RESUME_CLI,
     "    return fetch_region(roots, registry_path, args.region, arc).render()\n",
     "    register = load_register(registry_path, schemas=FETCH_SCHEMAS)\n"
     "    return \"\".join(f\"! {said}\\n\" for said in unread_register_warnings(roots, register)) + fetch_region(\n"
     "        roots, registry_path, args.region, arc).render()\n", {LF_SILENT}, TLF),
    # ---- the mends of T-171's review (2026-12-15): LF1-LF30's sets were derived again with them, before any ran
    ("LF31 a folder that cannot be opened is taken to hold no register", ROOTS,
     "        return _is_a_file(found.registry)\n    except OSError as error:\n",
     "        return _is_a_file(found.registry)\n    except PermissionError:\n        return False\n"
     "    except OSError as error:\n", LF_EVERY_SHUT, TLF),
    ("LF32 a folder that cannot be opened is taken to hold one", ROOTS,
     "        return _is_a_file(found.registry)\n    except OSError as error:\n",
     "        return _is_a_file(found.registry)\n    except PermissionError:\n        return True\n"
     "    except OSError as error:\n", LF_EVERY_SHUT | {LF_INIT_ADOPTS}, TLF),
    ("LF33 a folder that cannot be opened ends the command in a traceback", ROOTS,
     "        return _is_a_file(found.registry)\n    except OSError as error:\n",
     "        return _is_a_file(found.registry)\n    except KeyError as error:\n",
     LF_EVERY_SHUT | {LF_DISK_FAILS, LF_INIT_ADOPTS}, TLF),
    ("LF34 an unread register that cannot be told ends the command", ROOTS,
     "        return _is_a_file(path) and not same_folder(path, than)\n    except OSError:\n",
     "        return _is_a_file(path) and not same_folder(path, than)\n    except KeyError:\n", {LF_SHUT_CLAUDE}, TLF),
    ("LF35 a register named explicitly does not silence the line", ROOTS,
     "    if _register_named_instead(roots, register) is not None:\n", "    if False:\n", {LF_NAMED}, TLF),
    ("LF36 the register named is compared by its spelling", ROOTS,
     "loaded is None or same_folder(loaded, roots.registry) else loaded",
     "loaded is None or loaded == roots.registry else loaded", {LF_OWN_NAMED}
     | _ids(LF_OWN_REFUSED, "st-resume", "st-resume-region", "st-handoff"), TLF),
    ("LF37 a named register's refusal is said of the root's own", ROOTS,
     "if named is None else _a_named_registers_refusal(roots, named)\n",
     "if named is None else _a_found_roots_refusal(roots, why)\n", _lf_named_refused("found"), TLF),
    ("LF38 the root's own register is refused as one that was named", ROOTS,
     "    named = None if register is None else _register_named_instead(roots, register)\n",
     "    named = roots.registry\n", _lf_refused("found") | _lf_named_refused("found")
     | _ids(LF_OWN_REFUSED, "st-resume", "st-resume-region", "st-handoff"), TLF),
    ("LF39 one register under two names is counted as two", ROOTS,
     "        return _is_a_file(path) and not same_folder(path, than)\n", "        return _is_a_file(path)\n",
     _ids(LF_NOT_SAID, *LF_LINKS) | _ids(LF_LOOKUP, LF_ONE_FILE), TLF),
    ("LF40 an arc's own register sheds the file it was loaded from", SCHEMA,
     "                    loaded_from=register.loaded_from)\n", "                    loaded_from=None)\n",
     {LF_KNOWS_ITS_FILE}, TLF),
    # the drifts the reviewers made that left the file green (C2, C5, C9, C18, C32, C40; the critic's K2)
    ("LF41 an empty git config means `.claude`, not `fall through`", ROOTS,
     "        if tracking is not None:\n            return Roots(project, tracking, FROM_GIT_CONFIG)\n",
     "        if tracking is not None:\n            return Roots(project, tracking, FROM_GIT_CONFIG)\n"
     "        return Roots.in_repo_default(project)\n", _ids(LF_LOOKUP, "an-empty-git-config-falls-through"), TLF),
    ("LF42 the lookup resolves the project before it names the folder", ROOTS,
     "    looked = (Roots(Path(project), Path(project) / name) for name in IN_REPO_DIRNAMES[:-1])\n",
     "    looked = (Roots(Path(project), Path(project).resolve() / name) for name in IN_REPO_DIRNAMES[:-1])\n",
     {LF_LINKED_PROJECT}, TLF),   # 4.2-5: LF3/LF4/LF5/LF42 re-anchored on `IN_REPO_DIRNAMES` (the same drifts)
    ("LF43 a `.claude/` with no register in it counts as a second one", ROOTS,
     "    return unread if _is_another_file(unread, roots.registry) else None\n",
     "    return unread if unread.parent.parent.is_dir() else None\n",
     _ids(LF_LOOKUP, LF_ONE_FILE, *LF_FOUND_BESIDE_NO_REGISTER) | {LF_SHUT_CLAUDE}
     | _ids(LF_NOT_SAID, "tracking_beside_a_claude_of_settings", *LF_LINKS), TLF),
    ("LF44 a folder where `.claude/`'s register goes counts as one", ROOTS,
     "        return _is_a_file(path) and not same_folder(path, than)\n",
     "        return os.path.exists(path) and not same_folder(path, than)\n",
     _ids(LF_LOOKUP, "a-folder-where-claudes-register-goes"), TLF),
    ("LF45 a relative register is named from the project, wherever the command ran", STEPS,
     "    parts = relative_parts(path, project)\n", "    parts = relative_parts(project / path, project)\n",
     {LF_SUBFOLDER}, TLF),
    ("LF46 init refuses every clone that has a `.claude/`", STORE_INIT,
     "    registry = _register_in_repo(clone, environ)\n    if registry.is_file():\n",
     "    registry = _register_in_repo(clone, environ)\n    if registry.parent.parent.is_dir():\n", {LF_INIT_TAKES}, TLF),
    ("LF47 start speaks of the checkout it has switched to", LIFECYCLE,
     "        return _transaction(lambda undo: _start_in_place(here, plan, undo))\n",
     "        done, there = _transaction(lambda undo: _start_in_place(here, plan, undo)), _read_checkout(project)\n"
     "        others = tuple(said for said in plan.warnings if not said.startswith('this checkout holds'))\n"
     "        return replace(done, warnings=unread_register_warnings(there.roots, there.register) + others)\n",
     _ids(LF_START_OF, "both-from-a-point-with-one", "one-from-a-point-with-both"), TLF),
    # the three answers of `os.stat` that mean "not there", and what a file is
    ("LF48 a symlink loop is taken for a folder that cannot be opened", ROOTS,
     "frozenset({errno.ENOENT, errno.ENOTDIR, errno.ELOOP})", "frozenset({errno.ENOENT, errno.ENOTDIR})",
     _ids(LF_LOOKUP, "a-tracking-that-is-a-symlink-loop"), TLF),
    ("LF49 a file named `.tracking` is taken for a folder that cannot be opened", ROOTS,
     "frozenset({errno.ENOENT, errno.ENOTDIR, errno.ELOOP})", "frozenset({errno.ENOENT, errno.ELOOP})",
     _ids(LF_LOOKUP, "a-tracking-that-is-a-file"), TLF),
    ("LF50 anything at the register's place is a register", ROOTS,
     "        return stat.S_ISREG(os.stat(path).st_mode)\n", "        return os.stat(path) is not None\n",
     _ids(LF_LOOKUP, "B11-a-folder-where-it-goes", "a-folder-where-claudes-register-goes", "a-device-where-it-goes"), TLF),
    # the drifts of the mends' own check (Z3, Z5, Z9, Z13) and its D1
    ("LF51 a register that is a symbolic link is none", ROOTS,
     "        return stat.S_ISREG(os.stat(path).st_mode)\n", "        return stat.S_ISREG(os.lstat(path).st_mode)\n",
     _ids(LF_LOOKUP, LF_ONE_FILE) | {LF_DISK_FAILS}, TLF),
    ("LF52 the refusal compares the register named by its spelling", ROOTS,
     "    named = None if register is None else _register_named_instead(roots, register)\n",
     "    named = None if register is None or register.loaded_from == roots.registry else register.loaded_from\n",
     _ids(LF_OWN_REFUSED, "st-resume", "st-resume-region", "st-handoff"), TLF),
    ("LF53 anything but a folder at the register's place is a register", ROOTS,
     "        return stat.S_ISREG(os.stat(path).st_mode)\n", "        return not stat.S_ISDIR(os.stat(path).st_mode)\n",
     _ids(LF_LOOKUP, "a-device-where-it-goes"), TLF),
    ("LF54 only a mode keeps the register from being told", ROOTS,
     "    except OSError as error:\n        raise RootError(\n", "    except PermissionError as error:\n        raise RootError(\n",
     {LF_DISK_FAILS}, TLF),
    ("LF55 init asks a folder nobody can open though a setting names the root", STORE_INIT,
     "        resolve_roots(clone.top, environ=environ)\n", "        raise\n", {LF_INIT_ADOPTS}, TLF),
    # ---- row 4.7 (AB-D33 (4)) and T-183 — every set predicted before its first run ----
    ("SD1 a store init creates is seeded nothing", STORE_INIT,
     "explicit or default_git_data(clone.name), starter_files())", "explicit or default_git_data(clone.name), {})",
     {SD_SUMMARY, SD_ARC, SD_OUTSIDE, SD_STRAY, SD_LACKS, SD_EXTERNAL, SD_WRITTEN, SD_IGNORED, SD_UNREADABLE}
     | SD_HIDDEN, TSS),
    ("SD2 the starter is written but not committed", STORE_INIT,
     "    names = (IGNORE_FILE, *starter)\n", "    names = (IGNORE_FILE,)\n",
     {SD_SUMMARY, SD_ARC, SD_OUTSIDE, SD_STRAY, SD_IGNORED} | SD_COMPLETED | SD_HIDDEN, TSS),   # HIDDEN missed: nothing staged
    ("SD3 a store init adopts is seeded", STORE_INIT,
     "    if not planned.first_commit:\n        return Made()\n",
     "    if not planned.first_commit:\n        return Made(seeded=_commit_the_new_store(planned.folder, starter_files()))\n",
     SD_ADOPTED, TSS),
    ("SD4 a fresh history is seeded", STORE_INIT,
     "    if planned.action == FRESH_HISTORY:\n        copies, warnings = ",
     "    if planned.action == FRESH_HISTORY:\n        _write_the_starter_files_the_folder_lacks(planned.folder, starter_files())\n"
     "        copies, warnings = ", SD_FRESH, TSS),
    ("SD5 the starter folder is walked instead of the list", STORE_STARTER,
     "    return {name: _shipped_bytes(name) for name in STARTER_FILES}\n",
     "    folder = resources.files(\"sessiontracking\").joinpath(*STARTER_FOLDER)\n"
     "    return {name: _shipped_bytes(name) for name in sorted(\n"
     "        path.relative_to(folder).as_posix() for path in folder.rglob(\"*\") if path.is_file())}\n",
     {SD_STRAY, SD_LACKS, SD_IGNORED} | SD_COMPLETED, TSS),
    ("SD6 a starter file the package lacks is noticed only once the store exists", STORE_STARTER,
     "    except OSError as exc:\n        raise StarterMissing(", "    except OSError as exc:\n        return None\n        raise StarterMissing(",
     {SD_LACKS}, TSS),
    ("SD7 an unborn store holding the starter is refused as before the row", STORE_INIT,   # re-anchored: F6's rename
     "              if path != IGNORE_FILE and not _holds_the_starters_bytes_or_nothing(folder / path, starter.get(path))]\n",
     "              if path != IGNORE_FILE]\n", SD_COMPLETED, TSS),
    ("SD8 a starter file is the starter's by its name alone", STORE_INIT,
     "    return not os.path.lexists(path) or _bytes_of(path) == shipped\n", "    return True\n",
     _ids(SD_REFUSED, "an-edited-starter-file") | {SD_UNREADABLE} | SD_HIDDEN, TSS),
    ("SD9 a starter file is written only into a store holding none of them", STORE_INIT,
     "    for name, data in starter.items():\n",
     "    for name, data in (() if any(os.path.lexists(folder / other) for other in starter) else starter.items()):\n",
     {SD_WRITTEN}, TSS),
    ("SD10 the seeded sentence is chosen by the status", STORE_INIT,
     "_what_init_says_next(clone, planned.folder, made.seeded)",
     "_what_init_says_next(clone, planned.folder, made.seeded if planned.action == CREATED else ())",
     SD_COMPLETED, TSS),
    ("SD11 the register sentence is chosen by the status", STORE_INIT,
     "_what_init_says_next(clone, planned.folder, made.seeded)",
     "_what_init_says_next(clone, planned.folder if planned.action != FRESH_HISTORY else planned.folder / \"x\", "
     "made.seeded)", SD_FRESH, TSS),   # the first run's set lacked fresh-history-without-one: the path moves too
    ("SD12 a store with nothing seeded is always said to hold a register", STORE_INIT,
     "    if registry.is_file():\n        return f\"The store holds a register",
     "    if True:\n        return f\"The store holds a register",
     _ids(SD_NOTHING, "adopted-without-one", "fresh-history-without-one"), TSS),
    ("SD13 the answer has no `seeded`", STORE_CLI,
     "    result[\"warnings\"] = list(outcome.warnings)\n",
     "    result[\"warnings\"] = list(outcome.warnings)\n    del result[\"seeded\"]\n",
     SD_ADOPTED | SD_FRESH | SD_COMPLETED | {SD_STRAY, SD_IGNORED}, TSS),
    ("SD14 git_log is back on the shell", STEPS,
     "    return ctx.run_git(\"log\", \"--oneline\", f\"-{step.count or 5}\")\n",
     "    return ctx.run_shell(f\"git -C {ctx.repo_root} log --oneline -{step.count or 5}\")\n",
     {SD_SUMMARY, SD_EXTERNAL, SD_SCHEMA_1, SD_NOT_UTF8, SD_NO_SHELL}, TSS),
    ("SD15 git_status is back on the shell", STEPS,
     "    return ctx.run_git(\"status\", \"-s\")\n", "    return ctx.run_shell(f\"git -C {ctx.repo_root} status -s\")\n",
     {SD_EXTERNAL, SD_SCHEMA_1, SD_NO_SHELL}, TSS),
    ("SD16 a git step that fails ends the summary", STEPS,
     "            return \"\"\n        return proc.stdout if proc.returncode == 0 else \"\"\n",
     "            return \"\"\n        proc.check_returncode()\n        return proc.stdout\n", {SD_NO_COMMIT}, TSS),
    ("SD17 git's output is decoded strictly", STEPS,
     "errors=\"replace\", env=git_environment())\n        except OSError:",
     "errors=\"strict\", env=git_environment())\n        except OSError:", {SD_NOT_UTF8}, TSS),
    # row 4.7's mends, after review — every set predicted before its first run
    ("SD18 a store's .gitignore takes nothing back from a global ignore", STORE_INIT,
     "TAKEN_BACK = (\"!*.md\", \"!*.yaml\")\n", "TAKEN_BACK = ()\n", {SD_IGNORED}, TSS),
    ("SD19 a store's .gitignore takes back `*.md` alone", STORE_INIT,
     "TAKEN_BACK = (\"!*.md\", \"!*.yaml\")\n", "TAKEN_BACK = (\"!*.md\",)\n", {SD_IGNORED}, TSS),
    ("SD20 an existing .gitignore is given the taken-back lines too", STORE_INIT,
     "missing = [line for line in IGNORED if line not in present]",
     "missing = [line for line in IGNORE_LINES if line not in present]",
     {XS_FRESH} | XS_HIDDEN_ALL,
     TXI),
    ("SD21 the unborn check asks git's list alone", STORE_INIT,
     "for path in dict.fromkeys([*_changed_paths(folder), *starter])", "for path in _changed_paths(folder)",
     SD_HIDDEN, TSS),
    ("SD22 run_git goes through a shell, the path quoted", STEPS,
     "proc = subprocess.run([\"git\", *args], cwd=self.repo_root, ",
     "proc = subprocess.run(__import__(\"shlex\").join([\"git\", *args]), shell=True, cwd=self.repo_root, ",
     {SD_NO_SHELL}, TSS),
    ("SD23 a git that cannot be started ends the summary", STEPS,
     "        except OSError:\n            return \"\"\n        return proc.stdout if proc.returncode",
     "        except ValueError:\n            return \"\"\n        return proc.stdout if proc.returncode", {SD_NO_GIT}, TSS),
    ("SD24 a starter path that cannot be read ends init in its errno", STORE_INIT,
     "    try:\n        return path.read_bytes()\n    except OSError:\n        return None\n",
     "    return path.read_bytes()\n", {SD_UNREADABLE} | _ids(SD_NOT_LISTED, "an-empty-folder"), TSS),
    ("SD25 the package's bytes are written over an adopted store's own files", STORE_INIT,
     "    if not planned.first_commit:\n        return Made()\n",
     "    if not planned.first_commit:\n        [fileio.write_bytes(planned.folder / n, d) for n, d in "
     "starter_files().items() if (planned.folder / n).exists()]\n        return Made()\n", SD_ADOPTED, TSS),
    ("SD26 the package-data rule is gone", "pyproject.toml",
     "[tool.setuptools.package-data]\nsessiontracking = [\"assets/**/*\"]\n", "", {SD_PACKAGE_DATA}, TSS),
    ("SD27 the refusal does not say the starter files must hold the package's bytes", STORE_INIT,
     "init's own starter files as the package ships them (", "init's own starter files (",
     _ids(SD_REFUSED, "an-edited-starter-file", "a-foreign-file") | {SD_UNREADABLE} | SD_HIDDEN, TSS),
    ("SD28 the lines appended to a .gitignore are joined to its last one", STORE_INIT,
     "separator = b\"\" if not data or data.endswith(b\"\\n\") else b\"\\n\"", "separator = b\"\"",
     _ids(XS_HIDDEN, "by-one-with-a-bom-and-no-last-newline"), TXI),
    # ---- st-tracking install (steps 4.1, 4.6) ----
    ("IN1 the register is placed first, not last", IN_PLACEMENTS, *IN_REGISTER_FIRST,
     _ids(IN_CHOICE, "in-repo-new-tracking-register-last"), TIP),
    ("IN2 two placements are merged by spelling, not by identity", IN_PLACEMENTS,
     "        key = identity(placement.path)\n", "        key = placement.path\n",
     # re-derived (part 2): the link test's rules come merged by reads.rules_plan first, so it stays green here; and
     # under IN127 placements() merges them again — no row reddens the link test: each merge hides the other's drift
     {"test_two_paths_an_identity_calls_one_file_are_one_placement_serving_both"}, TIP),
    ("IN3 a configured folder (CODEX_HOME, CLAUDE_CONFIG_DIR) is ignored at home", IN_HARNESSES,
     "    return configured.get(harness.name, home / harness.home_folder)\n", "    return home / harness.home_folder\n",
     _ids(IN_CHOICE, "zero-codex-home-set", "claude-config-dir-set") | _ids(IN_HOME_PLANS, "claude-config-dir"), TIP),
    ("IN4 the level is ignored: the skills always go home", IN_PLACEMENTS,
     "    if level == USER:\n        return home_skills_folder(", "    if True:\n        return home_skills_folder(",
     _ids(IN_CHOICE, "in-repo-project-both"), TIP),
    ("IN5 zero-footprint is given the tracking folder's files", IN_PLACEMENTS,
     "    if profile != IN_REPO or folders.new_tracking is None:\n", "    if folders.new_tracking is None:\n",
     _ids(IN_CHOICE, "zero-never-a-tracking-file"), TIP),
    ("IN6 the block is not written in the file's line ends", IN_RULES,
     '    block = block_lf.replace("\\n", newline)\n', "    block = block_lf\n",
     _ids(IN_BLOCK, "crlf-added", "crlf-replaced"), TIP),
    ("IN7 a second blank line before an added block", IN_RULES,
     '    if text.endswith(newline + newline):\n        return ""\n', "", _ids(IN_BLOCK, "a-blank-line-already"), TIP),
    ("IN8 two blocks are not refused", IN_RULES,
     "    if len(openings) > 1 or text.count(CLOSING) > 1:\n", "    if False:\n", _ids(IN_BROKEN, "two-blocks"), TIP),
    ("IN9 a fence does not open a fenced block", IN_RULES,
     "            opened = (offset, _opening_fence(line))\n", "            pass\n",
     _ids(IN_IMPORTS, "in-a-fence", "after-a-tilde-fence", "a-fence-closed-by-its-own-character")
     | _ids(IN_BROKEN, "a-block-in-a-fence-is-an-example", "no-block-added-after-an-open-fence")
     # 4.1-5: a test the last mends added reddens too
     | _ids(IN_IMPORTS, "K34-a-run-with-an-info-string-closes-nothing", "L05-a-tilde-fence-may-hold-a-backtick"), TIP),
    ("IN10 a code span is not skipped", IN_RULES, *IN_NO_SPANS,
     _ids(IN_IMPORTS, "in-a-code-span", "in-a-double-backtick-span") | _ids(IN_BROKEN, "a-marker-in-a-code-span")
     | _ids(IN_READS, "a-double-backtick-span-imports-nothing")
     # 4.1-5: a test the last mends added reddens too
     | _ids(IN_IMPORTS, "K35-after-a-run-nothing-closes-the-reading-goes-on"), TIP),
    ("IN11 a backup is written over an earlier one", IN_STEPS,
     "    while exists(candidate):\n", "    while False:\n", {IN_BACKUP}, TIP),
    ("IN12 the ARC-D15 guard is gone: an import that holds the block is not Claude Code's placement (H2)", IN_READS_PY,
     # re-derived after its first run: that check world's own install gives CLAUDE.md the block, so its check is the
     # same; the interrupted creation's second run adds a block to the seeded CLAUDE.md
     *IN_ENTRIES_ONLY, IN_IMPORT_NOT_PLACED - _ids(IN_CHECK_STATE, "a-claude-md-that-imports-agents-md")
     | {IN_INTERRUPTED}, TIC),
    ("IN13 a link is written over, not at its target", IN_STEPS,
     "    return path if resolved == path else resolved\n", "    return path\n",
     _ids(IN_RULES_LAND, "through-a-link-the-link-stays"), TIC),
    ("IN14 an unchanged skill is written again", IN_STEPS,
     "    if same_but_for_line_ends(current, wanted):\n        return Step(placement, UNCHANGED, SAME, at)\n",
     "    if same_but_for_line_ends(current, wanted):\n        return Step(placement, UNCHANGED, SAME, at, wanted)\n",
     {IN_SECOND_RUN}, TIC),
    ("IN15 the register is placed first: a creation stopped at it leaves nothing to complete", IN_PLACEMENTS,
     *IN_REGISTER_FIRST, {IN_INTERRUPTED}, TIC),
    ("IN16 a .tracking/ holding a file of its own is taken", IN_TRACKING,
     "    if foreign:\n", "    if False:\n", _ids(IN_REFUSAL, "a-foreign-tracking-folder"), TIC),
    ("IN17 a v11 register is not refused", IN_TRACKING,
     "    if register.version == 1 and roots.is_default:\n", "    if False:\n", _ids(IN_REFUSAL, "v11-register"), TIC),
    ("IN18 a profile that contradicts what was found is taken", IN_PROFILE,
     "    if given == found or _nothing_tracked_yet(given, roots, holds_a_register):\n", "    if True:\n",
     _ids(IN_REFUSAL, "a-profile-contradicting-the-store", "a-contradicted-profile-says-to-run-without-it",
          "zero-footprint-in-a-tracked-repository") | {"test_outside_any_repository_the_in_repo_profile_is_refused"},
     TIC),
    ("IN19 a block in an imported file records nothing", IN_READS_PY,
     "    return bool(_held_in_ground(reads, profile, folders))\n",
     "    return any(fact.version is not None and fact.via is None for fact in reads)\n",
     _ids(IN_HARNESS, "recorded-by-import") | {IN_CHECK_RECORDED}, TIC),
    ("IN20 several harnesses found are all taken, never asked", IN_CHOOSE,
     "    if len(found) == 1:\n", "    if len(found) >= 1:\n",
     # re-derived (4.1-6): every world of the family has two on PATH, so its D-1 cases go red with it
     _ids(IN_HARNESS, "asked", "asked-all") | _ids(IN_NO_CHOICE, "several-and-no-terminal")
     | _ids(IN_OFFERED, "keeps-the-repo-root", "keeps-the-profile", "D-1-names-the-top-it-found",
            "D-1-keeps-a-repo-root-as-given", "D-1-quotes-the-top", "D-1-names-none-outside-any-repository"), TIC),
    ("IN21 the check counts line ends", IN_STEPS,
     "    return current.replace(b\"\\r\\n\", b\"\\n\") == wanted.replace(b\"\\r\\n\", b\"\\n\")\n",
     "    return current == wanted\n", _ids(IN_CHECK_STATE, "line-ends-aside"), TIC),
    ("IN22 the check takes a block that is there for the same", IN_STEPS,  # part 2: + IN_GUARD_BOTH (replaced now)
     "    return SAME if same_but_for_line_ends(text[span[0]:span[1]].encode(\"utf-8\"), the_block(rules).encode(\"utf-8\")) \\\n        else DIFFERS\n",
     "    return SAME\n",
     # R1: what the check calls the same, the install now leaves — so the v11 block is no longer replaced either
     _ids(IN_CHECK_STATE, "the-block-by-its-whole-text") | _ids(IN_RULES_LAND, "v11-replaced-where-it-stands")
     | {IN_DRY_RUN, IN_GUARD_BOTH}, TIC),
    ("IN23 the check never asks an arc's roles", IN_CHECK,
     "                 for arc in arcs_held(register, tracking)\n", "                 for arc in ()\n",
     _ids(IN_CHECK_STATE, "an-arc-block-renamed-away"), TIC),
    ("IN24 a store's register is checked only when it is a file", IN_COMMAND,
     "    return roots is not None and (names_an_external_root(roots) or roots.registry.is_file())\n",
     "    return roots is not None and roots.registry.is_file()\n",
     _ids(IN_CHECK_STATE, "a-store-moved-away") | {IN_STORE_SENTENCE}, TIC),
    ("IN25 --dry-run installs", IN_COMMAND,
     "    if options.mode == DRY_RUN:\n", "    if False:\n",
     {IN_DRY_RUN} | _ids(IN_HARNESS, "recorded", "recorded-by-import", "an-import-in-a-code-span-records-nothing",
                         "found", "asked", "asked-all", "what-agents-md-imports-records-nothing",
                         "recorded-in-dot-claude", "an-imported-file-not-utf8-stops-nothing"), TIC),
    ("IN26 v11 tracking files beside no register are taken", IN_TRACKING,
     "    if found:\n", "    if False:\n", _ids(IN_REFUSAL, "v11-files", "v11-session-context-alone"), TIC),
    ("IN27 a replaced skill is not kept", IN_STEPS,
     "    if step.backup is not None:\n        write_new_file(step.backup, step.at.read_bytes())\n", "",
     {IN_SKILL_TWICE, IN_DANGLING}, TIC),
    ("IN28 a checkout that holds a register is given the tracking placements", IN_COMMAND,
     "        return Checkout(project, roots, profile, register=refuse_a_register_it_does_not_serve(roots))\n",
     "        refuse_a_register_it_does_not_serve(roots)\n",
     # the check worlds hold a register too: an arc folder or an edited context.md is then "not the install's own"
     {IN_ON_TRACKING, IN_ROLE_NOT_UTF8}
     | _ids(IN_CHECK_STATE, "a-shared-block-renamed-away", "an-arc-block-renamed-away", "an-arc-control"), TIC),
    ("IN29 --level is ignored", STORE_CLI,
     "level=args.level, mode=_mode(args),", "level=USER, mode=_mode(args),",
     _ids(IN_REFUSAL, "level-project-under-zero-footprint") | {IN_LEVEL_STORY}, TIC),
    ("IN30 a code span is not skipped: an import inside one records its harness", IN_RULES, *IN_NO_SPANS,
     _ids(IN_HARNESS, "an-import-in-a-code-span-records-nothing"), TIC),
    ("IN31 a .tracking that is a link is written through", IN_TRACKING,
     "    if tracking.is_symlink():\n        raise LayoutRefusal(", "    if False:\n        raise LayoutRefusal(",
     _ids(IN_REFUSAL, "a-tracking-link"), TIC),
    ("IN32 a --repo-root in no work tree installs zero-footprint", IN_COMMAND,
     "    if repo_root is not None and project is None:\n", "    if False:\n",
     _ids(IN_REFUSAL, "a-repo-root-that-is-not-there"), TIC),
    ("IN33 outside any repository the refusal offers the profile it cannot give", IN_PROFILE,
     'f"Run it in a repository, or run without --profile for the {found} profile"',
     'f"Run without --profile to install the {found} profile"',
     {"test_outside_any_repository_the_in_repo_profile_is_refused"}, TIC),
    ("IN34 an unchanged rules file is written again", IN_STEPS,
     "    if state == SAME:\n        return Step(placement, UNCHANGED, SAME, at)\n",
     "    if state == SAME:\n        return Step(placement, UNCHANGED, SAME, at, text.encode(\"utf-8\"))\n",
     {IN_SECOND_RUN}, TIC),
    ("IN35 a rules file that is not UTF-8 is read with replacements", IN_RULES,
     '        return data.decode("utf-8")\n', '        return data.decode("utf-8", errors="replace")\n',
     _ids(IN_REFUSAL, "not-utf8"), TIC),
    ("IN36 an opening marker alone is taken for a block", IN_RULES,
     "    if openings and end == -1:\n", "    if False:\n", _ids(IN_REFUSAL, "an-opening-marker-alone"), TIC),
    ("IN37 a file where a folder goes is not refused", IN_STEPS,
     "            if not folder.is_dir():\n", "            if False:\n",
     _ids(IN_REFUSAL, "a-file-where-a-folder-goes"), TIC),
    ("IN38 an unknown harness name is dropped", IN_CHOOSE,
     "    if unknown or not names:\n", "    if not names:\n",
     _ids(IN_REFUSAL, "an-unknown-harness", "one-unknown-harness-among-known"), TIC),
    ("IN39 the check never asks the shared roles", IN_CHECK,
     "    checks = _shared_checks(register, roots.tracking) + _arc_checks(register, roots.tracking)\n",
     "    checks = _arc_checks(register, roots.tracking)\n",
     # re-derived (part 1 of the mends): context.md that is not UTF-8 is a SHARED role's file
     _ids(IN_CHECK_STATE, "a-shared-block-renamed-away") | {IN_ROLE_NOT_UTF8}, TIC),
    ("IN40 zero-footprint writes its rules into the repository", IN_READS_PY,
     "    if profile == IN_REPO:\n        return repository_rules_files(harness, folders.project)\n",
     "    if folders.project is not None:\n        return repository_rules_files(harness, folders.project)\n",
     # since A3's mend the drift is refused, so the store worlds' install refuses: their builders fail
     {"test_zero_footprint_writes_nothing_in_the_repository_or_its_git_folder", IN_STORE_SENTENCE}
     | _ids(IN_CHECK_STATE, "a-store", "a-store-moved-away")
     # 4.1-5: N7 reads the home through the same table function, so a repository's own block reads as a home block
     | {IN_GUARD_BOTH, IN_INTERRUPTED, IN_DRY_RUN} | _ids(IN_REFUSAL, "a-later-version-is-never-downgraded")
     | _ids(IN_RULES_LAND, "v11-replaced-where-it-stands")
     | _ids(IN_HARNESS, "an-import-in-a-code-span-records-nothing", "recorded-by-import", "recorded-in-dot-claude", "recorded",
            "what-agents-md-imports-records-nothing"), TIC),
    ("IN41 no rules file records a harness", IN_CHOOSE,
     "    recorded = tuple(harness for harness in HARNESSES if records(harness))\n", "    recorded = ()\n",
     _ids(IN_HARNESS, "recorded", "recorded-by-import", "an-import-in-a-code-span-records-nothing",
          "what-agents-md-imports-records-nothing", "recorded-in-dot-claude") | {IN_CHECK_RECORDED}, TIC),
    ("IN42 every harness is taken as found on PATH", IN_CHOOSE,
     "    found = tuple(harness for harness in HARNESSES if on_path(harness.program))\n", "    found = tuple(HARNESSES)\n",
     _ids(IN_HARNESS, "found", "an-imported-file-not-utf8-stops-nothing") | _ids(IN_NO_CHOICE, "none-on-path")
     | {IN_A_FOLDER}, TIC),
    ("IN43 `next` names each file by its name alone, not from the top", IN_COMMAND,
     "    return \"/\".join(relative_parts(path, top))\n", "    return path.name\n", {IN_NEW_REPO, IN_LEVEL_STORY}, TIC),
    ("IN44 a harness path spelled in another module", IN_PLACEMENTS,
     'RULES_ASSET = "rules/session-rules.md"\n', 'RULES_ASSET = "rules/session-rules.md"\n_ELSEWHERE = ".agents/skills"\n',
     {"test_the_harness_paths_are_spelled_in_one_module", IN_CONSTANTS}, TIP),  # 4.1-5: the drift's constant is read by none
    ("IN45 a status the install answers with is not documented", IN_COMMAND,
     "2     ``no_harness``      no harness named, recorded or the only one found, and none could be asked\n", "",
     {"test_the_install_documents_exactly_the_statuses_it_answers_with"}, TIP),
    # ---- the mends after review 4.1-2, part 1: test_install_repository.py (TIR) ----
    ("IN46 git that gives no answer reads as no repository", IN_REPOSITORY,
     "    if not folder.is_dir():\n        return None\n    return next(",
     "    if True:\n        return None\n    return next(",
     _ids(IR_GIT, "git-not-on-path", "a-git-file-naming-no-folder", "an-unknown-format", "another-owner",
          "L04-a-git-link-to-nowhere"), TIR),
    ("IN47 a root a setting names here with no register gets a .tracking/", IN_TRACKING,
     "    if roots is not None and roots.source is not None and not roots.is_external and not holds:\n",
     "    if False:\n",
     _ids(IR_REFUSAL, "a-root-named-here-by-config-holding-no-register",
          "a-root-named-here-by-the-variable-holding-no-register", "the-same-checked",
          "the-same-checked-under-zero-footprint"), TIR),
    ("IN48 zero-footprint writes in the repository its home lies in", IN_PROFILE,
     "    if profile.name == IN_REPO or not inside:\n", "    if True:\n",
     _ids(IR_REFUSAL, "zero-footprint-with-home-the-repository", "zero-footprint-with-codex-home-in-the-repository",
          "K44-the-remedy-of-a-named-profile"), TIR),
    ("IN49 a new file is written in place, not through a temp file", IN_STEPS,
     "did not plan to\", str(path))\n    fileio.write_bytes(path, data)\n",
     "did not plan to\", str(path))\n    fileio.create_text(path, data.decode(\"utf-8\"))\n",
     _ids(IR_CUT, "a-rules-file", "a-tracking-file", "the-register") | {IR_NOT_UTF8_SKILL}, TIR),
    ("IN50 no last look before a new file", IN_STEPS,
     "    if os.path.lexists(path):\n        raise FileExistsError(", "    if False:\n        raise FileExistsError(",
     {IN_LAST_LOOK}, TIP),
    ("IN51 a *.st-tmp in .tracking/ is foreign", IN_TRACKING,
     "        if not name.endswith(TMP_SUFFIX) and not _is_the_installs(", "        if not _is_the_installs(",
     _ids(IR_CUT, "a-tracking-file", "the-register"), TIR),
    ("IN52 a skill that differs in its line ends alone is replaced", IN_STEPS,
     "    if same_but_for_line_ends(current, wanted):\n        return Step(placement, UNCHANGED, SAME, at)\n    return",
     "    if current == wanted:\n        return Step(placement, UNCHANGED, SAME, at)\n    return",
     _ids(IR_SAME, "a-skill"), TIR),
    ("IN53 a block the check calls the same is written again", IN_STEPS,
     "    if state == SAME:\n        return Step(placement, UNCHANGED, SAME, at)\n", "",
     _ids(IR_SAME, "a-block") | {IR_PUBLISHED}, TIR),
    ("IN54 a file that cannot be read is a bare errno, failed", IN_READS_PY,
     "    except OSError as exc:\n        if exc.errno == errno.ELOOP:", "    except UnicodeError as exc:\n        if exc.errno == errno.ELOOP:",
     # 4.1-5: the drift lets a loop's ELOOP escape too (N10), and K05's world reads the file at the choice
     IR_CANNOT_READ | _ids(IR_LOOP, "a-rules-file", "the-claude-folder", "the-home-claude-folder")
     | _ids(IR_REFUSAL, "K05-an-unreadable-rules-file-refuses-the-choice"), TIR),
    ("IN55 a failure does not name the backup it made", IN_COMMAND,
     "    if failed.backup is None or not os.path.lexists(failed.backup):\n", "    if True:\n",
     {IR_BACKUP_NAMED}, TIR),
    ("IN56 a new .tracking/ git ignores is taken", IN_TRACKING,
     "    if hidden:\n        name =", "    if False:\n        name =",
     _ids(IR_REFUSAL, "a-new-tracking-folder-git-ignores", "a-new-tracking-folder-every-dot-folder-rule-ignores",
          "a-rule-that-hides-the-register-folder"), TIR),
    ("IN57 a placed file git ignores is not said", IN_COMMAND,
     "    return (*(_ignored_warning(path, rule) for path, rule in ignored.items()),\n",
     "    return (\n",
     # and the take-back control, whose one warning (AGENTS.md) goes with the rest
     {IR_IGNORED_WARNED, "test_a_rules_file_a_rule_takes_back_is_no_file_git_ignores"}, TIR),
    ("IN58 `next` names what this run placed, not what git says is uncommitted", IN_COMMAND,
     "    left = uncommitted(planned.project, _files_the_install_places(planned))\n",
     "    left = _files_the_install_places(planned)\n",
     {IR_TWICE, IR_EDITED, IR_IGNORED_WARNED, IR_IGNORED_ADDED, IR_COMMITTED, IR_GIT_AFTER}, TIR),
    ("IN59 `next` forgets the tracking files an earlier run placed", IN_COMMAND,
     "if _a_new_tracking_folder(planned) \\\n        else []", "if False \\\n        else []", {IR_TWICE}, TIR),
    ("IN60 the printed command does not quote the top", IN_COMMAND,
     "{shlex.quote(str(planned.project))} add", "{planned.project} add", {IR_SUBFOLDER}, TIR),
    ("IN61 a backup in the repository is not said", IN_COMMAND,
     "    return \"\".join(f\" {name} keeps what was there before: it is not one to commit.\" for name in kept)\n",
     "    return \"\"\n", {IR_BAK}, TIR),
    ("IN62 an answer does not name its project", IN_COMMAND,
     "    return {\"status\": status, \"project\": None if planned.project is None else str(planned.project),\n",
     # re-derived (4.1-6): the D-1 stories ask the project of the command they ran from another folder
     "    return {\"status\": status,\n",
     {IR_PROJECT, IR_MEND_CMD} | _ids(IR_WAYS_ON, "point-the-clone-at-a-store-then-install", "install-in-repo-by-name"),
     TIR),
    ("IN63 a store that cannot be used is not warned of at install", IN_COMMAND,
     "            *((finding.reason,) if finding is not None else ()), *two)\n", "            *two)\n",
     _ids(IR_WARNED, "a-store-that-cannot-be-used"), TIR),
    ("IN64 two registers are not warned of at install", IN_COMMAND,
     "    two = unread_register_warnings(checkout.roots, checkout.register) if checkout.register is not None else ()\n",
     "    two = ()\n", _ids(IR_WARNED, "two-registers"), TIR),
    ("IN65 another branch holding a register is taken", IN_TRACKING,
     "    if held:\n        shown =", "    if False:\n        shown =",
     _ids(IR_REFUSAL, "another-branch-holds-a-register", "a-remote-tracking-branch-holds-one",
          "L09-a-detached-head-has-no-branch-of-its-own", "L10-every-branch-that-holds-one-is-named"), TIR),
    ("IN66 the checked-out branch counts as another", IN_REPOSITORY,
     "        refs = [ref for ref in git.branch_refs() if ref != f\"{HEADS}{current}\"]\n",
     # 4.1-5: EQUIVALENT since N6 — the branch checked out is HEAD, in its own history (`_merged_here`): the filter
     # only spares a process; kept as a row so a change to N6 that makes it matter again is seen
     "        refs = git.branch_refs()\n", set(), TIR),
    ("IN67 the question is put where stderr is no terminal", STORE_CLI,
     "    return sys.stdin.isatty() and sys.stderr.isatty()\n", "    return sys.stdin.isatty()\n",
     {IR_NO_TERMINAL}, TIR),
    ("IN68 a CODEX_HOME in the repository is said to be HOME", IN_PROFILE,
     "    return next((BY_NAME[name].config_variable for", "    return next((\"HOME\" for",
     _ids(IR_REFUSAL, "zero-footprint-with-codex-home-in-the-repository"), TIR),
    # ---- review 4.1-2 B's NONE rows and verifier B's: test_install_command.py (TIC) ----
    ("IN69 asked with no terminal (D34)", STORE_CLI,
     "_ask_on_the_terminal if _a_question_can_be_put() else None", "_ask_on_the_terminal",
     _ids(IN_NO_CHOICE, "several-and-no-terminal"), TIC),
    ("IN70 a store that cannot be used is said in the loader's words (D91)", IN_CHECK,
     "    finding = store_finding(roots) if names_an_external_root(roots) else None\n", "    finding = None\n",
     {IN_STORE_SENTENCE}, TIC),
    ("IN71 the one harness found is the table's first (D101)", IN_CHOOSE,
     "    if len(found) == 1:\n        return Chosen(found, FOUND)\n",
     "    if len(found) == 1:\n        return Chosen(HARNESSES[:1], FOUND)\n", _ids(IN_HARNESS, "found"), TIC),
    ("IN72 the commands offered drop --repo-root (D38)", STORE_CLI,
     # re-derived (4.1-6): a relative --repo-root given is dropped the same way
     "             (\"--repo-root\", args.repo_root)]\n", "             ]\n",
     _ids(IN_OFFERED, "keeps-the-repo-root", "D-1-keeps-a-repo-root-as-given"), TIC),
    ("IN73 the commands offered drop --profile (X6)", STORE_CLI,
     "    given = [(\"--profile\", args.profile), ", "    given = [", _ids(IN_OFFERED, "keeps-the-profile"), TIC),
    # part 2: `imported` is gone — D68's CLAUDE.md that imports AGENTS.md is H3's new file, made to import alone
    ("IN74 a CLAUDE.md made to import AGENTS.md gets a block of its own too (D68, H3)", IN_READS_PY,
     "    seeded = replace(new, start=import_line(harness.imports_when_made), gets_block=not holders)\n",
     "    seeded = replace(new, start=import_line(harness.imports_when_made), gets_block=True)\n", {IN_NEW_REPO}, TIC),
    ("IN75 the read-twice sentence is said of one block (D69)", IN_READS_PY,
     "        if touched and len(holders) > 1:\n", "        if touched and len(holders) > 0:\n",
     {IN_NOT_WARNED, IN_GUARD_BOTH}, TIC),
    ("IN76 Claude Code follows no import (D13)", IN_HARNESSES,
     "skills_follow_config=True, import_hops=4,", "skills_follow_config=True, import_hops=0,",
     # re-derived after its first run: with Claude Code's hops 0 both harnesses tie, so it is planned FIRST and makes
     # a CLAUDE.md with a block of its own before AGENTS.md is planned — the check worlds then read one block
     _ids(IN_RULES_LAND, "claude-md-imports-agents-md") | _ids(IN_HARNESS, "recorded-by-import")
     | {IN_CLAUDE_ALONE, IN_GUARD_BOTH, IN_NEW_REPO}, TIC),
    ("IN77 a register that cannot be read is a crash (D77)", IN_TRACKING,
     "    except RegistryError as exc:\n        raise LayoutRefusal(f\"{roots.registry} cannot be read",
     "    except ImportError as exc:\n        raise LayoutRefusal(f\"{roots.registry} cannot be read",
     _ids(IN_REFUSAL, "a-register-that-cannot-be-read"), TIC),
    ("IN78 session-context.md is no v11 file (D79)", IN_TRACKING,
     "V11_TRACKING_FILES = (\"session-log.md\", \"session-context.md\")\n", "V11_TRACKING_FILES = (\"session-log.md\",)\n",
     _ids(IN_REFUSAL, "v11-session-context-alone"), TIC),
    ("IN79 the answer `all` names no harness (D85)", IN_CHOOSE,
     "    taken = tuple(found) if names == [ALL] else tuple(", "    taken = tuple(", _ids(IN_HARNESS, "asked-all"), TIC),
    ("IN80 only an absent rules file reads as none (X1)", IN_READS_PY,
     "    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):\n        return None\n",
     "    except FileNotFoundError:\n        return None\n", {IN_A_FOLDER}, TIC),
    ("IN81 CODEX_HOME is not stripped (X2)", IN_HARNESSES,
     "            for harness in HARNESSES if environ.get(harness.config_variable, \"\").strip()}\n",
     "            for harness in HARNESSES if environ.get(harness.config_variable, \"\")}\n", {IN_WHITE_SPACE}, TIC),
    # part 2: the guard is H2 — Codex follows no import (H4); following them, it plans in the table's order too
    ("IN82 Codex follows imports (X3, H4)", IN_HARNESSES,
     "project_doc_bytes=32 * 1024, skill_at_both_levels=\"codex lists it twice\")",
     "project_doc_bytes=32 * 1024, skill_at_both_levels=\"codex lists it twice\", import_hops=4)",
     _ids(IN_RULES_LAND, "the-guard-is-claude-codes-alone", "claude-md-imports-agents-md")
     | _ids(IN_HARNESS, "what-agents-md-imports-records-nothing") | {IN_NEW_REPO, IN_NOT_WARNED}, TIC),
    ("IN83 a role file that is not UTF-8 is a crash (X4)", IN_CHECK,
     "    except (LocatorError, ValueError, KeyError) as exc:\n", "    except (LocatorError, KeyError) as exc:\n",
     {IN_ROLE_NOT_UTF8}, TIC),
    ("IN84 a contradicted profile's remedy is lost (X5)", IN_PROFILE,
     "f\"Run without --profile to install the {found} profile\")", "f\"Run it again\")",
     _ids(IN_REFUSAL, "a-contradicted-profile-says-to-run-without-it"), TIC),
    ("IN85 a backup name is free when the link it is points nowhere (X7)", IN_STEPS,
     "backup=next_backup(at, os.path.lexists))", "backup=next_backup(at, os.path.exists))", {IN_DANGLING}, TIC),
    ("IN86 the foreign-folder refusal names no entry (D74)", IN_TRACKING,
     "holds what is not the install's own ({shown}): the", "holds what is not the install's own: the",
     _ids(IN_REFUSAL, "a-foreign-tracking-folder"), TIC),
    ("IN87 zero-footprint named in a tracked repository is taken (D100)", IN_PROFILE,
     "    return given == ZERO_FOOTPRINT and roots is not None and not names_an_external_root(roots) and not holds_a_register\n",
     "    return given == ZERO_FOOTPRINT and roots is not None and not names_an_external_root(roots)\n",
     _ids(IN_REFUSAL, "zero-footprint-in-a-tracked-repository"), TIC),
    ("IN88 an empty --harness is taken as not given (D83)", IN_CHOOSE,
     "    if unknown or not names:\n", "    if unknown:\n", _ids(IN_REFUSAL, "an-empty-harness-list"), TIC),
    ("IN89 the check does not say an arc on another branch is not checked (D92)", IN_CHECK,
     "all(check.resolves for check in checks), checks, (ON_OTHER_BRANCHES,))",
     "all(check.resolves for check in checks), checks)", IN_SAYS_BRANCHES, TIC),
    ("IN90 the check says every placement is the same when one differs (D18)", IN_COMMAND,
     "    placed = \"every placement is the same\" if same else", "    placed = \"every placement is the same\" if True else",
     _ids(IN_CHECK_STATE, "nothing-installed", "a-skill-edited", "the-block-by-its-whole-text"), TIC),
    ("IN91 the dry run names an added block for a replaced one (D70)", IN_STEPS,
     "REPLACE_BLOCK if span else ADD_BLOCK", "ADD_BLOCK", {IN_DRY_RUN}, TIC),
    ("IN92 a failure says nothing is left to write (D30)", IN_COMMAND,
     "    rest = [str(step.at) for step in planned.steps[len(done):] if step.data is not None]\n", "    rest = []\n",
     {IN_INTERRUPTED}, TIC),
    ("IN93 a .claude/ of settings is a v11 layout", IN_TRACKING,
     "V11_TRACKING_FILES = (\"session-log.md\", \"session-context.md\")\n",
     "V11_TRACKING_FILES = (\"session-log.md\", \"session-context.md\", \"settings.json\")\n", {IN_SETTINGS}, TIC),
    ("IN94 a rule that takes a file back counts as one that ignores it", IN_REPOSITORY,
     "            if not pattern.startswith(\"!\")}", "            if True}",
     {"test_a_rules_file_a_rule_takes_back_is_no_file_git_ignores"}, TIR),
    # ---- the mends after review 4.1-2, part 2: what a harness reads (TIP pure, TIC, TIR, TIRD) ----
    ("IN95 one hop more than the harness follows", IN_READS_PY,
     "    if fact.text is None or fact.hop >= import_hops:\n", "    if fact.text is None or fact.hop > import_hops:\n",
     _ids(IN_READS, "four-hops-and-no-fifth") | {IN_NO_IMPORT}
     | _ids(IN_PLANS, "a-fifth-hop-from-the-new-claude-md-is-not-read"), TIP),
    ("IN96 a file is read again when it is imported again", IN_READS_PY,
     "        seen.add(key)\n", "        seen.add(None)\n", _ids(IN_READS, "depth-first-each-once"), TIP),
    ("IN97 an imported file that cannot be used refuses (H5)", IN_READS_PY, *IN_EVERY_PROBLEM,
     _ids(IN_PLANS, "an-imported-file-not-utf8-stops-nothing", "an-imported-marker-in-code-stops-nothing"), TIP),
    ("IN98 an imported file that cannot be used refuses the harnesses recorded (H5, F4b)", IN_READS_PY,
     *IN_EVERY_PROBLEM, _ids(IN_HARNESS, "an-imported-file-not-utf8-stops-nothing"), TIC),
    ("IN99 an imported file that cannot be used refuses the install (H5, C-L3)", IN_READS_PY, *IN_EVERY_PROBLEM,
     _ids(IN_R2, "C-L3-an-imported-file-not-utf8-stops-nothing"), TIRD),
    ("IN100 a new CLAUDE.md beside AGENTS.md imports nothing (H3)", IN_READS_PY,
     "    if shared is None:\n        return (new,)\n", "    if True:\n        return (new,)\n",
     _ids(IN_PLANS, "an-empty-repository-both", "claude-code-beside-agents-md-keeps-it-read", "both-beside-agents-md",
          "claude-code-beside-an-agents-md-holding-v11", "the-new-claude-md-follows-what-agents-md-imports-at-once",
          "two-hops-below-agents-md", "a-fifth-hop-from-the-new-claude-md-is-not-read"), TIP),
    ("IN101 CLAUDE.local.md does not keep AGENTS.md unread (H3)", IN_HARNESSES,
     "local_rules=(\"CLAUDE.local.md\",), imports_when_made", "local_rules=(), imports_when_made",
     _ids(IN_PLANS, "claude-local-md-already-silences-agents-md"), TIP),
    ("IN102 .claude/CLAUDE.md is not read (F5, C-L8)", IN_HARNESSES, *IN_NO_DOT_CLAUDE,
     _ids(IN_PLANS, "dot-claude-alone-gets-the-block", "dot-claude-importing-agents-md", "dot-claude-holding-v11")
     | _ids(IN_ENTRY_REFUSED, "a-marker-in-code"), TIP),
    ("IN103 .claude/CLAUDE.md records nothing (F5)", IN_HARNESSES, *IN_NO_DOT_CLAUDE,
     _ids(IN_HARNESS, "recorded-in-dot-claude"), TIC),
    ("IN104 an import outside the ground counts (H1)", IN_READS_PY,
     "            if fact.version is not None and (fact.via is None or in_ground(fact.path, profile, folders))]\n",
     "            if fact.version is not None]\n",
     _ids(IN_PLANS, "an-import-outside-the-repository-counts-for-nothing")
     | _ids(IN_HOME_PLANS, "a-home-import-into-the-repository-counts-for-nothing",
            "a-repository-inside-the-home-folder-is-no-ground"), TIP),
    ("IN105 zero-footprint's ground holds the repository inside the home folder", IN_READS_PY,
     "    return not in_the_project and any(", "    return any(",
     _ids(IN_HOME_PLANS, "a-repository-inside-the-home-folder-is-no-ground"), TIP),
    ("IN106 a double read is never said (H2)", IN_READS_PY,
     "        if touched and len(holders) > 1:\n", "        if False:\n",
     _ids(IN_PLANS, "claude-md-and-its-import-both-get-todays-and-it-is-said",
          "the-codex-run-that-makes-claude-code-read-twice-says-so", "a-codex-run-gives-claude-md-nothing",
          "an-import-outside-the-repository-counts-for-nothing")
     | _ids(IN_HOME_PLANS, "a-home-import-into-the-repository-counts-for-nothing",
            "a-repository-inside-the-home-folder-is-no-ground") | {IN_SENTENCE}, TIP),
    ("IN107 a double read is said only by its harness's own run (C-L6, F6)", IN_READS_PY,
     "        touched = harness in harnesses or any(_key(fact.path, identity) in keys for fact in holders)\n",
     "        touched = harness in harnesses\n",
     _ids(IN_PLANS, "the-codex-run-that-makes-claude-code-read-twice-says-so", "a-codex-run-gives-claude-md-nothing")
     | {IN_SENTENCE}, TIP),
    ("IN108 a block outside the ground is not said", IN_READS_PY, *IN_NOT_SAID_OUTSIDE,
     _ids(IN_PLANS, "an-import-outside-the-repository-counts-for-nothing")
     | _ids(IN_HOME_PLANS, "a-home-import-into-the-repository-counts-for-nothing",
            "a-repository-inside-the-home-folder-is-no-ground"), TIP),
    ("IN109 a block outside the repository is not said at install", IN_READS_PY, *IN_NOT_SAID_OUTSIDE,
     {IN_OUTSIDE, IN_OUTSIDE_THROUGH}, TIRD),  # re-derived (4.1-6): D01's test names the outside file too
    ("IN110 an escaped space ends the path (F9b)", IN_RULES,
     "    found = [_imported_path(match.group(1).replace(\"\\\\ \", \" \"), folder, home)",
     "    found = [_imported_path(match.group(1), folder, home)",
     _ids(IN_IMPORTS, "an-escaped-space") | _ids(IN_READS, "an-escaped-space"), TIP),
    ("IN111 any fence closes a fenced block", IN_RULES,
     "    return (match is not None and match.group(1)[0] == opening[0] and len(match.group(1)) >= len(opening)\n",
     "    return (match is not None\n", _ids(IN_IMPORTS, "a-fence-closed-by-its-own-character"), TIP),
    ("IN112 a backtick info string holding a backtick opens a fence", IN_RULES,
     "    if match is None or (match.group(1)[0] == \"`\" and \"`\" in match.group(2)):\n", "    if match is None:\n",
     _ids(IN_IMPORTS, "a-backtick-info-string-opens-no-fence"), TIP),
    ("IN113 a marker inside code is taken for a marker (H6, R8)", IN_RULES, *IN_MARKER_IN_CODE_TAKEN,
     _ids(IN_BROKEN, "a-marker-in-a-code-span", "a-block-in-a-fence-is-an-example"), TIP),
    ("IN114 a fenced example is replaced by the rules (R8)", IN_RULES, *IN_MARKER_IN_CODE_TAKEN,
     _ids(IN_REFUSAL, "a-fenced-example-is-no-block"), TIC),
    ("IN115 a block is added after a fence never closed", IN_RULES,
     "    if any(end == len(text) and not _closes_on_its_last_line(text, start) for start, end in _fenced_blocks(text)):\n",
     "    if False:\n", _ids(IN_BROKEN, "no-block-added-after-an-open-fence"), TIP),
    ("IN116 a later block is downgraded (H7)", IN_STEPS,
     "    if version is not None and version > VERSION:\n", "    if False:\n",
     _ids(IN_REFUSAL, "a-later-version-is-never-downgraded"), TIC),
    ("IN117 Claude Code's skills ignore CLAUDE_CONFIG_DIR (H8)", IN_HARNESSES, *IN_SKILLS_AT_HOME,
     _ids(IN_CHOICE, "claude-config-dir-set"), TIP),
    ("IN118 the same, through the command (H8)", IN_HARNESSES, *IN_SKILLS_AT_HOME, {IN_CONFIG}, TIRD),
    ("IN119 a file written outside through a link is not named in its placement (H9)", IN_COMMAND,
     "        answer[\"written_at\"] = str(step.at)\n", "        pass\n", {IN_LINK}, TIRD),
    ("IN120 a file written outside through a link is not said (H9)", IN_NOTICES,
     "    return (*(_through_a_link(step, profile) for step in steps if written_outside(step, profile, folders)),\n",
     "    return (*(_through_a_link(step, profile) for step in () if written_outside(step, profile, folders)),\n",
     {IN_LINK}, TIRD),
    ("IN121 an AGENTS.override.md is not said (H10)", IN_NOTICES,
     "                 if BY_NAME[name].override and os.path.lexists(", "                 if False and os.path.lexists(",
     _ids(IN_SAID, "codex-reads-the-override") | {IN_CHECK_SPEAKS}, TIRD),
    ("IN122 a block past 32 KiB is not said (H10)", IN_NOTICES,
     "                 if BY_NAME[name].project_doc_bytes and end > BY_NAME[name].project_doc_bytes)\n",
     "                 if False)\n", _ids(IN_SAID, "past-32-kib", "K23-a-block-whose-closing-marker-ends-past-32-kib"), TIRD),
    ("IN123 the rules at home and in the repository are not said (H10)", IN_NOTICES,
     "    if not held or not placed:\n        return ()\n", "    if True:\n        return ()\n",
     _ids(IN_SAID, "the-rules-at-home-and-in-the-repository", "todays-text-at-home-is-read-twice-and-that-is-all",
          "an-old-block-at-home-is-named-with-its-remedy", "an-earlier-text-of-v12-at-home")
     | _ids(IN_ON_ITS_OWN, "claude-code-reads-agents-md-on-its-own") | IN_ON_ITS_OWN_IMPORTS, TIRD),  # (4.1-6: D02)
    ("IN124 a skill at both levels is not said (H10)", IN_NOTICES,
     "                 if os.path.lexists(other) and not same_folder(other, step.placement.path))\n",
     "                 if False)\n", _ids(IN_SAID, "a-skill-at-both-levels"), TIRD),
    ("IN125 a check speaks of the world an install would leave", IN_COMMAND,
     "    return tuple(step for step in steps if mode != CHECK or step.state == SAME)\n", "    return tuple(steps)\n",
     {IN_CHECK_SPEAKS}, TIRD),
    ("IN126 a rule that hides .tracking/handoff/ is not asked (H11 b)", IN_COMMAND,
     "    return list({str(p.path.parent): p.path.parent for p in tracking_folder_files(new)}.values())\n",
     "    return [new]\n", _ids(IR_REFUSAL, "a-rule-that-hides-the-register-folder"), TIR),
    ("IN127 two rules placements are merged by spelling (reads)", IN_READS_PY,
     "        key, first = _key(placement.path, identity), merged.get(_key(placement.path, identity))\n",
     "        key, first = placement.path, merged.get(placement.path)\n",
     # re-derived after its first run: a link is merged again by placements(), so only a `..` spelling tells
     _ids(IN_PLANS, "dot-claude-importing-agents-md"), TIP),
    ("IN128 `next` names the tracking files once the register is committed (H11 a)", IN_COMMAND,
     "            and not committed(planned.project, roots.registry))\n", "            )\n", {IR_COMMITTED}, TIR),
    ("IN129 `next` forgets the files a harness reads the rules through", IN_COMMAND,
     "    through = [path for path in planned.read_through if _in(path, planned.project)]\n", "    through = []\n",
     # re-derived after its first run: the CLAUDE.md the user edited is the one read through (`@AGENTS.md`)
     {IR_TWICE, IR_RERUN, IR_EDITED}, TIR),
    ("IN130 an import that holds the block is not placed, over reviewer C's worlds (R2)", IN_READS_PY,
     *IN_ENTRIES_ONLY, IN_R2_BY_IMPORT | _ids(IN_R2, "V1-what-agents-md-imports-is-placed-in-the-run-that-makes-the-import"),
     TIRD),
    ("IN131 a check speaks of the world an install would leave, for the rules too", IN_READS_PY,
     "    after = read if as_found else _as_planned(read, planned, identity)\n",
     "    after = _as_planned(read, planned, identity)\n",
     {"test_the_codex_run_that_makes_claude_code_read_the_rules_twice_says_so_and_its_check_too"}, TIRD),
    # ---- the last mends (4.1-5): N1–N12, and the guards of K3's list ----------------------------------------------
    ("IN132 the new CLAUDE.md's import is followed one file deep (N1)", IN_READS_PY, IN_HOLDERS_LINE,
     IN_HOLDERS_LINE.replace("identity), profile", "identity)[:1], profile"),
     _ids(IN_PLANS, "the-new-claude-md-follows-what-agents-md-imports-at-once", "two-hops-below-agents-md"), TIP),
    ("IN133 the same, through the command (N1, V1)", IN_READS_PY, IN_HOLDERS_LINE,
     IN_HOLDERS_LINE.replace("identity), profile", "identity)[:1], profile"),
     _ids(IN_R2, "V1-what-agents-md-imports-is-placed-in-the-run-that-makes-the-import"), TIRD),
    ("IN134 the new CLAUDE.md's import is followed a hop too deep (N1)", IN_READS_PY,
     "    return files_read((shared,), harness.import_hops - 1, folders.home, read, identity)\n",
     "    return files_read((shared,), harness.import_hops, folders.home, read, identity)\n",
     _ids(IN_PLANS, "a-fifth-hop-from-the-new-claude-md-is-not-read"), TIP),
    ("IN135 the AGENTS.md Claude Code reads on its own is not read (N2, V2)", IN_READS_PY,
     "    return own if shared is None else own + files_read((shared,), harness.import_hops, folders.home, read)\n",
     "    return own\n", _ids(IN_ON_ITS_OWN, "claude-code-reads-agents-md-on-its-own") | IN_ON_ITS_OWN_IMPORTS,
     TIRD),  # re-derived (4.1-6): D02's world is read through the same AGENTS.md
    ("IN136 today's text twice is not said to cost nothing more (N3)", IN_NOTICES,
     "    if not old:\n        return f\"{said} Each is", "    if False:\n        return f\"{said} Each is",
     _ids(IN_SAID, "todays-text-at-home-is-read-twice-and-that-is-all"), TIRD),
    ("IN137 another text is told by its version alone (N3, R1)", IN_NOTICES, IN_BOTH_LEVELS_OLD,
     "    old = [fact for fact in held if fact.version < 12]\n", _ids(IN_SAID, "an-earlier-text-of-v12-at-home"), TIRD),
    ("IN138 the remedies of the two levels swapped (N3)", IN_NOTICES,
     "    if profile == IN_REPO:\n        return f\"`st-tracking install --harness",
     "    if profile != IN_REPO:\n        return f\"`st-tracking install --harness",
     # re-derived after its first run: the two worlds are in ONE file, so one row (its twin, IN139, became N2's)
     _ids(IN_SAID, "an-old-block-at-home-is-named-with-its-remedy", "an-earlier-text-of-v12-at-home")
     | _ids(IN_ON_ITS_OWN, "claude-code-reads-agents-md-on-its-own") | IN_ON_ITS_OWN_IMPORTS, TIRD),  # (4.1-6: D02)
    ("IN139 zero-footprint's other level is the home folder again (N2)", IN_NOTICES,
     "    if profile == IN_REPO:\n        return harness_reads(harness, ZERO_FOOTPRINT, folders)\n",
     "    if True:\n        return harness_reads(harness, ZERO_FOOTPRINT, folders)\n",
     _ids(IN_ON_ITS_OWN, "claude-code-reads-agents-md-on-its-own") | IN_ON_ITS_OWN_IMPORTS, TIRD),  # (4.1-6: D02)
    ("IN140 a folder link on the way is not followed to where it writes (N4, V5)", IN_STEPS,
     "    resolved = path.resolve()\n", "    resolved = path.resolve() if path.is_symlink() else path\n",
     {IR_FOLDER_LINK}, TIR),
    ("IN141 a link inside the ground counts as a write outside (N4, K21)", IN_NOTICES,
     "        and not in_ground(step.at, profile, folders)\n", "        and True\n",
     # re-derived after its first run: an in-repo run's home skill is not SPELLED in its ground (IN142's guard)
     {IR_LINK_INSIDE}, TIR),
    ("IN142 a path spelled outside the ground counts as a write outside (N4)", IN_NOTICES,
     "    return any(base is not None and path.is_relative_to(base) for base in bases)\n", "    return True\n",
     {IR_HOME_LINK}, TIR),
    ("IN143 `next` asks git of no link on the way (N4, V5, V6)", IN_COMMAND,
     "    links = uncommitted_links(planned.project, _links_on_the_way(planned))\n", "    links = []\n",
     {IR_FOLDER_LINK, IR_LINK_INSIDE}, TIR),
    ("IN144 a .claude linked out with no setting is a store (N5, V7)", IN_PROFILE,
     "    return roots.source is not None and roots.is_external\n", "    return roots.is_external\n",
     # re-derived after its first run: asked first, the setting keeps a looping .claude from `resolve` (N10's world)
     {IR_CLAUDE_LINK} | _ids(IR_LOOP, "the-claude-folder"), TIR),
    ("IN145 a ref already in HEAD's history counts as another branch (N6, V9)", IN_REPOSITORY,
     " if held is not None and not _merged_here(top, ref)]\n", " if held is not None]\n",
     _ids(IR_MERGED, "a-local-branch-behind-this-one", "the-remote-branch-behind-this-one"), TIR),
    ("IN146 a block at home stops no default (N7, V8)", IN_PROFILE,
     "    if not held_at_home:\n        return\n", "    if True:\n        return\n",
     IR_N7 | _ids(IR_WAYS_ON, "point-the-clone-at-a-store-then-install", "install-in-repo-by-name"), TIR),
    ("IN147 a profile named is refused beside a home block too (N7)", IN_PROFILE,
     "    return (profile.why == FOUND and profile.name == IN_REPO", "    return (profile.name == IN_REPO",
     # re-derived after the control was added: it takes the in-repo way by name first
     _ids(IR_WAYS_ON, "install-in-repo-by-name") | {IR_HOLDS_CONTROL}, TIR),
    ("IN148 the same, over the worlds that name the profile (N7)", IN_PROFILE,
     "    return (profile.why == FOUND and profile.name == IN_REPO", "    return (profile.name == IN_REPO",
     IN_SAID_AT_HOME, TIRD),
    ("IN149 only Claude Code's home file is asked (N7)", IN_READS_PY,
     "    return tuple(fact.path for harness in HARNESSES\n", "    return tuple(fact.path for harness in HARNESSES[:1]\n",
     _ids(IR_REFUSAL, "N7-any-harnesss-home-file"), TIR),
    ("IN150 a link loop is a file that cannot be read (N10)", IN_COMMAND,
     "    ((StepRefusal, LinkLoop), \"folder_error\", 1),\n", "    ((StepRefusal,), \"folder_error\", 1),\n",
     _ids(IR_LOOP, "a-skills-folder", "the-claude-folder", "a-rules-file", "the-home-claude-folder"), TIR),
    ("IN151 a loop met by identity is an internal bug (N10, V13)", IN_COMMAND,
     "rules.placements, identity=_identity_or_loop)\n", "rules.placements, identity=folder_identity)\n",
     _ids(IR_LOOP, "a-skills-folder", "the-home-claude-folder"), TIR),
    ("IN152 a loop met reading a file is read_error (N10)", IN_READS_PY,
     "        if exc.errno == errno.ELOOP:\n            raise link_loop(path) from exc\n",
     "        if False:\n            raise link_loop(path) from exc\n",
     _ids(IR_LOOP, "the-claude-folder", "a-rules-file"), TIR),
    ("IN153 a loop is named by the path asked, not the link (N10)", IN_READS_PY,
     "    loop = next((part for part in (*reversed(path.parents), path) if _loops(part)), path)\n", "    loop = path\n",
     _ids(IR_LOOP, "a-skills-folder", "the-claude-folder", "the-home-claude-folder"), TIR),
    ("IN154 git failing after the writes is a refusal (N9, V12)", IN_COMMAND,
     "    except GitGivesNoAnswer as exc:\n        return (f\"Every placement",
     "    except ZeroDivisionError as exc:\n        return (f\"Every placement", {IR_GIT_AFTER}, TIR),
    ("IN155 zero-footprint where no store is says nothing of it (N8, V10)", IN_COMMAND,
     "    if planned.project is None or names_an_external_root(planned.roots):\n",
     "    if True:\n", _ids(IR_ZF_NEXT, "named-where-no-store-is"), TIR),
    ("IN156 a clone on a store hears it has none (N8)", IN_COMMAND,
     "    if planned.project is None or names_an_external_root(planned.roots):\n",
     "    if planned.project is None:\n", _ids(IR_ZF_NEXT, "a-clone-on-a-store"), TIR),
    ("IN157 `next` calls a file read through one the install places (N12, V11)", IN_COMMAND,
     "of the files the install places, or that lead a harness to them: {", "of the files the install places: {",
     {IR_EDITED, IR_TAKES_BACK}, TIR),
    ("IN158 a differs check names no command (N12, V18)", IN_COMMAND,
     "(\"\" if same else f\" `{mend}` puts them in place.\")", "\"\"",
     _ids(IN_CHECK_STATE, "nothing-installed", "a-skill-edited", "the-block-by-its-whole-text"), TIC),
    ("IN159 the same, the command run as printed (N12)", IN_COMMAND,
     "(\"\" if same else f\" `{mend}` puts them in place.\")", "\"\"", {IR_MEND_CMD}, TIR),
    ("IN160 the command a check names keeps --check (N12)", IN_COMMAND,
     # re-anchored (4.1-6): `_as_given` takes the project the command names (D-1)
     "_as_given(replace(options, command=options.install_command), planned.project)", "_as_given(options, planned.project)",
     {IR_MEND_CMD}, TIR),
    ("IN161 install --help describes nothing (N11, V21)", STORE_CLI,
     "description=INSTALL_DESCRIPTION, formatter_class", "formatter_class", {IN_HELP}, TIP),
    ("IN162 a constant nothing reads (N11, V15)", IN_HARNESSES,
     "BY_NAME: Dict[str, Harness] = {harness.name: harness for harness in HARNESSES}\n",
     "BY_NAME: Dict[str, Harness] = {harness.name: harness for harness in HARNESSES}\nCODEX_HOME = CODEX.config_variable\n",
     {IN_CONSTANTS}, TIP),
    ("IN163 a broken block's file keeps no text (K04)", IN_READS_PY,
     "        return Read(path, via, hop, text, problem=exc)\n", "        return Read(path, via, hop, problem=exc)\n",
     _ids(IN_READS, "K04-a-broken-block-keeps-its-text-and-its-imports-are-read"), TIP),
    ("IN164 an unreadable own file does not refuse the choice (K05)", IN_READS_PY,
     "    reads = harness_reads(harness, profile, folders, read)\n    refuse_what_cannot_be_read(reads)\n    return bool(",
     "    reads = harness_reads(harness, profile, folders, read)\n    return bool(",
     _ids(IR_REFUSAL, "K05-an-unreadable-rules-file-refuses-the-choice"), TIR),
    ("IN165 a file outside the ground is read through (K18)", IN_READS_PY,
     "            if _key(path, identity) not in keys and in_ground(path, profile, folders)}\n",
     "            if _key(path, identity) not in keys}\n",
     _ids(IN_READ_THROUGH, "an-importer-outside-the-repository-is-not-one"), TIP),
    ("IN166 only the nearest importer is read through (K19)", IN_READS_PY,
     "        above.append(current.path)\n", "        above.append(current.path)\n        break\n",
     # re-derived after its first run: cut at the nearest importer, the outside one leaves the chain's top unnamed too
     _ids(IN_READ_THROUGH, "every-importer-up-the-chain", "an-importer-outside-the-repository-is-not-one"), TIP),
    ("IN167 the 32 KiB cap is said at home too (K22)", IN_NOTICES,
     "            *(said for step in rules if profile == IN_REPO for said in _past_the_cap(step)),\n",
     "            *(said for step in rules for said in _past_the_cap(step)),\n", {IN_CAP_HOME}, TIRD),
    ("IN168 the block's end is its closing marker's start (K23)", IN_NOTICES,
     "    end = data.find(CLOSING.encode(\"utf-8\")) + len(CLOSING)\n", "    end = data.find(CLOSING.encode(\"utf-8\"))\n",
     _ids(IN_SAID, "K23-a-block-whose-closing-marker-ends-past-32-kib"), TIRD),
    ("IN169 the placed file counts as the other level too (K24)", IN_NOTICES,
     "            and not any(same_folder(fact.path, path) for path in placed)]\n", "            ]\n", {IR_ONE_FILE}, TIR),
    ("IN170 a skill at both levels is said of one file (L01)", IN_NOTICES,
     "                 if os.path.lexists(other) and not same_folder(other, step.placement.path))\n",
     "                 if os.path.lexists(other))\n", {IR_ONE_FILE}, TIR),
    ("IN171 a git that fails asked what it ignores ignores nothing (K26)", IN_REPOSITORY,
     "    if answer.returncode not in (0, 1):\n", "    if False:\n",
     _ids(IR_REFUSAL, "K26-git-that-fails-asked-what-it-ignores"), TIR),
    ("IN172 a fence closed on the last line with no newline is open (K31)", IN_RULES,
     "    if any(end == len(text) and not _closes_on_its_last_line(text, start) for start, end in _fenced_blocks(text)):\n",
     "    if any(end == len(text) for start, end in _fenced_blocks(text)):\n",
     _ids(IN_BLOCK, "K31-a-fence-closed-on-the-last-line-with-no-newline-is-closed"), TIP),
    ("IN173 a fence may be indented any depth (K33)", IN_RULES,
     "FENCE = re.compile(r\"^ {0,3}(`{3,}|~{3,})(.*)$\")\n", "FENCE = re.compile(r\"^ *(`{3,}|~{3,})(.*)$\")\n",
     _ids(IN_IMPORTS, "K33-four-spaces-before-the-backticks-open-no-fence"), TIP),
    ("IN174 a closing fence may carry an info string (K34)", IN_RULES,
     "            and not match.group(2).strip())\n", "            )\n",
     _ids(IN_IMPORTS, "K34-a-run-with-an-info-string-closes-nothing"), TIP),
    ("IN175 a run nothing closes ends the line's spans (K35)", IN_RULES,
     "        if closing is None:\n            at += 1\n            continue\n", "        if closing is None:\n            break\n",
     _ids(IN_IMPORTS, "K35-after-a-run-nothing-closes-the-reading-goes-on"), TIP),
    ("IN176 a longer run closes a span (K36)", IN_RULES,
     "if len(runs[index].group()) == length), None)", "if len(runs[index].group()) >= length), None)",
     _ids(IN_IMPORTS, "K36-only-a-run-of-the-same-length-closes-a-span"), TIP),
    ("IN177 a tilde fence whose info string holds a backtick is no fence (L05)", IN_RULES,
     "    if match is None or (match.group(1)[0] == \"`\" and \"`\" in match.group(2)):\n",
     "    if match is None or \"`\" in match.group(2):\n", _ids(IN_IMPORTS, "L05-a-tilde-fence-may-hold-a-backtick"), TIP),
    ("IN178 the home-placement refusal never offers `without --profile` (K44)", IN_PROFILE,
     "f\"{', or without --profile' if profile.why == NAMED else ''}.\")", "f\".\")",
     _ids(IR_REFUSAL, "K44-the-remedy-of-a-named-profile"), TIR),
    ("IN179 a configured folder's ~ is not expanded (K45)", IN_HARNESSES,
     "Path(environ[harness.config_variable].strip()).expanduser().absolute()",
     "Path(environ[harness.config_variable].strip()).absolute()", {IR_TILDE}, TIR),
    ("IN180 another branch is asked where the checkout holds a register (K46)", IN_COMMAND,
     "    if holds:\n        return Checkout(project, roots, profile, register=refuse_a_register_it_does_not_serve(roots))\n",
     "    refuse_a_register_on_another_branch(project)\n    if holds:\n        return Checkout(project, roots, profile, "
     "register=refuse_a_register_it_does_not_serve(roots))\n", {IR_PUBLISHED}, TIR),
    ("IN181 a root a setting names is taken for a new tracking folder (K50)", IN_COMMAND,
     "    return (roots is not None and roots.source is None and same_folder(", "    return (roots is not None and same_folder(",
     {IR_SETTING_ROOT}, TIR),
    ("IN182 the in-repo `next` with nothing left says nothing of st-resume (K54)", IN_COMMAND,
     "        return \"Nothing the install places in the repository is left to commit. `st-resume` prints where things stand.\"\n",
     "        return \"Nothing the install places in the repository is left to commit.\"\n", {IR_TWICE, IR_COMMITTED}, TIR),
    ("IN183 a dangling .git link is no .git (L04)", IN_REPOSITORY,
     "if os.path.lexists(each / \".git\")), None)", "if os.path.exists(each / \".git\")), None)",
     _ids(IR_GIT, "L04-a-git-link-to-nowhere"), TIR),
    # (L08's row, tried first, stayed green: the store check answers nothing of an in-repo root there — no row)
    ("IN184 the command a sentence offers drops the harnesses named (N12, N7)", IN_COMMAND,
     "    harness = f\" --harness {shlex.quote(options.harness)}\" if options.harness is not None else \"\"\n",
     "    harness = \"\"\n", _ids(IN_CHECK_STATE, "nothing-installed", "a-skill-edited", "the-block-by-its-whole-text"), TIC),
    ("IN185 a detached HEAD takes main for the branch checked out (L09)", IN_REPOSITORY,
     "        current = git.current_branch()\n", "        current = git.current_branch() or \"main\"\n",
     _ids(IR_REFUSAL, "L09-a-detached-head-has-no-branch-of-its-own"), TIR),
    ("IN186 the other-branch refusal names one branch of several (L10)", IN_TRACKING,
     "        shown = \", \".join(held[:SHOWN]) + (\", …\" if len(held) > SHOWN else \"\")\n",
     "        shown = \", \".join(held[:1])\n", _ids(IR_REFUSAL, "L10-every-branch-that-holds-one-is-named"), TIR),
    ("IN187 a tracked repository beside a home block is refused its default too (N7)", IN_PROFILE,
     "            and not holds_a_register)\n", "            )\n", {IR_HOLDS_CONTROL, IR_ONE_FILE}, TIR),
    # ---- check 4.1-5's mend (4.1-6): D-1, and the drifts D01, D02 given a test -------------------------------------
    ("IN188 a printed install command leaves the top out (D-1)", IN_COMMAND, IN_NAMING_THE_TOP,
     "    if True:\n        return options.command\n",
     _ids(IN_NO_CHOICE, "several-and-no-terminal")
     | _ids(IN_CHECK_STATE, "nothing-installed", "a-skill-edited", "the-block-by-its-whole-text")
     | _ids(IN_OFFERED, "keeps-the-profile", "D-1-names-the-top-it-found", "D-1-quotes-the-top"), TIC),
    ("IN189 the same, each command run as printed from another folder (D-1)", IN_COMMAND, IN_NAMING_THE_TOP,
     "    if True:\n        return options.command\n",
     {IR_MEND_CMD} | _ids(IR_WAYS_ON, "point-the-clone-at-a-store-then-install", "install-in-repo-by-name"), TIR),
    # the given one is not literally replaced: the top goes before it, and the command no longer reads as given
    ("IN190 a --repo-root given gets the top beside it (D-1)", IN_COMMAND,
     "    if options.repo_root is not None or project is None:\n", "    if project is None:\n",
     _ids(IN_OFFERED, "keeps-the-repo-root", "D-1-keeps-a-repo-root-as-given"), TIC),
    ("IN191 a holder outside the ground, through the new CLAUDE.md's import, is written (D01, N1)", IN_READS_PY,
     "holders = _held_in_ground(_read_through_the_import(harness, shared, folders, read, identity), profile, folders)",
     "holders = [fact for fact in _read_through_the_import(harness, shared, folders, read, identity) "
     "if fact.version is not None]", {IN_OUTSIDE_THROUGH}, TIRD),
    ("IN192 what AGENTS.md imports is not read in a clone on a store (D02, N2)", IN_READS_PY,
     "own + files_read((shared,), harness.import_hops, folders.home, read)",
     "own + files_read((shared,), 0, folders.home, read)", IN_ON_ITS_OWN_IMPORTS, TIRD),
    # ---- step 4.2, contract 1 (agent 4.2-2): `st-handoff --draft` and the stage's mends; sets predicted before the run
    ("DR1 the stage leaves nothing out", SCHEMA2,
     "    payload = without_left_out(payload, register)\n", "",
     DR_EMPTY_TASK_BLOCK | {DR_KIND_AMEND}, TDR),   # 4.2-10: + the amend's draft (4.2-9). Predicted with DR_TASKS; the promote drops left-out blocks on its own, so a task-carrying draft still writes no region
    ("DR2 an empty append block is not left out", SCHEMA2,
     "        return not content.strip()\n", "        return False\n", DR_EMPTY_TASK_BLOCK | {DR_KIND_AMEND}, TDR),  # 4.2-10
    # 4.2-5: every DR row's set re-derived over the mends' new tests (written before its run); a re-anchor says so
    ("DR3 the draft skips each region's round trip", DRAFT_PY,
     "    if region.role in schema2.left_out(payload, register):\n", "    if True:\n",
     _ids(DR_SHAPES, *DR_SHAPES_REFUSED) | {f"{DR_REFUSED}[a-role-line-in-a-region]", DR_ROUND_TRIP_LINE}, TDR),
    ("DR4 two roles on overlapping spans are not warned of", DRAFT_PY,   # 4.2-5: a warning now (mend 5), re-anchored
     "            if first.file == second.file and _overlap(first, second)]\n", "            if False]\n",
     _ids(DR_OVERLAPS, "equal", "nested", "partial"), TDR),
    ("DR5 a pending run does not stop a draft", DRAFT_PY,
     "    handles = pending_handles(roots)\n", "    handles = []\n", {f"{DR_REFUSED}[a-pending-run]"}, TDR),
    ("DR6 an edited draft is overwritten", DRAFT_PY,   # 4.2-5: re-anchored; a stampless file refuses apart (DR28)
     "    if stamp.body == fingerprint(text):\n", "    if True:\n",
     _ids(DR_REFUSED, "an-edited-draft", "a-draft-whose-checkoffs-alone-were-edited", "a-note-among-the-head-lines")
     | {DR_FLAGS}, TDR),
    ("DR7 the stamp hashes the body alone", DRAFT_PY,   # 4.2-5: re-anchored on `without_stamp`
     '    return _hash(without_stamp(text)[0].encode("utf-8"))\n',
     '    return _hash(_split_after_front(without_stamp(text)[0])[1].encode("utf-8"))\n',
     {f"{DR_REFUSED}[a-draft-whose-checkoffs-alone-were-edited]"}, TDR),
    ("DR8 the draft runs no in-memory check of the stage", DRAFT_PY,
     "        schema2.checked(found, amend=request.amend)\n", "        pass\n",
     {f"{DR_REFUSED}[an-amend-with-nothing-to-amend]"}, TDR),
    ("DR9 the draft warns of no uncommitted file", DRAFT_PY,   # 4.2-5: re-anchored
     "    if not dirty.paths:\n        return []\n", "    if True:\n        return []\n", DR_DIRTY | DR_NOT_WRITTEN, TDR),
    ("DR10 the stage asks no clean check", HANDOFF_CLI,
     "        schema2.refuse_uncommitted(repos.store, found)\n", "        pass\n", DR_DIRTY | DR_GIT_ADD, TDR),
    ("DR11 the stage's clean check names no path", SCHEMA2,   # 4.2-5: re-anchored on `Uncommitted.said`
     "        return f\"in {self.repository}: {', '.join(shown)}\"\n", "        return \"\"\n",  # 4.2-10
     DR_DIRTY | DR_GIT_ADD, TDR),
    ("DR12 no block marker is the author's", SCHEMA2,
     "    gained = Counter(block_markers(content)) - kept\n", "    gained = Counter()\n",
     _ids(DR_MARKER, "in-a-regions-new-text", "in-a-task-line") | {DR_RUN_FOLDER, DR_MARKER_LINE}, TDR),
    ("DR13 a nested block a region held counts as new", SCHEMA2,
     "    kept = Counter(block_markers(region.interior)) if region.mode == \"replace\" else Counter()\n",
     "    kept = Counter()\n", {f"{DR_MARKER}[a-nested-block-kept]"} | _ids(DR_OVERLAPS, "nested", "partial"), TDR),
    ("DR14 the fetch a base refusal prints drops the arc", PAYLOAD,   # 4.2-5: the malformed base's too (mend 16)
     "    return f\"st-resume --region {role}\" + (f\" --arc {arc}\" if arc_role else \"\")\n",
     "    return f\"st-resume --region {role}\"\n", {DR_ARC_BASE, DR_MALFORMED}, TDR),
    ("DR15 a refused stage keeps no reason in its folder", HANDOFF_CLI,
     "    write_refusal(run_dir, status, reason)\n", "", {DR_RUN_FOLDER}, TDR),
    ("DR16 a failed promote does not say where the text is", HANDOFF_CLI,   # 4.2-5: re-anchored
     "                                reason=(report.reason or \"\") + _where_the_text_is(failed, arc, where))))\n",
     "                                reason=report.reason or \"\")))\n", DR_PROMOTE | DR_AMEND_REMEDY | {DR_KEPT_INPUT},
     TDR),
    ("DR17 a payload that is not a file is read all the same", HANDOFF_CLI,   # 4.2-5: re-anchored
     "    if not path.is_file():\n        raise schema2.Refused(\"error\", _not_a_file(",
     "    if False:\n        raise schema2.Refused(\"error\", _not_a_file(", {DR_NOT_A_FILE, DR_WAITING}, TDR),
    ("DR18 the stage says nothing of commits since the draft", DRAFT_PY,
     "    if stamp is None or stamp.head == \"none\" or stamp.kind == AMEND or is_an_amend(text):\n",   # 4.2-10
     "    if True:\n", {DR_SINCE}, TDR),
    ("DR19 the stage says nothing of a register changed since the draft", DRAFT_PY,   # 4.2-5: re-anchored
     "    if stamp is None or stamp.register == register_hash(registry) or not roles_the_register_refuses(text, "
     "register):\n", "    if True:\n", DR_REGISTER_ROLES, TDR),
    ("DR20 the stage does not say it is the draft as written", DRAFT_PY,
     "    if stamp is None or stamp.body != fingerprint(text):\n", "    if True:\n", DR_UNEDITED | DR_AMEND_REMEDY, TDR),
    ("DR21 an amend's draft carries the regions too", DRAFT_PY,
     "    regions, missing = ([], []) if request.amend else copied_regions(target)\n",
     "    regions, missing = copied_regions(target)\n",
     DR_AMEND | {f"{DR_REFUSED}[an-amend-with-nothing-to-amend]", DR_KIND_AMEND} | DR_AMEND_REMEDY, TDR),
    ("DR22 an id two open lines name is listed as open", TASKS_PY,
     "        holder_of(task_id, book, text_of, [])\n", "", DR_TASKS | DR_OWN_IDS, TDR),
    ("DR23 the draft ends with no task block", DRAFT_PY,   # 4.2-5: re-anchored on `task_role`
     "    return next((name for name, spec in target.register.items()\n"
     "                 if spec.get(\"scope\") == scope and is_task_append(target.register, name)), None)\n",
     "    return None\n",
     DR_TASKS | DR_AMEND | {f"{DR_MARKER}[in-a-task-line]"}   # 4.2-10: − nothing-to-amend (mend 5: the same refusal)
     | DR_AMEND_REMEDY | {DR_BLOCK_THERE, DR_KIND_AMEND} | DR_BLOCK_MISSING, TDR),
    ("DR24 --draft on a schema-1 register is not refused", HANDOFF_CLI,
     "    elif args.draft:\n", "    elif False:\n", {f"{DR_REFUSED}[schema-1]"}, TDR),
    ("DR25 the draft and the runs leave <root>/local/", ROOTS,
     "        return self.tracking / \"local\"\n", "        return self.tracking / \"drafts\"\n",
     {DR_RUN_FOLDER, DR_NO_STAMP} | _ids(DR_REFUSED, "a-folder-at-the-drafts-path", "a-file-not-utf8-at-the-drafts-path",
                                         "local-a-file"), TDR),
    # the advisor's round (4.2-2): the stage's replace rule and the promote's drop each alone, the stampless file,
    # a seeded subject quoting a marker, the amend's sentences — sets predicted before their run
    ("DR26 the stage keeps every replace block", SCHEMA2,
     "    payload = without_left_out(payload, register)\n",
     "    payload = replace(payload, blocks={role: text for role, text in payload.blocks.items()\n"
     "                                       if text.strip() or register[role].get(\"write_mode\") != \"append\"})\n",
     DR_LEFT | _ids(DR_OVERLAPS, "equal", "nested", "partial"), TDR),
    ("DR27 the promote leaves nothing out", HANDOFF_CLI,
     "    payload = schema2.without_left_out(parse(fileio.read_text(run_dir / \"input.md\"), schema=2), register)\n",
     "    payload = parse(fileio.read_text(run_dir / \"input.md\"), schema=2)\n",
     DR_UNEDITED | DR_ONE_REGION | DR_TASKS | DR_AMEND | DR_NOT_WRITTEN | {DR_HEAD, DR_SUBJECT} | DR_LEFT | DR_PROMOTE
     | DR_SHAPES_KEPT | DR_AMEND_REMEDY | _ids(DR_OVERLAPS, "equal", "nested", "partial") | {DR_WAITING}
     | {DR_KIND_AMEND, DR_COUNTED}, TDR),   # 4.2-10: the two of 4.2-9
    ("DR28 a file with no stamp is overwritten", DRAFT_PY,   # 4.2-5: re-anchored on its own branch
     "    if stamp is None:\n        raise schema2.Refused(\"error\", _not_a_draft(",
     "    if stamp is None:\n        return True\n        raise schema2.Refused(\"error\", _not_a_draft(", {DR_NO_STAMP}, TDR),
    ("DR29 a seeded subject that quotes a marker is kept", DRAFT_PY,   # 4.2-5: re-anchored on `seeded_subjects`
     "    return [subject for subject in (seed.subjects if seed else ()) if not block_markers(subject)]\n",
     "    return list(seed.subjects if seed else ())\n",
     {DR_SUBJECT} | _ids(DR_SEED_LINE, "harvests-fallback", "an-arcs-boundary"), TDR),
    ("DR30 a failed amend's remedy stages it as a handoff", HANDOFF_CLI,   # 4.2-5: re-anchored
     "+ draft.command_flags(arc, _staged_as_amend(run_dir), where)", "+ draft.command_flags(arc, False, where)",
     DR_AMEND_REMEDY, TDR),
    ("DR31 an amend's draft as written is told the entry's slots", DRAFT_PY,   # 4.2-5: re-anchored on the kind
     "    if stamp.kind == AMEND:\n        return (\" — this is the draft as `st-handoff --draft --amend` wrote it",
     "    if False:\n        return (\" — this is the draft as `st-handoff --draft --amend` wrote it",
     DR_AMEND_REMEDY, TDR),
    # ---- step 4.2, the review's mends (agent 4.2-5): one row per decision; sets predicted before the first run ----
    ("DR32 an id an open line only mentions is offered (A1)", TASKS_PY,
     "    own = {ids[0] for task in book for line in task_lines(text_of(task.file), marks=\" \")\n"
     "           for ids in [task_ids_on(line.group(), TASK_ID_SHAPE)] if ids}\n",
     "    own = {task_id for task in book for line in task_lines(text_of(task.file), marks=\" \")\n"
     "           for task_id in task_ids_on(line.group(), TASK_ID_SHAPE)}\n", DR_OWN_IDS, TDR),
    ("DR33 a draft staged as the other kind is not refused (A5, K14)", DRAFT_PY,
     "    if stamp is None or (stamp.kind == AMEND) == amend or is_an_amend(text) == amend:\n",   # 4.2-10
     "    if True:\n", {DR_KIND_FULL, DR_KIND_AMEND}, TDR),
    ("DR34 the stamp records every draft as a handoff's (A5)", DRAFT_PY,
     "{AMEND if request.amend else FULL} draft, ", "{FULL} draft, ", {DR_KIND_AMEND} | DR_AMEND_REMEDY, TDR),
    # ^ re-derived by 4.2-10 after its run: − DR_AMEND — the payload's shape agrees with --amend, so it stages (a4)
    ("DR35 an arc's draft ends with the shared task block (VD1, K15)", DRAFT_PY,
     "    scope = \"arc\" if target.arc else \"shared\"\n", "    scope = \"shared\"\n",
     {DR_BLOCK_THERE, f"{DR_TASK_BLOCK}[an-arcs-block-missing]"}, TDR),
    ("DR36 a task block its file lacks refuses the draft (A3)", DRAFT_PY,
     "    except _NotThere as exc:\n        return None, [f\"the task block of role",
     "    except _NotThere as exc:\n        raise schema2.Refused(\"payload_error\", str(exc), 1) from exc\n"
     "        return None, [f\"the task block of role", DR_BLOCK_MISSING, TDR),
    ("DR37 a next id is offered with no task block to take it (K15)", DRAFT_PY,
     "{ids.key: ids.next_id} if made.draft.task_role else {}", "{ids.key: ids.next_id}", DR_BLOCK_MISSING, TDR),
    ("DR38 a handoff's own commit counts as one the seed lacks (A4)", DRAFT_PY,   # re-anchored by 4.2-10, 4.2-12
     # re-derived after its first run: the subject filter (DR86) also keeps A4's handoff out — the drift takes both
     "        seed = harvest.seed_for(roots, register, arc, after=head)\n    except (harvest.SeedFailed, "
     "harvest.GitError, subprocess.CalledProcessError) as exc:\n        raise schema2.StoreError(on_one_line(getattr("
     "exc, \"stderr\", None) or str(exc))) from exc\n    if seed.by_files:\n        return list(seed.subjects)\n"
     "    return [subject for subject in seed.subjects if not subject.startswith(harvest.HANDOFF_PREFIX)]\n",
     "        subjects = harvest.list_since(roots.project, head, lambda name: False)\n    except (harvest.SeedFailed, "
     "harvest.GitError, subprocess.CalledProcessError) as exc:\n        raise schema2.StoreError(on_one_line(getattr("
     "exc, \"stderr\", None) or str(exc))) from exc\n    return list(subjects)\n", {DR_COUNTED}, TDR),
    ("DR39 two roles overlap only on the very same span (M15)", DRAFT_PY,
     "    return (first.start, first.end) == (second.start, second.end) or (\n"
     "        first.start < second.end and second.start < first.end)\n",
     "    return (first.start, first.end) == (second.start, second.end)\n",
     _ids(DR_OVERLAPS, "nested", "partial"), TDR),
    ("DR40 a tracking file that is not UTF-8 is a traceback (A8)", DRAFT_PY,
     "    except UnicodeDecodeError as exc:\n        raise schema2.Refused(\"tracking_error\", (",
     "    except ZeroDivisionError as exc:\n        raise schema2.Refused(\"tracking_error\", (", DR_NOT_UTF8, TDR),
    ("DR41 a folder at the draft's path is read as a draft (C5)", DRAFT_PY,
     "    if path.is_dir():\n        raise schema2.Refused(\"error\", _not_a_draft(path, \"it is a folder\"), 1)\n", "",
     {f"{DR_REFUSED}[a-folder-at-the-drafts-path]"}, TDR),
    ("DR42 a draft-path file that is not UTF-8 is a traceback (C5)", DRAFT_PY,
     "    except UnicodeDecodeError as exc:\n        raise schema2.Refused(\"error\", _not_a_draft(",
     "    except ZeroDivisionError as exc:\n        raise schema2.Refused(\"error\", _not_a_draft(",
     {f"{DR_REFUSED}[a-file-not-utf8-at-the-drafts-path]"}, TDR),
    ("DR43 a `local` that is a file is not asked about first (C5)", DRAFT_PY,
     "    _refuse_a_local_that_is_no_folder(request.roots.local)\n", "", {f"{DR_REFUSED}[local-a-file]"}, TDR),
    ("DR44 every refusal of a stamped payload says the register changed (C2)", DRAFT_PY,
     " or not roles_the_register_refuses(text, register):\n", ":\n",
     {"test_a_draft_refused_after_its_register_changed_says_to_draft_again[a-comment-and-no-title]"}, TDR),
    ("DR45 T-217's sentence names no waiting run (C3)", HANDOFF_CLI,
     "_not_a_file(path, pending_handles(roots), args, roots, where)", "_not_a_file(path, [], args, roots, where)",
     {DR_WAITING}, TDR),   # re-anchored by 4.2-10
    ("DR46 T-217's draft drops the arc (C3)", DRAFT_PY,   # re-anchored by 4.2-10: the sentence is draft.py's now
     "    return f\"`st-handoff --draft{command_flags(arc, amend, where)}` writes a new draft.\"\n",
     "    return f\"`st-handoff --draft{command_flags(None, amend, where)}` writes a new draft.\"\n", {DR_WAITING}, TDR),
    ("DR47 the uncommitted paths are named by their file names alone (C4)", SCHEMA2,
     "tuple(porcelain_names(lines)))", "tuple(name.rstrip(\"/\").rsplit(\"/\", 1)[-1] for name in porcelain_names(lines)))",
     _ids("test_an_uncommitted_tracking_file_warns_the_draft_and_refuses_the_stage_by_name", "in-repo", "arc")
     | DR_GIT_ADD, TDR),
    ("DR48 the seed's line counts harvest's subjects, not the bullets (C7)", DRAFT_PY,
     "{len(seeded_subjects(seed))} commit(s)", "{len(seed.subjects)} commit(s)",
     _ids(DR_SEED_LINE, "harvests-fallback", "an-arcs-boundary"), TDR),
    ("DR49 the seed's line names plain st-harvest on an arc (C7)", DRAFT_PY,
     "    command = f\"`st-harvest{f' --arc {arc}' if arc else ''}`\"\n", "    command = \"`st-harvest`\"\n",
     {f"{DR_SEED_LINE}[an-arcs-boundary]"}, TDR),
    ("DR50 a run's own input.md is removed by its restage (C8)", HANDOFF_CLI,
     "    if not _in_the_runs_folder(payload_path, roots):", "    if True:", {DR_KEPT_INPUT}, TDR),
    ("DR51 a marker refusal numbers the block's lines (C9)", SCHEMA2,
     "    lines = [(line_in_payload(raw, role, at), text) for at,", "    lines = [(at, text) for at,",   # 4.2-10
     {DR_MARKER_LINE}, TDR),
    ("DR52 a round-trip refusal numbers the region's lines (C9)", DRAFT_PY,
     "f\"line {region.line + number - 1} of {region.file}, {line!r}, would come back",   # re-anchored by 4.2-10
     "f\"line {number} of {region.file}, {line!r}, would come back",
     _ids(DR_SHAPES, *DR_SHAPES_REFUSED) | {DR_ROUND_TRIP_LINE}, TDR),
    ("DR53 the malformed-base fetch drops the arc (V-C1)", PAYLOAD,
     "line `{_fetch_command(register, role, arc)}` prints", "line `st-resume --region {role}` prints", {DR_MALFORMED},
     TDR),
    ("DR54 a printed command drops --repo-root and --registry (K2)", DRAFT_PY,
     " + (\" --amend\" if amend else \"\") + where.flags()\n", " + (\" --amend\" if amend else \"\")\n", {DR_FLAGS}, TDR),
    # ---- step 4.2, contract 2 (agent 4.2-3): `st-resume --out` — sets predicted before their first run ----
    ("RO1 --out answers and writes no file", RESUME_CLI,
     "        fileio.write_text(path, summary.text)\n", "", RO_STORY | RO_COPIES | RO_HANDOFF, TRO),
    ("RO2 the file is written with CRLF line ends", RESUME_CLI,
     "fileio.write_text(path, summary.text)", "fileio.write_text(path, summary.text.replace(\"\\n\", \"\\r\\n\"))",
     RO_STORY, TRO),
    ("RO3 the size in bytes is the count of characters", RESUME_CLI,
     "{len(text.encode(fileio.ENCODING))} bytes", "{len(text)} bytes", RO_STORY, TRO),
    ("RO4 the line count is one more than the LF", RESUME_CLI,
     "{text.count(chr(10))} lines", "{len(text.split(chr(10)))} lines", RO_STORY, TRO),
    ("RO5 the ! lines are not repeated", RESUME_CLI,
     "[str(path), size, *rows, *marked]", "[str(path), size, *rows]", RO_COPIES | {RO_BANG}, TRO),   # 4.2-5: + RO_BANG
    ("RO6 the sections are numbered from 0", RESUME_CLI,
     "    rows, first = [], 1\n", "    rows, first = [], 0\n", RO_STORY | {RO_ROWS}, TRO),
    ("RO7 an empty section is listed", RESUME_CLI, "        if count:\n", "        if True:\n", RO_STORY | {RO_ROWS}, TRO),
    ("RO8 a titled section is named by its kind", RESUME_CLI,
     "    if step.title and lines[:1] == [step.title]:\n", "    if False:\n", {RO_ROWS}, TRO),
    ("RO9 a step's title names its section though the step did not print it", RESUME_CLI,
     "    if step.title and lines[:1] == [step.title]:\n", "    if step.title:\n",
     {RO_ROWS, "test_out_writes_what_the_summary_prints_and_says_where_each_part_is[schema-1]"}, TRO),
    ("RO10 --out beside --region is not refused", RESUME_CLI,
     "    if args.out and args.region is not None:\n", "    if False:\n", {RO_REGION}, TRO),
    ("RO11 an arc's summary is written to resume.md", RESUME_CLI,
     "(\"resume.md\" if summary.arc is None else f\"resume-{summary.arc}.md\")", "\"resume.md\"",
     RO_STORY_ON_AN_ARC | RO_COPIES | RO_HANDOFF_ON_AN_ARC, TRO),
    ("RO12 the file is written in the tracking root itself, not in local/", RESUME_CLI,
     "    return summary.roots.local / (", "    return summary.roots.tracking / (",
     RO_STORY | RO_COPIES | RO_HANDOFF | {RO_NO_ROOT}, TRO),
    ("RO13 --out makes a tracking root that is not there", RESUME_CLI,
     "        path.parent.mkdir(exist_ok=True)\n", "        path.parent.mkdir(parents=True, exist_ok=True)\n",
     {RO_NO_ROOT}, TRO),
    ("RO14 a file that cannot be written is a traceback", RESUME_CLI,
     "    except OSError as error:\n        raise OutRefusal(", "    except ValueError as error:\n        raise OutRefusal(",
     {RO_NO_ROOT}, TRO),
    ("RO15 --out prints the summary instead of writing it", RESUME_CLI,
     "    return _written_out(summary) if args.out else summary.text\n", "    return summary.text\n",
     RO_STORY | RO_COPIES | RO_HANDOFF | {RO_NO_ROOT, RO_ROWS, RO_BANG}, TRO),   # 4.2-10: + RO_BANG (4.2-9)
    # ---- step 4.2, contract 2 (agent 4.2-3): a project that is not tracked — sets predicted before their first run ----
    # re-anchored by 4.2-3m (ruling 2: the disk first, `check_tracked(project, setting)`); NT1 gains st-rotate (ruling 4)
    ("NT1 a project that is not tracked is never said to be", ROOTS,
     "    if _an_in_repo_register_may_be_there(Path(project)) or setting() is not None:\n        return\n",
     "    if True:\n        return\n",
     _nt(*NT_COMMANDS) | NT_REMEDIES | {NT_RESUME_YAML}, TNT),
    ("NT2 a setting does not make a project tracked", ROOTS,
     " or setting() is not None:\n", " or False:\n",
     # not `st-arc list`: its load's refusal under a store that cannot be used is the store's (`StoreUnusable`), and
     # st-arc asks whether the project is tracked after a REGISTER's refusal alone (re-derived after its first run).
     # 4.2-3m, re-derived: + a relative setting (never asked, it cannot raise) and the init remedy (an external store is
     # tracked by its setting alone — the disk-first check does not count the store's register)
     _ids(NT_CONTROL, "unusable-store-summary", "unusable-store-abort", "unusable-store-harvest",
          "relative-setting-harvest") | _ids("test_each_remedy_the_sentence_prints_starts_tracking_when_run_as_printed",
                                             "init"), TNT),
    ("NT3 a register that cannot be told there counts as none", ROOTS,
     "        return _is_a_file(registry)\n    except OSError:\n        return True\n",
     "        return _is_a_file(registry)\n    except OSError:\n        return False\n",
     _ids(NT_CONTROL, "unreadable-register-summary"), TNT),
    ("NT4 the summary does not ask", RESUME_CLI,
     "    roots = _tracked_roots(args)\n    return roots, Path(args.config or roots.resume_config)\n",
     "    roots = resolve_roots(_project(args))\n    return roots, Path(args.config or roots.resume_config)\n",
     _nt("summary", "arc-summary", "out") | NT_REMEDIES | {NT_RESUME_YAML}, TNT),
    ("NT5 --region does not ask", RESUME_CLI,
     "say so).\"\"\"\n    roots = _tracked_roots(args)\n", "say so).\"\"\"\n    roots = resolve_roots(_project(args))\n",
     _nt("region"), TNT),
    ("NT6 st-resume asks though --registry names the register", RESUME_CLI,
     "    roots = resolve_roots(_project(args))\n    if not args.registry:\n        check_tracked(roots.project, lambda: roots.source)\n",
     "    roots = resolve_roots(_project(args))\n    check_tracked(roots.project, lambda: roots.source)\n",
     _ids(NT_CONTROL, "named-register-region"), TNT),
    ("NT7 st-handoff does not ask", HANDOFF_CLI,
     "        roots = _tracked_roots(args, repo_root)\n", "        roots = resolve_roots(repo_root)\n",
     _nt("draft", "stage", "promote", "abort"), TNT),
    ("NT8 st-handoff asks though --registry names the register", HANDOFF_CLI,
     "    roots = resolve_roots(repo_root)\n    if not args.registry:\n        check_tracked(roots.project, lambda: roots.source)\n",
     "    roots = resolve_roots(repo_root)\n    check_tracked(roots.project, lambda: roots.source)\n",
     _ids(NT_CONTROL, "named-register-abort"), TNT),
    ("NT9 st-arc does not answer it", ARC_CLI,
     "        check_tracked(project, lambda: resolve_roots(project).source)\n", "",
     _nt("list", "start", "adopt", "bind", "close"), TNT),
    ("NT10 st-harvest does not ask", HARVEST_PY,
     "else _not_tracked(repo_root, err)", "else None", _nt("harvest"), TNT),
    ("NT11 st-harvest --arc does not ask", HARVEST_PY,
     "    roots = resolve_roots(project)\n    check_tracked(project, lambda: roots.source)\n",
     "    roots = resolve_roots(project)\n",
     _nt("arc-harvest"), TNT),
    ("RO16 a line holding a line break counts as one line of the file", RESUME_CLI,
     "        count = sum(1 + line.count(\"\\n\") for line in section.lines)\n", "        count = len(section.lines)\n",
     {RO_ROWS, "test_out_writes_what_the_summary_prints_and_says_where_each_part_is[schema-1]"}, TRO),
    ("RO17 --out repeats every line that starts with ! (C11)", RESUME_CLI,   # 4.2-5, mend 13; predicted before its run
     "    marked = [line for section in summary.sections for line in section.lines if isinstance(line, EngineWarning)]\n",
     "    marked = [line for line in text.split(\"\\n\") if line.startswith(\"!\")]\n", {RO_BANG}, TRO),  # 4.2-10
    # the reversed tests of other files, each with the row that reddens it (they left B12, XU19, XU22)
    ("NT13 --region does not ask (a missing register says File not found)", RESUME_CLI,
     "say so).\"\"\"\n    roots = _tracked_roots(args)\n", "say so).\"\"\"\n    roots = resolve_roots(_project(args))\n",
     {"test_a_missing_register_is_refused"}, "test_region_fetch.py"),
    ("NT14 the summary does not ask (a `.claude` that is a symlink loop says File not found)", RESUME_CLI,
     "    roots = _tracked_roots(args)\n    return roots, Path(args.config or roots.resume_config)\n",
     "    roots = resolve_roots(_project(args))\n    return roots, Path(args.config or roots.resume_config)\n",
     _ids(XU_LOOP_IN_REPO, "summary"), TXU),
    ("NT15 --region does not ask (a `.claude` that is a symlink loop says File not found)", RESUME_CLI,
     "say so).\"\"\"\n    roots = _tracked_roots(args)\n", "say so).\"\"\"\n    roots = resolve_roots(_project(args))\n",
     _ids(XU_LOOP_IN_REPO, "region"), TXU),
    # re-derived by 4.2-3m: with the disk asked first, a `.tracking/` that cannot be opened is tracked and the roots are
    # never resolved — the control that reaches the drift is now a relative setting (no register, roots that raise)
    ("NT12 st-harvest stops where the roots cannot be resolved", HARVEST_PY,
     "    except RootError:\n        return None\n    return None\n", "    except RootError:\n        raise\n    return None\n",
     _ids(NT_CONTROL, "relative-setting-harvest"), TNT),
    # ---- 4.2-3m, the main session's rulings of 2026-12-17 — sets predicted before their first run ----
    ("NT16 st-rotate does not ask (ruling 4)", ROTATE_PY,
     "    check_tracked(roots.project, lambda: roots.source)\n", "", _nt("rotate"), TNT),   # 4.2-5: re-anchored
    ("NT17 the setting is asked before the disk (ruling 2)", ROOTS,
     "    if _an_in_repo_register_may_be_there(Path(project)) or setting() is not None:\n",
     "    if setting() is not None or _an_in_repo_register_may_be_there(Path(project)):\n",
     {"test_in_repo_harvest_without_arc_starts_the_git_processes_it_started_before"}, THS),
    # ---- step 4.2, the last mends (agent 4.2-10): one row per decision; every set written before its first run ----
    # mend 1: what the stage says of the commits since a draft
    ("DR55 an amend's draft is told the commits since by its shape alone", DRAFT_PY,
     " or stamp.kind == AMEND or is_an_amend(text):\n", " or is_an_amend(text):\n",
     _ids(DM_NOT_SEEDED, "an-amends-draft-made-a-handoff"), TDM),
    ("DR56 a handoff's draft cut down to an amend is told the commits since", DRAFT_PY,
     " or stamp.kind == AMEND or is_an_amend(text):\n", " or stamp.kind == AMEND:\n",
     _ids(DM_NOT_SEEDED, "a-handoffs-draft-cut-down"), TDM),
    ("DR57 the stage does not ask whether the drafted HEAD is still an ancestor", DRAFT_PY,
     "    if not harvest.is_ancestor(roots.project, stamp.head):\n", "    if False:\n",
     DM_REWRITES | {DM_HARVEST_FLAGS}, TDM),
    ("DR58 the st-harvest a rewrite's sentence prints drops the arc", DRAFT_PY,
     "command_flags(arc, False, Where(where.repo_root))", "command_flags(None, False, Where(where.repo_root))",
     DM_REWRITES_ON_AN_ARC, TDM),
    ("DR59 the st-harvest a rewrite's sentence prints carries --registry too", DRAFT_PY,
     "command_flags(arc, False, Where(where.repo_root))", "command_flags(arc, False, where)", {DM_HARVEST_FLAGS}, TDM),
    ("DR60 the stage asks by files whatever rule made the seed (a2, c2, 8vc V1)", DRAFT_PY,   # re-anchored by 4.2-12
     # re-derived by 4.2-12: the drift's seed is not marked by files, so the subject filter drops 11a-1's commit too
     "        seed = harvest.seed_for(roots, register, arc, after=head)\n",
     "        seed = harvest.Seed(tuple(harvest.list_since(roots.project, head, harvest.written_by_a_handoff(roots, "
     "register))), head)\n",
     _ids(DM_SINCE, *(f"another-handoff-credited-it-{layout}" for layout in DM_LAYOUTS))
     | _ids(DM_HAND, "outside-an-arc", "on-an-arc-whose-record-is-orphaned") | DM_LOOKS_BY_FILES, TDM),
    ("DR61 git failing at the stage's question is a traceback", DRAFT_PY,
     "    except (harvest.SeedFailed, harvest.GitError, subprocess.CalledProcessError) as exc:\n",
     "    except ZeroDivisionError as exc:\n", DM_LOG, TDM),
    ("DR62 the stage leaves nothing the draft credited out (harvest)", HARVEST_PY,
     '    return [] if after is None else ["HEAD", f"^{after}"]\n', "    return []\n",
     _ids(DM_SINCE, *(f"{move}-{layout}" for move in ("nothing", "a-code-commit") for layout in DM_LAYOUTS))
     | _ids(DM_HAND, "outside-an-arc", "on-an-arc", "on-an-arc-whose-record-is-orphaned")
     | DM_LOOKS_BY_FILES, TDM),   # re-derived by 4.2-12: by files, the draft's own commit is named beside 11a-1's
    ("DR63 a fallback listing leaves out what the draft credited with no HEAD to list from (harvest)", HARVEST_PY,
     '    return [] if after is None else ["HEAD", f"^{after}"]\n', '    return [] if after is None else [f"^{after}"]\n',
     _ids(DM_SINCE, "a-code-commit-in-repo"), TDM),   # re-derived after its first run: external is on an arc
    ("DR64 an arc's record lists what the draft credited (harvest)", HARVEST_PY,
     'f"{sha}..HEAD", *_not_held_by(after))', 'f"{sha}..HEAD")',
     _ids(DM_SINCE, "nothing-arc", "a-code-commit-arc", "nothing-external", "a-code-commit-external")
     | _ids(DM_HAND, "on-an-arc") | DM_LOOKS_BY_FILES, TDM),   # re-derived by 4.2-12 (DR62's reason)
    ("DR65 the legacy boundary lists what the draft credited (harvest)", HARVEST_PY,
     "    boundary = replace(find_boundary(repo_root), after=after)\n", "    boundary = find_boundary(repo_root)\n",
     _ids(DM_SINCE, "nothing-in-repo", "a-code-commit-in-repo")
     | _ids(DM_HAND, "outside-an-arc", "on-an-arc-whose-record-is-orphaned"), TDM),
    ("DR66 seed_for's fallback forgets the draft's HEAD (harvest)", HARVEST_PY,
     "    return legacy_seed(roots.project, notes, after)\n", "    return legacy_seed(roots.project, notes)\n",
     _ids(DM_SINCE, "nothing-in-repo", "a-code-commit-in-repo")   # re-derived after its first run: no-arc too
     | _ids(DM_HAND, "outside-an-arc", "on-an-arc-whose-record-is-orphaned"), TDM),
    ("DR67 seed_for's record forgets the draft's HEAD (harvest)", HARVEST_PY,
     "        seed, note = recorded_seed(roots, register, arc, after)\n",
     "        seed, note = recorded_seed(roots, register, arc)\n",
     _ids(DM_SINCE, "nothing-arc", "a-code-commit-arc", "nothing-external", "a-code-commit-external")
     | _ids(DM_HAND, "on-an-arc") | DM_LOOKS_BY_FILES, TDM),   # re-derived by 4.2-12 (DR62's reason)
    # mend 4: a payload that is not there
    ("DR68 a draft is offered beside a waiting run", HANDOFF_CLI,
     '            f"abandons it.")\n', '            f"abandons it; else `st-handoff --draft` writes a new draft.")\n',
     DM_WAITING, TDM),
    ("DR69 a waiting run is offered no abort", HANDOFF_CLI,
     '                        for flag in ("--id", "--abort"))\n', '                        for flag in ("--id", "--id"))\n',
     DM_WAITING, TDM),
    ("DR70 what lies at the draft's path is not looked at", DRAFT_PY,
     "        _refuse_an_edited_draft(draft_path(roots, arc), arc, where)\n", "",
     DM_EDITED | _ids(DM_NEW_DRAFT, "a-file-no-draft-wrote"), TDM),
    ("DR71 a file where the drafts' folder goes is not looked at", DRAFT_PY,
     "        _refuse_a_local_that_is_no_folder(roots.local)\n        _refuse_an_edited",
     "        _refuse_an_edited", _ids(DM_NEW_DRAFT, "a-file-where-the-folder-goes"), TDM),
    # mend 5: an amend's draft with no task block
    ("DR72 an amend's draft with no block is checked with nothing to tick", DRAFT_PY,
     '    checkoffs = f"[{ids.open_ids[0]}]" if amend and not draft.task_role else "[]"\n', '    checkoffs = "[]"\n',
     DM_NO_BLOCK | {DM_SHARED_OPEN} | DM_NEITHER, TDM),
    ("DR73 an amend with neither a block nor an id to tick is not refused first", DRAFT_PY,
     "    if not request.amend or made.draft.task_role or made.ids.open_ids:\n        return\n",
     "    if True:\n        return\n", DM_NEITHER, TDM),
    ("DR74 an amend's draft as written is offered a task block it does not hold", DRAFT_PY,
     "if sections(text) else ''", "if True else ''", DM_NO_BLOCK | {DM_SHARED_OPEN}, TDM),
    # mend 6: git cannot answer `status`
    ("DR75 git failing at the clean question is a traceback, or a bug report", SCHEMA2,
     "    except subprocess.CalledProcessError as exc:\n        raise StoreError(f\"git status",
     "    except ZeroDivisionError as exc:\n        raise StoreError(f\"git status", DM_INDEX, TDM),
    # mend 7: the sentences that were untrue
    ("DR76 a draft cut down to an amend is refused as the other kind (a4)", DRAFT_PY,
     " or is_an_amend(text) == amend:\n", ":\n",
     DM_CUT | _ids(DM_NOT_SEEDED, "a-handoffs-draft-cut-down", "an-amends-draft-made-a-handoff"), TDM),
    ("DR77 an edited draft's stage goes by its stamp, not its shape (a4)", DRAFT_PY,
     "command_flags(arc, is_an_amend(text), where)", "command_flags(arc, stamp.kind == AMEND, where)", DM_CUT, TDM),
    ("DR78 a refusal for a changed register says to fill the draft too (a6)", HANDOFF_CLI,
     "            or draft.as_written(text, args.arc))\n", "            + draft.as_written(text, args.arc))\n",
     {DM_ALONE}, TDM),
    ("DR79 a line the parser reads as a header is numbered as the region's (b4, c1)", DRAFT_PY,
     "    return (f\"line {region.line + number - 1} of {region.file}, {line!r}, would be read",
     "    return (f\"line {number} of {region.file}, {line!r}, would be read", DM_HEADERS, TDM),
    ("DR80 the file to mend is named from the tracking root (b6)", DRAFT_PY,
     "            f\"in {base / region.file} and commit it", "            f\"in {region.file} and commit it",
     DM_REGION, TDM),
    ("DR81 a file that is not UTF-8 is named from the tracking root (b6)", DRAFT_PY,
     "            f\"{base / rel} is not UTF-8 text", "            f\"{rel} is not UTF-8 text", {DM_UTF8}, TDM),
    ("DR82 a marker's line is counted as the parser splits lines (b7)", SCHEMA2,
     "    return \"\".join(pieces[:at]).count(\"\\n\") + 1\n", "    return at + 1\n",
     _ids(DM_MARKER, "below-a-form-feed", "below-a-line-separator", "below-a-next-line"), TDM),
    ("DR83 a marker on several lines is reported by its first (b7)", SCHEMA2,
     "             if any(marker in text for marker in gained)]\n",
     "             if any(marker in text for marker in gained)][:1]\n",
     _ids(DM_MARKER, "beside-the-copy-a-nested-block-holds"), TDM),
    ("DR84 the JSON counts harvest's subjects, not the bullets (b8)", DRAFT_PY,
     "\"count\": len(seeded_subjects(seed)),", "\"count\": len(seed.subjects),", {DM_COUNT}, TDM),
    ("DR85 a name with a space is printed bare (a8)", SCHEMA2,
     "        shown = [f'\"{name}\"' if \" \" in name else name for name in self.names]\n",
     "        shown = list(self.names)\n", {DM_SPACE}, TDM),
    ("DR86 a handoff's own commit counts as one the seed lacks, merged beside a newer one (A4)", DRAFT_PY,
     "    return [subject for subject in seed.subjects if not subject.startswith(harvest.HANDOFF_PREFIX)]\n",
     "    return list(seed.subjects)\n", {DM_OWN}, TDM),   # re-anchored by 4.2-12
    # 4.2-12, mend 3 (11a-1): the subject filter belongs to the listing by subject
    ("DR87 a seed by files is filtered by subject too", DRAFT_PY,
     "    if seed.by_files:\n        return list(seed.subjects)\n", "", DM_LOOKS_BY_FILES, TDM),
    ("DR88 an arc's record does not say its seed is by files (harvest)", HARVEST_PY,
     "                by_files=True), \"\"\n", "                ), \"\"\n", DM_LOOKS_BY_FILES, TDM),
    # mend 2: `--out` repeats every `!` line the engine makes, marked where it is made
    ("RO18 the arc's header warns unmarked", ARCWHERE,
     "            lines.append(EngineWarning(\n", "            lines.append(str(\n", _ids(RW, "header", "header-external"),
     TRW),
    ("RO19 an unreadable record's line is unmarked", ARCVIEWS,
     "    return EngineWarning(f\"! {item.name}: its record", "    return str(f\"! {item.name}: its record",
     _ids(RW, "open-arcs-unreadable", "open-arcs-unreadable-external"), TRW),
    ("RO20 a disagreement's line is unmarked", ARCVIEWS,
     "    return [EngineWarning(\n        f\"! {row.shown.name}: refs disagree", "    return [str(\n        f\"! {row.shown.name}: refs disagree",
     _ids(RW, "open-arcs-disagree"), TRW),
    ("RO21 an unreadable entry's line is unmarked", ARCVIEWS,
     "            unreadable.append(EngineWarning(f\"! {shown}", "            unreadable.append(str(f\"! {shown}",
     _ids(RW, "recent-sessions", "recent-sessions-external"), TRW),
    ("RO22 a view's mark is lost in the step's presentation", STEPS,
     "EngineWarning(line) if at in marked else line", "line",
     _ids(RW, "recent-sessions", "recent-sessions-external", "open-arcs-unreadable", "open-arcs-unreadable-external",
          "open-arcs-disagree") | {RW_ONE_OFF}, TRW),
    ("RO23 a view's every line that starts with ! is marked", STEPS,
     "if at in marked else line", "if line.startswith(\"!\") else line", {RW_ONE_OFF}, TRW),
    ("RO24 the open-arc list hands a text, its marks lost", STEPS,
     "    return open_arc_lines(ctx.repo_root, ctx.files_root / ctx.register.layout.arcs, ctx.memo,\n"
     "                          refs_hold_arcs=ctx.refs_hold_arcs)\n",
     "    return \"\\n\".join(open_arc_lines(ctx.repo_root, ctx.files_root / ctx.register.layout.arcs, ctx.memo,\n"
     "                          refs_hold_arcs=ctx.refs_hold_arcs))\n",
     _ids(RW, "open-arcs-unreadable", "open-arcs-unreadable-external", "open-arcs-disagree"), TRW),
    ("RO25 recent sessions hand a text, its marks lost", STEPS,
     "    return recent_session_lines(ctx.repo_root, ctx.files_root, ctx.loaded_register, step.count or DEFAULT_RECENT,\n"
     "                                ctx.memo, refs_hold_arcs=ctx.refs_hold_arcs)\n",
     "    return \"\\n\".join(recent_session_lines(ctx.repo_root, ctx.files_root, ctx.loaded_register,\n"
     "                                step.count or DEFAULT_RECENT, ctx.memo, refs_hold_arcs=ctx.refs_hold_arcs))\n",
     _ids(RW, "recent-sessions", "recent-sessions-external"), TRW),
    ("RO26 the store's line is unmarked", RESUME_CLI,
     "[EngineWarning(WARNING_LEAD_IN + on_one_line(finding.reason))]", "[WARNING_LEAD_IN + on_one_line(finding.reason)]",
     _ids(RW, "store"), TRW),
    ("RO27 a copy's line is unmarked", RESUME_CLI,
     "    return [EngineWarning(on_one_line(line))\n", "    return [str(on_one_line(line))\n", _ids(RW, "copies"), TRW),
    ("RO28 the unread register's line is unmarked", RESUME_CLI,
     "    return [EngineWarning(f\"! {warning}\") for warning", "    return [f\"! {warning}\" for warning",
     _ids(RW, "two-registers"), TRW),
    ("RO29 --out repeats every line that starts with ! (C11), over every place", RESUME_CLI,
     "    marked = [line for section in summary.sections for line in section.lines if isinstance(line, EngineWarning)]\n",
     "    marked = [line for line in text.split(\"\\n\") if line.startswith(\"!\")]\n", RW_ALL, TRW),
    # mend 3: a project in no repository; an old branch
    ("NT18 a folder in no repository is told the other sentence", ROOTS,   # re-anchored, re-derived by 4.2-12
     "    if not _in_a_work_tree(project):\n", "    if False:\n", NM_OUTSIDE | NM_NO_WORK_TREE | {NM_WAY}, TNM),
    ("NT19 git's failing is taken for no repository", ROOTS,   # re-derived by 4.2-12: git takes a bare repository
     "    return any(os.path.lexists(folder / \".git\") for folder in (start, *start.parents))\n",
     "    return subprocess.run([\"git\", \"rev-parse\", \"--git-dir\"], cwd=start, capture_output=True,\n"
     "                          env=git_environment()).returncode == 0\n",
     _ids("test_where_a_repository_lies_the_register_is_what_is_missing", "a-broken-git")
     | _ids("test_where_no_work_tree_is_the_cause_is_said_whatever_names_the_folder", "a-bare-repository"), TNM),
    ("NT20 an old branch is not told where the newer one is (the user's ruling of 2026-12-21)", ROOTS,
     "— if this is an old branch of a project that is already \"\n            f\"tracked, merge the newer branch into it; "
     "to start",
     "— \"\n            f\"to start", NM_WHERE | NM_OLD, TNM),   # re-anchored by 4.2-12, by 4.2-14
    # 4.2-12, mend 2 (11b F3, F5)
    ("NT21 an old branch is told to switch, which git refuses in a linked work tree", ROOTS,   # re-anchored by 4.2-14
     "tracked, merge the newer branch into it; to start",
     "tracked, switch to a newer one; to start", NM_WHERE | NM_OLD, TNM),
    # 4.2-14, mend 2 (4.2-13 K3)
    ("NT23 an old branch is told of the checkout that holds the newer one, which one checkout lacks", ROOTS,
     "tracked, merge the newer branch into it; to start",
     "tracked, merge the newer branch into it, or work in the checkout that holds it; to start", NM_WHERE | NM_OLD, TNM),
    ("NT22 a folder in no work tree is told it lies in no repository, to be run inside one", ROOTS,
     "it is in no git work tree, and tracking needs one — run the command in a \"\n"
     "                f\"repository's work tree, or name one with `--repo-root`.\")",
     "it lies in no git repository, and tracking needs one — run the command \"\n"
     "                f\"inside a repository.\")", NM_OUTSIDE | NM_NO_WORK_TREE | {NM_WAY}, TNM),
    # mend 8: init asks every work tree of the clone (the user's ruling of 2026-12-21)
    ("XS46 another work tree's register is not asked about", STORE_INIT,   # re-derived by 4.2-12, by 4.2-14
     "    _refuse_another_work_tree_that_tracks_in_repo(clone, external, pointer)\n", "",
     XW_REFUSED | XW_REMOVED | XW_GIT_KEEPS | {XW_MAIN} | XW_CLEARED, TXW),
    ("XS47 another work tree is asked about though the pointer is set already", STORE_INIT,   # re-anchored by 4.2-12
     "    if pointer != POINTER_SET:\n        return\n", "",
     {XW_RERUN, XW_MOVED, XW_MAIN} | XW_CLEARED, TXW),   # re-derived by 4.2-14: the pointer set by hand is asked again
    ("XS48 another work tree is asked about its .tracking alone", STORE_INIT,   # re-anchored by 4.2-12
     "in_repo_roots(tree).registry) for tree", "Roots(tree, tree / \".tracking\").registry) for tree",
     _ids("test_a_register_in_another_work_tree_refuses_init_and_is_named", "main-.claude", "linked-.claude"), TXW),
    ("XS49 this work tree is asked again as another", STORE_INIT,
     " if not same_folder(tree, clone.top))", ")", {XW_SHUT}, TXW),
    ("XS50 another work tree refuses whether or not its register is there", STORE_INIT,   # re-anchored by 4.2-12
     "    tree, registry = next(((tree, found) for tree, found in others if found.is_file()), (None, None))\n",
     "    tree, registry = next(others, (None, None))\n",
     XW_GOES_ON | {XW_SHUT, XW_RERUN, XW_MOVED} | XW_CLEARED   # re-derived after its first run: the re-run's first init
     | _ids("test_removing_the_work_tree_the_refusal_names_lets_init_run_again", "a-creation-to-finish"), TXW),
    # 4.2-12, mend 1 (11b F1, F2, F6)
    ("XS51 another work tree is asked about again where the pointer is repointed", STORE_INIT,
     "    if pointer != POINTER_SET:\n", "    if pointer == POINTER_UNCHANGED:\n", {XW_MOVED}, TXW),
    ("XS52 the main work tree's removal is offered", STORE_INIT,
     "    if clone.main is not None and same_folder(tree, clone.main):\n", "    if False:\n", {XW_MAIN}, TXW),
    ("XS53 the removal is printed without the repository git is to run in", STORE_INIT,
     "`git -C \\\"{clone.top}\\\" worktree remove", "`git worktree remove",
     XW_REMOVED | XW_GIT_KEEPS | XW_CLEARED, TXW),   # re-derived by 4.2-14
    ("XS54 the clone's main work tree is taken for the one init runs in", STORE_INIT,
     ", listed[0] if listed else root)", ", root)", {XW_MAIN}, TXW),
    # 4.2-14, mend 1 (4.2-13 K1): the pointer set by hand, a way on from every work tree
    ("XS55 the pointer set by hand is not offered", STORE_INIT,
     "    return (f\"{removal} To put", "    return removal or (f\"{removal} To put", {XW_MAIN} | XW_CLEARED, TXW),
    ("XS56 the pointer is printed without the repository git is to run in", STORE_INIT,
     "`git -C \\\"{clone.top}\\\" config --local", "`git config --local", {XW_MAIN} | XW_CLEARED, TXW),
    ("XS57 the main work tree's refusal says the repository keeps its tracking in-repo", STORE_INIT,
     "which git does not remove.\"", "which git does not remove: the repository keeps its tracking in-repo.\"",
     {XW_MAIN}, TXW),
    ("XS58 the removal's caveat leaves out a locked work tree", STORE_INIT,
     "changes not \"\n                   f\"committed or is locked", "changes not \"\n                   f\"committed",
     XW_REMOVED | XW_GIT_KEEPS | XW_CLEARED, TXW),
    # ---- agent T-232-1A: the draft's ground of the 4.2 review's gaps (T-232, ground A) ----
    # a decision no test saw: a test of ours, then its row
    ("PA1 the bullets are not newest first (D2 b)", DRAFT_PY,
     "    subjects = seeded_subjects(seed)\n",
     "    subjects = seeded_subjects(seed)[::-1]\n",
     {PA_BULLETS}, PA_PINS),
    ("PA2 the draft credits the newest commit alone (D2 c)", DRAFT_PY,
     "    subjects = seeded_subjects(seed)\n",
     "    subjects = seeded_subjects(seed)[:1]\n",
     {PA_BULLETS}, PA_PINS),
    ("PA3 the JSON leaves out what harvest said (D2 e)", DRAFT_PY,
     "\"notes\": list(seed.notes)",
     "\"notes\": []",
     {PA_NOTES, PA_UNBORN}, PA_PINS),
    ("PA4 the JSON names no boundary outside an arc (D2 d)", DRAFT_PY,
     "{\"boundary\": seed.boundary, ",
     "{\"boundary\": None, ",
     {PA_AFTER}, PA_PINS),
    ("PA5 the shared regions come before the arc's (D3 a)", DRAFT_PY,
     "key=lambda item: item[1].get(\"scope\") != \"arc\")",
     "key=lambda item: item[1].get(\"scope\") == \"arc\")",
     {PA_ORDER}, PA_PINS),
    ("PA6 a section's lines are counted from 0 (D3 b)", DRAFT_PY,
     "enumerate(lines, start=1) if ROLE_LINE.match(line)]",
     "enumerate(lines, start=0) if ROLE_LINE.match(line)]",
     {PA_SPANS}, PA_PINS),
    ("PA7 a section ends on the next one's first line (D3 c)", DRAFT_PY,
     "    ends = [at - 1 for at, _ in starts[1:]] + [len(lines)]\n",
     "    ends = [at for at, _ in starts[1:]] + [len(lines)]\n",
     {PA_SPANS}, PA_PINS),
    ("PA8 bytes counts characters (D3 d)", DRAFT_PY,
     "\"bytes\": len(text.encode(\"utf-8\"))",
     "\"bytes\": len(text)",
     {PA_BYTES}, PA_PINS),
    ("PA9 the next id is the first free one (D3 f)", TASKS_PY,
     "    number = max(taken, default=0) + 1\n",
     "    number = 1\n",
     {PA_NEXT_ID}, PA_PINS),
    ("PA10 an arc's draft takes the place of the one outside any arc (D4)", DRAFT_PY,
     "f\"{DRAFT_STEM}-{arc}.md\" if arc else f\"{DRAFT_STEM}.md\"",
     "f\"{DRAFT_STEM}.md\"",
     {PA_SIDE_BY_SIDE}, PA_PINS),
    ("PA11 a register that did not change is said to have (D6 b)", DRAFT_PY,
     "stamp.register == register_hash(registry) or not roles",
     "not roles",
     _ids(PA_ONE_EDIT, "a-role-nobody-knows"), PA_PINS),
    ("PA12 an edited draft is called the draft as written (D6 c)", DRAFT_PY,
     "    if stamp is None or stamp.body != fingerprint(text):\n",
     "    if stamp is None:\n",
     _ids(PA_ONE_EDIT, "the-title-taken-out"), PA_PINS),
    ("PA13 a clean world's draft warns of uncommitted changes (D6 d)", DRAFT_PY,
     "    if not dirty.paths:\n"
     "        return []\n",
     "    if False:\n"
     "        return []\n",
     PA_CLEAN | {PA_FILE_GONE, PA_SIDE_BY_SIDE}, PA_PINS),
    ("PA14 a task block of spaces is no empty one (D7 M13)", SCHEMA2,
     "        return not content.strip()\n",
     "        return not content\n",
     PA_SPACES, PA_PINS),
    ("PA15 the draft does not look at the sessions folder (D7 M21)", SCHEMA2,
     "sorted(files)), target.sessions]\n"
     "    return paths + ([target.arc_file]",
     "sorted(files))]\n"
     "    return paths + ([target.arc_file]",
     _ids(PA_ALONE, "a-session-in-repo", "a-session-arc", "a-session-external")
     | _ids(PA_LEADS_OUT, "written-by-every-handoff"), PA_PINS),
    ("PA16 the draft does not look at the arc's arc.yaml (D7 M21)", SCHEMA2,
     "target.sessions]\n"
     "    return paths + ([target.arc_file] if target.arc_file else [])\n",
     "target.sessions]\n"
     "    return paths\n",
     _ids(PA_ALONE, "the-record-arc", "the-record-external"), PA_PINS),
    ("PA17 a refused stage's report has no status (K3 b)", RUNLOG,
     "**Status**: {status}\\n**Reason**",
     "**Reason**",
     {PA_RUN_FOLDER}, PA_PINS),
    ("PA18 a marker's refusal alone leaves its reason (K3 c)", HANDOFF_CLI,
     "    write_refusal(run_dir, status, reason)\n",
     "    if isinstance(error, schema2.MarkerInNewText):\n"
     "        write_refusal(run_dir, status, reason)\n",
     {PA_RUN_FOLDER}, PA_PINS),
    ("PA19 a refused run's input.md is emptied (K3 d)", HANDOFF_CLI,
     "    write_refusal(run_dir, status, reason)\n",
     "    write_refusal(run_dir, status, reason)\n"
     "    write_input(run_dir, \"\")\n",
     {PA_RUN_FOLDER}, PA_PINS),
    ("PA20 a payload refused by its text leaves a run folder in the clone of a store (K3 e)", HANDOFF_CLI,
     "        print(json.dumps(refused.answer()))\n"
     "        return refused.exit_code\n"
     "\n"
     "    try:\n"
     "        run_dir",
     "        print(json.dumps(refused.answer()))\n"
     "        mark_run_failed(_ingested(roots, \"\", args))\n"
     "        return refused.exit_code\n"
     "\n"
     "    try:\n"
     "        run_dir",
     {PA_NO_RUN_FOLDER}, PA_PINS),
    ("PA21 a refused draft has written a file into the store (K6 c)", DRAFT_PY,
     "    target = _resolved(request)\n",
     "    if request.roots.is_external:\n"
     "        _write(request.roots.local / \"touched\", \"\")\n"
     "    target = _resolved(request)\n",
     _ids(PA_NO_TRACE, "external"), PA_PINS),
    ("PA22 a refused draft has made its folder (K6 d)", DRAFT_PY,
     "    path = draft_path(request.roots, request.arc)\n"
     "    _refuse_a_local",
     "    path = draft_path(request.roots, request.arc)\n"
     "    request.roots.local.exists() or request.roots.local.mkdir(parents=True)\n"
     "    _refuse_a_local",
     _ids(PA_NO_TRACE, "arc", "external"), PA_PINS),
    ("PA23 a tracking path that leads out stops the draft (K8 d)", DRAFT_PY,
     "    except (schema2.StoreError, tasks.TaskFilesRefusal) as exc:\n",
     "    except (schema2.StoreError, tasks.TaskFilesRefusal) as exc:\n"
     "        if \"is outside the store\" in str(exc):\n"
     "            raise\n",
     _ids(PA_LEADS_OUT, "written-by-every-handoff", "written-by-no-block-of-this-one"), PA_PINS),
    ("PA24 a last region is left out whatever ends it (K8 e)", SCHEMA2,
     "and base is not None and _base_of(content) == base\n",
     "and base is not None and base in (\n"
     "        _base_of(content), _base_of(content + \"\\n\"))\n",
     _ids(PA_LAST, "none", "one"), PA_PINS),
    ("PA25 an amend's draft credits commits (X-V3)", DRAFT_PY,
     "    if request.amend:\n"
     "        return None\n",
     "",
     {PA_NO_SEED}, PA_PINS),
    ("PA26 a history git cannot list stops the draft (X-V4)", DRAFT_PY,
     "    except harvest.SeedFailed as failed:\n",
     "    except ZeroDivisionError as failed:\n",
     {PA_UNBORN}, PA_PINS),
    ("PA27 a region's file that is gone stops the draft (X-V6)", DRAFT_PY,
     "    if not (base / spec[\"file\"]).is_file():\n",
     "    if False:\n",
     {PA_FILE_GONE}, PA_PINS),
    ("PA28 the second session's stale base does not say the fetch takes the arc (D1)", SCHEMA2,
     "        if target.arc is None:\n"
     "            raise\n",
     "        if True:\n"
     "            raise\n",
     {PA_SECOND}, PA_PINS),
    ("PA29 the escapes in a name git quoted are kept (D7 M18)", GITIO,
     "    escaped = name[1:-1].encode(\"utf-8\").decode(\"unicode_escape\")\n"
     "    return escaped.encode(\"latin-1\").decode(\"utf-8\", errors=\"surrogateescape\")\n",
     "    return name[1:-1]\n",
     PA_UNQUOTED, PA_NAMES),
    ("PA30 a listed change nobody asked about is named as none (D7 M34)", GITIO,
     "    return named or [top / name for name in names]\n",
     "    return named\n",
     {PA_NEVER_NONE} | _ids(PA_CASE, "two-files"), PA_NAMES),
    ("PA31 a name below a folder asked is not that folder's (X-M35)", GITIO,
     "    return one[:shorter] == other[:shorter]\n",
     "    return one == other\n",
     PA_INSIDE, PA_NAMES),
    ("PA32 a name is compared by its case on a disk that ignores it (X-M36)", GITIO,
     "    fold = str.lower if ignores_letter_case(top) else str\n",
     "    fold = str\n",
     _ids(PA_CASE, "one-file-whatever-its-case"), PA_NAMES),
    ("PA33 a name is compared without its case on every disk (X-M36)", GITIO,
     "    fold = str.lower if ignores_letter_case(top) else str\n",
     "    fold = str.lower\n",
     _ids(PA_CASE, "two-files"), PA_NAMES),
    # a decision an existing test saw and no row recorded: the row alone, one per file that sees it
    ("PA34 the draft carries no subject (D2 a)", DRAFT_PY,
     "    subjects = seeded_subjects(seed)\n",
     "    subjects = []\n",
     PA_SINCE_ALL | PA_HAND_ALL | PA_LOOKS_ALL | DM_LOG | {DM_HARVEST_FLAGS, DM_COUNT}, TDM),
    ("PA35 the JSON names no boundary on an arc (D2 d)", DRAFT_PY,
     "{\"boundary\": seed.boundary, ",
     "{\"boundary\": None, ",
     _ids(DR_SEED_LINE, "an-arcs-boundary"), TDR),
    ("PA36 the next id skips one (D3 e)", TASKS_PY,
     "    number = max(taken, default=0) + 1\n",
     "    number = max(taken, default=0) + 2\n",
     _ids(DR_TASK_BLOCK, "an-arcs-block-there"), TDR),
    ("PA37 the stamp names the store's HEAD (D5)", DRAFT_PY,
     "    head = request.repos.project.head() or \"none\"\n",
     "    head = request.repos.store.head() or \"none\"\n",
     _ids(DM_SINCE, "nothing-external", "a-code-commit-external", "another-handoff-credited-it-external")
     | _ids(DM_LOOKS, "external") | _ids(PA_NOT_LISTED, "external"), TDM),
    ("PA38 no commit since is said as 0 commits (D6 a)", DRAFT_PY,
     "for subject in since)}\"] if since else []\n",
     "for subject in since)}\"]\n",
     {DR_COUNTED}, TDR),
    ("PA39 no commit since is said as 0 commits, over the commits' own families (D6 a)", DRAFT_PY,
     "for subject in since)}\"] if since else []\n",
     "for subject in since)}\"]\n",
     _ids(DM_SINCE, *(f"{move}-{layout}" for move in ("nothing", "another-handoff-credited-it") for layout in DM_LAYOUTS))
     | _ids(DM_HAND, "on-an-arc") | {DM_OWN}
     | _ids(DM_LOOKS, "outside-an-arc", "on-an-arc-whose-record-is-orphaned"), TDM),
    ("PA40 a name git quoted keeps its quotes (D7 M18)", GITIO,
     "        names.extend(_unquoted(name) for name in both)\n",
     "        names.extend(both)\n",
     {DM_SPACE}, TDM),
    ("PA41 an edited draft's stage is printed without its arc (D7 M29)", DRAFT_PY,
     "{command_flags(arc, is_an_amend(text), where)}`), or move it away; ",
     "{command_flags(None, is_an_amend(text), where)}`), or move it away; ",
     PA_EDITED_ON_AN_ARC | PA_CUT_ON_AN_ARC, TDM),
    ("PA42 an edited amend's stage is printed without --amend (D7 M29)", DRAFT_PY,
     "{command_flags(arc, is_an_amend(text), where)}`), or move it away; ",
     "{command_flags(arc, False, where)}`), or move it away; ",
     DM_CUT, TDM),
    ("PA43 an edited draft's stage is printed with no flag, the location's (D7 M29)", DRAFT_PY,
     "{command_flags(arc, is_an_amend(text), where)}`), or move it away; ",
     "`), or move it away; ",
     {DR_FLAGS}, TDR),
    ("PA44 an edited draft's stage is printed with no flag, the arc's and the amend's (D7 M29)", DRAFT_PY,
     "{command_flags(arc, is_an_amend(text), where)}`), or move it away; ",
     "`), or move it away; ",
     PA_EDITED_ON_AN_ARC | DM_CUT, TDM),
    ("PA45 a payload refused by its text leaves a run folder in the project (K3 e)", HANDOFF_CLI,
     "        print(json.dumps(refused.answer()))\n"
     "        return refused.exit_code\n"
     "\n"
     "    try:\n"
     "        run_dir",
     "        print(json.dumps(refused.answer()))\n"
     "        mark_run_failed(_ingested(roots, \"\", args))\n"
     "        return refused.exit_code\n"
     "\n"
     "    try:\n"
     "        run_dir",
     PA_UNEDITED_IN_REPO | {DR_NOT_A_FILE}, TDR),
    ("PA46 a draft is written before the stage's check (K6 a)", DRAFT_PY,
     "    found = _stage_check(request, rendered(",
     "    _write(path, rendered(made.draft, request.amend))\n"
     "    found = _stage_check(request, rendered(",
     _ids(DR_REFUSED, "a-conflicted-copy", "an-amend-with-nothing-to-amend"), TDR),
    ("PA47 a refused draft has written a file, on an arc (K6 b)", DRAFT_PY,
     "    target = _resolved(request)\n",
     "    if request.arc:\n"
     "        _write(request.roots.local / \"touched\", \"\")\n"
     "    target = _resolved(request)\n",
     _ids(DR_REFUSED, "arc-context-not-utf8", "off-the-arcs-branch"), TDR),
    ("PA48 the draft does not say git could not be asked (K8 c)", DRAFT_PY,
     "        return [f\"whether the tracking files are committed could not be asked: {exc}\"]\n",
     "        return []\n",
     DM_INDEX, TDM),
    ("PA49 a run that is over stops a draft (X-M12)", RUNLOG,
     "                  if path.is_dir() and path.name.endswith(\"-pending\"))\n",
     "                  if path.is_dir())\n",
     DR_AMEND | DR_AMEND_REMEDY | _ids(PA_OTHER_KIND, "an-amends-draft-staged-without") | {DR_WAITING}, TDR),
    ("PA50 a run that is over stops a draft, over the mends' stories (X-M12)", RUNLOG,
     "                  if path.is_dir() and path.name.endswith(\"-pending\"))\n",
     "                  if path.is_dir())\n",
     PA_HAND_ALL | PA_LOOKS_ALL | DM_NO_BLOCK | DM_NEITHER | DM_CUT | {DM_OWN, DM_SHARED_OPEN, DM_SPACE}
     | _ids(DM_NOT_SEEDED, "an-amends-draft", "a-handoffs-draft-cut-down", "an-amends-draft-made-a-handoff"), TDM),
    ("PA51 an untouched draft is not replaced (X-M31)", DRAFT_PY,
     "    if stamp.body == fingerprint(text):\n"
     "        return True\n",
     "    if False:\n"
     "        return True\n",
     _ids(PA_REPLACED, *DR_LAYOUTS) | {PA_TWO_NAMES}, TDR),
    ("PA52 an untouched draft is not replaced, nor offered (X-M31)", DRAFT_PY,
     "    if stamp.body == fingerprint(text):\n"
     "        return True\n",
     "    if False:\n"
     "        return True\n",
     _ids(DM_NEW_DRAFT, "an-untouched-draft"), TDM),
    ("PA53 the stage guards every file a handoff could write (X-M32)", SCHEMA2,
     "        dirty = uncommitted(git, _guarded(found.target, found.payload))\n",
     "        dirty = uncommitted(git, writable_paths(found.target))\n",
     DR_NOT_WRITTEN, TDR),
    ("PA54 a task block's file that is gone stops the draft (X-V6)", DRAFT_PY,
     "    if not (base / spec[\"file\"]).is_file():\n",
     "    if False:\n",
     PA_TASK_FILE_GONE, TDM),
    # ---- the cloud review's mends (slice A of PR 95; 2026-12-24) — the main session's block, CR1 to CR13 ----------
    # U1: the archive folder is named to git only while it holds a file
    ("CR1 the archive folder is named whenever it exists (the answer before the mend)", CR_ORCHESTRATOR,
     '    return any(each.is_file() for each in folder.rglob("*"))\n', "    return folder.exists()\n",
     CR_FIRST | CR_REFUSED, CR_TESTS),
    ("CR2 a folder that holds only a folder counts as holding a file", CR_ORCHESTRATOR,
     '    return any(each.is_file() for each in folder.rglob("*"))\n',
     '    return any(True for each in folder.rglob("*"))\n',
     _ids("test_a_first_handoff_commits_whatever_its_archive_folder_holds", "an-archive-holding-an-empty-folder"), CR_TESTS),
    ("CR3 the archive folder is never named, so what a handoff rotates is not committed", CR_ORCHESTRATOR,
     "    if _holds_a_file(roots.archive):\n", "    if False:\n",
     CR_ROTATES, CR_TESTS),
    # U4: a call that hands git path magic says --no-literal-pathspecs itself
    ("CR4 the key scan's grep leaves how its path is read to the environment", CR_GITIO,
     '            ["git", "--no-literal-pathspecs", "grep",', '            ["git", "grep",',
     _ids(CR_KEY, CR_INHERITS[0]), CR_TESTS),
    ("CR5 the fresh history's add leaves how its exclude is read to the environment", CR_INIT,
     '    _git(folder, "--no-literal-pathspecs", "add", "--all",', '    _git(folder, "add", "--all",',
     _ids(CR_FRESH, CR_INHERITS[0]), CR_TESTS),
    ("CR12 a key the tracked text spells is let through", CR_KEYS,
     "    if not hits:\n        return\n", "    if True:\n        return\n",
     _ids(CR_KEY, *CR_INHERITS), CR_TESTS),
    ("CR13 the fresh history leaves no conflicted copy out", CR_INIT,
     '    left_out = [f":(top,exclude,icase,literal){copy.path.relative_to(folder).as_posix()}" for copy in copies]\n',
     "    left_out = []\n",
     _ids(CR_FRESH, *CR_INHERITS), CR_TESTS),
    # U3: a folder name holds no character git reads as a pattern (the user's ruling, 2026-12-24)
    ("CR6 a star is a character of a folder name", CR_SCHEMA,
     '_NOT_IN_ARC_NAME = frozenset("/\\\\:{}*?[")', '_NOT_IN_ARC_NAME = frozenset("/\\\\:{}?[")',
     _cr_named("a-star"), CR_TESTS),
    ("CR7 a question mark is a character of a folder name", CR_SCHEMA,
     '_NOT_IN_ARC_NAME = frozenset("/\\\\:{}*?[")', '_NOT_IN_ARC_NAME = frozenset("/\\\\:{}*[")',
     _cr_named("a-question-mark"), CR_TESTS),
    ("CR8 an opening bracket is a character of a folder name", CR_SCHEMA,
     '_NOT_IN_ARC_NAME = frozenset("/\\\\:{}*?[")', '_NOT_IN_ARC_NAME = frozenset("/\\\\:{}*?")',
     _cr_named("a-bracket"), CR_TESTS),
    ("CR9 a closing bracket is refused too, though it opens no pattern", CR_SCHEMA,
     '_NOT_IN_ARC_NAME = frozenset("/\\\\:{}*?[")', '_NOT_IN_ARC_NAME = frozenset("/\\\\:{}*?[]")',
     CR_BRACKET_ALONE, CR_TESTS),
    ("CR10 the arc name's refusal does not list the three characters", CR_SCHEMA,
     "and none of / \\\\ : {{ }} * ? [ or control characters", "and none of / \\\\ : {{ }} or control characters",
     _ids(CR_ARC, "start-a-star", "start-a-question-mark", "start-a-bracket",
          "adopt-a-star", "adopt-a-question-mark", "adopt-a-bracket"), CR_TESTS),
    ("CR11 the layout's refusal does not list the three characters", CR_SCHEMA,
     "and none of / \\\\ : {{ }} * ? [), got", "and none of / \\\\ : {{ }}), got",
     _ids(CR_LAYOUT, "a-star", "a-question-mark", "a-bracket"), CR_TESTS),
    # ---- agent T-262-rows, family NT: decisions a test saw and no row recorded, one row per file that sees one ----
    ("PBN1 a register in .claude alone is not looked for (r1)", ROOTS,
     PBN_LOOKED, "(Roots(project, project / name).registry) for name in IN_REPO_DIRNAMES[:1])",
     _ids(NT_CONTROL, "v11-summary", "v11-harvest", "v11-rotate", "unreadable-register-summary"), TNT),
    ("PBN2 a register in .tracking alone is not looked for (r2)", ROOTS,
     PBN_LOOKED, "(Roots(project, project / name).registry) for name in IN_REPO_DIRNAMES[1:])",
     _ids(NT_CONTROL, "schema-2-summary", "schema-2-harvest")
     | _ids("test_each_remedy_the_sentence_prints_starts_tracking_when_run_as_printed", "install"), TNT),
    ("PBN3 a register in .tracking alone is not looked for, over the ways the sentence names (r2)", ROOTS,
     PBN_LOOKED, "(Roots(project, project / name).registry) for name in IN_REPO_DIRNAMES[1:])",
     NM_OLD | {NM_WAY}, TNM),
    ("PBN4 the sentence does not name the two registers looked for (r4)", ROOTS,
     "it holds no register ({registers}) and", "it holds no register and",
     PBN_WHOLE_SENTENCE, TNT),
    ("PBN5 a .git that is a file is no work tree's (r5)", ROOTS,
     'any(os.path.lexists(folder / ".git") for folder in', 'any(os.path.isdir(folder / ".git") for folder in',
     _ids("test_where_a_repository_lies_the_register_is_what_is_missing", "a-broken-git")
     | _ids("test_an_old_branch_of_a_tracked_project_is_told_the_way_that_runs_there", "linked"), TNM),
    ("PBN6 the sentence does not name the two settings (r8)", ROOTS,
     "f\"(${ENV_VAR}, git config {GIT_CONFIG_KEY}) — if this", "f\"— if this",
     PBN_WHOLE_SENTENCE, TNT),
    ("PBN7 a tracked project's refused load loses its own words (a2)", ARC_CLI,
     "        check_tracked(project, lambda: resolve_roots(project).source)\n        raise\n",
     "        check_tracked(project, lambda: resolve_roots(project).source)\n"
     "        raise RegistryError(\"the register cannot be read\")\n",
     PBN_SCHEMA_1, "test_arc_engine.py"),
    ("PBN8 a tracked project's refused load loses its own words, where no .tracking is found (a2)", ARC_CLI,
     "        check_tracked(project, lambda: resolve_roots(project).source)\n        raise\n",
     "        check_tracked(project, lambda: resolve_roots(project).source)\n"
     "        raise RegistryError(\"the register cannot be read\")\n",
     _ids(LF_AS_BEFORE, "v11-list"), TLF),
    ("PBN9 the handoff does not hand its setting, so a project tracked by it alone is called untracked (t1)", HANDOFF_CLI,
     "        check_tracked(roots.project, lambda: roots.source)\n    return roots\n",
     "        check_tracked(roots.project, lambda: None)\n    return roots\n",
     _ids(NT_CONTROL, "unusable-store-abort"), TNT),
    ("PBN10 st-rotate refuses a project that is not tracked with 1 (t3)", ROTATE_PY,
     PBN_ROTATE_REFUSED, PBN_ROTATE_EXIT_1, _nt("rotate"), TNT),
    ("PBN11 st-rotate refuses a folder outside any repository with 1 (t3)", ROTATE_PY,
     PBN_ROTATE_REFUSED, PBN_ROTATE_EXIT_1,
     _ids("test_outside_any_repository_the_cause_is_said_and_no_command_is_offered", "rotate"), TNM),
    ("PBN12 st-rotate refuses a register it does not run, or cannot read, with 1 (t3)", ROTATE_PY,
     PBN_ROTATE_REFUSED, PBN_ROTATE_EXIT_1,
     _ids("test_rotation_is_schema_1s_and_refuses_a_schema_2_repository", "schema-2")
     | {"test_rotation_refuses_a_register_it_cannot_read"}, "test_handoff_v2.py"),
    # ---- T-262, family O (agent T-262-rows): what `st-resume --out` decides — rows over tests that were there ----
    ("PBO1 a second --out is refused, for the local/ the first one made", RESUME_CLI,
     "        path.parent.mkdir(exist_ok=True)\n", "        path.parent.mkdir()\n", RO_COPIES, TRO),
    ("PBO2 the size in characters is the count of bytes", RESUME_CLI,
     "{len(text)} characters", "{len(text.encode(fileio.ENCODING))} characters", RO_STORY, TRO),
    ("PBO3 the rows' heading no longer says what the two numbers are", RESUME_CLI,
     '["sections (their first and last line in the file, then the title):", ', '["sections:", ',
     RO_STORY | {RO_ROWS}, TRO),
    ("PBO4 a section's last line is given as the next section's first", RESUME_CLI,
     "{first + count - 1} {section.title}", "{first + count} {section.title}", RO_STORY | {RO_ROWS}, TRO),
    ("PBO5 an untitled section is named by its kind alone, its role left out", RESUME_CLI,
     'return Section(f"({step.kind} {step.role})" if step.role else f"({step.kind})", ',
     'return Section(f"({step.kind})", ', {RO_ROWS}, TRO),
    ("PBO6 the file --out writes does not end with a line break", RESUME_CLI,
     'for line in section.lines) + "\\n"', "for line in section.lines)", RO_STORY, TRO),
    ("PBO7 the summary printed does not end with a line break", RESUME_CLI,
     'for line in section.lines) + "\\n"', "for line in section.lines)", {PBO_PLAIN}, TR),
    ("PBO8 a refusal exits 1, not 2, when --out was given", RESUME_CLI,
     '        print(f"st-resume: {e}", file=sys.stderr)\n        return 2\n',
     '        print(f"st-resume: {e}", file=sys.stderr)\n        return 1 if args.out else 2\n', PBO_REFUSED, TRO),
    ("PBO9 a file that cannot be written is refused without the system's reason", RESUME_CLI,
     'could not be written to {path}: {error.strerror or error}")', 'could not be written to {path}")',
     {RO_NO_ROOT}, TRO),
    ("PBO10 the summary does not hand its setting, so a project a store tracks is said to be untracked", RESUME_CLI,
     "check_tracked(roots.project, lambda: roots.source)", "check_tracked(roots.project, lambda: None)",
     PBO_SETTING, TNT),
    # ---- agent T-262-rows, family HA: harvest's seed, its notes and git's failure — a row for each decision seen ----
    ("PBH1 the last-twenty note is said though a handoff commit was found (h4)", HARVEST_PY,
     "    notes = notes if boundary.sha else (*notes, FALLBACK_NOTE)\n",
     "    notes = (*notes, FALLBACK_NOTE)\n",
     {PBH_NO_ANCESTOR, HA_NO_ARC, "test_without_an_arc_a_schema_2_repository_harvests_as_every_repository_does"}, PBH_ARC),
    ("PBH2 a seed from an arc's record names no boundary (h5)", HARVEST_PY,
     "written_by_a_handoff(roots, register), after)), sha,\n",
     "written_by_a_handoff(roots, register), after)), None,\n",
     _ids(DR_SEED_LINE, "an-arcs-boundary"), TDR),
    ("PBH3 a seed by subject names no boundary though it starts at a handoff (h6)", HARVEST_PY,
     "list_subjects(repo_root, boundary)), boundary.sha, notes)",
     "list_subjects(repo_root, boundary)), None, notes)",
     {PA_AFTER}, PA_PINS),
    # git cannot list: one test sees the three
    ("PBH4 git's failure exits 1, not with git's own code (h9)", HARVEST_PY,
     "        return failed.error.returncode\n",
     "        return 1\n",
     {PBH_GIT_FAILS}, PBH_PORT),
    ("PBH5 git's failure exits without git's words (h10)", HARVEST_PY,
     "        err.write(failed.error.stderr)\n",
     "",
     {PBH_GIT_FAILS}, PBH_PORT),
    ("PBH6 git's failure to list ends in a traceback (h11)", HARVEST_PY,
     "    except GitError as exc:\n"
     "        raise SeedFailed(notes, exc) from exc\n",
     "    except ZeroDivisionError as exc:\n"
     "        raise SeedFailed(notes, exc) from exc\n",
     {PBH_GIT_FAILS}, PBH_PORT),
    ("PBH7 a seed that does not say its rule is taken for one by files (h13)", HARVEST_PY,
     "    by_files: bool = False\n",
     "    by_files: bool = True\n",
     {DM_OWN}, TDM),
    ("PBH8 --arc falls back without saying why (h14)", HARVEST_PY,
     "        print(note, file=err)\n"
     "        return None\n",
     "        return None\n",
     PBH_FALLS_BACK, PBH_ARC),
    ("PBH9 --arc falls back without saying why, over a store (h14)", HARVEST_PY,
     "        print(note, file=err)\n"
     "        return None\n",
     "        return None\n",
     {HS_NO_HANDOFF, HS_FOLD}, THS),
    ("PBH10 an arc's work is listed oldest first (h15)", HARVEST_PY,
     "    for subject in seed.subjects:\n",
     "    for subject in seed.subjects[::-1]:\n",
     PBH_IN_ORDER, PBH_ARC),
    ("PBH11 an arc's work is listed oldest first, over a store and in-repo (h15)", HARVEST_PY,
     "    for subject in seed.subjects:\n",
     "    for subject in seed.subjects[::-1]:\n",
     HS_LISTS, THS),
    # ---- T-262, family HB (agent T-262-rows; 2026-12-24) — decisions of the harvest that had no row ----------------
    # every set measured on the drift alone, then written down before its row's first run
    ("PBK1 an arc that cannot be found is refused with exit code 1", HARVEST_PY,
     "    except (RegistryError, RootError, ArcError) as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 2\n",
     "    except (RegistryError, RootError, ArcError) as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 1\n",
     PBK_NOT_AN_ARC, PBK_ARC),
    ("PBK2 st-harvest --arc in a project that is not tracked is refused with exit code 1", HARVEST_PY,
     "    except (RegistryError, RootError) as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 2\n",
     "    except (RegistryError, RootError) as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 1\n",
     _nt("arc-harvest"), TNT),
    ("PBK3 a store or a register --arc cannot use is refused with exit code 1", HARVEST_PY,
     "    except (RegistryError, RootError) as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 2\n",
     "    except (RegistryError, RootError) as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 1\n",
     PBK_REFUSED, THS),
    ("PBK4 plain st-harvest in a project that is not tracked is refused with exit code 1", HARVEST_PY,
     "    except NotTracked as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 2\n",
     "    except NotTracked as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 1\n",
     _nt("harvest"), TNT),
    ("PBK5 plain st-harvest outside any repository is refused with exit code 1", HARVEST_PY,
     "    except NotTracked as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 2\n",
     "    except NotTracked as exc:\n        print(f\"st-harvest: {exc}\", file=err)\n        return 1\n",
     _ids("test_outside_any_repository_the_cause_is_said_and_no_command_is_offered", "harvest"), TNM),
    ("PBK6 the fallback's note is listed among the commits, after an arc's own note", HARVEST_PY,
     "    _print_lines(seed.notes, err)\n", "    _print_lines(seed.notes, out)\n", {PBK_BOTH_NOTES}, PBK_ARC),
    ("PBK7 the fallback's note is listed among the commits", HARVEST_PY,
     "    _print_lines(seed.notes, err)\n", "    _print_lines(seed.notes, out)\n", PBK_LAST_20),
    ("PBK8 a draft on an arc is seeded by subject, its record never asked", HARVEST_PY,
     "    if arc is not None:\n        seed, note = recorded_seed(roots, register, arc, after)\n",
     "    if False:\n        seed, note = recorded_seed(roots, register, arc, after)\n",
     _ids(DR_SEED_LINE, "an-arcs-boundary"), TDR),
    ("PBK9 the commits since a draft on an arc are told by subject, its record never asked", HARVEST_PY,
     "    if arc is not None:\n        seed, note = recorded_seed(roots, register, arc, after)\n",
     "    if False:\n        seed, note = recorded_seed(roots, register, arc, after)\n",
     PBK_BY_THE_RECORD, TDM),
    ("PBK10 an arc that never handed off has nothing to credit, and nothing is said", HARVEST_PY,
     "    if sha is None:\n        return None, (f\"st-harvest: arc",
     "    if sha is None:\n        return Seed((), None, by_files=True), \"\"\n"
     "    if False:\n        return None, (f\"st-harvest: arc",
     {PBK_NEVER}, PBK_ARC),
    ("PBK11 st-harvest --arc does not count the setting that names the root", HARVEST_PY,
     "check_tracked(project, lambda: roots.source)", "check_tracked(project, lambda: None)", PBK_BY_ITS_SETTING, THS),
    ("PBK12 plain st-harvest does not count the setting that names the root", HARVEST_PY,
     "check_tracked(project, lambda: resolve_roots(project).source)", "check_tracked(project, lambda: None)",
     _ids(NT_CONTROL, "unusable-store-harvest", "relative-setting-harvest")
     | _ids("test_each_remedy_the_sentence_prints_starts_tracking_when_run_as_printed", "init"), TNT),
    ("PBK13 where git lists nothing, what harvest had said is lost", HARVEST_PY,
     "        raise SeedFailed(notes, exc) from exc\n", "        raise SeedFailed((), exc) from exc\n", {PA_UNBORN}, PA_PINS),
    # ---- T-262, cut L (agent T-262-tests; 2026-12-24) — what `st-resume --out`'s answer lists, that no test saw --------
    # every set measured on the drift alone, then written down before its row's first run
    ("PBL1 --out repeats the ! lines in the reverse of the summary's order", RESUME_CLI,
     "*rows, *marked]", "*rows, *marked[::-1]]", {"test_the_bang_lines_are_repeated_in_the_summarys_order"}, PBL_OUT),
    ("PBL2 --out's ! lines come before the listing, which then ends the answer", RESUME_CLI,
     "[str(path), size, *rows, *marked]", "[str(path), size, *marked, *rows]",
     {"test_the_bang_lines_are_the_answers_last_lines"}, PBL_OUT),
    ("PBL3 the part after a line that breaks is listed one line too early", RESUME_CLI,
     "        first += count\n", "        first += len(section.lines)\n",
     _ids(PBL_LISTED, "a-step-after-one-that-breaks-its-line"), PBL_OUT),
    ("PBL4 the part of the ! lines is listed under another name", RESUME_CLI,
     'WARNING_SECTION, HEADER_SECTION = "(the ! lines)"', 'WARNING_SECTION, HEADER_SECTION = "(warnings)"',
     PBL_NAMES, PBL_OUT),
    ("PBL5 the ! lines are listed as the arc's header, and the header as the ! lines", RESUME_CLI,
     "(Section(WARNING_SECTION, tuple(warning)), Section(HEADER_SECTION, tuple(lines)), *steps)",
     "(Section(HEADER_SECTION, tuple(warning)), Section(WARNING_SECTION, tuple(lines)), *steps)",
     PBL_NAMES, PBL_OUT),
    # ---- T-262, cut F (agent T-262-tests; 2026-12-24) — decisions of `st-resume --out` that no test saw --------------
    # every set measured on the drift alone, then written down before its row's first run
    # PBF1 needs a disk that ignores letter case: where none is found its test SKIPS, and the row reads as a drift
    ("PBF1 the summary's file is named as the arc was typed, not as its folder is spelled", RESUME_CLI,
     "    return Summary(roots, ctx.arc, _render_all(", "    return Summary(roots, _arc_named(args), _render_all(",
     {"test_the_summary_file_is_named_as_the_arcs_folder_is_spelled_not_as_typed"}, PBF_REFUSALS),
    ("PBF2 only a missing folder is a refused write: any other reason is a traceback", RESUME_CLI,
     "    except OSError as error:\n        raise OutRefusal(",
     "    except FileNotFoundError as error:\n        raise OutRefusal(",
     _ids(PBF_CANNOT_WRITE, "local-is-a-file", "the-summary-file-is-a-folder"), PBF_REFUSALS),
    # `local-is-a-file` is red here because the early mkdir meets that file outside the refusal
    ("PBF3 local/ is made before the summary is, so a refused --out leaves it behind", RESUME_CLI,
     "    summary = _render(args)\n",
     "    if args.out and _resolve_paths(args)[0].tracking.is_dir():\n"
     "        _resolve_paths(args)[0].local.mkdir(exist_ok=True)\n    summary = _render(args)\n",
     {"test_out_for_an_arc_that_is_not_there_is_refused_and_makes_no_local_folder"}
     | _ids(PBF_CANNOT_WRITE, "local-is-a-file"), PBF_REFUSALS),
    ("PBF4 a project that is not tracked passes for tracked when --config is named", RESUME_CLI,
     "    if not args.registry:\n        check_tracked(",
     "    if not args.registry and not args.config:\n        check_tracked(",
     {"test_a_config_named_in_an_untracked_project_does_not_make_it_tracked"}, PBF_REFUSALS),
    ("PBF5 --out with --region is refused only after the project's roots are read", RESUME_CLI,
     "        raise OutRefusal(OUT_WITH_REGION)\n",
     "        _tracked_roots(args)\n        raise OutRefusal(OUT_WITH_REGION)\n",
     {"test_out_with_region_is_refused_for_the_two_flags_even_in_an_untracked_project"}, PBF_REFUSALS),
    # ---- T-262, cut S1 (agent T-262-tests; 2026-12-24) — harvest's two notes, which tests read by a phrase only -------
    # every set measured on the drift alone, then written down before its row's first run
    ("PBS1 an arc that never handed off is noted without the cause, or what is looked for instead (h1)", HARVEST_PY,
     'records no handoff yet (no last_handoff_head); using the "\n                      f"newest handoff commit by subject instead")',
     'records no handoff yet")',
     _ids(PBS_PRINTED, PBS_NEVER) | _ids(PBS_HELD, PBS_NEVER), PBS_SEED),
    ("PBS2 a recorded commit that is no ancestor is noted without why, or what is looked for instead (h2)", HARVEST_PY,
     'ancestor of HEAD (a rebase or a squash, or another clone\'s commit); using the newest "\n'
     '                      f"handoff commit by subject instead")',
     'ancestor of HEAD")',
     _ids(PBS_PRINTED, PBS_NOT_HERE) | _ids(PBS_HELD, PBS_NOT_HERE), PBS_SEED),
    ("PBS3 the seed says that no handoff was found before it says why the arc's record was not used (h3)", HARVEST_PY,
     "(*notes, FALLBACK_NOTE)", "(FALLBACK_NOTE, *notes)", _ids(PBS_HELD, PBS_NEVER, PBS_NOT_HERE), PBS_SEED),
    # ---- T-262, cut S2 (agent T-262-tests; 2026-12-24) — where harvest's notes reach: decisions no test saw --------
    # each set measured on the drift alone, then written down before its row's first run
    ("PBG1 a draft on an arc never says why the arc's own record was not used (h7)", HARVEST_PY,
     "        notes = (note,)\n", "        notes = ()\n", PBG_IN_THE_DRAFT, PBG_REACH),
    ("PBG2 where git lists nothing, st-harvest prints git's words and no fallback's note before them (h8)", HARVEST_PY,
     "        _print_lines(failed.notes, err)\n", "", PBG_BEFORE_GIT, PBG_REACH),
    # ---- agent T-262-tests, cut U1: what counts as a register, and as a repository, where nothing is tracked ----
    ("PBU1 a register that is a folder counts as one, and the project as tracked", ROOTS,
     "    try:\n        return _is_a_file(registry)\n    except OSError:\n        return True\n",
     "    try:\n        return registry.exists()\n    except OSError:\n        return True\n",
     _ids(PBU_A_FOLDER, ".tracking", ".claude"), PBU_PINS),
    ("PBU2 a .git above the folder is not looked for: it is said to lie in no work tree", ROOTS,
     "for folder in (start, *start.parents))", "for folder in (start,))", _ids(PBU_A_GIT, "it-lies-above"), PBU_PINS),
    ("PBU3 a .git that is a link to nowhere is none: the folder is said to lie in no work tree", ROOTS,
     'any(os.path.lexists(folder / ".git") for folder in', 'any(os.path.exists(folder / ".git") for folder in',
     _ids(PBU_A_GIT, "a-link-to-nowhere"), PBU_PINS),
    # ---- T-262, cut U2 (agent T-262-tests; 2026-12-24): a project tracked by its setting alone — new tests ----
    ("PBV1 st-arc does not count the setting: a store's broken register is told as a project not tracked (a3)", ARC_CLI,
     "check_tracked(project, lambda: resolve_roots(project).source)", "check_tracked(project, lambda: None)",
     _ids(PBV_OWN_WORDS, "list-no-yaml"), PBV_TESTS),
    ("PBV2 st-rotate does not hand its setting: a project a store tracks is told as one not tracked (t2)", ROTATE_PY,
     "    check_tracked(roots.project, lambda: roots.source)\n", "    check_tracked(roots.project, lambda: None)\n",
     _ids(PBV_OWN_WORDS, "rotate-no-yaml", "rotate-schema-2", "rotate-no-register"), PBV_TESTS),
    ("PBV3 st-rotate loads a register that is not there, and says a file is not found, not which root it runs at (t4)",
     ROTATE_PY,
     "    if roots.registry.exists() and load_register(", "    if load_register(",
     _ids(PBV_OWN_WORDS, "rotate-no-register"), PBV_TESTS),
    # ---- a person's slip in a hand-written line (T-282, T-283, T-284; ruled 2026-12-29) ----
    ('SLP1 on an arc the next number is counted from a file that is no entry', SCHEMA2,
     '        _refuse_a_count_from_no_entry(target.sessions, taken)\n        return taken + 1\n',
     '        return taken + 1\n',
     _ids(SLP_ARC, 'a-dated-note', 'a-dated-export', 'no-text', 'a-damaged-entry'), SLP_TESTS),
    ('SLP2 outside an arc a stray file is told as a stale LATEST', SCHEMA2,
     '        _refuse_a_count_from_no_entry(target.sessions, taken)\n        raise TrackingRefusal(\n',
     '        raise TrackingRefusal(\n',
     {SLP_NO_ARC}, SLP_TESTS),
    ('SLP3 a copy beside the newest entry stops the handoff', ENTRY,
     'any(not why for _, why in found)',
     'all(not why for _, why in found)',
     _ids(SLP_PASSES, 'a-copy-of-the-newest'), SLP_TESTS),
    ('SLP4 the files asked are not those of the highest number', ENTRY,
     'number_of(path.name) == number and path.is_file()',
     'number_of(path.name) == 1 and path.is_file()',
     _ids(SLP_PASSES, 'a-damaged-older-entry') | _ids(SLP_ARC, 'a-dated-note', 'a-dated-export', 'no-text', 'a-damaged-entry') | {SLP_NO_ARC}, SLP_TESTS),
    ('SLP5 a write cut off is taken for a stray file', ENTRY,
     '\n                and not path.name.endswith(fileio.TMP_SUFFIX)]',
     ']',
     {SLP_CUT_OFF}, SLP_TESTS),
    ('SLP6 a stray file that is no text ends in a traceback', ENTRY,
     'except (EntryError, UnicodeDecodeError) as exc:\n        return str(exc)',
     'except EntryError as exc:\n        return str(exc)',
     _ids(SLP_ARC, 'no-text'), SLP_TESTS),
    ('SLP7 a checkoffs line that is no list is read as none', PAYLOAD,
     'if not content.startswith("[") or not content.endswith("]"):\n        raise',
     'if False:\n        raise',
     _ids(SLP_TICKS, 'bare', 'a-comment-after', 'never-closed', 'never-opened', 'bare-list') | _ids(SLP_SCHEMAS, 'schema-1', 'schema-2') | _ids(SLP_OLD_RUN, 'on-an-arc', 'outside-any') | {SLP_OLD_RUN_V1}, SLP_TESTS),
    ('SLP8 a list never closed passes', PAYLOAD,
     'if not content.startswith("[") or not content.endswith("]"):\n        raise',
     'if not content.startswith("["):\n        raise',
     _ids(SLP_TICKS, 'a-comment-after', 'never-closed'), SLP_TESTS),
    ('SLP9 a list never opened passes', PAYLOAD,
     'if not content.startswith("[") or not content.endswith("]"):\n        raise',
     'if not content.endswith("]"):\n        raise',
     _ids(SLP_TICKS, 'never-opened'), SLP_TESTS),
    ('SLP10 an empty checkoffs line is refused', PAYLOAD,
     '    if not content:\n        return []\n    if not content.startswith',
     '    if not content.startswith',
     _ids(SLP_SCHEMAS, 'schema-1', 'schema-2'), SLP_TESTS),
    ('SLP11 a key no role has is dropped without a word', SCHEMA,
     '        if unknown:\n            raise RegistryError(f"{where}: unknown key(s) {\', \'.join(unknown)} — a role takes',
     '        if False:\n            raise RegistryError(f"{where}: unknown key(s) {\', \'.join(unknown)} — a role takes',
     _ids(SLP_ROLE, 'locator-misspelled-schema-1', 'locator-misspelled-schema-2'), SLP_TESTS),
    ('SLP12 a locator type nobody knows loads', SCHEMA,
     'if type(kind) is not str or kind not in LOCATOR_KEYS:',
     'if type(kind) is not str:',
     _ids(SLP_ROLE, 'type-misspelled-schema-1', 'type-misspelled-schema-2'), SLP_TESTS),
    ('SLP13 a ref_block with no key loads', SCHEMA,
     '    if missing:\n',
     '    if False:\n',
     _ids(SLP_ROLE, 'key-misspelled-schema-1', 'key-misspelled-schema-2', 'structural-short-schema-1', 'structural-short-schema-2'), SLP_TESTS),
    ("SLP14 schema 1's roles are not asked", REGISTRY_IO,
     '    refuse_misspelled_roles(data["roles"], source=str(path), whole_roles=whole_roles)\n    return',
     '    return',
     _ids(SLP_ROLE, 'locator-misspelled-schema-1', 'type-misspelled-schema-1', 'key-misspelled-schema-1', 'no-mapping-schema-1', 'structural-short-schema-1', 'structural-zeroth-schema-1', 'structural-misplaced-schema-1', 'structural-no-regex-schema-1', 'field-number-schema-1', 'write-mode-misspelled-schema-1') | _ids(SLP_V1_WHOLE, 'no-mapping', 'no-file', 'no-write-mode'), SLP_TESTS),
    ("SLP15 schema 2's roles are not asked", REGISTRY_IO,
     '        refuse_misspelled_roles(data["roles"], source=str(path), whole_roles=whole_roles)\n        return',
     '        return',
     _ids(SLP_ROLE, 'locator-misspelled-schema-2', 'type-misspelled-schema-2', 'key-misspelled-schema-2', 'no-mapping-schema-2', 'structural-short-schema-2', 'structural-zeroth-schema-2', 'structural-misplaced-schema-2', 'structural-no-regex-schema-2', 'field-number-schema-2', 'write-mode-misspelled-schema-2') | {SLP_NO_LOCATOR}, SLP_TESTS),
    ('SLP16 the summary loads a role with no locator', RESUME_CLI,
     'schemas=schemas, whole_roles=True)',
     'schemas=schemas)',
     {SLP_NO_LOCATOR}, SLP_TESTS),
    ("SLP17 a region's fetch loads a role with no locator", REGION,
     ', whole_roles=True)',
     ')',
     {SLP_NO_LOCATOR}, SLP_TESTS),
    ('SLP18 the handoff loads a role with no locator', HANDOFF_CLI,
     ', whole_roles=True)',
     ')',
     {SLP_NO_LOCATOR}, SLP_TESTS),
    ("SLP19 the install's check loads a role with no locator", SLP_CHECK,
     ', whole_roles=True)',
     ')',
     {SLP_NO_LOCATOR}, SLP_TESTS),
    ("SLP20 a folder no arc can be named as is this package's bug", SLP_CHECK,
     'except RegistryError as exc:  # a folder',
     'except ZeroDivisionError as exc:  # a folder',
     {SLP_FOLDER}, SLP_TESTS),
    ('SLP21 a step that names a checklist role ends in a traceback', STEPS,
     '    _refuse_a_checklist(ctx, name, role)\n',
     '',
     _ids(SLP_CHECKLIST, 'region', 'log_next'), SLP_TESTS),
    ('SLP22 the role block printed under schema 2 has no scope', STEPS,
     'getattr(ctx.register, "version", 1) == 2',
     'getattr(ctx.register, "version", 1) == 3',
     {SLP_PRINTED}, SLP_TESTS),
    ('SLP23 filters are not asked to be a list', RESUME_CONFIG,
     '(("lines", "filters"), _is',
     '(("lines",), _is',
     _ids(SLP_VALUE, 'filters-empty', 'filters-text'), SLP_TESTS),
    ('SLP24 lines are not asked to be a list', RESUME_CONFIG,
     '(("lines", "filters"), _is',
     '(("filters",), _is',
     _ids(SLP_VALUE, 'lines-text', 'lines-a-number'), SLP_TESTS),
    ('SLP25 a list is not asked to hold text', RESUME_CONFIG,
     'isinstance(value, list) and all(type(item) is str for item in value)',
     'isinstance(value, list)',
     _ids(SLP_VALUE, 'lines-a-number'), SLP_TESTS),
    ('SLP26 head is not asked', RESUME_CONFIG,
     '(("count", "head"), _is',
     '(("count",), _is',
     _ids(SLP_VALUE, 'head-negative'), SLP_TESTS),
    ('SLP27 true is a count', RESUME_CONFIG,
     'type(value) is int and value >= 1',
     'isinstance(value, int) and value >= 1',
     _ids(SLP_VALUE, 'count-true'), SLP_TESTS),
    ('SLP28 a count of zero prints the default five', RESUME_CONFIG,
     'type(value) is int and value >= 1',
     'type(value) is int and value >= 0',
     _ids(SLP_VALUE, 'count-zero'), SLP_TESTS),
    ('SLP29 a filter that is no expression ends in a traceback', RESUME_CONFIG,
     'except (re.error, OverflowError) as exc:',
     'except OverflowError as exc:',
     _ids(SLP_VALUE, 'filter-no-regex'), SLP_TESTS),
    ("SLP30 a title of spaces is this package's bug", LIFECYCLE,
     'if title is not None and not title.strip():',
     'if title is not None and not title:',
     _ids(SLP_TITLE, 'start-spaces', 'adopt-spaces'), SLP_TESTS),
    ('SLP31 start does not ask the title', LIFECYCLE,
     '    _refuse_a_blank_title(title)\n    _check_new(here, key, name)\n    point',
     '    _check_new(here, key, name)\n    point',
     _ids(SLP_TITLE, 'start-empty', 'start-spaces'), SLP_TESTS),
    ('SLP32 adopt does not ask the title', LIFECYCLE,
     '    _refuse_a_blank_title(title)\n    _check_new(here, key, name)\n    _refuse',
     '    _check_new(here, key, name)\n    _refuse',
     _ids(SLP_TITLE, 'adopt-empty', 'adopt-spaces'), SLP_TESTS),
    ('SLP33 a filter too large for an expression ends in a traceback', RESUME_CONFIG,
     'except (re.error, OverflowError) as exc:',
     'except re.error as exc:',
     _ids(SLP_VALUE, 'filter-too-large'), SLP_TESTS),
    ('SLP34 a byte-order mark is told as a missing frontmatter', ENTRY,
     'if text.startswith("\\ufeff"):',
     'if False:',
     {SLP_BOM}, SLP_TESTS),
    ("SLP35 an entry the disk will not give is this package's bug", ENTRY,
     'except OSError as exc:\n        return f',
     'except ZeroDivisionError as exc:\n        return f',
     {SLP_DENIED}, SLP_TESTS),
    ('SLP36 a run staged with the slip ends in a traceback at promote', HANDOFF_CLI,
     'schema=2), register)\n    except PayloadError as e:\n        where',
     'schema=2), register)\n    except ZeroDivisionError as e:\n        where',
     _ids(SLP_OLD_RUN, 'on-an-arc', 'outside-any'), SLP_TESTS),
    ('SLP37 the same under schema 1', HANDOFF_CLI,
     '"input.md"))\n    except PayloadError as e:\n        where',
     '"input.md"))\n    except ZeroDivisionError as e:\n        where',
     {SLP_OLD_RUN_V1}, SLP_TESTS),
    ('SLP38 a match counted from zero loads', SCHEMA,
     'type(locator["occurrence"]) is int and locator["occurrence"] >= 1',
     'True',
     _ids(SLP_ROLE, 'structural-zeroth-schema-1', 'structural-zeroth-schema-2'), SLP_TESTS),
    ('SLP39 a place that is neither before nor after loads', SCHEMA,
     'and locator["position"] in ("before", "after")',
     '',
     _ids(SLP_ROLE, 'structural-misplaced-schema-1', 'structural-misplaced-schema-2'), SLP_TESTS),
    ('SLP40 a write mode nobody knows loads', SCHEMA,
     'if type(mode) is not str or mode not in WRITE_MODES:',
     'if type(mode) is not str:',
     _ids(SLP_ROLE, 'write-mode-misspelled-schema-1', 'write-mode-misspelled-schema-2'), SLP_TESTS),
    ('SLP41 a write mode is asked only where regions are read', SCHEMA,
     'if whole_roles or "write_mode" in role:',
     'if whole_roles:',
     _ids(SLP_ROLE, 'write-mode-misspelled-schema-1', 'write-mode-misspelled-schema-2'), SLP_TESTS),
    ('SLP42 a role with no write mode reads regions', SCHEMA,
     'if whole_roles or "write_mode" in role:',
     'if "write_mode" in role:',
     _ids(SLP_V1_WHOLE, 'no-write-mode'), SLP_TESTS),
    ('SLP43 a role with no file reads regions', SCHEMA,
     'if whole_roles and not (type(role.get("file"))',
     'if False and not (type(role.get("file"))',
     _ids(SLP_V1_WHOLE, 'no-file'), SLP_TESTS),
    ('SLP44 a role that is no mapping loads', SCHEMA,
     '        where = f"{source}: role {name!r}"\n        if not isinstance(role, dict):\n            raise',
     '        where = f"{source}: role {name!r}"\n        if not isinstance(role, dict):\n            continue\n            raise',
     _ids(SLP_V1_WHOLE, 'no-mapping'), SLP_TESTS),
    ('SLP45 a close loads a role with no locator', LIFECYCLE,
     '    refuse_misspelled_roles(here.register, source=str(here.roots.registry), whole_roles=True)  # close reads regions\n',
     '',
     {SLP_NO_LOCATOR}, SLP_TESTS),
    ('SLP46 a key no step has is dropped without a word', RESUME_CONFIG,
     '    if unknown:\n',
     '    if False:\n',
     _ids(SLP_VALUE, 'key-misspelled'), SLP_TESTS),
    ('SLP47 a number passes for text', RESUME_CONFIG,
     'return value is None or type(value) is str',
     'return True',
     _ids(SLP_VALUE, 'title-number') | _ids(SLP_OUTSIDE, 'registry'), SLP_TESTS),
    ('SLP48 text passes for a flag', RESUME_CONFIG,
     'return type(value) is bool',
     'return True',
     _ids(SLP_VALUE, 'flag-text'), SLP_TESTS),
    ('SLP49 a blank count stops the summary', RESUME_CONFIG,
     'return value is None or (type(value) is int and value >= 1)',
     'return type(value) is int and value >= 1',
     _ids(SLP_BLANK, 'count', 'head'), SLP_TESTS),
    ('SLP50 a brace in a line ends in a traceback', RESUME_CONFIG,
     '    if kind == "text":\n        for line in raw',
     '    if False:\n        for line in raw',
     _ids(SLP_VALUE, 'brace-named', 'brace-open', 'brace-indexed'), SLP_TESTS),
    ('SLP51 a brace never closed ends in a traceback', RESUME_CONFIG,
     'except (KeyError, IndexError, ValueError, AttributeError, TypeError)',
     'except (KeyError, IndexError, AttributeError, TypeError)',
     _ids(SLP_VALUE, 'brace-open'), SLP_TESTS),
    ('SLP52 a kind that is a list ends in a traceback', RESUME_CONFIG,
     'if type(kind) is str and kind in STEP_KINDS',
     'if kind in STEP_KINDS',
     _ids(SLP_OUTSIDE, 'kind'), SLP_TESTS),
    ('SLP53 an index in a brace ends in a traceback', RESUME_CONFIG,
     'ValueError, AttributeError, TypeError)',
     'ValueError, AttributeError)',
     _ids(SLP_VALUE, 'brace-indexed'), SLP_TESTS),
    ('SLP54 a blank flag stops the summary', RESUME_CONFIG,
     'return value is None or _is_a_flag(value)',
     'return _is_a_flag(value)',
     _ids(SLP_BLANK, 'flag'), SLP_TESTS),
    ('SLP55 a pattern that is no expression loads', SCHEMA,
     '        _refuse_a_pattern_that_is_no_expression(locator["pattern"], where)\n',
     '        pass\n',
     _ids(SLP_ROLE, 'structural-no-regex-schema-1', 'structural-no-regex-schema-2'), SLP_TESTS),
    ('SLP56 a label that is a number loads', SCHEMA,
     'if kind != "ref_block" and not all(',
     'if False and not all(',
     _ids(SLP_ROLE, 'field-number-schema-1', 'field-number-schema-2'), SLP_TESTS),
    ('SLP57 the commands printed for such a run do not carry their flags', HANDOFF_CLI,
     '`st-handoff --abort {handle}{where.flags()}`',
     '`st-handoff --abort {handle}`',
     _ids(SLP_OLD_RUN, 'on-an-arc', 'outside-any'), SLP_TESTS),
    ('SLP58 a committed run is asked for its payload first', HANDOFF_CLI,
     '    entry = schema2.committed_entry(repos.store, handle)\n',
     '    parse(fileio.read_text(run_dir / "input.md"), schema=2)\n    entry = schema2.committed_entry(repos.store, handle)\n',
     {SLP_COMMITTED} | _ids(SLP_OLD_RUN, 'on-an-arc', 'outside-any'), SLP_TESTS),
]


def _red_goldens(workdir: Path, golden: str, target: str, by_variant: bool) -> set:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider",
         "--rootdir", str(workdir), str(workdir / "tests" / golden)],
        capture_output=True, text=True,
        cwd=workdir,  # never the caller's cwd: a mutated wrapper that uses $PWD would act on it
    )
    red = {
        line.split(" - ")[0].split("::", 1)[1]
        for line in proc.stdout.splitlines() if line.startswith("FAILED ")
    }
    # The variant filter belongs to the GOLDEN files — the ones parametrized over implementations.
    # Keying it on the mutated file instead dropped every plain test of a port file (T10's first run).
    if not by_variant:
        return red
    # Judge only the variants the mutated code runs in: a wrapper (files/) mutation reaches only
    # the wrapper variants; a port mutation reaches BOTH, since the wrapper execs the port (0.7).
    variants = ("[wrapper",) if target.startswith("files/") else ("[python", "[wrapper")
    return {test for test in red if any(v in test for v in variants)}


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
