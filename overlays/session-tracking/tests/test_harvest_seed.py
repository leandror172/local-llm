"""What harvest says when an arc's record cannot be used and no handoff is found by subject either: two notes, each WHOLE,
the arc's own first (T-262; AB-D37 (1)).

`st-harvest --arc NAME` prints them on stderr. `harvest.seed_for` returns them as a value, which `st-handoff --draft` writes
into its file. The two paths put the notes together separately, so each is asked: `st-harvest` prints the arc's note before it
looks for a handoff by subject, `seed_for` joins the two notes in a tuple.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:** both tests
are state → verdict (a repository in a state, one answer read from it), so there is no `when_`: a builder noun, the answer,
and the same two states for both. The notes are compared whole: a phrase of one can survive a cut of its other half.

`st-harvest` runs through its real launcher (`conftest.st_engine`), HOME inside `tmp_path`. Every world is built in the test's
body: a helper FAILS, it never ERRORS. The vocabulary lives here (the mutation tool copies one test file plus conftest.py).
"""

import os
import subprocess
from pathlib import Path

import pytest

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

ALPHA = "alpha"
#: A commit the repositories of these tests do not have.
ANOTHER_CLONES = "0123456789abcdef0123456789abcdef01234567"
REGISTER = ("version: 2\nroles:\n  status:\n    scope: arc\n    file: arcs/{arc}/context.md\n"
            "  current-status:\n    scope: shared\n    file: context.md\n")

#: What harvest says about where its list starts, each note whole.
NO_HANDOFF_YET = ("st-harvest: arc 'alpha' records no handoff yet (no last_handoff_head); using the newest handoff commit "
                  "by subject instead")
NOT_AN_ANCESTOR = (f"st-harvest: arc 'alpha' records its last handoff on top of {ANOTHER_CLONES}, which is not an ancestor "
                   "of HEAD (a rebase or a squash, or another clone's commit); using the newest handoff commit by subject "
                   "instead")
NO_HANDOFF_FOUND = ("handoff-harvest: no 'chore(session-handoff): session ' commit found; falling back to last 20 commits")

#: ``(the last_handoff_head the arc records, what harvest says of that record)``.
UNUSABLE_RECORDS = {"it-records-no-handoff": (None, NO_HANDOFF_YET),
                    "its-commit-is-not-here": (ANOTHER_CLONES, NOT_AN_ANCESTOR)}
in_each_unusable_state = pytest.mark.parametrize("recorded, its_note", UNUSABLE_RECORDS.values(), ids=UNUSABLE_RECORDS)


# ---- the vocabulary: a repository in a state, and harvest's two answers --------------------------------------------

class Repo:
    """A project that tracks in `.claude/` under a schema-2 register, on `main`."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.root, self.home = tmp_path / "project", tmp_path / "home"
        self.root.mkdir()
        self.home.mkdir()
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.env.update(HOME=str(self.home), PATH=f"{engine}{os.pathsep}{os.environ['PATH']}")

    def run(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run(argv, cwd=self.root, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str) -> None:
        done = self.run("git", *args)
        assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def a_repository_with_no_handoff_commit(tmp_path: Path, engine: Path, *, whose_arc_records) -> Repo:
    """One commit, its subject no handoff's; the arc `alpha`, its `last_handoff_head` as given (no such line: ``None``)."""
    repo = Repo(tmp_path, engine)
    boundary = f"last_handoff_head: {whose_arc_records}\n" if whose_arc_records else ""
    repo.write(".claude/handoff/registry.yaml", REGISTER)
    repo.write(f".claude/arcs/{ALPHA}/arc.yaml", f"key: ZA\nstatus: open\nbranch: main\ncreated: 2026-12-01\n{boundary}")
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.name", "t")
    repo.git("config", "user.email", "t@t")
    repo.git("add", ".claude")
    repo.git("commit", "-q", "-m", "init")
    return repo


def harvest_prints(repo: Repo) -> tuple:
    """`st-harvest --arc alpha`: its exit code, and its stderr."""
    done = repo.run("st-harvest", "--arc", ALPHA)
    return done.returncode, done.stderr


def the_seeds_notes(repo: Repo, monkeypatch) -> tuple:
    """`harvest.seed_for` for `alpha`, over the repository's own register: the notes the seed holds. It runs in pytest's own
    process, so HOME is set there too: the git it starts reads no configuration of this machine's user."""
    from sessiontracking.handoff import harvest
    from sessiontracking.register import load_register
    from sessiontracking.roots import Roots
    monkeypatch.setenv("HOME", str(repo.home))
    roots = Roots.in_repo_default(repo.root)
    return harvest.seed_for(roots, load_register(roots.registry, schemas=(2,)), ALPHA).notes


# ---- an arc whose record cannot be used, in a history with no handoff commit ---------------------------------------

@in_each_unusable_state
def test_harvest_prints_the_arcs_whole_note_then_that_no_handoff_was_found(tmp_path, st_engine, recorded, its_note):
    repo = a_repository_with_no_handoff_commit(tmp_path, st_engine, whose_arc_records=recorded)
    assert harvest_prints(repo) == (0, f"{its_note}\n{NO_HANDOFF_FOUND}\n")


@in_each_unusable_state
def test_the_seed_holds_the_arcs_whole_note_then_that_no_handoff_was_found(tmp_path, st_engine, monkeypatch, recorded,
                                                                          its_note):
    repo = a_repository_with_no_handoff_commit(tmp_path, st_engine, whose_arc_records=recorded)
    assert the_seeds_notes(repo, monkeypatch) == (its_note, NO_HANDOFF_FOUND)
