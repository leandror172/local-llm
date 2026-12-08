"""What the other refs say about ONE arc (session-arcs AB-D23; T-154 (a) and (c)).

`arcs.elsewhere.news_elsewhere` is the reader behind three refusals — a handoff's, `st-arc close`'s
and `st-arc bind`'s. It answers: which local branches and remote-tracking refs hold a readable record
of this arc that differs from this checkout's in `status` or `branch` AND is news here (the commit
that last changed it there is not in HEAD's history).

**Its cost is the point of T-154 (c).** The arc's name is known, so the one file is asked for on every
ref in ONE `git cat-file --batch` after ONE `git for-each-ref` — two git processes however many refs
there are. Each ref whose record differs then costs two more (`log -1`, `merge-base`). The reader it
replaced listed the arcs folder once per ref: 1.4 s on a repository with 34 refs, against 0.27 s.

The end-to-end refusals are in test_arc_exit.py. Self-contained on purpose — the mutation tool copies
one test file plus conftest.py.
"""

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from sessiontracking.arc import dump_arc, parse_arc
from sessiontracking.arcs import elsewhere
from sessiontracking.handoff import gitio
from sessiontracking.handoff.gitio import SubprocessGit

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

ARC_FILE = ".claude/arcs/alpha/arc.yaml"
OPEN_ON_ALPHA = "key: ZA\nstatus: open\nbranch: alpha\ncreated: 2026-12-01\n"


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _commit(repo: Path, rel: str, text: str, message: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    _git(repo, "add", rel)
    _git(repo, "commit", "-q", "-m", message)


def _record(**changes) -> str:
    return dump_arc(replace(parse_arc(OPEN_ON_ALPHA, source=ARC_FILE), **changes))


@pytest.fixture
def repo(tmp_path) -> Path:
    """`alpha` holds the arc, open and bound to itself, and is checked out."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
        _git(work, "config", key, value)
    _commit(work, "README.md", "# proj\n", "first")
    _git(work, "switch", "-q", "-c", "alpha")
    _commit(work, ARC_FILE, OPEN_ON_ALPHA, "start alpha")
    return work


def _branch_with(repo: Path, name: str, text: str = None) -> None:
    """A branch off `alpha`'s tip — with its own commit rewriting the record when ``text`` is given."""
    _git(repo, "switch", "-q", "-c", name, "alpha")
    if text is not None:
        _commit(repo, ARC_FILE, text, f"{name} rewrites the record")
    _git(repo, "switch", "-q", "alpha")


def _news(repo: Path):
    meta = parse_arc((repo / ARC_FILE).read_text(encoding="utf-8"), source=ARC_FILE)
    return elsewhere.news_elsewhere(SubprocessGit(repo), repo / ARC_FILE, meta)


@pytest.fixture
def git_calls(monkeypatch) -> list:
    """Every git process the adapter starts, as its argument list."""
    calls = []
    real = subprocess.run

    def counted(command, *args, **kwargs):
        calls.append(list(command))
        return real(command, *args, **kwargs)

    monkeypatch.setattr(gitio.subprocess, "run", counted)
    return calls


# ---- what is news --------------------------------------------------------------------------------

def test_a_ref_that_closed_the_arc_in_a_commit_head_lacks_is_news(repo):
    _branch_with(repo, "closer", _record(status="closed"))

    news = _news(repo)

    assert [(ref, meta.status, meta.branch) for ref, meta in news] == [("refs/heads/closer", "closed", "alpha")]


def test_a_ref_that_bound_the_arc_onward_in_a_commit_head_lacks_is_news(repo):
    _branch_with(repo, "onward", _record(branch="onward"))

    assert [(ref, meta.branch) for ref, meta in _news(repo)] == [("refs/heads/onward", "onward")]


def test_a_differing_record_whose_last_change_is_in_heads_history_is_not_news(repo):
    """HEAD rewrote the record after `older` branched: `older` differs, by being the arc's past."""
    _branch_with(repo, "older")
    _commit(repo, ARC_FILE, _record(branch="alpha", status="closed"), "close alpha here")

    assert _news(repo) == []


def test_a_ref_with_commits_head_lacks_but_an_older_record_is_not_news(repo):
    """`busy` went on WITHOUT touching the record: what is asked about is the record's last change,
    which HEAD holds — not the ref's tip, which it does not."""
    _git(repo, "switch", "-q", "-c", "busy", "alpha")
    _commit(repo, "busy.txt", "work\n", "busy works on")
    _git(repo, "switch", "-q", "alpha")
    _commit(repo, ARC_FILE, _record(status="closed"), "close alpha here")
    assert _git(repo, "rev-list", "--count", "alpha..busy") == "1"

    assert _news(repo) == []


def test_news_that_changes_neither_status_nor_branch_is_not_news(repo):
    _branch_with(repo, "retitled", _record(title="Renamed elsewhere"))

    assert _news(repo) == []


@pytest.mark.parametrize("text", ["key: [never closed\n", "key: ZA\nstatus: paused\nbranch: alpha\n"],
                         ids=["not-yaml", "not-a-record"])
def test_a_record_that_cannot_be_read_on_another_ref_is_not_news(repo, text):
    _branch_with(repo, "junk", text)

    assert _news(repo) == []


def test_a_ref_without_the_arc_and_one_where_its_file_is_a_folder_are_not_news(repo):
    _git(repo, "branch", "bare", "main")                       # no arcs folder at all
    _git(repo, "switch", "-q", "-c", "folder", "alpha")
    _git(repo, "rm", "-q", ARC_FILE)
    _commit(repo, f"{ARC_FILE}/inside.txt", "a folder where the file was\n", "arc.yaml becomes a folder")
    _git(repo, "switch", "-q", "alpha")

    assert _news(repo) == []


def test_news_is_listed_in_ref_order_one_row_per_ref(repo):
    _branch_with(repo, "zeta", _record(status="closed"))
    _branch_with(repo, "beta", _record(branch="beta"))
    _git(repo, "branch", "gamma", "zeta")                      # the same record on a second ref

    assert [ref for ref, _ in _news(repo)] == ["refs/heads/beta", "refs/heads/gamma", "refs/heads/zeta"]


# ---- what it costs (T-154 (c)) -------------------------------------------------------------------

@pytest.mark.parametrize("branches", [1, 12], ids=["one-ref-beside", "twelve-refs-beside"])
def test_with_no_differing_record_it_starts_two_git_processes_however_many_refs(repo, git_calls, branches):
    for n in range(branches):
        _git(repo, "branch", f"same-{n}", "alpha")
    del git_calls[:]

    assert _news(repo) == []

    assert [call[1] for call in git_calls] == ["for-each-ref", "cat-file"], git_calls


def test_each_differing_ref_costs_two_more_and_an_equal_one_none(repo, git_calls):
    _branch_with(repo, "onward", _record(branch="onward"))
    _branch_with(repo, "closer", _record(status="closed"))
    _git(repo, "branch", "same", "alpha")
    del git_calls[:]

    assert len(_news(repo)) == 2

    assert len(git_calls) == 2 + 2 * 2, git_calls


# ---- the words every caller shares ---------------------------------------------------------------

def test_says_names_each_ref_and_where_its_record_puts_the_arc(repo):
    _branch_with(repo, "closer", _record(status="closed"))
    _branch_with(repo, "onward", _record(branch="onward"))

    assert elsewhere.says(_news(repo)) == (
        "refs/heads/closer says it is closed, on branch 'alpha'; "
        "refs/heads/onward says it is bound to branch 'onward'")


def test_leftover_names_the_first_ref_and_leaves_the_deleting_to_the_user(repo):
    """A rebase or a squash-merge leaves a branch whose record HEAD never receives: merging is then
    the wrong remedy. The sentence is read by an agent, so it must not read as an order to delete."""
    _branch_with(repo, "closer", _record(status="closed"))

    assert elsewhere.leftover(_news(repo)) == (
        "If `closer`'s work already landed here another way (a squash-merge, a rebase), it is a leftover and "
        "merging it is the wrong remedy: deleting that branch clears this refusal. That is the user's "
        "decision — ask them, and delete nothing without their confirmation.")


@pytest.mark.parametrize("ref, name", [("refs/heads/main", "main"), ("refs/remotes/origin/feat/x", "origin/feat/x"),
                                       ("refs/tags/v1", "refs/tags/v1")])
def test_short_is_the_name_git_merge_takes(ref, name):
    assert elsewhere.short(ref) == name
