# handoff.py — session-handoff CLI
# Three paths:
#   --payload <file>         → stage: validate + ingest + in-memory apply + emit JSON (dir stays -pending)
#   --payload <file> --amend → amend-stage: additive-only (append/checkoff roles), no header write
#   --id <handle>            → promote: find pending run + commit + rename dir + emit JSON
#   --abort <handle>         → abort: rename -pending → -aborted, emit JSON
#
# The register's schema picks the transaction (session-arcs step 1.6): schema 1 runs the paths
# below, unchanged; schema 2 runs `_stage_v2` / `_promote_v2` over `handoff/schema2.py`, where
# `--payload <file> --arc <name>` hands off for an arc and no `--arc` means outside any. Since step
# 1.7 `--amend` is schema 2's too (`schema2.amend`, regions only): its mode travels in the run
# directory's `mode` file, as schema 1's does, so a promote is `--id` alone and `--amend` is refused
# beside `--id` / `--abort` — under schema 2 only; schema 1 still ignores it there.

import argparse
import datetime
from dataclasses import dataclass
import json
import shutil
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from sessiontracking import fileio
from sessiontracking.handoff.payload import parse, validate, PayloadError
from sessiontracking.register.registry_io import load_register, RegistryError
from sessiontracking.handoff.orchestrator import run_handoff, stage_and_apply
from sessiontracking.handoff.runlog import (
    RunCollisionError, create_run_dir, find_pending_run, promote_run_dir,
    mark_run_failed, mark_run_aborted, count_runs_by_status, peek_session_number,
    write_input, write_report, RunReport, RunNotFoundError,
)
from sessiontracking.handoff.mechanics import current_session_number as _current_session_number
from sessiontracking.handoff.gitio import SubprocessGit
from sessiontracking.handoff import schema2
from sessiontracking.arcs.keys import arc_name_as_its_folder_spells
from sessiontracking.handoff.guards import BranchError
from sessiontracking.roots import Roots, RootError, check_v1_register_fits, resolve_roots, work_tree_top
from sessiontracking.store.usable import check_usable_store

#: The register schemas the handoff runs.
HANDOFF_SCHEMAS = (1, 2)


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Session handoff CLI")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--payload", type=str, help="Path to payload file (stage)")
    group.add_argument("--id", type=str, help="Handle of pending run (promote)")
    group.add_argument("--abort", type=str, metavar="HANDLE", help="Abort a pending run by handle")
    parser.add_argument("--amend", action="store_true",
                        help="Amend modifier for --payload: additive-only, no header write")
    parser.add_argument("--arc", type=str, default=None, metavar="NAME",
                        help="With --payload, register schema 2: the tracking arc this session "
                             "belongs to (its folder name). Omit for a session outside any arc.")
    parser.add_argument("--repo-root", type=str, default=None)
    parser.add_argument("--registry", type=str, default=None,
                        help="default: <tracking-root>/handoff/registry.yaml")
    return parser.parse_args(argv)


def _default_repo_root() -> Path:
    """The top of the work tree the command runs in (``roots.work_tree_top`` of the cwd; T-190)."""
    return work_tree_top(Path.cwd())


def _resolve_registry(args, roots: Roots) -> Path:
    if args.registry:
        return Path(args.registry)
    return roots.registry


def _handle_from_run_dir(run_dir: Path) -> str:
    for suffix in ("-pending", "-success", "-failed"):
        if run_dir.name.endswith(suffix):
            return run_dir.name[:-len(suffix)]
    raise ValueError(f"run dir has no recognised suffix: {run_dir.name}")


def _build_result(handle: str, status: str, report, run_dir: Path, run_counts: dict) -> dict:
    return {
        "handle": handle,
        "status": status,
        "run_dir": str(run_dir),
        "session_number": report.session_number if report else None,
        "regions": [e.role for e in report.edits] if report and report.edits else [],
        "report_path": str(run_dir / "report.md"),
        "reason": report.reason if report else "",
        "run_counts": run_counts,
    }


def _stage_path(args, roots: Roots, register: dict, git) -> int:
    """--payload path: validate → ingest → in-memory apply → write report → emit JSON.

    The run dir is created with status="pending" and stays -pending after this call.
    No commit happens here. The --id path commits later.

    With --amend: only append/checkoff roles are allowed; scalars not required; no header write.
    Amend mode is persisted to <run_dir>/mode so promote can detect it without user re-input.
    """
    repo_root = roots.project  # PROJECT operations; tracking files go through `roots`
    amend = getattr(args, "amend", False)
    payload_path = Path(args.payload)

    # 1. Parse + validate — failure leaves file at well-known path
    try:
        payload = parse(fileio.read_text(payload_path))
    except PayloadError as e:
        print(json.dumps({"status": "validation_failed", "reason": str(e)}))
        return 2

    errors = validate(payload, register, amend=amend)
    if errors:
        print(json.dumps({"status": "validation_failed", "reason": "; ".join(errors)}))
        return 2

    # 2. Ingest: create run dir, COPY payload into run dir (not move yet).
    #    Strategy: copy-then-delete-on-success. The copy is crash-safe: the only
    #    destructive op (unlink of the original) is the very last step, so any crash
    #    before that leaves the author's file intact. The run dir always gets input.md
    #    whether the stage succeeds or fails.
    log_rel = register["header-current-session"]["file"]
    if amend:
        session_number = _current_session_number(fileio.read_text(repo_root / log_rel))
    else:
        session_number = peek_session_number(repo_root, log_rel)
    try:
        run_dir = create_run_dir(roots, session_number, status="pending")
    except RunCollisionError as e:
        print(json.dumps({"status": "error", "reason": str(e)}))
        return 1
    write_input(run_dir, payload.raw)  # copy — original untouched until success

    # 3. Persist amend flag in sidecar so promote knows the mode without user re-input
    if amend:
        fileio.write_text(run_dir / "mode", "amend")

    # 4. In-memory apply; on failure mark run dir as failed (original file stays)
    try:
        _, region_edits = stage_and_apply(repo_root, register, payload, clock=datetime.datetime.now, amend=amend)
        report = RunReport(session_number, False, False, "", True, region_edits)
        write_report(run_dir, report)
    except Exception as e:
        run_dir = mark_run_failed(run_dir)
        kind = getattr(e, "kind", "internal")
        status = "payload_error" if kind == "payload" else "internal_tool_bug"
        reason = str(e)
        if status == "internal_tool_bug" and "input.md" not in reason:
            reason += f"  (report this with {run_dir}/input.md)"
        print(json.dumps({"status": status, "reason": reason}))
        return 1

    # 5. Success: free the well-known path (delete original — last destructive op)
    payload_path.unlink()

    run_counts = count_runs_by_status(roots)
    print(json.dumps(_build_result(_handle_from_run_dir(run_dir), "stage_ok", report, run_dir, run_counts)))
    return 0


def _already_committed(handle: str, payload, run_dir: Path, roots: Roots, git) -> bool:
    """Return True if the session title is already in recent git history (idempotency guard).

    When True, the caller should return 0 immediately; the promoted dir and JSON result
    have already been printed as a side-effect of this call.
    """
    commit_suffix = f" — {payload.session_title}"
    if not any(m.startswith("chore(session-handoff): session ") and m.endswith(commit_suffix)
               for m in git.log_messages(5)):
        return False
    success_dir = promote_run_dir(run_dir)
    run_counts = count_runs_by_status(roots)
    print(json.dumps(_build_result(handle, "committed", None, success_dir, run_counts)))
    return True


def _promote_path(args, roots: Roots, register: dict, git) -> int:
    """--id path: find -pending run → idempotency check → run_handoff → promote/fail → emit JSON.

    Reads <run_dir>/mode sidecar to detect amend runs (written by --payload --amend at stage time).
    Amend runs skip the idempotency title-suffix check (they never write a session title to the header).
    """
    repo_root = roots.project  # PROJECT operations; tracking files go through `roots`
    handle = args.id

    # 1. Find pending run dir
    try:
        run_dir = find_pending_run(roots, handle)
    except RunNotFoundError as e:
        print(json.dumps({"status": "error", "reason": str(e)}))
        return 1

    # 2. Read amend sidecar
    amend = (run_dir / "mode").exists() and fileio.read_text(run_dir / "mode").strip() == "amend"

    # 3. Parse payload
    payload = parse(fileio.read_text(run_dir / "input.md"))

    # 4. Idempotency check (skipped for amend — no header write, no title in commit message)
    if not amend and _already_committed(handle, payload, run_dir, roots, git):
        return 0

    # 5. Full commit path
    report = run_handoff(roots.project, register, payload, git=git, run_dir=run_dir, amend=amend,
                         roots=roots)

    if report.committed:
        final_dir = promote_run_dir(run_dir)
        status = "committed"
    else:
        final_dir = mark_run_failed(run_dir)
        # Derive status from the [kind] prefix the orchestrator embeds in the reason.
        reason = report.reason or ""
        if reason.startswith("[payload]"):
            status = "payload_error"
        elif reason.startswith("[internal]"):
            status = "internal_tool_bug"
        else:
            status = "failed"

    run_counts = count_runs_by_status(roots)
    print(json.dumps(_build_result(handle, status, report, final_dir, run_counts)))
    return 0 if status == "committed" else 1


# ---- register schema 2 (session-arcs step 1.6) --------------------------------------------------

@dataclass(frozen=True)
class Repositories:
    """The two git adapters a schema-2 handoff asks (session-arcs step 3.4; AB-D25, AB-D19 (5)):

    - ``project`` — the PROJECT's: the branch and detached-HEAD guards, the HEAD an arc records as
      ``last_handoff_head``, the other refs (AB-D23);
    - ``store`` — the repository the tracking files are committed in: the clean-tree precondition,
      ``add``, ``commit``, the rollback, and the run's trailer (``committed_entry``).

    Under an in-repo tracking root they are ONE object — the same repository, so nothing can differ."""
    project: SubprocessGit
    store: SubprocessGit


def repositories(roots: Roots) -> Repositories:
    """``roots``' two adapters: the store's is the tracking root's own repository only when that root
    is external (``Roots.is_external``); otherwise it IS the project's adapter."""
    project = SubprocessGit(roots.project)
    return Repositories(project, SubprocessGit(roots.tracking) if roots.is_external else project)


def _check_v2_can_run(args, roots: Roots) -> None:
    """What schema 2 does not take is refused. Schema 1's paths are not asked: they accept
    ``--amend`` beside ``--id``. (A tracking root outside the project is no longer refused here since
    step 3.4: ``check_usable_store`` decides whether it can be used.)"""
    if args.amend and not args.payload:
        raise RegistryError(
            "--amend goes with --payload: a run is staged as an amend, and its run directory "
            "remembers it — promote it with `--id <handle>` alone, or abort it with `--abort <handle>`")


def _result_v2(handle: str, status: str, run_dir: Path, roots: Roots, *, report=None, reason: str = "",
               entry: Optional[str] = None, warnings: Sequence[str] = ()) -> dict:
    """What a staged or promoted run prints. ``warnings``: a register the checkout holds and does not read (AB-D33),
    then the conflicted copies it did not stop for (step 3.3). Empty on a run found already committed, which looks
    for neither, and on one refused BEFORE its transaction (a branch, an arc or a copy), whatever there is to say:
    its reason names what to deal with first."""
    return {
        "handle": handle,
        "status": status,
        "run_dir": str(run_dir),
        "session_number": None,   # schema 2 mints a number per arc, at promote: see `entry`
        "entry": entry,
        "amend": _staged_as_amend(run_dir),
        "regions": [e.role for e in report.edits] if report else [],
        "report_path": str(run_dir / "report.md"),
        "reason": reason or (report.reason if report else ""),
        "warnings": list(warnings),
        "run_counts": count_runs_by_status(roots),
    }


def _stage_v2(args, roots: Roots, register, repos: Repositories) -> int:
    """--payload under schema 2: validate → may it run here → ingest → in-memory check → emit JSON.
    Nothing is staged before the branch and arc guards pass; they run again at promote. The guards
    read the PROJECT (``repos.project``): an arc binds a project branch."""
    payload_path = Path(args.payload)
    try:
        payload = parse(fileio.read_text(payload_path), schema=2)
    except PayloadError as e:
        print(json.dumps({"status": "validation_failed", "reason": str(e)}))
        return 2
    errors = validate(payload, register, amend=args.amend, arc=args.arc)
    if errors:
        print(json.dumps({"status": "validation_failed", "reason": "; ".join(errors)}))
        return 2
    try:
        target, warnings = schema2.admit(payload, roots, register,
                                         args.arc, repos.project.current_branch(), git=repos.project)
    except (BranchError, schema2.ArcRefusal, schema2.ConflictRefusal) as e:
        print(json.dumps({"status": schema2.status_of(e), "reason": str(e)}))
        return 1

    try:
        run_dir = create_run_dir(roots, None, status="pending")
    except RunCollisionError as e:
        print(json.dumps({"status": "error", "reason": str(e)}))
        return 1
    write_input(run_dir, payload.raw)
    if args.arc is not None:
        fileio.write_text(run_dir / "arc", args.arc)  # promote reads it: the arc is named once
    if args.amend:
        fileio.write_text(run_dir / MODE_FILE, AMEND_MODE)  # and the mode, as schema 1 keeps it

    try:
        report = _staged_amend(target, payload) if args.amend else _staged_handoff(target, payload)
        write_report(run_dir, report)
    except Exception as e:
        run_dir, status, reason = mark_run_failed(run_dir), schema2.status_of(e), str(e)
        if status == "internal_tool_bug" and "input.md" not in reason:
            reason += f"  (report this with {run_dir}/input.md)"
        print(json.dumps({"status": status, "reason": reason}))
        return 1

    payload_path.unlink()
    print(json.dumps(_result_v2(_handle_from_run_dir(run_dir), "stage_ok", run_dir, roots, report=report,
                                warnings=warnings)))
    return 0


def _arc_as_its_folder_spells(args, roots: Roots, register) -> argparse.Namespace:
    """``args`` with ``--arc`` as the arc's folder spells it (``keys.arc_name_as_its_folder_spells``; T-194, AB-D31
    (4)): the name the stage validates and admits the run with, and WRITES into the run folder — so the promote
    step, its commit subject and its answers carry the folder's spelling, in whatever letter case it was typed. A
    copy: ``args`` itself is not changed. Without ``--arc``, ``args`` as they are."""
    if args.arc is None:
        return args
    return argparse.Namespace(**{**vars(args), "arc": arc_name_as_its_folder_spells(roots, register, args.arc)})


def _staged_handoff(target, payload) -> RunReport:
    edits = schema2.check(target, payload, clock=schema2.now)
    return RunReport(0, False, False, "", True, edits, entry=schema2.NOT_MINTED)


def _staged_amend(target, payload) -> RunReport:
    newest, edits = schema2.check_amend(target, payload)
    return RunReport(0, False, False, "", True, edits, entry=newest)


#: The run directory's record of how it was staged — schema 1's file, and its spelling.
MODE_FILE, AMEND_MODE = "mode", "amend"


def _staged_as_amend(run_dir: Path) -> bool:
    """Whether the run in ``run_dir`` was staged with ``--amend``: its own record, never the commit's
    subject — an amend and a handoff titled "amend" have the same one."""
    mode = run_dir / MODE_FILE
    return mode.is_file() and fileio.read_text(mode).strip() == AMEND_MODE


def _promote_v2(args, roots: Roots, register, repos: Repositories) -> int:
    """--id under schema 2: find the run → was it already committed → may it run here → the
    transaction → emit JSON. The run's commit is looked for, and made, in the STORE; the guards and
    an arc's ``last_handoff_head`` read the PROJECT (``Repositories``)."""
    try:
        run_dir = find_pending_run(roots, args.id)
    except RunNotFoundError as e:
        print(json.dumps({"status": "error", "reason": str(e)}))
        return 1
    handle = _handle_from_run_dir(run_dir)  # the run's own name: `--id` may be only a prefix of it
    arc = fileio.read_text(run_dir / "arc") if (run_dir / "arc").exists() else None
    payload = parse(fileio.read_text(run_dir / "input.md"), schema=2)

    # Before the guards and the minting: a run that IS committed says so, wherever the checkout is.
    entry = schema2.committed_entry(repos.store, handle)
    if entry is not None:
        print(json.dumps(_result_v2(handle, "committed", promote_run_dir(run_dir), roots, entry=entry)))
        return 0

    try:
        target, warnings = schema2.admit(payload, roots,
                                         register, arc, repos.project.current_branch(), git=repos.project)
    except (BranchError, schema2.ArcRefusal, schema2.ConflictRefusal) as e:
        # The run stays -pending: its payload is not wrong and its original file is gone — switch branch
        # (or fix the arc, or deal with the conflicted copy: the right version committed in the owned file, the
        # copy out of the folder) and promote again. A run that REPLACES a region which that commit changed is
        # then refused as stale, and is staged again from the new text.
        print(json.dumps(_result_v2(handle, schema2.status_of(e), run_dir, roots, reason=str(e))))
        return 1

    if _staged_as_amend(run_dir):
        report = schema2.amend(target, payload, git=repos.store, run_dir=run_dir, handle=handle)
    else:
        report = schema2.run(target, payload, git=repos.store, project_git=repos.project, run_dir=run_dir,
                             handle=handle, clock=schema2.now)
    if report.committed:
        print(json.dumps(_result_v2(handle, "committed", promote_run_dir(run_dir), roots,
                                    report=report, entry=report.entry, warnings=warnings)))
        return 0
    status = _status_of_a_failure(report.reason or "")
    print(json.dumps(_result_v2(handle, status, mark_run_failed(run_dir), roots, report=report, warnings=warnings)))
    return 1


def _status_of_a_failure(reason: str) -> str:
    """The JSON ``status`` of a run its transaction ended, by the kind its ``reason`` is labelled with."""
    return next((name for prefix, name in (("[payload]", "payload_error"), ("[internal]", "internal_tool_bug"),
                                           ("[tracking]", "tracking_error")) if reason.startswith(prefix)),
                "failed")


def _abort_path(args, roots: Roots, register: dict, git) -> int:
    """--abort path: find -pending run → rename to -aborted → emit JSON."""
    handle = args.abort
    try:
        run_dir = find_pending_run(roots, handle)
    except RunNotFoundError as e:
        print(json.dumps({"status": "error", "reason": str(e)}))
        return 1

    aborted_dir = mark_run_aborted(run_dir)
    run_counts = count_runs_by_status(roots)
    print(json.dumps({
        "handle": handle,
        "status": "aborted",
        "run_dir": str(aborted_dir),
        "run_counts": run_counts,
    }))
    return 0


def _load_register(args, roots: Roots):
    """The register. When it cannot be read and the tracking root is no usable store, THAT is the
    refusal (``check_usable_store``) — a stale pointer says so, not "File not found: …/registry.yaml".
    A register that loads is checked for its schema first: schema 1 keeps its own refusal of any
    root but the default."""
    try:
        return load_register(_resolve_registry(args, roots), schemas=HANDOFF_SCHEMAS)
    except RegistryError:
        check_usable_store(roots)
        raise


def main(argv=None) -> int:
    args = _parse_args(argv)
    # The work tree's TOP, absolute at the boundary (T-190): the git adapter takes absolute paths only (step 0.6).
    repo_root = work_tree_top(Path(args.repo_root)) if args.repo_root else _default_repo_root()
    try:
        roots = resolve_roots(repo_root)
        register = _load_register(args, roots)
        check_v1_register_fits(roots, register)
        # Schema 2 at any root; schema 1 only at the in-repo default by now, where it asks nothing.
        check_usable_store(roots)
        if args.arc is not None and not args.payload:
            raise RegistryError("--arc goes with --payload: a run's arc is fixed when it is staged, "
                                "and --id / --abort find it by its handle")
        if register.version == 2:
            _check_v2_can_run(args, roots)
        elif args.arc is not None:
            raise RegistryError("--arc needs register schema 2; this repository's register is "
                                "schema 1, which has no tracking arcs")
    except (RegistryError, RootError) as e:
        print(json.dumps({"status": "error", "reason": str(e)}))
        return 2
    if register.version == 2:
        repos = repositories(roots)
        if args.payload:
            return _stage_v2(_arc_as_its_folder_spells(args, roots, register), roots, register, repos)
        if args.abort:
            return _abort_path(args, roots, register, repos.store)
        return _promote_v2(args, roots, register, repos)
    git = SubprocessGit(repo_root)
    if args.payload:
        return _stage_path(args, roots, register, git)
    if args.abort:
        return _abort_path(args, roots, register, git)
    return _promote_path(args, roots, register, git)


if __name__ == "__main__":
    sys.exit(main())
