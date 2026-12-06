"""Contract tests for F1 Locator (session-handoff pipeline, Scope A).

The Locator resolves a register role + file text into a single Region describing
WHERE and HOW the pipeline may write. It performs an exactly-one-match self-check:
ambiguity or absence raises LocatorError (the orchestrator falls back to Claude).

Pure functions only: no file I/O, no YAML. The caller parses registry.yaml and
passes the role dict in; tests construct role dicts inline — except ONE, the seam
with the register schema, which loads a written v2 register on purpose.
"""

import pytest

from sessiontracking.register.locator import (
    MARKER_PREFIXES, LocatorError, Region, locate, marker_prefix,
)
from sessiontracking.register.registry_io import load_register
from sessiontracking.register.schema import instantiate


# --------------------------------------------------------------------------- #
# ref_block: span between <!-- ref:KEY --> and <!-- /ref:KEY -->
# --------------------------------------------------------------------------- #

REF_ROLE = {"locator": {"type": "ref_block", "key": "current-status"},
            "write_mode": "replace"}


def _ref_doc(interior):
    return (
        "# Heading\n\n"
        "<!-- ref:current-status -->\n"
        f"{interior}"
        "<!-- /ref:current-status -->\n"
        "trailing\n"
    )


def test_ref_block_returns_interior_between_markers():
    text = _ref_doc("OLD LINE 1\nOLD LINE 2\n")
    r = locate(REF_ROLE, text)
    assert isinstance(r, Region)
    assert r.kind == "ref_block"
    assert r.mode == "replace"
    assert r.interior == "OLD LINE 1\nOLD LINE 2\n"
    # bounds isolate exactly the interior; markers are outside the region
    assert text[r.start:r.end] == r.interior
    assert text[:r.start].endswith("<!-- ref:current-status -->\n")
    assert text[r.end:].startswith("<!-- /ref:current-status -->")


def test_ref_block_empty_interior():
    text = _ref_doc("")
    r = locate(REF_ROLE, text)
    assert r.interior == ""
    assert text[r.start:r.end] == ""


def test_ref_block_missing_open_marker_raises():
    text = "no markers here\n"
    with pytest.raises(LocatorError):
        locate(REF_ROLE, text)


def test_ref_block_missing_close_marker_raises():
    text = "<!-- ref:current-status -->\nbody\n"
    with pytest.raises(LocatorError):
        locate(REF_ROLE, text)


def test_ref_block_duplicate_open_marker_raises():
    text = _ref_doc("a\n") + _ref_doc("b\n")
    with pytest.raises(LocatorError):
        locate(REF_ROLE, text)


# --------------------------------------------------------------------------- #
# ref_block under an arc-scoped role: <!-- arc:KEY --> ... <!-- /arc:KEY -->
# (session-arcs step 1.3; ARC-D7, AB-D16 — the prefix follows the role's scope)
# --------------------------------------------------------------------------- #

ARC_ROLE = {"scope": "arc", "file": "arcs/P3/context.md",
            "locator": {"type": "ref_block", "key": "status"}, "write_mode": "replace"}
SHARED_ROLE = {"scope": "shared", "file": "context.md",
               "locator": {"type": "ref_block", "key": "status"}, "write_mode": "replace"}
#: A schema-1 role: no scope at all.
UNSCOPED_ROLE = {"file": ".claude/session-context.md",
                 "locator": {"type": "ref_block", "key": "status"}, "write_mode": "replace"}


def _block(prefix, interior, key="status"):
    return f"<!-- {prefix}:{key} -->\n{interior}<!-- /{prefix}:{key} -->\n"


def test_an_arc_scoped_role_is_found_by_arc_markers():
    text = "# Arc\n\n" + _block("arc", "OPEN\nline 2\n") + "trailing\n"
    r = locate(ARC_ROLE, text)
    assert r.kind == "ref_block"          # one locator type, two prefixes (ARC-D7 (b′))
    assert r.mode == "replace"
    assert r.interior == "OPEN\nline 2\n"
    assert text[r.start:r.end] == r.interior
    assert text[:r.start].endswith("<!-- arc:status -->\n")
    assert text[r.end:].startswith("<!-- /arc:status -->")


def test_an_arc_scoped_role_does_not_see_a_ref_block():
    """The ref: block with the same key is somebody else's — ref-indexing's namespace."""
    with pytest.raises(LocatorError):
        locate(ARC_ROLE, _block("ref", "body\n"))


@pytest.mark.parametrize("role", [SHARED_ROLE, UNSCOPED_ROLE], ids=["shared", "schema-1"])
def test_a_role_that_is_not_arc_scoped_keeps_ref_markers(role):
    text = _block("ref", "body\n")
    assert locate(role, text).interior == "body\n"
    with pytest.raises(LocatorError):
        locate(role, _block("arc", "body\n"))


def test_one_key_under_both_prefixes_is_two_blocks():
    """`status` as a ref: block and as an arc: block in one text: each role gets its own, and
    neither counts the other's markers as a duplicate of its own."""
    text = _block("ref", "SHARED\n") + "between\n" + _block("arc", "ARC\n")
    assert locate(ARC_ROLE, text).interior == "ARC\n"
    assert locate(SHARED_ROLE, text).interior == "SHARED\n"
    assert locate(UNSCOPED_ROLE, text).interior == "SHARED\n"


@pytest.mark.parametrize("which", ["open", "close"])
def test_a_duplicated_arc_marker_is_refused(which):
    extra = "<!-- arc:status -->\n" if which == "open" else "<!-- /arc:status -->\n"
    with pytest.raises(LocatorError) as exc:
        locate(ARC_ROLE, _block("arc", "a\n") + extra)
    assert "duplicated" in str(exc.value)
    assert exc.value.kind == "payload"


@pytest.mark.parametrize("text", ["nothing here\n", "<!-- arc:status -->\nbody\n",
                                  "body\n<!-- /arc:status -->\n"],
                         ids=["neither", "open-only", "close-only"])
def test_a_missing_arc_marker_is_refused(text):
    with pytest.raises(LocatorError) as exc:
        locate(ARC_ROLE, text)
    assert "not found" in str(exc.value)
    assert exc.value.kind == "payload"


@pytest.mark.parametrize("text", ["nothing here\n", _block("arc", "a\n") + _block("arc", "b\n")],
                         ids=["not-found", "duplicated"])
def test_an_arc_refusal_names_the_marker_it_looked_for(text):
    """Someone reading the refusal greps for the marker it prints — it must be the arc: one."""
    with pytest.raises(LocatorError) as exc:
        locate(ARC_ROLE, text)
    message = str(exc.value)
    assert "arc block <!-- arc:status -->" in message
    assert "arcs/P3/context.md" in message
    assert "ref:" not in message


def test_a_ref_refusal_reads_as_it_did_in_v11():
    with pytest.raises(LocatorError) as exc:
        locate(REF_ROLE, "no markers here\n")
    assert str(exc.value) == (
        "ref block <!-- ref:current-status --> not found in <file> "
        "(open found=False, close found=False). "
        "Check the marker exists and is spelled exactly.")
    with pytest.raises(LocatorError) as exc:
        locate(REF_ROLE, _ref_doc("a\n") + _ref_doc("b\n"))
    assert str(exc.value) == (
        "ref block <!-- ref:current-status --> duplicated in <file>: "
        "found 2 open markers and 2 close markers. "
        "Each key should appear exactly once.")


@pytest.mark.parametrize("role", [ARC_ROLE, SHARED_ROLE, UNSCOPED_ROLE],
                         ids=["arc", "shared", "schema-1"])
def test_every_prefix_the_locator_can_use_is_one_the_verifier_counts(role):
    """`MARKER_PREFIXES` is what the verifier's marker invariant is built from. A prefix the
    locator can reach and the verifier does not count is ARC-D7's trap: a block that can be
    edited and is not guarded."""
    assert marker_prefix(role) in MARKER_PREFIXES


def test_a_role_from_a_written_v2_register_is_located_by_its_scope(tmp_path):
    """The seam between step 1.2 and step 1.3, from hand-written TEXT: the register is loaded and
    one arc instantiated, and the role dict that comes out still says which markers are its own.
    Two roles, ONE key, so only the scope can tell them apart."""
    path = tmp_path / "registry.yaml"
    path.write_text(
        "version: 2\n"
        "roles:\n"
        "  arc-status:\n"
        "    scope: arc\n"
        "    file: arcs/{arc}/context.md\n"
        "    locator: {type: ref_block, key: status}\n"
        "    write_mode: replace\n"
        "  project-status:\n"
        "    scope: shared\n"
        "    file: context.md\n"
        "    locator: {type: ref_block, key: status}\n"
        "    write_mode: replace\n",
        encoding="utf-8")
    register = instantiate(load_register(path, schemas=(1, 2)), "oficina-p3")
    text = _block("ref", "PROJECT\n") + _block("arc", "ARC\n")

    assert register["arc-status"]["file"] == "arcs/oficina-p3/context.md"
    assert locate(register["arc-status"], text).interior == "ARC\n"
    assert locate(register["project-status"], text).interior == "PROJECT\n"


# --------------------------------------------------------------------------- #
# field: a single "**Label:** value" header line
# --------------------------------------------------------------------------- #

FIELD_ROLE = {"locator": {"type": "field", "label": "Current Session"},
              "write_mode": "nomodel"}


def test_field_returns_value_after_label():
    text = ("# Session Log\n\n"
            "**Current Layer:** LTG\n"
            "**Current Session:** 2026-06-02 — Session 82\n"
            "**Previous logs:** a, b\n")
    r = locate(FIELD_ROLE, text)
    assert r.kind == "field"
    assert r.mode == "nomodel"
    assert r.interior == "2026-06-02 — Session 82"
    assert text[r.start:r.end] == r.interior


def test_field_missing_raises():
    text = "**Other:** x\n"
    with pytest.raises(LocatorError):
        locate(FIELD_ROLE, text)


def test_field_duplicate_raises():
    text = "**Current Session:** one\n**Current Session:** two\n"
    with pytest.raises(LocatorError):
        locate(FIELD_ROLE, text)


# --------------------------------------------------------------------------- #
# structural: insertion anchor at the Nth occurrence of a line pattern
# --------------------------------------------------------------------------- #

LOG_ROLE = {"locator": {"type": "structural", "pattern": "^---$",
                        "occurrence": 1, "position": "after"},
            "write_mode": "prepend"}


def test_structural_insertion_anchor_is_zero_width_after_first_rule():
    text = ("# Header\n\n"
            "---\n"
            "## Session 82\n"
            "---\n"
            "## Session 81\n")
    r = locate(LOG_ROLE, text)
    assert r.kind == "structural"
    assert r.mode == "prepend"
    assert r.start == r.end          # zero-width insertion point
    assert r.interior == ""
    # insertion lands immediately after the FIRST '---\n', before '## Session 82'
    assert text[:r.start].endswith("---\n")
    assert text[r.start:].startswith("## Session 82")


def test_structural_position_before():
    role = {"locator": {"type": "structural", "pattern": "^---$",
                        "occurrence": 1, "position": "before"},
            "write_mode": "prepend"}
    text = "# Header\n\n---\nbody\n"
    r = locate(role, text)
    assert r.start == r.end
    assert text[r.start:].startswith("---\n")


def test_structural_occurrence_out_of_range_raises():
    role = {"locator": {"type": "structural", "pattern": "^---$",
                        "occurrence": 5, "position": "after"},
            "write_mode": "prepend"}
    text = "---\nonly one rule\n"
    with pytest.raises(LocatorError):
        locate(role, text)


# --------------------------------------------------------------------------- #
# checklist: a unique open task line matched by id (for check-off)
# --------------------------------------------------------------------------- #

CHECK_ROLE = {"locator": {"type": "checklist", "scope": "file"},
              "write_mode": "checkoff"}


def test_checklist_matches_open_task_by_id():
    text = ("- [ ] (T-04) **B2.3 F4 Verifier** — gate\n"
            "- [ ] (T-05) **B3.1 F5 mechanics** — bumps\n"
            "- [x] (T-06) **B3.2** — done already\n")
    r = locate(CHECK_ROLE, text, task_id="T-05")
    assert r.kind == "checklist"
    assert r.mode == "checkoff"
    assert "(T-05)" in r.interior
    assert r.interior.startswith("- [ ] (T-05)")
    assert text[r.start:r.end] == r.interior


def test_checklist_id_not_found_raises():
    text = "- [ ] (T-01) a\n"
    with pytest.raises(LocatorError):
        locate(CHECK_ROLE, text, task_id="T-99")


def test_checklist_already_checked_is_not_a_match():
    # id exists only as a completed task -> no OPEN task to check off -> error
    text = "- [x] (T-05) done\n"
    with pytest.raises(LocatorError):
        locate(CHECK_ROLE, text, task_id="T-05")


def test_checklist_duplicate_open_id_raises():
    text = "- [ ] (T-05) a\n- [ ] (T-05) b\n"
    with pytest.raises(LocatorError):
        locate(CHECK_ROLE, text, task_id="T-05")


def test_checklist_bold_id_format():
    text = ("- [ ] **5.R1** TF-IDF retrieval layer\n"
            "- [ ] **5.R2** Embedding retrieval layer\n")
    r = locate(CHECK_ROLE, text, task_id="5.R1")
    assert "5.R1" in r.interior
    assert r.interior.startswith("- [ ] **5.R1**")


def test_checklist_bare_numeric_id():
    text = ("- [x] 1.0 — Protocol definitions\n"
            "- [ ] 1.0a — variant task\n"
            "- [ ] 3.1 — CLI wrapper\n")
    r = locate(CHECK_ROLE, text, task_id="3.1")
    assert "3.1" in r.interior
    assert r.interior.startswith("- [ ] 3.1")


def test_checklist_prefix_dash_id():
    text = ("- [x] **RUI-1** review command\n"
            "- [ ] **RUI-4** emit full 3-level path\n")
    r = locate(CHECK_ROLE, text, task_id="RUI-4")
    assert "RUI-4" in r.interior


def test_checklist_word_boundary_no_substring_match():
    # T-1 must not match the T-10 line
    text = ("- [ ] (T-10) **task ten**\n"
            "- [ ] (T-1) **task one**\n")
    r = locate(CHECK_ROLE, text, task_id="T-1")
    assert r.interior.startswith("- [ ] (T-1) ")
    assert "T-10" not in r.interior


def test_checklist_id_in_description_of_other_task_not_matched():
    # T-01 appears in the description of T-02, but T-01 itself is checked off.
    # Only unchecked lines enter the candidate set, so no false match.
    text = ("- [x] (T-01) **first task**\n"
            "- [ ] (T-02) **second task** — blocked on T-01\n")
    with pytest.raises(LocatorError):
        locate(CHECK_ROLE, text, task_id="T-01")
