"""What the commands DO about a sync tool's conflicted copy, through their launchers (session-arcs step 3.3;
ARC-D10, AB-D28).

| the copy is of…            | handoff for alpha | handoff, no arc | `bind beta` | `close alpha` |
|----------------------------|-------------------|-----------------|-------------|---------------|
| a shared file              | refused           | refused         | warned      | warned (*)    |
| a file of arc alpha        | refused           | warned          | warned      | refused       |
| beta's `arc.yaml`          | warned            | warned          | refused     | warned        |
| another file of beta       | warned (**)       | warned (**)     | warned      | warned        |
| the no-arc `sessions/`     | warned            | refused         | warned      | warned        |

(*) the shared TASK file's copy refuses a close that moves tasks there. (**) beta's TASK file's copy refuses a
handoff that checks a task off in it. `start` and `adopt` are never refused, not even where git cannot say what it
tracks: they say that in a warning. `st-resume` says what a handoff from here would meet; `st-resume --region`
refuses the fetched file's own copy. A file git tracks, and an unrelated `notes.md`, are no copies: the controls of
every family. A warning names every copy it is of, so one world with a copy of each kind runs a column's warned cells.

**Executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:** most families
are state -> verdict — a world, the files planted in it, ONE verdict (`it_was_refused_for`, `it_warned_of`,
`it_said_nothing`); the promote that waits is a sequence and reads `given_ / when_ / then_`; the counts and the order
of git processes are structural one-offs and say so. Both layouts: a store outside the project, and the default root
inside it. The worlds' arcs are written with the package's own `dump_arc` and committed, not made by `st-arc`:
the smallest world a handoff accepts. Every planted file's bytes are compared after each command: no command
may touch a copy, or a file that is none. What a copy IS, name by name, is tests/test_conflicts.py. The
sentences are spelled here, never imported: they are what an agent reads.

**The engine runs from a copy of `src/` on the disk of pytest's temporary folder** (`engine`), made once: a command
spends its time importing the package, which a Windows folder under WSL serves eight times slower.

**One test needs a case-INSENSITIVE filesystem** and skips where there is none: the folders named by
`$ST_TEST_CASE_INSENSITIVE_DIRS`, else pytest's own temporary folder and `/mnt/i/workspaces/tmp`, as in
tests/test_project_identity.py. It removes the one folder it makes there.
"""

import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pytest

import sessiontracking
from sessiontracking.arc import ArcMeta, dump_arc
from sessiontracking.handoff import payload as payloads, schema2
from sessiontracking.handoff.gitio import SubprocessGit
from sessiontracking.register import load_register
from sessiontracking.roots import Roots

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTRY = """\
version: 2
roles:
  status: {scope: shared, file: context.md, locator: {type: ref_block, key: status}, write_mode: replace}
  backlog: {scope: shared, file: tasks.md, locator: {type: ref_block, key: backlog}, write_mode: append}
  done: {scope: shared, file: tasks.md, locator: {type: checklist, scope: file}, write_mode: checkoff}
  arc-status: {scope: arc, file: "arcs/{arc}/context.md", locator: {type: ref_block, key: status}, write_mode: replace}
  arc-backlog: {scope: arc, file: "arcs/{arc}/tasks.md", locator: {type: ref_block, key: backlog}, write_mode: append}
  arc-done: {scope: arc, file: "arcs/{arc}/tasks.md", locator: {type: checklist, scope: file}, write_mode: checkoff}
"""
RESUME = "version: 1\nsteps:\n  - {kind: text, lines: ['the first step']}\n"
FIRST_STEP = "the first step"
EXTERNAL, IN_REPO = "external", "in-repo"
LAYOUTS = [EXTERNAL, IN_REPO]
ALPHA, BETA, MAIN = "alpha", "beta", "main"
NO_ARC = None

# Where each copy is planted, below the tracking root, and the file it is a copy of — several tools' shapes.
SHARED_COPY, SHARED_FILE = "context-LAPTOP.md", "context.md"
SHARED_TASKS_COPY, SHARED_TASKS = "tasks (Ann's conflicted copy 2026-12-12).md", "tasks.md"
ALPHA_COPY, ALPHA_FILE = "arcs/alpha/context.sync-conflict-20261212-101010-ABCDEFG.md", "arcs/alpha/context.md"
ALPHA_RECORD_COPY, ALPHA_RECORD = "arcs/alpha/arc-LAPTOP.yaml", "arcs/alpha/arc.yaml"
#: An entry as the engine reads one: a file of an entry's name that is none would stop the next handoff (T-282).
AN_ENTRY = ("---\nhandle: {handle}\ntitle: First\nwritten: 2026-01-01T00:00:00+00:00\nsummary: |-\n  the first\n---\n")
ALPHA_ENTRY_COPY, ALPHA_ENTRY = "arcs/alpha/sessions/001-first (1).md", "arcs/alpha/sessions/001-first.md"
BETA_COPY, BETA_FILE = "arcs/beta/context-LAPTOP.md", "arcs/beta/context.md"
BETA_RECORD_COPY, BETA_RECORD = "arcs/beta/arc-LAPTOP.yaml", "arcs/beta/arc.yaml"
BETA_TASKS_COPY, BETA_TASKS = "arcs/beta/tasks-LAPTOP.md", "arcs/beta/tasks.md"
LATEST_COPY, LATEST = "sessions/LATEST-LAPTOP", "sessions/LATEST"
NO_ARC_ENTRY_COPY, NO_ARC_ENTRY = "sessions/001-first-LAPTOP.md", "sessions/001-first.md"
UNRELATED = "notes.md"
#: Whose files a warning says they are.
SHARED, OF_ALPHA, OF_BETA, OF_NO_ARC = "shared", "arc 'alpha'", "arc 'beta'", "the sessions outside any arc"
# What a warning says of one copy: the copy, what it is a copy of, and whose.
A_SHARED_ONE = (SHARED_COPY, SHARED_FILE, SHARED)
A_SHARED_TASKS_ONE = (SHARED_TASKS_COPY, SHARED_TASKS, SHARED)
A_NO_ARC_ONE = (LATEST_COPY, LATEST, OF_NO_ARC)
ONE_OF_ALPHAS = (ALPHA_COPY, ALPHA_FILE, OF_ALPHA)
ALPHAS_RECORD = (ALPHA_RECORD_COPY, ALPHA_RECORD, OF_ALPHA)
ONE_OF_BETAS = (BETA_COPY, BETA_FILE, OF_BETA)
BETAS_RECORD = (BETA_RECORD_COPY, BETA_RECORD, OF_BETA)
BETAS_TASKS = (BETA_TASKS_COPY, BETA_TASKS, OF_BETA)

# The two sentences, as an agent reads them.
WHAT_TO_DO = ("A sync tool keeps both versions of a file it cannot merge, and this command cannot tell which is "
              "right. Ask the user which version is right, put it in the owned file and commit that, then move the "
              "copy out of the folder — or commit the copy itself, when it is a file of the user's own.")
REFUSAL = "1 conflicted copy of the tracking files it uses: {copy} is a copy of {owned}. " + WHAT_TO_DO
WARNING = ("{how_many} of tracking files this command does not stop for, but a handoff that uses them will: "
           "{named}. " + WHAT_TO_DO)
GIT_CANNOT_SAY = "git could not say"
HANDOFF_REFUSED = "! a handoff would be refused here — "
#: What `st-resume --region status` prints: the region's base hash, then its text.
THE_SHARED_REGION = ("base: b28becc75258743a", "shared status")
ALPHA_HEADER = "arc 'alpha' (ZA): open, bound to branch 'alpha' — this checkout is on it."


@pytest.fixture(scope="session")
def engine(st_engine, tmp_path_factory) -> Path:
    """The launchers of `st_engine`, over a copy of the package they run (see the module doc)."""
    package = Path(sessiontracking.__file__).parent
    copied, launchers = tmp_path_factory.mktemp("src"), tmp_path_factory.mktemp("engine")
    shutil.copytree(package, copied / package.name, ignore=shutil.ignore_patterns("__pycache__"))
    for launcher in st_engine.iterdir():
        text = launcher.read_text(encoding="utf-8")
        assert str(package.parent) in text, f"{launcher} runs another package: {text}"
        (launchers / launcher.name).write_text(text.replace(str(package.parent), str(copied)), encoding="utf-8")
        (launchers / launcher.name).chmod(0o755)
    return launchers


def _is_case_insensitive(folder: Path) -> bool:
    """Asked of a throwaway folder made in ``folder``, which is removed."""
    with tempfile.TemporaryDirectory(prefix="st-33-case.", dir=folder) as throwaway:
        return (folder / Path(throwaway).name.upper()).is_dir()


@pytest.fixture
def case_insensitive_base(tmp_path):
    """A new folder where a name in another letter case is the same file — removed, with what the test built in it,
    when the test ends — or a SKIP (see the module doc)."""
    named = os.environ.get("ST_TEST_CASE_INSENSITIVE_DIRS")
    candidates = ([tmp_path, Path("/mnt/i/workspaces/tmp")] if named is None
                  else [Path(folder) for folder in named.split(os.pathsep) if folder])
    found = next((folder for folder in candidates if folder.is_dir() and _is_case_insensitive(folder)), None)
    if found is None:
        pytest.skip("no case-insensitive filesystem (set ST_TEST_CASE_INSENSITIVE_DIRS to a folder on one)")
    with tempfile.TemporaryDirectory(prefix="st-33-case.", dir=found) as base:
        yield Path(base)


# ---- the world: wiring every verb below hides ----------------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(home), LOCALAPPDATA=str(home))
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _block(prefix: str, key: str, text: str) -> str:
    return f"<!-- {prefix}:{key} -->\n{text}\n<!-- /{prefix}:{key} -->\n"


def _tracking_files(open_tasks_in: tuple) -> dict:
    """A tracking root's files: arcs alpha (ZA) and beta (ZB), each open on the branch of its name, one entry of
    each and one outside any arc; the task of each arc of ``open_tasks_in`` is open."""
    files = {"handoff/registry.yaml": REGISTRY, "resume.yaml": RESUME, ".gitignore": "local/\n*.st-tmp\n",
             "context.md": _block("ref", "status", "shared status"),
             "tasks.md": _block("ref", "backlog", "- [ ] T-1 shared"),
             "sessions/LATEST": "001-first\n", "sessions/001-first.md": AN_ENTRY.format(handle="s1")}
    for arc, key in ((ALPHA, "ZA"), (BETA, "ZB")):
        mark = " " if arc in open_tasks_in else "x"
        record = ArcMeta(key=key, status="open", branch=arc, created=date(2026, 12, 1))
        files.update({f"arcs/{arc}/arc.yaml": dump_arc(record),
                      f"arcs/{arc}/context.md": _block("arc", "status", f"{arc}'s status"),
                      f"arcs/{arc}/tasks.md": _block("arc", "backlog", f"- [{mark}] {key}-1 {arc}'s task"),
                      f"arcs/{arc}/sessions/001-first.md": AN_ENTRY.format(handle="ZA#1")})
    return files


@dataclass
class Answer:
    """What one command printed and how it ended."""
    rc: int
    out: str
    err: str

    @property
    def result(self) -> dict:
        try:
            return json.loads(self.out)
        except ValueError:
            raise AssertionError(f"not JSON (rc {self.rc}): {self.out!r} {self.err!r}")


@dataclass
class World:
    """A project on branch ``alpha`` and its tracking root: ``EXTERNAL`` — a repository of its own outside the
    project — or ``IN_REPO``, the default `.claude` inside it."""
    base: Path
    project: Path
    root: Path
    repository: Path                 # the one the tracking files are committed in
    env: dict
    planted: dict = field(default_factory=dict)      # path -> bytes: what no command may touch

    def run(self, *command: str, cwd: Path = None) -> Answer:
        done = subprocess.run(list(command), cwd=cwd or self.project, env=self.env, capture_output=True,
                              encoding="utf-8")
        return Answer(done.returncode, done.stdout, done.stderr)

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.rc == 0, f"git {args}: {done.err}"
        return done.out.strip()

    def runs(self) -> list:
        """The names of the handoff's run directories."""
        folders = (self.root / "local" / "handoff-runs", self.project / ".git" / "session-tracking" / "handoff-runs")
        return sorted(run.name for folder in folders if folder.is_dir() for run in folder.iterdir())

    @property
    def payload(self) -> Path:
        return self.base / "pending.md"


# ---- given ---------------------------------------------------------------------------------------------

def given_a_project(tmp_path: Path, engine: Path, layout: str, *, on: str = ALPHA,
                    alpha_has_an_open_task: bool = False, beta_has_an_open_task: bool = False) -> World:
    """The world, checked out on branch ``on``; `main`, `alpha`, `beta` and `other` all stand at one commit."""
    project = tmp_path / "work" / "proj"
    root = project / ".claude" if layout == IN_REPO else tmp_path / "One Drive" / "proj"
    for folder in (project, root, tmp_path / "home"):
        folder.mkdir(parents=True, exist_ok=True)
    world = World(tmp_path, project, root, project if layout == IN_REPO else root, _env(engine, tmp_path / "home"))
    world.git("init", "-q", "-b", MAIN)
    (project / "code.txt").write_text("0\n", encoding="utf-8")
    world.git("add", "code.txt")
    world.git("commit", "-q", "-m", "code")
    if layout == EXTERNAL:
        world.git("init", "-q", "-b", MAIN, f"--separate-git-dir={tmp_path / 'store.git'}", cwd=root)
        world.git("config", "--local", "sessiontracking.root", str(root))
    open_tasks_in = (*([ALPHA] if alpha_has_an_open_task else []), *([BETA] if beta_has_an_open_task else []))
    files = _tracking_files(open_tasks_in)
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))
    world.git("add", "--", *(str(root / rel) for rel in files), cwd=world.repository)
    world.git("commit", "-q", "-m", "tracking files", cwd=world.repository)
    for branch in (ALPHA, BETA, "other"):
        world.git("branch", branch)
    world.git("switch", "-q", on)
    return world


def given_the_files(world: World, *files: str, committed: bool = False) -> None:
    """Each file written below the tracking root, as a sync tool (or the user) leaves one: untracked, unless
    ``committed``."""
    for rel in files:
        path = world.root / rel
        path.write_bytes(f"the other side's text of {rel}\r\n".encode("utf-8"))
        world.planted[path] = path.read_bytes()
    if committed:
        world.git("add", "--", *(str(world.root / rel) for rel in files), cwd=world.repository)
        world.git("commit", "-q", "-m", "a file of one's own", cwd=world.repository)


def given_the_copy_moved_out(world: World, copy: str) -> None:
    """What the sentence asks for, once the user said which version is right."""
    moved = world.base / "kept-aside"
    (world.root / copy).rename(moved)
    world.planted[moved] = world.planted.pop(world.root / copy)


def given_the_owned_file_is_gone(world: World, owned: str) -> None:
    """Only its copy is left in the folder."""
    (world.root / owned).rename(world.base / f"the-original-{Path(owned).name}")


def given_the_copy_holds_one_line_more(world: World, copy: str, owned: str) -> None:
    """Planted at ``copy``: the owned file's own text and a line the other side added."""
    given_the_files(world, copy)
    path = world.root / copy
    path.write_bytes((world.root / owned).read_bytes() + b"\nthe other side's line\n")
    world.planted[path] = path.read_bytes()


def given_the_right_version_is_committed(world: World, copy: str, owned: str) -> None:
    """The first half of what the sentence asks for: the copy's text put in the owned file, and that committed."""
    (world.root / owned).write_bytes((world.root / copy).read_bytes())
    given_the_file_is_committed(world, owned)


def given_the_file_is_committed(world: World, rel: str) -> None:
    world.git("add", "--", str(world.root / rel), cwd=world.repository)
    world.git("commit", "-q", "-m", "the user's", cwd=world.repository)


def given_alpha_is_bound_to(world: World, branch: str) -> None:
    """Its record names a branch that is not called as its folder is."""
    record = world.root / ALPHA_RECORD
    record.write_bytes(record.read_bytes().replace(b"branch: alpha", f"branch: {branch}".encode("utf-8")))
    given_the_file_is_committed(world, ALPHA_RECORD)


def given_an_arc_folder_outside(world: World, arc: str, *files: str) -> None:
    """``arcs/<arc>`` is a symlink to a folder outside every repository, which holds ``files``."""
    outside = world.base / "outside"
    outside.mkdir()
    (world.root / "arcs" / arc).symlink_to(outside, target_is_directory=True)
    given_the_files(world, *(f"arcs/{arc}/{file}" for file in files))


def given_every_commit_fails(world: World) -> None:
    """A `pre-commit` hook that refuses, in the repository the tracking files are committed in."""
    hooks = world.base / "hooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (hooks / "pre-commit").chmod(0o755)
    world.git("config", "--local", "core.hooksPath", str(hooks), cwd=world.repository)


def given_the_remotes_default_branch_is(world: World, branch: str) -> None:
    world.git("update-ref", f"refs/remotes/origin/{branch}", "HEAD")
    world.git("symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{branch}")


def given_the_project_on(world: World, branch: str) -> None:
    world.git("switch", "-q", branch)


def given_git_logs_every_process(world: World) -> Path:
    """A `git` first on the world's PATH that writes one line per process — its first two arguments — to the file
    returned, then runs the real one."""
    log = world.base / "git.log"
    _a_git_that_first(world, f"printf '%s %s\\n' \"$1\" \"$2\" >> '{log}'")
    return log


def given_git_cannot_list_what_it_tracks(world: World) -> None:
    """Every other question it answers."""
    _a_git_that_first(world, "[ \"$2\" = ls-files ] && { echo 'fatal: no listing today' >&2; exit 128; }")


def given_no_git_on_the_path(world: World) -> None:
    """Nothing but the engine's launchers and the `env` they start with."""
    alone = world.base / "no-git"
    alone.mkdir()
    (alone / "env").symlink_to(shutil.which("env"))
    world.env["PATH"] = f"{world.env['PATH'].split(os.pathsep)[0]}{os.pathsep}{alone}"


def _a_git_that_first(world: World, does: str) -> None:
    shim = world.base / "shim" / "git"
    shim.parent.mkdir()
    shim.write_text(f"#!/bin/sh\n{does}\nexec '{shutil.which('git')}' \"$@\"\n", encoding="utf-8")
    shim.chmod(0o755)
    world.env["PATH"] = f"{shim.parent}{os.pathsep}{world.env['PATH']}"


# ---- when ----------------------------------------------------------------------------------------------

def when_a_handoff_is_staged(world: World, arc, *, amend: bool = False, ticking: str = "") -> Answer:
    """`st-handoff --payload` for ``arc`` (`NO_ARC`: outside any) — with ``amend``, one that files a task;
    ``ticking`` is the id of a task it checks off."""
    world.payload.write_text(_payload(arc, amend, ticking), encoding="utf-8")
    flags = [*(["--arc", arc] if arc else []), *(["--amend"] if amend else [])]
    return world.run("st-handoff", "--payload", str(world.payload), *flags)


def _payload(arc, amend: bool, ticking: str) -> str:
    checkoffs = f"checkoffs: [{ticking}]\n" if ticking else ""
    entry = ("## role: log-entry\n\n### summary\nDone.\n\n### what_was_done\n- worked\n"
             + ("" if arc else "\n### next\n- more\n"))
    return (f"---\n{checkoffs}---\n## role: backlog\n\n- [ ] {'ZA' if arc else 'T'}-7 filed\n" if amend
            else f"---\nsession_title: Second\n{checkoffs}---\n{entry}")


def when_the_run_is_promoted(world: World, staged: Answer) -> Answer:
    return world.run("st-handoff", "--id", staged.result["handle"])


def when_st_arc(world: World, *args: str) -> Answer:
    return world.run("st-arc", *args)


def when_st_resume(world: World, *args: str) -> Answer:
    return world.run("st-resume", *args)


# ---- then: the verdicts ----------------------------------------------------------------------------------

def _nothing_planted_was_touched(world: World) -> None:
    assert {path: path.read_bytes() if path.is_file() else None for path in world.planted} == world.planted


def the_refusal(world: World, copy: str, owned: str) -> str:
    return REFUSAL.format(copy=world.root / copy, owned=world.root / owned)


def the_warning(world: World, *copies: tuple) -> str:
    """The sentence for ``copies`` — ``(copy, owned, whose)`` each, at most three — in the order it names them."""
    named = [f"{world.root / copy} is a copy of {world.root / owned} ({whose})" for copy, owned, whose in copies]
    how_many = "1 conflicted copy" if len(copies) == 1 else f"{len(copies)} conflicted copies"
    return WARNING.format(how_many=how_many, named="; ".join(named))


def it_was_refused_for(world: World, answer: Answer, copy: str, owned: str, *, status: str) -> None:
    """Exit 1, the JSON ``status``, and the refusal sentence naming the copy and its original — no more."""
    assert (answer.rc, answer.result["status"]) == (1, status), answer
    assert answer.result["reason"] == the_refusal(world, copy, owned)
    _nothing_planted_was_touched(world)


def it_warned_of(world: World, answer: Answer, *copies: tuple, status: str) -> None:
    """Exit 0, the JSON ``status``, and ONE warning: the sentence naming each copy, its original and whose."""
    assert (answer.rc, answer.result["status"]) == (0, status), answer
    assert answer.result["warnings"] == [the_warning(world, *copies)]
    _nothing_planted_was_touched(world)


def it_said_nothing(world: World, answer: Answer, *, status: str) -> None:
    """Exit 0, the JSON ``status`` and an empty list of warnings."""
    assert (answer.rc, answer.result["status"], answer.result["warnings"]) == (0, status, []), answer
    _nothing_planted_was_touched(world)


def it_printed(world: World, answer: Answer, *lines: str) -> None:
    """Exit 0, nothing on stderr, and stdout is EXACTLY ``lines``."""
    assert (answer.rc, answer.err, answer.out.splitlines()) == (0, "", list(lines)), answer
    _nothing_planted_was_touched(world)


#: The controls of every family: ``(files planted, committed)`` — none of them is a conflicted copy.
NO_COPY = {
    "nothing-there": ((), False),
    "the-same-copies-committed": ((SHARED_COPY, SHARED_TASKS_COPY, ALPHA_COPY, ALPHA_RECORD_COPY, BETA_RECORD_COPY,
                                   LATEST_COPY), True),
    "an-unrelated-file": ((UNRELATED, f"arcs/alpha/{UNRELATED}", f"arcs/beta/{UNRELATED}"), False),
}
CONTROLS = [pytest.param(*planted, id=case) for case, planted in NO_COPY.items()]
#: Without the empty world, where the handoff's three are not repeated: `notes.md` alone is no copy there either.
TWO_CONTROLS = CONTROLS[1:]


# ---- the handoff -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("arc, copy, owned", [
    pytest.param(ALPHA, SHARED_COPY, SHARED_FILE, id="arc-shared-file"),
    pytest.param(ALPHA, ALPHA_COPY, ALPHA_FILE, id="arc-its-own-file"),
    pytest.param(ALPHA, ALPHA_RECORD_COPY, ALPHA_RECORD, id="arc-its-record"),
    pytest.param(ALPHA, ALPHA_ENTRY_COPY, ALPHA_ENTRY, id="arc-its-entry"),
    pytest.param(NO_ARC, SHARED_TASKS_COPY, SHARED_TASKS, id="no-arc-shared-file"),
    pytest.param(NO_ARC, LATEST_COPY, LATEST, id="no-arc-latest"),
    pytest.param(NO_ARC, NO_ARC_ENTRY_COPY, NO_ARC_ENTRY, id="no-arc-entry"),
])
def test_a_handoff_is_refused_for_a_copy_of_a_file_it_uses_and_nothing_is_staged(
        tmp_path, engine, layout, arc, copy, owned):
    """Neither a run directory nor the payload file is spent on it."""
    world = given_a_project(tmp_path, engine, layout, on=ALPHA if arc else MAIN)
    given_the_files(world, copy)

    answer = when_a_handoff_is_staged(world, arc)

    it_was_refused_for(world, answer, copy, owned, status="tracking_error")
    assert world.runs() == [] and world.payload.exists()


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("arc, copies", [
    pytest.param(ALPHA, [ONE_OF_BETAS], id="arc-another-arcs-file"),
    pytest.param(ALPHA, [A_NO_ARC_ONE, BETAS_RECORD, BETAS_TASKS], id="arc-every-kind"),
    pytest.param(NO_ARC, [ONE_OF_ALPHAS, BETAS_RECORD, ONE_OF_BETAS], id="no-arc-every-kind"),
])
def test_a_handoff_goes_on_and_warns_of_a_copy_of_a_file_it_does_not_use(tmp_path, engine, layout, arc, copies):
    """At its stage and again at its promote, which commits."""
    world = given_a_project(tmp_path, engine, layout, on=ALPHA if arc else MAIN)
    given_the_files(world, *(copy for copy, _, _ in copies))

    staged = when_a_handoff_is_staged(world, arc)
    promoted = when_the_run_is_promoted(world, staged)

    it_warned_of(world, staged, *copies, status="stage_ok")
    it_warned_of(world, promoted, *copies, status="committed")


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("files, committed", CONTROLS)
def test_a_handoff_says_nothing_where_there_is_no_copy(tmp_path, engine, layout, files, committed):
    """The control of the two families above."""
    world = given_a_project(tmp_path, engine, layout)
    given_the_files(world, *files, committed=committed)

    staged = when_a_handoff_is_staged(world, ALPHA)
    promoted = when_the_run_is_promoted(world, staged)

    it_said_nothing(world, staged, status="stage_ok")
    it_said_nothing(world, promoted, status="committed")


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("amend, copy, owned", [
    pytest.param(False, SHARED_COPY, SHARED_FILE, id="handoff-shared-file"),
    pytest.param(False, ALPHA_ENTRY_COPY, ALPHA_ENTRY, id="handoff-the-arcs-entry"),
    pytest.param(True, SHARED_TASKS_COPY, SHARED_TASKS, id="amend-shared-file"),
])
def test_a_copy_that_arrives_after_the_stage_leaves_the_run_waiting_until_it_is_dealt_with(
        tmp_path, engine, layout, amend, copy, owned):
    """The payload is not wrong: the same handle goes through once the copy is out of the folder. (A copy in
    `sessions/` was refused before this step too, as "uncommitted changes" — and ended the run.)"""
    world = given_a_project(tmp_path, engine, layout)
    staged = when_a_handoff_is_staged(world, ALPHA, amend=amend)
    given_the_files(world, copy)

    refused = when_the_run_is_promoted(world, staged)

    it_was_refused_for(world, refused, copy, owned, status="tracking_error")
    assert world.runs() == [staged.result["handle"] + "-pending"]

    given_the_copy_moved_out(world, copy)
    promoted = when_the_run_is_promoted(world, staged)

    it_said_nothing(world, promoted, status="committed")
    assert world.runs() == [staged.result["handle"] + "-success"]


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("amend, copy, owned", [
    pytest.param(False, ALPHA_ENTRY_COPY, ALPHA_ENTRY, id="handoff"),
    pytest.param(True, SHARED_TASKS_COPY, SHARED_TASKS, id="amend"),
])
def test_doing_what_the_refusal_says_lets_the_same_run_go_through(tmp_path, engine, layout, amend, copy, owned):
    """The right version was the copy's: put in the owned file, committed, and the copy moved out — word for word."""
    world = given_a_project(tmp_path, engine, layout)
    staged = when_a_handoff_is_staged(world, ALPHA, amend=amend)
    given_the_copy_holds_one_line_more(world, copy, owned)

    refused = when_the_run_is_promoted(world, staged)

    it_was_refused_for(world, refused, copy, owned, status="tracking_error")

    given_the_right_version_is_committed(world, copy, owned)
    given_the_copy_moved_out(world, copy)
    promoted = when_the_run_is_promoted(world, staged)

    it_said_nothing(world, promoted, status="committed")
    assert world.runs() == [staged.result["handle"] + "-success"]


def test_a_refused_promote_names_what_to_deal_with_first_and_lists_no_warning(tmp_path, engine):
    """Another arc's copy lies there too: it is said once the run goes through."""
    world = given_a_project(tmp_path, engine, EXTERNAL)
    staged = when_a_handoff_is_staged(world, ALPHA)
    given_the_files(world, SHARED_COPY, BETA_COPY)

    refused = when_the_run_is_promoted(world, staged)

    it_was_refused_for(world, refused, SHARED_COPY, SHARED_FILE, status="tracking_error")
    assert refused.result["warnings"] == []

    given_the_copy_moved_out(world, SHARED_COPY)
    promoted = when_the_run_is_promoted(world, staged)

    it_warned_of(world, promoted, ONE_OF_BETAS, status="committed")


def test_a_promote_that_fails_in_its_transaction_still_says_its_warning(tmp_path, engine):
    """The commit is refused by a hook and everything is undone; the copy is there all the same."""
    world = given_a_project(tmp_path, engine, EXTERNAL)
    staged = when_a_handoff_is_staged(world, ALPHA)
    given_the_files(world, BETA_COPY)
    given_every_commit_fails(world)

    failed = when_the_run_is_promoted(world, staged)

    assert (failed.rc, failed.result["status"]) == (1, "failed"), failed
    assert failed.result["warnings"] == [the_warning(world, ONE_OF_BETAS)]


def test_an_amend_is_refused_at_its_stage_too_and_goes_through_once_the_copy_is_moved_out(tmp_path, engine):
    """An amend is a handoff: it runs where one runs."""
    world = given_a_project(tmp_path, engine, EXTERNAL)
    given_the_files(world, SHARED_COPY)

    refused = when_a_handoff_is_staged(world, ALPHA, amend=True)

    it_was_refused_for(world, refused, SHARED_COPY, SHARED_FILE, status="tracking_error")
    assert world.runs() == []

    given_the_copy_moved_out(world, SHARED_COPY)
    staged = when_a_handoff_is_staged(world, ALPHA, amend=True)

    it_said_nothing(world, staged, status="stage_ok")


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_promote_that_was_already_committed_still_says_so_over_a_copy(tmp_path, engine, layout):
    """The crash: the commit landed, the run directory was never renamed. It looks for no copy."""
    world = given_a_project(tmp_path, engine, layout)
    staged = when_a_handoff_is_staged(world, ALPHA)
    first = when_the_run_is_promoted(world, staged)
    run_dir = first.result["run_dir"]
    Path(run_dir).rename(run_dir[:-len("-success")] + "-pending")
    given_the_files(world, SHARED_COPY)

    again = when_the_run_is_promoted(world, staged)

    it_said_nothing(world, again, status="committed")
    assert again.result["entry"] == first.result["entry"] == "ZA#2"


@pytest.mark.parametrize("layout", LAYOUTS)
def test_one_copy_warns_the_other_arc_and_stops_its_own(tmp_path, engine, layout):
    """AB-D28 (3): alpha's handoff does not write beta's file; beta's does."""
    world = given_a_project(tmp_path, engine, layout)
    given_the_files(world, BETA_COPY)

    alphas = when_the_run_is_promoted(world, when_a_handoff_is_staged(world, ALPHA))

    it_warned_of(world, alphas, ONE_OF_BETAS, status="committed")

    given_the_project_on(world, BETA)
    betas = when_a_handoff_is_staged(world, BETA)

    it_was_refused_for(world, betas, BETA_COPY, BETA_FILE, status="tracking_error")

    given_the_copy_moved_out(world, BETA_COPY)
    betas = when_a_handoff_is_staged(world, BETA)

    it_said_nothing(world, betas, status="stage_ok")


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("amend", [pytest.param(False, id="handoff"), pytest.param(True, id="amend")])
def test_a_tick_in_another_arcs_task_file_that_has_a_copy_is_refused_at_stage_and_at_promote(
        tmp_path, engine, layout, amend):
    """AB-D28 (5): a checkoff edits the file that holds the task, whosever that is. The run waits, as for any copy."""
    world = given_a_project(tmp_path, engine, layout, beta_has_an_open_task=True)
    staged = when_a_handoff_is_staged(world, ALPHA, amend=amend, ticking="ZB-1")
    given_the_files(world, BETA_TASKS_COPY)

    refused = when_the_run_is_promoted(world, staged)
    refused_at_stage = when_a_handoff_is_staged(world, ALPHA, amend=amend, ticking="ZB-1")

    it_was_refused_for(world, refused, BETA_TASKS_COPY, BETA_TASKS, status="tracking_error")
    it_was_refused_for(world, refused_at_stage, BETA_TASKS_COPY, BETA_TASKS, status="tracking_error")
    assert world.runs() == [staged.result["handle"] + "-pending"] and world.payload.exists()

    given_the_copy_moved_out(world, BETA_TASKS_COPY)
    promoted = when_the_run_is_promoted(world, staged)

    it_said_nothing(world, promoted, status="committed")


def test_a_tick_in_an_arcs_task_file_is_refused_outside_any_arc_too(tmp_path, engine):
    """The session that ticks an arc's task need not be an arc's."""
    world = given_a_project(tmp_path, engine, EXTERNAL, on=MAIN, beta_has_an_open_task=True)
    given_the_files(world, BETA_TASKS_COPY)

    answer = when_a_handoff_is_staged(world, NO_ARC, ticking="ZB-1")

    it_was_refused_for(world, answer, BETA_TASKS_COPY, BETA_TASKS, status="tracking_error")
    assert world.runs() == []


@pytest.mark.parametrize("ticking, copy", [
    pytest.param("ZA-1", BETAS_TASKS, id="a-tick-in-its-own-file"),
    pytest.param("ZB-1", ONE_OF_BETAS, id="a-copy-of-another-file-of-that-arc"),
])
def test_a_tick_beside_a_copy_of_a_file_it_does_not_edit_goes_on_and_warns(tmp_path, engine, ticking, copy):
    """The control of the family above: only the file the checkoff edits is one the handoff uses."""
    world = given_a_project(tmp_path, engine, EXTERNAL, alpha_has_an_open_task=True, beta_has_an_open_task=True)
    given_the_files(world, copy[0])

    staged = when_a_handoff_is_staged(world, ALPHA, ticking=ticking)
    promoted = when_the_run_is_promoted(world, staged)

    it_warned_of(world, staged, copy, status="stage_ok")
    it_warned_of(world, promoted, copy, status="committed")


@pytest.mark.parametrize("ticking", [
    pytest.param("ZB-1, ZA-1", id="first-of-two"), pytest.param("ZA-1, ZB-1", id="last-of-two")])
def test_one_tick_among_others_is_enough_to_refuse_the_handoff(tmp_path, engine, ticking):
    """Every task ticked is looked for: the one that lands beside a copy may be any of them."""
    world = given_a_project(tmp_path, engine, EXTERNAL, alpha_has_an_open_task=True, beta_has_an_open_task=True)
    given_the_files(world, BETA_TASKS_COPY)

    answer = when_a_handoff_is_staged(world, ALPHA, ticking=ticking)

    it_was_refused_for(world, answer, BETA_TASKS_COPY, BETA_TASKS, status="tracking_error")


def given_nothing_else(world: World) -> None:
    """The search ends by itself: no task file holds the task ticked."""


def given_a_folder_that_is_no_arcs(world: World) -> None:
    (world.root / "arcs" / "{odd}").mkdir()


def given_betas_task_file_is_not_utf_8(world: World) -> None:
    path = world.root / BETA_TASKS
    path.write_bytes(path.read_bytes() + b"\xff\n")


def given_betas_task_file_cannot_be_read(world: World) -> None:
    (world.root / BETA_TASKS).chmod(0o000)


@pytest.mark.parametrize("breaking, ticking, status, words", [
    pytest.param(given_nothing_else, "ZB-9", "payload_error", "ZB-9 matches no open task line", id="no-such-task"),
    pytest.param(given_a_folder_that_is_no_arcs, "ZB-1", "tracking_error",
                 "holds a folder whose name cannot be an arc's", id="a-folder-that-is-no-arcs"),
    pytest.param(given_betas_task_file_is_not_utf_8, "ZB-1", "internal_tool_bug", "can't decode", id="not-utf-8"),
    pytest.param(given_betas_task_file_cannot_be_read, "ZB-1", "internal_tool_bug", "Permission denied", id="unreadable",
                 marks=pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0,
                                          reason="the superuser reads every file")),
])
def test_a_tick_the_search_refuses_is_refused_in_the_searchs_own_words(
        tmp_path, engine, breaking, ticking, status, words):
    """A search that cannot end says why itself, over a copy as without one: the check ahead of it stays silent."""
    world = given_a_project(tmp_path, engine, EXTERNAL, beta_has_an_open_task=True)
    given_the_files(world, BETA_TASKS_COPY)
    breaking(world)

    answer = when_a_handoff_is_staged(world, ALPHA, ticking=ticking)

    assert (answer.rc, answer.result["status"]) == (1, status), answer
    assert words in answer.result["reason"], answer


@pytest.mark.parametrize("copy, ticking, searched", [
    pytest.param(BETA_TASKS_COPY, "ZB-1", True, id="that-copy"),
    pytest.param(BETA_TASKS_COPY, "", False, id="no-checkoff"),
    pytest.param(BETA_COPY, "ZB-1", False, id="a-copy-of-another-file"),
    pytest.param(UNRELATED, "ZB-1", False, id="no-copy"),
])
def test_tasks_are_searched_for_ahead_only_where_a_tick_may_meet_a_copy(
        tmp_path, engine, monkeypatch, copy, ticking, searched):
    """`admit` reads a task file a second time only where the answer can refuse the handoff. A structural one-off: it
    calls the package in this process, and counts what is read."""
    world = given_a_project(tmp_path, engine, EXTERNAL, beta_has_an_open_task=True)
    given_the_files(world, copy)
    roots = Roots(world.project, world.root)
    register = load_register(roots.registry, schemas=(2,))
    payload = payloads.parse(_payload(ALPHA, False, ticking), schema=2)
    read, read_text = [], schema2.fileio.read_text
    monkeypatch.setattr(schema2.fileio, "read_text", lambda path: (read.append(path), read_text(path))[1])

    with pytest.raises(schema2.ConflictRefusal) if searched else contextlib.nullcontext():
        schema2.admit(payload, roots, register, ALPHA, ALPHA, git=SubprocessGit(world.project))

    assert any(path.name == "tasks.md" for path in read) is searched


@pytest.mark.parametrize("ask, status", [
    pytest.param(lambda world: when_a_handoff_is_staged(world, ALPHA), "tracking_error", id="handoff"),
    pytest.param(lambda world: when_st_arc(world, "close", ALPHA), "checkout_error", id="close"),
])
def test_an_arc_on_a_branch_of_another_name_is_refused_for_its_own_files_copy(tmp_path, engine, ask, status):
    """Whose a file is goes by the arc's folder, never by the branch its record names."""
    world = given_a_project(tmp_path, engine, EXTERNAL, on="other")
    given_alpha_is_bound_to(world, "other")
    given_the_files(world, ALPHA_COPY)

    answer = ask(world)

    it_was_refused_for(world, answer, ALPHA_COPY, ALPHA_FILE, status=status)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_arc_named_in_another_letter_case_is_refused_for_its_own_files_copy(case_insensitive_base, engine, layout):
    """`--arc Alpha` hands off for the folder `alpha` there, so a copy in that folder is its own."""
    world = given_a_project(case_insensitive_base, engine, layout)
    given_the_files(world, ALPHA_COPY)

    staged = when_a_handoff_is_staged(world, "Alpha")
    summary = when_st_resume(world, "Alpha")
    fetched = when_st_resume(world, "--region", "arc-status", "--arc", "Alpha")

    refusal = the_refusal(world, ALPHA_COPY, ALPHA_FILE)
    it_was_refused_for(world, staged, ALPHA_COPY, ALPHA_FILE, status="tracking_error")
    assert summary.out.splitlines()[0] == HANDOFF_REFUSED + refusal
    assert (fetched.rc, fetched.out, fetched.err) == (2, "", f"st-resume: {refusal}\n")


# ---- `st-arc` --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("command, branch, copy, owned", [
    pytest.param(("bind", BETA), "other", BETA_RECORD_COPY, BETA_RECORD, id="bind-its-record"),
    pytest.param(("bind", ALPHA), ALPHA, ALPHA_RECORD_COPY, ALPHA_RECORD, id="bind-already-bound-here"),
    pytest.param(("close", ALPHA), ALPHA, ALPHA_RECORD_COPY, ALPHA_RECORD, id="close-its-record"),
    pytest.param(("close", ALPHA), ALPHA, ALPHA_COPY, ALPHA_FILE, id="close-another-file-of-the-arc"),
    pytest.param(("close", ALPHA), ALPHA, ALPHA_ENTRY_COPY, ALPHA_ENTRY, id="close-an-entry"),
    pytest.param(("close", ALPHA), ALPHA, SHARED_TASKS_COPY, SHARED_TASKS, id="close-the-shared-tasks"),
])
def test_st_arc_is_refused_for_a_copy_of_a_file_it_uses_and_commits_nothing(
        tmp_path, engine, layout, command, branch, copy, owned):
    """The arc has an open task, so its close moves one into the shared task file."""
    world = given_a_project(tmp_path, engine, layout, on=branch, alpha_has_an_open_task=True)
    given_the_files(world, copy)
    before = world.git("rev-parse", "HEAD", cwd=world.repository)

    answer = when_st_arc(world, *command)

    it_was_refused_for(world, answer, copy, owned, status="checkout_error")
    assert world.git("rev-parse", "HEAD", cwd=world.repository) == before


A_NEW_ARC = ("gamma", "--key", "ZZ")
START, ADOPT = ("start", *A_NEW_ARC, "--from", MAIN), ("adopt", *A_NEW_ARC)


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("command, branch, open_task, copies, status", [
    pytest.param(START, ALPHA, False, [A_SHARED_ONE, A_NO_ARC_ONE, ALPHAS_RECORD], "committed", id="start"),
    pytest.param((*START, "--worktree"), ALPHA, False, [A_SHARED_ONE], "committed", id="start-in-a-worktree"),
    pytest.param(ADOPT, "other", False, [A_SHARED_ONE, A_NO_ARC_ONE, ALPHAS_RECORD], "committed", id="adopt"),
    pytest.param(("bind", BETA), "other", False, [ONE_OF_BETAS], "committed", id="bind-another-file-of-the-arc"),
    pytest.param(("bind", BETA), "other", False, [A_SHARED_ONE, A_NO_ARC_ONE, ALPHAS_RECORD], "committed",
                 id="bind-every-other-kind"),
    pytest.param(("bind", ALPHA), ALPHA, False, [A_SHARED_ONE], "unchanged", id="bind-already-bound-here"),
    pytest.param(("close", ALPHA), ALPHA, False, [A_SHARED_TASKS_ONE], "committed", id="close-no-task-moves"),
    pytest.param(("close", ALPHA), ALPHA, True, [A_SHARED_ONE, A_NO_ARC_ONE, BETAS_RECORD], "committed",
                 id="close-every-other-kind"),
])
def test_st_arc_goes_on_and_warns_of_every_other_copy(
        tmp_path, engine, layout, command, branch, open_task, copies, status):
    """`start` and `adopt` write only new files, so no copy stops them. The close that moves a task rewrites the
    shared task file, not the other shared one."""
    world = given_a_project(tmp_path, engine, layout, on=branch, alpha_has_an_open_task=open_task)
    given_the_files(world, *(copy for copy, _, _ in copies))

    answer = when_st_arc(world, *command)

    it_warned_of(world, answer, *copies, status=status)


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("command, branch", [
    pytest.param(("bind", BETA), "other", id="bind"), pytest.param(("close", ALPHA), ALPHA, id="close")])
@pytest.mark.parametrize("files, committed", TWO_CONTROLS)
def test_st_arc_says_nothing_where_there_is_no_copy(tmp_path, engine, layout, command, branch, files, committed):
    """The control of the two families above: nothing in the JSON, nothing in the text for a terminal."""
    world = given_a_project(tmp_path, engine, layout, on=branch, alpha_has_an_open_task=True)
    given_the_files(world, *files, committed=committed)

    answer = when_st_arc(world, *command)

    it_said_nothing(world, answer, status="committed")
    assert "! " not in answer.err


def test_adopt_says_both_its_warnings(tmp_path, engine):
    """One about the branch it adopts, then one about the copies."""
    world = given_a_project(tmp_path, engine, EXTERNAL, on="other")
    given_the_remotes_default_branch_is(world, "other")
    given_the_files(world, SHARED_COPY)

    answer = when_st_arc(world, *ADOPT)

    assert (answer.rc, answer.result["status"]) == (0, "committed"), answer
    about_the_branch, about_the_copies = answer.result["warnings"]
    assert "the remote's default branch" in about_the_branch
    assert about_the_copies == the_warning(world, A_SHARED_ONE)


def test_close_says_its_warning_in_the_text_for_a_terminal_too(tmp_path, engine):
    """The one `st-arc` command that also speaks on stderr."""
    world = given_a_project(tmp_path, engine, IN_REPO)
    given_the_files(world, BETA_COPY)

    answer = when_st_arc(world, "close", ALPHA)

    assert "! " + the_warning(world, ONE_OF_BETAS) in answer.err.splitlines()


# ---- `st-resume` -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("arc, refusing, warning", [
    pytest.param(ALPHA, (ALPHA_COPY, ALPHA_FILE), ONE_OF_BETAS, id="an-arcs-both"),
    pytest.param(ALPHA, (SHARED_COPY, SHARED_FILE), None, id="an-arcs-refusal-alone"),
    pytest.param(ALPHA, None, A_NO_ARC_ONE, id="an-arcs-warning-alone"),
    pytest.param(NO_ARC, (LATEST_COPY, LATEST), ONE_OF_ALPHAS, id="no-arc-both"),
])
def test_the_summary_opens_with_what_a_handoff_from_here_would_meet(tmp_path, engine, layout, arc, refusing, warning):
    """One line for the copies that would refuse it, then one for the others — before the arc's header."""
    world = given_a_project(tmp_path, engine, layout)
    given_the_files(world, *(planted[0] for planted in (refusing, warning) if planted))

    answer = when_st_resume(world, *([arc] if arc else []))

    it_printed(world, answer,
               *([HANDOFF_REFUSED + the_refusal(world, *refusing)] if refusing else []),
               *(["! " + the_warning(world, warning)] if warning else []),
               *([ALPHA_HEADER] if arc else []), FIRST_STEP)


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("files, committed", TWO_CONTROLS)
def test_the_summary_opens_as_before_where_there_is_no_copy(tmp_path, engine, layout, files, committed):
    """The control of the family above."""
    world = given_a_project(tmp_path, engine, layout)
    given_the_files(world, *files, committed=committed)

    answer = when_st_resume(world, ALPHA)

    it_printed(world, answer, ALPHA_HEADER, FIRST_STEP)


@pytest.mark.skipif(sys.platform == "win32", reason="no file name holds a line break there")
def test_the_summary_says_a_copy_whose_name_holds_a_line_break_on_one_line(tmp_path, engine):
    """Every `!` is the first character of ONE line."""
    copy = "context-A\nB.md"
    world = given_a_project(tmp_path, engine, IN_REPO)
    given_the_files(world, copy)

    answer = when_st_resume(world)

    it_printed(world, answer, HANDOFF_REFUSED + the_refusal(world, copy, SHARED_FILE).replace("\n", " "), FIRST_STEP)


def test_under_a_store_a_handoff_cannot_use_the_copies_are_not_looked_for(tmp_path, engine):
    """The store's own finding (step 3.2) already says that a handoff is refused."""
    world = given_a_project(tmp_path, engine, EXTERNAL)
    given_the_files(world, SHARED_COPY)
    world.git("switch", "-q", "--detach", cwd=world.repository)

    answer = when_st_resume(world, ALPHA)

    finding, *rest = answer.out.splitlines()
    assert (answer.rc, rest) == (0, [ALPHA_HEADER, FIRST_STEP]), answer
    assert finding.startswith(HANDOFF_REFUSED) and "conflicted cop" not in finding


def test_where_git_cannot_answer_the_summary_goes_on_without_the_line_and_a_fetch_is_refused(tmp_path, engine):
    """A summary only reads; a fetched region is the text the next handoff replaces."""
    world = given_a_project(tmp_path, engine, IN_REPO)
    given_the_files(world, SHARED_COPY)
    (world.project / ".git").rename(tmp_path / "git-moved-away")

    summary = when_st_resume(world)
    fetched = when_st_resume(world, "--region", "status")

    it_printed(world, summary, FIRST_STEP)
    assert (fetched.rc, fetched.out) == (2, "") and "Traceback" not in fetched.err
    assert GIT_CANNOT_SAY in fetched.err and str(world.root / SHARED_COPY) in fetched.err


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("region, copy, owned", [
    pytest.param(("status",), SHARED_COPY, SHARED_FILE, id="shared"),
    pytest.param(("arc-status", "--arc", ALPHA), ALPHA_COPY, ALPHA_FILE, id="an-arcs"),
])
def test_a_region_is_refused_for_a_copy_of_its_own_file(tmp_path, engine, layout, region, copy, owned):
    """Not even the `base:` line is handed out."""
    world = given_a_project(tmp_path, engine, layout)
    given_the_files(world, copy)

    answer = when_st_resume(world, "--region", *region)

    assert (answer.rc, answer.out, answer.err) == (2, "", f"st-resume: {the_refusal(world, copy, owned)}\n")


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("files, committed", [
    *TWO_CONTROLS, pytest.param((SHARED_TASKS_COPY, ALPHA_COPY, LATEST_COPY), False, id="copies-of-other-files")])
def test_a_region_is_fetched_as_before_over_anything_else(tmp_path, engine, layout, files, committed):
    """The control of the family above; a copy of another file is not this fetch's to report."""
    world = given_a_project(tmp_path, engine, layout)
    given_the_files(world, *files, committed=committed)

    answer = when_st_resume(world, "--region", "status")

    it_printed(world, answer, *THE_SHARED_REGION)


def test_a_copy_is_refused_though_its_original_is_gone(tmp_path, engine):
    """Only the copy is left in the folder: the sentence about the copy, not "does not exist"."""
    world = given_a_project(tmp_path, engine, EXTERNAL, alpha_has_an_open_task=True)
    given_the_files(world, SHARED_COPY, SHARED_TASKS_COPY)
    given_the_owned_file_is_gone(world, SHARED_FILE)
    given_the_owned_file_is_gone(world, SHARED_TASKS)

    fetched = when_st_resume(world, "--region", "status")
    closed = when_st_arc(world, "close", ALPHA)

    assert (fetched.rc, fetched.err) == (2, f"st-resume: {the_refusal(world, SHARED_COPY, SHARED_FILE)}\n")
    it_was_refused_for(world, closed, SHARED_TASKS_COPY, SHARED_TASKS, status="checkout_error")


# ---- what git is asked — structural one-offs, imperative on purpose ----------------------------------------

ASKED_GIT_WHAT_IT_TRACKS = "--no-literal-pathspecs ls-files"


@pytest.mark.parametrize("ask, status", [
    pytest.param(lambda world: when_a_handoff_is_staged(world, ALPHA), "tracking_error", id="handoff"),
    pytest.param(lambda world: when_st_arc(world, "close", ALPHA), "checkout_error", id="close"),
    pytest.param(lambda world: when_st_arc(world, "bind", ALPHA), "checkout_error", id="bind"),
])
def test_a_command_that_writes_is_refused_when_git_cannot_say_whether_a_file_is_tracked(tmp_path, engine, ask, status):
    """Never read as "untracked", nor as "no copy": the store's index is garbage, and git says so."""
    world = given_a_project(tmp_path, engine, EXTERNAL)
    given_the_files(world, BETA_COPY)
    (tmp_path / "store.git" / "index").write_bytes(b"not an index")

    answer = ask(world)

    reason = answer.result["reason"]
    assert (answer.rc, answer.result["status"], world.runs()) == (1, status, []), answer
    assert reason.startswith(GIT_CANNOT_SAY) and str(world.root / BETA_COPY) in reason and "index" in reason


@pytest.mark.parametrize("command", [pytest.param(START, id="start"), pytest.param(ADOPT, id="adopt")])
def test_where_git_cannot_say_a_command_that_writes_new_files_goes_on_with_its_message(tmp_path, engine, command):
    """`start` and `adopt` are never refused by this check: what git could not say is a warning."""
    world = given_a_project(tmp_path, engine, IN_REPO, on="other")
    given_the_files(world, BETA_COPY)
    given_git_cannot_list_what_it_tracks(world)

    answer = when_st_arc(world, *command)

    assert (answer.rc, answer.result["status"], len(answer.result["warnings"])) == (0, "committed", 1), answer
    (warning,) = answer.result["warnings"]
    assert warning.startswith(GIT_CANNOT_SAY) and str(world.root / BETA_COPY) in warning
    assert warning.endswith("no listing today")


def test_with_no_git_on_the_path_the_summary_goes_on_and_a_fetch_is_refused(tmp_path, engine):
    """A git that cannot be started answers as little as one that fails."""
    world = given_a_project(tmp_path, engine, IN_REPO)
    given_the_files(world, SHARED_COPY)
    given_no_git_on_the_path(world)

    summary = when_st_resume(world)
    fetched = when_st_resume(world, "--region", "status")

    it_printed(world, summary, FIRST_STEP)
    assert (fetched.rc, fetched.out) == (2, ""), fetched
    assert fetched.err.startswith(f"st-resume: {GIT_CANNOT_SAY}"), fetched


@pytest.mark.parametrize("ask, branch, status", [
    pytest.param(lambda world: when_a_handoff_is_staged(world, ALPHA), ALPHA, "stage_ok", id="handoff"),
    pytest.param(lambda world: when_st_arc(world, "close", ALPHA), ALPHA, "committed", id="close"),
    pytest.param(lambda world: when_st_arc(world, *ADOPT), "other", "committed", id="adopt"),
])
def test_a_copy_in_another_arcs_folder_outside_the_repository_only_warns(tmp_path, engine, ask, branch, status):
    """git does not track what is not in its repository, so the ordinary rule holds: its own arc's fetch is refused."""
    copy, owned = "arcs/delta/context-old.md", "arcs/delta/context.md"
    world = given_a_project(tmp_path, engine, IN_REPO, on=branch)
    given_an_arc_folder_outside(world, "delta", "context-old.md")

    answer = ask(world)
    fetched = when_st_resume(world, "--region", "arc-status", "--arc", "delta")

    it_warned_of(world, answer, (copy, owned, "arc 'delta'"), status=status)
    assert (fetched.rc, fetched.out, fetched.err) == (2, "", f"st-resume: {the_refusal(world, copy, owned)}\n")


@pytest.mark.parametrize("command", [pytest.param(START, id="start"), pytest.param(ADOPT, id="adopt")])
def test_st_arc_looks_for_copies_before_it_commits(tmp_path, engine, command):
    """Read off the order of the git processes: what a command says of the folder is what it found, not what it made."""
    world = given_a_project(tmp_path, engine, IN_REPO, on="other")
    given_the_files(world, BETA_COPY)
    log = given_git_logs_every_process(world)

    when_st_arc(world, *command)

    asked = log.read_text(encoding="utf-8").splitlines()
    first_commit = next(at for at, line in enumerate(asked) if line.startswith("commit "))
    assert asked.index(ASKED_GIT_WHAT_IT_TRACKS) < first_commit


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="the superuser lists every folder")
@pytest.mark.parametrize("ask, branch, status", [
    pytest.param(lambda world: when_a_handoff_is_staged(world, ALPHA), ALPHA, "stage_ok", id="handoff"),
    pytest.param(lambda world: when_st_arc(world, "adopt", "gamma", "--key", "ZZ"), "other", "committed", id="adopt"),
])
def test_another_arcs_folder_that_cannot_be_listed_stops_no_command(tmp_path, engine, ask, branch, status):
    """With nothing seen in it the command goes on as before this check, which alone lists that folder."""
    world = given_a_project(tmp_path, engine, EXTERNAL, on=branch)
    unlisted = world.root / "arcs" / BETA / "sessions"
    unlisted.chmod(0o000)
    try:
        answer = ask(world)
    finally:
        unlisted.chmod(0o755)

    it_said_nothing(world, answer, status=status)


@pytest.mark.parametrize("layout, ask", [
    pytest.param(EXTERNAL, lambda world: when_a_handoff_is_staged(world, ALPHA), id="handoff-external"),
    pytest.param(IN_REPO, lambda world: when_a_handoff_is_staged(world, ALPHA), id="handoff-in-repo"),
    pytest.param(IN_REPO, lambda world: when_st_arc(world, "close", ALPHA), id="close"),
    pytest.param(EXTERNAL, lambda world: when_st_arc(world, "bind", ALPHA), id="bind"),
    pytest.param(EXTERNAL, lambda world: when_st_resume(world, ALPHA), id="summary-external"),
    pytest.param(IN_REPO, lambda world: when_st_resume(world, ALPHA), id="summary-in-repo"),
    pytest.param(IN_REPO, lambda world: when_st_resume(world, "--region", "arc-status", "--arc", BETA), id="region"),
])
def test_looking_for_copies_costs_one_git_process_and_only_where_a_name_matches(tmp_path, engine, layout, ask):
    """The same command over a `notes.md` and over THREE copies: the second runs the first's processes and one more."""
    logs = []
    for files in ((UNRELATED,), (BETA_COPY, "arcs/beta/context (1).md", BETA_RECORD_COPY)):
        base = tmp_path / str(len(logs))
        base.mkdir()
        world = given_a_project(base, engine, layout)
        given_the_files(world, *files)
        logs.append(given_git_logs_every_process(world))
        ask(world)

    without, with_copies = (log.read_text(encoding="utf-8").splitlines() for log in logs)
    assert ASKED_GIT_WHAT_IT_TRACKS not in without
    assert sorted(with_copies) == sorted([*without, ASKED_GIT_WHAT_IT_TRACKS])


def test_an_abort_and_a_list_ask_nothing_about_copies(tmp_path, engine):
    """Neither writes a tracking file."""
    world = given_a_project(tmp_path, engine, IN_REPO)
    staged = when_a_handoff_is_staged(world, ALPHA)
    given_the_files(world, SHARED_COPY)
    log = given_git_logs_every_process(world)

    aborted = world.run("st-handoff", "--abort", staged.result["handle"])
    listed = when_st_arc(world, "list")

    assert (aborted.rc, aborted.result["status"], listed.rc) == (0, "aborted", 0), (aborted, listed)
    assert ASKED_GIT_WHAT_IT_TRACKS not in log.read_text(encoding="utf-8").splitlines()


REGISTRY_V1 = """\
version: 1
roles:
  status: {file: .claude/context.md, locator: {type: ref_block, key: status}, write_mode: replace}
"""


def test_under_register_schema_1_nothing_is_looked_for(tmp_path, engine):
    """AB-D25 (3): the check is schema 2's."""
    world = given_a_project(tmp_path, engine, IN_REPO, on=MAIN)
    (world.root / "handoff" / "registry.yaml").write_text(REGISTRY_V1, encoding="utf-8")
    given_the_files(world, SHARED_COPY)
    log = given_git_logs_every_process(world)

    summary = when_st_resume(world)
    fetched = when_st_resume(world, "--region", "status")

    it_printed(world, summary, FIRST_STEP)
    assert fetched.rc == 0 and fetched.out.endswith("\nshared status\n"), fetched
    assert ASKED_GIT_WHAT_IT_TRACKS not in log.read_text(encoding="utf-8").splitlines()
