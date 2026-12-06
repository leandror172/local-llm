"""The handoff payload under register schema 2 (session-arcs step 1.6; AB-D19 (3), AB-D20).

What changes from schema 1:

- the log-entry gains a REQUIRED `summary` slot (the entry file's frontmatter carries it);
- `current_layer` is gone — an arc's phase is an optional frontmatter `phase:`, written to `arc.yaml`;
- an ARC's entry carries no `next` (its Next lives in the arc's context, ARC-D6 item 3) while a
  no-arc entry's `next` stays required (AB-D15);
- a frontmatter key the pipeline does not consume is REFUSED, where schema 1 ignores it.

The schema-1 parser is a separate path and must not move: its controls are here too.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import pytest

from sessiontracking.handoff.payload import PayloadError, parse, validate
from sessiontracking.register import Register

BASE = "0123456789abcdef"


def _register(version: int = 2) -> Register:
    roles = {
        "current-status": {"scope": "shared", "file": "context.md", "write_mode": "replace",
                           "locator": {"type": "ref_block", "key": "current-status"}},
        "arc-status": {"scope": "arc", "file": "arcs/{arc}/context.md", "write_mode": "replace",
                       "locator": {"type": "ref_block", "key": "status"}},
        "tasks-append": {"scope": "shared", "file": "tasks.md", "write_mode": "append",
                         "locator": {"type": "ref_block", "key": "backlog"}},
        "tasks-checkoff": {"scope": "shared", "file": "tasks.md", "write_mode": "checkoff",
                           "locator": {"type": "checklist", "scope": "file"}},
    }
    return Register(roles, version=version)


def _text(*, front="session_title: Criterion 3 measured\n", slots=None, sections="") -> str:
    if slots is None:
        slots = "### summary\nOne paragraph.\n\n### what_was_done\n- measured it\n"
    return f"---\n{front}---\n## role: log-entry\n\n{slots}\n{sections}"


ARC, NO_ARC = "oficina-p3", None
NEXT = "\n### next\n- then the report\n"


def _errors(text: str, *, arc=ARC, amend=False) -> list:
    return validate(parse(text, schema=2), _register(), amend=amend, arc=arc)


# ---- parsing -----------------------------------------------------------------------------------

def test_a_schema_2_payload_is_parsed_into_its_title_phase_slots_and_blocks():
    payload = parse(_text(
        front="session_title: Criterion 3 measured\nphase: P3 — criterion 3\ncheckoffs: [P3-7, T-142]\n",
        slots=("### summary\nFirst line: with a colon.\n# not a heading\n\nSecond paragraph.\n\n"
               "### context\nWhy now.\n\n### what_was_done\n- measured it\n- wrote it up\n\n"
               "### decisions\n- chose x\n\n### gotchas\n- watch z\n"),
        sections=f"## role: arc-status base: {BASE}\nnew status\n",
    ), schema=2)

    assert payload.session_title == "Criterion 3 measured"
    assert payload.phase == "P3 — criterion 3"
    assert payload.checkoffs == ["P3-7", "T-142"]
    assert payload.entry.summary == "First line: with a colon.\n# not a heading\n\nSecond paragraph."
    assert payload.entry.context == "Why now."
    assert payload.entry.what_was_done == ["measured it", "wrote it up"]
    assert payload.entry.decisions == ["chose x"]
    assert payload.entry.next == []
    assert payload.entry.gotchas == ["watch z"]
    assert payload.blocks == {"arc-status": "new status"}
    assert payload.bases == {"arc-status": BASE}
    assert payload.log_entry is None            # the schema-1 slots object: not this path's


def test_a_payload_with_no_phase_has_none():
    assert parse(_text(), schema=2).phase is None
    assert parse(_text(front="session_title: T\nphase:\n"), schema=2).phase is None


@pytest.mark.parametrize("front, names", [
    ("session_title: T\ncurrent_layer: Layer 5\n", "current_layer"),
    ("session_title: T\nsesion_title: typo\n", "sesion_title"),
    ("session_title: T\narc: oficina-p3\n", "arc"),
    ("session_title: T\na line with no colon\n", "a line with no colon"),
], ids=["current_layer", "typo", "arc", "no-colon"])
def test_a_frontmatter_line_schema_2_does_not_consume_is_refused(front, names):
    """Schema 1 skips such a line; a key nothing reads is a value silently dropped."""
    with pytest.raises(PayloadError, match=names):
        parse(_text(front=front), schema=2)


def test_current_layer_is_told_where_it_went():
    with pytest.raises(PayloadError, match="phase:"):
        parse(_text(front="session_title: T\ncurrent_layer: Layer 5\n"), schema=2)


def test_the_arc_is_told_it_is_a_flag():
    """AB-D19 (1): the arc is named once, by `--arc` — never spelled a second way in the payload."""
    with pytest.raises(PayloadError, match="--arc"):
        parse(_text(front="session_title: T\narc: oficina-p3\n"), schema=2)


def test_an_unknown_slot_is_refused_and_summary_is_listed_as_valid():
    with pytest.raises(PayloadError, match="summary"):
        parse(_text(slots="### summary\nS\n\n### what_was_done\n- a\n\n### sumary\ntypo\n"), schema=2)


def test_the_old_free_form_entry_is_still_refused():
    with pytest.raises(PayloadError, match="renders the heading"):
        parse(_text(slots="## 2026-12-06 - Session 146: T\n\n### summary\nS\n"), schema=2)


# ---- schema 1 does not move --------------------------------------------------------------------

V1 = ("---\nsession_title: T\ncurrent_layer: Layer\nsesion_title: an ignored typo\n---\n"
      "## role: log-entry\n\n### what_was_done\n- worked\n\n### next\n- more\n")


def test_schema_1_is_the_default_and_parses_as_it_did():
    payload = parse(V1)
    assert payload == parse(V1, schema=1)
    assert (payload.session_title, payload.current_layer) == ("T", "Layer")
    assert payload.log_entry.what_was_done == ["worked"] and payload.log_entry.next == ["more"]
    assert payload.entry is None and payload.phase is None


def test_schema_1_still_has_no_summary_slot():
    with pytest.raises(PayloadError, match="unknown log-entry slot: 'summary'"):
        parse(V1 + "\n### summary\nS\n")


def test_schema_1_still_refuses_an_entry_without_next_at_parse():
    with pytest.raises(PayloadError, match="non-empty 'next' slot"):
        parse("---\nsession_title: T\ncurrent_layer: L\n---\n## role: log-entry\n\n### what_was_done\n- a\n")


def test_an_unknown_schema_is_refused_not_guessed():
    with pytest.raises(ValueError, match="3"):
        parse(V1, schema=3)


# ---- validation: the entry ---------------------------------------------------------------------

def test_an_arc_payload_with_a_summary_and_no_next_is_valid():
    assert _errors(_text()) == []


def test_a_no_arc_payload_with_a_summary_and_a_next_is_valid():
    assert _errors(_text(slots="### summary\nS\n\n### what_was_done\n- a\n" + NEXT), arc=NO_ARC) == []


def test_every_schema_2_handoff_writes_an_entry():
    """Schema 1 allows a handoff with no log-entry (a header bump alone); the entry IS the handoff."""
    errors = validate(parse("---\nsession_title: T\n---\n## role: current-status base: %s\nx\n" % BASE,
                            schema=2), _register(), arc=ARC)
    assert len(errors) == 1 and "log-entry" in errors[0]


@pytest.mark.parametrize("slots, names", [
    ("### what_was_done\n- a\n", "summary"),
    ("### summary\n   \n\n### what_was_done\n- a\n", "summary"),
    ("### summary\nS\n", "what_was_done"),
], ids=["no-summary", "blank-summary", "no-what_was_done"])
def test_a_required_slot_that_is_missing_is_named(slots, names):
    errors = _errors(_text(slots=slots))
    assert len(errors) == 1 and names in errors[0]


def test_an_arcs_entry_may_not_carry_a_next():
    """ARC-D6 item 3: written in the entry AND in the arc's context, resume printed it twice."""
    errors = _errors(_text(slots="### summary\nS\n\n### what_was_done\n- a\n" + NEXT))
    assert len(errors) == 1
    assert "next" in errors[0] and "oficina-p3" in errors[0] and "context" in errors[0]


def test_a_no_arc_entry_must_carry_its_next():
    """AB-D15: outside an arc there is no context to hold it — the entry is its only home."""
    errors = _errors(_text(), arc=NO_ARC)
    assert len(errors) == 1 and "next" in errors[0]


def test_the_title_is_required_because_it_names_the_entry():
    errors = _errors(_text(front="session_title:\n"))
    assert len(errors) == 1 and "session_title" in errors[0]


# ---- validation: phase, roles, bases, amend ----------------------------------------------------

def test_a_phase_updates_an_arc_and_is_refused_outside_one():
    with_phase = "session_title: T\nphase: P3 — criterion 3\n"
    assert _errors(_text(front=with_phase)) == []
    errors = _errors(_text(front=with_phase, slots="### summary\nS\n\n### what_was_done\n- a\n" + NEXT),
                     arc=NO_ARC)
    assert len(errors) == 1 and "phase" in errors[0] and "--arc" in errors[0]


def test_an_arc_scoped_role_needs_an_arc():
    block = f"## role: arc-status base: {BASE}\nnew status\n"
    assert _errors(_text(sections=block)) == []
    errors = _errors(_text(slots="### summary\nS\n\n### what_was_done\n- a\n" + NEXT, sections=block),
                     arc=NO_ARC)
    assert len(errors) == 1 and "arc-status" in errors[0] and "--arc" in errors[0]


def test_a_shared_role_is_fine_with_or_without_an_arc():
    block = f"## role: current-status base: {BASE}\nnew status\n"
    assert _errors(_text(sections=block)) == []
    assert _errors(_text(slots="### summary\nS\n\n### what_was_done\n- a\n" + NEXT, sections=block),
                   arc=NO_ARC) == []


def test_schema_2_still_demands_a_base_and_still_knows_its_roles():
    errors = _errors(_text(sections="## role: arc-status\nno base\n## role: nowhere\nx\n"))
    assert len(errors) == 2
    assert any("unknown role: nowhere" in e for e in errors)
    assert any("arc-status" in e and "base" in e for e in errors)


def test_a_base_on_the_entry_is_refused():
    """The entry is a new file: there is no region for a base to vouch for. Under schema 2 the
    register has no log-entry role, so nothing else would look at it."""
    text = _text().replace("## role: log-entry\n", f"## role: log-entry base: {BASE}\n")
    errors = _errors(text)
    assert len(errors) == 1 and "log-entry" in errors[0] and "base" in errors[0]


def test_amend_is_not_available_under_schema_2_yet():
    """Fail closed (AB-D19): what an amend adds to — an entry, or tasks — is step 1.7's."""
    text = "---\n---\n## role: tasks-append\n- [ ] (P3-9) later\n"
    errors = validate(parse(text, schema=2), _register(), amend=True, arc=ARC)
    assert len(errors) == 1 and "amend" in errors[0] and "1.7" in errors[0]


def test_validation_follows_the_registers_schema_not_the_payloads():
    """A payload parsed as schema 2 but validated against a schema-1 register is a tool bug, and
    must not pass as either."""
    with pytest.raises(ValueError, match="schema"):
        validate(parse(_text(), schema=2), _register(version=1), arc=None)
