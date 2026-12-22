# test_harvest_golden.py
#
# Golden-output characterization of handoff-harvest.sh — session-arcs build step 0.1.
#
# Every test asserts the WHOLE observable result with exact equality: exit code, stdout
# (order, duplicates and trailing newline included) and stderr. `test_harvest.py` keeps the
# older substring contract tests; these goldens are what a port must reproduce.
#
# Implementation seam: `harvest` is parametrized over IMPLEMENTATIONS — the in-process Python port
# (`sessiontracking.handoff.harvest`, `st-harvest`, step 0.3) and, since step 0.7, the shipped
# script, now a thin POSIX wrapper that execs `st-harvest` (the `st_engine` launchers, first on
# PATH). Every golden runs against both. Where a decision changed the answer — AB-D1 (list with
# `--first-parent --no-merges`), AB-D8 (match the boundary on the SUBJECT only), AB-D9 (the
# fallback lists the same way) — the golden expects the port's output; until 0.7 the wrapper
# variant ran the bash itself and held those goldens as strict xfails, retired with the bash.
#
# Hermeticity: git runs through subprocess with a scrubbed environment (no inherited GIT_*,
# no global or system config) and strictly increasing commit dates, so `git log` ordering
# across merges is defined rather than left to same-second ties.

import functools
import io
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

SCRIPT = Path(__file__).parent.parent / "files" / "handoff-harvest.sh"
#: The register the overlay ships, copied into every repository here so that it is a tracked project.
REGISTER = Path(__file__).parent.parent / "files" / "registry.yaml"
EPOCH = 1_700_000_000
FALLBACK_NOTE = (
    "handoff-harvest: no 'chore(session-handoff): session ' commit found; "
    "falling back to last 20 commits\n"
)


@dataclass(frozen=True)
class Outcome:
    returncode: int
    stdout: str
    stderr: str


class Repo:
    """A throwaway git repo with deterministic commit dates and an isolated config."""

    def __init__(self, root: Path):
        self.root = root
        self._clock = EPOCH
        self.git("init", "-q", "-b", "master")
        self.commit("init")
        # A TRACKED project (step 4.2, AB-D37 (5)): st-harvest refuses one that holds no register, though it reads
        # none without --arc. Untracked by git: no commit holds it, so every listing is as before.
        register = root / ".claude" / "handoff" / "registry.yaml"
        register.parent.mkdir(parents=True)
        shutil.copy(REGISTER, register)

    def env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        stamp = f"@{self._clock} +0000"
        env.update(
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.com",
            GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.com",
            GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp,
            LC_ALL="C.UTF-8",
        )
        return env

    def git(self, *args: str) -> str:
        self._clock += 60
        return subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True, text=True, check=True, env=self.env(),
        ).stdout

    def commit(self, message: str) -> None:
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def branch(self, name: str, start: str = "HEAD") -> None:
        self.git("checkout", "-q", "-b", name, start)

    def checkout(self, name: str) -> None:
        self.git("checkout", "-q", name)

    def merge(self, name: str, message: str) -> None:
        self.git("merge", "-q", "--no-ff", "-m", message, name)


def _run_wrapper(repo: Repo, *, engine: Path) -> Outcome:
    script = repo.root / ".claude" / "tools" / SCRIPT.name
    script.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(SCRIPT, script)
    script.chmod(0o755)
    # Bytes, decoded explicitly: text=True would apply universal-newline translation.
    env = repo.env()
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    # cwd = the fixture's parent: the root must come from the script's location, and a wrapper
    # that wrongly used $PWD must never reach pytest's cwd (a REAL repository).
    proc = subprocess.run([str(script)], capture_output=True, env=env, cwd=repo.root.parent)
    return Outcome(proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8"))


def _run_python(repo: Repo) -> Outcome:
    # Imported here so the wrapper variant still collects if the port fails to import.
    from sessiontracking.handoff import harvest

    out, err = io.StringIO(), io.StringIO()
    # The port's git subprocesses inherit os.environ: give them the repo's hermetic one.
    with mock.patch.dict(os.environ, repo.env(), clear=True):
        returncode = harvest.main(["--repo-root", str(repo.root)], out=out, err=err)
    return Outcome(returncode, out.getvalue(), err.getvalue())


IMPLEMENTATIONS = {"python": _run_python, "wrapper": _run_wrapper}


@pytest.fixture(params=sorted(IMPLEMENTATIONS))
def harvest(request, st_engine):
    if request.param == "wrapper":
        return functools.partial(_run_wrapper, engine=st_engine)
    return IMPLEMENTATIONS[request.param]


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path)


def lines(*subjects: str) -> str:
    return "".join(f"{s}\n" for s in subjects)


# ---- linear history -----------------------------------------------------------

def test_lists_commits_after_the_handoff_newest_first(repo, harvest):
    repo.commit("feat: before")
    repo.commit("chore(session-handoff): session 88 — previous")
    repo.commit("fix: after")
    repo.commit("feat: newest")

    assert harvest(repo) == Outcome(0, lines("feat: newest", "fix: after"), "")


def test_newest_of_several_handoffs_is_the_boundary(repo, harvest):
    repo.commit("chore(session-handoff): session 87 — older")
    repo.commit("feat: between")
    repo.commit("chore(session-handoff): session 88 — newest")
    repo.commit("fix: after newest")

    assert harvest(repo) == Outcome(0, lines("fix: after newest"), "")


def test_head_is_the_handoff_prints_nothing(repo, harvest):
    repo.commit("feat: work")
    repo.commit("chore(session-handoff): session 88 — this session")

    assert harvest(repo) == Outcome(0, "", "")


def test_no_handoff_falls_back_to_exactly_the_last_20(repo, harvest):
    for i in range(1, 25):
        repo.commit(f"feat: commit {i:02d}")

    expected = lines(*(f"feat: commit {i:02d}" for i in range(24, 4, -1)))
    assert harvest(repo) == Outcome(0, expected, FALLBACK_NOTE)


def test_prefix_without_session_word_is_not_a_boundary(repo, harvest):
    repo.commit("chore(session-handoff): session 95 — real handoff")
    repo.commit("feat: work A")
    repo.commit("chore(session-handoff): tweak manifest")
    repo.commit("feat: work B")

    assert harvest(repo) == Outcome(
        0, lines("feat: work B", "chore(session-handoff): tweak manifest", "feat: work A"), ""
    )


def test_subject_is_the_first_paragraph_folded_onto_one_line(repo, harvest):
    repo.commit("chore(session-handoff): session 88 — previous")
    repo.commit("feat: line one\nline two\n\nbody paragraph")

    assert harvest(repo) == Outcome(0, lines("feat: line one line two"), "")


# ---- the three merge shapes (build plan step 0.1) -------------------------------

def test_shape1_merge_landing_after_a_handoff(repo, harvest):
    """The live `71c1fa0` shape: s140 handed off on its branch, PR #94 merged it with a merge
    commit, and the next branch started from that merge. The boundary is found THROUGH the
    merge's second parent — the handoff is not on HEAD's first-parent chain — and the merge
    itself was credited to the next session — until AB-D1 dropped merges from the listing. The
    golden also guards the boundary: a first-parent boundary search finds no handoff here and
    falls back (mutation H3)."""
    repo.branch("feat/p3-d1-freeze")
    repo.commit("feat: s140 work")
    repo.commit("chore(session-handoff): session 140 — P3-D1 frozen")
    repo.checkout("master")
    repo.merge("feat/p3-d1-freeze", "PR: P3-D1 FROZEN on (B)")
    repo.branch("feat/p3-d10-freeze")
    repo.commit("docs(P3-D10): frozen")
    repo.commit("feat(P3-D1): graduate the locator")

    assert harvest(repo) == Outcome(
        0,
        lines("feat(P3-D1): graduate the locator", "docs(P3-D10): frozen"),
        "",
    )


def test_shape2_arc_merges_master_then_commits(repo, harvest):
    """Master's own work, brought in by the merge, was credited to the arc; AB-D1 lists the arc's
    own commits only — the case `--no-merges` alone does not fix. (0.1 pinned the bash's DATE
    order across the interleaved lines below; on a first-parent chain the order is forced.) The two lines of
    work interleave in time (m1 < a1 < m2), as concurrent branches do, so the listing is in
    commit-DATE order across both parents — not topological order, which would keep each
    line together. FOUND BY A SURVIVING MUTATION: with each branch's commits made in one
    burst, `--topo-order` left every golden green."""
    repo.commit("chore(session-handoff): session 10 — base")
    repo.branch("arc")
    repo.checkout("master")
    repo.commit("master: m1")
    repo.checkout("arc")
    repo.commit("arc: a1")
    repo.checkout("master")
    repo.commit("master: m2")
    repo.checkout("arc")
    repo.merge("master", "Merge master into arc")
    repo.commit("arc: a2")

    assert harvest(repo) == Outcome(
        0,
        lines("arc: a2", "arc: a1"),
        "",
    )


def test_shape3_arc_moves_to_a_new_branch_after_the_old_one_merged(repo, harvest):
    """The arc's old branch merged into master alongside another PR; the arc continues on a
    new branch. Both PR merges and the other PR's commit were credited to the new session; under
    AB-D1 only the new branch's own commits are."""
    repo.branch("feat-a")
    repo.commit("a: a1")
    repo.commit("chore(session-handoff): session 20 — arc on feat-a")
    repo.branch("feat-other", "master")
    repo.commit("other: o1")
    repo.checkout("master")
    repo.merge("feat-other", "Merge PR other")
    repo.merge("feat-a", "Merge PR a")
    repo.branch("feat-b")
    repo.commit("b: b1")
    repo.commit("b: b2")

    assert harvest(repo) == Outcome(
        0, lines("b: b2", "b: b1"), ""
    )


def test_newer_foreign_handoff_merged_in_becomes_the_boundary(repo, harvest):
    """Single-writer hazard #3. The arc has its own handoff (s10); master gains a newer one from
    another session (s11); the arc merges master. The boundary search walks second parents
    and picks s11 by date, so the arc's ALREADY-handed-off commits — s10 itself included —
    are credited again. AB-D1 changes the listing (the merge goes), NOT this boundary: s10 and
    the commits before it are still re-credited — arcs fix that with `last_handoff_head`."""
    repo.branch("arc")
    repo.commit("arc: a0")
    repo.commit("chore(session-handoff): session 10 — the arc's own")
    repo.commit("arc: a1")
    repo.checkout("master")
    repo.commit("master: m1")
    repo.commit("chore(session-handoff): session 11 — another session")
    repo.checkout("arc")
    repo.merge("master", "Merge master into arc")
    repo.commit("arc: a2")

    assert harvest(repo) == Outcome(
        0,
        lines("arc: a2", "arc: a1",
              "chore(session-handoff): session 10 — the arc's own", "arc: a0"),
        "",
    )


# ---- decided changes (AB-D8, AB-D9) ------------------------------------------------

def test_a_body_line_quoting_a_handoff_is_not_a_boundary(repo, harvest):
    """AB-D8 FLIP. The bash's `--grep` matches any line of the message, so a commit whose BODY
    starts a line with the handoff prefix became the boundary, and the commits before it
    (including itself) vanished from the harvest without a word. The port matches the SUBJECT."""
    repo.commit("chore(session-handoff): session 5 — real")
    repo.commit("feat: w1")
    repo.commit("docs: quote a handoff\n\nchore(session-handoff): session 6 — quoted in body")
    repo.commit("feat: w2")

    assert harvest(repo) == Outcome(0, lines("feat: w2", "docs: quote a handoff", "feat: w1"), "")


def test_fallback_lists_first_parent_non_merges(repo, harvest):
    """AB-D9 FLIP. With no handoff anywhere, the fallback lists the same way as after a boundary:
    the merge and the commit it brought in are not this line's. (The bash listed all four.)"""
    repo.branch("feat")
    repo.commit("feat: f1")
    repo.checkout("master")
    repo.merge("feat", "Merge PR f")
    repo.commit("main: c1")

    assert harvest(repo) == Outcome(0, lines("main: c1", "init"), FALLBACK_NOTE)


# ---- an amend is not the boundary (AB-D21 (6)) -------------------------------------------------
# The subjects come from the ENGINE's own `_commit_message` (schema 1), never hand-typed: a fixture
# that types "— amend" would encode the same assumption as the code that reads it.

def handoff_subject(number: int, title: str) -> str:
    from sessiontracking.handoff.orchestrator import _commit_message
    return _commit_message(number, SimpleNamespace(session_title=title))


def amend_subject(number: int) -> str:
    from sessiontracking.handoff.orchestrator import _commit_message
    return _commit_message(number, None, amend=True)


def test_work_between_a_handoff_and_its_amend_is_still_listed(repo, harvest):
    """The amend is neither the boundary nor work: A, committed before it, stays in the harvest."""
    repo.commit(handoff_subject(88, "previous"))
    repo.commit("feat: A")
    repo.commit(amend_subject(88))
    repo.commit("feat: B")
    assert harvest(repo) == Outcome(0, lines("feat: B", "feat: A"), "")


def test_an_amend_at_head_lists_the_work_before_it(repo, harvest):
    repo.commit(handoff_subject(88, "previous"))
    repo.commit("feat: A")
    repo.commit(amend_subject(88))
    assert harvest(repo) == Outcome(0, lines("feat: A"), "")


def test_every_amend_of_one_session_is_skipped(repo, harvest):
    """llm amended sessions 91 and 128 twice each."""
    repo.commit(handoff_subject(91, "previous"))
    repo.commit("feat: A")
    repo.commit(amend_subject(91))
    repo.commit("feat: B")
    repo.commit(amend_subject(91))
    repo.commit("feat: C")
    assert harvest(repo) == Outcome(0, lines("feat: C", "feat: B", "feat: A"), "")


def test_a_handoff_titled_amend_is_a_boundary(repo, harvest):
    """Its subject is an amend's, but it MINTS its number — no older handoff carries 88 — and an
    amend never does. Its own amend, which does repeat 88, is skipped."""
    repo.commit(handoff_subject(87, "older"))
    repo.commit("feat: W")
    repo.commit(handoff_subject(88, "amend"))
    repo.commit("feat: C")
    repo.commit(amend_subject(88))
    repo.commit("feat: D")
    assert harvest(repo) == Outcome(0, lines("feat: D", "feat: C"), "")


def test_an_amend_no_older_handoff_names_is_the_boundary_as_before(repo, harvest):
    """The rule's known limit: when the handoff an amend names is not in the history (rewritten, or
    a LATEST seeded by migration), the amend cannot be told from a handoff titled "amend" and is
    the boundary, as it always was — W drops out."""
    repo.commit(handoff_subject(87, "older"))
    repo.commit("feat: W")
    repo.commit(amend_subject(88))
    repo.commit("feat: C")
    assert harvest(repo) == Outcome(0, lines("feat: C"), "")


def test_a_title_that_only_ends_in_amend_is_a_title(repo, harvest):
    """The title must BE "amend": a repeated number titled "fix x — amend" is a handoff."""
    repo.commit(handoff_subject(88, "first"))
    repo.commit("feat: W")
    repo.commit(handoff_subject(88, "fix x — amend"))
    repo.commit("feat: C")
    assert harvest(repo) == Outcome(0, lines("feat: C"), "")
