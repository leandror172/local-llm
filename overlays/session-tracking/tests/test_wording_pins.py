"""Pins for the wording slice (T-175) — words that could drift with every test green (T-205).

`test_wording_external.py` runs each `st-arc` story in both layouts, but some of today's answers are pinned there by
nothing that could fail — three its review named (A, B, C), and two the reviews of THIS file found (D, E):

| story | what is pinned here                                       | the drift no test saw (the review's leads)              |
|-------|-----------------------------------------------------------|---------------------------------------------------------|
| A     | a record ONE place holds — the working tree alone — is     | the place chosen by COUNTING the places (`len(where) >  |
|       | printed by the LAYOUT: `working tree` in-repo, `tracking  | 1`): every readable in-repo arc of the tests was on a   |
|       | store` under a store — in both refusals, SEEN and `seen`  | ref too, where the two rules agree (L-ROWS)             |
| B     | an EMPTY listing ends with the layout's note              | the note chosen by the ROWS (L-D6)                      |
| C     | each command that commits answers today's JSON, value for | a value moved in both layouts at once: the sibling file |
|       | value, the commit masked and nothing else                 | pins only that the layouts AGREE (L-D5)                 |
| D     | a record the working tree DISAGREES with: the place of    | the same counting, at the sites that print a            |
|       | the OTHER record, and of the one SHOWN, by the layout     | disagreement — `disagree[].seen` and the `!` line (R1,  |
|       |                                                           | found by the review of this file)                       |
| E     | where NO arc can be read, the name refusal still ends     | the note chosen by the scan's readable arcs — story B's |
|       | with the layout's note                                    | drift, at a refusal (F1, the second review)             |

Every expected word is written out in THIS file — never read back from the engine, never one of its constants: a
test that builds its expectation from the code's constant cannot see that constant drift. Every story runs in BOTH
layouts, the other layout as its control; each row of the mutation table (`WP…`) reddens the cases of ONE answer.
Story C's four answers are the same in both layouts and on the engine before the slice (measured by the main session,
2026-12-13), so one literal per command serves both layouts.

The world is `test_wording_external.py`'s, cut down to what these stories need: a scratch project (`work/proj`, on
`main`, no remote) and its tracking root — an external store made by the REAL `st-tracking init --external` in a
folder whose path has spaces, or, as the control, a folder INSIDE the project (`work/proj/.tracking`, named by its
absolute path). A schema-2 register and the shared files. `HOME` and `LOCALAPPDATA` are redirected into `tmp_path`;
the real home's `~/.local/share/session-tracking` is WATCHED, never cleaned. Every world is built inside the test
body, never in a fixture: the mutation tool reads FAILED lines only, so a broken world must be a FAILED test.

**Executable-spec style, triaged per test** (`docs/patterns/test-authoring-executable-spec.md`): every story varies a
command sequence and reads `given_… / when_… / then_…`. Two kinds of assertion, the sibling file's: what a JSON
command ANSWERED (`then_it_refused`, `then_it_listed`, `then_its_answer_is_todays`) and what a command PRINTED
(`then_it_printed`). Self-contained on purpose — the mutation tool copies one test file plus conftest.py — and it
imports nothing of the package, so the engine before the slice runs it too.
"""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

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
#: The two layouts every story runs in: the store outside the project, and the control inside it.
EXTERNAL, IN_REPO = "external", "in-repo"
LAYOUTS = [EXTERNAL, IN_REPO]
#: The project's branches: where it starts, and the one story C binds its arc to.
MAIN, NEXT = "main", "next"
#: Story C's two arcs — each on a new branch of its own name — and their keys.
ALPHA, KEY_A, BETA, KEY_B = "alpha", "ZA", "beta", "ZB"
#: Story A's record: an arc folder only the working tree holds, and its key — no ref holds it, nothing committed it.
DRAFT, KEY_D = "draft", "ZD"
A_RECORD_OF_THE_DRAFT = f"key: {KEY_D}\nstatus: open\nbranch: {DRAFT}\ncreated: 2026-12-13\n"
#: Story D's edit: a title written by hand into a record and never committed.
A_TITLE_WRITTEN_BY_HAND = "Edited by hand"
#: Story E's folder: an arc folder that holds a stray file and no record — no `arc.yaml`, nothing committed.
STUB = "stub"
A_STRAY_FILE = "- [ ] no arc.yaml here\n"
#: A new arc's name and key that nobody holds.
GAMMA, KEY_FREE = "gamma", "ZC"
#: The two commands that make a new arc, and so refuse a name or a key another arc holds.
THE_COMMANDS_THAT_MAKE_AN_ARC = ("start", "adopt")
#: The four commands that commit, in the order story C runs them.
THE_COMMANDS_THAT_COMMIT = ("start", "bind", "adopt", "close")
#: The JSON statuses, and the exit status each comes with.
COMMITTED, OK, KEY_ERROR = "committed", "ok", "key_error"
EXIT_OF = {COMMITTED: 0, OK: 0, KEY_ERROR: 1}

# ==== today's words, written out ===================================================================================

# ---- the note every listing and every refusal of the key checks ends with ----
NO_BRANCH_WAS_READ = "No branch of the project holds tracking files under an external tracking root: none was read"
NOTHING_WAS_FETCHED = "refs are read as they are; nothing was fetched"
THE_NOTE = {EXTERNAL: NO_BRANCH_WAS_READ, IN_REPO: NOTHING_WAS_FETCHED}

# ---- story A: the draft, which the working tree alone holds, printed by the layout ----
THE_DRAFTS_NAME_IS_TAKEN = {
    EXTERNAL: "arc name 'draft' is already taken by the arc folder 'draft' (tracking store) — the folder is an arc's "
              "only name, so two arcs cannot share one, nor differ by case alone (Windows and macOS would see one "
              "folder). Choose another name; an arc that continues is bound to this branch, not started again. "
              f"({NO_BRANCH_WAS_READ}.)",
    IN_REPO: "arc name 'draft' is already taken by the arc folder 'draft' (working tree) — the folder is an arc's "
             "only name, so two arcs cannot share one, nor differ by case alone (Windows and macOS would see one "
             "folder). Choose another name; an arc that continues is bound to this branch, not started again. "
             f"({NOTHING_WAS_FETCHED}.)",
}
THE_DRAFTS_KEY_IS_TAKEN = {
    EXTERNAL: "key 'ZD' is already the key of arc 'draft' (tracking store) — a key is never reused, a closed arc's "
              "included (ARC-D13): two arcs would mint the same ids and handles. Choose another key. "
              f"({NO_BRANCH_WAS_READ}.)",
    IN_REPO: "key 'ZD' is already the key of arc 'draft' (working tree) — a key is never reused, a closed arc's "
             "included (ARC-D13): two arcs would mint the same ids and handles. Choose another key. "
             f"({NOTHING_WAS_FETCHED}.)",
}
THE_TABLE_OF_THE_DRAFT = {
    EXTERNAL: ["KEY  NAME   TITLE  STATUS  BRANCH  LOCAL  SEEN",
               "ZD   draft  draft  open    draft   no     tracking store",
               f"({NO_BRANCH_WAS_READ}.)"],
    IN_REPO: ["KEY  NAME   TITLE  STATUS  BRANCH  LOCAL  SEEN",
              "ZD   draft  draft  open    draft   no     working tree",
              f"({NOTHING_WAS_FETCHED}.)"],
}
#: Where the draft is SEEN, as `list --json` says it: the folder's printed name — one place either way.
THE_DRAFTS_PLACE = {EXTERNAL: ["tracking store"], IN_REPO: ["working tree"]}

# ---- story B: a listing with no arc ----
THE_TABLE_OF_NO_ARC = {EXTERNAL: ["no arcs", f"({NO_BRANCH_WAS_READ}.)"],
                       IN_REPO: ["no arcs", f"({NOTHING_WAS_FETCHED}.)"]}

# ---- story C: what each command that commits answers today, in both layouts; `commit` masked ----
#: The mask a command's `commit` is replaced by — when, and only when, it is the commit the tracking files'
#: repository stands at right after the command.
THE_COMMIT = "<the commit>"
HAND_OFF_ALPHA = "hand off with `st-handoff --payload <file> --arc alpha`."
HAND_OFF_BETA = "hand off with `st-handoff --payload <file> --arc beta`."
PROMOTING_ROWS = ("Promoting rows is a normal handoff to the shared roles: fetch a shared region with `st-resume "
                  "--region <role>`, add the rows worth keeping, and hand off without --arc. The arc's folder stays, "
                  "and its key stays taken.")
#: The `base` of a region that is empty: the first sixteen hex digits of the SHA-256 of no bytes.
THE_BASE_OF_AN_EMPTY_REGION = "e3b0c44298fc1c14"
TODAYS_ANSWER = {
    "start": {"status": "committed", "arc": "alpha", "key": "ZA", "branch": "alpha", "commit": THE_COMMIT,
              "worktree": None, "warnings": [], "reason": "",
              "next": "this checkout is now on branch 'alpha'. Hand off with "
                      "`st-handoff --payload <file> --arc alpha`."},
    "bind": {"status": "committed", "arc": "alpha", "key": "ZA", "branch": "next", "commit": THE_COMMIT,
             "worktree": None, "warnings": [], "reason": "", "next": HAND_OFF_ALPHA},
    "adopt": {"status": "committed", "arc": "beta", "key": "ZB", "branch": "beta", "commit": THE_COMMIT,
              "worktree": None, "warnings": [], "reason": "", "next": HAND_OFF_BETA},
    "close": {"status": "committed", "arc": "alpha", "key": "ZA", "branch": "next", "commit": THE_COMMIT,
              "moved": {"count": 0, "ids": [], "file": None, "role": None},
              "regions": [{"role": "arc-status", "file": "arcs/alpha/context.md", "base": THE_BASE_OF_AN_EMPTY_REGION,
                           "interior": "", "empty": True, "error": None},
                          {"role": "arc-backlog", "file": "arcs/alpha/tasks.md", "base": THE_BASE_OF_AN_EMPTY_REGION,
                           "interior": "", "empty": True, "error": None}],
              "warnings": [], "next": PROMOTING_ROWS},
}

# ---- story D: a record the working tree DISAGREES with — where each of the two records was seen ----
#: Arc `alpha`, started on its own branch, then its record edited by hand and never committed. In-repo the BRANCH's
#: record is the one shown and the working tree's is the other; under a store the folder holds ONE record, the edited
#: one, and nothing disagrees.
THE_TABLE_OF_AN_ARC_EDITED_BY_HAND = {
    EXTERNAL: ["KEY  NAME   TITLE           STATUS  BRANCH  LOCAL  SEEN",
               "ZA   alpha  Edited by hand  open    alpha   yes    tracking store",
               f"({NO_BRANCH_WAS_READ}.)"],
    IN_REPO: ["KEY  NAME   TITLE  STATUS  BRANCH  LOCAL  SEEN",
              "ZA   alpha  alpha  open    alpha   yes    refs/heads/alpha",
              "! alpha: refs disagree — shown from refs/heads/alpha; also branch alpha (open, key ZA) on working tree",
              f"({NOTHING_WAS_FETCHED}.)"],
}
THE_LISTING_OF_AN_ARC_EDITED_BY_HAND = {
    EXTERNAL: {"status": "ok",
               "arcs": [{"name": "alpha", "key": "ZA", "title": "Edited by hand", "status": "open", "branch": "alpha",
                         "branch_exists": True, "seen": ["tracking store"], "disagree": []}],
               "unreadable": [], "note": NO_BRANCH_WAS_READ},
    IN_REPO: {"status": "ok",
              "arcs": [{"name": "alpha", "key": "ZA", "title": None, "status": "open", "branch": "alpha",
                        "branch_exists": True, "seen": ["refs/heads/alpha"],
                        "disagree": [{"key": "ZA", "status": "open", "branch": "alpha", "seen": ["working tree"]}]}],
              "unreadable": [], "note": NOTHING_WAS_FETCHED},
}
#: The draft, committed where the tracking files are and then edited by hand. In-repo no ref of the draft's OWN
#: branch holds it, so the WORKING TREE's record is the one shown and `main`'s is the other.
THE_TABLE_OF_A_COMMITTED_DRAFT_EDITED_BY_HAND = {
    EXTERNAL: ["KEY  NAME   TITLE           STATUS  BRANCH  LOCAL  SEEN",
               "ZD   draft  Edited by hand  open    draft   no     tracking store",
               f"({NO_BRANCH_WAS_READ}.)"],
    IN_REPO: ["KEY  NAME   TITLE           STATUS  BRANCH  LOCAL  SEEN",
              "ZD   draft  Edited by hand  open    draft   no     working tree",
              "! draft: refs disagree — shown from working tree; also branch draft (open, key ZD) on refs/heads/main",
              f"({NOTHING_WAS_FETCHED}.)"],
}

# ---- story E: a name taken by a folder with NO record, in a project that holds no readable arc at all ----
THE_STUBS_NAME_IS_TAKEN = {
    EXTERNAL: "arc name 'stub' is already taken by the arc folder 'stub' (tracking store) — the folder is an arc's "
              "only name, so two arcs cannot share one, nor differ by case alone (Windows and macOS would see one "
              "folder). Choose another name; an arc that continues is bound to this branch, not started again. "
              f"({NO_BRANCH_WAS_READ}.)",
    IN_REPO: "arc name 'stub' is already taken by the arc folder 'stub' (working tree) — the folder is an arc's "
             "only name, so two arcs cannot share one, nor differ by case alone (Windows and macOS would see one "
             "folder). Choose another name; an arc that continues is bound to this branch, not started again. "
             f"({NOTHING_WAS_FETCHED}.)",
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
    """What one JSON command (`st-arc`) answered: its exit code, its JSON, and its stderr."""
    rc: int
    result: dict
    err: str


@dataclass(frozen=True)
class Printed:
    """What one text command (`st-arc list`) printed and how it ended."""
    rc: int
    lines: list
    err: str


class World:
    """A scratch project (`work/proj`, on `main`) and its tracking root — an external store
    (`OneDrive - Corp/agent-tracking/proj`), or with ``in_repo`` a folder INSIDE the project
    (`work/proj/.tracking`), the control. ``store`` is the tracking root's folder in either layout."""

    def __init__(self, tmp_path: Path, engine: Path, *, in_repo: bool):
        self.base = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir(parents=True)
        self.env = _env(engine, self.home)
        self.project = tmp_path / "work" / PROJECT
        self._new_project()
        if in_repo:
            self._track_inside_the_project()
        else:
            self._track_in_a_store()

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

    def answered(self, *argv: str) -> Answer:
        """A JSON command: its exit code, its answer, its stderr."""
        done = self.run(*argv)
        try:
            return Answer(done.returncode, json.loads(done.stdout), done.stderr)
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")

    def printed(self, *argv: str) -> Printed:
        done = self.run(*argv)
        return Printed(done.returncode, done.stdout.splitlines(), done.stderr)

    def tracking_head(self) -> str:
        """The commit the repository HOLDING the tracking files is at: the store's, or in-repo the project's."""
        return self.git("rev-parse", "HEAD", cwd=self.store)

    # -- the world's making --
    def _new_project(self) -> None:
        self.project.mkdir(parents=True)
        self.git("init", "-q", "-b", MAIN)
        _write(self.project / "code.txt", "0\n")
        self.git("add", "code.txt")
        self.git("commit", "-q", "-m", "init")

    def _track_inside_the_project(self) -> None:
        """The control: `work/proj/.tracking`, named by its absolute path, its files committed in the project."""
        self.store = self.project / ".tracking"
        self.git("config", "--local", "sessiontracking.root", str(self.store))
        self._seed(self.project, prefix=".tracking/")

    def _track_in_a_store(self) -> None:
        """An external store made by the real `st-tracking init --external`, its files committed there."""
        self.store = self.base / "OneDrive - Corp" / "agent-tracking" / PROJECT
        made = self.answered("st-tracking", "init", "--external", str(self.store))
        assert (made.rc, made.result.get("status")) == (0, "created"), made
        self._seed(self.store)

    def _seed(self, repo_top: Path, prefix: str = "") -> None:
        """The register and the shared files, committed in ``repo_top``."""
        files = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT, "tasks.md": TASKS}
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


def given_a_record_only_the_working_tree_holds(world: World) -> None:
    """The draft's `arc.yaml` — a readable record, keyed `KEY_D` — in the tracking root's arcs folder, never
    committed: in-repo no ref holds it, so the working tree is the ONE place it is seen in either layout."""
    _write(world.store / "arcs" / DRAFT / "arc.yaml", A_RECORD_OF_THE_DRAFT)


def given_a_folder_with_no_record(world: World) -> None:
    """The folder `STUB` in the tracking root's arcs folder, holding a stray file and no `arc.yaml`, never committed:
    the project then holds NO readable arc, in either layout."""
    _write(world.store / "arcs" / STUB / "tasks.md", A_STRAY_FILE)


def given_an_arc_started(world: World, name: str = ALPHA, key: str = KEY_A) -> None:
    """`st-arc start` from `main`, which must commit. In-repo the record is on the arc's own branch's ref and in the
    working tree; under a store it is committed in the store's one folder, and no ref of the project holds it. The
    project is left on the arc's branch."""
    _committed(world, "start", name, "--key", key, "--from", MAIN)


def given_the_draft_committed_where_the_tracking_files_are(world: World) -> None:
    """The draft's record, committed in the repository that holds the tracking files — in-repo on `main`, so no ref
    of the draft's OWN branch holds it."""
    given_a_record_only_the_working_tree_holds(world)
    world.git("add", f"arcs/{DRAFT}/arc.yaml", cwd=world.store)
    world.git("commit", "-q", "-m", "a draft", cwd=world.store)


def given_its_record_edited_by_hand_and_not_committed(world: World, name: str) -> None:
    """`A_TITLE_WRITTEN_BY_HAND` written into the `arc.yaml` of arc ``name`` in the tracking root's folder, never
    committed: in-repo the working tree's record now differs from the one every ref holds."""
    record = world.store / "arcs" / name / "arc.yaml"
    _write(record, record.read_text(encoding="utf-8") + f"title: {A_TITLE_WRITTEN_BY_HAND}\n")


# ---- when: the command under test ---------------------------------------------------------------------

def when_st_arc(world: World, *args: str) -> Answer:
    return world.answered("st-arc", *args)


def when_st_arc_lists(world: World) -> Printed:
    """`st-arc list`, the table."""
    return world.printed("st-arc", "list")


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
    assert (answer.rc, answer.result.get("status")) == (0, COMMITTED), answer
    return answer.result, world.tracking_head()


# ---- then: what a JSON command answered, and what a command printed ---------------------------------------

def then_it_answered(answer: Answer, status: str) -> None:
    """The exact status and its exit code."""
    assert (answer.rc, answer.result.get("status")) == (EXIT_OF[status], status), answer


def then_it_refused(answer: Answer, status: str, *, saying: str) -> None:
    """The exact status and exit code, and the refusal's reason EXACTLY ``saying`` — the whole sentence."""
    then_it_answered(answer, status)
    assert answer.result.get("reason") == saying


def then_it_listed(answer: Answer, listing: dict) -> None:
    """`ok`, exit 0, and the JSON is EXACTLY ``listing`` — every key and every value."""
    then_it_answered(answer, OK)
    assert answer.result == listing


def then_it_printed(printed: Printed, *lines: str) -> None:
    """Exit 0, nothing on stderr, and stdout is EXACTLY ``lines``."""
    assert (printed.rc, printed.err) == (0, ""), printed.err
    assert printed.lines == list(lines)


def then_its_answer_is_todays(answers: dict, command: str) -> None:
    """``command``'s answer in ``answers`` (`when_each_writing_command_commits`), its `commit` masked, is EXACTLY
    `TODAYS_ANSWER[command]` — every key and every value."""
    result, head = answers[command]
    assert with_the_commit_masked(result, head) == TODAYS_ANSWER[command], command


def with_the_commit_masked(result: dict, head: str) -> dict:
    """A copy of ``result`` whose `commit` is `THE_COMMIT` when it is ``head`` — any other `commit` stays, to fail."""
    return {key: (THE_COMMIT if key == "commit" and value == head else value) for key, value in result.items()}


def the_listing_of_the_draft(layout: str) -> dict:
    """What `st-arc list --json` answers of the draft in ``layout`` — every key and every value."""
    return {
        "status": OK,
        "arcs": [{"name": DRAFT, "key": KEY_D, "title": None, "status": "open", "branch": DRAFT,
                  "branch_exists": False, "seen": THE_DRAFTS_PLACE[layout], "disagree": []}],
        "unreadable": [],
        "note": THE_NOTE[layout],
    }


def the_listing_of_no_arc(layout: str) -> dict:
    """What `st-arc list --json` answers where there is no arc at all, in ``layout``."""
    return {"status": OK, "arcs": [], "unreadable": [], "note": THE_NOTE[layout]}


# ==== the stories =========================================================================================

# ---- story A: a record only the working tree holds is printed by the layout --------------------------------

@pytest.mark.parametrize("layout, command", [(layout, command) for command in THE_COMMANDS_THAT_MAKE_AN_ARC
                                             for layout in LAYOUTS])
def test_a_name_only_the_working_tree_holds_is_refused_naming_that_place_by_the_layout(tmp_path, engine, layout,
                                                                                       command):
    """`start` and `adopt` refuse the draft's name: in-repo the folder was seen in the working tree, under a store
    in the tracking store — one place either way, so counting the places cannot tell the layouts apart."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_a_record_only_the_working_tree_holds(world)

    refused = when_st_arc(world, command, DRAFT, "--key", KEY_FREE)

    then_it_refused(refused, KEY_ERROR, saying=THE_DRAFTS_NAME_IS_TAKEN[layout])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_key_only_the_working_tree_holds_is_refused_naming_that_place_by_the_layout(tmp_path, engine, layout):
    """A new arc keyed as the draft is refused, naming the working tree in-repo and the tracking store under a store."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_a_record_only_the_working_tree_holds(world)

    refused = when_st_arc(world, "start", GAMMA, "--key", KEY_D)

    then_it_refused(refused, KEY_ERROR, saying=THE_DRAFTS_KEY_IS_TAKEN[layout])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_seen_column_of_a_record_only_the_working_tree_holds_follows_the_layout(tmp_path, engine, layout):
    """The table's SEEN cell of the draft is `working tree` in-repo and `tracking store` under a store."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_a_record_only_the_working_tree_holds(world)

    listed = when_st_arc_lists(world)

    then_it_printed(listed, *THE_TABLE_OF_THE_DRAFT[layout])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_json_seen_of_a_record_only_the_working_tree_holds_follows_the_layout(tmp_path, engine, layout):
    """The draft's `seen` in `list --json` is `["working tree"]` in-repo and `["tracking store"]` under a store; the
    whole object is pinned."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_a_record_only_the_working_tree_holds(world)

    listed = when_st_arc(world, "list", "--json")

    then_it_listed(listed, the_listing_of_the_draft(layout))


# ---- story B: an empty listing's note follows the layout, not the rows ------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_table_of_an_empty_listing_ends_with_the_layouts_note(tmp_path, engine, layout):
    """With no arc at all the table is `no arcs` and the layout's note — the refs' note in-repo, though no ref
    held an arc."""
    world = given_a_project(tmp_path, engine, tracking=layout)

    listed = when_st_arc_lists(world)

    then_it_printed(listed, *THE_TABLE_OF_NO_ARC[layout])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_json_of_an_empty_listing_holds_the_layouts_note(tmp_path, engine, layout):
    """With no arc at all `list --json` lists nothing and its `note` is the layout's."""
    world = given_a_project(tmp_path, engine, tracking=layout)

    listed = when_st_arc(world, "list", "--json")

    then_it_listed(listed, the_listing_of_no_arc(layout))


# ---- story C: a command that commits answers today's JSON, value for value ----------------------------------

@pytest.mark.parametrize("layout, command", [(layout, command) for command in THE_COMMANDS_THAT_COMMIT
                                             for layout in LAYOUTS])
def test_a_command_that_commits_answers_todays_json(tmp_path, engine, layout, command):
    """`start` (in place), `bind`, `adopt` and `close`, in the sibling file's one story: each answers today's JSON,
    the same in both layouts — so a value moved in both at once is seen, which the layouts' equality cannot see."""
    world = given_a_project(tmp_path, engine, tracking=layout)

    answers = when_each_writing_command_commits(world)

    then_its_answer_is_todays(answers, command)


# ---- story D: a record the working tree disagrees with — each record's place follows the layout -----------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_json_of_an_arc_edited_by_hand_says_where_the_other_record_was_seen(tmp_path, engine, layout):
    """In-repo the branch's record is shown and the edited one is the other, seen in the `working tree`; under a
    store the folder holds one record, seen in the `tracking store`, and nothing disagrees. The whole object is
    pinned."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_started(world)
    given_its_record_edited_by_hand_and_not_committed(world, ALPHA)

    listed = when_st_arc(world, "list", "--json")

    then_it_listed(listed, THE_LISTING_OF_AN_ARC_EDITED_BY_HAND[layout])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_table_of_an_arc_edited_by_hand_says_where_the_other_record_was_seen(tmp_path, engine, layout):
    """The `!` line of the disagreement names the `working tree` in-repo; under a store there is no such line."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_started(world)
    given_its_record_edited_by_hand_and_not_committed(world, ALPHA)

    listed = when_st_arc_lists(world)

    then_it_printed(listed, *THE_TABLE_OF_AN_ARC_EDITED_BY_HAND[layout])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_table_of_a_committed_draft_edited_by_hand_says_where_the_shown_record_is_from(tmp_path, engine, layout):
    """In-repo the working tree's record is the one shown — `shown from working tree` — and `main`'s is the other;
    under a store the one record is seen in the `tracking store`."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_the_draft_committed_where_the_tracking_files_are(world)
    given_its_record_edited_by_hand_and_not_committed(world, DRAFT)

    listed = when_st_arc_lists(world)

    then_it_printed(listed, *THE_TABLE_OF_A_COMMITTED_DRAFT_EDITED_BY_HAND[layout])


# ---- story E: where no arc can be read, the name refusal still ends with the layout's note -----------------

@pytest.mark.parametrize("layout, command", [(layout, command) for command in THE_COMMANDS_THAT_MAKE_AN_ARC
                                             for layout in LAYOUTS])
def test_a_name_taken_by_a_folder_with_no_record_is_refused_with_the_layouts_note(tmp_path, engine, layout, command):
    """Where the project holds no readable arc at all, `start` and `adopt` still refuse a taken name with the LAYOUT's
    note — the refs' in-repo, the store's under a store — and name the folder's place by the layout."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_a_folder_with_no_record(world)

    refused = when_st_arc(world, command, STUB, "--key", KEY_FREE)

    then_it_refused(refused, KEY_ERROR, saying=THE_STUBS_NAME_IS_TAKEN[layout])
