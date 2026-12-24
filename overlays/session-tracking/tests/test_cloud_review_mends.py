"""The cloud review's mends (slice A of pull request 95, 2026-12-24): three decisions, each told where it can fail.

| the decision | what it claims | the world where a drift shows |
|---|---|---|
| the archive folder is named to git only while it holds a file (`orchestrator._holds_a_file`; finding U1) | a schema-1 handoff commits whatever its archive folder holds — nothing, or an empty folder; a commit a hook refuses is rolled back whole | a disk that IGNORES letter case: there the folder goes to git with letter-case magic, and `git add` dies on a folder it knows no file of. A refused commit: both kinds of disk — where letter case counts the restore named the folder |
| …and it IS named once a file is in it | a handoff that rotates its first entries into an empty archive commits them | both kinds of disk |
| a call that hands git path magic says `--no-literal-pathspecs` itself (`gitio.grep_tracked`, `init._commit_everything_but`; finding U4) | under an inherited `GIT_LITERAL_PATHSPECS=1` the key scan still finds a key the tracked text spells, and a fresh history still leaves a conflicted copy out | pytest's own folder; the variable is in the child's environment alone |
| `*`, `?` and `[` are no part of a folder name (`register.schema._NOT_IN_ARC_NAME`; finding U3, the user's ruling) | `st-arc start` and `adopt` refuse such a name in the refusal's own words, and so does a register whose `layout:` names a folder so; `]` alone is a name | pytest's own folder |

A world is a scratch project on `main`; its commands name it by `--repo-root`. **Letter case needs a case-INSENSITIVE
filesystem** — the candidates are `test_paths_git_is_handed.py`'s: the folders `$ST_TEST_CASE_INSENSITIVE_DIRS` names,
else pytest's own folder, then `/mnt/i/workspaces/tmp`. Such a test builds in a folder of its own and REMOVES that one
folder when it ends (T-193); with none, it SKIPS, naming what is missing.

Executable-spec style: the handoffs and the names are state -> verdict families (builder nouns, one verdict each); the
refused commit and the two inherited-variable stories narrate a `when_` and end on their `then_`. Self-contained — the
mutation tool copies one test file plus conftest.py — and every world is built inside the test body: a helper FAILS,
it never ERRORS. Rows `CR1`–`CR13` of `mutate_goldens.py` each redden exactly the tests they name; every test here is
red under at least one of them.
"""

import json
import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List

import pytest

from sessiontracking.register import load_register
from sessiontracking.register.schema import RegistryError

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the words of the world ---------------------------------------------------------------------------------

PROJECT, MAIN = "proj", "main"
CLAUDE, TRACKING = ".claude", ".tracking"
#: The two kinds of disk a story is told on.
IGNORES_LETTER_CASE, TELLS_LETTER_CASE_APART = "ignores-letter-case", "tells-letter-case-apart"
DISKS = [IGNORES_LETTER_CASE, TELLS_LETTER_CASE_APART]
CANDIDATES_VAR = "ST_TEST_CASE_INSENSITIVE_DIRS"
DRVFS_SCRATCH = Path("/mnt/i/workspaces/tmp")
CASE_PREFIX = "st-crm-case."

# The answers' own words.
STAGE_OK, COMMITTED, FAILED, KEY_ERROR, FRESH_HISTORY = "stage_ok", "committed", "failed", "key_error", "fresh_history"
APPLY_FAILED, ROLLBACK_FAILED = "apply/commit failed", "ROLLBACK FAILED"
NOT_ONE_FOLDER_NAME = "must be one folder name"
#: The three characters git reads as a pattern, as both refusals list them.
THE_PATTERN_CHARACTERS = "* ? ["
KEY_IN_TRACKED_TEXT = "already occurs as a `ZA-<number>` prefix"

V1_REGISTRY = """\
version: 1
roles:
  current-status:
    file: .claude/session-context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  log-entry:
    file: .claude/session-log.md
    locator: {type: structural, pattern: '^---$', occurrence: 1, position: after}
    write_mode: prepend
  header-current-session:
    file: .claude/session-log.md
    locator: {type: field, label: Current Session}
    write_mode: nomodel
  header-current-layer:
    file: .claude/session-log.md
    locator: {type: field, label: Current Layer}
    write_mode: nomodel
"""
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"
LOG_HEAD = "# Session Log\n\n**Current Layer:** a layer\n**Current Session:** {session}\n\n---\n\n"
#: No entry yet: the handoff writes the first, and rotation, which keeps one, moves nothing.
LOG_WITH_NO_ENTRY = LOG_HEAD.format(session="none yet")
#: Two entries: the handoff adds a third and ROTATES the two older ones into `archive/`.
LOG_WITH_TWO_ENTRIES = (LOG_HEAD.format(session="2026-12-10 — Session 2: Second")
                        + "## 2026-12-10 — Session 2: Second\n\n### Next\n- the second next\n\n"
                          "## 2026-12-09 — Session 1: First\n\n### Next\n- the first next\n")
ROTATED = ("archive/session-log-2026-12-09-s1-first.md", "archive/session-log-2026-12-10-s2-second.md")


def v1_files(log: str) -> dict:
    return {"handoff/registry.yaml": V1_REGISTRY, "session-log.md": log, "session-context.md": CONTEXT,
            ".gitignore": "local/\n"}


def v1_payload(title: str) -> str:
    return (f"---\nsession_title: {title}\ncurrent_layer: another layer\n---\n## role: log-entry\n\n"
            "### context\nresumed\n\n### what_was_done\n- worked\n\n### next\n- more\n\n"
            "## role: current-status\n\nnew status\n")


V2_REGISTRY = """\
version: 2
roles:
  current-status:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  backlog:
    scope: shared
    file: tasks.md
    locator: {type: ref_block, key: backlog}
    write_mode: append
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
  arc-backlog:
    scope: arc
    file: arcs/{arc}/tasks.md
    locator: {type: ref_block, key: backlog}
    write_mode: append
"""
TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 Foo\n<!-- /ref:backlog -->\n"
V2_FILES = {"handoff/registry.yaml": V2_REGISTRY, "context.md": CONTEXT, "tasks.md": TASKS,
            ".gitignore": "local/\n*.st-tmp\n"}
#: A document of the project that spells an id of the key `ZA`.
A_NOTE, ITS_LINE = "notes.md", "notes.md:1"
#: A sync tool's conflicted copy of a tracking file, as `init` names it in what it left out.
A_CONFLICTED_COPY = "context-LAPTOP.md"
#: What a session may inherit: the variable that makes git read every path it is handed as a file's NAME.
INHERITED = {"with-literal-pathspecs-inherited": {"GIT_LITERAL_PATHSPECS": "1"}, "with-nothing-inherited": {}}
#: An arc's name holding one character git reads as a pattern.
PATTERNED_NAMES = {"a-star": "w*", "a-question-mark": "w?rk", "a-bracket": "w[o]rk"}
#: A closing bracket alone opens no pattern: it stays a name.
A_NAME_WITH_A_CLOSING_BRACKET = "w]x"


# ---- the two kinds of disk --------------------------------------------------------------------------------------

def case_candidates(tmp_path: Path) -> list:
    """The folders tried for a case-insensitive filesystem, in order (see the module doc)."""
    named = os.environ.get(CANDIDATES_VAR)
    if named is not None:
        return [Path(folder) for folder in named.split(os.pathsep) if folder]
    return [tmp_path, DRVFS_SCRATCH]


def _same_entry(a: Path, b: Path) -> bool:
    try:
        return os.path.samestat(os.lstat(a), os.lstat(b))
    except OSError:
        return False


def a_case_insensitive_folder(tmp_path: Path) -> Path:
    """The first candidate where a name in another letter case is the same folder, or a SKIP."""
    for candidate in case_candidates(tmp_path):
        if not candidate.is_dir():
            continue
        with tempfile.TemporaryDirectory(prefix=CASE_PREFIX, dir=candidate) as throwaway:
            if _same_entry(Path(throwaway), Path(throwaway).parent / Path(throwaway).name.upper()):
                return candidate
    pytest.skip(f"no case-insensitive filesystem among {[str(c) for c in case_candidates(tmp_path)]} "
                f"(set {CANDIDATES_VAR} to a folder on one): an empty folder is refused by git there alone")


def a_folder_that_tells_letter_case_apart(tmp_path: Path) -> Path:
    """pytest's own folder, where `x` and `X` are two names — or a SKIP where they are one."""
    (tmp_path / "probe").mkdir()
    if _same_entry(tmp_path / "probe", tmp_path / "PROBE"):
        pytest.skip(f"{tmp_path} ignores letter case: this story needs a filesystem that tells it apart")
    return tmp_path / "apart"


@contextmanager
def a_base_on(disk: str, tmp_path: Path) -> Iterator[Path]:
    """A fresh folder on ``disk`` for the body of a `with`. On the disk that ignores letter case it is removed, with
    the world built in it, when the body ends, passed or failed (T-193) — only that one folder ever is."""
    if disk == TELLS_LETTER_CASE_APART:
        yield a_folder_that_tells_letter_case_apart(tmp_path)
        return
    with tempfile.TemporaryDirectory(prefix=CASE_PREFIX, dir=a_case_insensitive_folder(tmp_path)) as base:
        yield Path(base)


# ---- git, and the world: wiring every noun below hides -----------------------------------------------------------

_GIT_SETTINGS = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
                 "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def _clean_environment() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    return {**env, **_GIT_SETTINGS}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


class World:
    """A scratch project (`work/proj`, on `main`) and the environment its commands run in — `HOME` redirected into
    the world, the test's engine first on PATH. ``inherited`` is what the ENGINE's commands find in their
    environment beside it; the world's own git calls never see it."""

    def __init__(self, base: Path, engine: Path, *, inherited: dict = None):
        self.base = base
        self.home = base / "home"
        self.home.mkdir(parents=True, exist_ok=True)
        self.env = {**_clean_environment(), "HOME": str(self.home),
                    "LOCALAPPDATA": str(self.home / "AppData" / "Local"),
                    "PATH": f"{engine}{os.pathsep}{os.environ['PATH']}"}
        self.inherited = dict(inherited or {})
        self.top = base / "work" / PROJECT
        self.fired = base / "the-hook-fired"

    # -- git, and the commands --
    def git(self, *args: str, cwd: Path = None) -> str:
        done = subprocess.run(["git", *args], cwd=cwd or self.top, env=self.env, capture_output=True, encoding="utf-8")
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout.rstrip("\n")

    def answered(self, command: str, *args: str, named: bool = True, inheriting: bool = True) -> dict:
        """``command [--repo-root <top>] args`` run in the top — under what the world inherits, unless the step
        belongs to the world's making (``inheriting=False``): its JSON answer with its exit code as ``rc``."""
        argv = [command, *(["--repo-root", str(self.top)] if named else []), *args]
        env = {**self.env, **(self.inherited if inheriting else {})}
        done = subprocess.run(argv, cwd=self.top, env=env, capture_output=True, encoding="utf-8")
        assert done.stdout.startswith("{"), f"{' '.join(argv)} printed no answer: {done.stdout!r} {done.stderr!r}"
        return {"rc": done.returncode, **json.loads(done.stdout)}

    def hands_off(self, title: str) -> List[dict]:
        """`st-handoff --payload`, then `--id <its handle>` when it staged: what each answered."""
        _write(self.base / "payload.md", v1_payload(title))
        answers = [self.answered("st-handoff", "--payload", str(self.base / "payload.md"))]
        if answers[0].get("status") == STAGE_OK:
            answers.append(self.answered("st-handoff", "--id", answers[0]["handle"]))
        return answers

    # -- building --
    def new_project(self, files: dict, *, under: str, more: dict = None) -> "World":
        """The project on `main`: ``files`` under the tracking folder ``under``, ``more`` at its top, all committed."""
        self.top.mkdir(parents=True)
        self.git("init", "-q", "-b", MAIN)
        written = {"code.txt": "0\n", **(more or {}), **{f"{under}/{rel}": text for rel, text in files.items()}}
        for rel, text in written.items():
            _write(self.top / rel, text)
        self.git("add", *written)
        self.git("commit", "-q", "-m", "init")
        return self

    def rejects_commits(self) -> None:
        """A `pre-commit` hook that rejects every commit, and leaves a mark each time it is asked."""
        hook = self.top / ".git" / "hooks" / "pre-commit"
        _write(hook, f"#!/bin/sh\necho asked >> '{self.fired}'\nexit 1\n")
        hook.chmod(0o755)

    # -- what the world holds --
    def committed_by_head(self) -> List[str]:
        """HEAD's subject, then each file it changed as `git show --name-status` says it."""
        return self.git("show", "--name-status", "--format=%s", "HEAD").split("\n")

    def tracking_files_as_they_are(self, under: str) -> dict:
        """Every file below the tracking folder but the git-ignored `local/` (where a refused run keeps its own
        record), byte for byte; git's status of the whole project; HEAD."""
        root = self.top / under
        files = {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*"))
                 if path.is_file() and path.relative_to(root).parts[0] != "local"}
        return {"files": files, "status": self.git("status", "--porcelain", "--untracked-files=all"),
                "head": self.git("rev-parse", "HEAD")}


# ---- U1: the archive folder a schema-1 handoff meets -------------------------------------------------------------

#: What the archive folder holds when the first handoff comes: nothing of it exists; it is there and empty (as a
#: handoff that failed leaves it); it holds a folder and still no file.
ARCHIVES = {"no-archive-folder": (), "an-empty-archive-folder": ("archive",),
            "an-archive-holding-an-empty-folder": ("archive/empty",)}


def a_project_before_its_first_handoff(base: Path, engine: Path, archive: str) -> World:
    world = World(base, engine).new_project(v1_files(LOG_WITH_NO_ENTRY), under=CLAUDE)
    for folder in ARCHIVES[archive]:
        (world.top / CLAUDE / folder).mkdir(parents=True)
    return world


def a_project_whose_next_handoff_rotates(base: Path, engine: Path) -> World:
    return World(base, engine).new_project(v1_files(LOG_WITH_TWO_ENTRIES), under=CLAUDE)


def then_the_handoff_is_committed_and_nothing_is_left_over(world: World, answers: List[dict]) -> None:
    assert [answer["status"] for answer in answers] == [STAGE_OK, COMMITTED], answers
    assert world.git("status", "--porcelain", "--untracked-files=all") == "", "the handoff left something uncommitted"
    assert world.committed_by_head()[0].startswith("chore(session-handoff): session "), world.committed_by_head()


@pytest.mark.parametrize("archive", list(ARCHIVES))
def test_a_first_handoff_commits_whatever_its_archive_folder_holds(archive, tmp_path, st_engine):
    with a_base_on(IGNORES_LETTER_CASE, tmp_path) as base:
        world = a_project_before_its_first_handoff(base, st_engine, archive)

        answers = world.hands_off("First handoff")

        then_the_handoff_is_committed_and_nothing_is_left_over(world, answers)


@pytest.mark.parametrize("disk", DISKS)
def test_a_handoff_that_rotates_into_an_archive_with_no_file_commits_what_it_rotated(disk, tmp_path, st_engine):
    with a_base_on(disk, tmp_path) as base:
        world = a_project_whose_next_handoff_rotates(base, st_engine)

        answers = world.hands_off("Third")

        then_the_handoff_is_committed_and_nothing_is_left_over(world, answers)
        rotated_in = [line for line in world.committed_by_head() if "archive/" in line]
        assert rotated_in == [f"A\t{CLAUDE}/{name}" for name in ROTATED], world.committed_by_head()


def when_the_first_handoff_meets_a_hook_that_rejects_commits(world: World) -> List[dict]:
    world.rejects_commits()
    return world.hands_off("First handoff")


def then_it_failed_at_the_commit_and_said_nothing_of_a_rollback(world: World, answers: List[dict]) -> None:
    assert world.fired.is_file(), f"the commit was never reached — the story's premise: {answers}"
    assert [answer["status"] for answer in answers] == [STAGE_OK, FAILED], answers
    assert APPLY_FAILED in answers[1]["reason"] and ROLLBACK_FAILED not in answers[1]["reason"], answers[1]["reason"]


@pytest.mark.parametrize("disk", DISKS)
def test_a_commit_refused_over_an_empty_archive_leaves_the_tracking_files_as_they_were(disk, tmp_path, st_engine):
    with a_base_on(disk, tmp_path) as base:
        world = a_project_before_its_first_handoff(base, st_engine, "an-empty-archive-folder")
        before = world.tracking_files_as_they_are(CLAUDE)

        answers = when_the_first_handoff_meets_a_hook_that_rejects_commits(world)

        then_it_failed_at_the_commit_and_said_nothing_of_a_rollback(world, answers)
        assert world.tracking_files_as_they_are(CLAUDE) == before


# ---- U4: what a session inherits must not silence path magic -----------------------------------------------------

def a_tracked_project_whose_text_spells_an_id_of_the_key_za(base: Path, engine: Path, inherited: dict) -> World:
    return World(base, engine, inherited=inherited).new_project(V2_FILES, under=TRACKING,
                                                                more={A_NOTE: "see ZA-7 for the reason\n"})


def then_the_key_is_refused_for_the_line_that_spells_it(world: World, answer: dict) -> None:
    assert (answer["rc"], answer["status"]) == (1, KEY_ERROR), answer
    assert KEY_IN_TRACKED_TEXT in answer["reason"] and ITS_LINE in answer["reason"], answer["reason"]
    assert world.committed_by_head()[0] == "init", "an arc was made under a key the tracked text already spells"


@pytest.mark.parametrize("inherited", list(INHERITED))
def test_a_key_the_tracked_text_spells_is_refused_whatever_the_session_inherits(inherited, tmp_path, st_engine):
    world = a_tracked_project_whose_text_spells_an_id_of_the_key_za(tmp_path, st_engine, INHERITED[inherited])

    answer = world.answered("st-arc", "adopt", "alpha", "--key", "ZA")

    then_the_key_is_refused_for_the_line_that_spells_it(world, answer)


def a_store_that_lost_its_history_and_holds_a_conflicted_copy(world: World) -> Path:
    """An external store `init` made, a conflicted copy of its context file added, its git data moved aside."""
    store = world.base / "store"
    made = world.answered("st-tracking", "init", "--external", str(store), named=False, inheriting=False)
    assert made["status"] == "created", made
    _write(store / A_CONFLICTED_COPY, (store / "context.md").read_text(encoding="utf-8") + "an edit on the laptop\n")
    data = Path(made["git_data"])
    data.rename(data.with_name("moved-aside.git"))
    return store


def then_the_fresh_history_holds_every_file_but_the_copy(world: World, store: Path, answer: dict) -> None:
    assert (answer["rc"], answer["status"]) == (0, FRESH_HISTORY), answer
    tracked = world.git("ls-files", cwd=store).split("\n")
    assert A_CONFLICTED_COPY not in tracked and "context.md" in tracked, tracked
    assert any(A_CONFLICTED_COPY in warning for warning in answer["warnings"]), answer["warnings"]


@pytest.mark.parametrize("inherited", list(INHERITED))
def test_a_fresh_history_leaves_a_conflicted_copy_out_whatever_the_session_inherits(inherited, tmp_path, st_engine):
    world = World(tmp_path, st_engine, inherited=INHERITED[inherited]).new_project({}, under=CLAUDE)
    store = a_store_that_lost_its_history_and_holds_a_conflicted_copy(world)

    answer = world.answered("st-tracking", "init", "--external", str(store), "--fresh-history", named=False)

    then_the_fresh_history_holds_every_file_but_the_copy(world, store, answer)


# ---- U3: a folder name holds no character git reads as a pattern --------------------------------------------------

def a_tracked_project(base: Path, engine: Path) -> World:
    return World(base, engine).new_project(V2_FILES, under=TRACKING)


def then_the_name_is_refused_in_the_refusals_own_words(world: World, answer: dict, name: str) -> None:
    assert (answer["rc"], answer["status"]) == (1, KEY_ERROR), answer
    assert f"arc name {name!r} {NOT_ONE_FOLDER_NAME}" in answer["reason"], answer["reason"]
    assert THE_PATTERN_CHARACTERS in answer["reason"], answer["reason"]
    assert world.committed_by_head()[0] == "init" and not (world.top / TRACKING / "arcs").exists()


@pytest.mark.parametrize("name", list(PATTERNED_NAMES.values()), ids=list(PATTERNED_NAMES))
@pytest.mark.parametrize("command", [("start", "--from", MAIN), ("adopt",)], ids=["start", "adopt"])
def test_an_arc_is_not_named_with_a_character_git_reads_as_a_pattern(command, name, tmp_path, st_engine):
    world = a_tracked_project(tmp_path, st_engine)

    answer = world.answered("st-arc", command[0], name, "--key", "ZB", *command[1:])

    then_the_name_is_refused_in_the_refusals_own_words(world, answer, name)


def test_a_closing_bracket_alone_is_still_a_name(tmp_path, st_engine):
    world = a_tracked_project(tmp_path, st_engine)

    answer = world.answered("st-arc", "adopt", A_NAME_WITH_A_CLOSING_BRACKET, "--key", "ZB")

    assert (answer["rc"], answer["status"]) == (0, COMMITTED), answer
    assert (world.top / TRACKING / "arcs" / A_NAME_WITH_A_CLOSING_BRACKET / "arc.yaml").is_file()


@pytest.mark.parametrize("character", list("*?["), ids=["a-star", "a-question-mark", "a-bracket"])
def test_a_registers_layout_names_no_folder_with_a_character_git_reads_as_a_pattern(character, tmp_path):
    registry = tmp_path / "registry.yaml"
    _write(registry, V2_REGISTRY.replace("version: 2\n", f'version: 2\nlayout:\n  arcs: "a{character}"\n'))

    with pytest.raises(RegistryError) as refusal:
        load_register(registry, schemas=(1, 2))

    assert f"arcs {NOT_ONE_FOLDER_NAME}" in str(refusal.value), str(refusal.value)
    assert THE_PATTERN_CHARACTERS in str(refusal.value), str(refusal.value)
