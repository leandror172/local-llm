"""A new arc is usable by the existing engine with no hand edit (session-arcs step 1.8, slice B).

Right after `st-arc start` — in place and with `--worktree` — and right after `st-arc adopt`, a real
`st-handoff --arc` is staged and promoted: entry `ZZ#1`, a task filed to the arc's OWN task file, and
a replace block into a scaffolded region whose base was fetched with `st-resume --region … --arc`.

Harvest and the commits `st-arc` makes (AB-D22 (1)): scaffolding an arc is not session work.

- On `--arc`'s own boundary the arc command's commit touches only the arc's folder, which
  `written_by_a_handoff` already drops.
- An ADOPTED arc records no `last_handoff_head`, so its first harvest falls back to the legacy
  boundary — the newest handoff SUBJECT (step 5.3's acceptance) — and that listing, like every
  legacy listing, leaves out a commit whose subject starts `chore(session-arc): `. Measured
  2026-12-07: no commit on any ref of the five repositories has that subject, and `st-arc` refuses
  register schema 1, so a schema-1 harvest lists exactly what it did.

Every `st-arc` subcommand refuses under register schema 1 (`close` itself: test_arc_close.py). Every command runs
through its launcher (`conftest.st_engine`) with PATH and cwd pinned, on a scratch copy of a module
template. Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import json
import os
import shutil
import subprocess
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
LEGACY = "chore(session-handoff): session 7 — the last handoff before arcs"
SCHEMA_2 = "arcs need register schema 2"


def _env(engine: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _git(cwd: Path, *args: str, env: dict) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
    return done.stdout.strip()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture(scope="module")
def template(tmp_path_factory, st_engine) -> Path:
    """`main` pushed, `origin/HEAD` -> main; the checkout on `feat/here`: a legacy handoff commit, then
    two commits of work."""
    base = tmp_path_factory.mktemp("arc-engine-template")
    env = _env(st_engine)
    _git(base, "init", "-q", "--bare", "remote.git", env=env)
    project = base / PROJECT
    _git(base, "init", "-q", "-b", "main", PROJECT, env=env)
    _write(project / ".claude" / "handoff" / "registry.yaml", REGISTRY)
    _write(project / ".claude" / "context.md", CONTEXT)
    _write(project / ".claude" / "tasks.md", TASKS)
    _write(project / ".gitignore", ".claude/local/\n")
    _write(project / "code.txt", "0\n")
    _git(project, "add", ".", env=env)
    _git(project, "commit", "-q", "-m", "init", env=env)
    _git(project, "remote", "add", "origin", str(base / "remote.git"), env=env)
    _git(project, "push", "-q", "origin", "main", env=env)
    _git(project, "remote", "set-head", "origin", "main", env=env)
    _git(project, "checkout", "-q", "-b", "feat/here", env=env)
    _git(project, "commit", "-q", "--allow-empty", "-m", LEGACY, env=env)
    for n in ("one", "two"):
        _write(project / "code.txt", f"{n}\n")
        _git(project, "commit", "-q", "-am", f"work {n}", env=env)
    return base


class Scratch:
    def __init__(self, template: Path, tmp_path: Path, engine: Path):
        self.base = tmp_path / "s"
        shutil.copytree(template, self.base, symlinks=True)
        self.project = self.base / PROJECT
        self.env = _env(engine)
        _git(self.project, "remote", "set-url", "origin", str(self.base / "remote.git"), env=self.env)

    def run(self, *command: str, cwd: Path) -> subprocess.CompletedProcess:
        assert Path(cwd).resolve().is_relative_to(self.base.resolve()), cwd   # never a real repository
        return subprocess.run(list(command), cwd=cwd, env=self.env, capture_output=True, encoding="utf-8")

    def arc(self, *args: str, cwd: Path = None):
        done = self.run("st-arc", *args, cwd=cwd or self.project)
        return done.returncode, json.loads(done.stdout)

    def git(self, *args: str, cwd: Path = None) -> str:
        return _git(cwd or self.project, *args, env=self.env)

    def harvest(self, *args: str, cwd: Path = None):
        done = self.run("st-harvest", *args, cwd=cwd or self.project)
        return done.returncode, done.stdout.splitlines(), done.stderr

    def hand_off(self, name: str, cwd: Path) -> dict:
        """Fetch the arc's status region, stage a payload replacing it and filing a task to the arc's
        own task file, promote it. Returns the promote's JSON."""
        fetched = self.run("st-resume", "--region", "arc-status", "--arc", name, cwd=cwd)
        assert fetched.returncode == 0, fetched.stderr
        base = fetched.stdout.splitlines()[0][len("base: "):]
        payload = cwd / ".claude" / "local" / "pending.md"
        _write(payload,
               "---\nsession_title: First session\n---\n## role: log-entry\n\n### summary\nThe first.\n\n"
               "### what_was_done\n- worked\n\n"
               f"## role: arc-status base: {base}\nthe arc's own status\n\n"
               "## role: arc-backlog\n- [ ] ZZ-1 the first task\n")
        staged = self.run("st-handoff", "--payload", str(payload), "--arc", name, cwd=cwd)
        result = json.loads(staged.stdout)
        assert (staged.returncode, result["status"]) == (0, "stage_ok"), result
        promoted = self.run("st-handoff", "--id", result["handle"], cwd=cwd)
        done = json.loads(promoted.stdout)
        assert (promoted.returncode, done["status"]) == (0, "committed"), done
        return done


@pytest.fixture
def scratch(template, tmp_path, st_engine) -> Scratch:
    return Scratch(template, tmp_path, st_engine)


def _assert_the_handoff_landed(scratch: Scratch, cwd: Path, name: str, done: dict, boundary: str) -> None:
    arc_dir = cwd / ".claude" / "arcs" / name
    assert done["entry"] == "ZZ#1"
    assert sorted(p.name for p in (arc_dir / "sessions").iterdir()) == ["001-first-session.md"]
    assert "<!-- arc:backlog -->\n- [ ] ZZ-1 the first task\n<!-- /arc:backlog -->" in (arc_dir / "tasks.md").read_text()
    assert "<!-- arc:status -->\nthe arc's own status\n<!-- /arc:status -->" in (arc_dir / "context.md").read_text()
    assert yaml.safe_load((arc_dir / "arc.yaml").read_text())["last_handoff_head"] == boundary
    assert scratch.git("log", "-1", "--format=%s", cwd=cwd) == \
        "chore(session-handoff): session ZZ#1 — First session"
    assert scratch.git("status", "--porcelain", cwd=cwd) == ""


# ---- start / adopt, then a handoff ---------------------------------------------------------------

@pytest.mark.parametrize("worktree", [False, True], ids=["in-place", "worktree"])
def test_a_started_arc_takes_a_handoff_with_no_hand_edit(scratch, worktree):
    rc, started = scratch.arc("start", ARC, "--key", "ZZ", *(["--worktree"] if worktree else []))
    assert (rc, started["status"]) == (0, "committed"), started
    cwd = Path(started["worktree"]) if worktree else scratch.project

    done = scratch.hand_off(ARC, cwd)

    _assert_the_handoff_landed(scratch, cwd, ARC, done, boundary=started["commit"])
    (cwd / "code.txt").write_text("after\n")
    scratch.git("commit", "-q", "-am", "work after the first handoff", cwd=cwd)
    assert scratch.harvest("--arc", ARC, cwd=cwd) == (0, ["work after the first handoff"], "")


def test_an_adopted_arc_takes_a_handoff_with_no_hand_edit(scratch):
    rc, adopted = scratch.arc("adopt", ARC, "--key", "ZZ")
    assert (rc, adopted["status"]) == (0, "committed"), adopted

    done = scratch.hand_off(ARC, scratch.project)

    _assert_the_handoff_landed(scratch, scratch.project, ARC, done, boundary=adopted["commit"])


# ---- harvest and the arc commands' commits -------------------------------------------------------

def test_an_adopted_arcs_first_harvest_is_the_work_since_the_last_legacy_handoff(scratch):
    assert scratch.arc("adopt", ARC, "--key", "ZZ")[1]["status"] == "committed"

    rc, subjects, err = scratch.harvest("--arc", ARC)

    assert rc == 0 and "records no handoff yet" in err
    assert subjects == ["work two", "work one"]                  # not the adopt commit, not the boundary


def test_a_harvest_outside_any_arc_does_not_list_an_arc_commands_commit(scratch):
    assert scratch.arc("adopt", ARC, "--key", "ZZ")[1]["status"] == "committed"
    assert scratch.harvest() == (0, ["work two", "work one"], "")


def test_an_arc_commands_commit_on_the_arcs_own_boundary_is_dropped_by_its_files(scratch):
    rc, started = scratch.arc("start", ARC, "--key", "ZZ", "--from", "feat/here")
    assert (rc, started["status"]) == (0, "committed"), started
    assert scratch.harvest("--arc", ARC) == (0, [], "")


# ---- what st-arc refuses outright ----------------------------------------------------------------

@pytest.mark.parametrize("args", [
    ["start", ARC, "--key", "ZZ"], ["start", ARC, "--key", "ZZ", "--worktree"], ["adopt", ARC, "--key", "ZZ"],
    ["bind", ARC], ["list"], ["list", "--json"], ["close", ARC],
], ids=["start", "start-worktree", "adopt", "bind", "list", "list-json", "close"])
def test_every_subcommand_refuses_a_schema_1_register(scratch, args):
    (scratch.project / ".claude" / "handoff" / "registry.yaml").write_text("version: 1\nroles: {}\n")
    scratch.git("commit", "-q", "-am", "back to schema 1")
    before = scratch.git("for-each-ref"), scratch.git("status", "--porcelain")

    rc, result = scratch.arc(*args)

    assert (rc, result["status"]) == (2, "error"), result
    assert SCHEMA_2 in result["reason"]
    assert (scratch.git("for-each-ref"), scratch.git("status", "--porcelain")) == before


def test_outside_any_repository_st_arc_says_so(scratch):
    rc, result = scratch.arc("list", cwd=scratch.base)
    assert (rc, result["status"]) == (2, "error"), result
    assert "not inside a git repository" in result["reason"]


@pytest.mark.parametrize("before", [True, False], ids=["before-the-subcommand", "after-it"])
def test_repo_root_names_the_repository_from_anywhere(scratch, before):
    flag = ["--repo-root", str(scratch.project)]
    done = scratch.run("st-arc", *(flag + ["list", "--json"] if before else ["list", "--json"] + flag),
                       cwd=scratch.base)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["arcs"] == []


@pytest.mark.parametrize("command", [["adopt", ARC, "--key", "ZZ"], ["start", ARC, "--key", "ZZ"]],
                         ids=["adopt", "start"])
def test_a_register_the_scaffold_cannot_satisfy_is_the_setups_error_and_nothing_stays(scratch, command):
    registry = scratch.project / ".claude" / "handoff" / "registry.yaml"
    registry.write_text(REGISTRY.replace("locator: {type: ref_block, key: status}", "locator: {type: field, label: Phase}"))
    scratch.git("commit", "-q", "-am", "an arc role no new file can satisfy")
    scratch.git("push", "-q", "origin", "feat/here:main")          # the branch point carries it too
    before = scratch.git("for-each-ref"), scratch.git("status", "--porcelain", "--untracked-files=all")

    rc, result = scratch.arc(*command)

    assert (rc, result["status"]) == (2, "error"), result
    assert "a new arc's file holds only what the scaffold writes" in result["reason"]
    assert result.get("rolled_back", True) is True                 # start had begun: it says so
    assert (scratch.git("for-each-ref"), scratch.git("status", "--porcelain", "--untracked-files=all")) == before


@pytest.mark.parametrize("command", [["list"], ["adopt", ARC, "--key", "ZZ"]], ids=["list", "adopt"])
def test_an_outside_root_that_is_no_store_is_refused(scratch, command):
    """Since session-arcs step 3.4 slice B a tracking root outside the repository runs when it is a usable
    STORE (until then every outside root was refused as "Phase 3"). A plain copy of the files is none, and
    the store check (`store.usable.check_usable_store`) says so."""
    outside = scratch.base / "tracking"
    shutil.copytree(scratch.project / ".claude", outside)
    scratch.git("config", "--local", "sessiontracking.root", str(outside))
    before = scratch.git("for-each-ref"), scratch.git("status", "--porcelain", "--untracked-files=all")

    rc, result = scratch.arc(*command)

    assert (rc, result["status"]) == (2, "error"), result
    assert "cannot be used: it is a non-empty folder that is no tracking store." in result["reason"]
    assert "st-tracking init --external" in result["reason"]
    assert (scratch.git("for-each-ref"), scratch.git("status", "--porcelain", "--untracked-files=all")) == before


LAYOUT_REGISTRY = """\
version: 2
layout:
  arcs: work
roles:
  arc-status:
    scope: arc
    file: work/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
"""


def test_the_arcs_folder_is_the_layouts(scratch):
    (scratch.project / ".claude" / "handoff" / "registry.yaml").write_text(LAYOUT_REGISTRY)
    scratch.git("commit", "-q", "-am", "arcs live in work/")

    rc, adopted = scratch.arc("adopt", ARC, "--key", "ZZ")
    assert (rc, adopted["status"]) == (0, "committed"), adopted
    assert (scratch.project / ".claude" / "work" / ARC / "arc.yaml").is_file()

    rc, listed = scratch.arc("list", "--json")
    assert [row["name"] for row in listed["arcs"]] == [ARC]
    rc, second = scratch.arc("adopt", "other", "--key", "EX")        # the bound-here check reads it too
    assert (rc, second["status"]) == (1, "arc_error"), second
    assert f"already bound to the open arc '{ARC}'" in second["reason"]
