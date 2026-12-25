"""`st-arc adopt` and `st-arc bind` (session-arcs step 1.8, slice B; ARC-D8, ARC-D11, AB-D22).

- **`adopt <name> --key K [--title T]`** — the CURRENT branch becomes a new arc; nothing moves. The
  new-arc checks run first; a detached HEAD, an unborn branch, and a branch an OPEN arc is already
  bound to are refused. On the remote's default branch it is allowed, with a warning: every no-arc
  handoff there is refused until the arc closes or moves. `arc.yaml` records NO `last_handoff_head`,
  so the arc's first harvest falls back to the legacy boundary (pinned in test_arc_engine.py).
- **`bind <name>`** — moves an existing arc to the current branch (the post-merge continuation).
  Refused: a detached HEAD; an arc whose `arc.yaml` is not committed on this branch (merge the branch
  that holds it); a closed arc; another OPEN arc bound here; and the branch the arc records, when it
  still exists — locally or as a remote-tracking ref — and holds commits HEAD lacks (two branches
  would mint the same entry numbers). Already bound here: exit 0, status `unchanged`, no commit. It
  writes only `branch:`.
- Each writes ONE commit of its own paths: a file someone else staged stays staged and out of it;
  a rejecting pre-commit hook leaves everything as it was.

The arcs here are written by hand, not by `st-arc start`: a drift in `start` must not redden these.
Every test runs the real `st-arc` launcher with PATH and cwd pinned on a scratch copy of a module
template. Every refusal is asserted by its own sentence. Self-contained on purpose — the mutation
tool copies one test file plus conftest.py.
"""

import json
import os
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest
import yaml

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
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nold status\n<!-- /ref:current-status -->\n"
PROJECT = "proj"
NEW = "beta"
BETA_FILES = [".claude/arcs/beta/arc.yaml", ".claude/arcs/beta/context.md"]
ALPHA_YAML = ".claude/arcs/alpha/arc.yaml"

# The refusals' own sentences.
DETACHED = "has no branch (a detached HEAD)"
UNBORN = "has no commit yet"
BOUND_HERE = "is already bound to the open arc"
DEFAULT_WARNING = "every handoff here that names no arc is refused until"
KEY_TAKEN = "a key is never reused, a closed arc's included"
NOT_HERE = "is not committed on branch"
CLOSED = "is closed"
UNMERGED = "holds commits this branch lacks"
DIRTY_ARC = "has uncommitted changes"
UNREADABLE = "cannot be read"
BAD_NAME = "must be one folder name"


def _env(engine: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _git(cwd: Path, *args: str, env: dict, check: bool = True) -> subprocess.CompletedProcess:
    done = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, encoding="utf-8")
    if check and done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
    return done


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _arc_yaml(key: str, branch: str, status: str = "open", extra: str = "") -> str:
    return f"key: {key}\nstatus: {status}\nbranch: {branch}\ncreated: 2026-12-01\n{extra}"


def _arc(project: Path, name: str, text: str) -> None:
    _write(project / ".claude" / "arcs" / name / "arc.yaml", text)
    _write(project / ".claude" / "arcs" / name / "context.md",
           f"# {name}\n\n## status\n\n<!-- arc:status -->\n<!-- /arc:status -->\n")


@pytest.fixture(scope="module")
def template(tmp_path_factory, st_engine) -> Path:
    """`main` (pushed; `origin/HEAD` -> main); `feat/a` holding arc `alpha` (AL), bound to it, with a
    recorded boundary; `feat/b` from feat/a; `feat/closed` holding the closed arc `old`; and the
    checkout on `feat/here`, one commit ahead of main, holding no arc."""
    base = tmp_path_factory.mktemp("arc-adopt-bind-template")
    env = _env(st_engine)
    _git(base, "init", "-q", "--bare", "remote.git", env=env)
    project = base / PROJECT
    _git(base, "init", "-q", "-b", "main", PROJECT, env=env)
    _write(project / ".claude" / "handoff" / "registry.yaml", REGISTRY)
    _write(project / ".claude" / "context.md", CONTEXT)
    _write(project / ".gitignore", ".claude/local/\n")
    _write(project / "code.txt", "0\n")
    _git(project, "add", ".", env=env)
    _git(project, "commit", "-q", "-m", "init", env=env)
    _git(project, "remote", "add", "origin", str(base / "remote.git"), env=env)
    _git(project, "push", "-q", "origin", "main", env=env)
    _git(project, "remote", "set-head", "origin", "main", env=env)
    main = _git(project, "rev-parse", "HEAD", env=env).stdout.strip()

    _git(project, "checkout", "-q", "-b", "feat/a", env=env)
    _arc(project, "alpha", _arc_yaml("AL", "feat/a", extra=f"phase: one\nlast_handoff_head: {main}\n"))
    _git(project, "add", ".claude", env=env)
    _git(project, "commit", "-q", "-m", "arc alpha", env=env)
    _git(project, "checkout", "-q", "-b", "feat/b", env=env)

    _git(project, "checkout", "-q", "-b", "feat/closed", "main", env=env)
    _arc(project, "old", _arc_yaml("OLD", "feat/closed", status="closed"))
    _git(project, "add", ".claude", env=env)
    _git(project, "commit", "-q", "-m", "arc old, closed", env=env)

    _git(project, "checkout", "-q", "-b", "feat/here", "main", env=env)
    _write(project / "code.txt", "here\n")
    _git(project, "commit", "-q", "-am", "work on feat/here", env=env)
    return base


class Scratch:
    def __init__(self, template: Path, tmp_path: Path, engine: Path):
        self.base = tmp_path / "s"
        shutil.copytree(template, self.base, symlinks=True)
        self.project = self.base / PROJECT
        self.env = _env(engine)
        self.git("remote", "set-url", "origin", str(self.base / "remote.git"))

    def git(self, *args: str) -> str:
        return _git(self.project, *args, env=self.env).stdout.strip()

    def probe(self, *args: str) -> str:
        return _git(self.project, *args, env=self.env, check=False).stdout.strip()

    def on(self, branch: str) -> None:
        self.git("checkout", "-q", branch)

    def commit_file(self, rel: str, text: str, message: str) -> None:
        _write(self.project / rel, text)
        self.git("add", rel)
        self.git("commit", "-q", "-m", message)

    def reject_commits(self) -> None:
        hook = self.project / ".git" / "hooks" / "pre-commit"
        _write(hook, "#!/bin/sh\necho 'rejected by the fixture' >&2\nexit 1\n")
        hook.chmod(0o755)

    def allow_commits(self) -> None:
        (self.project / ".git" / "hooks" / "pre-commit").unlink()

    def arc(self, *args: str):
        assert self.project.resolve().is_relative_to(self.base.resolve())   # never a real repository
        done = subprocess.run(["st-arc", *args], cwd=self.project, env=self.env, capture_output=True,
                              encoding="utf-8")
        try:
            return done.returncode, json.loads(done.stdout)
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")

    def state(self) -> dict:
        return {
            "branches": self.git("for-each-ref", "--format=%(refname) %(objectname)", "refs/heads"),
            "head": self.probe("rev-parse", "-q", "--verify", "HEAD"),
            "on": self.probe("symbolic-ref", "-q", "HEAD"),
            "status": self.git("status", "--porcelain", "--untracked-files=all"),
            "disk": sorted((p.relative_to(self.project).as_posix(), p.read_bytes() if p.is_file() else b"")
                           for p in self.project.rglob("*") if ".git" not in p.relative_to(self.project).parts),
        }

    def meta(self, name: str) -> dict:
        return yaml.safe_load((self.project / ".claude" / "arcs" / name / "arc.yaml").read_text())

    def committed_files(self) -> list:
        return sorted(self.git("show", "--name-only", "--format=", "HEAD").splitlines())


@pytest.fixture
def scratch(template, tmp_path, st_engine) -> Scratch:
    return Scratch(template, tmp_path, st_engine)


# ---- adopt -----------------------------------------------------------------------------------------

def test_adopt_makes_the_current_branch_an_arc_and_moves_nothing(scratch):
    before = scratch.git("rev-parse", "HEAD")

    rc, result = scratch.arc("adopt", NEW, "--key", "EX")

    assert (rc, result["status"]) == (0, "committed"), result
    assert (result["arc"], result["key"], result["branch"], result["warnings"]) == (NEW, "EX", "feat/here", [])
    assert scratch.git("rev-parse", "--abbrev-ref", "HEAD") == "feat/here"
    assert scratch.git("rev-parse", "HEAD~1") == before and result["commit"] == scratch.git("rev-parse", "HEAD")
    assert scratch.git("log", "-1", "--format=%s") == f"chore(session-arc): adopt {NEW} (EX)"
    assert scratch.committed_files() == BETA_FILES
    assert scratch.meta(NEW) == {"key": "EX", "status": "open", "branch": "feat/here", "created": date.today()}
    assert scratch.git("status", "--porcelain") == ""


def test_adopt_takes_a_title(scratch):
    rc, result = scratch.arc("adopt", NEW, "--key", "EX", "--title", "Beta — the second")
    assert (rc, result["status"]) == (0, "committed"), result
    assert scratch.meta(NEW)["title"] == "Beta — the second"


def test_adopt_on_a_detached_head_is_refused(scratch):
    scratch.git("checkout", "-q", "--detach", "feat/here")
    before = scratch.state()
    rc, result = scratch.arc("adopt", NEW, "--key", "EX")
    assert (rc, result["status"]) == (1, "branch_error"), result
    assert DETACHED in result["reason"]
    assert scratch.state() == before


def test_adopt_on_an_unborn_branch_is_refused(scratch):
    scratch.git("checkout", "-q", "--orphan", "fresh")
    before = scratch.state()
    rc, result = scratch.arc("adopt", NEW, "--key", "EX")
    assert (rc, result["status"]) == (1, "branch_error"), result
    assert UNBORN in result["reason"]
    assert scratch.state() == before


def test_bind_on_an_unborn_branch_is_refused(scratch):
    scratch.on("feat/b")
    scratch.git("checkout", "-q", "--orphan", "fresh")
    before = scratch.state()
    rc, result = scratch.arc("bind", "alpha")
    assert (rc, result["status"]) == (1, "branch_error"), result
    assert UNBORN in result["reason"] and "`st-arc bind`" in result["reason"]
    assert scratch.state() == before


def test_adopt_on_a_branch_an_open_arc_is_bound_to_is_refused_naming_it(scratch):
    scratch.on("feat/a")
    before = scratch.state()
    rc, result = scratch.arc("adopt", NEW, "--key", "EX")
    assert (rc, result["status"]) == (1, "arc_error"), result
    assert BOUND_HERE in result["reason"] and "'alpha'" in result["reason"]
    assert scratch.state() == before


def test_a_closed_arc_bound_here_does_not_stop_adopt(scratch):
    scratch.on("feat/closed")
    rc, result = scratch.arc("adopt", NEW, "--key", "EX")
    assert (rc, result["status"]) == (0, "committed"), result


def test_adopt_on_the_remotes_default_branch_warns(scratch):
    scratch.on("main")
    rc, result = scratch.arc("adopt", NEW, "--key", "EX")
    assert (rc, result["status"]) == (0, "committed"), result
    assert len(result["warnings"]) == 1 and DEFAULT_WARNING in result["warnings"][0]


def test_adopt_runs_the_new_arc_checks(scratch):
    before = scratch.state()
    rc, result = scratch.arc("adopt", NEW, "--key", "AL")
    assert (rc, result["status"]) == (1, "key_error"), result
    assert KEY_TAKEN in result["reason"]
    assert scratch.state() == before


def test_a_file_someone_staged_stays_staged_and_out_of_the_adopt_commit(scratch):
    (scratch.project / "code.txt").write_text("staged by the user\n")
    scratch.git("add", "code.txt")

    rc, result = scratch.arc("adopt", NEW, "--key", "EX")

    assert (rc, result["status"]) == (0, "committed"), result
    assert scratch.committed_files() == BETA_FILES
    assert scratch.git("diff", "--cached", "--name-only") == "code.txt"


def test_a_rejected_adopt_commit_leaves_everything_as_it_was(scratch):
    scratch.reject_commits()
    before = scratch.state()

    rc, result = scratch.arc("adopt", NEW, "--key", "EX")

    assert (rc, result["status"], result["rolled_back"]) == (1, "failed", True), result
    assert "rejected by the fixture" in result["reason"]
    assert scratch.state() == before
    scratch.allow_commits()
    assert scratch.arc("adopt", NEW, "--key", "EX")[1]["status"] == "committed"


# ---- bind ------------------------------------------------------------------------------------------

def test_bind_moves_the_arc_to_this_branch_writing_only_its_branch(scratch):
    scratch.on("feat/b")
    scratch.commit_file("code.txt", "on b\n", "work on the new branch before the bind")
    before_meta, before_head = scratch.meta("alpha"), scratch.git("rev-parse", "HEAD")

    rc, result = scratch.arc("bind", "alpha")

    assert (rc, result["status"]) == (0, "committed"), result
    assert (result["arc"], result["key"], result["branch"]) == ("alpha", "AL", "feat/b")
    assert scratch.meta("alpha") == {**before_meta, "branch": "feat/b"}
    assert scratch.git("rev-parse", "HEAD~1") == before_head
    assert scratch.committed_files() == [ALPHA_YAML]
    assert scratch.git("log", "-1", "--format=%s") == "chore(session-arc): bind alpha (AL) to feat/b"
    assert scratch.git("status", "--porcelain") == ""


def test_bind_when_the_recorded_branch_is_gone_goes_ahead(scratch):
    scratch.on("feat/b")
    scratch.git("branch", "-q", "-D", "feat/a")
    rc, result = scratch.arc("bind", "alpha")
    assert (rc, result["status"]) == (0, "committed"), result


def test_bind_on_a_detached_head_is_refused(scratch):
    scratch.git("checkout", "-q", "--detach", "feat/b")
    before = scratch.state()
    rc, result = scratch.arc("bind", "alpha")
    assert (rc, result["status"]) == (1, "branch_error"), result
    assert DETACHED in result["reason"]
    assert scratch.state() == before


def test_bind_an_arc_this_branch_does_not_hold_is_refused_saying_where_it_is(scratch):
    before = scratch.state()                                   # on feat/here: no alpha
    rc, result = scratch.arc("bind", "alpha")
    assert (rc, result["status"]) == (1, "arc_error"), result
    assert NOT_HERE in result["reason"] and "Merge the branch that holds it" in result["reason"]
    assert "refs/heads/feat/a" in result["reason"]
    assert scratch.state() == before


def test_an_uncommitted_arc_yaml_is_not_on_the_branch_either(scratch):
    _arc(scratch.project, "loose", _arc_yaml("LO", "feat/x"))   # in the working tree only
    before = scratch.state()
    rc, result = scratch.arc("bind", "loose")
    assert (rc, result["status"]) == (1, "arc_error"), result
    assert NOT_HERE in result["reason"]
    assert scratch.state() == before


def test_bind_a_closed_arc_is_refused(scratch):
    scratch.on("feat/closed")
    scratch.git("checkout", "-q", "-b", "feat/after")
    before = scratch.state()
    rc, result = scratch.arc("bind", "old")
    assert (rc, result["status"]) == (1, "arc_error"), result
    assert CLOSED in result["reason"] and "status: open" in result["reason"]
    assert scratch.state() == before


def test_bind_an_arc_already_bound_here_changes_nothing(scratch):
    scratch.on("feat/a")
    before = scratch.state()
    rc, result = scratch.arc("bind", "alpha")
    assert (rc, result["status"], result["commit"]) == (0, "unchanged", None), result
    assert "already bound" in result["reason"]
    assert scratch.state() == before


def test_bind_on_a_branch_another_open_arc_is_bound_to_is_refused_naming_it(scratch):
    scratch.on("feat/b")
    _arc(scratch.project, "gamma", _arc_yaml("GA", "feat/b"))
    scratch.git("add", ".claude")
    scratch.git("commit", "-q", "-m", "arc gamma, bound to feat/b")
    before = scratch.state()

    rc, result = scratch.arc("bind", "alpha")

    assert (rc, result["status"]) == (1, "arc_error"), result
    assert BOUND_HERE in result["reason"] and "'gamma'" in result["reason"]
    assert scratch.state() == before


def test_bind_is_refused_while_the_recorded_branch_holds_commits_this_one_lacks(scratch):
    scratch.on("feat/a")
    scratch.commit_file("code.txt", "more on a\n", "the arc went on on feat/a")
    scratch.on("feat/b")
    before = scratch.state()

    rc, result = scratch.arc("bind", "alpha")

    assert (rc, result["status"]) == (1, "arc_error"), result
    assert UNMERGED in result["reason"] and "refs/heads/feat/a" in result["reason"]
    assert "Merge it into 'feat/b' first" in result["reason"]
    assert scratch.state() == before
    scratch.git("merge", "-q", "--no-edit", "feat/a")                         # the control: merged,
    assert scratch.arc("bind", "alpha")[1]["status"] == "committed"           # it goes through


def test_a_remote_tracking_copy_of_the_recorded_branch_counts_too(scratch):
    scratch.on("feat/a")
    scratch.commit_file("code.txt", "pushed on a\n", "the arc went on, pushed")
    scratch.git("push", "-q", "origin", "feat/a")
    scratch.on("feat/b")
    scratch.git("branch", "-q", "-D", "feat/a")                # only refs/remotes/origin/feat/a is left
    before = scratch.state()

    rc, result = scratch.arc("bind", "alpha")

    assert (rc, result["status"]) == (1, "arc_error"), result
    assert UNMERGED in result["reason"] and "refs/remotes/origin/feat/a" in result["reason"]
    assert scratch.state() == before


def test_bind_with_uncommitted_changes_to_the_arc_yaml_is_refused(scratch):
    scratch.on("feat/b")
    arc_yaml = scratch.project / ALPHA_YAML
    arc_yaml.write_text(arc_yaml.read_text() + "ticket: X-1\n")
    before = scratch.state()
    rc, result = scratch.arc("bind", "alpha")
    assert (rc, result["status"]) == (1, "checkout_error"), result
    assert DIRTY_ARC in result["reason"]
    assert scratch.state() == before


def test_bind_an_unreadable_arc_yaml_is_refused_with_its_reason(scratch):
    scratch.on("feat/b")
    scratch.commit_file(ALPHA_YAML, "key: AL\nstatus: open\nbranch: feat/a\ncreated: 2026-12-01\nstauts: x\n",
                        "a typo")
    before = scratch.state()
    rc, result = scratch.arc("bind", "alpha")
    assert (rc, result["status"]) == (1, "arc_error"), result
    assert UNREADABLE in result["reason"] and "stauts" in result["reason"]
    assert scratch.state() == before


def test_bind_with_another_arcs_arc_yaml_unreadable_is_refused(scratch):
    scratch.on("feat/b")
    scratch.commit_file(".claude/arcs/broken/arc.yaml", "key: [\n", "an unreadable arc.yaml")
    before = scratch.state()
    rc, result = scratch.arc("bind", "alpha")
    assert (rc, result["status"]) == (1, "arc_error"), result
    assert "cannot be shown NOT to be bound to this branch" in result["reason"]
    assert scratch.state() == before


def test_bind_a_name_that_is_not_one_folder_is_refused(scratch):
    rc, result = scratch.arc("bind", "a/b")
    assert (rc, result["status"]) == (1, "arc_error"), result
    assert BAD_NAME in result["reason"]


def test_a_file_someone_staged_stays_staged_and_out_of_the_bind_commit(scratch):
    scratch.on("feat/b")
    (scratch.project / "code.txt").write_text("staged by the user\n")
    scratch.git("add", "code.txt")

    rc, result = scratch.arc("bind", "alpha")

    assert (rc, result["status"]) == (0, "committed"), result
    assert scratch.committed_files() == [ALPHA_YAML]
    assert scratch.git("diff", "--cached", "--name-only") == "code.txt"


def test_a_rejected_bind_commit_leaves_everything_as_it_was(scratch):
    scratch.on("feat/b")
    scratch.reject_commits()
    before = scratch.state()

    rc, result = scratch.arc("bind", "alpha")

    assert (rc, result["status"], result["rolled_back"]) == (1, "failed", True), result
    assert scratch.state() == before                       # arc.yaml's bytes included
    scratch.allow_commits()
    assert scratch.arc("bind", "alpha")[1]["status"] == "committed"
