"""`st-tracking init --external` where ANOTHER work tree of the clone tracks in-repo (session-arcs step 4.2; the user's
ruling of 2026-12-21; agent 4.2-10, mend 8; agents 4.2-12 and 4.2-14): the pointer is one setting for the whole clone, so
init, run from a work tree with no register of its own — one older than the register, above all — would take the others'
tracking from them. Asked only where the clone has NO pointer yet: a pointer that is set is read by every work tree
already, so a re-run, an adoption or a repoint takes nothing from them. A refusal names the ways on, each the user's
choice — remove that work tree, where git will; set the pointer by hand, from any work tree — then run init again; each
runs as printed.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:** which
clones are refused is a state → verdict family — a register in either folder, in the main work tree or in a linked one —
with ONE verdict (`then_refused_and_nothing_made`); where init must go on is its control family; where git keeps the work
tree the sentence says it keeps is a family too; the re-run, the store moved, each way on of a refusal and the pointer
cleared as init says are stories that vary a SEQUENCE.

Every command runs through the real launchers (`conftest.st_engine`) with HOME inside `tmp_path`, never in a real
repository; nothing here imports the package's code. Every world is built in the test's body; a helper FAILS, it never
ERRORS; the vocabulary lives here (the mutation tool copies one test file plus conftest.py).
"""

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

import sessiontracking

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

THE_STARTER = Path(sessiontracking.__file__).resolve().parent / "assets" / "starter"
STARTER = ["handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md"]
KEY = "sessiontracking.root"
OTHER_TREE = "another work tree of this clone tracks in-repo: {} exists."
WHOLE_CLONE = "is the whole clone's setting"
DOES_NOT_MOVE = "init does not move a repository's tracking"
THIS_CLONE = "this clone tracks in-repo: {} exists. A pointer to "
ALREADY_NAMES = "this clone's pointer (git config sessiontracking.root) already names another folder, which exists: "
#: The first way on a refusal over a LINKED work tree's register prints, for the work tree init ran in and the one named.
REMOVE_IT = ("If that work tree is no longer needed, removing it is your choice — `git -C \"{}\" worktree remove \"{}\"`, "
             "which git refuses while it holds changes not committed or is locked — then run init again.")
#: What a refusal over the MAIN work tree's register says in its place: git does not remove that one.
MAIN_STAYS = "That work tree is the clone's main one, which git does not remove."
#: The way on every such refusal ends with, for the work tree init ran in ({0}) and the folder it was asked for ({1}).
POINT_IT = ("To put the whole clone on {1} anyway, setting the pointer by hand is your choice — `git -C \"{0}\" config "
            "--local sessiontracking.root \"{1}\"` — then run init again; that work tree's st-* commands then read {1} too.")
#: Words that pick one backquoted command out of a sentence that prints more than one.
REMOVAL, BY_HAND, CLEAR = "worktree remove", f"config --local {KEY} ", "--unset"
#: git's own words when it will not remove a work tree that holds files not committed, and one that is locked (git 2.34).
GIT_KEEPS_IT = "contains modified or untracked files, use --force to delete it"
GIT_LOCKED = "cannot remove a locked working tree"
#: What a commit needs to fail for want of an identity (KNOWLEDGE.md, `git init --separate-git-dir`).
NO_IDENTITY = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.useConfigOnly", "GIT_CONFIG_VALUE_0": "true"}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


class World:
    """A clone of two work trees — `main` on branch `main`, `linked` on branch `old`, cut from the same commit — with no
    register in either; the folder an external store would take; HOME beside them."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.base = tmp_path
        self.main, self.linked, self.folder = tmp_path / "proj", tmp_path / "proj old", tmp_path / "One Drive" / "store"
        home = tmp_path / "home"
        home.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
                        GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(home),
                        LOCALAPPDATA=str(home / "AppData" / "Local"), PATH=f"{engine}{os.pathsep}{os.environ['PATH']}")
        self.main.mkdir()
        self.git(self.main, "init", "-q", "-b", "main")
        _write(self.main / "code.txt", "0\n")
        self.git(self.main, "add", "code.txt")
        self.git(self.main, "commit", "-q", "-m", "init")
        self.git(self.main, "worktree", "add", "-q", str(self.linked), "-b", "old")

    def run(self, cwd: Path, *argv: str, env: dict = None) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd, env=env or self.env, capture_output=True, encoding="utf-8")

    def git(self, cwd: Path, *args: str) -> str:
        done = self.run(cwd, "git", *args)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def init_from(self, tree: Path, folder: Path = None, *more: str, env: dict = None) -> dict:
        """`st-tracking init --external <folder>` (the world's, by default) and ``more`` run in ``tree``: its JSON, with
        the exit code as ``rc``."""
        done = self.run(tree, "st-tracking", "init", "--external", str(folder or self.folder), *more, env=env)
        assert done.stdout.startswith("{"), done
        return {**json.loads(done.stdout), "rc": done.returncode}

    def pointer(self) -> str:
        return self.run(self.main, "git", "config", "--local", "--get", KEY).stdout.strip()

    def run_as_printed(self, command: str, cwd: Path) -> subprocess.CompletedProcess:
        """A command a sentence printed in backticks, run as printed from ``cwd``."""
        return self.run(cwd, *shlex.split(command))


def a_register_in(world: World, tree: Path, folder: str, commit: bool = True) -> Path:
    """The starter's files under ``tree/folder``, committed on ``tree``'s branch unless told not to; the register's
    path."""
    for name in STARTER:
        _write(tree / folder / name, (THE_STARTER / name).read_bytes().decode("utf-8"))
    if commit:
        world.git(tree, "add", "--", folder)
        world.git(tree, "commit", "-q", "-m", "tracked in-repo")
    return tree / folder / "handoff" / "registry.yaml"


def the_git_command_it_prints(reason: str, words: str) -> str:
    """The one backquoted `git …` command of ``reason`` that holds ``words``; fails when there is not exactly one."""
    (command,) = [text for text in re.findall(r"`([^`]+)`", reason) if text.startswith("git ") and words in text]
    return command


def then_refused_and_nothing_made(world: World, answer: dict, register: Path) -> None:
    """`pointer_error`, naming the register, whose setting it is and what init does not do; no folder, no pointer."""
    assert (answer["rc"], answer["status"]) == (1, "pointer_error"), answer
    assert all(words in answer["reason"] for words in (OTHER_TREE.format(register), WHOLE_CLONE, DOES_NOT_MOVE)), answer
    assert (world.folder.exists(), world.pointer()) == (False, ""), answer


@pytest.mark.parametrize("folder", [".tracking", ".claude"])
@pytest.mark.parametrize("holder", ["main", "linked"])
def test_a_register_in_another_work_tree_refuses_init_and_is_named(tmp_path, st_engine, holder, folder):
    """From the linked work tree older than the main one's register, and the other way round; in either folder."""
    world = World(tmp_path, st_engine)
    tree, runs_in = (world.main, world.linked) if holder == "main" else (world.linked, world.main)
    register = a_register_in(world, tree, folder)
    then_refused_and_nothing_made(world, world.init_from(runs_in), register)


def test_the_work_trees_own_register_keeps_its_own_words(tmp_path, st_engine):
    """Both work trees track in-repo: the one init runs in is the one named, as before."""
    world = World(tmp_path, st_engine)
    a_register_in(world, world.main, ".tracking")
    own = a_register_in(world, world.linked, ".tracking")
    refused = world.init_from(world.linked)
    assert (refused["status"], THIS_CLONE.format(own) in refused["reason"]) == ("pointer_error", True), refused


def _no_register_anywhere(world: World) -> None:
    """The control: two work trees, neither tracks."""


def _the_work_tree_that_held_one_is_gone(world: World) -> None:
    """Its folder moved away: git still lists it, and it holds nothing."""
    a_register_in(world, world.linked, ".tracking")
    world.linked.rename(world.linked.with_name("elsewhere"))


def _a_register_on_a_branch_no_work_tree_has(world: World) -> None:
    """Committed on `old`, then left: a branch is not scanned."""
    a_register_in(world, world.linked, ".tracking")
    world.git(world.linked, "switch", "-q", "-c", "older", "HEAD~1")


@pytest.mark.parametrize("state", [_no_register_anywhere, _the_work_tree_that_held_one_is_gone,
                                   _a_register_on_a_branch_no_work_tree_has],
                         ids=["no-register", "a-work-tree-gone", "a-branch-not-checked-out"])
def test_init_goes_on_where_no_other_work_tree_holds_a_register(tmp_path, st_engine, state):
    world = World(tmp_path, st_engine)
    state(world)
    made = world.init_from(world.main)
    assert (made["rc"], made["status"], made["pointer"]) == (0, "created", "set"), made
    assert world.pointer() == str(world.folder)


def test_this_work_trees_own_folder_that_cannot_be_opened_is_judged_as_before(tmp_path, st_engine):
    """A structural one-off: `.tracking/` shut here and `$SESSION_TRACKING_ROOT` naming the root — nothing rests on that
    folder (AB-D33 (5)) — and no pointer yet, so the OTHER work trees are asked, and this one is not asked again."""
    world = World(tmp_path, st_engine)
    shut = world.main / ".tracking"
    shut.mkdir()
    shut.chmod(0)
    try:
        made = world.init_from(world.main, env={**world.env, "SESSION_TRACKING_ROOT": str(world.folder)})
    finally:
        shut.chmod(0o755)
    assert (made["status"], made.get("pointer")) == ("created", "set"), made


def test_a_re_run_that_leaves_the_pointer_as_it_is_answers_as_before(tmp_path, st_engine):
    """The clone already points at the store; a work tree that tracks in-repo since does not stop the re-run."""
    world = World(tmp_path, st_engine)
    assert world.init_from(world.linked)["status"] == "created"
    a_register_in(world, world.main, ".tracking")
    again = world.init_from(world.linked)
    assert (again["rc"], again["status"], again["pointer"]) == (0, "adopted", "unchanged"), again


def test_a_store_moved_is_adopted_at_its_new_place_whatever_another_work_tree_holds(tmp_path, st_engine):
    """The Phase 3 Exit's remedy of a moved store (11b F2): the pointer names a folder that is gone, every work tree
    already reads through it, and the repoint takes nothing from the one that holds a register since."""
    world = World(tmp_path, st_engine)
    assert world.init_from(world.main)["status"] == "created"
    moved = world.folder.with_name("moved store")
    world.folder.rename(moved)
    a_register_in(world, world.linked, ".tracking")

    again = world.init_from(world.main, moved)

    assert (again["rc"], again["status"], again["pointer"], world.pointer()) == (
        0, "adopted", "repointed", str(moved)), again


def _a_store_to_make(world: World) -> None:
    """The control: no store yet."""


def _a_creation_to_finish(world: World) -> None:
    """A first run whose commit failed (no identity): the store is there with no commit, and no pointer (11b F6)."""
    bare = {k: v for k, v in world.env.items() if not k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))}
    failed = world.init_from(world.main, env={**bare, **NO_IDENTITY})
    assert (failed["rc"] != 0, world.folder.exists(), world.pointer()) == (True, True, ""), failed


@pytest.mark.parametrize("before, made", [(_a_store_to_make, "created"), (_a_creation_to_finish, "adopted")],
                         ids=["a-store-to-make", "a-creation-to-finish"])
def test_removing_the_work_tree_the_refusal_names_lets_init_run_again(tmp_path, st_engine, before, made):
    """The first way on a refusal over a linked work tree prints, run as printed from a folder in no repository: the work
    tree goes, and the same init then goes on."""
    world = World(tmp_path, st_engine)
    before(world)
    a_register_in(world, world.linked, ".tracking")

    refused = world.init_from(world.main)
    assert REMOVE_IT.format(world.main, world.linked) in refused["reason"], refused
    removed = world.run_as_printed(the_git_command_it_prints(refused["reason"], REMOVAL), world.base)
    again = world.init_from(world.main)

    assert (removed.returncode, world.linked.exists()) == (0, False), removed.stderr
    assert (again["rc"], again["status"], again["pointer"], world.pointer()) == (0, made, "set", str(world.folder)), again


def _a_register_not_committed(world: World) -> tuple:
    """The register written and left out of every commit: the register, and git's words for a tree that holds changes."""
    return a_register_in(world, world.linked, ".tracking", commit=False), GIT_KEEPS_IT


def _a_locked_work_tree(world: World) -> tuple:
    """The register committed and the work tree locked: the register, and git's words for a locked tree."""
    register = a_register_in(world, world.linked, ".tracking")
    world.git(world.main, "worktree", "lock", str(world.linked))
    return register, GIT_LOCKED


@pytest.mark.parametrize("kept", [_a_register_not_committed, _a_locked_work_tree], ids=["not-committed", "locked"])
def test_git_keeps_the_work_trees_the_sentence_says_it_keeps_and_init_stays_refused(tmp_path, st_engine, kept):
    """The sentence's own caveat, run: git refuses the removal in its own words, the work tree and its register stay,
    and init is refused again."""
    world = World(tmp_path, st_engine)
    register, git_says = kept(world)

    refused = world.init_from(world.main)
    removed = world.run_as_printed(the_git_command_it_prints(refused["reason"], REMOVAL), world.base)

    assert REMOVE_IT.format(world.main, world.linked) in refused["reason"], refused
    assert (removed.returncode != 0, git_says in removed.stderr, register.is_file()) == (True, True, True), removed
    then_refused_and_nothing_made(world, world.init_from(world.main), register)


def test_the_main_work_trees_register_offers_no_removal_and_the_pointer_set_by_hand_goes_on(tmp_path, st_engine):
    """From a linked work tree older than the main one's register (4.2-13 K1): git does not remove the main work tree,
    so the one command printed sets the pointer; run as printed from a folder in no repository, the same init goes on."""
    world = World(tmp_path, st_engine)
    a_register_in(world, world.main, ".tracking")

    refused = world.init_from(world.linked)
    by_hand = world.run_as_printed(the_git_command_it_prints(refused["reason"], "git "), world.base)
    made = world.init_from(world.linked)

    assert refused["reason"].endswith(f" {MAIN_STAYS} {POINT_IT.format(world.linked, world.folder)}"), refused
    assert (by_hand.returncode, made["rc"], made["status"], made["pointer"]) == (0, 0, "created", "unchanged"), made
    assert world.pointer() == str(world.folder)


def a_store_the_clone_points_at_and_a_register_in_the_linked_tree(world: World) -> Path:
    """`first store`, made by init from the main work tree, then the linked work tree's register: the store."""
    first = world.folder.with_name("first store")
    assert world.init_from(world.main, first)["status"] == "created"
    a_register_in(world, world.linked, ".tracking")
    return first


def _the_old_store(world: World, first: Path) -> tuple:
    """Back to the store the pointer named before it was cleared: the folder, no more options, and init adopts it."""
    return first, (), "adopted"


def _a_new_store(world: World, first: Path) -> tuple:
    """On to the folder init was first asked for, its git data apart from the first store's (the default): created."""
    return world.folder, ("--git-data", str(world.base / "data two.git")), "created"


@pytest.mark.parametrize("target", [_the_old_store, _a_new_store], ids=["the-old-store", "a-new-store"])
def test_a_pointer_cleared_as_init_says_meets_the_other_work_tree_and_the_pointer_set_by_hand_goes_on(
        tmp_path, st_engine, target):
    """11b F1 and 4.2-13 K1, a story: the clone points at a store that exists; init towards another folder says to clear
    the pointer and run init again; run as printed, the clone has no pointer, so the linked work tree that tracks in-repo
    is asked about, and init — towards either store — is refused with both ways on; the pointer set by hand as printed,
    the same init goes on, the linked work tree kept."""
    world = World(tmp_path, st_engine)
    folder, more, made_as = target(world, a_store_the_clone_points_at_and_a_register_in_the_linked_tree(world))

    elsewhere = world.init_from(world.main, None, "--git-data", str(world.base / "data two.git"))
    cleared = world.run_as_printed(the_git_command_it_prints(elsewhere["reason"], CLEAR), world.main)
    asked = world.init_from(world.main, folder, *more)
    by_hand = world.run_as_printed(the_git_command_it_prints(asked["reason"], BY_HAND), world.base)
    made = world.init_from(world.main, folder, *more)

    assert (elsewhere["reason"].startswith(ALREADY_NAMES), cleared.returncode, asked["status"]) == (
        True, 0, "pointer_error"), asked
    assert asked["reason"].endswith(
        f" {REMOVE_IT.format(world.main, world.linked)} {POINT_IT.format(world.main, folder)}"), asked
    assert (by_hand.returncode, made["rc"], made["status"], world.pointer(), world.linked.exists()) == (
        0, 0, made_as, str(folder), True), made
