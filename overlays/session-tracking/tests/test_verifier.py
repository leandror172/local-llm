"""Contract tests for F4 Verifier (session-handoff pipeline, Scope A).

F4 is the trust boundary. Given the original text, the modified text, and the
list of edits that were *intended* (each = a Region from F1 + the authored
content), it independently re-derives what the modified text must be and asserts
byte-exact equality. This proves two things at once:
  - every byte OUTSIDE the edited regions is identical to the original, and
  - each edited region holds exactly the intended content.
It also asserts the ref-marker multiset is preserved, and refuses to verify
overlapping edit regions. Any violation raises VerifyError.

F4 does NOT call apply() — it re-derives segments itself, so an orchestration
bug (a skipped edit, a corrupted neighbouring byte) is caught.

API under test:
    from sessiontracking.handoff.verifier import verify, VerifyError
    from sessiontracking.register.locator import Region, locate
    from sessiontracking.handoff.applier import apply
    verify(original: str, modified: str, edits: list[tuple[Region, str]]) -> None
        # returns None on success, raises VerifyError on any violation

Per-mode segment F4 expects in each region's span after edit:
    replace / nomodel : content
    prepend           : content + region.interior
    append            : region.interior + content
    checkoff          : region.interior with the first "[ ]" flipped to "[x]"
"""

import pytest

from sessiontracking.handoff.verifier import verify, VerifyError
from sessiontracking.register.locator import MARKER_PREFIXES, Region, locate
from sessiontracking.handoff.applier import apply


# --- role fixtures (mirror registry.yaml shapes) ---------------------------- #

ROLE_REPLACE = {"locator": {"type": "ref_block", "key": "current-status"},
                "write_mode": "replace"}
ROLE_STRUCT_PREPEND = {"locator": {"type": "structural", "pattern": "^---$",
                                   "occurrence": 1, "position": "after"},
                       "write_mode": "prepend"}
ROLE_CHECK = {"locator": {"type": "checklist", "scope": "file"},
              "write_mode": "checkoff"}
ROLE_FIELD = {"locator": {"type": "field", "label": "Current Session"},
              "write_mode": "nomodel"}


def _ref_doc(key, interior):
    return f"PRE\n<!-- ref:{key} -->\n{interior}<!-- /ref:{key} -->\nPOST\n"


def _apply_all(text, edits):
    """Build a 'good' modified text by applying edits right-to-left."""
    for region, content in sorted(edits, key=lambda e: e[0].start, reverse=True):
        text = apply(text, region, content)
    return text


# --- passing cases ---------------------------------------------------------- #

def test_verify_passes_for_single_replace():
    original = _ref_doc("current-status", "OLD\n")
    region = locate(ROLE_REPLACE, original)
    edits = [(region, "NEW\n")]
    modified = _apply_all(original, edits)
    verify(original, modified, edits)  # no raise


def test_verify_passes_for_multiple_replaces_in_one_text():
    original = (_ref_doc("current-status", "A\n")
                + "<!-- ref:active-decisions -->\nB\n<!-- /ref:active-decisions -->\n")
    r1 = locate(ROLE_REPLACE, original)
    r2 = locate({"locator": {"type": "ref_block", "key": "active-decisions"},
                 "write_mode": "replace"}, original)
    edits = [(r1, "AA\n"), (r2, "BB\n")]
    modified = _apply_all(original, edits)
    verify(original, modified, edits)  # offsets shift; verify still passes


def test_verify_passes_for_structural_prepend_insertion():
    original = "# Header\n\n---\n## Session 82\n"
    region = locate(ROLE_STRUCT_PREPEND, original)
    edits = [(region, "## Session 83\n")]
    modified = _apply_all(original, edits)
    verify(original, modified, edits)


def test_verify_passes_for_checkoff():
    original = "- [ ] (T-04) a\n- [ ] (T-05) b\n"
    region = locate(ROLE_CHECK, original, task_id="T-05")
    edits = [(region, "")]
    modified = _apply_all(original, edits)
    verify(original, modified, edits)


def test_verify_passes_for_field_value_bump():
    # nomodel field is treated as a value replace for verification purposes
    original = "**Current Session:** old value\n"
    region = locate(ROLE_FIELD, original)
    new_value = "2026-06-04 — Session 83"
    modified = original[:region.start] + new_value + original[region.end:]
    verify(original, modified, [(region, new_value)])


# --- failing cases (must raise VerifyError) --------------------------------- #

def test_verify_raises_when_bytes_outside_regions_change():
    original = _ref_doc("current-status", "OLD\n")
    region = locate(ROLE_REPLACE, original)
    edits = [(region, "NEW\n")]
    modified = _apply_all(original, edits).replace("POST", "PWND")  # outside tamper
    with pytest.raises(VerifyError):
        verify(original, modified, edits)


def test_verify_raises_when_a_ref_marker_is_dropped():
    original = _ref_doc("current-status", "OLD\n")
    region = locate(ROLE_REPLACE, original)
    edits = [(region, "NEW\n")]
    modified = _apply_all(original, edits).replace("<!-- /ref:current-status -->", "")
    with pytest.raises(VerifyError):
        verify(original, modified, edits)


# --- the marker invariant counts arc: markers too (step 1.3; ARC-D7) -------- #
#
# `test_verify_raises_when_a_ref_marker_is_dropped` above deletes the marker from `modified`, so
# the BYTE comparison fires and the marker check is never reached — it stays green with that
# check removed. A marker reaches the check only when it travels INSIDE the edit: the applier
# and the verifier then agree byte for byte, and the multiset is the one thing left to object.

ROLE_ARC = {"scope": "arc", "file": "arcs/P3/context.md",
            "locator": {"type": "ref_block", "key": "status"}, "write_mode": "replace"}
ROLE_ARC_OUTER = {"scope": "arc", "file": "arcs/P3/context.md",
                  "locator": {"type": "ref_block", "key": "context"}, "write_mode": "replace"}
ROLE_SHARED = {"scope": "shared", "file": "context.md",
               "locator": {"type": "ref_block", "key": "status"}, "write_mode": "replace"}


def _arc_doc(interior, key="status"):
    return f"PRE\n<!-- arc:{key} -->\n{interior}<!-- /arc:{key} -->\nPOST\n"


def _marker_refusal(original, role, content):
    """Apply `content` to `role`'s block — the modified text is exactly what the applier makes —
    and return the VerifyError the marker invariant raises."""
    region = locate(role, original)
    edits = [(region, content)]
    modified = _apply_all(original, edits)
    with pytest.raises(VerifyError) as exc:
        verify(original, modified, edits)
    assert "marker set changed" in str(exc.value)   # the CAUSE: not the byte check, not overlap
    return str(exc.value)


def test_verify_passes_for_an_arc_block_replace():
    """The control for the controls below: an ordinary arc edit is not refused."""
    original = _arc_doc("OLD\n")
    region = locate(ROLE_ARC, original)
    edits = [(region, "NEW\n")]
    verify(original, _apply_all(original, edits), edits)  # no raise


@pytest.mark.parametrize("marker", ["<!-- arc:status -->", "<!-- /arc:status -->"],
                         ids=["open", "close"])
def test_a_payload_that_duplicates_an_arc_marker_is_rejected(marker):
    message = _marker_refusal(_arc_doc("OLD\n"), ROLE_ARC, f"NEW\n{marker}\n")
    assert f"gained=['{marker}']" in message   # a duplicate is a gain: say which marker
    assert "lost=[]" in message


def test_a_payload_that_drops_an_arc_marker_is_rejected():
    """Replacing an outer block whose interior holds a whole arc block erases both of the inner
    block's markers."""
    original = _arc_doc(_arc_doc("INNER\n", key="status"), key="context")
    message = _marker_refusal(original, ROLE_ARC_OUTER, "flattened\n")
    assert "lost=['<!-- /arc:status -->', '<!-- arc:status -->']" in message
    assert "gained=[]" in message


@pytest.mark.parametrize("marker", ["<!-- arc:next -->", "<!-- /arc:next -->"],
                         ids=["open", "close"])
def test_a_payload_that_adds_an_arc_marker_to_a_shared_block_is_rejected(marker):
    """Every file is counted for every prefix — the verifier is not told a role's scope."""
    original = _ref_doc("status", "OLD\n")
    assert f"gained=['{marker}']" in _marker_refusal(original, ROLE_SHARED, f"NEW\n{marker}\n")


@pytest.mark.parametrize("prefix", MARKER_PREFIXES)
@pytest.mark.parametrize("slash", ["", "/"], ids=["open", "close"])
def test_every_prefix_the_locator_can_find_is_counted(prefix, slash):
    """Over the locator's OWN tuple: a prefix added there is counted here, or this goes red."""
    marker = f"<!-- {slash}{prefix}:anything -->"
    message = _marker_refusal(_arc_doc("OLD\n"), ROLE_ARC, f"NEW\n{marker}\n")
    assert f"gained=['{marker}']" in message


def test_a_payload_that_duplicates_a_ref_marker_names_it():
    """`lost` / `gained` were SET differences, so a duplicated marker was refused with
    `lost=[] gained=[]` — a refusal that named nothing."""
    message = _marker_refusal(_ref_doc("status", "OLD\n"), ROLE_SHARED,
                              "NEW\n<!-- ref:status -->\n")
    assert "gained=['<!-- ref:status -->']" in message


@pytest.mark.parametrize("comment", [
    "<!-- note: not a marker -->", "<!-- overlay:session-tracking v12 -->",
    "<!-- arcade:status -->", "<!-- xref:status -->", "<!-- arc -->", "<!--arc:status-->",
], ids=["plain", "overlay-version", "longer-prefix", "prefix-inside-a-word", "no-colon", "unspaced"])
def test_a_comment_that_is_not_a_block_marker_is_not_counted(comment):
    """The invariant is about OUR block markers, in the one spelling the locator finds. A payload
    may add any other HTML comment."""
    original = _arc_doc("OLD\n")
    region = locate(ROLE_ARC, original)
    edits = [(region, f"NEW\n{comment}\n")]
    verify(original, _apply_all(original, edits), edits)  # no raise


def test_verify_raises_on_overlapping_regions():
    original = "0123456789abcdef"
    r1 = Region(kind="ref_block", mode="replace", start=0, end=10, interior=original[0:10])
    r2 = Region(kind="ref_block", mode="replace", start=5, end=15, interior=original[5:15])
    with pytest.raises(VerifyError):
        verify(original, original, [(r1, "x"), (r2, "y")])


# --- T-57 regression: tasks-append + tasks-checkoff in same ref block -------- #

def test_append_and_checkoff_in_same_block_do_not_overlap():
    """Regression for T-57: append (inserts at block end) and checkoff (flips 3 bytes)
    must not raise a false VerifyError even when their raw region spans overlap."""
    original = (
        "<!-- ref:deferred-infra -->\n"
        "- [ ] (T-10) existing task\n"
        "<!-- /ref:deferred-infra -->"
    )
    open_marker = "<!-- ref:deferred-infra -->\n"
    close_marker = "<!-- /ref:deferred-infra -->"
    block_start = len(open_marker)
    block_end = original.index(close_marker)
    line_start = original.index("- [ ] (T-10) existing task\n", block_start)
    line_end = line_start + len("- [ ] (T-10) existing task\n")

    append_region = Region(kind="ref_block", mode="append",
                           start=block_start, end=block_end,
                           interior=original[block_start:block_end])
    checkoff_region = Region(kind="checklist", mode="checkoff",
                             start=line_start, end=line_end,
                             interior=original[line_start:line_end])
    edits = [(append_region, "- [ ] (T-11) new task\n"), (checkoff_region, "")]
    modified = _apply_all(original, edits)
    verify(original, modified, edits)  # must not raise


# --- T-57 strict regression: append.start < checkoff.start (non-vacuous) ----- #

def test_append_region_enclosing_checkoff_verifies():
    # Realistic ref_block tasks.md fragment. The append region's interior begins at
    # "## Deferred" (right after the open marker); the T-02 line is a LATER line, so
    # append.start < checkoff.start — which is what makes the bug reproduce.
    original = (
        "<!-- ref:deferred-infra -->\n"
        "## Deferred\n"
        "- [ ] (T-02) wire up retry\n"
        "- [ ] (T-03) cache headers\n"
        "<!-- /ref:deferred-infra -->\n"
    )
    interior_start = original.index("## Deferred")        # after the open-marker line
    interior_end = original.index("<!-- /ref:deferred-infra -->")
    append_region = Region(
        kind="ref_block", mode="append",
        start=interior_start, end=interior_end,
        interior=original[interior_start:interior_end],
        role="tasks-append", target="deferred-infra", file=".claude/tasks.md",
    )
    co_start = original.index("- [ ] (T-02)")             # strictly > interior_start
    co_end = original.index("\n", co_start) + 1
    checkoff_region = Region(
        kind="checklist", mode="checkoff",
        start=co_start, end=co_end,
        interior=original[co_start:co_end],
        role="tasks-checkoff", target="T-02", file=".claude/tasks.md",
    )
    assert append_region.start < checkoff_region.start    # guard: bug only reproduces here

    append_content = "- [ ] (T-04) new task\n"
    # What applier+checkoff actually produce: checkoff flips T-02, append inserts at region.end.
    flipped = original.replace("- [ ] (T-02)", "- [x] (T-02)", 1)
    modified = flipped[:append_region.end] + append_content + flipped[append_region.end:]

    edits = [(append_region, append_content), (checkoff_region, "")]
    verify(original, modified, edits)   # must NOT raise (after Step 1.2)
