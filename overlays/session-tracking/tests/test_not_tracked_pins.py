"""What counts as a register, and as a repository, when a project is said to be not tracked (T-262; `roots.check_tracked`).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:** nothing
here varies a sequence, so both tests are state → verdict families — builder nouns and ONE verdict
(`says_it_holds_no_register`), parametrized:

- a `registry.yaml` that is a FOLDER is no register, in either folder the lookup looks in;
- a `.git` git will not take still means that a repository lies there: one that lies ABOVE the folder, and one that is a
  link to nowhere. What is missing is the register, and not the work tree.

One command asks, `st-resume`: that every reading command asks is `test_not_tracked.py`'s. (`st-arc` answers three of
these four states in other words — measured, reported, and not pinned here.)

It runs through the real launcher (`conftest.st_engine`) with HOME and CODEX_HOME inside `tmp_path`; nothing here
imports the package's code. Every world is built in the test's body; a helper FAILS, it never ERRORS; the vocabulary
lives here (the mutation tool copies one test file plus conftest.py).
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

#: The sentence of a project that lies in a work tree and holds no register, for the folder it names.
HOLDS_NO_REGISTER = (
    "{project} is not tracked: it holds no register (.tracking/handoff/registry.yaml or "
    ".claude/handoff/registry.yaml) and no setting names a tracking root for it ($SESSION_TRACKING_ROOT, "
    "git config sessiontracking.root) — if this is an old branch of a project that is already tracked, "
    "merge the newer branch into it; to start tracking it, run `st-tracking install` in it (with more than one "
    "harness installed, it names them to choose from), or `st-tracking init --external` followed by a "
    "folder you choose, to keep the tracking files of this clone — every work tree of it — in that folder.")


# ---- the vocabulary: a base folder, the command, and the folders it is run from ----------------------------------------

class World:
    """``tmp_path``: HOME and CODEX_HOME inside it, the engine first on its PATH."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.base, home = tmp_path, tmp_path / "home"
        home.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", HOME=str(home),
                        CODEX_HOME=str(home / ".codex"), PATH=f"{engine}{os.pathsep}{os.environ['PATH']}")

    def run(self, *argv: str, cwd: Path) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd, env=self.env, capture_output=True, encoding="utf-8")


def a_repository_whose_register_is_a_folder(world: World, tracking: str) -> Path:
    """A repository in which ``<tracking>/handoff/registry.yaml`` is a folder."""
    project = world.base / "my project"
    (project / tracking / "handoff" / "registry.yaml").mkdir(parents=True)
    made = world.run("git", "init", "-q", "-b", "main", cwd=project)
    assert made.returncode == 0, f"git init failed: {made.stderr}"
    return project


def a_folder_below_a_broken_git(world: World) -> Path:
    """A folder two levels below the one that holds the `.git`: a file naming git data that is not there."""
    outer = world.base / "outer"
    below = outer / "a folder" / "below"
    below.mkdir(parents=True)
    (outer / ".git").write_text("gitdir: ../git data that is gone\n", encoding="utf-8")
    return below


def a_folder_whose_git_is_a_link_to_nowhere(world: World) -> Path:
    folder = world.base / "a folder"
    folder.mkdir()
    (folder / ".git").symlink_to(world.base / "nowhere")
    return folder


# ---- the verdict ------------------------------------------------------------------------------------------------------

def says_it_holds_no_register(world: World, folder: Path) -> None:
    """`st-resume` run in ``folder``: exit 2 and the sentence, whole, on stderr; nothing on stdout."""
    done = world.run("st-resume", cwd=folder)
    said = (done.returncode, done.stdout, done.stderr)
    assert said == (2, "", f"st-resume: {HOLDS_NO_REGISTER.format(project=folder)}\n"), said


# ---- the two families ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("tracking", [".tracking", ".claude"])
def test_a_register_that_is_a_folder_is_no_register(tmp_path, st_engine, tracking):
    world = World(tmp_path, st_engine)
    says_it_holds_no_register(world, a_repository_whose_register_is_a_folder(world, tracking))


@pytest.mark.parametrize("a_folder", [a_folder_below_a_broken_git, a_folder_whose_git_is_a_link_to_nowhere],
                         ids=["it-lies-above", "a-link-to-nowhere"])
def test_where_a_git_lies_that_git_will_not_take_the_register_is_what_is_missing(tmp_path, st_engine, a_folder):
    world = World(tmp_path, st_engine)
    says_it_holds_no_register(world, a_folder(world))
