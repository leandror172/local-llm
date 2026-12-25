"""Recent sessions across arcs in the session summary — `kind: recent_sessions` (session-arcs step
2.2, slice B; ARC-D6, AB-D15).

"The session digest is GENERATED … each session entry now carries its own one-paragraph `summary:`,
authored once at handoff; 'recent sessions' renders the newest N across arcs." And: "Chronology
across arcs is a generated view sorted by entry timestamp, never a stored list." A later session may
correct an earlier summary in place — the view shows whatever the entry says now.

A new step kind in resume.yaml's list, with `count:` (default 5). Read from (user, 2026-12-08): this
checkout — the folder for sessions outside any arc and every arc folder it holds — plus each OPEN
arc's bound branch, so an arc that has not merged is in the view and an arc's newest entries are its
branch's. Nothing is fetched. One line per entry, newest first by its `written` timestamp: date,
handle, title, and the summary on one line. An entry that cannot be read is said on a `!` line.
Under a schema-1 register the step yields nothing.

A real scratch repository per test. Self-contained on purpose — the mutation tool copies one test
file plus conftest.py.
"""

import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from sessiontracking.entry import Entry, dump_entry, entry_stem
from sessiontracking.resume import cli

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTER = "version: 2\nroles: {}\n"
TRACK = ".claude"

S143 = "- 2026-12-01 s143 — Outside one: s143 summary."
S144 = "- 2026-12-05 s144 — Outside two: s144 summary."
ZD1 = "- 2026-12-02 ZD#1 — Delta one: ZD#1 summary."
ZA1 = "- 2026-12-03 ZA#999 — Alpha older: ZA#999 summary."
ZA2 = "- 2026-12-07 ZA#1000 — Alpha newest: ZA#1000 summary."
ZB1 = "- 2026-12-04 ZB#1 — Beta one: ZB#1 summary."
ZB2 = "- 2026-12-08 ZB#2 — Beta two: ZB#2 summary."
NEWEST_FIRST = [ZB2, ZA2, S144, ZB1, ZA1, ZD1, S143]


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _put(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _commit(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _config(repo: Path, count=None) -> None:
    more = f"    count: {count}\n" if count is not None else ""
    _put(repo, f"{TRACK}/resume.yaml",
         "version: 1\nsteps:\n  - kind: recent_sessions\n    title: \"-- recent --\"\n    fallback: \"(no session yet)\"\n" + more)


def _entry(repo: Path, folder: str, handle: str, number: int, title: str, day: int, summary: str = None) -> str:
    written = datetime(2026, 12, day, 9, 30, tzinfo=timezone.utc)
    rel = f"{TRACK}/{folder}/{entry_stem(number, title)}.md"
    _put(repo, rel, dump_entry(Entry(handle, title, written, summary or f"{handle} summary.", "### Next\n\n- go on\n")))
    return rel


def _arc(repo: Path, name: str, key: str, branch: str, status: str = "open") -> None:
    _put(repo, f"{TRACK}/arcs/{name}/arc.yaml", f"key: {key}\nstatus: {status}\nbranch: {branch}\ncreated: 2026-12-01\n")


@pytest.fixture
def repo(tmp_path) -> Path:
    """main holds: two sessions outside any arc; delta — closed — with one; beta, merged at its first
    entry. beta's branch has since written a second. alpha is on its own branch only, entries 999 and
    1000. main is checked out, with a ten-entry view configured."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
        _git(work, "config", key, value)
    _put(work, f"{TRACK}/handoff/registry.yaml", REGISTER)
    _config(work, 10)
    _entry(work, "sessions", "s143", 143, "Outside one", 1)
    _entry(work, "sessions", "s144", 144, "Outside two", 5)
    _put(work, f"{TRACK}/sessions/LATEST", "144-outside-two\n")
    _arc(work, "delta", "ZD", "main", status="closed")
    _entry(work, "arcs/delta/sessions", "ZD#1", 1, "Delta one", 2)
    _commit(work, "first")
    _git(work, "switch", "-q", "-c", "beta")
    _arc(work, "beta", "ZB", "beta")
    _entry(work, "arcs/beta/sessions", "ZB#1", 1, "Beta one", 4)
    _commit(work, "beta's first handoff")
    _git(work, "switch", "-q", "main")
    _git(work, "merge", "-q", "--ff-only", "beta")
    _git(work, "switch", "-q", "beta")
    _entry(work, "arcs/beta/sessions", "ZB#2", 2, "Beta two", 8)
    _commit(work, "beta's second handoff")
    _git(work, "switch", "-q", "-c", "alpha", "main")
    _arc(work, "alpha", "ZA", "alpha")
    _entry(work, "arcs/alpha/sessions", "ZA#999", 999, "Alpha older", 3)
    _entry(work, "arcs/alpha/sessions", "ZA#1000", 1000, "Alpha newest", 7)
    _commit(work, "alpha's handoffs")
    _git(work, "switch", "-q", "main")
    return work


def _lines(repo: Path, capsys, *argv: str) -> list:
    rc = cli.main(["--repo-root", str(repo), *argv])
    out = capsys.readouterr()
    assert (rc, out.err) == (0, ""), out.err
    return out.out.splitlines()


def test_every_source_is_read_and_the_entries_are_newest_first_by_their_timestamp(repo, capsys):
    """beta's second entry and both of alpha's are on no commit main holds; beta's first is on main
    AND on beta, and is listed once."""
    assert not (repo / TRACK / "arcs" / "alpha").exists()

    assert _lines(repo, capsys) == ["-- recent --"] + NEWEST_FIRST


def test_count_keeps_the_newest_across_every_source(repo, capsys):
    _config(repo, 3)

    assert _lines(repo, capsys) == ["-- recent --", ZB2, ZA2, S144]


def test_without_a_count_five_are_shown(repo, capsys):
    _config(repo)

    assert _lines(repo, capsys) == ["-- recent --"] + NEWEST_FIRST[:5]


def test_an_arcs_newest_entry_is_its_highest_number_not_its_last_name(repo, capsys):
    """With one entry asked for, one is read per source: alpha's must be 1000, which sorts before 999."""
    _git(repo, "branch", "-q", "-D", "beta")
    _config(repo, 1)

    assert _lines(repo, capsys) == ["-- recent --", ZA2]


def test_a_summary_of_several_lines_is_one_line_and_a_correction_made_in_place_is_shown(repo, capsys):
    _entry(repo, "sessions", "s145", 145, "Outside three", 9,
           "Measured 30% coverage.\n\n*(Corrected 2026-12-10 by s147: it was 17%.)*\n")

    assert _lines(repo, capsys)[1] == ("- 2026-12-09 s145 — Outside three: Measured 30% coverage. "
                                       "*(Corrected 2026-12-10 by s147: it was 17%.)*")


def test_an_entry_that_cannot_be_read_is_said_and_the_others_are_listed(repo, capsys):
    _put(repo, f"{TRACK}/sessions/145-broken.md", "no frontmatter here\n")

    lines = _lines(repo, capsys)

    assert lines[1:8] == NEWEST_FIRST
    assert lines[8].startswith(f"! {repo / TRACK / 'sessions' / '145-broken.md'} cannot be read: ")


def test_an_open_arcs_working_tree_copy_is_read_when_its_branch_is_gone(repo, capsys):
    _git(repo, "branch", "-q", "-D", "beta")

    assert _lines(repo, capsys) == ["-- recent --", ZA2, S144, ZB1, ZA1, ZD1, S143]


def test_in_an_arcs_own_summary_the_view_is_printed_too(repo, capsys):
    _git(repo, "switch", "-q", "beta")
    _config(repo, 2)

    lines = _lines(repo, capsys, "beta")

    assert lines[1:] == ["-- recent --", ZB2, ZA2]


def test_with_no_session_anywhere_the_fallback_is_printed(tmp_path, capsys):
    work = tmp_path / "empty"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _put(work, f"{TRACK}/handoff/registry.yaml", REGISTER)
    _config(work)

    assert _lines(work, capsys) == ["-- recent --", "(no session yet)"]


def test_under_a_schema_1_register_the_step_yields_nothing(repo, capsys):
    _put(repo, f"{TRACK}/handoff/registry.yaml", "version: 1\nroles: {}\n")

    assert _lines(repo, capsys) == ["-- recent --", "(no session yet)"]


def test_with_both_views_in_one_summary_the_refs_are_scanned_once(repo, capsys, monkeypatch):
    """The open-arc list and this view ask the same question of every ref; one summary asks it once."""
    from sessiontracking.handoff import gitio
    _put(repo, f"{TRACK}/resume.yaml", "version: 1\nsteps:\n  - kind: arcs\n  - kind: recent_sessions\n    count: 1\n")
    calls, real = [], subprocess.run
    monkeypatch.setattr(gitio.subprocess, "run", lambda command, *a, **k: calls.append(command[1]) or real(command, *a, **k))

    lines = _lines(repo, capsys)

    assert lines[-1] == ZB2 and any(line.startswith("ZA alpha — open") for line in lines)
    assert calls.count("for-each-ref") == 2          # the scan's own, and the list of refs beside it


def test_a_closed_arc_this_checkout_does_not_hold_is_not_read(repo, capsys):
    """The ruling reads each OPEN arc's branch. `side` closed an arc main never received."""
    _git(repo, "switch", "-q", "-c", "side")
    _arc(repo, "epsilon", "ZE", "side", status="closed")
    rel = _entry(repo, "arcs/epsilon/sessions", "ZE#1", 1, "Epsilon one", 10)
    _commit(repo, "an arc opened and closed on side")
    _git(repo, "switch", "-q", "main")
    assert "ZE#1" in _git(repo, "show", f"side:{rel}")

    assert not any("ZE#1" in line for line in _lines(repo, capsys))


def test_the_arc_whose_branch_is_checked_out_is_read_from_the_working_tree(repo, capsys):
    """A correction not committed yet is on no ref: the checkout's own arc is read as the files are."""
    _git(repo, "switch", "-q", "beta")
    _entry(repo, "arcs/beta/sessions", "ZB#2", 2, "Beta two", 8, "ZB#2 summary, corrected in place.")
    assert _git(repo, "status", "--porcelain") != ""

    assert "- 2026-12-08 ZB#2 — Beta two: ZB#2 summary, corrected in place." in _lines(repo, capsys)
