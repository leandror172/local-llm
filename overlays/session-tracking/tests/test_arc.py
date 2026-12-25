# test_arc.py — one tracking arc's metadata, arc.yaml (session-arcs step 1.1; ARC-D8, ARC-D13, AB-D14).
#
# Pins the key format (ARC-D13) at both length edges and against the characters str.isupper() and
# str.isalnum() accept but ASCII does not; the fields AB-D14 decided (no `worktree`, an optional
# `title`); and YAML's implicit typing — unquoted, `NO` loads as False, `0123` as 83, and
# `2026-13-01` raises ValueError from inside safe_load — so a hand edit that changes a value's type
# is refused with advice to quote it, while everything this module writes reads back equal.
# Every guard with a case where it fires.
#
# No ArcMeta is built at module level: constructing one validates it, and a stub that raises there
# would turn every test into a collection error instead of a failure.

import dataclasses
import re
from datetime import date, datetime

import pytest

from sessiontracking import fileio
from sessiontracking.arc import (
    REQUIRED, ArcError, ArcMeta, dump_arc, load_arc, parse_arc, validate_key, write_arc,
)

HEAD = "4bc7080" + "0" * 33
BRANCH = "feat/p3-d10-freeze"
MINIMAL = f"key: P3\nstatus: open\nbranch: {BRANCH}\ncreated: 2026-12-03\n"
FULL_TEXT = (
    "key: P3\n"
    "title: oficina P3 — context assembly\n"
    "status: open\n"
    f"branch: {BRANCH}\n"
    "created: 2026-12-03\n"
    "phase: criterion 3\n"
    f"last_handoff_head: {HEAD}\n"
    "ticket: PLAT-1234\n"
)
#: Valid by ARC-D13's format, and retyped by YAML when unquoted: bool, bool, …, None.
YAML_RETYPED_KEYS = ["NO", "ON", "YES", "OFF", "TRUE", "FALSE", "NULL"]
#: Strings YAML loads as something else when unquoted: int, float, int (octal), int (hex), float,
#: date, datetime, bool.
YAML_RETYPED_VALUES = ["123", "1.0", "0777", "0x1F", ".inf", "2026-12-03", "2026-12-03 10:00:00", "NO"]
TEXT_FIELDS = ["branch", "title", "phase", "ticket"]


def _meta(**overrides) -> ArcMeta:
    fields = dict(key="P3", status="open", branch=BRANCH, created=date(2026, 12, 3))
    fields.update(overrides)
    return ArcMeta(**fields)


def _full() -> ArcMeta:
    return _meta(title="oficina P3 — context assembly", phase="criterion 3",
                 last_handoff_head=HEAD, ticket="PLAT-1234")


def _with(text: str, field: str, raw: str) -> str:
    """``text`` with ``field``'s line set to ``field: raw`` — replaced if present, else appended."""
    line = f"{field}: {raw}"
    replaced, n = re.subn(rf"^{field}: .*$", lambda _: line, text, flags=re.M)
    return replaced if n else text + line + "\n"


def _without(text: str, field: str) -> str:
    return re.sub(rf"^{field}: .*\n", "", text, flags=re.M)


# ---- the key format (ARC-D13) -------------------------------------------------------------------

@pytest.mark.parametrize("key", ["P3", "HR", "A1", "ABCDEF", "PLAT12", "Z9Z9Z9"])
def test_a_well_formed_key_is_accepted(key):
    validate_key(key)


@pytest.mark.parametrize("key", [
    pytest.param("T", id="one-char"),            # also the reserved no-arc key; 1.8 owns reserved keys
    pytest.param("ABCDEFG", id="seven-chars"),
    pytest.param("p3", id="lowercase"),          # refused, never upper-cased
    pytest.param("Hr", id="mixed-case"),
    pytest.param("3P", id="leading-digit"),
    pytest.param("HR-1", id="hyphen"),           # ARC-D5: a hyphenated key could contain another id
    pytest.param("H_R", id="underscore"),
    pytest.param("H R", id="space"),
    pytest.param("", id="empty"),
    pytest.param("ÉT", id="non-ascii-upper"),    # "É".isupper() is True
    pytest.param("ＡＢ", id="fullwidth"),          # isupper() True, not ASCII
    pytest.param("A١", id="arabic-indic-digit"),  # "١".isdigit() is True
    pytest.param("P3\n", id="trailing-newline"),  # re.match with `$` accepts it; fullmatch does not
])
def test_a_malformed_key_is_refused(key):
    with pytest.raises(ArcError, match=r"^key "):
        validate_key(key)


@pytest.mark.parametrize("key", [False, None, 3, b"P3"], ids=["bool", "none", "int", "bytes"])
def test_a_key_that_is_not_a_string_is_refused(key):
    with pytest.raises(ArcError, match=r"^key "):
        validate_key(key)


def test_the_key_refusal_quotes_the_key():
    with pytest.raises(ArcError) as refused:
        validate_key("p3")
    assert "'p3'" in str(refused.value)


def test_the_key_refusal_states_the_rule():
    """`st-arc start` shows this to the user: a refusal must say what a valid key looks like.
    (Gate fix: the 1.1 delivery said only "does not match the required format".)"""
    with pytest.raises(ArcError, match="2-6"):
        validate_key("p3")


# ---- constructing an ArcMeta validates it ---------------------------------------------------------

def test_a_minimal_meta_has_no_optional_fields():
    meta = _meta()
    assert (meta.title, meta.phase, meta.last_handoff_head, meta.ticket) == (None, None, None, None)


def test_a_meta_with_a_malformed_key_cannot_be_built():
    with pytest.raises(ArcError, match=r"^key "):
        _meta(key="p3")


@pytest.mark.parametrize("field", REQUIRED)
def test_a_required_field_cannot_be_none(field):
    with pytest.raises(ArcError, match=rf"^{field}\b"):
        _meta(**{field: None})


@pytest.mark.parametrize("raw", ["", "~", "null"], ids=["empty", "tilde", "null"])
def test_a_null_branch_is_refused_not_written_back_unloadable(raw):
    """YAML reads `branch:` (empty), `~` and `null` as None. Accepted, it dumped as a file with no
    branch line, which the next load refused as missing. (Found after the 1.1 gate: every round-trip
    test began from a valid ArcMeta, so none could reach a state only hand-written text produces.)"""
    with pytest.raises(ArcError, match=r"^x: branch\b"):
        parse_arc(_with(MINIMAL, "branch", raw).replace("branch: \n", "branch:\n"), source="x")


def test_the_type_refusal_names_the_type():
    """The contract says the message names the value's type as well as its repr."""
    with pytest.raises(ArcError, match=r"\bint\b"):
        _meta(branch=123)


def test_replace_revalidates():
    """A handoff sets last_handoff_head with dataclasses.replace — that path must validate too."""
    with pytest.raises(ArcError, match=r"^last_handoff_head"):
        dataclasses.replace(_meta(), last_handoff_head="4bc7080")


@pytest.mark.parametrize("field", ["status", "branch", "title", "phase", "ticket", "last_handoff_head"])
def test_a_text_field_that_is_not_a_string_is_refused_with_advice_to_quote(field):
    with pytest.raises(ArcError, match=rf"^{field}\b.*quote"):
        _meta(**{field: 123})


@pytest.mark.parametrize("value", ["", "   "], ids=["empty", "blank"])
@pytest.mark.parametrize("field", TEXT_FIELDS)
def test_a_blank_text_field_is_refused(field, value):
    with pytest.raises(ArcError, match=rf"^{field}\b"):
        _meta(**{field: value})


def test_both_statuses_are_accepted():
    assert _meta(status="open").status == "open"
    assert _meta(status="closed").status == "closed"


@pytest.mark.parametrize("status", ["Open", "OPEN", "merged", "done"])
def test_a_status_outside_open_and_closed_is_refused(status):
    with pytest.raises(ArcError, match=r"^status\b"):
        _meta(status=status)


def test_created_as_a_timestamp_is_refused():
    """datetime is a subclass of date, so a plain isinstance(date) check would let it through."""
    with pytest.raises(ArcError, match=r"^created\b"):
        _meta(created=datetime(2026, 12, 3, 10, 0))


def test_created_as_a_string_is_refused_by_the_meta():
    """Only parse_arc converts a quoted date; the dataclass itself holds a date."""
    with pytest.raises(ArcError, match=r"^created\b"):
        _meta(created="2026-12-03")


@pytest.mark.parametrize("head", ["a" * 40, "0123456789abcdef" * 4], ids=["sha1", "sha256"])
def test_a_full_commit_id_is_accepted(head):
    assert _meta(last_handoff_head=head).last_handoff_head == head


@pytest.mark.parametrize("head", [
    pytest.param("A" * 40, id="uppercase"),
    pytest.param("4bc7080", id="abbreviated"),
    pytest.param("a" * 39, id="39"),
    pytest.param("a" * 41, id="41"),
    pytest.param("a" * 63, id="63"),
    pytest.param("a" * 65, id="65"),
    pytest.param("g" * 40, id="not-hex"),
    pytest.param(HEAD + "\n", id="trailing-newline"),
])
def test_anything_but_a_full_lowercase_commit_id_is_refused(head):
    with pytest.raises(ArcError, match=r"^last_handoff_head\b"):
        _meta(last_handoff_head=head)


# ---- parse_arc: from text, as a file or `git show` gives it ---------------------------------------

def test_a_minimal_file_parses():
    assert parse_arc(MINIMAL, source="x") == _meta()


def test_a_full_file_parses():
    assert parse_arc(FULL_TEXT, source="x") == _full()


def test_a_quoted_created_date_parses_to_a_date():
    meta = parse_arc(_with(MINIMAL, "created", "'2026-12-03'"), source="x")
    assert meta.created == date(2026, 12, 3) and type(meta.created) is date


def test_a_worktree_field_is_refused():
    """AB-D14's negative control: the field the user dropped must not be silently carried."""
    with pytest.raises(ArcError, match="worktree"):
        parse_arc(MINIMAL + "worktree: /mnt/i/workspaces/llm\n", source="x")


def test_every_unknown_field_is_named_in_sorted_order():
    with pytest.raises(ArcError) as refused:
        parse_arc(MINIMAL + "zeta: 1\nstauts: open\n", source="x")
    message = str(refused.value)
    assert message.index("stauts") < message.index("zeta")


@pytest.mark.parametrize("field", REQUIRED)
def test_a_missing_required_field_is_named(field):
    with pytest.raises(ArcError, match=rf"\b{field}\b"):
        parse_arc(_without(MINIMAL, field), source="x")


def test_every_missing_required_field_is_named():
    with pytest.raises(ArcError) as refused:
        parse_arc("key: P3\n", source="x")
    message = str(refused.value)
    assert all(field in message for field in ("branch", "created", "status"))


@pytest.mark.parametrize("text", ["", "# only a comment\n", "- key: P3\n", "just text\n", "42\n"],
                         ids=["empty", "comment", "list", "scalar", "number"])
def test_a_document_that_is_not_a_mapping_is_refused(text):
    with pytest.raises(ArcError):
        parse_arc(text, source="x")


def test_malformed_yaml_is_an_arc_error():
    with pytest.raises(ArcError):
        parse_arc("key: [P3\nstatus: open\n", source="x")


@pytest.mark.parametrize("word", YAML_RETYPED_KEYS)
def test_an_unquoted_key_yaml_retypes_is_refused_with_advice_to_quote(word):
    validate_key(word)  # the format accepts it: the trap is YAML's, not the key's
    with pytest.raises(ArcError, match="quote"):
        parse_arc(_with(MINIMAL, "key", word), source="x")


@pytest.mark.parametrize("word", YAML_RETYPED_KEYS)
def test_a_quoted_key_yaml_would_retype_parses(word):
    assert parse_arc(_with(MINIMAL, "key", f"'{word}'"), source="x").key == word


@pytest.mark.parametrize("value", YAML_RETYPED_VALUES)
@pytest.mark.parametrize("field", TEXT_FIELDS)
def test_an_unquoted_value_yaml_retypes_is_refused_with_advice_to_quote(field, value):
    with pytest.raises(ArcError, match="quote"):
        parse_arc(_with(MINIMAL, field, value), source="x")


@pytest.mark.parametrize("raw", [
    pytest.param("2026-12-03 10:00:00", id="timestamp"),
    pytest.param("2026-13-01", id="month-13"),             # ValueError raised INSIDE safe_load
    pytest.param("'2026-02-30'", id="feb-30-quoted"),      # ValueError from date.fromisoformat
    pytest.param("'20261203'", id="basic-format-quoted"),  # fromisoformat accepts it on Python >= 3.11
    pytest.param("20261203", id="integer"),
    pytest.param("'2026-1-3'", id="unpadded"),
    pytest.param("'٢٠٢٦-١٢-٠٣'", id="arabic-indic-digits"),
    pytest.param("'yesterday'", id="word"),
])
def test_a_created_that_is_not_a_calendar_date_is_refused(raw):
    with pytest.raises(ArcError, match=r"^x: "):
        parse_arc(_with(MINIMAL, "created", raw), source="x")


@pytest.mark.parametrize("raw", [
    pytest.param("2026-12-03 10:00:00", id="timestamp"),
    pytest.param("'20261203'", id="quoted-basic-format"),
])
def test_a_created_refusal_asks_for_yyyy_mm_dd_not_for_quotes(raw):
    """Quoting is the wrong advice here: a quoted timestamp still is not YYYY-MM-DD, and a quoted
    value is already quoted. (Gate fix: the 1.1 delivery said "quote the value" for both.)"""
    with pytest.raises(ArcError) as refused:
        parse_arc(_with(MINIMAL, "created", raw), source="x")
    assert "YYYY-MM-DD" in str(refused.value) and "quote" not in str(refused.value)


@pytest.mark.parametrize("extra", ["on: x\n", "on: x\nzeta: 1\n", "1: x\n"],
                         ids=["bool-key", "bool-and-str-keys", "int-key"])
def test_an_unknown_field_yaml_retypes_is_refused_not_crashed_on(extra):
    """An unquoted `on:` KEY loads as True — the Norway problem on the key side. Sorting or joining
    the unknown names must not assume they are strings. (Gate fix: TypeError in the 1.1 delivery.)"""
    with pytest.raises(ArcError, match=r"^x: "):
        parse_arc(MINIMAL + extra, source="x")


@pytest.mark.parametrize("text", [
    pytest.param("key: [P3\n", id="malformed-yaml"),
    pytest.param(_with(MINIMAL, "created", "2026-13-01"), id="value-error-in-safe-load"),
    pytest.param("- a\n", id="not-a-mapping"),
    pytest.param(MINIMAL + "worktree: x\n", id="unknown-field"),
    pytest.param(_without(MINIMAL, "branch"), id="missing-field"),
    pytest.param(_with(MINIMAL, "key", "p3"), id="bad-key"),
    pytest.param(_with(MINIMAL, "status", "merged"), id="bad-status"),
])
def test_every_parse_refusal_names_its_source(text):
    with pytest.raises(ArcError) as refused:
        parse_arc(text, source="arcs/oficina-p3/arc.yaml")
    assert str(refused.value).startswith("arcs/oficina-p3/arc.yaml: ")


# ---- dump_arc: deterministic, one field per line, reads back equal --------------------------------

def test_a_full_meta_dumps_one_field_per_line_in_field_order():
    assert dump_arc(_full()) == FULL_TEXT


def test_absent_optional_fields_are_left_out():
    assert dump_arc(_meta()) == MINIMAL


def test_a_long_value_stays_on_one_line():
    """The file is rewritten at every handoff; a wrapped line would turn a one-word edit into a
    multi-line diff."""
    text = dump_arc(_meta(phase="word " * 60 + "end"))
    assert len(text.splitlines()) == 5


def test_a_rewrite_is_byte_identical():
    text = dump_arc(_full())
    assert dump_arc(parse_arc(text, source="x")) == text


def test_a_key_yaml_would_retype_is_written_quoted():
    assert dump_arc(_meta(key="NO")).startswith("key: 'NO'\n")


def test_non_ascii_is_written_as_is_not_escaped():
    assert "title: oficina P3 — context assembly\n" in dump_arc(_full())


@pytest.mark.parametrize("word", YAML_RETYPED_KEYS)
def test_a_key_yaml_would_retype_survives_dump_then_parse(word):
    meta = _meta(key=word)
    assert parse_arc(dump_arc(meta), source="x") == meta


@pytest.mark.parametrize("value", YAML_RETYPED_VALUES + [
    "null", "~", "yes", "1e3", "- item", "a: b", "#hash", "'quoted'", "trailing ", "line\nbreak",
    "oficina P3 — ✓", "x" * 200,
])
@pytest.mark.parametrize("field", TEXT_FIELDS)
def test_any_string_value_survives_dump_then_parse(field, value):
    meta = _meta(**{field: value})
    assert parse_arc(dump_arc(meta), source="x") == meta


# ---- load_arc / write_arc: the one read path and the one write path (step 0.5) --------------------

def test_write_then_load_round_trips(tmp_path):
    path = tmp_path / "arc.yaml"
    write_arc(path, _full())
    assert path.read_bytes() == FULL_TEXT.encode("utf-8")
    assert load_arc(path) == _full()


def test_write_goes_through_the_one_write_path(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(fileio, "write_text", lambda path, text: calls.append((path, text)))
    write_arc(tmp_path / "arc.yaml", _full())
    assert calls == [(tmp_path / "arc.yaml", FULL_TEXT)]


def test_load_reads_through_the_one_read_path(tmp_path, monkeypatch):
    """No separate exists() check: the missing-file case is fileio's FileNotFoundError."""
    monkeypatch.setattr(fileio, "read_text", lambda path: MINIMAL)
    assert load_arc(tmp_path / "never-written.yaml") == _meta()


def test_a_missing_file_is_an_arc_error_naming_it(tmp_path):
    path = tmp_path / "arcs" / "p3" / "arc.yaml"
    with pytest.raises(ArcError, match=re.escape(str(path))):
        load_arc(path)


def test_a_missing_file_refusal_says_what_is_wrong(tmp_path):
    """(Gate fix: the 1.1 delivery's message was the bare path.)"""
    with pytest.raises(ArcError, match="no such file"):
        load_arc(tmp_path / "arc.yaml")


def test_a_load_refusal_names_the_file(tmp_path):
    path = tmp_path / "arc.yaml"
    path.write_text(_with(MINIMAL, "key", "p3"), encoding="utf-8")
    with pytest.raises(ArcError) as refused:
        load_arc(path)
    assert str(refused.value).startswith(f"{path}: ")
