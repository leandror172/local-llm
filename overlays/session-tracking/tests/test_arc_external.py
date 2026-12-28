"""`st-arc` against an EXTERNAL tracking store (session-arcs step 3.4, slice B; ARC-D2, ARC-D9, ARC-D11,
ARC-D13, ARC-D16, AB-D22, AB-D23, AB-D25).

Under a tracking root outside the project (`Roots.is_external`) every `st-arc` subcommand asks TWO
repositories (`lifecycle.Checkout`: `project`, `store` — one object in-repo):

| call                                                                   | asks        |
|------------------------------------------------------------------------|-------------|
| create / switch / add a worktree / switch back / remove it / delete it | the PROJECT |
| the branch point (`commit_of`, `origin/HEAD`, a local branch ahead)    | the PROJECT |
| uncommitted changes in the way of an in-place start                    | the PROJECT |
| the current branch, the branches that exist                            | the PROJECT |
| HEAD as `last_handoff_head` (the branch point)                         | the PROJECT |
| is the arc committed, is a file clean                                  | the STORE   |
| stage, commit, unstage, restore                                        | the STORE   |
| HEAD after the commit — the `commit` the command reports               | the STORE   |
| arcs on refs (`scan_arcs`), AB-D23 (`news_elsewhere`)                  | not asked   |
| the `KEY-<number>` scan of tracked text                                | BOTH        |

Every wrong choice has a test that fails: the project on `alpha` while the store stays on `main`; a
project change in the way while the store is clean (and the other way round); `last_handoff_head`
against the store's HEAD; the `commit` reported against the project's; a key already spelled in the
store's task file, and one in the project's text; a store that rejects the commit, for the undo.

The store is made by the REAL `st-tracking init --external` through its launcher (`conftest.st_engine`),
in a folder whose path has spaces, with `HOME` and `LOCALAPPDATA` redirected into `tmp_path`; the real
home's `~/.local/share/session-tracking` is WATCHED, never cleaned. The project has a local bare remote
(`origin/HEAD` -> main). The register and the shared files are written by the test and committed IN THE
STORE. Every world is built inside the test body, never in a fixture: the mutation tool reads FAILED
lines only.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per
test:** the `st-arc` STORIES vary a command sequence and read `given_… / when_… / then_…`; the REFUSALS
are a state -> verdict family (builder nouns + one verdict, no `when_`); the adapter pins, the readers'
one decision, the two `check_new_arc` pins and the AB-D23 spies are structural one-offs, left imperative
and marked as the boundary.
The `when_` verbs snapshot both repositories just before they act, so a `then_` about "untouched" or
"as before" needs no snapshot passed in. Self-contained on purpose — the mutation tool copies one test
file plus conftest.py.
"""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from sessiontracking.arc import load_arc
from sessiontracking.arcs import elsewhere, keys, lifecycle
from sessiontracking.arcs.gitops import ArcGit
from sessiontracking.register.schema import Register
from sessiontracking.roots import Roots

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
PROJECT = "proj"
MAIN, FEATURE = "main", "feat/here"
#: Two arcs and their keys; a third key no arc and no text holds.
ALPHA, BETA, KEY_A, KEY_B, KEY_FREE = "alpha", "beta", "ZA", "ZB", "ZZ"
#: The arc's open task, as a handoff would file it in the arc's own task file.
OPEN_TASK = "- [ ] ZA-1 First\n"
ARC_BACKLOG_OPENS = "<!-- arc:backlog -->\n"
#: The scaffold `start` and `adopt` commit, below the store's top.
SCAFFOLD = [f"arcs/{ALPHA}/arc.yaml", f"arcs/{ALPHA}/context.md", f"arcs/{ALPHA}/tasks.md"]
SUBJECT = "chore(session-arc): "
#: The JSON statuses, and the exit status each comes with.
COMMITTED, OK, ERROR, KEY_ERROR, FAILED = "committed", "ok", "error", "key_error", "failed"
CHECKOUT_ERROR, ARC_ERROR, BRANCH_ERROR = "checkout_error", "arc_error", "branch_error"
EXIT_OF = {COMMITTED: 0, OK: 0, ERROR: 2, KEY_ERROR: 1, FAILED: 1, CHECKOUT_ERROR: 1, ARC_ERROR: 1, BRANCH_ERROR: 1}
#: The one place an arc is seen under an external root — its identity in the code — and the name it is PRINTED by.
WORKING_TREE = "working tree"
TRACKING_STORE = "tracking store"

# The refusals' and warnings' own words.
STALE_POINTER = "so the pointer is stale"
HISTORY_MISSING = "tracking history missing at"
NOT_A_STORE = "cannot be used: it is a non-empty folder that is no tracking store."
DETACHED_STORE = "has no branch checked out (a detached HEAD)"
KEY_IN_TEXT = "would mint ids those lines already spell"
IN_THE_STORE = "(in the tracking store)"
IN_THE_PROJECT = "(in the project)"
#: The whole list of a refusal whose ONE hit is the project's `docs/ids.md` — listed once, under its repository.
ONE_LINE_IN_THE_PROJECT = f"on 1 tracked line: docs/ids.md:1 {IN_THE_PROJECT} —"
PROJECT_DIRTY = "has uncommitted changes to tracked files"
REJECTED = "rejected by the fixture"
DEFAULT_BRANCH_WARNING = "is the remote's default branch"
UNMERGED = "holds commits this branch lacks"
BRANCH_EXISTS = "already exists — an arc starts on a new branch"
UNBORN = "has no commit yet"
#: An uncommitted change to a tracking file `bind` or `close` rewrites — the in-repo sentences, after the file's path.
BIND_REWRITES_IT = "has uncommitted changes — bind rewrites it and commits it alone. Commit or discard them first."
CLOSE_REWRITES_IT = "has uncommitted changes — close rewrites it and commits it. Commit or discard them first."
#: An arc the STORE has not committed (`bind`, `close`): what is true there, and what to do.
NO_RECORD_IN_THE_STORE = "has no committed record in the tracking store"
LIST_SHOWS_THE_ARCS = "`st-arc list` shows the arcs there are"
COMMIT_IT_IN_THE_STORE = "commit it in the store, then"
NO_PROJECT_BRANCH_WAS_READ = "No branch of the project holds tracking files under an external tracking root"
#: What git is asked about the store for a snapshot: its HEAD, every ref, its work tree and its index.
STORE_GIT_STATE = {"head": ("rev-parse", "HEAD"), "refs": ("for-each-ref", "--format=%(refname) %(objectname)"),
                   "status": ("status", "--porcelain", "--untracked-files=all"),
                   "staged": ("diff", "--cached"), "unstaged": ("diff",)}
#: Which branch the store has checked out — empty on a detached HEAD, where `symbolic-ref -q` exits 1: an answer.
STORE_BRANCH = ("symbolic-ref", "-q", "HEAD")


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


def _refs_of(git_state: dict) -> dict:
    """``{refname: commit}`` from a store's git state (its `refs` answer)."""
    return dict(line.split(" ", 1) for line in git_state["refs"].splitlines())


@dataclass(frozen=True)
class Outcome:
    """What one `st-arc` call answered."""
    rc: int
    result: dict


class World:
    """A scratch project (`work/proj`, on `main`, pushed to `work/remote.git`, `origin/HEAD` -> main) and
    its external store — or, with ``in_repo``, a tracking root INSIDE the project (`work/proj/.tracking`),
    the control."""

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
        self._publish()

    # -- git, and the commands --
    def run(self, *command: str, cwd: Path = None) -> subprocess.CompletedProcess:
        cwd = Path(cwd or self.project)
        assert cwd.resolve().is_relative_to(self.base.resolve()), cwd   # never a real repository
        return subprocess.run(list(command), cwd=cwd, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout.strip()

    def probe(self, *args: str, cwd: Path = None) -> str:
        """git's answer whatever its exit code — for a state that may have no HEAD."""
        return self.run("git", *args, cwd=cwd).stdout.strip()

    def in_store(self, *args: str) -> str:
        return self.git(*args, cwd=self.store)

    def command(self, *argv: str, cwd: Path = None) -> Outcome:
        done = self.run(*argv, cwd=cwd)
        try:
            return Outcome(done.returncode, json.loads(done.stdout))
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")

    def arc(self, *args: str, cwd: Path = None) -> Outcome:
        return self.command("st-arc", *args, cwd=cwd)

    def _new_project(self) -> None:
        self.project.mkdir(parents=True)
        self.git("init", "-q", "--bare", str(self.base / "work" / "remote.git"), cwd=self.base)
        self.git("init", "-q", "-b", MAIN)
        _write(self.project / "code.txt", "0\n")
        _write(self.project / "docs" / "notes.md", "Plain notes, no ids.\n")
        self.git("add", "code.txt", "docs/notes.md")
        self.git("commit", "-q", "-m", "init")

    def _init_store(self) -> dict:
        made = self.command("st-tracking", "init", "--external", str(self.store))
        assert (made.rc, made.result["status"]) == (0, "created"), made
        return made.result

    def _seed(self, repo_top: Path, prefix: str = "") -> None:
        """The register and the shared files, committed in ``repo_top``."""
        files = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT, "tasks.md": TASKS}
        for rel, text in files.items():
            _write(self.store / rel, text)
        self.git("add", *(prefix + rel for rel in files), cwd=repo_top)
        self.git("commit", "-q", "-m", "tracking files", cwd=repo_top)

    def _publish(self) -> None:
        """`main` pushed, `origin/HEAD` -> main: the default branch point of `st-arc start`."""
        self.git("remote", "add", "origin", str(self.base / "work" / "remote.git"))
        self.git("push", "-q", "origin", MAIN)
        self.git("remote", "set-head", "origin", MAIN)

    # -- what is there --
    def head(self, cwd: Path = None) -> str:
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def arc_meta(self, name: str = ALPHA):
        return load_arc(self.store / "arcs" / name / "arc.yaml")

    def sibling(self, name: str = ALPHA) -> Path:
        """Where `start --worktree` puts the worktree by default: `../<repo-folder>-<arc>`."""
        return self.project.parent / f"{PROJECT}-{name}"

    def project_state(self) -> dict:
        """Everything a command must leave as it found it in the project — commits, branches,
        worktrees, where HEAD is, and the work tree."""
        return {"commits": sorted(self.git("log", "--all", "--format=%H").split()),
                "branches": self.git("for-each-ref", "--format=%(refname) %(objectname)", "refs/heads"),
                "worktrees": self.git("worktree", "list", "--porcelain"),
                "on": self.probe("symbolic-ref", "-q", "HEAD"), "head": self.probe("rev-parse", "-q", "--verify", "HEAD"),
                "status": self.git("status", "--porcelain", "--untracked-files=all")}

    def project_work_trees(self) -> list:
        """Every work tree of the project — the main checkout and each worktree added — as git lists them."""
        listed = self.git("worktree", "list", "--porcelain").splitlines()
        return [Path(line[len("worktree "):]) for line in listed if line.startswith("worktree ")]

    def store_state(self) -> dict:
        """Everything a command must leave as it found it in the store: its files and folders as the disk
        has them, and its history, refs, branch, index and work tree as git reads them."""
        return {"on_disk": self.store_on_disk(), "git": self.store_git_state()}

    def store_on_disk(self):
        """Every file AND folder under the store as the disk has them (``None`` when the folder is gone).
        Folders count: git never shows an empty one, and one left behind makes a retried `start` of that
        arc refused as "already taken"."""
        if not self.store.is_dir():
            return None
        return sorted((p.relative_to(self.store).as_posix(), p.read_bytes() if p.is_file() else None)
                      for p in self.store.rglob("*"))

    def store_git_state(self):
        """`STORE_GIT_STATE` as git answers it in the store, and the branch it has checked out
        (`STORE_BRANCH`) — a stray commit, branch or staged file shows here and not on the disk. ``None``
        when git CANNOT read the store (its folder is gone, its git data is gone, or it is no repository):
        the disk is then all there is to compare."""
        if not self.store.is_dir():
            return None
        asked = {name: self.run("git", *args, cwd=self.store) for name, args in STORE_GIT_STATE.items()}
        if any(done.returncode != 0 for done in asked.values()):
            return None
        return {**{name: done.stdout for name, done in asked.items()}, "on": self.probe(*STORE_BRANCH, cwd=self.store)}

    def snapshot(self) -> None:
        """Both repositories as they are — THE one shape of `before`, for every `then_` and verdict that
        says "untouched" / "as before": `(project_state, store_state)`."""
        self.before = (self.project_state(), self.store_state())


# ---- given: the world before the action under test ----------------------------------------------------

def given_a_project_with_an_external_store(tmp_path: Path, engine: Path) -> World:
    return World(tmp_path, engine)


def given_a_project_tracking_in_repo(tmp_path: Path, engine: Path) -> World:
    """The control: the tracking root is `<project>/.tracking`, the project's own repository."""
    return World(tmp_path, engine, in_repo=True)


def given_the_project_on(world: World, branch: str, *, new: bool = False) -> None:
    world.git("switch", "-q", *(["-c"] if new else []), branch)


def given_the_project_detached(world: World) -> None:
    world.git("switch", "-q", "--detach")


def given_project_work(world: World, *messages: str, cwd: Path = None) -> None:
    """One project commit per message, in order."""
    top = Path(cwd or world.project)
    for message in messages:
        _write(top / "work.txt", f"{message}\n")
        world.git("add", "work.txt", cwd=top)
        world.git("commit", "-q", "-m", message, cwd=top)


def given_an_arc_adopted(world: World, name: str = ALPHA, key: str = KEY_A) -> dict:
    """`st-arc adopt` on the project's current branch; it must succeed."""
    adopted = world.arc("adopt", name, "--key", key)
    assert (adopted.rc, adopted.result["status"]) == (0, COMMITTED), adopted
    return adopted.result


def given_an_open_task_filed_in_the_arc(world: World, name: str = ALPHA) -> None:
    """The arc's own task file holds one open task, committed in the store — as a handoff leaves it."""
    tasks = world.store / "arcs" / name / "tasks.md"
    _write(tasks, tasks.read_text(encoding="utf-8").replace(ARC_BACKLOG_OPENS, ARC_BACKLOG_OPENS + OPEN_TASK))
    world.in_store("commit", "-q", "-am", "a task filed")


def given_a_store_that_rejects_commits(world: World) -> None:
    """A `pre-commit` hook in the STORE's git data — the realistic way its `git commit` fails."""
    hook = world.git_data / "hooks" / "pre-commit"
    _write(hook, f"#!/bin/sh\necho '{REJECTED}' >&2\nexit 1\n")
    hook.chmod(0o755)


def given_an_uncommitted_change_in_the_project(world: World) -> None:
    _write(world.project / "code.txt", "edited, not committed\n")


def given_the_users_own_changes_in_the_store(world: World) -> None:
    """What a user may have under way in the store: one change STAGED, another not staged."""
    _write(world.store / "context.md", CONTEXT + "a hand edit, staged\n")
    world.in_store("add", "context.md")
    _write(world.store / "tasks.md", TASKS + "a hand edit, not staged\n")


def given_a_branch_only_the_project_has(world: World, branch: str) -> None:
    world.git("branch", branch)


def given_a_branch_only_the_store_has(world: World, branch: str) -> None:
    world.in_store("branch", branch)


def given_the_project_on_an_unborn_branch(world: World) -> None:
    """A branch with no commit yet (`git switch --orphan`): the project's HEAD names no commit."""
    world.git("switch", "-q", "--orphan", "unborn")


def given_the_root_named_by_the_environment(world: World) -> None:
    """`SESSION_TRACKING_ROOT` names the store, and git config no longer does."""
    world.git("config", "--local", "--unset", "sessiontracking.root")
    world.env["SESSION_TRACKING_ROOT"] = str(world.store)


def given_a_key_spelled_in_the_stores_task_file(world: World, key: str) -> None:
    """A `KEY-<number>` already filed in the store's shared task file, committed there."""
    _write(world.store / "tasks.md", TASKS.replace("- [ ] T-1 Foo\n", f"- [ ] T-1 Foo\n- [ ] {key}-3 Filed earlier\n"))
    world.in_store("commit", "-q", "-am", f"a {key} id filed")


def given_a_key_spelled_in_the_projects_text(world: World, key: str, *, on: str = None) -> None:
    """A `KEY-<number>` in the project's tracked docs, committed on ``on`` (default: the current branch)."""
    if on:
        world.git("switch", "-q", "-c", on)
    _write(world.project / "docs" / "ids.md", f"{key}-7 is an id the project already spells.\n")
    world.git("add", "docs/ids.md")
    world.git("commit", "-q", "-m", f"a {key} id")
    if on:
        world.git("switch", "-q", "-")


# ---- when: the action under test (each snapshots both repositories first) ---------------------------

def when_st_arc(world: World, *args: str, cwd: Path = None) -> Outcome:
    world.snapshot()
    return world.arc(*args, cwd=cwd)


def when_handed_off(world: World, title: str, *, arc: str) -> dict:
    """Stage and promote one arc handoff replacing the arc's status (base fetched with `st-resume`)."""
    fetched = world.run("st-resume", "--region", "arc-status", "--arc", arc)
    assert fetched.returncode == 0, fetched.stdout + fetched.stderr
    base = fetched.stdout.splitlines()[0][len("base: "):]
    _write(world.payload, f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\n{title}.\n\n"
                          f"### what_was_done\n- worked\n\n## role: arc-status base: {base}\n{title}\n")
    staged = world.command("st-handoff", "--payload", str(world.payload), "--arc", arc)
    assert (staged.rc, staged.result["status"]) == (0, "stage_ok"), staged
    done = world.command("st-handoff", "--id", staged.result["handle"])
    assert (done.rc, done.result["status"]) == (0, COMMITTED), done
    return done.result


def when_harvested(world: World, arc: str) -> list:
    harvested = world.run("st-harvest", "--arc", arc)
    assert harvested.returncode == 0, harvested.stderr
    return harvested.stdout.splitlines()


# ---- then: what must hold afterwards --------------------------------------------------------------------

def then_it_answered(outcome: Outcome, status: str, *, saying: str = "") -> None:
    """The exact status, its exit code, and — for a refusal — its own words."""
    assert (outcome.rc, outcome.result["status"]) == (EXIT_OF[status], status), outcome
    assert saying in outcome.result.get("reason", ""), outcome.result


def then_the_store_made_one_commit(world: World, outcome: Outcome, *, subject: str, files: list = None) -> None:
    """ONE new commit in the store — the `commit` the command reported, with ``subject`` (and exactly
    ``files``, when given) — and nothing else changed in the store's git: it is still on the branch it was
    on, that branch alone moved (to that commit) and no other ref did, and whatever was staged, changed or
    untracked there before the command is exactly that still."""
    before, now = world.before[1]["git"], world.store_git_state()
    assert world.in_store("rev-list", "--count", f"{before['head'].strip()}..HEAD") == "1"
    assert outcome.result["commit"] == world.head(cwd=world.store) != world.head()
    assert world.in_store("log", "-1", "--format=%s") == subject
    if files is not None:
        assert sorted(world.in_store("show", "--name-only", "--format=", "HEAD").split()) == files
    assert now["on"] == before["on"], "the store was left on another branch"
    assert _refs_of(now) == {**_refs_of(before), before["on"]: outcome.result["commit"]}, \
        "a store ref other than its branch changed, or the branch does not name the commit"
    assert [now[kept] for kept in ("status", "staged", "unstaged")] == \
        [before[kept] for kept in ("status", "staged", "unstaged")], "the store's uncommitted state changed"


def then_the_project_got_no_commit_and_no_file(world: World) -> None:
    """No commit anywhere in the project, nothing in the work tree of ANY of its checkouts — the main one
    and every worktree a command added — `st-arc` writes only the store."""
    assert world.project_state()["commits"] == world.before[0]["commits"], "the project got a commit"
    statuses = {top: world.git("status", "--porcelain", "--untracked-files=all", cwd=top)
                for top in world.project_work_trees()}
    assert statuses == dict.fromkeys(statuses, ""), "the project got a file"


def then_the_project_is_on(world: World, branch: str, *, at: str, cwd: Path = None) -> None:
    assert (world.git("symbolic-ref", "--short", "HEAD", cwd=cwd), world.head(cwd=cwd)) == (branch, at)


def then_the_arc_records(world: World, *, branch: str, status: str = "open", last_handoff_head=None) -> None:
    meta = world.arc_meta()
    assert (meta.branch, meta.status, meta.last_handoff_head) == (branch, status, last_handoff_head), meta


def then_both_repositories_are_as_before(world: World) -> None:
    """Nothing the command made is left: the project's commits, branches, worktrees, HEAD and work tree,
    and the store's files, history, refs, index and work tree, exactly as they were."""
    assert world.project_state() == world.before[0], "the project changed"
    assert world.store_state() == world.before[1], "the store changed"


def then_it_rolled_back(outcome: Outcome) -> None:
    """The command had begun changing things, and says it undid every one of them."""
    assert outcome.result["rolled_back"] is True, outcome.result


# ---- the stories: each subcommand writes the store, never the project -----------------------------------

def test_start_in_place_switches_the_project_and_commits_the_scaffold_in_the_store(tmp_path, engine):
    """The branch point is the PROJECT's `origin/main`; the store stays on its own `main`."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    branch_point = world.git("rev-parse", "refs/remotes/origin/main")

    started = when_st_arc(world, "start", ALPHA, "--key", KEY_A)

    then_it_answered(started, COMMITTED)
    then_the_project_is_on(world, ALPHA, at=branch_point)
    then_the_arc_records(world, branch=ALPHA, last_handoff_head=branch_point)
    then_the_store_made_one_commit(world, started, subject=f"{SUBJECT}start {ALPHA} ({KEY_A})", files=SCAFFOLD)
    then_the_project_got_no_commit_and_no_file(world)


def test_start_with_a_worktree_is_allowed_and_the_arc_lands_in_the_one_store(tmp_path, engine):
    """AB-D25: every worktree of the clone shares the external store — that is the design."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    branch_point = world.git("rev-parse", "refs/remotes/origin/main")

    started = when_st_arc(world, "start", ALPHA, "--key", KEY_A, "--worktree")

    then_it_answered(started, COMMITTED)
    assert Path(started.result["worktree"]) == world.sibling()
    then_the_project_is_on(world, ALPHA, at=branch_point, cwd=world.sibling())
    then_the_project_is_on(world, MAIN, at=branch_point)                      # this checkout did not move
    then_the_arc_records(world, branch=ALPHA, last_handoff_head=branch_point)
    then_the_store_made_one_commit(world, started, subject=f"{SUBJECT}start {ALPHA} ({KEY_A})", files=SCAFFOLD)
    then_the_project_got_no_commit_and_no_file(world)


def test_adopt_makes_the_projects_branch_an_arc_and_commits_in_the_store(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)

    adopted = when_st_arc(world, "adopt", ALPHA, "--key", KEY_A)

    then_it_answered(adopted, COMMITTED)
    assert (adopted.result["branch"], adopted.result["warnings"]) == (FEATURE, [])
    then_the_arc_records(world, branch=FEATURE)
    then_the_store_made_one_commit(world, adopted, subject=f"{SUBJECT}adopt {ALPHA} ({KEY_A})", files=SCAFFOLD)
    then_the_project_got_no_commit_and_no_file(world)


def test_adopt_on_the_projects_default_branch_is_allowed_with_its_warning(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)

    adopted = when_st_arc(world, "adopt", ALPHA, "--key", KEY_A)

    then_it_answered(adopted, COMMITTED)
    assert len(adopted.result["warnings"]) == 1 and DEFAULT_BRANCH_WARNING in adopted.result["warnings"][0]
    then_the_arc_records(world, branch=MAIN)
    then_the_project_got_no_commit_and_no_file(world)


def test_close_moves_the_open_task_to_the_shared_file_in_the_store(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world, name=ALPHA, key=KEY_A)
    given_an_open_task_filed_in_the_arc(world, name=ALPHA)

    closed = when_st_arc(world, "close", ALPHA)

    then_it_answered(closed, COMMITTED)
    assert closed.result["moved"]["ids"] == ["ZA-1"]
    assert OPEN_TASK in (world.store / "tasks.md").read_text(encoding="utf-8")
    assert OPEN_TASK not in (world.store / "arcs" / ALPHA / "tasks.md").read_text(encoding="utf-8")
    then_the_arc_records(world, branch=FEATURE, status="closed")
    then_the_store_made_one_commit(world, closed, subject=f"{SUBJECT}close {ALPHA} ({KEY_A})",
                                   files=[f"arcs/{ALPHA}/arc.yaml", f"arcs/{ALPHA}/tasks.md", "tasks.md"])
    then_the_project_got_no_commit_and_no_file(world)


def test_bind_moves_the_arc_to_the_projects_current_branch_writing_only_the_store(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world, name=ALPHA, key=KEY_A)
    given_the_project_on(world, "next", new=True)

    bound = when_st_arc(world, "bind", ALPHA)

    then_it_answered(bound, COMMITTED)
    assert bound.result["branch"] == "next"
    then_the_arc_records(world, branch="next")
    then_the_store_made_one_commit(world, bound, subject=f"{SUBJECT}bind {ALPHA} ({KEY_A}) to next",
                                   files=[f"arcs/{ALPHA}/arc.yaml"])
    then_the_project_got_no_commit_and_no_file(world)


def test_list_reads_the_arcs_from_the_folder_and_the_branches_from_the_project(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world, name=ALPHA, key=KEY_A)
    given_the_project_on(world, "short-lived", new=True)
    given_an_arc_adopted(world, name=BETA, key=KEY_B)
    given_the_project_on(world, FEATURE)
    world.git("branch", "-D", "short-lived")

    listed = when_st_arc(world, "list", "--json")

    then_it_answered(listed, OK)
    assert [(row["name"], row["branch"], row["branch_exists"], row["seen"]) for row in listed.result["arcs"]] == [
        (ALPHA, FEATURE, True, [TRACKING_STORE]), (BETA, "short-lived", False, [TRACKING_STORE])]
    then_the_project_got_no_commit_and_no_file(world)


def test_a_started_arc_takes_a_handoff_and_harvest_follows_its_last_handoff_head(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)

    then_it_answered(when_st_arc(world, "start", ALPHA, "--key", KEY_A), COMMITTED)
    given_project_work(world, "w1")
    assert when_harvested(world, ALPHA) == ["w1"]                   # from the branch point start recorded

    when_handed_off(world, "First", arc=ALPHA)
    assert world.arc_meta().last_handoff_head == world.head() != world.head(cwd=world.store)

    given_project_work(world, "w2", "w3")
    assert when_harvested(world, ALPHA) == ["w3", "w2"]


def test_an_uncommitted_change_in_the_store_does_not_stop_an_in_place_start(tmp_path, engine):
    """The in-place start switches the PROJECT: only the project's changes are in its way — and the store's
    commit takes only the command's files, leaving the user's staged and unstaged changes as they were."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    branch_point = world.git("rev-parse", "refs/remotes/origin/main")
    given_the_users_own_changes_in_the_store(world)

    started = when_st_arc(world, "start", ALPHA, "--key", KEY_A)

    then_it_answered(started, COMMITTED)
    then_the_project_is_on(world, ALPHA, at=branch_point)
    then_the_arc_records(world, branch=ALPHA, last_handoff_head=branch_point)
    then_the_store_made_one_commit(world, started, subject=f"{SUBJECT}start {ALPHA} ({KEY_A})", files=SCAFFOLD)
    then_the_project_got_no_commit_and_no_file(world)


def test_a_branch_of_the_arcs_name_only_the_store_has_is_no_obstacle(tmp_path, engine):
    """Whether a branch name is taken is asked of the PROJECT: the store's own branches do not count."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    branch_point = world.git("rev-parse", "refs/remotes/origin/main")
    given_a_branch_only_the_store_has(world, ALPHA)

    started = when_st_arc(world, "start", ALPHA, "--key", KEY_A)

    then_it_answered(started, COMMITTED)
    then_the_project_is_on(world, ALPHA, at=branch_point)
    then_the_store_made_one_commit(world, started, subject=f"{SUBJECT}start {ALPHA} ({KEY_A})", files=SCAFFOLD)
    then_the_project_got_no_commit_and_no_file(world)


def test_start_with_a_worktree_runs_when_the_environment_names_the_store(tmp_path, engine):
    """Every worktree of the clone inherits the environment's root — an EXTERNAL one is the shared store."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_root_named_by_the_environment(world)
    branch_point = world.git("rev-parse", "refs/remotes/origin/main")

    started = when_st_arc(world, "start", ALPHA, "--key", KEY_A, "--worktree")

    then_it_answered(started, COMMITTED)
    then_the_project_is_on(world, ALPHA, at=branch_point, cwd=world.sibling())
    then_the_project_is_on(world, MAIN, at=branch_point)                      # this checkout did not move
    then_the_arc_records(world, branch=ALPHA, last_handoff_head=branch_point)
    then_the_store_made_one_commit(world, started, subject=f"{SUBJECT}start {ALPHA} ({KEY_A})", files=SCAFFOLD)
    then_the_project_got_no_commit_and_no_file(world)


# ---- the undo spans both repositories: the store rejects the commit (5.7) ------------------------------

@pytest.mark.parametrize("detached", [False, True], ids=["on-a-branch", "detached"])
def test_a_commit_the_store_rejects_undoes_the_in_place_start_in_both_repositories(tmp_path, engine, detached):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    if detached:
        given_the_project_detached(world)
    given_a_store_that_rejects_commits(world)

    started = when_st_arc(world, "start", ALPHA, "--key", KEY_A)

    then_it_answered(started, FAILED, saying=REJECTED)
    then_it_rolled_back(started)
    then_both_repositories_are_as_before(world)                 # switched back, branch deleted, no file left


def test_a_commit_the_store_rejects_removes_the_new_worktree_and_its_branch(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_a_store_that_rejects_commits(world)

    started = when_st_arc(world, "start", ALPHA, "--key", KEY_A, "--worktree")

    then_it_answered(started, FAILED, saying=REJECTED)
    then_it_rolled_back(started)
    then_both_repositories_are_as_before(world)
    assert not world.sibling().exists()


def test_an_adopt_the_store_rejects_leaves_both_repositories_as_they_were(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)
    given_a_store_that_rejects_commits(world)

    adopted = when_st_arc(world, "adopt", ALPHA, "--key", KEY_A)

    then_it_answered(adopted, FAILED, saying=REJECTED)
    then_it_rolled_back(adopted)
    then_both_repositories_are_as_before(world)


@pytest.mark.parametrize("command", [("bind", ALPHA), ("close", ALPHA)], ids=["bind", "close"])
def test_a_rewrite_the_store_rejects_leaves_the_store_at_head(tmp_path, engine, command):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world)
    given_an_open_task_filed_in_the_arc(world)
    if command[0] == "bind":
        given_the_project_on(world, "next", new=True)
    given_a_store_that_rejects_commits(world)

    rewritten = when_st_arc(world, *command)

    then_it_answered(rewritten, FAILED, saying=REJECTED)
    then_it_rolled_back(rewritten)
    then_both_repositories_are_as_before(world)


# ---- the refusals: a state -> one verdict ------------------------------------------------------------------

def asking(world: World, *args: str, cwd: Path = None) -> Outcome:
    """`st-arc` asked in the world as it now is (both repositories recorded first, in `snapshot`'s shape)."""
    world.snapshot()
    return world.arc(*args, cwd=cwd)


def refuses_and_changes_nothing(world: World, outcome: Outcome, *, with_status: str, saying_each: tuple) -> None:
    """THE verdict of every refusal here: the exact status and exit code, every word of the refusal, and
    both repositories exactly as they were — whatever `rolled_back` says. The store is compared as its
    files and folders on disk AND as git reads it (`World.store_state`): a refusal that left a stray commit,
    branch or staged file there changes no file. Where git cannot read the store (the folder or its git data
    is gone, or the pointer names no repository) the disk is all there is, before and after."""
    assert (outcome.rc, outcome.result["status"]) == (EXIT_OF[with_status], with_status), outcome
    assert all(word in outcome.result["reason"] for word in saying_each), outcome.result["reason"]
    assert world.project_state() == world.before[0], "the project changed"
    assert world.store_state() == world.before[1], "the store changed"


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
    "folder-gone": (a_store_whose_folder_is_gone, (STALE_POINTER,)),
    "git-data-gone": (a_store_whose_git_data_is_gone, (HISTORY_MISSING,)),
    "not-a-store": (a_pointer_at_a_folder_that_is_no_store, (NOT_A_STORE,)),
    "store-detached": (a_store_on_a_detached_head, (DETACHED_STORE,)),
}
COMMANDS = {"list": ("list", "--json"), "adopt": ("adopt", ALPHA, "--key", KEY_A),
            "start": ("start", ALPHA, "--key", KEY_A)}


@pytest.mark.parametrize("command", list(COMMANDS))
@pytest.mark.parametrize("unusable", list(UNUSABLE_STORES))
def test_a_store_that_cannot_be_used_is_refused_before_anything_changes(tmp_path, engine, unusable, command):
    a_store_that_is, saying = UNUSABLE_STORES[unusable]
    world = a_store_that_is(given_a_project_with_an_external_store(tmp_path, engine))

    refuses_and_changes_nothing(world, asking(world, *COMMANDS[command]), with_status=ERROR, saying_each=saying)


def test_an_uncommitted_change_in_the_project_refuses_an_in_place_start(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_an_uncommitted_change_in_the_project(world)

    refuses_and_changes_nothing(world, asking(world, "start", ALPHA, "--key", KEY_A), with_status=CHECKOUT_ERROR,
                                saying_each=(PROJECT_DIRTY,))


def test_bind_is_refused_while_the_projects_old_branch_holds_commits_the_new_one_lacks(tmp_path, engine):
    """`count_missing` and the branches it counts are the PROJECT's: the store has no `feat/here`."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world)
    given_project_work(world, "work only feat/here holds")
    world.git("switch", "-q", "-c", "next", MAIN)

    refuses_and_changes_nothing(world, asking(world, "bind", ALPHA), with_status=ARC_ERROR, saying_each=(UNMERGED,))


# The branch name and the unborn branch are the PROJECT's (the store has branches and commits of its own).

def test_a_branch_only_the_project_has_is_refused_by_name(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_a_branch_only_the_project_has(world, "taken")

    refuses_and_changes_nothing(world, asking(world, "start", ALPHA, "--key", KEY_A, "--branch", "taken"),
                                with_status=BRANCH_ERROR, saying_each=(BRANCH_EXISTS,))


@pytest.mark.parametrize("command", ["adopt", "start"])
def test_on_an_unborn_project_branch_adopt_and_the_in_place_start_are_refused(tmp_path, engine, command):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on_an_unborn_branch(world)

    refuses_and_changes_nothing(world, asking(world, command, ALPHA, "--key", KEY_A), with_status=BRANCH_ERROR,
                                saying_each=(UNBORN, f"`st-arc {command}`"))


# `bind` on an unborn PROJECT branch: under an external root the register is in the store, so `bind` gets that
# far; it is refused as `adopt` is, before git is asked anything about the project's HEAD.

def an_arc_whose_branch_was_left_for_an_unborn_one(world: World) -> World:
    """An arc adopted on `feat/here`; the project then on a branch with no commit (`git switch --orphan`)."""
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world)
    given_the_project_on_an_unborn_branch(world)
    return world


def an_arc_whose_branch_was_left_for_an_unborn_one_and_deleted(world: World) -> World:
    """As above, and the arc's old branch then deleted: nothing of the project's refs names the arc's branch."""
    an_arc_whose_branch_was_left_for_an_unborn_one(world)
    world.git("branch", "-D", FEATURE)
    return world


UNBORN_BINDS = {"old-branch-there": an_arc_whose_branch_was_left_for_an_unborn_one,
                "old-branch-deleted": an_arc_whose_branch_was_left_for_an_unborn_one_and_deleted}


@pytest.mark.parametrize("unborn", list(UNBORN_BINDS))
def test_bind_on_an_unborn_project_branch_is_refused_as_adopt_is(tmp_path, engine, unborn):
    world = UNBORN_BINDS[unborn](given_a_project_with_an_external_store(tmp_path, engine))

    refuses_and_changes_nothing(world, asking(world, "bind", ALPHA), with_status=BRANCH_ERROR,
                                saying_each=(UNBORN, "`st-arc bind`"))


# An uncommitted change to a tracking file `bind` or `close` rewrites, in the STORE: the store's clean checks refuse
# it, in the in-repo sentences, naming the file.

def an_arc_ready_to_bind(world: World) -> World:
    """An arc adopted on `feat/here`, and the project on a new branch, `next`, to bind it to."""
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world)
    given_the_project_on(world, "next", new=True)
    return world


def an_arc_ready_to_close(world: World) -> World:
    """An arc adopted on `feat/here`, the project still there, and one open task filed in the arc — so close
    has a task to move, and asks whether both task files are clean."""
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world)
    given_an_open_task_filed_in_the_arc(world)
    return world


def an_uncommitted_edit_in_the_store(world: World, rel: str) -> Path:
    """A line appended to the store's ``rel``, not committed. A comment line keeps an `arc.yaml` readable, and
    an arc's task file keeps its open task."""
    path = world.store / rel
    _write(path, path.read_text(encoding="utf-8") + "# a hand edit, not committed\n")
    return path


DIRTY_TRACKING_FILES = {
    "bind-its-record": (an_arc_ready_to_bind, "bind", f"arcs/{ALPHA}/arc.yaml", BIND_REWRITES_IT),
    "close-its-record": (an_arc_ready_to_close, "close", f"arcs/{ALPHA}/arc.yaml", CLOSE_REWRITES_IT),
    "close-its-task-file": (an_arc_ready_to_close, "close", f"arcs/{ALPHA}/tasks.md", CLOSE_REWRITES_IT),
    "close-the-shared-task-file": (an_arc_ready_to_close, "close", "tasks.md", CLOSE_REWRITES_IT),
}


@pytest.mark.parametrize("case", list(DIRTY_TRACKING_FILES))
def test_an_uncommitted_change_to_a_tracking_file_the_command_rewrites_refuses_it(tmp_path, engine, case):
    an_arc_ready_for, command, rel_path, refusal_words = DIRTY_TRACKING_FILES[case]
    world = an_arc_ready_for(given_a_project_with_an_external_store(tmp_path, engine))
    edited_file = an_uncommitted_edit_in_the_store(world, rel_path)

    refuses_and_changes_nothing(world, asking(world, command, ALPHA), with_status=CHECKOUT_ERROR,
                                saying_each=(f"{edited_file} {refusal_words}",))


# An arc the STORE has not committed: `bind` and `close` say that, and never "merge the branch that holds it".

def no_arc_of_that_name(world: World) -> str:
    return "nosuch"


def an_arc_folder_the_store_never_committed(world: World) -> str:
    """An `arc.yaml` in the store's folder, readable, bound to the project's branch — and not committed."""
    _write(world.store / "arcs" / "loose" / "arc.yaml",
           f"key: {KEY_FREE}\nstatus: open\nbranch: {MAIN}\ncreated: 2026-01-01\n")
    return "loose"


UNCOMMITTED_ARCS = {"no-such-arc": no_arc_of_that_name, "uncommitted-folder": an_arc_folder_the_store_never_committed}


@pytest.mark.parametrize("command", ["bind", "close"])
@pytest.mark.parametrize("uncommitted", list(UNCOMMITTED_ARCS))
def test_an_arc_the_store_has_not_committed_is_refused_naming_the_file_and_the_store(tmp_path, engine, uncommitted,
                                                                                     command):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    name = UNCOMMITTED_ARCS[uncommitted](world)
    its_file, what_to_do = str(world.store / "arcs" / name / "arc.yaml"), f"{COMMIT_IT_IN_THE_STORE} {command}"

    refuses_and_changes_nothing(world, asking(world, command, name), with_status=ARC_ERROR, saying_each=(
        NO_RECORD_IN_THE_STORE, its_file, f"store at {world.store}", LIST_SHOWS_THE_ARCS, what_to_do,
        NO_PROJECT_BRANCH_WAS_READ))


# The key scan reads BOTH repositories (5.5): each half has a test that one grep cannot pass.

def test_a_key_already_filed_in_the_stores_task_file_is_refused_naming_the_store(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_a_key_spelled_in_the_stores_task_file(world, KEY_B)

    refuses_and_changes_nothing(world, asking(world, "start", BETA, "--key", KEY_B), with_status=KEY_ERROR,
                                saying_each=(KEY_IN_TEXT, f"on 1 tracked line: tasks.md:5 {IN_THE_STORE} —"))


def test_a_key_spelled_in_the_projects_text_is_refused_naming_the_project(tmp_path, engine):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_a_key_spelled_in_the_projects_text(world, KEY_B)

    refuses_and_changes_nothing(world, asking(world, "adopt", BETA, "--key", KEY_B), with_status=KEY_ERROR,
                                saying_each=(KEY_IN_TEXT, ONE_LINE_IN_THE_PROJECT))


def test_with_a_worktree_the_key_is_checked_again_on_the_branch_points_project_text(tmp_path, engine):
    """The second check, in the new checkout, is what sees the BRANCH POINT's project text — the store
    it also reads is the same folder both checks read."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_a_key_spelled_in_the_projects_text(world, KEY_B, on="ids")

    refused = asking(world, "start", BETA, "--key", KEY_B, "--from", "ids", "--worktree")

    refuses_and_changes_nothing(world, refused, with_status=KEY_ERROR,
                                saying_each=(KEY_IN_TEXT, ONE_LINE_IN_THE_PROJECT))
    then_it_rolled_back(refused)
    assert not world.sibling(BETA).exists()


# ---- the two adapters (5.1), the readers' one decision (5.3), AB-D23 (5.4) — in-process ------------------
# The boundary of the DSL (rule 3): structural pins of which object is asked — imperative on purpose.

AS_LOADED = Register({}, version=2)


def test_under_an_in_repo_root_the_store_adapter_is_the_project_adapter_itself(tmp_path):
    project = tmp_path / "proj"
    for tracking in (project / ".claude", project / ".tracking"):
        checkout = lifecycle.Checkout.of(Roots(project, tracking), AS_LOADED)
        assert checkout.store is checkout.project


def test_under_an_external_root_the_store_adapter_runs_in_the_store(tmp_path):
    project, store = tmp_path / "proj", tmp_path / "OneDrive - Corp" / "proj"
    checkout = lifecycle.Checkout.of(Roots(project, store), AS_LOADED)
    assert checkout.store is not checkout.project
    assert (checkout.project.repo_root, checkout.store.repo_root) == (str(project), str(store))


def test_refs_hold_arcs_only_while_the_tracking_files_are_in_the_project(tmp_path):
    project = tmp_path / "proj"
    assert keys.refs_hold_arcs(Roots(project, project / ".tracking")) is True
    assert keys.refs_hold_arcs(Roots(project, tmp_path / "OneDrive - Corp" / "proj")) is False


def _no_git(*args, **kwargs):
    raise AssertionError("git was run")


def test_under_an_external_root_a_checkouts_scan_reads_the_folder_and_runs_no_git(tmp_path, engine, monkeypatch):
    """The production decision, end to end: `Checkout.scan()` asks `refs_hold_arcs` itself and git is never run."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_an_arc_adopted(world)

    checkout = lifecycle.Checkout.of(Roots(world.project, world.store), AS_LOADED)
    monkeypatch.setattr(subprocess, "run", _no_git)

    scan = checkout.scan()

    assert [(record.name, record.where) for record in scan.arcs] == [(ALPHA, (WORKING_TREE,))]


def _as_the_world(monkeypatch, world: World) -> None:
    """The world's environment for an IN-PROCESS command: its git identity and config, its home."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    for name, value in world.env.items():
        if name.startswith("GIT_") or name in ("HOME", "LOCALAPPDATA"):
            monkeypatch.setenv(name, value)
    monkeypatch.chdir(world.project)


# `keys.check_new_arc` takes the `Roots` as its ONE input for "the tracking files live in another repository":
# the two failures its former pair of inputs (`on_refs`, and `store is project`) let a caller write.

def test_under_an_external_root_the_key_checks_cannot_be_told_to_read_refs(tmp_path, engine, monkeypatch):
    """`roots` alone decides: the folder and both repositories' text are read, no ref is, and nobody can ask."""
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_an_arc_adopted(world)
    given_a_key_spelled_in_the_stores_task_file(world, KEY_B)
    _as_the_world(monkeypatch, world)
    asked = dict(register=AS_LOADED, roots=Roots(world.project, world.store), project=ArcGit(world.project),
                 store=ArcGit(world.store))

    keys.check_new_arc(KEY_FREE, "newarc", **asked)             # a key nobody holds: no StoreError, no refusal

    with pytest.raises(keys.KeyInUseRefusal) as caught:         # the folder IS read
        keys.check_new_arc(KEY_A, "other", **asked)
    assert f"({TRACKING_STORE})" in str(caught.value)
    with pytest.raises(keys.KeyInTrackedTextRefusal) as caught:  # both repositories' text IS read
        keys.check_new_arc(KEY_B, BETA, **asked)
    assert IN_THE_STORE in str(caught.value)
    with pytest.raises(TypeError):                              # the former flag cannot be passed
        keys.check_new_arc(KEY_FREE, "newarc", on_refs=True, **asked)


def test_in_repo_two_adapters_over_the_one_repository_still_read_the_refs_and_grep_once(tmp_path, engine, monkeypatch):
    """In-repo the `store` adapter is not read: the refs are still scanned, and each tracked line is listed once."""
    world = given_a_project_tracking_in_repo(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world)
    given_the_project_on(world, MAIN)
    given_a_key_spelled_in_the_projects_text(world, KEY_B)
    _as_the_world(monkeypatch, world)
    asked = dict(register=AS_LOADED, roots=Roots(world.project, world.store), project=ArcGit(world.project),
                 store=ArcGit(world.project))                   # the same repository, another adapter object

    with pytest.raises(keys.KeyInUseRefusal) as caught:
        keys.check_new_arc(KEY_A, "other", **asked)
    assert f"refs/heads/{FEATURE}" in str(caught.value)
    with pytest.raises(keys.KeyInTrackedTextRefusal) as caught:
        keys.check_new_arc(KEY_B, BETA, **asked)
    assert "on 1 tracked line: docs/ids.md:1 —" in str(caught.value) and "(in " not in str(caught.value)


def _ab_d23_must_not_be_asked(*args, **kwargs):
    raise AssertionError("AB-D23 was asked (news_elsewhere)")


@pytest.mark.parametrize("command", ["bind", "close"])
def test_ab_d23_is_not_asked_under_an_external_root(tmp_path, engine, monkeypatch, command):
    world = given_a_project_with_an_external_store(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world)
    if command == "bind":
        given_the_project_on(world, "next", new=True)
    _as_the_world(monkeypatch, world)
    monkeypatch.setattr(elsewhere, "news_elsewhere", _ab_d23_must_not_be_asked)

    done = getattr(lifecycle, command)(world.project, ALPHA)

    assert done.commit == world.head(cwd=world.store)


@pytest.mark.parametrize("command", ["bind", "close"])
def test_ab_d23_is_still_asked_under_an_in_repo_root(tmp_path, engine, monkeypatch, command):
    world = given_a_project_tracking_in_repo(tmp_path, engine)
    given_the_project_on(world, FEATURE, new=True)
    given_an_arc_adopted(world)
    if command == "bind":
        given_the_project_on(world, "next", new=True)
    _as_the_world(monkeypatch, world)
    monkeypatch.setattr(elsewhere, "news_elsewhere", _ab_d23_must_not_be_asked)

    with pytest.raises(AssertionError, match="AB-D23 was asked"):
        getattr(lifecycle, command)(world.project, ALPHA)
