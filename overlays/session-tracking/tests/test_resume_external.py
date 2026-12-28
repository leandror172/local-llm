"""`st-resume` against an EXTERNAL tracking store (session-arcs step 3.4, slice C; ARC-D8, ARC-D9, ARC-D14,
AB-D25).

Under a tracking root outside the project (`Roots.is_external`) the arcs and their session entries live in
the store's ONE folder: no ref of the project holds one. `st-resume` takes that from the one answer
`arcs.keys.refs_hold_arcs`, asked once where the roots are known (`resume/cli`), and tells its readers:

| what the summary reads                                          | external root            | in-repo             |
|-----------------------------------------------------------------|--------------------------|---------------------|
| which arcs there are (`arcs`, `recent_sessions`)                | the store's folder       | every ref + folder  |
| an open arc's entries, the project on another branch            | the store's folder       | its branch's ref    |
| an arc that is not in the folder (`st-resume <arc>`)            | refused: no ref is read  | its branch's ref    |
| whether the arc's branch exists, how far ahead it is            | the PROJECT's refs       | the project's refs  |
| zero commits ahead of the default branch                        | said as counted          | "merged"            |

Every story runs in BOTH layouts: the in-repo world is the control, and where the text differs by design
the test says both. The store is made by the REAL `st-tracking init --external` through its launcher
(`conftest.st_engine`), in a folder whose path has spaces, with `HOME` and `LOCALAPPDATA` redirected into
`tmp_path`; the real home's `~/.local/share/session-tracking` is WATCHED, never cleaned. The project has a
local bare remote (`origin/HEAD` -> main) and its path has no space. Arcs are made by the real `st-arc`,
handoffs by the real `st-handoff --arc`. Every world is built inside the test body, never in a fixture: the
mutation tool reads FAILED lines only.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per
test:** the SUMMARIES vary a sequence of arc commands and handoffs and read `given_… / when_… / then_…`;
the arc the folder does not hold is a state -> verdict pair (`then_it_refused`); the two stories from a folder
that is no repository (characterizations, pinned as the engine does it) read the same; the pins at the end —
the forced answer, its mirror (forced the other way, in-repo), the ref that is not read, the answer asked once,
the default of `steps.Context` — are structural one-offs, left imperative and marked as the boundary.
Three kinds of assertion, and no fourth: what `st-resume` PRINTED (`then_it_printed`), how it ENDED
(`then_it_refused`), and that NOTHING was written (`then_nothing_was_written`). `when_st_resume` snapshots
both repositories just before it runs. Self-contained on purpose — the mutation tool copies one test file
plus conftest.py.
"""

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from sessiontracking.arcs import keys
from sessiontracking.entry import parse_entry
from sessiontracking.handoff.gitio import StoreError
from sessiontracking.register import load_register
from sessiontracking.resume import arcref, cli
from sessiontracking.resume.config import load_resume_config
from sessiontracking.resume.steps import Context, render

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
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"
PROJECT = "proj"
MAIN, OTHER, SHORT_LIVED = "main", "other", "short-lived"
#: The two layouts every story runs in: the store outside the project, and the control inside it.
EXTERNAL, IN_REPO = "external", "in-repo"
LAYOUTS = [EXTERNAL, IN_REPO]
#: Two arcs and their keys; a name no arc has.
ALPHA, BETA, KEY_A, KEY_B, NO_SUCH_ARC = "alpha", "beta", "ZA", "ZB", "nosuch"

# The steps a world's resume.yaml can hold — a story names the ones it is about, so it sees only their lines.
THE_ARC_LIST = '  - kind: arcs\n    title: "-- arcs --"\n    fallback: "(no open arc)"\n'
RECENT_SESSIONS = '  - kind: recent_sessions\n    title: "-- recent --"\n    fallback: "(no session yet)"\n'
THE_ARCS_STATUS = '  - kind: region\n    role: arc-status\n    title: "-- arc status --"\n    fallback: "(no arc status)"\n'
THE_LAST_SESSION = ('  - kind: log_next\n    role: arc-status\n    title: "-- last session --"\n'
                    '    fallback: "(no session yet)"\n')
#: The titles and fallbacks those steps print.
ARCS, NO_OPEN_ARC, RECENT, ARC_STATUS, LAST_SESSION = "-- arcs --", "(no open arc)", "-- recent --", "-- arc status --", "-- last session --"

# The first lines of ALPHA's own summary (`arcwhere`), and the line said of an arc read from a ref (`cli`).
ALPHA_ON_ITS_BRANCH = "arc 'alpha' (ZA): open, bound to branch 'alpha' — this checkout is on it."
ALPHA_FROM_MAIN = ("arc 'alpha' (ZA): open, bound to branch 'alpha' — this checkout is on 'main'. A handoff for the arc "
                   "is refused here: switch to 'alpha', or move the arc here with `st-arc bind alpha`.")
#: The warning under it; `.format()` it with how many — "1 commit", "3 commits".
ALPHAS_BRANCH_HOLDS = ("! refs/heads/alpha holds {} this branch lacks: bound here, the arc would leave them behind — "
                       "merge it first. (Refs are read as they are; nothing was fetched.)")
ALPHA_READ_FROM_ITS_BRANCH = ("(arc 'alpha' is not in this checkout: read from refs/heads/alpha, as that ref is — "
                              "nothing was fetched)")

# The refusals' own words: an arc the folder does not hold, under each layout.
NOT_IN_THE_STORE = "is not in the tracking store"
THE_STORE_IS_THE_ONLY_PLACE = "is the only place an arc lives"
LIST_SHOWS_THE_ARCS = "`st-arc list` shows the arcs that exist"
NO_REF_WAS_READ = "no ref was read"
NOT_IN_THIS_CHECKOUT = "is not in this checkout, and no branch this clone has holds it"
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


@dataclass(frozen=True)
class Session:
    """One handoff's session entry, as the summary names it: the date it was written (the real clock's)."""
    date: str


class World:
    """A scratch project (`work/proj`, on `main`, pushed to `work/remote.git`, `origin/HEAD` -> main) and
    its tracking root — an external store (`OneDrive - Corp/agent-tracking/proj`), or with ``in_repo`` a
    folder INSIDE the project (`work/proj/.tracking`), the control. ``steps`` are the resume.yaml's."""

    def __init__(self, tmp_path: Path, engine: Path, *, in_repo: bool, steps: tuple):
        self.base = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.in_repo = in_repo
        self.project = tmp_path / "work" / PROJECT
        self.payload = tmp_path / "payloads" / "pending.md"
        self.before = None
        self.newest_entry_second = 0
        self._new_project()
        if in_repo:
            self.store, self.git_data = self.project / ".tracking", None
            self.git("config", "--local", "sessiontracking.root", str(self.store))
            self._seed(self.project, steps, prefix=".tracking/")
        else:
            self.store = tmp_path / "OneDrive - Corp" / "agent-tracking" / PROJECT
            self.git_data = Path(self._init_store()["git_data"])
            self._seed(self.store, steps)
        self._publish()

    # -- git, and the commands --
    def run(self, *command: str, cwd: Path = None, env: dict = None) -> subprocess.CompletedProcess:
        """``command`` in ``cwd`` (the project), in the world's environment — plus ``env`` when given."""
        cwd = Path(cwd or self.project)
        assert cwd.resolve().is_relative_to(self.base.resolve()), cwd   # never a real repository
        return subprocess.run(list(command), cwd=cwd, env={**self.env, **(env or {})}, capture_output=True,
                              encoding="utf-8")

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout.strip()

    def probe(self, *args: str, cwd: Path = None) -> str:
        """git's answer whatever its exit code — for a state that may have no HEAD."""
        return self.run("git", *args, cwd=cwd).stdout.strip()

    def committed(self, *argv: str) -> dict:
        """A JSON command (`st-arc`, `st-handoff`, `st-tracking`) that must succeed; its answer."""
        done = self.run(*argv)
        try:
            result = json.loads(done.stdout)
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")
        assert done.returncode == 0, result
        return result

    def resume(self, *args: str) -> Summary:
        done = self.run("st-resume", *args)
        return Summary(done.returncode, done.stdout.splitlines(), done.stderr)

    def resume_from_a_folder_that_is_no_repository(self) -> Summary:
        """`st-resume --repo-root <a plain folder>`, the tracking root named by `SESSION_TRACKING_ROOT` — the
        world's store — and git kept from looking above the world (`GIT_CEILING_DIRECTORIES`)."""
        folder = self.base / "plain" / PROJECT
        folder.mkdir(parents=True, exist_ok=True)
        done = self.run("st-resume", "--repo-root", str(folder), cwd=folder,
                        env={"SESSION_TRACKING_ROOT": str(self.store), "GIT_CEILING_DIRECTORIES": str(self.base)})
        return Summary(done.returncode, done.stdout.splitlines(), done.stderr)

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

    def _seed(self, repo_top: Path, steps: tuple, prefix: str = "") -> None:
        """The register, the shared file and the resume.yaml holding ``steps``, committed in ``repo_top``. An
        in-repo root also ignores its `local/` (the handoff's run directories), as a store does."""
        files = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT,
                 "resume.yaml": "version: 1\nsteps:\n" + "".join(steps)}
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

    # -- what is there --
    def newest_entry(self, arc: str):
        """The arc's newest session entry, parsed — read where the handoff just wrote it."""
        folder = self.store / "arcs" / arc / "sessions"
        newest = max(folder.glob("*.md"), key=lambda path: int(path.name.split("-", 1)[0]))
        return parse_entry(newest.read_text(encoding="utf-8"), source=str(newest))

    def project_state(self) -> dict:
        """Everything a command must leave as it found it in the project — commits, every ref, worktrees,
        where HEAD is, the index and the work tree — and the clone's git FOLDER as the disk has it: the name
        of every file and folder in it and the bytes of its `config`. Under an external root the engine's own
        run directories are there (`runlog.runs_folder`, AB-D25 (2)), and no git answer above shows a new
        folder or a config key. Nothing in it is left out: across this file's commands no name in it moved
        (measured, step 3.4 C2), and what git says a read-only command may refresh is the index's CONTENT."""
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
        disk has them, and its history, refs, branch, index and work tree as git reads them — and, for an
        external store, what is BESIDE it: the names in its parent folder (in-repo that folder is the project,
        whose `status` already shows a stray file)."""
        return {"on_disk": self.store_on_disk(), "git": self.store_git_state(),
                "beside": None if self.in_repo else _listing(self.store.parent)}

    def store_on_disk(self):
        """Every file AND folder under the tracking root as the disk has them (``None`` when it is not there
        — in-repo, on a branch that does not hold it)."""
        if not self.store.is_dir():
            return None
        return sorted((p.relative_to(self.store).as_posix(), p.read_bytes() if p.is_file() else None)
                      for p in self.store.rglob("*"))

    def store_git_state(self):
        """`STORE_GIT_STATE` as git answers it in the tracking root, and the branch checked out there
        (`STORE_BRANCH`) — a stray commit, branch or staged file shows here and not on the disk. ``None``
        when git CANNOT read the folder: the disk is then all there is to compare."""
        if not self.store.is_dir():
            return None
        asked = {name: self.run("git", *args, cwd=self.store) for name, args in STORE_GIT_STATE.items()}
        if any(done.returncode != 0 for done in asked.values()):
            return None
        return {**{name: done.stdout for name, done in asked.items()}, "on": self.probe(*STORE_BRANCH, cwd=self.store)}

    def snapshot(self) -> None:
        """Both repositories as they are — THE one shape of `before`: `(project_state, store_state)`."""
        self.before = (self.project_state(), self.store_state())


# ---- given: the world before the summary is asked for -------------------------------------------------

def given_a_project(tmp_path: Path, engine: Path, *, tracking: str, summary: tuple) -> World:
    """A project tracking in ``tracking`` — `EXTERNAL` (a store outside it) or `IN_REPO` (the control) —
    whose resume.yaml holds the steps of ``summary``."""
    assert tracking in LAYOUTS, tracking
    return World(tmp_path, engine, in_repo=(tracking == IN_REPO), steps=summary)


def given_an_arc_started(world: World, name: str, key: str) -> None:
    """`st-arc start`: a new branch named as the arc, cut from `origin/main` and checked out."""
    world.committed("st-arc", "start", name, "--key", key)


def given_an_arc_adopted(world: World, name: str, key: str) -> None:
    """`st-arc adopt`: the project's current branch becomes the arc's."""
    world.committed("st-arc", "adopt", name, "--key", key)


def given_the_arc_closed(world: World, name: str) -> None:
    """`st-arc close`, on the arc's bound branch."""
    world.committed("st-arc", "close", name)


def given_the_project_on(world: World, branch: str, *, new: bool = False) -> None:
    world.git("switch", "-q", *(["-c"] if new else []), branch)


def given_project_work(world: World, *messages: str) -> None:
    """One project commit per message, in order, on the current branch."""
    for message in messages:
        _write(world.project / "work.txt", f"{message}\n")
        world.git("add", "work.txt")
        world.git("commit", "-q", "-m", message)


def given_the_branch_merged_and_published(world: World, branch: str) -> None:
    """``branch`` merged into `main` and `main` pushed — `origin/main` now holds every commit of it. The
    project is left on `main`."""
    world.git("switch", "-q", MAIN)
    world.git("merge", "-q", "--no-edit", branch)
    world.git("push", "-q", "origin", MAIN)


def given_the_branch_deleted(world: World, branch: str) -> None:
    world.git("branch", "-q", "-D", branch)


def given_a_handoff(world: World, title: str, *, arc: str) -> Session:
    """One arc handoff, staged and promoted by the real `st-handoff --arc` on the arc's branch: a session
    entry titled ``title`` whose summary is ``<title>.``, and the arc's status replaced by ``title``. Waits
    past the previous entry's second first — `recent_sessions` sorts on a timestamp cut to the second."""
    while int(time.time()) <= world.newest_entry_second:
        time.sleep(0.05)
    fetched = world.run("st-resume", "--region", "arc-status", "--arc", arc)
    assert fetched.returncode == 0, fetched.stdout + fetched.stderr
    base = fetched.stdout.splitlines()[0][len("base: "):]
    _write(world.payload, f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\n{title}.\n\n"
                          f"### what_was_done\n- worked\n\n## role: arc-status base: {base}\n{title}\n")
    staged = world.committed("st-handoff", "--payload", str(world.payload), "--arc", arc)
    assert staged["status"] == "stage_ok", staged
    assert world.committed("st-handoff", "--id", staged["handle"])["status"] == "committed"
    written = world.newest_entry(arc).written
    world.newest_entry_second = int(written.timestamp())
    return Session(written.date().isoformat())


# ---- when: the summary is asked for (both repositories are snapshot first) ------------------------------

def when_st_resume(world: World, *args: str) -> Summary:
    world.snapshot()
    return world.resume(*args)


def when_st_resume_runs_from_a_folder_that_is_no_repository(world: World) -> Summary:
    """The summary asked for a plain folder — no git repository — whose tracking root is the world's store,
    named by `SESSION_TRACKING_ROOT`."""
    world.snapshot()
    return world.resume_from_a_folder_that_is_no_repository()


# ---- then: the three kinds of assertion ------------------------------------------------------------------

def then_it_printed(summary: Summary, *lines: str) -> None:
    """Exit 0, nothing on stderr, and stdout is EXACTLY ``lines``."""
    assert (summary.rc, summary.err) == (0, ""), summary.err
    assert summary.lines == list(lines)


def then_it_refused(summary: Summary, *, saying_each: tuple) -> None:
    """Exit 2, nothing on stdout, and ONE `st-resume: …` LINE on stderr holding every one of the words — a
    refusal, never a traceback. (One line, not one sentence: the external refusal is two sentences.)"""
    assert (summary.rc, summary.lines) == (2, []), summary
    assert summary.err.startswith("st-resume: ") and "Traceback" not in summary.err, summary.err
    assert summary.err.count("\n") == 1, summary.err
    assert all(words in summary.err for words in saying_each), summary.err


def then_nothing_was_written(world: World) -> None:
    """`st-resume` reads: the project's commits, refs, index and work tree, the clone's git folder, and the
    tracking root's files, history, refs, index and work tree and what is beside it, are exactly as they were
    when it was asked."""
    assert world.project_state() == world.before[0], "the project changed"
    assert world.store_state() == world.before[1], "the tracking root changed"


# ---- the open-arc list (`kind: arcs`, 5.2): the arcs from the folder, their state from the project's refs ----

@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_open_arc_on_the_checked_out_branch_is_listed_with_how_far_that_branch_is_ahead(tmp_path, engine, layout):
    """In-repo the arc's scaffold commit is on its branch too: one more than the project's own work."""
    world = given_a_project(tmp_path, engine, tracking=layout, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)
    given_project_work(world, "w1", "w2")

    summary = when_st_resume(world)

    ahead = {EXTERNAL: 2, IN_REPO: 3}[layout]
    then_it_printed(summary, ARCS, f"ZA alpha — open, `alpha`, {ahead} ahead of origin/main")
    then_nothing_was_written(world)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_open_arc_bound_to_another_branch_is_listed_while_the_project_is_on_main(tmp_path, engine, layout):
    world = given_a_project(tmp_path, engine, tracking=layout, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)
    given_project_work(world, "w1")
    given_the_project_on(world, MAIN)

    summary = when_st_resume(world)

    ahead = {EXTERNAL: 1, IN_REPO: 2}[layout]
    then_it_printed(summary, ARCS, f"ZA alpha — open, `alpha`, {ahead} ahead of origin/main")
    then_nothing_was_written(world)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_open_arc_whose_branch_is_gone_is_listed_from_the_store_as_having_no_branch(tmp_path, engine, layout):
    """The store's record outlives the branch; in-repo it was committed on that branch only and went with it."""
    world = given_a_project(tmp_path, engine, tracking=layout, summary=(THE_ARC_LIST,))
    given_the_project_on(world, SHORT_LIVED, new=True)
    given_an_arc_adopted(world, BETA, KEY_B)
    given_the_project_on(world, MAIN)
    given_the_branch_deleted(world, SHORT_LIVED)

    summary = when_st_resume(world)

    listed = {EXTERNAL: "ZB beta — open, no current branch (its record names `short-lived`)", IN_REPO: NO_OPEN_ARC}[layout]
    then_it_printed(summary, ARCS, listed)
    then_nothing_was_written(world)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_closed_arc_is_not_listed(tmp_path, engine, layout):
    world = given_a_project(tmp_path, engine, tracking=layout, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)
    given_the_arc_closed(world, ALPHA)

    summary = when_st_resume(world)

    then_it_printed(summary, ARCS, NO_OPEN_ARC)
    then_nothing_was_written(world)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_two_open_arcs_are_listed_by_name_each_with_its_own_branchs_state(tmp_path, engine, layout):
    world = given_a_project(tmp_path, engine, tracking=layout, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)
    given_project_work(world, "w1")
    given_the_project_on(world, MAIN)
    given_an_arc_started(world, BETA, KEY_B)

    summary = when_st_resume(world)

    expected_lines = {
        EXTERNAL: [ARCS, "ZA alpha — open, `alpha`, 1 ahead of origin/main", "ZB beta — open, `beta`, 0 ahead of origin/main"],
        IN_REPO: [ARCS, "ZA alpha — open, `alpha`, 2 ahead of origin/main", "ZB beta — open, `beta`, 1 ahead of origin/main"],
    }
    then_it_printed(summary, *expected_lines[layout])
    then_nothing_was_written(world)


# ---- zero commits ahead (5.5): "merged" is said only where the project's refs can tell --------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_just_started_arc_is_not_said_to_be_merged(tmp_path, engine, layout):
    """In-repo the scaffold commit puts a new arc's branch one ahead; with a store that commit is the store's."""
    world = given_a_project(tmp_path, engine, tracking=layout, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)

    summary = when_st_resume(world)

    expected_line = {EXTERNAL: "ZA alpha — open, `alpha`, 0 ahead of origin/main",
                     IN_REPO: "ZA alpha — open, `alpha`, 1 ahead of origin/main"}[layout]
    then_it_printed(summary, ARCS, expected_line)
    then_nothing_was_written(world)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_arc_whose_branch_was_merged_is_said_to_be_merged_only_where_that_can_be_told(tmp_path, engine, layout):
    """With a store a merged branch and a new one both stand at zero: the count is said, "merged" is not claimed."""
    world = given_a_project(tmp_path, engine, tracking=layout, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)
    given_project_work(world, "w1")
    given_the_branch_merged_and_published(world, ALPHA)

    summary = when_st_resume(world)

    expected_line = {EXTERNAL: "ZA alpha — open, `alpha`, 0 ahead of origin/main",
                     IN_REPO: "ZA alpha — open, `alpha`, merged into origin/main"}[layout]
    then_it_printed(summary, ARCS, expected_line)
    then_nothing_was_written(world)


# ---- recent sessions (`kind: recent_sessions`, 5.3): every arc's entries from the folder ---------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_recent_sessions_lists_both_arcs_handoffs_newest_first_from_a_branch_that_is_neither_arcs(tmp_path, engine, layout):
    """Each arc is OPEN and bound to another existing branch: in-repo that branch's ref is read, a store's folder is."""
    world = given_a_project(tmp_path, engine, tracking=layout, summary=(RECENT_SESSIONS,))
    given_an_arc_started(world, ALPHA, KEY_A)
    session_alpha = given_a_handoff(world, "First", arc=ALPHA)
    given_the_project_on(world, MAIN)
    given_an_arc_started(world, BETA, KEY_B)
    session_beta = given_a_handoff(world, "Second", arc=BETA)
    given_the_project_on(world, MAIN)
    given_the_project_on(world, OTHER, new=True)

    summary = when_st_resume(world)

    then_it_printed(summary, RECENT,
                    f"- {session_beta.date} ZB#1 — Second: Second.",
                    f"- {session_alpha.date} ZA#1 — First: First.")
    then_nothing_was_written(world)


# ---- a project folder that is NO git repository (characterization, step 3.4 C2): what both views print there ----
# Pinned as the engine does it today, the previous engine (d8901d2) and this one alike — not ruled right. With no
# repository to derive a state from, the open-arc list is dropped whole; recent sessions still lists the folder.

def test_from_a_folder_that_is_no_repository_the_arc_list_prints_its_fallback_over_an_open_arc(tmp_path, engine):
    """`arcviews.open_arc_lines`' "no repository" answer: the project's refs cannot be listed, so nothing is."""
    world = given_a_project(tmp_path, engine, tracking=EXTERNAL, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)

    summary = when_st_resume_runs_from_a_folder_that_is_no_repository(world)

    then_it_printed(summary, ARCS, NO_OPEN_ARC)
    then_nothing_was_written(world)


def test_from_a_folder_that_is_no_repository_recent_sessions_still_lists_the_stores_entries(tmp_path, engine):
    """`arcviews._arcs_and_their_refs`' "no repository" answer: every arc of the folder is read from the folder."""
    world = given_a_project(tmp_path, engine, tracking=EXTERNAL, summary=(RECENT_SESSIONS,))
    given_an_arc_started(world, ALPHA, KEY_A)
    session_alpha = given_a_handoff(world, "First", arc=ALPHA)

    summary = when_st_resume_runs_from_a_folder_that_is_no_repository(world)

    then_it_printed(summary, RECENT,
                    f"- {session_alpha.date} ZA#1 — First: First.")
    then_nothing_was_written(world)


# ---- `st-resume <arc>`: the header, the arc's regions, its last session, the recent sessions -----------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_arcs_own_summary_on_its_branch_shows_its_status_its_last_session_and_the_recent_sessions(tmp_path, engine, layout):
    """On the arc's branch both layouts read the arc from the folder: the same nine lines."""
    steps = (THE_ARCS_STATUS, THE_LAST_SESSION, RECENT_SESSIONS)
    world = given_a_project(tmp_path, engine, tracking=layout, summary=steps)
    given_an_arc_started(world, ALPHA, KEY_A)
    given_project_work(world, "w1")
    session = given_a_handoff(world, "First", arc=ALPHA)

    summary = when_st_resume(world, ALPHA)

    then_it_printed(
        summary,
        ALPHA_ON_ITS_BRANCH,
        ARC_STATUS,
        "First",
        LAST_SESSION,
        f"## {session.date} - ZA#1: First",
        "### Next",
        "First",
        RECENT,
        f"- {session.date} ZA#1 — First: First.",
    )
    then_nothing_was_written(world)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_arcs_own_summary_from_another_branch_reads_the_arc_where_the_layout_keeps_it(tmp_path, engine, layout):
    """From `main` a store's arc is still in the folder; in-repo it is on its branch's ref only, and that is said."""
    steps = (THE_ARCS_STATUS, THE_LAST_SESSION, RECENT_SESSIONS)
    world = given_a_project(tmp_path, engine, tracking=layout, summary=steps)
    given_an_arc_started(world, ALPHA, KEY_A)
    given_project_work(world, "w1")
    session = given_a_handoff(world, "First", arc=ALPHA)
    given_the_project_on(world, MAIN)

    summary = when_st_resume(world, ALPHA)

    where_the_checkout_stands = {
        EXTERNAL: [ALPHA_FROM_MAIN, ALPHAS_BRANCH_HOLDS.format("1 commit")],
        IN_REPO: [ALPHA_FROM_MAIN, ALPHAS_BRANCH_HOLDS.format("3 commits"), ALPHA_READ_FROM_ITS_BRANCH],
    }
    then_it_printed(
        summary,
        *where_the_checkout_stands[layout],
        ARC_STATUS,
        "First",
        LAST_SESSION,
        f"## {session.date} - ZA#1: First",
        "### Next",
        "First",
        RECENT,
        f"- {session.date} ZA#1 — First: First.",
    )
    then_nothing_was_written(world)


# ---- `st-resume <a name no arc has>` (5.4): a state -> one verdict -------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_summary_for_an_arc_the_folder_does_not_hold_is_refused_in_the_words_true_for_the_layout(tmp_path, engine, layout):
    """A store's folder is the only place an arc lives — no ref is read; in-repo the refs were read, and held none."""
    world = given_a_project(tmp_path, engine, tracking=layout, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)

    summary = when_st_resume(world, NO_SUCH_ARC)

    refusal_words_by_layout = {
        EXTERNAL: (f"arc '{NO_SUCH_ARC}' {NOT_IN_THE_STORE}", f"the store's folder {world.store / 'arcs'} {THE_STORE_IS_THE_ONLY_PLACE}",
                   LIST_SHOWS_THE_ARCS, NO_REF_WAS_READ),
        IN_REPO: (NOT_IN_THIS_CHECKOUT, str(world.store / "arcs" / NO_SUCH_ARC / "arc.yaml")),
    }
    then_it_refused(summary, saying_each=refusal_words_by_layout[layout])
    then_nothing_was_written(world)


# ---- the one answer (5.1) — in-process -------------------------------------------------------------------------
# The boundary of the DSL (rule 3): structural pins of WHICH function decides and what is asked — imperative on
# purpose. Each runs `cli.main` in this process, in the world's environment, so one name can be replaced.

def _as_the_world(monkeypatch, world: World) -> None:
    """The world's environment for an IN-PROCESS command: its git identity and config, its home, its cwd."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    for name, value in world.env.items():
        if name.startswith("GIT_") or name in ("HOME", "LOCALAPPDATA"):
            monkeypatch.setenv(name, value)
    monkeypatch.chdir(world.project)


def _refs_hold_arcs_whatever_the_roots(roots) -> bool:
    """The answer `arcs.keys.refs_hold_arcs` gives in-repo, forced."""
    return True


def _refs_hold_no_arc_whatever_the_roots(roots) -> bool:
    """The answer `arcs.keys.refs_hold_arcs` gives under an external root, forced."""
    return False


def _a_ref_must_not_be_read(*args, **kwargs):
    raise AssertionError("a ref was read")


#: What each reader of arcs is asked through: the steps of the resume.yaml, and the arc `st-resume` is given.
READERS = {"the-arc-list": ((THE_ARC_LIST,), ()), "recent-sessions": ((RECENT_SESSIONS,), ()),
           "an-arc-not-in-the-folder": ((THE_ARC_LIST,), (NO_SUCH_ARC,))}


@pytest.mark.parametrize("reader", list(READERS))
def test_told_that_refs_hold_arcs_under_an_external_root_each_reader_hands_a_store_path_to_the_projects_adapter(
        tmp_path, engine, monkeypatch, reader):
    """The decision's negative control: the forced answer sends a store path to the project's adapter, uncaught."""
    steps, extra_args = READERS[reader]
    world = given_a_project(tmp_path, engine, tracking=EXTERNAL, summary=steps)
    given_an_arc_started(world, ALPHA, KEY_A)
    _as_the_world(monkeypatch, world)
    monkeypatch.setattr(cli, "refs_hold_arcs", _refs_hold_arcs_whatever_the_roots, raising=False)

    with pytest.raises(StoreError):
        cli.main(["--repo-root", str(world.project)] + list(extra_args))


def test_under_an_external_root_no_ref_is_read_for_an_arc_the_store_does_not_hold(tmp_path, engine, monkeypatch, capsys):
    """The refusal is decided before the reader of refs is reached — never left to pass on an empty answer.
    Neither the reader of an arc's records on refs nor `arcref`'s git adapter may be reached: listing the
    refs another way before the refusal would make its "no ref was read" false."""
    world = given_a_project(tmp_path, engine, tracking=EXTERNAL, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)
    _as_the_world(monkeypatch, world)
    monkeypatch.setattr(arcref, "records_on_refs", _a_ref_must_not_be_read)
    monkeypatch.setattr(arcref, "SubprocessGit", _a_ref_must_not_be_read)

    rc = cli.main(["--repo-root", str(world.project), NO_SUCH_ARC])

    said = capsys.readouterr()
    assert (rc, said.out) == (2, "") and NOT_IN_THE_STORE in said.err, said.err


def test_in_repo_the_refs_are_still_read_for_an_arc_the_working_tree_does_not_hold(tmp_path, engine, monkeypatch):
    """The control of the test above: in-repo an arc may be on another branch, so the same reader IS reached."""
    world = given_a_project(tmp_path, engine, tracking=IN_REPO, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)
    _as_the_world(monkeypatch, world)
    monkeypatch.setattr(arcref, "records_on_refs", _a_ref_must_not_be_read)

    with pytest.raises(AssertionError, match="a ref was read"):
        cli.main(["--repo-root", str(world.project), NO_SUCH_ARC])


@pytest.mark.parametrize("arc_named", [(), (ALPHA,)], ids=["no-arc", "an-arc"])
def test_one_summary_asks_whether_refs_hold_arcs_once_and_of_the_real_roots(tmp_path, engine, monkeypatch, arc_named):
    """A summary asks `refs_hold_arcs` exactly once of the real roots — counted where `cli` asks it
    (`cli.refs_hold_arcs`): a second ask from elsewhere is not counted here. That the later readers follow the
    answer `cli` carried, not one of their own, is the mirror controls' claim (forced to "no ref holds an arc"
    in-repo, below)."""
    world = given_a_project(tmp_path, engine, tracking=EXTERNAL,
                            summary=(THE_ARC_LIST, THE_ARCS_STATUS, THE_LAST_SESSION, RECENT_SESSIONS))
    given_an_arc_started(world, ALPHA, KEY_A)
    _as_the_world(monkeypatch, world)

    asked_roots = []

    def refs_hold_arcs(roots):
        asked_roots.append(roots)
        return keys.refs_hold_arcs(roots)

    monkeypatch.setattr(cli, "refs_hold_arcs", refs_hold_arcs, raising=False)

    rc = cli.main(["--repo-root", str(world.project), *arc_named])

    assert rc == 0
    assert len(asked_roots) == 1
    assert asked_roots[0].project == world.project and asked_roots[0].tracking == world.store


# The MIRROR of the forced-answer control (step 3.4 C2): the answer forced to "no ref holds an arc" in an IN-REPO
# world. Forced the other way under an external root, the scan raises before `_state` (5.5) and
# `_ref_holding_its_entries` (5.3) are reached; here nothing crashes, so each shows it follows the answer `cli`
# carried — never one derived from where the tracking folder lies.

def test_told_that_no_ref_holds_an_arc_in_repo_a_merged_branch_is_said_as_counted(tmp_path, engine, monkeypatch, capsys):
    """`_state` follows the carried answer: zero ahead is said as counted, not as "merged"."""
    world = given_a_project(tmp_path, engine, tracking=IN_REPO, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)
    given_project_work(world, "w1")
    given_the_branch_merged_and_published(world, ALPHA)
    _as_the_world(monkeypatch, world)
    monkeypatch.setattr(cli, "refs_hold_arcs", _refs_hold_no_arc_whatever_the_roots, raising=False)

    rc = cli.main(["--repo-root", str(world.project)])

    said = capsys.readouterr()
    assert rc == 0
    assert said.out.splitlines() == [ARCS, "ZA alpha — open, `alpha`, 0 ahead of origin/main"]


def test_told_that_no_ref_holds_an_arc_in_repo_an_open_arcs_entries_are_read_from_the_folder_not_its_branch(
        tmp_path, engine, monkeypatch, capsys):
    """`_ref_holding_its_entries` follows the carried answer: the arc's branch holds a newer entry, unread."""
    world = given_a_project(tmp_path, engine, tracking=IN_REPO, summary=(RECENT_SESSIONS,))
    given_an_arc_started(world, ALPHA, KEY_A)
    session_alpha = given_a_handoff(world, "First", arc=ALPHA)
    given_the_branch_merged_and_published(world, ALPHA)
    given_the_project_on(world, ALPHA)
    given_a_handoff(world, "Second", arc=ALPHA)
    given_the_project_on(world, MAIN)
    _as_the_world(monkeypatch, world)
    monkeypatch.setattr(cli, "refs_hold_arcs", _refs_hold_no_arc_whatever_the_roots, raising=False)

    rc = cli.main(["--repo-root", str(world.project)])

    said = capsys.readouterr()
    assert rc == 0
    assert said.out.splitlines() == [RECENT,
                                    f"- {session_alpha.date} ZA#1 — First: First."]


# The default of `steps.Context(refs_hold_arcs=…)` (step 3.4 C2): the in-repo answer, so a context built without
# the keyword — as three older test helpers build one — reads an arc that is on a ref only. A structural one-off.

def test_a_context_built_without_the_answer_lists_an_arc_that_is_on_a_ref_only(tmp_path, engine, monkeypatch):
    """In-repo, the arc's folder on its branch only, the project on `main`: the open-arc list still has it."""
    world = given_a_project(tmp_path, engine, tracking=IN_REPO, summary=(THE_ARC_LIST,))
    given_an_arc_started(world, ALPHA, KEY_A)
    given_the_project_on(world, MAIN)
    _as_the_world(monkeypatch, world)

    register = load_register(world.store / "handoff" / "registry.yaml", schemas=cli.SUMMARY_SCHEMAS)
    (the_arc_list,) = load_resume_config(world.store / "resume.yaml").steps
    context = Context(repo_root=world.project, register=register, date="2026-12-10", files_root=world.store)

    lines = render(the_arc_list, context)
    assert lines == [ARCS, "ZA alpha — open, `alpha`, 1 ahead of origin/main"]
