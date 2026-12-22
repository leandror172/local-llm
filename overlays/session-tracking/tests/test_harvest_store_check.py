"""`st-harvest --arc` asks whether its tracking store can be used, as `st-resume` does (Phase 3 Exit, step 0b; the
user's ruling of 2026-12-14, which mirrors AB-D27's for `st-resume`).

Under an EXTERNAL tracking root `st-harvest --arc NAME` asks the store ONCE per command — after the roots are
resolved, before the register loads (`store.usable.store_finding`, the chain `st-handoff` and `st-arc` refuse with) —
and then:

| the store                                         | `st-harvest --arc NAME`                                       |
|---------------------------------------------------|---------------------------------------------------------------|
| usable, or the root in-repo                       | as before: no `!` line, the same git processes                |
| nothing to read (gone, empty, a file, no files)   | refused in its sentence (exit 2), not "File not found"        |
| ANOTHER work tree's in-repo root (T-185)          | refused in its sentence                                       |
| a handoff would refuse it, its files still there  | as before, under ONE `!` line: the FIRST line on stderr       |
| the chain cannot be asked: it RAISES (a symlink loop, a root that cannot be listed, a branch name not UTF-8) | as before |

A schema-1 register at a non-default root keeps its own refusal whatever the store is; only the register's LOAD is
refused in the store's sentence (ANY failed load: a register that is there and does not parse too) — the arc's own
refusals and notes keep their words, under the `!` line. T-185 is the finding's FLAG, never its words. Without
`--arc` nothing is asked, whatever the store is (what a session outside any arc should harvest there is T-166's).

The `!` line is `LEAD_IN` plus the store's sentence folded onto one line — word for word the first line `st-resume`
prints for the same store (a test asks both commands in one world). The sentence is taken from what a WRITER says in
the same world (`st-arc list --json`, which asks the same chain and refuses), never copied into this file; beside it,
per kind, a few of the sentence's own words, so two wrong sentences that agree cannot pass.

The world: a scratch project (`work/proj`) and its tracking root — an external store made by the REAL `st-tracking
init --external` in a folder whose path has spaces, or, as the control, a folder INSIDE the project named by its
absolute path (`work/proj/.tracking`) — holding a schema-2 register, the shared file, a resume.yaml of one text step,
and two arcs written as files: `alpha`, and `beta`, which never hands off. The project is on `alpha`; one handoff of
`alpha` through the real `st-resume --region` and `st-handoff`, then project work. `HOME` and `LOCALAPPDATA` are
redirected into `tmp_path`; the real home's `~/.local/share/session-tracking` is WATCHED, never cleaned. A broken store
is made by MOVING a thing aside or pointing at another folder, never by deleting. Every world is built inside the test
body, never in a fixture: the mutation tool reads FAILED lines.

**Executable-spec style, triaged per test** (`docs/patterns/test-authoring-executable-spec.md`): the kinds of store are
a state -> verdict family — builder nouns (`a_store_on_a_detached_head`, …) and ONE verdict per outcome
(`then_it_said_as_before_under_one_warning`, `then_it_refused`); the stories that vary a sequence read `given_… /
when_… / then_…`; the structural one-offs — the store asked once, the `!` line folded, the reader's guard swallowing
nothing else — are imperative, each marked as the boundary. Three kinds of assertion and no fourth: what `st-harvest`
SAID (both streams and its exit code), the git processes it STARTED (a logging `git` first on PATH, the list whole),
and that NOTHING was written — anywhere below the world's folder, `.git` folders included (`then_nothing_was_written`
names what it leaves out, and what it cannot see). Self-contained on purpose — the mutation tool copies one test file
plus conftest.py.
"""

import io
import json
import os
import re
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from sessiontracking.handoff import harvest
from sessiontracking.handoff.gitio import StoreError
from sessiontracking.store import usable
from sessiontracking.store.usable import StoreFinding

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
#: A register that is THERE and does not parse — a failed load that is not "File not found".
A_REGISTER_THAT_DOES_NOT_PARSE = "version: 2\nroles: [unclosed\n"
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"
ARC_CONTEXT = "# alpha\n\n<!-- arc:status -->\nold arc status\n<!-- /arc:status -->\n"
RESUME_YAML = "version: 1\nsteps:\n  - {kind: text, lines: ['the first step']}\n"
PROJECT = "proj"
MAIN, SIDE = "main", "side"
#: The two layouts: the store outside the project, and the control inside it (named by its absolute path).
EXTERNAL, IN_REPO = "external", "in-repo"
LAYOUTS = [EXTERNAL, IN_REPO]
#: The arc that hands off once, the arc that never does, and a name no arc has.
ALPHA, BETA, NO_SUCH_ARC = "alpha", "beta", "nosuch"
ARCS = {ALPHA: "ZA", BETA: "ZB"}
#: An arc name that is no folder name (it holds a `/`): refused when the arc's file is looked up, AFTER the register
#: loaded — a `RegistryError` that is not a failed load, so it keeps its own words.
AN_ARC_NAME_THAT_IS_NO_FOLDER = "x/y"
#: The arcs harvest answers in its OWN words — its note and the legacy listing, or its refusal — each by what it is.
ARCS_HARVEST_ANSWERS_ITSELF = {"records-no-handoff-yet": BETA, "not-in-the-store": NO_SUCH_ARC,
                               "a-name-that-is-no-folder": AN_ARC_NAME_THAT_IS_NO_FOLDER}
#: The project's work after alpha's one handoff, oldest first — what `st-harvest --arc alpha` lists, newest first.
WORK_AFTER_THE_HANDOFF = ("first after", "second after")
#: A mode that lets a folder be searched — a file in it opened by name — but not listed.
SEARCHED_NOT_LISTED = 0o300
#: A branch name git takes that is not UTF-8: `b` and the byte 0xff, spelled as POSIX's `os.fsdecode(b"b\xff")` spells
#: it (a literal: on Windows `os.fsdecode` would raise at import and take every test of the file down).
A_BRANCH_NAME_NOT_UTF8 = "b\udcff"
#: A repository extension no git knows: named in a store's git data, it makes git refuse the data on TWO lines.
AN_EXTENSION_NO_GIT_KNOWS = "extensions.stunknown"
#: The name git gives that extension in its refusal (without the `extensions.` section).
THE_EXTENSIONS_NAME = "stunknown"
#: The variable the logging `git` reads: set for ONE command, it names the log; unset, the shim only runs git.
GIT_LOG_VARIABLE = "ST_TEST_GIT_LOG"
#: The logging `git`'s folder and its log, both in the world's folder.
LOGGING_BIN, GIT_LOG = "logging-bin", "git-processes.log"

#: The first words of the warning line — the lead-in, before the store's sentence.
LEAD_IN = "! a handoff would be refused here — "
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
# Other refusals' and notes' own words — they are not the store's, and stay theirs.
SCHEMA_1 = "this repository's register is schema 1"
RECORDS_NO_HANDOFF = "records no handoff yet"
FALLING_BACK = "falling back to last 20 commits"
NO_ARC_FILE = "arc.yaml"
FILE_NOT_FOUND = "File not found"
INVALID_YAML = "Invalid YAML format in"
PREFIX = "st-harvest: "

#: What git is asked of a work tree for a snapshot: what the disk listing cannot hold, since git's index files are left
#: out of it — the work tree against the index, the index against HEAD, every entry the index holds, and its bits
#: (assume-unchanged, skip-worktree: `--stage` omits them). HEAD and the refs are files below the world: the listing
#: holds them.
GIT_STATE = {"status": ("status", "--porcelain", "--untracked-files=all"), "staged": ("diff", "--cached"),
             "index": ("ls-files", "--stage"), "index bits": ("ls-files", "-v")}
#: How a full commit hash is masked in a logged git process.
A_HASH = re.compile(r"\b[0-9a-f]{40}\b")
#: The git processes `st-harvest --arc alpha` starts in this file's in-repo world — measured on the engine before the
#: store check; the folder each runs in, then its arguments.
IN_REPO_ARC_HARVEST_GIT = (
    "<world>/work/proj | rev-parse --show-toplevel",
    "<world>/work/proj | config --local --get sessiontracking.root",
    "<world>/work/proj | merge-base --is-ancestor <sha> HEAD",
    "<world>/work/proj | -c core.quotePath=false log --first-parent --no-merges --name-only --format=%x1e%s%x1f "
    "<sha>..HEAD",
)
#: The git processes `st-harvest --arc alpha` starts under this file's USABLE external store: the in-repo list's first
#: two, then the store chain's, then the rest as before the store check (measured on both engines).
EXTERNAL_ARC_HARVEST_GIT = (
    "<world>/work/proj | rev-parse --show-toplevel",
    "<world>/work/proj | config --local --get sessiontracking.root",
    # the store chain (`store.usable.store_finding`): which work tree holds the root, then the store's git data
    "<world>/work/proj | rev-parse --show-toplevel",
    "<world>/work/proj | rev-parse --git-common-dir",
    "<world>/work/proj | worktree list --porcelain",
    "<world>/OneDrive - Corp/agent-tracking/proj | rev-parse --git-dir",
    "<world>/OneDrive - Corp/agent-tracking/proj | rev-parse --git-common-dir",
    "<world>/OneDrive - Corp/agent-tracking/proj | config --get core.worktree",
    "<world>/OneDrive - Corp/agent-tracking/proj | symbolic-ref --quiet HEAD",
    # as before the store check
    "<world>/work/proj | merge-base --is-ancestor <sha> HEAD",
    "<world>/work/proj | -c core.quotePath=false log --first-parent --no-merges --name-only --format=%x1e%s%x1f "
    "<sha>..HEAD",
)
#: The git processes plain `st-harvest` starts under an external store whose folder is gone — measured the same way.
#: Reversed on purpose at step 4.2 (AB-D37 (5)): no register in either in-repo folder, so whether the project is tracked
#: is asked of the setting — its `config` line, the second.
EXTERNAL_HARVEST_WITHOUT_ARC_GIT = (
    "<world>/work/proj | rev-parse --show-toplevel",
    "<world>/work/proj | config --local --get sessiontracking.root",
    "<world>/work/proj | log --format=%H%x1f%s --grep=^chore(session-handoff): session ",
    "<world>/work/proj | log --first-parent --no-merges --format=%H%x1f%s -n 20",
)
#: The git processes plain `st-harvest` starts in this file's in-repo world — measured on the engine before step 4.2;
#: step 4.2 adds none (its register is on the disk, so the setting is not read).
IN_REPO_HARVEST_WITHOUT_ARC_GIT = (
    "<world>/work/proj | rev-parse --show-toplevel",
    "<world>/work/proj | log --format=%H%x1f%s --grep=^chore(session-handoff): session ",
    "<world>/work/proj | log --first-parent --no-merges --format=%H%x1f%s <sha>..HEAD",
)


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
    env.pop(GIT_LOG_VARIABLE, None)
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


# ---- a snapshot of the world: everything below its folder, `.git` folders included ----------------------------

def _is_a_git_directory(folder: Path) -> bool:
    """A repository's git data, or a linked work tree's part of it. A `HEAD` alone does not say so: `logs/` and
    `refs/remotes/origin/` hold one too."""
    return (folder / "HEAD").is_file() and ((folder / "objects").is_dir() or (folder / "commondir").is_file())


def _left_out_of_a_snapshot(path: Path, world_folder: Path) -> bool:
    """What a snapshot leaves out, each for its reason: git's index files — the `index` of a git directory, no other —
    because a READ (`git status`) rewrites the stat data an index caches (what an index HOLDS is asked of git:
    `GIT_STATE`); the log the logging `git` writes and the test empties; and that logging `git` itself, the test's own
    instrument."""
    an_index = path.name == "index" and path.is_file() and _is_a_git_directory(path.parent)
    return an_index or path in (world_folder / GIT_LOG, world_folder / LOGGING_BIN)


def _what_is_at(path: Path) -> tuple:
    """A folder, a link's target (never followed: a world may hold a link loop), or a file's bytes."""
    mode = path.lstat().st_mode
    if stat.S_ISLNK(mode):
        return ("link", os.readlink(path))
    if stat.S_ISDIR(mode):
        return ("folder",)
    try:
        return ("file", path.read_bytes())
    except OSError as exc:
        return ("a file that cannot be read", exc.strerror)


def _everything_below(world_folder: Path) -> dict:
    """Every entry below ``world_folder`` by its path — `.git` folders included — but what `_left_out_of_a_snapshot`
    names. A folder that cannot be listed is an entry saying so, never an error."""
    seen = {}

    def cannot_be_listed(exc: OSError) -> None:
        seen[Path(exc.filename).relative_to(world_folder).as_posix()] = ("a folder that cannot be listed",)

    for top, folders, files in os.walk(world_folder, onerror=cannot_be_listed):
        folders[:] = [name for name in folders if not _left_out_of_a_snapshot(Path(top) / name, world_folder)]
        for path in (Path(top) / name for name in folders + files):
            if not _left_out_of_a_snapshot(path, world_folder):
                seen[path.relative_to(world_folder).as_posix()] = _what_is_at(path)
    return seen


@dataclass(frozen=True)
class Said:
    """What one `st-harvest` call said — its exit code, stdout's lines, stderr as written — and, when a logging
    `git` was asked to, the git processes it started (``None``: not logged)."""
    rc: int
    out: list
    err: str
    git: list = None


class World:
    """A scratch project and its tracking root — see the module doc. ``store`` is the folder the pointer names (a
    builder that points it elsewhere moves it)."""

    def __init__(self, tmp_path: Path, engine: Path, *, in_repo: bool):
        self.base = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.in_repo = in_repo
        self.project = tmp_path / "work" / PROJECT
        self.before = None
        self.git_log = None
        self._new_project()
        if in_repo:
            self.store, self.git_data = self.project / ".tracking", None
            self.git("config", "--local", "sessiontracking.root", str(self.store))
            self._seed(self.project, prefix=".tracking/")
        else:
            self.store = tmp_path / "OneDrive - Corp" / "agent-tracking" / PROJECT
            self.git_data = Path(self._init_store()["git_data"])
            self._seed(self.store)
        self.git("switch", "-q", "-c", ALPHA)   # after the seed: in-repo, the arcs' folders are on alpha too

    # -- git, and the commands --
    def run(self, *command: str, cwd: Path = None, env: dict = None) -> subprocess.CompletedProcess:
        """``command`` in ``cwd`` (the project), in the world's environment (or ``env``)."""
        cwd = Path(cwd or self.project)
        assert cwd.resolve().is_relative_to(self.base.resolve()), cwd   # never a real repository
        return subprocess.run(list(command), cwd=cwd, env=env or self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout.strip()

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

    def harvest(self, *args: str, cwd: Path = None) -> Said:
        """`st-harvest <args>` from ``cwd`` (the project); the git processes it started when a logging `git` is in."""
        env = self.env if self.git_log is None else {**self.env, GIT_LOG_VARIABLE: str(self.git_log)}
        done = self.run("st-harvest", *args, cwd=cwd, env=env)
        return Said(done.returncode, done.stdout.splitlines(), done.stderr, self._logged_git())

    def resume(self, *args: str, cwd: Path = None) -> subprocess.CompletedProcess:
        return self.run("st-resume", *args, cwd=cwd)

    def point_at(self, folder: Path) -> None:
        """`git config --local sessiontracking.root <folder>`, set by hand — the store is now that folder."""
        self.git("config", "--local", "sessiontracking.root", str(folder))
        self.store = folder

    def _new_project(self) -> None:
        self.project.mkdir(parents=True)
        self.git("init", "-q", "-b", MAIN)
        _write(self.project / "code.txt", "0\n")
        self.git("add", "code.txt")
        self.git("commit", "-q", "-m", "init")

    def _init_store(self) -> dict:
        made = self.committed("st-tracking", "init", "--external", str(self.store))
        assert made["status"] == "created", made
        return made

    def _seed(self, repo_top: Path, prefix: str = "") -> None:
        """The register, the shared file, the resume.yaml and the two arcs, committed in ``repo_top``. An in-repo root
        also ignores its `local/` (the handoff's run directories), as a store does."""
        files = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT, "resume.yaml": RESUME_YAML,
                 f"arcs/{ALPHA}/context.md": ARC_CONTEXT,
                 **{f"arcs/{name}/arc.yaml": f"key: {key}\nstatus: open\nbranch: {name}\ncreated: 2026-12-01\n"
                    for name, key in ARCS.items()}}
        if self.in_repo:
            files[".gitignore"] = "local/\n*.st-tmp\n"
        for rel, text in files.items():
            _write(self.store / rel, text)
        self.git("add", *(prefix + rel for rel in files), cwd=repo_top)
        self.git("commit", "-q", "-m", "tracking files", cwd=repo_top)

    # -- alpha's one handoff, and the work after it --
    def a_handoff_of_alpha(self) -> None:
        """One handoff of `alpha` from the project's `alpha`: its base fetched with `st-resume --region`, staged and
        promoted with `st-handoff`. It records the project's HEAD as alpha's `last_handoff_head`."""
        fetched = self.resume("--region", "arc-status", "--arc", ALPHA)
        assert fetched.returncode == 0, fetched.stdout + fetched.stderr
        base = fetched.stdout.splitlines()[0][len("base: "):]
        payload = self.base / "payloads" / "alpha.md"
        _write(payload, f"---\nsession_title: Alpha one\n---\n## role: log-entry\n\n### summary\nAlpha one.\n\n"
                        f"### what_was_done\n- worked\n\n## role: arc-status base: {base}\nAlpha one\n")
        staged = self.committed("st-handoff", "--payload", str(payload), "--arc", ALPHA)
        assert staged["status"] == "stage_ok", staged
        assert self.committed("st-handoff", "--id", staged["handle"])["status"] == "committed"

    def project_work(self, *subjects: str) -> None:
        """One project commit per subject, in order, each changing a project file."""
        for subject in subjects:
            _write(self.project / "work.txt", f"{subject}\n")
            self.git("add", "work.txt")
            self.git("commit", "-q", "-m", subject)

    # -- the logging git --
    def log_the_git_processes(self) -> None:
        """A `git` first on PATH that runs the real one and, for a command `harvest` runs, writes one line per process
        to the log: the folder it runs in, then its arguments."""
        shim, self.git_log = self.base / LOGGING_BIN / "git", self.base / GIT_LOG
        _write(shim, f'#!/bin/sh\nif [ -n "${GIT_LOG_VARIABLE}" ]; then\n'
                     f'  printf \'%s | %s\\n\' "$(pwd -P)" "$*" >> "${GIT_LOG_VARIABLE}"\nfi\n'
                     f'exec \'{shutil.which("git")}\' "$@"\n')
        shim.chmod(0o755)
        _write(self.git_log, "")
        self.env["PATH"] = f"{shim.parent}{os.pathsep}{self.env['PATH']}"

    def _logged_git(self):
        """The processes logged so far, the world's folder written `<world>` and every full hash `<sha>`; the log is
        emptied for the next command."""
        if self.git_log is None:
            return None
        text = self.git_log.read_text(encoding="utf-8").replace(str(self.base.resolve()), "<world>")
        _write(self.git_log, "")
        return A_HASH.sub("<sha>", text).splitlines()

    # -- what is there --
    def _git_state(self, folder: Path):
        """`GIT_STATE` as git answers it in ``folder``; ``None`` when git CANNOT read it (or it is no folder)."""
        if not folder.is_dir():
            return None
        asked = {name: self.run("git", *args, cwd=folder) for name, args in GIT_STATE.items()}
        if any(done.returncode != 0 for done in asked.values()):
            return None
        return {name: done.stdout for name, done in asked.items()}

    def _work_trees(self) -> list:
        """Every work tree of the project's clone, as `git worktree list` names them."""
        listed = self.git("worktree", "list", "--porcelain").splitlines()
        return [Path(line[len("worktree "):]) for line in listed if line.startswith("worktree ")]

    def state(self) -> dict:
        """THE one shape of `before`, part by part: everything below the world's folder on disk (`_everything_below`),
        and what git has in each work tree of the clone and in the tracking root (`GIT_STATE`)."""
        parts = {"the disk below the world": _everything_below(self.base)}
        for folder in [*self._work_trees(), self.store]:
            parts[f"git in {os.path.relpath(folder, self.base)}"] = self._git_state(folder)
        return parts

    def snapshot(self) -> None:
        self.before = self.state()


# ---- given: the world before the command is asked ------------------------------------------------------

def given_a_project_and_its_tracking_root(tmp_path: Path, engine: Path, *, tracking: str = EXTERNAL) -> World:
    """This file's world WITHOUT alpha's handoff and work — for a story whose command is refused before any arc is
    read (the handoff takes a few seconds more)."""
    assert tracking in LAYOUTS, tracking
    return World(tmp_path, engine, in_repo=(tracking == IN_REPO))


def given_an_arc_with_work_since_its_handoff(tmp_path: Path, engine: Path, *, tracking: str = EXTERNAL) -> World:
    """This file's world (the module doc): alpha handed off once, then `WORK_AFTER_THE_HANDOFF` in the project."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=tracking)
    world.a_handoff_of_alpha()
    world.project_work(*WORK_AFTER_THE_HANDOFF)
    return world


def given_what_it_says_while_the_store_is_usable(world: World, *args: str) -> Said:
    """`st-harvest <args>` asked BEFORE the store is broken — whatever it says there (the git processes not logged)."""
    return world.harvest(*args)


def given_a_linked_work_tree(world: World) -> Path:
    """A linked work tree of the project's clone, on a new branch `side` from `main`."""
    tree = world.base / "work" / f"{PROJECT}-{SIDE}"
    world.git("worktree", "add", "-q", "-b", SIDE, str(tree), MAIN)
    return tree


def given_a_schema_1_register_in_the_tracking_root(world: World) -> None:
    """The tracking root's register replaced by a schema-1 one (not committed)."""
    _write(world.store / "handoff" / "registry.yaml", REGISTRY_SCHEMA_1)


def given_a_register_that_does_not_parse_in_the_tracking_root(world: World) -> None:
    """The tracking root's register replaced by `A_REGISTER_THAT_DOES_NOT_PARSE` (not committed)."""
    _write(world.store / "handoff" / "registry.yaml", A_REGISTER_THAT_DOES_NOT_PARSE)


def given_a_logging_git(world: World) -> None:
    world.log_the_git_processes()


# ---- the kinds of store: builder nouns (as tests/test_resume_store_check.py makes them) ----------------------

def _tracking_files_copied_into(world: World, folder: Path) -> Path:
    """The store's files copied into ``folder`` — no `.git`, no `local/`: pointed at, it LOOKS like a tracking root."""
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


def _files_below(folder: Path) -> list:
    """Every file below ``folder`` but git's, as a path relative to it — to be added BY NAME."""
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*")
                  if path.is_file() and ".git" not in path.relative_to(folder).parts)


def a_store_whose_git_data_is_gone(world: World) -> World:
    world.git_data.rename(world.git_data.with_name("proj moved-aside.git"))
    return world


def a_pointer_at_a_repository_holding_the_tracking_files(world: World, *,
                                                         in_a_folder_named: str = "a repository") -> World:
    """An ordinary repository — its git data inside it — holding a copy of the files, committed."""
    repository = _tracking_files_copied_into(world, world.base / in_a_folder_named)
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
    """A repository set up by hand the way a submodule is — git data outside, `core.worktree` set — holding a copy of
    the files."""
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


def a_store_whose_git_data_names_an_extension_no_git_knows(world: World) -> World:
    """`core.repositoryformatversion = 1` and `AN_EXTENSION_NO_GIT_KNOWS` in the store's git data: git refuses the
    data, and says why on two lines (folded where the store's sentence is made)."""
    config = str(world.git_data / "config")
    world.git("config", "-f", config, "core.repositoryformatversion", "1")
    world.git("config", "-f", config, AN_EXTENSION_NO_GIT_KNOWS, "true")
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


def a_pointer_at_a_symlink_loop(world: World) -> World:
    """The pointer names a symbolic link to a link back to it — skipped where links cannot be made."""
    first, second = world.base / "loop-a", world.base / "loop-b"
    try:
        first.symlink_to(second)
        second.symlink_to(first)
    except OSError as exc:
        pytest.skip(f"symbolic links cannot be made here: {exc}")
    world.point_at(first)
    return world


#: The stores a handoff refuses whose files are still there to read — the builder, and the sentence's own words.
STORES_HARVEST_STILL_READS = {
    "git-data-gone": (a_store_whose_git_data_is_gone, (HISTORY_MISSING,)),
    "a-repository": (a_pointer_at_a_repository_holding_the_tracking_files, (REPOSITORY_INSIDE, NOT_A_STORE)),
    "dot-git-no-pointer": (a_store_whose_dot_git_is_no_pointer, (NO_GITDIR_POINTER, NOT_A_STORE)),
    "a-plain-copy": (a_pointer_at_a_plain_copy_of_the_tracking_files, (NON_EMPTY_FOLDER, NOT_A_STORE)),
    "another-repositorys-work-tree": (a_pointer_at_another_repositorys_linked_work_tree, (LINKED_ELSEWHERE,)),
    "core-worktree-set": (a_pointer_at_a_checkout_whose_git_data_names_its_work_tree, (OWN_WORK_TREE_SET,)),
    "detached-head": (a_store_on_a_detached_head, (DETACHED_STORE,)),
    "git-data-git-will-not-take": (a_store_whose_git_data_git_will_not_take, (DATA_NOT_TAKEN,)),
    "an-extension-no-git-knows": (a_store_whose_git_data_names_an_extension_no_git_knows,
                                  (DATA_NOT_TAKEN, THE_EXTENSIONS_NAME)),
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
    """`st-arc list --json` asked in the world as it now is: it asks the same chain and must refuse (`error`, exit 2);
    its reason is the store's sentence."""
    rc, result = world.answered("st-arc", "list", "--json", cwd=cwd)
    assert (rc, result.get("status")) == (2, "error"), result
    return result["reason"]


# ---- when: the command is asked (both repositories are snapshot first) ----------------------------------

def when_st_harvest(world: World, *args: str, cwd: Path = None) -> Said:
    world.snapshot()
    return world.harvest(*args, cwd=cwd)


def when_st_harvest_while_the_root_cannot_be_listed(world: World, *args: str) -> Said:
    """`st-harvest <args>` while the tracking root's mode is `SEARCHED_NOT_LISTED`. Both repositories are snapshot
    BEFORE the mode changes and the mode is restored in a `finally`. Skipped where the mode does not bind (as root, or
    on a filesystem that ignores modes)."""
    world.snapshot()
    mode = stat.S_IMODE(world.store.stat().st_mode)
    world.store.chmod(SEARCHED_NOT_LISTED)
    try:
        _skip_unless_it_cannot_be_listed(world.store)
        return world.harvest(*args)
    finally:
        world.store.chmod(mode)


def _skip_unless_it_cannot_be_listed(folder: Path) -> None:
    try:
        os.listdir(folder)
    except PermissionError:
        return
    pytest.skip(f"{folder} can still be listed at mode {SEARCHED_NOT_LISTED:o}: the mode does not bind here")


def when_st_harvest_while_the_stores_branch_name_is_not_utf8(world: World, *args: str) -> Said:
    """`st-harvest <args>` while the store's branch is named `A_BRANCH_NAME_NOT_UTF8`. The world is snapshot AFTER the
    rename and the name is left: renaming it back would append to the store's reflogs, which the snapshot holds.
    Skipped where git or the filesystem refuses such a name."""
    try:
        renamed = world.run("git", "branch", "-m", MAIN, A_BRANCH_NAME_NOT_UTF8, cwd=world.store).returncode == 0
    except UnicodeError:
        renamed = False
    if not renamed:
        pytest.skip(f"the store's branch cannot be named {A_BRANCH_NAME_NOT_UTF8!r} here")
    return when_st_harvest(world, *args)


# ---- in-process: for the structural one-offs at the end, which replace a name harvest calls ------------------

#: The stores the once-test asks about: one nothing refuses (every later step is reached), one a handoff refuses whose
#: register loads, one with nothing to load.
STORES_ASKED_ONCE = {"usable": a_usable_store, "the-load-succeeds": a_store_on_a_detached_head,
                     "the-load-fails": a_store_whose_folder_is_gone}
#: Each command the once-test runs — its arguments — and how often it may ask the store: with `--arc` once, without
#: it never (contract 4.4).
TIMES_ASKED = {"with-arc": (("--arc", ALPHA), 1), "without-arc": ((), 0)}
#: A finding whose sentence holds a line break (a tracking root's own path may hold one): the `!` line folds it.
A_REASON_ON_TWO_LINES = "the tracking root /a/folder\n\tnamed on two lines cannot be used"
#: That reason as the ONE `!` line says it: its line break folded to a single space, every word kept.
A_REASON_ON_TWO_LINES_FOLDED = "the tracking root /a/folder named on two lines cannot be used"


def _as_the_world(monkeypatch, world: World) -> None:
    """The world's environment for an IN-PROCESS command: its git identity and config, its home, its cwd."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    for name, value in world.env.items():
        if name.startswith("GIT_") or name in ("HOME", "LOCALAPPDATA"):
            monkeypatch.setenv(name, value)
    monkeypatch.chdir(world.project)


def harvested_in_process(monkeypatch, world: World, *args: str) -> Said:
    """`harvest.main(<args>)` in THIS process, in the world's environment and from its project (its streams passed
    in: `main` binds the real ones at import) — for a test that replaces a name harvest calls."""
    _as_the_world(monkeypatch, world)
    out, err = io.StringIO(), io.StringIO()
    rc = harvest.main(list(args), out=out, err=err)
    return Said(rc, out.getvalue().splitlines(), err.getvalue())


# ---- then: the three kinds of assertion ------------------------------------------------------------------

def then_it_listed(said: Said, *subjects: str) -> None:
    """Asserts that `said` represents a successful command execution with stdout exactly matching the given subjects
    and no stderr output. The order of subjects is significant."""
    assert said.rc == 0, f"Command failed with exit code {said.rc}: {said.err}"
    assert not said.err, f"Expected no stderr output, but got: {said.err}"
    assert said.out == list(subjects), f"Output mismatch: expected {list(subjects)}, got {said.out}"


def then_it_noted_and_listed(said: Said, *, notes: tuple, listed: tuple) -> None:
    """
    Asserts that `said` represents a successful command execution with stdout exactly matching the given `listed`
    subjects and stderr containing specific notes in the exact order provided. The order of notes is significant,
    and no warning line starting with `LEAD_IN` should be present.

    - Exit code is 0.
    - Stdout matches exactly the `listed` tuple.
    - Stderr contains exactly as many lines as there are entries in `notes`, each line holding the corresponding
      note from `notes`.
    - No stderr line starts with `LEAD_IN`.
    """
    assert not any(line.startswith(LEAD_IN) for line in said.err.splitlines()), \
        f"Stderr contains a warning line starting with LEAD_IN: {said.err}"
    assert said.rc == 0, f"Command failed with exit code {said.rc}: {said.err}"
    assert said.out == list(listed), f"Output mismatch: expected {list(listed)}, got {said.out}"
    err_lines = said.err.splitlines()
    assert len(err_lines) == len(notes), f"Expected {len(notes)} notes, got {len(err_lines)} lines on stderr"
    for i, (line, note) in enumerate(zip(err_lines, notes)):
        assert note in line, f"Note mismatch at line {i}: expected it to hold '{note}', got '{line}'"


def then_it_said_as_before(said: Said, before: Said) -> None:
    """
    Asserts that the `said` and `before` Said instances are equal in their exit code,
    stdout lines, and stderr content — and that stderr holds no warning line. The git processes field is not
    compared.
    """
    assert not any(line.startswith(LEAD_IN) for line in said.err.splitlines()), \
        f"Stderr contains a warning line starting with LEAD_IN: {said.err}"
    assert said.rc == before.rc, f"Exit codes differ: {said.rc} != {before.rc}"
    assert said.out == before.out, f"Stdout lines differ:\n{said.out}\n!=\n{before.out}"
    assert said.err == before.err, f"Stderr differs:\n{said.err}\n!=\n{before.err}"


def then_it_said_as_before_under_one_warning(said: Said, before: Said, *, the_sentence: str,
                                             saying_each: tuple) -> None:
    """
    Asserts that `said` represents a command execution where stderr contains exactly one warning line starting with
    `LEAD_IN` followed by the store's sentence and specific phrases. The rest of stderr, stdout, and exit code match
    those of `before`.

    - Exit code is the same as in `before`.
    - Stdout matches exactly the `before.out`.
    - Stderr starts with a single line that is `LEAD_IN + the_sentence` containing every string in `saying_each`.
    - No other stderr line starts with `LEAD_IN`.
    - The remaining lines of stderr match exactly `before.err`.
    """
    assert said.rc == before.rc, f"Exit codes differ: {said.rc} != {before.rc}: {said.err}"
    assert said.out == before.out, f"Stdout mismatch: expected {before.out}, got {said.out}"
    err_lines = said.err.splitlines()
    assert len(err_lines) > 0, "Expected at least one line on stderr"
    assert err_lines[0] == LEAD_IN + the_sentence, f"First stderr line does not match: {err_lines[0]}"
    for phrase in saying_each:
        assert phrase in err_lines[0], f"Phrase '{phrase}' missing from first stderr line"
    assert sum(line.startswith(LEAD_IN) for line in err_lines) == 1, f"Not exactly one warning line: {said.err}"
    assert err_lines[1:] == before.err.splitlines(), f"Remaining stderr mismatch: expected {before.err}, got {said.err}"


def then_its_warning_line_is_the_first_line_st_resume_prints(said: Said, summary: subprocess.CompletedProcess) -> None:
    """
    Asserts that the warning line in `said` matches exactly with the first line of `summary.stdout`.

    - Both `st-harvest --arc alpha` and `st-resume` must have been run in the same world.
    - The `summary` process must have a return code of 0, indicating successful execution.
    - The first line of `summary.stdout` must start with the constant `LEAD_IN`.
    - The first line of `said.err` must match byte for byte with the first line of `summary.stdout`.

    If any assertion fails, it will provide clear messages showing both lines for comparison.
    """
    assert summary.returncode == 0, f"st-resume failed with exit code {summary.returncode}: {summary.stderr}"
    summary_lines = summary.stdout.splitlines()
    assert summary_lines, "st-resume did not produce any output"
    first_summary_line = summary_lines[0]
    assert first_summary_line.startswith(LEAD_IN), \
        f"The first line of st-resume's output does not start with '{LEAD_IN}': {first_summary_line}"

    harvest_lines = said.err.splitlines()
    assert harvest_lines, "st-harvest did not produce any error output"
    first_harvest_line = harvest_lines[0]

    assert first_harvest_line == first_summary_line, (
        f"Warning lines do not match:\n"
        f"  st-resume: {first_summary_line!r}\n"
        f"  st-harvest: {first_harvest_line!r}"
    )


def then_it_refused(said: Said, *, saying_each: tuple, the_sentence: str = None, not_saying: tuple = ()) -> None:
    """Asserts that `st-harvest` was refused with exit code 2, no stdout, and stderr holding specific phrases.

    - Exit code is 2.
    - No output on stdout (`out` is an empty list).
    - Stderr is exactly one line starting with `PREFIX` and ending with a newline, containing no "Traceback".
    - Stderr contains every string in `saying_each`.
    - Stderr does not contain any string in `not_saying`.
    - If `the_sentence` is provided, stderr matches exactly `PREFIX + the_sentence + "\\n"`.
    """
    assert said.rc == 2, f"Expected exit code 2, got {said.rc}: {said.err}"
    assert said.out == [], f"Expected no stdout, got: {said.out}"
    assert len(said.err.splitlines()) == 1, f"Expected one line on stderr, got: {said.err}"
    assert said.err.startswith(PREFIX), f"Stderr does not start with '{PREFIX}': {said.err}"
    assert said.err.endswith("\n"), f"Stderr does not end with a newline: {said.err}"
    assert "Traceback" not in said.err, f"Unexpected traceback in stderr: {said.err}"

    for phrase in saying_each:
        assert phrase in said.err, f"Expected '{phrase}' in stderr, but found: {said.err}"

    for phrase in not_saying:
        assert phrase not in said.err, f"Did not expect '{phrase}' in stderr, but found: {said.err}"

    if the_sentence is not None:
        assert said.err == f"{PREFIX}{the_sentence}\n", f"Expected exactly the sentence on stderr, got: {said.err}"


def then_it_started_exactly(said: Said, processes: tuple) -> None:
    """Asserts that the `st-harvest` command started exactly the git processes specified in `processes`.

    - First, checks if a logging git was used (`said.git` is not None).
    - Then, asserts that the list of git processes matches exactly with the provided `processes`.
    """
    assert said.git is not None, "The test forgot to call `given_a_logging_git`."
    assert tuple(said.git) == processes, f"Git processes did not match:\nExpected: {processes}\nGot: {tuple(said.git)}"


def _entries_that_differ(before, now) -> list:
    """The entries of one part of a snapshot that differ — added (`+`), gone (`-`) or changed (`~`); a part that could
    be read on one side only is named as such."""
    if not isinstance(before, dict) or not isinstance(now, dict):
        return [f"readable before: {before is not None}, now: {now is not None}"]
    return [f"{'+' if name not in before else '-' if name not in now else '~'} {name}"
            for name in sorted(set(before) | set(now)) if before.get(name) != now.get(name)]


def then_nothing_was_written(world: World) -> None:
    """Nothing was written: every part of `World.state()` — the disk below the world's folder, `.git` folders included,
    and what git has in each work tree and in the tracking root — is as the snapshot before the command had it. Each
    part that moved is named, with the entries that differ.

    What it cannot see: what `_left_out_of_a_snapshot` leaves out, and a write the SAME command also made in a run
    BEFORE the snapshot — a story that asks `given_what_it_says_while_the_store_is_usable` first holds that write in
    its snapshot already."""
    assert world.before is not None, "no snapshot was taken before the command: ask it with a when_ verb"
    now = world.state()
    moved = {part: _entries_that_differ(world.before.get(part), now.get(part))
             for part in sorted(set(world.before) | set(now)) if world.before.get(part) != now.get(part)}
    assert not moved, "written: " + "; ".join(f"{part}: {', '.join(entries)}" for part, entries in moved.items())


# ==== the stories =========================================================================================

# ---- the stores with nothing to read: refused in the store's words (contract 4.2 item 1) ---------------------

@pytest.mark.parametrize("kind", list(STORES_WITH_NOTHING_TO_READ))
def test_a_store_with_nothing_to_read_is_refused_in_the_store_checks_words_not_file_not_found(tmp_path, engine, kind):
    """`st-harvest --arc alpha` under a store with nothing to read is refused in the store's sentence."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine)
    a_store_that_is, own_words = STORES_WITH_NOTHING_TO_READ[kind]
    a_store_that_is(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_refused(said, saying_each=own_words, the_sentence=the_sentence, not_saying=(FILE_NOT_FOUND,))
    then_nothing_was_written(world)


def test_under_a_finding_a_register_that_does_not_parse_is_refused_in_the_stores_sentence(tmp_path, engine):
    """Ruling (a): ANY failed load under a finding is the store's refusal — a register that is there and does not
    parse too, not only a missing one (each store with nothing to read above is a missing file)."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine)
    a_store_on_a_detached_head(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)
    given_a_register_that_does_not_parse_in_the_tracking_root(world)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_refused(said, saying_each=(DETACHED_STORE,), the_sentence=the_sentence, not_saying=(INVALID_YAML,))
    then_nothing_was_written(world)


def test_without_a_finding_a_register_that_does_not_parse_is_refused_in_its_own_words(tmp_path, engine):
    """The control: the same register under a usable store is refused in the register's own words, as before."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine)
    given_a_register_that_does_not_parse_in_the_tracking_root(world)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_refused(said, saying_each=(INVALID_YAML,),
                    the_sentence=f"{INVALID_YAML} {world.store / 'handoff' / 'registry.yaml'}")
    then_nothing_was_written(world)


# ---- T-185: an in-repo root named by its absolute path, seen from a LINKED work tree (contract 4.2 item 3) -----

def test_from_a_linked_work_tree_an_in_repo_root_named_by_its_absolute_path_is_refused(tmp_path, engine):
    """`st-harvest --arc alpha` from a linked work tree refuses an in-repo root named by its absolute path."""
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine, tracking=IN_REPO)
    linked_tree = given_a_linked_work_tree(world)
    the_sentence = the_sentence_st_arc_refuses_with(world, cwd=linked_tree)

    said = when_st_harvest(world, "--arc", ALPHA, cwd=linked_tree)

    then_it_refused(said, saying_each=(ANOTHER_WORK_TREE, str(world.project)), the_sentence=the_sentence)
    then_nothing_was_written(world)


# ---- the stores a handoff refuses whose files are still there: as before, under ONE `!` line (4.2 item 4) -----

@pytest.mark.parametrize("kind", list(STORES_HARVEST_STILL_READS))
def test_a_store_a_handoff_would_refuse_still_gives_the_same_list_under_one_warning_line(tmp_path, engine, kind):
    """`st-harvest --arc alpha` says the same as before under one warning line after a store is broken."""
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)
    before = given_what_it_says_while_the_store_is_usable(world, "--arc", ALPHA)
    a_store_that_is, own_words = STORES_HARVEST_STILL_READS[kind]
    a_store_that_is(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_said_as_before_under_one_warning(said, before, the_sentence=the_sentence, saying_each=own_words)
    then_nothing_was_written(world)


def test_a_store_only_warned_of_in_a_folder_named_with_the_t185_words_is_listed_not_refused(tmp_path, engine):
    """T-185 is the finding's FLAG, never its words: a repository holding the files — a store a handoff refuses, its
    files there — in a folder whose NAME holds the T-185 sentence's words is listed under the `!` line."""
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)
    before = given_what_it_says_while_the_store_is_usable(world, "--arc", ALPHA)
    a_pointer_at_a_repository_holding_the_tracking_files(world, in_a_folder_named=ANOTHER_WORK_TREE)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_said_as_before_under_one_warning(said, before, the_sentence=the_sentence,
                                             saying_each=(REPOSITORY_INSIDE, ANOTHER_WORK_TREE))
    then_nothing_was_written(world)


@pytest.mark.parametrize("kind", ["git-data-gone", "detached-head"])
def test_the_warning_line_is_the_first_line_st_resume_prints_for_the_same_store(tmp_path, engine, kind):
    """
    Tests that the warning line in `st-harvest --arc alpha` matches exactly with the first line of `st-resume`.
    """
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)
    a_store_that_is, _ = STORES_HARVEST_STILL_READS[kind]
    a_store_that_is(world)

    said = when_st_harvest(world, "--arc", ALPHA)
    summary = world.resume()

    then_its_warning_line_is_the_first_line_st_resume_prints(said, summary)


@pytest.mark.parametrize("case", list(ARCS_HARVEST_ANSWERS_ITSELF))
def test_under_a_store_a_handoff_would_refuse_harvests_own_notes_and_refusals_follow_the_warning_line(
        tmp_path, engine, case):
    """
    Under a store a handoff would refuse, `st-harvest --arc <arc>` opens stderr with ONE warning line — the store's
    sentence — and then answers in its own words, as before: its note and the fallback, or its refusal.
    """
    arc = ARCS_HARVEST_ANSWERS_ITSELF[case]
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)
    before = given_what_it_says_while_the_store_is_usable(world, "--arc", arc)
    a_store_on_a_detached_head(world)
    the_sentence = the_sentence_st_arc_refuses_with(world)

    said = when_st_harvest(world, "--arc", arc)

    then_it_said_as_before_under_one_warning(said, before, the_sentence=the_sentence, saying_each=(DETACHED_STORE,))
    then_nothing_was_written(world)


# ---- characterized first: every state this slice must not move, green on the engine before it ---------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_usable_store_and_an_in_repo_root_list_the_work_since_the_handoff_and_nothing_else(tmp_path, engine, layout):
    """A characterization, green before the store check."""
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine, tracking=layout)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_listed(said, *reversed(WORK_AFTER_THE_HANDOFF))
    then_nothing_was_written(world)


def test_an_arc_the_store_does_not_hold_is_refused_in_harvests_own_words(tmp_path, engine):
    """A characterization, green before the store check: harvest's own refusal of an arc that is not there."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine)

    said = when_st_harvest(world, "--arc", NO_SUCH_ARC)

    then_it_refused(said, saying_each=(NO_ARC_FILE, NO_SUCH_ARC))
    then_nothing_was_written(world)


def test_an_arc_with_no_handoff_yet_says_so_and_falls_back_to_the_last_commits(tmp_path: Path, engine: Path):
    """
    Tests that `st-harvest --arc beta` under a usable external store, where arc `beta` records no handoff yet,
    says so and falls back to the last commits of the project.
    """
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)

    said = when_st_harvest(world, "--arc", BETA)

    then_it_noted_and_listed(said, notes=(RECORDS_NO_HANDOFF, FALLING_BACK),
                             listed=(*reversed(WORK_AFTER_THE_HANDOFF), "init"))
    then_nothing_was_written(world)


def test_a_schema_1_register_in_a_store_a_handoff_would_refuse_keeps_its_own_refusal(tmp_path, engine):
    """A schema-1 register in a detached HEAD store is refused with SCHEMA_1, not DETACHED_STORE."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine)
    given_a_schema_1_register_in_the_tracking_root(world)
    a_store_on_a_detached_head(world)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_refused(said, saying_each=(SCHEMA_1,), not_saying=(DETACHED_STORE,))
    then_nothing_was_written(world)


def test_a_schema_1_register_whose_root_is_in_another_work_tree_says_schema_1(tmp_path, engine):
    """Characterization, green on the engine before this change: the ORDER of the refusals."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine, tracking=IN_REPO)
    linked_tree = given_a_linked_work_tree(world)
    given_a_schema_1_register_in_the_tracking_root(world)

    said = when_st_harvest(world, "--arc", ALPHA, cwd=linked_tree)

    then_it_refused(said, saying_each=(SCHEMA_1,), not_saying=(ANOTHER_WORK_TREE,))
    then_nothing_was_written(world)


# ---- without `--arc` nothing is asked, whatever the store is (contract 4.4) ----------------------------------

def test_without_arc_a_store_whose_folder_is_gone_changes_nothing(tmp_path, engine):
    """`st-harvest` without `--arc` does not ask the store, whatever it is.

    When the store's folder is gone, plain `st-harvest` says exactly what it said before.
    """
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)
    before = given_what_it_says_while_the_store_is_usable(world)
    a_store_whose_folder_is_gone(world)

    said = when_st_harvest(world)

    then_it_said_as_before(said, before)
    then_nothing_was_written(world)


# ---- the chain cannot be asked: it RAISES there, and harvest goes on as before (contract 4.1) -----------------

def test_a_pointer_at_a_symlink_loop_still_says_file_not_found(tmp_path, engine):
    """The chain raises on a symbolic-link loop (`RuntimeError`): the register's load says what is wrong, as before."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine)
    a_pointer_at_a_symlink_loop(world)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_refused(said, saying_each=(FILE_NOT_FOUND, str(world.store)))
    then_nothing_was_written(world)


def test_a_root_holding_the_files_that_cannot_be_listed_says_as_before(tmp_path, engine):
    """The chain raises on a root it cannot list (`OSError`): no finding, so no warning line — as before."""
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)
    before = given_what_it_says_while_the_store_is_usable(world, "--arc", ALPHA)
    a_pointer_at_a_plain_copy_of_the_tracking_files(world)

    said = when_st_harvest_while_the_root_cannot_be_listed(world, "--arc", ALPHA)

    then_it_said_as_before(said, before)
    then_nothing_was_written(world)


def test_a_usable_store_whose_branch_name_is_not_utf8_says_as_before(tmp_path, engine):
    """The chain raises on a branch name that is not UTF-8 (`UnicodeDecodeError`): no finding — as before."""
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)
    before = given_what_it_says_while_the_store_is_usable(world, "--arc", ALPHA)

    said = when_st_harvest_while_the_stores_branch_name_is_not_utf8(world, "--arc", ALPHA)

    then_it_said_as_before(said, before)
    then_nothing_was_written(world)


# ---- the git processes, counted whole: a cost no output shows (a logging `git` first on PATH) -----------------

def test_in_repo_an_arc_harvest_starts_the_git_processes_it_started_before(tmp_path, engine):
    """
    Pins the git processes `st-harvest --arc alpha` starts in an in-repo root.
    Asserts a cost: no output shows that it started these processes.
    """
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine, tracking=IN_REPO)
    given_a_logging_git(world)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_started_exactly(said, IN_REPO_ARC_HARVEST_GIT)


def test_under_a_usable_store_an_arc_harvest_adds_only_the_store_chains_git_processes(tmp_path, engine):
    """
    Tests that `st-harvest --arc alpha` under a usable external store starts exactly the git processes
    it started before checking the store, plus the store chain's own processes.
    """
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)
    given_a_logging_git(world)

    said = when_st_harvest(world, "--arc", ALPHA)

    then_it_started_exactly(said, EXTERNAL_ARC_HARVEST_GIT)


def test_without_arc_harvest_starts_the_git_processes_it_started_before_whatever_the_store(tmp_path, engine):
    """
    Tests that `st-harvest` without `--arc` starts exactly the git processes it started before checking the store.
    """
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine)
    a_store_whose_folder_is_gone(world)
    given_a_logging_git(world)

    said = when_st_harvest(world)

    then_it_started_exactly(said, EXTERNAL_HARVEST_WITHOUT_ARC_GIT)


def test_in_repo_harvest_without_arc_starts_the_git_processes_it_started_before(tmp_path, engine):
    """
    Pins the git processes plain `st-harvest` starts in an in-repo root: whether the project is tracked is asked of
    the disk first, which holds the register, so no `config` process is started (step 4.2, ruled 2026-12-17).
    Asserts a cost: no output shows that it started these processes.
    """
    world = given_an_arc_with_work_since_its_handoff(tmp_path, engine, tracking=IN_REPO)
    given_a_logging_git(world)

    said = when_st_harvest(world)

    then_it_started_exactly(said, IN_REPO_HARVEST_WITHOUT_ARC_GIT)


# ---- the structural one-offs: the boundary of the DSL, each imperative on purpose -----------------------------
# Each runs `harvest.main` in this process, in the world's environment, with a name harvest calls replaced.

@pytest.mark.parametrize("command", list(TIMES_ASKED))
@pytest.mark.parametrize("kind", list(STORES_ASKED_ONCE))
def test_one_command_asks_the_store_once_with_arc_and_never_without(tmp_path, engine, monkeypatch, kind, command):
    """A structural one-off: how often one command asks the store. Imperative on purpose — BOTH names the chain is
    called by (harvest's, and `store.usable`'s) are replaced by one spy that answers as the chain does."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine)
    STORES_ASKED_ONCE[kind](world)
    args, times = TIMES_ASKED[command]
    the_chain = usable.store_finding
    calls = []

    def spy_store_finding(roots):
        calls.append(roots)
        return the_chain(roots)

    monkeypatch.setattr(harvest, "store_finding", spy_store_finding)
    monkeypatch.setattr(usable, "store_finding", spy_store_finding)
    harvested_in_process(monkeypatch, world, *args)
    assert len(calls) == times, f"the store was asked {len(calls)} times: {calls}"


def test_the_warning_line_folds_a_sentence_that_holds_a_line_break(tmp_path, engine, monkeypatch):
    """A structural one-off, imperative on purpose — the `!` line is ONE line whatever the store's sentence holds (no
    real store hands harvest such a sentence today, so the chain harvest calls is replaced)."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine)
    monkeypatch.setattr(harvest, "store_finding", lambda roots: StoreFinding(reason=A_REASON_ON_TWO_LINES))

    said = harvested_in_process(monkeypatch, world, "--arc", ALPHA)

    lines = said.err.splitlines()
    assert lines[:1] == [LEAD_IN + A_REASON_ON_TWO_LINES_FOLDED], f"stderr:\n{said.err}"
    assert len(lines) > 1 and RECORDS_NO_HANDOFF in lines[1], f"stderr:\n{said.err}"


def test_a_chain_that_raises_anything_else_is_not_swallowed(tmp_path, engine, monkeypatch):
    """A structural one-off, imperative on purpose: harvest's reader takes only the three errors the chain raises
    where it cannot be asked — a `gitio.StoreError` reaches the caller."""
    world = given_a_project_and_its_tracking_root(tmp_path, engine)

    def a_chain_that_raises(roots):
        raise StoreError("a store path reached the project's adapter")

    monkeypatch.setattr(harvest, "store_finding", a_chain_that_raises)

    with pytest.raises(StoreError):
        harvested_in_process(monkeypatch, world, "--arc", ALPHA)
