"""`st-resume <arc>` — the session summary for one arc (session-arcs step 2.1, slice A; ARC-D6,
ARC-D11, AB-D15).

The summary is still resume.yaml's v1 step list (user, 2026-12-08: the same list, made arc-aware;
resume.yaml v2 is step 2.3). Under a schema-2 register:

- a `region` step reads its role's file under the TRACKING root; a role with `scope: arc` reads the
  NAMED arc's file, and with no arc named the step is skipped whole — no title, no fallback;
- `log_next` reads session ENTRIES, not session-log.md: the newest entry of the arc (by NUMBER —
  1000 is after 999 — and only `.md` files), or with no arc named the newest entry outside any arc. It prints one heading line,
  then — with no arc named — the entry's `### Next` section and nothing after it; for an arc, the arc's
  Next REGION, which its step's `role:` names (the Phase 2 Exit's finding 1, ruled 2026-12-09 — an arc's
  entry holds no Next; the rest of that rule is tests/test_resume_arc_next.py). The fixture's arc entries
  DO carry a `### Next`, which no handoff writes: under an arc it must not be shown;
- the arc is named positionally (`st-resume alpha`); `--arc alpha` says the same;
- the summary opens with a line naming the arc (slice C — where the checkout stands to it is
  tests/test_resume_arc_where.py; these folders are no repository, so the line says nothing of it).

Slice A reads an arc whose files are in the working tree. An arc that is not there is refused here;
reading it from its bound branch is slice B.

In-process, on folders under tmp_path: nothing here needs git. Self-contained on purpose — the
mutation tool copies one test file plus conftest.py.
"""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from sessiontracking.entry import Entry, EntrySlots, dump_entry, entry_stem, render_body
from sessiontracking.resume import cli

REGISTER = """\
version: 2
roles:
  current-status:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
  arc-guide:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: guide}
    write_mode: replace
  arc-next:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: next}
    write_mode: replace
"""
CONFIG = """\
version: 1
steps:
  - kind: region
    role: current-status
    title: "-- shared --"
    fallback: "(no shared status)"
  - kind: region
    role: arc-status
    title: "-- arc status --"
    fallback: "(no arc status)"
  - kind: log_next
    role: arc-next
    title: "-- last session --"
    fallback: "(no entry yet)"
  - kind: region
    role: arc-guide
    title: "-- arc guide --"
    fallback: "(no arc guide)"
"""
V1_REGISTER = """\
version: 1
roles:
  current-status:
    file: .claude/context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
"""
TRACK = ".claude"
SHARED = "<!-- ref:current-status -->\nshared status line\n<!-- /ref:current-status -->\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _arc_context(name: str, next_text: str) -> str:
    return (f"<!-- arc:status -->\n{name} status line\n<!-- /arc:status -->\n\n"
            f"<!-- arc:guide -->\n{name} guide row\n<!-- /arc:guide -->\n\n"
            f"<!-- arc:next -->\n{next_text}<!-- /arc:next -->\n")


def _entry(handle: str, title: str, day: int, next_items, gotchas=()) -> str:
    slots = EntrySlots(summary=f"{title}.", what_was_done=["did it"], next=list(next_items), gotchas=list(gotchas))
    written = datetime(2026, 12, day, 9, 30, tzinfo=timezone.utc)
    return dump_entry(Entry(handle, title, written, slots.summary, render_body(slots)))


def _add_arc(project: Path, name: str, key: str, entries=(), next_text: str = None) -> None:
    """``next_text`` is the interior of the arc's Next region; by default one line naming the arc."""
    folder = project / TRACK / "arcs" / name
    _write(folder / "arc.yaml", f"key: {key}\nstatus: open\nbranch: {name}\ncreated: 2026-12-01\n")
    _write(folder / "context.md", _arc_context(name, f"{name}'s next, from its context\n" if next_text is None else next_text))
    for number, title, day, next_items, gotchas in entries:
        _write(folder / "sessions" / f"{entry_stem(number, title)}.md",
               _entry(f"{key}#{number}", title, day, next_items, gotchas))


@pytest.fixture
def project(tmp_path) -> Path:
    """A schema-2 project with two arcs. alpha's entries are 999 and 1000 — names are zero-padded to
    three digits, so only past 999 does `1000-…` sort BEFORE `999-…` as text — beside a numbered
    file that is no entry (a crashed write's temporary file)."""
    root = tmp_path / "proj"
    _write(root / TRACK / "handoff" / "registry.yaml", REGISTER)
    _write(root / TRACK / "resume.yaml", CONFIG)
    _write(root / TRACK / "context.md", SHARED)
    _add_arc(root, "alpha", "ZA", [(999, "Older", 5, ["old next"], []),
                                   (1000, "Newest", 6, ["alpha goes on", "then this"], ["mind the gap"])])
    _write(root / TRACK / "arcs" / "alpha" / "sessions" / "1002-crashed.md.st-tmp", "half a file")
    _add_arc(root, "beta", "ZB", [(1, "First of beta", 7, ["beta goes on"], [])])
    _write(root / TRACK / "sessions" / f"{entry_stem(144, 'Outside')}.md",
           _entry("s144", "Outside", 4, ["no-arc goes on"], ["mind the no-arc gap"]))  # a section after its Next
    return root


def _run(project: Path, *argv: str, capsys):
    rc = cli.main(["--repo-root", str(project), *argv])
    out = capsys.readouterr()
    return rc, out.out, out.err


# ---- with an arc named ---------------------------------------------------------------------------

def test_an_arc_summary_shows_the_shared_regions_and_the_named_arcs_and_no_other_arcs(project, capsys):
    rc, out, err = _run(project, "alpha", capsys=capsys)

    assert (rc, err) == (0, "")
    assert out.splitlines() == [
        "arc 'alpha' (ZA): open, bound to branch 'alpha'.",     # no repository here: nothing about the checkout
        "-- shared --", "shared status line",
        "-- arc status --", "alpha status line",
        "-- last session --", "## 2026-12-06 - ZA#1000: Newest", "### Next", "alpha's next, from its context",
        "-- arc guide --", "alpha guide row",
    ]
    assert "alpha goes on" not in out  # the entry's own Next: an arc's Next is its region (inverted 2026-12-09)


def test_the_arc_flag_says_the_same_as_the_positional_name(project, capsys):
    positional = _run(project, "beta", capsys=capsys)
    flag = _run(project, "--arc", "beta", capsys=capsys)

    assert positional == flag
    assert "## 2026-12-07 - ZB#1: First of beta" in positional[1] and "alpha" not in positional[1]


def test_two_different_arc_names_are_refused(project, capsys):
    rc, out, err = _run(project, "alpha", "--arc", "beta", capsys=capsys)

    assert (rc, out) == (2, "")
    assert "names two arcs: 'alpha' and --arc 'beta'" in err


def test_an_arc_with_no_entry_yet_prints_the_steps_fallback(project, capsys):
    _add_arc(project, "gamma", "ZG", next_text="")  # empty, as `st-arc start` scaffolds it

    rc, out, _ = _run(project, "gamma", capsys=capsys)

    assert rc == 0
    assert "-- last session --\n(no entry yet)\n" in out and "gamma status line" in out


def test_a_newest_entry_that_cannot_be_read_is_said_in_its_place_and_the_summary_goes_on(project, capsys):
    broken = project / TRACK / "arcs" / "alpha" / "sessions" / "1001-broken.md"
    _write(broken, "no frontmatter here\n")

    rc, out, _ = _run(project, "alpha", capsys=capsys)

    assert rc == 0
    assert f"(the newest entry, {broken}, cannot be read: " in out and "no frontmatter" in out
    assert "ZA#1000" not in out and "ZA#999" not in out          # never an older entry shown as the newest
    assert out.rstrip("\n").endswith("-- arc guide --\nalpha guide row")


def test_an_arc_that_is_not_in_this_checkout_is_refused_naming_its_file(project, capsys):
    rc, out, err = _run(project, "delta", capsys=capsys)

    assert (rc, out) == (2, "")
    assert "arc 'delta' is not in this checkout" in err
    assert str(project / TRACK / "arcs" / "delta" / "arc.yaml") in err


def test_an_arc_whose_record_cannot_be_read_is_refused(project, capsys):
    _write(project / TRACK / "arcs" / "alpha" / "arc.yaml", "key: [never closed\n")

    rc, out, err = _run(project, "alpha", capsys=capsys)

    assert (rc, out) == (2, "")
    assert "arc 'alpha'" in err and "arc.yaml" in err and "cannot be read" in err


def test_an_arc_name_that_is_not_one_folder_is_refused(project, capsys):
    rc, out, err = _run(project, "../alpha", capsys=capsys)

    assert (rc, out) == (2, "")
    assert "one folder name" in err


# ---- with no arc named ---------------------------------------------------------------------------

def test_without_an_arc_the_steps_of_arc_roles_are_skipped_whole_and_next_is_the_no_arc_entrys(project, capsys):
    rc, out, err = _run(project, capsys=capsys)

    assert (rc, err) == (0, "")
    assert out.splitlines() == [
        "-- shared --", "shared status line",
        "-- last session --", "## 2026-12-04 - s144: Outside", "### Next", "", "- no-arc goes on",
    ]


def test_without_an_arc_and_without_an_entry_outside_any_arc_the_fallback_is_printed(project, capsys):
    (project / TRACK / "sessions" / f"{entry_stem(144, 'Outside')}.md").unlink()

    rc, out, _ = _run(project, capsys=capsys)

    assert rc == 0
    assert out.splitlines()[-2:] == ["-- last session --", "(no entry yet)"]


# ---- schema 1 ------------------------------------------------------------------------------------

def test_an_arc_named_on_a_schema_1_register_is_refused(project, capsys):
    _write(project / TRACK / "handoff" / "registry.yaml", V1_REGISTER)

    rc, out, err = _run(project, "alpha", capsys=capsys)

    assert (rc, out) == (2, "")
    assert "arcs need register schema 2; this register is schema 1" in err


def test_a_schema_1_summary_still_reads_role_files_from_the_project_root(project, capsys):
    _write(project / TRACK / "handoff" / "registry.yaml", V1_REGISTER)
    _write(project / TRACK / "resume.yaml",
           "version: 1\nsteps:\n  - kind: region\n    role: current-status\n    title: \"-- shared --\"\n")

    rc, out, err = _run(project, capsys=capsys)

    assert (rc, err, out) == (0, "", "-- shared --\nshared status line\n")
