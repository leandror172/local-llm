"""Every command takes its project to be the TOP of the work tree it names, and compares two paths by IDENTITY, not
by spelling (T-190; the user's ruling of 2026-12-11, AB-D27 (h); measured first in
`.claude/local/session-arcs-phase3/reports/T-190-0-measure-report.md` and `T-190-0-gap-report.md`).

A DOOR names the project, or its tracking root, in a way that differs from its CONTROL only in how it is spelled. A
test runs the commands through the door and through its control and compares them:

| door | its control | the world |
|---|---|---|
| `--repo-root <top>/sub`, run from `sub` | `--repo-root <top>`, run from the top | the default root; the main checkout's `.claude` named by its absolute path in git config, or in `$SESSION_TRACKING_ROOT` |
| no flag, run from `<top>/sub` | no flag, run from the top | the same three |
| `--repo-root <linked top>/sub` | `--repo-root <linked top>` | the root by git config, seen from a linked work tree (T-185's refusal is the control's answer) |
| `--repo-root .` from the top, `--repo-root ..` from `sub` (T-184) | `--repo-root <top>` | the default root |
| the top, the working folder or the root VALUE in another letter case | the true case | git config, the environment — on a case-insensitive filesystem only |
| schema 1 named below its top, by the flag or as the working folder | the top | schema 1 at the default root |
| schema 1, its `.claude` named by absolute path: the flag below the top, the working folder or the value in another case | the top as created | schema 1 by git config |
| `st-arc start --worktree` with `--repo-root <top>/sub` | with `--repo-root <top>` | a usable external store |
| a schema-1 handoff staged and promoted with `--repo-root <top>/sub` | with `--repo-root <top>` | schema 1 at the default root |
| `st-tracking init` with the store, its git data or the project in another letter case | the same init in the true case | an init world — on a case-insensitive filesystem only |

Plus one characterization, green on the previous engine as well: a top named THROUGH A SYMLINK keeps the spelling it
was given in everything a command prints (git answers the physical path; `st-harvest` alone resolves symlinks, as it
always did), and the same top as the working folder, with no flag, prints the folder's own spelling.

The commands (`COMMANDS`): `st-resume` (the summary, an arc's, `--region`), `st-handoff --abort`, `st-arc list`,
`st-harvest`, `st-harvest --arc alpha` and, last, `st-rotate --dry-run` — the one that may write. A door ENDS AS ITS
CONTROL when every command gives the same exit code, stdout and stderr, byte for byte once the door's own spelling is
read as the control's (a letter-case door prints the paths the user spelled), and the world — every file and folder
under it, the clone's git folder and the redirected home included — is as it was before the door's commands ran, and
so is what git SAYS about its indexes: `World.state()` also asks, of every work tree of the clone and of an external
store in the world, `git ls-files --stage` and `git ls-files -v` (the index files themselves stay out: a read-only git
command may rewrite one) — a staged deletion or an `assume-unchanged` made only in an index is seen (T-196).
Where a door and its control both WRITE (a worktree, a handoff, init), each runs in a world of its own, built the
same way, and their answers and worlds are compared with each world's folder read as `<world>`.

**Letter case needs a case-INSENSITIVE filesystem.** The candidates (`case_candidates`): the folders named by
`$ST_TEST_CASE_INSENSITIVE_DIRS` when it is set (`os.pathsep`-separated; empty means none), else pytest's own
temporary folder, then `/mnt/i/workspaces/tmp`. In the first where two spellings of a NEW folder are one
`(st_dev, st_ino)`, each such test builds its world in a folder of its own and REMOVES that one folder when it ends,
passed or failed (T-193; the user's ruling of 2026-12-12 — before it, every run left 13 there). With none, those tests
SKIP, naming what is missing. The list does not depend on where this file is: the mutation tool runs it from a copy
under the system's temporary folder.

**Executable-spec style, triaged per test** (`docs/patterns/test-authoring-executable-spec.md`): the doors are a
state -> verdict family — builder nouns (`a_world`, `a_schema_1_world`, `by_a_subdirectory`, …) and ONE verdict,
`ends_as_its_control`; the writers (a worktree, a schema-1 handoff, init) read `given_ / when_ / then_`. Three kinds
of assertion and no fourth: what a command PRINTED, how it ENDED, and that the door WROTE nothing its control did not.
Self-contained on purpose — the mutation tool copies one test file plus conftest.py — and every world is built inside
the test body, never in a fixture: a helper FAILS, it never ERRORS. `HOME` and `LOCALAPPDATA` are redirected into each
world; the real home's `~/.local/share/session-tracking` is WATCHED, never cleaned.
"""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, ContextManager, Iterator, Optional, Tuple

import pytest

from sessiontracking import roots

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the words of the world ---------------------------------------------------------------------------------

PROJECT, MAIN, SIDE, SUB = "proj", "main", "side", "sub"
ALPHA, ALPHA_KEY = "alpha", "ZA"
GAMMA, GAMMA_KEY = "gamma", "ZZ"
DATE = "2026-12-11"
#: The tracking root's folder inside a checkout — the in-repo default, and what a configured value names here.
CLAUDE = ".claude"
ROOT_KEY, ROOT_VAR = "sessiontracking.root", "SESSION_TRACKING_ROOT"
#: How the world's tracking root is configured: not at all, by its absolute path in git config, or in the environment.
DEFAULT_ROOT, BY_GIT_CONFIG, BY_THE_ENVIRONMENT = "default-root", "git-config", "environment"
CONFIGURATIONS = [DEFAULT_ROOT, BY_GIT_CONFIG, BY_THE_ENVIRONMENT]
#: What `World.state()` calls the entry holding what git says a repository's index holds; the folder follows.
INDEX_LABEL = "git index of "
#: What a world's folder is called in an answer compared across two worlds.
A_WORLD = "<world>"
#: The variable that names the case-insensitive candidates, and the folder tried last on the machine T-190 was built on.
CANDIDATES_VAR = "ST_TEST_CASE_INSENSITIVE_DIRS"
DRVFS_SCRATCH = Path("/mnt/i/workspaces/tmp")
#: What a folder made on a case-insensitive filesystem is called — it holds letters, so it HAS another letter case.
CASE_PREFIX = "st-t190-case."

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
"""
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"
#: The summary's steps: the arcs, the sessions, the work tree's state and — so the PROJECT is printed — git's top.
RESUME_YAML = ("version: 1\nsteps:\n"
               '  - kind: arcs\n    title: "-- arcs --"\n    fallback: "(no open arc)"\n'
               '  - kind: recent_sessions\n    title: "-- recent --"\n    fallback: "(no session yet)"\n'
               '  - kind: git_status\n    title: "-- dirty --"\n    fallback: "(clean)"\n'
               '  - kind: run\n    command: "git rev-parse --show-toplevel"\n    title: "-- top --"\n'
               '    fallback: "(nothing)"\n')
TRACKING_FILES = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT, "resume.yaml": RESUME_YAML,
                  ".gitignore": "local/\n*.st-tmp\n"}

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
V1_LOG = ("# Session Log\n\n**Current Layer:** a layer\n**Current Session:** 2026-12-10 — Session 2: Second\n\n---\n\n"
          "## 2026-12-10 — Session 2: Second\n\n### Next\n- the second next\n\n"
          "## 2026-12-09 — Session 1: First\n\n### Next\n- the first next\n")
V1_RESUME = ('version: 1\nsteps:\n  - kind: text\n    lines: ["== RESUME {date} =="]\n'
             '  - kind: region\n    role: current-status\n    title: "-- status --"\n    fallback: "(no status)"\n'
             '  - kind: log_next\n    role: log-entry\n    title: "-- last session --"\n    fallback: "(no next)"\n'
             '  - kind: git_status\n    title: "-- dirty --"\n    fallback: "(clean)"\n'
             '  - kind: run\n    command: "git rev-parse --show-toplevel"\n    title: "-- top --"\n'
             '    fallback: "(nothing)"\n')
V1_FILES = {"handoff/registry.yaml": V1_REGISTRY, "session-log.md": V1_LOG, "resume.yaml": V1_RESUME,
            "session-context.md": CONTEXT, ".gitignore": "local/\n"}
V1_PAYLOAD = ("---\nsession_title: Third\ncurrent_layer: another layer\n---\n## role: log-entry\n\n"
              "### context\nresumed\n\n### what_was_done\n- worked\n\n### next\n- more\n\n"
              "## role: current-status\n\nnew status\n")

#: Every command a door is asked through, by column — `--repo-root <naming>` goes right after the command's name.
COMMANDS = {
    "summary": ("st-resume", "--date", DATE),
    "region": ("st-resume", "--region", "current-status"),
    "arc-summary": ("st-resume", ALPHA, "--date", DATE),
    "abort": ("st-handoff", "--abort", "no-such-run"),
    "arc-list": ("st-arc", "list"),
    "harvest": ("st-harvest",),
    "arc-harvest": ("st-harvest", "--arc", ALPHA),
    "rotate": ("st-rotate", "--dry-run"),
}


# ---- the real home is watched, never cleaned (as tests/test_tracking_init.py) ---------------------------------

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


# ---- a case-insensitive folder, found at run time --------------------------------------------------------------

def case_candidates(tmp_path: Path) -> list:
    """The folders tried for a case-insensitive filesystem, in order (see the module doc)."""
    named = os.environ.get(CANDIDATES_VAR)
    if named is not None:
        return [Path(folder) for folder in named.split(os.pathsep) if folder]
    return [tmp_path, DRVFS_SCRATCH]


def _inode(path) -> tuple:
    found = os.stat(path)
    return found.st_dev, found.st_ino


def _two_spellings_are_one_folder(folder: Path) -> bool:
    """Whether ``folder`` — new, its name holding letters — is also reached by its name upper-cased."""
    try:
        return _inode(folder) == _inode(folder.parent / folder.name.upper())
    except OSError:
        return False


def a_case_insensitive_folder(tmp_path: Path) -> Path:
    """The first candidate where a name in another letter case is the same folder — asked of a throwaway folder
    made in it — or a SKIP."""
    for candidate in case_candidates(tmp_path):
        if not candidate.is_dir():
            continue
        with tempfile.TemporaryDirectory(prefix=CASE_PREFIX, dir=candidate) as throwaway:
            if _two_spellings_are_one_folder(Path(throwaway)):
                return candidate
    pytest.skip(f"no case-insensitive filesystem among {[str(c) for c in case_candidates(tmp_path)]} "
                f"(set {CANDIDATES_VAR} to a folder on one): the letter-case doors cannot be built")


@contextmanager
def a_case_insensitive_base(tmp_path: Path) -> Iterator[Path]:
    """A fresh folder where a name in another letter case is the same folder, for the body of a `with` — removed,
    with the world built in it, when the body ends, passed or failed (T-193). Only that one folder ever is."""
    with tempfile.TemporaryDirectory(prefix=CASE_PREFIX, dir=a_case_insensitive_folder(tmp_path)) as base:
        yield Path(base)


def in_another_case(path: Path, base: Path) -> Path:
    """``path`` with its leading ``base`` spelled in upper case — the same folder on a case-insensitive filesystem."""
    return base.parent / base.name.upper() / Path(path).relative_to(base)


# ---- the world: wiring every noun below hides ---------------------------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != ROOT_VAR}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(home),
               LOCALAPPDATA=str(home / "AppData" / "Local"))
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _is_inside(path: Path, base: Path) -> bool:
    """``path`` is ``base`` or below it, by inode — a case-variant spelling of a world folder is inside it."""
    base_id = _inode(base)
    return any(os.path.exists(p) and _inode(p) == base_id for p in (Path(path), *Path(path).parents))


@dataclass(frozen=True)
class Answer:
    """What one command printed and how it ended."""
    rc: int
    out: str
    err: str


class World:
    """A scratch project (`work/proj`, a bare `origin` beside it, `origin/HEAD` -> main) and the environment its
    commands run in — `HOME` redirected into the world, the test's engine first on PATH."""

    def __init__(self, base: Path, engine: Path):
        base.mkdir(parents=True, exist_ok=True)
        self.base = base
        self.home = base / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.top = base / "work" / PROJECT
        self.linked = base / "work" / f"{PROJECT}-{SIDE}"
        self.before = None

    # -- git, and the commands --
    def run(self, *argv: str, cwd: Path = None, env: dict = None) -> subprocess.CompletedProcess:
        """``argv`` in ``cwd`` (the top), in the world's environment plus ``env``."""
        cwd = Path(cwd or self.top)
        assert _is_inside(cwd, self.base), f"{cwd} is not inside the world {self.base}"   # never a real repository
        return subprocess.run(list(argv), cwd=cwd, env={**self.env, **(env or {})}, capture_output=True,
                              encoding="utf-8")

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout.strip()

    def answered(self, *argv: str, cwd: Path = None) -> dict:
        """A JSON command that must succeed: its answer."""
        done = self.run(*argv, cwd=cwd)
        assert done.returncode == 0, f"{argv} ended {done.returncode}: {done.stdout} {done.stderr}"
        return json.loads(done.stdout)

    def ask(self, naming: "Naming", command: Tuple[str, ...]) -> Answer:
        """``command`` through ``naming``: its `--repo-root` (when it has one) right after the command's name."""
        flag = ("--repo-root", naming.flag) if naming.flag is not None else ()
        done = self.run(command[0], *flag, *command[1:], cwd=naming.cwd, env=naming.env)
        return Answer(done.returncode, done.stdout, done.stderr)

    def answers(self, naming: "Naming") -> dict:
        """Every command of ``COMMANDS``, through ``naming``, in their order (`st-rotate --dry-run` last)."""
        return {column: self.ask(naming, command) for column, command in COMMANDS.items()}

    # -- building --
    def new_project(self, files: dict, *, under: str = CLAUDE) -> None:
        """The project on `main`, its ``files`` committed under ``under`` (the tracking root's folder; `""` for
        none), pushed to `origin`, `origin/HEAD` -> main."""
        self.top.mkdir(parents=True)
        self.git("init", "-q", "--bare", str(self.base / "work" / "remote.git"), cwd=self.base)
        self.git("init", "-q", "-b", MAIN)
        _write(self.top / "code.txt", "0\n")
        for rel, text in files.items():
            _write(self.top / under / rel, text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")
        self.git("remote", "add", "origin", str(self.base / "work" / "remote.git"))
        self.git("push", "-q", "origin", MAIN)
        self.git("remote", "set-head", "origin", MAIN)

    def configure_the_root(self, configuration: str, value: Optional[str] = None) -> None:
        """The tracking root set as ``configuration`` says — ``value``, else the top's `.claude` by absolute path."""
        value = value or str(self.top / CLAUDE)
        if configuration == BY_GIT_CONFIG:
            self.git("config", "--local", ROOT_KEY, value)
        elif configuration == BY_THE_ENVIRONMENT:
            self.env[ROOT_VAR] = value

    def with_a_linked_tree_and_subfolders(self) -> None:
        """A linked work tree on `side` (from `main`), and an empty folder `sub` in both work trees."""
        self.git("worktree", "add", "-q", "-b", SIDE, str(self.linked), MAIN)
        for tree in (self.top, self.linked):
            (tree / SUB).mkdir()

    # -- what is there --
    def state(self) -> list:
        """Every file and folder under the world, with its bytes' hash (``None`` for a folder) — git's index files
        aside, which a read-only git command may rewrite — and, for each repository of the world, what git says its
        index holds (``git_indexes``)."""
        on_disk = [(p.relative_to(self.base).as_posix(), _hash(p)) for p in self.base.rglob("*")
                   if not _is_an_index_file(p)]
        return sorted(on_disk + self.git_indexes())

    def git_indexes(self) -> list:
        """One ``(INDEX_LABEL + the folder, what git says its index holds)`` per work tree of the clone and per
        external store in the world; none while the world holds no repository."""
        return [(f"{INDEX_LABEL}{tree.relative_to(self.base).as_posix()}", self._the_index_git_tells(tree))
                for tree in self.repositories()]

    def repositories(self) -> list:
        """The folders whose index is asked: every work tree of the clone, then the external store — those that
        exist; ``[]`` for a world with no repository yet."""
        trees = self._work_trees() if (self.top / ".git").exists() else []
        store = _store(self)
        return trees + ([store] if (store / ".git").exists() else [])

    def _work_trees(self) -> list:
        listing = self.git("worktree", "list", "--porcelain").splitlines()
        trees = [Path(line[len("worktree "):]) for line in listing if line.startswith("worktree ")]
        return [self._spelled_in_the_world(tree) for tree in trees if tree.is_dir()]

    def _spelled_in_the_world(self, tree: Path) -> Path:
        """``tree`` below ``self.base`` as the world spells it — git answers the physical path."""
        return self.base.joinpath(*Path(os.path.relpath(tree.resolve(), self.base.resolve())).parts)

    def _the_index_git_tells(self, tree: Path) -> str:
        """``git ls-files --stage``, a line apart, then ``git ls-files -v`` — read-only, and run in ``tree``."""
        return f"{self.git('ls-files', '--stage', cwd=tree)}\n--\n{self.git('ls-files', '-v', cwd=tree)}"

    def snapshot(self) -> None:
        self.before = self.state()


def _hash(path: Path) -> Optional[str]:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() and not path.is_symlink() else None


def _is_an_index_file(path: Path) -> bool:
    return path.name == "index" and (path.parent.name == ".git" or path.parent.parent.name == "worktrees")


# ---- the worlds: builder nouns -------------------------------------------------------------------------------------

def a_world(base: Path, engine: Path, configuration: str) -> World:
    """A schema-2 project whose tracking root is its `.claude` — the default, or named by its ABSOLUTE path in git
    config or the environment — with arc `alpha` started (the main checkout left on its branch, so `st-harvest --arc
    alpha` reaches its boundary), a linked work tree on `side`, and a `sub` folder in both work trees."""
    world = World(base, engine)
    world.new_project(TRACKING_FILES)
    world.configure_the_root(configuration)
    world.answered("st-arc", "start", ALPHA, "--key", ALPHA_KEY)
    world.with_a_linked_tree_and_subfolders()
    return world


def a_schema_1_world(base: Path, engine: Path, configuration: str) -> World:
    """A schema-1 project (a register, a session log with two entries, a status file, a resume.yaml) at the default
    root, or with its `.claude` named by absolute path (``configuration``); a linked work tree, `sub` folders."""
    world = World(base, engine)
    world.new_project(V1_FILES)
    world.configure_the_root(configuration)
    world.with_a_linked_tree_and_subfolders()
    return world


def an_external_world(base: Path, engine: Path) -> World:
    """A project whose tracking root is a usable external store (the real `st-tracking init --external`, the
    tracking files committed there), and a `sub` folder in the project."""
    world = World(base, engine)
    world.new_project({}, under="")
    store = base / "ext" / "store"
    assert world.answered("st-tracking", "init", "--external", str(store))["status"] == "created"
    for rel, text in TRACKING_FILES.items():
        _write(store / rel, text)
    world.git("add", "-A", cwd=store)
    world.git("commit", "-q", "-m", "tracking files", cwd=store)
    (world.top / SUB).mkdir()
    return world


def a_bare_world(base: Path, engine: Path) -> World:
    """A project with no tracking files at all: every command that looks for its register says where it looked."""
    world = World(base, engine)
    world.new_project({}, under="")
    return world


def an_init_world(base: Path, engine: Path) -> World:
    """A project with no tracking yet, and an `ext` folder beside it for a store; a folder `inside` is NOT made."""
    world = World(base, engine)
    world.new_project({}, under="")
    (base / "ext").mkdir()
    return world


# ---- how a command names the project: naming nouns ----------------------------------------------------------------

@dataclass(frozen=True)
class Naming:
    """The folder a command runs in, its `--repo-root` (``None``: no flag), extra environment, a step that sets the
    world up for it (the root value re-spelled), and the spelling it prints where the control prints another
    (``spelled``, read as ``as_``)."""
    cwd: Path
    flag: Optional[str]
    env: dict = field(default_factory=dict)
    prepare: Optional[Callable[[World], None]] = None
    spelled: str = ""
    as_: str = ""


def by_the_top(world: World) -> Naming:
    return Naming(world.top, str(world.top))


def from_the_top(world: World) -> Naming:
    return Naming(world.top, None)


def by_a_subdirectory(world: World) -> Naming:
    return Naming(world.top / SUB, str(world.top / SUB))


def from_a_subdirectory(world: World) -> Naming:
    return Naming(world.top / SUB, None)


def by_the_linked_top(world: World) -> Naming:
    return Naming(world.linked, str(world.linked))


def by_a_subdirectory_of_the_linked_tree(world: World) -> Naming:
    return Naming(world.linked / SUB, str(world.linked / SUB))


def by_a_dot_from_the_top(world: World) -> Naming:
    return Naming(world.top, ".")


def by_dot_dot_from_a_subdirectory(world: World) -> Naming:
    return Naming(world.top / SUB, "..")


def _read_back(world: World) -> dict:
    """What a letter-case door prints in place of the control's spelling: the world's folder upper-cased."""
    return {"spelled": str(in_another_case(world.base, world.base)), "as_": str(world.base)}


def by_the_top_in_another_case(world: World) -> Naming:
    return Naming(world.top, str(in_another_case(world.top, world.base)), **_read_back(world))


def from_the_top_entered_in_another_case(world: World) -> Naming:
    return Naming(in_another_case(world.top, world.base), None, **_read_back(world))


def with_the_root_value_in_another_case(world: World) -> Naming:
    """The top as created, the tracking root's VALUE re-spelled — in git config, or in the environment."""
    value = str(in_another_case(world.top / CLAUDE, world.base))
    if ROOT_VAR in world.env:
        return Naming(world.top, str(world.top), env={ROOT_VAR: value}, **_read_back(world))
    return Naming(world.top, str(world.top), prepare=lambda w: w.git("config", "--local", ROOT_KEY, value),
                  **_read_back(world))


#: The letter-case doors, by name — each a naming of the same world.
CASE_DOORS = {"flag": by_the_top_in_another_case, "working-folder": from_the_top_entered_in_another_case,
              "root-value": with_the_root_value_in_another_case}


# ---- the verdict: a door ends as its control ------------------------------------------------------------------------

def read_as(answer: Answer, spelled: str, as_: str) -> Answer:
    """``answer`` with every ``spelled`` in its stdout and stderr read as ``as_`` (nothing, when ``spelled`` is empty)."""
    if not spelled:
        return answer
    return Answer(answer.rc, answer.out.replace(spelled, as_), answer.err.replace(spelled, as_))


def _describe_differences(door: Answer, control: Answer) -> str:
    """The fields of ``door`` that are not ``control``'s — rc, out, err in that order — each with both values."""
    parts = []
    if door.rc != control.rc:
        parts.append(f"rc {door.rc} where the control has {control.rc}")
    if door.out != control.out:
        parts.append(f"out {repr(door.out)} where the control has {repr(control.out)}")
    if door.err != control.err:
        parts.append(f"err {repr(door.err)} where the control has {repr(control.err)}")
    return "; ".join(parts)


def the_differences(got: dict, expected: dict) -> list:
    """One line per column of ``expected`` (in its order) whose answer through the door (``got``) is not the
    control's, saying what differs; a column ``got`` lacks is "not asked". Empty when they agree."""
    differences = []
    for column in expected:
        if column not in got:
            differences.append(f"{column}: not asked")
        elif got[column] != expected[column]:
            diff = _describe_differences(got[column], expected[column])
            differences.append(f"{column}: {diff}")
    return differences


def ends_as_its_control(world: World, door: Naming, control: Naming) -> None:
    """THE verdict: every command through ``door`` gives what it gives through ``control`` (the door's spelling read
    as the control's), and the door's commands write nothing. The control runs first; then the door's own set-up."""
    expected = world.answers(control)
    if door.prepare is not None:
        door.prepare(world)
    world.snapshot()
    got = {column: read_as(answer, door.spelled, door.as_) for column, answer in world.answers(door).items()}
    differences = the_differences(got, expected)
    assert not differences, "the door did not end as its control:\n" + "\n".join(differences)
    assert world.state() == world.before, "the door's commands wrote into the world"


# ---- a spelling kept: the characterization of a top named through a symlink ------------------------------------------

#: The commands that resolve symlinks in the path they are given, as `st-harvest` always did (`.resolve()`).
RESOLVES_SYMLINKS = ("harvest", "arc-harvest")


def a_symlink_to_the_work_folder(world: World) -> Path:
    """`<world>/link` -> `<world>/work`: the top is then also `<world>/link/proj`; SKIP where none can be made."""
    link = world.base / "link"
    try:
        os.symlink(world.base / "work", link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this filesystem cannot make a symlink")
    return link


def by_the_top_through(link: Path, world: World) -> Naming:
    return Naming(link / PROJECT, str(link / PROJECT), spelled=str(link), as_=str(world.base / "work"))


def from_the_top_entered_through(link: Path) -> Naming:
    return Naming(link / PROJECT, None)


def keeps_the_spelling_it_was_given(world: World, door: Naming, control: Naming) -> None:
    """THE verdict of a spelling: through ``door`` every command prints what it prints through ``control`` with the
    control's spelling (``door.as_``) written as the door spells it (``door.spelled``) — the commands of
    ``RESOLVES_SYMLINKS`` aside, which print the control's — and the door's commands write nothing."""
    expected = {column: answer if column in RESOLVES_SYMLINKS else read_as(answer, door.as_, door.spelled)
                for column, answer in world.answers(control).items()}
    world.snapshot()
    differences = the_differences(world.answers(door), expected)
    assert not differences, "the door did not keep the spelling it was given:\n" + "\n".join(differences)
    assert world.state() == world.before, "the door's commands wrote into the world"


# ---- the writers: two worlds, built alike, compared --------------------------------------------------------------

def masked(text: str, world: World) -> str:
    """``text`` with the world's folder — in its own spelling and in upper case — written ``A_WORLD``."""
    return text.replace(str(in_another_case(world.base, world.base)), A_WORLD).replace(str(world.base), A_WORLD)


def given_two_worlds(tmp_path: Path, build: Callable[[Path], World]) -> Tuple[World, World]:
    """Two worlds built alike by ``build`` (one argument: its folder) — the control's, then the door's."""
    return build(tmp_path / "control"), build(tmp_path / "door")


def then_both_ended_alike(control_left: dict, door_left: dict) -> None:
    """THE verdict of a writer: what the door's command left is what the control's left."""
    assert door_left == control_left, (f"the door ended otherwise than its control:\n  control: {control_left}\n"
                                       f"  door:    {door_left}")


# -- a worktree started below the top --
def when_an_arc_is_started_in_a_new_worktree(world: World, naming: Naming) -> dict:
    """`st-arc start gamma --key ZZ --worktree` through ``naming``: its JSON answer."""
    done = world.ask(naming, ("st-arc", "start", GAMMA, "--key", GAMMA_KEY, "--worktree"))
    return json.loads(done.out)


def what_a_start_left(world: World, answer: dict) -> dict:
    """The start's answer (its commit aside, the world's folder masked), the project's untracked and changed
    files, and every work tree of the clone with its branch."""
    trees = [masked(line, world) for line in world.git("worktree", "list", "--porcelain").splitlines()
             if line.startswith(("worktree ", "branch "))]
    return {"answer": masked(json.dumps({k: v for k, v in answer.items() if k != "commit"}, sort_keys=True), world),
            "status": world.git("status", "--porcelain", "--untracked-files=all"), "worktrees": trees}


# -- a schema-1 handoff below the top --
def when_a_schema_1_handoff_is_staged_and_promoted(world: World, naming: Naming) -> list:
    """`st-handoff --payload` with ``V1_PAYLOAD``, then `--id <its handle>`, through ``naming``: both JSON answers."""
    payload = world.base / "payload.md"
    _write(payload, V1_PAYLOAD)
    staged = json.loads(world.ask(naming, ("st-handoff", "--payload", str(payload))).out)
    promoted = json.loads(world.ask(naming, ("st-handoff", "--id", staged.get("handle") or "none")).out)
    return [staged, promoted]


def what_a_handoff_left(world: World, answers: list) -> dict:
    """Each answer's status, session number, regions and reason (the world's folder masked), the newest commit's
    subject, the two tracking files as committed, and the work tree's state."""
    kept = ("status", "session_number", "regions", "reason")
    return {"answers": [masked(json.dumps({k: a.get(k) for k in kept}), world) for a in answers],
            "subject": world.git("log", "-1", "--format=%s"),
            "files": [(world.top / CLAUDE / name).read_text(encoding="utf-8")
                      for name in ("session-log.md", "session-context.md")],
            "status": world.git("status", "--porcelain", "--untracked-files=all")}


# -- st-tracking init in another letter case --
def _store(world: World) -> Path:
    return world.base / "ext" / "store"


def _store_data(world: World) -> Path:
    return world.home / ".local" / "share" / "session-tracking" / f"{PROJECT}.git"


def _respelled(world: World, path: Path) -> str:
    return str(in_another_case(path, world.base))


@dataclass(frozen=True)
class InitDoor:
    """`st-tracking init` asked with every path in the true case (``control``) and with ONE path in another letter
    case (``door``) — each a function of its world giving the arguments after `st-tracking init`. ``initialised``:
    both worlds already hold a store at `ext/store`, made in the true case."""
    initialised: bool
    control: Callable[[World], Tuple[str, ...]]
    door: Callable[[World], Tuple[str, ...]]


INIT_DOORS = {
    "store-inside-the-project": InitDoor(
        False, lambda w: ("--external", str(w.top / "inside")),
        lambda w: ("--external", _respelled(w, w.top / "inside"))),
    "project-in-another-case": InitDoor(
        False, lambda w: ("--repo-root", str(w.top), "--external", str(w.top / "inside")),
        lambda w: ("--repo-root", _respelled(w, w.top), "--external", str(w.top / "inside"))),
    "git-data-inside-the-store": InitDoor(
        False, lambda w: ("--external", str(_store(w)), "--git-data", str(_store(w) / "data.git")),
        lambda w: ("--external", str(_store(w)), "--git-data", _respelled(w, _store(w) / "data.git"))),
    "the-store-again": InitDoor(
        True, lambda w: ("--external", str(_store(w))), lambda w: ("--external", _respelled(w, _store(w)))),
    "its-git-data-again": InitDoor(
        True, lambda w: ("--external", str(_store(w)), "--git-data", str(_store_data(w))),
        lambda w: ("--external", str(_store(w)), "--git-data", _respelled(w, _store_data(w)))),
}


def given_two_init_worlds(base: Path, engine: Path, *, initialised: bool) -> Tuple[World, World]:
    """Two init worlds (``an_init_world``) — each holding a store made by `st-tracking init` in the true case when
    ``initialised``."""
    worlds = given_two_worlds(base, lambda folder: an_init_world(folder, engine))
    for world in worlds if initialised else ():
        assert world.answered("st-tracking", "init", "--external", str(_store(world)))["status"] == "created"
    return worlds


def when_init_is_asked(world: World, arguments: Tuple[str, ...]) -> Answer:
    done = world.run("st-tracking", "init", *arguments)
    return Answer(done.returncode, done.stdout, done.stderr)


def what_init_left(world: World, answer: Answer) -> dict:
    """The init's answer (the world's folder masked) and the name of every file and folder in the world — git's
    object store aside, whose names are commit hashes."""
    names = sorted(p.relative_to(world.base).as_posix() for p in world.base.rglob("*") if "objects" not in p.parts)
    return {"answer": Answer(answer.rc, masked(answer.out, world), masked(answer.err, world)), "names": names}


def a_base_for(naming: Callable, tmp_path: Path) -> ContextManager[Path]:
    """Where a world for ``naming`` is built: a case-insensitive folder for a letter-case door, else ``tmp_path``."""
    return a_case_insensitive_base(tmp_path) if naming in CASE_DOORS.values() else nullcontext(tmp_path)


# ---- the tests -----------------------------------------------------------------------------------------------------

def test_a_top_named_through_a_symlink_keeps_the_spelling_it_was_given(tmp_path, engine):
    """The spelling the user typed is kept when it already names the top (a characterization: green on the
    previous engine too)."""
    world = a_bare_world(tmp_path / "world", engine)
    link = a_symlink_to_the_work_folder(world)

    keeps_the_spelling_it_was_given(world, door=by_the_top_through(link, world), control=by_the_top(world))
    ends_as_its_control(world, door=from_the_top_entered_through(link), control=from_the_top(world))


def test_a_subdirectory_of_a_linked_work_tree_ends_as_its_top(tmp_path, engine):
    """A subdirectory of a linked work tree names the root that belongs to ANOTHER work tree, so the control's
    answer is T-185's refusal — the door must give that same answer, not a different one; a characterization,
    green on the previous engine too."""
    world = a_world(tmp_path / "world", engine, BY_GIT_CONFIG)

    ends_as_its_control(
        world,
        door=by_a_subdirectory_of_the_linked_tree(world),
        control=by_the_linked_top(world)
    )


@pytest.mark.parametrize("configuration", CONFIGURATIONS, ids=CONFIGURATIONS)
def test_a_working_folder_below_the_top_ends_as_the_top(tmp_path, engine, configuration):
    """With no `--repo-root` every command takes the top of the work tree it runs in. Before T-190, `st-rotate`
    took the working folder itself (no git at all) and `st-harvest` the folder as given; under the default root a
    dry-run rotation from `sub` then made `sub/.claude/archive/` and answered "0 session entries" where the top
    refuses schema 2. The two configured roots were already answered as the top (a characterization there)."""
    world = a_world(tmp_path / "world", engine, configuration)
    ends_as_its_control(
        world,
        door=from_a_subdirectory(world),
        control=from_the_top(world)
    )


@pytest.mark.parametrize("configuration", CONFIGURATIONS, ids=CONFIGURATIONS)
def test_a_subdirectory_named_by_the_flag_ends_as_the_top(tmp_path, engine, configuration):
    """Every command takes the top of the work tree `--repo-root` names. Before T-190 the subdirectory itself was
    the project — under the default root every command looked for `sub/.claude` ("File not found") and a dry-run
    rotation made `sub/.claude/archive/`; with the root named by absolute path it read as EXTERNAL and every
    reader refused it as "another work tree of this repository" (bg2/be2 of the measurement)."""
    world = a_world(tmp_path / "world", engine, configuration)
    ends_as_its_control(
        world,
        door=by_a_subdirectory(world),
        control=by_the_top(world)
    )


@pytest.mark.parametrize("configuration", [BY_GIT_CONFIG, BY_THE_ENVIRONMENT], ids=[BY_GIT_CONFIG, BY_THE_ENVIRONMENT])
@pytest.mark.parametrize("door", CASE_DOORS.keys(), ids=CASE_DOORS.keys())
def test_a_letter_case_door_ends_as_the_true_case(tmp_path, engine, configuration, door):
    """The top, the folder a command runs in, or the root's VALUE spelled in another letter case names the same
    folders on a case-insensitive filesystem. Before T-190 the root then read as EXTERNAL and classified "not a
    tracking store": `st-resume` warned about the project's own `.claude`, `--region`, `st-handoff` and `st-arc`
    refused, and `st-harvest --arc` listed the arc's own commit (bg4–bg6, be4–be6)."""
    with a_case_insensitive_base(tmp_path) as base:
        world = a_world(base / "world", engine, configuration)
        door_naming = CASE_DOORS[door](world)
        control_naming = by_the_top(world)

        ends_as_its_control(world, door=door_naming, control=control_naming)


@pytest.mark.parametrize("door", [by_a_subdirectory, from_a_subdirectory], ids=["flag", "working-folder"])
def test_a_schema_1_project_named_below_its_top_ends_as_the_top(tmp_path, engine, door):
    """Schema 1 at the default root is what the five real repositories are. Before T-190 a subdirectory was the
    project — `--repo-root sub` gave "File not found" everywhere, and a dry-run rotation from `sub` (flag or not)
    made `sub/.claude/archive/` and found "0 session entries" where the top's would archive one (s1a2, s1a3)."""
    world = a_schema_1_world(tmp_path / "world", engine, DEFAULT_ROOT)
    door_naming = door(world)
    control_naming = by_the_top(world)

    ends_as_its_control(world, door=door_naming, control=control_naming)


@pytest.mark.parametrize("door", [by_a_subdirectory, from_the_top_entered_in_another_case,
                                  with_the_root_value_in_another_case],
                         ids=["flag-below-the-top", "working-folder-in-another-case", "root-value-in-another-case"])
def test_a_schema_1_root_named_another_way_is_still_the_default(tmp_path, engine, door):
    """The schema-1 guard (AB-D10) refuses any root but the default; a `.claude` named by its absolute path IS the
    default, however the project or the value is spelled. Before T-190 it was refused in a false sentence — "whose
    file: paths are fixed at …/sub/.claude", or at the variant spelling of the same folder (s1b2, s1b5, s1b6)."""
    with a_base_for(door, tmp_path) as base:
        world = a_schema_1_world(base / "world", engine, BY_GIT_CONFIG)
        door_naming = door(world)
        control_naming = by_the_top(world)

        ends_as_its_control(world, door=door_naming, control=control_naming)


@pytest.mark.parametrize("door", [by_a_dot_from_the_top, by_dot_dot_from_a_subdirectory], ids=["dot", "dot-dot"])
def test_a_relative_flag_ends_as_the_top_it_names(tmp_path, engine, door):
    """A relative `--repo-root` names the top it spells, made absolute (T-184, closed by T-190). Before, `st-resume`
    handed the relative path on as the project, its tracking root was relative too, and the summary of a schema-2
    repository ended in a `StoreError` traceback."""
    world = a_world(tmp_path / "world", engine, DEFAULT_ROOT)
    door_naming = door(world)
    control_naming = by_the_top(world)

    ends_as_its_control(world, door=door_naming, control=control_naming)


def test_a_worktree_started_below_the_top_is_the_tops_sibling(tmp_path, engine):
    """`st-arc start --worktree` puts the new worktree beside the TOP — `../<top's folder>-<arc>`. Before T-190
    `--repo-root <top>/sub` made it `<top>/sub-gamma`, INSIDE the main work tree (measured under an external store,
    where nothing refused it first)."""
    control_world, door_world = given_two_worlds(tmp_path, lambda folder: an_external_world(folder, engine))

    started = when_an_arc_is_started_in_a_new_worktree(control_world, by_the_top(control_world))
    started_below = when_an_arc_is_started_in_a_new_worktree(door_world, by_a_subdirectory(door_world))

    then_both_ended_alike(what_a_start_left(control_world, started), what_a_start_left(door_world, started_below))


def test_a_schema_1_handoff_named_below_its_top_commits_as_through_the_top(tmp_path, engine):
    """A schema-1 handoff hands its git adapter the PROJECT (`handoff/cli.py` keeps its own copy of it after the
    roots are resolved), so the copy must be the top too — rooted at `sub`, the adapter would refuse the tracking
    files as "outside the store" at promote. Before T-190 `--repo-root <top>/sub` looked for `sub/.claude` and
    refused at stage."""
    control_world, door_world = given_two_worlds(
        tmp_path, lambda folder: a_schema_1_world(folder, engine, DEFAULT_ROOT))

    committed = when_a_schema_1_handoff_is_staged_and_promoted(control_world, by_the_top(control_world))
    committed_below = when_a_schema_1_handoff_is_staged_and_promoted(door_world, by_a_subdirectory(door_world))

    then_both_ended_alike(what_a_handoff_left(control_world, committed),
                          what_a_handoff_left(door_world, committed_below))


@pytest.mark.parametrize("door", INIT_DOORS.keys(), ids=INIT_DOORS.keys())
def test_an_init_door_in_another_case_ends_as_the_true_case(tmp_path, engine, door):
    """`st-tracking init` compares the store, its git data and the project's work trees by identity. Before T-190
    a path spelled in another letter case slipped past its refusals — a store made INSIDE the project (I4, I10),
    git data inside the store (I6) — and a re-run naming the same store or git data in another case was refused
    in a false sentence (I7, I8)."""
    with a_case_insensitive_base(tmp_path) as base:
        control_world, door_world = given_two_init_worlds(base / "world", engine,
                                                          initialised=INIT_DOORS[door].initialised)

        control_answer = when_init_is_asked(control_world, INIT_DOORS[door].control(control_world))
        door_answer = when_init_is_asked(door_world, INIT_DOORS[door].door(door_world))

        then_both_ended_alike(what_init_left(control_world, control_answer), what_init_left(door_world, door_answer))


def test_the_folder_of_a_letter_case_door_is_gone_when_its_test_ends(tmp_path):
    """A letter-case world is built outside pytest's own folder, so the test that asked for it removes it — also when
    the test FAILS, which is how every mutation row ends (T-193: a run left 13 folders, 377 by the day of the ruling).
    A structural one-off, imperative on purpose: it runs no command and asks only what is left on disk."""
    with a_case_insensitive_base(tmp_path) as after_a_pass:
        (after_a_pass / "world").mkdir()
        assert (after_a_pass / "world").is_dir(), "the folder is there while its test runs"
    with pytest.raises(AssertionError, match="the door's own failure"):
        with a_case_insensitive_base(tmp_path) as after_a_failure:
            (after_a_failure / "world").mkdir()
            raise AssertionError("the door's own failure")

    assert not after_a_pass.exists(), f"a test that passed left {after_a_pass}"
    assert not after_a_failure.exists(), f"a test that failed left {after_a_failure}"


# ---- T-196: the world check asks git what its indexes hold ----------------------------------------------------------

#: A change made ONLY in a git index, by its id: the world it is made in, the folder git is run in, and the git command.
#: The linked work tree's index lives in another folder than the project's — each is asked on its own. (The store's
#: git data is not under a folder called `.git`, so its index FILE is in the disk listing already: its test is below.)
INDEX_ONLY_CHANGES = {
    "staged-deletion": (a_bare_world, lambda w: w.top,
                        ("rm", "-q", "--cached", "code.txt")),
    "assume-unchanged": (a_bare_world, lambda w: w.top,
                         ("update-index", "--assume-unchanged", "code.txt")),
    "staged-deletion-in-a-linked-tree": (lambda base, engine: a_world(base, engine, DEFAULT_ROOT),
                                         lambda w: w.linked, ("rm", "-q", "--cached", "code.txt")),
}


def the_entries_that_differ(before: list, after: list) -> list:
    """The names of ``before`` and ``after`` whose entry is in one and not in the other, or differs."""
    return sorted({name for name, _ in set(before) ^ set(after)})


def test_an_untouched_world_reads_the_same_twice_and_holds_an_entry_per_repository(tmp_path, engine):
    """The control of the next test, for the world with a linked work tree AND a store: a world nothing touched reads
    the same twice, so asking git is no change, and its `state()` holds an entry for the project, the linked work
    tree and the store. A structural one-off, imperative on purpose: it runs no command of the engine."""
    world = a_world(tmp_path / "world", engine, DEFAULT_ROOT)
    store = tmp_path / "world" / "ext" / "store"
    store.mkdir(parents=True)
    world.git("init", "-q", "-b", MAIN, cwd=store)

    first, second = world.state(), world.state()

    assert first == second, f"two reads of an untouched world differ at {the_entries_that_differ(first, second)}"
    indexes = sorted(name for name, _ in first if name.startswith(INDEX_LABEL))
    assert indexes == [f"{INDEX_LABEL}ext/store", f"{INDEX_LABEL}work/proj", f"{INDEX_LABEL}work/proj-side"], indexes


@pytest.mark.parametrize("change", INDEX_ONLY_CHANGES.keys(), ids=INDEX_ONLY_CHANGES.keys())
def test_state_sees_a_change_made_only_in_a_git_index(tmp_path, engine, change):
    """`World.state()` is what the doors' "nothing in the world changed" is asked of; a staged deletion or an
    `assume-unchanged` leaves every file, ref and config as it was (B2 of T-190's review), so only what git says of
    the index shows it. Each change is made in a world of its own, and the entries that differ are index entries
    alone. A structural one-off, imperative on purpose: the change is one git command."""
    build, tree, git_command = INDEX_ONLY_CHANGES[change]
    world = build(tmp_path / "world", engine)
    untouched = world.state()
    assert world.state() == untouched, "the control: an untouched world reads the same twice"

    world.git(*git_command, cwd=tree(world))
    changed = the_entries_that_differ(untouched, world.state())

    assert changed, f"{change} made in {tree(world)} was not seen"
    assert all(name.startswith(INDEX_LABEL) for name in changed), f"{change} changed more than an index: {changed}"


def test_state_asks_git_for_the_index_of_the_store_too(tmp_path, engine):
    """An external store's index is asked as the project's is: staging a deletion in the store changes ITS entry and
    the project's stays. A structural one-off, imperative on purpose."""
    world = an_external_world(tmp_path / "world", engine)
    before = dict(world.git_indexes())

    world.git("rm", "-q", "--cached", "context.md", cwd=_store(world))
    after = dict(world.git_indexes())

    assert after[f"{INDEX_LABEL}ext/store"] != before[f"{INDEX_LABEL}ext/store"], "the store's index was not asked"
    assert after[f"{INDEX_LABEL}work/proj"] == before[f"{INDEX_LABEL}work/proj"], "the project's entry moved with it"


def test_state_of_a_world_with_no_repository_yet_holds_no_index(tmp_path, engine):
    """A world whose folder is no repository yet (the init worlds before `init`) records no index and does not fail.
    A structural one-off, imperative on purpose."""
    world = World(tmp_path / "world", engine)

    first, second = world.state(), world.state()

    assert first == second == [("home", None)], first


# ---- T-196: the two small functions of roots.py that no door reaches ------------------------------------------------

def a_scratch_folder_in_no_repository(tmp_path: Path) -> Path:
    """``tmp_path``, after a control that proves its premise: git, asked without the variables that name another
    repository, finds no work tree there."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    asked = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=tmp_path, capture_output=True,
                           encoding="utf-8", env=env)
    assert asked.returncode != 0, f"{tmp_path} is inside the work tree {asked.stdout.strip()}: no folder here is outside"
    return tmp_path


def a_folder_that_does_not_exist(scratch: Path) -> Path:
    absent = scratch / "no-such-folder"
    assert not absent.exists(), f"{absent} exists"
    return absent


def a_folder_outside_any_repository(scratch: Path) -> Path:
    outside = scratch / "outside"
    outside.mkdir()
    return outside


def a_folder_that_exists(scratch: Path) -> Path:
    present = scratch / "present"
    present.mkdir()
    return present


def spelled_relative(path: Path, scratch: Path) -> Path:
    """``path`` as it is spelled from ``scratch``, the working folder from here on (the caller moves there)."""
    return path.relative_to(scratch)


def is_the_path_as_given_made_absolute(path: Path) -> None:
    """THE verdict of `work_tree_top` outside any work tree: the answer is ``path`` as given, made absolute — not git's
    word, not resolved."""
    expected = path if path.is_absolute() else Path.cwd() / path
    assert roots.work_tree_top(path) == expected, f"{path} became {roots.work_tree_top(path)}, not {expected}"


TOPLESS_FOLDERS = {"does-not-exist": a_folder_that_does_not_exist, "outside-any-repository": a_folder_outside_any_repository}


@pytest.mark.parametrize("relative", [False, True], ids=["absolute", "relative"])
@pytest.mark.parametrize("folder", TOPLESS_FOLDERS.keys(), ids=TOPLESS_FOLDERS.keys())
def test_work_tree_top_of_a_path_in_no_work_tree_is_the_path_made_absolute(tmp_path, monkeypatch, folder, relative):
    """A folder that does not exist, or one outside any repository, is taken as given, made absolute (4.1 of T-190)."""
    scratch = a_scratch_folder_in_no_repository(tmp_path)
    path = TOPLESS_FOLDERS[folder](scratch)
    monkeypatch.chdir(scratch)

    is_the_path_as_given_made_absolute(spelled_relative(path, scratch) if relative else path)


def then_same_folder_says(expected: bool, a: Path, b: Path) -> None:
    """THE verdict of `same_folder`: ``expected``, whichever side is named first."""
    assert (roots.same_folder(a, b), roots.same_folder(b, a)) == (expected, expected), f"{a} and {b}: expected {expected}"


def test_a_folder_and_one_that_does_not_exist_are_not_one_folder(tmp_path):
    """One side absent: the nearest existing ancestor and the absent tail both count — an absent child is not its
    existing parent, nor its existing sibling (4.2 of T-190)."""
    scratch = a_scratch_folder_in_no_repository(tmp_path)
    present, absent = a_folder_that_exists(scratch), a_folder_that_does_not_exist(scratch)

    then_same_folder_says(False, present, absent)
    then_same_folder_says(False, scratch, absent)


def test_a_folder_that_does_not_exist_is_one_folder_with_itself(tmp_path):
    """Both absent and equal: the same spelling is one folder, though there is no inode to compare."""
    absent = a_folder_that_does_not_exist(a_scratch_folder_in_no_repository(tmp_path))

    then_same_folder_says(True, absent, absent)


def test_two_folders_that_do_not_exist_are_not_one_folder(tmp_path):
    """Both absent and different: compared by spelling alone."""
    scratch = a_scratch_folder_in_no_repository(tmp_path)

    then_same_folder_says(False, a_folder_that_does_not_exist(scratch), scratch / "another-missing-folder")
