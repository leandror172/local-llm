"""`st-resume --out` repeats every `!` line the ENGINE makes, wherever in the summary it stands, and never an author's
line that starts with `!` (session-arcs step 4.2; agent 4.2-10, mend 2; the checkers' b1).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:** what
`--out` repeats is a state → verdict family — one builder per place the engine warns from (the summary's top: two
registers, a store no handoff can use, a sync tool's copy; the arc's header; the two generated views), each over a world
whose status text holds an author's `!` line, and ONE verdict (`then_out_repeats_the_engines_lines_alone`). How a view's
lines keep their mark through the step's presentation is a structural one-off, imperative on purpose.

Every command runs through the real launchers (`conftest.st_engine`) with HOME inside `tmp_path`; the one-off imports the
package in its body, so on an engine without the mark it FAILS. Every world is built in the test's body; a helper FAILS,
it never ERRORS; the vocabulary lives here (the mutation tool copies one test file plus conftest.py).
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

import sessiontracking

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

THE_STARTER = Path(sessiontracking.__file__).resolve().parent / "assets" / "starter"
STARTER = ["handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md"]
IGNORE = "!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
ALPHA = "alpha"
IN_REPO, EXTERNAL = "in-repo", "external"
#: The author's own line in the shared status: printed in every summary, no warning of the engine's.
IMAGE = "![diagram](d.png)"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


class World:
    """A project on `main`, published, with an open arc `alpha` on its own branch, checked out there; its tracking root
    in `.tracking/` or in the store beside it; `current-status` holds the author's IMAGE line."""

    def __init__(self, tmp_path: Path, engine: Path, layout: str):
        self.base, self.project = tmp_path, tmp_path / "my project"
        home = tmp_path / "home"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
                        GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(home),
                        LOCALAPPDATA=str(home / "AppData" / "Local"),
                        PATH=f"{engine}{os.pathsep}{os.environ['PATH']}")
        home.mkdir()
        self.root = tmp_path / "One Drive" / "tracking" if layout == EXTERNAL else self.project / ".tracking"
        self.store = self.root if layout == EXTERNAL else self.project

    def run(self, *argv: str, cwd: Path = None) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd or self.project, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, folder: Path, *args: str) -> str:
        done = self.run("git", *args, cwd=folder)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def commit(self, message: str, *paths: Path) -> None:
        """``paths`` committed in the repository that holds the tracking files."""
        self.git(self.store, "add", "--", *(str(path.relative_to(self.store)) for path in paths))
        self.git(self.store, "commit", "-q", "-m", message)


def _a_project_on_main(world: World) -> None:
    world.project.mkdir()
    world.git(world.project, "init", "-q", "-b", "main")
    _write(world.project / "code.txt", "0\n")
    world.git(world.project, "add", "code.txt")
    world.git(world.project, "commit", "-q", "-m", "init")


def _published(world: World) -> None:
    world.git(world.base, "init", "-q", "--bare", "remote.git")
    world.git(world.project, "remote", "add", "origin", str(world.base / "remote.git"))
    world.git(world.project, "push", "-q", "origin", "main")
    world.git(world.project, "remote", "set-head", "origin", "main")


def given_a_world(tmp_path: Path, engine: Path, layout: str) -> World:
    world = World(tmp_path, engine, layout)
    _a_project_on_main(world)
    if layout == EXTERNAL:
        world.run("st-tracking", "init", "--external", str(world.root))
    else:
        _write(world.root / ".gitignore", IGNORE)
        for name in STARTER:
            _write(world.root / name, _text(THE_STARTER / name))
    context = world.root / "context.md"
    _write(context, _text(context).replace("<!-- ref:current-status -->\n", f"<!-- ref:current-status -->\n{IMAGE}\n", 1))
    world.commit("tracking files", *sorted(path for path in world.root.iterdir() if path.name != ".git"))
    _published(world)
    started = world.run("st-arc", "start", ALPHA, "--key", "ZA")
    assert '"committed"' in started.stdout, started
    return world


# ---- the states the engine warns in: one builder per place -----------------------------------------------------------

def _the_arcs_branch_is_ahead(world: World) -> None:
    """The arc's header: `alpha` holds a commit the branch checked out lacks."""
    _write(world.project / "code.txt", "1\n")
    world.git(world.project, "add", "code.txt")
    world.git(world.project, "commit", "-q", "-m", "work on the arc")
    world.git(world.project, "switch", "-q", "-c", "elsewhere", "HEAD~1")


def _an_entry_cannot_be_read(world: World) -> None:
    """Recent sessions: an entry whose frontmatter is no YAML — the reason holds line breaks, the `!` line is one."""
    _write(world.root / "arcs" / ALPHA / "sessions" / "1-bad.md", "---\nhandle: [\ntitle: x\n---\nbody\n")


def _a_record_cannot_be_read(world: World) -> None:
    """The open arcs: another arc's `arc.yaml` that is no record."""
    _write(world.root / "arcs" / "beta" / "arc.yaml", "no record\n")


def _refs_disagree_on_an_arc(world: World) -> None:
    """The open arcs, in-repo: another branch's record says the arc is closed."""
    record = world.root / "arcs" / ALPHA / "arc.yaml"
    world.git(world.project, "switch", "-q", "-c", "elsewhere")
    _write(record, _text(record).replace("status: open", "status: closed", 1))
    world.commit("closed over there", record)
    world.git(world.project, "switch", "-q", ALPHA)


def _a_conflicted_copy(world: World) -> None:
    _write(world.root / "context-LAPTOP.md", _text(world.root / "context.md"))


def _two_registers(world: World) -> None:
    _write(world.project / ".claude" / "handoff" / "registry.yaml", "version: 1\nroles: {}\n")


def _a_store_no_handoff_can_use(world: World) -> None:
    world.git(world.root, "checkout", "-q", "--detach")


#: ``(layout, the state, the arc the summary is asked for, words of the engine's `!` line)``.
WARNINGS = [
    pytest.param(IN_REPO, _the_arcs_branch_is_ahead, ALPHA, "bound here, the arc would leave them behind", id="header"),
    pytest.param(EXTERNAL, _the_arcs_branch_is_ahead, ALPHA, "bound here, the arc would leave them behind",
                 id="header-external"),
    pytest.param(IN_REPO, _an_entry_cannot_be_read, ALPHA, "1-bad.md cannot be read", id="recent-sessions"),
    pytest.param(EXTERNAL, _an_entry_cannot_be_read, None, "1-bad.md cannot be read", id="recent-sessions-external"),
    pytest.param(IN_REPO, _a_record_cannot_be_read, None, "beta: its record cannot be read", id="open-arcs-unreadable"),
    pytest.param(EXTERNAL, _a_record_cannot_be_read, None, "beta: its record cannot be read",
                 id="open-arcs-unreadable-external"),
    pytest.param(IN_REPO, _refs_disagree_on_an_arc, None, "alpha: refs disagree on where it is", id="open-arcs-disagree"),
    pytest.param(IN_REPO, _a_conflicted_copy, ALPHA, "context-LAPTOP.md", id="copies"),
    pytest.param(IN_REPO, _two_registers, None, "this checkout holds two registers", id="two-registers"),
    pytest.param(EXTERNAL, _a_store_no_handoff_can_use, ALPHA, "a handoff would be refused here", id="store"),
]


def the_bang_lines(text: str) -> list:
    return [line for line in text.split("\n") if line.startswith("!")]


def then_out_repeats_the_engines_lines_alone(printed: subprocess.CompletedProcess, answered: subprocess.CompletedProcess,
                                             words: str) -> None:
    """The summary holds the author's line and the engine's warning; `--out`'s answer repeats every `!` line of the
    summary, in its order, but the author's."""
    assert (printed.returncode, answered.returncode) == (0, 0), (printed.stderr, answered.stderr)
    in_the_summary = the_bang_lines(printed.stdout)
    assert IMAGE in in_the_summary and any(words in line for line in in_the_summary), printed.stdout
    assert the_bang_lines(answered.stdout) == [line for line in in_the_summary if line != IMAGE], answered.stdout


@pytest.mark.parametrize("layout, warn, arc, words", WARNINGS)
def test_out_repeats_the_engines_warning_from_wherever_it_is_printed(tmp_path, st_engine, layout, warn, arc, words):
    world = given_a_world(tmp_path, st_engine, layout)
    warn(world)
    named = [arc] if arc else []
    printed = world.run("st-resume", *named, "--date", "2026-12-21")
    answered = world.run("st-resume", *named, "--date", "2026-12-21", "--out")
    then_out_repeats_the_engines_lines_alone(printed, answered, words)


# ---- a structural one-off: the mark through a step's presentation ------------------------------------------------------

def test_a_views_line_keeps_its_mark_on_the_line_it_prints_first_and_no_other_line_gains_one():
    """A view's lines are printed as the text they join to — filtered and cut as any step's — and of the lines that start
    with `!` only the first one a warning prints as is the engine's: an author's title that breaks off into one is not."""
    from sessiontracking.resume.config import Step
    from sessiontracking.resume.engine_warning import EngineWarning
    from sessiontracking.resume.steps import present

    view = ["- a title\u2028! the author's", EngineWarning("! the engine's\n! its reason's second line"), "- another",
            EngineWarning("! filtered"), EngineWarning("! cut off"), ""]
    step = Step(kind="arcs", title="== T ==", filters=("filtered",), head=5)

    lines = present(step, view)

    assert lines == present(step, "\n".join(view)) == ["== T ==", "- a title", "! the author's", "! the engine's",
                                                       "! its reason's second line", "- another"]
    assert [line for line in lines if isinstance(line, EngineWarning)] == ["! the engine's"]
