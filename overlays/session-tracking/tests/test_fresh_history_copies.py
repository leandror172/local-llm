"""`st-tracking init --external F --fresh-history` leaves a sync tool's conflicted copies out of the new history, and
names them (T-201; the user's ruling of 2026-12-12).

A fresh history commits every file the folder holds. A committed file is no conflicted copy to the check that looks for
them (AB-D28 (2)), so a copy committed here would never be spoken of again. The lost history alone could say whether a
look-alike was the user's own file, so every one is left out, for the user to decide.

Executable-spec style: `given_` a store whose git data is gone, `when_` a fresh history is started, then what the new
history holds and what the answer says. Self-contained: the mutation tool copies one test file plus conftest.py. Every
run is the real launcher, with HOME and cwd inside `tmp_path`.
"""

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTER = """\
version: 2
roles:
  current-status:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
"""
CONTEXT = "<!-- ref:current-status -->\nthe status\n<!-- /ref:current-status -->\n"
REGISTRY = "handoff/registry.yaml"
COPY = "context-LAPTOP.md"
NO_REGISTER = None
#: A register YAML cannot read.
BROKEN_REGISTER = "version: 2\nroles: [\n"
LEFT_OUT, NOT_LOOKED_FOR = "not in the new history", "were not looked for"


# ---- the world -------------------------------------------------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(home),
               LOCALAPPDATA=str(home / "AppData" / "Local"), PATH=f"{engine}{os.pathsep}{env['PATH']}")
    return env


def _without_an_identity(env: dict) -> dict:
    """git refuses to commit: nobody is named, and it may not guess."""
    nobody = {k: v for k, v in env.items() if not k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))}
    return {**nobody, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.useConfigOnly", "GIT_CONFIG_VALUE_0": "true"}


@dataclass(frozen=True)
class World:
    """A project, and the tracking folder `store` beside it."""
    project: Path
    store: Path
    env: dict

    def run(self, *argv: str, cwd: Path = None, env: dict = None) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd or self.project, env=env or self.env, capture_output=True,
                              encoding="utf-8")

    def git(self, folder: Path, *args: str) -> str:
        done = self.run("git", *args, cwd=folder)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def names(self, *args: str) -> list:
        """The paths a `-z` listing of the store prints, sorted."""
        return sorted(name for name in self.git(self.store, *args).split("\0") if name)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _a_project(world: World) -> None:
    world.git(world.project, "init", "-q", "-b", "main")
    _write(world.project / "code.txt", "0\n")
    world.git(world.project, "add", "code.txt")
    world.git(world.project, "commit", "-q", "-m", "init")


def given_a_store_whose_history_is_gone(tmp_path: Path, engine: Path, *files: str, register=REGISTER) -> World:
    """The store holds `context.md`, its ``register`` and ``files``; its git data is elsewhere, as when only the
    folder was synced to this machine."""
    world = World(tmp_path / "proj", tmp_path / "ext", _env(engine, tmp_path / "home"))
    world.project.mkdir()
    _a_project(world)
    made = world.run("st-tracking", "init", "--external", str(world.store))
    assert made.returncode == 0, made.stdout + made.stderr
    data = Path(json.loads(made.stdout)["git_data"])
    data.rename(data.with_name("lost.git"))
    aside = tmp_path / "seeded-aside"
    aside.mkdir()
    for seeded in set(world.store.iterdir()) - {world.store / ".git", world.store / ".gitignore"}:
        seeded.rename(aside / seeded.name)   # init's starter files leave the store, moved: the world holds its own
    for name, text in {"context.md": CONTEXT, REGISTRY: register, **{name: "x\n" for name in files}}.items():
        if text is not None:
            _write(world.store / name, text)
    return world


def when_a_fresh_history_is_started(world: World, *, env: dict = None) -> dict:
    """The command's JSON answer."""
    done = world.run("st-tracking", "init", "--external", str(world.store), "--fresh-history", env=env)
    assert done.stdout.startswith("{"), f"no JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
    return json.loads(done.stdout)


def the_new_history_holds(world: World) -> list:
    return world.names("ls-tree", "-r", "-z", "--name-only", "HEAD")


def left_uncommitted(world: World) -> list:
    return world.names("ls-files", "-z", "--others", "--exclude-standard")


def it_committed_everything(world: World, answer: dict, *files: str) -> None:
    assert answer["status"] == "fresh_history", answer
    assert left_uncommitted(world) == []
    assert the_new_history_holds(world) == sorted([".gitignore", "context.md", *files])
    assert answer["files"] == len(files) + 2


def _is_case_insensitive(folder: Path) -> bool:
    """Asked of a throwaway folder made in ``folder``, which is removed."""
    with tempfile.TemporaryDirectory(prefix="st-fresh-case.", dir=folder) as throwaway:
        return (folder / Path(throwaway).name.upper()).is_dir()


@pytest.fixture
def case_insensitive_base(tmp_path):
    """A new folder where a name in another letter case is the same file — removed, with the world in it, when the
    test ends — or a SKIP. `$ST_TEST_CASE_INSENSITIVE_DIRS` names where to look, as in tests/test_conflicts.py."""
    named = os.environ.get("ST_TEST_CASE_INSENSITIVE_DIRS")
    candidates = ([tmp_path, Path("/mnt/i/workspaces/tmp")] if named is None
                  else [Path(folder) for folder in named.split(os.pathsep) if folder])
    found = next((folder for folder in candidates if folder.is_dir() and _is_case_insensitive(folder)), None)
    if found is None:
        pytest.skip("no case-insensitive filesystem (set ST_TEST_CASE_INSENSITIVE_DIRS to a folder on one)")
    with tempfile.TemporaryDirectory(prefix="st-fresh-case.", dir=found) as base:
        yield Path(base)


# ---- a copy is left out ------------------------------------------------------------------------------------

@pytest.mark.parametrize("copy, beside", [
    pytest.param(COPY, [], id="a-shared-file"),
    pytest.param("context (1).md", [], id="spaces"),
    pytest.param("context-*.md", ["context-notes/guide.md"], id="a-name-that-reads-as-a-pattern",
                 marks=pytest.mark.skipif(os.name == "nt", reason="no file name holds a star there")),
    pytest.param("arcs/alpha/context-LAPTOP.md", ["arcs/alpha/context.md"], id="an-arcs-file"),
    pytest.param("sessions/001-a-LAPTOP.md", ["sessions/001-a.md"], id="an-entry"),
])
def test_a_conflicted_copy_is_left_out_of_a_fresh_history_and_named(tmp_path, st_engine, copy, beside):
    """It stays where it is, uncommitted, and the answer says so; every other file is committed."""
    world = given_a_store_whose_history_is_gone(tmp_path, st_engine, copy, *beside)

    answer = when_a_fresh_history_is_started(world)

    assert answer["status"] == "fresh_history", answer
    assert left_uncommitted(world) == [copy]
    assert the_new_history_holds(world) == sorted([".gitignore", "context.md", REGISTRY, *beside])
    assert answer["files"] == 3 + len(beside)
    (warning,) = answer["warnings"]
    assert LEFT_OUT in warning and str(world.store / copy) in warning


def test_a_copy_is_left_out_where_the_register_spells_its_folder_in_another_letter_case(case_insensitive_base, st_engine):
    """On a case-insensitive disk `layout: {arcs: Arcs}` is the folder `arcs`, which git lists as the disk spells it."""
    register = REGISTER.replace("file: arcs/", "file: Arcs/") + "layout: {arcs: Arcs}\n"
    copy, beside = "arcs/alpha/context-LAPTOP.md", "arcs/alpha/context.md"
    world = given_a_store_whose_history_is_gone(case_insensitive_base, st_engine, copy, beside, register=register)

    answer = when_a_fresh_history_is_started(world)

    assert answer["status"] == "fresh_history" and len(answer["warnings"]) == 1, answer
    assert left_uncommitted(world) == [copy]


def test_after_it_the_commands_still_speak_of_the_copy_until_the_user_decides(tmp_path, st_engine):
    """What the ruling is for: a copy that was committed would have silenced the check for good."""
    world = given_a_store_whose_history_is_gone(tmp_path, st_engine, COPY)
    when_a_fresh_history_is_started(world)

    refused = world.run("st-resume", "--region", "current-status")

    assert refused.returncode == 2 and COPY in refused.stderr, refused

    world.git(world.store, "add", COPY)
    world.git(world.store, "commit", "-q", "-m", "a file of my own")
    fetched = world.run("st-resume", "--region", "current-status")

    assert fetched.returncode == 0 and fetched.stdout.endswith("the status\n"), fetched


def test_the_same_command_after_a_failed_commit_still_leaves_the_copy_out(tmp_path, st_engine):
    """The first run staged the files and could not commit them; the second completes it."""
    world = given_a_store_whose_history_is_gone(tmp_path, st_engine, COPY)

    failed = when_a_fresh_history_is_started(world, env=_without_an_identity(world.env))
    answer = when_a_fresh_history_is_started(world)

    assert failed["status"] == "failed", failed
    assert answer["status"] == "fresh_history" and len(answer["warnings"]) == 1, answer
    assert left_uncommitted(world) == [COPY]


# ---- the controls ------------------------------------------------------------------------------------------

def test_with_no_copy_every_file_is_committed_and_nothing_is_said(tmp_path, st_engine):
    world = given_a_store_whose_history_is_gone(tmp_path, st_engine, "contextual.md", "notes.md")

    answer = when_a_fresh_history_is_started(world)

    it_committed_everything(world, answer, REGISTRY, "contextual.md", "notes.md")
    assert answer["warnings"] == []


def test_without_a_register_every_file_is_committed_as_before(tmp_path, st_engine):
    """The register says which files are tracking files: with none, nothing is a copy of one."""
    world = given_a_store_whose_history_is_gone(tmp_path, st_engine, COPY, register=NO_REGISTER)

    answer = when_a_fresh_history_is_started(world)

    it_committed_everything(world, answer, COPY)
    assert answer["warnings"] == []


def test_a_register_that_cannot_be_read_is_said_and_every_file_is_committed(tmp_path, st_engine):
    """Nobody can tell which file is a copy, so the answer says that it did not look."""
    world = given_a_store_whose_history_is_gone(tmp_path, st_engine, COPY, register=BROKEN_REGISTER)

    answer = when_a_fresh_history_is_started(world)

    it_committed_everything(world, answer, REGISTRY, COPY)
    (warning,) = answer["warnings"]
    assert NOT_LOOKED_FOR in warning and REGISTRY in warning
