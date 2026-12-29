"""`st-handoff --amend` under register schema 2, end to end (session-arcs step 1.7, slice C; AB-D21 (6)).

**An amend is a regions-only handoff.** It files tasks (append blocks) and checks tasks off
(`checkoffs:`) — and nothing else: a `replace` block, a checkoff role written as a block, a
`log-entry` section, a `session_title` with a value and a `phase:` are each refused in their own
words, and so is an amend that would change nothing. A blank `session_title:` is no title — the rule
the schema-2 parser already has for a blank `phase:`.

**It writes no entry, mints no number, leaves `LATEST` alone — and does not write `arc.yaml`**, so
the arc's harvest boundary stays where its last handoff put it: work committed between that handoff
and the amend is still the next `st-harvest --arc`'s, and the amend's own commit, which touches only
files a handoff writes, is dropped from it.

**Its commit** is `chore(session-handoff): session <newest entry's handle> — amend` — an arc's
highest entry, or outside an arc the entry `LATEST` names — with the run's `Handoff-Run` trailer. The
handle is read at PROMOTE. With no entry to name the amend is refused.

**It runs where a handoff runs** — the same branch and arc guards at stage and at promote, the same
clean-tree precondition (`sessions/` and `arc.yaml` included: the amend reads them for its handle
and its filing key), the same task rules. Its mode travels in the run directory (`mode`), so the
promote is `--id <handle>` alone; `--amend` beside `--id` or `--abort` is refused.

Every refusal is asserted by its OWN sentence. A promote-time fixture COMMITS the change that makes
the run wrong — left uncommitted, the precondition answers first.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import io
import json
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from sessiontracking.arc import ArcMeta, dump_arc, load_arc
from sessiontracking.handoff import cli as handoff_cli
from sessiontracking.handoff import harvest, schema2

ROLES = """\
  current-status:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  decisions:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: decisions}
    write_mode: append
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
CONTEXT = ("# Context\n\n<!-- ref:current-status -->\nold status\n<!-- /ref:current-status -->\n\n"
           "<!-- ref:decisions -->\n- an old decision\n<!-- /ref:decisions -->\n")
SHARED_TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 Foo\n- [x] T-2 Bar, done\n<!-- /ref:backlog -->\n"
ZZ_TASKS = "# ZZ\n\n<!-- arc:backlog -->\n- [ ] ZZ-1 first\n- [ ] ZZ-3 third\n<!-- /arc:backlog -->\n"
EX_TASKS = "# EX\n\n<!-- arc:backlog -->\n- [ ] EX-1 first\n- [ ] EX-2 second\n<!-- /arc:backlog -->\n"
ZZ, EX, BARE = "oficina-p3", "expenses", "bare"
ARCS = {ZZ: ("ZZ", "feat/p3"), EX: ("EX", "feat/ex"), BARE: ("BA", "feat/ba")}
NOW = datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone(timedelta(hours=-3)))
FAKE_BASE = "0123456789abcdef"

# The amend's refusals, each by its own words.
REPLACES = "replaces a region, and an amend only adds to what a handoff wrote"
CHECKOFF_BLOCK = "is worked through `checkoffs:`, not a block"
NO_ENTRY_SECTION = "an amend writes no session entry"
NO_TITLE = "session_title: an amend has no title of its own"
NO_PHASE = "phase: an amend does not write arc.yaml"
NOTHING = "this amend would change nothing"
NO_ARC_ENTRY = "has no session entry yet"
NO_SESSION_YET = "there is no session outside any arc yet"
FLAG_BESIDE_A_HANDLE = "--amend goes with --payload"
# The handoff's own refusals, which an amend meets unchanged.
ARC_SCOPED = "is arc-scoped — one file per tracking arc — and this handoff names no arc"
WRONG_KEY = "but this session files under ZZ"
TAKEN = "task ZZ-1 is already on a task line in arcs/oficina-p3/tasks.md"
NOWHERE = "checkoff ZZ-99 matches no open task line in any task file"
ARC_HAS_NONE = "is created with the arc, by `st-arc start`"
STALE_LATEST = "LATEST is stale"


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(schema2, "now", lambda: NOW)


def _arc_yaml(name: str, **changes) -> str:
    key, branch = ARCS[name]
    fields = dict(key=key, status="open", branch=branch, created=date(2026, 12, 1)) | changes
    return dump_arc(ArcMeta(**fields))


class Repo:
    """A schema-2 repository at `<project>/.tracking`, three arcs committed on `main` — so every
    branch holds every arc's folder — and the checkout on `feat/p3`. `bare` has no task file."""

    def __init__(self, tmp_path: Path, capsys):
        self.root, self.capsys = tmp_path / "repo", capsys
        self.tracking = self.root / ".tracking"
        (self.tracking / "handoff").mkdir(parents=True)
        (self.tracking / "handoff" / "registry.yaml").write_text(f"version: 2\nroles:\n{ROLES}")
        (self.tracking / "context.md").write_text(CONTEXT)
        (self.tracking / "tasks.md").write_text(SHARED_TASKS)
        for name in ARCS:
            self.arc(name).mkdir(parents=True)
            (self.arc(name) / "arc.yaml").write_text(_arc_yaml(name))
        (self.arc(ZZ) / "tasks.md").write_text(ZZ_TASKS)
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

    def sessions(self, arc=None) -> Path:
        return (self.arc(arc) if arc else self.tracking) / "sessions"

    def entries(self, arc=None) -> list:
        folder = self.sessions(arc)
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []

    def runs(self, status: str) -> list:
        folder = self.tracking / "local" / "handoff-runs"
        return sorted(p.name for p in folder.iterdir() if p.name.endswith(f"-{status}")) if folder.is_dir() else []

    # -- git --
    def git(self, *args: str, check: bool = True) -> str:
        done = subprocess.run(["git", *args], cwd=self.root, capture_output=True, encoding="utf-8")
        if check and done.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
        return done.stdout.strip() if check else f"{done.returncode}"

    def commit_all(self, message: str) -> None:
        self.git("add", "--all", ".tracking", ".gitignore")
        self.git("commit", "-q", "-m", message)

    def commit_work(self, message: str) -> None:
        """A project commit: a file outside the tracking root."""
        code = self.root / "code.txt"
        code.write_text((code.read_text() if code.exists() else "") + f"{message}\n")
        self.git("add", "code.txt")
        self.git("commit", "-q", "-m", message)

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def subject(self) -> str:
        return self.git("log", "-1", "--format=%s")

    def trailer(self) -> str:
        return self.git("log", "-1", "--format=%(trailers:key=Handoff-Run,valueonly)")

    def dirty(self) -> str:
        return self.git("status", "--porcelain")

    def committed_files(self) -> list:
        return sorted(self.git("show", "--name-only", "--format=", "HEAD").splitlines())

    # -- the commands --
    def handoff(self, *args: str):
        rc = handoff_cli.main(["--repo-root", str(self.root), *args])
        return rc, json.loads(self.capsys.readouterr().out)

    def hand_off(self, sections: str = "", *, arc=ZZ, title: str = "A session") -> dict:
        """A whole (non-amend) handoff, staged and promoted."""
        next_slot = "" if arc else "\n### next\n- then more\n"
        self._write_payload(f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\nDone.\n\n"
                            f"### what_was_done\n- worked\n{next_slot}\n{sections}")
        rc, staged = self.handoff("--payload", str(self.payload_path), *(["--arc", arc] if arc else []))
        assert (rc, staged["status"]) == (0, "stage_ok"), staged
        rc, done = self.promote(staged["handle"])
        assert (rc, done["status"]) == (0, "committed"), done
        return done

    def amend(self, sections: str = "", *, arc=ZZ, checkoffs: str = "", front: str = ""):
        """Stage an amend."""
        listed = f"checkoffs: [{checkoffs}]\n" if checkoffs else ""
        self._write_payload(f"---\n{front}{listed}---\n{sections}")
        return self.handoff("--payload", str(self.payload_path), "--amend", *(["--arc", arc] if arc else []))

    def promote(self, handle: str):
        return self.handoff("--id", handle)

    def amend_through(self, sections: str = "", **stage) -> dict:
        rc, staged = self.amend(sections, **stage)
        assert (rc, staged["status"]) == (0, "stage_ok"), staged
        rc, done = self.promote(staged["handle"])
        assert (rc, done["status"]) == (0, "committed"), done
        return done

    def _write_payload(self, text: str) -> None:
        self.payload_path.parent.mkdir(parents=True, exist_ok=True)
        self.payload_path.write_text(text, encoding="utf-8")


def _arc_tasks(*lines: str) -> str:
    return "## role: arc-backlog\n" + "".join(f"{line}\n" for line in lines)


def _shared_tasks(*lines: str) -> str:
    return "## role: backlog\n" + "".join(f"{line}\n" for line in lines)


def _on_main_with_latest(repo: Repo, stem: str = "143-the-last-legacy-session") -> None:
    """Outside any arc, with ``LATEST`` naming an entry — as migration (5.2) seeds it."""
    repo.git("checkout", "-q", "main")
    repo.sessions().mkdir()
    (repo.sessions() / "LATEST").write_text(f"{stem}\n")
    repo.commit_all("seed LATEST")


def _refused_amend(repo: Repo, sections: str = "", *, rc: int = 2, status: str = "validation_failed",
                   **stage) -> str:
    """The amend stage's refusal reason — after checking that nothing tracked moved."""
    before = repo.head()
    got, refused = repo.amend(sections, **stage)
    assert (got, refused["status"]) == (rc, status), refused
    assert repo.head() == before and repo.dirty() == ""
    return refused["reason"]


# ---- what an amend writes, and what it leaves alone ----------------------------------------------

def test_an_arc_amend_files_and_checks_off_in_one_commit_titled_by_the_newest_entry(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.hand_off(title="First")
    arc_yaml, entries, before = (repo.arc(ZZ) / "arc.yaml").read_text(), repo.entries(ZZ), repo.head()

    rc, staged = repo.amend(_arc_tasks("- [ ] ZZ-4 forgotten"), checkoffs="EX-1")
    assert (rc, staged["status"], staged["entry"], staged["amend"]) == (0, "stage_ok", None, True)
    assert staged["regions"] == ["arc-backlog", "arc-done"]
    assert (Path(staged["run_dir"]) / "mode").read_text() == "amend"
    assert repo.head() == before and repo.dirty() == ""

    rc, done = repo.promote(staged["handle"])          # no --amend: the run directory says it

    assert (rc, done["status"], done["entry"], done["amend"]) == (0, "committed", "ZZ#1", True)
    assert repo.subject() == "chore(session-handoff): session ZZ#1 — amend"
    assert repo.trailer() == staged["handle"]
    assert repo.git("rev-parse", "HEAD~1") == before       # ONE commit
    assert repo.committed_files() == [".tracking/arcs/expenses/tasks.md", ".tracking/arcs/oficina-p3/tasks.md"]
    assert repo.tasks(ZZ).read_text() == ZZ_TASKS.replace("- [ ] ZZ-3 third\n", "- [ ] ZZ-3 third\n- [ ] ZZ-4 forgotten\n")
    assert "- [x] EX-1 first\n" in repo.tasks(EX).read_text()
    assert (repo.arc(ZZ) / "arc.yaml").read_text() == arc_yaml and repo.entries(ZZ) == entries
    assert repo.dirty() == ""


def test_a_handoff_reports_that_it_is_not_an_amend(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    assert repo.hand_off()["amend"] is False


def test_an_amend_outside_any_arc_is_titled_by_the_entry_latest_names(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _on_main_with_latest(repo)

    done = repo.amend_through(_shared_tasks("- [ ] T-7 forgotten"), arc=None, checkoffs="T-1")

    assert (done["entry"], done["amend"]) == ("s143", True)
    assert repo.subject() == "chore(session-handoff): session s143 — amend"
    assert repo.committed_files() == [".tracking/tasks.md"]
    assert repo.entries() == ["LATEST"] and (repo.sessions() / "LATEST").read_text() == "143-the-last-legacy-session\n"
    assert "- [x] T-1 Foo\n" in repo.tasks().read_text() and "- [ ] T-7 forgotten\n" in repo.tasks().read_text()


def test_an_amend_is_titled_by_the_arcs_highest_entry(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.sessions(ZZ).mkdir()
    (repo.sessions(ZZ) / "007-Renamed By Hand.md").write_text("---\nhandle: ZZ#7\ntitle: Before\nwritten: 2026-01-01T00:00:00+00:00\nsummary: |-\n  before\n---\n")
    repo.commit_all("an entry from before")
    assert repo.amend_through(checkoffs="ZZ-1")["entry"] == "ZZ#7"
    assert repo.subject() == "chore(session-handoff): session ZZ#7 — amend"


def test_the_entry_an_amend_is_titled_by_is_read_at_promote(tmp_path, capsys):
    """A handoff that lands between the amend's stage and its promote is the newest entry then."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off(title="First")
    _, staged = repo.amend(checkoffs="ZZ-1")
    repo.hand_off(title="Second")

    rc, done = repo.promote(staged["handle"])

    assert (rc, done["entry"]) == (0, "ZZ#2") and repo.subject() == "chore(session-handoff): session ZZ#2 — amend"


def test_a_non_task_append_is_amended_too(tmp_path, capsys):
    """AB-D21 (6) allows append roles, not only the ones that file tasks."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    repo.amend_through("## role: decisions\n- a decision the handoff forgot\n")
    assert "- an old decision\n- a decision the handoff forgot\n" in (repo.tracking / "context.md").read_text()
    assert repo.committed_files() == [".tracking/context.md"]


def test_two_amends_to_one_entry_both_commit(tmp_path, capsys):
    """Their subjects are identical: only the trailer tells them apart — a title match would report
    the second as already committed."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    first = repo.amend_through(checkoffs="ZZ-1")
    after_first = repo.head()

    second = repo.amend_through(checkoffs="ZZ-3")

    assert repo.git("rev-parse", "HEAD~1") == after_first
    assert repo.git("log", "-2", "--format=%s").splitlines() == ["chore(session-handoff): session ZZ#1 — amend"] * 2
    assert repo.trailer() == second["handle"] != first["handle"]
    assert "- [x] ZZ-3 third\n" in repo.tasks(ZZ).read_text()


def test_a_repeated_amend_promote_reports_its_commit_and_that_it_was_an_amend(tmp_path, capsys):
    """The crash: the commit landed, the run directory was never renamed."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    done = repo.amend_through(checkoffs="ZZ-1")
    Path(done["run_dir"]).rename(done["run_dir"][:-len("-success")] + "-pending")
    after = repo.head()

    rc, again = repo.promote(done["handle"])

    assert (rc, again["status"], again["entry"], again["amend"]) == (0, "committed", "ZZ#1", True)
    assert again["run_dir"].endswith("-success") and repo.head() == after


# ---- the harvest boundary does not move ----------------------------------------------------------

def _harvest(repo: Repo, arc: str = ZZ) -> tuple:
    out, err = io.StringIO(), io.StringIO()   # main binds its default streams at import
    rc = harvest.main(["--repo-root", str(repo.root), "--arc", arc], out=out, err=err)
    return rc, out.getvalue(), err.getvalue()


def test_an_amend_leaves_the_harvest_boundary_where_the_handoff_put_it(tmp_path, capsys):
    """Work committed between the handoff and the amend is still the next harvest's; the amend's own
    commit, touching only a handoff's files, is not listed."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off(title="First")
    boundary = load_arc(repo.arc(ZZ) / "arc.yaml").last_handoff_head
    repo.commit_work("work between the handoff and the amend")
    repo.amend_through(_arc_tasks("- [ ] ZZ-4 forgotten"), checkoffs="T-1")
    repo.commit_work("work after the amend")

    assert _harvest(repo) == (0, "work after the amend\nwork between the handoff and the amend\n", "")
    assert load_arc(repo.arc(ZZ) / "arc.yaml").last_handoff_head == boundary


# ---- what an amend may carry -----------------------------------------------------------------------

def test_an_amend_may_not_replace_a_region(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    reason = _refused_amend(repo, f"## role: current-status base: {FAKE_BASE}\nnew status\n")
    assert f"role 'current-status' (mode=replace) {REPLACES}" in reason


def test_an_amend_checks_off_through_checkoffs_not_a_block(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    reason = _refused_amend(repo, "## role: done\n- [x] T-1 Foo\n")
    assert f"role 'done' (mode=checkoff) {CHECKOFF_BLOCK}" in reason


def test_an_amend_writes_no_entry(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    reason = _refused_amend(repo, "## role: log-entry\n\n### summary\nMore.\n\n### what_was_done\n- more\n",
                            checkoffs="ZZ-1")
    assert NO_ENTRY_SECTION in reason


@pytest.mark.parametrize("front, refused", [("session_title: Forgot one\n", True), ("session_title:\n", False),
                                            ("session_title:   \n", False)],
                         ids=["a-title", "blank", "spaces"])
def test_an_amend_has_no_title_of_its_own_and_a_blank_one_is_none(tmp_path, capsys, front, refused):
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    if refused:
        assert NO_TITLE in _refused_amend(repo, front=front, checkoffs="ZZ-1")
    else:
        repo.amend_through(front=front, checkoffs="ZZ-1")


def test_an_amend_does_not_set_a_phase(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    assert NO_PHASE in _refused_amend(repo, front="phase: ZZ — later\n", checkoffs="ZZ-1")


@pytest.mark.parametrize("sections, checkoffs", [("", ""), ("## role: decisions\n\n  \n", ""), ("", " ")],
                         ids=["empty", "a-blank-block", "empty-checkoffs"])
def test_an_amend_that_would_change_nothing_is_refused(tmp_path, capsys, sections, checkoffs):
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    assert NOTHING in _refused_amend(repo, sections, checkoffs=checkoffs)


def test_an_arc_scoped_block_in_an_amend_needs_the_arc(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    assert f"role 'arc-backlog' {ARC_SCOPED}" in _refused_amend(repo, _arc_tasks("- [ ] ZZ-4 x"), arc=None)


def test_amend_beside_a_handle_is_refused_and_the_run_waits(tmp_path, capsys):
    """The mode is fixed at stage and travels in the run directory."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    _, staged = repo.amend(checkoffs="ZZ-1")
    before = repo.head()

    for verb in ("--id", "--abort"):
        rc, refused = repo.handoff(verb, staged["handle"], "--amend")
        assert (rc, refused["status"]) == (2, "error") and FLAG_BESIDE_A_HANDLE in refused["reason"]
    assert repo.head() == before and repo.runs("pending") == [Path(staged["run_dir"]).name]

    rc, done = repo.promote(staged["handle"])
    assert (rc, done["status"], done["amend"]) == (0, "committed", True)


# ---- an amend runs where a handoff runs --------------------------------------------------------

@pytest.mark.parametrize("case", ["detached", "detached-no-arc", "off-its-branch", "closed", "forgotten-arc"])
def test_an_amend_is_refused_at_stage_where_a_handoff_is(tmp_path, capsys, case):
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    arc = None if case in ("detached-no-arc", "forgotten-arc") else ZZ
    if case.startswith("detached"):
        repo.git("checkout", "-q", "--detach")
    elif case == "off-its-branch":
        repo.git("checkout", "-q", "main")
    elif case == "closed":
        (repo.arc(ZZ) / "arc.yaml").write_text(_arc_yaml(ZZ, status="closed"))
        repo.commit_all("close the arc")
    status = "arc_error" if case in ("closed", "forgotten-arc") else "branch_error"

    reason = _refused_amend(repo, rc=1, status=status, arc=arc, checkoffs="ZZ-1")

    says = {"detached": "detached HEAD", "detached-no-arc": "detached HEAD", "off-its-branch": "'main'",
            "closed": "arc 'oficina-p3' is closed", "forgotten-arc": "branch 'feat/p3' is bound to the open arc"}
    assert says[case] in reason
    assert repo.payload_path.exists() and repo.runs("pending") == [] and repo.runs("failed") == []


def test_a_branch_change_between_an_amends_stage_and_promote_is_refused_and_the_run_waits(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    _, staged = repo.amend(checkoffs="ZZ-1")
    repo.git("checkout", "-q", "main")
    before = repo.head()

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"], refused["amend"]) == (1, "branch_error", True)
    assert "'main'" in refused["reason"] and refused["run_dir"].endswith("-pending")
    assert repo.head() == before and repo.dirty() == ""
    repo.git("checkout", "-q", "feat/p3")
    assert repo.promote(staged["handle"])[1]["status"] == "committed"


def test_an_arc_closed_between_an_amends_stage_and_promote_is_refused(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    _, staged = repo.amend(checkoffs="ZZ-1")
    (repo.arc(ZZ) / "arc.yaml").write_text(_arc_yaml(ZZ, status="closed"))
    repo.commit_all("close the arc")
    before = repo.head()

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "arc_error") and "arc 'oficina-p3' is closed" in refused["reason"]
    assert repo.head() == before and repo.dirty() == "" and "- [ ] ZZ-1 first" in repo.tasks(ZZ).read_text()


def _staged_outside_any_arc(repo: Repo) -> dict:
    """A no-arc amend staged on ``main``, LATEST seeded."""
    _on_main_with_latest(repo)
    rc, staged = repo.amend(arc=None, checkoffs="T-1")
    assert (rc, staged["status"]) == (0, "stage_ok"), staged
    return staged


def _refused_at_promote(repo: Repo, staged: dict, status: str) -> str:
    """The promote's refusal reason — after checking that the run waits and nothing moved."""
    before = repo.head()
    rc, refused = repo.promote(staged["handle"])
    assert (rc, refused["status"], refused["amend"]) == (1, status, True), refused
    assert refused["run_dir"].endswith("-pending") and repo.head() == before and repo.dirty() == ""
    assert "- [ ] T-1 Foo" in repo.tasks().read_text()
    return refused["reason"]


def test_a_detached_head_between_an_amends_stage_and_promote_is_refused_and_the_run_waits(tmp_path, capsys):
    """Outside an arc: an arc's detached check is made twice, so only this form can be shown to fail."""
    repo = Repo(tmp_path, capsys)
    staged = _staged_outside_any_arc(repo)
    repo.git("checkout", "-q", "--detach")
    assert "detached HEAD" in _refused_at_promote(repo, staged, "branch_error")


def test_an_arc_bound_to_the_branch_between_an_amends_stage_and_promote_is_refused(tmp_path, capsys):
    """A no-arc amend, and by promote an open arc claims the branch: a forgotten --arc."""
    repo = Repo(tmp_path, capsys)
    staged = _staged_outside_any_arc(repo)
    (repo.arc(EX) / "arc.yaml").write_text(_arc_yaml(EX, branch="main"))
    repo.commit_all("bind expenses to main")
    reason = _refused_at_promote(repo, staged, "arc_error")
    assert "branch 'main' is bound to the open arc 'expenses'" in reason


# ---- no entry to name ------------------------------------------------------------------------------

@pytest.mark.parametrize("arc", [ZZ, None], ids=["arc", "no-arc"])
def test_an_amend_with_no_entry_yet_to_name_is_refused(tmp_path, capsys, arc):
    repo = Repo(tmp_path, capsys)
    if arc is None:
        repo.git("checkout", "-q", "main")
    reason = _refused_amend(repo, rc=1, status="tracking_error", arc=arc, checkoffs="T-1")
    if arc:
        assert f"arc 'oficina-p3' {NO_ARC_ENTRY}" in reason
    else:
        assert NO_SESSION_YET in reason
    assert "Hand off without --amend" in reason and repo.entries(arc) == []


def test_an_entry_removed_between_an_amends_stage_and_promote_is_refused_at_promote(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    _, staged = repo.amend(checkoffs="ZZ-1")
    repo.git("rm", "-r", "-q", ".tracking/arcs/oficina-p3/sessions")
    repo.git("commit", "-q", "-m", "the entry is gone")
    before = repo.head()

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "tracking_error") and NO_ARC_ENTRY in refused["reason"]
    assert refused["run_dir"].endswith("-failed")
    assert repo.head() == before and repo.dirty() == "" and "- [ ] ZZ-1 first" in repo.tasks(ZZ).read_text()


def test_an_amend_refuses_a_stale_latest(tmp_path, capsys):
    """LATEST behind an entry already in the folder: which entry is the newest is not known."""
    repo = Repo(tmp_path, capsys)
    _on_main_with_latest(repo, "143-old")
    (repo.sessions() / "144-foo.md").write_text("---\nhandle: s144\ntitle: Before\nwritten: 2026-01-01T00:00:00+00:00\nsummary: |-\n  before\n---\n")
    repo.commit_all("a stale LATEST")
    assert STALE_LATEST in _refused_amend(repo, rc=1, status="tracking_error", arc=None, checkoffs="T-1")


# ---- the task rules, unchanged ---------------------------------------------------------------------

@pytest.mark.parametrize("sections, checkoffs, says",
                         [(_arc_tasks("- [ ] T-7 general"), "", WRONG_KEY), (_arc_tasks("- [ ] ZZ-1 again"), "", TAKEN),
                          ("", "ZZ-99", NOWHERE)],
                         ids=["wrong-key", "id-taken", "checkoff-nowhere"])
def test_an_amend_meets_the_task_rules_of_a_handoff(tmp_path, capsys, sections, checkoffs, says):
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    assert says in _refused_amend(repo, sections, rc=1, status="payload_error", checkoffs=checkoffs)


def test_an_amend_filing_to_an_arc_with_no_task_file_is_refused_naming_st_arc_start(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "-b", "feat/ba", "main")
    repo.hand_off(arc=BARE)
    reason = _refused_amend(repo, _arc_tasks("- [ ] BA-1 first"), rc=1, status="tracking_error", arc=BARE)
    assert "arcs/bare/tasks.md" in reason and ARC_HAS_NONE in reason


def test_an_amend_checks_off_in_another_arcs_file_from_outside_any_arc(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _on_main_with_latest(repo)
    repo.amend_through(arc=None, checkoffs="EX-2")
    assert "- [x] EX-2 second\n" in repo.tasks(EX).read_text()
    assert repo.committed_files() == [".tracking/arcs/expenses/tasks.md"]


# ---- the transaction: precondition and rollback ---------------------------------------------------

@pytest.mark.parametrize("what", ["a-stray-entry", "arc-yaml", "another-arcs-task-file"])
def test_an_amend_is_refused_by_the_precondition(tmp_path, capsys, what):
    """`sessions/` and `arc.yaml` are read for the commit's handle and the filing key; every task
    file, because a checkoff may land in any of them."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    _, staged = repo.amend(_arc_tasks("- [ ] ZZ-4 forgotten"), checkoffs="EX-1")
    dirt = {"a-stray-entry": repo.sessions(ZZ) / "009-left-over.md", "arc-yaml": repo.arc(ZZ) / "arc.yaml",
            "another-arcs-task-file": repo.tasks(EX)}[what]
    dirt.write_text((dirt.read_text() if dirt.exists() else "") + "# a hand edit\n")
    before = repo.head()

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "failed") and "precondition" in refused["reason"]
    assert repo.head() == before and dirt.read_text().endswith("# a hand edit\n")
    assert "ZZ-4" not in repo.tasks(ZZ).read_text()


@pytest.mark.parametrize("where", ["before-add", "at-commit"])
def test_a_failed_amend_leaves_the_store_at_head(tmp_path, capsys, monkeypatch, where):
    repo = Repo(tmp_path, capsys)
    repo.hand_off()
    _, staged = repo.amend(_arc_tasks("- [ ] ZZ-4 forgotten"), checkoffs="EX-1, T-1")
    before = repo.head()
    if where == "at-commit":
        hook = repo.root / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
    else:
        write_regions = schema2._write_all

        def write_then_fail(base, modified):
            write_regions(base, modified)
            raise OSError("disk full")
        monkeypatch.setattr(schema2, "_write_all", write_then_fail)

    rc, failed = repo.promote(staged["handle"])

    assert (rc, failed["status"], failed["amend"]) == (1, "failed", True)
    assert "apply/commit failed" in failed["reason"] and "ROLLBACK FAILED" not in failed["reason"]
    assert repo.head() == before and repo.dirty() == ""
    assert (repo.tasks().read_text(), repo.tasks(ZZ).read_text(), repo.tasks(EX).read_text()) == (
        SHARED_TASKS, ZZ_TASKS, EX_TASKS)
    assert "**Status**: rolled back" in (Path(failed["run_dir"]) / "report.md").read_text(encoding="utf-8")
