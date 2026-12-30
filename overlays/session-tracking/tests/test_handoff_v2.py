"""The handoff under register schema 2, end to end (session-arcs step 1.6; ARC-D5, ARC-D6, ARC-D12,
AB-D15, AB-D18, AB-D19, AB-D20).

Every test drives the real `st-handoff` (in-process) over a real git repository whose tracking root
is `<project>/.tracking`, named by `git config sessiontracking.root` — so a schema-2 register is
also seen running at a non-default root.

The arc `oficina-p3` (key `P3`) is bound to branch `feat/p3`; its folder is committed on `main`, so
every branch in these tests HAS it — a bound-branch refusal here is the guard's, never a missing
file's.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import hashlib
import io
import json
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from sessiontracking.arc import ArcMeta, dump_arc, load_arc
from sessiontracking.entry import parse_entry
from sessiontracking.handoff import cli as handoff_cli
from sessiontracking.handoff import harvest, rotation, schema2
from sessiontracking.resume import cli as resume_cli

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
  tasks-append:
    scope: shared
    file: tasks.md
    locator: {type: ref_block, key: backlog}
    write_mode: append
  tasks-checkoff:
    scope: shared
    file: tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
"""
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nold status\n<!-- /ref:current-status -->\n"
ARC_CONTEXT = "# P3\n\n<!-- arc:status -->\nold arc status\n<!-- /arc:status -->\n"
TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] (T-99) Foo\n<!-- /ref:backlog -->\n"
ARC = "oficina-p3"
#: The STAGE's refusal of uncommitted tracking files (T-227 (a)); ``{}`` the repository, then the files it names as git
#: names them there (4.2-5, mend 9).
UNCOMMITTED_AT_THE_STAGE = ("precondition: tracking files have uncommitted changes in {}: {} — commit them there (or "
                            "restore them), then stage again. No tracking file was written; the payload is where it "
                            "was.")
BRT = timezone(timedelta(hours=-3))
#: Microseconds on purpose: the entry is written to the second.
NOW = datetime(2026, 12, 6, 14, 3, 22, 987654, tzinfo=BRT)


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(schema2, "now", lambda: NOW)


def _arc_yaml(**changes) -> str:
    fields = dict(key="P3", status="open", branch="feat/p3", created=date(2026, 12, 1))
    fields.update(changes)
    return dump_arc(ArcMeta(**fields))


class Repo:
    def __init__(self, tmp_path: Path, capsys, *, commit: bool = True):
        self.root, self.capsys = tmp_path / "repo", capsys
        self.tracking = self.root / ".tracking"
        self.arc_dir = self.tracking / "arcs" / ARC
        (self.tracking / "handoff").mkdir(parents=True)
        self.arc_dir.mkdir(parents=True)
        (self.tracking / "handoff" / "registry.yaml").write_text(REGISTRY)
        (self.tracking / "context.md").write_text(CONTEXT)
        (self.tracking / "tasks.md").write_text(TASKS)
        (self.arc_dir / "arc.yaml").write_text(_arc_yaml())
        (self.arc_dir / "context.md").write_text(ARC_CONTEXT)
        (self.root / ".gitignore").write_text(".tracking/local/\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.git("config", "--local", "sessiontracking.root", str(self.tracking))
        if commit:
            self.commit_all("init")
            self.git("checkout", "-q", "-b", "feat/p3")
        self.payload_path = self.tracking / "local" / "pending.md"

    # -- git --
    def git(self, *args: str, check: bool = True) -> str:
        done = subprocess.run(["git", *args], cwd=self.root, capture_output=True, encoding="utf-8")
        if check and done.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
        return done.stdout.strip() if check else f"{done.returncode}"

    def commit_all(self, message: str) -> None:
        self.git("add", ".")
        self.git("commit", "-q", "-m", message)

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def dirty(self) -> str:
        return self.git("status", "--porcelain")

    # -- the commands --
    def handoff(self, *args: str):
        rc = handoff_cli.main(["--repo-root", str(self.root), *args])
        return rc, json.loads(self.capsys.readouterr().out)

    def fetch(self, role: str, arc=None) -> str:
        argv = ["--repo-root", str(self.root), "--region", role] + (["--arc", arc] if arc else [])
        assert resume_cli.main(argv) == 0
        return self.capsys.readouterr().out.splitlines()[0][len("base: "):]

    def stage(self, title: str = "Criterion 3 measured", *, arc=None, sections: str = "",
              front: str = "", summary: str = "What happened.", extra: tuple = ()):
        next_slot = "" if arc else "\n### next\n- then more\n"
        self.payload_path.parent.mkdir(parents=True, exist_ok=True)
        self.payload_path.write_text(
            f"---\nsession_title: {title}\n{front}---\n## role: log-entry\n\n### summary\n{summary}\n\n"
            f"### what_was_done\n- worked\n{next_slot}\n{sections}", encoding="utf-8")
        flags = ["--arc", arc] if arc else []
        return self.handoff("--payload", str(self.payload_path), *flags, *extra)

    def promote(self, handle: str):
        return self.handoff("--id", handle)

    def hand_off(self, title: str = "Criterion 3 measured", **stage) -> dict:
        rc, staged = self.stage(title, **stage)
        assert (rc, staged["status"]) == (0, "stage_ok"), staged
        rc, done = self.promote(staged["handle"])
        assert (rc, done["status"]) == (0, "committed"), done
        return done

    # -- what is on disk --
    def sessions(self, arc=None) -> Path:
        return (self.arc_dir if arc else self.tracking) / "sessions"

    def entries(self, arc=None) -> list:
        folder = self.sessions(arc)
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def _arc_block(repo: Repo, text: str = "new arc status") -> str:
    return f"## role: arc-status base: {repo.fetch('arc-status', ARC)}\n{text}\n"


def _shared_block(repo: Repo, text: str = "new status") -> str:
    return f"## role: current-status base: {repo.fetch('current-status')}\n{text}\n"


# ---- an arc's handoff -----------------------------------------------------------------------------

def test_an_arc_handoff_writes_its_entry_its_region_and_its_boundary_in_one_commit(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    before = repo.head()

    rc, staged = repo.stage(arc=ARC, sections=_arc_block(repo), front="phase: P3 — criterion 3\n")
    assert (rc, staged["status"]) == (0, "stage_ok")
    assert staged["handle"].startswith("handoff-") and staged["session_number"] is None
    assert staged["entry"] is None                        # minted at promote, not promised at stage
    assert staged["regions"] == ["arc-status", "log-entry"]
    assert repo.head() == before and repo.dirty() == ""   # a stage writes nothing tracked

    rc, done = repo.promote(staged["handle"])
    assert (rc, done["status"], done["entry"]) == (0, "committed", "P3#1")

    entry_file = repo.sessions(ARC) / "001-criterion-3-measured.md"
    assert repo.entries(ARC) == [entry_file.name]
    text = entry_file.read_text(encoding="utf-8")
    assert "written: 2026-12-06T14:03:22-03:00\n" in text       # to the second, with its offset
    entry = parse_entry(text, source=str(entry_file))
    assert (entry.handle, entry.title, entry.summary) == ("P3#1", "Criterion 3 measured", "What happened.")
    assert entry.body == "### What Was Done\n\n- worked\n"

    meta = load_arc(repo.arc_dir / "arc.yaml")
    assert meta.last_handoff_head == before                # the HEAD the handoff committed on top of
    assert meta.phase == "P3 — criterion 3"
    assert "<!-- arc:status -->\nnew arc status\n<!-- /arc:status -->" in (repo.arc_dir / "context.md").read_text()

    assert repo.git("log", "-1", "--format=%s") == "chore(session-handoff): session P3#1 — Criterion 3 measured"
    assert repo.git("log", "-1", "--format=%(trailers:key=Handoff-Run,valueonly)") == staged["handle"]
    assert repo.git("rev-parse", "HEAD~1") == before       # ONE commit
    assert sorted(repo.git("show", "--name-only", "--format=", "HEAD").splitlines()) == [
        ".tracking/arcs/oficina-p3/arc.yaml", ".tracking/arcs/oficina-p3/context.md",
        ".tracking/arcs/oficina-p3/sessions/001-criterion-3-measured.md"]
    assert repo.dirty() == ""


def test_an_arcs_second_handoff_takes_the_next_number_and_moves_the_boundary(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.hand_off("First", arc=ARC, front="phase: one\n")
    first_commit = repo.head()

    assert repo.hand_off("Second", arc=ARC)["entry"] == "P3#2"

    assert repo.entries(ARC) == ["001-first.md", "002-second.md"]
    meta = load_arc(repo.arc_dir / "arc.yaml")
    assert meta.last_handoff_head == first_commit
    assert meta.phase == "one"                             # no phase: in the payload — the arc keeps its own


def test_an_arcs_number_comes_from_its_highest_entry_not_from_how_many_there_are(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    (repo.sessions(ARC)).mkdir()
    (repo.sessions(ARC) / "007-Renamed By Hand.md").write_text("---\nhandle: P3#7\ntitle: Before\nwritten: 2026-01-01T00:00:00+00:00\nsummary: |-\n  before\n---\n")
    repo.commit_all("an entry from before")
    assert repo.hand_off(arc=ARC)["entry"] == "P3#8"


def test_the_boundary_a_handoff_records_is_the_one_harvest_reads(tmp_path, capsys):
    """The seam between the two commands: after a real handoff, the next harvest credits the work
    done since — and neither that handoff's commit nor what came before it."""
    repo = Repo(tmp_path, capsys)
    (repo.root / "code.txt").write_text("1\n")
    repo.commit_all("work the first handoff credits")
    repo.hand_off("First", arc=ARC)
    (repo.root / "code.txt").write_text("2\n")
    repo.commit_all("work since the first handoff")

    out, err = io.StringIO(), io.StringIO()   # main binds its default streams at import
    assert harvest.main(["--repo-root", str(repo.root), "--arc", ARC], out=out, err=err) == 0

    assert (out.getvalue(), err.getvalue()) == ("work since the first handoff\n", "")


# ---- a handoff outside any arc --------------------------------------------------------------------

def test_a_no_arc_handoff_writes_its_entry_and_latest(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    before = repo.head()

    done = repo.hand_off("Housekeeping", sections=_shared_block(repo))

    assert done["entry"] == "s1"
    assert repo.entries() == ["001-housekeeping.md", "LATEST"]
    assert (repo.sessions() / "LATEST").read_text() == "001-housekeeping\n"
    entry = parse_entry((repo.sessions() / "001-housekeeping.md").read_text(encoding="utf-8"), source="x")
    assert entry.handle == "s1" and entry.body.endswith("### Next\n\n- then more\n")
    assert repo.git("log", "-1", "--format=%s") == "chore(session-handoff): session s1 — Housekeeping"
    assert repo.git("rev-parse", "HEAD~1") == before and repo.dirty() == ""
    assert load_arc(repo.arc_dir / "arc.yaml").last_handoff_head is None      # no arc's boundary moved

    assert repo.hand_off("More housekeeping")["entry"] == "s2"
    assert (repo.sessions() / "LATEST").read_text() == "002-more-housekeeping\n"


def test_a_no_arc_number_continues_from_latest_with_no_entry_file_before_it(tmp_path, capsys):
    """Migration (5.2) seeds LATEST with the last legacy session number; no file needs to exist."""
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    repo.sessions().mkdir()
    (repo.sessions() / "LATEST").write_text("143-the-last-legacy-session\n")
    repo.commit_all("seed LATEST")
    assert repo.hand_off("First on schema 2")["entry"] == "s144"
    assert repo.entries() == ["144-first-on-schema-2.md", "LATEST"]
    assert (repo.sessions() / "LATEST").read_text() == "144-first-on-schema-2\n"


# ---- the number is unique, not just the file name -------------------------------------------------

def test_a_latest_behind_an_entry_already_there_is_refused_whatever_the_new_title(tmp_path, capsys):
    """Exclusive creation alone would not catch it: `144-bar.md` is a new NAME beside `144-foo.md`."""
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    repo.sessions().mkdir()
    (repo.sessions() / "LATEST").write_text("143-old\n")
    (repo.sessions() / "144-foo.md").write_text("---\nhandle: s144\ntitle: Before\nwritten: 2026-01-01T00:00:00+00:00\nsummary: |-\n  before\n---\n")
    repo.commit_all("a stale LATEST")
    before = repo.head()

    rc, refused = repo.stage("Bar")

    assert (rc, refused["status"]) == (1, "tracking_error")
    assert "stale" in refused["reason"] and "144" in refused["reason"]
    assert repo.entries() == ["144-foo.md", "LATEST"] and repo.head() == before and repo.dirty() == ""


def test_the_same_refusal_at_promote_when_the_entry_arrived_after_the_stage(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    repo.sessions().mkdir()
    (repo.sessions() / "LATEST").write_text("143-old\n")
    repo.commit_all("seed LATEST")
    _, staged = repo.stage("Bar")
    (repo.sessions() / "144-foo.md").write_text("arrived by a merge, LATEST not updated\n")
    repo.commit_all("an entry LATEST does not know of")
    before = repo.head()

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "tracking_error")
    assert repo.entries() == ["144-foo.md", "LATEST"] and repo.head() == before and repo.dirty() == ""


def test_an_entry_that_appears_under_the_same_name_mid_transaction_is_not_overwritten(tmp_path, capsys, monkeypatch):
    """The number check runs first and would catch any file that is already there — so the
    exclusive CREATE is only ever the last line of defence, against a file that appears after the
    number was minted (a sync client, a second process). It must still hold."""
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(arc=ARC)
    planted = repo.sessions(ARC) / "001-criterion-3-measured.md"
    write_regions = schema2._write_all

    def write_regions_then_plant(base, modified):
        write_regions(base, modified)
        planted.parent.mkdir(parents=True, exist_ok=True)
        planted.write_text("another writer's entry\n")

    monkeypatch.setattr(schema2, "_write_all", write_regions_then_plant)
    before = repo.head()

    rc, failed = repo.promote(staged["handle"])

    assert (rc, failed["status"]) == (1, "failed") and "apply/commit failed" in failed["reason"]
    assert planted.read_text() == "another writer's entry\n"       # not replaced, and not removed
    assert repo.head() == before


# ---- promote reports who is to fix it ---------------------------------------------------------------

def test_two_sessions_on_one_arc_the_second_to_promote_is_refused_as_the_authors(tmp_path, capsys):
    """ARC-D12's own scenario: both stage against the same text of the arc's status; A promotes; B's
    promote recomputes from the files as they are."""
    repo = Repo(tmp_path, capsys)
    block = _arc_block(repo, "A's status")
    _, staged_a = repo.stage("Session A", arc=ARC, sections=block)
    _, staged_b = repo.stage("Session B", arc=ARC, sections=block.replace("A's status", "B's status"))
    assert repo.promote(staged_a["handle"])[1]["entry"] == "P3#1"
    after_a = repo.head()

    rc, refused = repo.promote(staged_b["handle"])

    assert (rc, refused["status"]) == (1, "payload_error")
    assert "arc-status" in refused["reason"] and f"--arc {ARC}" in refused["reason"]
    assert refused["run_dir"].endswith("-failed")
    assert repo.head() == after_a and repo.entries(ARC) == ["001-session-a.md"] and repo.dirty() == ""


def test_two_sessions_on_one_arc_with_no_region_in_common_both_commit(tmp_path, capsys):
    """The control: with no region block to go stale, the second simply takes the next number —
    which is why the number is minted at promote (ARC-D12)."""
    repo = Repo(tmp_path, capsys)
    _, staged_a = repo.stage("Session A", arc=ARC)
    _, staged_b = repo.stage("Session B", arc=ARC)
    assert repo.promote(staged_a["handle"])[1]["entry"] == "P3#1"
    assert repo.promote(staged_b["handle"])[1]["entry"] == "P3#2"
    assert repo.entries(ARC) == ["001-session-a.md", "002-session-b.md"]


def test_a_verify_failure_at_promote_is_reported_as_the_tools(tmp_path, capsys, monkeypatch):
    from sessiontracking.handoff import orchestrator
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(arc=ARC, sections=_arc_block(repo))

    def broken(*_):
        raise orchestrator.VerifyError("bytes changed outside the region")
    monkeypatch.setattr(orchestrator, "verify", broken)

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "internal_tool_bug")
    assert refused["run_dir"].endswith("-failed") and repo.entries(ARC) == [] and repo.dirty() == ""


# ---- where a handoff may run ----------------------------------------------------------------------

def test_an_arc_handoff_off_its_bound_branch_is_refused_and_nothing_is_staged(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")                     # main HAS the arc's folder

    rc, refused = repo.stage(arc=ARC)

    assert (rc, refused["status"]) == (1, "branch_error")
    assert "feat/p3" in refused["reason"] and "'main'" in refused["reason"] and "st-arc bind" in refused["reason"]
    assert repo.payload_path.exists()                       # the author's text is not consumed
    assert not (repo.tracking / "local" / "handoff-runs").exists()


def test_a_branch_change_between_stage_and_promote_is_refused_and_the_run_waits(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(arc=ARC)
    repo.git("checkout", "-q", "main")
    before = repo.head()

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "branch_error")
    assert refused["run_dir"].endswith("-pending")          # not consumed: the payload is not wrong
    assert repo.head() == before and repo.dirty() == ""

    repo.git("checkout", "-q", "feat/p3")
    rc, done = repo.promote(staged["handle"])
    assert (rc, done["status"], done["entry"]) == (0, "committed", "P3#1")


@pytest.mark.parametrize("arc, says", [(ARC, "st-arc bind"), (None, "belong to no branch"),
                                       ("no-such-arc", "st-arc bind")],
                         ids=["an-arc", "no-arc", "an-arc-whose-folder-is-missing"])
def test_a_detached_head_is_refused_before_the_arc_is_even_looked_up(tmp_path, capsys, arc, says):
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "--detach")

    rc, refused = repo.stage(arc=arc)

    assert (rc, refused["status"]) == (1, "branch_error")   # not "no such arc": the cause is the HEAD
    assert "detached HEAD" in refused["reason"] and says in refused["reason"]
    assert (arc is None) == ("bind" not in refused["reason"])


def test_a_no_arc_handoff_on_an_open_arcs_branch_is_refused_and_says_the_flag(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)                          # on feat/p3, the arc's branch

    rc, refused = repo.stage()

    assert (rc, refused["status"]) == (1, "arc_error")
    assert f"--arc {ARC}" in refused["reason"] and "feat/p3" in refused["reason"]
    assert repo.payload_path.exists() and repo.entries() == []


def test_a_closed_arc_does_not_claim_its_branch(tmp_path, capsys):
    """The control for the refusal above: the same branch, the arc closed."""
    repo = Repo(tmp_path, capsys)
    (repo.arc_dir / "arc.yaml").write_text(_arc_yaml(status="closed"))
    repo.commit_all("close the arc")
    assert repo.hand_off()["entry"] == "s1"


def test_an_arc_file_that_cannot_be_read_stops_a_no_arc_handoff(tmp_path, capsys):
    """It cannot be shown NOT to be bound to this branch."""
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    broken = repo.tracking / "arcs" / "another" / "arc.yaml"
    broken.parent.mkdir()
    broken.write_text("key: NO\nstatus: open\nbranch: x\ncreated: 2026-12-01\n")     # `NO` loads as False
    repo.commit_all("a broken arc")

    rc, refused = repo.stage()

    assert (rc, refused["status"]) == (1, "arc_error")
    assert str(broken) in refused["reason"]


def test_a_handoff_to_a_closed_arc_is_refused(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    (repo.arc_dir / "arc.yaml").write_text(_arc_yaml(status="closed"))
    repo.commit_all("close the arc")

    rc, refused = repo.stage(arc=ARC)

    assert (rc, refused["status"]) == (1, "arc_error")
    assert "closed" in refused["reason"] and "status: open" in refused["reason"]


@pytest.mark.parametrize("arc, names", [("no-such-arc", "arc.yaml"), ("a/b", "arc name"), ("..", "arc name")],
                         ids=["unknown", "two-segments", "parent"])
def test_an_arc_that_is_not_there_is_the_authors_to_fix_not_a_tool_bug(tmp_path, capsys, arc, names):
    repo = Repo(tmp_path, capsys)
    rc, refused = repo.stage(arc=arc)
    assert (rc, refused["status"]) == (1, "arc_error")
    assert names in refused["reason"] and "report this" not in refused["reason"]


# ---- the entry's text ------------------------------------------------------------------------------

@pytest.mark.parametrize("where", ["title", "summary"])
def test_a_block_marker_in_the_entry_is_refused_at_stage(tmp_path, capsys, where):
    """The entry goes through no verify: nothing else would count its markers."""
    repo = Repo(tmp_path, capsys)
    marker = "<!-- ref:current-status -->"
    text = {"title": "Criterion 3", "summary": "What happened."} | {where: f"About the {marker} block"}

    rc, refused = repo.stage(text["title"], arc=ARC, summary=text["summary"])

    assert (rc, refused["status"]) == (1, "payload_error")
    assert marker in refused["reason"]
    assert repo.payload_path.exists() and repo.entries(ARC) == []


def test_a_clock_with_no_offset_is_read_as_local_time_and_cut_to_the_second():
    moment = schema2._to_the_second(datetime(2026, 12, 6, 14, 3, 22, 987654))
    assert moment.utcoffset() is not None and moment.microsecond == 0
    assert moment.replace(tzinfo=None) == datetime(2026, 12, 6, 14, 3, 22)


# ---- a promote repeated; a title reused -----------------------------------------------------------

def test_a_promote_repeated_after_a_crash_reports_the_commit_it_already_made(tmp_path, capsys):
    """The crash: the commit landed, the run directory was never renamed."""
    repo = Repo(tmp_path, capsys)
    done = repo.hand_off(arc=ARC)
    Path(done["run_dir"]).rename(done["run_dir"][:-len("-success")] + "-pending")
    after = repo.head()
    repo.git("checkout", "-q", "main")                     # and the checkout has moved since
    repo.git("merge", "-q", "feat/p3")

    rc, again = repo.promote(done["handle"])

    assert (rc, again["status"], again["entry"]) == (0, "committed", "P3#1")
    assert again["run_dir"].endswith("-success")
    assert repo.head() == after and repo.entries(ARC) == ["001-criterion-3-measured.md"]


def test_a_new_handoff_that_reuses_a_title_is_committed_not_mistaken_for_the_first(tmp_path, capsys):
    """Schema 1 looks for the TITLE in the last five subjects and reports success without committing."""
    repo = Repo(tmp_path, capsys)
    repo.hand_off("Weekly cleanup", arc=ARC)
    first = repo.head()

    assert repo.hand_off("Weekly cleanup", arc=ARC)["entry"] == "P3#2"

    assert repo.git("rev-parse", "HEAD~1") == first
    assert repo.entries(ARC) == ["001-weekly-cleanup.md", "002-weekly-cleanup.md"]


def test_a_commit_that_only_quotes_the_run_is_not_the_runs_commit(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(arc=ARC)
    repo.git("commit", "-q", "--allow-empty", "-m",
             f"a note\n\nHandoff-Run: {staged['handle']} was staged a moment ago.\n\nMore text, not trailers.")

    rc, done = repo.promote(staged["handle"])

    assert (rc, done["status"], done["entry"]) == (0, "committed", "P3#1")
    assert repo.entries(ARC) == ["001-criterion-3-measured.md"]


def test_the_trailer_holds_the_runs_whole_handle_even_when_id_was_a_prefix(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(arc=ARC)
    rc, done = repo.promote(staged["handle"][:-3])
    assert (rc, done["status"]) == (0, "committed")
    assert repo.git("log", "-1", "--format=%(trailers:key=Handoff-Run,valueonly)") == staged["handle"]


# ---- rollback: a new file is not a modified one ---------------------------------------------------

def _reject_commits(repo: Repo) -> None:
    hook = repo.root / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)


ROLLBACKS = [(arc, later, where) for arc in (ARC, None) for later in (False, True)
             for where in ("before-add", "at-commit")]


@pytest.mark.parametrize("arc, later, where", ROLLBACKS,
                         ids=[f"{'arc' if a else 'no-arc'}-{'later' if l else 'first'}-{w}" for a, l, w in ROLLBACKS])
def test_a_failed_handoff_leaves_the_store_at_head(tmp_path, capsys, monkeypatch, arc, later, where):
    """The new files have three git states — untracked (a failure before `add`), staged-new (a
    rejected commit) and, for LATEST and arc.yaml on a later handoff, modified. v11's rollback
    defect hid because every test failed before `add`."""
    repo = Repo(tmp_path, capsys)
    if arc is None:
        repo.git("checkout", "-q", "main")
    if later:
        repo.hand_off("An earlier session", arc=arc)
    block = _arc_block(repo) if arc else _shared_block(repo)
    _, staged = repo.stage("The one that fails", arc=arc, sections=block)
    before, entries_before = repo.head(), repo.entries(arc)

    if where == "at-commit":
        _reject_commits(repo)
    else:
        def fail(*_):
            raise OSError("disk full")
        monkeypatch.setattr(schema2, "_write_meta" if arc else "_write_latest", fail)

    rc, failed = repo.promote(staged["handle"])

    assert (rc, failed["status"]) == (1, "failed")
    assert "apply/commit failed" in failed["reason"] and "ROLLBACK FAILED" not in failed["reason"]
    assert repo.head() == before
    assert repo.dirty() == ""                               # nothing modified, staged or left untracked
    assert repo.entries(arc) == entries_before
    assert "**Status**: rolled back" in (Path(failed["run_dir"]) / "report.md").read_text(encoding="utf-8")


# ---- preconditions ---------------------------------------------------------------------------------

def test_an_uncommitted_change_to_a_region_file_is_refused_before_anything_is_written(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(arc=ARC, sections=_arc_block(repo))
    context = repo.arc_dir / "context.md"
    context.write_text(context.read_text() + "\na hand edit\n")

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "failed") and "precondition" in refused["reason"]
    assert context.read_text().endswith("a hand edit\n") and repo.entries(ARC) == []


def test_a_stray_file_in_the_sessions_folder_is_refused_not_counted(tmp_path, capsys):
    """Untracked, it would shift the number — and a rollback could not tell it from its own file."""
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(arc=ARC)
    repo.sessions(ARC).mkdir()
    (repo.sessions(ARC) / "009-left-over.md").write_text("not committed\n")

    rc, refused = repo.promote(staged["handle"])

    assert (rc, refused["status"]) == (1, "failed") and "precondition" in refused["reason"]
    assert repo.entries(ARC) == ["009-left-over.md"]


def test_an_arc_on_a_branch_with_no_commit_yet_is_refused_by_the_precondition(tmp_path, capsys):
    """`last_handoff_head` has no commit to name — and it never comes to that: the arc's own
    arc.yaml is not committed. Since T-227 (a) (AB-D37 (3)) the STAGE refuses for it, naming each tracking file
    its payload writes that git holds uncommitted; the payload stays where it was."""
    repo = Repo(tmp_path, capsys, commit=False)
    (repo.arc_dir / "arc.yaml").write_text(_arc_yaml(branch="main"))

    rc, refused = repo.stage(arc=ARC)

    assert (rc, refused["status"], refused["reason"]) == (1, "failed", UNCOMMITTED_AT_THE_STAGE.format(
        repo.root, f".tracking/arcs/{ARC}/arc.yaml")), refused
    assert repo.payload_path.exists() and repo.entries(ARC) == []


# ---- what schema 2 does not run yet ----------------------------------------------------------------

def test_an_arc_named_with_a_handle_is_refused(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _, staged = repo.stage(arc=ARC)
    rc, refused = repo.handoff("--id", staged["handle"], "--arc", ARC)
    assert (rc, refused["status"]) == (2, "error") and "--payload" in refused["reason"]
    assert repo.entries(ARC) == []


def test_a_tracking_root_outside_the_repository_that_is_no_store_is_refused_and_says_how_to_make_one(
        tmp_path, capsys):
    """Since step 3.4 an external root runs — when it is a tracking store. This one is the tracking
    folder moved out of the repository: no `.git` pointer, so no store (`store/usable.py`)."""
    repo = Repo(tmp_path, capsys)
    outside = tmp_path / "onedrive" / "repo"
    outside.parent.mkdir()
    repo.tracking.rename(outside)
    repo.git("config", "--local", "sessiontracking.root", str(outside))
    repo.payload_path = tmp_path / "pending.md"

    rc, refused = repo.stage(arc=ARC)

    assert (rc, refused["status"]) == (2, "error")
    assert "cannot be used: it is a non-empty folder that is no tracking store." in refused["reason"]
    assert "st-tracking init --external" in refused["reason"]
    assert repo.payload_path.exists()


LOG = ("# Session Log\n\n---\n\n## 2026-06-03 - Session 3: c\nbody\n\n"
       "## 2026-06-02 - Session 2: b\nbody\n\n## 2026-06-01 - Session 1: a\nbody\n")


@pytest.mark.parametrize("version, rc, rotated", [(2, 2, False), (1, 0, True)], ids=["schema-2", "schema-1"])
def test_rotation_is_schema_1s_and_refuses_a_schema_2_repository(tmp_path, capsys, version, rc, rotated):
    """Default root on purpose: at any other root rotation is refused already, for another reason."""
    claude = tmp_path / ".claude"
    (claude / "handoff").mkdir(parents=True)
    (claude / "handoff" / "registry.yaml").write_text(f"version: {version}\nroles: {{}}\n")
    (claude / "session-log.md").write_text(LOG)

    assert rotation.cli(["--repo-root", str(tmp_path), "--keep", "1"]) == rc

    captured = capsys.readouterr()
    assert ((claude / "session-log.md").read_text() != LOG) == rotated
    assert (claude / "archive").exists() == rotated
    assert ("schema 2" in captured.err) == (not rotated)


def test_rotation_refuses_a_register_it_cannot_read(tmp_path, capsys):
    """A v11 behaviour change, live since step 1.6: with a register it cannot read, `st-rotate`
    cannot tell which schema the repository runs — and rotating a schema-2 repository's leftover log
    is what the refusal above exists to prevent. (The handoff rotates in-process and reads no
    register for it; this is the standalone command only.)"""
    claude = tmp_path / ".claude"
    (claude / "handoff").mkdir(parents=True)
    (claude / "handoff" / "registry.yaml").write_text("version: 2\nroles: [not, a, mapping\n")
    (claude / "session-log.md").write_text(LOG)

    assert rotation.cli(["--repo-root", str(tmp_path), "--keep", "1"]) == 2

    assert capsys.readouterr().err.startswith("st-rotate: ")
    assert (claude / "session-log.md").read_text() == LOG and not (claude / "archive").exists()


# ---- sessions/LATEST is what makes a duplicate number loud ----------------------------------------

def _two_branches_each_mint_s1(repo: Repo, *, same_title: bool = False) -> None:
    repo.git("checkout", "-q", "main")
    for branch, title in (("a", "Alpha"), ("b", "Same" if same_title else "Beta")):
        repo.git("checkout", "-q", "-b", branch, "main")
        done = repo.hand_off("Same" if same_title else title, summary=f"Written on {branch}.")
        assert done["entry"] == "s1"


def _unmerged(repo: Repo) -> list:
    return repo.git("diff", "--name-only", "--diff-filter=U").splitlines()


def test_two_branches_minting_one_number_conflict_at_merge(tmp_path, capsys):
    repo = Repo(tmp_path, capsys)
    _two_branches_each_mint_s1(repo)

    assert repo.git("merge", "a", check=False) != "0"       # on b

    assert _unmerged(repo) == [".tracking/sessions/LATEST"]
    # And the handoff after it does not mint from the conflict text.
    rc, refused = repo.stage("After the merge")
    assert (rc, refused["status"]) == (1, "tracking_error") and "conflict" in refused["reason"]


def test_without_latest_the_same_two_branches_merge_cleanly_with_two_s1(tmp_path, capsys):
    """The control: per-file entries alone make the collision SILENT (AB-D15)."""
    repo = Repo(tmp_path, capsys)
    repo.git("checkout", "-q", "main")
    for branch, title in (("a", "Alpha"), ("b", "Beta")):
        repo.git("checkout", "-q", "-b", branch, "main")
        repo.hand_off(title)
        repo.git("rm", "-q", ".tracking/sessions/LATEST")
        repo.git("commit", "-q", "-m", "drop LATEST")

    assert repo.git("merge", "-q", "a", check=False) == "0"

    assert repo.entries() == ["001-alpha.md", "001-beta.md"]
    handles = [parse_entry((repo.sessions() / name).read_text(encoding="utf-8"), source=name).handle
               for name in repo.entries()]
    assert handles == ["s1", "s1"]


def test_the_same_number_and_the_same_slug_conflict_on_the_entry_itself(tmp_path, capsys):
    """LATEST changes identically on both branches, so IT merges — the two files of one name cannot."""
    repo = Repo(tmp_path, capsys)
    _two_branches_each_mint_s1(repo, same_title=True)

    assert repo.git("merge", "a", check=False) != "0"

    assert _unmerged(repo) == [".tracking/sessions/001-same.md"]


# ---- a base is demanded, and checked, under schema 2 -----------------------------------------------

def test_schema_2_refuses_a_replace_block_with_no_base_and_one_gone_stale(tmp_path, capsys):
    """"Schema 2 demands a base" (AB-D18) was reachable only through its own tests until this step."""
    repo = Repo(tmp_path, capsys)
    rc, refused = repo.stage(arc=ARC, sections="## role: arc-status\nno base\n")
    assert (rc, refused["status"]) == (2, "validation_failed") and "base" in refused["reason"]

    stale = hashlib.sha256(b"not what is there\n").hexdigest()[:16]
    rc, refused = repo.stage(arc=ARC, sections=f"## role: arc-status base: {stale}\nnew\n")
    assert (rc, refused["status"]) == (1, "payload_error") and "--region arc-status" in refused["reason"]
    assert f"--arc {ARC}" in refused["reason"]              # the fetch it names must be one that works
    assert repo.entries(ARC) == [] and repo.dirty() == ""
