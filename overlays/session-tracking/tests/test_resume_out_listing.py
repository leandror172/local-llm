"""`st-resume [ARC] --out`: what its answer lists — each part's lines in the file and its name, then the `!` lines (T-262;
the decisions `test_resume_out.py` and `test_resume_out_warnings.py` leave unseen: none of their worlds has two `!` lines,
or a step after a line that breaks).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:** no test
here varies a sequence — one state of a checkout, one answer — so there is no `given_ / when_ / then_`:

- the listing — a state → verdict family: the states are builder nouns, the verdict is ONE, parametrized;
- the `!` lines' order, and their place in the answer — structural one-offs over one state, imperative on purpose.

The summary's steps are this file's own, one or three, so a whole listing can be written down. Every command runs through
the real launchers (`conftest.st_engine`) with HOME inside `tmp_path`; every world is built in the test's body, so a helper
FAILS, it never ERRORS; the vocabulary lives here (the mutation tool copies one test file plus conftest.py).
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

import sessiontracking

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

THE_STARTER = Path(sessiontracking.__file__).resolve().parent / "assets" / "starter"
STARTER = ["handoff/registry.yaml", "context.md", "tasks.md"]
IGNORE = "!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
ALPHA, ZA = "alpha", "ZA"
DATE = "2026-12-17"

ONE_STEP = """\
version: 1
steps:
  - kind: text
    lines: ["== the only step =="]
"""
#: Over a clean tree the middle step prints its fallback alone: ONE line of the step's, TWO lines of the file.
A_STEP_AFTER_ONE_THAT_BREAKS_ITS_LINE = """\
version: 1
steps:
  - kind: text
    lines: ["== the first step =="]
  - kind: git_status
    fallback: "(clean)\\n(nothing to commit)"
  - kind: text
    lines: ["== the last step =="]
"""

SECTIONS_HEAD = "sections (their first and last line in the file, then the title):"
#: The two `!` lines by their first words, in the summary's order — sorted, they would come the other way round.
THE_REGISTERS_LINE = "! this checkout holds two registers: "
THE_COPYS_LINE = "! a handoff would be refused here — 1 conflicted copy "


# ---- the vocabulary: a project and its commands ----------------------------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               HOME=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"))
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


class Project:
    """`my project` (a space in its path), its tracking root `.tracking/` in it, and the arc its summary is for, if
    any; HOME inside ``tmp_path``."""

    def __init__(self, tmp_path: Path, engine: Path, *, arc: str = None):
        self.base, self.folder, self.arc = tmp_path, tmp_path / "my project", arc
        self.root = self.folder / ".tracking"
        self.env = _env(engine, tmp_path / "home")
        for folder in (self.folder, tmp_path / "home"):
            folder.mkdir()

    def run(self, *argv: str) -> str:
        """What a command that must succeed prints, run from the project."""
        done = subprocess.run(list(argv), cwd=self.folder, env=self.env, capture_output=True, encoding="utf-8")
        assert done.returncode == 0, f"{' '.join(argv)}: rc {done.returncode}: {done.stdout!r} {done.stderr!r}"
        return done.stdout

    def resumed(self, *flags: str) -> str:
        """What `st-resume [ARC] --date <DATE> <flags>` prints."""
        return self.run("st-resume", *([self.arc] if self.arc else []), "--date", DATE, *flags)


def _tracking_files_committed(project: Project, resume_yaml: str) -> None:
    """The starter's tracking files on `main`, with ``resume_yaml`` as their summary's steps; a clean tree."""
    _write(project.root / ".gitignore", IGNORE)
    _write(project.root / "resume.yaml", resume_yaml)
    for name in STARTER:
        _write(project.root / name, _text(THE_STARTER / name))
    project.run("git", "init", "-q", "-b", "main")
    project.run("git", "add", ".tracking")
    project.run("git", "commit", "-q", "-m", "tracking files (the starter)")


def _published(project: Project) -> None:
    """`main` pushed to a bare remote beside the project, `origin/HEAD` naming it: `st-arc start`'s branch point."""
    remote = str(project.base / "remote.git")
    project.run("git", "init", "-q", "--bare", remote)
    project.run("git", "remote", "add", "origin", remote)
    project.run("git", "push", "-q", "origin", "main")
    project.run("git", "remote", "set-head", "origin", "main")


# ---- the vocabulary: the two states ----------------------------------------------------------------------------------

def an_arc_with_two_bang_lines(tmp_path: Path, engine: Path) -> Project:
    """The arc `alpha`, started; a second register in `.claude/`, and a sync tool's conflicted copy of the shared
    context file: one `!` line each."""
    project = Project(tmp_path, engine, arc=ALPHA)
    _tracking_files_committed(project, ONE_STEP)
    _published(project)
    project.run("st-arc", "start", ALPHA, "--key", ZA)
    _write(project.folder / ".claude" / "handoff" / "registry.yaml", "version: 1\nroles: {}\n")
    _write(project.root / "context-LAPTOP.md", _text(project.root / "context.md"))
    return project


def a_step_after_one_that_breaks_its_line(tmp_path: Path, engine: Path) -> Project:
    """No arc, no `!` line; three steps, the middle one's single line holding a line break."""
    project = Project(tmp_path, engine)
    _tracking_files_committed(project, A_STEP_AFTER_ONE_THAT_BREAKS_ITS_LINE)
    return project


# ---- the vocabulary: what an answer says -----------------------------------------------------------------------------

def the_listing(answer: str) -> list:
    """Every line under the answer's `sections` heading, as far as its first `!` line."""
    lines = answer.splitlines()
    assert SECTIONS_HEAD in lines, f"the answer has no heading {SECTIONS_HEAD!r}: {lines}"
    under = lines[lines.index(SECTIONS_HEAD) + 1:]
    return under[:next((at for at, line in enumerate(under) if line.startswith("!")), len(under))]


def the_bang_lines(text: str) -> list:
    """The lines of ``text`` that start with `!`, in order."""
    return [line for line in text.splitlines() if line.startswith("!")]


# ---- the listing: state -> verdict -----------------------------------------------------------------------------------

@pytest.mark.parametrize("a_state, listing", [
    pytest.param(an_arc_with_two_bang_lines,
                 ["1-2 (the ! lines)", "3-3 (the arc, and where this checkout stands)", "4-4 (text)"],
                 id="the-parts-no-step-prints"),
    pytest.param(a_step_after_one_that_breaks_its_line,
                 ["1-1 (text)", "2-3 (git_status)", "4-4 (text)"],
                 id="a-step-after-one-that-breaks-its-line"),
])
def test_every_part_is_listed_with_its_lines_and_its_name(tmp_path, st_engine, a_state, listing):
    """The whole listing: the two parts that are no step's have names of their own, and a part starts where the file
    has it — a line that breaks counts as the two lines it is."""
    assert the_listing(a_state(tmp_path, st_engine).resumed("--out")) == listing


# ---- the `!` lines: structural one-offs, imperative on purpose ---------------------------------------------------------

def test_the_bang_lines_are_repeated_in_the_summarys_order(tmp_path, st_engine):
    """The registers' line, then the copy's, each whole."""
    project = an_arc_with_two_bang_lines(tmp_path, st_engine)

    registers, copy = in_the_summary = the_bang_lines(project.resumed())

    assert registers.startswith(THE_REGISTERS_LINE) and copy.startswith(THE_COPYS_LINE), in_the_summary
    assert the_bang_lines(project.resumed("--out")) == in_the_summary


def test_the_bang_lines_are_the_answers_last_lines(tmp_path, st_engine):
    """After the file's path, its size and the listing: who reads the end of the answer reads them."""
    answer = an_arc_with_two_bang_lines(tmp_path, st_engine).resumed("--out")

    assert the_bang_lines(answer) == answer.splitlines()[-2:]
