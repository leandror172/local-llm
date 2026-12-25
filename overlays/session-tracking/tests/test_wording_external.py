"""What the commands SAY where a project keeps its tracking files outside its repository (T-175, the wording
slice; the user's rulings of 2026-12-12, AB-D30).

Twelve sentences were written for tracking files INSIDE the repository. Under an external store the rule each
states mostly still holds, but the reason it printed was false there, or it named a handoff where another command
runs. Every sentence asserted here is the user's wording, spelled in THIS file — never read back from the engine:

| item   | who says it                               | under an external store                                      |
|--------|-------------------------------------------|--------------------------------------------------------------|
| 1      | the key refusals, `st-arc list`           | the note: no branch of the project was read                  |
| 2      | the same, and the JSON's `seen`           | the folder is printed as `tracking store`                    |
| 2b     | `st-resume`'s arcs view (added later)     | the same — in `test_wording_external_2b.py`, a file of its own |
| 3      | an `arc.yaml` that cannot be read         | fix the file and commit it in the store                      |
| 4      | `st-arc --help` (both layouts)            | `list`: every arc, and where it was seen                     |
| 5      | `st-arc close`, on the terminal           | bound to the branch; the commit is in the tracking store     |
| 6      | `bind` past an unmerged branch            | the arc would leave those commits behind                     |
| 7      | `close` off the arc's branch              | as every command that writes an arc does                     |
| 8–11   | the store check, under every command      | a commit would go there / cannot be used: it is … / git's words on one line / check out its branch first |
| 12     | `st-resume --region` over such a store    | the region is not printed: a handoff would be refused here — |
| E1, E2 | both layouts                              | a refusal leaves deleting a branch to the user               |

**The rule of the slice: in-repo, nothing moves** but the help line, E1 and E2. So every story of `st-arc` and of
the arcs view runs in BOTH layouts: the in-repo world is the control, where the same commands print today's
sentence, byte for byte. The store check has no in-repo form (an in-repo root is never asked); its control is the
usable store, whose region prints.

The world: a scratch project (`work/proj`, on `main`, no remote) and its tracking root — an external store made
by the REAL `st-tracking init --external` in a folder whose path has spaces, or, as the control, a folder INSIDE
the project (`work/proj/.tracking`, named by its absolute path). A schema-2 register, the shared files and a
resume.yaml holding the `arcs` step. `HOME` and `LOCALAPPDATA` are redirected into `tmp_path`; the real home's
`~/.local/share/session-tracking` is WATCHED, never cleaned. A broken store is made by MOVING a thing aside or
pointing at another folder, never by deleting. Every world is built inside the test body, never in a fixture:
the mutation tool reads FAILED lines only.

**Executable-spec style, triaged per test** (`docs/patterns/test-authoring-executable-spec.md`): the `st-arc`
stories vary a command sequence and read `given_… / when_… / then_…`; the stores a handoff refuses are a
state -> verdict family — builder nouns and ONE verdict, `every_command_says`; the fold of a text and the help
line are structural one-offs, imperative and marked. Three kinds of assertion and no fourth: what a JSON command
ANSWERED (`then_it_refused`, `then_it_answered`), what a command PRINTED (`then_it_printed`,
`then_the_terminal_was_told`), and how `st-resume` REFUSED (`then_st_resume_refused`). That a refusal changes
nothing is the sibling files' claim (`test_arc_external.py`, `test_resume_store_check.py`), not repeated here.
Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from sessiontracking import console
from sessiontracking.resume import cli as resume_cli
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
SHARED_STATUS = "shared status\n"
CONTEXT = f"# Context\n\n<!-- ref:current-status -->\n{SHARED_STATUS}<!-- /ref:current-status -->\n"
TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 Foo\n<!-- /ref:backlog -->\n"
RESUME_YAML = 'version: 1\nsteps:\n  - kind: arcs\n    title: "-- arcs --"\n    fallback: "(no open arc)"\n'
PAYLOAD = ("---\nsession_title: Outside any arc\n---\n## role: log-entry\n\n### summary\nOutside any arc.\n\n"
           "### what_was_done\n- worked\n")
PROJECT = "proj"
#: The two layouts every story runs in: the store outside the project, and the control inside it.
EXTERNAL, IN_REPO = "external", "in-repo"
LAYOUTS = [EXTERNAL, IN_REPO]
#: The project's branches: where it starts, the one an arc is moved to, the one of a linked work tree.
MAIN, NEXT, SIDE = "main", "next", "side"
#: The arc every story adopts — on a new branch of its own name — and its key; a second arc and its key.
ALPHA, KEY_A, BETA, KEY_B = "alpha", "ZA", "beta", "ZB"
#: An arc that is never made, a key nobody holds, and the folder of a record that cannot be read.
GAMMA, KEY_FREE, BROKEN = "gamma", "ZC", "broken"
#: What a record that is no mapping holds, and what the reader says of it — one line, the parser's words.
NOT_A_RECORD, WHY_IT_CANNOT_BE_READ = "not a mapping\n", "document is not a mapping"
#: A ref no repository here has.
NO_SUCH_REF = "no-such-ref"
#: A repository extension no git knows: named in a store's git data, git refuses the data on TWO lines.
AN_EXTENSION_NO_GIT_KNOWS = "extensions.stunknown"
#: The JSON statuses, and the exit status each comes with.
COMMITTED, OK, ERROR, KEY_ERROR, ARC_ERROR, BRANCH_ERROR = "committed", "ok", "error", "key_error", "arc_error", "branch_error"
EXIT_OF = {COMMITTED: 0, OK: 0, ERROR: 2, KEY_ERROR: 1, ARC_ERROR: 1, BRANCH_ERROR: 1}

# ==== the user's words (T-175-proposal.md, ruled 2026-12-12) — and today's, which the in-repo control keeps ====

# ---- items 1 and 2: the note of what was read, and the place an arc was seen ----
NO_BRANCH_WAS_READ = "No branch of the project holds tracking files under an external tracking root: none was read"
NOTHING_WAS_FETCHED = "refs are read as they are; nothing was fetched"
THE_NOTE = {EXTERNAL: NO_BRANCH_WAS_READ, IN_REPO: NOTHING_WAS_FETCHED}
#: Where arc `alpha` is seen from its own branch, and where a record that was never committed is.
ALPHA_SEEN = {EXTERNAL: ["tracking store"], IN_REPO: ["working tree", "refs/heads/alpha"]}
THE_FOLDER = {EXTERNAL: ["tracking store"], IN_REPO: ["working tree"]}
#: What the external sentences of `st-arc` must no longer say: the in-repo place, and the in-repo note.
THE_IN_REPO_WORDS = ("working tree", "nothing was fetched")
#: …by layout: in-repo those words ARE the sentence, so nothing is excluded there.
NO_LONGER_SAID = {EXTERNAL: THE_IN_REPO_WORDS, IN_REPO: ()}

A_KEY_ANOTHER_ARC_HOLDS = {
    EXTERNAL: "key 'ZA' is already the key of arc 'alpha' (tracking store) — a key is never reused, a closed arc's "
              "included (ARC-D13): two arcs would mint the same ids and handles. Choose another key. "
              f"({NO_BRANCH_WAS_READ}.)",
    IN_REPO: "key 'ZA' is already the key of arc 'alpha' (working tree, refs/heads/alpha) — a key is never reused, a "
             "closed arc's included (ARC-D13): two arcs would mint the same ids and handles. Choose another key. "
             f"({NOTHING_WAS_FETCHED}.)",
}
A_NAME_ANOTHER_ARC_HOLDS = {
    EXTERNAL: "arc name 'alpha' is already taken by the arc folder 'alpha' (tracking store) — the folder is an arc's "
              "only name, so two arcs cannot share one, nor differ by case alone (Windows and macOS would see one "
              "folder). Choose another name; an arc that continues is bound to this branch, not started again. "
              f"({NO_BRANCH_WAS_READ}.)",
    IN_REPO: "arc name 'alpha' is already taken by the arc folder 'alpha' (working tree, refs/heads/alpha) — the "
             "folder is an arc's only name, so two arcs cannot share one, nor differ by case alone (Windows and macOS "
             "would see one folder). Choose another name; an arc that continues is bound to this branch, not started "
             f"again. ({NOTHING_WAS_FETCHED}.)",
}
# ---- item 3, and E2 in-repo: an `arc.yaml` that cannot be read; `.format(file=…)` it ----
A_RECORD_THAT_CANNOT_BE_READ = {
    EXTERNAL: "{file} (tracking store) cannot be read: document is not a mapping — it cannot be shown NOT to hold "
              "key 'ZC'. Fix the file and commit it in the store, then try again. "
              f"({NO_BRANCH_WAS_READ}.)",
    IN_REPO: "{file} (working tree) cannot be read: document is not a mapping — it cannot be shown NOT to hold key "
             "'ZC'. Fix or remove it there (a stale branch is the user's to delete — ask them; a remote-tracking ref "
             f"changes only when fetched), then try again. ({NOTHING_WAS_FETCHED}.)",
}
#: What neither layout may still say: a refusal never tells its reader that a branch can be deleted.
A_BRANCH_CAN_BE_DELETED = ("a stale branch can be deleted", "or delete it")
#: …and what this refusal no longer says, by layout: under a store no branch and no remote-tracking ref is involved.
A_RECORD_NO_LONGER_SAYS = {EXTERNAL: (*THE_IN_REPO_WORDS, *A_BRANCH_CAN_BE_DELETED, "remote-tracking"),
                           IN_REPO: A_BRANCH_CAN_BE_DELETED}
# ---- `st-arc list`: the table of arc `alpha` and the record that cannot be read; `.format(file=…)` line 3 ----
THE_TABLE = {
    EXTERNAL: ["KEY  NAME   TITLE  STATUS  BRANCH  LOCAL  SEEN",
               "ZA   alpha  alpha  open    alpha   yes    tracking store",
               "! broken: {file} cannot be read (tracking store): document is not a mapping",
               f"({NO_BRANCH_WAS_READ}.)"],
    IN_REPO: ["KEY  NAME   TITLE  STATUS  BRANCH  LOCAL  SEEN",
              "ZA   alpha  alpha  open    alpha   yes    working tree, refs/heads/alpha",
              "! broken: {file} cannot be read (working tree): document is not a mapping",
              f"({NOTHING_WAS_FETCHED}.)"],
}
# ---- item 4: the help line of `list`, in both layouts ----
LIST_HELP = "    list                every arc, and where it was seen"
THE_OLD_LIST_HELP = "every arc on every ref"
# ---- item 5: `close`, the terminal's first line; `.format(commit=…)` it with the commit's first twelve digits ----
CLOSED = {
    EXTERNAL: "closed arc 'alpha' (ZA), bound to branch 'alpha' — commit {commit} in the tracking store",
    IN_REPO: "closed arc 'alpha' (ZA) on branch 'alpha' — commit {commit}",
}
#: The keys of the JSON a writing subcommand answers when it commits — `close` has its own.
KEYS_OF_A_COMMIT = {"status", "arc", "key", "branch", "commit", "worktree", "warnings", "next", "reason"}
KEYS_OF_A_CLOSE = {"status", "arc", "key", "branch", "commit", "moved", "regions", "warnings", "next"}
# ---- item 6, and E1 in both layouts: `bind` while the arc's old branch holds a commit this one lacks ----
ASK_BEFORE_DELETING = ("if its work landed another way, such as a squash, the branch is a leftover — ask the user "
                       "before deleting it")
BOUND_PAST_AN_UNMERGED_BRANCH = {
    EXTERNAL: "the branch arc 'alpha' is bound to, 'alpha', holds commits this branch lacks (refs/heads/alpha: 1) — "
              "bound here now, the arc would leave those commits behind on a branch it no longer names. Merge it "
              f"into 'next' first ({ASK_BEFORE_DELETING}), then bind. ({NOTHING_WAS_FETCHED}.)",
    IN_REPO: "the branch arc 'alpha' is bound to, 'alpha', holds commits this branch lacks (refs/heads/alpha: 1) — "
             "bound here now, two branches could mint the arc's next entry numbers. Merge it into 'next' first "
             f"({ASK_BEFORE_DELETING}), then bind. ({NOTHING_WAS_FETCHED}.)",
}
#: The in-repo reason, false where one folder numbers the entries — and what `bind` no longer says, by layout.
TWO_BRANCHES_COULD_MINT = "two branches could mint"
BIND_NO_LONGER_SAYS = {EXTERNAL: (TWO_BRANCHES_COULD_MINT, *A_BRANCH_CAN_BE_DELETED), IN_REPO: A_BRANCH_CAN_BE_DELETED}
# ---- item 7: `close` on another branch than the arc's ----
CLOSED_OFF_ITS_BRANCH = {
    EXTERNAL: "arc 'alpha' is bound to branch 'alpha', not 'next' — close runs on the arc's bound branch, as every "
              "command that writes an arc does. Check out 'alpha' and close there; or, if that branch was merged "
              "here and the arc lives on here, move it first with `st-arc bind alpha`, then close.",
    IN_REPO: "arc 'alpha' is bound to branch 'alpha', not 'next' — close runs on the arc's bound branch, where its "
             "tasks and entries are current. Check out 'alpha' and close there; or, if that branch was merged here "
             "and the arc lives on here, move it first with `st-arc bind alpha`, then close.",
}
#: The in-repo reason, false where one folder holds the tasks and entries whatever branch is checked out — and
#: what `close` no longer says, by layout.
WHERE_THEY_ARE_CURRENT = "where its tasks and entries are current"
CLOSE_NO_LONGER_SAYS = {EXTERNAL: (WHERE_THEY_ARE_CURRENT,), IN_REPO: ()}
# ---- unchanged in BOTH layouts: this refusal reads the PROJECT's refs, so its note stays ----
A_FROM_THAT_NAMES_NO_COMMIT = (f"--from 'no-such-ref' names no commit here ({NOTHING_WAS_FETCHED}) — name a branch, tag "
                               "or commit this clone has.")
# ---- items 8-11: the store check; `.format(**world.names)` each — `root` is the folder the pointer names ----
A_COMMIT_WOULD_GO_THERE = ("a commit of the tracking files would go into that repository. Point git config "
                           "sessiontracking.root at a tracking store (`st-tracking init --external <path>` makes one).")
ANOTHER_REPOSITORYS_WORK_TREE = ("the tracking root {root} (git config sessiontracking.root) is a linked work tree of "
                                 "the repository whose git data is at {other_git_data}, not a tracking store: "
                                 + A_COMMIT_WOULD_GO_THERE)
A_WORK_TREE_OF_ITS_OWN = ("the tracking root {root} (git config sessiontracking.root): its git data names a work tree "
                          "of its own (core.worktree = {root}) — a repository set up by hand, or a submodule, not a "
                          "tracking store: " + A_COMMIT_WOULD_GO_THERE)
NOT_A_STORE = ("the tracking root {root} (git config sessiontracking.root) cannot be used: it is %s. `st-tracking init "
               "--external \"{root}\"` makes a tracking store in an absent or empty folder, or adopts an existing one.")
A_PLAIN_FOLDER = NOT_A_STORE % "a non-empty folder that is no tracking store"
AN_EMPTY_FOLDER = NOT_A_STORE % "an empty folder"
NOT_A_FOLDER = NOT_A_STORE % "not a folder"
A_REPOSITORY = NOT_A_STORE % "a git repository with its git data inside it"
NO_GITDIR_POINTER = NOT_A_STORE % "a folder whose .git is a file but no gitdir pointer"
GIT_DOES_NOT_TAKE_IT = "the tracking store {root} cannot be used: git does not take its git data ({gits_words})."
A_DETACHED_HEAD = ("the tracking store {root} has no branch checked out (a detached HEAD): a commit there would be on "
                   "no branch, and lost. Check out its branch first (`git -C \"{root}\" switch <branch>`).")
#: Item 10's fold, text by text: a line break and the white space around it become ONE space, an empty line goes,
#: and every other character stays — two spaces inside a line included.
FOLDS = {
    "gits-two-lines": ("fatal: unknown repository extension found:\n\tstunknown\n",
                       "fatal: unknown repository extension found: stunknown"),
    "spaces-inside-a-line-stay": ("two  spaces stay  \n\n   and an empty line goes", "two  spaces stay and an empty line goes"),
    "one-line-is-left-alone": ("one line, as it is", "one line, as it is"),
}
#: What no command may still say of a store: the old words of items 8, 9 and 11, and a line break or a tab (10).
THE_OLD_STORE_WORDS = ("a handoff would commit", "it is not a tracking store", "makes one in an absent",
                       "adopts an existing store", "and run again", "\t")
# ---- item 12, and the summary's own line: the two lead-ins share their words ----
WARNING_LEAD_IN = "! a handoff would be refused here — "
REGION_LEAD_IN = "the region is not printed: a handoff would be refused here — "
#: A sentence of the store check this slice does not change — only how `--region` opens over it: a root that is
#: ANOTHER work tree's (T-185). Its own words, to know the sentence by.
ANOTHER_WORK_TREE = "another work tree of this repository"
#: What the summary of a world with no arc prints under its `!` line, and what a usable store's region prints.
THE_SUMMARY_OF_NO_ARC = ["-- arcs --", "(no open arc)"]
THE_SHARED_REGION = [f"base: {hashlib.sha256(SHARED_STATUS.encode('utf-8')).hexdigest()[:16]}", SHARED_STATUS.strip()]
# ---- item 2, the place's IDENTITY: the arcs view after a bind, the checkout back on the arc's old branch ----
THE_ARCS_VIEW_AFTER_A_BIND = {
    EXTERNAL: ["-- arcs --", "ZA alpha — open, `next`"],
    IN_REPO: ["-- arcs --", "ZA alpha — open, `next`",
              "! alpha: refs disagree on where it is — refs/heads/alpha says it is bound to branch 'alpha' "
              "(`st-arc list` shows every record)"],
}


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


@dataclass(frozen=True)
class Answer:
    """What one JSON command (`st-arc`, `st-handoff`) answered: its exit code, its JSON, and its stderr."""
    rc: int
    result: dict
    err: str


@dataclass(frozen=True)
class Printed:
    """What one text command (`st-resume`, `st-arc list`, `st-arc --help`) printed and how it ended."""
    rc: int
    lines: list
    err: str


class World:
    """A scratch project (`work/proj`, on `main`) and its tracking root — an external store
    (`OneDrive - Corp/agent-tracking/proj`), or with ``in_repo`` a folder INSIDE the project
    (`work/proj/.tracking`), the control. ``store`` is the folder the pointer names (a builder that points it
    elsewhere moves it); ``names`` holds what a sentence of the store check names in this world."""

    def __init__(self, tmp_path: Path, engine: Path, *, in_repo: bool):
        self.base = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir(parents=True)
        self.env = _env(engine, self.home)
        self.in_repo = in_repo
        self.project = tmp_path / "work" / PROJECT
        self._new_project()
        if in_repo:
            self.store, self.git_data = self.project / ".tracking", None
            self.git("config", "--local", "sessiontracking.root", str(self.store))
            self._seed(self.project, prefix=".tracking/")
        else:
            self.store = tmp_path / "OneDrive - Corp" / "agent-tracking" / PROJECT
            self.git_data = Path(self._init_store()["git_data"])
            self._seed(self.store)
        self.names = {"root": self.store}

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

    def answered(self, *argv: str, cwd: Path = None) -> Answer:
        """A JSON command: its exit code, its answer, its stderr."""
        done = self.run(*argv, cwd=cwd)
        try:
            return Answer(done.returncode, json.loads(done.stdout), done.stderr)
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")

    def printed(self, *argv: str, cwd: Path = None) -> Printed:
        done = self.run(*argv, cwd=cwd)
        return Printed(done.returncode, done.stdout.splitlines(), done.stderr)

    def point_at(self, folder: Path) -> None:
        """`git config --local sessiontracking.root <folder>`, set by hand — the store is now that folder."""
        self.git("config", "--local", "sessiontracking.root", str(folder))
        self.store = folder
        self.names["root"] = folder

    def tracking_head(self) -> str:
        """The commit the repository HOLDING the tracking files is at: the store's, or in-repo the project's."""
        return self.git("rev-parse", "HEAD", cwd=self.store)

    def _new_project(self) -> None:
        self.project.mkdir(parents=True)
        self.git("init", "-q", "-b", MAIN)
        _write(self.project / "code.txt", "0\n")
        self.git("add", "code.txt")
        self.git("commit", "-q", "-m", "init")

    def _init_store(self) -> dict:
        made = self.answered("st-tracking", "init", "--external", str(self.store))
        assert (made.rc, made.result["status"]) == (0, "created"), made
        return made.result

    def _seed(self, repo_top: Path, prefix: str = "") -> None:
        """The register, the shared files and the resume.yaml, committed in ``repo_top``."""
        files = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT, "tasks.md": TASKS,
                 "resume.yaml": RESUME_YAML}
        for rel, text in files.items():
            _write(self.store / rel, text)
        self.git("add", *(prefix + rel for rel in files), cwd=repo_top)
        self.git("commit", "-q", "-m", "tracking files", cwd=repo_top)


# ---- given: the world before the command under test ---------------------------------------------------

def given_a_project(tmp_path: Path, engine: Path, *, tracking: str) -> World:
    """A project tracking in ``tracking`` — `EXTERNAL` (a store outside it) or `IN_REPO` (the control)."""
    assert tracking in LAYOUTS, tracking
    return World(tmp_path, engine, in_repo=(tracking == IN_REPO))


def given_the_project_on(world: World, branch: str, *, new: bool = False) -> None:
    world.git("switch", "-q", *(["-c"] if new else []), branch)


def given_project_work(world: World, message: str) -> None:
    """One project commit on the current branch."""
    _write(world.project / "work.txt", f"{message}\n")
    world.git("add", "work.txt")
    world.git("commit", "-q", "-m", message)


def given_an_arc_adopted(world: World, name: str = ALPHA, key: str = KEY_A) -> None:
    """A new project branch named as the arc, cut from where the project is, and `st-arc adopt` on it (it must
    commit). The project is left on that branch."""
    given_the_project_on(world, name, new=True)
    adopted = world.answered("st-arc", "adopt", name, "--key", key)
    assert (adopted.rc, adopted.result["status"]) == (0, COMMITTED), adopted


def given_a_record_that_cannot_be_read(world: World, name: str = BROKEN) -> Path:
    """An `arc.yaml` in the tracking root's arcs folder that is no arc's record (`NOT_A_RECORD`), not committed.
    Its path, as the commands name it."""
    file = world.store / "arcs" / name / "arc.yaml"
    _write(file, NOT_A_RECORD)
    return file


def given_the_arc_moved_to_another_branch_and_the_old_one_checked_out(world: World, name: str = ALPHA) -> None:
    """`st-arc bind` on a new branch `next` cut from the arc's own, then the project back on the arc's old branch:
    in-repo that checkout holds the record as it was BEFORE the bind."""
    given_the_project_on(world, NEXT, new=True)
    bound = world.answered("st-arc", "bind", name)
    assert (bound.rc, bound.result["status"]) == (0, COMMITTED), bound
    given_the_project_on(world, name)


def given_a_branch_cut_before_the_arcs_branch_moved_on(world: World, name: str = ALPHA) -> None:
    """A new branch `next` cut from the arc's branch, then ONE more project commit on the arc's branch: the arc's
    branch holds a commit `next` lacks. The project is left on `next`."""
    given_the_project_on(world, NEXT, new=True)
    given_the_project_on(world, name)
    given_project_work(world, "work only the arc's branch holds")
    given_the_project_on(world, NEXT)


def the_tracking_commit_as_shown(world: World) -> str:
    """The first twelve digits of the commit the repository holding the tracking files is at — as `close` shows it."""
    return world.tracking_head()[:12]


def the_table_of(layout: str, broken_record: Path) -> list:
    """`THE_TABLE[layout]`, line by line, the path of the record that cannot be read filled in."""
    return [line.format(file=broken_record) for line in THE_TABLE[layout]]


def the_json_listing_of(layout: str, broken_record: Path) -> dict:
    """What `st-arc list --json` answers of arc `alpha`, seen from its own branch, and of the record that cannot
    be read, in ``layout`` — every key and every value."""
    return {
        "status": OK,
        "arcs": [{"name": ALPHA, "key": KEY_A, "title": None, "status": "open", "branch": ALPHA,
                  "branch_exists": True, "seen": ALPHA_SEEN[layout], "disagree": []}],
        "unreadable": [{"name": BROKEN, "file": str(broken_record), "seen": THE_FOLDER[layout],
                        "reason": WHY_IT_CANNOT_BE_READ}],
        "note": THE_NOTE[layout],
    }


def given_a_linked_work_tree(world: World) -> Path:
    """A linked work tree of the project's clone, on a new branch `side` from `main`."""
    tree = world.base / "work" / f"{PROJECT}-{SIDE}"
    world.git("worktree", "add", "-q", "-b", SIDE, str(tree), MAIN)
    return tree


# ---- the stores a handoff refuses: builder nouns (each as step 3.2 measured it) ---------------------------

def a_store_on_a_detached_head(world: World) -> World:
    world.git("switch", "-q", "--detach", cwd=world.store)
    return world


def a_pointer_at_a_plain_copy_of_the_tracking_files(world: World) -> World:
    """The store's files copied into a plain folder — no `.git`: pointed at, it still holds what a summary reads."""
    copy = world.base / "plain copy"
    shutil.copytree(world.store, copy, ignore=shutil.ignore_patterns(".git", "local"))
    world.point_at(copy)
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


def a_pointer_at_a_repository(world: World) -> World:
    """An ordinary repository — its git data inside it — with nothing a summary reads."""
    repository = world.base / "a repository"
    repository.mkdir()
    world.git("init", "-q", "-b", MAIN, cwd=repository)
    world.point_at(repository)
    return world


def a_store_whose_dot_git_is_no_pointer(world: World) -> World:
    """The store's `.git` moved aside (kept beside it under another name), and a new one that is no gitdir line."""
    (world.store / ".git").rename(world.store / ".git moved aside")
    _write(world.store / ".git", "this is no gitdir line\n")
    return world


def a_pointer_at_another_repositorys_linked_work_tree(world: World) -> World:
    """A linked work tree of a repository that is not the project. The sentence names that repository's git data."""
    other, tree = world.base / "elsewhere" / "other", world.base / "elsewhere" / "other-tree"
    other.mkdir(parents=True)
    world.git("init", "-q", "-b", MAIN, cwd=other)
    world.git("commit", "-q", "--allow-empty", "-m", "theirs", cwd=other)
    world.git("worktree", "add", "-q", str(tree), "-b", SIDE, cwd=other)
    world.point_at(tree)
    world.names["other_git_data"] = other / ".git"
    return world


def a_store_whose_git_data_names_a_work_tree_of_its_own(world: World) -> World:
    """`core.worktree` set in the store's own git data — as a repository set up by hand, or a submodule, has it."""
    world.git("config", "core.worktree", str(world.store), cwd=world.store)
    return world


def a_store_whose_git_data_names_an_extension_no_git_knows(world: World) -> World:
    """`core.repositoryformatversion = 1` and `AN_EXTENSION_NO_GIT_KNOWS` in the store's git data: git refuses the
    data, and says why on TWO lines — checked here, or the world would have nothing to fold. The sentence names
    git's own words (`gits_words`): the two lines as one, a single space where the line break was."""
    config = str(world.git_data / "config")
    world.git("config", "-f", config, "core.repositoryformatversion", "1")
    world.git("config", "-f", config, AN_EXTENSION_NO_GIT_KNOWS, "true")
    said = world.run("git", "symbolic-ref", "--quiet", "HEAD", cwd=world.store).stderr.strip()
    assert len(said.splitlines()) == 2, f"git said it on {len(said.splitlines())} line(s): {said!r}"
    world.names["gits_words"] = " ".join(said.split())
    return world


def a_store_whose_folder_is_gone(world: World) -> World:
    world.store.rename(world.store.with_name("proj moved aside"))
    return world


def a_store_whose_git_data_is_gone(world: World) -> World:
    world.git_data.rename(world.git_data.with_name("proj moved-aside.git"))
    return world


#: Every store a handoff refuses: its builder, the user's words for it — ``None`` where this slice changes no word
#: of the store's sentence, which is then taken from what `st-arc` says there — and whether a summary still prints
#: over it (the tracking files are there to read) or is refused with the sentence alone.
STORES_A_HANDOFF_REFUSES = {
    "another-repositorys-work-tree": (a_pointer_at_another_repositorys_linked_work_tree, ANOTHER_REPOSITORYS_WORK_TREE, False),
    "a-work-tree-of-its-own": (a_store_whose_git_data_names_a_work_tree_of_its_own, A_WORK_TREE_OF_ITS_OWN, True),
    "a-plain-copy": (a_pointer_at_a_plain_copy_of_the_tracking_files, A_PLAIN_FOLDER, True),
    "an-empty-folder": (a_pointer_at_an_empty_folder, AN_EMPTY_FOLDER, False),
    "a-file": (a_pointer_at_a_file, NOT_A_FOLDER, False),
    "a-repository": (a_pointer_at_a_repository, A_REPOSITORY, False),
    "dot-git-no-pointer": (a_store_whose_dot_git_is_no_pointer, NO_GITDIR_POINTER, True),
    "an-extension-no-git-knows": (a_store_whose_git_data_names_an_extension_no_git_knows, GIT_DOES_NOT_TAKE_IT, True),
    "a-detached-head": (a_store_on_a_detached_head, A_DETACHED_HEAD, True),
    "folder-gone": (a_store_whose_folder_is_gone, None, False),
    "git-data-gone": (a_store_whose_git_data_is_gone, None, True),
}


# ---- when: the command under test ---------------------------------------------------------------------

def when_st_arc(world: World, *args: str, cwd: Path = None) -> Answer:
    return world.answered("st-arc", *args, cwd=cwd)


def when_st_arc_lists(world: World) -> Printed:
    """`st-arc list`, the table."""
    return world.printed("st-arc", "list")


def when_a_handoff_is_staged(world: World) -> Answer:
    """`st-handoff --payload <a payload outside any arc>`."""
    payload = world.base / "payloads" / "pending.md"
    _write(payload, PAYLOAD)
    return world.answered("st-handoff", "--payload", str(payload))


def when_st_resume(world: World, *args: str, cwd: Path = None) -> Printed:
    return world.printed("st-resume", *args, cwd=cwd)


def when_each_writing_command_commits(world: World) -> dict:
    """ONE story in which each writing subcommand commits once — `start` (arc `alpha`, from `main`), `bind` (to a
    new branch `next`), `adopt` (arc `beta`, on a new branch of its name) and `close` (`alpha`, on `next`). For
    each, by its name: its JSON answer, and the commit the tracking files' repository was at right after it."""
    answers = {"start": _committed(world, "start", ALPHA, "--key", KEY_A, "--from", MAIN)}
    given_the_project_on(world, NEXT, new=True)
    answers["bind"] = _committed(world, "bind", ALPHA)
    given_the_project_on(world, BETA, new=True)
    answers["adopt"] = _committed(world, "adopt", BETA, "--key", KEY_B)
    given_the_project_on(world, NEXT)
    answers["close"] = _committed(world, "close", ALPHA)
    return answers


def _committed(world: World, *args: str) -> tuple:
    """`st-arc <args>`, which must commit: its JSON answer, and the commit the tracking files' repository is at."""
    answer = when_st_arc(world, *args)
    assert (answer.rc, answer.result["status"]) == (0, COMMITTED), answer
    return answer.result, world.tracking_head()


def when_st_arc_is_asked_for_help(tmp_path: Path, engine: Path) -> Printed:
    """`st-arc --help`, from a plain folder: the help is built before any repository is looked at."""
    done = subprocess.run(["st-arc", "--help"], cwd=tmp_path, env=_env(engine, tmp_path), capture_output=True,
                          encoding="utf-8")
    return Printed(done.returncode, done.stdout.splitlines(), done.stderr)


# ---- then: the three kinds of assertion ------------------------------------------------------------------

def then_it_answered(answer: Answer, status: str) -> None:
    """The exact status and its exit code."""
    assert (answer.rc, answer.result["status"]) == (EXIT_OF[status], status), answer


def then_it_refused(answer: Answer, status: str, *, saying: str, and_no_longer: tuple = ()) -> None:
    """The exact status and exit code, the refusal's reason EXACTLY ``saying``, and not one of ``and_no_longer``."""
    then_it_answered(answer, status)
    assert answer.result["reason"] == saying
    assert not any(words in answer.result["reason"] for words in and_no_longer), answer.result["reason"]


def then_it_listed(answer: Answer, listing: dict) -> None:
    """`ok`, exit 0, and the JSON is EXACTLY ``listing`` — every key and every value."""
    then_it_answered(answer, OK)
    assert answer.result == listing


def then_it_printed(printed: Printed, *lines: str) -> None:
    """Exit 0, nothing on stderr, and stdout is EXACTLY ``lines``."""
    assert (printed.rc, printed.err) == (0, ""), printed.err
    assert printed.lines == list(lines)


def then_the_terminal_was_told(answer: Answer, first_line: str) -> None:
    """What `close` writes for a person, on stderr, opens with exactly ``first_line``."""
    assert answer.err.splitlines()[:1] == [first_line], answer.err


def then_st_resume_refused(printed: Printed, *, saying: str) -> None:
    """Exit 2, nothing on stdout, and stderr is EXACTLY `st-resume: <saying>` on one line — never a traceback."""
    assert (printed.rc, printed.lines) == (2, []), printed
    assert printed.err == f"st-resume: {saying}\n"


def then_the_json_is_the_same_but_for_each_repositorys_commit(external: dict, in_repo: dict) -> None:
    """For each writing subcommand (`when_each_writing_command_commits`, once per layout): the JSON has exactly
    the keys it has today; its `commit` is the commit of the repository holding the tracking files; and with
    `commit` left out the two layouts' answers are EQUAL — not a key and not a value differs."""
    assert set(external) == set(in_repo) == {"start", "bind", "adopt", "close"}
    for name in external:
        for result, head in (external[name], in_repo[name]):
            assert set(result) == (KEYS_OF_A_CLOSE if name == "close" else KEYS_OF_A_COMMIT), (name, sorted(result))
            assert result["commit"] == head, name
        assert _without_commit(external[name][0]) == _without_commit(in_repo[name][0]), name


def _without_commit(result: dict) -> dict:
    return {key: value for key, value in result.items() if key != "commit"}


def the_sentence_st_arc_refuses_with(world: World, *, saying: str, cwd: Path = None) -> str:
    """`st-arc list --json` asked from ``cwd`` (the project): it must refuse (`error`, exit 2) with a reason that
    holds ``saying``. That reason — the store's sentence, where this slice changes no word of it."""
    refused = when_st_arc(world, "list", "--json", cwd=cwd)
    then_it_answered(refused, ERROR)
    assert saying in refused.result["reason"], refused.result["reason"]
    return refused.result["reason"]


def every_command_says(world: World, *, in_the_users_words, the_summary_still_prints: bool) -> None:
    """THE verdict of the family. `st-arc` and `st-handoff` refuse (`error`, exit 2) with EXACTLY the sentence
    ``in_the_users_words`` gives once the world's names are filled in — given ``None``, with one and the same
    sentence, `st-arc`'s. `st-resume` prints its summary under ONE first line, `WARNING_LEAD_IN` and the sentence
    — or, where the store holds nothing to read, refuses with the sentence alone. `st-resume --region` refuses
    with `REGION_LEAD_IN` and the sentence. And none of the four says one of `THE_OLD_STORE_WORDS`, or holds a
    line break inside what it says."""
    arc, handoff = when_st_arc(world, "list", "--json"), when_a_handoff_is_staged(world)
    summary, region = when_st_resume(world), when_st_resume(world, "--region", "current-status")
    the_sentence = (arc.result.get("reason") if in_the_users_words is None
                    else in_the_users_words.format(**world.names))
    then_it_refused(arc, ERROR, saying=the_sentence, and_no_longer=(*THE_OLD_STORE_WORDS, "\n"))
    then_it_refused(handoff, ERROR, saying=the_sentence)
    if the_summary_still_prints:
        then_it_printed(summary, WARNING_LEAD_IN + the_sentence, *THE_SUMMARY_OF_NO_ARC)
    else:
        then_st_resume_refused(summary, saying=the_sentence)
    then_st_resume_refused(region, saying=REGION_LEAD_IN + the_sentence)


# ==== the stories =========================================================================================

# ---- items 1 and 2: the key checks say where an arc was seen, and what was read --------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_key_another_arc_holds_is_refused_naming_where_that_arc_was_seen(tmp_path, engine, layout):
    """Under a store the arc was seen in the tracking store and no branch was read; in-repo it was seen in the
    working tree and on its branch's ref, and the refs were read."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_adopted(world)

    refused = when_st_arc(world, "adopt", GAMMA, "--key", KEY_A)

    then_it_refused(refused, KEY_ERROR, saying=A_KEY_ANOTHER_ARC_HOLDS[layout], and_no_longer=NO_LONGER_SAID[layout])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_name_another_arc_holds_is_refused_naming_where_that_folder_was_seen(tmp_path, engine, layout):
    """The arc folder is named where it was seen — the tracking store, or in-repo the working tree and its branch's ref."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_adopted(world)

    refused = when_st_arc(world, "adopt", ALPHA, "--key", KEY_FREE)

    then_it_refused(refused, KEY_ERROR, saying=A_NAME_ANOTHER_ARC_HOLDS[layout], and_no_longer=NO_LONGER_SAID[layout])


# ---- item 3, and E2 in-repo: an `arc.yaml` that cannot be read -------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_record_that_cannot_be_read_refuses_a_new_arc_and_says_how_to_mend_it(tmp_path, engine, layout):
    """Under a store the remedy is to fix the file and commit it in the store; in-repo the reader is told a stale branch
    is the user's to delete — never that it can be deleted."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    broken_record = given_a_record_that_cannot_be_read(world)

    refused = when_st_arc(world, "adopt", GAMMA, "--key", KEY_FREE)

    then_it_refused(refused, KEY_ERROR, saying=A_RECORD_THAT_CANNOT_BE_READ[layout].format(file=broken_record),
                    and_no_longer=A_RECORD_NO_LONGER_SAYS[layout])


# ---- items 1 and 2 on `st-arc list`: the table and the JSON, each its own story ---------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_table_of_list_says_where_each_arc_was_seen_and_what_was_read(tmp_path, engine, layout):
    """The SEEN column, the `!` line of the record that cannot be read and the closing note each name the
    tracking store under a store, and stay today's in-repo."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_adopted(world)
    broken_record = given_a_record_that_cannot_be_read(world)

    listed = when_st_arc_lists(world)

    then_it_printed(listed, *the_table_of(layout, broken_record))


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_json_of_list_says_where_each_arc_was_seen_and_what_was_read(tmp_path, engine, layout):
    """Each `seen` list and the `note` name the tracking store and what was not read under a store; in-repo the
    whole object is today's."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_adopted(world)
    broken_record = given_a_record_that_cannot_be_read(world)

    listed = when_st_arc(world, "list", "--json")

    then_it_listed(listed, the_json_listing_of(layout, broken_record))


# ---- item 4: the help line of `list` (a structural one-off) ---------------------------------------------

def test_the_help_of_st_arc_says_what_list_shows(tmp_path, engine):
    """A structural one-off, imperative on purpose — the help is built before the layout is known,
    so the line is the same in both; it tells what `list` shows, not where arcs are read."""
    helped = when_st_arc_is_asked_for_help(tmp_path, engine)

    assert (helped.rc, helped.err) == (0, ""), helped.err
    assert LIST_HELP in helped.lines, helped.lines
    assert not any(THE_OLD_LIST_HELP in line for line in helped.lines), helped.lines


# ---- item 5: `close` on the terminal; and the JSON of every command that commits, left alone ---------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_close_tells_the_terminal_where_its_commit_is(tmp_path, engine, layout):
    """Under a store the commit is in the tracking store and the arc is only BOUND to the branch; in-repo the
    commit is on that branch, as today."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_adopted(world)

    closed = when_st_arc(world, "close", ALPHA)

    then_it_answered(closed, COMMITTED)
    then_the_terminal_was_told(closed, CLOSED[layout].format(commit=the_tracking_commit_as_shown(world)))


def test_a_command_that_commits_answers_the_same_json_in_both_layouts(tmp_path, engine):
    """Item 5 leaves the JSON alone — `start`, `bind`, `adopt` and `close` answer the same keys and values in both
    layouts; only `commit` differs, each repository's own."""
    with_a_store = given_a_project(tmp_path / EXTERNAL, engine, tracking=EXTERNAL)
    in_repo_world = given_a_project(tmp_path / IN_REPO, engine, tracking=IN_REPO)

    external = when_each_writing_command_commits(with_a_store)
    in_repo = when_each_writing_command_commits(in_repo_world)

    then_the_json_is_the_same_but_for_each_repositorys_commit(external, in_repo)


# ---- items 6 and 7, and E1 in both layouts: the reason a rule gives -------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_bind_past_an_unmerged_branch_is_refused_saying_what_binding_now_would_do(tmp_path, engine, layout):
    """Under a store the arc would leave those commits behind (one folder numbers the entries); in both layouts
    the reader is told to ask the user before deleting the branch."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_adopted(world)
    given_a_branch_cut_before_the_arcs_branch_moved_on(world)

    refused = when_st_arc(world, "bind", ALPHA)

    then_it_refused(refused, ARC_ERROR, saying=BOUND_PAST_AN_UNMERGED_BRANCH[layout],
                    and_no_longer=BIND_NO_LONGER_SAYS[layout])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_close_off_the_arcs_branch_is_refused_saying_why_it_runs_there(tmp_path, engine, layout):
    """The rule is the same in both layouts; only in-repo is the bound branch where the arc's tasks and entries are current
    — under a store one folder holds them."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_adopted(world)
    given_the_project_on(world, NEXT, new=True)

    refused = when_st_arc(world, "close", ALPHA)

    then_it_refused(refused, ARC_ERROR, saying=CLOSED_OFF_ITS_BRANCH[layout],
                    and_no_longer=CLOSE_NO_LONGER_SAYS[layout])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_from_that_names_no_commit_still_says_the_projects_refs_were_read(tmp_path, engine, layout):
    """This refusal reads the PROJECT's refs in both layouts, so its note stays "nothing was fetched" under a
    store too — the control of item 1's reach."""
    world = given_a_project(tmp_path, engine, tracking=layout)

    refused = when_st_arc(world, "start", GAMMA, "--key", KEY_FREE, "--from", NO_SUCH_REF)

    then_it_refused(refused, BRANCH_ERROR, saying=A_FROM_THAT_NAMES_NO_COMMIT,
                    and_no_longer=(NO_BRANCH_WAS_READ,))


# ---- items 8-12: the stores a handoff refuses — a state -> one verdict ------------------------------------

@pytest.mark.parametrize("kind", list(STORES_A_HANDOFF_REFUSES))
def test_a_store_a_handoff_refuses_is_said_in_the_users_words_by_every_command(tmp_path, engine, kind):
    """Items 8-12 — `st-arc` and `st-handoff` refuse in one sentence, the summary prints it after its `!` lead-in
    (or refuses with it), and `--region` says first that the region is not printed."""
    a_store_that_is, the_users_words, the_summary_still_prints = STORES_A_HANDOFF_REFUSES[kind]
    world = a_store_that_is(given_a_project(tmp_path, engine, tracking=EXTERNAL))

    every_command_says(world, in_the_users_words=the_users_words, the_summary_still_prints=the_summary_still_prints)


def test_from_a_linked_work_tree_the_region_of_another_work_trees_root_is_not_printed_and_says_why(tmp_path, engine):
    """Item 12 for the one finding an in-repo root can have (T-185) — the fetch says why a reader is refused; the
    summary's own refusal keeps the plain sentence."""
    world = given_a_project(tmp_path, engine, tracking=IN_REPO)
    linked_tree = given_a_linked_work_tree(world)
    the_sentence = the_sentence_st_arc_refuses_with(world, saying=ANOTHER_WORK_TREE, cwd=linked_tree)

    summary = when_st_resume(world, cwd=linked_tree)
    region = when_st_resume(world, "--region", "current-status", cwd=linked_tree)

    then_st_resume_refused(summary, saying=the_sentence)
    then_st_resume_refused(region, saying=REGION_LEAD_IN + the_sentence)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_region_of_a_usable_tracking_root_is_printed(tmp_path, engine, layout):
    """The control of item 12 — nothing refuses, so the `base:` line and the region print, in both layouts."""
    world = given_a_project(tmp_path, engine, tracking=layout)

    region = when_st_resume(world, "--region", "current-status")

    then_it_printed(region, *THE_SHARED_REGION)


# ---- item 10: the fold itself (a structural one-off of a pure function) ---------------------------------

@pytest.mark.parametrize("case", list(FOLDS))
def test_a_text_is_folded_onto_one_line_at_its_line_breaks_and_nowhere_else(case):
    """A structural one-off, imperative on purpose — item 10's fold is ONE function: a line break and the white
    space around it become one space, and every other character stays."""
    text, folded = FOLDS[case]

    assert console.on_one_line(text) == folded


def test_a_reason_that_holds_a_line_break_still_gives_one_warning_line():
    """A structural one-off, imperative on purpose — the summary's `!` line folds the reason ITSELF. Since item 10
    no store check hands it git's two lines, but a tracking root's own path may hold a line break, and the `!`
    line is ONE line whatever the sentence holds (the user's ruling of 2026-12-11, AB-D27 (g); row XU25)."""
    finding = StoreFinding(reason="the tracking root /a/folder\n\tnamed on two lines cannot be used")

    assert resume_cli._warning_lines(finding) == [
        "! a handoff would be refused here — the tracking root /a/folder named on two lines cannot be used"]


# ---- item 2, the place's IDENTITY: every comparison behaves as before — shown for the arcs view -----------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_arcs_view_still_leaves_the_checkouts_own_record_out_of_a_disagreement(tmp_path, engine, layout):
    """Item 2 changes how a place is PRINTED, never what it is. In-repo the checkout's own stale record is still
    left out of "refs disagree" — only the ref is named — and under a store, where one folder holds one record,
    there is still no such line. Both as before this slice."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_adopted(world)
    given_the_arc_moved_to_another_branch_and_the_old_one_checked_out(world)

    summary = when_st_resume(world)

    then_it_printed(summary, *THE_ARCS_VIEW_AFTER_A_BIND[layout])
