"""`st-arc start` — a new arc on a new branch (session-arcs step 1.8, slice B; ARC-D11, AB-D22).

`start <name> --key K [--from REF] [--branch B] [--worktree [PATH]] [--title T]`:

- runs the new-arc checks (`keys.check_new_arc`) before anything is created;
- branches `B` (default: the arc's name) from `REF` (default: the remote's default branch,
  `refs/remotes/origin/HEAD` — never a spelled `main`); with no such ref it refuses asking for
  `--from`, and when the LOCAL branch of that name holds commits the remote one lacks it refuses
  too, naming both ways to say which is meant;
- in place: refuses uncommitted changes to tracked files (the checkout is about to switch), switches
  to `B`, writes the scaffold and commits it — ONE commit, on top of the branch point, which
  `arc.yaml` records as `last_handoff_head`;
- with `--worktree [PATH]` (default `../<repo-folder>-<arc>`): adds a worktree on `B` and writes and
  commits INSIDE it; this checkout's branch and files do not move;
- the register that scaffolds is the one at the branch point, read in the new checkout;
- on any failure — a rejecting pre-commit hook is the fixture — everything created is undone: the
  files, the switch, the worktree, the branch. Branches, worktrees, HEAD, `git status` and the disk
  are as before, and the same command then succeeds.

Every test runs the real `st-arc` launcher (`conftest.st_engine`) with PATH and cwd pinned, against a
scratch repository copied from a module template — never a real repository. Every refusal is
asserted by its own sentence. Self-contained on purpose — the mutation tool copies one test file plus
conftest.py.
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
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nold status\n<!-- /ref:current-status -->\n"
TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 Foo\n<!-- /ref:backlog -->\n"
PROJECT = "proj"
ARC = "oficina"
SCAFFOLD = [".claude/arcs/oficina/arc.yaml", ".claude/arcs/oficina/context.md", ".claude/arcs/oficina/tasks.md"]

# The refusals' own sentences.
NO_DEFAULT = "pass --from"
LOCAL_AHEAD = "holds commits the remote's default branch lacks"
BRANCH_EXISTS = "already exists — an arc starts on a new branch"
BAD_BRANCH = "is not a valid branch name"
DIRTY = "has uncommitted changes to tracked files"
NO_SUCH_REF = "names no commit here"
WORKTREE_EXISTS = "already exists — a worktree is added at a new folder"
NO_PARENT = "does not exist — create it first"
SHARED_ROOT = "every worktree of this clone shares it"
REF_SCHEMA_1 = "the branch point's register is schema 1"
UNBORN = "has no commit yet"
KEY_IN_TEXT = "would mint ids those lines already spell"
NAME_TAKEN = "the folder is an arc's only name"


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


@pytest.fixture(scope="module")
def template(tmp_path_factory, st_engine) -> Path:
    """A bare remote and a project on `feat/here` (one commit ahead of `main`); `origin/HEAD` -> main."""
    base = tmp_path_factory.mktemp("arc-start-template")
    env = _env(st_engine)
    _git(base, "init", "-q", "--bare", "remote.git", env=env)
    project = base / PROJECT
    _git(base, "init", "-q", "-b", "main", PROJECT, env=env)
    _write(project / ".claude" / "handoff" / "registry.yaml", REGISTRY)
    _write(project / ".claude" / "context.md", CONTEXT)
    _write(project / ".claude" / "tasks.md", TASKS)
    _write(project / ".gitignore", ".claude/local/\n")
    _write(project / "docs" / "models.md", "We compared GPT-5 with a local 14B.\n")
    _write(project / "code.txt", "0\n")
    _git(project, "add", ".", env=env)
    _git(project, "commit", "-q", "-m", "init", env=env)
    _git(project, "remote", "add", "origin", str(base / "remote.git"), env=env)
    _git(project, "push", "-q", "origin", "main", env=env)
    _git(project, "remote", "set-head", "origin", "main", env=env)
    _git(project, "checkout", "-q", "-b", "feat/here", env=env)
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

    # -- git --
    def git(self, *args: str, cwd: Path = None, check: bool = True) -> str:
        done = _git(cwd or self.project, *args, env=self.env, check=check)
        return done.stdout.strip() if check else str(done.returncode)

    def rev(self, ref: str, cwd: Path = None) -> str:
        return self.git("rev-parse", ref, cwd=cwd)

    def probe(self, *args: str) -> str:
        """git's answer whatever its exit code — for a state that may have no HEAD."""
        return _git(self.project, *args, env=self.env, check=False).stdout.strip()

    def reject_commits(self) -> None:
        hook = self.project / ".git" / "hooks" / "pre-commit"
        _write(hook, "#!/bin/sh\necho 'rejected by the fixture' >&2\nexit 1\n")
        hook.chmod(0o755)

    def allow_commits(self) -> None:
        (self.project / ".git" / "hooks" / "pre-commit").unlink()

    # -- the command --
    def arc(self, *args: str, cwd: Path = None):
        cwd = Path(cwd or self.project)
        assert cwd.resolve().is_relative_to(self.base.resolve()), cwd   # never a real repository
        done = subprocess.run(["st-arc", *args], cwd=cwd, env=self.env, capture_output=True, encoding="utf-8")
        try:
            result = json.loads(done.stdout)
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")
        return done.returncode, result

    # -- what is there --
    def state(self) -> dict:
        """Everything a rolled-back start must leave as it found it — git's view AND the disk's."""
        return {
            "branches": self.git("for-each-ref", "--format=%(refname) %(objectname)", "refs/heads"),
            "worktrees": self.git("worktree", "list", "--porcelain"),
            "head": self.probe("rev-parse", "-q", "--verify", "HEAD"),
            "on": self.probe("symbolic-ref", "-q", "HEAD"),
            "status": self.git("status", "--porcelain", "--untracked-files=all"),
            "disk": sorted(p.relative_to(self.base).as_posix() for p in self.base.rglob("*")
                           if ".git" not in p.relative_to(self.base).parts),
        }

    def arc_yaml(self, name: str = ARC, cwd: Path = None) -> dict:
        return yaml.safe_load(((cwd or self.project) / ".claude" / "arcs" / name / "arc.yaml").read_text())

    def committed_files(self, cwd: Path = None) -> list:
        return sorted(self.git("show", "--name-only", "--format=", "HEAD", cwd=cwd).splitlines())


@pytest.fixture
def scratch(template, tmp_path, st_engine) -> Scratch:
    return Scratch(template, tmp_path, st_engine)


# ---- in place ------------------------------------------------------------------------------------

def test_start_branches_from_the_remotes_default_switches_and_commits_the_scaffold(scratch):
    origin_main = scratch.rev("refs/remotes/origin/main")

    rc, result = scratch.arc("start", ARC, "--key", "ZZ")

    assert (rc, result["status"]) == (0, "committed"), result
    assert (result["arc"], result["key"], result["branch"], result["worktree"]) == (ARC, "ZZ", ARC, None)
    assert scratch.git("rev-parse", "--abbrev-ref", "HEAD") == ARC
    assert scratch.rev("HEAD~1") == origin_main                    # ONE commit, on the branch point
    assert result["commit"] == scratch.rev("HEAD")
    assert scratch.git("log", "-1", "--format=%s") == f"chore(session-arc): start {ARC} (ZZ)"
    assert scratch.committed_files() == SCAFFOLD
    assert scratch.arc_yaml() == {"key": "ZZ", "status": "open", "branch": ARC,
                                  "created": date.today(), "last_handoff_head": origin_main}
    assert scratch.git("status", "--porcelain") == ""
    assert (scratch.project / "code.txt").read_text() == "0\n"     # feat/here's work is not on it
    assert scratch.git("config", f"branch.{ARC}.merge", check=False) == "1"   # tracks nothing


def test_from_branch_and_title_are_taken(scratch):
    here = scratch.rev("feat/here")

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--from", "feat/here", "--branch", "work/zz",
                             "--title", "Oficina — context")

    assert (rc, result["status"], result["branch"]) == (0, "committed", "work/zz"), result
    assert scratch.git("rev-parse", "--abbrev-ref", "HEAD") == "work/zz"
    assert scratch.rev("HEAD~1") == here
    meta = scratch.arc_yaml()
    assert (meta["branch"], meta["title"], meta["last_handoff_head"]) == ("work/zz", "Oficina — context", here)


def test_start_from_a_subfolder_works_on_the_work_trees_top(scratch):
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", cwd=scratch.project / "docs")

    assert (rc, result["status"]) == (0, "committed"), result
    assert scratch.committed_files() == SCAFFOLD
    assert not (scratch.project / "docs" / ".claude").exists()


def test_without_a_remote_default_branch_start_asks_for_from(scratch):
    scratch.git("remote", "set-head", "origin", "-d")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ")

    assert (rc, result["status"]) == (1, "branch_error"), result
    assert NO_DEFAULT in result["reason"]
    assert scratch.state() == before
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--from", "main")      # the control
    assert (rc, result["status"]) == (0, "committed"), result


def test_a_local_default_branch_ahead_of_the_remote_is_refused_naming_both(scratch):
    scratch.git("checkout", "-q", "main")
    (scratch.project / "code.txt").write_text("unpushed\n")
    scratch.git("commit", "-q", "-am", "an unpushed commit on main")
    scratch.git("checkout", "-q", "feat/here")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ")

    assert (rc, result["status"]) == (1, "branch_error"), result
    assert LOCAL_AHEAD in result["reason"]
    assert "--from main" in result["reason"] and "--from origin/main" in result["reason"]
    assert scratch.state() == before
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--from", "origin/main")   # said which
    assert (rc, result["status"]) == (0, "committed"), result


def test_a_local_default_branch_behind_the_remote_is_no_reason_to_refuse(scratch):
    scratch.git("push", "-q", "origin", "feat/here:main")    # origin/main moves on; local main lags
    rc, result = scratch.arc("start", ARC, "--key", "ZZ")
    assert (rc, result["status"]) == (0, "committed"), result
    assert scratch.rev("HEAD~1") == scratch.rev("feat/here")


def test_from_a_ref_that_names_no_commit_is_refused(scratch):
    before = scratch.state()
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--from", "no-such-branch")
    assert (rc, result["status"]) == (1, "branch_error"), result
    assert NO_SUCH_REF in result["reason"]
    assert scratch.state() == before


def test_a_branch_that_exists_is_refused(scratch):
    before = scratch.state()
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--branch", "main")
    assert (rc, result["status"]) == (1, "branch_error"), result
    assert BRANCH_EXISTS in result["reason"]
    assert scratch.state() == before


@pytest.mark.parametrize("name", ["bad..name", "-leading", "ends.lock", "@{-1}"],
                         ids=["dot-dot", "leading-dash", "lock-suffix", "previous-branch"])
def test_a_branch_name_git_would_refuse_is_refused_first(scratch, name):
    before = scratch.state()
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", f"--branch={name}")   # `=`: "-leading" is a value
    assert (rc, result["status"]) == (1, "branch_error"), result
    assert BAD_BRANCH in result["reason"]
    assert scratch.state() == before


@pytest.mark.parametrize("staged", [False, True], ids=["unstaged", "staged"])
def test_uncommitted_changes_to_tracked_files_are_refused_in_place(scratch, staged):
    (scratch.project / "code.txt").write_text("edited\n")
    if staged:
        scratch.git("add", "code.txt")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ")

    assert (rc, result["status"]) == (1, "checkout_error"), result
    assert DIRTY in result["reason"]
    assert scratch.state() == before


def test_an_untracked_file_does_not_stop_an_in_place_start(scratch):
    (scratch.project / "scratch-notes.txt").write_text("mine\n")
    rc, result = scratch.arc("start", ARC, "--key", "ZZ")
    assert (rc, result["status"]) == (0, "committed"), result
    assert (scratch.project / "scratch-notes.txt").read_text() == "mine\n"
    assert scratch.committed_files() == SCAFFOLD


def test_the_key_checks_run_before_anything_is_created(scratch):
    before = scratch.state()
    rc, result = scratch.arc("start", ARC, "--key", "GPT")
    assert (rc, result["status"]) == (1, "key_error"), result
    assert KEY_IN_TEXT in result["reason"]
    assert "rolled_back" not in result                     # refused before anything was made
    assert scratch.state() == before


def test_the_key_checks_run_again_on_the_branch_points_own_text(scratch):
    """The arc lives on its new branch, beside the branch point's tracked text — not this checkout's."""
    scratch.git("checkout", "-q", "-b", "ids", "main")
    _write(scratch.project / "docs" / "ids.md", "EX-7 is an id the branch point already spells.\n")
    scratch.git("add", "docs/ids.md")
    scratch.git("commit", "-q", "-m", "an EX id")
    scratch.git("checkout", "-q", "feat/here")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "EX", "--from", "ids")

    assert (rc, result["status"], result["rolled_back"]) == (1, "key_error", True), result
    assert KEY_IN_TEXT in result["reason"] and "docs/ids.md:1" in result["reason"]
    assert scratch.state() == before
    rc, result = scratch.arc("start", ARC, "--key", "EX", "--from", "feat/here")   # the control
    assert (rc, result["status"]) == (0, "committed"), result


def test_a_name_in_use_is_refused(scratch):
    assert scratch.arc("start", ARC, "--key", "ZZ")[1]["status"] == "committed"
    scratch.git("checkout", "-q", "feat/here")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "EX", "--branch", "other")

    assert (rc, result["status"]) == (1, "key_error"), result
    assert NAME_TAKEN in result["reason"] and "rolled_back" not in result
    assert scratch.state() == before


def test_an_unborn_branch_is_refused_in_place(scratch):
    scratch.git("checkout", "-q", "--orphan", "fresh")
    scratch.git("rm", "-r", "-q", "--cached", ".")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ")

    assert (rc, result["status"]) == (1, "branch_error"), result
    assert UNBORN in result["reason"]
    assert scratch.state() == before


def test_a_branch_point_whose_register_is_schema_1_is_refused_and_undone(scratch):
    scratch.git("checkout", "-q", "-b", "old", "main")
    (scratch.project / ".claude" / "handoff" / "registry.yaml").write_text("version: 1\nroles: {}\n")
    scratch.git("commit", "-q", "-am", "a schema-1 register")
    scratch.git("checkout", "-q", "feat/here")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--from", "old")

    assert (rc, result["status"]) == (1, "branch_error"), result
    assert REF_SCHEMA_1 in result["reason"] and result["rolled_back"] is True
    assert scratch.state() == before


@pytest.mark.parametrize("detached", [False, True], ids=["on-a-branch", "detached"])
def test_a_rejected_commit_leaves_the_checkout_as_it_was(scratch, detached):
    if detached:
        scratch.git("checkout", "-q", "--detach", "feat/here")
    (scratch.project / "untracked.txt").write_text("stays\n")
    scratch.reject_commits()
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ")

    assert (rc, result["status"], result["rolled_back"]) == (1, "failed", True), result
    assert "rejected by the fixture" in result["reason"]
    assert scratch.state() == before                     # branch gone, back where it was, no folder
    assert not (scratch.project / ".claude" / "arcs").exists()
    scratch.allow_commits()
    rc, result = scratch.arc("start", ARC, "--key", "ZZ")                       # and nothing is left
    assert (rc, result["status"]) == (0, "committed"), result                   # in the retry's way


def test_a_branch_point_with_no_register_is_refused_and_undone(scratch):
    scratch.git("checkout", "-q", "-b", "noreg", "main")
    scratch.git("rm", "-q", ".claude/handoff/registry.yaml")
    scratch.git("commit", "-q", "-m", "no register")
    scratch.git("checkout", "-q", "feat/here")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--from", "noreg")

    assert (rc, result["status"], result["rolled_back"]) == (1, "branch_error", True), result
    assert "has no register this can read" in result["reason"]
    assert scratch.state() == before


@pytest.mark.parametrize("worktree", [False, True], ids=["in-place", "worktree"])
def test_a_post_checkout_hook_that_fails_is_undone_too(scratch, worktree):
    """`git switch` and `git worktree add` take effect and STILL exit 1 when a post-checkout hook
    fails (measured): the undo of each is pushed before its step, and judges by state."""
    hook = scratch.project / ".git" / "hooks" / "post-checkout"
    _write(hook, "#!/bin/sh\necho 'refused by the fixture' >&2\nexit 1\n")
    hook.chmod(0o755)
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", *(["--worktree"] if worktree else []))

    assert (rc, result["status"], result["rolled_back"]) == (1, "failed", True), result
    assert "refused by the fixture" in result["reason"]
    assert scratch.state() == before


# ---- with a worktree -----------------------------------------------------------------------------

def test_with_worktree_the_arc_is_committed_inside_a_sibling_worktree(scratch):
    before = scratch.state()
    origin_main = scratch.rev("refs/remotes/origin/main")
    sibling = scratch.base / f"{PROJECT}-{ARC}"

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree")

    assert (rc, result["status"]) == (0, "committed"), result
    assert Path(result["worktree"]) == sibling
    assert str(sibling) in result["next"] and "harness" in result["next"]
    assert scratch.git("rev-parse", "--abbrev-ref", "HEAD", cwd=sibling) == ARC
    assert scratch.rev("HEAD~1", cwd=sibling) == origin_main
    assert scratch.committed_files(cwd=sibling) == SCAFFOLD
    assert scratch.arc_yaml(cwd=sibling)["last_handoff_head"] == origin_main
    assert scratch.git("status", "--porcelain", cwd=sibling) == ""
    after = scratch.state()                               # this checkout did not move
    assert (after["head"], after["on"], after["status"]) == (before["head"], before["on"], before["status"])
    assert not (scratch.project / ".claude" / "arcs").exists()
    assert len(scratch.git("worktree", "list", "--porcelain").split("\n\n")) == 2


def test_with_worktree_path_the_worktree_goes_there(scratch):
    target = scratch.base / "elsewhere" / "zz"
    target.parent.mkdir()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree", str(target))

    assert (rc, result["status"], Path(result["worktree"])) == (0, "committed", target), result
    assert scratch.committed_files(cwd=target) == SCAFFOLD


def test_a_worktree_folder_that_exists_is_refused(scratch):
    (scratch.base / f"{PROJECT}-{ARC}").mkdir()
    before = scratch.state()
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree")
    assert (rc, result["status"]) == (1, "checkout_error"), result
    assert WORKTREE_EXISTS in result["reason"]
    assert scratch.state() == before


def test_a_worktree_whose_parent_folder_is_missing_is_refused(scratch):
    before = scratch.state()
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree", str(scratch.base / "no" / "zz"))
    assert (rc, result["status"]) == (1, "checkout_error"), result
    assert NO_PARENT in result["reason"]
    assert scratch.state() == before


def test_with_worktree_uncommitted_changes_here_do_not_matter(scratch):
    (scratch.project / "code.txt").write_text("edited\n")
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree")
    assert (rc, result["status"]) == (0, "committed"), result
    assert (scratch.project / "code.txt").read_text() == "edited\n"


@pytest.mark.parametrize("source", ["git-config", "environment"])
def test_with_worktree_a_tracking_root_every_worktree_shares_is_refused(scratch, source):
    """Even one that names this checkout's own default folder: the NEW worktree would resolve it too."""
    if source == "git-config":
        scratch.git("config", "--local", "sessiontracking.root", str(scratch.project / ".claude"))
    else:
        scratch.env["SESSION_TRACKING_ROOT"] = str(scratch.project / ".claude")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree")

    assert (rc, result["status"]) == (2, "error"), result
    assert SHARED_ROOT in result["reason"]
    assert scratch.state() == before


def test_a_rejected_commit_leaves_no_worktree_and_no_branch(scratch):
    scratch.reject_commits()
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree")

    assert (rc, result["status"], result["rolled_back"]) == (1, "failed", True), result
    assert scratch.state() == before                      # includes: the sibling folder is gone
    assert not (scratch.base / f"{PROJECT}-{ARC}").exists()
    scratch.allow_commits()
    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree")
    assert (rc, result["status"]) == (0, "committed"), result


def test_a_branch_that_moved_during_the_command_is_left_in_place_and_said(scratch):
    """Rollback deletes the new branch only while it still points at the branch point: a commit that
    landed on it meanwhile — here a post-checkout hook's — is someone's work."""
    hook = scratch.project / ".git" / "hooks" / "post-checkout"
    _write(hook, f"#!/bin/sh\n[ \"$(git rev-parse --abbrev-ref HEAD)\" = {ARC} ] || exit 0\n"
                 f"git commit -q --allow-empty --no-verify -m 'moved by the fixture'\n")
    hook.chmod(0o755)
    scratch.reject_commits()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree")

    assert (rc, result["status"], result["rolled_back"]) == (1, "rollback_failed", False), result
    assert "rejected by the fixture" in result["reason"] and "left in place" in result["reason"]
    assert scratch.git("log", "-1", "--format=%s", ARC) == "moved by the fixture"   # kept
    assert not (scratch.base / f"{PROJECT}-{ARC}").exists()        # the rest WAS undone


def test_a_worktree_git_cannot_create_leaves_nothing_and_says_failed(scratch):
    """`git worktree add` fails BEFORE making the folder: its undo, pushed already, must find nothing
    to remove rather than report a failed rollback."""
    locked = scratch.base / "locked"
    locked.mkdir()
    locked.chmod(0o555)
    try:
        before = scratch.state()
        rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--worktree", str(locked / "zz"))
        assert (rc, result["status"], result["rolled_back"]) == (1, "failed", True), result
        assert scratch.state() == before
    finally:
        locked.chmod(0o755)


def test_with_worktree_a_schema_1_branch_point_is_refused_and_undone(scratch):
    scratch.git("checkout", "-q", "-b", "old", "main")
    (scratch.project / ".claude" / "handoff" / "registry.yaml").write_text("version: 1\nroles: {}\n")
    scratch.git("commit", "-q", "-am", "a schema-1 register")
    scratch.git("checkout", "-q", "feat/here")
    before = scratch.state()

    rc, result = scratch.arc("start", ARC, "--key", "ZZ", "--from", "old", "--worktree")

    assert (rc, result["status"]) == (1, "branch_error"), result
    assert REF_SCHEMA_1 in result["reason"] and result["rolled_back"] is True
    assert scratch.state() == before
