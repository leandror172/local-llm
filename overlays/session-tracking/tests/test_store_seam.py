"""The store seam (session-arcs step 0.6; ARC-D2, ARC-D16) — proof the orchestrator never assumes
``tracking_root == project_root``.

Three roots meet in one handoff, and only the v1 layout makes them line up:

- the **register base** — what the register's ``file:`` paths are joined to;
- the **store** — the git repository the adapter runs in (``SubprocessGit(<root>)``);
- the **tracking root** — what rotation and the run logs follow (``Roots.tracking``).

| layout            | register base          | git runs in | tracking root           |
|-------------------|------------------------|-------------|-------------------------|
| default (v1)      | project                | project     | ``project/.claude``     |
| external (Ph. 3)  | tracking               | tracking    | outside the project     |
| in-project (v2)   | ``project/.tracking``  | project     | ``project/.tracking``   |

Phase 3's store is ``SubprocessGit`` pointed at the tracking folder — no second implementation —
so every layout here runs the REAL adapter against real repositories. ``FakeGit`` cannot prove
this: its ``is_clean`` ignores the paths it is given, so it is blind to how they are rooted.

``run_handoff`` is driven directly with explicit ``roots``: the CLI still refuses a non-default
root while the register is v1 (AB-D10), and that refusal stays.
"""

import datetime
import os
import shutil
import subprocess
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

import pytest

from sessiontracking.handoff.gitio import SubprocessGit
from sessiontracking.handoff.mechanics import LogEntry
from sessiontracking.handoff.orchestrator import HandoffPayload, run_handoff
from sessiontracking.roots import Roots

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

CLOCK = lambda: datetime.datetime(2026, 6, 5, 14, 30, 0)

NAMES = ("session-log.md", "session-context.md", "tasks.md")

SESSION_LOG = (
    "# Session Log\n"
    "\n"
    "**Current Layer:** Old layer\n"
    "**Current Session:** 2026-06-01 — Session 84: Old topic\n"
    "\n"
    "---\n"
    "\n"
    "## 2026-06-01 - Session 84: prev entry\n"
    "body\n"
)
SESSION_CONTEXT = "# Context\n\n<!-- ref:current-status -->\nold status\n<!-- /ref:current-status -->\n"
TASKS = "# Tasks\n\n- [ ] (T-99) Foo bar baz\n"
CONTENTS = dict(zip(NAMES, (SESSION_LOG, SESSION_CONTEXT, TASKS)))


def _register(prefix: str) -> dict:
    log, ctx, tasks = (prefix + name for name in NAMES)
    return {
        "log-entry": {
            "file": log,
            "locator": {"type": "structural", "pattern": "^---$", "occurrence": 1, "position": "after"},
            "write_mode": "prepend",
        },
        "header-current-session": {"file": log, "locator": {"type": "field", "label": "Current Session"},
                                   "write_mode": "nomodel"},
        "header-current-layer": {"file": log, "locator": {"type": "field", "label": "Current Layer"},
                                 "write_mode": "nomodel"},
        "current-status": {"file": ctx, "locator": {"type": "ref_block", "key": "current-status"},
                           "write_mode": "replace"},
        "tasks-checkoff": {"file": tasks, "locator": {"type": "checklist", "scope": "file"},
                           "write_mode": "checkoff"},
    }


def _payload() -> HandoffPayload:
    return HandoffPayload(
        session_title="store seam",
        current_layer="New layer",
        blocks={"current-status": "\nnew status\n"},
        log_entry=LogEntry(context="c", what_was_done=["proved the seam"], next=["0.7"]),
        checkoffs=["T-99"],
        raw="verbatim payload",
    )


def boom_rotate(repo_root, keep=1, **_):
    raise RuntimeError("rotate boom")


# ---- repositories -------------------------------------------------------------------------------

def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          encoding="utf-8").stdout


def _init_repo(path: Path, *, git_dir: Path = None) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if git_dir:
        git_dir.parent.mkdir(parents=True, exist_ok=True)   # git creates the leaf only
    _git(path, "init", *([f"--separate-git-dir={git_dir}"] if git_dir else []))
    _git(path, "config", "user.email", "t@t")
    _git(path, "config", "user.name", "t")
    _git(path, "config", "commit.gpgsign", "false")


def _commit(repo: Path, paths: List[str], message: str = "init") -> None:
    _git(repo, "add", "--", *paths)
    _git(repo, "commit", "-m", message)


def _write_tracking_files(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in CONTENTS.items():
        (folder / name).write_bytes(text.encode("utf-8"))


def _project(tmp: Path) -> Path:
    project = tmp / "project"
    _init_repo(project)
    (project / "main.py").write_text("print('code')\n")
    return project


@dataclass
class Layout:
    base: Path          # the register's file: paths resolve here
    roots: Roots
    git_root: Path      # the adapter runs here
    store: Path         # the repository that must receive the handoff commit
    store_prefix: str   # the tracking folder, as the store's own paths spell it
    prefix: str         # the register's file: prefix
    others: List[Path] = field(default_factory=list)   # repositories that must not change

    @property
    def register(self) -> dict:
        return _register(self.prefix)

    def tracking_file(self, name: str) -> Path:
        return self.base / (self.prefix + name)


def _default(tmp: Path) -> Layout:
    project = _project(tmp)
    _write_tracking_files(project / ".claude")
    _commit(project, ["main.py", *(f".claude/{n}" for n in NAMES)])
    return Layout(project, Roots.in_repo_default(project), project, project, ".claude/", ".claude/")


def _external_store(tmp: Path) -> Path:
    store = tmp / "OneDrive - Corp" / "tracking"   # a synced folder, spaces and all (ARC-D9)
    _init_repo(store, git_dir=tmp / "local-git-data" / "project.git")   # ARC-D16: git data outside
    _write_tracking_files(store)
    _commit(store, list(NAMES))
    return store


def _external(tmp: Path) -> Layout:
    project = _project(tmp)
    _commit(project, ["main.py"])
    store = _external_store(tmp)
    return Layout(store, Roots(project, store), store, store, "", "", others=[project])


def _in_project(tmp: Path) -> Layout:
    project = _project(tmp)
    tracking = project / ".tracking"
    _write_tracking_files(tracking)
    _commit(project, ["main.py", *(f".tracking/{n}" for n in NAMES)])
    return Layout(tracking, Roots(project, tracking), project, project, ".tracking/", "")


def _external_via_symlink(tmp: Path) -> Layout:
    """The register and the roots reach the store through a symlink; the adapter gets the real
    path (this machine's ``~/workspaces`` -> ``/mnt/i/workspaces`` shape)."""
    project = _project(tmp)
    _commit(project, ["main.py"])
    store = _external_store(tmp)
    link = tmp / "link"
    try:
        os.symlink(store.parent, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this filesystem cannot create a symlink")
    via_link = link / store.name
    return Layout(via_link, Roots(project, via_link), store, store, "", "", others=[project])


LAYOUTS = {
    "default": _default,
    "external": _external,
    "in-project": _in_project,
    "external-via-symlink": _external_via_symlink,
}


@pytest.fixture(params=list(LAYOUTS))
def layout(request, tmp_path) -> Layout:
    return LAYOUTS[request.param](tmp_path)


def _run(layout: Layout, tmp_path: Path, **kwargs):
    run_dir = tmp_path / "runs" / "session-85-pending"   # outside every repository
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_handoff(layout.base, layout.register, _payload(), git=SubprocessGit(layout.git_root),
                       clock=CLOCK, run_dir=run_dir, roots=layout.roots, **kwargs)


def _commit_count(repo: Path) -> int:
    return int(_git(repo, "rev-list", "--count", "HEAD").strip())


def _porcelain(repo: Path) -> str:
    return _git(repo, "status", "--porcelain", "--untracked-files=all")


def _files_in_head(repo: Path) -> set:
    return set(_git(repo, "show", "--name-only", "--format=", "HEAD").splitlines())


def _snapshot(layout: Layout) -> dict:
    return {name: layout.tracking_file(name).read_bytes() for name in NAMES}


def _unchanged(repos: List[Path], counts: dict) -> None:
    for repo in repos:
        assert _commit_count(repo) == counts[repo], f"{repo} gained a commit"
        assert _porcelain(repo) == "", f"{repo} has changes:\n{_porcelain(repo)}"


# ---- the seam -----------------------------------------------------------------------------------

def test_a_handoff_commits_to_the_store_and_nowhere_else(layout, tmp_path):
    others_before = {repo: _commit_count(repo) for repo in layout.others}

    report = _run(layout, tmp_path)   # the real rotation, by the roots

    assert report.committed, report.reason
    archived = sorted((layout.roots.tracking / "archive").iterdir())
    assert len(archived) == 1, "rotation must archive the old entry, or the archive is untested"
    assert _commit_count(layout.store) == 2
    assert _files_in_head(layout.store) == {
        *(layout.store_prefix + name for name in NAMES),
        layout.store_prefix + "archive/" + archived[0].name,
    }
    assert _porcelain(layout.store) == "", "the commit must leave nothing of the handoff behind"
    assert "Session 85: store seam" in layout.tracking_file("session-log.md").read_text("utf-8")
    _unchanged(layout.others, others_before)


def test_a_dirty_tracking_file_is_refused_before_anything_is_written(layout, tmp_path):
    before = _snapshot(layout)
    dirty = before["tasks.md"] + b"- [ ] (T-100) not committed yet\n"
    layout.tracking_file("tasks.md").write_bytes(dirty)

    report = _run(layout, tmp_path)

    # The CAUSE is named: a refusal for any other reason would pass a vacuous guard here.
    assert not report.committed and "uncommitted changes" in report.reason, report.reason
    assert _snapshot(layout) == {**before, "tasks.md": dirty}
    assert _commit_count(layout.store) == 1
    assert not (layout.roots.tracking / "archive").exists(), "rotation ran past the precondition"


def test_a_failed_rotation_rolls_the_store_back(layout, tmp_path):
    before = _snapshot(layout)

    report = _run(layout, tmp_path, rotate=boom_rotate)

    assert report.rolled_back and not report.committed, report.reason
    assert _snapshot(layout) == before
    assert _commit_count(layout.store) == 1
    assert _porcelain(layout.store) == ""


def test_tracking_files_outside_the_store_are_refused_before_anything_is_written(tmp_path):
    """The misconfiguration Phase 3 must never produce — the adapter pointed at the PROJECT while
    the tracking files live elsewhere — fails loud and writes nothing. Before 0.6 git was asked
    about ``session-log.md`` in the project, found no such file, and called it clean."""
    project = _project(tmp_path)
    _commit(project, ["main.py"])
    elsewhere = tmp_path / "OneDrive - Corp" / "tracking"
    _write_tracking_files(elsewhere)
    layout = Layout(elsewhere, Roots(project, elsewhere), project, project, "", "")
    before = _snapshot(layout)

    report = _run(layout, tmp_path)

    assert not report.committed and "outside the store" in report.reason, report.reason
    assert str(project.resolve()) in report.reason, "the refusal must name the store"
    assert _snapshot(layout) == before
    assert _commit_count(project) == 1 and _porcelain(project) == ""


# ---- the rollback restores HEAD (AB-D12, decided 2026-11-26) ------------------------------------
# Before AB-D12 the rollback was `git checkout -- <paths>`, which restores from the INDEX: once the
# handoff had run its own `git add`, a failed commit "rolled back" to the staged NEW content.

def _reject_commits(repo: Path, tmp_path: Path) -> None:
    """A pre-commit hook that refuses every commit — the realistic way `git commit` fails."""
    hooks = tmp_path / "hooks"
    hooks.mkdir(exist_ok=True)
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'rejected by hook' >&2\nexit 1\n")
    hook.chmod(0o755)
    _git(repo, "config", "core.hooksPath", str(hooks))


def _archive_files(layout: Layout) -> list:
    archive = layout.roots.tracking / "archive"
    return sorted(archive.iterdir()) if archive.is_dir() else []


def test_a_rejected_commit_rolls_the_store_back_to_head(layout, tmp_path):
    before = _snapshot(layout)
    _reject_commits(layout.store, tmp_path)

    report = _run(layout, tmp_path)   # the real rotation: an archive file is written AND staged

    assert report.rolled_back and not report.committed, report.reason
    assert _snapshot(layout) == before
    assert _archive_files(layout) == [], "the staged archive file survived the rollback"
    assert _porcelain(layout.store) == "", "the rollback left staged or untracked changes"
    assert _commit_count(layout.store) == 1


def _rotate_part_way(repo_root, keep=1, *, roots, **_):
    """A rotation that archives an entry, then fails writing the log (a held file on Windows)."""
    roots.archive.mkdir(parents=True, exist_ok=True)
    (roots.archive / "session-log-2026-06-01-s84-prev-entry.md").write_bytes(b"## archived\n")
    raise OSError("session-log.md is held by another process")


def test_a_rotation_that_fails_part_way_leaves_no_archive_file(layout, tmp_path):
    before = _snapshot(layout)

    report = _run(layout, tmp_path, rotate=_rotate_part_way)

    assert report.rolled_back and not report.committed, report.reason
    assert _snapshot(layout) == before
    assert _archive_files(layout) == [], "an UNTRACKED archive file survived the rollback"
    assert _porcelain(layout.store) == ""


def test_a_hand_edit_to_an_archived_file_is_refused_before_anything_is_written(layout, tmp_path):
    archived = layout.roots.tracking / "archive" / "session-log-2026-05-01-s83-older.md"
    archived.parent.mkdir(parents=True, exist_ok=True)
    archived.write_bytes(b"## 2026-05-01 - Session 83: older\n")
    _commit(layout.store, [layout.store_prefix + "archive/" + archived.name], "archive s83")
    edited = archived.read_bytes() + b"a hand edit, not committed\n"
    archived.write_bytes(edited)
    before = _snapshot(layout)

    report = _run(layout, tmp_path)

    assert not report.committed and "uncommitted changes" in report.reason, report.reason
    assert archived.read_bytes() == edited and _snapshot(layout) == before
    assert _commit_count(layout.store) == 2, "the hand edit was swept into a handoff commit"
    assert _archive_files(layout) == [archived], "rotation ran past the precondition"
