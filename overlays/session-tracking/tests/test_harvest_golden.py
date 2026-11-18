# test_harvest_golden.py
#
# Golden-output characterization of handoff-harvest.sh — session-arcs build step 0.1.
#
# Every test asserts the WHOLE observable result with exact equality: exit code, stdout
# (order, duplicates and trailing newline included) and stderr. `test_harvest.py` keeps the
# older substring contract tests; these goldens are what a port must reproduce.
#
# Implementation seam: `harvest` is parametrized over IMPLEMENTATIONS. Today only the bash
# script exists. Step 0.3 adds the Python port (`st-harvest`) as a second entry and every
# golden runs against both, unchanged — except where 0.3 deliberately moves a golden to the
# `--first-parent --no-merges` list (AB-D1), which must show up in that step's diff.
#
# Goldens marked KNOWN DEFECT pin today's behaviour where it contradicts the script's own
# header or intent. Whether a port keeps or fixes each one is an open build decision; until
# it is made, they hold the port to today's output like every other golden.
#
# Hermeticity: git runs through subprocess with a scrubbed environment (no inherited GIT_*,
# no global or system config) and strictly increasing commit dates, so `git log` ordering
# across merges is defined rather than left to same-second ties.

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "files" / "handoff-harvest.sh"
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


def _run_bash(repo: Repo) -> Outcome:
    script = repo.root / ".claude" / "tools" / SCRIPT.name
    script.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(SCRIPT, script)
    script.chmod(0o755)
    # Bytes, decoded explicitly: text=True would apply universal-newline translation.
    proc = subprocess.run([str(script)], capture_output=True, env=repo.env())
    return Outcome(proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8"))


IMPLEMENTATIONS = {"bash": _run_bash}


@pytest.fixture(params=sorted(IMPLEMENTATIONS))
def harvest(request):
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
    itself is credited to the next session."""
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
        lines("feat(P3-D1): graduate the locator", "docs(P3-D10): frozen",
              "PR: P3-D1 FROZEN on (B)"),
        "",
    )


def test_shape2_arc_merges_master_then_commits(repo, harvest):
    """Master's own work, brought in by the merge, is credited to the arc. The two lines of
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
        lines("arc: a2", "Merge master into arc", "master: m2", "arc: a1", "master: m1"),
        "",
    )


def test_shape3_arc_moves_to_a_new_branch_after_the_old_one_merged(repo, harvest):
    """The arc's old branch merged into master alongside another PR; the arc continues on a
    new branch. Both PR merges and the other PR's commit are credited to the new session."""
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
        0, lines("b: b2", "b: b1", "Merge PR a", "Merge PR other", "other: o1"), ""
    )


def test_newer_foreign_handoff_merged_in_becomes_the_boundary(repo, harvest):
    """Single-writer hazard #3. The arc has its own handoff (s10); master gains a newer one from
    another session (s11); the arc merges master. The boundary search walks second parents
    and picks s11 by date, so the arc's ALREADY-handed-off commits — s10 itself included —
    are credited again. AB-D1 changes the listing, not this boundary."""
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
        lines("arc: a2", "Merge master into arc", "arc: a1",
              "chore(session-handoff): session 10 — the arc's own", "arc: a0"),
        "",
    )


# ---- known defects ------------------------------------------------------------

def test_known_defect_boundary_matches_a_body_line(repo, harvest):
    """KNOWN DEFECT — `--grep` matches any line of the message, not just the subject. A commit
    whose BODY starts a line with the handoff prefix becomes the boundary, and the commits
    before it (including itself) vanish from the harvest without a word.

    AB-D8: the Python port FIXES this (step 0.3) by matching the subject only. There, this
    golden flips to the corrected output and its bash variant becomes xfail(strict=True)
    until step 0.7 retires the bash."""
    repo.commit("chore(session-handoff): session 5 — real")
    repo.commit("feat: w1")
    repo.commit("docs: quote a handoff\n\nchore(session-handoff): session 6 — quoted in body")
    repo.commit("feat: w2")

    assert harvest(repo) == Outcome(0, lines("feat: w2"), "")
