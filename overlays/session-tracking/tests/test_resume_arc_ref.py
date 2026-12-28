"""`st-resume <arc>` when the arc's folder is NOT in the working tree (session-arcs step 2.1, slice B;
ARC-D11, ARC-D14).

"In-branch mode, a worktree created from master may not contain the arc's unmerged files at all, so
resume reads them from the arc's bound branch with `git show <branch>:<path>`, without touching the
working tree." Which ref is that branch (user, 2026-12-08): the SELF-CONSISTENT one — among the refs
holding a record of the arc, the one whose `arc.yaml` names that same branch; a local branch before
its remote-tracking copy. With none, or several, resume says what each ref says and reads none.

What is read from the ref is the ARC's: its `scope: arc` regions — its Next region among them, which
`log_next` shows under the entry's heading (the Phase 2 Exit's finding 1) — and its session entries. Shared
regions are this checkout's own, always. Nothing is fetched, and nothing in the working tree is
written. When the folder IS in the working tree it is read from there, whatever other refs hold
(slice A).

A real scratch repository per test. Self-contained on purpose — the mutation tool copies one test
file plus conftest.py.
"""

import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from sessiontracking.entry import Entry, EntrySlots, dump_entry, entry_stem, render_body
from sessiontracking.resume import cli

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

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
  - kind: region
    role: arc-status
    title: "-- arc status --"
    fallback: "(no arc status)"
  - kind: log_next
    role: arc-next
    title: "-- last session --"
    fallback: "(no entry yet)"
"""
TRACK = ".claude"
ARC_DIR = f"{TRACK}/arcs/alpha"
ARC_FILE = f"{ARC_DIR}/arc.yaml"
READ_FROM = "(arc 'alpha' is not in this checkout: read from {ref}, as that ref is — nothing was fetched)"
ON_MAIN = ("arc 'alpha' (ZA): open, bound to branch 'alpha' — this checkout is on 'main'. A handoff for the arc is "
           "refused here: switch to 'alpha', or move the arc here with `st-arc bind alpha`.")
AHEAD = ("! refs/heads/alpha holds 1 commit this branch lacks: bound here, the arc would leave them behind — merge "
         "it first. (Refs are read as they are; nothing was fetched.)")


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


def _shared(text: str) -> str:
    return f"<!-- ref:current-status -->\n{text}\n<!-- /ref:current-status -->\n"


def _status(text: str) -> str:
    return f"<!-- arc:status -->\n{text}\n<!-- /arc:status -->\n"


def _next(text: str) -> str:
    """The arc's Next region; ``""`` leaves it empty, as `st-arc start` scaffolds it."""
    return f"<!-- arc:next -->\n{text + chr(10) if text else ''}<!-- /arc:next -->\n"


ALPHAS_NEXT = "alpha's next, on alpha"


def _record(branch: str) -> str:
    return f"key: ZA\nstatus: open\nbranch: {branch}\ncreated: 2026-12-01\n"


def _entry(number: int, title: str, next_item: str) -> str:
    slots = EntrySlots(summary=f"{title}.", what_was_done=["did it"], next=[next_item], gotchas=["a gotcha"])
    written = datetime(2026, 12, 6, 9, 30, tzinfo=timezone.utc)
    return dump_entry(Entry(f"ZA#{number}", title, written, slots.summary, render_body(slots)))


def _write_arc(repo: Path, branch: str, status: str, entries, next_text: str = ALPHAS_NEXT) -> None:
    _put(repo, ARC_FILE, _record(branch))
    _put(repo, f"{ARC_DIR}/context.md", _status(status) + _next(next_text))
    for number, title, next_item in entries:
        _put(repo, f"{ARC_DIR}/sessions/{entry_stem(number, title)}.md", _entry(number, title, next_item))


@pytest.fixture
def repo(tmp_path) -> Path:
    """main holds the register, the step list and the shared context. `alpha` — one commit ahead —
    holds the arc: bound to alpha, entries 999 and 1000, and ITS OWN edit of the shared context. main
    is checked out: the arc's folder is not in the working tree."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
        _git(work, "config", key, value)
    _put(work, f"{TRACK}/handoff/registry.yaml", REGISTER)
    _put(work, f"{TRACK}/resume.yaml", CONFIG)
    _put(work, f"{TRACK}/context.md", _shared("shared, as main has it"))
    _commit(work, "first")
    _git(work, "switch", "-q", "-c", "alpha")
    _write_arc(work, "alpha", "alpha status, on alpha", [(999, "Older", "old next"), (1000, "Newest", "alpha goes on")])
    _put(work, f"{TRACK}/context.md", _shared("shared, as ALPHA has it"))
    _commit(work, "alpha's arc")
    _git(work, "switch", "-q", "main")
    assert not (work / ARC_DIR).exists()
    return work


def _run(repo: Path, *argv: str, capsys):
    rc = cli.main(["--repo-root", str(repo), *argv])
    out = capsys.readouterr()
    return rc, out.out, out.err


def _tree(repo: Path) -> dict:
    return {str(p.relative_to(repo)): p.read_bytes() for p in repo.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(repo).parts}


# ---- read from the bound branch ------------------------------------------------------------------

def test_an_arc_not_in_the_working_tree_is_read_from_its_bound_branch_and_says_so(repo, capsys):
    before = _tree(repo)

    rc, out, err = _run(repo, "alpha", capsys=capsys)

    assert (rc, err) == (0, "")
    assert out.splitlines() == [
        ON_MAIN, AHEAD,                                         # slice C: tests/test_resume_arc_where.py
        READ_FROM.format(ref="refs/heads/alpha"),
        "-- shared --", "shared, as main has it",               # shared: this checkout's own, never the ref's
        "-- arc status --", "alpha status, on alpha",
        "-- last session --", "## 2026-12-06 - ZA#1000: Newest", "### Next", ALPHAS_NEXT,  # the entry's own Next is not
    ]
    assert _tree(repo) == before and _git(repo, "status", "--porcelain") == ""


def test_with_the_local_branch_gone_its_remote_tracking_copy_is_read(repo, capsys):
    _git(repo, "update-ref", "refs/remotes/origin/alpha", "alpha")
    _git(repo, "branch", "-q", "-D", "alpha")

    rc, out, _ = _run(repo, "alpha", capsys=capsys)

    assert rc == 0
    assert out.splitlines()[2] == READ_FROM.format(ref="refs/remotes/origin/alpha")
    assert "alpha status, on alpha" in out and "ZA#1000: Newest" in out and ALPHAS_NEXT in out


def test_the_local_branch_is_read_before_its_remote_tracking_copy(repo, capsys):
    """The remote copy is one handoff behind: the local branch is the arc's latest in this clone."""
    _git(repo, "update-ref", "refs/remotes/origin/alpha", "alpha")
    _git(repo, "switch", "-q", "alpha")
    _write_arc(repo, "alpha", "alpha status, LOCAL and newer", [(1001, "Local", "local goes on")])
    _commit(repo, "a handoff not pushed yet")
    _git(repo, "switch", "-q", "main")

    rc, out, _ = _run(repo, "alpha", capsys=capsys)

    assert rc == 0
    assert READ_FROM.format(ref="refs/heads/alpha") in out.splitlines()
    assert "alpha status, LOCAL and newer" in out and "ZA#1001: Local" in out


def test_a_ref_holding_the_arc_under_another_branchs_name_is_not_read(repo, capsys):
    """`copy` holds the folder, but its record says the arc is on `alpha` — and no `alpha` is left."""
    _git(repo, "branch", "-q", "-m", "alpha", "copy")

    rc, out, err = _run(repo, "alpha", capsys=capsys)

    assert (rc, out) == (2, "")
    assert "arc 'alpha' is not in this checkout, and no ref names itself as its branch" in err
    assert "refs/heads/copy says it is bound to branch 'alpha'" in err
    assert "nothing was fetched" in err


def test_two_branches_each_naming_itself_are_both_said_and_neither_is_read(repo, capsys):
    _git(repo, "switch", "-q", "-c", "beta", "alpha")
    _write_arc(repo, "beta", "alpha status, on BETA", [])
    _commit(repo, "bind alpha to beta")
    _git(repo, "switch", "-q", "main")

    rc, out, err = _run(repo, "alpha", capsys=capsys)

    assert (rc, out) == (2, "")
    assert "arc 'alpha' is not in this checkout, and 2 refs each name themselves as its branch" in err
    assert ("refs/heads/alpha says it is bound to branch 'alpha'; "
            "refs/heads/beta says it is bound to branch 'beta'") in err


def test_an_arc_no_ref_holds_is_refused_saying_so(repo, capsys):
    rc, out, err = _run(repo, "gamma", capsys=capsys)

    assert (rc, out) == (2, "")
    assert "arc 'gamma' is not in this checkout, and no branch this clone has holds it" in err
    assert "nothing was fetched" in err


# ---- what is, and is not, read from the ref ------------------------------------------------------

def test_an_arc_in_the_working_tree_is_read_from_there_whatever_other_refs_hold(repo, capsys):
    """Slice A's path, and this file's control: `here` holds the folder, with its own text."""
    _git(repo, "switch", "-q", "-c", "here", "alpha")
    _write_arc(repo, "here", "alpha status, in the working tree", [(1001, "Here", "here goes on")])
    _commit(repo, "bind alpha to here")

    rc, out, _ = _run(repo, "alpha", capsys=capsys)

    assert rc == 0
    assert "read from" not in out
    assert "alpha status, in the working tree" in out and "ZA#1001: Here" in out
    assert "shared, as ALPHA has it" in out                       # here's own working tree, shared file too


def test_an_arc_role_whose_file_the_ref_lacks_is_a_named_error(repo, capsys):
    _git(repo, "switch", "-q", "alpha")
    _git(repo, "rm", "-q", f"{ARC_DIR}/context.md")
    _git(repo, "commit", "-q", "-m", "alpha loses its context")
    _git(repo, "switch", "-q", "main")

    rc, out, err = _run(repo, "alpha", capsys=capsys)

    assert (rc, out) == (2, "")
    assert f"role 'arc-status' points at a file refs/heads/alpha does not hold: {ARC_DIR}/context.md" in err


def test_a_newest_entry_on_the_ref_that_cannot_be_read_is_said_and_the_summary_goes_on(repo, capsys):
    _git(repo, "switch", "-q", "alpha")
    _put(repo, f"{ARC_DIR}/sessions/1001-broken.md", "no frontmatter here\n")
    _commit(repo, "a broken entry")
    _git(repo, "switch", "-q", "main")

    rc, out, _ = _run(repo, "alpha", capsys=capsys)

    assert rc == 0
    assert f"(the newest entry, refs/heads/alpha:{ARC_DIR}/sessions/1001-broken.md, cannot be read: " in out
    assert "ZA#1000" not in out


def test_an_arc_on_the_ref_with_no_entry_yet_prints_the_fallback(repo, capsys):
    _git(repo, "switch", "-q", "alpha")
    _git(repo, "rm", "-q", "-r", f"{ARC_DIR}/sessions")
    _put(repo, f"{ARC_DIR}/context.md", _status("alpha status, on alpha") + _next(""))  # and no Next either
    _git(repo, "add", f"{ARC_DIR}/context.md")
    _git(repo, "commit", "-q", "-m", "no entries")
    _git(repo, "switch", "-q", "main")

    rc, out, _ = _run(repo, "alpha", capsys=capsys)

    assert rc == 0
    assert out.splitlines()[-2:] == ["-- last session --", "(no entry yet)"]
