"""`st-arc close <name>` (session-arcs step 1.8, slice C; ARC-D8, ARC-D6 items 2, 5, 6, ARC-D13, AB-D22 (3)).

ONE commit or nothing, on the arc's BOUND branch only. It moves the arc's OPEN tasks — each with its
extent (`locator.open_task_extents`) — out of the arc's task file and onto the end of the region of
the SHARED task-append role, found by property (shared scope, `is_task_append`), keeping their ids;
done tasks stay. It sets `status: closed` (nothing else in `arc.yaml` changes), commits
`chore(session-arc): close <name> (<KEY>)`, and prints every ARC-scoped `ref_block` region of the arc
with its base — found by scope, never by role name — plus the moved ids. Promoting rows is then a
normal handoff to the shared roles.

**Conservation is the proof** (`closing.prove_conserved`), run before anything is written: the shared
file changes only inside its append region, by whole lines appended; the arc file loses whole lines
and nothing else; the lines it loses are the lines the shared region gains; no block marker moves;
no open task line stays behind; no done line moves. Each clause has a doctored-input test below —
no command can trip it, it guards the mover itself.

The tests that run `st-arc` / `st-handoff` / `st-resume` run the real launchers (`conftest.st_engine`)
with PATH and cwd pinned, on a scratch copy of a module template — never a real repository. Every
refusal is asserted by its own sentence. Self-contained on purpose — the mutation tool copies one
test file plus conftest.py.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from sessiontracking.arcs import closing
from sessiontracking.register.locator import open_task_extents

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

ROLES = """\
  current-status:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  notes:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: notes}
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
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
  arc-watch:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: watch-list}
    write_mode: replace
  arc-reading:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: reading-guide}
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
REGISTRY = f"version: 2\nroles:\n{ROLES}"
CONTEXT = ("# Context\n\n<!-- ref:current-status -->\nold status\n<!-- /ref:current-status -->\n\n"
           "<!-- ref:notes -->\n<!-- /ref:notes -->\n")
SHARED = ("# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 Foo\n<!-- /ref:backlog -->\n\n"
          "## Done\n\n- [x] T-0 old\n")
ARC_CONTEXT = ("# zeta\n\n## status\n\n<!-- arc:status -->\n<!-- /arc:status -->\n\n"
               "## watch list\n\n<!-- arc:watch-list -->\n- ZZ-3 is the one that matters now\n"
               "<!-- /arc:watch-list -->\n\n## reading guide\n\n<!-- arc:reading-guide -->\n"
               "<!-- /arc:reading-guide -->\n")
# Every shape the extent rule was measured against (five task files, 2026-12-07).
ARC_TASKS = """\
# zeta

## backlog

<!-- arc:backlog -->
- [ ] ZZ-1 one line
- [x] ZZ-2 done stays
- [ ] ZZ-3 with a body
  continuation line

  more after a blank
  - a nested bullet
  - [ ] ZZ-4 a nested checklist rides along
- [~] ZZ-5 in progress stays
- [ ] ZZ-6 followed by a trailing blank

<!-- /arc:backlog -->

## notes

- [ ] ZZ-7 outside the block, before a rule

---
prose at column 0 stays
"""
MOVED = [
    "- [ ] ZZ-1 one line\n",
    "- [ ] ZZ-3 with a body\n  continuation line\n\n  more after a blank\n  - a nested bullet\n"
    "  - [ ] ZZ-4 a nested checklist rides along\n",
    "- [ ] ZZ-6 followed by a trailing blank\n",
    "- [ ] ZZ-7 outside the block, before a rule\n",
]
ARC_TASKS_AFTER = """\
# zeta

## backlog

<!-- arc:backlog -->
- [x] ZZ-2 done stays
- [~] ZZ-5 in progress stays

<!-- /arc:backlog -->

## notes


---
prose at column 0 stays
"""
SHARED_AFTER = SHARED.replace("- [ ] T-1 Foo\n", "- [ ] T-1 Foo\n" + "".join(MOVED))
PROJECT = "proj"
ARC = "zeta"
BRANCH = "feat/z"
TRACK = ".claude"
ARC_YAML, ARC_TASKS_FILE = f"{TRACK}/arcs/{ARC}/arc.yaml", f"{TRACK}/arcs/{ARC}/tasks.md"
SHARED_FILE = f"{TRACK}/tasks.md"

# The refusals' own sentences.
DETACHED = "`st-arc close` runs on the branch the arc is bound to"
BOUND_ELSEWHERE = "close runs on the arc's bound branch"
NOT_ON_BRANCH = "is not on branch"
ALREADY = "is already closed"
UNREADABLE = "so the arc cannot be closed"
BAD_NAME = "close takes the arc's FOLDER name"
DIRTY = "has uncommitted changes — close rewrites it"
NO_DESTINATION = "no shared role files tasks"
SEVERAL = "several shared roles file tasks"
SHARED_MISSING = "the shared task file tasks.md does not exist"
CLASH = "is already on a task line of tasks.md"
NO_REGION = "the shared task file tasks.md has no region for role 'backlog' to take the arc's open tasks"
CLOSED_HANDOFF = "Closing moved its open tasks to the shared file"
KEY_TAKEN = "a key is never reused, a closed arc's included"
PROMOTE = "Promoting rows is a normal handoff to the shared roles"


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
    path.write_bytes(text.encode("utf-8"))


def _run(command, cwd: Path, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(list(command), cwd=cwd, env=env, capture_output=True, encoding="utf-8")


NEXT = "### next\n- go on\n\n"


def _payload(title: str, sections: str = "", front: str = "", outside: bool = False) -> str:
    """A handoff payload; ``outside`` an arc, the entry is the only place a Next lives."""
    return (f"---\nsession_title: {title}\n{front}---\n## role: log-entry\n\n### summary\n{title}.\n\n"
            f"### what_was_done\n- worked\n\n{NEXT if outside else ''}{sections}")


@pytest.fixture(scope="module")
def template(tmp_path_factory, st_engine) -> Path:
    """`main` pushed (`origin/HEAD` -> main); `feat/z` holds arc `zeta` (ZZ) bound to it — written by
    hand, then ONE real handoff (`ZZ#1`, replacing its status), then its task file by hand, holding
    every measured shape. The checkout is on `feat/z`."""
    base = tmp_path_factory.mktemp("arc-close-template")
    env = _env(st_engine)
    _git(base, "init", "-q", "--bare", "remote.git", env=env)
    project = base / PROJECT
    _git(base, "init", "-q", "-b", "main", PROJECT, env=env)
    _write(project / TRACK / "handoff" / "registry.yaml", REGISTRY)
    _write(project / TRACK / "context.md", CONTEXT)
    _write(project / SHARED_FILE, SHARED)
    _write(project / ".gitignore", ".claude/local/\n")
    _write(project / "code.txt", "0\n")
    _git(project, "add", ".", env=env)
    _git(project, "commit", "-q", "-m", "init", env=env)
    _git(project, "remote", "add", "origin", str(base / "remote.git"), env=env)
    _git(project, "push", "-q", "origin", "main", env=env)
    _git(project, "remote", "set-head", "origin", "main", env=env)

    _git(project, "checkout", "-q", "-b", BRANCH, env=env)
    _write(project / ARC_YAML, f"key: ZZ\ntitle: The zeta arc\nstatus: open\nbranch: {BRANCH}\n"
                               f"created: 2026-12-01\nphase: two\n")
    _write(project / TRACK / "arcs" / ARC / "context.md", ARC_CONTEXT)
    _write(project / ARC_TASKS_FILE, "# zeta\n\n## backlog\n\n<!-- arc:backlog -->\n<!-- /arc:backlog -->\n")
    _git(project, "add", TRACK, env=env)
    _git(project, "commit", "-q", "-m", "arc zeta, by hand", env=env)

    base_of = _run(["st-resume", "--region", "arc-status", "--arc", ARC], project, env)
    assert base_of.returncode == 0, base_of.stderr
    status_base = base_of.stdout.splitlines()[0][len("base: "):]
    payload = project / TRACK / "local" / "first.md"
    _write(payload, _payload("First", f"## role: arc-status base: {status_base}\nthe arc's own status\n"))
    staged = json.loads(_run(["st-handoff", "--payload", str(payload), "--arc", ARC], project, env).stdout)
    assert staged["status"] == "stage_ok", staged
    promoted = json.loads(_run(["st-handoff", "--id", staged["handle"]], project, env).stdout)
    assert (promoted["status"], promoted["entry"]) == ("committed", "ZZ#1"), promoted

    _write(project / ARC_TASKS_FILE, ARC_TASKS)
    _git(project, "commit", "-q", "-am", "zeta's tasks, by hand", env=env)
    return base


class Scratch:
    def __init__(self, template: Path, tmp_path: Path, engine: Path):
        self.base = tmp_path / "s"
        shutil.copytree(template, self.base, symlinks=True)
        self.project = self.base / PROJECT
        self.env = _env(engine)
        self.git("remote", "set-url", "origin", str(self.base / "remote.git"))

    def run(self, *command: str) -> subprocess.CompletedProcess:
        assert self.project.resolve().is_relative_to(self.base.resolve())   # never a real repository
        return _run(command, self.project, self.env)

    def git(self, *args: str) -> str:
        return _git(self.project, *args, env=self.env).stdout.strip()

    def arc(self, *args: str):
        done = self.run("st-arc", *args)
        try:
            return done.returncode, json.loads(done.stdout)
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")

    def close(self):
        done = self.run("st-arc", "close", ARC)
        return done.returncode, json.loads(done.stdout), done.stderr

    def read(self, rel: str) -> str:
        return (self.project / rel).read_bytes().decode("utf-8")

    def commit_file(self, rel: str, text: str, message: str) -> None:
        _write(self.project / rel, text)
        self.git("add", rel)
        self.git("commit", "-q", "-m", message)

    def register(self, roles: str) -> None:
        self.commit_file(f"{TRACK}/handoff/registry.yaml", f"version: 2\nroles:\n{roles}", "another register")

    def meta(self) -> dict:
        return yaml.safe_load(self.read(ARC_YAML))

    def reject_commits(self) -> None:
        hook = self.project / ".git" / "hooks" / "pre-commit"
        _write(hook, "#!/bin/sh\necho 'rejected by the fixture' >&2\nexit 1\n")
        hook.chmod(0o755)

    def allow_commits(self) -> None:
        (self.project / ".git" / "hooks" / "pre-commit").unlink()

    def state(self) -> dict:
        return {
            "refs": self.git("for-each-ref", "--format=%(refname) %(objectname)"),
            "on": _git(self.project, "symbolic-ref", "-q", "HEAD", env=self.env, check=False).stdout.strip(),
            "head": self.git("rev-parse", "HEAD"),
            "status": self.git("status", "--porcelain", "--untracked-files=all"),
            "disk": sorted((p.relative_to(self.project).as_posix(), p.read_bytes() if p.is_file() else b"")
                           for p in self.project.rglob("*") if ".git" not in p.relative_to(self.project).parts),
        }

    def committed_files(self) -> list:
        return sorted(self.git("show", "--name-only", "--format=", "HEAD").splitlines())

    def hand_off(self, payload_text: str, *args: str) -> dict:
        payload = self.project / TRACK / "local" / "pending.md"
        _write(payload, payload_text)
        staged = self.run("st-handoff", "--payload", str(payload), *args)
        result = json.loads(staged.stdout)
        if result["status"] != "stage_ok":
            return result
        return json.loads(self.run("st-handoff", "--id", result["handle"]).stdout)

    def base_of(self, role: str, *args: str) -> str:
        fetched = self.run("st-resume", "--region", role, *args)
        assert fetched.returncode == 0, fetched.stderr
        return fetched.stdout.splitlines()[0][len("base: "):]


@pytest.fixture
def scratch(template, tmp_path, st_engine) -> Scratch:
    return Scratch(template, tmp_path, st_engine)


# ---- what a close does --------------------------------------------------------------------------

def test_close_moves_each_open_task_whole_to_the_shared_backlog_keeping_its_id(scratch):
    meta_before = scratch.meta()

    rc, result, _ = scratch.close()

    assert (rc, result["status"]) == (0, "committed"), result
    assert scratch.read(ARC_TASKS_FILE) == ARC_TASKS_AFTER
    assert scratch.read(SHARED_FILE) == SHARED_AFTER
    assert scratch.meta() == {**meta_before, "status": "closed"}          # branch: stays, as the record
    assert result["moved"] == {"count": 4, "ids": ["ZZ-1", "ZZ-3", "ZZ-6", "ZZ-7"], "file": "tasks.md",
                               "role": "backlog"}
    assert (result["arc"], result["key"], result["branch"]) == (ARC, "ZZ", BRANCH)


def test_close_is_one_commit_of_its_own_three_files(scratch):
    before = scratch.git("rev-parse", "HEAD")

    rc, result, _ = scratch.close()

    assert rc == 0, result
    assert scratch.git("rev-parse", "HEAD~1") == before and result["commit"] == scratch.git("rev-parse", "HEAD")
    assert scratch.git("log", "-1", "--format=%s") == "chore(session-arc): close zeta (ZZ)"
    assert scratch.committed_files() == sorted([ARC_YAML, ARC_TASKS_FILE, SHARED_FILE])
    assert scratch.git("status", "--porcelain", "--untracked-files=all") == ""


def test_close_prints_every_arc_region_by_scope_with_the_base_a_fetch_gives(scratch):
    rc, result, stderr = scratch.close()

    assert rc == 0, result
    shown = {region["role"]: region for region in result["regions"]}
    assert list(shown) == ["arc-status", "arc-watch", "arc-reading", "arc-backlog"]   # register order
    assert shown["arc-status"]["interior"] == "the arc's own status\n"
    assert shown["arc-watch"]["interior"] == "- ZZ-3 is the one that matters now\n"
    assert (shown["arc-reading"]["interior"], shown["arc-reading"]["empty"]) == ("", True)
    assert shown["arc-backlog"]["interior"] == "- [x] ZZ-2 done stays\n- [~] ZZ-5 in progress stays\n\n"
    for role, region in shown.items():
        assert region["base"] == scratch.base_of(role, "--arc", ARC), role
        assert region["file"] == f"arcs/{ARC}/{'tasks' if role == 'arc-backlog' else 'context'}.md"
    assert PROMOTE in result["next"]
    # ...and the same, readable on a terminal.
    assert "- ZZ-3 is the one that matters now" in stderr and "arc-reading" in stderr and "(empty)" in stderr
    assert "moved 4 open tasks to tasks.md (role backlog): ZZ-1, ZZ-3, ZZ-6, ZZ-7" in stderr
    assert PROMOTE in stderr


def test_an_arc_with_no_task_file_closes_with_nothing_moved(scratch):
    scratch.git("rm", "-q", ARC_TASKS_FILE)
    scratch.git("commit", "-q", "-m", "no task file")

    rc, result, _ = scratch.close()

    assert (rc, result["status"]) == (0, "committed"), result
    assert result["moved"] == {"count": 0, "ids": [], "file": None, "role": None}
    assert scratch.committed_files() == [ARC_YAML] and scratch.read(SHARED_FILE) == SHARED
    backlog = next(region for region in result["regions"] if region["role"] == "arc-backlog")
    assert backlog == {"role": "arc-backlog", "file": f"arcs/{ARC}/tasks.md", "base": None, "interior": None,
                       "empty": None, "error": f"arcs/{ARC}/tasks.md does not exist"}   # listed, with why


def test_an_arc_with_no_open_task_closes_with_nothing_moved(scratch):
    scratch.commit_file(ARC_TASKS_FILE, ARC_TASKS_AFTER, "every task done or in progress")

    rc, result, _ = scratch.close()

    assert (rc, result["status"]) == (0, "committed"), result
    assert result["moved"]["count"] == 0
    assert scratch.committed_files() == [ARC_YAML]
    assert scratch.read(ARC_TASKS_FILE) == ARC_TASKS_AFTER and scratch.read(SHARED_FILE) == SHARED


def test_with_nothing_to_move_a_register_with_no_shared_task_role_still_closes(scratch):
    scratch.commit_file(ARC_TASKS_FILE, ARC_TASKS_AFTER, "every task done or in progress")
    scratch.register(ROLES.replace("    write_mode: append\n  done:", "    write_mode: replace\n  done:"))

    rc, result, _ = scratch.close()

    assert (rc, result["status"]) == (0, "committed"), result
    assert scratch.committed_files() == [ARC_YAML]


def test_a_shared_append_role_on_another_file_is_not_a_destination(scratch):
    """`notes` appends on context.md — shared, append, NOT a task file; and `arc-backlog` is a task
    append, NOT shared. Neither is a candidate (found by property, never by name)."""
    rc, result, _ = scratch.close()
    assert (rc, result["moved"]["role"]) == (0, "backlog"), result
    assert scratch.read(f"{TRACK}/context.md") == CONTEXT


def test_a_staged_file_stays_staged_and_out_of_the_close_commit(scratch):
    (scratch.project / "code.txt").write_text("staged by the user\n")
    scratch.git("add", "code.txt")

    rc, result, _ = scratch.close()

    assert (rc, result["status"]) == (0, "committed"), result
    assert "code.txt" not in scratch.committed_files()
    assert scratch.git("diff", "--cached", "--name-only") == "code.txt"


def test_a_rejected_close_commit_leaves_both_task_files_and_arc_yaml_as_at_head(scratch):
    scratch.reject_commits()
    before = scratch.state()

    rc, result, _ = scratch.close()

    assert (rc, result["status"], result["rolled_back"]) == (1, "failed", True), result
    assert "rejected by the fixture" in result["reason"]
    assert scratch.state() == before
    for rel in (ARC_YAML, ARC_TASKS_FILE, SHARED_FILE):
        assert scratch.read(rel).encode("utf-8") == scratch.git("show", f"HEAD:{rel}").encode("utf-8") + b"\n"
    scratch.allow_commits()
    assert scratch.close()[1]["status"] == "committed"


def test_a_move_that_would_not_conserve_is_refused_as_a_tool_bug_before_anything_is_written(
        scratch, monkeypatch, capsys):
    """The proof guards the MOVER, so only a broken mover can trip it: here, in process, one that
    drops the last task on the way. `st-arc`'s own `main` runs, its git under the scratch's env."""
    from sessiontracking.arcs import cli
    monkeypatch.chdir(scratch.project)                 # never the developer's checkout, even by mistake
    for name, value in scratch.env.items():
        if name.startswith("GIT_"):
            monkeypatch.setenv(name, value)
    real = closing.appended_to_region
    monkeypatch.setattr(closing, "appended_to_region", lambda text, spec, chunks: real(text, spec, chunks[:-1]))
    before = scratch.state()

    code = cli.main(["--repo-root", str(scratch.project), "close", ARC])

    result = json.loads(capsys.readouterr().out)
    assert (code, result["status"]) == (1, "internal_tool_bug"), result
    assert "the lines the shared region gains are not the lines the arc's task file lost" in result["reason"]
    assert "TOOL BUG" in result["reason"]
    assert scratch.state() == before


# ---- what close refuses -------------------------------------------------------------------------

def _refused(scratch: Scratch, status: str, sentence: str, rc_expected: int = 1) -> dict:
    before = scratch.state()
    rc, result, _ = scratch.close()
    assert (rc, result["status"]) == (rc_expected, status), result
    assert sentence in result["reason"], result["reason"]
    assert scratch.state() == before
    return result


def test_close_on_a_detached_head_is_refused(scratch):
    scratch.git("checkout", "-q", "--detach")
    _refused(scratch, "branch_error", DETACHED)


def test_close_on_a_branch_the_arc_is_not_bound_to_is_refused_saying_how_to_move_it(scratch):
    scratch.git("checkout", "-q", "-b", "feat/elsewhere")
    result = _refused(scratch, "arc_error", BOUND_ELSEWHERE)
    assert f"bound to branch '{BRANCH}', not 'feat/elsewhere'" in result["reason"]
    assert f"`st-arc bind {ARC}`" in result["reason"]


def test_close_where_the_arc_is_not_committed_is_refused_saying_where_it_is(scratch):
    scratch.git("checkout", "-q", "main")
    result = _refused(scratch, "arc_error", NOT_ON_BRANCH)
    assert f"refs/heads/{BRANCH}" in result["reason"]


def test_closing_a_closed_arc_is_refused(scratch):
    assert scratch.close()[1]["status"] == "committed"
    _refused(scratch, "arc_error", ALREADY)


def test_an_unreadable_arc_yaml_is_refused_with_its_reason(scratch):
    scratch.commit_file(ARC_YAML, "key: ZZ\nstauts: open\n", "a typo")
    result = _refused(scratch, "arc_error", UNREADABLE)
    assert "stauts" in result["reason"]


def test_a_name_that_is_not_one_folder_is_refused(scratch):
    before = scratch.state()
    rc, result = scratch.arc("close", "a/b")
    assert (rc, result["status"]) == (1, "arc_error"), result
    assert BAD_NAME in result["reason"]
    assert scratch.state() == before


@pytest.mark.parametrize("rel", [ARC_YAML, ARC_TASKS_FILE, SHARED_FILE], ids=["arc-yaml", "arc-tasks", "shared-tasks"])
def test_an_uncommitted_change_to_a_file_close_writes_is_refused(scratch, rel):
    (scratch.project / rel).write_bytes(scratch.read(rel).encode("utf-8") + b"\n")
    result = _refused(scratch, "checkout_error", DIRTY)
    assert rel.split("/")[-1] in result["reason"]


@pytest.mark.parametrize("nothing_moves", ["no-task-file", "no-open-task"])
def test_an_uncommitted_arc_yaml_is_refused_when_nothing_moves(scratch, nothing_moves):
    if nothing_moves == "no-task-file":
        scratch.git("rm", "-q", ARC_TASKS_FILE)
        scratch.git("commit", "-q", "-m", "no task file")
    else:
        scratch.commit_file(ARC_TASKS_FILE, ARC_TASKS_AFTER, "every task done or in progress")
    (scratch.project / ARC_YAML).write_bytes(scratch.read(ARC_YAML).encode("utf-8") + b"\n")
    result = _refused(scratch, "checkout_error", DIRTY)
    assert "arc.yaml" in result["reason"]


def test_a_shared_task_file_without_the_append_region_is_refused_in_closes_words(scratch):
    scratch.commit_file(SHARED_FILE, "# Tasks\n\n- [ ] T-1 Foo\n", "the backlog block lost by hand")
    result = _refused(scratch, "arc_error", NO_REGION)
    assert "ref block <!-- ref:backlog --> not found" in result["reason"]


def test_open_tasks_and_no_shared_task_append_role_is_refused(scratch):
    scratch.register(ROLES.replace("    write_mode: append\n  done:", "    write_mode: replace\n  done:"))
    _refused(scratch, "error", NO_DESTINATION, 2)                # the register's setup


def test_two_shared_task_append_roles_are_refused_naming_both(scratch):
    scratch.commit_file(SHARED_FILE, SHARED + "\n<!-- ref:ideas -->\n<!-- /ref:ideas -->\n", "an ideas block")
    scratch.register(ROLES + "  ideas:\n    scope: shared\n    file: tasks.md\n"
                             "    locator: {type: ref_block, key: ideas}\n    write_mode: append\n")
    result = _refused(scratch, "error", SEVERAL, 2)
    assert "'backlog', 'ideas'" in result["reason"]


def test_open_tasks_and_no_shared_task_file_is_refused(scratch):
    scratch.git("rm", "-q", SHARED_FILE)
    scratch.git("commit", "-q", "-m", "no shared task file")
    _refused(scratch, "error", SHARED_MISSING, 2)


def test_a_moved_id_the_shared_file_already_holds_is_refused(scratch):
    """It cannot happen by construction — ids are unique across task files — so a hand edit makes it."""
    scratch.commit_file(SHARED_FILE, SHARED + "- [x] ZZ-6 filed twice, by hand\n", "a clash")
    result = _refused(scratch, "arc_error", CLASH)
    assert "ZZ-6" in result["reason"]


# ---- after a close ------------------------------------------------------------------------------

def test_after_a_close_an_arc_handoff_is_refused_by_the_closed_arc_guard(scratch):
    assert scratch.close()[1]["status"] == "committed"
    result = scratch.hand_off(_payload("After", "## role: arc-backlog\n- [ ] ZZ-9 more\n"), "--arc", ARC)
    assert result["status"] == "arc_error", result
    assert CLOSED_HANDOFF in result["reason"] and "is closed" in result["reason"]


def test_after_a_close_a_no_arc_handoff_on_its_branch_is_allowed_and_checks_off_a_moved_task(scratch):
    refused = scratch.hand_off(_payload("Before", front="checkoffs: [ZZ-3]\n", outside=True))
    assert refused["status"] == "arc_error", refused             # the control: bound here while open
    assert scratch.close()[1]["status"] == "committed"

    done = scratch.hand_off(_payload("Outside", front="checkoffs: [ZZ-3]\n", outside=True))

    assert (done["status"], done["entry"]) == ("committed", "s1"), done
    assert "- [x] ZZ-3 with a body\n  continuation line\n" in scratch.read(SHARED_FILE)
    assert "ZZ-3" not in scratch.read(ARC_TASKS_FILE)


def test_after_a_close_list_shows_it_closed(scratch):
    assert scratch.close()[1]["status"] == "committed"
    rc, listed = scratch.arc("list", "--json")
    assert rc == 0, listed
    assert [(row["name"], row["status"], row["branch"]) for row in listed["arcs"]] == [(ARC, "closed", BRANCH)]


def test_after_a_close_its_key_stays_taken(scratch):
    assert scratch.close()[1]["status"] == "committed"
    rc, result = scratch.arc("start", "again", "--key", "ZZ", "--from", "main")
    assert (rc, result["status"]) == (1, "key_error"), result
    assert KEY_TAKEN in result["reason"]
    rc, control = scratch.arc("start", "again", "--key", "EX", "--from", "main")
    assert (rc, control["status"]) == (0, "committed"), control


def test_a_reopened_arc_hands_off_as_its_next_entry(scratch):
    assert scratch.close()[1]["status"] == "committed"
    meta = scratch.read(ARC_YAML).replace("status: closed", "status: open")
    scratch.commit_file(ARC_YAML, meta, "zeta continues")
    base = scratch.base_of("arc-status", "--arc", ARC)

    done = scratch.hand_off(_payload("Reopened", f"## role: arc-status base: {base}\nreopened\n"), "--arc", ARC)

    assert (done["status"], done["entry"]) == ("committed", "ZZ#2"), done


# ---- the extent of a task (locator.open_task_extents), in process --------------------------------

@pytest.mark.parametrize("text, extents", [
    ("- [ ] A\n- [ ] B\n", ["- [ ] A\n", "- [ ] B\n"]),
    ("- [ ] A\n  more\n  - sub\n  - [ ] nested\n- [x] B\n", ["- [ ] A\n  more\n  - sub\n  - [ ] nested\n"]),
    ("- [ ] A\n  one\n\n\n  two\n## h\n", ["- [ ] A\n  one\n\n\n  two\n"]),
    ("- [ ] A\n  one\n\n\n## h\n", ["- [ ] A\n  one\n"]),
    ("- [ ] A\n\n---\n\nprose\n", ["- [ ] A\n"]),
    ("- [ ] A\nprose at column 0\n  indented after it\n", ["- [ ] A\n"]),
    ("- [ ] A\n- plain bullet\n", ["- [ ] A\n"]),
    ("- [ ] A\n- [~] B\n  under B\n", ["- [ ] A\n"]),
    ("- [ ] A\n  body\n<!-- /arc:backlog -->\n", ["- [ ] A\n  body\n"]),
    ("- [ ] A\n  body\n  <!-- /arc:backlog -->\n  after\n", ["- [ ] A\n  body\n"]),
    ("- [ ] A\n\t tab body\n", ["- [ ] A\n\t tab body\n"]),
    ("- [ ] A\n  body", ["- [ ] A\n  body"]),
    ("- [ ] A", ["- [ ] A"]),
    ("  - [ ] indented is not a task\n- [x] done is not open\n", []),
], ids=["one-line-each", "indented-body-nested-bullet-nested-checklist", "blank-inside-the-body",
        "trailing-blanks-stay", "rule-stays", "prose-at-column-0-ends-it", "plain-bullet-ends-it",
        "in-progress-neighbour-ends-it", "marker-line-ends-it", "indented-marker-line-ends-it", "tab-indent",
        "eof-without-newline-in-the-body", "eof-without-newline-on-the-task", "no-open-task"])
def test_a_task_extent_is_its_line_and_the_indented_body_under_it(text, extents):
    assert [text[start:end] for start, end in open_task_extents(text)] == extents


def test_the_extent_rule_on_the_fixture_is_what_close_moves():
    assert [ARC_TASKS[start:end] for start, end in open_task_extents(ARC_TASKS)] == MOVED


# ---- the conservation proof (closing.prove_conserved), in process --------------------------------

BACKLOG = {"scope": "shared", "file": "tasks.md", "locator": {"type": "ref_block", "key": "backlog"},
           "write_mode": "append"}


def _prove(arc_after=ARC_TASKS_AFTER, shared_after=SHARED_AFTER, arc_before=ARC_TASKS, shared_before=SHARED):
    closing.prove_conserved(arc_before, arc_after, shared_before, shared_after, BACKLOG)


def test_the_real_move_is_conserved():
    _prove()
    moved_arc, chunks = closing.without_open_tasks(ARC_TASKS)
    assert (moved_arc, chunks) == (ARC_TASKS_AFTER, MOVED)
    assert closing.appended_to_region(SHARED, BACKLOG, chunks) == SHARED_AFTER


def test_a_region_whose_interior_lacks_its_last_newline_is_appended_on_a_line_of_its_own():
    shared = "<!-- ref:backlog -->\n- [ ] T-1 Foo<!-- /ref:backlog -->\n"
    after = closing.appended_to_region(shared, BACKLOG, ["- [ ] ZZ-1 one line"])
    assert after == "<!-- ref:backlog -->\n- [ ] T-1 Foo\n- [ ] ZZ-1 one line\n<!-- /ref:backlog -->\n"
    closing.prove_conserved("- [ ] ZZ-1 one line", "", shared, after, BACKLOG)


@pytest.mark.parametrize("doctored, sentence", [
    (dict(shared_after=SHARED_AFTER + "stray\n"), "outside its append region"),
    (dict(shared_after=SHARED_AFTER.replace("- [ ] T-1 Foo\n", "- [ ] T-1 FOO\n")), "outside its append region"),
    (dict(arc_after=ARC_TASKS_AFTER.replace("done stays", "done STAYS")), "more than remove whole lines"),
    (dict(shared_after=SHARED.replace("- [ ] T-1 Foo\n", "- [ ] T-1 Foo\n" + MOVED[0])),
     "not the lines the arc's task file lost"),
    (dict(arc_after=ARC_TASKS_AFTER.replace("<!-- /arc:backlog -->\n", ""),
          shared_after=SHARED_AFTER.replace("<!-- /ref:backlog -->", "<!-- /arc:backlog -->\n<!-- /ref:backlog -->")),
     "block markers"),
    (dict(arc_after=ARC_TASKS, shared_after=SHARED), "open task line(s) stay"),
    (dict(arc_after=ARC_TASKS_AFTER.replace("- [x] ZZ-2 done stays\n", ""),
          shared_after=SHARED_AFTER.replace("<!-- /ref:backlog -->", "- [x] ZZ-2 done stays\n<!-- /ref:backlog -->")),
     "done task line(s) moved"),
], ids=["a-line-outside-the-region", "a-byte-of-the-old-interior", "an-edited-line", "lost-is-not-gained",
        "a-marker-moved", "nothing-moved", "a-done-task-moved"])
def test_each_clause_of_the_proof_refuses_a_doctored_move(doctored, sentence):
    with pytest.raises(closing.NotConserved) as caught:
        _prove(**doctored)
    assert sentence in str(caught.value)
    assert "TOOL BUG" in str(caught.value)
