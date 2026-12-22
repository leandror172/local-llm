# runlog.py
#
# Per-run logging module for a deterministic session-handoff pipeline.
# Pure stdlib implementation using pathlib, dataclasses, and datetime.
#
# A run directory's name minus its status is the run's HANDLE — what `--id` finds the staged payload
# by. It is unique by construction (session-arcs step 1.6, AB-D19 (7)): a random suffix, behind an
# exclusive mkdir. And a run is only ever RENAMED to its next status, never moved into a directory
# that already exists.

import datetime
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from sessiontracking import fileio
from sessiontracking.roots import Roots, read_git_common_dir

#: Under an EXTERNAL tracking root, where the run directories live below the clone's git common dir
#: (AB-D25 (2)): one place for every worktree, tracked by neither repository, never synced.
CLONE_RUNS = Path("session-tracking") / "handoff-runs"


@dataclass(frozen=True)
class RegionEdit:
    """A region edit with role, mode, before, and after content."""
    role: str
    mode: str
    before: str
    after: str


@dataclass(frozen=True)
class RunReport:
    """Run report with session status and edits."""
    session_number: int
    committed: bool
    rolled_back: bool
    reason: str
    verify_ok: bool
    edits: list[RegionEdit]
    entry: str | None = None   # register schema 2: the handle minted at promote (P3#3, s144)


class RunCollisionError(Exception):
    """Two runs would share one directory — and so one handle and one input.md."""


class RunNotFoundError(Exception):
    """Raised when a pending run dir cannot be found by handle."""
    pass


def runs_folder(roots: Roots) -> Path:
    """Where THIS clone's run directories are — the one answer ``create_run_dir``, ``find_pending_run``
    and ``count_runs_by_status`` share (session-arcs step 3.4). An in-repo root keeps them under
    itself (``Roots.handoff_runs``) and runs no git to say so; an external root keeps them in the
    clone's git folder, so a synced store never holds a payload, and a run staged in one worktree is
    found from another."""
    if not roots.is_external:
        return roots.handoff_runs
    return read_git_common_dir(roots.project) / CLONE_RUNS


def _random_suffix() -> str:
    return secrets.token_hex(3)


def create_run_dir(
    roots: Roots,
    session_number: Optional[int],
    *,
    status: str,
    clock: Callable[[], datetime.datetime] = datetime.datetime.now,
    suffix: Callable[[], str] = _random_suffix,
) -> Path:
    """Create a per-run directory in this clone's runs folder (``runs_folder``).

    Named ``session-<N>-<ts>-<suffix>-<status>`` — or ``handoff-<ts>-<suffix>-<status>`` when
    ``session_number`` is ``None``: register schema 2 mints the number at promote, so a staged run
    cannot carry one. ``suffix`` is random, so two stages in one second get a directory each.
    """
    timestamp = clock().strftime("%Y%m%d-%H%M%S")
    prefix = "handoff" if session_number is None else f"session-{session_number}"
    handle = f"{prefix}-{timestamp}-{suffix()}"
    folder = runs_folder(roots)
    run_dir = folder / f"{handle}-{status}"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        # exist_ok=False: the name is the run's handle. Reusing an existing directory let a second
        # session overwrite the first's input.md, which the first then committed (step 1.5).
        run_dir.mkdir()
    except FileExistsError:
        raise RunCollisionError(
            f"a handoff run named {handle} already exists — nothing of it was touched; "
            f"stage again") from None
    return run_dir


def find_pending_run(roots: Roots, handle: str) -> Path:
    """Find the <handle>-pending/ dir under handoff-runs/. Raises RunNotFoundError if missing or ambiguous."""
    folder = runs_folder(roots)
    if not folder.exists():
        raise RunNotFoundError(f"no pending run for handle: {handle}")
    matches = [p for p in folder.iterdir()
               if p.name.startswith(handle) and p.name.endswith("-pending")]
    if len(matches) == 0:
        raise RunNotFoundError(f"no pending run for handle: {handle}")
    if len(matches) > 1:
        raise RunNotFoundError(f"ambiguous: multiple pending dirs match handle: {handle}")
    return matches[0]


def pending_handles(roots: Roots) -> list:
    """The handle of every run staged and not yet promoted, failed or aborted in this clone's runs folder, sorted —
    what ``st-handoff --draft`` refuses over (AB-D37 (4))."""
    folder = runs_folder(roots)
    if not folder.is_dir():
        return []
    return sorted(path.name[:-len("-pending")] for path in folder.iterdir()
                  if path.is_dir() and path.name.endswith("-pending"))


def _retitle(run_dir: Path, status: str) -> Path:
    """Rename <handle>-pending/ to <handle>-<status>/ and return the new path.

    Refuses when that name is taken. ``shutil.move`` did not: it moved the run INSIDE the existing
    directory (``...-failed/...-pending``), where neither ``--id`` nor a reader finds it.
    """
    if not run_dir.name.endswith("-pending"):
        raise ValueError(f"not a pending run dir: {run_dir}")
    new_path = run_dir.parent / (run_dir.name[:-len("-pending")] + f"-{status}")
    if new_path.exists():
        raise RunCollisionError(
            f"{new_path.name} already exists — {run_dir.name} was left where it is")
    run_dir.rename(new_path)
    return new_path


def promote_run_dir(run_dir: Path) -> Path:
    """Rename <handle>-pending/ to <handle>-success/. Returns new path."""
    return _retitle(run_dir, "success")


def mark_run_failed(run_dir: Path) -> Path:
    """Rename <handle>-pending/ to <handle>-failed/. Returns new path."""
    return _retitle(run_dir, "failed")


def mark_run_aborted(run_dir: Path) -> Path:
    """Rename <handle>-pending/ to <handle>-aborted/. Returns new path."""
    return _retitle(run_dir, "aborted")


def count_runs_by_status(roots: Roots) -> dict:
    """Count run dirs by suffix (-pending/-success/-failed) under handoff-runs/. Missing statuses get 0."""
    folder = runs_folder(roots)
    counts = {"pending": 0, "success": 0, "failed": 0, "aborted": 0}
    if not folder.exists():
        return counts
    for path in folder.iterdir():
        if not path.is_dir():
            continue
        suffix = path.name.rsplit("-", 1)[-1]
        if suffix in counts:
            counts[suffix] += 1
    return counts


def peek_session_number(repo_root: Path, log_rel: str) -> int:
    """Return the next session number by reading the current session log."""
    from sessiontracking.handoff.mechanics import next_session_number
    return next_session_number(fileio.read_text(repo_root / log_rel))


def write_input(run_dir: Path, payload: str) -> Path:
    """Write payload verbatim to input.md in the run directory."""
    input_path = run_dir / "input.md"
    fileio.write_text(input_path, payload)
    return input_path


def _format_region(edit: RegionEdit) -> str:
    """Format a single region edit as markdown."""
    return (
        f"- **Role**: {edit.role}, **Mode**: {edit.mode}\n"
        f"  - Before: `{edit.before}`\n"
        f"  - After: `{edit.after}`\n"
    )


def format_report(report: RunReport) -> str:
    """Format a RunReport to markdown with required content."""
    if report.committed:
        status = "committed"
    elif report.rolled_back:
        status = "rolled back"
    else:  # the rollback itself failed (AB-D12) — never claim otherwise
        status = "failed — NOT rolled back"
    verify_line = "✅ Verify OK" if report.verify_ok else "❌ Verify Failed"
    reason_line = f"**Reason**: {report.reason}\n" if not report.committed else ""

    regions = "\n".join(_format_region(edit) for edit in report.edits)

    return (
        f"# Session {report.entry or report.session_number}\n\n"
        f"**Status**: {status}\n"
        f"{reason_line}"
        f"{verify_line}\n\n"
        f"{regions}"
    )


def write_report(run_dir: Path, report: RunReport) -> Path:
    """Format the report and write it to report.md in the run directory."""
    report_path = run_dir / "report.md"
    fileio.write_text(report_path, format_report(report))
    return report_path


def write_refusal(run_dir: Path, status: str, reason: str) -> Path:
    """The reason a STAGE refused, as report.md in its run directory (T-227 (e)): a refused stage's folder says why,
    as a failed promote's does. Register schema 2 only; nothing was applied, so there is no verify line."""
    report_path = run_dir / "report.md"
    fileio.write_text(report_path, f"# Stage refused\n\n**Status**: {status}\n**Reason**: {reason}\n")
    return report_path
