"""`st-handoff --draft` and the stage of what it wrote: the last mends before the landing (session-arcs step 4.2, agent
4.2-10) — what the stage says of the commits since a draft, a payload that is not there, an amend with no task block, a
`git status` that gives no answer, and the sentences that were untrue.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- the project's history moved between the draft and its stage — a story that varies a SEQUENCE (`given_ / when_ /
  then_`): one move per row of `HISTORIES`, the same draft before it and ONE verdict after it, in the layouts where the
  move means something;
- a payload that is not there, an amend's draft without a task block, git that cannot answer — stories whose every
  printed remedy is run AS PRINTED in the world that prints it;
- a region the payload parser refuses, a marker's lines — state → verdict families, parametrized;
- the rest — structural one-offs, imperative on purpose.

Every command runs through the real launchers (`conftest.st_engine`) with HOME inside `tmp_path`; nothing imports the
draft's module. Every world is built in the test's body; a helper FAILS, it never ERRORS; the vocabulary lives here (the
mutation tool copies one test file plus conftest.py) — `tests/test_handoff_draft.py`'s, cut to what these stories say.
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

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

THE_STARTER = Path(sessiontracking.__file__).resolve().parent / "assets" / "starter"
STARTER = ["handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md"]
IGNORE = "!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
ALPHA, ZA = "alpha", "ZA"
IN_REPO, ON_AN_ARC, EXTERNAL = "in-repo", "arc", "external"
LAYOUTS = [IN_REPO, ON_AN_ARC, EXTERNAL]
STATUS = "the shared status\nsecond line\n"
OPEN_TASKS = "- [ ] T-1 the first\n- [x] T-3 done\n"

# The sentences, each by its own words.
SINCE = "{} commit(s) a handoff credits came since, which its what_was_done was seeded without: {}"
NOT_IN_THIS_HISTORY = "which this checkout's history no longer holds"
NOT_ASKED = "which commits a handoff credits since could not be asked: fatal: this history cannot be read"
WAITING, NONE_WAITS = "it is waiting as", "no staged run is waiting"
HOLDS_EDITS = "holds edits since `st-handoff --draft` wrote it"
AS_WRITTEN = "this is the draft as `st-handoff --draft"
REGISTER_CHANGED = "changed since this payload was drafted: move this payload aside, then draft again"
LEFT_OUT = "is left out of the draft"
NEITHER = "an amend files tasks or checks them off, and neither can be done here:"
NO_USABLE_ID = "no open task has an id a checkoff can use"
READ_AS_A_HEADER = "would be read as a role header by the payload parser, which refuses the payload"
COME_BACK_CHANGED = "would come back changed"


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

    def run(self, *argv: str, cwd: Path = None, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd or self.project, env={**self.env, **env}, capture_output=True,
                              encoding="utf-8")

    def git(self, folder: Path, *args: str, **env: str) -> str:
        done = self.run("git", *args, cwd=folder, **env)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def answer(self, *argv: str, **env: str) -> dict:
        """The JSON a command printed, with its exit code as ``rc``."""
        done = self.run(*argv, **env)
        assert done.stdout.startswith("{"), f"no JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
        return {**json.loads(done.stdout), "rc": done.returncode}

    def arc_args(self) -> list:
        return ["--arc", self.arc] if self.arc else []

    def context(self) -> Path:
        return self.root / "context.md"

    def tasks(self) -> Path:
        return self.root / "tasks.md"

    def task_file(self) -> Path:
        """The file the world's own task block is in: the arc's, or the shared one."""
        return self.root / "arcs" / ALPHA / "tasks.md" if self.arc else self.tasks()

    def commit_in_store(self, message: str, *paths: Path) -> None:
        self.git(self.store, "add", "--", *(str(path.relative_to(self.store)) for path in paths))
        self.git(self.store, "commit", "-q", "-m", message)

    def commit_code(self, subject: str, name: str = "code.txt", **env: str) -> None:
        """A commit of the PROJECT's code — nothing a handoff writes."""
        _write(self.project / name, f"{subject}\n")
        self.git(self.project, "add", name)
        self.git(self.project, "commit", "-q", "-m", subject, **env)


def _a_project(world: World) -> None:
    world.project.mkdir(parents=True)
    world.git(world.project, "init", "-q", "-b", "main")
    world.commit_code("init")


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


def _with_interior(text: str, key: str, new: str) -> str:
    opening, closing = f"<!-- ref:{key} -->", f"<!-- /ref:{key} -->"
    start = text.index("\n", text.index(opening)) + 1
    return text[:start] + new + text[text.index(closing):]


def given_a_world(tmp_path: Path, engine: Path, layout: str, status: str = STATUS) -> World:
    """The project on `main`, published; its tracking root made as the layout makes it — the starter's files — with
    ``status`` and the open tasks committed; on an arc, `st-arc start alpha --key ZA`."""
    world = World(tmp_path, engine, layout)
    _a_project(world)
    if layout == EXTERNAL:
        made = world.answer("st-tracking", "init", "--external", str(world.root))
        assert (made["rc"], made["status"]) == (0, "created"), made
    else:
        _the_starter_in_the_project(world)
    _write(world.context(), _with_interior(_text(world.context()), "current-status", status))
    _write(world.tasks(), _with_interior(_text(world.tasks()), "backlog", OPEN_TASKS))
    world.commit_in_store("status and tasks", world.context(), world.tasks())
    _published(world)
    if world.arc:
        started = world.answer("st-arc", "start", ALPHA, "--key", ZA)
        assert started["status"] == "committed", started
    return world


def when_drafted(world: World, *flags: str, **env: str) -> dict:
    return world.answer("st-handoff", "--draft", *world.arc_args(), *flags, **env)


def when_staged(world: World, path: Path, *flags: str, **env: str) -> dict:
    return world.answer("st-handoff", "--payload", str(path), *world.arc_args(), *flags, **env)


def when_handed_off(world: World, path: Path, *flags: str) -> dict:
    """Staged and promoted; the stage must answer `stage_ok`. The promote's answer."""
    staged = when_staged(world, path, *flags)
    assert (staged["rc"], staged["status"]) == (0, "stage_ok"), staged
    return world.answer("st-handoff", "--id", staged["handle"])


def a_draft(world: World, *flags: str) -> Path:
    """`st-handoff --draft`, which must write; the file it names."""
    drafted = when_drafted(world, *flags)
    assert (drafted["rc"], drafted["status"]) == (0, "draft_written"), drafted
    return Path(drafted["path"])


def its_minimum_filled(world: World, path: Path) -> Path:
    """The minimum an author types: a title, a summary, a Next off an arc, a what_was_done when none was seeded."""
    text = _text(path).replace("session_title:\n", "session_title: A session\n", 1)
    text = text.replace("### summary\n\n", "### summary\nOne paragraph.\n\n", 1)
    text = text.replace("### what_was_done\n\n", "### what_was_done\n- something\n\n", 1)
    _write(path, text if world.arc else text.replace("### next\n\n", "### next\n- go on\n\n", 1))
    return path


def a_draft_filled(world: World) -> Path:
    return its_minimum_filled(world, a_draft(world))


def a_handoff(world: World) -> None:
    """One handoff of the world's own, committed: drafted, filled, staged, promoted."""
    done = when_handed_off(world, a_draft_filled(world))
    assert (done["rc"], done["status"]) == (0, "committed"), done


def edited(path: Path, old: str, new: str) -> None:
    text = _text(path)
    assert old in text, f"{old!r} is not in {path}"
    _write(path, text.replace(old, new, 1))


def the_commands_it_prints(reason: str) -> list:
    """Every command quoted in backticks in ``reason`` that has an argument after it, each as an argument list."""
    return [shlex.split(text) for text in re.findall(r"`(st-[^`]+)`", reason) if text != "st-handoff --draft"]


# ---- the history moved between the draft and its stage: a story per move ---------------------------------------------

def _nothing(world: World) -> None:
    """The control: the draft is staged where it was made."""


def _one_code_commit(world: World) -> None:
    world.commit_code("more work")


def _the_last_commit_amended(world: World) -> None:
    world.git(world.project, "commit", "-q", "--amend", "-m", "code work, reworded")


def _rebased(world: World) -> None:
    """The branch's one commit of code, replayed on a side branch that holds another's work."""
    branch = world.git(world.project, "branch", "--show-current").strip()
    world.git(world.project, "switch", "-q", "-c", "side", "HEAD~1")
    world.commit_code("work of another branch", "other.txt")
    world.git(world.project, "switch", "-q", branch)
    world.git(world.project, "rebase", "-q", "side")


def _reset(world: World) -> None:
    world.git(world.project, "reset", "-q", "--hard", "HEAD~1")


def _another_branch_checked_out(world: World) -> None:
    world.git(world.project, "switch", "-q", "-c", "elsewhere", "HEAD~1")


def _a_commit_another_handoff_credits(world: World) -> None:
    """A code commit, then another session's handoff, which credits it."""
    world.commit_code("more work")
    a_handoff(world)


def _a_tracking_file_changed_by_hand(world: World) -> None:
    _write(world.tasks(), _text(world.tasks()) + "a note\n")
    world.commit_in_store("a note by hand", world.tasks())


def _another_handoff_then_a_newer_one_merged(world: World) -> None:
    """Outside an arc: a handoff here, then a merge that brings an arc's NEWER one — the boundary by subject is the
    merged one, and the commit of the handoff made here lies after it on this line."""
    a_handoff(world)
    world.git(world.project, "switch", "-q", ALPHA)
    drafted = world.answer("st-handoff", "--draft", "--arc", ALPHA)
    text = _text(Path(drafted["path"])).replace("session_title:\n", "session_title: The arc's\n", 1)
    text = text.replace("### summary\n\n", "### summary\nS.\n\n", 1)
    _write(Path(drafted["path"]), text.replace("### what_was_done\n\n", "### what_was_done\n- x\n\n", 1))
    staged = world.answer("st-handoff", "--payload", drafted["path"], "--arc", ALPHA)
    done = world.answer("st-handoff", "--id", staged.get("handle", str(staged)), GIT_COMMITTER_DATE="2099-01-01T00:00:00Z")
    assert done["status"] == "committed", done
    world.git(world.project, "switch", "-q", "main")
    world.git(world.project, "merge", "-q", "--no-ff", "-m", "the arc merged", ALPHA)


#: What happened after the draft → the layouts it is told in, and what the stage says: "" nothing, else its own words.
HISTORIES = {
    "nothing": (_nothing, LAYOUTS, ""),
    "a-code-commit": (_one_code_commit, LAYOUTS, SINCE.format(1, "'more work'")),
    "the-last-commit-amended": (_the_last_commit_amended, LAYOUTS, NOT_IN_THIS_HISTORY),
    "a-rebase": (_rebased, LAYOUTS, NOT_IN_THIS_HISTORY),
    "a-reset": (_reset, LAYOUTS, NOT_IN_THIS_HISTORY),
    "another-branch": (_another_branch_checked_out, [IN_REPO], NOT_IN_THIS_HISTORY),
    "another-handoff-credited-it": (_a_commit_another_handoff_credits, LAYOUTS, ""),
}
MOVES = [pytest.param(move, layout, id=f"{move}-{layout}") for move, (_, layouts, _) in HISTORIES.items()
         for layout in layouts]


def given_a_draft_that_credits(world: World, subject: str) -> Path:
    """The world's draft, filled, made right after the code commit ``subject``, which its what_was_done holds."""
    world.commit_code(subject)
    path = a_draft_filled(world)
    assert f"- {subject}\n" in _text(path), _text(path)
    return path


def then_the_stage_says_of_the_commits_since(staged: dict, words: str) -> None:
    """Staged — and its one warning about the draft's age holds ``words``; "" when it says nothing of it."""
    assert (staged["rc"], staged["status"]) == (0, "stage_ok"), staged
    said = [warning for warning in staged["warnings"] if warning.startswith("this payload was drafted at")]
    assert len(said) == bool(words) and all(words in warning for warning in said), staged


@pytest.mark.parametrize("move, layout", MOVES)
def test_the_stage_says_of_the_commits_since_a_draft_what_harvest_would_credit_now(tmp_path, st_engine, move, layout):
    """What another handoff credited, and what the draft holds, is never named as missing; what a rewrite left behind is
    said in one sentence with no count, whose `st-harvest` runs as printed (4.2-10, mend 1; a2, V1, vb1)."""
    make_the_move, _, words = HISTORIES[move]
    world = given_a_world(tmp_path, st_engine, layout)
    path = given_a_draft_that_credits(world, "code work")
    aside = path.with_name("aside.md")
    path.rename(aside)

    make_the_move(world)
    staged = when_staged(world, aside)

    then_the_stage_says_of_the_commits_since(staged, words)
    for command in the_commands_it_prints(" ".join(staged["warnings"])):
        assert (command, world.run(*command).returncode) == (["st-harvest", *world.arc_args()], 0), command


def test_the_harvest_the_stage_prints_runs_from_the_folder_the_stage_was_run_in(tmp_path, st_engine):
    """Staged from outside the project with `--repo-root` and `--registry`: the `st-harvest` it prints carries the first,
    not the second, which that command does not take — and runs as printed from there."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = given_a_draft_that_credits(world, "code work")
    _the_last_commit_amended(world)
    staged = world.run("st-handoff", "--payload", str(path), "--repo-root", str(world.project), "--registry",
                       str(world.root / "handoff" / "registry.yaml"), cwd=world.base)
    (command,) = the_commands_it_prints(" ".join(json.loads(staged.stdout)["warnings"]))
    done = world.run(*command, cwd=world.base)
    assert (done.returncode, "code work, reworded" in done.stdout) == (0, True), (command, done.stderr)


#: A tracking file changed by hand and committed after the draft: (layout, whether every commit was rewritten before the
#: draft, what the stage says). Outside an arc — and on an arc whose record that rewrite orphaned — harvest lists by
#: subject, and so does the stage; on an arc with a usable record it drops the commit by its files.
BY_HAND = [
    pytest.param(IN_REPO, False, SINCE.format(1, "'a note by hand'"), id="outside-an-arc"),
    pytest.param(ON_AN_ARC, False, "", id="on-an-arc"),
    pytest.param(ON_AN_ARC, True, SINCE.format(1, "'a note by hand'"), id="on-an-arc-whose-record-is-orphaned"),
]


@pytest.mark.parametrize("layout, rewritten, words", BY_HAND)
def test_a_tracking_file_changed_by_hand_is_named_by_the_rule_that_seeds(tmp_path, st_engine, layout, rewritten, words):
    """The commit is named exactly where `st-harvest` lists it: else it would be credited nowhere (c2, 8vc V1)."""
    world = given_a_world(tmp_path, st_engine, layout)
    a_handoff(world)
    if rewritten:
        world.git(world.project, "rebase", "-q", "--root", "--signoff")
    path = given_a_draft_that_credits(world, "code work")

    _a_tracking_file_changed_by_hand(world)
    listed = world.run("st-harvest", *world.arc_args()).stdout
    staged = when_staged(world, path)

    then_the_stage_says_of_the_commits_since(staged, words)
    assert ("a note by hand" in listed) == bool(words), listed


def test_a_handoffs_own_commit_is_never_named_even_beside_a_newer_one_merged(tmp_path, st_engine):
    """By subject the boundary is the NEWEST handoff, a merged arc's: the handoff committed here meanwhile lies after it,
    `st-harvest` lists it, and the stage does not call it work."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    started = world.answer("st-arc", "start", ALPHA, "--key", ZA)
    assert started["status"] == "committed", started
    world.git(world.project, "switch", "-q", "main")
    path = a_draft_filled(world)
    aside = path.with_name("aside.md")
    path.rename(aside)

    _another_handoff_then_a_newer_one_merged(world)

    assert "chore(session-handoff): session s1" in world.run("st-harvest").stdout
    then_the_stage_says_of_the_commits_since(when_staged(world, aside), "")


HANDOFF_LIKE = "chore(session-handoff): session 99 — typed by hand"
#: A commit of CODE made after the draft, its subject typed like a handoff's: (layout, whether every commit was rewritten
#: before the draft, what the stage says). On an arc with a usable record harvest lists by files, and code is work; by
#: subject — outside an arc, on an arc whose record that rewrite orphaned — the commit is the boundary itself.
LOOKS_LIKE_A_HANDOFF = [
    pytest.param(ON_AN_ARC, False, SINCE.format(1, repr(HANDOFF_LIKE)), id="on-an-arc"),
    pytest.param(EXTERNAL, False, SINCE.format(1, repr(HANDOFF_LIKE)), id="external"),
    pytest.param(IN_REPO, False, "", id="outside-an-arc"),
    pytest.param(ON_AN_ARC, True, "", id="on-an-arc-whose-record-is-orphaned"),
]


@pytest.mark.parametrize("layout, rewritten, words", LOOKS_LIKE_A_HANDOFF)
def test_a_code_commit_whose_subject_looks_like_a_handoffs_is_named_exactly_where_harvest_lists_it(
        tmp_path, st_engine, layout, rewritten, words):
    """The subject filter belongs to the listing by subject; by files the listing alone decides, as `st-harvest --arc`
    prints it (11a-1)."""
    world = given_a_world(tmp_path, st_engine, layout)
    a_handoff(world)
    if rewritten:
        world.git(world.project, "rebase", "-q", "--root", "--signoff")
    path = given_a_draft_that_credits(world, "code work")

    world.commit_code(HANDOFF_LIKE, "typed.txt")
    listed = world.run("st-harvest", *world.arc_args()).stdout
    staged = when_staged(world, path)

    then_the_stage_says_of_the_commits_since(staged, words)
    assert (HANDOFF_LIKE in listed) == bool(words), listed


def a_git_whose(world: World, subcommand: str) -> dict:
    """The environment of a run whose `git <subcommand>` fails — every other git command is the real one."""
    folder = world.base / f"no-{subcommand}"
    _write(folder / "git", f"#!/bin/sh\nfor word in \"$@\"; do\n  if [ \"$word\" = {subcommand} ]; then\n"
                           f"    echo 'fatal: this history cannot be read' >&2; exit 128\n  fi\ndone\n"
                           f"exec {shlex.quote(shutil.which('git'))} \"$@\"\n")
    (folder / "git").chmod(0o755)
    return {"PATH": f"{folder}{os.pathsep}{world.env['PATH']}"}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_history_git_cannot_list_is_a_warning_and_the_run_is_staged(tmp_path, st_engine, layout):
    """git failing when the stage asks what came since is a warning in git's own words — no traceback after the payload
    was consumed."""
    world = given_a_world(tmp_path, st_engine, layout)
    path = given_a_draft_that_credits(world, "code work")
    then_the_stage_says_of_the_commits_since(when_staged(world, path, **a_git_whose(world, "log")), NOT_ASKED)


def cut_down_to_its_task_block(path: Path, line: str) -> None:
    """A handoff's draft as an author makes an amend of it: the entry and the regions deleted, a task filed."""
    text = _text(path)
    front, rest = text[:text.index("## role: ")], text[text.rindex("## role: "):]
    _write(path, f"{front}{rest}{line}\n".replace("session_title:\n", "", 1))


def _a_task_filed(path: Path) -> None:
    _write(path, _text(path) + "- [ ] T-4 a task\n")


def _cut_down(path: Path) -> None:
    cut_down_to_its_task_block(path, "- [ ] T-4 a task")


def _an_entry_typed_in(path: Path) -> None:
    edited(path, "checkoffs: []\n", "checkoffs: []\nsession_title: A session\n")
    edited(path, "## role: tasks-append\n", "## role: log-entry\n### summary\nS.\n### what_was_done\n- x\n### next\n- y\n"
                                             "## role: tasks-append\n")


#: A payload whose what_was_done no `--draft` seeded: (the draft's flags, what the author makes of it, the stage's flags).
NOT_SEEDED = [
    pytest.param(("--amend",), _a_task_filed, ("--amend",), id="an-amends-draft"),
    pytest.param((), _cut_down, ("--amend",), id="a-handoffs-draft-cut-down"),
    pytest.param(("--amend",), _an_entry_typed_in, (), id="an-amends-draft-made-a-handoff"),
]


@pytest.mark.parametrize("drafted_with, author, staged_with", NOT_SEEDED)
def test_a_payload_with_no_seeded_what_was_done_is_told_nothing_of_the_commits_since(tmp_path, st_engine, drafted_with,
                                                                                     author, staged_with):
    """No commit is one its what_was_done "was seeded without" (a10)."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    a_handoff(world)
    path = a_draft(world, *drafted_with)
    author(path)
    world.commit_code("more work")
    then_the_stage_says_of_the_commits_since(when_staged(world, path, *staged_with), "")


# ---- a payload that is not there (T-217; mend 4): each remedy where it runs ----------------------------------------------

@pytest.mark.parametrize("remedy", ["--id", "--abort"])
@pytest.mark.parametrize("layout", LAYOUTS)
def test_with_a_run_waiting_a_missing_payload_names_its_promote_and_its_abort_and_no_draft(tmp_path, st_engine, layout,
                                                                                            remedy):
    """A waiting run refuses every `--draft`, so none is offered beside it; the two commands offered run as printed."""
    world = given_a_world(tmp_path, st_engine, layout)
    path = a_draft_filled(world)
    handle = when_staged(world, path)["handle"]

    refused = when_staged(world, path)

    assert (refused["rc"], refused["status"], WAITING in refused["reason"]) == (2, "error", True), refused
    assert "--draft" not in refused["reason"], refused
    commands = {command[1]: command for command in the_commands_it_prints(refused["reason"])}
    assert sorted(commands) == ["--abort", "--id"] and all(command[2] == handle for command in commands.values()), refused
    done = world.answer(*commands[remedy])
    assert done["status"] == {"--id": "committed", "--abort": "aborted"}[remedy], done


@pytest.mark.parametrize("layout", LAYOUTS)
def test_with_an_edited_draft_there_a_missing_payload_names_that_file_and_its_stage(tmp_path, st_engine, layout):
    """A path mistyped, the edited draft where `--draft` put it: no `--draft`, which would refuse over it — the file, and
    the command that stages it, which runs as printed (b3)."""
    world = given_a_world(tmp_path, st_engine, layout)
    path = a_draft_filled(world)

    refused = when_staged(world, path.with_name("handof-draft.md"))

    assert (refused["rc"], NONE_WAITS in refused["reason"], f"{path} {HOLDS_EDITS}" in refused["reason"]) == (
        2, True, True), refused
    (command,) = the_commands_it_prints(refused["reason"])
    assert world.answer(*command)["status"] == "stage_ok", command


def _an_untouched_draft(world: World) -> None:
    a_draft(world)


def _notes_at_the_drafts_path(world: World) -> None:
    _write(world.root / "local" / "handoff-draft.md", "notes by hand\n")


def _a_file_where_the_drafts_folder_goes(world: World) -> None:
    _write(world.root / "local", "no folder\n")


#: What lies at the draft's path when a payload is not there, and what must be moved away for the draft to run.
AT_THE_DRAFTS_PATH = [
    pytest.param(_nothing, None, id="nothing"),
    pytest.param(_an_untouched_draft, None, id="an-untouched-draft"),
    pytest.param(_notes_at_the_drafts_path, "local/handoff-draft.md", id="a-file-no-draft-wrote"),
    pytest.param(_a_file_where_the_drafts_folder_goes, "local", id="a-file-where-the-folder-goes"),
]


@pytest.mark.parametrize("lay, in_the_way", AT_THE_DRAFTS_PATH)
def test_with_no_run_and_no_edited_draft_a_missing_payload_leads_to_a_new_draft(tmp_path, st_engine, lay,
                                                                                 in_the_way):
    """`--draft` is offered where it writes; where a file that is no draft lies in its place, the sentence says to move
    that away first — and after that it writes."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    lay(world)

    refused = when_staged(world, world.root / "local" / "gone.md")

    assert ("ove it away; then draft again" in refused["reason"]) == bool(in_the_way), refused
    assert ("`st-handoff --draft` writes a new draft." in refused["reason"]) == (not in_the_way), refused
    if in_the_way:
        assert str(world.root / in_the_way) in refused["reason"], refused
        (world.root / in_the_way).rename(world.base / "moved away")
    assert when_drafted(world)["status"] == "draft_written"


# ---- an amend's draft with no task block to be had (mend 5) --------------------------------------------------------------

def _its_block_missing(world: World) -> None:
    _write(world.task_file(), "# Tasks\n\nno block here\n")


def _its_file_empty(world: World) -> None:
    _write(world.task_file(), "")


def _its_file_gone(world: World) -> None:
    world.git(world.store, "rm", "-q", str(world.task_file().relative_to(world.store)))


#: Where the block is not: on an arc its file may be missing whole; the shared file's open tasks can still be ticked.
NO_BLOCK = [pytest.param(layout, take, id=f"{name}-{layout}") for layout in (ON_AN_ARC, EXTERNAL)
            for name, take in (("the-block-missing", _its_block_missing), ("the-file-empty", _its_file_empty),
                               ("the-file-gone", _its_file_gone))]


def _without_its_block(world: World, take) -> None:
    a_handoff(world)
    take(world)
    world.git(world.store, "add", "--all", "--", str(world.task_file().parent.relative_to(world.store)))
    world.git(world.store, "commit", "-q", "-m", "the task block gone")


def then_an_amend_is_drafted_that_checks_off_alone(world: World, drafted: dict) -> None:
    """Written, the block and its file named in a warning, no task id offered; as written its stage asks for a checkoff
    and nothing else; with T-1 listed it commits, and T-1 is ticked."""
    assert (drafted["rc"], drafted["status"], drafted["next_task_ids"]) == (0, "draft_written", {}), drafted
    file = world.task_file().relative_to(world.root).as_posix()
    assert any("the task block of role" in said and LEFT_OUT in said and file in said
               for said in drafted["warnings"]), drafted
    path = Path(drafted["path"])
    refused = when_staged(world, path, "--amend")
    assert refused["reason"].endswith("wrote it: list ids in `checkoffs:`, then stage it"), refused
    edited(path, "checkoffs: []", "checkoffs: [T-1]")
    done = when_handed_off(world, path, "--amend")
    assert (done["status"], "- [x] T-1 the first" in _text(world.tasks())) == ("committed", True), done


@pytest.mark.parametrize("layout, take", NO_BLOCK)
def test_an_amend_with_no_task_block_is_drafted_while_a_task_can_be_checked_off(tmp_path, st_engine, layout, take):
    world = given_a_world(tmp_path, st_engine, layout)
    _without_its_block(world, take)
    then_an_amend_is_drafted_that_checks_off_alone(world, when_drafted(world, "--amend"))


def test_outside_an_arc_the_shared_files_open_tasks_are_enough_for_an_amend(tmp_path, st_engine):
    """The shared file without its block, its open lines still there."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    a_handoff(world)
    _write(world.tasks(), f"# Tasks\n\n{OPEN_TASKS}")
    world.commit_in_store("the task block gone", world.tasks())
    then_an_amend_is_drafted_that_checks_off_alone(world, when_drafted(world, "--amend"))


@pytest.mark.parametrize("layout", [IN_REPO, ON_AN_ARC])
def test_an_amend_with_no_task_block_and_no_task_to_check_off_is_refused_saying_both(tmp_path, st_engine, layout):
    """Neither to offer: refused, naming the block's file and that no open task has a usable id; nothing written — and
    with one of the two mended and committed, as it says, the draft is written."""
    world = given_a_world(tmp_path, st_engine, layout)
    a_handoff(world)
    _its_block_missing(world)
    _write(world.tasks(), "# Tasks\n\nno task here\n")
    world.commit_in_store("no block, no open task", *{world.task_file(), world.tasks()})

    refused = when_drafted(world, "--amend")

    assert (refused["rc"], refused["status"]) == (1, "tracking_error"), refused
    assert refused["reason"].startswith(NEITHER) and NO_USABLE_ID in refused["reason"], refused
    assert str(world.task_file()) in refused["reason"], refused
    assert not list((world.root / "local").glob("handoff-draft*")), refused
    _write(world.tasks(), "# Tasks\n\n- [ ] T-9 an open task\n")
    world.commit_in_store("an open task", world.tasks())
    assert when_drafted(world, "--amend")["status"] == "draft_written"


# ---- git cannot answer `status` (mend 6) ------------------------------------------------------------------------------------

def its_index_cut_short(world: World) -> tuple:
    """The index of the repository that holds the tracking files cut to 30 bytes: ``(its path, its bytes before,
    the last line git status then says)``."""
    index = Path(world.git(world.store, "rev-parse", "--path-format=absolute", "--git-path", "index").strip())
    whole = index.read_bytes()
    index.write_bytes(whole[:30])
    return index, whole, world.run("git", "status", cwd=world.store).stderr.strip().split("\n")[-1]


@pytest.mark.parametrize("layout", [IN_REPO, EXTERNAL])
def test_a_damaged_index_warns_the_draft_and_refuses_the_stage_in_gits_own_words(tmp_path, st_engine, layout):
    """The index of the repository that holds the tracking files cut short: the draft is written and says the question
    could not be asked; the stage refuses, with no bug report asked for, and goes through once the index is rebuilt.
    (In-repo ON AN ARC is not here: the other refs are read first — AB-D23 — and on a disk that ignores letter case
    that read asks the index, and ends in a traceback, the promote's too: found by 4.2-10, not mended.)"""
    world = given_a_world(tmp_path, st_engine, layout)
    index, whole, words = its_index_cut_short(world)
    no_answer = f"git status gives no answer in {world.store}: "

    drafted = when_drafted(world)
    path = its_minimum_filled(world, Path(drafted.get("path", "no draft")))
    refused = when_staged(world, path)

    asked = [said for said in drafted["warnings"] if "could not be asked: " + no_answer in said]
    assert drafted["status"] == "draft_written" and len(asked) == 1 and words in asked[0], drafted
    assert (refused["rc"], refused["status"]) == (1, "failed"), refused
    assert f"precondition: {no_answer}" in refused["reason"] and words in refused["reason"], refused
    assert "report this" not in refused["reason"] and path.is_file(), refused
    index.write_bytes(whole)
    assert when_staged(world, path)["status"] == "stage_ok"


# ---- the sentences that were untrue (mend 7) ----------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_handoffs_draft_cut_down_to_its_task_block_is_staged_as_the_amend_it_is(tmp_path, st_engine, layout):
    """Its stamp says a handoff's, its shape an amend's: `--amend` stages it, and so does the stage a second `--draft`
    prints for it, run as printed (a4)."""
    world = given_a_world(tmp_path, st_engine, layout)
    a_handoff(world)
    path = a_draft(world)
    cut_down_to_its_task_block(path, f"- [ ] {'ZA-1' if world.arc else 'T-4'} a task")

    refused = when_drafted(world)
    (command,) = the_commands_it_prints(refused["reason"])
    staged = world.answer(*command)

    assert HOLDS_EDITS in refused["reason"] and "--amend" in command, refused
    assert (staged["status"], staged.get("amend")) == ("stage_ok", True), staged
    done = world.answer("st-handoff", "--id", staged["handle"])
    assert (done["status"], "a task" in _text(world.task_file())) == ("committed", True), done


def test_a_draft_staged_unedited_after_its_register_changed_is_told_that_alone(tmp_path, st_engine):
    """A role gone from the register: filling the draft would not mend it, so the sentence does not say to (a6)."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = a_draft(world)
    register = world.root / "handoff" / "registry.yaml"
    edited(register, "  user-prefs:\n", "  user-likes:\n")
    world.commit_in_store("a role renamed", register)
    refused = when_staged(world, path)
    assert REGISTER_CHANGED in refused["reason"] and AS_WRITTEN not in refused["reason"], refused


#: A region that does not survive its round trip: (its interior, the line that is why, what the sentence says of it).
NOT_ROUND_TRIPPED = [
    pytest.param("a\n```\n## role: log-entry\n```\n", "## role: log-entry", READ_AS_A_HEADER, id="the-entrys-header"),
    pytest.param("a\nb\n## role: current-status\n", "## role: current-status", READ_AS_A_HEADER, id="its-own-header"),
    pytest.param("## role: two words\n", "## role: two words", READ_AS_A_HEADER, id="a-malformed-header"),
    pytest.param("a\n## role: user-prefs\n", "## role: user-prefs", COME_BACK_CHANGED, id="another-roles-header"),
]


@pytest.mark.parametrize("interior, line, words", NOT_ROUND_TRIPPED)
def test_a_region_no_draft_can_hold_is_refused_by_its_line_and_its_file_by_full_path(tmp_path, st_engine, interior, line,
                                                                                      words):
    """The line of context.md that stops it, as an editor counts, said as what it is; the file to mend by its full path;
    that line mended and the file committed, the draft is written (b4, b6, c1)."""
    world = given_a_world(tmp_path, st_engine, IN_REPO, status=interior)
    number = _text(world.context()).split("\n").index(line) + 1

    refused = when_drafted(world)

    assert (refused["rc"], refused["status"]) == (1, "tracking_error"), refused
    assert f"line {number} of context.md, {line!r}, {words}" in refused["reason"], refused
    assert ("the region would be written changed" in refused["reason"]) == (words == COME_BACK_CHANGED), refused
    assert f"in {world.context()} and commit it" in refused["reason"], refused
    edited(world.context(), f"{line}\n", "mended\n")
    world.commit_in_store("that line mended", world.context())
    assert when_drafted(world)["status"] == "draft_written"


def test_a_tracking_file_that_is_not_utf8_is_named_by_its_full_path(tmp_path, st_engine):
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    world.context().write_bytes(world.context().read_bytes() + b"caf\xe9\n")
    world.commit_in_store("a byte that is not UTF-8", world.context())
    refused = when_drafted(world)
    assert refused["reason"].startswith(f"{world.context()} is not UTF-8 text"), refused


NESTED = "first\n<!-- ref:inner -->\nx\n<!-- /ref:inner -->\nlast\n"
#: A marker typed into a region: (the region, the draft's old text, its new text, whether two lines then hold it).
MARKER_LINES = [
    pytest.param(NESTED, "last\n", "last, see <!-- ref:inner -->\n", True, id="beside-the-copy-a-nested-block-holds"),
    pytest.param(STATUS, "second line\n", "a\x0cb\nsee <!-- ref:inner -->\n", False, id="below-a-form-feed"),
    pytest.param(STATUS, "second line\n", "a\u2028b\nsee <!-- ref:inner -->\n", False, id="below-a-line-separator"),
    pytest.param(STATUS, "second line\n", "a\x85b\nsee <!-- ref:inner -->\n", False, id="below-a-next-line"),
]


@pytest.mark.parametrize("status, old, new, twice", MARKER_LINES)
def test_a_marker_is_refused_by_every_line_of_the_payload_that_holds_it(tmp_path, st_engine, status, old, new, twice):
    """Numbered as an editor counts, at LF alone; two copies, two numbers: nothing tells which one is new (b7)."""
    world = given_a_world(tmp_path, st_engine, IN_REPO, status=status)
    path = a_draft_filled(world)
    edited(path, old, new)
    refused = when_staged(world, path)
    lines = [at for at, text in enumerate(_text(path).split("\n"), start=1) if "<!-- ref:inner -->" in text]
    said = re.search(r"lines? ([\d, and]+) of the payload", refused["reason"])
    assert said and [int(number) for number in re.findall(r"\d+", said.group(1))] == lines, refused
    assert len(lines) == 1 + twice, lines


def test_the_drafts_json_counts_the_bullets_it_wrote(tmp_path, st_engine):
    """A subject left out for quoting a marker is no bullet, and is not counted as one (b8)."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    world.commit_code("code work")
    world.git(world.project, "commit", "-q", "--allow-empty", "-m", "mend the <!-- ref:current-status --> block")
    drafted = when_drafted(world)
    assert (drafted["seed"]["count"], _text(Path(drafted["path"])).count("\n- ")) == (1, 1), drafted


def test_an_uncommitted_name_with_a_space_is_printed_as_git_add_takes_it(tmp_path, st_engine):
    """In double quotes; a name with none stays bare; pasted after `git -C <repository> add`, all are taken (a8)."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    a_handoff(world)
    path = a_draft_filled(world)
    for name in ("stray note.md", "stray.md"):
        _write(world.root / "sessions" / name, "stray\n")

    refused = when_staged(world, path)

    named = re.search(r"uncommitted changes in (.+?): (.+?) — commit them there", refused["reason"])
    assert named and '".tracking/sessions/stray note.md"' in named.group(2), refused
    assert '"' not in named.group(2).replace('".tracking/sessions/stray note.md"', ""), refused
    world.git(Path(named.group(1)), "add", "--", *shlex.split(named.group(2).replace(", ", " ")))
    world.git(world.project, "commit", "-q", "-m", "what the stage named")
    assert when_staged(world, path)["status"] == "stage_ok"
