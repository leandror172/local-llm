"""The open-arc list in the session summary — `kind: arcs` (session-arcs step 2.2, slice A; ARC-D8).

"Resume from master lists open arcs with their derived state — 'P3 — open, `feat/p3-d10-freeze`,
4 ahead of master', or 'open, no current branch'." An arc stores only `status` and `branch`; the
rest is asked of git when the summary is made, so it cannot go stale.

A new step kind in resume.yaml's v1 list (user, 2026-12-08), read from EVERY ref as `st-arc list`
reads them (user, 2026-12-08) — so an arc that has not merged into this branch is listed. Nothing is
fetched. Per open arc, one line: key, folder name, its branch, and — against the remote's default
branch (`refs/remotes/origin/HEAD`) — how many commits ahead it is, or that it is merged. Closed
arcs are not listed. A line starting `!` says refs disagree on where an arc is, or that a record
cannot be read. With an arc NAMED the step is skipped whole: that summary is the arc's own. Under a
schema-1 register it yields nothing.

A real scratch repository per test. Self-contained on purpose — the mutation tool copies one test
file plus conftest.py.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from sessiontracking.resume import cli

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTER = "version: 2\nroles: {}\n"
V1_REGISTER = "version: 1\nroles: {}\n"
CONFIG = ("version: 1\nsteps:\n  - kind: arcs\n    title: \"-- arcs --\"\n    fallback: \"(no open arc)\"\n"
          "  - kind: text\n    lines: [END]\n")
TRACK = ".claude"
HEAD40 = "0123456789abcdef0123456789abcdef01234567"

ALPHA = "ZA alpha — open, `alpha`, 2 ahead of origin/main"
BETA = "ZB beta — open, `beta`, merged into origin/main"
GAMMA = "ZG gamma — open, no current branch (its record names `gamma`)"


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


def _record(key: str, branch: str, status: str = "open", **more) -> str:
    extra = "".join(f"{name}: {value}\n" for name, value in more.items())
    return f"key: {key}\nstatus: {status}\nbranch: {branch}\ncreated: 2026-12-01\n{extra}"


def _arc(repo: Path, name: str, text: str) -> None:
    _put(repo, f"{TRACK}/arcs/{name}/arc.yaml", text)
    _commit(repo, f"arc {name}")


def _publish_main(repo: Path) -> None:
    """`origin/main` at main, and `origin/HEAD` naming it — what a clone or `remote set-head` leaves."""
    _git(repo, "update-ref", "refs/remotes/origin/main", "main")
    _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")


@pytest.fixture
def repo(tmp_path) -> Path:
    """main (published as origin/main) holds: beta — its branch merged; gamma — its branch gone;
    delta — closed. alpha is on its own branch only, two commits ahead. main is checked out."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
        _git(work, "config", key, value)
    _put(work, f"{TRACK}/handoff/registry.yaml", REGISTER)
    _put(work, f"{TRACK}/resume.yaml", CONFIG)
    _commit(work, "first")
    _git(work, "switch", "-q", "-c", "beta")
    _arc(work, "beta", _record("ZB", "beta"))
    _git(work, "switch", "-q", "main")
    _git(work, "merge", "-q", "--ff-only", "beta")
    _arc(work, "gamma", _record("ZG", "gamma"))
    _arc(work, "delta", _record("ZD", "main", status="closed"))
    _publish_main(work)
    _git(work, "switch", "-q", "-c", "alpha")
    _arc(work, "alpha", _record("ZA", "alpha"))
    _put(work, "alpha.txt", "work\n")
    _commit(work, "alpha works")
    _git(work, "switch", "-q", "main")
    return work


def _lines(repo: Path, capsys, *argv: str) -> list:
    rc = cli.main(["--repo-root", str(repo), *argv])
    out = capsys.readouterr()
    assert (rc, out.err) == (0, ""), out.err
    return out.out.splitlines()


def test_open_arcs_are_listed_with_their_branchs_state_and_closed_ones_are_not(repo, capsys):
    """alpha is on no commit main holds: it is seen on its own ref."""
    assert not (repo / TRACK / "arcs" / "alpha").exists()

    assert _lines(repo, capsys) == ["-- arcs --", ALPHA, BETA, GAMMA, "END"]


def test_one_commit_ahead_is_said_as_one(repo, capsys):
    _git(repo, "branch", "-q", "-f", "alpha", "alpha~1")

    assert _lines(repo, capsys)[1] == "ZA alpha — open, `alpha`, 1 ahead of origin/main"


def test_a_branch_left_only_as_a_remote_tracking_copy_is_named_as_that(repo, capsys):
    _git(repo, "update-ref", "refs/remotes/origin/alpha", "alpha")
    _git(repo, "branch", "-q", "-D", "alpha")

    assert _lines(repo, capsys)[1] == "ZA alpha — open, `origin/alpha` (no local branch), 2 ahead of origin/main"


def test_without_a_remote_default_branch_no_state_is_derived(repo, capsys):
    _git(repo, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")

    assert _lines(repo, capsys) == ["-- arcs --", "ZA alpha — open, `alpha`", "ZB beta — open, `beta`", GAMMA, "END"]


def test_with_an_arc_named_the_list_is_skipped_whole(repo, capsys):
    _git(repo, "switch", "-q", "beta")

    lines = _lines(repo, capsys, "beta")

    assert lines == ["arc 'beta' (ZB): open, bound to branch 'beta' — this checkout is on it.", "END"]


def test_with_no_open_arc_the_steps_fallback_is_printed(repo, capsys):
    _git(repo, "branch", "-q", "-D", "alpha")
    for name, key, branch in (("beta", "ZB", "beta"), ("gamma", "ZG", "gamma")):
        _put(repo, f"{TRACK}/arcs/{name}/arc.yaml", _record(key, branch, status="closed"))
    _commit(repo, "close them")
    _git(repo, "branch", "-q", "-f", "beta", "main")

    assert _lines(repo, capsys) == ["-- arcs --", "(no open arc)", "END"]


def test_refs_that_disagree_on_where_an_arc_is_are_flagged(repo, capsys):
    """`other` re-bound gamma in a commit main lacks: two records, each on a branch that is not its own."""
    _git(repo, "switch", "-q", "-c", "other")
    _arc(repo, "gamma", _record("ZG", "elsewhere"))
    _git(repo, "switch", "-q", "main")

    lines = _lines(repo, capsys)

    assert lines[3] == GAMMA
    assert lines[4] == ("! gamma: refs disagree on where it is — refs/heads/other says it is bound to branch "
                        "'elsewhere' (`st-arc list` shows every record)")


def test_refs_that_differ_only_in_the_harvest_boundary_are_not_flagged(repo, capsys):
    """After a routine sync a sibling holds an older copy of the record — same status, same branch."""
    _git(repo, "switch", "-q", "-c", "sibling")
    _git(repo, "switch", "-q", "main")
    _arc(repo, "gamma", _record("ZG", "gamma", last_handoff_head=HEAD40))

    assert _lines(repo, capsys) == ["-- arcs --", ALPHA, "ZB beta — open, `beta`, merged into origin/main", GAMMA, "END"]


def test_a_record_that_cannot_be_read_is_said(repo, capsys):
    _git(repo, "switch", "-q", "-c", "junk")
    _arc(repo, "broken", "key: [never closed\n")
    _git(repo, "switch", "-q", "main")

    lines = _lines(repo, capsys)

    assert lines[-2].startswith("! broken: its record cannot be read (refs/heads/junk): ")


def test_under_a_schema_1_register_the_step_yields_nothing(repo, capsys):
    _put(repo, f"{TRACK}/handoff/registry.yaml", V1_REGISTER)

    assert _lines(repo, capsys) == ["-- arcs --", "(no open arc)", "END"]
