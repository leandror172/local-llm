"""The schema-2 handoff against an EXTERNAL tracking store (session-arcs step 3.4, slice A; ARC-D2,
ARC-D9, ARC-D16, AB-D19 (5), AB-D23, AB-D25).

Under a tracking root outside the project (`Roots.is_external`) `st-handoff` asks TWO repositories:

| call                                         | asks        |
|----------------------------------------------|-------------|
| the branch / detached-HEAD guards            | the PROJECT |
| HEAD for an arc's `last_handoff_head`        | the PROJECT |
| AB-D23 (the arc moved on elsewhere)          | not asked   |
| the clean-tree precondition                  | the STORE   |
| `add`, `commit`, the rollback                | the STORE   |
| the run's trailer (a promote repeated)       | the STORE   |

Every wrong choice has a test that fails: a store on `main` while the project is on `alpha` (and the
other way round) for the branch; a project HEAD that is not the store's for `last_handoff_head`; a
promote repeated after a crash for the trailer; the precondition's own words for the clean check.

The store is made by the REAL `st-tracking init --external` through its launcher (`conftest.st_engine`),
in a folder whose path has spaces, with `HOME` and `LOCALAPPDATA` redirected into `tmp_path` — its git
data lands there; the real home's `~/.local/share/session-tracking` is WATCHED, never cleaned. The
register, the shared files and the arc `alpha` (key `ZA`, bound to the project branch `alpha`) are
written by the test and committed IN THE STORE. Every world is built inside the test body, never in a
fixture: the mutation tool reads FAILED lines only. Payload files live outside both repositories.
Run directories of an external root live in the clone's git folder (AB-D25 (2)).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged
per test:** the handoff STORIES vary an input sequence (stage → promote → promote again …) and read as
`given_… / when_… / then_…`; the REFUSALS are a state → verdict family (builder nouns + one verdict
verb, no `when_`); the adapter and AB-D23 pins are structural one-offs, left imperative and marked as
the boundary. The `when_` verbs snapshot both repositories just before they act, so a `then_` about
"untouched" or "as before" needs no snapshot passed in (rule 2: the convention lives in the verb).
Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest

from sessiontracking.arc import ArcMeta, dump_arc, load_arc
from sessiontracking.handoff import cli as handoff_cli
from sessiontracking.handoff import runlog, schema2
from sessiontracking.register.registry_io import load_register
from sessiontracking.roots import FROM_GIT_CONFIG, RootError, Roots

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTRY = """\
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
  done:
    scope: shared
    file: tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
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
  arc-done:
    scope: arc
    file: arcs/{arc}/tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
"""
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"
TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 Foo\n<!-- /ref:backlog -->\n"
ARC_CONTEXT = "# alpha\n\n<!-- arc:status -->\nold arc status\n<!-- /arc:status -->\n"
ARC_TASKS = "# alpha tasks\n\n<!-- arc:backlog -->\n- [ ] ZA-1 First\n<!-- /arc:backlog -->\n"
PROJECT, ALPHA, KEY = "proj", "alpha", "ZA"
MAIN = "main"
#: A handoff that names no arc.
NO_ARC = None
#: The project branch the arc is bound to, and the STORE's own branch — two names for two repositories.
ARC_BRANCH, STORE_BRANCH = ALPHA, MAIN
#: A branch of the project no arc is bound to.
SIDE_BRANCH = "side"
#: The first entry each kind of handoff mints; an amend repeats the newest entry's handle.
FIRST_NO_ARC_ENTRY, FIRST_ALPHA_ENTRY = "s1", "ZA#1"
#: What an amend's commit says where a handoff's says its title.
AMEND_TITLE = "amend"
SUBJECT = "chore(session-handoff): session "
TRAILER = "Handoff-Run"
#: Where the run directories of an external root live, below the clone's git common dir (AB-D25 (2)).
CLONE_RUNS = Path("session-tracking") / "handoff-runs"
#: Where an in-repo root keeps them, below the tracking root.
IN_REPO_RUNS = Path("local") / "handoff-runs"
#: The JSON statuses, and the exit status each comes with.
ERROR, BRANCH_ERROR, FAILED, COMMITTED, ABORTED = "error", "branch_error", "failed", "committed", "aborted"
EXIT_OF = {ERROR: 2, BRANCH_ERROR: 1, FAILED: 1, COMMITTED: 0, ABORTED: 0}
HAND_EDIT = "a hand edit, not committed\n"

# The refusals' own words.
WRONG_BRANCH = f"arc '{ALPHA}' is bound to branch '{ALPHA}', and this checkout is on '{MAIN}'"
DETACHED = "this worktree has no branch (a detached HEAD)"
UNCOMMITTED = "precondition: tracking files have uncommitted changes"
APPLY_FAILED = "apply/commit failed"
ROLLBACK_FAILED = "ROLLBACK FAILED"
STALE_POINTER = "so the pointer is stale"
MOVED_FOLDER = "If the folder moved, `st-tracking init --external <new path>` adopts it at its new place"
HISTORY_MISSING = "tracking history missing at"
NOT_A_STORE = "cannot be used: it is a non-empty folder that is no tracking store."
DETACHED_STORE = "has no branch checked out (a detached HEAD)"
NOT_IN_A_CLONE = "not inside a git work tree"
# Round 2: a pointer set BY HAND at git data that is not a store's own, or at another work tree's folder.
LINKED_ELSEWHERE = "is a linked work tree of the repository whose git data is at"
OWN_WORK_TREE_SET = "its git data names a work tree of its own (core.worktree = "
SET_UP_BY_HAND = "a repository set up by hand"
WOULD_COMMIT_THERE = "a commit of the tracking files would go into that repository"
ANOTHER_WORK_TREE = "another work tree of this repository"
ONE_SHARED_PATH = "a configured in-repo root is one absolute path that every work tree shares"
RUN_IT_THERE = "run the command there, or unset"


# ---- the real home is watched, never cleaned (as tests/test_tracking_init.py) -----------------------

_REAL_DATA = Path(os.path.expanduser("~")) / ".local" / "share" / "session-tracking"


def _listing(path: Path):
    return sorted(p.name for p in path.iterdir()) if path.is_dir() else None


@pytest.fixture(autouse=True)
def _the_real_home_is_untouched():
    before = (_REAL_DATA.exists(), _listing(_REAL_DATA))
    yield
    after = (_REAL_DATA.exists(), _listing(_REAL_DATA))
    assert after == before, f"a run wrote into the REAL {_REAL_DATA} — inspect it; nothing was removed"


@pytest.fixture
def engine(st_engine) -> Path:
    return st_engine


# ---- the world: wiring every verb below hides --------------------------------------------------------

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


def _payload(title: str, sections: str = "", outside: bool = False) -> str:
    """A schema-2 payload; ``outside`` an arc, the entry is the only place a Next lives."""
    nxt = "### next\n- go on\n\n" if outside else ""
    return (f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\n{title}.\n\n"
            f"### what_was_done\n- worked\n\n{nxt}{sections}")


@dataclass(frozen=True)
class Outcome:
    """What one `st-handoff` call answered."""
    rc: int
    result: dict


class World:
    """A scratch project (`work/proj`, on `main`, with a branch `alpha`) and its external store — or,
    with ``in_repo``, a tracking root INSIDE the project (`work/proj/.tracking`), the control."""

    def __init__(self, tmp_path: Path, engine: Path, *, in_repo: bool = False):
        self.base = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.project = tmp_path / "work" / PROJECT
        self.payload = tmp_path / "payloads" / "pending.md"
        self.before = None
        self._new_project()
        if in_repo:
            self.store, self.git_data = self.project / ".tracking", None
            self.git("config", "--local", "sessiontracking.root", str(self.store))
            self._seed(self.project, prefix=".tracking/")
        else:
            self.store = tmp_path / "OneDrive - Corp" / "agent-tracking" / PROJECT
            self.git_data = Path(self._init_store()["git_data"])
            self._seed(self.store)
        self.git("branch", ARC_BRANCH)   # after the seed: an in-repo arc's folder is on its branch

    # -- git, and the commands --
    def run(self, *command: str, cwd: Path = None) -> subprocess.CompletedProcess:
        cwd = Path(cwd or self.project)
        assert cwd.resolve().is_relative_to(self.base.resolve()), cwd   # never a real repository
        return subprocess.run(list(command), cwd=cwd, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout.strip()

    def in_store(self, *args: str) -> str:
        return self.git(*args, cwd=self.store)

    def command(self, *argv: str, cwd: Path = None) -> Outcome:
        done = self.run(*argv, cwd=cwd)
        try:
            return Outcome(done.returncode, json.loads(done.stdout))
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")

    def _new_project(self) -> None:
        self.project.mkdir(parents=True)
        self.git("init", "-q", "-b", MAIN)
        _write(self.project / "code.txt", "0\n")
        self.git("add", "code.txt")
        self.git("commit", "-q", "-m", "init")

    def _init_store(self) -> dict:
        made = self.command("st-tracking", "init", "--external", str(self.store))
        assert (made.rc, made.result["status"]) == (0, "created"), made
        return made.result

    def _seed(self, repo_top: Path, prefix: str = "") -> None:
        """The register, the shared files and the arc `alpha`, committed in ``repo_top``."""
        files = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT, "tasks.md": TASKS,
                 f"arcs/{ALPHA}/arc.yaml": dump_arc(ArcMeta(key=KEY, status="open", branch=ARC_BRANCH,
                                                             created=date(2026, 12, 1))),
                 f"arcs/{ALPHA}/context.md": ARC_CONTEXT, f"arcs/{ALPHA}/tasks.md": ARC_TASKS}
        for rel, text in files.items():
            _write(self.store / rel, text)
        self.git("add", *(prefix + rel for rel in files), cwd=repo_top)
        self.git("commit", "-q", "-m", "tracking files", cwd=repo_top)

    # -- the handoff's inputs --
    def base_of(self, role: str, arc: str = NO_ARC, cwd: Path = None) -> str:
        fetched = self.run("st-resume", "--region", role, *(["--arc", arc] if arc else []), cwd=cwd)
        assert fetched.returncode == 0, fetched.stdout + fetched.stderr
        return fetched.stdout.splitlines()[0][len("base: "):]

    def write_payload(self, title: str, *, arc: str = NO_ARC, cwd: Path = None) -> None:
        """A handoff replacing the arc's status (with ``arc``) or the shared status, its base fetched
        through `st-resume --region` now — so the payload can be written BEFORE the store breaks."""
        if arc:
            text = _payload(title, f"## role: arc-status base: {self.base_of('arc-status', arc, cwd)}\n{title}\n")
        else:
            text = _payload(title, f"## role: current-status base: {self.base_of('current-status', cwd=cwd)}\n"
                                   f"{title}\n", outside=True)
        _write(self.payload, text)

    def write_amend(self, task: str) -> None:
        _write(self.payload, f"---\n---\n## role: arc-backlog\n- [ ] ZA-2 {task}\n")

    def stage(self, *, arc: str = NO_ARC, cwd: Path = None, amend: bool = False) -> Outcome:
        flags = [*(["--arc", arc] if arc else []), *(["--amend"] if amend else [])]
        return self.command("st-handoff", "--payload", str(self.payload), *flags, cwd=cwd)

    def promote(self, handle: str, cwd: Path = None) -> Outcome:
        return self.command("st-handoff", "--id", handle, cwd=cwd)

    # -- what is there --
    def head(self, cwd: Path = None) -> str:
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def clone_runs(self) -> Path:
        return self.project / ".git" / CLONE_RUNS

    def every_run_dir(self) -> list:
        """Every run directory anywhere this test could have put one."""
        folders = [self.clone_runs(), self.store / IN_REPO_RUNS, self.project / ".claude" / IN_REPO_RUNS]
        return sorted(p for folder in folders if folder.is_dir() for p in folder.iterdir())

    def project_state(self) -> tuple:
        return self.git("log", "--format=%H"), self.git("status", "--porcelain", "--untracked-files=all")

    def store_state(self) -> tuple:
        return self.in_store("log", "--format=%H"), self.in_store("status", "--porcelain", "--untracked-files=all")

    def snapshot(self) -> None:
        """Both repositories as they are, for the `then_`s that say "untouched" / "as before"."""
        self.before = (self.project_state(), self.store_state())


# ---- given: the world before the action under test ----------------------------------------------------

def given_a_project_with_an_external_store(tmp_path: Path, engine: Path) -> World:
    return World(tmp_path, engine)


def given_a_project_tracking_in_repo(tmp_path: Path, engine: Path) -> World:
    """The control: the tracking root is `<project>/.tracking`, the project's own repository."""
    return World(tmp_path, engine, in_repo=True)


def given_the_project_on(world: World, branch: str) -> None:
    world.git("switch", "-q", branch)


def given_the_project_detached(world: World) -> None:
    world.git("switch", "-q", "--detach")


def given_the_store_on(world: World, branch: str) -> None:
    world.in_store("switch", "-q", "-c", branch)


def given_project_work(world: World, *messages: str) -> None:
    """One project commit per message, in order."""
    for message in messages:
        _write(world.project / "work.txt", f"{message}\n")
        world.git("add", "work.txt")
        world.git("commit", "-q", "-m", message)


def given_a_linked_worktree(world: World, *, on: str, new_branch: bool = False) -> Path:
    tree = world.base / "work" / f"{PROJECT}-{on}"
    world.git("worktree", "add", "-q", *(["-b", on, str(tree)] if new_branch else [str(tree), on]))
    return tree


def given_a_handoff_already_made(world: World, title: str, *, arc: str = NO_ARC, from_: Path = None) -> dict:
    return when_handed_off(world, title, arc=arc, from_=from_)


def given_a_staged_run(world: World, title: str, *, arc: str = NO_ARC, from_: Path = None) -> dict:
    world.write_payload(title, arc=arc, cwd=from_)
    staged = world.stage(arc=arc, cwd=from_)
    assert (staged.rc, staged.result["status"]) == (0, "stage_ok"), staged
    return staged.result


def given_a_crash_after_its_commit(done: dict) -> None:
    """The store's commit landed; the run directory was never renamed."""
    Path(done["run_dir"]).rename(done["run_dir"][:-len("-success")] + "-pending")


def given_a_hand_edit_in_the_store(world: World) -> Path:
    context = world.store / "context.md"
    _write(context, CONTEXT + HAND_EDIT)
    return context


def given_a_store_that_rejects_commits(world: World) -> None:
    """A `pre-commit` hook in the STORE's git data — the realistic way its `git commit` fails."""
    hook = world.git_data / "hooks" / "pre-commit"
    _write(hook, "#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)


# ---- when: the action under test (each snapshots both repositories first) ---------------------------

def when_handed_off(world: World, title: str, *, arc: str = NO_ARC, from_: Path = None) -> dict:
    """Stage and promote one handoff from ``from_`` (default: the main checkout); both must succeed."""
    world.write_payload(title, arc=arc, cwd=from_)
    world.snapshot()
    staged = world.stage(arc=arc, cwd=from_)
    assert (staged.rc, staged.result["status"]) == (0, "stage_ok"), staged
    done = world.promote(staged.result["handle"], cwd=from_)
    assert (done.rc, done.result["status"]) == (0, COMMITTED), done
    return done.result


def when_amended(world: World, task: str, *, arc: str) -> dict:
    """Stage and promote an amend filing ``task`` to the arc's own list; both must succeed."""
    world.write_amend(task)
    world.snapshot()
    staged = world.stage(arc=arc, amend=True)
    assert (staged.rc, staged.result["status"]) == (0, "stage_ok"), staged
    done = world.promote(staged.result["handle"])
    assert (done.rc, done.result["status"]) == (0, COMMITTED), done
    return done.result


def when_promoted(world: World, run: dict, *, from_: Path = None) -> Outcome:
    world.snapshot()
    return world.promote(run["handle"], cwd=from_)


def when_aborted(world: World, run: dict) -> Outcome:
    world.snapshot()
    return world.command("st-handoff", "--abort", run["handle"])


def when_harvested(world: World, arc: str) -> list:
    harvested = world.run("st-harvest", "--arc", arc)
    assert harvested.returncode == 0, harvested.stderr
    return harvested.stdout.splitlines()


# ---- then: what must hold afterwards --------------------------------------------------------------------

def then_it_committed_as(outcome: Outcome, entry: str) -> None:
    assert (outcome.rc, outcome.result["status"], outcome.result["entry"]) == (0, COMMITTED, entry), outcome


def then_it_answered(outcome: Outcome, status: str, saying: str) -> None:
    """The exact status, its exit code, and the refusal's own words."""
    assert (outcome.rc, outcome.result["status"]) == (EXIT_OF[status], status), outcome
    assert saying in outcome.result["reason"], outcome.result["reason"]


def then_the_store_committed(world: World, done: dict, *, entry: str, title: str) -> None:
    """ONE new commit in the store, subject and trailer as under an in-repo root, nothing left over,
    and nothing under the store's `local/`."""
    assert world.in_store("log", "-1", "--format=%s") == f"{SUBJECT}{entry} — {title}"
    assert world.in_store("log", "-1", f"--format=%(trailers:key={TRAILER},valueonly)") == done["handle"]
    assert world.in_store("rev-list", "--count", f"{world.before[1][0].splitlines()[0]}..HEAD") == "1"
    assert world.in_store("status", "--porcelain", "--untracked-files=all") == ""
    assert not (world.store / "local").exists(), "something was written under the store's local/"


def then_the_project_was_not_touched(world: World) -> None:
    """No commit, no file, nothing staged in the project since the action began."""
    assert world.project_state() == world.before[0], "the project changed"


def then_the_store_is_exactly_as_before(world: World) -> None:
    """The store's history and work tree as they were: no commit, nothing modified, staged or left."""
    assert world.store_state() == world.before[1], "the store moved"


def then_the_run_lives_in_the_clones_git_folder(world: World, result: dict) -> None:
    assert Path(result["run_dir"]).parent == world.clone_runs()


def then_the_arc_records_the_projects_head(world: World, *, of: Path = None) -> None:
    """`last_handoff_head` is the PROJECT's HEAD (of the checkout ``of``) — never the store's."""
    recorded = load_arc(world.store / "arcs" / ALPHA / "arc.yaml").last_handoff_head
    assert recorded == world.head(cwd=of) and recorded != world.head(cwd=world.store)


def then_the_project_committed(world: World, done: dict, *, entry: str, title: str) -> None:
    """The in-repo control: ONE new commit in the PROJECT, subject and trailer as in the store."""
    assert world.git("log", "-1", "--format=%s") == f"{SUBJECT}{entry} — {title}"
    assert world.git("log", "-1", f"--format=%(trailers:key={TRAILER},valueonly)") == done["handle"]
    assert world.git("rev-parse", "HEAD~1") == world.before[0][0].splitlines()[0]


def then_the_arc_records_the_head_the_handoff_committed_on(world: World) -> None:
    """In-repo there is one repository: `last_handoff_head` is the HEAD the handoff commit sits on."""
    recorded = load_arc(world.store / "arcs" / ALPHA / "arc.yaml").last_handoff_head
    assert recorded == world.git("rev-parse", "HEAD~1")


def then_the_run_lives_under_the_tracking_root(world: World, result: dict) -> None:
    """An in-repo root keeps its runs under itself — and nothing goes to the clone's git folder."""
    assert Path(result["run_dir"]).parent == world.store / IN_REPO_RUNS
    assert not world.clone_runs().exists()


def then_the_run_waits(world: World, run: dict) -> None:
    """The staged run is the only run directory anywhere, still under its staged (-pending) name."""
    assert [p.name for p in world.every_run_dir()] == [Path(run["run_dir"]).name]


# ---- the refusal family: builder nouns and one verdict -------------------------------------------------

def a_world_ready_to_hand_off_alpha(tmp_path: Path, engine: Path) -> World:
    """An external store, the project on the arc's branch, the arc's payload written (base fetched)."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, ARC_BRANCH)
    world.write_payload("Refused", arc=ALPHA)
    return world


def staging(world: World, *, arc: str = ALPHA, from_: Path = None) -> Outcome:
    return world.stage(arc=arc, cwd=from_)


def promoting(world: World, run: dict) -> Outcome:
    return world.promote(run["handle"])


def refuses_before_staging(world: World, outcome: Outcome, *, with_status: str, saying_each: tuple) -> None:
    """THE verdict of a stage refusal: the exact status, every word of the refusal, no run directory
    anywhere, and the author's payload file still there."""
    assert (outcome.rc, outcome.result["status"]) == (EXIT_OF[with_status], with_status), outcome
    assert all(word in outcome.result["reason"] for word in saying_each), outcome.result["reason"]
    assert world.every_run_dir() == [] and world.payload.exists()


def refuses_and_the_run_waits(world: World, outcome: Outcome, run: dict, *, with_status: str,
                              saying_each: tuple) -> None:
    """THE verdict of a promote refusal: the exact status, every word, the run still -pending."""
    assert (outcome.rc, outcome.result["status"]) == (EXIT_OF[with_status], with_status), outcome
    assert all(word in outcome.result["reason"] for word in saying_each), outcome.result["reason"]
    then_the_run_waits(world, run)


def a_store_whose_folder_is_gone(world: World) -> World:
    world.store.rename(world.store.with_name("moved away"))
    return world


def a_store_whose_git_data_is_gone(world: World) -> World:
    world.git_data.rename(world.git_data.with_name("moved-aside.git"))
    return world


def a_pointer_at_a_folder_that_is_no_store(world: World) -> World:
    """The pointer names a copy of the files with no `.git` — no store."""
    other = world.base / "plain copy"
    shutil.copytree(world.store, other, ignore=shutil.ignore_patterns(".git"))
    world.git("config", "--local", "sessiontracking.root", str(other))
    world.store = other
    return world


def a_store_on_a_detached_head(world: World) -> World:
    world.in_store("switch", "-q", "--detach")
    return world


UNUSABLE_STORES = {
    "folder-gone": (a_store_whose_folder_is_gone, (STALE_POINTER, MOVED_FOLDER, FROM_GIT_CONFIG)),
    "git-data-gone": (a_store_whose_git_data_is_gone, (HISTORY_MISSING,)),
    "not-a-store": (a_pointer_at_a_folder_that_is_no_store, (NOT_A_STORE, FROM_GIT_CONFIG)),
    "store-detached": (a_store_on_a_detached_head, (DETACHED_STORE,)),
}


# ---- the handoff lands in the store ---------------------------------------------------------------------

def test_a_no_arc_handoff_commits_in_the_store_and_leaves_the_project_untouched(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)

    done = when_handed_off(world, "Outside any arc")

    assert done["entry"] == FIRST_NO_ARC_ENTRY
    then_the_store_committed(world, done, entry=FIRST_NO_ARC_ENTRY, title="Outside any arc")
    then_the_run_lives_in_the_clones_git_folder(world, done)
    then_the_project_was_not_touched(world)
    assert not world.payload.exists()                     # consumed by the stage, as in-repo


def test_an_arc_handoff_records_the_projects_head_not_the_stores(tmp_path, engine):
    """The project is on the arc's branch `alpha`; the store stays on its own `main`. Read from the
    store, the branch guard would refuse — and HEAD would name a store commit."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, ARC_BRANCH)
    given_project_work(world, "Initial commit")

    done = when_handed_off(world, "First arc handoff", arc=ALPHA)

    assert done["entry"] == FIRST_ALPHA_ENTRY
    then_the_arc_records_the_projects_head(world)
    then_the_store_committed(world, done, entry=FIRST_ALPHA_ENTRY, title="First arc handoff")
    then_the_project_was_not_touched(world)


def test_harvest_lists_exactly_the_project_commits_made_after_the_handoff(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, ARC_BRANCH)
    given_a_handoff_already_made(world, "Before the work", arc=ALPHA)
    given_project_work(world, "first after", "second after")

    harvested = when_harvested(world, ALPHA)

    assert harvested == ["second after", "first after"]


# ---- the branch guards read the PROJECT ----------------------------------------------------------------

def test_an_arc_handoff_on_the_projects_main_is_refused_though_the_store_sits_on_the_arcs_branch(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    world.write_payload("Wrong branch", arc=ALPHA)
    given_the_store_on(world, ARC_BRANCH)                     # read from the store, it would pass

    refuses_before_staging(world, staging(world), with_status=BRANCH_ERROR, saying_each=(WRONG_BRANCH,))


@pytest.mark.parametrize("arc", [ALPHA, NO_ARC], ids=["arc", "no-arc"])
def test_a_detached_project_head_is_refused(tmp_path, engine, arc):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    world.write_payload("Detached", arc=arc)
    given_the_project_detached(world)

    refuses_before_staging(world, staging(world, arc=arc), with_status=BRANCH_ERROR, saying_each=(DETACHED,))


# ---- a promote repeated; a refusal before writing; a rollback ------------------------------------------

def test_a_promote_repeated_after_a_crash_answers_committed_and_makes_no_second_commit(tmp_path, engine):
    """Looked for in the PROJECT, the run's commit is not found and the promote mints ZA#2."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, ARC_BRANCH)
    done = given_a_handoff_already_made(world, "Crashed after commit", arc=ALPHA)
    given_a_crash_after_its_commit(done)

    outcome = when_promoted(world, done)

    then_it_committed_as(outcome, FIRST_ALPHA_ENTRY)
    assert outcome.result["run_dir"].endswith("-success")
    then_the_store_is_exactly_as_before(world)


def test_a_dirty_tracking_file_in_the_store_is_refused_before_anything_is_written(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    staged_run = given_a_staged_run(world, "Dirty store", arc=NO_ARC)
    edited_context = given_a_hand_edit_in_the_store(world)

    outcome = when_promoted(world, staged_run)

    then_it_answered(outcome, FAILED, saying=UNCOMMITTED)
    assert edited_context.read_text(encoding="utf-8").endswith(HAND_EDIT)
    then_the_store_is_exactly_as_before(world)
    then_the_project_was_not_touched(world)


def test_a_commit_the_store_rejects_rolls_the_store_back_to_head(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    staged_run = given_a_staged_run(world, "Rejected", arc=NO_ARC)
    given_a_store_that_rejects_commits(world)

    outcome = when_promoted(world, staged_run)

    then_it_answered(outcome, FAILED, saying=APPLY_FAILED)
    assert ROLLBACK_FAILED not in outcome.result["reason"]
    then_the_store_is_exactly_as_before(world)
    assert not (world.store / "sessions").exists()
    then_the_project_was_not_touched(world)


def test_an_amend_commits_in_the_store_too(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, ARC_BRANCH)
    given_a_handoff_already_made(world, "The handoff", arc=ALPHA)

    done = when_amended(world, "Forgotten task", arc=ALPHA)

    assert (done["entry"], done["amend"]) == (FIRST_ALPHA_ENTRY, True)
    then_the_store_committed(world, done, entry=FIRST_ALPHA_ENTRY, title=AMEND_TITLE)
    tasks_file = world.store / "arcs" / ALPHA / "tasks.md"
    assert "- [ ] ZA-2 Forgotten task" in tasks_file.read_text(encoding="utf-8")
    then_the_project_was_not_touched(world)


def test_an_external_run_is_aborted_in_the_clones_git_folder(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, ARC_BRANCH)
    staged_run = given_a_staged_run(world, "Abort this run", arc=ALPHA)

    outcome = when_aborted(world, staged_run)

    assert (outcome.rc, outcome.result["status"]) == (EXIT_OF[ABORTED], ABORTED), outcome
    assert outcome.result["run_dir"].endswith("-aborted")
    then_the_run_lives_in_the_clones_git_folder(world, outcome.result)
    assert [p.name for p in world.every_run_dir()] == [Path(outcome.result["run_dir"]).name]
    then_the_store_is_exactly_as_before(world)
    then_the_project_was_not_touched(world)


def test_a_promote_from_a_detached_project_head_is_refused_and_the_run_waits(tmp_path, engine):
    """The guards run again at promote, on the PROJECT: the store stays on its branch."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, ARC_BRANCH)
    staged_run = given_a_staged_run(world, "Refuse promote", arc=ALPHA)
    given_the_project_detached(world)

    outcome = when_promoted(world, staged_run)

    then_it_answered(outcome, BRANCH_ERROR, saying=DETACHED)
    then_the_run_waits(world, staged_run)
    then_the_store_is_exactly_as_before(world)
    then_the_project_was_not_touched(world)


# ---- a store that cannot be used is refused, at stage and at promote (4.3) ------------------------------

@pytest.mark.parametrize("unusable", list(UNUSABLE_STORES))
def test_an_unusable_store_is_refused_at_stage_and_nothing_is_staged(tmp_path, engine, unusable):
    a_store_that_is, saying = UNUSABLE_STORES[unusable]
    world = a_world_ready_to_hand_off_alpha(tmp_path, engine)

    refuses_before_staging(world, staging(a_store_that_is(world)), with_status=ERROR, saying_each=saying)


@pytest.mark.parametrize("unusable", list(UNUSABLE_STORES))
def test_an_unusable_store_is_refused_at_promote_and_the_run_waits(tmp_path, engine, unusable):
    a_store_that_is, saying = UNUSABLE_STORES[unusable]
    world = a_world_ready_to_hand_off_alpha(tmp_path, engine)
    run = given_a_staged_run(world, "Refused at promote", arc=ALPHA)

    refuses_and_the_run_waits(world, promoting(a_store_that_is(world), run), run, with_status=ERROR,
                              saying_each=saying)


# ---- round 2: a pointer set by hand at a folder that is not this clone's store ------------------------
# The same refusal family: builder nouns (the folder the pointer is set at) and one verdict.

def the_tracking_files_copied_into(world: World, folder: Path) -> Path:
    """The store's files (register, shared files, the arc) copied into ``folder`` — so that, pointed
    at, it LOOKS like a tracking root and the handoff would get as far as it can."""
    shutil.copytree(world.store, folder, ignore=shutil.ignore_patterns(".git", "local"), dirs_exist_ok=True)
    return folder


def another_repositorys_linked_worktree(world: World, *, unborn: bool) -> Path:
    """A linked work tree of a repository that is not the project — on a branch with no commit yet
    when ``unborn`` (its files then stay staged, as `git checkout --orphan` leaves them)."""
    other = world.base / "elsewhere" / "other"
    other.mkdir(parents=True)
    world.git("init", "-q", "-b", MAIN, cwd=other)
    _write(other / "theirs.txt", "theirs\n")
    world.git("add", "theirs.txt", cwd=other)
    world.git("commit", "-q", "-m", "theirs", cwd=other)
    tree = world.base / "elsewhere" / "other-wt"
    world.git("worktree", "add", "-q", str(tree), "-b", "wt", cwd=other)
    if unborn:
        world.git("checkout", "-q", "--orphan", "fresh", cwd=tree)
    return the_tracking_files_copied_into(world, tree)


def a_checkout_whose_git_data_names_its_work_tree(world: World) -> Path:
    """A repository set up by hand the way a submodule is: git data outside, `core.worktree` set."""
    folder, data = world.base / "handmade" / "checkout", world.base / "handmade" / "data.git"
    folder.mkdir(parents=True)
    world.git("init", "-q", "-b", MAIN, f"--separate-git-dir={data}", str(folder), cwd=folder)
    world.git("config", "core.worktree", str(folder), cwd=folder)
    _write(folder / "notes.md", "mine\n")
    world.git("add", "notes.md", cwd=folder)
    world.git("commit", "-q", "-m", "notes", cwd=folder)
    return the_tracking_files_copied_into(world, folder)


def a_folder_inside_the_main_checkout(world: World) -> Path:
    """A tracking folder INSIDE the project's main checkout, as an in-repo root would be."""
    return the_tracking_files_copied_into(world, world.project / ".tracking")


def a_pointer_set_by_hand_at(world: World, folder: Path) -> Path:
    """`git config sessiontracking.root <folder>` typed by hand — no `st-tracking init` asked."""
    world.git("config", "--local", "sessiontracking.root", str(folder))
    return folder


def the_state_of(world: World, checkout: Path) -> dict:
    """What another repository's checkout must still be after the refusal."""
    return {"log": world.git("log", "--format=%H %s", cwd=checkout) if world.run(
                "git", "rev-parse", "-q", "--verify", "HEAD", cwd=checkout).returncode == 0 else "",
            "status": world.git("status", "--porcelain", "--untracked-files=all", cwd=checkout),
            "dot_git": (checkout / ".git").read_bytes()}


def refuses_and_leaves_it_alone(world: World, outcome: Outcome, checkout: Path, before: dict, *,
                                saying_each: tuple) -> None:
    """THE verdict of a pointer at a folder that is not this clone's store: refused before staging,
    in its own words, and the folder's own repository exactly as it was."""
    refuses_before_staging(world, outcome, with_status=ERROR, saying_each=saying_each)
    assert the_state_of(world, checkout) == before


@pytest.mark.parametrize("unborn", [False, True], ids=["committed", "unborn"])
def test_a_pointer_at_another_repositorys_linked_worktree_is_refused_and_it_is_left_alone(tmp_path, engine, unborn):
    world = a_world_ready_to_hand_off_alpha(tmp_path, engine)
    tree = a_pointer_set_by_hand_at(world, another_repositorys_linked_worktree(world, unborn=unborn))
    before = the_state_of(world, tree)

    refuses_and_leaves_it_alone(world, staging(world), tree, before,
                                saying_each=(LINKED_ELSEWHERE, WOULD_COMMIT_THERE, FROM_GIT_CONFIG))


def test_a_pointer_at_a_checkout_whose_git_data_names_its_work_tree_is_refused_and_it_is_left_alone(tmp_path, engine):
    world = a_world_ready_to_hand_off_alpha(tmp_path, engine)
    checkout = a_pointer_set_by_hand_at(world, a_checkout_whose_git_data_names_its_work_tree(world))
    before = the_state_of(world, checkout)

    refuses_and_leaves_it_alone(world, staging(world), checkout, before,
                                saying_each=(f"{OWN_WORK_TREE_SET}{checkout})", SET_UP_BY_HAND, WOULD_COMMIT_THERE,
                                             FROM_GIT_CONFIG))


def test_a_root_inside_another_work_tree_of_the_clone_is_refused_with_where_to_run_instead(tmp_path, engine):
    """From a linked worktree, a configured root inside the MAIN checkout reads as outside this work
    tree — it is that checkout's in-repo root, and `st-tracking init --external` would refuse it."""
    world = a_world_ready_to_hand_off_alpha(tmp_path, engine)
    tree = given_a_linked_worktree(world, on=SIDE_BRANCH, new_branch=True)
    a_pointer_set_by_hand_at(world, a_folder_inside_the_main_checkout(world))

    refuses_before_staging(world, staging(world, arc=NO_ARC, from_=tree), with_status=ERROR,
                           saying_each=(ANOTHER_WORK_TREE, str(world.project), ONE_SHARED_PATH, RUN_IT_THERE,
                                        FROM_GIT_CONFIG))


# ---- linked worktrees: one place for every worktree's runs ---------------------------------------------

def test_a_linked_worktree_stages_and_promotes_into_the_one_clone_folder(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    worktree = given_a_linked_worktree(world, on=ARC_BRANCH)

    done = when_handed_off(world, "From the worktree", arc=ALPHA, from_=worktree)

    then_the_run_lives_in_the_clones_git_folder(world, done)
    then_the_arc_records_the_projects_head(world, of=worktree)
    then_the_store_committed(world, done, entry=FIRST_ALPHA_ENTRY, title="From the worktree")
    then_the_project_was_not_touched(world)


def test_a_run_staged_in_one_worktree_is_promoted_from_another(tmp_path, engine):
    """A no-arc run, staged in a linked worktree on a branch of its own (`alpha` carries the open arc),
    promoted from the main checkout on `main`: the branch guards run again there, and pass."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    worktree = given_a_linked_worktree(world, on=SIDE_BRANCH, new_branch=True)
    run = given_a_staged_run(world, "Staged on the side", from_=worktree)

    outcome = when_promoted(world, run)

    then_it_committed_as(outcome, FIRST_NO_ARC_ENTRY)
    then_the_run_lives_in_the_clones_git_folder(world, outcome.result)


# ---- the in-repo control: the same story, nothing moved ------------------------------------------------

def test_an_in_repo_root_still_commits_to_the_project_and_keeps_its_runs_under_the_root(tmp_path, engine):
    world = given_a_project_tracking_in_repo(tmp_path, engine)
    given_the_project_on(world, ARC_BRANCH)

    done = when_handed_off(world, "In the project", arc=ALPHA)

    then_the_arc_records_the_head_the_handoff_committed_on(world)
    then_the_run_lives_under_the_tracking_root(world, done)
    then_the_project_committed(world, done, entry=FIRST_ALPHA_ENTRY, title="In the project")


# ---- the two adapters (4.2) and AB-D23 (4.4), in-process ------------------------------------------------
# The boundary of the DSL (rule 3): structural pins of which object is asked — imperative on purpose.

def test_under_an_in_repo_root_the_store_adapter_is_the_project_adapter_itself(tmp_path):
    project = tmp_path / "proj"
    for tracking in (project / ".claude", project / ".tracking"):
        repos = handoff_cli.repositories(Roots(project, tracking))
        assert repos.store is repos.project


def test_under_an_external_root_the_store_adapter_runs_in_the_store(tmp_path):
    project, store = tmp_path / "proj", tmp_path / "OneDrive - Corp" / "proj"
    repos = handoff_cli.repositories(Roots(project, store))
    assert repos.store is not repos.project
    assert (repos.project.repo_root, repos.store.repo_root) == (str(project), str(store))


class _AnAdapterThatMustNotBeAsked:
    def __getattr__(self, name):
        raise AssertionError(f"the adapter was asked for {name}")


def _resolve_alpha(world: World, roots: Roots):
    register = load_register(roots.registry, schemas=(2,))
    return schema2.resolve(roots, register, ALPHA, ARC_BRANCH, git=_AnAdapterThatMustNotBeAsked())


def test_ab_d23_is_not_asked_under_an_external_root(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    target = _resolve_alpha(world, Roots(world.project, world.store))
    assert target.arc == ALPHA


def test_ab_d23_is_still_asked_under_an_in_repo_root(tmp_path, engine):
    world = given_a_project_tracking_in_repo(tmp_path, engine)
    with pytest.raises(AssertionError, match="the adapter was asked"):
        _resolve_alpha(world, Roots(world.project, world.store))


# ---- where a clone's run directories are (4.5) ----------------------------------------------------------
# A pure function of the roots: each claim is one verdict line, no `when_` (the document's § 5).

def test_an_external_roots_runs_go_to_the_clones_git_folder_and_an_in_repo_roots_stay_under_it(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    assert runlog.runs_folder(Roots(world.project, world.store)) == world.clone_runs()
    assert runlog.runs_folder(Roots(world.project, world.project / ".tracking")) == \
        world.project / ".tracking" / IN_REPO_RUNS


def test_every_worktree_of_a_clone_names_the_same_runs_folder(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    tree = given_a_linked_worktree(world, on=ARC_BRANCH)
    assert runlog.runs_folder(Roots(tree, world.store)) == world.clone_runs()


def test_an_external_root_outside_any_clone_is_refused_in_words(tmp_path):
    lone = tmp_path / "not a clone"
    lone.mkdir()
    with pytest.raises(RootError, match=NOT_IN_A_CLONE):
        runlog.runs_folder(Roots(lone, tmp_path / "store"))


def test_an_in_repo_root_runs_no_git_to_find_its_runs_folder(tmp_path, monkeypatch):
    def no_git(*args, **kwargs):
        raise AssertionError("git was run")
    monkeypatch.setattr(subprocess, "run", no_git)
    assert runlog.runs_folder(Roots.in_repo_default(tmp_path)) == tmp_path / ".claude" / IN_REPO_RUNS
