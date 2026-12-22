"""What git is handed for a path, and a top read exactly as git prints it (T-194, T-195; the review of T-190,
findings A1, A2, A4, A5, B1, B3, C1, C4; the review of T-194's first build, B1–B3, A1, A2, C1–C9; measured first by
`.claude/local/session-arcs-phase3/tools/git-spelling-probe.sh` and `git-multipath-probe.sh`; ruled AB-D31).

Since T-190 a path is placed by IDENTITY, so `<top>/.CLAUDE` is known to be the project's own `.claude`. git matches a
pathspec by its LETTERS and names an untracked file by the letters the DISK lists, so no one spelling serves every
call. On a disk that ignores letter case the adapter therefore hands every PATHSPEC as `:(top,icase,literal)<path>`,
with `--no-literal-pathspecs` before the subcommand, the root as a plain `.` — and lists nothing for it; a read on a
REF's tree (no magic there) asks under the given spelling AND the one git's INDEX holds, in one process, listing the
index once per adapter and again after a switch. A disk that tells letter case apart is handed the path as given.

Every test asks GIT what was committed and what is left, not only the command's JSON. The kinds of test:

| what | where | the verdict |
|---|---|---|
| the WRITERS through a door — the root configured as `<top>/.CLAUDE`, the root with its parents re-spelled too, an arc named `ALPHA` (in-repo; under an external store too: handoffs, `st-harvest --arc`, `st-resume <arc>`, `bind`, `close`) | a case-insensitive disk | `then_the_door_ended_as_its_control`: answer by answer, commit by commit, BYTE FOR BYTE, the story told through the door is the story told in the true case — an arc's name is not masked: a command names an arc as its folder spells it (AB-D31 (4)); a name no folder answers to is quoted as typed |
| the ADAPTER alone: the twelve cells of the first probe, the multi-path probe's worlds (several paths in ONE call), an absent path, a deleted file, a folder git holds nothing of, a folder or a file held under two spellings, a name that is not UTF-8, the root, an inherited `GIT_LITERAL_PATHSPECS`, an external store's `.git` file, a rollback, a switch | a case-insensitive disk | what `git status` / `git diff --cached` / HEAD say afterwards |
| the COMMANDS on the multi-path worlds, on a ref that spells a folder as the register does, and the readers of ANOTHER ref (`st-resume <arc>`, the recent-sessions view, AB-D23's handoff refusal) | a case-insensitive disk | the answer, and git's HEAD and status |
| the COST: the `git ls-files` an adapter or a command starts | both kinds of disk | the list of git processes |
| the CONTROL: `.claude/x.md` and `.CLAUDE/x.md` are two files, and git is asked nothing more | pytest's own folder, where letter case tells files apart | the same, and the list of git processes |
| a PATH as git prints it: `--repo-root ..`, a top whose name ends in a space or a newline, a top that is not UTF-8, a clone's git data whose name ends in a space (where an external root's runs land; the store's git data `init` names) | pytest's own folder | where the commit, the pointer, the worktree, the run or the git data landed |

A STORY is one world and one sequence of commands (`the_schema_1_story`, `the_schema_2_story`): a dirty tracking file
(refused), a commit a hook rejects (rolled back), then the clean writers. What a story TELLS is, per step, each
command's answer (its run handle, its commit id and the world's own folder masked) and what git says next: HEAD's
subject and files, `git status` with its branch line. The true-case story is told ONCE per schema and kept
(`the_true_case_story`): three doors are compared with it.

**Letter case needs a case-INSENSITIVE filesystem** — the candidates are `test_project_identity.py`'s: the folders
`$ST_TEST_CASE_INSENSITIVE_DIRS` names, else pytest's own folder, then `/mnt/i/workspaces/tmp`. Each such test builds
in a folder of its own and REMOVES that one folder when it ends (T-193); with none, it SKIPS, naming what is missing.

**Executable-spec style, triaged per test:** the doors, the cells and the probe worlds are state -> verdict families
(builder nouns, ONE verdict each); a story that varies a sequence (a rollback, a switch, two handoffs, the tops, the
readers of another ref) narrates its `when_` and ends on one `then_` — its world, bespoke, opens with a `given_`
builder or with a builder noun (`a_repository_that_rejects_commits`, `an_external_world`; the style's rule 4); the
process counts are structural one-offs and say so. Self-contained — the mutation tool copies one test file plus
conftest.py — and every world is built inside the test body: a helper FAILS, it never ERRORS.

**A refusal's reason is read by its key phrase** (`UNCOMMITTED`, `MOVED_ON`, `DIFFERS_BY_CASE_ALONE`, …) in the
premises, where the claim is WHICH refusal it was: its words are pinned whole by the wording pins
(`test_wording_pins.py`, `test_wording_external.py`), and every door compares each answer whole with its control.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Tuple

import pytest

from sessiontracking.arcs.gitops import ArcGit, GitStepError
from sessiontracking.arcs.keys import scan_arcs
from sessiontracking.handoff import harvest
from sessiontracking.handoff.gitio import SubprocessGit
from sessiontracking.register import load_register
from sessiontracking.resume.arcref import ArcOnRef
from sessiontracking.roots import Roots

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the words of the world ---------------------------------------------------------------------------------

PROJECT, MAIN, SUB = "proj", "main", "sub"
ALPHA, ALPHA_KEY = "alpha", "ZA"
BETA, BETA_KEY, BETA_MOVED = "beta", "ZB", "beta-moved"
GAMMA, GAMMA_KEY = "gamma", "ZZ"
#: The tracking root's folder as git holds it in the stories, and the three spellings the probe hands git.
CLAUDE = ".claude"
SPELLINGS = (".claude", ".Claude", ".CLAUDE")
ROOT_KEY = "sessiontracking.root"
SCHEMA_1, SCHEMA_2 = "schema-1", "schema-2"
#: What a world's folder and its tracking root are called in a story told in two worlds.
A_WORLD, A_ROOT, A_RUN = "<world>", "<root>", "<run>"
#: The variable that names the case-insensitive candidates, and the folder tried last on the machine this was built on.
CANDIDATES_VAR = "ST_TEST_CASE_INSENSITIVE_DIRS"
DRVFS_SCRATCH = Path("/mnt/i/workspaces/tmp")
#: What a folder made on a case-insensitive filesystem is called — it holds letters, so it HAS another letter case.
CASE_PREFIX = "st-t194-case."
#: What a command's answer holds that differs from run to run.
VOLATILE = ("handle", "run_dir", "report_path", "commit")
A_HANDLE = re.compile(r"(?:handoff|session-\d+)-\d{8}-\d{6}-[0-9a-f]{6}")

# The answers' own words.
STAGE_OK, COMMITTED, FAILED, ARC_ERROR, KEY_ERROR = "stage_ok", "committed", "failed", "arc_error", "key_error"
UNCOMMITTED = "precondition: tracking files have uncommitted changes"


def refused_at_the_stage(repository: str, *shown: str) -> str:
    """The STAGE's refusal of uncommitted tracking files (T-227 (a), AB-D37 (3)), naming the repository that holds them
    and each as git names it there (4.2-5, mend 9 — C4)."""
    return (f"{UNCOMMITTED} in {repository}: {', '.join(shown)} — commit them there (or restore them), then stage "
            f"again. No tracking file was written; the payload is where it was.")
APPLY_FAILED = "apply/commit failed"
ROLLBACK_FAILED = "ROLLBACK FAILED"
MOVED_ON = "has moved on elsewhere"
DIFFERS_BY_CASE_ALONE = "nor differ by case alone"
HAND_EDIT = "a hand edit, not committed\n"
WORK = "work two"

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
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"
#: Two entries: the handoff adds a third and ROTATES the two older ones into `archive/` (it keeps one).
V1_LOG = ("# Session Log\n\n**Current Layer:** a layer\n**Current Session:** 2026-12-10 — Session 2: Second\n\n---\n\n"
          "## 2026-12-10 — Session 2: Second\n\n### Next\n- the second next\n\n"
          "## 2026-12-09 — Session 1: First\n\n### Next\n- the first next\n")
#: A file the archive already holds: a hand edit to it must refuse a handoff (the review's A1 (ii)).
ARCHIVED = "archive/old.md"
V1_FILES = {"handoff/registry.yaml": V1_REGISTRY, "session-log.md": V1_LOG, "session-context.md": CONTEXT,
            ARCHIVED: "an archived entry\n", ".gitignore": "local/\n"}
#: The files a schema-1 handoff commits, below the tracking root: the two it rotates out, then the two it edits.
ROTATED = ("archive/session-log-2026-12-09-s1-first.md", "archive/session-log-2026-12-10-s2-second.md")
V1_COMMITTED = [*(f"A\t{{root}}/{name}" for name in ROTATED), "M\t{root}/session-context.md", "M\t{root}/session-log.md"]


def v1_payload(title: str) -> str:
    return (f"---\nsession_title: {title}\ncurrent_layer: another layer\n---\n## role: log-entry\n\n"
            "### context\nresumed\n\n### what_was_done\n- worked\n\n### next\n- more\n\n"
            "## role: current-status\n\nnew status\n")


V2_REGISTRY = """\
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
TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 Foo\n<!-- /ref:backlog -->\n"
V2_FILES = {"handoff/registry.yaml": V2_REGISTRY, "context.md": CONTEXT, "tasks.md": TASKS,
            ".gitignore": "local/\n*.st-tmp\n"}
AMEND_PAYLOAD = f"---\n---\n## role: arc-backlog\n- [ ] {ALPHA_KEY}-2 a task\n"
#: An arc's summary: its status region and its last session (a resume.yaml the stories keep outside the project).
SUMMARY_STEPS = ('version: 1\nsteps:\n  - kind: region\n    role: arc-status\n    title: "-- arc status --"\n'
                 '    fallback: "(no arc status)"\n  - kind: log_next\n    role: arc-status\n'
                 '    title: "-- last session --"\n    fallback: "(no session yet)"\n')
RECENT_STEPS = 'version: 1\nsteps:\n  - kind: recent_sessions\n    title: "-- recent --"\n    fallback: "(none)"\n'
A_DATE = "2026-12-13"
#: A name no arc's folder answers to, in mixed letter case: every refusal quotes it AS TYPED.
NO_SUCH_ARC = "Nosuch"


def arc_payload(title: str, status_before: str = "") -> str:
    """A schema-2 handoff replacing the arc's status, whose text before it was ``status_before`` (a new arc's: none)."""
    base = hashlib.sha256(status_before.encode("utf-8")).hexdigest()[:16]   # what `st-resume --region` prints
    return (f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\n{title}.\n\n"
            f"### what_was_done\n- worked\n\n## role: arc-status base: {base}\n{title}\n")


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


@pytest.fixture(autouse=True)
def _the_adapter_runs_with_no_user_configuration(monkeypatch):
    """The adapter is called IN this process for the adapter tests: git gets an identity and no user configuration."""
    for name, value in _GIT_SETTINGS.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def engine(st_engine) -> Path:
    return st_engine


# ---- a case-insensitive folder, found at run time (as tests/test_project_identity.py) ---------------------------

def case_candidates(tmp_path: Path) -> list:
    """The folders tried for a case-insensitive filesystem, in order (see the module doc)."""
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
    pytest.skip(f"no case-insensitive filesystem among {[str(c) for c in case_candidates(tmp_path)]} "
                f"(set {CANDIDATES_VAR} to a folder on one): a spelling git does not hold cannot be handed to it")


@contextmanager
def a_case_insensitive_base(tmp_path: Path) -> Iterator[Path]:
    """A fresh folder where a name in another letter case is the same folder, for the body of a `with` — removed,
    with the worlds built in it, when the body ends, passed or failed (T-193). Only that one folder ever is."""
    with tempfile.TemporaryDirectory(prefix=CASE_PREFIX, dir=a_case_insensitive_folder(tmp_path)) as base:
        yield Path(base)


def a_folder_that_tells_letter_case_apart(tmp_path: Path) -> Path:
    """pytest's own folder, where `x` and `X` are two names — or a SKIP where they are one (the control's premise)."""
    (tmp_path / "probe").mkdir()
    if _same_entry(tmp_path / "probe", tmp_path / "PROBE"):
        pytest.skip(f"{tmp_path} ignores letter case: the control needs a filesystem that tells it apart")
    return tmp_path / "control"


# ---- git, and the world: wiring every noun below hides -----------------------------------------------------------

_GIT_SETTINGS = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
                 "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def _clean_environment() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    return {**env, **_GIT_SETTINGS}


def _git(cwd: Path, *args: str) -> str:
    """``git <args>`` in ``cwd``, which must succeed: its stdout without the last newline."""
    done = subprocess.run(["git", *args], cwd=cwd, env=_clean_environment(), capture_output=True, encoding="utf-8",
                          errors="surrogateescape")
    assert done.returncode == 0, f"git {' '.join(args)} failed in {cwd}: {done.stderr}"
    return done.stdout.rstrip("\n")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _respell(folder: Path, name: str) -> None:
    """Give ``folder`` the name ``name``, which differs from its own in letter case alone — through a third name:
    a case-insensitive disk refuses a rename onto "itself"."""
    if folder.name != name:
        through = folder.with_name(f"{folder.name}-through")
        os.rename(folder, through)
        os.rename(through, folder.with_name(name))


def _read_as(text: str, spelled: str, as_: str) -> str:
    """``text`` with ``spelled`` — in ANY letter case — written ``as_``."""
    return re.sub(re.escape(spelled), lambda _: as_, text, flags=re.IGNORECASE)


@dataclass(frozen=True)
class Door:
    """How a story names what it works on: the tracking root's VALUE in git config (``None``: not configured, the
    default root) and the name an EXISTING arc is called by."""
    root: Optional[Callable[["World"], str]]
    named: Callable[[str], str] = str


class World:
    """A scratch project (`work/<project>`, on `main`) and the environment its commands run in — `HOME` redirected
    into the world, the test's engine first on PATH. Its commands name the project by `--repo-root <top>`."""

    def __init__(self, base: Path, engine: Path, *, project: str = PROJECT, door: Door = Door(None)):
        self.base = base
        self.home = base / "home"
        self.home.mkdir(parents=True, exist_ok=True)
        self.env = {**_clean_environment(), "HOME": str(self.home),
                    "LOCALAPPDATA": str(self.home / "AppData" / "Local"),
                    "PATH": f"{engine}{os.pathsep}{os.environ['PATH']}"}
        self.top = base / "work" / project
        self.door = door
        self.payload = base / "payload.md"

    # -- git, and the commands --
    def run(self, *argv: str, cwd: Path = None) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd or self.top, env=self.env, capture_output=True, encoding="utf-8",
                              errors="surrogateescape")

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout.rstrip("\n")

    def answered(self, command: str, *args: str, cwd: Path = None, flag: str = None) -> dict:
        """``command --repo-root <the top, or flag> args``: its JSON answer with its exit code as ``rc`` — or, for
        a command that prints no JSON, ``rc``, ``out`` and ``err``."""
        done = self.run(command, "--repo-root", flag or str(self.top), *args, cwd=cwd)
        try:
            said = json.loads(done.stdout)
        except ValueError:
            said = {"out": done.stdout, "err": done.stderr}
        return {"rc": done.returncode, **said} if isinstance(said, dict) else {"rc": done.returncode, "out": said}

    def told(self, command: str, *args: str) -> str:
        """What ``command`` answered, as a story tells it: nothing that differs from run to run, and the world's own
        folder masked. An arc's name is NOT masked: a command names an arc as its folder spells it (AB-D31 (4))."""
        answer = {key: value for key, value in self.answered(command, *args).items() if key not in VOLATILE}
        return self.read(json.dumps(answer, sort_keys=True, ensure_ascii=False))

    def read(self, text: str) -> str:
        """``text`` as a story tells it (``told``)."""
        text = _read_as(_read_as(text, str(self.top / CLAUDE), A_ROOT), str(self.base), A_WORLD)
        return A_HANDLE.sub(A_RUN, text)

    def summary_of(self, arc: str) -> str:
        """`st-resume <arc>` with a fixed date and a resume.yaml kept OUTSIDE the project (`SUMMARY_STEPS`: the
        arc's status and its last session), as a story tells it — every date masked: an entry's heading carries the
        day it was written, and a control told before midnight is compared with a door told after it."""
        _write(self.base / "resume.yaml", SUMMARY_STEPS)
        said = self.told("st-resume", arc, "--date", A_DATE, "--config", str(self.base / "resume.yaml"))
        return re.sub(r"\d{4}-\d{2}-\d{2}", "<date>", said)

    def recent_sessions(self) -> str:
        """`st-resume` with no arc and a resume.yaml OUTSIDE the project holding the `recent_sessions` view alone
        (`RECENT_STEPS`), as a story tells it."""
        _write(self.base / "recent.yaml", RECENT_STEPS)
        return self.told("st-resume", "--date", A_DATE, "--config", str(self.base / "recent.yaml"))

    def hands_off(self, payload: str, *flags: str) -> List[str]:
        """`st-handoff --payload` with ``payload`` and ``flags``, then `--id <its handle>` when it staged: what
        each answered (``told``)."""
        _write(self.payload, payload)
        staged = self.answered("st-handoff", "--payload", str(self.payload), *flags)
        answers = [self.told_of(staged)]
        if staged.get("status") == STAGE_OK:
            answers.append(self.told("st-handoff", "--id", staged["handle"]))
        return answers

    def inits_a_store(self, store: Path) -> dict:
        """`st-tracking init --external <store>`, run IN the top with no flag: its JSON answer."""
        done = self.run("st-tracking", "init", "--external", str(store))
        return {"rc": done.returncode, **json.loads(done.stdout)}

    def told_of(self, answer: dict) -> str:
        kept = {key: value for key, value in answer.items() if key not in VOLATILE}
        return self.read(json.dumps(kept, sort_keys=True, ensure_ascii=False))

    # -- building --
    def new_project(self, files: dict, *, under: str = CLAUDE) -> "World":
        """The project on `main`, its ``files`` committed under ``under``; the root configured as the door says."""
        self.top.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "-b", MAIN)
        _write(self.top / "code.txt", "0\n")
        for rel, text in files.items():
            _write(self.top / under / rel, text)
        self.git("add", "code.txt", *([under] if files else []))
        self.git("commit", "-q", "-m", "init")
        if self.door.root is not None:
            self.git("config", "--local", ROOT_KEY, self.door.root(self))
        return self

    def rejects_commits(self, rejecting: bool) -> None:
        """A `pre-commit` hook that rejects every commit — or, rewritten, lets them through again."""
        hook = self.top / ".git" / "hooks" / "pre-commit"
        _write(hook, f"#!/bin/sh\nexit {1 if rejecting else 0}\n")
        hook.chmod(0o755)

    # -- what git says --
    def facts(self) -> dict:
        """What git says now: HEAD's subject, the files HEAD changed, and `git status` with its branch line — every
        name AS GIT SPELLS IT."""
        subject, _, files = self.git("show", "--name-status", "--format=%s", "HEAD").partition("\n")
        return {"subject": self.read(subject), "files": files.split(), "status":
                self.git("status", "--porcelain", "--branch", "--untracked-files=all").split("\n")}

    def subject(self) -> str:
        return self.git("log", "-1", "--format=%s")


# ---- the doors: builder nouns ---------------------------------------------------------------------------------------

def _the_root_in_its_true_case(world: World) -> str:
    return str(world.top / CLAUDE)


def _the_root_below_true_case_parents(world: World) -> str:
    return str(world.top / CLAUDE.upper())


def _the_root_and_its_parents_in_another_case(world: World) -> str:
    below = world.top.relative_to(world.base.parent) / CLAUDE
    return str(world.base.parent / str(below).upper())


#: The control: the root named by its absolute path as the disk and git spell it, every arc by its folder's name.
TRUE_CASE = Door(_the_root_in_its_true_case)
#: (a) `<top>/.CLAUDE`; (b) `<…>/<WORLD>/WORK/PROJ/.CLAUDE`; (c) the true root, an existing arc called `ALPHA`.
DOORS = {
    "root-below-true-case-parents": Door(_the_root_below_true_case_parents),
    "root-and-parents-in-another-case": Door(_the_root_and_its_parents_in_another_case),
    "arc-named-in-another-case": Door(_the_root_in_its_true_case, named=str.upper),
}
ROOT_DOORS = [name for name in DOORS if name.startswith("root-")]


# ---- the stories: one world, one sequence, told step by step ---------------------------------------------------

def _hand_edit(world: World, rel: str) -> None:
    with open(world.top / CLAUDE / rel, "a", encoding="utf-8") as file:
        file.write(HAND_EDIT)


def _undo_the_hand_edit(world: World, rel: str) -> None:
    world.git("checkout", "--", f"{CLAUDE}/{rel}")


def the_schema_1_story(world: World) -> dict:
    """A schema-1 project whose handoff ROTATES: a hand edit to an archived file (refused), a commit the hook
    rejects (rolled back), then the handoff."""
    world.new_project(V1_FILES)
    told = {}
    _hand_edit(world, ARCHIVED)
    told["a dirty archive"] = [world.hands_off(v1_payload("Dirty")), world.facts()]
    _undo_the_hand_edit(world, ARCHIVED)
    world.rejects_commits(True)
    told["a rejected commit"] = [world.hands_off(v1_payload("Rejected")), world.facts()]
    world.rejects_commits(False)
    told["a handoff"] = [world.hands_off(v1_payload("Third")), world.facts()]
    return told


def the_schema_2_story(world: World) -> dict:
    """A schema-2 project: `st-arc start`, an arc handoff on a dirty arc file (refused), one the hook rejects (rolled
    back), the handoff, its `--amend`, `st-harvest --arc`, the arc's summary (`st-resume <arc>`), then `adopt` of a
    second arc, its harvest (no handoff yet: a note naming the arc), `bind` and `close` of it, a `bind` of a name no
    folder answers to (refused, quoting the name as typed) — and a handoff for the second arc from the branch it left,
    which another ref has closed (refused, AB-D23)."""
    world.new_project(V2_FILES)
    alpha, beta = world.door.named(ALPHA), world.door.named(BETA)
    told = {}
    told["start"] = [[world.told("st-arc", "start", ALPHA, "--key", ALPHA_KEY, "--from", MAIN)], world.facts()]
    _hand_edit(world, f"arcs/{ALPHA}/context.md")
    told["a dirty arc file"] = [world.hands_off(arc_payload("Dirty"), "--arc", alpha), world.facts()]
    _undo_the_hand_edit(world, f"arcs/{ALPHA}/context.md")
    world.rejects_commits(True)
    told["a rejected commit"] = [world.hands_off(arc_payload("Rejected"), "--arc", alpha), world.facts()]
    world.rejects_commits(False)
    told["a handoff"] = [world.hands_off(arc_payload("First"), "--arc", alpha), world.facts()]
    told["an amend"] = [world.hands_off(AMEND_PAYLOAD, "--arc", alpha, "--amend"), world.facts()]
    _write(world.top / "code.txt", "1\n")
    world.git("commit", "-q", "-m", WORK, "--", "code.txt")
    told["the harvest"] = [[world.told("st-harvest", "--arc", alpha)], world.facts()]
    told["the summary"] = [[world.summary_of(alpha)], world.facts()]
    world.git("switch", "-q", "-c", BETA)
    told["adopt"] = [[world.told("st-arc", "adopt", BETA, "--key", BETA_KEY)], world.facts()]
    told["a harvest before any handoff"] = [[world.told("st-harvest", "--arc", beta)], world.facts()]
    world.git("switch", "-q", "-c", BETA_MOVED)
    told["bind"] = [[world.told("st-arc", "bind", beta)], world.facts()]
    told["close"] = [[world.told("st-arc", "close", beta)], world.facts()]
    told["an arc no folder holds"] = [[world.told("st-arc", "bind", NO_SUCH_ARC)], world.facts()]
    world.git("switch", "-q", BETA)
    told["a handoff for an arc closed on another ref"] = [world.hands_off(arc_payload("Left"), "--arc", beta),
                                                          world.facts()]
    return told


STORIES = {SCHEMA_1: the_schema_1_story, SCHEMA_2: the_schema_2_story}
#: The true-case story of each schema, told once (a failed telling is not kept).
_TOLD_IN_THE_TRUE_CASE: dict = {}


def the_story_through(door: Door, schema: str, base: Path, engine: Path) -> dict:
    """The story of ``schema`` told in a new world under ``base``, through ``door``."""
    world = World(Path(tempfile.mkdtemp(prefix="world.", dir=base)), engine, door=door)
    return STORIES[schema](world)


def the_true_case_story(schema: str, base: Path, engine: Path) -> dict:
    """The control: the story of ``schema`` told through ``TRUE_CASE`` — once for the whole file."""
    if schema not in _TOLD_IN_THE_TRUE_CASE:
        _TOLD_IN_THE_TRUE_CASE[schema] = the_story_through(TRUE_CASE, schema, base, engine)
    return _TOLD_IN_THE_TRUE_CASE[schema]


def then_the_door_ended_as_its_control(told: dict, control: dict) -> None:
    """THE verdict of a door: step by step, what was answered and what git says is what the true case gave."""
    differing = {step: {"door": told.get(step), "control": control.get(step)}
                 for step in list(control) + [step for step in told if step not in control]
                 if told.get(step) != control.get(step)}
    assert not differing, f"the door did not end as its true-case control, at {list(differing)}:\n" + "\n".join(
        f"  {step}\n    control: {both['control']}\n    door:    {both['door']}" for step, both in differing.items())


def _answers(step: list) -> list:
    return [json.loads(answer) for answer in step[0]]


def _files_under_the_root(names: list) -> list:
    return [name.format(root=CLAUDE) for name in names]


def then_it_is_the_schema_1_story_it_names(told: dict) -> None:
    """The control's premise: the dirty archive WAS refused and stayed dirty, the rejected commit WAS rolled back to
    a clean tree, and the handoff's ONE commit holds the two edited files and the two rotated ones."""
    dirty, rejected, clean = (_answers(told[step])[-1] for step in ("a dirty archive", "a rejected commit", "a handoff"))
    assert (dirty["status"], UNCOMMITTED in dirty["reason"]) == (FAILED, True), dirty
    assert f" M {CLAUDE}/{ARCHIVED}" in told["a dirty archive"][1]["status"], told["a dirty archive"][1]
    assert rejected["status"] == FAILED and APPLY_FAILED in rejected["reason"], rejected
    assert ROLLBACK_FAILED not in rejected["reason"] and told["a rejected commit"][1]["status"] == [f"## {MAIN}"]
    assert clean["status"] == COMMITTED, clean
    assert told["a handoff"][1]["files"] == " ".join(_files_under_the_root(V1_COMMITTED)).split()
    assert told["a handoff"][1]["status"] == [f"## {MAIN}"], told["a handoff"][1]


#: What each clean writer of the schema-2 story commits — HEAD's `--name-status`, whole — and the branch it leaves
#: checked out with nothing else in `git status` (read off the true-case control's run, 2026-12-14; contract 4.4).
SCAFFOLD = ("arc.yaml", "context.md", "tasks.md")
CLEAN_WRITERS = {
    "start": ([word for name in SCAFFOLD for word in ("A", f"{CLAUDE}/arcs/{ALPHA}/{name}")], ALPHA),
    "a handoff": (["M", f"{CLAUDE}/arcs/{ALPHA}/arc.yaml", "M", f"{CLAUDE}/arcs/{ALPHA}/context.md",
                   "A", f"{CLAUDE}/arcs/{ALPHA}/sessions/001-first.md"], ALPHA),
    "an amend": (["M", f"{CLAUDE}/arcs/{ALPHA}/tasks.md"], ALPHA),
    "adopt": ([word for name in SCAFFOLD for word in ("A", f"{CLAUDE}/arcs/{BETA}/{name}")], BETA),
    "bind": (["M", f"{CLAUDE}/arcs/{BETA}/arc.yaml"], BETA_MOVED),
    "close": (["M", f"{CLAUDE}/arcs/{BETA}/arc.yaml"], BETA_MOVED),
}


def then_it_is_the_schema_2_story_it_names(told: dict) -> None:
    """The control's premise, for the second story: refused, rolled back, each clean writer's ONE commit whole and a
    clean tree after it (as the schema-1 premise asks), harvested without the handoff's own commits, the second
    arc's harvest naming it, the name no folder holds quoted as typed, and the arc another ref closed refused."""
    last = {step: _answers(told[step])[-1] for step in told}
    assert last["a dirty arc file"]["status"] == FAILED and UNCOMMITTED in last["a dirty arc file"]["reason"]
    assert last["a rejected commit"]["status"] == FAILED and ROLLBACK_FAILED not in last["a rejected commit"]["reason"]
    assert told["a rejected commit"][1]["status"] == [f"## {ALPHA}"], told["a rejected commit"][1]
    committed = {step: (last[step]["status"], told[step][1]["files"], told[step][1]["status"]) for step in CLEAN_WRITERS}
    assert committed == {step: (COMMITTED, files, [f"## {branch}"]) for step, (files, branch) in CLEAN_WRITERS.items()}
    assert last["the harvest"]["out"] == f"{WORK}\n", last["the harvest"]
    assert f"arc '{BETA}' records no handoff yet" in last["a harvest before any handoff"]["err"]
    nosuch = last["an arc no folder holds"]
    assert (nosuch["status"], f"arc '{NO_SUCH_ARC}'" in nosuch["reason"], f"/{NO_SUCH_ARC}/" in nosuch["reason"]) == (
        ARC_ERROR, True, True), nosuch
    refused = last["a handoff for an arc closed on another ref"]
    assert refused["status"] == ARC_ERROR and MOVED_ON in refused["reason"], refused


PREMISES = {SCHEMA_1: then_it_is_the_schema_1_story_it_names, SCHEMA_2: then_it_is_the_schema_2_story_it_names}


def when_an_arc_is_made_under_a_name_that_differs_by_case_alone(base: Path, engine: Path) -> List[dict]:
    """In a schema-2 world where arc `alpha` exists: `st-arc start ALPHA`, then — on a new branch — `st-arc adopt
    ALPHA`. Both answers."""
    world = World(base / "taken", engine, door=TRUE_CASE).new_project(V2_FILES)
    assert world.answered("st-arc", "start", ALPHA, "--key", ALPHA_KEY, "--from", MAIN)["status"] == COMMITTED
    started = world.answered("st-arc", "start", ALPHA.upper(), "--key", GAMMA_KEY, "--from", MAIN)
    world.git("switch", "-q", "-c", GAMMA)
    return [started, world.answered("st-arc", "adopt", ALPHA.upper(), "--key", GAMMA_KEY)]


def then_each_is_refused_as_taken(answers: List[dict]) -> None:
    for answer in answers:
        assert (answer["status"], DIFFERS_BY_CASE_ALONE in answer["reason"]) == (KEY_ERROR, True), answer


# ---- the index and the disk disagree: a schema-1 handoff at the DEFAULT root -------------------------------------

def a_schema_1_world_committed_under(index: str, base: Path, engine: Path, *, on_disk_as: str) -> World:
    """A schema-1 project at the default root whose tracking folder git's index holds as ``index`` and the disk
    spells ``on_disk_as`` (re-cased after the commit, when they differ)."""
    world = World(base / "default", engine).new_project(V1_FILES, under=index)
    _respell(world.top / index, on_disk_as)
    return world


def then_the_handoff_committed_its_files_under(index: str, world: World) -> None:
    """THE verdict of a default-root handoff: it answers `committed`, its ONE commit holds the four files under the
    spelling git's index holds, and nothing is left."""
    answers = [json.loads(answer) for answer in world.hands_off(v1_payload("Third"))]
    facts = world.facts()
    expected = " ".join(name.format(root=index) for name in V1_COMMITTED).split()
    assert answers[-1]["status"] == COMMITTED, answers
    assert (facts["files"], facts["status"]) == (expected, [f"## {MAIN}"]), facts


# ---- the adapter alone: small repositories, and what git says afterwards ---------------------------------------

def a_repository(top: Path, files: dict) -> Path:
    """A repository at ``top`` on `main` with ``files`` (path from the top -> text) committed."""
    top.mkdir(parents=True)
    _git(top, "init", "-q", "-b", MAIN)
    for rel, text in files.items():
        _write(top / rel, text)
    _git(top, "add", *files)
    _git(top, "commit", "-q", "-m", "init")
    return top


def a_repository_whose_folder_was_committed_as(index: str, base: Path, *, on_disk_as: str) -> Path:
    """The probe's world: `<index>/context.md` committed, the folder then spelled ``on_disk_as`` on disk, the
    tracked file CHANGED and a `new.md` beside it — so a right answer is never silent."""
    top = a_repository(base / "cell", {f"{index}/context.md": "one\n"})
    _respell(top / index, on_disk_as)
    _write(top / on_disk_as / "context.md", "two\n")
    _write(top / on_disk_as / "new.md", "new\n")
    return top


def a_repository_whose_index_holds_a_name_that_is_not_utf_8(base: Path) -> Path:
    """The probe's world, folder `.claude` on disk and in the index, with one more COMMITTED name that is not UTF-8
    (put into the index by its bytes: this disk would refuse such a file) — then the tracked file changed and a
    `new.md` beside it."""
    top = a_repository(base / "cell", {f"{CLAUDE}/context.md": "one\n"})
    blob = _git(top, "hash-object", "-w", f"{CLAUDE}/context.md")
    _git(top, "update-index", "--add", "--cacheinfo", f"100644,{blob},{os.fsdecode(b'caf' + bytes([0xe9]) + b'.md')}")
    _git(top, "commit", "-q", "-m", "a name that is not UTF-8")
    _write(top / CLAUDE / "context.md", "two\n")
    _write(top / CLAUDE / "new.md", "new\n")
    return top


def staged(top: Path) -> list:
    """What the index holds that HEAD does not, as `git diff --cached --name-status` says it."""
    return [line.replace("\t", " ") for line in _git(top, "diff", "--cached", "--name-status").split("\n") if line]


def status(top: Path) -> list:
    return [line for line in _git(top, "status", "--porcelain", "--untracked-files=all").split("\n") if line]


def then_the_adapter_sees_and_stages_both_files(top: Path, given: str, *, held_as: str) -> None:
    """THE verdict of a cell: handed the folder as ``given``, a NEW adapter calls the changed file and the new one
    not clean, and `add` stages both under the spelling the index holds."""
    files = [top / given / "context.md", top / given / "new.md"]
    adapter = SubprocessGit(top)
    assert [adapter.is_clean([file]) for file in files] == [False, False], f"{given}: a dirty file was called clean"
    adapter.add(files)
    assert staged(top) == [f"M {held_as}/context.md", f"A {held_as}/new.md"], staged(top)


def a_repository_with_a_file_gone_from_disk(base: Path) -> Path:
    """`.claude/kept.md` and `.claude/gone.md` committed; `gone.md` then moved out of the repository."""
    top = a_repository(base / "gone", {f"{CLAUDE}/kept.md": "kept\n", f"{CLAUDE}/gone.md": "gone\n"})
    os.rename(top / CLAUDE / "gone.md", base / "moved-away.md")
    return top


def then_the_adapter_misses_the_file_and_brings_it_back(top: Path, given: Path) -> None:
    """Handed the file as ``given``, the adapter does not call it clean, and its `restore_head` puts it back."""
    adapter = SubprocessGit(top)
    assert not adapter.is_clean([given]), f"{given}: a file gone from disk was called clean"
    adapter.restore_head([given])
    assert (given.exists(), status(top)) == (True, []), status(top)


def then_git_is_handed(top: Path, given: str, *, as_: str) -> None:
    """THE spelling git's INDEX holds for the path ``given`` below ``top``, as the adapter answers it
    (``name_git_holds``) — what a read on a ref asks beside the given one, and what harvest compares."""
    assert SubprocessGit(top).name_git_holds(top / given) == as_


def a_repository_with_a_folder_git_holds_nothing_of(base: Path) -> Path:
    """`arcs/other.md` committed; a new `arcs/alpha/arc.yaml` beside it, of whose folder git holds nothing."""
    top = a_repository(base / "unheld", {"arcs/other.md": "x\n"})
    _write(top / "arcs" / ALPHA / "arc.yaml", "y\n")
    return top


def then_the_adapter_stages(top: Path, given: Path, *, as_: str) -> None:
    """`add` of ``given`` stages exactly one new file, under the spelling ``as_`` — the spelling a read on a ref
    asks beside the given one too (``name_git_holds``: the folder the index holds, then the disk's names)."""
    assert SubprocessGit(top).name_git_holds(given) == as_, SubprocessGit(top).name_git_holds(given)
    SubprocessGit(top).add([given])
    assert staged(top) == [f"A {as_}"], staged(top)


def a_repository_whose_index_holds_one_folder_twice(base: Path) -> Path:
    """What a commit made on Linux can leave: the index holds `.claude/a.md` and `.Claude/b.md`, and the disk ONE
    folder `.claude` with both files — each then changed."""
    top = a_repository(base / "twice", {f"{CLAUDE}/a.md": "a\n"})
    _write(top / CLAUDE / "b.md", "b\n")
    blob = _git(top, "hash-object", "-w", f"{CLAUDE}/b.md")
    _git(top, "update-index", "--add", "--cacheinfo", f"100644,{blob},.Claude/b.md")
    _git(top, "commit", "-q", "-m", "one folder, two spellings")
    for name in ("a.md", "b.md"):
        _write(top / CLAUDE / name, "changed\n")
    return top


def then_each_file_is_dirty_under_any_spelling_of_its_folder(top: Path) -> None:
    """Whatever the folder is called, neither `a.md`'s change nor `b.md`'s is missed."""
    called_clean = [f"{given}/{name}" for given in SPELLINGS for name in ("a.md", "b.md")
                    if SubprocessGit(top).is_clean([top / given / name])]
    assert called_clean == [], f"called clean though changed: {called_clean}"


def then_a_folder_named_in_any_spelling_covers_both_halves(top: Path) -> None:
    """A pathspec naming the FOLDER, in any spelling, reaches the files under both of the index's spellings —
    `add` of `.CLAUDE` stages `a.md` and `b.md` — while the index's own spelling of each half is kept for a read on
    a ref (``name_git_holds``)."""
    adapter = SubprocessGit(top)
    assert [adapter.name_git_holds(top / spelled) for spelled in SPELLINGS[:2]] == list(SPELLINGS[:2])
    adapter.add([top / CLAUDE.upper()])
    assert staged(top) == ["M .Claude/b.md", f"M {CLAUDE}/a.md"], staged(top)


def then_a_ref_read_finds_the_file_in_any_spelling(top: Path, given: str) -> None:
    """A read on HEAD's tree — which takes no letter-case magic — finds the tracked `context.md` handed as
    ``given``: it was asked under the spelling git's index holds too."""
    assert ArcGit(top).is_committed(top / given / "context.md"), f"{given}/context.md was not found in HEAD"


def when_one_adapter_checks_stages_then_reads_refs(top: Path, log: Path) -> Tuple[int, int]:
    """One adapter: a clean check of each of six paths in three spellings and an `add` of them all, then a read on
    HEAD's tree for each. How many `git ls-files` were started after the pathspec calls, and after the reads."""
    adapter = ArcGit(top)
    paths = [top / spelling / file for spelling in SPELLINGS for file in ("context.md", "new.md")]
    for path in paths:
        adapter.is_clean([path])
    adapter.add(paths)
    after_the_pathspec_calls = index_listings(log)
    for path in paths:
        adapter.is_committed(path)
    return after_the_pathspec_calls, index_listings(log)


def a_repository_that_rejects_commits(base: Path, files: dict) -> Path:
    top = a_repository(base / "rejecting", files)
    hook = top / ".git" / "hooks" / "pre-commit"
    _write(hook, "#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    return top


def when_a_new_file_is_staged_and_its_commit_rejected(top: Path, given: Path, *, on_disk_as: str) -> list:
    """`st-arc`'s own steps on a NEW file — written as ``on_disk_as``, handed to the adapter as ``given``: stage, a
    commit the hook rejects, and the undo, `unstage_new`. What was staged in between."""
    _write(top / on_disk_as, "new\n")
    adapter = ArcGit(top)
    adapter.stage([given])
    held = staged(top)
    with pytest.raises(GitStepError):
        adapter.commit_paths("rejected", [given])
    adapter.unstage_new([given])
    return held


def then_the_rollback_undid_what_was_staged(top: Path, held: list, *, as_: str) -> None:
    """The file WAS staged under ``as_`` — git's spelling of its folder — and the index holds nothing of it now."""
    assert held == [f"A {as_}"], f"staged in between: {held}"
    assert (staged(top), status(top)) == ([], [f"?? {as_}"]), (staged(top), status(top))


def a_repository_whose_branch_holds_the_folder_otherwise(base: Path) -> Path:
    """`main` holds `.claude/x.md`; the branch `other` holds the same file as `.Claude/x.md`. On `main`."""
    top = a_repository(base / "switching", {f"{CLAUDE}/x.md": "x\n"})
    _git(top, "switch", "-q", "-c", "other")
    _git(top, "mv", CLAUDE, "through")
    _git(top, "mv", "through", ".Claude")
    _git(top, "commit", "-q", "-m", "the folder in another letter case")
    _git(top, "switch", "-q", MAIN)
    return top


# ---- the git processes an adapter starts: a logging `git`, first on PATH -------------------------------------------

def a_logging_git(folder: Path, monkeypatch) -> Path:
    """A `git` that writes one line per process — its arguments — to the log this returns, then runs the real one;
    first on PATH for everything this process starts from now on."""
    log, shim = folder / "git-processes.log", folder / "logging-bin" / "git"
    _write(log, "")
    _write(shim, f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> '{log}'\nexec '{shutil.which('git')}' \"$@\"\n")
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim.parent}{os.pathsep}{os.environ['PATH']}")
    return log


#: What the adapter's listing of git's whole index is called in the log: no pathspec (``tracked`` names one).
INDEX_LISTING = "ls-files -z"


def index_listings(log: Path) -> int:
    """How many git processes logged so far listed git's WHOLE index."""
    return log.read_text(encoding="utf-8").splitlines().count(INDEX_LISTING)


def git_processes(log: Path) -> list:
    """The subcommand of every git process logged so far — its first word that is not an option — in order
    (`status`, `add`, `ls-files`, …)."""
    return [next(word for word in line.split() if not word.startswith("-"))
            for line in log.read_text(encoding="utf-8").splitlines() if line]


# ---- a top as git prints it ------------------------------------------------------------------------------------------

def an_external_world(base: Path, engine: Path) -> World:
    """A project whose tracking root is a usable external store (the real `st-tracking init --external`, a schema-2
    register committed there), and a `sub` folder in the project."""
    world = World(base, engine).new_project({})
    a_store_with_the_tracking_files(world, base / "ext" / "store")
    (world.top / SUB).mkdir()
    return world


def a_store_with_the_tracking_files(world: World, store: Path) -> Path:
    """`st-tracking init --external <store>` run in ``world``'s top (it must answer `created`), then the schema-2
    tracking files committed in the store."""
    assert world.inits_a_store(store)["status"] == "created"
    for rel, text in V2_FILES.items():
        _write(store / rel, text)
    world.git("add", *V2_FILES, cwd=store)
    world.git("commit", "-q", "-m", "tracking files", cwd=store)
    return store


#: A clone's separate git data whose folder name ends in a space (the review's A1).
GIT_DATA = "gitdata "


def a_project_whose_git_data_ends_in_a_space(base: Path, engine: Path) -> World:
    """A project made with `git init --separate-git-dir <base>/gitdata ` — its git data's folder name ends in a
    space, and the folder `<base>/gitdata` does not exist — with one commit."""
    world = World(base, engine)
    world.top.mkdir(parents=True)
    world.git("init", "-q", "-b", MAIN, "--separate-git-dir", str(base / GIT_DATA), str(world.top), cwd=base)
    _write(world.top / "code.txt", "0\n")
    world.git("add", "code.txt")
    world.git("commit", "-q", "-m", "init")
    return world


def the_store_git_data_of(world: World, store: Path) -> str:
    """The folder name of the git data `st-tracking init` gave ``store`` (it names it after the clone)."""
    return Path(world.git("rev-parse", "--absolute-git-dir", cwd=store)).name


def when_a_handoff_is_staged(world: World) -> dict:
    """A schema-2 handoff outside any arc, staged: its JSON answer."""
    _write(world.payload, shared_payload("One", "shared status\n"))
    return world.answered("st-handoff", "--payload", str(world.payload))


def when_an_arc_is_started_in_a_new_worktree_naming_the_top_as(flag: str, world: World) -> dict:
    """`st-arc --repo-root <flag> start gamma --key ZZ --worktree`, run from `sub`: its JSON answer."""
    return world.answered("st-arc", "start", GAMMA, "--key", GAMMA_KEY, "--from", MAIN, "--worktree",
                          cwd=world.top / SUB, flag=flag)


def then_the_worktree_is_the_sibling_of_the_top(world: World, answer: dict) -> None:
    sibling = world.top.parent / f"{PROJECT}-{GAMMA}"
    listed = [line[len("worktree "):] for line in world.git("worktree", "list", "--porcelain").split("\n")
              if line.startswith("worktree ")]
    assert answer.get("status") == COMMITTED, answer
    assert (answer["worktree"], str(sibling) in listed) == (str(sibling), True), (answer, listed)
    assert sorted(p.name for p in (world.top / SUB).iterdir()) == [], "something was made inside the project"


def given_two_projects_named_alike_but_for_a_trailing(white: str, base: Path, engine: Path) -> Tuple[World, World]:
    """`work/proj<white>` — its name ends in white space — and `work/proj` beside it: two schema-1 repositories. A
    SKIP, naming the name, where the filesystem refuses it."""
    spaced = World(base, engine, project=f"{PROJECT}{white}")
    try:
        spaced.top.mkdir(parents=True)
    except OSError as refused:
        pytest.skip(f"{base} takes no folder named {spaced.top.name!r} ({refused})")
    return spaced.new_project(V1_FILES), World(base, engine, project=PROJECT).new_project(V1_FILES)


def given_two_bare_projects_named_alike_but_for_a_trailing_space(base: Path, engine: Path) -> Tuple[World, World]:
    """The same two folders, `work/proj ` and `work/proj`, as repositories with NO tracking yet: what `init` takes."""
    return (World(base, engine, project=f"{PROJECT} ").new_project({}),
            World(base, engine, project=PROJECT).new_project({}))


def then_each_holds_its_own_handoff(spaced: World, neighbour: World, answers: List[dict]) -> None:
    assert [answer["status"] for answer in answers] == [COMMITTED, COMMITTED], answers
    assert (spaced.subject().endswith("Spaced"), neighbour.subject().endswith("Neighbour")) == (True, True), (
        spaced.subject(), neighbour.subject())


def when_each_is_handed_off(spaced: World, neighbour: World) -> List[dict]:
    """A handoff titled `Spaced` naming `proj `, then one titled `Neighbour` naming `proj`: each promote's answer."""
    return [json.loads(world.hands_off(v1_payload(title))[-1])
            for world, title in ((spaced, "Spaced"), (neighbour, "Neighbour"))]


def a_project_whose_tracking_root_is_outside_it(base: Path) -> Tuple[Roots, object]:
    """The roots of a project whose tracking root is a folder beside it, and the schema-2 register loaded there."""
    top = a_repository(base / "work" / PROJECT, {"code.txt": "0\n"})
    _write(base / "store" / "handoff" / "registry.yaml", V2_REGISTRY)
    roots = Roots(top, base / "store")
    return roots, load_register(roots.registry, schemas=(1, 2))


def the_pointer_of(world: World) -> str:
    """The clone's `sessiontracking.root` — `""` when it is not set."""
    return world.run("git", "config", "--local", "--get", ROOT_KEY).stdout.rstrip("\n")


def then_only_the_clone_it_ran_in_points_at(store: Path, ran_in: World, neighbour: World, answer: dict) -> None:
    assert answer.get("status") == "created", answer
    assert (the_pointer_of(ran_in), the_pointer_of(neighbour)) == (str(store), ""), (
        the_pointer_of(ran_in), the_pointer_of(neighbour))


#: What the four commands answered under a top that is not UTF-8 on the engine BEFORE T-190 (`a71e4de`), measured
#: 2026-12-13 by running `when_the_four_commands_name_it_by_the_flag` there: the answers this engine gives again.
#: (The handoff is the boundary, so the harvest after it lists nothing; one entry is left, so nothing rotates.)
AS_BEFORE_T_190 = {"region": (0, True), "handoff": (0, COMMITTED),
                   "subject": "chore(session-handoff): session 3 — Third", "harvest": (0, ""),
                   "rotate": (0, "session-log.md has 1 session entries (threshold: 1) — no rotation needed.\n")}


def then_they_ended_as_before_t_190(answers: dict) -> None:
    assert answers == AS_BEFORE_T_190, answers


def a_schema_1_world_whose_top_is_not_utf_8(base: Path, engine: Path) -> World:
    """A schema-1 project in a folder whose name holds a byte that is no UTF-8 — or a SKIP, naming the folder, where
    the filesystem refuses such a name."""
    world = World(base, engine, project=os.fsdecode(b"proj-\xff"))
    try:
        world.top.mkdir(parents=True)
    except OSError as refused:
        pytest.skip(f"{base} takes no folder name that is not UTF-8 ({refused}): this top cannot be made here")
    return world.new_project(V1_FILES)


def when_the_four_commands_name_it_by_the_flag(world: World) -> dict:
    """`st-resume --region`, `st-handoff` (staged and promoted), `st-harvest` and `st-rotate --dry-run`, each with
    `--repo-root <the top>`: per command, its exit code and its status or what it printed."""
    region = world.answered("st-resume", "--region", "current-status")
    promoted = json.loads(world.hands_off(v1_payload("Third"))[-1])
    harvest_, rotate = world.answered("st-harvest"), world.answered("st-rotate", "--dry-run")
    return {"region": (region["rc"], "shared status" in region.get("out", "")),
            "handoff": (promoted["rc"], promoted.get("status")), "subject": world.subject(),
            "harvest": (harvest_["rc"], harvest_.get("out")), "rotate": (rotate["rc"], rotate.get("out"))}


# ---- several paths in ONE call: the worlds of the multi-path probe (AB-D31) ------------------------------------------

#: The probe's worlds: the tracked files as git's INDEX spells them (the file outside the sessions folder first), the
#: sessions folder as the DISK spells it, and the folder a NEW file there is recorded under (the index's, else the
#: disk's — measured). The caller names the folder as the register does: in lower case.
MULTIPATH_WORLDS = {
    "W1": ((f"{CLAUDE}/context.md", f"{CLAUDE}/Sessions/001-one.md", f"{CLAUDE}/Sessions/LATEST"),
           f"{CLAUDE}/sessions", f"{CLAUDE}/Sessions"),
    "W2": ((f"{CLAUDE}/context.md", f"{CLAUDE}/sessions/001-one.md", f"{CLAUDE}/sessions/LATEST"),
           f"{CLAUDE}/Sessions", f"{CLAUDE}/sessions"),
    "W4": ((f"{CLAUDE}/context.md", f"{CLAUDE}/Sessions/001-one.md", f"{CLAUDE}/sessions/LATEST"),
           f"{CLAUDE}/sessions", f"{CLAUDE}/Sessions"),
    "W6": (("context.md", "Sessions/001-one.md", "Sessions/LATEST"), "sessions", "Sessions"),
    "W7": ((f"{CLAUDE}/context.md",), f"{CLAUDE}/sessions", f"{CLAUDE}/sessions"),
}
#: The probe's path sets: A names the files, B the folder.
FILES, FOLDER = "A-files", "B-folder"
NEW, STRAY = "002-two.md", "zz-stray.md"


@dataclass(frozen=True)
class MultiPath:
    """One probe world on disk: its top, the paths ONE call is handed (``handed``; the new files among them,
    ``new``; those a restore names, ``restored``), and what git must answer — the names its clean check lists
    (lower case), what `add` stages, what is
    left after both undos."""
    top: Path
    handed: List[Path]
    new: List[Path]
    restored: List[Path]
    seen: List[str]
    staged: List[str]
    left: List[str]


def _put_in_the_index(top: Path, on_disk: Path, as_: str) -> None:
    """``on_disk``'s content, staged under the name ``as_`` — whatever the disk calls it."""
    blob = _git(top, "hash-object", "-w", str(on_disk))
    _git(top, "update-index", "--add", "--cacheinfo", f"100644,{blob},{as_}")


def a_world_whose_index_and_disk_spell_the_folder_apart(name: str, path_set: str, base: Path) -> MultiPath:
    """The probe's world ``name``: its tracked files committed under the index's spellings, the sessions folder
    spelled on disk as the world says; then the file outside the folder and `LATEST` CHANGED, a new entry and a
    stray file in the folder. The paths of ``path_set``, as a caller hands them, and what git must say of them."""
    held, disk, lands = MULTIPATH_WORLDS[name]
    top = base / f"multipath-{name}-{path_set}"
    _git(base, "init", "-q", "-b", MAIN, str(top))
    for index_name in held:
        on_disk = top / (index_name if index_name == held[0] else f"{disk}/{index_name.rsplit('/', 1)[-1]}")
        _write(on_disk, f"{index_name}\n")
        _put_in_the_index(top, on_disk, index_name)
    _git(top, "commit", "-q", "-m", "init")
    _git(top, "update-index", "-q", "--refresh")
    for changed in (top / held[0], *([top / disk / "LATEST"] if len(held) > 1 else [])):
        _write(changed, "changed\n")
    for new in (NEW, STRAY):
        _write(top / disk / new, "new\n")
    return _what_git_must_say(top, held, disk, lands, path_set)


def _what_git_must_say(top: Path, held: tuple, disk: str, lands: str, path_set: str) -> MultiPath:
    given, latest = disk.lower(), [name for name in held if name.endswith("/LATEST")]
    new_names = [NEW, STRAY] if path_set == FOLDER else [NEW]
    handed = ([top / held[0], *(top / given / "LATEST" for _ in latest), top / given / NEW] if path_set == FILES
              else [top / held[0], top / given])
    seen = [held[0], *latest, *(f"{disk}/{name}" for name in new_names)]
    restored = [path for path in handed if path.name not in new_names]
    if path_set == FOLDER and not latest:   # git names an untracked FOLDER it holds nothing of, not its files —
        seen, restored = [held[0], f"{disk}/"], [top / held[0]]   # and a restore of it would name what git lacks
    staged_ = [f"M {held[0]}", *(f"M {name}" for name in latest), *(f"A {lands}/{name}" for name in new_names)]
    return MultiPath(top, handed, [top / given / name for name in new_names], restored,
                     sorted(name.lower() for name in seen), sorted(staged_),
                     sorted(f"?? {disk}/{name}" for name in (NEW, STRAY)))


class ListeningGit(ArcGit):
    """`ArcGit` that keeps what git printed for each call it ran through ``_run`` — the clean check's listing, read
    as git gave it to `is_clean`, whatever arguments the engine under test builds."""

    def __init__(self, top: Path):
        super().__init__(top)
        self.printed: List[str] = []

    def _run(self, args):
        done = super()._run(args)
        self.printed.append(done.stdout)
        return done


def what_the_clean_check_saw(top: Path, paths: List[Path]) -> Tuple[bool, List[str]]:
    """``is_clean(paths)`` of a new adapter, and the names git listed for that very call — in lower case, as each
    spelling may differ."""
    adapter = ListeningGit(top)
    clean = adapter.is_clean(paths)
    return clean, sorted(line[3:].lower() for line in adapter.printed[-1].split("\n") if line)


def head_files(top: Path) -> List[str]:
    """The files HEAD's commit changed, as `git show --name-status` names them."""
    shown = _git(top, "show", "--name-status", "--format=", "HEAD")
    return sorted(line.replace("\t", " ") for line in shown.split("\n") if line)


def then_one_call_sees_stages_and_commits_them_all(world: MultiPath) -> None:
    """THE verdict of a probe world: the clean check, handed every path in ONE call, is not clean because git listed
    each changed and new file; `add` stages them all under the spelling git's index records; a commit of the same
    paths commits exactly those, and nothing is left staged."""
    assert what_the_clean_check_saw(world.top, world.handed) == (False, world.seen)
    adapter = ArcGit(world.top)
    adapter.stage(world.handed)
    assert sorted(staged(world.top)) == world.staged, staged(world.top)
    adapter.commit_paths("all of them", world.handed)
    assert (head_files(world.top), staged(world.top)) == (world.staged, []), (head_files(world.top), staged(world.top))


def then_both_undos_leave_nothing_staged(world: MultiPath) -> None:
    """The other verdict of a probe world: after `add` of every path in ONE call, `unstage_new` of the new files and
    `restore_head` of the rest — each in ONE call — leave nothing staged and the new files untracked on disk."""
    adapter = ArcGit(world.top)
    adapter.stage(world.handed)
    assert sorted(staged(world.top)) == world.staged, staged(world.top)
    adapter.unstage_new(world.new)
    adapter.restore_head(world.restored)
    assert (staged(world.top), sorted(status(world.top))) == ([], world.left), (staged(world.top), status(world.top))


# ---- several paths in ONE call, through the commands (the review's SUBCS, SUBC, TWOSP and VB1) ---------------------

SESSIONS = "sessions"
SHARED_AMEND = "---\n---\n## role: backlog\n- [ ] T-9 added by an amend\n"


def shared_payload(title: str, status_before: str) -> str:
    """A schema-2 handoff outside any arc, replacing the shared status, whose text before it was ``status_before``."""
    base = hashlib.sha256(status_before.encode("utf-8")).hexdigest()[:16]
    return (f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\n{title}.\n\n"
            f"### what_was_done\n- worked\n\n### next\n- more\n\n## role: current-status base: {base}\n{title}\n")


def _recase_in_the_index(world: World, folder: Path, as_: str, *, cwd: Path) -> None:
    """git's index (and a commit) spells ``folder`` ``as_``; the disk keeps the folder's own name."""
    through = folder.with_name(f"{folder.name}-through")
    world.git("mv", str(folder), str(through), cwd=cwd)
    world.git("mv", str(through), str(folder.with_name(as_)), cwd=cwd)
    world.git("commit", "-q", "-m", "the sessions folder in another letter case", cwd=cwd)
    _respell(folder.with_name(as_), folder.name)


def a_world_whose_index_recased_the_sessions_folder(base: Path, engine: Path, *, where: str, disk: str,
                                                    stray: bool) -> Tuple[World, Path]:
    """A schema-2 world — in-repo, or under an external store — after one handoff: git's index then spells the
    sessions folder `Sessions` while the disk spells it ``disk``, with an untracked ``stray`` file in it or not.
    The world and the folder its tracking files are in."""
    world = an_external_world(base / where, engine) if where == "external" else World(
        base / where, engine).new_project(V2_FILES)
    tracking = base / where / "ext" / "store" if where == "external" else world.top / CLAUDE
    world.hands_off(shared_payload("One", "shared status\n"))
    _recase_in_the_index(world, tracking / SESSIONS, SESSIONS.capitalize(), cwd=tracking)
    _respell(tracking / SESSIONS, disk)
    if stray:
        _write(tracking / disk / STRAY, "stray\n")
    return world, tracking


def when_a_second_handoff_runs(world: World) -> dict:
    """The second handoff, staged and promoted: the last answer."""
    return json.loads(world.hands_off(shared_payload("Two", "One\n"))[-1])


def then_it_was_refused_and_nothing_moved(answer: dict, world: World, tracking: Path) -> None:
    """Refused by the STAGE as uncommitted changes, naming the repository and the stray as git names it there — the
    sessions folder spelled as the DISK spells it (4.2-5, mend 9: git's own name, which `git add` takes); the payload
    where it was, git's HEAD still the re-casing commit, the stray still untracked."""
    in_repo = tracking == world.top / CLAUDE
    repository, below = (world.top, f"{CLAUDE}/") if in_repo else (tracking, "")
    on_disk = next(entry.name for entry in tracking.iterdir() if entry.name.lower() == SESSIONS)
    assert (answer["rc"], answer["status"], answer.get("reason")) == (
        1, FAILED, refused_at_the_stage(str(repository).replace(str(world.base), A_WORLD),
                                        f"{below}{on_disk}/{STRAY}")), answer
    assert world.payload.is_file(), "the refused stage consumed its payload"
    assert world.git("log", "-1", "--format=%s", cwd=tracking) == "the sessions folder in another letter case"
    assert [line.lower().endswith(f"{SESSIONS}/{STRAY}") for line in status(tracking)] == [True], status(tracking)


def then_the_entry_is_in_the_commit(answer: dict, tracking: Path, below: str) -> None:
    """Committed: the new entry, `LATEST` and the shared status, under the spellings git's index holds — and
    nothing is left."""
    assert answer["status"] == COMMITTED, answer
    assert (head_files(tracking), status(tracking)) == (sorted(
        [f"A {below}Sessions/002-two.md", f"M {below}Sessions/LATEST", f"M {below}context.md"]), []), (
        head_files(tracking), status(tracking))


def a_schema_2_world_whose_index_holds_its_tasks_under_another_spelling(base: Path, engine: Path) -> World:
    """The review's TWOSP: git's index holds `.Claude/tasks.md` beside `.claude/context.md` (a commit made on
    Linux can leave that); the disk one folder `.claude`."""
    world = World(base / "twosp", engine).new_project(V2_FILES)
    blob = world.git("rev-parse", f":{CLAUDE}/tasks.md")
    world.git("rm", "-q", "--cached", f"{CLAUDE}/tasks.md")
    world.git("update-index", "--add", "--cacheinfo", f"100644,{blob},.Claude/tasks.md")
    world.git("commit", "-q", "-m", "two spellings")
    return world


def when_it_hands_off_and_amends(world: World) -> List[Tuple[dict, List[str], List[str]]]:
    """A handoff, then an amend that adds a task: per step, the last answer, HEAD's files and `git status`."""
    steps = []
    for payload, flags in ((shared_payload("One", "shared status\n"), ()), (SHARED_AMEND, ("--amend",))):
        answer = json.loads(world.hands_off(payload, *flags)[-1])
        steps.append((answer, head_files(world.top), status(world.top)))
    return steps


def then_each_committed_its_files_whole(steps: List[Tuple[dict, List[str], List[str]]]) -> None:
    """The handoff commits its entry under the folder spelling git's index holds (`.Claude`, by `tasks.md`), the
    amend commits the task file as git holds it, and nothing is left after either."""
    assert [(answer["status"], files, left) for answer, files, left in steps] == [
        (COMMITTED, ["A .Claude/sessions/001-one.md", "A .Claude/sessions/LATEST", f"M {CLAUDE}/context.md"], []),
        (COMMITTED, ["M .Claude/tasks.md"], [])], steps


# ---- a ref that holds the folder as the caller spells it, the checkout's index otherwise (the review's A2) ----------

def a_world_whose_branch_holds_an_arc_the_checkout_spells_otherwise(base: Path, engine: Path) -> World:
    """Arc `alpha` (key ZA) started on its branch, then arc `beta` (key ZB) on another; on `beta`, checked out,
    git's index renames the arcs folder `.claude/Arcs` (the disk follows). The register still says `arcs`."""
    world = World(base / "arcs-recased", engine).new_project(V2_FILES)
    for arc, key in ((ALPHA, ALPHA_KEY), (BETA, BETA_KEY)):
        assert world.answered("st-arc", "start", arc, "--key", key, "--from", MAIN)["status"] == COMMITTED
    arcs = world.top / CLAUDE / "arcs"
    world.git("mv", str(arcs), str(arcs.with_name("through")))
    world.git("mv", str(arcs.with_name("through")), str(arcs.with_name("Arcs")))
    world.git("commit", "-q", "-m", "the arcs folder in another letter case")
    return world


def then_the_arc_on_the_other_branch_is_seen_and_its_key_refused(world: World) -> None:
    """`scan_arcs`, asked for the register's `.claude/arcs`, sees `alpha` on its branch AND `beta` where it is;
    `st-arc start` of a third arc with alpha's key is refused, and git's branches and checkout did not move. A
    folder named as git holds it is asked under that one spelling, so `beta`'s folder is listed once."""
    adapter = SubprocessGit(world.top)
    assert adapter.subfolders([f"refs/heads/{BETA}"], world.top / CLAUDE / "Arcs") == [
        (f"refs/heads/{BETA}", f"{CLAUDE}/Arcs/{BETA}")]
    scan = scan_arcs(adapter, world.top / CLAUDE / "arcs", on_refs=True)
    assert sorted((record.name, record.meta.key) for record in scan.arcs) == [(ALPHA, ALPHA_KEY), (BETA, BETA_KEY)]
    branches = world.git("branch", "--format=%(refname:short)")
    answer = world.answered("st-arc", "start", GAMMA, "--key", ALPHA_KEY, "--from", BETA)
    assert answer["status"] == KEY_ERROR, answer
    assert (world.git("branch", "--format=%(refname:short)"), world.git("branch", "--show-current")) == (
        branches, BETA)


# ---- the readers of another ref, through the commands, in the review's A2 world (contract 4.5) -----------------------

#: The branches the A2 story makes: one that carries alpha's arc by hand and has merged `alpha` (`-s ours`), and one
#: cut from it that closes the arc there under the register's spelling `.claude/arcs`.
CARRIED, CLOSING = "carried", "closing"
#: An entry on alpha's branch that cannot be read (no frontmatter): its newest, so the summary and the view NAME it.
BROKEN_ENTRY = "002-broken.md"


def given_an_arc_on_its_branch_with_an_entry_the_checkout_spells_otherwise(base: Path, engine: Path) -> World:
    """The review's A2 world, with entries: arc `alpha` started on its branch, handed off once (`001-first.md`), and an
    unreadable `002-broken.md` committed there; then arc `beta` started on its own branch, checked out, whose index
    re-spells the arcs folder `.claude/Arcs`. `alpha`'s branch holds `.claude/arcs/alpha` — the register's spelling."""
    world = World(base / "refs", engine).new_project(V2_FILES)
    assert world.answered("st-arc", "start", ALPHA, "--key", ALPHA_KEY, "--from", MAIN)["status"] == COMMITTED
    assert json.loads(world.hands_off(arc_payload("First"), "--arc", ALPHA)[-1])["status"] == COMMITTED
    _write(world.top / CLAUDE / "arcs" / ALPHA / "sessions" / BROKEN_ENTRY, "no frontmatter here\n")
    world.git("add", f"{CLAUDE}/arcs/{ALPHA}/sessions/{BROKEN_ENTRY}")
    world.git("commit", "-q", "-m", "an entry that cannot be read")
    assert world.answered("st-arc", "start", BETA, "--key", BETA_KEY, "--from", MAIN)["status"] == COMMITTED
    _recase_in_the_index(world, world.top / CLAUDE / "arcs", "Arcs", cwd=world.top)
    return world


def _rewrite_the_record(world: World, folder: str, field: str, value: str) -> None:
    """Set ``field`` of alpha's `arc.yaml` under ``folder`` (as the index spells it) to ``value`` and stage it."""
    record = world.top / folder / ALPHA / "arc.yaml"
    text = re.sub(rf"(?m)^{field}: .*$", f"{field}: {value}", record.read_text(encoding="utf-8"))
    _write(record, text)
    world.git("add", f"{folder}/{ALPHA}/arc.yaml")


def when_the_arc_is_carried_to_a_branch_that_merged_its_own(world: World) -> None:
    """From the checkout, a branch `carried`: alpha's record and first entry checked out of `alpha`, re-spelled into
    `.claude/Arcs`, the record re-bound to `carried` by hand, all in ONE commit (its text never held alpha's record);
    then `alpha` merged with `-s ours` — alpha's commits are in `carried`'s history, its tree is not."""
    world.git("switch", "-q", "-c", CARRIED)
    files = [f"{CLAUDE}/arcs/{ALPHA}/{name}" for name in (*SCAFFOLD, "sessions/001-first.md")]
    world.git("checkout", ALPHA, "--", *files)
    world.git("mv", f"{CLAUDE}/arcs/{ALPHA}", f"{CLAUDE}/{ALPHA}-through")
    world.git("mv", f"{CLAUDE}/{ALPHA}-through", f"{CLAUDE}/Arcs/{ALPHA}")
    _rewrite_the_record(world, f"{CLAUDE}/Arcs", "branch", CARRIED)
    world.git("commit", "-q", "-m", "alpha's arc, carried by hand")
    world.git("merge", "-q", "-s", "ours", "--no-edit", ALPHA)


def when_another_branch_closes_it_under_the_registers_spelling(world: World) -> None:
    """From `carried`, a branch `closing` that re-spells the arcs folder back to `.claude/arcs` and closes the arc
    there by hand — a commit `carried` lacks; then `carried` checked out again."""
    world.git("switch", "-q", "-c", CLOSING)
    _recase_in_the_index(world, world.top / CLAUDE / "Arcs", "arcs", cwd=world.top)
    _rewrite_the_record(world, f"{CLAUDE}/arcs", "status", "closed")
    world.git("commit", "-q", "-m", "closed on another branch")
    world.git("switch", "-q", CARRIED)


def _printed(said: str) -> Tuple[int, str]:
    """A summary as a story tells it (``World.told``): its exit code and what it printed, every date masked."""
    answer = json.loads(said)
    return answer["rc"], re.sub(r"\d{4}-\d{2}-\d{2}", "<date>", answer["out"])


def _ended(said: List[str]) -> List[tuple]:
    """A handoff's answers (``World.hands_off``): per answer, its status, the entry it minted and its reason."""
    return [(answer["status"], answer.get("entry"), answer.get("reason")) for answer in map(json.loads, said)]


def the_refs_story(world: World) -> dict:
    """The A2 story: on `beta`, alpha's summary and the recent-sessions view (both read alpha's branch); on `carried`,
    a handoff for alpha (the branch that holds alpha's own record was merged), and HEAD's subject after it; then,
    after `closing` closed the arc, a second one (refused, AB-D23)."""
    told = {"the summary": _printed(world.summary_of(ALPHA)), "the recent sessions": _printed(world.recent_sessions())}
    when_the_arc_is_carried_to_a_branch_that_merged_its_own(world)
    told["a handoff where the other ref is merged"] = _ended(world.hands_off(arc_payload("Second", "First\n"),
                                                                             "--arc", ALPHA))
    told["HEAD after it"] = world.subject()
    when_another_branch_closes_it_under_the_registers_spelling(world)
    told["a handoff where another ref closed it"] = _ended(world.hands_off(arc_payload("Third", "Second\n"),
                                                                           "--arc", ALPHA))
    return told


#: What the A2 story tells — read off its run on this engine (2026-12-14), and what the engine before T-194 answers
#: at the readers this pins (section 4.5 of the contract).
_NOT_FETCHED = "(refs are read as they are; nothing was fetched.)"
_BROKEN_ON_ALPHA = f"refs/heads/{ALPHA}:{CLAUDE}/arcs/{ALPHA}/sessions/{BROKEN_ENTRY}"
_CANNOT_BE_READ = "cannot be read: no frontmatter: the first line must be ---"
THE_REFS_STORY = {
    "the summary": (0, (
        f"arc '{ALPHA}' ({ALPHA_KEY}): open, bound to branch '{ALPHA}' — this checkout is on '{BETA}'. A handoff for "
        f"the arc is refused here: switch to '{ALPHA}', or move the arc here with `st-arc bind {ALPHA}`.\n"
        f"! refs/heads/{ALPHA} holds 3 commits this branch lacks: bound here, the arc would leave them behind — merge "
        f"it first. (Refs are read as they are; nothing was fetched.)\n"
        f"(arc '{ALPHA}' is not in this checkout: read from refs/heads/{ALPHA}, as that ref is — nothing was "
        f"fetched)\n-- arc status --\nFirst\n-- last session --\n"
        f"(the newest entry, {_BROKEN_ON_ALPHA}, {_CANNOT_BE_READ})\n### Next\nFirst\n")),
    "the recent sessions": (0, f"-- recent --\n- <date> {ALPHA_KEY}#1 — First: First.\n"
                               f"! {_BROKEN_ON_ALPHA} {_CANNOT_BE_READ}\n"),
    "a handoff where the other ref is merged": [(STAGE_OK, None, ""), (COMMITTED, f"{ALPHA_KEY}#2", "")],
    "HEAD after it": f"chore(session-handoff): session {ALPHA_KEY}#2 — Second",
    "a handoff where another ref closed it": [(ARC_ERROR, None, (
        f"arc '{ALPHA}' has moved on elsewhere: refs/heads/{CLOSING} says it is closed, on branch '{CARRIED}' — a "
        f"change this branch's history lacks. A handoff here would mint the arc's next entry on a branch it has left. "
        f"Merge `{CLOSING}` into this branch first, then hand off from where the arc is; if the arc really continues "
        f"here, bind it here after that merge (`st-arc bind {ALPHA}`; a closed arc is first reopened, "
        f"`status: open`). If `{CLOSING}`'s work already landed here another way (a squash-merge, a rebase), it is a "
        f"leftover and merging it is the wrong remedy: deleting that branch clears this refusal. That is the user's "
        f"decision — ask them, and delete nothing without their confirmation. {_NOT_FETCHED}"))],
}


def then_each_reader_answered_as_before_t_194(told: dict) -> None:
    """Step by step, what the A2 story told is `THE_REFS_STORY`."""
    differing = {step: told.get(step) for step in THE_REFS_STORY if told.get(step) != THE_REFS_STORY[step]}
    assert not differing, f"these steps told otherwise: {differing}"


# ---- the root itself, an inherited GIT_LITERAL_PATHSPECS, an external store's adapter --------------------------------

def then_the_root_is_not_clean_and_add_stages_everything_below_it(top: Path) -> None:
    """Handed the root itself, the clean check sees the change and the new file below it, and `add` stages both."""
    adapter = SubprocessGit(top)
    assert (status(top) != [], adapter.is_clean([top])) == (True, False), status(top)
    adapter.add([top])
    assert staged(top) == [f"M {CLAUDE}/context.md", f"A {CLAUDE}/new.md"], staged(top)


def a_store_whose_git_data_lies_elsewhere(base: Path) -> Path:
    """An external store's shape: `git init --separate-git-dir`, so its `.git` is a FILE; `arcs/alpha/context.md`
    committed, then changed, and a `new.md` beside it."""
    store = base / "store"
    _git(base, "init", "-q", "-b", MAIN, "--separate-git-dir", str(base / "store-data"), str(store))
    _write(store / "arcs" / ALPHA / "context.md", "one\n")
    _git(store, "add", f"arcs/{ALPHA}/context.md")
    _git(store, "commit", "-q", "-m", "init")
    _write(store / "arcs" / ALPHA / "context.md", "two\n")
    _write(store / "arcs" / ALPHA / "new.md", "new\n")
    assert (store / ".git").is_file(), "the premise: an external store's .git is a file"
    return store


def an_arc_started_under_an_external_store(base: Path, engine: Path) -> Tuple[World, Path]:
    """An external-store world (`an_external_world`) with arc `alpha` started: the world and its store."""
    world = an_external_world(base, engine)
    assert world.answered("st-arc", "start", ALPHA, "--key", ALPHA_KEY, "--from", MAIN)["status"] == COMMITTED
    return world, base / "ext" / "store"


def the_store_says(world: World, store: Path) -> dict:
    """What the store's git says now: HEAD's subject, the files HEAD changed (sorted), and `git status`."""
    return {"subject": world.git("log", "-1", "--format=%s", cwd=store), "files": head_files(store),
            "left": status(store)}


def the_external_story(named: str, base: Path, engine: Path) -> dict:
    """In an external-store world (a new one under ``base``) with arc `alpha` started, every command naming the arc
    ``named``: an arc handoff on a dirty arc file (refused), the clean one, `st-harvest --arc`, the arc's summary,
    then — on a new project branch — `bind` and `close`. Per step, what was answered (as a story tells it) and what
    the store's git says after it."""
    world, store = an_arc_started_under_an_external_store(base, engine)
    told = {}
    with open(store / "arcs" / ALPHA / "context.md", "a", encoding="utf-8") as file:
        file.write(HAND_EDIT)
    told["a dirty arc file"] = [world.hands_off(arc_payload("Dirty"), "--arc", named), the_store_says(world, store)]
    world.git("checkout", "--", f"arcs/{ALPHA}/context.md", cwd=store)
    told["a handoff"] = [world.hands_off(arc_payload("First"), "--arc", named), the_store_says(world, store)]
    told["the harvest"] = [[world.told("st-harvest", "--arc", named)], the_store_says(world, store)]
    told["the summary"] = [[world.summary_of(named)], the_store_says(world, store)]
    world.git("switch", "-q", "-c", f"{ALPHA}-moved")
    for command in ("bind", "close"):
        told[command] = [[world.told("st-arc", command, named)], the_store_says(world, store)]
    return told


#: What the store's git says after each step of the external story told in the true case — read off the control's
#: run (2026-12-14); HEAD's files sorted.
THE_EXTERNAL_STORY = {
    "a dirty arc file": {"subject": f"chore(session-arc): start {ALPHA} ({ALPHA_KEY})",
                         "files": [f"A arcs/{ALPHA}/{name}" for name in SCAFFOLD],
                         "left": [f" M arcs/{ALPHA}/context.md"]},
    "a handoff": {"subject": f"chore(session-handoff): session {ALPHA_KEY}#1 — First",
                  "files": [f"A arcs/{ALPHA}/sessions/001-first.md", f"M arcs/{ALPHA}/context.md"], "left": []},
    "bind": {"subject": f"chore(session-arc): bind {ALPHA} ({ALPHA_KEY}) to {ALPHA}-moved",
             "files": [f"M arcs/{ALPHA}/arc.yaml"], "left": []},
    "close": {"subject": f"chore(session-arc): close {ALPHA} ({ALPHA_KEY})",
              "files": [f"M arcs/{ALPHA}/arc.yaml"], "left": []},
}


def then_it_is_the_external_story_it_names(told: dict) -> None:
    """The external control's premise: the dirty handoff refused by its STAGE (T-227 (a)), naming the arc's dirty file
    from the store, the clean one, `bind` and `close` each committed
    in the store as `THE_EXTERNAL_STORY` says, nothing left; the summary names the arc."""
    answers = {step: _answers(told[step])[-1] for step in told}
    assert (answers["a dirty arc file"]["status"], answers["a dirty arc file"]["reason"]) == (
        FAILED, refused_at_the_stage(f"{A_WORLD}/ext/store", f"arcs/{ALPHA}/context.md")), answers["a dirty arc file"]
    assert len(told["a dirty arc file"][0]) == 1, "the dirty handoff was staged: the stage asks no clean check"
    assert [answers[step]["status"] for step in ("a handoff", "bind", "close")] == [COMMITTED] * 3, answers
    assert {step: told[step][1] for step in THE_EXTERNAL_STORY} == THE_EXTERNAL_STORY
    assert answers["the summary"]["out"].startswith(f"arc '{ALPHA}' ({ALPHA_KEY})"), answers["the summary"]


# ---- the git processes a command starts ---------------------------------------------------------------------------

def when_st_arc_lists_then_starts_an_arc(world: World, log: Path) -> dict:
    """`st-arc list`, then `st-arc start alpha`: per command, how many `git ls-files` it started."""
    counts = {}
    for name, argv in (("list", ("list",)), ("start", ("start", ALPHA, "--key", ALPHA_KEY, "--from", MAIN))):
        _write(log, "")
        assert world.answered("st-arc", *argv)["rc"] == 0
        counts[name] = index_listings(log)
    return counts


@contextmanager
def a_base_on_a_disk_that(kind: str, tmp_path: Path) -> Iterator[Path]:
    """A fresh folder on a disk that ``ignores`` letter case (removed when the body ends) or ``tells`` it apart."""
    if kind == IGNORES:
        with a_case_insensitive_base(tmp_path) as base:
            yield base
    else:
        yield a_folder_that_tells_letter_case_apart(tmp_path)


IGNORES, TELLS = "ignores-letter-case", "tells-letter-case-apart"


# ---- a switch, and what a ref read asks after it -----------------------------------------------------------------

def when_the_adapter_moves_after_a_ref_read(top: Path, file: Path, *, by: str) -> ArcGit:
    """An adapter that has ALREADY read a ref's tree for ``file`` — a third spelling, `.CLAUDE/x.md`, found on
    `main` as its index holds it — moved to `other` by the step ``by``: `switch`, `switch_detached`, or a switch
    whose post-checkout hook exits 1 (it HAS happened: git moved the checkout, then the hook failed)."""
    adapter = ArcGit(top)
    assert adapter.is_committed(file), "the premise: main's HEAD holds the file as .claude/x.md"
    if by == SWITCH_WHOSE_HOOK_FAILS:
        _write(top / ".git" / "hooks" / "post-checkout", "#!/bin/sh\nexit 1\n")
        (top / ".git" / "hooks" / "post-checkout").chmod(0o755)
        with pytest.raises(GitStepError):
            adapter.switch("other")
    else:
        getattr(adapter, by)("other")
    assert _git(top, "ls-tree", "-r", "--name-only", "HEAD") == ".Claude/x.md", "the premise: HEAD moved to other"
    return adapter


SWITCH_WHOSE_HOOK_FAILS = "switch-whose-post-checkout-hook-fails"


def then_the_next_ref_read_asks_the_index_arrived_at(adapter: ArcGit, file: Path) -> None:
    """``file`` is found in the new HEAD's tree: the adapter asked git again what its index holds (`.Claude`)."""
    assert adapter.is_committed(file), "the adapter asked under the spelling the branch it LEFT holds"


# ---- one FILE the index holds under two spellings (AB-D31, measured X3): a characterization --------------------------

def a_repository_whose_index_holds_one_file_twice(base: Path) -> Path:
    """The index holds `.claude/x.md` AND `.claude/X.md` — two entries, ONE file on this disk — then changed."""
    top = a_repository(base / "one-file-twice", {f"{CLAUDE}/x.md": "x\n"})
    _put_in_the_index(top, top / CLAUDE / "x.md", f"{CLAUDE}/X.md")
    _git(top, "commit", "-q", "-m", "one file, two spellings")
    _write(top / CLAUDE / "x.md", "changed\n")
    return top


def then_status_lists_both_and_add_and_commit_take_one(top: Path) -> None:
    """As measured, left as it is: the clean check lists BOTH entries, `add` and a commit take one, and the file
    reads dirty after the commit — until its index is mended."""
    adapter, file = ArcGit(top), top / CLAUDE / "x.md"
    assert what_the_clean_check_saw(top, [file]) == (False, [f"{CLAUDE}/x.md", f"{CLAUDE}/x.md"])
    adapter.stage([file])
    assert staged(top) == [f"M {CLAUDE}/x.md"], staged(top)
    adapter.commit_paths("one of the two", [file])
    assert (head_files(top), status(top), adapter.is_clean([file])) == (
        [f"M {CLAUDE}/x.md"], [f" M {CLAUDE}/X.md"], False), (head_files(top), status(top))


# ---- the second review's pins (T-194's fix round, part 3): what no verdict above could see ---------------------------

#: A fourth arc's name: started with a key another arc holds, it must be refused.
DELTA = "delta"


def given_an_arc_whose_branch_holds_only_the_index_spelling(base: Path, engine: Path) -> World:
    """The review's A2 world (`a_world_whose_branch_holds_an_arc_the_checkout_spells_otherwise`, on `beta`, whose index
    spells the arcs folder `.claude/Arcs`), then arc `gamma` (key ZZ) started FROM `beta` — so its branch holds
    `.claude/Arcs/gamma/…` and nothing under the register's `arcs` — and `beta` checked out again: gamma's folder is
    in no working tree (the second review's E1 world)."""
    world = a_world_whose_branch_holds_an_arc_the_checkout_spells_otherwise(base, engine)
    assert world.answered("st-arc", "start", GAMMA, "--key", GAMMA_KEY, "--from", BETA)["status"] == COMMITTED
    world.git("switch", "-q", BETA)
    return world


def then_the_scan_sees_it_and_its_key_is_refused(world: World) -> None:
    """`scan_arcs`, asked for the register's `.claude/arcs`, sees `gamma` on its branch — read below the spelling
    THAT ref holds — beside `alpha` and `beta`; `st-arc start delta` with gamma's key is refused, naming gamma."""
    scan = scan_arcs(SubprocessGit(world.top), world.top / CLAUDE / "arcs", on_refs=True)
    assert sorted((record.name, record.meta.key) for record in scan.arcs) == [
        (ALPHA, ALPHA_KEY), (BETA, BETA_KEY), (GAMMA, GAMMA_KEY)], scan
    answer = world.answered("st-arc", "start", DELTA, "--key", GAMMA_KEY, "--from", MAIN)
    assert (answer["status"], f"arc '{GAMMA}'" in answer.get("reason", "")) == (KEY_ERROR, True), answer


def when_st_arc_lists_and_a_ref_lists_an_arcs_files(world: World, log: Path) -> dict:
    """In the A2 world, under the logging `git`: `st-arc list`, then `ArcOnRef.files_in` of alpha's folder on alpha's
    branch, in a NEW adapter. The git processes each started (their subcommands, in order), and the names read."""
    _write(log, "")
    assert world.answered("st-arc", "list", "--json")["rc"] == 0
    listed = git_processes(log)
    _write(log, "")
    names = ArcOnRef(SubprocessGit(world.top), f"refs/heads/{ALPHA}").files_in(world.top / CLAUDE / "arcs" / ALPHA)
    return {"st-arc list": listed, "files_in": (names, git_processes(log))}


def a_repository_whose_ref_holds_the_folder_under_both_spellings(base: Path) -> Path:
    """The checkout (`main`) holds `.claude/Arcs/s/0.md` alone, so its index spells the folder `.claude/Arcs`; the
    branch `both` — what a commit made on Linux can hold — `.claude/arcs/a1/1.md` and `.claude/Arcs/a2/2.md`, and
    ONE folder under both spellings: `.claude/arcs/x/` with `1.md`, `same.md` and `.claude/Arcs/x/` with `2.md`,
    `same.md` (the second review's E4 world, widened to `files_in`)."""
    top = a_repository(base / "both", {f"{CLAUDE}/Arcs/s/0.md": "0\n"})
    blob = _git(top, "hash-object", "-w", f"{CLAUDE}/Arcs/s/0.md")
    names = [f"{CLAUDE}/arcs/a1/1.md", f"{CLAUDE}/Arcs/a2/2.md", f"{CLAUDE}/arcs/x/1.md", f"{CLAUDE}/arcs/x/same.md",
             f"{CLAUDE}/Arcs/x/2.md", f"{CLAUDE}/Arcs/x/same.md"]
    _git(top, "branch", BOTH, _a_commit_holding(top, blob, names, index=base / "another-index"))
    return top


#: The branch of the E4 world that holds the arcs folder under both spellings.
BOTH = "both"


def _a_commit_holding(top: Path, blob: str, names: List[str], *, index: Path) -> str:
    """A commit (no parent) whose tree holds ``blob`` under each of ``names`` — built in the index file ``index``, so
    the checkout's own index is not touched."""
    env = {**_clean_environment(), "GIT_INDEX_FILE": str(index)}
    for name in names:
        done = subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"100644,{blob},{name}"], cwd=top,
                              env=env, capture_output=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
    tree = subprocess.run(["git", "write-tree"], cwd=top, env=env, capture_output=True, encoding="utf-8")
    assert tree.returncode == 0, tree.stderr
    return _git(top, "commit-tree", tree.stdout.strip(), "-m", "both spellings")


def then_the_ref_gives_the_folders_and_the_names_of_both(top: Path) -> None:
    """Asked for `.claude/arcs` on `both`, `subfolders` gives the folders under each spelling, each below the
    spelling the ref holds; asked for `.claude/arcs/x`, `files_in` gives the names under both, each once."""
    adapter, ref = SubprocessGit(top), f"refs/heads/{BOTH}"
    assert adapter.subfolders([ref], top / CLAUDE / "arcs") == [
        (ref, f"{CLAUDE}/arcs/a1"), (ref, f"{CLAUDE}/arcs/x"), (ref, f"{CLAUDE}/Arcs/a2"), (ref, f"{CLAUDE}/Arcs/x")]
    assert adapter.files_in([(ref, top / CLAUDE / "arcs" / "x")]) == [["1.md", "same.md", "2.md"]]


def what_a_rejected_commit_of_a_new_file_said(top: Path, given: Path) -> str:
    """`st-arc`'s own steps on a NEW file written and handed as ``given``: stage it, then a commit the hook rejects.
    The `GitStepError`'s message, whole, the top masked."""
    _write(given, "new\n")
    adapter = ArcGit(top)
    adapter.stage([given])
    with pytest.raises(GitStepError) as rejected:
        adapter.commit_paths("rejected", [given])
    return str(rejected.value).replace(str(top), A_WORLD)


#: What a rejected commit of `.CLAUDE/new.md` says (AB-D31 (6)): on a disk that ignores letter case, the arguments
#: git was really given; on one that tells it apart, what the engine before T-194 said (read off runs, 2026-12-14).
A_REJECTED_COMMIT_SAYS = {
    IGNORES: "`git --no-literal-pathspecs commit -q -m rejected -- :(top,icase,literal).CLAUDE/new.md` failed: "
             "exit status 1",
    TELLS: "`git commit -q -m rejected -- .CLAUDE/new.md` failed: exit status 1",
}


def when_an_arc_is_bound_then_closed(world: World, log: Path) -> dict:
    """`st-arc start alpha`, then — on a new branch — `st-arc bind alpha` and `st-arc close alpha`, under the logging
    `git`: per command, every git process it started, its arguments whole (the world's folder masked)."""
    assert world.answered("st-arc", "start", ALPHA, "--key", ALPHA_KEY, "--from", MAIN)["status"] == COMMITTED
    world.git("switch", "-q", "-c", f"{ALPHA}-moved")
    started = {}
    for command in ("bind", "close"):
        _write(log, "")
        assert world.answered("st-arc", command, ALPHA)["status"] == COMMITTED
        started[command] = [A_COMMIT_ID.sub(A_COMMIT, line.replace(str(world.base), A_WORLD))
                            for line in log.read_text(encoding="utf-8").split("\n") if line]
    return started


#: A commit id in a logged git process, and how a story writes it.
A_COMMIT_ID, A_COMMIT = re.compile(r"\b[0-9a-f]{40}\b"), "<commit>"
#: The git processes `st-arc bind` and `close` start on a disk that tells letter case apart — argument for argument
#: what the engine before T-194 starts there (read off its run, 2026-12-14, and this engine's: equal). AB-D31 (3).
BIND_AND_CLOSE_START = {
    "bind": ["rev-parse --show-toplevel", f"config --local --get {ROOT_KEY}", "symbolic-ref --quiet --short HEAD",
             "rev-parse --verify --quiet HEAD^{commit}", "cat-file --batch",
             f"status --porcelain -- {CLAUDE}/arcs/{ALPHA}/arc.yaml",
             "for-each-ref --format=%(refname)%00%(symref) refs/heads refs/remotes",
             f"rev-list --count HEAD..refs/heads/{ALPHA} --",
             "for-each-ref --format=%(refname)%00%(symref) refs/heads refs/remotes", "cat-file --batch",
             f"add -- {CLAUDE}/arcs/{ALPHA}/arc.yaml",
             f"commit -q -m chore(session-arc): bind {ALPHA} ({ALPHA_KEY}) to {ALPHA}-moved"
             f" -- {CLAUDE}/arcs/{ALPHA}/arc.yaml",
             "rev-parse --verify --quiet HEAD^{commit}"],
    "close": ["rev-parse --show-toplevel", f"config --local --get {ROOT_KEY}", "symbolic-ref --quiet --short HEAD",
              "cat-file --batch", f"status --porcelain -- {CLAUDE}/arcs/{ALPHA}/arc.yaml",
              "for-each-ref --format=%(refname)%00%(symref) refs/heads refs/remotes", "cat-file --batch",
              f"--literal-pathspecs log -1 --format=%H refs/heads/{ALPHA} -- {CLAUDE}/arcs/{ALPHA}/arc.yaml",
              f"merge-base --is-ancestor {A_COMMIT} HEAD", f"add -- {CLAUDE}/arcs/{ALPHA}/arc.yaml",
              f"commit -q -m chore(session-arc): close {ALPHA} ({ALPHA_KEY}) -- {CLAUDE}/arcs/{ALPHA}/arc.yaml",
              "rev-parse --verify --quiet HEAD^{commit}"],
}
#: The git processes of `st-arc list` in the A2 world, and of `ArcOnRef.files_in` of alpha's folder on alpha's
#: branch, with the names it read (read off a run, 2026-12-14): every read on a ref asks both spellings in ONE
#: process — the first `cat-file` is the scan's folders under both, the second the records found; ONE `ls-tree`.
A2_READS_IN_ONE_PROCESS = {
    "st-arc list": ["rev-parse", "config", "for-each-ref", "ls-files", "cat-file", "cat-file", "for-each-ref"],
    "files_in": (["arc.yaml", "context.md", "tasks.md"], ["ls-files", "ls-tree"]),
}


def given_an_arc_whose_status_file_is_gone(base: Path, engine: Path) -> World:
    """A schema-2 world with arc `alpha` started, and its `context.md` — the `arc-status` role's file — then moved
    out of the project: a fetch of that region is refused, quoting the file's path."""
    world = World(base / "gone-status", engine).new_project(V2_FILES)
    assert world.answered("st-arc", "start", ALPHA, "--key", ALPHA_KEY, "--from", MAIN)["status"] == COMMITTED
    os.rename(world.top / CLAUDE / "arcs" / ALPHA / "context.md", base / "moved-away.md")
    return world


def when_its_region_is_fetched_naming_it(world: World, named: str) -> Tuple[int, str]:
    """`st-resume --region arc-status --arc <named>`: its exit code and what it printed on stderr, as a story tells
    it (the tracking root masked — the arc's own folder is not)."""
    done = world.run("st-resume", "--repo-root", str(world.top), "--region", "arc-status", "--arc", named)
    return done.returncode, world.read(done.stderr)


#: The refusal of a fetch whose role file is gone — the arc quoted as its folder spells it (read off a run).
THE_FILE_IS_GONE = (2, f"st-resume: role 'arc-status' points at a file that does not exist: {A_ROOT}/arcs/{ALPHA}/"
                       "context.md\n")


def given_a_file_in_the_arcs_folder_named_like_an_arc(base: Path, engine: Path) -> World:
    """A schema-2 world whose arcs folder holds no arc — only a FILE named `Beta`."""
    world = World(base / "a-file", engine).new_project(V2_FILES)
    _write(world.top / CLAUDE / "arcs" / BETA.capitalize(), "not an arc\n")
    return world


def when_each_command_names_the_arc(world: World, arc: str) -> dict:
    """`st-arc bind`, `st-arc close`, `st-resume <arc>` and an arc handoff, each naming ``arc``: what each said, as a
    story tells it."""
    told = {command: world.told("st-arc", command, arc) for command in ("bind", "close")}
    told["resume"] = world.summary_of(arc)
    told["handoff"] = world.hands_off(arc_payload("One"), "--arc", arc)[-1]
    return told


def then_each_quotes_the_name_as_typed(told: dict, typed: str) -> None:
    """Every answer names the arc's path as typed — `…/arcs/<typed>/…` — and none the FILE's spelling."""
    renamed = {command: said for command, said in told.items()
               if f"/arcs/{typed}/" not in said or f"/arcs/{typed.capitalize()}/" in said}
    assert renamed == {}, renamed


# ---- 1. the writers, through a door -----------------------------------------------------------------------------

@pytest.mark.parametrize("door", ROOT_DOORS)
def test_the_schema_1_writers_end_as_their_true_case_control(tmp_path, engine, door):
    """A schema-1 handoff that rotates — on a dirty archive file, with a rejected commit, then clean — through a
    tracking root configured in another letter case ends exactly as with the root in its true case. Red on the
    engine before this change: the dirty archive passed, and the rotated files stayed out of the commit."""
    with a_case_insensitive_base(tmp_path) as base:
        control = the_true_case_story(SCHEMA_1, base, engine)
        told = the_story_through(DOORS[door], SCHEMA_1, base, engine)
        then_the_door_ended_as_its_control(told, control)


@pytest.mark.parametrize("door", DOORS)
def test_the_schema_2_writers_end_as_their_true_case_control(tmp_path, engine, door):
    """Every schema-2 writer — `st-arc start`, an arc handoff on a dirty arc file, one whose commit a hook rejects,
    the handoff, its amend, `st-harvest --arc`, `st-resume <arc>`, `adopt`, a harvest before any handoff, `bind`,
    `close`, a `bind` of a name no folder holds, and a handoff for an arc another ref closed — ends as its true-case
    control through each door, byte for byte: the root configured as `<top>/.CLAUDE`, the root with its parents
    re-spelled too, and an existing arc called `ALPHA` (no mask for the arc's name: every subject, answer and
    sentence names the folder, AB-D31 (4)). Red on the engine before T-194 through all three doors (git was handed
    the user's spelling, so files stayed out of commits and a dirty file passed); red on part 1 of this round through
    the arc-name door (its subjects and answers carried `ALPHA`, the review's B3)."""
    with a_case_insensitive_base(tmp_path) as base:
        control = the_true_case_story(SCHEMA_2, base, engine)
        told = the_story_through(DOORS[door], SCHEMA_2, base, engine)
        then_the_door_ended_as_its_control(told, control)


@pytest.mark.parametrize("schema", [SCHEMA_1, SCHEMA_2])
def test_the_true_case_story_is_the_story_it_names(tmp_path, engine, schema):
    """The control proves its own premise — the door tests only compare a door with this story, so this test says the
    story itself is the one it names: the dirty file WAS refused, the rejected commit WAS rolled back, each clean
    writer committed exactly its files and left a clean tree (schema 2 too since the review's C8, `CLEAN_WRITERS`),
    and (schema 2) a name no folder holds was quoted as typed and the arc another ref closed was refused. Green on
    the engine before this change: nothing here is re-spelled."""
    with a_case_insensitive_base(tmp_path) as base:
        told = the_true_case_story(schema, base, engine)
        PREMISES[schema](told)


def test_an_arc_is_not_made_under_a_name_that_differs_from_a_folder_by_case_alone(tmp_path, engine):
    """
    door (c) has an answer of its own for the two commands that MAKE an arc:
    `st-arc start ALPHA` and `st-arc adopt ALPHA`, where arc `alpha` exists,
    are refused (`key_error`, "nor differ by case alone") — they do not end as a true-case control, and that is right.
    A characterization: green on the engine before this change too.
    """
    with a_case_insensitive_base(tmp_path) as base:
        answers = when_an_arc_is_made_under_a_name_that_differs_by_case_alone(base, engine)
        then_each_is_refused_as_taken(answers)


# ---- 2. the index and the disk disagree --------------------------------------------------------------------------

@pytest.mark.parametrize("given", SPELLINGS)
@pytest.mark.parametrize("disk", SPELLINGS[:2])
@pytest.mark.parametrize("index", SPELLINGS[:2])
def test_a_dirty_file_is_seen_and_staged_whatever_the_folder_is_called(tmp_path, index, disk, given):
    """The twelve cells of the spelling probe's part 1, at the adapter. Whatever git's index calls the folder
    (`index`), whatever the disk calls it now (`disk`) and whatever the caller calls it (`given`), a changed tracked
    file and a new file are not "clean", and `add` stages both under the index's spelling — one path per call here;
    several in one call are the multi-path tests'. On the engine before this change only the four cells where
    `given` is the index's own spelling are green; the other eight are red (git, handed another spelling, is silent
    about the tracked file)."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_folder_was_committed_as(index, base, on_disk_as=disk)
        then_the_adapter_sees_and_stages_both_files(top, given, held_as=index)


@pytest.mark.parametrize("index", SPELLINGS[:2])
def test_a_default_root_handoff_commits_its_files_as_the_index_spells_them(tmp_path, engine, index):
    """End to end, a schema-1 handoff with a rotation at the DEFAULT root (`<top>/.claude`, by the engine's own
    spelling) in the two worlds where the disk says `.Claude`: the index holds `.claude` (right on the engine before
    this change, and it must stay right — handing git the DISK's spelling would break it) and the index holds
    `.Claude` (silent before this change: the handoff answered `committed` without its edited files)."""
    with a_case_insensitive_base(tmp_path) as base:
        world = a_schema_1_world_committed_under(index, base, engine, on_disk_as=SPELLINGS[1])
        then_the_handoff_committed_its_files_under(index, world)


# ---- 3. the adapter alone ----------------------------------------------------------------------------------------

def test_a_file_gone_from_disk_is_seen_under_its_folders_other_spelling(tmp_path):
    """A tracked file that is gone from disk has no file to compare by identity, but the FOLDER above it is in git's
    index: handed `.CLAUDE/gone.md` under the letter-case magic, git matches its own `.claude/gone.md`, so the
    clean check sees the deletion and the rollback restores the file. Red on the engine before this change (git,
    handed `.CLAUDE/gone.md` plain, was silent)."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_with_a_file_gone_from_disk(base)
        then_the_adapter_misses_the_file_and_brings_it_back(top, top / CLAUDE.upper() / "gone.md")


def test_a_part_that_is_not_on_disk_is_handed_as_given(tmp_path):
    """The INDEX's spelling of a path (``name_git_holds`` — what a read on a ref asks beside the given one, and
    what harvest compares): what is not on disk has no identity and no listing to take a spelling from, so that
    part keeps the spelling given, below a folder spelled as git holds it — a file gone from disk and named in
    another letter case (`.claude/GONE.md`) keeps it too, and a read on a ref under it finds nothing more. And git
    itself is asked (the review's C7): handed `.CLAUDE/Never.md`, which nothing holds, the clean check finds nothing;
    handed `.claude/GONE.md`, the letter-case magic matches the deleted `gone.md` and the clean check sees the
    deletion. Red on the engine before this change only because it has no such function."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_with_a_file_gone_from_disk(base)
        then_git_is_handed(top, f"{CLAUDE.upper()}/Never.md", as_=f"{CLAUDE}/Never.md")
        then_git_is_handed(top, f"{CLAUDE}/GONE.md", as_=f"{CLAUDE}/GONE.md")
        then_git_is_handed(top, "Nowhere/Deep/x.md", as_="Nowhere/Deep/x.md")
        clean = [SubprocessGit(top).is_clean([top / given]) for given in (f"{CLAUDE.upper()}/Never.md",
                                                                          f"{CLAUDE}/GONE.md")]
        assert clean == [True, False], clean


@pytest.mark.parametrize("given", [f"arcs/{ALPHA.upper()}", f"ARCS/{ALPHA}", f"ARCS/{ALPHA.upper()}"])
def test_a_file_in_a_folder_git_holds_nothing_of_is_staged_as_the_disk_spells_it(tmp_path, given):
    """Where git's index holds nothing of a folder, a plain `git add` records whatever spelling it is handed (the
    probe's part 2: `arcs/ALPHA/arc.yaml` for a folder `arcs/alpha`); under the letter-case magic it records the
    folder held above it as the index spells it and the rest as the DISK lists it (the multi-path probe's W7), so
    the new arc's files are committed under their folder's own name. Red on the engine before this change wherever
    the arc's folder is re-spelled; `[ARCS/alpha]` staged right there — git folds a folder its index holds
    (`core.ignorecase`) on `add`, and `alpha` is the disk's own spelling, so for the staging it is a control of the
    parent step (the review's C5) — but that engine had no index spelling to ask (``name_git_holds``), so it is red
    too."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_with_a_folder_git_holds_nothing_of(base)
        then_the_adapter_stages(top, top / given / "arc.yaml", as_=f"arcs/{ALPHA}/arc.yaml")


def test_one_folder_the_index_holds_twice_gives_each_file_its_own_spelling(tmp_path):
    """An index can hold ONE folder under two spellings — `.claude/a.md` and `.Claude/b.md`, as a commit made on
    Linux leaves it. Under the letter-case magic each FILE is seen whatever the caller calls its folder, and a
    pathspec naming the FOLDER, in any spelling, covers both halves (AB-D31; the first build of T-194 covered one,
    and pinned that limit here). The index's own spelling of each half is kept for a read on a ref. None of the
    five repositories has such an index. Red on the engine before this change."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_index_holds_one_folder_twice(base)
        then_each_file_is_dirty_under_any_spelling_of_its_folder(top)
        then_a_folder_named_in_any_spelling_covers_both_halves(top)


@pytest.mark.parametrize("given, as_", [(".CLAUDE/new.md", f"{CLAUDE}/new.md"),
                                        (f"{CLAUDE}/arcs/{ALPHA.upper()}/arc.yaml", f"{CLAUDE}/arcs/{ALPHA}/arc.yaml")],
                         ids=["a-folder-git-holds", "a-folder-git-holds-nothing-of"])
def test_a_rejected_commit_of_a_new_file_is_unstaged_under_the_spelling_it_was_staged(tmp_path, given, as_):
    """A rollback undoes exactly what was staged, with no memory of the spelling `add` used: `add` and the undo hand
    git the same letter-case magic — for a new file under a folder git holds (`.CLAUDE/new.md`, staged and unstaged
    as `.claude/new.md`) and for one under a folder git holds nothing of (`arcs/ALPHA/arc.yaml`, recorded as the
    disk spells it). Red on the engine before this change: the first was left staged, the second staged under the
    caller's spelling."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_that_rejects_commits(base, {f"{CLAUDE}/context.md": "one\n"})
        held = when_a_new_file_is_staged_and_its_commit_rejected(top, top / given, on_disk_as=as_)
        then_the_rollback_undid_what_was_staged(top, held, as_=as_)


@pytest.mark.parametrize("step", ["switch", "switch_detached", SWITCH_WHOSE_HOOK_FAILS])
def test_a_switch_forgets_what_the_index_held(tmp_path, step):
    """`ArcGit.switch` and `switch_detached` forget what git's index held BEFORE the step, so the next read on a ref
    lists it again: `main` holds `.claude/x.md`, `other` holds `.Claude/x.md`, and the caller names `.CLAUDE/x.md`
    — neither branch's spelling, so a stale listing answers wrong. The third case is the review's C4: a
    post-checkout hook that exits 1 makes a switch that HAS happened raise, and the forget still took place. Red on
    a drift that keeps the listing, or forgets it after the step (for the third case)."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_branch_holds_the_folder_otherwise(base)
        file = top / CLAUDE.upper() / "x.md"
        adapter = when_the_adapter_moves_after_a_ref_read(top, file, by=step)
        then_the_next_ref_read_asks_the_index_arrived_at(adapter, file)


def test_a_name_in_the_index_that_is_not_utf_8_does_not_stop_the_adapter(tmp_path):
    """git's index may hold a file name that is not UTF-8. The listing the adapter asks git for is decoded as
    `SubprocessGit.tracked` decodes its own (`surrogateescape`, the way `pathlib` spells such a name), so that one
    name does not turn every read on a ref into a `UnicodeDecodeError` — the listing is asked for a read on a ref
    only (AB-D31), so a read on HEAD's tree is what reaches it here. Red on the engine before this change for the
    other reason: it handed git `.CLAUDE`."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_index_holds_a_name_that_is_not_utf_8(base)
        then_a_ref_read_finds_the_file_in_any_spelling(top, CLAUDE.upper())
        then_the_adapter_sees_and_stages_both_files(top, CLAUDE.upper(), held_as=CLAUDE)


def test_git_lists_its_index_once_per_adapter_and_only_for_a_read_on_a_ref(tmp_path, monkeypatch):
    """A structural one-off, imperative on purpose (a count of processes has no story).

    One adapter, six paths in three spellings: clean checks and an `add` (pathspec calls, under the letter-case
    magic) start NO `git ls-files`; six reads on HEAD's tree after them start ONE — the index is listed only for a
    read on a ref, at most once per adapter (AB-D31, contract 4.4). Red on a drift that lists for a pathspec call,
    or for every read; red on the engine before this change, which never listed (0, 0); the first build of T-194
    listed at the first clean check."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_folder_was_committed_as(CLAUDE, base, on_disk_as=CLAUDE)
        log = a_logging_git(base, monkeypatch)
        listed = when_one_adapter_checks_stages_then_reads_refs(top, log)
        assert listed == (0, 1), listed


def test_an_adapter_handed_no_path_asks_git_nothing_about_spellings(tmp_path, monkeypatch):
    """A structural one-off, imperative on purpose.

    An empty input asks git nothing about spellings, even on a disk that ignores letter case:
    `tracked()` hands the path function an empty generator as a rule, and `st-resume` builds
    several adapters that never name a path. A control of the test above — green on the engine
    before this change too.
    """
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_folder_was_committed_as(CLAUDE, base, on_disk_as=CLAUDE)
        log = a_logging_git(base, monkeypatch)
        adapter = SubprocessGit(top)
        adapter.is_clean([])
        adapter.tracked([])
        assert index_listings(log) == 0, git_processes(log)


def test_harvest_asks_git_nothing_about_an_external_root(tmp_path, monkeypatch):
    """A structural one-off, imperative on purpose. Under an EXTERNAL tracking root no commit of the project's
    history can touch a tracking file: the filter harvest drops a handoff's own commits with answers "no" for every
    name, and starts no process to say so (before this change it asked git for the work tree's top — the review's
    C4 — though `roots.project` already is that top). Red on the engine before this change: one `rev-parse`."""
    roots, register = a_project_whose_tracking_root_is_outside_it(tmp_path)
    log = a_logging_git(tmp_path, monkeypatch)
    predicate = harvest.written_by_a_handoff(roots, register)
    assert (git_processes(log), predicate("context.md")) == ([], False)


# ---- 4. the control: a disk that tells letter case apart --------------------------------------------------------

def test_where_letter_case_tells_files_apart_two_spellings_stay_two_files_and_git_is_asked_nothing_more(tmp_path,
                                                                                                         monkeypatch):
    """A structural one-off, imperative on purpose — THE CONTROL of this file. On a disk that tells letter case apart,
    .claude/x.md and .CLAUDE/x.md are two files: each is handed to git as given, the change to one is not seen in the
    other, and the adapter starts no git process beyond its own three (no listing of the index). Green on the engine
    before this change: nothing may move here."""
    lower, upper = f"{CLAUDE}/x.md", f"{CLAUDE.upper()}/x.md"
    top = a_repository(a_folder_that_tells_letter_case_apart(tmp_path), {lower: "one\n", upper: "one\n"})
    _write(top / upper, "two\n")
    log = a_logging_git(tmp_path, monkeypatch)
    adapter = SubprocessGit(top)
    lower_clean = adapter.is_clean([top / lower])
    upper_clean = adapter.is_clean([top / upper])
    adapter.add([top / upper])
    asked = git_processes(log)
    assert (lower_clean, upper_clean) == (True, False) and staged(top) == [f"M {upper}"]
    assert asked == ["status", "status", "add"]


# ---- 5-7. a top as git prints it ---------------------------------------------------------------------------------

def test_a_top_named_by_dot_dot_gets_its_worktree_beside_it(tmp_path, engine):
    """`--repo-root ..` from `<top>/sub` names the top, and the top is then spelled as GIT prints it —
    `Path.absolute()` keeps the `..`, so the project's name was `..` and `st-arc start --worktree` made
    `<top>/sub/..-gamma` INSIDE the project (the review's C1). The worktree is `<top's parent>/proj-gamma`, as with
    `--repo-root <top>`. Red on the engine before this change."""
    world = an_external_world(tmp_path, engine)
    answer = when_an_arc_is_started_in_a_new_worktree_naming_the_top_as("..", world)
    then_the_worktree_is_the_sibling_of_the_top(world, answer)


@pytest.mark.parametrize("white", [" ", "\n"], ids=["space", "newline"])
def test_a_top_whose_name_ends_in_white_space_is_not_its_neighbour(tmp_path, engine, white):
    """git prints a top followed by ONE newline, and only that newline is removed: a folder named `proj ` (its name
    ends in a space) — or `proj` and a newline — is not `proj`. With a repository `proj` beside it, a handoff naming
    the first is committed there, and one naming `proj` in `proj`. Before T-195 `strip()` ate the space and the
    first handoff was committed INTO THE NEIGHBOUR (the review's A4); the newline case is the review's C1 — a drift
    to `rstrip("\\n")` eats the name's own newline too. Where the filesystem refuses such a name the case SKIPS,
    naming it (pytest's own folder takes both). Red on the engine before T-195 in both cases."""
    spaced, neighbour = given_two_projects_named_alike_but_for_a_trailing(white, tmp_path, engine)
    answers = when_each_is_handed_off(spaced, neighbour)
    then_each_holds_its_own_handoff(spaced, neighbour, answers)


def test_init_names_the_store_after_a_clone_whose_git_data_ends_in_a_space(tmp_path, engine):
    """`st-tracking init` names the store's git data after the clone, which it finds by asking git for the clone's
    common dir (`store/init.find_clone`): git prints that path followed by ONE newline, and only that newline is
    removed. A clone whose separate git data is the folder `gitdata ` (its name ends in a space) gives the store's
    git data `gitdata .git`, not `gitdata.git` (the review's A1, its second site). In pytest's own folder. Red on the
    engine before T-195 (`name: 'gitdata'`) and on a drift of `find_clone`'s common dir back to `strip()`."""
    world = a_project_whose_git_data_ends_in_a_space(tmp_path, engine)
    store = a_store_with_the_tracking_files(world, tmp_path / "ext" / "store")
    assert the_store_git_data_of(world, store) == f"{GIT_DATA}.git", the_store_git_data_of(world, store)


def test_a_run_under_an_external_root_lands_in_the_clones_git_data_whose_name_ends_in_a_space(tmp_path, engine):
    """Under an EXTERNAL tracking root a handoff's run directories live in the clone's git common dir,
    `<common dir>/session-tracking/handoff-runs/` (`roots.read_git_common_dir`), and git prints that dir followed by
    ONE newline: for a clone whose separate git data is `gitdata ` (its name ends in a space) a staged run lands
    under `gitdata /session-tracking/handoff-runs` (the review's A1, its first site). In pytest's own folder. Red on
    the engine before T-195 and on a drift of `read_git_common_dir` back to `strip()`: the run then lands in
    `gitdata/…`, a folder of no clone."""
    world = a_project_whose_git_data_ends_in_a_space(tmp_path, engine)
    a_store_with_the_tracking_files(world, tmp_path / "ext" / "store")
    answer = when_a_handoff_is_staged(world)
    runs = tmp_path / GIT_DATA / "session-tracking" / "handoff-runs"
    assert (answer["status"], Path(answer["run_dir"]).parent) == (STAGE_OK, runs), answer


def test_init_run_in_a_top_whose_name_ends_in_a_space_points_that_clone(tmp_path, engine):
    """st-tracking init finds its clone by asking git for the top, and reads that answer the same way:
    run in `proj `, it sets the pointer (`git config sessiontracking.root`) of `proj ` and leaves
    the neighbour `proj` alone. Before this change `find_clone` stripped the space and the NEIGHBOUR got
    the pointer. Red on the engine before this change."""
    spaced, neighbour = given_two_bare_projects_named_alike_but_for_a_trailing_space(tmp_path, engine)
    store = tmp_path / "ext" / "store"
    answer = spaced.inits_a_store(store)
    then_only_the_clone_it_ran_in_points_at(store, spaced, neighbour, answer)


def test_a_top_whose_name_is_not_utf_8_works_with_the_flag(tmp_path, engine):
    """A top whose folder name holds a byte that is no UTF-8 — a real folder, on a filesystem that takes one.
    git's answer is decoded with `surrogateescape`, as `pathlib` spells such a name, so with `--repo-root`
    the four commands that worked before T-190 work again: `st-resume --region` prints the region,
    `st-handoff` commits, `st-harvest` and `st-rotate --dry-run` end with exit code 0 — the answers kept
    in `AS_BEFORE_T_190`, measured on the engine before T-190. Red on the engine before this change: a
    `UnicodeDecodeError` traceback (the review's A5).

    Measured on `a71e4de` (2026-12-13, a scratch copy, this very sequence): `--region current-status` exit 0 and the
    region's text; the handoff `committed`, HEAD's subject `chore(session-handoff): session 3 — Third`; `st-harvest`
    exit 0 and nothing listed; `st-rotate --dry-run` exit 0, "session-log.md has 1 session entries (threshold: 1) —
    no rotation needed."."""
    world = a_schema_1_world_whose_top_is_not_utf_8(tmp_path, engine)
    answers = when_the_four_commands_name_it_by_the_flag(world)
    then_they_ended_as_before_t_190(answers)


# ---- several paths in ONE call ------------------------------------------------------------------------------------

@pytest.mark.parametrize("path_set", [FILES, FOLDER])
@pytest.mark.parametrize("name", list(MULTIPATH_WORLDS))
def test_one_call_naming_several_paths_sees_stages_and_commits_them_all(tmp_path, name, path_set):
    """In each world of the multi-path probe (W1, W2, W4, W6, W7) and for each path set (A-files, B-folder),
    ONE clean check, ONE add, and ONE commit handed every path see, stage, and commit every changed and new file.
    The world must be built on a case-insensitive disk. Git names an untracked file by the disk's letters and
    matches a pathspec by its own, so the spelling of the index misses the new file once a second path is in the
    call (the review's B1) — the letter-case magic reaches all of them; Red on the engine before this change
    wherever index and disk differ."""
    with a_case_insensitive_base(tmp_path) as base:
        world = a_world_whose_index_and_disk_spell_the_folder_apart(name, path_set, base)
        then_one_call_sees_stages_and_commits_them_all(world)


@pytest.mark.parametrize("path_set", [FILES, FOLDER])
@pytest.mark.parametrize("name", list(MULTIPATH_WORLDS))
def test_one_call_naming_several_paths_is_undone_whole(tmp_path, name, path_set):
    """In each world of the multi-path probe (W1, W2, W4, W6, W7) and for each path set (A-files, B-folder),
    after ONE `add` of every path, both undos a rollback uses — `unstage_new` of the new files and
    `restore_head` of the rest, each ONE call — leave nothing staged, and the new files untracked on disk.
    The undo needs no memory of the spelling `add` used: both calls hand git the same letter-case magic.
    Red on the engine before T-194 wherever index and disk differ (it handed the given spelling; W7 is green
    there); the first build of T-194 handed the index's, which the probe measured leaving the new file staged
    (`rm --cached` silent, `checkout` rc 1)."""
    with a_case_insensitive_base(tmp_path) as base:
        world = a_world_whose_index_and_disk_spell_the_folder_apart(name, path_set, base)
        then_both_undos_leave_nothing_staged(world)


@pytest.mark.parametrize("where, disk", [("in-repo", SESSIONS), ("in-repo", SESSIONS.capitalize()),
                                         ("external", SESSIONS)],
                         ids=["in-repo", "in-repo-control-disk-as-the-index", "external-store"])
def test_a_handoff_with_a_stray_in_the_recased_sessions_folder_is_refused_as_its_control(tmp_path, engine, where,
                                                                                         disk):
    """After one handoff git's index spells the sessions folder `Sessions` while the disk keeps `sessions`, and an
    untracked stray file lies in it: the next handoff is refused (uncommitted tracking files) and nothing moves —
    as its control, where the disk spells the folder as the index does, is refused. Since T-227 (a) (AB-D37 (3)) the
    STAGE refuses, naming `sessions/`, and the payload stays where it was. The review's SUBCS and SUBCSc,
    and the verifier's VB1 (the same world in an external store, where every folder lies below the pathspec's
    prefix). On the engine before T-194 the two re-cased cases were refused too (green) and the control committed,
    leaving `LATEST` modified (red); the first build of T-194 answered `committed` in the two re-cased cases, leaving
    the new entry untracked."""
    with a_case_insensitive_base(tmp_path) as base:
        world, tracking = a_world_whose_index_recased_the_sessions_folder(base, engine, where=where, disk=disk,
                                                                          stray=True)
        answer = when_a_second_handoff_runs(world)
        then_it_was_refused_and_nothing_moved(answer, world, tracking)


@pytest.mark.parametrize("where, below", [("in-repo", f"{CLAUDE}/"), ("external", "")],
                         ids=["in-repo", "external-store"])
def test_a_handoff_below_a_recased_sessions_folder_commits_its_new_entry(tmp_path, engine, where, below):
    """The review's SUBC: git's index spells the sessions folder `Sessions`, the disk keeps `sessions`, and nothing
    stray lies there. The next handoff commits its new entry, `LATEST` and the shared status, each as git's index
    records it, and leaves nothing — in-repo, and in an EXTERNAL store, where the store's own adapter hands git the
    paths (the second review's E6). Red on the engine before T-194 in both (`LATEST` left modified: answered
    `committed` without it) and on the first build of T-194 in-repo (the new entry left untracked)."""
    with a_case_insensitive_base(tmp_path) as base:
        world, tracking = a_world_whose_index_recased_the_sessions_folder(base, engine, where=where,
                                                                          disk=SESSIONS, stray=False)
        answer = when_a_second_handoff_runs(world)
        then_the_entry_is_in_the_commit(answer, tracking, below=below)


def test_an_index_holding_the_tasks_under_another_spelling_commits_each_handoff_whole(tmp_path, engine):
    """The review's TWOSP: git's index holds `.Claude/tasks.md` beside `.claude/context.md`, and the disk has one
    folder `.claude`. A handoff and then an amend each commit their files whole and leave nothing. Red on the
    engine before T-194 (`LATEST` left modified, the amend's rollback failed) and on the first build of T-194 (the
    new entry left untracked, the amend refused)."""
    with a_case_insensitive_base(tmp_path) as base:
        world = a_schema_2_world_whose_index_holds_its_tasks_under_another_spelling(base, engine)
        steps = when_it_hands_off_and_amends(world)
        then_each_committed_its_files_whole(steps)


def test_an_arc_on_a_branch_that_spells_the_folder_as_the_register_is_seen_and_its_key_refused(tmp_path, engine):
    """The review's A2: arc `alpha` lives on its own branch under `.claude/arcs` — the register's spelling — while
    the index of the branch checked out spells the folder `.claude/Arcs`. Asked under both spellings in one process,
    the scan still sees `alpha` on its branch, and `st-arc start` of a new arc with alpha's key is refused. Green on
    the engine before T-194, which asked under the given spelling; red on the first build of T-194 (asked under the
    index's spelling alone, the arc on `alpha` was lost and its key free again)."""
    with a_case_insensitive_base(tmp_path) as base:
        world = a_world_whose_branch_holds_an_arc_the_checkout_spells_otherwise(base, engine)
        then_the_arc_on_the_other_branch_is_seen_and_its_key_refused(world)


def test_the_readers_of_another_ref_answer_through_the_commands_as_before_t_194(tmp_path, engine):
    """Contract 4.5 — the readers of ANOTHER ref, pinned through the commands that use them, in the review's A2 world:
    alpha's own branch holds `.claude/arcs/alpha` (the register's spelling), the index checked out spells the folder
    `.claude/Arcs`. `st-resume alpha` reads the arc from its branch (record, status, and the newest entry it names as
    unreadable); the recent-sessions view lists alpha's entries from that branch; a handoff for alpha on a branch
    that merged alpha's own commits is committed; after another branch closed the arc under the register's spelling
    the next handoff is refused (AB-D23). Pinned: `ArcOnRef.read` / `name` / `files_in`, `SubprocessGit.files_in`,
    `arcviews._newest_on_refs`, `elsewhere.records_on_refs`, and the two `log`s on another ref (`last_commit_changing`,
    `file_states`) — each row of this test asks one of them under ONE spelling alone, the index's, and reddens it.
    On the engine before T-194, which asked under the given spelling, these readers answered the same — the summary
    and the view word for word, the first handoff `committed`, `ZA#2` (run 2026-12-14) — but the test is RED there for
    another reason: that commit left `arc.yaml` and `context.md` out (T-194's own defect, git handed `.claude/arcs`
    for an index holding `.claude/Arcs`), and the story stops at the next switch."""
    with a_case_insensitive_base(tmp_path) as base:
        world = given_an_arc_on_its_branch_with_an_entry_the_checkout_spells_otherwise(base, engine)
        told = the_refs_story(world)
        then_each_reader_answered_as_before_t_194(told)


def test_the_root_itself_is_handed_as_a_dot_and_sees_a_change_anywhere_below_it(tmp_path):
    """The root is handed to git as `.`, plain — measured: the letter-case magic followed by `.` lists NOTHING with
    exit 0, so a dirty file anywhere below the root would read clean. Handed the root, the clean check sees the
    change and the new file, and `add` stages both. Red on a drift that hands the root under the magic; green on
    the engine before this change, which handed `.` too."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_folder_was_committed_as(CLAUDE, base, on_disk_as=CLAUDE)
        then_the_root_is_not_clean_and_add_stages_everything_below_it(top)


def test_an_inherited_literal_pathspecs_setting_does_not_silence_a_changed_file(tmp_path, monkeypatch):
    """The engine passes an inherited `GIT_LITERAL_PATHSPECS=1` through to git, and with it git reads
    `:(top,icase,literal)…` as a literal name and is silent with exit 0; `--no-literal-pathspecs` before the
    subcommand restores the magic, so a changed file and a new one handed as `.CLAUDE/…` are still seen and staged.
    Red on a drift that drops `--no-literal-pathspecs`; red on the engine before this change too (it handed
    `.CLAUDE`, which git does not hold)."""
    monkeypatch.setenv("GIT_LITERAL_PATHSPECS", "1")
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_folder_was_committed_as(CLAUDE, base, on_disk_as=CLAUDE)
        then_the_adapter_sees_and_stages_both_files(top, CLAUDE.upper(), held_as=CLAUDE)


def test_an_external_stores_adapter_sees_and_stages_a_file_named_in_another_case(tmp_path):
    """The review's C2: whether a disk ignores letter case is asked by the identity of `<root>/.git` and
    `<root>/.GIT`, and an external store's `.git` is a FILE (`git init --separate-git-dir`). Its adapter, handed
    `ARCS/ALPHA/…`, calls a changed file and a new one not clean and stages both under `arcs/alpha`. Red on a drift
    that takes only a `.git` folder as the probe; red on the engine before this change (it handed `ARCS/ALPHA`)."""
    with a_case_insensitive_base(tmp_path) as base:
        store = a_store_whose_git_data_lies_elsewhere(base)
        then_the_adapter_sees_and_stages_both_files(store, f"ARCS/{ALPHA.upper()}", held_as=f"arcs/{ALPHA}")


def test_an_arc_named_in_another_case_under_an_external_store_ends_as_its_true_case_control(tmp_path, engine):
    """Door (c) of this file under an EXTERNAL store: an existing arc named in another letter case (`ALPHA`, its folder
    `alpha`) tells, command by command, the story its true-case name tells — a handoff on a dirty arc file, the clean
    one, `st-harvest --arc`, `st-resume <arc>`, `bind` and `close`; compared answer by answer and commit by commit,
    byte for byte, with no mask for the arc's name (AB-D31 (4)). Red on the engine before T-194 for the capitals
    (files left out, a dirty file passed); red on the first part of this round at the subjects and answers, which
    carried `ALPHA` as typed (the review's B3, the verifier's VB3)."""
    with a_case_insensitive_base(tmp_path) as base:
        control = the_external_story(ALPHA, base / "true-case", engine)
        told = the_external_story(ALPHA.upper(), base / "capitals", engine)
        then_it_is_the_external_story_it_names(control)
        then_the_door_ended_as_its_control(told, control)


def test_a_staging_transaction_and_its_undo_start_no_listing_of_the_index(tmp_path, monkeypatch):
    """A structural one-off, imperative on purpose (a count of processes has no story).

    The review's C3: the rollback is right whether or not the index is listed again in between (after `add` it
    already holds the staged spelling), so the rule shows only as a COST — pinned by counting across stage ->
    rejected commit -> undo: a pathspec call lists nothing. Red on a drift that lists the index for a pathspec
    call; red on the engine before T-194 for its rollback verdict (the new file was left staged); the first build
    of T-194 listed once here."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_that_rejects_commits(base, {f"{CLAUDE}/context.md": "one\n"})
        log = a_logging_git(base, monkeypatch)
        held = when_a_new_file_is_staged_and_its_commit_rejected(top, top / CLAUDE.upper() / "new.md",
                                                                 on_disk_as=f"{CLAUDE}/new.md")
        then_the_rollback_undid_what_was_staged(top, held, as_=f"{CLAUDE}/new.md")
        assert index_listings(log) == 0, git_processes(log)


@pytest.mark.parametrize("disk, listed", [(IGNORES, {"list": 1, "start": 2}), (TELLS, {"list": 0, "start": 0})],
                         ids=[IGNORES, TELLS])
def test_a_command_that_reads_refs_lists_the_index_once_per_adapter_and_again_after_a_switch(tmp_path, engine,
                                                                                             monkeypatch, disk,
                                                                                             listed):
    """A structural one-off, imperative on purpose (a count of processes has no story).

    AB-D31's cost (contract 4.4): on a disk that ignores letter case `git ls-files` is started only for a read on a
    ref — at most once per adapter, plus once after each switch: `st-arc list` reads refs once, `st-arc start` lists
    before its switch and again after it (it re-reads the arcs in the new checkout; the review's B2, ruled). On a
    disk that tells letter case apart, none. (`start`'s second listing is its NEW checkout's adapter's — the switch's
    forget is pinned by the switch test.) Red on a drift that lists for every path, or on any disk; green on the
    engine before T-194 on the second disk only (it never listed)."""
    with a_base_on_a_disk_that(disk, tmp_path) as base:
        log = a_logging_git(base, monkeypatch)
        world = World(base / "counted", engine).new_project(V2_FILES)
        counts = when_st_arc_lists_then_starts_an_arc(world, log)
        assert counts == listed, counts


def test_one_file_the_index_holds_under_two_spellings_reads_dirty_until_the_index_is_mended(tmp_path):
    """A characterization. Measured (AB-D31, X3, on git 2.34 and Git for Windows 2.55): when git's index holds ONE
    file under two spellings (`.claude/x.md` and `.claude/X.md`), the letter-case magic makes `status` list both
    entries while `add` and a commit take one, so the file reads dirty after the commit until its index is mended —
    left as it is, and said where the code decides it (`gitio.pathspec_for`). None of the five repositories holds a
    path twice. Red on the engine before this change, which handed `x.md` as given and listed one entry: a
    characterization of the new rule, not a defect it fixes."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_index_holds_one_file_twice(base)
        then_status_lists_both_and_add_and_commit_take_one(top)


# ---- 8. the second review's pins, and what part 3 of the fix round moved -----------------------------------------

def test_an_arc_whose_branch_holds_only_the_index_spelling_is_seen_and_its_key_refused(tmp_path, engine):
    """The second review's E1: a read on a ref names a folder it found under the spelling THAT ref holds, and
    `keys.scan_arcs` reads the record below that path — `gamma`'s branch holds `.claude/Arcs/gamma` alone, and the
    register says `arcs`. Red on a drift that names the found folder under the given spelling (the arc is lost and
    its key reused); red on the engine before T-194, where `st-arc start gamma --from beta` itself failed (git was
    handed `.claude/arcs/gamma/arc.yaml`, which the index does not hold)."""
    with a_case_insensitive_base(tmp_path) as base:
        world = given_an_arc_whose_branch_holds_only_the_index_spelling(base, engine)
        then_the_scan_sees_it_and_its_key_is_refused(world)


def test_a_read_on_a_ref_asks_both_spellings_in_one_git_process(tmp_path, engine, monkeypatch):
    """A structural one-off, imperative on purpose (a count of processes has no story).

    The second review's E3 — the two spellings of a ref read go to git in ONE `cat-file --batch` and ONE `ls-tree`,
    so the whole process list of `st-arc list` and of `ArcOnRef.files_in` is pinned, in the A2 world, where the two
    spellings differ (where they agree they are asked once, and a drift could not show). Red on a drift that asks
    the second spelling in a process of its own; red on the engine before T-194, which never listed the index."""
    with a_case_insensitive_base(tmp_path) as base:
        log = a_logging_git(base, monkeypatch)
        world = a_world_whose_branch_holds_an_arc_the_checkout_spells_otherwise(base, engine)
        started = when_st_arc_lists_and_a_ref_lists_an_arcs_files(world, log)
        assert started == A2_READS_IN_ONE_PROCESS, started


def test_a_ref_holding_the_folder_under_both_spellings_gives_the_folders_and_names_of_both(tmp_path):
    """The second review's E4, and its twin for `files_in`: a commit made on Linux can leave one folder under two
    spellings on a ref. Asked under the given spelling and the index's, a ref holding both gives what lies below
    each. Red on a drift that stops at the first spelling a ref holds (in `subfolders` or in `files_in`), and on
    one that names a file twice; red on the engine before T-194, which asked under the given spelling alone."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_ref_holds_the_folder_under_both_spellings(base)
        then_the_ref_gives_the_folders_and_the_names_of_both(top)


@pytest.mark.parametrize("disk", [IGNORES, TELLS], ids=[IGNORES, TELLS])
def test_a_failed_git_step_says_the_arguments_git_was_given(tmp_path, disk):
    """AB-D31 (6) — the message of a FAILED git step keeps echoing the arguments git was really given: on a disk
    that ignores letter case `--no-literal-pathspecs` and the letter-case magic, on one that tells it apart the
    message the engine before T-194 printed (the second review's E2; the message is compared whole). Red on a drift
    that prints the plain paths; on the engine before T-194 red for the first disk (git, handed `.CLAUDE/new.md`,
    did not match it) and green for the second."""
    with a_base_on_a_disk_that(disk, tmp_path) as base:
        top = a_repository_that_rejects_commits(base, {f"{CLAUDE}/context.md": "one\n"})
        said = what_a_rejected_commit_of_a_new_file_said(top, top / CLAUDE.upper() / "new.md")
        assert said == A_REJECTED_COMMIT_SAYS[disk], said


def test_bind_and_close_start_the_git_processes_of_the_engine_before_t_194(tmp_path, engine, monkeypatch):
    """A structural one-off, imperative on purpose (a count of processes has no story).

    AB-D31 (3) — on a disk that tells letter case apart nothing moves: the arc's name is looked up where the roots
    and the register are already in hand (`lifecycle.bind` / `close`), so the two commands start the very processes
    of the engine before T-194, argument for argument; part 2 of this round looked the name up in `arcs/cli` and
    started one `git config` more. Green on the engine before T-194: this IS its list."""
    base = a_folder_that_tells_letter_case_apart(tmp_path)
    log = a_logging_git(tmp_path, monkeypatch)
    world = World(base / "bound", engine).new_project(V2_FILES)
    started = when_an_arc_is_bound_then_closed(world, log)
    assert started == BIND_AND_CLOSE_START, started


def test_a_region_fetch_names_the_arc_as_its_folder_spells_it(tmp_path, engine):
    """Contract 4.2 of part 3: `st-resume --region <role> --arc ALPHA` takes the arc's name through the one function
    that spells it as its folder (`keys.arc_name_as_its_folder_spells`, asked in `region.fetch_region` once the
    register is loaded), so a refusal that quotes the arc's path says `alpha`, as the true case does; where nothing
    is refused the output was already equal. Red on a drift that keeps the name as typed, and on the engine before
    this change (it quoted `arcs/ALPHA/context.md`)."""
    with a_case_insensitive_base(tmp_path) as base:
        world = given_an_arc_whose_status_file_is_gone(base, engine)
        answers = [when_its_region_is_fetched_naming_it(world, named) for named in (ALPHA, ALPHA.upper())]
        assert answers == [THE_FILE_IS_GONE, THE_FILE_IS_GONE], answers


def test_a_file_in_the_arcs_folder_does_not_rename_the_arc_typed(tmp_path, engine):
    """Contract 4.3 of part 3 (the second review's D1) — an arc is named by its FOLDER: the function that spells a
    typed name as its folder takes the disk's name only for an entry that is a folder, so a FILE `Beta` leaves the
    typed `beta` as typed, and the "no such arc" refusals of `bind`, `close` and `st-resume` quote it as on the
    engine before T-194 (an arc handoff ends in a traceback on both engines, pre-existing: it names `beta`'s path
    too). Green on the engine before T-194; red on part 2 of this round and on a drift that takes any entry."""
    with a_case_insensitive_base(tmp_path) as base:
        world = given_a_file_in_the_arcs_folder_named_like_an_arc(base, engine)
        told = when_each_command_names_the_arc(world, BETA)
        then_each_quotes_the_name_as_typed(told, BETA)
