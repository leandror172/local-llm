"""Session entries — one file per handoff (session-arcs step 1.6; ARC-D5, ARC-D6, AB-D15, AB-D19,
AB-D20).

`arcs/<name>/sessions/<NNN>-<slug>.md` for an arc, `sessions/<NNN>-<slug>.md` outside one. The file
is YAML frontmatter — `handle`, `title`, `written`, `summary` — then the entry's sections.

YAML's typing was MEASURED before these tests were written (2026-12-06, PyYAML 6.0.3):
`handle: P3 #3` loads as `P3` (a comment), `handle: 144` as an int, `title: NO` as `False`, an
unquoted `written:` as a `datetime` (aware only when it spells an offset), `written: 2026-12-06` as a
`date`, and `summary: Fixed: it` does not load at all.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import re
from datetime import datetime, timedelta, timezone

import pytest

from sessiontracking import entry as entry_module
from sessiontracking.entry import (
    SLUG_MAX, Entry, EntryError, EntrySlots, dump_entry, entry_stem, handle_for, highest_number,
    latest_number, number_of, parse_entry, parse_latest, render_body, slug,
)

BRT = timezone(timedelta(hours=-3))
WRITTEN = datetime(2026, 12, 6, 14, 3, 22, tzinfo=BRT)


def _entry(**changes) -> Entry:
    fields = dict(handle="P3#3", title="Criterion 3 measured", written=WRITTEN,
                  summary="One paragraph.", body="### What Was Done\n\n- measured it\n")
    fields.update(changes)
    return Entry(**fields)


# ---- handles (ARC-D5) --------------------------------------------------------------------------

def test_an_arc_handle_is_its_key_and_number():
    assert handle_for("P3", 3) == "P3#3"


def test_a_no_arc_handle_is_s_and_the_number():
    assert handle_for(None, 144) == "s144"


@pytest.mark.parametrize("number", [0, -1, True, "3", 3.0, None], ids=repr)
def test_a_handle_needs_a_positive_whole_number(number):
    with pytest.raises(EntryError, match="number"):
        handle_for("P3", number)


@pytest.mark.parametrize("key", ["p3", "P", "TOOLONG7", "P-3", ""], ids=repr)
def test_a_handle_is_never_minted_from_a_malformed_key(key):
    with pytest.raises(Exception, match="key"):
        handle_for(key, 3)


# ---- the slug: what a title becomes in a file name ---------------------------------------------

def test_a_slug_is_the_title_in_lowercase_words_joined_by_dashes():
    assert slug("Fix the parser") == "fix-the-parser"


def test_punctuation_and_runs_of_it_become_one_dash():
    assert slug("  Step 1.6 -- session entries!  ") == "step-1-6-session-entries"


SLUG_TITLES = [
    "Fix the parser",
    "a" * 200,
    "word " * 60,
    ("x" * (SLUG_MAX - 1)) + " tail",          # a separator lands exactly on the cut
    "!!!",
    "---leading and trailing---",
    "UPPER lower 123",
    "path/with\\separators:and*wildcards?",
    "tab\tand\nnewline",
]


@pytest.mark.parametrize("title", SLUG_TITLES, ids=range(len(SLUG_TITLES)))
def test_a_slug_is_safe_in_a_file_name_on_every_platform_and_never_too_long(title):
    """Only lowercase ASCII letters, digits and single dashes; no dash at either end — also after
    the cut to SLUG_MAX, where the v11 archive name kept one."""
    result = slug(title)
    assert re.fullmatch(r"(?:[a-z0-9]+(?:-[a-z0-9]+)*)?", result), result
    assert len(result) <= SLUG_MAX


@pytest.mark.parametrize("title, expected", [
    ("Sessão — árvore", "sessao-arvore"),          # accents fold; the dash between words is one dash
    ("a—b", "a-b"),                                # a dropped character still separates
    ("İstanbul", "istanbul"),                      # lower() leaves a combining dot behind
    ("ﬁx １.６", "fix-1-6"),                         # a ligature and full-width digits unfold
    ("Straße", "stra-e"),                          # no ASCII base: a separator, not a guess
    ("日本語", ""),                                 # nothing to keep
    ("!!!", ""),
], ids=["accents", "em-dash", "dotted-i", "compatibility", "eszett", "cjk", "symbols"])
def test_letters_outside_ascii_are_unaccented_or_become_a_separator(title, expected):
    assert slug(title) == expected


def test_the_cut_is_at_slug_max_exactly_and_leaves_no_dash():
    assert slug("x" * (SLUG_MAX + 5)) == "x" * SLUG_MAX
    assert slug(("x" * (SLUG_MAX - 1)) + " tail") == "x" * (SLUG_MAX - 1)     # the dash sat on the cut
    assert slug(("x" * (SLUG_MAX - 2)) + " tail") == ("x" * (SLUG_MAX - 2)) + "-t"


def test_the_same_title_always_gives_the_same_slug():
    """`sessions/LATEST` holds the stem: two branches minting one number conflict there only
    because their slugs differ, and one title must never produce two."""
    assert slug("Step 1.6 — session entries") == slug("Step 1.6 — session entries")


# ---- file names --------------------------------------------------------------------------------

def test_an_entry_file_is_named_by_its_padded_number_and_its_slug():
    assert entry_stem(3, "Fix the parser") == "003-fix-the-parser"
    assert entry_stem(144, "Fix the parser") == "144-fix-the-parser"
    assert entry_stem(1000, "Fix the parser") == "1000-fix-the-parser"


def test_a_title_with_nothing_to_slug_leaves_the_number_alone(monkeypatch):
    monkeypatch.setattr(entry_module, "slug", lambda title: "")
    assert entry_stem(3, "!!!") == "003"


@pytest.mark.parametrize("name, number", [
    ("003-fix-the-parser.md", 3), ("144.md", 144), ("1000-x.md", 1000), ("003-fix-the-parser", 3),
    ("144", 144),
])
def test_the_number_is_read_back_from_a_file_name_or_a_stem(name, number):
    assert number_of(name) == number


@pytest.mark.parametrize("name", [
    "notes.md", "LATEST", "0x3-fix.md", "-3-fix.md", "003_fix.md", "v003-fix.md", "", "000-zero.md",
])
def test_a_name_that_does_not_start_like_an_entrys_has_no_number(name):
    assert number_of(name) is None


@pytest.mark.parametrize("name", ["003-Fix.MD", "003-fix.md.st-tmp", "003-fix.txt", "003.bak"])
def test_a_name_that_merely_starts_like_an_entrys_still_counts(name):
    """Loose on purpose: the answer feeds the next number. Counting a stray file skips a number;
    missing a hand-renamed entry would mint its number — and so its handle — a second time."""
    assert number_of(name) == 3


def test_a_hand_renamed_entry_still_holds_its_number(tmp_path):
    (tmp_path / "001-a.md").write_text("")
    (tmp_path / "002-Renamed By Hand.md").write_text("")
    assert highest_number(tmp_path) == 2


def test_the_highest_number_is_compared_as_a_number(tmp_path):
    for name in ("001-a.md", "002-b.md", "999-y.md", "1000-z.md", "notes.md", "LATEST"):
        (tmp_path / name).write_text("")
    (tmp_path / "2000-a-directory.md").mkdir()        # not an entry: entries are files
    assert highest_number(tmp_path) == 1000           # lexicographically, 999 sorts last


def test_a_folder_with_no_entries_or_no_folder_at_all_has_none(tmp_path):
    assert highest_number(tmp_path) == 0
    assert highest_number(tmp_path / "missing") == 0


# ---- sessions/LATEST (AB-D15, AB-D19 (6)) ------------------------------------------------------

def test_latest_names_the_newest_no_arc_entry():
    assert parse_latest("144-fix-the-parser\n", source="LATEST") == 144
    assert parse_latest("144\n", source="LATEST") == 144
    assert parse_latest("007-a", source="LATEST") == 7


@pytest.mark.parametrize("text", [
    "", "\n", "fix-the-parser\n", "144-a\n145-b\n", "0-zero\n", "144.md extra words\n",
    "<<<<<<< HEAD\n144-a\n=======\n144-b\n>>>>>>> other\n",
], ids=["empty", "blank", "no-number", "two-lines", "zero", "words", "unresolved-merge"])
def test_a_latest_that_is_not_one_entry_stem_is_refused_and_named(text):
    """The unresolved merge is the case the file exists for: two branches minted one number, and
    the handoff after that merge must not mint from the conflict text."""
    with pytest.raises(EntryError, match="sessions/LATEST"):
        parse_latest(text, source="sessions/LATEST")


def test_no_latest_file_means_no_entry_yet(tmp_path):
    assert latest_number(tmp_path / "LATEST") == 0


def test_the_latest_number_is_read_from_the_file(tmp_path):
    (tmp_path / "LATEST").write_text("144-fix-the-parser\n")
    assert latest_number(tmp_path / "LATEST") == 144


def test_a_malformed_latest_file_is_named_by_its_path(tmp_path):
    (tmp_path / "LATEST").write_text("not a stem\n")
    with pytest.raises(EntryError, match=re.escape(str(tmp_path / "LATEST"))):
        latest_number(tmp_path / "LATEST")


# ---- the entry's sections ----------------------------------------------------------------------

def test_the_body_is_the_v11_sections_in_order():
    slots = EntrySlots(summary="s", context="Why now.", what_was_done=["did a", "did b"],
                       decisions=["chose x"], next=["then y"], gotchas=["watch z"])
    assert render_body(slots) == (
        "### Context\n\nWhy now.\n\n"
        "### What Was Done\n\n- did a\n- did b\n\n"
        "### Decisions Made\n\n- chose x\n\n"
        "### Next\n\n- then y\n\n"
        "### Gotchas\n\n- watch z\n"
    )


def test_an_empty_slot_has_no_section_and_the_summary_is_not_in_the_body():
    """An arc's entry carries no Next (ARC-D6 item 3); the summary lives in the frontmatter."""
    slots = EntrySlots(summary="the summary", what_was_done=["did a"])
    assert render_body(slots) == "### What Was Done\n\n- did a\n"


# ---- the file: frontmatter, then the body ------------------------------------------------------

def test_the_file_is_frontmatter_then_a_blank_line_then_the_body():
    assert dump_entry(_entry()) == (
        "---\n"
        "handle: P3#3\n"
        "title: Criterion 3 measured\n"
        "written: 2026-12-06T14:03:22-03:00\n"
        "summary: |-\n"
        "  One paragraph.\n"
        "---\n"
        "\n"
        "### What Was Done\n\n- measured it\n"
    )


def test_the_summary_is_always_a_block_a_person_can_edit():
    """A later session corrects a summary in place (ARC-D6 item 1): no quoting to get right. As a
    plain value the one-line case below would be written in quotes."""
    one_line = dump_entry(_entry(summary="Fixed: the parser # and the rest"))
    assert "summary: |-\n  Fixed: the parser # and the rest\n---\n" in one_line
    text = dump_entry(_entry(summary="First line: with a colon.\n# not a comment\n---\nlast"))
    assert ("summary: |-\n  First line: with a colon.\n  # not a comment\n  ---\n  last\n---\n") in text


def test_only_the_summary_is_a_block():
    assert "title: 'T: colon # hash'\n" in dump_entry(_entry(title="T: colon # hash"))


ROUND_TRIPS = {
    "plain": dict(),
    "colon-and-hash": dict(summary="Fixed: the parser # and more: yes", title="T: colon # hash"),
    "multi-line": dict(summary="line one\nline two: colon\n# heading-looking"),
    "dashes-in-summary": dict(summary="before\n---\nafter"),
    "trailing-space-line": dict(summary="line one  \nline two"),
    "blank-line-inside": dict(summary="para one\n\npara two"),
    "tab": dict(summary="a\tb\nc"),
    "unicode": dict(summary="sessão — árvore\nok", title="Sessão — árvore"),
    "yaml-words": dict(title="NO", summary="null"),
    "numbers": dict(title="16", summary="1.6"),
    "no-arc": dict(handle="s144"),
    "utc": dict(written=datetime(2026, 12, 6, 17, 3, 22, tzinfo=timezone.utc)),
    "microseconds": dict(written=datetime(2026, 12, 6, 14, 3, 22, 123456, tzinfo=BRT)),
    "no-body": dict(body=""),
    "dashes-in-body": dict(body="### Context\n\nabove\n\n---\n\nbelow\n"),
    "body-starting-blank": dict(body="\n### Context\n\ntext\n"),
    "block-marker-shaped": dict(summary="see <!-- not-a-prefix:x --> here"),
}


@pytest.mark.parametrize("changes", ROUND_TRIPS.values(), ids=ROUND_TRIPS.keys())
def test_what_is_written_reads_back_equal(changes):
    original = _entry(**changes)
    assert parse_entry(dump_entry(original), source="x.md") == original


def test_a_hand_written_entry_is_read():
    """Not text this module wrote: the fields in another order, a quoted timestamp, a keep-the-
    newline block holding a `---` line, a `---` rule in the body, no blank line after the fence."""
    text = (
        "---\n"
        "title: \"Criterion 3: measured\"\n"
        "handle: s144\n"
        "summary: |\n"
        "  Corrected 2026-12-09: the count was 12, not 14.\n"
        "  ---\n"
        "  Second paragraph # with a hash.\n"
        "written: '2026-12-06T14:03:22+00:00'\n"
        "---\n"
        "### Context\n\nabove\n\n---\n\nbelow\n"
    )
    entry = parse_entry(text, source="144-x.md")
    assert entry.handle == "s144"
    assert entry.title == "Criterion 3: measured"
    assert entry.written == datetime(2026, 12, 6, 14, 3, 22, tzinfo=timezone.utc)
    assert entry.summary == ("Corrected 2026-12-09: the count was 12, not 14.\n---\n"
                             "Second paragraph # with a hash.\n")
    assert entry.body == "### Context\n\nabove\n\n---\n\nbelow\n"


FRONT = "handle: P3#3\ntitle: T\nwritten: 2026-12-06T14:03:22-03:00\nsummary: S\n"


def _with(line: str) -> str:
    """FRONT with the line for one field replaced."""
    field = line.split(":", 1)[0]
    kept = [l for l in FRONT.splitlines() if not l.startswith(field + ":")]
    return "---\n" + "\n".join([*kept, line]) + "\n---\n"


REFUSED = {
    "no-frontmatter": ("### What Was Done\n", "frontmatter"),
    "not-first-line": ("\n---\n" + FRONT + "---\n", "frontmatter"),
    "never-closed": ("---\n" + FRONT, "frontmatter"),
    "indented-fence-does-not-close": ("---\n" + FRONT + "  ---\n", "frontmatter"),
    "not-a-mapping": ("---\n- a\n- b\n---\n", "mapping"),
    "empty-frontmatter": ("---\n---\n", "mapping"),
    "yaml-error": (_with("summary: Fixed: it"), "YAML"),
    "invalid-date-inside-yaml": (_with("written: 2026-13-01T14:03:22-03:00"), "YAML"),
    "unknown-field": ("---\n" + FRONT + "sumary: typo\n---\n", "sumary"),
    "unknown-key-yaml-retypes": ("---\n" + FRONT + "on: x\n---\n", "True"),
    "missing-field": ("---\nhandle: P3#3\ntitle: T\nsummary: S\n---\n", "written"),
    "handle-a-comment-ate": (_with("handle: P3 #3"), "handle"),
    "handle-an-int": (_with("handle: 144"), "handle"),
    "handle-lowercase-key": (_with("handle: p3#3"), "handle"),
    "handle-number-zero": (_with("handle: P3#0"), "handle"),
    "handle-padded-number": (_with("handle: P3#003"), "handle"),
    "handle-bare-s": (_with("handle: s"), "handle"),
    "title-a-yaml-word": (_with("title: NO"), "title"),
    "title-a-number": (_with("title: 16"), "title"),
    "title-empty": (_with("title: ''"), "title"),
    "title-two-lines": (_with('title: "one\\ntwo"'), "title"),
    "written-no-offset": (_with("written: 2026-12-06T14:03:22"), "written"),
    "written-a-date": (_with("written: 2026-12-06"), "written"),
    "written-quoted-no-offset": (_with("written: '2026-12-06T14:03:22'"), "written"),
    "written-words": (_with("written: yesterday"), "written"),
    "written-a-number": (_with("written: 20261206"), "written"),
    "summary-empty": (_with("summary: ''"), "summary"),
    "summary-blank": (_with("summary: '   '"), "summary"),
    "summary-null": (_with("summary:"), "summary"),
    "summary-a-number": (_with("summary: 16"), "summary"),
}


@pytest.mark.parametrize("text, names", REFUSED.values(), ids=REFUSED.keys())
def test_an_entry_this_package_will_not_read_is_refused_and_says_which_file(text, names):
    with pytest.raises(EntryError) as refusal:
        parse_entry(text, source="arcs/p3/sessions/003-x.md")
    message = str(refusal.value)
    assert message.startswith("arcs/p3/sessions/003-x.md: "), message
    assert names in message, message


def test_a_retyped_value_is_told_to_be_quoted():
    with pytest.raises(EntryError, match="quote"):
        parse_entry(_with("title: NO"), source="x.md")


def test_an_entry_that_exists_is_valid():
    """Constructing one validates it — the writer cannot build what the reader would refuse."""
    with pytest.raises(EntryError, match="handle"):
        _entry(handle="p3#3")
    with pytest.raises(EntryError, match="written"):
        _entry(written=datetime(2026, 12, 6, 14, 3, 22))          # no offset
    with pytest.raises(EntryError, match="summary"):
        _entry(summary=" ")
    with pytest.raises(EntryError, match="title"):
        _entry(title="one\ntwo")
