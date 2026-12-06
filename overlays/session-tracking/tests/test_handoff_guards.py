"""The handoff's concurrency guards (session-arcs step 1.5; ARC-D12, ARC-D14, AB-D18).

Three guards, each with a fixture that MUST trip it:

- **stale base** — a payload block that replaces a region carries the base `st-resume --region`
  printed for it (`## role: <name> base: <hash>`); the handoff refuses when the region no longer
  hashes to it. Under register schema 2 a replace block MUST carry one; under schema 1 a base is
  checked when present.
- **bound branch** — an arc's handoff is refused off the arc's bound branch.
- **detached HEAD** — refused: a commit there belongs to no branch.

The two branch guards are functions here; `st-handoff` calls them from step 1.6, where it learns
arcs and schema 2.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import datetime
import hashlib
import json
import subprocess
from pathlib import Path

import pytest
import yaml

from sessiontracking.arc import ArcMeta
from sessiontracking.handoff import cli as handoff_cli
from sessiontracking.handoff import runlog
from sessiontracking.handoff.gitio import SubprocessGit
from sessiontracking.handoff.guards import BranchError, check_bound_branch, check_on_a_branch
from sessiontracking.handoff.orchestrator import StaleBaseError, stage_and_apply
from sessiontracking.handoff.payload import PayloadError, parse, validate
from sessiontracking.register import Register
from sessiontracking.resume import cli as resume_cli

REGISTRY = """\
version: 1
roles:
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
  current-status:
    file: .claude/session-context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  active-decisions:
    file: .claude/session-context.md
    locator: {type: ref_block, key: active-decisions}
    write_mode: replace
  tasks-append:
    file: .claude/tasks.md
    locator: {type: ref_block, key: deferred-infra}
    write_mode: append
  tasks-checkoff:
    file: .claude/tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
"""
SESSION_LOG = (
    "# Session Log\n\n**Current Layer:** Old layer\n"
    "**Current Session:** 2026-06-01 — Session 84: Old topic\n\n---\n\n"
    "## 2026-06-01 - Session 84: prev entry\nbody\n"
)
SESSION_CONTEXT = (
    "# Context\n\n<!-- ref:current-status -->\nold status\n<!-- /ref:current-status -->\n\n"
    "<!-- ref:active-decisions -->\nold decisions\n<!-- /ref:active-decisions -->\n"
)
TASKS = "# Tasks\n\n<!-- ref:deferred-infra -->\n- [ ] (T-99) Foo\n<!-- /ref:deferred-infra -->\n"

GOOD = "0123456789abcdef"


def _base(interior: str) -> str:
    return hashlib.sha256(interior.encode("utf-8")).hexdigest()[:16]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True,
                          encoding="utf-8").stdout.strip()


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    claude = root / ".claude"
    (claude / "handoff").mkdir(parents=True)
    (claude / "archive").mkdir()
    (claude / "archive" / ".keep").write_text("")
    (claude / "handoff" / "registry.yaml").write_text(REGISTRY)
    (claude / "session-log.md").write_text(SESSION_LOG)
    (claude / "session-context.md").write_text(SESSION_CONTEXT)
    (claude / "tasks.md").write_text(TASKS)
    (root / ".gitignore").write_text(".claude/local/\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@t")
    _git(root, "config", "user.name", "t")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "init")
    return root


def _payload_text(title: str, sections: str, frontmatter: str = "") -> str:
    return (f"---\nsession_title: {title}\ncurrent_layer: Layer\n{frontmatter}---\n"
            "## role: log-entry\n\n### what_was_done\n- worked\n\n### next\n- more\n\n" + sections)


def _status_block(text: str, base=None) -> str:
    header = "## role: current-status" + (f" base: {base}" if base else "")
    return f"{header}\n{text}\n"


# ---- an end-to-end session: fetch, stage, promote ---------------------------------------------

class Session:
    """One harness session in the checkout: it fetches a region, then stages and promotes."""

    def __init__(self, root: Path, name: str, capsys):
        self.root, self.name, self.capsys = root, name, capsys
        self.payload_path = root / ".claude" / "local" / f"pending-{name}.md"

    def fetch(self, role: str) -> str:
        assert resume_cli.main(["--repo-root", str(self.root), "--region", role]) == 0
        first_line = self.capsys.readouterr().out.splitlines()[0]
        assert first_line.startswith("base: ")
        return first_line[len("base: "):]

    def _handoff(self, *args: str):
        rc = handoff_cli.main(["--repo-root", str(self.root), *args])
        return rc, json.loads(self.capsys.readouterr().out)

    def stage(self, sections: str, frontmatter: str = ""):
        self.payload_path.parent.mkdir(parents=True, exist_ok=True)
        self.payload_path.write_text(_payload_text(f"session {self.name}", sections, frontmatter))
        return self._handoff("--payload", str(self.payload_path))

    def promote(self, handle: str):
        return self._handoff("--id", handle)


def _status_text(root: Path) -> str:
    text = (root / ".claude" / "session-context.md").read_text(encoding="utf-8")
    return text.split("<!-- ref:current-status -->\n")[1].split("<!-- /ref:current-status -->")[0]


# ---- stale base: the fixture the plan names ---------------------------------------------------

def test_two_sessions_in_one_checkout_the_second_is_refused(tmp_path, capsys):
    root = _repo(tmp_path)
    a, b = Session(root, "A", capsys), Session(root, "B", capsys)
    base_a, base_b = a.fetch("current-status"), b.fetch("current-status")
    assert base_a == base_b == _base("old status\n")

    rc, staged = a.stage(_status_block("A's status", base_a))
    assert (rc, staged["status"]) == (0, "stage_ok")
    rc, done = a.promote(staged["handle"])
    assert (rc, done["status"]) == (0, "committed")
    head_after_a = _git(root, "rev-parse", "HEAD")

    rc, refused = b.stage(_status_block("B's status, written without seeing A's", base_b))

    assert (rc, refused["status"]) == (1, "payload_error")
    reason = refused["reason"]
    assert "current-status" in reason and ".claude/session-context.md" in reason
    assert base_b in reason and _base("A's status\n") in reason
    assert "st-resume --region current-status" in reason
    assert _status_text(root) == "A's status\n"                 # A's text is still there
    assert _git(root, "rev-parse", "HEAD") == head_after_a      # nothing committed
    assert _git(root, "status", "--porcelain") == ""            # nothing written
    assert b.payload_path.exists()                              # B's text is not consumed


def test_the_refused_session_fetches_again_and_goes_through(tmp_path, capsys):
    root = _repo(tmp_path)
    a, b = Session(root, "A", capsys), Session(root, "B", capsys)
    stale = b.fetch("current-status")
    _, staged = a.stage(_status_block("A's status", a.fetch("current-status")))
    a.promote(staged["handle"])
    assert b.stage(_status_block("B alone", stale))[0] == 1

    rc, staged = b.stage(_status_block("A's status, and B's", b.fetch("current-status")))
    assert (rc, staged["status"]) == (0, "stage_ok")
    assert b.promote(staged["handle"])[1]["status"] == "committed"
    assert _status_text(root) == "A's status, and B's\n"


def test_without_a_base_the_second_session_overwrites_the_first(tmp_path, capsys):
    """The control: the same two sessions with NO base — the lost update itself, which register
    schema 1 still permits (a base is demanded from schema 2 on)."""
    root = _repo(tmp_path)
    a, b = Session(root, "A", capsys), Session(root, "B", capsys)
    _, staged = a.stage(_status_block("A's status"))
    a.promote(staged["handle"])

    rc, staged = b.stage(_status_block("B's status, written without seeing A's"))
    assert (rc, staged["status"]) == (0, "stage_ok")
    assert b.promote(staged["handle"])[1]["status"] == "committed"
    assert _status_text(root) == "B's status, written without seeing A's\n"   # A's is gone


@pytest.fixture
def clock(monkeypatch):
    """The stage's run-directory clock, under the test's control: `clock.tick()` moves it a second.
    A run directory is named by session number, SECOND and a random suffix, and both sessions here
    mint the same number. `clock.suffix = "..."` pins the suffix too — the one way two stages can
    still be given one name."""
    class Clock:
        now = datetime.datetime(2026, 12, 5, 12, 0, 0)
        suffix = None

        def tick(self):
            self.now += datetime.timedelta(seconds=1)

    ticking = Clock()
    real = runlog.create_run_dir

    def create(roots, number, *, status):
        pinned = {"suffix": lambda: ticking.suffix} if ticking.suffix else {}
        return real(roots, number, status=status, clock=lambda: ticking.now, **pinned)

    monkeypatch.setattr(handoff_cli, "create_run_dir", create)
    return ticking


def test_two_sessions_staging_in_the_same_second_each_get_a_run_of_their_own(tmp_path, capsys, clock):
    """Found at step 1.5: the second stage reused the first's run directory (`mkdir(exist_ok=True)`)
    and overwrote its input.md — so the first session's promote committed the SECOND session's
    text. 1.5 refused the second stage; since 1.6 a run's name carries a random suffix, so both
    stage, and each handle commits its own session's text."""
    root = _repo(tmp_path)
    a, b = Session(root, "A", capsys), Session(root, "B", capsys)

    rc_a, staged_a = a.stage(_status_block("A's status"))
    rc_b, staged_b = b.stage(_status_block("B's status"))        # the clock has not moved

    assert (rc_a, staged_a["status"]) == (0, "stage_ok")
    assert (rc_b, staged_b["status"]) == (0, "stage_ok")
    assert staged_a["handle"] != staged_b["handle"]
    assert "session A" in (Path(staged_a["run_dir"]) / "input.md").read_text(encoding="utf-8")
    assert "session B" in (Path(staged_b["run_dir"]) / "input.md").read_text(encoding="utf-8")

    assert a.promote(staged_a["handle"])[1]["status"] == "committed"
    assert _git(root, "log", "-1", "--format=%s").endswith("— session A")
    assert _status_text(root) == "A's status\n"
    assert b.promote(staged_b["handle"])[1]["status"] == "committed"
    assert _git(root, "log", "-1", "--format=%s").endswith("— session B")


def test_one_name_handed_out_twice_still_refuses_the_second_stage(tmp_path, capsys, clock):
    """The backstop under the suffix, with the suffix pinned: the second stage is refused, and
    nothing of the first's changes — its handle still commits its own text."""
    root = _repo(tmp_path)
    clock.suffix = "a1b2c3"
    a, b = Session(root, "A", capsys), Session(root, "B", capsys)
    rc, staged_a = a.stage(_status_block("A's status"))
    assert (rc, staged_a["status"]) == (0, "stage_ok")

    rc, refused = b.stage(_status_block("B's status"))

    assert (rc, refused["status"]) == (1, "error")
    assert "stage again" in refused["reason"] and staged_a["handle"] in refused["reason"]
    assert b.payload_path.exists()
    assert "session A" in (Path(staged_a["run_dir"]) / "input.md").read_text(encoding="utf-8")
    assert a.promote(staged_a["handle"])[1]["status"] == "committed"
    assert _status_text(root) == "A's status\n"


def test_two_failed_stages_in_one_second_leave_two_run_directories(tmp_path, capsys, clock):
    """Measured at step 1.5 and left for this step: the second failed run was MOVED INTO the
    first's `-failed` directory (`...-failed/...-pending`), so one run's evidence hid the other's.
    Each stage fails on a checkoff of a task that is not there — AFTER its run directory exists,
    and without leaning on the stale-base check, which has controls of its own."""
    root = _repo(tmp_path)
    a, b = Session(root, "A", capsys), Session(root, "B", capsys)

    for session in (a, b):
        rc, refused = session.stage("", "checkoffs: [T-404]\n")
        assert (rc, refused["status"]) == (1, "payload_error")
        assert "T-404" in refused["reason"]

    runs = sorted((root / ".claude" / "local" / "handoff-runs").iterdir())
    assert len(runs) == 2 and all(run.name.endswith("-failed") for run in runs)
    assert all(sorted(p.name for p in run.iterdir()) == ["input.md"] for run in runs)   # nothing nested
    assert sorted(("session A" in (run / "input.md").read_text(encoding="utf-8")) for run in runs) == [False, True]


def test_a_base_gone_stale_between_stage_and_promote_is_refused_at_promote(tmp_path, capsys, clock):
    """Both sessions stage against the same text; the first to promote wins, and the second's
    promote — which recomputes from the files as they are — is refused, with nothing written."""
    root = _repo(tmp_path)
    a, b = Session(root, "A", capsys), Session(root, "B", capsys)
    base = a.fetch("current-status")
    _, staged_a = a.stage(_status_block("A's status", base))
    clock.tick()
    rc, staged_b = b.stage(_status_block("B's status", base))
    assert (rc, staged_b["status"]) == (0, "stage_ok")
    a.promote(staged_a["handle"])
    head_after_a = _git(root, "rev-parse", "HEAD")

    rc, refused = b.promote(staged_b["handle"])

    assert (rc, refused["status"]) == (1, "payload_error")
    assert "current-status" in refused["reason"] and "st-resume --region" in refused["reason"]
    # B's payload file went at its successful stage; its text survives in the failed run.
    assert refused["run_dir"].endswith("-failed")
    assert "B's status" in (Path(refused["run_dir"]) / "input.md").read_text(encoding="utf-8")
    assert _status_text(root) == "A's status\n"
    assert _git(root, "rev-parse", "HEAD") == head_after_a
    assert _git(root, "status", "--porcelain") == ""


def test_another_region_changing_does_not_make_this_one_stale(tmp_path, capsys):
    """A base covers its own region: A rewrites the decisions, B the status — no conflict."""
    root = _repo(tmp_path)
    a, b = Session(root, "A", capsys), Session(root, "B", capsys)
    base_b = b.fetch("current-status")
    _, staged = a.stage(f"## role: active-decisions base: {a.fetch('active-decisions')}\nA's decisions\n")
    assert a.promote(staged["handle"])[1]["status"] == "committed"

    rc, staged = b.stage(_status_block("B's status", base_b))
    assert (rc, staged["status"]) == (0, "stage_ok")
    assert b.promote(staged["handle"])[1]["status"] == "committed"
    assert _status_text(root) == "B's status\n"


# ---- schema 1 gets none of step 1.6's guards -----------------------------------------------------

def test_a_schema_1_handoff_on_a_detached_head_still_commits(tmp_path, capsys):
    """AB-D18 (4): a detached HEAD is refused for every schema-2 handoff and for NO schema-1 one —
    v11 has no `bind` to recover with, and its behaviour does not change under the five repos."""
    root = _repo(tmp_path)
    _git(root, "checkout", "-q", "--detach")
    before = _git(root, "rev-parse", "HEAD")
    session = Session(root, "A", capsys)

    rc, staged = session.stage(_status_block("A's status"))
    assert (rc, staged["status"]) == (0, "stage_ok")
    rc, done = session.promote(staged["handle"])

    assert (rc, done["status"]) == (0, "committed")
    assert _git(root, "rev-parse", "HEAD~1") == before
    assert "entry" not in done                      # schema 1's result is the one the skill reads today


def test_an_arc_named_under_schema_1_is_refused_before_anything_is_read(tmp_path, capsys):
    root = _repo(tmp_path)
    session = Session(root, "A", capsys)
    session.payload_path.parent.mkdir(parents=True, exist_ok=True)
    session.payload_path.write_text(_payload_text("session A", _status_block("A's status")))

    rc = handoff_cli.main(["--repo-root", str(root), "--payload", str(session.payload_path), "--arc", "p3"])
    refused = json.loads(capsys.readouterr().out)

    assert (rc, refused["status"]) == (2, "error")
    assert "schema 1" in refused["reason"] and "--arc" in refused["reason"]
    assert session.payload_path.exists() and _status_text(root) == "old status\n"


# ---- stale base: the check itself, in memory --------------------------------------------------

def _stage(root: Path, text: str):
    register = Register(yaml.safe_load(REGISTRY)["roles"], version=1)
    return stage_and_apply(root, register, parse(text), clock=datetime.datetime.now)


def test_a_matching_base_lets_the_edit_through(tmp_path):
    root = _repo(tmp_path)
    modified, _ = _stage(root, _payload_text("t", _status_block("new", _base("old status\n"))))
    assert "<!-- ref:current-status -->\nnew\n<!-- /ref:current-status -->" in modified[".claude/session-context.md"]


def test_a_base_that_is_not_the_regions_is_refused_and_blamed_on_the_payload(tmp_path):
    root = _repo(tmp_path)
    with pytest.raises(StaleBaseError) as caught:
        _stage(root, _payload_text("t", _status_block("new", GOOD)))
    assert caught.value.kind == "payload"   # never "internal": the tool did what it should
    message = str(caught.value)
    assert f"payload base {GOOD}" in message and f"now {_base('old status' + chr(10))}" in message


# ---- the payload: `## role: <name> base: <hash>` ----------------------------------------------

def test_a_role_header_may_carry_a_base():
    payload = parse(_payload_text("t", _status_block("new", GOOD) + "\n## role: tasks-append\n- [ ] (T-1) x\n"))
    assert payload.bases == {"current-status": GOOD}
    assert payload.blocks["current-status"].strip() == "new"   # the base is not content
    assert "tasks-append" in payload.blocks


def test_a_payload_without_bases_parses_as_it_did(tmp_path):
    payload = parse(_payload_text("t", _status_block("new")))
    assert payload.bases == {}
    assert payload.blocks["current-status"].strip() == "new"


@pytest.mark.parametrize("header", [
    f"## role: current-status base:{GOOD}", "## role: current-status base:",
    "## role: current-status base: ", f"## role: current-status Base: {GOOD}",
    f"## role: current-status {GOOD}", f"## role: current-status base: {GOOD} extra",
    f"## role: current-status base = {GOOD}",
], ids=["no-space", "no-value", "empty-value", "capitalised", "bare-hash", "trailing-word", "equals"])
def test_a_role_header_with_anything_else_after_the_name_is_refused(header):
    """It used to fall silently into the PREVIOUS block's content — taking its own block with it,
    and the base it was trying to state."""
    with pytest.raises(PayloadError) as caught:
        parse(_payload_text("t", f"{header}\nnew\n"))
    assert "malformed role header" in str(caught.value) and header.strip() in str(caught.value)


def test_trailing_spaces_after_a_plain_role_header_are_still_fine():
    assert "current-status" in parse(_payload_text("t", "## role: current-status   \nnew\n")).blocks


V1 = Register({"log-entry": {"write_mode": "prepend"}, "current-status": {"write_mode": "replace"},
               "tasks-append": {"write_mode": "append"}}, version=1)
V2 = Register({role: definition for role, definition in V1.items() if role != "log-entry"}, version=2)


def _payload_text_v2(title: str, sections: str) -> str:
    """A no-arc payload as register schema 2 takes it (step 1.6): no current_layer, a summary slot."""
    return (f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\nwhat happened\n\n"
            "### what_was_done\n- worked\n\n### next\n- more\n\n" + sections)


@pytest.mark.parametrize("base", ["0123456789ABCDEF", "0123456789abcde", "0123456789abcdef0",
                                  "0123456789abcdeg", "sha256:01234567"],
                         ids=["uppercase", "15-digits", "17-digits", "not-hex", "prefixed"])
def test_a_base_that_is_not_16_lowercase_hex_is_a_validation_error(base):
    errors = validate(parse(_payload_text("t", _status_block("new", base))), V1)
    assert len(errors) == 1 and "current-status" in errors[0] and "16" in errors[0]


@pytest.mark.parametrize("section, role", [
    (f"## role: tasks-append base: {GOOD}\n- [ ] (T-1) x\n", "tasks-append"),
    (f"## role: log-entry base: {GOOD}\n\n### what_was_done\n- w\n\n### next\n- n\n", "log-entry"),
], ids=["append", "log-entry"])
def test_a_base_on_a_block_that_does_not_replace_is_a_validation_error(section, role):
    text = f"---\nsession_title: t\ncurrent_layer: l\n---\n{section}"
    errors = validate(parse(text), V1)
    assert len(errors) == 1 and role in errors[0] and "replace" in errors[0]


def test_schema_2_demands_a_base_for_every_block_that_replaces():
    errors = validate(parse(_payload_text_v2("t", _status_block("new")), schema=2), V2)
    assert len(errors) == 1
    assert "current-status" in errors[0] and "st-resume --region current-status" in errors[0]


def test_schema_2_is_satisfied_by_a_base_and_asks_none_of_an_append():
    text = _payload_text_v2("t", _status_block("new", GOOD) + "\n## role: tasks-append\n- [ ] (T-1) x\n")
    assert validate(parse(text, schema=2), V2) == []


def test_schema_1_does_not_demand_a_base():
    assert validate(parse(_payload_text("t", _status_block("new"))), V1) == []


def test_validate_needs_the_register_itself_to_know_the_schema():
    with pytest.raises(AttributeError):
        validate(parse(_payload_text_v2("t", _status_block("new")), schema=2), dict(V2))


# ---- the current branch, from real git --------------------------------------------------------

def test_the_current_branch_is_named(tmp_path):
    root = _repo(tmp_path)
    assert SubprocessGit(root).current_branch() == "main"
    _git(root, "checkout", "-q", "-b", "feat/oficina-p3")
    assert SubprocessGit(root).current_branch() == "feat/oficina-p3"


def test_a_detached_head_has_no_current_branch(tmp_path):
    root = _repo(tmp_path)
    _git(root, "checkout", "-q", "--detach")
    assert SubprocessGit(root).current_branch() is None


def test_a_branch_with_no_commit_yet_is_still_a_branch(tmp_path):
    root = tmp_path / "fresh"
    root.mkdir()
    _git(root, "init", "-q", "-b", "trunk")
    assert SubprocessGit(root).current_branch() == "trunk"


def test_each_worktree_reports_its_own_branch_or_none(tmp_path):
    """The Codex app's worktree is `git worktree add --detach` (ARC-D14)."""
    root = _repo(tmp_path)
    detached, branched = tmp_path / "wt-detached", tmp_path / "wt-branched"
    _git(root, "worktree", "add", "-q", "--detach", str(detached))
    _git(root, "worktree", "add", "-q", "-b", "arc-work", str(branched))
    assert SubprocessGit(detached).current_branch() is None
    assert SubprocessGit(branched).current_branch() == "arc-work"
    assert SubprocessGit(root).current_branch() == "main"


# ---- the branch guards ------------------------------------------------------------------------

P3 = ArcMeta(key="P3", status="open", branch="feat/oficina-p3", created=datetime.date(2026, 12, 5))


def test_on_the_arcs_bound_branch_the_handoff_may_proceed():
    check_bound_branch(P3, "feat/oficina-p3", arc="oficina-p3")


@pytest.mark.parametrize("current", ["main", "feat/oficina-p3-continued", "FEAT/oficina-p3", "oficina-p3"],
                         ids=["another", "longer", "other-case", "shorter"])
def test_off_the_arcs_bound_branch_the_handoff_is_refused(current):
    with pytest.raises(BranchError) as caught:
        check_bound_branch(P3, current, arc="oficina-p3")
    message = str(caught.value)
    assert "'feat/oficina-p3'" in message and f"'{current}'" in message
    assert "st-arc bind oficina-p3" in message


def test_an_arc_handoff_on_a_detached_head_is_refused_with_the_create_then_bind_message():
    with pytest.raises(BranchError) as caught:
        check_bound_branch(P3, None, arc="oficina-p3")
    message = str(caught.value)
    assert "no branch" in message and "create one your usual way" in message
    assert "st-arc bind oficina-p3" in message


def test_a_no_arc_handoff_on_a_detached_head_is_refused_without_mentioning_bind():
    with pytest.raises(BranchError) as caught:
        check_on_a_branch(None)
    message = str(caught.value)
    assert "no branch" in message and "create one your usual way" in message
    assert "bind" not in message


def test_a_no_arc_handoff_on_any_branch_may_proceed():
    check_on_a_branch("main")


def test_the_guards_trip_on_a_real_detached_worktree_and_a_real_other_branch(tmp_path):
    """The two halves joined: what git reports is what the guards refuse."""
    root = _repo(tmp_path)
    _git(root, "checkout", "-q", "-b", "feat/oficina-p3")
    check_bound_branch(P3, SubprocessGit(root).current_branch(), arc="oficina-p3")

    _git(root, "checkout", "-q", "main")
    with pytest.raises(BranchError, match="is bound to branch"):
        check_bound_branch(P3, SubprocessGit(root).current_branch(), arc="oficina-p3")

    codex = tmp_path / "codex-worktree"
    _git(root, "worktree", "add", "-q", "--detach", str(codex))
    for guard in (lambda b: check_bound_branch(P3, b, arc="oficina-p3"), check_on_a_branch):
        with pytest.raises(BranchError, match="no branch"):
            guard(SubprocessGit(codex).current_branch())
