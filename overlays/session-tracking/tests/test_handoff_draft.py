"""`st-handoff --draft`: the engine writes the handoff's draft, the author edits it, the stage takes it (session-arcs step
4.2; AB-D36 (1), AB-D37) — and the stage's mends that came with it (T-227 (a)–(e), T-217).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- a draft → edit → stage → promote, and what moved between the draft and the stage — stories that vary a SEQUENCE of
  commands: `given_ / when_ / then_`, each in the three layouts (`.tracking/` in the project; an arc there; an external
  store with an arc), every world holding EMPTY blocks — the starter's, which today's engine rewrites;
- what refuses a draft — a state → verdict family: one builder per state, ONE verdict
  (`then_refused_and_the_world_as_it_was`), parametrized;
- a region's own round trip — a state → verdict family over the line shapes the oracle measured (21 cases,
  `tools/draft-oracle-4.2-1/probe_edges.py`): builder `a_world_whose_status_holds`, verdict `what_the_draft_does`.

Every command runs through the real launchers (`conftest.st_engine`) with HOME inside `tmp_path`; nothing imports the
draft's module, so on an engine without it each test FAILS, it never ERRORS. Every world is built in the test's body;
a helper FAILS, it never ERRORS; the vocabulary lives here (the mutation tool copies one test file plus conftest.py).
"""

import hashlib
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

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

THE_STARTER = Path(sessiontracking.__file__).resolve().parent / "assets" / "starter"
STARTER = ["handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md"]
IGNORE = "!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
ALPHA, ZA = "alpha", "ZA"
IN_REPO, ON_AN_ARC, EXTERNAL = "in-repo", "arc", "external"
LAYOUTS = [IN_REPO, ON_AN_ARC, EXTERNAL]
#: The one non-empty region of every world; every other block stays as the starter made it — EMPTY.
STATUS = "the shared status\nsecond line\n"
OPEN_TASKS = "- [ ] T-1 the first\n- [ ] T-2 twice open\n- [ ] T-2 its twin\n- [x] T-3 done\n"

# The sentences, each by its own words.
AS_WRITTEN = "this is the draft as `st-handoff --draft` wrote it: fill"
PENDING = "a staged run is waiting:"
#: What a pending run MAY cost a draft staged beside it (4.2-5, mend 5: not "will").
PENDING_MAY = "and if both write one region, the one promoted second is refused for it"
HOLDS_EDITS = "holds edits since `st-handoff --draft` wrote it"
#: What lies at the draft's path and is no draft `--draft` wrote: no stage of it offered, only "move it away" (C13).
NOT_A_DRAFT = "is not a draft `st-handoff --draft` wrote — {}. Move it away; then draft again. Nothing was written."
NO_STAMP = NOT_A_DRAFT.format("it holds no stamp of `st-handoff --draft`")
AS_WRITTEN_AMEND = "this is the draft as `st-handoff --draft --amend` wrote it: file a task"
SUBJECT_LEFT_OUT = "is left out of what_was_done: it quotes a block marker"
REPLACED = "held a draft left as `st-handoff --draft` wrote it; it was replaced"
#: Two roles whose regions overlap: a WARNING of the register's, no refusal (4.2-5, mend 5).
OVERLAP = ("locate overlapping spans of context.md: edit at most one of them in a handoff, and give each role a block "
           "of its own in the register")
NOT_ROUND_TRIPPED = "cannot be copied into a draft as it stands"
NEEDS_SCHEMA_2 = "--draft needs register schema 2, and this repository's register is schema 1"
#: The uncommitted paths, named as git names them in the repository that holds them, which is named (C4).
UNCOMMITTED = "uncommitted changes in {}"
PRECONDITION = "precondition: tracking files have uncommitted changes in {}"
COMMITS_SINCE = "1 commit(s) a handoff credits came since, which its what_was_done was seeded without: 'more work'"
REGISTER_CHANGED = "changed since this payload was drafted: move this payload aside, then draft again"
MARKER = "holds the block marker(s)"
STALE = "changed since this block was written against it"
NOT_A_FILE = "is not a file — nothing was staged"
KEPT_IN = "the payload's text is kept in"
COPY = "conflicted copy"

SCHEMA_1_REGISTER = """\
version: 1
roles:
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
  current-status:
    file: .claude/session-context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  tasks-checkoff:
    file: .claude/tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
"""


# ---- the vocabulary: a project, its tracking root, the commands -----------------------------------------------------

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


class World:
    """A project, `my project` (a space in its path), its tracking root — `.tracking/` in it, or the store `One
    Drive/tracking` beside it — and the arc it hands off for, if any; HOME inside ``tmp_path``."""

    def __init__(self, tmp_path: Path, engine: Path, layout: str):
        self.base, self.layout, self.home = tmp_path, layout, tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.project = tmp_path / "my project"
        external = layout == EXTERNAL
        self.root = tmp_path / "One Drive" / "tracking" if external else self.project / ".tracking"
        self.store = self.root if external else self.project
        self.arc = None if layout == IN_REPO else ALPHA
        #: The flags `when_drafted` adds — a builder of the refusal family may set `--amend`.
        self.draft_flags = ()

    def run(self, *argv: str, cwd: Path = None) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd or self.project, env=self.env, capture_output=True,
                              encoding="utf-8")

    def git(self, folder: Path, *args: str) -> str:
        done = self.run("git", *args, cwd=folder)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def answer(self, *argv: str) -> dict:
        """The JSON a command printed, with its exit code as ``rc``."""
        done = self.run(*argv)
        assert done.stdout.startswith("{"), f"no JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
        return {**json.loads(done.stdout), "rc": done.returncode}

    def arc_args(self) -> list:
        return ["--arc", self.arc] if self.arc else []

    def context(self, arc: bool = False) -> Path:
        return self.root / "arcs" / ALPHA / "context.md" if arc else self.root / "context.md"

    def tasks(self) -> Path:
        return self.root / "tasks.md"

    def commit_in_store(self, message: str, *paths: Path) -> None:
        self.git(self.store, "add", *(str(path.relative_to(self.store)) for path in paths))
        self.git(self.store, "commit", "-q", "-m", message)


def _a_project(world: World) -> None:
    world.project.mkdir(parents=True)
    world.git(world.project, "init", "-q", "-b", "main")
    _write(world.project / "code.txt", "0\n")
    world.git(world.project, "add", "code.txt")
    world.git(world.project, "commit", "-q", "-m", "init")


def _published(world: World) -> None:
    """`main` pushed to a bare remote beside the project, `origin/HEAD` naming it: `st-arc start`'s branch point."""
    remote = world.base / "remote.git"
    world.git(world.base, "init", "-q", "--bare", str(remote))
    world.git(world.project, "remote", "add", "origin", str(remote))
    world.git(world.project, "push", "-q", "origin", "main")
    world.git(world.project, "remote", "set-head", "origin", "main")


def _the_starter_in_the_project(world: World) -> None:
    _write(world.root / ".gitignore", IGNORE)
    for name in STARTER:
        _write(world.root / name, _text(THE_STARTER / name))
    world.git(world.project, "add", ".tracking")
    world.git(world.project, "commit", "-q", "-m", "tracking files (the starter)")


def _with_interior(text: str, key: str, new: str, prefix: str = "ref") -> str:
    opening, closing = f"<!-- {prefix}:{key} -->", f"<!-- /{prefix}:{key} -->"
    start = text.index("\n", text.index(opening)) + 1
    return text[:start] + new + text[text.index(closing):]


def _its_status_and_tasks(world: World, status: str = STATUS) -> None:
    """``status`` in `current-status`, the open tasks in the shared backlog — committed; every other block EMPTY."""
    _write(world.context(), _with_interior(_text(world.context()), "current-status", status))
    _write(world.tasks(), _with_interior(_text(world.tasks()), "backlog", OPEN_TASKS))
    world.commit_in_store("status and tasks", world.context(), world.tasks())


def given_a_world(tmp_path: Path, engine: Path, layout: str, status: str = STATUS) -> World:
    """The project on `main`, published; its tracking root made as the layout makes it — the starter's files — with
    ``status`` and the open tasks committed; on an arc, `st-arc start alpha --key ZA` (its blocks all EMPTY)."""
    world = World(tmp_path, engine, layout)
    _a_project(world)
    if layout == EXTERNAL:
        made = world.answer("st-tracking", "init", "--external", str(world.root))
        assert (made["rc"], made["status"]) == (0, "created"), made
    else:
        _the_starter_in_the_project(world)
    _its_status_and_tasks(world, status)
    _published(world)
    if world.arc:
        started = world.answer("st-arc", "start", ALPHA, "--key", ZA)
        assert started["status"] == "committed", started
    return world


def given_a_schema_1_project(tmp_path: Path, engine: Path) -> World:
    world = World(tmp_path, engine, IN_REPO)
    _a_project(world)
    _write(world.project / ".claude" / "handoff" / "registry.yaml", SCHEMA_1_REGISTER)
    world.git(world.project, "add", ".claude")
    world.git(world.project, "commit", "-q", "-m", "schema 1")
    return world


def when_drafted(world: World, *flags: str) -> dict:
    return world.answer("st-handoff", "--draft", *world.arc_args(), *world.draft_flags, *flags)


def when_staged(world: World, path: Path, *flags: str) -> dict:
    return world.answer("st-handoff", "--payload", str(path), *world.arc_args(), *flags)


def when_promoted(world: World, handle: str) -> dict:
    return world.answer("st-handoff", "--id", handle)


def when_handed_off(world: World, path: Path, *flags: str) -> dict:
    """Staged and promoted; the stage must answer `stage_ok`. The promote's answer."""
    staged = when_staged(world, path, *flags)
    assert (staged["rc"], staged["status"]) == (0, "stage_ok"), staged
    return when_promoted(world, staged["handle"])


def a_draft(world: World, *flags: str) -> Path:
    """`st-handoff --draft`, which must write; the file it names."""
    drafted = when_drafted(world, *flags)
    assert (drafted["rc"], drafted["status"]) == (0, "draft_written"), drafted
    return Path(drafted["path"])


def filled(text: str, world: World) -> str:
    """The minimum an author types: a title, a summary, a Next off an arc, a what_was_done when none was seeded."""
    text = text.replace("session_title:\n", "session_title: A session\n", 1)
    text = text.replace("### summary\n\n", "### summary\nOne paragraph.\n\n", 1)
    text = text.replace("### what_was_done\n\n", "### what_was_done\n- something\n\n", 1)
    return text if world.arc else text.replace("### next\n\n", "### next\n- go on\n\n", 1)


def its_minimum_filled(world: World, path: Path) -> None:
    _write(path, filled(_text(path), world))


def edited(path: Path, old: str, new: str) -> None:
    text = _text(path)
    assert old in text, f"{old!r} is not in the draft"
    _write(path, text.replace(old, new, 1))


def with_a_task(path: Path, line: str) -> None:
    """``line`` filed in the draft's task block — the last block, so the line goes at the end."""
    _write(path, _text(path) + f"{line}\n")


def with_a_checkoff(path: Path, task_id: str) -> None:
    edited(path, "checkoffs: []", f"checkoffs: [{task_id}]")


def a_commit_in_the_project(world: World) -> None:
    _write(world.project / "code.txt", "1\n")
    world.git(world.project, "add", "code.txt")
    world.git(world.project, "commit", "-q", "-m", "more work")


def the_world_as_it_is(world: World) -> dict:
    """Every file's bytes under the project and the tracking root (git's own folders left out), git's status of both
    repositories and their HEADs — what "left as it was" compares."""
    files = {}
    for top in {world.project, world.root}:
        for path in sorted(top.rglob("*")):
            if path.is_file() and ".git" not in path.relative_to(top).parts:
                files[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    repos = {world.project, world.store}
    state = {str(repo): (world.git(repo, "status", "--porcelain", "--untracked-files=all"),
                         world.run("git", "rev-parse", "-q", "--verify", "HEAD", cwd=repo).stdout) for repo in repos}
    return {"files": files, "git": state}


def region_files(world: World) -> dict:
    """The bytes of every file a region or a task lives in — `context.md`, `tasks.md`, and the arc's."""
    names = [world.context(), world.tasks()] + ([world.context(arc=True), world.root / "arcs" / ALPHA / "tasks.md"]
                                                 if world.arc else [])
    return {str(path): path.read_bytes() for path in names}


def in_its_repository(world: World, *paths: Path) -> str:
    """``<repository>: <names>`` — the repository the tracking files are committed in (the project, or the store),
    each path named from its top, as a sentence of the stage names them."""
    return f"{world.store}: {', '.join(path.relative_to(world.store).as_posix() for path in paths)}"


# ---- the vocabulary: the states a draft is refused in (one builder each) ----------------------------------------------

def a_world_with_a_staged_run(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO)
    path = a_draft(world)
    its_minimum_filled(world, path)
    staged = when_staged(world, path)
    assert staged["status"] == "stage_ok", staged
    return world


def a_world_with_an_edited_draft(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO)
    edited(a_draft(world), "second line\n", "second line, edited\n")
    return world


def a_world_with_a_draft_whose_checkoffs_alone_were_edited(tmp_path: Path, engine: Path) -> World:
    """The frontmatter alone edited — a tick-only amend — counts as an edit too."""
    world = given_a_world(tmp_path, engine, IN_REPO)
    with_a_checkoff(a_draft(world), "T-1")
    return world


def a_world_whose_register_names_one_block_twice(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO)
    register = world.root / "handoff" / "registry.yaml"
    _write(register, _text(register) + ("\n  status-again:\n    scope: shared\n    file: context.md\n"
                                        "    locator: {type: ref_block, key: current-status}\n"
                                        "    write_mode: replace\n"))
    world.commit_in_store("a second role on one block", register)
    return world


def a_world_whose_status_holds_a_role_line(tmp_path: Path, engine: Path) -> World:
    return given_a_world(tmp_path, engine, IN_REPO, status="a\n## role: tasks-append\n- [ ] T-9 not a task\n")


def a_world_beside_a_conflicted_copy(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO)
    _write(world.root / "context-LAPTOP.md", _text(world.context()))
    return world


def a_world_with_a_file_with_no_stamp_at_the_drafts_path(tmp_path: Path, engine: Path) -> World:
    """A payload written by hand where the draft goes: no stamp tells whether it holds edits, so it is not overwritten."""
    world = given_a_world(tmp_path, engine, IN_REPO)
    _write(world.root / "local" / "handoff-draft.md", "---\nsession_title: by hand\n---\n")
    return world


def a_world_with_nothing_to_amend(tmp_path: Path, engine: Path) -> World:
    """An amend's draft where no handoff has written an entry yet — the stage's own check refuses it."""
    world = given_a_world(tmp_path, engine, IN_REPO)
    world.draft_flags = ("--amend",)
    return world


def a_world_off_its_arcs_branch(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, ON_AN_ARC)
    world.git(world.project, "checkout", "-q", "-b", "elsewhere")
    return world


def a_world_with_a_note_among_the_head_lines(tmp_path: Path, engine: Path) -> World:
    """A line the author typed between the stamp's lines and the first role — an edit like any other (A2)."""
    world = given_a_world(tmp_path, engine, IN_REPO)
    edited(a_draft(world), "Staging consumes this file", "MY NOTE: ask about X first\nStaging consumes this file")
    return world


def _a_byte_that_is_not_utf8_in(world: World, path: Path) -> None:
    path.write_bytes(path.read_bytes() + b"caf\xe9 by another editor\n")
    world.commit_in_store("a byte that is not UTF-8", path)


def a_world_whose_context_is_not_utf8(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO)
    _a_byte_that_is_not_utf8_in(world, world.context())
    return world


def a_world_whose_task_file_is_not_utf8(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO)
    _a_byte_that_is_not_utf8_in(world, world.tasks())
    return world


def a_world_whose_arcs_context_is_not_utf8(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, ON_AN_ARC)
    _a_byte_that_is_not_utf8_in(world, world.context(arc=True))
    return world


def a_world_with_a_folder_at_the_drafts_path(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO)
    (world.root / "local" / "handoff-draft.md").mkdir(parents=True)
    return world


def a_world_with_a_file_that_is_not_utf8_at_the_drafts_path(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO)
    (world.root / "local").mkdir()
    (world.root / "local" / "handoff-draft.md").write_bytes(b"notes saved by another editor: caf\xe9\n")
    return world


def a_world_whose_local_is_a_file(tmp_path: Path, engine: Path) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO)
    _write(world.root / "local", "not a folder\n")
    return world


#: Each state a draft is refused in: (builder, status, exit code, the refusal's own words).
REFUSALS = [
    pytest.param(a_world_with_a_staged_run, "error", 1, PENDING_MAY, id="a-pending-run"),
    pytest.param(a_world_with_an_edited_draft, "error", 1, HOLDS_EDITS, id="an-edited-draft"),
    pytest.param(a_world_with_a_draft_whose_checkoffs_alone_were_edited, "error", 1, HOLDS_EDITS,
                 id="a-draft-whose-checkoffs-alone-were-edited"),
    pytest.param(a_world_with_a_note_among_the_head_lines, "error", 1, HOLDS_EDITS, id="a-note-among-the-head-lines"),
    pytest.param(a_world_with_a_file_with_no_stamp_at_the_drafts_path, "error", 1, NO_STAMP, id="a-file-with-no-stamp"),
    pytest.param(a_world_with_a_folder_at_the_drafts_path, "error", 1, NOT_A_DRAFT.format("it is a folder"),
                 id="a-folder-at-the-drafts-path"),
    pytest.param(a_world_with_a_file_that_is_not_utf8_at_the_drafts_path, "error", 1,
                 NOT_A_DRAFT.format("it is not UTF-8 text"), id="a-file-not-utf8-at-the-drafts-path"),
    pytest.param(a_world_whose_local_is_a_file, "error", 1, "local is a file, where the drafts and the run folders go",
                 id="local-a-file"),
    pytest.param(a_world_whose_context_is_not_utf8, "tracking_error", 1, "context.md is not UTF-8 text",
                 id="context-not-utf8"),
    pytest.param(a_world_whose_task_file_is_not_utf8, "tracking_error", 1, "tasks.md is not UTF-8 text",
                 id="tasks-not-utf8"),
    pytest.param(a_world_whose_arcs_context_is_not_utf8, "tracking_error", 1, "arcs/alpha/context.md is not UTF-8 text",
                 id="arc-context-not-utf8"),
    pytest.param(a_world_whose_status_holds_a_role_line, "tracking_error", 1, NOT_ROUND_TRIPPED,
                 id="a-role-line-in-a-region"),
    pytest.param(a_world_beside_a_conflicted_copy, "tracking_error", 1, COPY, id="a-conflicted-copy"),
    pytest.param(given_a_schema_1_project, "error", 2, NEEDS_SCHEMA_2, id="schema-1"),
    pytest.param(a_world_with_nothing_to_amend, "tracking_error", 1, "there is no session outside any arc yet",
                 id="an-amend-with-nothing-to-amend"),
    pytest.param(a_world_off_its_arcs_branch, "branch_error", 1, "is bound to branch", id="off-the-arcs-branch"),
]


def then_refused_and_the_world_as_it_was(world: World, answer: dict, before: dict, status: str, rc: int, words: str) -> None:
    """
    Asserts that the command was refused with the expected status and reason,
    and that the world's state remains unchanged.
    """
    assert (answer["rc"], answer["status"]) == (rc, status), answer
    assert words in answer.get("reason", ""), answer
    assert the_world_as_it_is(world) == before, answer


# ---- the stories -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_draft_staged_unedited_is_refused_and_filled_commits_leaving_every_region_file_as_it_was(tmp_path, st_engine,
                                                                                                   layout):
    """A draft staged as written is refused in the draft's own words and nothing moves; with the minimum typed it
    commits, and every region file keeps its bytes — the EMPTY blocks included, which today's engine rewrote."""
    world = given_a_world(tmp_path, st_engine, layout)
    regions = region_files(world)
    path = a_draft(world)
    assert path.exists(), path

    before = the_world_as_it_is(world)
    refused = when_staged(world, path)
    assert (refused["rc"], refused["status"]) == (2, "validation_failed") and AS_WRITTEN in refused["reason"], refused
    assert the_world_as_it_is(world) == before, refused

    its_minimum_filled(world, path)
    done = when_handed_off(world, path)
    assert (done["rc"], done["status"]) == (0, "committed"), done
    assert region_files(world) == regions, done
    assert not path.exists(), done


# ---- what refuses a draft ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("build, status, rc, words", REFUSALS)
def test_a_draft_is_refused_in_its_own_words_and_writes_nothing(tmp_path, st_engine, build, status, rc, words):
    """A draft is refused with the expected status and reason,
    and no file, git status or HEAD moves."""
    world = build(tmp_path, st_engine)
    before = the_world_as_it_is(world)
    answer = when_drafted(world)
    then_refused_and_the_world_as_it_was(world, answer, before, status, rc, words)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_one_region_edited_is_the_only_region_written(tmp_path, st_engine, layout):
    """A draft with one region edited commits that region alone: every other region of the draft is left out at the
    stage, and its file keeps its bytes."""
    world = given_a_world(tmp_path, st_engine, layout)
    before = region_files(world)
    path = a_draft(world)
    its_minimum_filled(world, path)

    edited(path, "second line\n", "second line, edited\n")
    done = when_handed_off(world, path)

    assert (done["rc"], done["status"]) == (0, "committed"), done
    assert [role for role in done["regions"] if role != "log-entry"] == ["current-status"], done
    after = region_files(world)
    assert [name for name in before if before[name] != after[name]] == [str(world.context())], done
    assert "second line, edited\n" in _text(world.context()), done


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_task_filed_with_the_next_id_and_a_checkoff_of_an_open_id_both_land(tmp_path, st_engine, layout):
    """The draft's JSON names the next free id and the open ids a checkoff can use — not an id two open lines name,
    not a done one; a task filed with the first and a checkoff of the second both land."""
    world = given_a_world(tmp_path, st_engine, layout)
    before = region_files(world)
    drafted = when_drafted(world)
    assert drafted["status"] == "draft_written", drafted
    path = Path(drafted["path"])
    next_id = list(drafted["next_task_ids"].values())[0]
    assert "T-1" in drafted["open_task_ids"], drafted
    assert "T-2" not in drafted["open_task_ids"] and "T-3" not in drafted["open_task_ids"], drafted

    its_minimum_filled(world, path)
    with_a_task(path, f"- [ ] {next_id} a new task")
    with_a_checkoff(path, "T-1")
    done = when_handed_off(world, path)

    assert (done["rc"], done["status"]) == (0, "committed"), done
    new_task_line = f"- [ ] {next_id} a new task"
    assert len([name for name, data in region_files(world).items() if new_task_line.encode() in data]) == 1, done
    assert b"- [x] T-1 the first" in world.tasks().read_bytes(), done
    after = region_files(world)
    assert all(name.endswith("tasks.md") for name in before if before[name] != after[name]), done


@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_amend_draft_holds_the_task_block_alone_and_files_a_task(tmp_path, st_engine, layout):
    """An amend draft holds the task block alone and files a task.

    Given an initial commit with a draft, when drafting an amend, then the new draft
    contains only the task block. When a task is added to this draft and handed off,
    it commits successfully as an amend.
    """
    world = given_a_world(tmp_path, st_engine, layout)
    path = a_draft(world)
    its_minimum_filled(world, path)
    first = when_handed_off(world, path)
    assert first["status"] == "committed", first

    drafted = when_drafted(world, "--amend")
    assert drafted["status"] == "draft_written", drafted
    assert len(drafted["sections"]) == 1, drafted
    assert list(drafted["sections"])[0].endswith("tasks-append"), drafted
    draft_text = _text(Path(drafted["path"]))
    assert "## role: log-entry" not in draft_text, draft_text
    assert "session_title:" not in draft_text, draft_text

    next_id = list(drafted["next_task_ids"].values())[0]
    with_a_task(Path(drafted["path"]), f"- [ ] {next_id} forgotten")
    done = when_handed_off(world, Path(drafted["path"]), "--amend")
    assert (done["rc"], done["status"]) == (0, "committed"), done
    assert done["amend"] is True, done


@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_uncommitted_tracking_file_warns_the_draft_and_refuses_the_stage_by_name(tmp_path, st_engine, layout):
    """An uncommitted tracking file warns during draft and refuses stage by name.

    Given an uncommitted hand edit in the context file,
    when drafted, it warns about uncommitted changes.
    When staged, it refuses with a precondition error.
    After committing the change, staging succeeds.
    """
    world = given_a_world(tmp_path, st_engine, layout)
    _write(world.context(), _text(world.context()) + "a hand edit\n")

    drafted = when_drafted(world)
    assert drafted["status"] == "draft_written", drafted
    named = in_its_repository(world, world.context())
    assert any(UNCOMMITTED.format(named) in warning for warning in drafted["warnings"]), drafted

    path = Path(drafted["path"])
    its_minimum_filled(world, path)
    edited(path, "second line\n", "second line, edited\n")
    refused = when_staged(world, path)
    assert (refused["rc"], refused["status"]) == (1, "failed"), refused
    assert PRECONDITION.format(named) in refused["reason"], refused
    assert path.exists(), path

    world.commit_in_store("the hand edit", world.context())
    staged = when_staged(world, path)
    assert (staged["rc"], staged["status"]) == (0, "stage_ok"), staged


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_second_draft_over_an_untouched_one_replaces_it_and_says_so(tmp_path, st_engine, layout):
    """A second draft over an untouched one replaces it and says so.

    Given a world with a draft, when drafting again,
    then the new draft is written, warns that it replaced the old one,
    and holds the same text as the original.
    """
    world = given_a_world(tmp_path, st_engine, layout)
    path = a_draft(world)
    first = _text(path)

    again = when_drafted(world)
    assert (again["rc"], again["status"]) == (0, "draft_written"), again
    assert any(REPLACED in warning for warning in again["warnings"]), again
    assert again["path"] == str(path), again
    assert _text(path) == first, again


# ---- what the stamp tells the stage -----------------------------------------------------------------------------------

def test_a_draft_staged_after_a_commit_warns_of_the_commits_its_seed_lacks(tmp_path, st_engine):
    """
    A draft staged after a commit warns of the commits its seed lacks.

    Given a world with a draft and an additional commit in the project,
    when the draft is staged,
    then it stages successfully but warns about commits since the draft was seeded.
    """
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = a_draft(world)
    its_minimum_filled(world, path)

    a_commit_in_the_project(world)
    staged = when_staged(world, path)

    assert (staged["rc"], staged["status"]) == (0, "stage_ok"), staged
    assert any(COMMITS_SINCE in warning for warning in staged["warnings"]), staged


USER_PREFS_ROLE = ("  user-prefs:\n    scope: shared\n    file: context.md\n    locator: {type: ref_block, key: user-prefs}\n"
                   "    write_mode: replace\n")
STATUS_ROLE_MODE = "key: current-status}}\n    write_mode: {}\n"
#: The register changed between the draft and the stage: (old text, new text, the stage's own words, status, whether
#: the refusal says the register changed — only a ROLE refusal does, 4.2-5 mend 7 — and whether the title is typed).
REGISTER_CHANGES = [
    pytest.param(USER_PREFS_ROLE, "", "unknown role: user-prefs", "validation_failed", True, True, id="a-role-removed"),
    pytest.param(STATUS_ROLE_MODE.format("replace"), STATUS_ROLE_MODE.format("nomodel"),
                 "role 'current-status' is nomodel", "validation_failed", True, True, id="a-role-made-nomodel"),
    pytest.param(STATUS_ROLE_MODE.format("replace"), STATUS_ROLE_MODE.format("append"),
                 "role 'current-status' (mode=append) carries a base", "validation_failed", True, True,
                 id="a-base-on-a-role-made-append"),
    pytest.param("version: 2", "version: 3", "register declares schema version 3", "error", False, True,
                 id="a-newer-schema"),
    pytest.param("task_key: T\n", "task_key: T\n# a comment\n", "session_title is required", "validation_failed", False,
                 False, id="a-comment-and-no-title"),
]


def its_register_changed(world: World, old: str, new: str) -> None:
    register = world.root / "handoff" / "registry.yaml"
    text = _text(register)
    assert old in text, f"{old!r} is not in the register"
    _write(register, text.replace(old, new, 1))
    world.commit_in_store("the register changed", register)


@pytest.mark.parametrize("old, new, words, status, clause, titled", REGISTER_CHANGES)
def test_a_draft_refused_after_its_register_changed_says_to_draft_again(tmp_path, st_engine, old, new, words, status,
                                                                        clause, titled):
    """A filled draft staged after its register changed is refused in the stage's own words; a ROLE refusal (a role
    gone, made nomodel, a base on a role that no longer replaces) adds that the register changed, and its remedy —
    move the payload aside, then the printed `st-handoff --draft` — runs as printed. A refusal the register did not
    cause (the schema's version, an empty title beside a comment) adds nothing (C1, C2, K12, K13)."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = a_draft(world)
    its_minimum_filled(world, path)
    if not titled:
        edited(path, "session_title: A session\n", "session_title:\n")

    its_register_changed(world, old, new)
    refused = when_staged(world, path)

    assert (refused["rc"], refused["status"], words in refused["reason"]) == (2, status, True), refused
    assert ("changed since this payload was drafted" in refused["reason"]) == clause and path.exists(), refused
    if clause:
        assert REGISTER_CHANGED in refused["reason"], refused
        path.rename(path.with_name("aside.md"))
        again = world.answer(*the_command_it_prints(refused["reason"], "st-handoff --draft"))
        assert (again["rc"], again["status"]) == (0, "draft_written"), again


def test_the_head_lines_are_read_by_no_parser(tmp_path, st_engine):
    """A structural one-off with its control: a `phase:` line in the frontmatter is read (and refused off an arc);
    the same line, and a `---`, among the head lines are read by nothing, and the payload commits."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = a_draft(world)
    its_minimum_filled(world, path)

    edited(path, "checkoffs: []\n", "checkoffs: []\nphase: never read\n")
    refused = when_staged(world, path)
    assert (refused["status"], "phase: updates an arc's arc.yaml" in refused["reason"]) == ("validation_failed", True), refused

    edited(path, "checkoffs: []\nphase: never read\n", "checkoffs: []\n")
    edited(path, "Staging consumes this file", "phase: never read\n---\nStaging consumes this file")
    done = when_handed_off(world, path)
    assert (done["rc"], done["status"]) == (0, "committed"), done


# ---- "left as it was" (AB-D36 (1)): the pair of 4.2-1's Q5 (iii) --------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_region_left_as_it_was_is_not_refused_when_another_handoff_wrote_it_but_an_edited_one_is(tmp_path,
                                                                                                    st_engine, layout):
    """Another handoff writes a region two copies of one draft carry: the copy that edited it is refused as a stale
    base; the copy that left it as it was commits, and the other session's text stays."""
    world = given_a_world(tmp_path, st_engine, layout)
    path = a_draft(world)
    untouched = path.with_name("untouched.md")
    _write(untouched, filled(_text(path), world))
    mine = path.with_name("mine.md")
    _write(mine, filled(_text(path), world))
    edited(mine, "second line\n", "second line, mine\n")

    _write(path, filled(_text(path), world))
    edited(path, "second line\n", "second line, theirs\n")
    theirs = when_handed_off(world, path)
    assert theirs["status"] == "committed", theirs

    refused = when_staged(world, mine)
    assert (refused["rc"], refused["status"]) == (1, "payload_error"), refused
    assert STALE in refused["reason"], refused

    done = when_handed_off(world, untouched)
    assert (done["rc"], done["status"]) == (0, "committed"), done
    assert "second line, theirs\n" in _text(world.context()), done


# ---- T-227 (c): a block marker the author wrote ------------------------------------------------------------------------

NESTED = "first\n<!-- ref:inner -->\nx\n<!-- /ref:inner -->\n"


def a_marker_in_a_regions_new_text(tmp_path: Path, engine: Path) -> tuple:
    world = given_a_world(tmp_path, engine, IN_REPO)
    path = a_draft(world)
    edited(path, "second line\n", "second line, see <!-- ref:inner -->\n")
    return world, path


def a_marker_in_a_task_line(tmp_path: Path, engine: Path) -> tuple:
    world = given_a_world(tmp_path, engine, IN_REPO)
    path = a_draft(world)
    with_a_task(path, "- [ ] T-4 see <!-- ref:inner -->")
    return world, path


def a_nested_block_kept_while_its_region_is_edited(tmp_path: Path, engine: Path) -> tuple:
    """The control: a marker the region already holds is not new."""
    world = given_a_world(tmp_path, engine, IN_REPO, status=NESTED)
    path = a_draft(world)
    edited(path, "first\n", "first, edited\n")
    return world, path


#: Where the marker is: (builder, the stage's status, its exit code, its words).
MARKERS = [
    pytest.param(a_marker_in_a_regions_new_text, "payload_error", 1, MARKER, id="in-a-regions-new-text"),
    pytest.param(a_marker_in_a_task_line, "payload_error", 1, MARKER, id="in-a-task-line"),
    pytest.param(a_nested_block_kept_while_its_region_is_edited, "stage_ok", 0, "", id="a-nested-block-kept"),
]


@pytest.mark.parametrize("build, status, rc, words", MARKERS)
def test_a_block_marker_the_author_wrote_is_the_authors_error_and_one_the_region_held_is_not(tmp_path, st_engine,
                                                                                             build, status, rc, words):
    """A marker the author wrote into a region's new text or a task line is refused as the author's, naming the line;
    a marker the region already held — a nested block — stays, and the edit stages."""
    world, path = build(tmp_path, st_engine)
    its_minimum_filled(world, path)
    answer = when_staged(world, path)
    assert (answer["rc"], answer["status"]) == (rc, status), answer
    assert words in answer.get("reason", ""), answer


# ---- T-227 (d), (e), (b) and T-217: each sentence, and each remedy run as printed -----------------------------------------

def without_its_base(path: Path, role: str) -> None:
    """The role's header in the draft without its `base:` — as an author who copied the block by hand writes it."""
    text = _text(path)
    header = re.search(rf"^## role: {re.escape(role)} base: [0-9a-f]+$", text, re.MULTILINE)
    assert header, f"no header of {role} with a base in the draft"
    _write(path, text.replace(header.group(), f"## role: {role}", 1))


def the_command_it_prints(reason: str, starting: str) -> list:
    """The first command quoted in backticks in ``reason`` that starts with ``starting``, as an argument list."""
    quoted = [text for text in re.findall(r"`([^`]+)`", reason) if text.startswith(starting)]
    assert quoted, f"no `{starting} …` in {reason!r}"
    return shlex.split(quoted[0])


def a_guarded_file_left_dirty(world: World) -> None:
    _write(world.context(), _text(world.context()) + "a hand edit\n")


def test_an_arc_block_with_no_base_names_the_fetch_with_its_arc_and_it_runs_as_printed(tmp_path, st_engine):
    """T-227 (d): an arc role's block with no base is refused naming the fetch WITH `--arc <arc>` — and that command,
    run as printed, fetches the region."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    path = a_draft(world)
    its_minimum_filled(world, path)
    without_its_base(path, "arc-status")

    refused = when_staged(world, path)
    assert (refused["rc"], refused["status"]) == (2, "validation_failed"), refused
    assert "`st-resume --region arc-status --arc alpha`" in refused["reason"], refused

    fetched = world.run(*the_command_it_prints(refused["reason"], "st-resume"))
    assert fetched.returncode == 0 and fetched.stdout.startswith("base: "), fetched.stderr


def test_a_refused_stage_leaves_its_reason_in_its_run_folder(tmp_path, st_engine):
    """
    T-227 (e): a refused stage leaves its reason in its run folder.

    Given a world with a marker in a region's new text,
    when staged, it is refused and the run folder holds the reason.
    """
    world, path = a_marker_in_a_regions_new_text(tmp_path, st_engine)
    its_minimum_filled(world, path)
    refused = when_staged(world, path)
    assert refused["status"] == "payload_error", refused

    failed = sorted((world.root / "local" / "handoff-runs").glob("*-failed"))
    assert len(failed) == 1, f"Expected exactly one failed run folder, but found: {failed}"

    report_md = failed[0] / "report.md"
    input_md = failed[0] / "input.md"
    assert report_md.exists(), f"Report file does not exist: {report_md}"
    assert input_md.exists(), f"Input file does not exist: {input_md}"
    assert "**Reason**:" in _text(report_md) and MARKER in _text(report_md), _text(report_md)
    assert path.exists(), f"The payload file was removed: {path}"


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_failed_promote_says_where_the_text_is_and_its_remedy_stages_it_as_printed(tmp_path, st_engine, layout):
    """
    T-227 (b): a failed promote says where the text is and its remedy stages it as printed.

    Given a staged draft with an edited region,
    when the region's file is dirtied before promotion,
    then the promotion fails and mentions where the text is kept.
    When the cause is dealt with and the remedy runs as printed,
    then staging succeeds and promotion commits.
    """
    world = given_a_world(tmp_path, st_engine, layout)
    path = a_draft(world)
    its_minimum_filled(world, path)
    edited(path, "second line\n", "second line, edited\n")
    staged = when_staged(world, path)
    assert staged["status"] == "stage_ok", staged

    a_guarded_file_left_dirty(world)
    failed = when_promoted(world, staged["handle"])
    assert (failed["rc"], failed["status"]) == (1, "failed"), failed
    assert KEPT_IN in failed["reason"], failed

    world.commit_in_store("the hand edit", world.context())
    again = world.answer(*the_command_it_prints(failed["reason"], "st-handoff"))
    assert again["status"] == "stage_ok", again

    done = when_promoted(world, again["handle"])
    assert (done["rc"], done["status"]) == (0, "committed"), done


def test_a_payload_that_is_not_a_file_is_one_sentence_not_a_traceback(tmp_path, st_engine):
    """
    T-217: a payload that is not a file is refused with one sentence.

    Given a world with an in-repo layout,
    when staging a path that does not exist,
    then it refuses with the expected status and reason,
    and no traceback is printed.
    """
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    gone = world.root / "local" / "gone.md"
    before = the_world_as_it_is(world)
    answer = when_staged(world, gone)
    then_refused_and_the_world_as_it_was(world, answer, before, "error", 2, NOT_A_FILE)


def test_the_two_draft_names_are_never_taken_for_a_conflicted_copy_while_a_planted_one_is(tmp_path, st_engine):
    """An arc draft and a no-arc draft side by side in `<root>/local/` are no sync tool's conflicted copy; the
    control: a planted `context-LAPTOP.md` still refuses the draft."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    path = a_draft(world)
    _write(path.with_name("handoff-draft.md"), _text(path))

    again = when_drafted(world)
    assert again["status"] == "draft_written", again
    assert not any(COPY in warning for warning in again.get("warnings", [])), again

    _write(world.root / "context-LAPTOP.md", _text(world.context()))
    refused = when_drafted(world)
    assert (refused["rc"], refused["status"]) == (1, "tracking_error"), refused
    assert COPY in refused["reason"], refused


# ---- a region's own round trip: the 21 line shapes the oracle measured (4.2-1, Q3; probe_edges.py) ----------------------

OWN_OPEN = "<!-- ref:current-status -->"
#: A shape of `current-status`'s interior → what the draft does with it.
SHAPES = {
    "plain": ("one line\nanother line\n", "left as it was"),
    "empty": ("", "left as it was"),
    "no final newline": ("text glued to the closing marker", "left as it was"),
    "ends in a blank line": ("a\nb\n\n", "left as it was"),
    "starts with a blank line": ("\na\n", "left as it was"),
    "a role line": ("a\n## role: user-prefs\nb\n", "refused at line 2"),
    "a line ---": ("a\n---\nb\n", "left as it was"),
    "a code fence": ("a\n```\ncode\n```\nb\n", "left as it was"),
    "a frontmatter-like line": ("session_title: x\nb\n", "left as it was"),
    "a ### summary line": ("a\n### summary\nb\n", "left as it was"),
    "trailing spaces and a tab": ("a  \nb\t\n", "left as it was"),
    "a form feed": ("a\x0cb\n", "refused at line 1"),
    "a vertical tab": ("a\x0bb\n", "refused at line 1"),
    "U+0085": ("a\x85b\n", "refused at line 1"),
    "U+2028": ("a\u2028b\n", "refused at line 1"),
    "a nested block": ("a\n<!-- ref:inner -->\nx\n<!-- /ref:inner -->\nb\n", "left as it was"),
    "an arc marker quoted": ("a `<!-- arc:status -->` b\n", "left as it was"),
    "its own marker quoted": (f"a `{OWN_OPEN}` b\n", "left out, and left as it was"),
    "CRLF line ends on disk": ("a\nb\n", "left as it was"),
    "a lone CR": ("a\nb\n", "left as it was"),
    "a field role": ("a\nb\n", "left as it was"),
}
FIELD_ROLE = ("  owner:\n    scope: shared\n    file: context.md\n    locator: {type: field, label: Owner}\n"
              "    write_mode: replace\n")


def _its_context_bytes_rewritten(world: World, case: str) -> None:
    """The file-level shapes: CRLF everywhere, a lone CR in the region, a field line and its role."""
    text = _text(world.context())
    if case == "CRLF line ends on disk":
        world.context().write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    elif case == "a lone CR":
        world.context().write_bytes(text.replace("a\nb\n", "a\rb\n", 1).encode("utf-8"))
    else:
        register = world.root / "handoff" / "registry.yaml"
        _write(register, _text(register).replace("roles:\n", "roles:\n" + FIELD_ROLE, 1))
        _write(world.context(), text.replace("<!-- ref:current-status -->", "**Owner:** the shared owner\n\n"
                                             "<!-- ref:current-status -->", 1))
        world.commit_in_store("a field role", register)
    world.commit_in_store(f"the shape: {case}", world.context())


def a_world_whose_status_holds(tmp_path: Path, engine: Path, case: str) -> World:
    world = given_a_world(tmp_path, engine, IN_REPO, status=SHAPES[case][0])
    if case in ("CRLF line ends on disk", "a lone CR", "a field role"):
        _its_context_bytes_rewritten(world, case)
    return world


def what_the_draft_does(world: World) -> str:
    """The family's one verdict: drafted, the minimum filled, handed off — "left as it was" when every region file
    kept its bytes, "written" otherwise, prefixed "left out, and " when the draft named the role as left out; or the
    refusal, "refused at line N" for a region that does not survive its round trip."""
    regions = region_files(world)
    drafted = when_drafted(world)
    if drafted["status"] != "draft_written":
        return _the_refusal(drafted, world)
    path = Path(drafted["path"])
    its_minimum_filled(world, path)
    done = when_handed_off(world, path)
    kept = done["status"] == "committed" and region_files(world) == regions
    return f"{_left_out(drafted)}{'left as it was' if kept else 'written'}"


def _the_refusal(drafted: dict, world: World) -> str:
    """"refused at line N" — N the region's own line: the refusal names context.md's line (C9), counted here from
    the region's first line."""
    match = re.search(r"line (\d+) of context\.md", drafted.get("reason", ""))
    if NOT_ROUND_TRIPPED in drafted.get("reason", "") and match:
        return f"refused at line {int(match.group(1)) - _first_line_of_the_status(world) + 1}"
    return f"refused: {drafted['status']}"


def _first_line_of_the_status(world: World) -> int:
    """The line of context.md the `current-status` region's interior starts on (the line after its open marker)."""
    text = _text(world.context())
    return text[:text.index(OWN_OPEN)].count("\n") + 2


def _left_out(drafted: dict) -> str:
    return "left out, and " if any("is left out of the draft" in warning for warning in drafted["warnings"]) else ""


@pytest.mark.parametrize("case", list(SHAPES))
def test_every_region_survives_its_own_round_trip_or_the_draft_names_the_line(tmp_path, st_engine, case):
    """
    Given a world with a region's status set to a specific shape,
    when drafted and processed through the handoff workflow,
    then the result matches the expected outcome for that shape.
    """
    world = a_world_whose_status_holds(tmp_path, st_engine, case)
    assert what_the_draft_does(world) == SHAPES[case][1], case


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_dirty_file_the_payload_does_not_write_does_not_stop_its_handoff(tmp_path, st_engine, layout):
    """
    A dirty file that the payload does not write does not stop its handoff: left-out blocks are dropped before the
    stage and the promote compute the files they guard. The draft warns of the uncommitted file all the same.
    """
    world = given_a_world(tmp_path, st_engine, layout)
    _write(world.tasks(), _text(world.tasks()) + "a note by hand\n")

    drafted = when_drafted(world)
    path = Path(drafted["path"])
    its_minimum_filled(world, path)
    edited(path, "second line\n", "second line, edited\n")
    done = when_handed_off(world, path)

    assert drafted.get("warnings"), f"Expected warnings but got: {drafted}"
    assert (done["rc"], done["status"]) == (0, "committed"), f"Unexpected status or rc: {done}"
    assert "a note by hand\n" in _text(world.tasks()), done


def a_commit_whose_subject_quotes_a_marker(world: World) -> None:
    world.git(world.project, "commit", "-q", "--allow-empty", "-m", "mend the <!-- ref:current-status --> block")


def its_task_file_left_dirty(world: World) -> None:
    _write(world.tasks(), _text(world.tasks()) + "a hand note\n")


@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_amends_draft_and_its_failed_promote_say_what_an_amend_needs_and_stage_it_as_one(tmp_path, st_engine,
                                                                                            layout):
    """An amend's draft staged as written is told what an amend needs (a task or a checkoff), not the entry's slots;
    its failed promote's remedy carries `--amend`, and run as printed it stages and commits an amend."""
    world = given_a_world(tmp_path, st_engine, layout)
    path = a_draft(world)
    its_minimum_filled(world, path)
    first = when_handed_off(world, path)
    assert first["status"] == "committed", first

    drafted = when_drafted(world, "--amend")
    amend = Path(drafted["path"])
    refused = when_staged(world, amend, "--amend")
    assert (refused["rc"], refused["status"]) == (2, "validation_failed"), refused
    assert AS_WRITTEN_AMEND in refused["reason"], refused

    with_a_task(amend, f"- [ ] {list(drafted['next_task_ids'].values())[0]} forgotten")
    staged = when_staged(world, amend, "--amend")
    assert staged["status"] == "stage_ok", staged
    its_task_file_left_dirty(world)
    failed = when_promoted(world, staged["handle"])
    assert (failed["rc"], failed["status"]) == (1, "failed"), failed
    assert KEPT_IN in failed["reason"], failed
    assert "--amend" in the_command_it_prints(failed["reason"], "st-handoff"), failed

    world.commit_in_store("the hand note", world.tasks())
    again = world.answer(*the_command_it_prints(failed["reason"], "st-handoff"))
    assert again["status"] == "stage_ok" and again["amend"] is True, again
    done = when_promoted(world, again["handle"])
    assert (done["rc"], done["status"]) == (0, "committed"), done


def test_a_seeded_subject_that_quotes_a_marker_is_left_out_with_a_warning(tmp_path, st_engine):
    """
    Given a world with a commit whose subject quotes a marker,
    when drafted, it should leave out the quoted subject and warn.
    When handed off, it should be committed without errors.
    """
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    a_commit_whose_subject_quotes_a_marker(world)

    drafted = when_drafted(world)
    assert (drafted["rc"], drafted["status"]) == (0, "draft_written"), drafted
    assert any(SUBJECT_LEFT_OUT in warning for warning in drafted["warnings"]), drafted["warnings"]
    assert "<!--" not in _text(Path(drafted["path"])), _text(Path(drafted["path"]))

    path = Path(drafted["path"])
    its_minimum_filled(world, path)
    done = when_handed_off(world, path)
    assert (done["rc"], done["status"]) == (0, "committed"), done


# ---- the review's mends (4.2-5): each a story or a family of its own -------------------------------------------------------

@pytest.mark.parametrize("layout", [IN_REPO, ON_AN_ARC])
def test_open_task_ids_lists_each_open_lines_own_id_never_one_it_only_mentions(tmp_path, st_engine, layout):
    """A1: an open line's own id is listed; a done task's id that an open line only mentions is not — its checkoff
    would tick the line that mentions it — nor an id two open lines name."""
    world = given_a_world(tmp_path, st_engine, layout)
    _write(world.tasks(), _with_interior(_text(world.tasks()), "backlog", OPEN_TASKS + "- [ ] T-4 waits for T-3\n"))
    world.commit_in_store("a task that mentions a done one", world.tasks())

    drafted = when_drafted(world)
    assert drafted["status"] == "draft_written", drafted
    assert "T-1" in drafted["open_task_ids"] and "T-4" in drafted["open_task_ids"], drafted
    assert "T-2" not in drafted["open_task_ids"] and "T-3" not in drafted["open_task_ids"], drafted


#: A draft staged as the other kind: (an amend's draft?, the flags of the stage, the sentence's words after the path).
KINDS = [
    pytest.param(False, ("--amend",), "is a handoff's draft (`st-handoff --draft` wrote it), staged with --amend — "
                 "stage it as a handoff: `st-handoff --payload \"{}\"`", id="a-handoffs-draft-staged-with-amend"),
    pytest.param(True, (), "is an amend's draft (`st-handoff --draft --amend` wrote it), staged without --amend — "
                 "stage it as an amend: `st-handoff --payload \"{}\" --amend`", id="an-amends-draft-staged-without"),
]


@pytest.mark.parametrize("amend, flags, words", KINDS)
def test_a_draft_staged_as_the_other_kind_is_refused_in_one_sentence_whose_stage_runs_as_printed(tmp_path, st_engine,
                                                                                                  amend, flags, words):
    """A2, A5, K14: the stamp records the draft's kind; staged as the other kind it is refused in ONE sentence — not
    one per region the author left as it was — and the stage it names, run as printed, stages it."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = a_draft(world)
    its_minimum_filled(world, path)
    if amend:
        assert when_handed_off(world, path)["status"] == "committed"
        drafted = when_drafted(world, "--amend")
        path = Path(drafted["path"])
        with_a_task(path, f"- [ ] {drafted['next_task_ids']['T']} a task")

    refused = when_staged(world, path, *flags)
    assert (refused["rc"], refused["status"], refused["reason"]) == (
        2, "validation_failed", f"{path} {words.format(path)}"), refused
    again = world.answer(*the_command_it_prints(refused["reason"], "st-handoff --payload"))
    assert (again["status"], again["amend"]) == ("stage_ok", amend), again


#: Where the draft's task block is: (layout, whether its file holds the block, that file below the root).
TASK_BLOCKS = [
    pytest.param(ON_AN_ARC, True, "arcs/alpha/tasks.md", id="an-arcs-block-there"),
    pytest.param(ON_AN_ARC, False, "arcs/alpha/tasks.md", id="an-arcs-block-missing"),
    pytest.param(IN_REPO, False, "tasks.md", id="the-shared-block-missing"),
]


@pytest.mark.parametrize("layout, there, file", TASK_BLOCKS)
def test_the_drafts_task_block_is_its_own_files_or_left_out_never_another(tmp_path, st_engine, layout, there, file):
    """A3, K15, VD1: on an arc the draft ends with the ARC's task block, and a task filed there lands in the arc's
    file, never the shared one; a block its file does not hold is left out with a warning naming it and its file —
    no task id offered for it, no other block taken — and the draft still commits."""
    world = given_a_world(tmp_path, st_engine, layout)
    tasks = world.root / file
    if not there:
        _write(tasks, "# no task block here\n")
        world.commit_in_store("the task block gone", tasks)
    drafted = when_drafted(world)
    path, last = Path(drafted["path"]), list(drafted["sections"])[-1]
    its_minimum_filled(world, path)
    if there:
        assert (last, drafted["next_task_ids"]) == ("arc-tasks-append", {ZA: "ZA-1"}), drafted
        with_a_task(path, "- [ ] ZA-1 a task of the arc")
    else:
        assert (last, drafted["next_task_ids"]) == ("log-entry", {}), drafted
        assert any("task block of role" in warning and file in warning for warning in drafted["warnings"]), drafted
    assert when_handed_off(world, path)["status"] == "committed"
    assert ("- [ ] ZA-1 a task of the arc" in _text(tasks), "ZA-1" in _text(world.tasks())) == (there, False)


def test_a_handoff_committed_since_the_draft_is_no_commit_its_seed_lacks(tmp_path, st_engine):
    """A4: another handoff commits between a draft and its stage — no commit a seed credits came since, and the
    stage says none did (a project commit does: `test_a_draft_staged_after_a_commit_warns_…`)."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = a_draft(world)
    aside = path.with_name("aside.md")
    _write(aside, filled(_text(path), world))
    its_minimum_filled(world, path)
    assert when_handed_off(world, path)["status"] == "committed"

    staged = when_staged(world, aside)
    assert staged["status"] == "stage_ok", staged
    assert not any("came since" in warning for warning in staged["warnings"]), staged


#: Two roles whose regions overlap: (status, the second role's key, what follows the status block, a line both hold).
OVERLAPS = {
    "equal": (STATUS, "current-status", "", "second line"),
    "nested": (NESTED, "inner", "", "x"),
    "partial": ("a\n<!-- ref:half -->\nb\n", "half", "c\n<!-- /ref:half -->\n", "b"),
}


def a_world_whose_register_has_two_roles_on(tmp_path: Path, engine: Path, case: str) -> World:
    status, key, after, _ = OVERLAPS[case]
    world = given_a_world(tmp_path, engine, IN_REPO, status=status)
    register, close = world.root / "handoff" / "registry.yaml", "<!-- /ref:current-status -->\n"
    _write(register, _text(register) + ("\n  second-role:\n    scope: shared\n    file: context.md\n"
                                        f"    locator: {{type: ref_block, key: {key}}}\n    write_mode: replace\n"))
    _write(world.context(), _text(world.context()).replace(close, close + after, 1))
    world.commit_in_store("a second role over the status", register, world.context())
    return world


@pytest.mark.parametrize("case", list(OVERLAPS))
def test_two_roles_on_overlapping_spans_warn_and_a_handoff_editing_one_of_them_commits(tmp_path, st_engine, case):
    """A6, C6, M15: two roles whose regions overlap — the same span, one inside the other, or partly — are a
    WARNING of the register's: a handoff that edits one of them commits; one that edits both is refused."""
    world = a_world_whose_register_has_two_roles_on(tmp_path, st_engine, case)
    drafted = when_drafted(world)
    assert drafted["status"] == "draft_written", drafted
    assert any(OVERLAP in warning and "second-role" in warning for warning in drafted["warnings"]), drafted
    path, line = Path(drafted["path"]), OVERLAPS[case][3]
    both = path.with_name("both.md")
    its_minimum_filled(world, path)
    _write(both, _text(path).replace(f"\n{line}\n", f"\n{line}, edited\n"))
    edited(path, f"\n{line}\n", f"\n{line}, edited\n")

    assert when_staged(world, both)["status"] != "stage_ok"
    assert when_handed_off(world, path)["status"] == "committed"


#: A stamp of either shape (REVIEW's, and this engine's) — in a schema-1 payload no draft wrote.
OLD_STAMP = "st-handoff --draft: engine 0.0.0, project HEAD none, register 0000000000000000, body 0000000000000000"
NEW_STAMP = ("st-handoff --draft: engine 0.0.0, full draft, project HEAD none, register 0000000000000000, "
             "body 0000000000000000")
ARC_NEEDS_SCHEMA_2 = "--arc needs register schema 2; this repository's register is schema 1, which has no tracking arcs"


def test_a_schema_1_refusal_of_a_stamped_payload_says_nothing_of_a_draft(tmp_path, st_engine):
    """B4, K13: a register refusal before the register's schema is known to be 2 adds no "register changed" clause —
    schema 1 answers as it always did, whatever the payload's head lines hold."""
    world = given_a_schema_1_project(tmp_path, st_engine)
    payload = world.base / "stamped.md"
    _write(payload, f"---\nsession_title: s\ncurrent_layer: l\n---\n{OLD_STAMP}\n{NEW_STAMP}\n\n## role: log-entry\n")
    refused = world.answer("st-handoff", "--payload", str(payload), "--arc", ALPHA)
    assert (refused["rc"], refused["status"], refused["reason"]) == (2, "error", ARC_NEEDS_SCHEMA_2), refused


def test_a_payload_that_is_not_a_file_names_the_waiting_run_and_its_commands_run_as_printed(tmp_path, st_engine):
    """C3: a payload staged twice on an arc — the second time it is gone: the sentence names the run waiting, and its
    `--id` promotes it as printed; with none waiting, the `--draft` it prints (with the arc) drafts as printed."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    path = a_draft(world)
    its_minimum_filled(world, path)
    staged = when_staged(world, path)
    assert staged["status"] == "stage_ok", staged

    waiting = when_staged(world, path)
    assert (waiting["rc"], waiting["status"], staged["handle"] in waiting["reason"]) == (2, "error", True), waiting
    assert world.answer(*the_command_it_prints(waiting["reason"], "st-handoff --id"))["status"] == "committed"
    none = when_staged(world, path)
    assert "no staged run is waiting" in none["reason"], none
    assert world.answer(*the_command_it_prints(none["reason"], "st-handoff --draft"))["status"] == "draft_written"


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_uncommitted_paths_are_named_as_git_add_takes_them_in_the_repository_named(tmp_path, st_engine, layout):
    """C4: the stage names the repository the uncommitted files are in (the project, or the store) and each file as
    git names it there — `git -C <repository> add <names>` takes them as printed, and the stage then goes through."""
    world = given_a_world(tmp_path, st_engine, layout)
    path = a_draft(world)
    its_minimum_filled(world, path)
    edited(path, "second line\n", "second line, edited\n")
    a_guarded_file_left_dirty(world)
    _write((world.root / "arcs" / ALPHA if world.arc else world.root) / "sessions" / "stray.md", "stray\n")

    refused = when_staged(world, path)
    named = re.search(r"uncommitted changes in (.+?): (.+?) — commit them there", refused["reason"])
    assert named and named.group(1) == str(world.store), refused
    world.git(Path(named.group(1)), "add", "--", *named.group(2).split(", "))
    world.git(world.store, "commit", "-q", "-m", "what the stage named")
    assert when_staged(world, path)["status"] == "stage_ok"


#: The seed's head line: (layout, its sentence — ``{}`` the boundary's 12 hex digits).
SEED_LINES = [
    pytest.param(IN_REPO, "what_was_done is seeded with the subjects of 3 commit(s) of the last 20, which `st-harvest` "
                 "lists when it finds no handoff commit to start after.", id="harvests-fallback"),
    pytest.param(ON_AN_ARC, "what_was_done is seeded with the subjects of 1 commit(s) after {}, the boundary "
                 "`st-harvest --arc alpha` takes.", id="an-arcs-boundary"),
]


@pytest.mark.parametrize("layout, sentence", SEED_LINES)
def test_the_seeds_head_line_is_one_sentence_naming_harvests_choice_and_the_bullets_written(tmp_path, st_engine, layout,
                                                                                            sentence):
    """C7: the head line counts the bullets written (a subject quoting a marker is none), names `st-harvest`'s
    fallback in one sentence, and on an arc the boundary `st-harvest --arc` takes."""
    world = given_a_world(tmp_path, st_engine, layout)
    a_commit_whose_subject_quotes_a_marker(world)
    if world.arc:
        a_commit_in_the_project(world)
    drafted = when_drafted(world)
    boundary = (drafted["seed"]["boundary"] or "")[:12]
    text = _text(Path(drafted["path"]))
    assert sentence.format(boundary) in text.split("\n"), text


def test_a_failed_runs_input_restaged_as_printed_stays_in_its_folder(tmp_path, st_engine):
    """C8: the restage a failed promote prints takes the failed run's own input.md — which the stage then leaves where
    it is, the failed run's record."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = a_draft(world)
    its_minimum_filled(world, path)
    edited(path, "second line\n", "second line, edited\n")
    staged = when_staged(world, path)
    a_guarded_file_left_dirty(world)
    failed = when_promoted(world, staged["handle"])
    world.commit_in_store("the hand edit", world.context())

    command = the_command_it_prints(failed["reason"], "st-handoff")
    before = Path(command[2]).read_bytes()
    assert world.answer(*command)["status"] == "stage_ok"
    assert Path(command[2]).read_bytes() == before


def test_a_marker_refusal_names_the_payload_files_own_line(tmp_path, st_engine):
    """C9: the line a marker refusal names is the payload file's line that holds the marker."""
    world, path = a_marker_in_a_regions_new_text(tmp_path, st_engine)
    its_minimum_filled(world, path)
    refused = when_staged(world, path)
    number = re.search(r"line (\d+) of the payload", refused["reason"])
    assert number and "<!-- ref:inner -->" in _text(path).split("\n")[int(number.group(1)) - 1], refused


def test_a_round_trip_refusal_names_the_tracking_files_own_line(tmp_path, st_engine):
    """C9: the line a round-trip refusal names is context.md's line that would come back changed."""
    world = a_world_whose_status_holds_a_role_line(tmp_path, st_engine)
    refused = when_drafted(world)
    number = re.search(r"line (\d+) of context\.md", refused.get("reason", ""))
    assert number and _text(world.context()).split("\n")[int(number.group(1)) - 1] == "## role: tasks-append", refused


def test_an_arc_blocks_malformed_base_names_the_fetch_with_its_arc_and_it_runs_as_printed(tmp_path, st_engine):
    """V-C1: an arc role's base that is no hash is refused naming the fetch WITH `--arc <arc>`, which runs as
    printed."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    path = a_draft(world)
    its_minimum_filled(world, path)
    _write(path, re.sub(r"^## role: arc-status base: [0-9a-f]+$", "## role: arc-status base: XYZ", _text(path),
                        flags=re.MULTILINE))
    refused = when_staged(world, path)
    assert "`st-resume --region arc-status --arc alpha`" in refused["reason"], refused
    fetched = world.run(*the_command_it_prints(refused["reason"], "st-resume"))
    assert fetched.returncode == 0 and fetched.stdout.startswith("base: "), fetched.stderr


def test_the_commands_a_draft_prints_carry_the_repo_root_and_the_registry_it_was_given(tmp_path, st_engine):
    """K2: run from outside the project with `--repo-root` and a `--registry` of its own, the stage an edited draft's
    refusal prints carries both, and runs as printed from there."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    registry = world.base / "elsewhere" / "registry.yaml"
    _write(registry, _text(world.root / "handoff" / "registry.yaml"))
    given = ["--repo-root", str(world.project), "--registry", str(registry)]
    drafted = json.loads(world.run("st-handoff", "--draft", *given, cwd=world.base).stdout)
    its_minimum_filled(world, Path(drafted["path"]))

    refused = json.loads(world.run("st-handoff", "--draft", *given, cwd=world.base).stdout)
    command = the_command_it_prints(refused["reason"], "st-handoff --payload")
    assert command[-4:] == given, refused
    staged = world.run(*command, cwd=world.base)
    assert json.loads(staged.stdout)["status"] == "stage_ok", staged
