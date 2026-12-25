"""The Phase 3 Exit's own test (session-arcs build plan, the "Exit:" paragraph under the Phase 3 table; AB-D25,
AB-D27, AB-D28, AB-D32), built from its measurement (the one AB-D32 names).

"A full handoff + resume cycle against a simulated synced folder (a path with spaces); the folder moved -> still
works; the git data deleted -> the clear refusal; a planted conflict copy -> handoff refused." As ruled (AB-D32 (1)):
after the folder moved every command refuses, naming the pointer and the command that mends it, `st-tracking init
--external <new path>` adopts the folder, and the cycle carries on. "Moved" and "deleted" are RENAMES inside the
test's own world: the store renamed to its new place, the git data renamed aside (and back), a planted copy renamed
out of the store. Nothing is deleted.

**The world, every clause:** a project (`work/proj`, on `main`, a bare remote, `origin/HEAD` set); HOME and
LOCALAPPDATA redirected into the world; the store made by the REAL `st-tracking init --external` through its launcher
(`conftest.st_engine`) at `OneDrive - Corp/agent tracking/proj` — spaces in two of its folders; the register, the
shared files and a `resume.yaml` written by the test and committed IN THE STORE (`init` seeds none). The real
`~/.local/share/session-tracking` is WATCHED, never cleaned.

**One world per clause, built ONCE per module run and read by many tests** (as `test_arc_exit.py` reads its merged
repository), but never through a fixture: each test's BODY calls the clause's memo (`built_once`), which drives the
clause's steps and returns a frozen RECORD — every answer a claim reads (exit code, both streams), the state of both
repositories around the steps that must change nothing, and every text a claim reads. Tests read the record ONLY,
never the disk, and none writes. The driver RECORDS and goes on: it never asserts on an answer of the engine, and a
step whose prerequisite is missing (a stage that staged nothing or named no handle, so there is nothing to promote)
is recorded as `NOT_REACHED`; what an engine step left is recorded as it is, or as not there. Only a WIRING
failure — git itself failing, a file the test wrote not being there — stops a build, and then every test that reads
that world FAILS in the same words (a helper FAILS, it never ERRORS: the mutation tool reads FAILED lines only).

| clause | world | the claims |
|---|---|---|
| 1, the cycle | twice: the store on a disk that tells letter case apart (pytest's folder; skipped where that folder ignores it), and on one that ignores it, the kind a synced folder is (the project still in pytest's folder; skipped where no such disk is found; that one folder REMOVED by the build when it ends, passed or failed — T-193's pattern, the user's one exception to "delete nothing") | the store's history and the project's; the checkoff in the store; `last_handoff_head`; harvest; the summary; a stale payload sent again; where the runs live; close |
| 2, the folder moved | pytest's folder | eight commands refuse naming the pointer and the mend; nothing appears at the old path (the rest of "nothing changes" is recorded, not asserted: see the comment after the old-path test); `init` adopts; the summary as before; the run staged before the move promoted; a new handoff and harvest |
| 3, the git data deleted | pytest's folder, two worlds | the writers' sentence; the readers' `!` line; `--region`; harvest's `!` line; nothing changes; `init` without and with `--fresh-history`; the data put back |
| 4, a planted copy | pytest's folder | refused at stage and at promote; the summary's `!` line; the same run after the copy moved; the control, an unrelated `notes.md` |

**Executable-spec style, triaged per test** (`docs/patterns/test-authoring-executable-spec.md`): the clauses vary a
SEQUENCE, so the builders read `given_… / when_…` and each test is one claim of the contract, read by one `then_`
over the record (claim 4.3 by two: the promote refused, and the run waiting); the two refusal families (the eight
commands after the move, the four writers after the data is gone) are parametrized over a command name with ONE
verdict each. What is NOT asserted here, on purpose: the two findings AB-D32 (3) files as tasks (the `next` sentence
`init` prints after `adopted` and `fresh_history`; a payload path that is gone), and the arcs view's zero-ahead
wording, pinned as it is in `test_resume_external.py`. Self-contained — the mutation tool copies one test file plus conftest.py.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, replace
from itertools import takewhile
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Dict, Iterator, Mapping, Optional, Tuple

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the words of the world ---------------------------------------------------------------------------------------

PROJECT, MAIN = "proj", "main"
ALPHA, ALPHA_KEY = "alpha", "ZA"
#: The arc the eight commands try to start while the store cannot be used (refused: its key never matters).
GAMMA, GAMMA_KEY = "gamma", "ZZ"
#: Where the store is made, below its side of the world — a space in two of its folders — and where it is moved to.
STORE_BELOW = Path("OneDrive - Corp") / "agent tracking" / PROJECT
MOVED_BELOW = Path("Dropbox (Personal)") / "tracking moved" / PROJECT
#: What the store's git data is renamed to while it is "deleted"; and the folder a planted copy is renamed into.
DATA_ASIDE = "proj moved-aside.git"
ASIDE = "aside"
#: Where a clone keeps the run directories of an external root, below its git common dir (AB-D25 (2)).
RUNS_BELOW_THE_GIT_FOLDER = Path("session-tracking") / "handoff-runs"
#: The `--date` every summary is asked with: its first line names it.
A_DATE = "2026-12-14"
#: The base a payload carries when its region could not be fetched: no region has it, so the stage refuses it.
NO_BASE = "0" * 16
BASE_LINE = "base: "
#: How long the driver waits before each stage: an entry's `written` is cut to the second, and the recent-sessions
#: view sorts on it.
PAST_THE_SECOND = 1.1
#: The two kinds of disk the cycle runs on.
TELLS_CASE_APART, IGNORES_CASE = "case-sensitive", "case-insensitive"
DISKS = [TELLS_CASE_APART, IGNORES_CASE]
#: The folders tried for a disk that ignores letter case (as `test_paths_git_is_handed.py`), and the prefix of the one
#: folder a build makes there — it holds letters, so it HAS another letter case.
CANDIDATES_VAR = "ST_TEST_CASE_INSENSITIVE_DIRS"
DRVFS_SCRATCH = Path("/mnt/i/workspaces/tmp")
CASE_PREFIX = "st-exit-case."

# The tracking files the test writes and commits in the store.
REGISTRY = """\
version: 2
roles:
  current-status: {scope: shared, file: context.md, locator: {type: ref_block, key: current-status}, write_mode: replace}
  backlog: {scope: shared, file: tasks.md, locator: {type: ref_block, key: backlog}, write_mode: append}
  done: {scope: shared, file: tasks.md, locator: {type: checklist, scope: file}, write_mode: checkoff}
  arc-status: {scope: arc, file: 'arcs/{arc}/context.md', locator: {type: ref_block, key: status}, write_mode: replace}
  arc-next: {scope: arc, file: 'arcs/{arc}/context.md', locator: {type: ref_block, key: next}, write_mode: replace}
  arc-backlog: {scope: arc, file: 'arcs/{arc}/tasks.md', locator: {type: ref_block, key: backlog}, write_mode: append}
  arc-done: {scope: arc, file: 'arcs/{arc}/tasks.md', locator: {type: checklist, scope: file}, write_mode: checkoff}
"""
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"
TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 Foo\n<!-- /ref:backlog -->\n"
#: The summary: the shared status, the arc's status, the arc's Next under its newest entry, the open arcs, the
#: recent sessions.
RESUME_YAML = """\
version: 1
steps:
  - {kind: text, lines: ["== RESUME {date} =="]}
  - {kind: region, role: current-status, title: "-- status --", fallback: "(no status)"}
  - {kind: region, role: arc-status, title: "-- arc status --", fallback: "(no arc status)"}
  - {kind: log_next, role: arc-next, title: "-- last session --", fallback: "(no next)"}
  - {kind: arcs, title: "-- arcs --", fallback: "(no open arc)"}
  - {kind: recent_sessions, count: 5, title: "-- recent --", fallback: "(no session)"}
"""
TRACKING_FILES = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT, "tasks.md": TASKS,
                  "resume.yaml": RESUME_YAML}
ARC_STATUS, ARC_NEXT, ARC_BACKLOG, BACKLOG = "arc-status", "arc-next", "arc-backlog", "backlog"
SHARED_TASKS, ARC_TASKS, ARC_RECORD = "tasks.md", f"arcs/{ALPHA}/tasks.md", f"arcs/{ALPHA}/arc.yaml"

# The test's own commits, and the titles of its handoffs.
TRACKING_FILES_COMMIT = "tracking files"
INIT_COMMIT, WORK_ONE, WORK_TWO, WORK_THREE = "init", "alpha work one", "alpha work two", "alpha work three"
WORK_AFTER_THE_FIRST, WORK_AFTER_THE_REMEDY = "alpha work after the first handoff", "alpha work after the remedy"
FIRST_TITLE, SECOND_TITLE, STAGED_TITLE, LATER_TITLE = "Alpha one", "Alpha two", "Alpha staged", "Alpha later"
NEW_TITLE, PLANTED_TITLE, CONTROL_TITLE = "Alpha after the remedy", "Alpha beside a copy", "Alpha beside notes"
#: The tasks: one to the arc's own file, one to the shared file (handoff 1), one by the amend.
ARC_TASK, SHARED_TASK, AMEND_TASK = ("ZA-1 the arc's first task", "ZA-2 a shared task filed by alpha",
                                     "ZA-3 a task the amend files")
OPEN, DONE = "- [ ] ", "- [x] "

# The subjects the engine owns.
NEW_STORE = "chore(session-tracking): a new tracking store"
SESSION = "chore(session-handoff): session "
ARC_COMMAND = "chore(session-arc): "
AMEND_TITLE = "amend"
FIRST_ENTRY, SECOND_ENTRY, THIRD_ENTRY = "ZA#1", "ZA#2", "ZA#3"

# The statuses, and the exit codes each comes with.
STAGE_OK, COMMITTED, ERROR = "stage_ok", "committed", "error"
PAYLOAD_ERROR, TRACKING_ERROR = "payload_error", "tracking_error"
ADOPTED, FRESH_HISTORY, HISTORY_MISSING_STATUS = "adopted", "fresh_history", "history_missing"
EXIT_OF = {STAGE_OK: 0, COMMITTED: 0, ADOPTED: 0, FRESH_HISTORY: 0, ERROR: 2, PAYLOAD_ERROR: 1, TRACKING_ERROR: 1,
           HISTORY_MISSING_STATUS: 1}

# The answers' own words.
LEAD_IN = "! a handoff would be refused here — "
REGION_LEAD_IN = "the region is not printed: a handoff would be refused here — "
STALE_BASE = "changed since this block was written against it"
NOTHING_WRITTEN = "Nothing was written."
#: The stale-pointer sentence (a folder that is gone), in three parts: the old folder, the setting, the mend.
GONE_FOLDER = "the tracking root {old} does not exist"
STALE_POINTER = "git config sessiontracking.root names it, so the pointer is stale"
THE_MEND = "If the folder moved, `st-tracking init --external <new path>` adopts it at its new place"
REPOINTED = "this clone's pointer named a folder that no longer exists ({old}); it now names {new}"
HISTORY_MISSING = "tracking history missing at"
GITS_OWN_WORDS = "not a git repository"
TRACEBACK = "Traceback"
FRESH_HISTORY_COMMAND = '`st-tracking init --external "{store}" --fresh-history`'
SHARED_COPY, SHARED_FILE = "context-LAPTOP.md", "context.md"
UNRELATED = "notes.md"
UNRELATED_TEXT = "my own notes, not a tracking file\n"
LAPTOP_EDIT = "an edit made on the laptop\n"
A_COPY = "1 conflicted copy of the tracking files it uses: {copy} is a copy of {original}."
UNTRACKED = "?? "
#: The summary's first line on the arc's branch, and the titles of its sections.
ALPHAS_HEADER = f"arc '{ALPHA}' (ZA): open, bound to branch '{ALPHA}' — this checkout is on it."
ARC_STATUS_TITLE, LAST_SESSION_TITLE, RECENT_TITLE = "-- arc status --", "-- last session --", "-- recent --"
NEXT_HEADING = "### Next"

# The eight commands asked while the store cannot be used (clauses 2 and 3), by name.
SUMMARY, ARC_SUMMARY, REGION, STAGE, PROMOTE, LIST, START, HARVEST = (
    "summary", "arc-summary", "region", "stage", "promote", "list", "start", "harvest")
EIGHT = [SUMMARY, ARC_SUMMARY, REGION, STAGE, PROMOTE, LIST, START, HARVEST]
WRITERS = [STAGE, PROMOTE, LIST, START]
#: Which of the eight answer in JSON (the rest print, and refuse on stderr).
SPEAKS_JSON = {STAGE, PROMOTE, LIST, START}
#: The two readers that print a summary.
READERS = [SUMMARY, ARC_SUMMARY]

# What the cycle leaves: the store's subjects, newest first — every commit a step made — and the project's own.
THE_CYCLES_STORE_COMMITS = (
    f"{ARC_COMMAND}close {ALPHA} ({ALPHA_KEY})", f"{SESSION}{SECOND_ENTRY} — {AMEND_TITLE}",
    f"{SESSION}{SECOND_ENTRY} — {SECOND_TITLE}", f"{SESSION}{FIRST_ENTRY} — {FIRST_TITLE}",
    f"{ARC_COMMAND}start {ALPHA} ({ALPHA_KEY})", TRACKING_FILES_COMMIT, NEW_STORE)
THE_CYCLES_PROJECT_COMMITS = (WORK_THREE, WORK_TWO, WORK_ONE, INIT_COMMIT)

# The three remedies after which the cycle carries on (clauses 2 and 3), by name — not the statuses `init` answers.
AFTER_ADOPTING, AFTER_PUTTING_BACK, AFTER_A_FRESH_HISTORY = "adopted", "put-back", "fresh-history"
EVERY_REMEDY = [AFTER_ADOPTING, AFTER_PUTTING_BACK, AFTER_A_FRESH_HISTORY]
#: The two after which the contract compares the summary with the one from before.
REMEDIES_WITH_A_SUMMARY = [AFTER_ADOPTING, AFTER_A_FRESH_HISTORY]

# ---- the real home is watched, never cleaned (as tests/test_tracking_init.py) -------------------------------------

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


# ---- what the record holds ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Answer:
    """What one command answered — or, ``reached`` False, that it was never run: its prerequisite was missing."""
    rc: Optional[int]
    out: str
    err: str
    reached: bool = True

    @property
    def result(self) -> dict:
        """The JSON object it printed, or ``{}``."""
        try:
            parsed = json.loads(self.out)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}


NOT_REACHED = Answer(None, "", "", reached=False)


@dataclass(frozen=True)
class Snapshot:
    """Both repositories at one moment: every entry below the store (path, sha256 or None for a folder), what git
    says of the store and of the project (``("absent",)`` for a folder that is not there; each answer with its exit
    code), and the names in the clone's runs folder."""
    store_files: tuple
    store_git: tuple
    project_git: tuple
    runs: tuple


@dataclass(frozen=True)
class Handoff:
    """One handoff: the payload's text, what its stage answered, what its promote answered."""
    payload: str
    stage: Answer
    promote: Answer


@dataclass(frozen=True)
class Second:
    """Handoff 2; the project's HEAD, read just BEFORE it; the arc's task file and the summary, read right after it."""
    handoff: Handoff
    project_head: str
    arc_tasks: Optional[str]
    summary: Answer


@dataclass(frozen=True)
class Amended:
    """The amend, made on top of one more project commit; the arc's record and both HEADs after it (the store's as
    git answers it: ``(exit code, stdout)``)."""
    project_head: str
    handoff: Handoff
    recorded_head: Optional[str]
    store_head: tuple


@dataclass(frozen=True)
class Resent:
    """Handoff 1's payload sent again as a new file, and the world on each side of it."""
    answer: Answer
    before: Snapshot
    after: Snapshot


@dataclass(frozen=True)
class Closed:
    """`close`, the cycle's last step: its answer, both task files, and what git says of the store after it
    (``(exit code, stdout)`` of `status --porcelain --untracked-files=all`) — no later step trips over what it left."""
    answer: Answer
    shared_tasks: Optional[str]
    arc_tasks: Optional[str]
    store_status: tuple


@dataclass(frozen=True)
class Histories:
    """At the end of the cycle: both histories, the project's status, where the clone's runs folder is and the
    names in it, and whether the store holds a `local/`."""
    store_subjects: tuple
    project_subjects: tuple
    project_status: str
    clone_runs: str
    runs: tuple
    store_has_local: bool


@dataclass(frozen=True)
class Cycle:
    """Clause 1: handoff 1, a harvest, handoff 2, an amend, a stale payload sent again, close, and the histories."""
    first: Handoff
    harvested: Answer
    second: Second
    amended: Amended
    resent: Resent
    closed: Closed
    end: Histories


@dataclass(frozen=True)
class Given:
    """Clauses 2 and 3, after the arc, one promoted handoff and a project commit: ONE run staged and not promoted,
    and a payload written while the store was whole (for the stage tried while it is not)."""
    staged: Answer
    later_payload: str


@dataclass(frozen=True)
class Before:
    """What the readers said, and the world, before the store was broken."""
    summary: Answer
    arc_summary: Answer
    harvested: Answer
    snapshot: Snapshot
    store_history: tuple


@dataclass(frozen=True)
class WhileBroken:
    """The eight commands asked while the store could not be used (read-only mappings, by name), and the world
    around them."""
    answers: Mapping[str, Answer]
    old_path_there_after: Mapping[str, bool]
    at_break: Snapshot
    after: Snapshot
    project_branches: tuple


@dataclass(frozen=True)
class CarriedOn:
    """The cycle after the remedy: the summary, the run staged before the break promoted, a new handoff, and the
    store's newest subject after it (as git answers it: ``(exit code, stdout)``)."""
    summary: Answer
    promoted: Answer
    new: Handoff
    store_subject: tuple


@dataclass(frozen=True)
class Moved:
    """Clause 2: the store's two places, and what was said around the move."""
    old_store: str
    new_store: str
    before: Before
    broken: WhileBroken
    adopted: Answer
    pointer_after: str
    store_history_after: tuple
    carried: CarriedOn
    harvested: Answer


@dataclass(frozen=True)
class DataGone:
    """Clause 3, world A: the git data renamed aside, the eight, `init` with no flag, the data renamed BACK (``put_back``
    False when the rename back could not be made)."""
    store: str
    git_data: str
    before: Before
    broken: WhileBroken
    refused_init: Answer
    put_back: bool
    store_history_restored: tuple
    carried: CarriedOn


@dataclass(frozen=True)
class FreshHistory:
    """Clause 3, world B: the git data renamed aside, then `init --fresh-history`; the store's commit count and the
    files its HEAD commit holds (``(exit code, stdout)`` of `ls-tree -r -z --name-only HEAD`), beside the files on
    disk."""
    before: Before
    fresh: Answer
    commits: tuple
    in_the_commit: tuple
    files: tuple
    carried: CarriedOn


@dataclass(frozen=True)
class MetAtStage:
    copy: str
    original: str
    refused: Answer
    before: Snapshot
    after: Snapshot
    summary: Answer


@dataclass(frozen=True)
class MetAtPromote:
    staged: Answer
    refused: Answer
    runs_after: tuple
    promoted: Answer


@dataclass(frozen=True)
class Control:
    """An unrelated, untracked `notes.md` in the store, and one more handoff: what git says of the file on each side
    of it (``(exit code, stdout)``), and its sha256 (None when it is no longer there)."""
    status_before: tuple
    sha_before: str
    handoff: Handoff
    sha_after: Optional[str]
    status_after: tuple


@dataclass(frozen=True)
class Planted:
    """Clause 4, after the arc and one handoff."""
    at_stage: MetAtStage
    at_promote: MetAtPromote
    control: Control


# ---- the world: wiring every verb below hides -----------------------------------------------------------------------

@dataclass(frozen=True)
class World:
    """The project's side (``near``: the project, HOME, the payloads) and the store's (``far``; the same folder unless
    the store is on another disk), the environment the commands run in, and where the store is NOW."""
    near: Path
    far: Path
    env: dict
    project: Path
    store: Path


def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", PYTHONDONTWRITEBYTECODE="1",
               HOME=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"))
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _read(path: Path) -> Optional[str]:
    return path.read_bytes().decode("utf-8") if path.is_file() else None


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha_if_there(path: Path) -> Optional[str]:
    """The sha256 of a file an engine step may have taken away — None when it is no longer there."""
    return _sha(path) if path.is_file() else None


def _inside_the_world(world: World, cwd: Path) -> bool:
    resolved = Path(cwd).resolve()
    return any(resolved.is_relative_to(side.resolve()) for side in (world.near, world.far))


def _run(world: World, argv: tuple, cwd: Optional[Path]) -> subprocess.CompletedProcess:
    cwd = Path(cwd or world.project)
    assert _inside_the_world(world, cwd), cwd   # never a real repository
    return subprocess.run(list(argv), cwd=cwd, env=world.env, capture_output=True, encoding="utf-8")


def st(world: World, *argv: str, cwd: Optional[Path] = None) -> Answer:
    """An engine command through its launcher: what it answered, never judged here."""
    done = _run(world, argv, cwd)
    return Answer(done.returncode, done.stdout, done.stderr)


def git(world: World, *args: str, cwd: Optional[Path] = None) -> str:
    """git's answer; git failing is a WIRING failure, and stops the build."""
    done = _run(world, ("git", *args), cwd)
    assert done.returncode == 0, f"git {' '.join(args)} in {cwd or world.project} failed: {done.stderr}"
    return done.stdout.strip()


def asked(world: World, folder: Path, *args: str) -> tuple:
    """``(exit code, stdout)`` of git in ``folder`` — never judged — or ``("absent",)`` when it is not there."""
    if not folder.is_dir():
        return ("absent",)
    done = _run(world, ("git", *args), folder)
    return (done.returncode, done.stdout)


def a_new_world(near: Path, far: Path, engine: Path) -> World:
    home = near / "home"
    home.mkdir(parents=True)
    return World(near, far, _env(engine, home), near / "work" / PROJECT, far / STORE_BELOW)


def a_project(world: World) -> None:
    """`work/proj` on `main` with one commit, a bare remote beside it, `main` pushed, `origin/HEAD` -> main."""
    world.project.mkdir(parents=True)
    remote = world.project.parent / "remote.git"
    git(world, "init", "-q", "--bare", str(remote), cwd=world.project.parent)
    git(world, "init", "-q", "-b", MAIN)
    _write(world.project / "code.txt", "0\n")
    git(world, "add", "code.txt")
    git(world, "commit", "-q", "-m", INIT_COMMIT)
    git(world, "remote", "add", "origin", str(remote))
    git(world, "push", "-q", "origin", MAIN)
    git(world, "remote", "set-head", "origin", MAIN)


def the_tracking_files_committed(world: World) -> None:
    for rel, text in TRACKING_FILES.items():
        _write(world.store / rel, text)
    git(world, "add", *TRACKING_FILES, cwd=world.store)
    git(world, "commit", "-q", "-m", TRACKING_FILES_COMMIT, cwd=world.store)


def given_a_project_and_its_store(near: Path, far: Path, engine: Path) -> World:
    """The world, its store made by the REAL `st-tracking init --external` (a store it did not make fails the build
    where the tracking files are committed)."""
    world = a_new_world(near, far, engine)
    a_project(world)
    st(world, "st-tracking", "init", "--external", str(world.store))
    the_tracking_files_committed(world)
    return world


def a_project_commit(world: World, message: str) -> str:
    """One project commit; its HEAD."""
    _write(world.project / "work.txt", f"{message}\n")
    git(world, "add", "work.txt")
    git(world, "commit", "-q", "-m", message)
    return git(world, "rev-parse", "HEAD")


# ---- the handoff's inputs, and the handoff -----------------------------------------------------------------------------

def task_block(role: str, tasks: tuple) -> str:
    return f"\n## role: {role}\n" + "".join(f"{OPEN}{task}\n" for task in tasks) if tasks else ""


def arc_payload(title: str, bases: dict, *, arc_tasks: tuple = (), shared_tasks: tuple = (),
                checkoffs: tuple = ()) -> str:
    """A schema-2 arc handoff: an entry, the arc's status and Next with their bases, tasks, checkoffs."""
    front = f"session_title: {title}\n" + (f"checkoffs: [{', '.join(checkoffs)}]\n" if checkoffs else "")
    regions = (f"## role: {ARC_STATUS} base: {bases[ARC_STATUS]}\n{ALPHA}: {title}\n\n"
               f"## role: {ARC_NEXT} base: {bases[ARC_NEXT]}\n- {ALPHA}'s next step after {title}\n")
    return (f"---\n{front}---\n## role: log-entry\n\n### summary\n{title}.\n\n### what_was_done\n- worked on {ALPHA}\n\n"
            f"{regions}{task_block(ARC_BACKLOG, arc_tasks)}{task_block(BACKLOG, shared_tasks)}")


def amend_payload(tasks: tuple) -> str:
    return "---\n---\n" + task_block(ARC_BACKLOG, tasks).lstrip("\n")


def base_of(world: World, role: str) -> str:
    """The base `st-resume --region <role> --arc alpha` hands out — or ``NO_BASE`` when it hands out none."""
    fetched = st(world, "st-resume", "--region", role, "--arc", ALPHA)
    first = fetched.out.splitlines()[:1]
    fetched_one = fetched.rc == 0 and first and first[0].startswith(BASE_LINE)
    return first[0][len(BASE_LINE):] if fetched_one else NO_BASE


def bases_of(world: World) -> dict:
    return {role: base_of(world, role) for role in (ARC_STATUS, ARC_NEXT)}


def a_payload_file(world: World, text: str) -> Path:
    """A NEW file outside both repositories (a stage that succeeds consumes its payload)."""
    path = world.near / "payloads" / f"{time.time_ns()}.md"
    _write(path, text)
    return path


def a_stage(world: World, text: str, *flags: str) -> Answer:
    time.sleep(PAST_THE_SECOND)
    return st(world, "st-handoff", "--payload", str(a_payload_file(world, text)), "--arc", ALPHA, *flags)


def a_promote(world: World, stage: Answer) -> Answer:
    """The promote of a run ``stage`` staged — ``NOT_REACHED`` when it staged none or named no handle."""
    handle = stage.result.get("handle")
    if stage.result.get("status") != STAGE_OK or not (isinstance(handle, str) and handle):
        return NOT_REACHED
    return st(world, "st-handoff", "--id", handle)


def staged_and_promoted(world: World, text: str, *flags: str) -> Handoff:
    stage = a_stage(world, text, *flags)
    return Handoff(text, stage, a_promote(world, stage))


def hand_off(world: World, title: str, **tasks) -> Handoff:
    """One arc handoff of alpha replacing its status and its Next, the bases fetched now."""
    return staged_and_promoted(world, arc_payload(title, bases_of(world), **tasks))


def an_arc_summary(world: World) -> Answer:
    return st(world, "st-resume", ALPHA, "--date", A_DATE)


def a_summary(world: World) -> Answer:
    return st(world, "st-resume", "--date", A_DATE)


def a_harvest(world: World) -> Answer:
    return st(world, "st-harvest", "--arc", ALPHA)


# ---- what is there ----------------------------------------------------------------------------------------------------

def listing(folder: Path) -> tuple:
    """Every entry below ``folder`` as ``(path, sha256 or None for a folder)``, sorted; ``()`` when it is absent."""
    if not folder.is_dir():
        return ()
    return tuple(sorted((path.relative_to(folder).as_posix(), None if path.is_dir() else _sha(path))
                        for path in folder.rglob("*")))


def names_in(folder: Path) -> tuple:
    return tuple(sorted(path.name for path in folder.iterdir())) if folder.is_dir() else ()


def clone_runs(world: World) -> Path:
    return world.project / ".git" / RUNS_BELOW_THE_GIT_FOLDER


def git_state(world: World, folder: Path) -> tuple:
    """What git says of a repository: every commit, the status, the index, the branches."""
    return tuple(asked(world, folder, *question) for question in (
        ("log", "--all", "--format=%H"), ("status", "--porcelain", "--untracked-files=all"),
        ("ls-files", "--stage"), ("for-each-ref", "--format=%(refname)", "refs/heads")))


def snapshot(world: World) -> Snapshot:
    return Snapshot(listing(world.store), git_state(world, world.store), git_state(world, world.project),
                    names_in(clone_runs(world)))


def store_history(world: World) -> tuple:
    """The store's commits, newest first (``<id> <subject>`` per line), as git answers it after an engine step —
    never judged here."""
    return asked(world, world.store, "log", "--format=%H %s")


def store_subjects(world: World, *limit: str) -> tuple:
    return asked(world, world.store, "log", *limit, "--format=%s")


def project_branches(world: World) -> tuple:
    return tuple(git(world, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines())


def recorded_head(world: World) -> Optional[str]:
    """`last_handoff_head` in the store's `arc.yaml` of alpha, read as text (None when it records none)."""
    found = re.search(r"^last_handoff_head:\s*['\"]?([0-9a-f]{40})", _read(world.store / ARC_RECORD) or "", re.M)
    return found.group(1) if found else None


def pointer_of(store: Path) -> str:
    """The store's `.git` pointer file, as text."""
    return _read(store / ".git") or ""


def git_data_of(store: Path) -> Path:
    return Path(pointer_of(store).strip()[len("gitdir: "):])


# ---- clause 1: the cycle ----------------------------------------------------------------------------------------------

def the_cycle(near: Path, far: Path, engine: Path) -> Cycle:
    """Start, handoff 1, harvest after a project commit, handoff 2, an amend after another project commit, handoff
    1's bytes sent again, close — every answer a claim reads is recorded, none is judged."""
    world = given_a_project_and_its_store(near, far, engine)
    st(world, "st-arc", "start", ALPHA, "--key", ALPHA_KEY)
    a_project_commit(world, WORK_ONE)
    first = hand_off(world, FIRST_TITLE, arc_tasks=(ARC_TASK,), shared_tasks=(SHARED_TASK,))
    a_project_commit(world, WORK_TWO)
    harvested = a_harvest(world)
    second = when_handed_off_a_second_time(world)
    amended = when_amended_on_another_project_commit(world)
    resent = when_the_first_payload_is_sent_again(world, first.payload)
    closed = when_closed(world)
    return Cycle(first, harvested, second, amended, resent, closed, the_histories(world))


def when_handed_off_a_second_time(world: World) -> Second:
    head = git(world, "rev-parse", "HEAD")
    handoff = hand_off(world, SECOND_TITLE, checkoffs=(ARC_TASK.split()[0],))
    return Second(handoff, head, _read(world.store / ARC_TASKS), an_arc_summary(world))


def when_amended_on_another_project_commit(world: World) -> Amended:
    head = a_project_commit(world, WORK_THREE)
    handoff = staged_and_promoted(world, amend_payload((AMEND_TASK,)), "--amend")
    return Amended(head, handoff, recorded_head(world), asked(world, world.store, "rev-parse", "HEAD"))


def when_the_first_payload_is_sent_again(world: World, payload: str) -> Resent:
    before = snapshot(world)
    answer = a_stage(world, payload)
    return Resent(answer, before, snapshot(world))


def when_closed(world: World) -> Closed:
    answer = st(world, "st-arc", "close", ALPHA)
    return Closed(answer, _read(world.store / SHARED_TASKS), _read(world.store / ARC_TASKS),
                  asked(world, world.store, "status", "--porcelain", "--untracked-files=all"))


def the_histories(world: World) -> Histories:
    common = Path(git(world, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    return Histories(store_subjects(world),
                     tuple(git(world, "log", "--all", "--topo-order", "--format=%s").splitlines()),
                     git(world, "status", "--porcelain", "--untracked-files=all"),
                     str(common / RUNS_BELOW_THE_GIT_FOLDER), names_in(common / RUNS_BELOW_THE_GIT_FOLDER),
                     (world.store / "local").exists())


# ---- clauses 2 and 3: the given state, what was said before, the eight commands ---------------------------------------

def given_a_handoff_and_a_staged_run(world: World) -> Given:
    st(world, "st-arc", "start", ALPHA, "--key", ALPHA_KEY)
    hand_off(world, FIRST_TITLE)
    a_project_commit(world, WORK_AFTER_THE_FIRST)
    staged = a_stage(world, arc_payload(STAGED_TITLE, bases_of(world)))
    return Given(staged, arc_payload(LATER_TITLE, bases_of(world)))


def what_was_said_before(world: World) -> Before:
    return Before(a_summary(world), an_arc_summary(world), a_harvest(world), snapshot(world), store_history(world))


def the_eight_commands(world: World, given: Given) -> Dict[str, Callable[[], Answer]]:
    """The eight, each ready to ask: the readers, a new stage, the promote of the run staged before, two writers of
    `st-arc`, harvest."""
    return {SUMMARY: lambda: a_summary(world), ARC_SUMMARY: lambda: an_arc_summary(world),
            REGION: lambda: st(world, "st-resume", "--region", ARC_STATUS, "--arc", ALPHA),
            STAGE: lambda: a_stage(world, given.later_payload),
            PROMOTE: lambda: a_promote(world, given.staged),
            LIST: lambda: st(world, "st-arc", "list"),
            START: lambda: st(world, "st-arc", "start", GAMMA, "--key", GAMMA_KEY),
            HARVEST: lambda: a_harvest(world)}


def _asked_then_looked(ask: Callable[[], Answer], old_path: Optional[Path]) -> Tuple[Answer, bool]:
    """What one command answered, and whether anything was at ``old_path`` right after it."""
    answer = ask()
    return answer, old_path is not None and (old_path.exists() or old_path.is_symlink())


def when_the_eight_are_asked(world: World, given: Given, *, old_path: Optional[Path] = None) -> WhileBroken:
    """Each of the eight asked in turn, in `EIGHT`'s order; after each, whether anything is at ``old_path``."""
    at_break = snapshot(world)
    asked_in_turn = {name: _asked_then_looked(ask, old_path) for name, ask in the_eight_commands(world, given).items()}
    return WhileBroken(MappingProxyType({name: answer for name, (answer, _) in asked_in_turn.items()}),
                       MappingProxyType({name: there for name, (_, there) in asked_in_turn.items()}),
                       at_break, snapshot(world), project_branches(world))


def when_carried_on(world: World, given: Given) -> CarriedOn:
    """The summary, the run staged before the break promoted, one new handoff with bases fetched now."""
    summary = an_arc_summary(world)
    promoted = a_promote(world, given.staged)
    new = hand_off(world, NEW_TITLE)
    return CarriedOn(summary, promoted, new, store_subjects(world, "-1"))


# ---- clause 2: the folder moved -----------------------------------------------------------------------------------------

def the_folder_moved(near: Path, far: Path, engine: Path) -> Moved:
    world = given_a_project_and_its_store(near, far, engine)
    given = given_a_handoff_and_a_staged_run(world)
    before = what_was_said_before(world)
    moved = when_the_store_is_moved(world, far / MOVED_BELOW)
    broken = when_the_eight_are_asked(moved, given, old_path=world.store)
    adopted = st(moved, "st-tracking", "init", "--external", str(moved.store))
    pointer, history = pointer_of(moved.store), store_history(moved)
    carried = when_carried_on(moved, given)
    a_project_commit(moved, WORK_AFTER_THE_REMEDY)
    return Moved(str(world.store), str(moved.store), before, broken, adopted, pointer, history, carried,
                 a_harvest(moved))


def when_the_store_is_moved(world: World, to: Path) -> World:
    to.parent.mkdir(parents=True)
    os.rename(world.store, to)
    return replace(world, store=to)


# ---- clause 3: the git data deleted (renamed aside) -------------------------------------------------------------------

def the_data_renamed_aside(world: World) -> Path:
    data = git_data_of(world.store)
    os.rename(data, data.with_name(DATA_ASIDE))
    return data


def the_data_put_back(data: Path) -> bool:
    """The git data renamed back to its place — False when that place is taken (a command made something there)."""
    try:
        os.rename(data.with_name(DATA_ASIDE), data)
    except OSError:
        return False
    return True


def the_data_gone_then_put_back(near: Path, far: Path, engine: Path) -> DataGone:
    world = given_a_project_and_its_store(near, far, engine)
    given = given_a_handoff_and_a_staged_run(world)
    before = what_was_said_before(world)
    data = the_data_renamed_aside(world)
    broken = when_the_eight_are_asked(world, given)
    refused = st(world, "st-tracking", "init", "--external", str(world.store))
    put_back = the_data_put_back(data)
    return DataGone(str(world.store), str(data), before, broken, refused, put_back, store_history(world),
                    when_carried_on(world, given))


def the_files_on_disk(store: Path) -> tuple:
    """Every file below the store but its `.git` pointer, sorted."""
    return tuple(rel for rel, digest in listing(store) if digest is not None and rel != ".git")


def the_data_gone_then_a_fresh_history(near: Path, far: Path, engine: Path) -> FreshHistory:
    world = given_a_project_and_its_store(near, far, engine)
    given = given_a_handoff_and_a_staged_run(world)
    before = what_was_said_before(world)
    the_data_renamed_aside(world)
    fresh = st(world, "st-tracking", "init", "--external", str(world.store), "--fresh-history")
    commits = asked(world, world.store, "rev-list", "--count", "HEAD")
    in_the_commit = asked(world, world.store, "ls-tree", "-r", "-z", "--name-only", "HEAD")
    return FreshHistory(before, fresh, commits, in_the_commit, the_files_on_disk(world.store),
                        when_carried_on(world, given))


# ---- clause 4: a planted conflict copy -------------------------------------------------------------------------------

def a_copy_planted(world: World) -> Path:
    copy = world.store / SHARED_COPY
    _write(copy, (_read(world.store / SHARED_FILE) or "") + LAPTOP_EDIT)
    return copy


def the_copy_moved_out(world: World, copy: Path) -> None:
    aside = world.far / ASIDE
    aside.mkdir(exist_ok=True)
    os.rename(copy, aside / f"{time.time_ns()}-{copy.name}")


def the_planted_copy(near: Path, far: Path, engine: Path) -> Planted:
    world = given_a_project_and_its_store(near, far, engine)
    st(world, "st-arc", "start", ALPHA, "--key", ALPHA_KEY)
    hand_off(world, FIRST_TITLE)
    at_stage = when_a_copy_is_met_at_stage(world)
    at_promote = when_a_copy_is_met_at_promote(world)
    return Planted(at_stage, at_promote, when_an_unrelated_file_is_there(world))


def when_a_copy_is_met_at_stage(world: World) -> MetAtStage:
    payload = arc_payload(PLANTED_TITLE, bases_of(world))
    copy = a_copy_planted(world)
    before = snapshot(world)
    refused = a_stage(world, payload)
    after, summary = snapshot(world), an_arc_summary(world)
    the_copy_moved_out(world, copy)
    return MetAtStage(str(copy), str(world.store / SHARED_FILE), refused, before, after, summary)


def when_a_copy_is_met_at_promote(world: World) -> MetAtPromote:
    staged = a_stage(world, arc_payload(SECOND_TITLE, bases_of(world)))
    copy = a_copy_planted(world)
    refused = a_promote(world, staged)
    runs = names_in(clone_runs(world))
    the_copy_moved_out(world, copy)
    return MetAtPromote(staged, refused, runs, a_promote(world, staged))


def the_status_of(world: World, name: str) -> tuple:
    """``(exit code, stdout)`` of git's status of ``name`` in the store — never judged here."""
    return asked(world, world.store, "status", "--porcelain", "--untracked-files=all", "--", name)


def when_an_unrelated_file_is_there(world: World) -> Control:
    payload = arc_payload(CONTROL_TITLE, bases_of(world))
    notes = world.store / UNRELATED
    _write(notes, UNRELATED_TEXT)
    status, sha = the_status_of(world, UNRELATED), _sha(notes)
    handoff = staged_and_promoted(world, payload)
    return Control(status, sha, handoff, sha_if_there(notes), the_status_of(world, UNRELATED))


# ---- a disk that ignores letter case, found at run time (as tests/test_paths_git_is_handed.py) ------------------------

def case_candidates(tmp_path: Path) -> list:
    """The folders tried for a disk that ignores letter case, in order: those `$ST_TEST_CASE_INSENSITIVE_DIRS`
    names, else pytest's own folder, then `/mnt/i/workspaces/tmp`."""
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
    """The first candidate where a name in another letter case is the same folder — asked of a throwaway folder
    made in it — or a SKIP."""
    for candidate in case_candidates(tmp_path):
        if not candidate.is_dir():
            continue
        with tempfile.TemporaryDirectory(prefix=CASE_PREFIX, dir=candidate) as throwaway:
            if _same_entry(Path(throwaway), Path(throwaway).parent / Path(throwaway).name.upper()):
                return candidate
    pytest.skip(f"no disk that ignores letter case among {[str(c) for c in case_candidates(tmp_path)]} "
                f"(set {CANDIDATES_VAR} to a folder on one): the synced-folder arm cannot run here")


def a_folder_that_tells_letter_case_apart(tmp_path: Path) -> Path:
    """pytest's own folder, where `x` and `X` are two names — or a SKIP where they are one: the arm named for such a
    disk must not run, unseen, on the other kind."""
    (tmp_path / "probe").mkdir()
    if _same_entry(tmp_path / "probe", tmp_path / "PROBE"):
        pytest.skip(f"{tmp_path} ignores letter case: the {TELLS_CASE_APART} arm needs a disk that tells it apart")
    return tmp_path


@contextmanager
def a_case_insensitive_base(tmp_path: Path) -> Iterator[Path]:
    """A fresh folder on a disk that ignores letter case, for the body of a `with` — removed, with the store built
    in it, when the body ends, passed or failed (T-193). Only that one folder ever is."""
    with tempfile.TemporaryDirectory(prefix=CASE_PREFIX, dir=a_case_insensitive_folder(tmp_path)) as base:
        yield Path(base)


# ---- the memo: each world built ONCE per module run, read by many tests -------------------------------------------------

_BUILT: dict = {}


def built_once(key: tuple, build: Callable[[], object]):
    """The record ``build`` returns, made ONCE per module run and handed to every test that asks for ``key``. A build
    that SKIPPED skips each of them; one that failed in its wiring fails each of them, in the same words."""
    if key not in _BUILT:
        _BUILT[key] = _outcome_of(build)
    record, failure = _BUILT[key]
    if isinstance(failure, pytest.skip.Exception):
        pytest.skip(str(failure))
    if failure is not None:
        pytest.fail(f"the world {key} could not be built: {type(failure).__name__}: {failure}", pytrace=False)
    return record


def _outcome_of(build: Callable[[], object]) -> tuple:
    """``(record, None)``, or ``(None, what stopped the build)`` — a skip, or a wiring failure."""
    try:
        return build(), None
    except pytest.skip.Exception as skipped:
        return None, skipped
    except Exception as failure:   # noqa: BLE001 — kept, and raised as a FAILURE in every test that reads it
        return None, failure


def the_cycle_on(disk: str, tmp_path_factory, engine: Path) -> Cycle:
    return built_once(("the cycle", disk), lambda: _the_cycle_built_on(disk, tmp_path_factory, engine))


def _the_cycle_built_on(disk: str, tmp_path_factory, engine: Path) -> Cycle:
    near = tmp_path_factory.mktemp("exit-cycle")
    if disk == TELLS_CASE_APART:
        return the_cycle(*[a_folder_that_tells_letter_case_apart(near)] * 2, engine)
    with a_case_insensitive_base(near) as far:
        return the_cycle(near, far, engine)


def _in_pytests_folder(name: str, build: Callable[[Path, Path, Path], object], tmp_path_factory, engine: Path):
    return built_once((name,), lambda: build(*([tmp_path_factory.mktemp(name)] * 2), engine))


def the_folder_moved_world(tmp_path_factory, engine: Path) -> Moved:
    return _in_pytests_folder("exit-moved", the_folder_moved, tmp_path_factory, engine)


def the_data_gone_world(tmp_path_factory, engine: Path) -> DataGone:
    return _in_pytests_folder("exit-data-gone", the_data_gone_then_put_back, tmp_path_factory, engine)


def the_fresh_history_world(tmp_path_factory, engine: Path) -> FreshHistory:
    return _in_pytests_folder("exit-fresh-history", the_data_gone_then_a_fresh_history, tmp_path_factory, engine)


def the_planted_copy_world(tmp_path_factory, engine: Path) -> Planted:
    return _in_pytests_folder("exit-planted-copy", the_planted_copy, tmp_path_factory, engine)


def the_world_after(remedy: str, tmp_path_factory, engine: Path):
    """The record of the world ``remedy`` mended — each holds `before` and `carried`."""
    return {AFTER_ADOPTING: the_folder_moved_world, AFTER_PUTTING_BACK: the_data_gone_world,
            AFTER_A_FRESH_HISTORY: the_fresh_history_world}[remedy](tmp_path_factory, engine)


# ---- reading the record (pure) ----------------------------------------------------------------------------------------

def _is_a_title(line: str) -> bool:
    """Whether a summary line is a section's title (`-- arc status --`)."""
    return line.startswith("-- ") and line.endswith(" --")


def lines_under(text: str, title: str) -> list:
    """The body lines of the FIRST section titled ``title`` in a summary's text — every line after the title up to
    the next title or the end — or ``[]`` when no line is that title."""
    lines = text.splitlines()
    if title not in lines:
        return []
    return list(takewhile(lambda line: not _is_a_title(line), lines[lines.index(title) + 1:]))


def _entries_named(lines: list) -> list:
    """The entry handles of recent-session lines (`- 2026-12-14 ZA#2 — Alpha two: …`): the word after the date."""
    return [line.split()[2] for line in lines if len(line.split()) > 2]


def what_it_said(answer: Answer) -> str:
    """A refusal's words: the JSON's `reason` when the command answers in JSON, else what it printed on stderr."""
    return answer.result.get("reason", answer.err)


def shown(answer: Answer) -> str:
    """The whole answer, for a failure message."""
    return f"rc {answer.rc} (reached: {answer.reached})\n--- stdout\n{answer.out}--- stderr\n{answer.err}"


def the_readers_answer_before(before: Before, command: str) -> Answer:
    """What the reader ``command`` (`summary` or `arc-summary`) printed before the store was broken."""
    return {SUMMARY: before.summary, ARC_SUMMARY: before.arc_summary}[command]


def run_dir_name(answer: Answer) -> str:
    """The name of the run directory an answer of `st-handoff` reported, or ``""``."""
    return Path(answer.result.get("run_dir", "")).name


# ---- then: what the record must show -----------------------------------------------------------------------------------

def then_it_committed_as(answer: Answer, entry: str) -> None:
    """A promote that was reached and committed the session entry ``entry``."""
    assert answer.reached, f"Promote was never run: {shown(answer)}"
    assert answer.rc == EXIT_OF[COMMITTED], f"Incorrect exit code for commit: {shown(answer)}"
    assert answer.result.get("status") == COMMITTED, f"Unexpected status in promote output: {shown(answer)}"
    assert answer.result.get("entry") == entry, f"Mismatched entry in promote output: {shown(answer)}"


def _the_last_session_is_handoff_2(lines: list) -> bool:
    """Whether the last-session lines are handoff 2's heading (its date not compared), `### Next`, and its Next."""
    return (len(lines) == 3 and SECOND_ENTRY in lines[0] and SECOND_TITLE in lines[0]
            and lines[1:] == [NEXT_HEADING, f"- {ALPHA}'s next step after {SECOND_TITLE}"])


def then_the_summary_shows_handoff_2(summary: Answer) -> None:
    """The arc's summary after handoff 2: the arc's line first, no `!` line, the status handoff 2 wrote, its entry
    and its Next as the last session, and the two sessions newest first."""
    lines, said = summary.out.splitlines(), shown(summary)
    assert summary.rc == 0 and lines[:1] == [ALPHAS_HEADER], said
    assert not [line for line in lines if line.startswith("!")], said
    assert lines_under(summary.out, ARC_STATUS_TITLE) == [f"{ALPHA}: {SECOND_TITLE}"], said
    assert _the_last_session_is_handoff_2(lines_under(summary.out, LAST_SESSION_TITLE)), said
    assert _entries_named(lines_under(summary.out, RECENT_TITLE)) == [SECOND_ENTRY, FIRST_ENTRY], said


def then_it_was_refused_for_its_stale_base(resent: Resent) -> None:
    """The resend refused (`payload_error`) in the stale-base rule's own words, and both repositories as they were."""
    answer = resent.answer
    assert answer.rc == EXIT_OF[PAYLOAD_ERROR], f"Incorrect exit code for payload error: {shown(answer)}"
    assert answer.result.get("status") == PAYLOAD_ERROR, f"Unexpected status in stage output: {shown(answer)}"
    reason = what_it_said(answer)
    assert STALE_BASE in reason and NOTHING_WRITTEN in reason, f"Reason does not contain stale base words: {reason}"
    assert resent.before.store_files == resent.after.store_files, "Store files changed unexpectedly"
    assert resent.before.store_git == resent.after.store_git, "Store git state changed unexpectedly"
    assert resent.before.project_git == resent.after.project_git, "Project git state changed unexpectedly"


def then_it_was_refused_naming_the_pointer_and_the_mend(answer: Answer, command: str, old_store: str) -> None:
    """A command asked while the pointer names a folder that is gone: refused (exit 2; `error` where it answers JSON),
    naming the old folder, the setting and the command that mends it — `--region` under its own lead-in."""
    said = what_it_said(answer)
    assert answer.rc == EXIT_OF[ERROR], shown(answer)
    assert command not in SPEAKS_JSON or answer.result.get("status") == ERROR, shown(answer)
    assert GONE_FOLDER.format(old=old_store) + " — " + STALE_POINTER in said, shown(answer)
    assert THE_MEND in said, shown(answer)
    assert command != REGION or REGION_LEAD_IN + GONE_FOLDER.format(old=old_store) in said, shown(answer)


def _everything_it_printed(answer: Answer) -> str:
    """Both streams, in lower case."""
    return (answer.out + answer.err).lower()


def then_it_was_refused_in_the_stores_sentence(answer: Answer) -> None:
    """A writer refused (exit 2, `error`) in the store's sentence — never git's own words, never a traceback."""
    assert answer.rc == EXIT_OF[ERROR], shown(answer)
    assert answer.result.get("status") == ERROR, shown(answer)
    assert HISTORY_MISSING in what_it_said(answer), shown(answer)
    assert GITS_OWN_WORDS.lower() not in _everything_it_printed(answer), shown(answer)
    assert TRACEBACK not in answer.err, shown(answer)


def then_it_printed_as_before_under_one_warning_line(answer: Answer, before: Answer, *, git_data: str,
                                                     store: str) -> None:
    """A reader with the git data gone: exit 0, the summary from before line for line, under ONE `!` line — the
    lead-in, the store's sentence naming ``git_data``, and the exact `--fresh-history` command for ``store``."""
    assert answer.rc == 0, shown(answer)
    assert before.rc == 0 and before.out.strip(), shown(before)   # the premise: there was a summary to compare
    lines = answer.out.splitlines()
    first = lines[0] if lines else ""
    assert first.startswith(f"{LEAD_IN}{HISTORY_MISSING} {git_data}"), shown(answer)
    assert FRESH_HISTORY_COMMAND.format(store=store) in first, shown(answer)
    assert len([line for line in lines if line.startswith("!")]) == 1, shown(answer)
    assert lines[1:] == before.out.splitlines(), shown(answer)


def then_harvest_listed_as_before_under_the_summarys_line(harvested: Answer, before: Answer, summary: Answer) -> None:
    """Harvest with the git data gone: exit 0, the list it gave before — the one project commit since the handoff —
    and on stderr ONE line, the very line the summary opens with in the same world."""
    summary_lines = summary.out.splitlines()
    assert harvested.rc == 0, shown(harvested)
    assert before.out == WORK_AFTER_THE_FIRST + "\n", shown(before)
    assert harvested.out == before.out, shown(harvested)
    assert [line[:len(LEAD_IN)] for line in summary_lines[:1]] == [LEAD_IN], shown(summary)
    assert harvested.err.splitlines() == summary_lines[:1], shown(harvested)


def then_harvest_listed_exactly(answer: Answer, *commits: str) -> None:
    """Exit 0, and stdout is ``commits``, one per line, newest first — nothing more."""
    assert (answer.rc, answer.out.splitlines()) == (0, list(commits)), shown(answer)


def then_the_store_holds_exactly(end: Histories, subjects: tuple) -> None:
    """The store's history, newest first, is ``subjects`` — every commit a step made, and no other."""
    assert end.store_subjects == (0, "".join(f"{subject}\n" for subject in subjects)), end.store_subjects


def then_the_project_holds_only_its_own_commits(end: Histories) -> None:
    """Every branch of the project holds the test's own commits and no other, and no file was left in it."""
    assert end.project_subjects == THE_CYCLES_PROJECT_COMMITS, end.project_subjects
    assert end.project_status == "", end.project_status


def then_it_is_checked_off_in(text: Optional[str], task: str) -> None:
    """The task file's text holds the task ticked, and nowhere open."""
    assert text is not None and f"{DONE}{task}\n" in text and f"{OPEN}{task}" not in text, text


def then_nothing_was_at_the_old_path(broken: WhileBroken, command: str) -> None:
    assert broken.old_path_there_after[command] is False, f"something is at the old path after {command}"


def then_the_new_handoff_committed_in_the_store(carried: CarriedOn) -> None:
    """The handoff made after the remedy committed as the arc's third entry, and the store's newest commit is it."""
    then_it_committed_as(carried.new.promote, THIRD_ENTRY)
    assert carried.store_subject == (0, f"{SESSION}{THIRD_ENTRY} — {NEW_TITLE}\n"), carried.store_subject


def then_init_refused_naming_the_fresh_history_command(answer: Answer, store: str) -> None:
    assert (answer.rc, answer.result.get("status")) == (EXIT_OF[HISTORY_MISSING_STATUS], HISTORY_MISSING_STATUS), \
        shown(answer)
    assert FRESH_HISTORY_COMMAND.format(store=store) in what_it_said(answer), shown(answer)


def then_the_history_is_whole_again(gone: DataGone) -> None:
    """The data renamed back to its place, and git gives the history from before, commit for commit."""
    assert gone.put_back, "the git data could not be renamed back: something was made at its place"
    assert gone.store_history_restored == gone.before.store_history and gone.before.store_history[0] == 0


def then_nothing_was_staged(at_stage: MetAtStage) -> None:
    """Both repositories, and the clone's runs folder, as they were before the stage."""
    assert at_stage.after == at_stage.before, (at_stage.before, at_stage.after)


def then_the_run_waits(at_promote: MetAtPromote) -> None:
    """The run the refused promote was asked for is still in the runs folder under its staged (-pending) name."""
    pending = run_dir_name(at_promote.staged)
    assert pending.endswith("-pending") and pending in at_promote.runs_after, (pending, at_promote.runs_after)


def then_the_same_run_committed(at_promote: MetAtPromote) -> None:
    then_it_committed_as(at_promote.promoted, SECOND_ENTRY)
    assert at_promote.promoted.result.get("handle") == at_promote.staged.result.get("handle"), \
        shown(at_promote.promoted)


def then_it_committed_saying_nothing(handoff: Handoff, entry: str) -> None:
    """Committed as ``entry``, and neither its stage nor its promote warned of anything."""
    then_it_committed_as(handoff.promote, entry)
    assert (handoff.stage.result.get("warnings"), handoff.promote.result.get("warnings")) == ([], []), \
        (shown(handoff.stage), shown(handoff.promote))


def then_the_unrelated_file_is_as_it_was(control: Control) -> None:
    """The premise first — the file was there and untracked — then byte for byte the same, and still untracked."""
    assert control.status_before == (0, f"{UNTRACKED}{UNRELATED}\n"), control.status_before
    assert (control.sha_after, control.status_after) == (control.sha_before, control.status_before), control


# ---- then: the longer predicates --------------------------------------------------------------------------------

def then_the_arc_records_the_projects_head_at_handoff_2(cycle: Cycle) -> None:
    """`last_handoff_head` after the amend is the project's HEAD as it stood at handoff 2 — not the project commit the
    amend was made on top of (which also shows the two differ), and not the store's HEAD."""
    recorded, amended = cycle.amended.recorded_head, cycle.amended
    store_head = "".join(amended.store_head[1:2]).strip()
    assert recorded == cycle.second.project_head, f"recorded {recorded}, handoff 2's {cycle.second.project_head}"
    assert recorded != amended.project_head, f"recorded {recorded} is the amend's project head"
    assert recorded != store_head, f"recorded {recorded} is the store's head {amended.store_head}"


def the_answers_that_named_a_run(cycle: Cycle) -> Dict[str, Answer]:
    """The three promotes of the cycle, by the step each closed — each reports the run directory it left (the
    refused resend reports none)."""
    return {"handoff 1": cycle.first.promote, "handoff 2": cycle.second.handoff.promote,
            "the amend": cycle.amended.handoff.promote}


def then_every_run_lies_in_the_clones_git_folder(cycle: Cycle) -> None:
    """The premise first — each of the three promotes was reached — then every run directory they reported lies in
    the clone's git folder; the folder holds those and ONE more, the refused resend's `-failed` run; and the store
    holds no `local/`."""
    answers = the_answers_that_named_a_run(cycle)
    for step, answer in answers.items():
        assert answer.reached, f"the promote of {step} was never reached, so it reported no run: {shown(answer)}"
    folders = [Path(answer.result.get("run_dir", "")).parent for answer in answers.values()]
    assert folders == [Path(cycle.end.clone_runs)] * len(answers), [shown(answer) for answer in answers.values()]
    others = sorted(set(cycle.end.runs) - {run_dir_name(answer) for answer in answers.values()})
    assert len(cycle.end.runs) == 4 and len(others) == 1 and others[0].endswith("-failed"), cycle.end.runs
    assert not cycle.end.store_has_local, "the store holds a local/"


def then_the_task_moved_to_the_shared_file(closed: Closed, task: str) -> None:
    """`close` committed, the shared task file holds ``task`` open, the arc's task file no longer holds it, and the
    store is clean after it: nothing it moved was left uncommitted."""
    assert (closed.answer.rc, closed.answer.result.get("status")) == (EXIT_OF[COMMITTED], COMMITTED), \
        shown(closed.answer)
    assert f"{OPEN}{task}\n" in (closed.shared_tasks or ""), closed.shared_tasks
    assert task not in (closed.arc_tasks or ""), closed.arc_tasks
    assert closed.store_status == (0, ""), f"the store after close: {closed.store_status}"


def then_the_world_is_as_it_was_but_the_stores_git(before: Snapshot, after: Snapshot) -> None:
    """The store's files, the project and the clone's runs folder as they were — not git's word on the store, which
    it cannot give while the data is gone (exit 128 on both sides). One field per assert, named when it moved."""
    assert before.store_files == after.store_files, f"store_files changed from {before.store_files} to {after.store_files}"
    assert before.project_git == after.project_git, f"project_git changed from {before.project_git} to {after.project_git}"
    assert before.runs == after.runs, f"runs changed from {before.runs} to {after.runs}"


def then_init_adopted_and_warned_of_the_pointer(answer: Answer, old: str, new: str) -> None:
    """`init` adopted the folder at its new place, and warned that the pointer named the old one, naming both."""
    assert answer.rc == EXIT_OF[ADOPTED], f"Expected exit code {EXIT_OF[ADOPTED]}, got {answer.rc}\n{shown(answer)}"
    assert answer.result.get("status") == ADOPTED, f"Expected status '{ADOPTED}', got '{answer.result.get('status')}'\n{shown(answer)}"
    warnings = answer.result.get("warnings", [])
    expected_warning = REPOINTED.format(old=old, new=new)
    assert any(warning == expected_warning for warning in warnings), \
        f"Expected warning '{expected_warning}' not found in {warnings}\n{shown(answer)}"


def then_the_summary_equals_the_one_from_before(after: Answer, before: Answer) -> None:
    """The premise first — the summary from before was the arc's — then the one after the remedy equals it byte for
    byte, with no `!` line."""
    assert before.rc == 0 and before.out.splitlines()[:1] == [ALPHAS_HEADER], shown(before)
    assert after.rc == 0 and after.out == before.out, shown(after)
    assert not any(line.startswith("!") for line in after.out.splitlines()), shown(after)


def then_no_region_was_printed_under_its_lead_in(answer: Answer) -> None:
    """`--region` refused (exit 2): nothing on stdout — not even a `base:` line — and stderr says the region's
    lead-in then the store's sentence."""
    assert (answer.rc, answer.out) == (EXIT_OF[ERROR], ""), shown(answer)
    assert REGION_LEAD_IN + HISTORY_MISSING in answer.err, shown(answer)


def then_a_fresh_history_is_one_commit_of_every_file(fresh: FreshHistory) -> None:
    """`fresh_history` and its exit code; the store's history is ONE commit, and that commit holds exactly the files
    on disk — asked of the commit, not of the index, so a file only staged is one left out."""
    assert (fresh.fresh.rc, fresh.fresh.result.get("status")) == (EXIT_OF[FRESH_HISTORY], FRESH_HISTORY), \
        shown(fresh.fresh)
    assert fresh.commits == (0, "1\n"), f"wrong number of commits: {fresh.commits}"
    assert fresh.in_the_commit[0] == 0, f"git ls-tree failed: {fresh.in_the_commit}"
    committed = sorted(name for name in fresh.in_the_commit[1].split("\0") if name)
    assert committed == sorted(fresh.files), f"the commit holds {committed}, the disk {sorted(fresh.files)}"


def then_it_was_refused_for_the_copy(answer: Answer, copy: str, original: str) -> None:
    """`tracking_error` and its exit code — no other refusal of the same input passes — and the refusal's words
    hold the sentence naming the copy and its original."""
    assert (answer.rc, answer.result.get("status")) == (EXIT_OF[TRACKING_ERROR], TRACKING_ERROR), shown(answer)
    assert A_COPY.format(copy=copy, original=original) in what_it_said(answer), shown(answer)


def then_the_summary_warns_once_of_the_copy(summary: Answer, copy: str, original: str) -> None:
    """The summary beside a copy: exit 0, and ONE `!` line, the first — the lead-in, then the sentence naming the copy
    and its original."""
    assert summary.rc == 0, shown(summary)
    lines = summary.out.splitlines()
    assert len([line for line in lines if line.startswith("!")]) == 1, shown(summary)
    warning_line = lines[0]
    expected_start = LEAD_IN + A_COPY.format(copy=copy, original=original)
    assert warning_line.startswith(expected_start), shown(summary)


# ==== the tests ======================================================================================================
# Each reads ONE built world's record; none touches the disk.

# ---- clause 1: the cycle, on a disk that tells letter case apart and on one that ignores it ------------------------

@pytest.mark.parametrize("disk", DISKS)
def test_the_stores_history_is_exactly_the_commits_the_cycle_made(disk, tmp_path_factory, engine):
    cycle = the_cycle_on(disk, tmp_path_factory, engine)
    then_the_store_holds_exactly(cycle.end, THE_CYCLES_STORE_COMMITS)


@pytest.mark.parametrize("disk", DISKS)
def test_no_command_gave_the_project_a_file_or_a_commit(disk, tmp_path_factory, engine):
    cycle = the_cycle_on(disk, tmp_path_factory, engine)
    then_the_project_holds_only_its_own_commits(cycle.end)


@pytest.mark.parametrize("disk", DISKS)
def test_the_checkoff_ticked_the_task_in_the_stores_arc_task_file(disk, tmp_path_factory, engine):
    cycle = the_cycle_on(disk, tmp_path_factory, engine)
    then_it_is_checked_off_in(cycle.second.arc_tasks, ARC_TASK)


@pytest.mark.parametrize("disk", DISKS)
def test_last_handoff_head_is_the_projects_head_at_handoff_2(disk, tmp_path_factory, engine):
    """The amend stands on one more project commit: without it, this could not tell the two heads apart."""
    cycle = the_cycle_on(disk, tmp_path_factory, engine)
    then_the_arc_records_the_projects_head_at_handoff_2(cycle)


@pytest.mark.parametrize("disk", DISKS)
def test_harvest_after_handoff_1_listed_exactly_the_project_commit_made_since(disk, tmp_path_factory, engine):
    cycle = the_cycle_on(disk, tmp_path_factory, engine)
    then_harvest_listed_exactly(cycle.harvested, WORK_TWO)


@pytest.mark.parametrize("disk", DISKS)
def test_the_summary_after_handoff_2_shows_what_it_wrote_newest_first(disk, tmp_path_factory, engine):
    cycle = the_cycle_on(disk, tmp_path_factory, engine)
    then_the_summary_shows_handoff_2(cycle.second.summary)


@pytest.mark.parametrize("disk", DISKS)
def test_the_first_payload_sent_again_is_refused_for_its_stale_base_and_the_store_is_as_it_was(
        disk, tmp_path_factory, engine):
    cycle = the_cycle_on(disk, tmp_path_factory, engine)
    then_it_was_refused_for_its_stale_base(cycle.resent)


@pytest.mark.parametrize("disk", DISKS)
def test_every_run_directory_lies_in_the_clones_git_folder_and_the_store_holds_no_local(
        disk, tmp_path_factory, engine):
    cycle = the_cycle_on(disk, tmp_path_factory, engine)
    then_every_run_lies_in_the_clones_git_folder(cycle)


@pytest.mark.parametrize("disk", DISKS)
def test_closing_moved_the_open_task_to_the_shared_task_file_in_the_store(disk, tmp_path_factory, engine):
    cycle = the_cycle_on(disk, tmp_path_factory, engine)
    then_the_task_moved_to_the_shared_file(cycle.closed, AMEND_TASK)


# ---- clause 2: the folder moved ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("command", EIGHT)
def test_after_the_move_each_command_is_refused_naming_the_pointer_and_the_mend(command, tmp_path_factory, engine):
    """`harvest` is its own case: it rests on AB-D32 (2), harvest's store check (`handoff/harvest.py`)."""
    moved = the_folder_moved_world(tmp_path_factory, engine)
    then_it_was_refused_naming_the_pointer_and_the_mend(moved.broken.answers[command], command, moved.old_store)


@pytest.mark.parametrize("command", EIGHT)
def test_after_each_refused_command_nothing_is_at_the_old_path(command, tmp_path_factory, engine):
    moved = the_folder_moved_world(tmp_path_factory, engine)
    then_nothing_was_at_the_old_path(moved.broken, command)


# Recorded, not asserted (measured 2026-12-15): 2.2's second half — store, project and staged run as they were after
# the eight refusals — every drift tried that made it false reddened other tests here (the promotes after each remedy);
# 2.3's — git data where it was, history whole after `init` adopted — a drift giving the store one more commit leaves
# this file green and reddens three tests of `tests/test_tracking_init.py`.


def test_init_adopts_the_moved_folder_and_warns_naming_both_paths(tmp_path_factory, engine):
    moved = the_folder_moved_world(tmp_path_factory, engine)
    then_init_adopted_and_warned_of_the_pointer(moved.adopted, moved.old_store, moved.new_store)


def test_after_adopting_harvest_lists_exactly_the_project_commit_made_since_the_new_handoff(tmp_path_factory, engine):
    """Its own test: it rests on AB-D32 (2), harvest's store check (`handoff/harvest.py`)."""
    moved = the_folder_moved_world(tmp_path_factory, engine)
    then_harvest_listed_exactly(moved.harvested, WORK_AFTER_THE_REMEDY)


# ---- clauses 2 and 3: after each remedy the cycle carries on ----------------------------------------------------------

@pytest.mark.parametrize("remedy", REMEDIES_WITH_A_SUMMARY)
def test_after_the_remedy_the_summary_equals_the_one_from_before(remedy, tmp_path_factory, engine):
    mended = the_world_after(remedy, tmp_path_factory, engine)
    then_the_summary_equals_the_one_from_before(mended.carried.summary, mended.before.arc_summary)


@pytest.mark.parametrize("remedy", EVERY_REMEDY)
def test_after_the_remedy_the_run_staged_before_the_break_is_promoted(remedy, tmp_path_factory, engine):
    mended = the_world_after(remedy, tmp_path_factory, engine)
    then_it_committed_as(mended.carried.promoted, SECOND_ENTRY)


@pytest.mark.parametrize("remedy", EVERY_REMEDY)
def test_after_the_remedy_a_new_handoff_commits_in_the_store(remedy, tmp_path_factory, engine):
    mended = the_world_after(remedy, tmp_path_factory, engine)
    then_the_new_handoff_committed_in_the_store(mended.carried)


# ---- clause 3: the git data deleted (renamed aside) -------------------------------------------------------------------

@pytest.mark.parametrize("command", WRITERS)
def test_with_the_git_data_gone_each_writer_is_refused_in_the_stores_sentence(command, tmp_path_factory, engine):
    gone = the_data_gone_world(tmp_path_factory, engine)
    then_it_was_refused_in_the_stores_sentence(gone.broken.answers[command])


@pytest.mark.parametrize("command", READERS)
def test_with_the_git_data_gone_each_summary_prints_as_before_under_one_warning_line(command, tmp_path_factory, engine):
    gone = the_data_gone_world(tmp_path_factory, engine)
    then_it_printed_as_before_under_one_warning_line(gone.broken.answers[command],
                                                     the_readers_answer_before(gone.before, command),
                                                     git_data=gone.git_data, store=gone.store)


def test_with_the_git_data_gone_region_prints_no_region_under_its_own_lead_in(tmp_path_factory, engine):
    gone = the_data_gone_world(tmp_path_factory, engine)
    then_no_region_was_printed_under_its_lead_in(gone.broken.answers[REGION])


def test_with_the_git_data_gone_harvest_lists_as_before_under_the_summarys_line(tmp_path_factory, engine):
    """Its own test: it rests on AB-D32 (2), harvest's store check (`handoff/harvest.py`)."""
    gone = the_data_gone_world(tmp_path_factory, engine)
    then_harvest_listed_as_before_under_the_summarys_line(gone.broken.answers[HARVEST], gone.before.harvested,
                                                          gone.broken.answers[SUMMARY])


def test_while_the_git_data_is_gone_the_store_files_the_project_and_the_staged_run_stay_as_they_were(
        tmp_path_factory, engine):
    """git cannot answer in the store while its data is gone: the history is asked once it is back."""
    gone = the_data_gone_world(tmp_path_factory, engine)
    then_the_world_is_as_it_was_but_the_stores_git(gone.broken.at_break, gone.broken.after)


def test_init_without_the_flag_refuses_naming_the_fresh_history_command(tmp_path_factory, engine):
    gone = the_data_gone_world(tmp_path_factory, engine)
    then_init_refused_naming_the_fresh_history_command(gone.refused_init, gone.store)


def test_with_the_git_data_put_back_the_history_is_whole(tmp_path_factory, engine):
    gone = the_data_gone_world(tmp_path_factory, engine)
    then_the_history_is_whole_again(gone)


def test_a_fresh_history_is_one_commit_holding_every_file_of_the_store(tmp_path_factory, engine):
    fresh = the_fresh_history_world(tmp_path_factory, engine)
    then_a_fresh_history_is_one_commit_of_every_file(fresh)


# ---- clause 4: a planted conflict copy ----------------------------------------------------------------------------------

def test_a_stage_beside_a_copy_is_refused_naming_the_copy_and_its_original(tmp_path_factory, engine):
    planted = the_planted_copy_world(tmp_path_factory, engine)
    then_it_was_refused_for_the_copy(planted.at_stage.refused, planted.at_stage.copy, planted.at_stage.original)


def test_a_stage_refused_for_a_copy_stages_nothing_and_leaves_the_store_as_it_was(tmp_path_factory, engine):
    planted = the_planted_copy_world(tmp_path_factory, engine)
    then_nothing_was_staged(planted.at_stage)


def test_the_summary_beside_a_copy_says_once_that_a_handoff_would_be_refused_naming_it(tmp_path_factory, engine):
    planted = the_planted_copy_world(tmp_path_factory, engine)
    then_the_summary_warns_once_of_the_copy(planted.at_stage.summary, planted.at_stage.copy, planted.at_stage.original)


def test_a_copy_that_arrives_after_the_stage_stops_the_promote_and_the_run_waits(tmp_path_factory, engine):
    planted = the_planted_copy_world(tmp_path_factory, engine)
    then_it_was_refused_for_the_copy(planted.at_promote.refused, planted.at_stage.copy, planted.at_stage.original)
    then_the_run_waits(planted.at_promote)


def test_with_the_copy_moved_away_the_same_run_commits(tmp_path_factory, engine):
    planted = the_planted_copy_world(tmp_path_factory, engine)
    then_the_same_run_committed(planted.at_promote)


def test_beside_an_unrelated_file_the_handoff_commits_with_no_warning(tmp_path_factory, engine):
    """The control: `notes.md` is no conflicted copy."""
    planted = the_planted_copy_world(tmp_path_factory, engine)
    then_it_committed_saying_nothing(planted.control.handoff, THIRD_ENTRY)


def test_beside_an_unrelated_file_the_file_stays_byte_for_byte_and_untracked(tmp_path_factory, engine):
    planted = the_planted_copy_world(tmp_path_factory, engine)
    then_the_unrelated_file_is_as_it_was(planted.control)
