"""A project that is not tracked, its cause said where the first sentence's two commands do harm or miss the point
(session-arcs step 4.2; agent 4.2-10, mend 3; the checkers' b5, 11b F3 and F5, and the user's ruling of 2026-12-21;
agent 4.2-12).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- a folder in no git work tree — a state → verdict family over the reading commands: ONE sentence, no `st-tracking`
  command in it, the folder and the HOME as they were (run there, `st-tracking install` writes into the home); the same
  sentence where the folder is a bare repository, or is named by `--repo-root` from inside a repository; and the way it
  names, `--repo-root`, run as printed;
- its controls, where that sentence must NOT come — the same folder made a repository, and one whose `.git` git will not
  take: a repository is there, and the sentence of `tests/test_not_tracked.py` stands;
- an old branch of a tracked project — a story, in one checkout and in a linked work tree, where git will not switch to
  a branch another checkout holds: the one way the sentence names, taken, reaches a tracked project (4.2-14).

Every command runs through the real launchers (`conftest.st_engine`) with HOME and CODEX_HOME inside `tmp_path`; nothing
here imports the package's code. Every world is built in the test's body; a helper FAILS, it never ERRORS; the
vocabulary lives here (the mutation tool copies one test file plus conftest.py).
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
#: The one sentence of a folder in no git work tree, for the folder it names.
NO_WORK_TREE = ("{} is not tracked: it is in no git work tree, and tracking needs one — run the command in a "
                "repository's work tree, or name one with `--repo-root`.")
HOLDS_NO_REGISTER = "is not tracked: it holds no register"
#: The old-branch clause, whole, up to the next clause: one way, which runs in one checkout and in a linked one (4.2-14).
OLD_BRANCH = ("if this is an old branch of a project that is already tracked, merge the newer branch into it; to start "
              "tracking it")
PAYLOAD = "payload.md"

#: Every command that reads tracking and answers a folder in no repository itself: its argv, whether it answers in JSON.
READING_COMMANDS = {
    "summary": (("st-resume",), False),
    "region": (("st-resume", "--region", "current-status"), False),
    "out": (("st-resume", "--out"), False),
    "draft": (("st-handoff", "--draft"), True),
    "stage": (("st-handoff", "--payload", PAYLOAD), True),
    "promote": (("st-handoff", "--id", "a-handle"), True),
    "abort": (("st-handoff", "--abort", "a-handle"), True),
    "list": (("st-arc", "--repo-root", ".", "list"), True),
    "harvest": (("st-harvest",), False),
    "rotate": (("st-rotate", "--dry-run"), False),
}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


class World:
    """A folder, `my folder`, in no git repository; HOME and CODEX_HOME beside it."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.base, self.folder, self.home = tmp_path, tmp_path / "my folder", tmp_path / "home"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
                        GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(self.home),
                        CODEX_HOME=str(self.home / ".codex"), LOCALAPPDATA=str(self.home / "AppData" / "Local"),
                        PATH=f"{engine}{os.pathsep}{os.environ['PATH']}")
        for folder in (self.folder, self.home):
            folder.mkdir()
        _write(self.folder / PAYLOAD, "---\nsession_title: A session\n---\n")
        assert not any(os.path.lexists(above / ".git") for above in tmp_path.resolve().parents), "the world is in a repository"

    def run(self, *argv: str, cwd: Path = None) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd or self.folder, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def listing(self) -> dict:
        """Every path of the world — the home folder's too — and every file's bytes."""
        return {str(path.relative_to(self.base)): path.read_bytes() if path.is_file() else None
                for path in sorted(self.base.rglob("*"))}


def a_tracked_repository(world: World, folder: Path) -> Path:
    """``folder`` made a repository on `main` whose `.tracking/` holds the starter, committed; the folder."""
    folder.mkdir(exist_ok=True)
    world.git("init", "-q", "-b", "main", cwd=folder)
    _write(folder / "code.txt", "0\n")
    world.git("add", "code.txt", cwd=folder)
    world.git("commit", "-q", "-m", "init", cwd=folder)
    for name in STARTER:
        _write(folder / ".tracking" / name, (THE_STARTER / name).read_bytes().decode("utf-8"))
    world.git("add", ".tracking", cwd=folder)
    world.git("commit", "-q", "-m", "tracked", cwd=folder)
    return folder


def what_it_said(done: subprocess.CompletedProcess, as_json: bool) -> str:
    """The refusal: the JSON `reason`, or stderr after the program's name. Exit 2, and nothing on the other stream."""
    assert done.returncode == 2, f"exit {done.returncode}: {done.stdout!r} {done.stderr!r}"
    if not as_json:
        assert done.stdout == "", done.stdout
        return done.stderr.partition(": ")[2].rstrip("\n")
    answer = json.loads(done.stdout)
    assert (answer["status"], done.stderr) == ("error", ""), done
    return answer["reason"]


@pytest.mark.parametrize("command", list(READING_COMMANDS))
def test_outside_any_repository_the_cause_is_said_and_no_command_is_offered(tmp_path, st_engine, command):
    """One sentence, whole; nothing written in the folder, nor in the home folder."""
    world = World(tmp_path, st_engine)
    argv, as_json = READING_COMMANDS[command]
    before = world.listing()
    done = world.run(*argv)
    assert what_it_said(done, as_json) == NO_WORK_TREE.format(world.folder)
    assert world.listing() == before


def _inside_a_bare_repository(world: World) -> tuple:
    """`st-resume` run inside a bare repository: a repository, and no work tree (11b F5)."""
    bare = world.base / "bare.git"
    world.git("init", "-q", "--bare", str(bare))
    return bare, ("st-resume",), bare


def _named_from_inside_a_repository(world: World) -> tuple:
    """`st-resume --repo-root` naming the folder in no repository, run from inside a repository (11b F5)."""
    inside = world.base / "a repository"
    inside.mkdir()
    world.git("init", "-q", "-b", "main", cwd=inside)
    return inside, ("st-resume", "--repo-root", str(world.folder)), world.folder


@pytest.mark.parametrize("where", [_inside_a_bare_repository, _named_from_inside_a_repository],
                         ids=["a-bare-repository", "repo-root-from-a-repository"])
def test_where_no_work_tree_is_the_cause_is_said_whatever_names_the_folder(tmp_path, st_engine, where):
    world = World(tmp_path, st_engine)
    cwd, argv, named = where(world)
    assert what_it_said(world.run(*argv, cwd=cwd), False) == NO_WORK_TREE.format(named)


def test_the_way_the_sentence_names_runs_as_printed(tmp_path, st_engine):
    """From the folder in no repository, the same command with `--repo-root` naming a tracked repository's work tree
    answers it."""
    world = World(tmp_path, st_engine)
    tracked = a_tracked_repository(world, tmp_path / "tracked")
    said = what_it_said(world.run("st-resume"), False)
    assert "`--repo-root`" in said, said
    assert world.run("st-resume", "--repo-root", str(tracked)).returncode == 0


def _made_a_repository(world: World) -> None:
    world.git("init", "-q", "-b", "main")


def _a_git_folder_git_will_not_take(world: World) -> None:
    """A `.git` file naming git data that is not there: git answers "not a git repository", and one is there."""
    _write(world.folder / ".git", "gitdir: ../git data that is gone\n")


@pytest.mark.parametrize("make", [_made_a_repository, _a_git_folder_git_will_not_take], ids=["a-repository", "a-broken-git"])
def test_where_a_repository_lies_the_register_is_what_is_missing(tmp_path, st_engine, make):
    world = World(tmp_path, st_engine)
    make(world)
    said = what_it_said(world.run("st-resume"), False)
    assert HOLDS_NO_REGISTER in said and OLD_BRANCH in said, said


def _in_one_checkout(world: World) -> Path:
    """The checkout switched to `old`."""
    world.git("switch", "-q", "old")
    return world.folder


def _in_a_linked_work_tree(world: World) -> Path:
    """`old` checked out in a linked work tree; the main one holds `main`, so git will not switch to it here."""
    tree = world.base / "old tree"
    world.git("worktree", "add", "-q", str(tree), "old")
    assert world.run("git", "switch", "-q", "main", cwd=tree).returncode != 0
    return tree


@pytest.mark.parametrize("checkout", [_in_one_checkout, _in_a_linked_work_tree], ids=["one-checkout", "linked"])
def test_an_old_branch_of_a_tracked_project_is_told_the_way_that_runs_there(tmp_path, st_engine, checkout):
    """The branch cut before the register: the sentence names the newer one before the ways to start tracking, in words
    that hold in one checkout and in a linked work tree alike (11b F3; 4.2-13 K3: a single checkout has no checkout
    that holds `main`); merged into the old branch, as it says, the newer one makes it a tracked project (the user's
    ruling of 2026-12-21)."""
    world = World(tmp_path, st_engine)
    a_tracked_repository(world, world.folder)
    world.git("branch", "old", "main~1")

    old = checkout(world)
    said = what_it_said(world.run("st-resume", cwd=old), False)
    assert OLD_BRANCH in said and said.index(OLD_BRANCH) < said.index("`st-tracking install`"), said
    world.git("merge", "-q", "main", cwd=old)
    assert world.run("st-resume", cwd=old).returncode == 0
