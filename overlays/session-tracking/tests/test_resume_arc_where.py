"""`st-resume <arc>` says which arc it is for, and where this checkout stands to it (session-arcs
step 2.1, slice C; ARC-D8, ARC-D11, ARC-D14).

The design's table, for `session-resume <arc>`:

| Where the session is      | resume                                                                  |
|---------------------------|-------------------------------------------------------------------------|
| on the arc's bound branch | ready                                                                   |
| on another branch         | offers `bind` here; WARNS if the arc's previous branch has commits this |
|                           | branch lacks (`git rev-list --count HEAD..<old>`)                       |
| on a detached HEAD        | reports it: no branch — create one, then `bind`                         |

"The tracking tools never create branches" and a skill named resume reads: every case prints the
summary and exits 0. The line is the summary's first; a warning line starts with `!`. The arc's
previous branch is the one its record names — the local branch and any remote-tracking copy of it,
as they are (nothing is fetched). A CLOSED arc is said to be closed, and is offered no `bind`.

A real scratch repository per test. Self-contained on purpose — the mutation tool copies one test
file plus conftest.py.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from sessiontracking.resume import cli

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTER = """\
version: 2
roles:
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
"""
CONFIG = "version: 1\nsteps:\n  - kind: region\n    role: arc-status\n    title: \"-- arc status --\"\n"
TRACK = ".claude"
ARC_DIR = f"{TRACK}/arcs/alpha"
ARC_FILE = f"{ARC_DIR}/arc.yaml"
SUMMARY = ["-- arc status --", "alpha status"]

ARC = "arc 'alpha' (ZA): open, bound to branch 'alpha'"
ON_IT = f"{ARC} — this checkout is on it."
ON_MAIN = (f"{ARC} — this checkout is on 'main'. A handoff for the arc is refused here: switch to 'alpha', or "
           f"move the arc here with `st-arc bind alpha`.")
DETACHED = (f"{ARC} — this worktree has no branch (a detached HEAD). Create one your usual way (or let your "
            f"harness do it), then move the arc to it with `st-arc bind alpha`.")
CLOSED = "arc 'alpha' (ZA): closed, last on branch 'alpha'."
AHEAD = ("! {ref} holds {count} this branch lacks: bound here, the arc would leave them behind — merge it "
         "first. (Refs are read as they are; nothing was fetched.)")
READ_FROM = "(arc 'alpha' is not in this checkout: read from refs/heads/alpha, as that ref is — nothing was fetched)"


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


def _work(repo: Path, branch: str, count: int) -> None:
    """``count`` commits on ``branch`` that main does not get; main is checked out again after."""
    _git(repo, "switch", "-q", branch)
    for n in range(count):
        _put(repo, f"{branch}-{n}.txt", "work\n")
        _commit(repo, f"{branch} work {n}")
    _git(repo, "switch", "-q", "main")


@pytest.fixture
def repo(tmp_path) -> Path:
    """`alpha` holds the arc (open, bound to alpha) and is merged into main; main is checked out."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
        _git(work, "config", key, value)
    _put(work, f"{TRACK}/handoff/registry.yaml", REGISTER)
    _put(work, f"{TRACK}/resume.yaml", CONFIG)
    _commit(work, "first")
    _git(work, "switch", "-q", "-c", "alpha")
    _put(work, ARC_FILE, "key: ZA\nstatus: open\nbranch: alpha\ncreated: 2026-12-01\n")
    _put(work, f"{ARC_DIR}/context.md", "<!-- arc:status -->\nalpha status\n<!-- /arc:status -->\n")
    _commit(work, "alpha's arc")
    _git(work, "switch", "-q", "main")
    _git(work, "merge", "-q", "--ff-only", "alpha")
    return work


def _lines(repo: Path, capsys) -> list:
    rc = cli.main(["--repo-root", str(repo), "alpha"])
    out = capsys.readouterr()
    assert (rc, out.err) == (0, "")
    return out.out.splitlines()


def test_on_the_arcs_bound_branch_the_first_line_says_so_and_nothing_warns(repo, capsys):
    _git(repo, "switch", "-q", "alpha")

    assert _lines(repo, capsys) == [ON_IT] + SUMMARY


def test_on_another_branch_bind_is_offered_and_a_merged_previous_branch_warns_nothing(repo, capsys):
    assert _git(repo, "rev-list", "--count", "HEAD..alpha") == "0"

    assert _lines(repo, capsys) == [ON_MAIN] + SUMMARY


def test_a_previous_branch_with_commits_this_one_lacks_is_warned_about_with_their_number(repo, capsys):
    _work(repo, "alpha", 2)

    assert _lines(repo, capsys) == [ON_MAIN, AHEAD.format(ref="refs/heads/alpha", count="2 commits")] + SUMMARY


def test_a_remote_tracking_copy_of_the_previous_branch_is_counted_too_and_one_commit_is_singular(repo, capsys):
    _work(repo, "alpha", 1)
    _git(repo, "update-ref", "refs/remotes/origin/alpha", "alpha")
    _git(repo, "branch", "-q", "-f", "alpha", "main")

    assert _lines(repo, capsys) == [ON_MAIN, AHEAD.format(ref="refs/remotes/origin/alpha", count="1 commit")] + SUMMARY


def test_a_branch_that_is_not_the_arcs_previous_one_is_not_counted(repo, capsys):
    _git(repo, "branch", "-q", "other", "main")
    _work(repo, "other", 3)

    assert _lines(repo, capsys) == [ON_MAIN] + SUMMARY


def test_on_a_detached_head_it_is_reported_and_the_summary_is_still_printed(repo, capsys):
    _work(repo, "alpha", 1)
    _git(repo, "switch", "-q", "--detach", "main")

    assert _lines(repo, capsys) == [DETACHED, AHEAD.format(ref="refs/heads/alpha", count="1 commit")] + SUMMARY


def test_a_closed_arc_is_said_to_be_closed_and_is_offered_no_bind(repo, capsys):
    _work(repo, "alpha", 1)
    _put(repo, ARC_FILE, "key: ZA\nstatus: closed\nbranch: alpha\ncreated: 2026-12-01\n")
    _commit(repo, "close alpha")

    assert _lines(repo, capsys) == [CLOSED] + SUMMARY


def test_an_arc_read_from_its_branch_gets_the_line_the_warning_and_then_where_it_was_read(repo, capsys):
    """main without the arc's folder: the record is the ref's, and that ref is one commit ahead."""
    _git(repo, "reset", "-q", "--hard", "main~1")
    assert not (repo / ARC_DIR).exists()

    assert _lines(repo, capsys) == [ON_MAIN, AHEAD.format(ref="refs/heads/alpha", count="1 commit"), READ_FROM] + SUMMARY
