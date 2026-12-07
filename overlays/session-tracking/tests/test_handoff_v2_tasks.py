"""Tasks in a schema-2 handoff, end to end (session-arcs step 1.7, slice B; ARC-D5, ARC-D6 item 5,
AB-D21 (1), (4), (5)).

**Filing (AB-D21 (1)).** Every task line a task-append block adds — open `- [ ]` or done `- [x]` —
carries exactly ONE id `KEY-N` in its first 40 characters (the checkoff locator's window and boundary
rule: one definition, `locator.task_ids_on`). `KEY` is the filing session's: the arc's `key` for an
arc handoff, ALSO when the task goes to the shared file; the register's `task_key` outside any arc.
The id may occur on no task line, open or done, of ANY task file, nor twice in the payload. Only the
ids a handoff ADDS are checked: a task file already holding a repeated id (llm holds four) is not a
refusal. Gaps in N are allowed. Checked at stage AND at promote.

**Checking off (AB-D21 (4)).** A `checkoffs:` id is looked for in EVERY task file — the shared one and
each arc's, another arc's included — and flipped wherever the ONE open line naming it is. None, and
more than one, are refusals of their own. Nothing here consults a role NAME: the roles below are
named so none says `tasks-checkoff` (`done`, `arc-done`) — a name lookup fails every checkoff test.

**An arc with no task file (AB-D21 (5)).** The fixture's third arc, `bare`, has none: a task filed to
it is refused, naming `st-arc start`; the checkoff search and the uniqueness scan pass over it —
which every checkoff and filing test below exercises, since `bare` is always on disk. A missing
SHARED task file is refused whenever the handoff files or checks off a task: declared and absent, it
is a broken register, and both scans would pass over it silently.

**The transaction.** An append and a checkoff landing in one file go through ONE apply-and-verify
pass; every file the handoff writes — a checkoff in another arc's file too — is in the clean-tree
precondition, the commit and the rollback.

Every refusal is asserted by its OWN sentence: another rule may refuse the same input. A promote-time
fixture COMMITS the change that makes the run wrong — left uncommitted, the precondition answers.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import json
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from sessiontracking.arc import ArcMeta, dump_arc
from sessiontracking.handoff import cli as handoff_cli
from sessiontracking.handoff import schema2
from sessiontracking.register import RegistryError, load_register, locate, LocatorError

ROLES = """\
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
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nold status\n<!-- /ref:current-status -->\n"
#: T-5 twice — once open, once done — as llm's tasks.md holds four ids twice: filing must not mind.
SHARED_TASKS = ("# Tasks\n\n<!-- ref:backlog -->\n"
                "- [ ] T-1 Foo\n"
                "- [x] T-2 Bar, done\n"
                "- [ ] T-5 one copy\n"
                "- [x] T-5 its twin\n"
                "- [x] P3-7 filed here by the arc, and done\n"
                "- [ ] T-6 the newest\n"
                "<!-- /ref:backlog -->\n")
P3_TASKS = "# P3\n\n<!-- arc:backlog -->\n- [ ] P3-1 first\n- [ ] P3-3 third\n<!-- /arc:backlog -->\n"
EX_TASKS = ("# EX\n\n<!-- arc:backlog -->\n- [ ] EX-1 first\n- [ ] P3-8 moved here from P3\n"
            "- [ ] EX-2 second\n<!-- /arc:backlog -->\n")
P3, EX, BARE = "oficina-p3", "expenses", "bare"
ARCS = {P3: ("P3", "feat/p3"), EX: ("EX", "feat/ex"), BARE: ("BA", "feat/ba")}
NOW = datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone(timedelta(hours=-3)))

# The refusals, each by its own words.
NO_TASK_LINE = "holds no task line"
NO_ID = "carries no task id in its first 40 characters"
TWO_IDS = "carries 2 task ids in its first 40 characters"
WRONG_KEY = "but this session files under"
TWICE = "is filed twice in this payload"
TAKEN = "is already on a task line in"
FILED_AND_CHECKED = "is a task this same payload files"
NOWHERE = "matches no open task line in any task file"
AMBIGUOUS = "matches 2 open task lines"
NO_TASK_FILE = "there is no task file to search"
ARC_HAS_NONE = "is created with the arc, by `st-arc start`"
SHARED_MISSING = "the shared task file tasks.md (role 'done') does not exist"
ODD_FOLDER = "cannot be an arc's"


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(schema2, "now", lambda: NOW)


def _arc_yaml(name: str) -> str:
    key, branch = ARCS[name]
    return dump_arc(ArcMeta(key=key, status="open", branch=branch, created=date(2026, 12, 1)))


class Repo:
    """A schema-2 repository at `<project>/.tracking`, three arcs committed on `main` — so every
    branch holds every arc's folder — and the checkout on `feat/p3`."""

    def __init__(self, tmp_path: Path, capsys, *, top: str = "", roles: str = ROLES):
        self.root, self.capsys = tmp_path / "repo", capsys
        self.tracking = self.root / ".tracking"
        (self.tracking / "handoff").mkdir(parents=True)
        (self.tracking / "handoff" / "registry.yaml").write_text(f"version: 2\n{top}roles:\n{roles}")
        (self.tracking / "context.md").write_text(CONTEXT)
        (self.tracking / "tasks.md").write_text(SHARED_TASKS)
        for name in ARCS:
            self.arc(name).mkdir(parents=True)
            (self.arc(name) / "arc.yaml").write_text(_arc_yaml(name))
        (self.arc(P3) / "tasks.md").write_text(P3_TASKS)
        (self.arc(EX) / "tasks.md").write_text(EX_TASKS)
        (self.root / ".gitignore").write_text(".tracking/local/\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.git("config", "--local", "sessiontracking.root", str(self.tracking))
        self.commit_all("init")
        self.git("checkout", "-q", "-b", "feat/p3")
        self.payload_path = self.tracking / "local" / "pending.md"

    def arc(self, name: str) -> Path:
        return self.tracking / "arcs" / name

    def tasks(self, arc=None) -> Path:
        return (self.arc(arc) if arc else self.tracking) / "tasks.md"

    # -- git --
    def git(self, *args: str, check: bool = True) -> str:
        done = subprocess.run(["git", *args], cwd=self.root, capture_output=True, encoding="utf-8")
        if check and done.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
        return done.stdout.strip() if check else f"{done.returncode}"

    def commit_all(self, message: str) -> None:
        self.git("add", "--all", ".tracking", ".gitignore")
        self.git("commit", "-q", "-m", message)

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def dirty(self) -> str:
        return self.git("status", "--porcelain")

    def committed_files(self) -> list:
        return sorted(self.git("show", "--name-only", "--format=", "HEAD").splitlines())

    # -- the commands --
    def handoff(self, *args: str):
        rc = handoff_cli.main(["--repo-root", str(self.root), *args])
        return rc, json.loads(self.capsys.readouterr().out)

    def stage(self, sections: str = "", *, arc=P3, checkoffs: str = "", title: str = "Tasks"):
        next_slot = "" if arc else "\n### next\n- then more\n"
        front = f"checkoffs: [{checkoffs}]\n" if checkoffs else ""
        self.payload_path.parent.mkdir(parents=True, exist_ok=True)
        self.payload_path.write_text(
            f"---\nsession_title: {title}\n{front}---\n## role: log-entry\n\n### summary\nDone.\n\n"
            f"### what_was_done\n- worked\n{next_slot}\n{sections}", encoding="utf-8")
        return self.handoff("--payload", str(self.payload_path), *(["--arc", arc] if arc else []))

    def promote(self, handle: str):
        return self.handoff("--id", handle)

    def hand_off(self, sections: str = "", **stage) -> dict:
        rc, staged = self.stage(sections, **stage)
        assert (rc, staged["status"]) == (0, "stage_ok"), staged
        rc, done = self.promote(staged["handle"])
        assert (rc, done["status"]) == (0, "committed"), done
        return done


def _arc_tasks(*lines: str) -> str:
    return "## role: arc-backlog\n" + "".join(f"{line}\n" for line in lines)


def _shared_tasks(*lines: str) -> str:
    return "## role: backlog\n" + "".join(f"{line}\n" for line in lines)


def _refused_at_stage(repo: Repo, sections: str = "", *, status: str = "payload_error", **stage) -> str:
    """The stage's refusal reason — after checking that NOTHING tracked moved."""
    before = repo.head()
    rc, refused = repo.stage(sections, **stage)
    assert (rc, refused["status"]) == (1, status), refused
    assert repo.head() == before and repo.dirty() == ""
    return refused["reason"]


# ---- filing: the id a new task carries ------------------------------------------------------------

def test_an_arc_files_a_task_to_its_own_file(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.hand_off(_arc_tasks("- [ ] P3-4 a new one"))
    assert repo.tasks(P3).read_text().endswith("- [ ] P3-3 third\n- [ ] P3-4 a new one\n<!-- /arc:backlog -->\n")
    assert ".tracking/arcs/oficina-p3/tasks.md" in repo.committed_files()
    assert repo.dirty() == ""


def test_an_arc_files_a_general_task_to_the_shared_file_under_its_own_key(tmp_path, capsys):
    """ARC-D6 item 5: the id no longer names its file — two arcs each minting T-7 would collide."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off(_shared_tasks("- [ ] P3-9 a general task"))
    assert "- [ ] T-6 the newest\n- [ ] P3-9 a general task\n" in repo.tasks().read_text()


def test_outside_any_arc_a_task_takes_the_registers_key(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    repo.hand_off(_shared_tasks("- [ ] T-7 next"), arc=None)
    assert "- [ ] T-7 next\n" in repo.tasks().read_text()


def test_the_register_states_another_key_and_t_is_then_refused(tmp_path, capsys):
    repo = Repo(tmp_path, capsys, top="task_key: L\n")
    repo.git("checkout", "-q", "main")
    reason = _refused_at_stage(repo, _shared_tasks("- [ ] T-7 next"), arc=None)
    assert f"task T-7 is filed with key T, {WRONG_KEY} L" in reason
    assert "the register's task_key, for a session outside any arc" in reason and "`L-<N>`" in reason
    repo.hand_off(_shared_tasks("- [ ] L-1 the first L"), arc=None)


@pytest.mark.parametrize("arc, line, key", [(P3, "- [ ] T-7 general", "P3"), (P3, "- [ ] EX-9 theirs", "P3"),
                                            (None, "- [ ] P3-9 an arc's", "T")],
                         ids=["arc-files-t", "arc-files-another-arcs", "no-arc-files-an-arcs"])
def test_a_task_under_another_key_is_refused_and_says_whose_key(tmp_path, capsys, arc, line, key):
    repo = Repo(tmp_path, capsys)
    if arc is None:
        repo.git("checkout", "-q", "main")
    reason = _refused_at_stage(repo, _shared_tasks(line), arc=arc)
    assert f"{WRONG_KEY} {key}" in reason and f"`{key}-<N>`" in reason
    if arc:
        assert "the key of arc 'oficina-p3' (its arc.yaml), also for a task filed to the shared file" in reason


def test_a_done_task_is_filed_by_the_same_rules(tmp_path, capsys):
    """`- [x]` lines count for uniqueness, so a task filed done mints an id like any other."""
    repo = Repo(tmp_path, capsys)
    assert WRONG_KEY in _refused_at_stage(repo, _arc_tasks("- [x] T-8 done already"))
    assert TAKEN in _refused_at_stage(repo, _arc_tasks("- [X] P3-1 done already"))
    repo.hand_off(_arc_tasks("- [x] P3-5 done already"))
    assert "- [x] P3-5 done already\n" in repo.tasks(P3).read_text()


@pytest.mark.parametrize("line", ["- [ ] fix the thing", "- [ ] p3-4 lowercase", "- [ ] P3-x not a number",
                                  "- [ ] OFICINA-4 a key too long", "- [ ] P3-4.1 a dotted number",
                                  "- [ ] " + "x" * 34 + " P3-4 past the window"],
                         ids=["none", "lowercase", "no-number", "key-too-long", "dotted", "past-the-window"])
def test_a_task_line_with_no_id_where_a_checkoff_looks_is_refused(tmp_path, capsys, line):
    repo = Repo(tmp_path, capsys)
    reason = _refused_at_stage(repo, _arc_tasks(line))
    assert NO_ID in reason and "`- [ ] P3-<N> …`" in reason


def test_an_id_straddling_the_window_is_read_as_the_locator_reads_it(tmp_path, capsys):
    """The window cuts `P3-45` to `P3-4`: a checkoff of P3-4 would match this line, so P3-4 is its id
    — and P3-4 is free, so it is filed. One definition: what is filed is what a checkoff finds."""
    repo = Repo(tmp_path, capsys)
    line = "- [ ] " + "x" * 29 + " P3-45"
    assert line[:40].endswith(" P3-4")
    # Filed beside a plain P3-4 it is the SAME id — two lines one checkoff would both answer.
    assert f"task P3-4 {TWICE}" in _refused_at_stage(repo, _arc_tasks(line, "- [ ] P3-4 plain"))
    repo.hand_off(_arc_tasks(line))
    repo.hand_off(checkoffs="P3-4", title="Close it")
    assert line.replace("[ ]", "[x]", 1) in repo.tasks(P3).read_text()


def test_a_task_line_with_two_ids_in_the_window_is_refused(tmp_path, capsys):
    """A checkoff of T-1 would find this line as well as T-1's own."""
    repo = Repo(tmp_path, capsys)
    reason = _refused_at_stage(repo, _arc_tasks("- [ ] P3-4 — follows T-1"))
    assert TWO_IDS in reason and "(P3-4, T-1)" in reason and "past character 40" in reason


def test_a_second_id_past_the_window_is_description(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.hand_off(_arc_tasks("- [ ] P3-4 this one follows up, at length, on T-1"))


def test_a_task_block_with_no_task_line_is_refused(tmp_path, capsys):
    """Indented, `*`-bulleted or prose: no line the locator would ever see, so no id is checked."""
    repo = Repo(tmp_path, capsys)
    reason = _refused_at_stage(repo, _arc_tasks("  - [ ] P3-4 indented", "* [ ] P3-5 starred", "prose"))
    assert NO_TASK_LINE in reason and "role 'arc-backlog'" in reason


def test_lines_around_a_task_line_are_not_checked(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.hand_off(_arc_tasks("- [ ] P3-4 a task", "  continued on the next line, naming T-1"))


@pytest.mark.parametrize("where, holder", [(P3, "arcs/oficina-p3/tasks.md"), ("shared-done", "tasks.md"),
                                           (EX, "arcs/expenses/tasks.md")],
                         ids=["own-file-open", "shared-file-done", "another-arcs-file"])
def test_an_id_already_on_any_task_line_of_any_task_file_is_refused(tmp_path, capsys, where, holder):
    repo = Repo(tmp_path, capsys)
    task_id = {P3: "P3-1", "shared-done": "P3-7", EX: "P3-8"}[where]
    reason = _refused_at_stage(repo, _arc_tasks(f"- [ ] {task_id} again"))
    assert f"task {task_id} {TAKEN} {holder}" in reason


def test_ids_the_files_already_repeat_do_not_refuse_a_new_one(tmp_path, capsys):
    """tasks.md holds T-5 twice; llm holds four such. Only the ids a handoff ADDS are checked."""
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    repo.hand_off(_shared_tasks("- [ ] T-7 fine"), arc=None)


def test_a_gap_in_the_numbers_is_allowed(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.hand_off(_arc_tasks("- [ ] P3-50 far ahead"))


def test_an_id_is_matched_whole_never_as_a_prefix(tmp_path, capsys):
    """P3-4 beside P3-40: filed as free, then checked off alone — the locator's boundary rule, which
    the filing check reads too."""
    repo = Repo(tmp_path, capsys)
    repo.tasks(P3).write_text(P3_TASKS.replace("- [ ] P3-3 third\n", "- [ ] P3-3 third\n- [ ] P3-40 forty\n"))
    repo.commit_all("P3-40")
    repo.hand_off(_arc_tasks("- [ ] P3-4 four"))
    repo.hand_off(checkoffs="P3-4", title="Close four")
    text = repo.tasks(P3).read_text()
    assert "- [x] P3-4 four\n" in text and "- [ ] P3-40 forty\n" in text and repo.dirty() == ""


@pytest.mark.parametrize("sections", [_arc_tasks("- [ ] P3-4 one", "- [ ] P3-4 two"),
                                      _arc_tasks("- [ ] P3-4 one") + _shared_tasks("- [ ] P3-4 two")],
                         ids=["one-block", "two-files"])
def test_an_id_filed_twice_in_one_payload_is_refused(tmp_path, capsys, sections):
    repo = Repo(tmp_path, capsys)
    assert f"task P3-4 {TWICE}" in _refused_at_stage(repo, sections)


def test_an_id_taken_between_stage_and_promote_is_refused_at_promote(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    rc, staged = repo.stage(_arc_tasks("- [ ] P3-4 mine"))
    assert rc == 0
    repo.tasks().write_text(SHARED_TASKS.replace("- [ ] T-6", "- [ ] P3-4 theirs\n- [ ] T-6"))
    repo.commit_all("another session filed P3-4")
    before = repo.head()

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "payload_error")
    assert f"task P3-4 {TAKEN} tasks.md" in refused["reason"]
    assert repo.head() == before and repo.dirty() == "" and "P3-4" not in repo.tasks(P3).read_text()


# ---- checking off, across every task file ---------------------------------------------------------

@pytest.mark.parametrize("task_id, arc", [("P3-1", P3), ("T-1", None), ("EX-1", EX)],
                         ids=["own-file", "shared-file", "another-arcs-file"])
def test_a_checkoff_is_flipped_in_whichever_task_file_holds_it(tmp_path, capsys, task_id, arc):
    repo = Repo(tmp_path, capsys)
    others = {repo.tasks(name).read_text() for name in (None, P3, EX) if name != arc}

    repo.hand_off(checkoffs=task_id)

    assert f"- [x] {task_id} " in repo.tasks(arc).read_text()
    assert others == {repo.tasks(name).read_text() for name in (None, P3, EX) if name != arc}
    assert repo.committed_files() == sorted([
        f".tracking/{repo.tasks(arc).relative_to(repo.tracking).as_posix()}",
        ".tracking/arcs/oficina-p3/arc.yaml", ".tracking/arcs/oficina-p3/sessions/001-tasks.md"])
    assert repo.dirty() == ""


def test_a_session_outside_any_arc_checks_off_an_arcs_task(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    repo.hand_off(checkoffs="EX-2", arc=None)
    assert "- [x] EX-2 second\n" in repo.tasks(EX).read_text()


@pytest.mark.parametrize("task_id", ["T-2", "P3-99", "T-10"], ids=["already-done", "never-filed", "longer-than-an-open-id"])
def test_a_checkoff_no_task_file_holds_open_is_refused(tmp_path, capsys, task_id):
    repo = Repo(tmp_path, capsys)
    reason = _refused_at_stage(repo, checkoffs=task_id)
    assert f"checkoff {task_id} {NOWHERE}" in reason
    assert "tasks.md, arcs/expenses/tasks.md, arcs/oficina-p3/tasks.md" in reason


def test_a_checkoff_open_in_two_task_files_is_refused_naming_both(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.tasks(EX).write_text(EX_TASKS.replace("- [ ] EX-2", "- [ ] P3-3 a stray copy\n- [ ] EX-2"))
    repo.commit_all("a copy")
    reason = _refused_at_stage(repo, checkoffs="P3-3")
    assert f"checkoff P3-3 {AMBIGUOUS}" in reason
    assert "arcs/expenses/tasks.md (1), arcs/oficina-p3/tasks.md (1)" in reason


def test_a_checkoff_open_twice_in_one_file_is_the_same_refusal(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.tasks().write_text(SHARED_TASKS.replace("- [x] T-5 its twin", "- [ ] T-5 its twin"))
    repo.commit_all("reopened")
    reason = _refused_at_stage(repo, checkoffs="T-5")
    assert f"checkoff T-5 {AMBIGUOUS}" in reason and "tasks.md (2)" in reason


def test_a_checkoff_of_a_task_this_payload_files_is_refused(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    reason = _refused_at_stage(repo, _arc_tasks("- [ ] P3-4 new"), checkoffs="P3-4")
    assert f"checkoff P3-4 {FILED_AND_CHECKED}" in reason and "`- [x] P3-4 …`" in reason


def test_a_checkoff_done_by_hand_between_stage_and_promote_is_refused_at_promote(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(checkoffs="EX-1")
    repo.tasks(EX).write_text(EX_TASKS.replace("- [ ] EX-1", "- [x] EX-1"))
    repo.commit_all("closed by hand")
    before = repo.head()

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "payload_error") and f"checkoff EX-1 {NOWHERE}" in refused["reason"]
    assert repo.head() == before and repo.dirty() == "" and refused["run_dir"].endswith("-failed")


def test_a_register_with_no_task_file_refuses_a_checkoff(tmp_path, capsys):
    roles = ROLES.split("  backlog:")[0]
    repo = Repo(tmp_path, capsys, roles=roles)
    reason = _refused_at_stage(repo, checkoffs="T-1")
    assert f"checkoff T-1: {NO_TASK_FILE}" in reason


# ---- one file, one pass: an append and a checkoff together ----------------------------------------

def test_an_append_and_a_checkoff_in_one_file_are_one_pass(tmp_path, capsys):
    """The checkoff flips the block's LAST line and the append lands right after it: adjacent edits
    in one file, verified together."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off(_arc_tasks("- [ ] P3-4 new"), checkoffs="P3-3")
    assert repo.tasks(P3).read_text() == P3_TASKS.replace(
        "- [ ] P3-3 third\n", "- [x] P3-3 third\n- [ ] P3-4 new\n")


def test_an_arc_files_to_both_files_and_checks_off_in_a_third(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    done = repo.hand_off(_arc_tasks("- [ ] P3-4 mine") + _shared_tasks("- [ ] P3-9 everyone's"),
                         checkoffs="EX-1, T-1")
    assert done["regions"] == ["arc-backlog", "backlog", "done", "arc-done", "log-entry"]
    assert {".tracking/tasks.md", ".tracking/arcs/oficina-p3/tasks.md", ".tracking/arcs/expenses/tasks.md"} \
        <= set(repo.committed_files())
    assert "- [x] T-1 Foo\n" in repo.tasks().read_text() and "- [ ] P3-9 everyone's\n" in repo.tasks().read_text()


# ---- an arc with no task file, a shared file that is missing --------------------------------------

def test_a_task_filed_to_an_arc_with_no_task_file_is_refused_naming_st_arc_start(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "-b", "feat/ba", "main")
    reason = _refused_at_stage(repo, _arc_tasks("- [ ] BA-1 first"), arc=BARE, status="tracking_error")
    assert "arcs/bare/tasks.md" in reason and ARC_HAS_NONE in reason
    assert not (repo.arc(BARE) / "tasks.md").exists()


def test_an_arc_with_no_task_file_still_files_to_the_shared_file_and_checks_off(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "-b", "feat/ba", "main")
    repo.hand_off(_shared_tasks("- [ ] BA-1 general"), arc=BARE, checkoffs="P3-1")
    assert "- [ ] BA-1 general\n" in repo.tasks().read_text() and "- [x] P3-1 first\n" in repo.tasks(P3).read_text()


def test_an_arc_task_file_removed_between_stage_and_promote_is_refused_at_promote(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(_arc_tasks("- [ ] P3-4 mine"))
    repo.git("rm", "-q", ".tracking/arcs/oficina-p3/tasks.md")
    repo.git("commit", "-q", "-m", "gone")

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "tracking_error") and ARC_HAS_NONE in refused["reason"]
    assert repo.dirty() == "" and not repo.tasks(P3).exists()


@pytest.mark.parametrize("sections, checkoffs", [(_arc_tasks("- [ ] P3-4 x"), ""), ("", "P3-1")],
                         ids=["filing", "checkoff"])
def test_a_missing_shared_task_file_is_refused_when_the_handoff_works_tasks(tmp_path, capsys, sections, checkoffs):
    repo = Repo(tmp_path, capsys)
    repo.git("rm", "-q", ".tracking/tasks.md")
    repo.git("commit", "-q", "-m", "gone")
    reason = _refused_at_stage(repo, sections, checkoffs=checkoffs, status="tracking_error")
    assert SHARED_MISSING in reason


def test_a_missing_shared_task_file_does_not_stop_a_handoff_with_no_task_work(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.git("rm", "-q", ".tracking/tasks.md")
    repo.git("commit", "-q", "-m", "gone")
    repo.hand_off()


def test_an_arc_filing_to_a_missing_shared_task_file_is_refused_as_the_shared_files(tmp_path, capsys):
    """The missing file is the SHARED one, so the refusal is not `st-arc start`'s."""
    repo = Repo(tmp_path, capsys)
    repo.git("rm", "-q", ".tracking/tasks.md")
    repo.git("commit", "-q", "-m", "gone")
    reason = _refused_at_stage(repo, _shared_tasks("- [ ] P3-9 general"), status="tracking_error")
    assert "the shared task file tasks.md (role 'backlog') does not exist" in reason and "st-arc" not in reason


def test_a_repository_with_no_arcs_folder_files_and_checks_off(tmp_path, capsys):
    """Every repository's first state under schema 2: no arc yet, not even the folder."""
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    repo.git("rm", "-r", "-q", ".tracking/arcs")
    repo.git("commit", "-q", "-m", "no arcs")
    repo.hand_off(_shared_tasks("- [ ] T-7 next"), arc=None, checkoffs="T-1")
    text = repo.tasks().read_text()
    assert "- [x] T-1 Foo\n" in text and "- [ ] T-7 next\n" in text and repo.dirty() == ""


def test_a_shared_task_file_removed_between_stage_and_promote_is_refused_at_promote(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(checkoffs="P3-1")
    repo.git("rm", "-q", ".tracking/tasks.md")
    repo.git("commit", "-q", "-m", "gone")

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "tracking_error") and SHARED_MISSING in refused["reason"]
    assert repo.dirty() == "" and "- [ ] P3-1 first" in repo.tasks(P3).read_text()


def test_a_folder_under_arcs_that_cannot_be_an_arc_is_refused_not_crashed_on(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    (repo.tracking / "arcs" / " spaced").mkdir()
    (repo.tracking / "arcs" / " spaced" / "tasks.md").write_text("- [ ] P3-4 hidden\n")
    repo.commit_all("a folder no arc can have")
    reason = _refused_at_stage(repo, checkoffs="P3-1", status="tracking_error")
    assert ODD_FOLDER in reason and "' spaced'" in reason


# ---- the transaction: precondition, commit, rollback ----------------------------------------------

def test_an_uncommitted_change_to_another_arcs_task_file_refuses_a_checkoff(tmp_path, capsys):
    """The search reads every task file and may write any of them."""
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(checkoffs="EX-1")
    repo.tasks(EX).write_text(EX_TASKS + "a hand edit\n")

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "failed") and "precondition" in refused["reason"]
    assert repo.tasks(EX).read_text() == EX_TASKS + "a hand edit\n"


def test_an_uncommitted_change_to_another_task_file_refuses_a_filing(tmp_path, capsys):
    """The uniqueness check reads every task file, so filing alone guards them all."""
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(_arc_tasks("- [ ] P3-4 mine"))
    repo.tasks(EX).write_text(EX_TASKS + "a hand edit\n")

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "failed") and "precondition" in refused["reason"]
    assert "P3-4" not in repo.tasks(P3).read_text()


def test_an_uncommitted_task_file_does_not_stop_a_handoff_with_no_task_work(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.tasks(EX).write_text(EX_TASKS + "a hand edit\n")
    repo.hand_off()
    assert repo.tasks(EX).read_text() == EX_TASKS + "a hand edit\n"


@pytest.mark.parametrize("where", ["before-add", "at-commit"])
def test_a_failed_handoff_restores_every_task_file_it_wrote(tmp_path, capsys, monkeypatch, where):
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(_arc_tasks("- [ ] P3-4 mine"), checkoffs="EX-1, T-1")
    before = repo.head()
    if where == "at-commit":
        hook = repo.root / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
    else:
        def fail(*_):
            raise OSError("disk full")
        monkeypatch.setattr(schema2, "_write_meta", fail)

    rc, failed = repo.promote(staged["handle"])

    assert (rc, failed["status"]) == (1, "failed") and "ROLLBACK FAILED" not in failed["reason"]
    assert repo.head() == before and repo.dirty() == ""
    assert (repo.tasks().read_text(), repo.tasks(P3).read_text(), repo.tasks(EX).read_text()) == (
        SHARED_TASKS, P3_TASKS, EX_TASKS)


# ---- the merges: what is loud, what is not --------------------------------------------------------

def _unmerged(repo: Repo) -> list:
    return repo.git("diff", "--name-only", "--diff-filter=U").splitlines()


def _on_its_branch(repo: Repo, arc: str, sections: str = "", checkoffs: str = "") -> None:
    """A handoff for ``arc`` on its bound branch, started from ``main``."""
    repo.git("checkout", "-q", "-B", ARCS[arc][1], "main")
    repo.hand_off(sections, arc=arc, checkoffs=checkoffs, title=f"On {arc}")


def test_two_arcs_filing_to_the_shared_file_conflict_at_merge(tmp_path, capsys):
    """No `merge=union` (ARC-D6): the collision is loud."""
    repo = Repo(tmp_path, capsys)
    _on_its_branch(repo, P3, _shared_tasks("- [ ] P3-9 general"))
    _on_its_branch(repo, EX, _shared_tasks("- [ ] EX-9 general"))
    assert repo.git("merge", "-q", "--no-edit", "feat/p3", check=False) != "0"
    assert _unmerged(repo) == [".tracking/tasks.md"]


def test_two_arcs_filing_to_their_own_files_merge_cleanly(tmp_path, capsys):
    """The control: the same two handoffs, each to its own arc's file."""
    repo = Repo(tmp_path, capsys)
    _on_its_branch(repo, P3, _arc_tasks("- [ ] P3-9 mine"))
    _on_its_branch(repo, EX, _arc_tasks("- [ ] EX-9 mine"))
    assert repo.git("merge", "-q", "--no-edit", "feat/p3", check=False) == "0"
    assert "- [ ] P3-9 mine\n" in repo.tasks(P3).read_text() and "- [ ] EX-9 mine\n" in repo.tasks(EX).read_text()


def _ex_appends_while_p3_checks_off(repo: Repo, task_id: str) -> str:
    """P3 checks off an EX task while EX files EX-9 at its block's end; EX merges P3."""
    _on_its_branch(repo, P3, checkoffs=task_id)
    _on_its_branch(repo, EX, _arc_tasks("- [ ] EX-9 new"))
    return repo.git("merge", "-q", "--no-edit", "feat/p3", check=False)


def test_a_cross_arc_checkoff_merges_cleanly_and_the_task_stays_closed(tmp_path, capsys):
    """Not adjacent to the append: a clean merge — judged by the real locator, not by a grep: the
    flipped task has no open copy (no resurrection), and the new task is the one open EX-9."""
    repo = Repo(tmp_path, capsys)
    assert _ex_appends_while_p3_checks_off(repo, "EX-1") == "0"
    merged = repo.tasks(EX).read_text()
    spec = {"file": "arcs/expenses/tasks.md", "locator": {"type": "checklist"}, "write_mode": "checkoff"}
    with pytest.raises(LocatorError, match="matched 0 checklist items"):
        locate(spec, merged, task_id="EX-1")
    assert locate(spec, merged, task_id="EX-9").interior == "- [ ] EX-9 new"
    assert "- [x] EX-1 first\n" in merged


def test_a_cross_arc_checkoff_next_to_the_append_conflicts(tmp_path, capsys):
    """EX-2 is the block's last line, so the append lands beside the flip: loud, never a silent
    resurrection (the `merge=union` hazard measured for ARC-D6)."""
    repo = Repo(tmp_path, capsys)
    assert _ex_appends_while_p3_checks_off(repo, "EX-2") != "0"
    assert _unmerged(repo) == [".tracking/arcs/expenses/tasks.md"]


# ---- the register: a top-level key nothing reads -------------------------------------------------

def _register(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "registry.yaml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("top, says", [("task-key: L\n", "task-key is spelled task_key"),
                                       ("tasks_key: L\n", "tasks_key"), ("on: 1\n", "True"),
                                       ("arcs: work\n", "arcs")],
                         ids=["hyphen", "typo", "yaml-bool-key", "a-layout-key-at-the-top"])
def test_a_schema_2_register_with_a_top_level_key_nothing_reads_is_refused(tmp_path, top, says):
    with pytest.raises(RegistryError) as refusal:
        load_register(_register(tmp_path, f"version: 2\n{top}roles:\n{ROLES}"), schemas=(1, 2))
    message = str(refusal.value)
    assert "unknown top-level key(s)" in message and says in message
    assert "takes version, roles, layout, task_key" in message and str(tmp_path) in message


def test_every_key_a_schema_2_register_may_carry_loads(tmp_path):
    register = load_register(_register(
        tmp_path, f"version: 2\ntask_key: L\nlayout: {{arcs: work, sessions: log}}\nroles:\n"
                  f"{ROLES.replace('arcs/{arc}/', 'work/{arc}/')}"), schemas=(1, 2))
    assert (register.task_key, register.layout.arcs) == ("L", "work")


def test_schema_1_does_not_read_its_top_level_keys(tmp_path):
    """"A v1 register loads unchanged" (step 1.2)."""
    register = load_register(_register(
        tmp_path, "version: 1\ntask-key: L\nnotes: anything\nroles:\n  a: {file: x.md}\n"))
    assert register.version == 1 and dict(register) == {"a": {"file": "x.md"}}


def test_the_handoff_refuses_the_register_before_anything_else(tmp_path, capsys):
    repo = Repo(tmp_path, capsys, top="task-key: L\n")
    repo.payload_path.parent.mkdir(parents=True)
    repo.payload_path.write_text("---\nsession_title: x\n---\n")
    rc, refused = repo.handoff("--payload", str(repo.payload_path), "--arc", P3)
    assert (rc, refused["status"]) == (2, "error") and "task-key is spelled task_key" in refused["reason"]
