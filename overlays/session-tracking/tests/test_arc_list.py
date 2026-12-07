"""`st-arc list` — every arc on every ref, read-only (session-arcs step 1.8, slice B; ARC-D8, AB-D14).

Read with the key checks' own reader (`keys.scan_arcs`): every `arc.yaml` under the layout's arcs
folder on every local branch and remote-tracking ref, as they are (nothing is fetched), and in the
working tree. Per arc: key, folder name, title, status, bound branch, whether that branch exists
LOCALLY, and where it was seen. An unreadable `arc.yaml` is listed with its reason, never raised.

**When refs disagree** — one arc name, different `arc.yaml` content on different refs — ONE record is
shown and the rest are flagged (`disagree`). The rule:

1. a record seen on the local branch it names (the arc's own bound branch) is the arc's own word;
2. among several such, the one whose branch CONTAINS every other one's — a later `bind`, which is
   refused until the old branch is merged — wins;
3. otherwise (none, or no single winner): the record in the working tree, else the first by ref.

The fixture's `alpha` is the case rule 2 exists for: bound to `feat/a`, merged to `main`, then bound
to `feat/b`. The checkout is on `main`, whose working tree holds the OLD record — so a rule that
preferred the working tree would show the wrong branch.

Human table by default, `--json` for machines. Self-contained on purpose — the mutation tool copies
one test file plus conftest.py.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTRY = """\
version: 2
roles:
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
"""
PROJECT = "proj"
WT = "working tree"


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


def _arc_yaml(key: str, branch: str, status: str = "open", title: str = "") -> str:
    extra = f"title: {title}\n" if title else ""
    return f"key: {key}\n{extra}status: {status}\nbranch: {branch}\ncreated: 2026-12-01\n"


def _repo(base: Path, env: dict) -> Path:
    _git(base, "init", "-q", "--bare", "remote.git", env=env)
    project = base / PROJECT
    _git(base, "init", "-q", "-b", "main", PROJECT, env=env)
    _write(project / ".claude" / "handoff" / "registry.yaml", REGISTRY)
    _write(project / "code.txt", "0\n")
    _git(project, "add", ".", env=env)
    _git(project, "commit", "-q", "-m", "init", env=env)
    _git(project, "remote", "add", "origin", str(base / "remote.git"), env=env)
    return project


def _commit_arc(project: Path, env: dict, name: str, text: str, message: str) -> None:
    _write(project / ".claude" / "arcs" / name / "arc.yaml", text)
    _git(project, "add", ".claude", env=env)
    _git(project, "commit", "-q", "-m", message, env=env)


@pytest.fixture(scope="module")
def listed(tmp_path_factory, st_engine):
    """The repository below, and `st-arc list --json` and `st-arc list` run once on it, from `main`."""
    base = tmp_path_factory.mktemp("arc-list")
    env = _env(st_engine)
    project = _repo(base, env)
    # The other arcs first, each on a branch of its own from `init`: none of them holds alpha.
    _git(project, "checkout", "-q", "-b", "feat/closed", "main", env=env)
    _commit_arc(project, env, "old", _arc_yaml("OLD", "feat/closed", status="closed"), "old, closed")
    _git(project, "checkout", "-q", "-b", "feat/c", "main", env=env)
    _commit_arc(project, env, "gone", _arc_yaml("GO", "feat/deleted"), "an arc whose branch is gone")
    _git(project, "checkout", "-q", "-b", "feat/bad", "main", env=env)
    _commit_arc(project, env, "broken", "key: [\n", "an unreadable arc.yaml")
    _git(project, "checkout", "-q", "-b", "feat/remote", "main", env=env)
    _commit_arc(project, env, "far", _arc_yaml("FA", "feat/remote"), "an arc on the remote only")
    _git(project, "push", "-q", "origin", "feat/remote", env=env)
    _git(project, "checkout", "-q", "main", env=env)
    _git(project, "branch", "-q", "-D", "feat/remote", env=env)
    # delta: its own branch says open; feat/e (sorting first) holds an edit claiming it closed.
    _git(project, "checkout", "-q", "-b", "feat/z", "main", env=env)
    _commit_arc(project, env, "delta", _arc_yaml("DE", "feat/z"), "delta on feat/z")
    _git(project, "checkout", "-q", "-b", "feat/e", env=env)
    _commit_arc(project, env, "delta", _arc_yaml("DE", "feat/z", status="closed"), "an edit elsewhere")
    # zeta: bound to a branch that is gone; feat/y (sorting first) and main hold different records.
    _git(project, "checkout", "-q", "-b", "feat/y", "main", env=env)
    _commit_arc(project, env, "zeta", _arc_yaml("ZE", "feat/zeta", title="on feat/y"), "zeta on feat/y")
    _git(project, "checkout", "-q", "main", env=env)
    # alpha: bound to feat/a, merged to main, then bound to feat/b — the checkout stays on main.
    _git(project, "checkout", "-q", "-b", "feat/a", env=env)
    _commit_arc(project, env, "alpha", _arc_yaml("AL", "feat/a", title="Alpha — first"), "alpha on feat/a")
    _git(project, "checkout", "-q", "main", env=env)
    _git(project, "merge", "-q", "--no-ff", "-m", "merge feat/a", "feat/a", env=env)
    _git(project, "checkout", "-q", "-b", "feat/b", env=env)
    _commit_arc(project, env, "alpha", _arc_yaml("AL", "feat/b", title="Alpha — first"), "bind alpha to feat/b")
    _git(project, "checkout", "-q", "main", env=env)
    _commit_arc(project, env, "zeta", _arc_yaml("ZE", "feat/zeta", title="on main"), "zeta on main")

    def run(*args: str):
        done = subprocess.run(["st-arc", "list", *args], cwd=project, env=env, capture_output=True,
                              encoding="utf-8")
        return done.returncode, done.stdout, done.stderr

    rc, out, err = run("--json")
    assert rc == 0, (out, err)
    return {"json": json.loads(out), "human": run(), "project": project}


def _row(listed, name: str) -> dict:
    (row,) = [row for row in listed["json"]["arcs"] if row["name"] == name]
    return row


def test_the_json_lists_every_readable_arc_once_by_name(listed):
    assert listed["json"]["status"] == "ok"
    assert [row["name"] for row in listed["json"]["arcs"]] == ["alpha", "delta", "far", "gone", "old", "zeta"]


def test_a_row_says_key_title_status_branch_whether_it_exists_and_where(listed):
    assert _row(listed, "old") == {
        "name": "old", "key": "OLD", "title": None, "status": "closed", "branch": "feat/closed",
        "branch_exists": True, "seen": ["refs/heads/feat/closed"], "disagree": []}


def test_a_bound_branch_that_is_gone_is_said_to_be(listed):
    row = _row(listed, "gone")
    assert (row["branch"], row["branch_exists"], row["seen"]) == ("feat/deleted", False, ["refs/heads/feat/c"])


def test_an_arc_on_a_remote_tracking_ref_only_is_listed_its_branch_not_local(listed):
    row = _row(listed, "far")
    assert (row["branch_exists"], row["seen"]) == (False, ["refs/remotes/origin/feat/remote"])


def test_when_refs_disagree_the_later_bind_is_shown_and_the_rest_flagged(listed):
    row = _row(listed, "alpha")
    assert (row["key"], row["title"], row["branch"], row["branch_exists"]) == ("AL", "Alpha — first", "feat/b", True)
    assert row["seen"] == ["refs/heads/feat/b"]
    assert row["disagree"] == [{"key": "AL", "status": "open", "branch": "feat/a",
                                "seen": [WT, "refs/heads/feat/a", "refs/heads/main"]}]


def test_a_record_on_its_own_branch_outranks_one_elsewhere(listed):
    row = _row(listed, "delta")
    assert (row["status"], row["branch"], row["seen"]) == ("open", "feat/z", ["refs/heads/feat/z"])
    assert row["disagree"] == [{"key": "DE", "status": "closed", "branch": "feat/z", "seen": ["refs/heads/feat/e"]}]


def test_with_no_record_on_its_own_branch_the_working_trees_is_shown(listed):
    row = _row(listed, "zeta")
    assert (row["title"], row["seen"], row["branch_exists"]) == ("on main", [WT, "refs/heads/main"], False)
    assert [other["seen"] for other in row["disagree"]] == [["refs/heads/feat/y"]]


def test_an_unreadable_arc_yaml_is_listed_with_its_reason(listed):
    (bad,) = listed["json"]["unreadable"]
    assert (bad["name"], bad["file"], bad["seen"]) == ("broken", ".claude/arcs/broken/arc.yaml", ["refs/heads/feat/bad"])
    assert "YAML" in bad["reason"]


def test_the_json_says_nothing_was_fetched(listed):
    assert "nothing was fetched" in listed["json"]["note"]


def test_the_human_table_has_one_line_per_arc_and_flags_what_it_must(listed):
    rc, out, err = listed["human"]
    assert (rc, err) == (0, "")
    lines = out.splitlines()
    assert lines[0].split() == ["KEY", "NAME", "TITLE", "STATUS", "BRANCH", "LOCAL", "SEEN"]
    alpha = next(line for line in lines if line.startswith("AL "))
    assert "Alpha — first" in alpha and "feat/b" in alpha and "refs/heads/feat/b" in alpha
    gone = next(line for line in lines if line.startswith("GO "))
    assert gone.split()[1:3] == ["gone", "gone"]           # no title: the folder name is shown
    assert gone.split()[4:6] == ["feat/deleted", "no"]
    assert any("alpha" in line and "refs disagree" in line and "feat/a" in line for line in lines)
    assert any("broken" in line and "cannot be read" in line for line in lines)
    assert "nothing was fetched" in out


def _fresh(tmp_path: Path, engine: Path):
    env = _env(engine)
    project = _repo(tmp_path, env)
    return project, env


def test_a_schema_2_repository_with_no_arcs_says_so(tmp_path, st_engine):
    project, env = _fresh(tmp_path, st_engine)
    human = subprocess.run(["st-arc", "list"], cwd=project, env=env, capture_output=True, encoding="utf-8")
    machine = subprocess.run(["st-arc", "list", "--json"], cwd=project, env=env, capture_output=True,
                             encoding="utf-8")
    assert (human.returncode, human.stderr) == (0, "")
    assert human.stdout.splitlines()[0] == "no arcs"
    assert machine.returncode == 0
    result = json.loads(machine.stdout)
    assert (result["status"], result["arcs"], result["unreadable"]) == ("ok", [], [])


def test_list_reads_and_writes_nothing(tmp_path, st_engine):
    project, env = _fresh(tmp_path, st_engine)
    _commit_arc(project, env, "alpha", _arc_yaml("AL", "main"), "alpha")
    before = (_git(project, "status", "--porcelain", "--untracked-files=all", env=env),
              _git(project, "for-each-ref", env=env))
    done = subprocess.run(["st-arc", "list"], cwd=project, env=env, capture_output=True, encoding="utf-8")
    assert done.returncode == 0
    assert (_git(project, "status", "--porcelain", "--untracked-files=all", env=env),
            _git(project, "for-each-ref", env=env)) == before
