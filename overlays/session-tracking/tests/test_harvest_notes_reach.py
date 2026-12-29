"""Where harvest's notes reach (T-262, cut S2; two decisions T-232 measured with no test that sees them).

Harvest says on stderr where its list starts when an arc's record cannot be used. Two of its readers must get those words:

- a DRAFT (`st-handoff --draft --arc`), whose seed takes the arc's note first, in its JSON and in its head line;
- the person at the terminal when git then lists nothing: the notes, and only after them git's own words.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:** both
families are state → verdict (a project in a state, one command, ONE verdict), so there is no `given_ / when_`: a builder
noun and a `then_`. The notes are asserted WHOLE and in order: a phrase of one is also a phrase of another.

Every command runs through the real launchers (`conftest.st_engine`) with HOME inside `tmp_path`. Every world is built in
the test's body; a helper FAILS, it never ERRORS; the vocabulary lives here (the mutation tool copies one test file plus
conftest.py).
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

ALPHA = "alpha"
REGISTER = ("version: 2\nroles:\n  status:\n    scope: arc\n    file: arcs/{arc}/context.md\n"
            "    locator: {type: ref_block, key: status}\n    write_mode: replace\n"
            "  current-status:\n    scope: shared\n    file: context.md\n"
            "    locator: {type: ref_block, key: current-status}\n    write_mode: replace\n")
#: The arc's record: no `last_handoff_head`, so harvest cannot start from it.
NO_HANDOFF_RECORDED = "key: ZA\nstatus: open\nbranch: main\ncreated: 2026-12-01\n"

#: The project's commits, oldest first: none; work alone; a handoff by its subject, then work.
NO_COMMIT, WORK_ALONE = (), ("init",)
A_HANDOFF_THEN_WORK = ("chore(session-handoff): session s1 — a handoff", "work after it")

#: What harvest says about where its list starts, each whole: the arc's note, then the fallback's.
THE_ARCS_NOTE = ("st-harvest: arc 'alpha' records no handoff yet (no last_handoff_head); using the newest handoff commit by "
                 "subject instead")
THE_FALLBACKS_NOTE = ("handoff-harvest: no 'chore(session-handoff): session ' commit found; falling back to last 20 "
                      "commits")
#: How the draft's head line about its seed begins; the reason for the choice closes it, in parentheses.
THE_SEEDS_LINE = "what_was_done is seeded with "


# ---- the vocabulary: a project in a state ----------------------------------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return {**env, "HOME": str(home), "PATH": f"{engine}{os.pathsep}{env['PATH']}"}


class Project:
    """A git repository, `my project`, that tracks in `.claude/` and holds the arc `alpha`, which records no handoff."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.root, home = tmp_path / "my project", tmp_path / "home"
        home.mkdir()
        self.root.mkdir()
        self.env = _env(engine, home)
        self.write(".claude/handoff/registry.yaml", REGISTER)
        self.write(f".claude/arcs/{ALPHA}/arc.yaml", NO_HANDOFF_RECORDED)

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=self.root, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str) -> None:
        done = self.run("git", *args)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"


def a_project(tmp_path: Path, engine: Path, *, committed: tuple) -> Project:
    """The project with one commit per subject of ``committed``, oldest first; its tracking files are in the first."""
    project = Project(tmp_path, engine)
    for args in (("init", "-q", "-b", "main"), ("config", "user.name", "t"), ("config", "user.email", "t@t"),
                 ("add", ".claude")):
        project.git(*args)
    for subject in committed:
        project.git("commit", "-q", "--allow-empty", "-m", subject)
    return project


# ---- the vocabulary: the verdicts --------------------------------------------------------------------------------------

def _the_reason_in_its_head_line(draft: Path) -> str:
    """What the draft's line about its seed says from its first parenthesis on ("" when it gives no reason)."""
    lines = [line for line in draft.read_text(encoding="utf-8").splitlines() if line.startswith(THE_SEEDS_LINE)]
    assert len(lines) == 1, lines
    return lines[0].partition(" (")[2]


def then_a_draft_for_the_arc_says(project: Project, *notes: str) -> None:
    """The seed's notes in the draft's JSON are ``notes``, and its head line gives the first of them as the reason."""
    done = project.run("st-handoff", "--draft", "--arc", ALPHA)
    assert done.returncode == 0, done.stderr
    answer = json.loads(done.stdout)
    said = {"json": answer["seed"]["notes"], "head line": _the_reason_in_its_head_line(Path(answer["path"]))}
    assert said == {"json": list(notes), "head line": f"{notes[0]})."}


def then_harvest_fails_as_git_does_after_saying(project: Project, arc_args: tuple, *notes: str) -> None:
    """Nothing on stdout; on stderr ``notes``, then what `git log` itself says here; git's own exit code."""
    done, gits = project.run("st-harvest", *arc_args), project.run("git", "log")
    assert gits.returncode != 0 and gits.stderr, "git lists commits here: the state is not the one meant"
    assert done.stderr == "".join(f"{note}\n" for note in notes) + gits.stderr
    assert (done.returncode, done.stdout) == (gits.returncode, "")


# ---- the arc's note is in a draft's seed -------------------------------------------------------------------------------

@pytest.mark.parametrize("committed, notes", [
    pytest.param(A_HANDOFF_THEN_WORK, (THE_ARCS_NOTE,), id="a-handoff-by-subject"),
    pytest.param(WORK_ALONE, (THE_ARCS_NOTE, THE_FALLBACKS_NOTE), id="no-handoff-at-all"),
])
def test_a_drafts_seed_says_first_why_the_arcs_record_was_not_used(tmp_path, st_engine, committed, notes):
    project = a_project(tmp_path, st_engine, committed=committed)
    then_a_draft_for_the_arc_says(project, *notes)


# ---- git lists nothing ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("arc_args, notes", [
    pytest.param((), (THE_FALLBACKS_NOTE,), id="no-arc"),
    pytest.param(("--arc", ALPHA), (THE_ARCS_NOTE, THE_FALLBACKS_NOTE), id="an-arc"),
])
def test_where_git_lists_nothing_harvests_notes_come_before_gits_words(tmp_path, st_engine, arc_args, notes):
    project = a_project(tmp_path, st_engine, committed=NO_COMMIT)
    then_harvest_fails_as_git_does_after_saying(project, arc_args, *notes)
