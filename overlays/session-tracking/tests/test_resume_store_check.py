"""`st-resume` asks whether its tracking store can be used (session-arcs step 3.2; ARC-D16, AB-D25; the
user's rulings of 2026-12-11).

Under an EXTERNAL tracking root `st-resume` asks the store ONCE per command (`store.usable.store_finding`, the
chain `st-handoff` and `st-arc` refuse with) and then:

| the store                                         | `st-resume`, `st-resume <arc>`            | `--region`                 |
|---------------------------------------------------|-------------------------------------------|----------------------------|
| usable, or the root in-repo                       | as before: no warning line                | as before                  |
| a handoff would refuse it, its files still there  | the summary, whole, under ONE `!` line    | refused, in its sentence   |
| nothing to read (gone, empty, a file, no files)   | refused in its sentence, not "File not found" | the same               |
| ANOTHER work tree's in-repo root (T-185)          | refused, "another work tree"              | the same                   |
| the chain cannot be asked: it RAISES (a symlink loop, a root that cannot be listed, a branch name not UTF-8) | as before step 3.2: "File not found", or the summary | as before |

A schema-1 register at a non-default root keeps its own refusal ("schema 1") whatever the store is; only the two
LOADS (resume.yaml, then the register) are refused in the store's sentence — every other refusal of the summary
keeps its own words. The `!` line is `LEAD_IN` plus the store's sentence word for word: the sentence is taken
from what a WRITER says in the same world (`st-arc list --json`, which asks the same chain and refuses), never
copied into this file; beside it, per kind, a few of the sentence's own words, so two wrong sentences that agree
cannot pass. A sentence that holds a line break is folded onto the ONE line: then its words are compared.

The world: a scratch project (`work/proj`, on `main`, pushed to a local bare remote, `origin/HEAD` -> main), its
tracking root — an external store made by the REAL `st-tracking init --external` in a folder whose path has
spaces, or, as the control, a folder INSIDE the project named by its absolute path (`work/proj/.tracking`) — with
a schema-2 register, the shared file, a resume.yaml with the `arcs` and `recent_sessions` steps, and two open
arcs (the real `st-arc start`) with one handoff each (the real `st-handoff --arc`); the project left on `main`.
`HOME` and `LOCALAPPDATA` are redirected into `tmp_path`; the real home's `~/.local/share/session-tracking` is
WATCHED, never cleaned. A broken store is made by MOVING a thing aside or pointing at another folder, never by
deleting. Every world is built inside the test body, never in a fixture: the mutation tool reads FAILED lines.

**Executable-spec style, triaged per test** (`docs/patterns/test-authoring-executable-spec.md`): the kinds of
store are a state -> verdict family — builder nouns (`a_store_on_a_detached_head`, …) and ONE verdict each
(`then_it_printed_under_one_warning`, `then_it_refused`); the stories that vary a sequence (T-185 from a linked
work tree, the order of the refusals, the controls) read `given_… / when_… / then_…`; three structural one-offs
— the store asked once per command, in-repo no git run, the reader's guard swallowing nothing else — are imperative,
each marked as the boundary. Three kinds of assertion and
no fourth: what `st-resume` PRINTED, how it ENDED (exit code and stderr's words), and that NOTHING was written
(both repositories, the clone's git folder and its `config`). Self-contained on purpose — the mutation tool
copies one test file plus conftest.py.
"""

import hashlib
import json
import os
import shutil
import stat
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from sessiontracking.entry import parse_entry
from sessiontracking.handoff.gitio import StoreError
from sessiontracking.resume import cli
from sessiontracking.roots import Roots
from sessiontracking.store import usable

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTRY = """\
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
#: A schema-1 register — at any root but the in-repo default `.claude` it is refused ("schema 1", AB-D10).
REGISTRY_SCHEMA_1 = """\
version: 1
roles:
  current-status:
    file: .claude/context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
"""
SHARED_STATUS = "shared status\n"
CONTEXT = f"# Context\n\n<!-- ref:current-status -->\n{SHARED_STATUS}<!-- /ref:current-status -->\n"
#: What a decoy tracking folder says where the root is NOT: read there, the fetch prints this.
DECOY_STATUS = "DECOY status\n"
RESUME_YAML = ("version: 1\nsteps:\n"
               '  - kind: arcs\n    title: "-- arcs --"\n    fallback: "(no open arc)"\n'
               '  - kind: recent_sessions\n    title: "-- recent --"\n    fallback: "(no session yet)"\n')
#: A resume.yaml that cannot be parsed — its load fails for a reason that is not a missing file.
UNPARSEABLE_YAML = "steps: [\n"
PROJECT = "proj"
MAIN, SIDE = "main", "side"
#: The two layouts: the store outside the project, and the control inside it (named by its absolute path).
EXTERNAL, IN_REPO = "external", "in-repo"
LAYOUTS = [EXTERNAL, IN_REPO]
#: The two arcs every world holds — name, key, the title of its one handoff — and a name no arc has.
ALPHA, BETA, NO_SUCH_ARC = "alpha", "beta", "nosuch"
ARCS = ((ALPHA, "ZA", "Alpha first"), (BETA, "ZB", "Beta first"))
#: An arc name that is no folder name (it holds a `/`), and a register role no world's register defines.
AN_ARC_NAME_THAT_IS_NO_FOLDER, NO_SUCH_ROLE = "x/y", "no-such-role"
#: resume.yaml with one step more, which the loader takes and the render refuses (`steps.StepError`): `log_next`
#: naming a role the register lacks. (Not a `region` step naming one: that refusal spans several lines.)
RESUME_YAML_WITH_A_STEP_THAT_CANNOT_RUN = (RESUME_YAML + f"  - kind: log_next\n    role: {NO_SUCH_ROLE}\n"
                                           '    title: "-- next --"\n')
#: A mode that lets a folder be searched — a file in it opened by name — but not listed.
SEARCHED_NOT_LISTED = 0o300
#: A branch name git takes that is not UTF-8: `b` and the byte 0xff, spelled as POSIX's `os.fsdecode(b"b\xff")` spells
#: it (a literal: on Windows `os.fsdecode` would raise at import and take every test of the file down).
A_BRANCH_NAME_NOT_UTF8 = "b\udcff"
#: A repository extension no git knows: named in a store's git data, it makes git refuse the data on TWO lines.
AN_EXTENSION_NO_GIT_KNOWS = "extensions.stunknown"
#: The commands a story asks, by name: the project's summary, an arc's, and one shared region.
COMMANDS = {"summary": (), "arc-summary": (ALPHA,), "region": ("--region", "current-status")}
SUMMARIES = ["summary", "arc-summary"]
#: The region `--region current-status` prints from a world's store: its base (computed here, never by the
#: engine), then the interior.
SHARED_STATUS_BASE = hashlib.sha256(SHARED_STATUS.encode("utf-8")).hexdigest()[:16]

#: The first words of the warning line — the lead-in of step 3.2, before the store's sentence.
LEAD_IN = "! a handoff would be refused here — "
#: How `--region` opens its refusal of a store a handoff would refuse (T-175), before the store's sentence.
REGION_LEAD_IN = "the region is not printed: a handoff would be refused here — "
# The store check's own words, kind by kind (`store/usable.py`, `store/layout.py`).
HISTORY_MISSING = "tracking history missing at"
REPOSITORY_INSIDE = "is a git repository with its git data inside it"
NOT_A_STORE = "cannot be used: it is"
NO_GITDIR_POINTER = "is a folder whose .git is a file but no gitdir pointer"
NON_EMPTY_FOLDER = "is a non-empty folder that is no tracking store"
LINKED_ELSEWHERE = "is a linked work tree of the repository whose git data is at"
OWN_WORK_TREE_SET = "its git data names a work tree of its own (core.worktree = "
DETACHED_STORE = "has no branch checked out (a detached HEAD)"
DATA_NOT_TAKEN = "git does not take its git data"
DOES_NOT_EXIST = "does not exist"
STALE_POINTER = "so the pointer is stale"
EMPTY_FOLDER = "cannot be used: it is an empty folder."
NOT_A_FOLDER = "cannot be used: it is not a folder."
ANOTHER_WORK_TREE = "another work tree of this repository"
FROM_ENV, FROM_GIT_CONFIG = "($SESSION_TRACKING_ROOT)", "(git config sessiontracking.root)"
# Other refusals' own words — they are not the store's, and stay theirs.
SCHEMA_1 = "this repository's register is schema 1"
NOT_IN_THE_STORE = "is not in the tracking store"
NAMES_TWO_ARCS = "the command names two arcs"
NOT_ONE_FOLDER_NAME = "must be one folder name"
A_STEP_NAMING_NO_ROLE = "resume step log_next names register role"
THE_REGISTER_HAS_NO_SUCH_ROLE = "the register has no role"
NO_SUCH_FILE = "points at a file that does not exist"
FILE_NOT_FOUND = "File not found"
INVALID_YAML = "Invalid YAML"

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


def _names_under(folder: Path) -> list:
    """The path of every file and folder under ``folder``, from it."""
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*"))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


@dataclass(frozen=True)
class Summary:
    """What one `st-resume` call printed and how it ended."""
    rc: int
    lines: list
    err: str


class World:
    """A scratch project and its tracking root — see the module doc. ``store`` is the folder the pointer
    names (a builder that points it elsewhere moves it); ``sessions`` holds each arc's one session date."""

    def __init__(self, tmp_path: Path, engine: Path, *, in_repo: bool):
        self.base = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.in_repo = in_repo
        self.project = tmp_path / "work" / PROJECT
        self.before = None
        self.sessions = {}
        self.newest_entry_second = 0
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
        """``command`` in ``cwd`` (the project), in the world's environment."""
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

    def answered(self, *argv: str, cwd: Path = None) -> tuple:
        """A JSON command (`st-arc`, `st-handoff`, `st-tracking`): its exit code and its answer."""
        done = self.run(*argv, cwd=cwd)
        try:
            return done.returncode, json.loads(done.stdout)
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")

    def committed(self, *argv: str) -> dict:
        """A JSON command that must succeed; its answer."""
        rc, result = self.answered(*argv)
        assert rc == 0, result
        return result

    def resume(self, *args: str, cwd: Path = None) -> Summary:
        done = self.run("st-resume", *args, cwd=cwd)
        return Summary(done.returncode, done.stdout.splitlines(), done.stderr)

    def point_at(self, folder: Path) -> None:
        """`git config --local sessiontracking.root <folder>`, set by hand — the store is now that folder."""
        self.git("config", "--local", "sessiontracking.root", str(folder))
        self.store = folder

    def _new_project(self) -> None:
        self.project.mkdir(parents=True)
        self.git("init", "-q", "--bare", str(self.base / "work" / "remote.git"), cwd=self.base)
        self.git("init", "-q", "-b", MAIN)
        _write(self.project / "code.txt", "0\n")
        self.git("add", "code.txt")
        self.git("commit", "-q", "-m", "init")

    def _init_store(self) -> dict:
        made = self.committed("st-tracking", "init", "--external", str(self.store))
        assert made["status"] == "created", made
        return made

    def _seed(self, repo_top: Path, prefix: str = "") -> None:
        """The register, the shared file and the resume.yaml, committed in ``repo_top``. An in-repo root also
        ignores its `local/` (the handoff's run directories), as a store does."""
        files = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT, "resume.yaml": RESUME_YAML}
        if self.in_repo:
            files[".gitignore"] = "local/\n*.st-tmp\n"
        for rel, text in files.items():
            _write(self.store / rel, text)
        self.git("add", *(prefix + rel for rel in files), cwd=repo_top)
        self.git("commit", "-q", "-m", "tracking files", cwd=repo_top)

    def _publish(self) -> None:
        """`main` pushed, `origin/HEAD` -> main: the default branch every "ahead" is counted against."""
        self.git("remote", "add", "origin", str(self.base / "work" / "remote.git"))
        self.git("push", "-q", "origin", MAIN)
        self.git("remote", "set-head", "origin", MAIN)

    # -- an arc and its one handoff --
    def an_arc_with_a_handoff(self, name: str, key: str, title: str) -> None:
        """`st-arc start` (a new branch ``name`` from origin/main), one handoff there titled ``title`` — its
        entry's summary is ``<title>.`` — then the project back on `main`. Waits past the previous entry's
        second first: `recent_sessions` sorts on a timestamp cut to the second."""
        self.committed("st-arc", "start", name, "--key", key)
        while int(time.time()) <= self.newest_entry_second:
            time.sleep(0.05)
        fetched = self.run("st-resume", "--region", "arc-status", "--arc", name)
        assert fetched.returncode == 0, fetched.stdout + fetched.stderr
        base = fetched.stdout.splitlines()[0][len("base: "):]
        payload = self.base / "payloads" / f"{name}.md"
        _write(payload, f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\n{title}.\n\n"
                        f"### what_was_done\n- worked\n\n## role: arc-status base: {base}\n{title}\n")
        staged = self.committed("st-handoff", "--payload", str(payload), "--arc", name)
        assert staged["status"] == "stage_ok", staged
        assert self.committed("st-handoff", "--id", staged["handle"])["status"] == "committed"
        written = self._newest_entry(name).written
        self.newest_entry_second = int(written.timestamp())
        self.sessions[name] = written.date().isoformat()
        self.git("switch", "-q", MAIN)

    def _newest_entry(self, arc: str):
        folder = self.store / "arcs" / arc / "sessions"
        newest = max(folder.glob("*.md"), key=lambda path: int(path.name.split("-", 1)[0]))
        return parse_entry(newest.read_text(encoding="utf-8"), source=str(newest))

    # -- what is there --
    def project_state(self) -> dict:
        """Everything a command must leave as it found it in the project — commits, every ref, worktrees,
        where HEAD is, the index and the work tree — and the clone's git FOLDER as the disk has it: the name
        of every file and folder in it and the bytes of its `config` (as tests/test_resume_external.py)."""
        git_folder = Path(self.git("rev-parse", "--path-format=absolute", "--git-common-dir"))
        return {"commits": sorted(self.git("log", "--all", "--format=%H").split()),
                "refs": self.git("for-each-ref", "--format=%(refname) %(objectname)"),
                "worktrees": self.git("worktree", "list", "--porcelain"),
                "on": self.probe("symbolic-ref", "-q", "HEAD"), "head": self.probe("rev-parse", "-q", "--verify", "HEAD"),
                "status": self.git("status", "--porcelain", "--untracked-files=all"),
                "staged": self.git("diff", "--cached"), "unstaged": self.git("diff"),
                "git_folder": _names_under(git_folder), "git_config": (git_folder / "config").read_bytes()}

    def store_state(self) -> dict:
        """Everything a command must leave as it found it in the tracking root: its files and folders as the
        disk has them, its history, refs, branch, index and work tree as git reads them, and, for an external
        store, the names beside it (in-repo that folder is the project, whose `status` shows a stray file)."""
        return {"on_disk": self._store_on_disk(), "git": self._store_git_state(),
                "beside": None if self.in_repo else _listing(self.store.parent)}

    def _store_on_disk(self):
        """Every file AND folder under the tracking root, with its bytes (``None`` when it is no folder)."""
        if not self.store.is_dir():
            return None
        return sorted((p.relative_to(self.store).as_posix(), p.read_bytes() if p.is_file() else None)
                      for p in self.store.rglob("*"))

    def _store_git_state(self):
        """`STORE_GIT_STATE` and `STORE_BRANCH` as git answers them in the tracking root; ``None`` when git
        CANNOT read the folder — the disk is then all there is to compare."""
        if not self.store.is_dir():
            return None
        asked = {name: self.run("git", *args, cwd=self.store) for name, args in STORE_GIT_STATE.items()}
        if any(done.returncode != 0 for done in asked.values()):
            return None
        return {**{name: done.stdout for name, done in asked.items()}, "on": self.probe(*STORE_BRANCH, cwd=self.store)}

    def snapshot(self) -> None:
        """Both repositories as they are — THE one shape of `before`: `(project_state, store_state)`."""
        self.before = (self.project_state(), self.store_state())


# ---- given: the world before the command is asked ------------------------------------------------------

def given_a_project_with_two_open_arcs(tmp_path: Path, engine: Path, *, tracking: str) -> World:
    """This file's world (the module doc), its tracking root `EXTERNAL` or `IN_REPO`."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=tracking)
    for name, key, title in ARCS:
        world.an_arc_with_a_handoff(name, key, title)
    return world


def given_a_project_and_its_tracking_root(tmp_path: Path, engine: Path, *, tracking: str) -> World:
    """The same world WITHOUT its arcs — for a story whose command is refused, or fetches a shared region,
    before any arc is read (a world with its two arcs and their handoffs takes several seconds more)."""
    assert tracking in LAYOUTS, tracking
    return World(tmp_path, engine, in_repo=(tracking == IN_REPO))


def given_what_it_prints_while_the_store_is_usable(world: World, *args: str) -> list:
    """`st-resume <args>` asked BEFORE the store is broken: the lines it prints there (it must print)."""
    summary = world.resume(*args)
    assert (summary.rc, summary.err) == (0, ""), summary
    return summary.lines


def given_a_linked_work_tree(world: World) -> Path:
    """A linked work tree of the project's clone, on a new branch `side` from `main`."""
    tree = world.base / "work" / f"{PROJECT}-{SIDE}"
    world.git("worktree", "add", "-q", "-b", SIDE, str(tree), MAIN)
    return tree


def given_a_schema_1_register_in_the_tracking_root(world: World) -> None:
    """The tracking root's register replaced by a schema-1 one (not committed)."""
    _write(world.store / "handoff" / "registry.yaml", REGISTRY_SCHEMA_1)


def given_a_resume_yaml_that_cannot_be_parsed(world: World) -> None:
    _write(world.store / "resume.yaml", UNPARSEABLE_YAML)


def given_a_resume_yaml_holding(world: World, text: str) -> None:
    """The tracking root's resume.yaml holding ``text`` (not committed; `RESUME_YAML` leaves it as it was)."""
    _write(world.store / "resume.yaml", text)


def given_a_copy_of_resume_yaml_outside_the_store(world: World) -> Path:
    """The store's resume.yaml copied beside the project — for `st-resume --config <it>`."""
    copy = world.base / "elsewhere" / "resume.yaml"
    _write(copy, (world.store / "resume.yaml").read_text(encoding="utf-8"))
    return copy


def given_a_decoy_tracking_folder_at_the_default_root(world: World) -> None:
    """A whole schema-2 tracking folder at the project's DEFAULT root (`.claude`), whose shared status is
    `DECOY_STATUS`: a root resolved to the default instead of the one named would print it."""
    _write(world.project / ".claude" / "handoff" / "registry.yaml", REGISTRY)
    _write(world.project / ".claude" / "context.md", CONTEXT.replace(SHARED_STATUS, DECOY_STATUS))


def given_the_root_named_by_the_environment_alone(world: World) -> None:
    """`git config sessiontracking.root` unset; `SESSION_TRACKING_ROOT` names the store."""
    world.git("config", "--local", "--unset", "sessiontracking.root")
    world.env["SESSION_TRACKING_ROOT"] = str(world.store)


# ---- the kinds of store: builder nouns (each from step 3.2's measurement, `unusable_store_probe.py`) ------

def _tracking_files_copied_into(world: World, folder: Path) -> Path:
    """The store's files (register, shared file, arcs, resume.yaml) copied into ``folder`` — no `.git`, no
    `local/`: pointed at, it LOOKS like a tracking root."""
    shutil.copytree(world.store, folder, ignore=shutil.ignore_patterns(".git", "local"), dirs_exist_ok=True)
    return folder


def _dot_git_replaced(world: World, text: str) -> None:
    """The store's `.git` moved aside (kept beside it under another name), and a new one holding ``text``."""
    (world.store / ".git").rename(world.store / ".git moved aside")
    _write(world.store / ".git", text)


def _a_repository_with_one_commit(world: World, folder: Path) -> Path:
    folder.mkdir(parents=True)
    world.git("init", "-q", "-b", MAIN, cwd=folder)
    _write(folder / "theirs.txt", "theirs\n")
    world.git("add", "theirs.txt", cwd=folder)
    world.git("commit", "-q", "-m", "theirs", cwd=folder)
    return folder


def a_store_whose_git_data_is_gone(world: World) -> World:
    world.git_data.rename(world.git_data.with_name("proj moved-aside.git"))
    return world


def _files_below(folder: Path) -> list:
    """Every file below ``folder`` but git's, as a path relative to it — to be added BY NAME."""
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*")
                  if path.is_file() and ".git" not in path.relative_to(folder).parts)


def a_pointer_at_a_repository_holding_the_tracking_files(world: World) -> World:
    """An ordinary repository — its git data inside it — holding a copy of the files, committed."""
    repository = _tracking_files_copied_into(world, world.base / "a repository")
    world.git("init", "-q", "-b", MAIN, cwd=repository)
    world.git("add", "--", *_files_below(repository), cwd=repository)
    world.git("commit", "-q", "-m", "tracking files", cwd=repository)
    world.point_at(repository)
    return world


def a_store_whose_dot_git_is_no_pointer(world: World) -> World:
    _dot_git_replaced(world, "this is no gitdir line\n")
    return world


def a_pointer_at_a_plain_copy_of_the_tracking_files(world: World) -> World:
    world.point_at(_tracking_files_copied_into(world, world.base / "plain copy"))
    return world


def a_pointer_at_another_repositorys_linked_work_tree(world: World) -> World:
    """A linked work tree of a repository that is not the project, holding a copy of the files."""
    other = _a_repository_with_one_commit(world, world.base / "elsewhere" / "other")
    tree = world.base / "elsewhere" / "other-wt"
    world.git("worktree", "add", "-q", str(tree), "-b", "wt", cwd=other)
    world.point_at(_tracking_files_copied_into(world, tree))
    return world


def a_pointer_at_a_checkout_whose_git_data_names_its_work_tree(world: World) -> World:
    """A repository set up by hand the way a submodule is — git data outside, `core.worktree` set — holding a
    copy of the files."""
    folder, data = world.base / "handmade" / "checkout", world.base / "handmade" / "data.git"
    folder.mkdir(parents=True)
    world.git("init", "-q", "-b", MAIN, f"--separate-git-dir={data}", str(folder), cwd=folder)
    world.git("config", "core.worktree", str(folder), cwd=folder)
    _write(folder / "notes.md", "mine\n")
    world.git("add", "notes.md", cwd=folder)
    world.git("commit", "-q", "-m", "notes", cwd=folder)
    world.point_at(_tracking_files_copied_into(world, folder))
    return world


def a_store_on_a_detached_head(world: World) -> World:
    world.git("switch", "-q", "--detach", cwd=world.store)
    return world


def a_store_whose_git_data_git_will_not_take(world: World) -> World:
    """The pointer names a folder that EXISTS — so the store classifies as one — but is no git data."""
    empty = world.base / "empty.git"
    empty.mkdir()
    _dot_git_replaced(world, f"gitdir: {empty}\n")
    return world


def a_store_whose_folder_is_gone(world: World) -> World:
    world.store.rename(world.store.with_name("proj moved aside"))
    return world


def a_pointer_at_an_empty_folder(world: World) -> World:
    folder = world.base / "empty folder"
    folder.mkdir()
    world.point_at(folder)
    return world


def a_pointer_at_a_file(world: World) -> World:
    _write(world.base / "a file", "not a folder\n")
    world.point_at(world.base / "a file")
    return world


def a_pointer_at_a_plain_folder_without_them(world: World) -> World:
    _write(world.base / "plain folder" / "notes.txt", "unrelated\n")
    world.point_at(world.base / "plain folder")
    return world


def a_usable_store(world: World) -> World:
    """The store as `st-tracking init` made it: nothing refuses it."""
    return world


def a_store_whose_git_data_names_an_extension_no_git_knows(world: World) -> World:
    """`core.repositoryformatversion = 1` and `AN_EXTENSION_NO_GIT_KNOWS` in the store's git data: git refuses the
    data, and says why on two lines."""
    config = str(world.git_data / "config")
    world.git("config", "-f", config, "core.repositoryformatversion", "1")
    world.git("config", "-f", config, AN_EXTENSION_NO_GIT_KNOWS, "true")
    return world


# ---- roots the chain cannot be asked about (it RAISES there); each from step 3.2's review (D-1, G1-F1, G1-F2) ----

def _a_symlink_loop(first: Path, second: Path) -> None:
    """``first`` a symbolic link to ``second``, a link back to ``first`` — skipped where links cannot be made."""
    try:
        first.symlink_to(second)
        second.symlink_to(first)
    except OSError as exc:
        pytest.skip(f"symbolic links cannot be made here: {exc}")


def a_default_root_that_is_a_symlink_loop(world: World) -> World:
    """In-repo with NO setting: the project's default root `.claude` is a symbolic link to a link back to it. The
    world's `.tracking/` is moved aside first (renamed beside the project): it holds a register, which the lookup
    finds before `.claude` since T-171 (AB-D26)."""
    world.git("config", "--local", "--unset", "sessiontracking.root")
    (world.project / ".tracking").rename(world.base / "tracking-moved-aside")
    world.store = world.project / ".claude"
    _a_symlink_loop(world.store, world.project / "loop-b")
    return world


def a_pointer_at_a_symlink_loop(world: World) -> World:
    _a_symlink_loop(world.base / "loop-a", world.base / "loop-b")
    world.point_at(world.base / "loop-a")
    return world


#: The stores a handoff refuses whose files are still there to read — the builder, and the sentence's own words.
STORES_THE_SUMMARY_STILL_READS = {
    "git-data-gone": (a_store_whose_git_data_is_gone, (HISTORY_MISSING,)),
    "a-repository": (a_pointer_at_a_repository_holding_the_tracking_files, (REPOSITORY_INSIDE, NOT_A_STORE)),
    "dot-git-no-pointer": (a_store_whose_dot_git_is_no_pointer, (NO_GITDIR_POINTER, NOT_A_STORE)),
    "a-plain-copy": (a_pointer_at_a_plain_copy_of_the_tracking_files, (NON_EMPTY_FOLDER, NOT_A_STORE)),
    "another-repositorys-work-tree": (a_pointer_at_another_repositorys_linked_work_tree, (LINKED_ELSEWHERE,)),
    "core-worktree-set": (a_pointer_at_a_checkout_whose_git_data_names_its_work_tree, (OWN_WORK_TREE_SET,)),
    "detached-head": (a_store_on_a_detached_head, (DETACHED_STORE,)),
    "git-data-git-will-not-take": (a_store_whose_git_data_git_will_not_take, (DATA_NOT_TAKEN,)),
}
#: The stores with nothing to read — the builder, and the sentence's own words.
STORES_WITH_NOTHING_TO_READ = {
    "folder-gone": (a_store_whose_folder_is_gone, (DOES_NOT_EXIST, STALE_POINTER)),
    "empty-folder": (a_pointer_at_an_empty_folder, (EMPTY_FOLDER,)),
    "a-file": (a_pointer_at_a_file, (NOT_A_FOLDER,)),
    "plain-folder-without-them": (a_pointer_at_a_plain_folder_without_them, (NON_EMPTY_FOLDER, NOT_A_STORE)),
}


# ---- what a WRITER says in the same world: the store's sentence, word for word --------------------------

def the_sentence_st_arc_refuses_with(world: World, cwd: Path = None) -> str:
    """`st-arc list --json` asked in the world as it now is: it asks the same chain and must refuse
    (`error`, exit 2); its reason is the store's sentence."""
    rc, result = world.answered("st-arc", "list", "--json", cwd=cwd)
    assert (rc, result.get("status")) == (2, "error"), result
    return result["reason"]


def as_the_command_refuses_with_it(command: str, the_sentence: str) -> str:
    """The store's sentence as ``command`` (a name in `COMMANDS`) refuses with it: a fetch says first that the
    region is not printed (`REGION_LEAD_IN`); a summary says the sentence alone."""
    return (REGION_LEAD_IN if command == "region" else "") + the_sentence


# ---- when: the command is asked (both repositories are snapshot first) ----------------------------------

def when_st_resume(world: World, *args: str, cwd: Path = None) -> Summary:
    world.snapshot()
    return world.resume(*args, cwd=cwd)


def when_st_resume_names_a_project_folder_that_is_not_there(world: World, *args: str, root: Path) -> Summary:
    """`st-resume --repo-root <a folder that does not exist> <args>`, the tracking root named by
    `SESSION_TRACKING_ROOT` (``root``), run from the world's own folder."""
    world.snapshot()
    world.env["SESSION_TRACKING_ROOT"] = str(root)
    return world.resume("--repo-root", str(world.base / "no such project"), *args, cwd=world.base)


def when_st_resume_while_the_root_cannot_be_listed(world: World, *args: str) -> Summary:
    """`st-resume <args>` while the tracking root's mode is `SEARCHED_NOT_LISTED`. Both repositories are snapshot
    BEFORE the mode changes (the snapshot lists the root) and the mode is restored in a `finally`, so
    `then_nothing_was_written` can list it again. Skipped where the mode does not bind (as root, or on a filesystem
    that ignores modes)."""
    world.snapshot()
    mode = stat.S_IMODE(world.store.stat().st_mode)
    world.store.chmod(SEARCHED_NOT_LISTED)
    try:
        _skip_unless_it_cannot_be_listed(world.store)
        return world.resume(*args)
    finally:
        world.store.chmod(mode)


def _skip_unless_it_cannot_be_listed(folder: Path) -> None:
    try:
        os.listdir(folder)
    except PermissionError:
        return
    pytest.skip(f"{folder} can still be listed at mode {SEARCHED_NOT_LISTED:o}: the mode does not bind here")


def when_st_resume_while_the_stores_branch_name_is_not_utf8(world: World, *args: str) -> Summary:
    """`st-resume <args>` while the store's branch is named `A_BRANCH_NAME_NOT_UTF8`. Both repositories are snapshot
    BEFORE the rename (the snapshot reads the store's refs as UTF-8) and the name is restored in a `finally`.
    Skipped where git or the filesystem refuses such a name — or where it cannot even be passed or echoed back."""
    world.snapshot()
    try:
        renamed = world.run("git", "branch", "-m", MAIN, A_BRANCH_NAME_NOT_UTF8, cwd=world.store).returncode == 0
    except UnicodeError:
        renamed = False
    if not renamed:
        pytest.skip(f"the store's branch cannot be named {A_BRANCH_NAME_NOT_UTF8!r} here")
    try:
        return world.resume(*args)
    finally:
        world.git("branch", "-m", A_BRANCH_NAME_NOT_UTF8, MAIN, cwd=world.store)


# ---- then: the three kinds of assertion ------------------------------------------------------------------

def then_it_printed(summary: Summary, *lines: str) -> None:
    """Exit 0, nothing on stderr, and stdout is EXACTLY ``lines``."""
    assert (summary.rc, summary.err) == (0, ""), summary.err
    assert summary.lines == list(lines)


def then_it_printed_under_one_warning(summary: Summary, *, the_sentence: str, saying_each: tuple, over: list) -> None:
    """Exit 0, nothing on stderr; the FIRST line is `LEAD_IN` plus ``the_sentence`` word for word, holding each
    of ``saying_each``; no other line starts with `LEAD_IN`; and under it, the summary ``over`` — whole."""
    assert (summary.rc, summary.err) == (0, ""), summary.err
    assert summary.lines[:1] == [LEAD_IN + the_sentence], summary.lines[:2]
    assert all(words in summary.lines[0] for words in saying_each), summary.lines[0]
    assert sum(line.startswith(LEAD_IN) for line in summary.lines) == 1, summary.lines
    assert over and summary.lines[1:] == over


def then_its_one_warning_line_holds_the_words_of(summary: Summary, *, the_sentence: str, over: list) -> None:
    """``the_sentence`` holds NO line break — git's two lines are folded where the writer's sentence is made (T-175);
    exit 0, nothing on stderr; the FIRST line
    is `LEAD_IN` plus the sentence's words — compared word by word, as the line folds the sentence's breaks; no
    other line starts with `LEAD_IN`; and under it, the summary ``over``, whole — no line spilled from the sentence."""
    assert "\n" not in the_sentence, "the writer's sentence holds a line break: git's words were not folded in it"
    assert (summary.rc, summary.err) == (0, ""), summary.err
    assert summary.lines[:1] and summary.lines[0].startswith(LEAD_IN), summary.lines[:2]
    assert summary.lines[0][len(LEAD_IN):].split() == the_sentence.split(), summary.lines[0]
    assert sum(line.startswith(LEAD_IN) for line in summary.lines) == 1, summary.lines
    assert over and summary.lines[1:] == over


def then_it_refused(summary: Summary, *, saying_each: tuple, the_sentence: str = None, not_saying: tuple = ()) -> None:
    """Exit 2, nothing on stdout, and ONE `st-resume: …` line on stderr — never a traceback — holding every one
    of ``saying_each`` and none of ``not_saying``; with ``the_sentence``, that line is exactly it."""
    assert (summary.rc, summary.lines) == (2, []), summary
    assert summary.err.startswith("st-resume: ") and "Traceback" not in summary.err, summary.err
    assert summary.err.count("\n") == 1, summary.err
    assert all(words in summary.err for words in saying_each), summary.err
    assert not any(words in summary.err for words in not_saying), summary.err
    assert the_sentence is None or summary.err == f"st-resume: {the_sentence}\n", summary.err


def then_nothing_was_written(world: World) -> None:
    """`st-resume` reads: both repositories, the clone's git folder and its `config`, the tracking root and
    what is beside it are exactly as they were when it was asked."""
    assert world.project_state() == world.before[0], "the project changed"
    assert world.store_state() == world.before[1], "the tracking root changed"


# What a usable root prints from `main` in this file's world — measured on the engine before step 3.2
# (`fd4e8c2`), in both layouts: the titles of resume.yaml's two steps, alpha's own summary's first lines.
ARCS_TITLE, RECENT_TITLE = "-- arcs --", "-- recent --"
ALPHA_FROM_MAIN = ("arc 'alpha' (ZA): open, bound to branch 'alpha' — this checkout is on 'main'. A handoff for the arc "
                   "is refused here: switch to 'alpha', or move the arc here with `st-arc bind alpha`.")
#: In-repo only: alpha's scaffold and handoff commits are on its branch, which `main` lacks, and its record is
#: read from that branch's ref.
ALPHAS_BRANCH_HOLDS_TWO = ("! refs/heads/alpha holds 2 commits this branch lacks: bound here, the arc would leave "
                           "them behind — merge it first. (Refs are read as they are; nothing was fetched.)")
ALPHA_READ_FROM_ITS_BRANCH = ("(arc 'alpha' is not in this checkout: read from refs/heads/alpha, as that ref is — "
                              "nothing was fetched)")


def what_a_usable_root_prints(world: World, command: str) -> list:
    """What ``command`` (a name in `COMMANDS`) prints from `main` in this file's world when nothing is wrong."""
    ahead = 2 if world.in_repo else 0
    recent = [RECENT_TITLE, f"- {world.sessions[BETA]} ZB#1 — Beta first: Beta first.",
              f"- {world.sessions[ALPHA]} ZA#1 — Alpha first: Alpha first."]
    read_from_its_branch = [ALPHAS_BRANCH_HOLDS_TWO, ALPHA_READ_FROM_ITS_BRANCH] if world.in_repo else []
    return {
        "summary": [ARCS_TITLE, f"ZA alpha — open, `alpha`, {ahead} ahead of origin/main",
                    f"ZB beta — open, `beta`, {ahead} ahead of origin/main", *recent],
        "arc-summary": [ALPHA_FROM_MAIN, *read_from_its_branch, *recent],
        "region": [f"base: {SHARED_STATUS_BASE}", SHARED_STATUS.rstrip("\n")],
    }[command]


# ---- in-process: the world's environment, for the structural pin at the end --------------------------

def _as_the_world(monkeypatch, world: World) -> None:
    """The world's environment for an IN-PROCESS command: its git identity and config, its home, its cwd."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    for name, value in world.env.items():
        if name.startswith("GIT_") or name in ("HOME", "LOCALAPPDATA"):
            monkeypatch.setenv(name, value)
    monkeypatch.chdir(world.project)


# ==== the stories =========================================================================================

# ---- the stores the summary still reads: a state -> one verdict (5.1 item 4, 5.2) --------------------------

@pytest.mark.parametrize("command", SUMMARIES)
@pytest.mark.parametrize("kind", list(STORES_THE_SUMMARY_STILL_READS))
def test_a_store_a_handoff_would_refuse_still_gives_the_whole_summary_under_one_warning_line(tmp_path, engine, kind,
                                                                                            command):
    """The summary as the usable store printed it, whole, under ONE `!` line: the writer's sentence."""
    world = given_a_project_with_two_open_arcs(tmp_path, engine, tracking=EXTERNAL)
    usable_summary = given_what_it_prints_while_the_store_is_usable(world, *COMMANDS[command])
    a_store_that_is, own_words = STORES_THE_SUMMARY_STILL_READS[kind]
    a_store_that_is(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    summary = when_st_resume(world, *COMMANDS[command])

    then_it_printed_under_one_warning(summary, the_sentence=the_sentence, saying_each=own_words, over=usable_summary)
    then_nothing_was_written(world)


@pytest.mark.parametrize("command", SUMMARIES)
def test_a_sentence_on_two_lines_still_gives_one_warning_line(tmp_path, engine, command):
    """5.2: the `!` line is ONE line. Git refuses data naming an extension it does not know in two lines, and the
    writer's sentence carries them; the line folds them — same words, no line spilled under it."""
    world = given_a_project_with_two_open_arcs(tmp_path, engine, tracking=EXTERNAL)
    usable_summary = given_what_it_prints_while_the_store_is_usable(world, *COMMANDS[command])
    a_store_whose_git_data_names_an_extension_no_git_knows(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    summary = when_st_resume(world, *COMMANDS[command])

    then_its_one_warning_line_holds_the_words_of(summary, the_sentence=the_sentence, over=usable_summary)
    then_nothing_was_written(world)


# ---- the stores with nothing to read: refused in the store's words, on all three commands (5.1 item 1, 5.4) ---

@pytest.mark.parametrize("command", list(COMMANDS))
@pytest.mark.parametrize("kind", list(STORES_WITH_NOTHING_TO_READ))
def test_a_store_with_nothing_to_read_is_refused_in_the_store_checks_words_not_file_not_found(tmp_path, engine, kind,
                                                                                             command):
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    a_store_that_is, own_words = STORES_WITH_NOTHING_TO_READ[kind]
    a_store_that_is(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    summary = when_st_resume(world, *COMMANDS[command])

    then_it_refused(summary, saying_each=own_words, the_sentence=as_the_command_refuses_with_it(command, the_sentence),
                    not_saying=(FILE_NOT_FOUND,))
    then_nothing_was_written(world)


# ---- `--region` refuses every store a handoff refuses (5.4) ---------------------------------------------------

@pytest.mark.parametrize("kind", list(STORES_THE_SUMMARY_STILL_READS))
def test_a_region_is_not_fetched_from_a_store_a_handoff_would_refuse(tmp_path, engine, kind):
    """Not even the `base:` line: a base handed out there is one no handoff could use."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    a_store_that_is, own_words = STORES_THE_SUMMARY_STILL_READS[kind]
    a_store_that_is(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    summary = when_st_resume(world, *COMMANDS["region"])

    then_it_refused(summary, saying_each=own_words, the_sentence=REGION_LEAD_IN + the_sentence)
    then_nothing_was_written(world)


def test_a_region_is_fetched_from_the_store_git_config_names(tmp_path, engine):
    """A usable store named by git config is the root `--region` reads — not the project's default root."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    given_a_decoy_tracking_folder_at_the_default_root(world)

    summary = when_st_resume(world, *COMMANDS["region"])

    then_it_printed(summary, f"base: {SHARED_STATUS_BASE}", SHARED_STATUS.strip())
    then_nothing_was_written(world)


def test_a_region_is_fetched_from_the_store_the_environment_names(tmp_path, engine):
    """A usable store named by `SESSION_TRACKING_ROOT` alone is the root `--region` reads."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    given_a_decoy_tracking_folder_at_the_default_root(world)
    given_the_root_named_by_the_environment_alone(world)

    summary = when_st_resume(world, *COMMANDS["region"])

    then_it_printed(summary, f"base: {SHARED_STATUS_BASE}", SHARED_STATUS.strip())
    then_nothing_was_written(world)


#: `--region` asked for what the store's files lack — each with its arguments and the FETCH's own words, which a
#: refusal made before the fetch never reaches.
REGIONS_THE_STORE_LACKS = {
    "a-role-the-register-lacks": (("--region", NO_SUCH_ROLE), (THE_REGISTER_HAS_NO_SUCH_ROLE,)),
    "an-arc-role-of-an-arc-not-there": (("--region", "arc-status", "--arc", NO_SUCH_ARC), (NO_SUCH_FILE,)),
}


@pytest.mark.parametrize("case", list(REGIONS_THE_STORE_LACKS))
def test_a_region_the_store_lacks_is_refused_in_the_stores_words_before_any_fetch(tmp_path, engine, case):
    """5.4: under a finding the register loads, schema 1 is checked, then the finding refuses — before the fetch."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    a_store_on_a_detached_head(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)
    args, the_fetchs_words = REGIONS_THE_STORE_LACKS[case]

    summary = when_st_resume(world, *args)

    then_it_refused(summary, saying_each=(DETACHED_STORE,), the_sentence=REGION_LEAD_IN + the_sentence,
                    not_saying=the_fetchs_words)
    then_nothing_was_written(world)


# ---- T-185: an in-repo root named by its absolute path, seen from a LINKED work tree (5.3) ----------------------

@pytest.mark.parametrize("command", list(COMMANDS))
def test_from_a_linked_work_tree_an_in_repo_root_named_by_its_absolute_path_is_refused(tmp_path, engine, command):
    """The root is the MAIN checkout's: its files are that checkout's, so nothing is read past the finding."""
    world = given_a_project_with_two_open_arcs(tmp_path, engine, tracking=IN_REPO)
    linked_tree = given_a_linked_work_tree(world)
    the_sentence = the_sentence_st_arc_refuses_with(world, cwd=linked_tree)

    summary = when_st_resume(world, *COMMANDS[command], cwd=linked_tree)

    then_it_refused(summary, saying_each=(ANOTHER_WORK_TREE, str(world.project)),
                    the_sentence=as_the_command_refuses_with_it(command, the_sentence))
    then_nothing_was_written(world)


#: Two arcs named — positionally and by `--arc` — on the summary and on a fetch.
TWO_ARCS_NAMED = {"summary": (ALPHA, "--arc", BETA), "region": ("--region", "current-status", ALPHA, "--arc", BETA)}


@pytest.mark.parametrize("command", list(TWO_ARCS_NAMED))
def test_from_a_linked_work_tree_naming_two_arcs_keeps_its_own_refusal_as_before_step_3_2(tmp_path, engine, command):
    """Characterization, green on the engine before step 3.2: the command line is read before the store's finding
    refuses anything, so "two arcs" keeps its words there too."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=IN_REPO)
    linked_tree = given_a_linked_work_tree(world)

    summary = when_st_resume(world, *TWO_ARCS_NAMED[command], cwd=linked_tree)

    then_it_refused(summary, saying_each=(NAMES_TWO_ARCS,), not_saying=(ANOTHER_WORK_TREE,))
    then_nothing_was_written(world)


@pytest.mark.parametrize("command", list(COMMANDS))
def test_from_the_main_checkout_the_same_root_is_read_with_no_warning_line(tmp_path, engine, command):
    """The control of the test above: the same world, asked from the checkout the root is in."""
    world = given_a_project_with_two_open_arcs(tmp_path, engine, tracking=IN_REPO)
    given_a_linked_work_tree(world)

    summary = when_st_resume(world, *COMMANDS[command])

    then_it_printed(summary, *what_a_usable_root_prints(world, command))
    then_nothing_was_written(world)


# ---- the order: a schema-1 register keeps its own refusal; only the two LOADS take the store's (5.1 items 1-3) ---

@pytest.mark.parametrize("command", ["summary", "region"])
def test_a_schema_1_register_in_a_store_a_handoff_would_refuse_keeps_its_own_refusal(tmp_path, engine, command):
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    given_a_schema_1_register_in_the_tracking_root(world)
    a_store_on_a_detached_head(world)

    summary = when_st_resume(world, *COMMANDS[command])

    then_it_refused(summary, saying_each=(SCHEMA_1,), not_saying=(DETACHED_STORE,))
    then_nothing_was_written(world)


@pytest.mark.parametrize("command", ["summary", "region"])
def test_a_schema_1_register_whose_root_is_in_another_work_tree_says_schema_1_as_before_step_3_2(tmp_path, engine,
                                                                                               command):
    """Characterization, green on the engine before step 3.2: the schema-1 check comes BEFORE T-185's refusal."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=IN_REPO)
    linked_tree = given_a_linked_work_tree(world)
    given_a_schema_1_register_in_the_tracking_root(world)

    summary = when_st_resume(world, *COMMANDS[command], cwd=linked_tree)

    then_it_refused(summary, saying_each=(SCHEMA_1,), not_saying=(ANOTHER_WORK_TREE,))
    then_nothing_was_written(world)


@pytest.mark.parametrize("command", ["summary", "region"])
def test_a_schema_1_register_at_an_in_repo_root_that_is_not_the_default_keeps_its_own_refusal(tmp_path, engine,
                                                                                               command):
    """Characterization, green on the engine before step 3.2 — the control with NO finding: an in-repo root asks no
    store, so the refusal is the register's own (`--region`: `region.fetch_region`'s)."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=IN_REPO)
    given_a_schema_1_register_in_the_tracking_root(world)

    summary = when_st_resume(world, *COMMANDS[command])

    then_it_refused(summary, saying_each=(SCHEMA_1,), not_saying=(ANOTHER_WORK_TREE,))
    then_nothing_was_written(world)


def test_a_register_that_is_not_there_is_refused_in_the_stores_words_when_resume_yaml_is_given_by_flag(tmp_path,
                                                                                                       engine):
    """resume.yaml loads (`--config`); the register's load fails — the second load is replaced too."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    copy = given_a_copy_of_resume_yaml_outside_the_store(world)
    a_store_whose_folder_is_gone(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    summary = when_st_resume(world, "--config", str(copy))

    then_it_refused(summary, saying_each=(STALE_POINTER,), the_sentence=the_sentence, not_saying=(FILE_NOT_FOUND,))
    then_nothing_was_written(world)


def test_a_resume_yaml_that_cannot_be_parsed_in_a_store_whose_only_fault_is_a_detached_head_is_refused_in_the_stores_words(
        tmp_path, engine):
    """ANY failed load under a finding is refused in the store's sentence, not only a missing file (brief 5.1 item 1)
    — the user's ruling of 2026-12-11, kept (AB-D27 (a)): a malformed resume.yaml in a store whose only fault is a
    detached HEAD reports the HEAD, and the YAML error shows only once the store is mended. As `st-handoff` and
    `st-arc` do with any register that does not load."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    given_a_resume_yaml_that_cannot_be_parsed(world)
    a_store_on_a_detached_head(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    summary = when_st_resume(world)

    then_it_refused(summary, saying_each=(DETACHED_STORE,), the_sentence=the_sentence, not_saying=(INVALID_YAML,))
    then_nothing_was_written(world)


#: Refusals of the summary that are not a failed load (5.1 item 1: "an arc that is not there, an arc named twice, a
#: step that cannot run keep their own words") — each with what resume.yaml holds, the arguments that reach it and
#: its own words. Every one is raised AFTER both loads succeeded.
OTHER_REFUSALS = {
    "an-arc-the-store-does-not-hold": (RESUME_YAML, (NO_SUCH_ARC,), (NOT_IN_THE_STORE,)),
    "two-arcs-named": (RESUME_YAML, (ALPHA, "--arc", BETA), (NAMES_TWO_ARCS,)),
    "an-arc-name-that-is-no-folder": (RESUME_YAML, (AN_ARC_NAME_THAT_IS_NO_FOLDER,), (NOT_ONE_FOLDER_NAME,)),
    "a-step-that-cannot-run": (RESUME_YAML_WITH_A_STEP_THAT_CANNOT_RUN, (), (A_STEP_NAMING_NO_ROLE,)),
}


@pytest.mark.parametrize("case", list(OTHER_REFUSALS))
def test_under_a_store_a_handoff_would_refuse_the_summarys_other_refusals_keep_their_own_words(tmp_path, engine, case):
    resume_yaml, args, own_words = OTHER_REFUSALS[case]
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    given_a_resume_yaml_holding(world, resume_yaml)
    a_store_on_a_detached_head(world)

    summary = when_st_resume(world, *args)

    then_it_refused(summary, saying_each=own_words, not_saying=(DETACHED_STORE,))
    then_nothing_was_written(world)


# ---- the controls: a usable store and an in-repo root print no warning line ------------------------------------

@pytest.mark.parametrize("command", list(COMMANDS))
@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_usable_store_and_an_in_repo_root_print_no_warning_line(tmp_path, engine, layout, command):
    world = given_a_project_with_two_open_arcs(tmp_path, engine, tracking=layout)

    summary = when_st_resume(world, *COMMANDS[command])

    then_it_printed(summary, *what_a_usable_root_prints(world, command))
    then_nothing_was_written(world)


# ---- asking first makes no ending worse: `--repo-root` naming a folder that does not exist (brief 7.1) ----------
# Characterized on the engine before step 3.2: with the environment naming an ABSENT folder every command said
# "File not found" (exit 2); naming a USABLE store, the two summaries ended in a TRACEBACK (`subprocess`'s `cwd`, a
# finding reported, not fixed here) and `--region` printed. The store is asked first now, and that ask raises
# nothing there (`init.find_clone` turns the missing folder into "no repository").

@pytest.mark.parametrize("command", list(COMMANDS))
def test_for_a_project_folder_that_is_not_there_a_root_that_is_gone_is_refused_in_the_store_checks_words(tmp_path,
                                                                                                        engine, command):
    """The store is asked before anything loads, and a missing project folder does not stop it saying the pointer
    is stale."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    gone_root = world.base / "no such store"

    summary = when_st_resume_names_a_project_folder_that_is_not_there(world, *COMMANDS[command], root=gone_root)

    then_it_refused(summary, saying_each=(DOES_NOT_EXIST, STALE_POINTER, str(gone_root), "$SESSION_TRACKING_ROOT"),
                    not_saying=(FILE_NOT_FOUND,))
    then_nothing_was_written(world)


def test_for_a_project_folder_that_is_not_there_a_usable_store_still_gives_its_region(tmp_path, engine):
    """Characterization, green on the engine before step 3.2."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)

    summary = when_st_resume_names_a_project_folder_that_is_not_there(world, *COMMANDS["region"], root=world.store)

    then_it_printed(summary, f"base: {SHARED_STATUS_BASE}", SHARED_STATUS.strip())
    then_nothing_was_written(world)


# ---- asking first makes no ending worse: roots the chain cannot be asked about (review D-1, G1-F1, G1-F2) -------
# Characterized on the engine before step 3.2 (fix round, K8): there a symlink loop and an empty root that can be
# searched but not listed said "File not found" (exit 2); a root holding the files that cannot be listed, and a
# usable store whose branch name is not UTF-8, printed (exit 0). The chain RAISES on each (`Path.resolve`'s
# `RuntimeError`, `iterdir`'s `PermissionError`, a strict UTF-8 decode), and the reader goes on as before, with NO
# finding. Each world is built first — its arcs by the real `st-arc` and `st-handoff`, which ask the same chain and
# would crash there (T-191) — and broken after.

@pytest.mark.parametrize("command", ["summary", "region"])
def test_an_in_repo_default_root_that_is_a_symlink_loop_is_a_project_not_tracked(tmp_path, engine, command):
    # Reversed by step 4.2 (AB-D37 (5)) — and renamed (it was `…_still_says_file_not_found`; the table's
    # XU_LOOP_IN_REPO follows): a `.claude` that is a symlink loop holds no
    # register (`os.stat` says ELOOP: not there) and no setting names a root, so the project is NOT TRACKED, and the
    # command says so — it said "File not found: <the root>/…". Never a traceback, nothing written, as before.
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=IN_REPO)
    a_default_root_that_is_a_symlink_loop(world)

    summary = when_st_resume(world, *COMMANDS[command])

    then_it_refused(summary, saying_each=(f"{world.project} is not tracked: it holds no register",),
                    not_saying=(FILE_NOT_FOUND,))
    then_nothing_was_written(world)


@pytest.mark.parametrize("command", list(COMMANDS))
def test_an_external_root_that_is_a_symlink_loop_still_says_file_not_found(tmp_path, engine, command):
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    a_pointer_at_a_symlink_loop(world)

    summary = when_st_resume(world, *COMMANDS[command])

    then_it_refused(summary, saying_each=(FILE_NOT_FOUND, str(world.store)))
    then_nothing_was_written(world)


@pytest.mark.parametrize("command", list(COMMANDS))
def test_an_empty_root_that_can_be_searched_but_not_listed_still_says_file_not_found(tmp_path, engine, command):
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    a_pointer_at_an_empty_folder(world)

    summary = when_st_resume_while_the_root_cannot_be_listed(world, *COMMANDS[command])

    then_it_refused(summary, saying_each=(FILE_NOT_FOUND, str(world.store)))
    then_nothing_was_written(world)


@pytest.mark.parametrize("command", list(COMMANDS))
def test_a_root_holding_the_files_that_can_be_searched_but_not_listed_prints_as_before(tmp_path, engine, command):
    """As before step 3.2: no `!` line — the chain could not be asked, so there is no finding to print."""
    world = given_a_project_with_two_open_arcs(tmp_path, engine, tracking=EXTERNAL)
    usable_summary = given_what_it_prints_while_the_store_is_usable(world, *COMMANDS[command])
    a_pointer_at_a_plain_copy_of_the_tracking_files(world)

    summary = when_st_resume_while_the_root_cannot_be_listed(world, *COMMANDS[command])

    then_it_printed(summary, *usable_summary)
    then_nothing_was_written(world)


@pytest.mark.parametrize("command", list(COMMANDS))
def test_a_usable_store_whose_branch_name_is_not_utf8_prints_as_before(tmp_path, engine, command):
    world = given_a_project_with_two_open_arcs(tmp_path, engine, tracking=EXTERNAL)
    usable_summary = given_what_it_prints_while_the_store_is_usable(world, *COMMANDS[command])

    summary = when_st_resume_while_the_stores_branch_name_is_not_utf8(world, *COMMANDS[command])

    then_it_printed(summary, *usable_summary)
    then_nothing_was_written(world)


# ---- the store is asked ONCE per command (5.1, 5.4) ------------------------------------------------------------
# The boundary of the DSL (rule 3): a structural pin of how often the chain is asked — imperative on purpose. It
# runs `cli.main` in this process, in the world's environment, with BOTH names the chain is asked by replaced by ONE
# spy that counts and answers as the chain does: `cli`'s own, and `store.usable`'s, which `check_usable_store`
# calls (a spy on `cli`'s name counts `cli`'s calls only).

#: Three stores: one nothing refuses (every later ask is reached), one a handoff refuses whose files load, one with
#: nothing to load.
STORES_ASKED_ONCE = {"usable": a_usable_store, "the-loads-succeed": a_store_on_a_detached_head,
                     "a-load-fails": a_store_whose_folder_is_gone}


@pytest.mark.parametrize("command", list(COMMANDS))
@pytest.mark.parametrize("kind", list(STORES_ASKED_ONCE))
def test_one_command_asks_the_store_once(tmp_path, engine, monkeypatch, capsys, kind, command):
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)
    STORES_ASKED_ONCE[kind](world)
    the_chain = usable.store_finding
    calls = []

    def spy_store_finding(roots):
        calls.append(roots)
        return the_chain(roots)

    monkeypatch.setattr(cli, "store_finding", spy_store_finding)
    monkeypatch.setattr(usable, "store_finding", spy_store_finding)
    _as_the_world(monkeypatch, world)
    world.snapshot()
    cli.main(list(COMMANDS[command]))
    capsys.readouterr()
    assert len(calls) == 1, f"the store was asked {len(calls)} times: {calls}"
    then_nothing_was_written(world)


# ---- in-repo, the chain runs no git (5.5) ------------------------------------------------------------------------
# Structural, imperative on purpose: `subprocess.run` replaced by a function that FAILS the test when called (the
# shape of tests/test_handoff_external.py's in-repo runs-folder pin); the in-repo answer must come before any git.

def test_an_in_repo_root_is_answered_without_running_git(tmp_path, monkeypatch):
    def git_was_run(*args, **kwargs):
        raise AssertionError(f"git was run for an in-repo root: {args}")

    monkeypatch.setattr(subprocess, "run", git_was_run)
    assert usable.store_finding(Roots.in_repo_default(tmp_path)) is None


# ---- the reader's guard takes only what the chain raises where the loads would have answered (K8) ---------------
# Structural, imperative on purpose: `cli.store_finding` replaced by one that raises an error OUTSIDE the three
# classes the guard takes — `gitio.StoreError`, a plain `Exception` — which must reach the caller, from the summary
# and from the fetch.

@pytest.mark.parametrize("command", ["summary", "region"])
def test_a_chain_that_raises_anything_else_is_not_swallowed(tmp_path, engine, monkeypatch, command):
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=EXTERNAL)

    def a_chain_that_raises(roots):
        raise StoreError("a store path reached the project's adapter")

    monkeypatch.setattr(cli, "store_finding", a_chain_that_raises)
    _as_the_world(monkeypatch, world)

    with pytest.raises(StoreError):
        cli.main(list(COMMANDS[command]))
