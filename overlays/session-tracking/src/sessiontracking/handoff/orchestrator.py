# orchestrator.py
#
# F6 — the atomic handoff transaction. Composes the deterministic core:
#   stage (F1 locate) -> apply (F3 / F5 splice) -> verify (F4, combined) ->
#   write -> rotate (F5) -> commit, with git checkout as the rollback net.
#
# Two safety layers: in-memory verify-then-write (bad bytes never hit disk),
# and a restore to HEAD for failures only visible after writing (rotate/commit).
# A clean-tree precondition on the tracking files AND the archive makes the second
# layer sound: everything the transaction then changes is its own to undo (AB-D12).

import datetime
from dataclasses import replace as _replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from sessiontracking import fileio
from sessiontracking.register.locator import locate, Region, LocatorError, region_base
from sessiontracking.handoff.applier import apply as apply_edit
from sessiontracking.handoff.gitio import StoreError
from sessiontracking.handoff.verifier import verify, VerifyError
from sessiontracking.roots import Roots
from sessiontracking.handoff.mechanics import compute_header_values, apply_field, rotate as default_rotate, current_session_number, render_log_entry
from sessiontracking.handoff.runlog import (
    peek_session_number,
    write_report,
    RunReport,
    RegionEdit,
)
from sessiontracking.handoff.payload import HandoffPayload  # F7 schema — defined in payload.py (B4.1)

HEADER_ROLES = ("header-current-session", "header-current-layer")


class StaleBaseError(Exception):
    """A region changed between the fetch a payload block was written against and this handoff
    (ARC-D12): another session wrote it. The author's to resolve — never a tool bug."""

    def __init__(self, message, *, kind="payload"):
        super().__init__(message)
        self.kind = kind


def run_handoff(
    repo_root,
    register: Dict[str, dict],
    payload: HandoffPayload,
    *,
    git,
    rotate: Callable = default_rotate,
    clock: Callable = datetime.datetime.now,
    run_dir: Path,
    amend: bool = False,
    roots: Optional[Roots] = None,
) -> RunReport:
    """The transaction. ``repo_root`` is the REGISTER BASE — what the register's ``file:`` paths
    are joined to — which is neither necessarily the project nor where ``git`` runs: every path
    handed to ``git`` is absolute, and the adapter roots it at its own store (step 0.6). ``roots``
    gives the tracking paths rotation follows; it defaults to the in-repo layout under ``repo_root``.
    """
    repo_root = Path(repo_root)
    roots = roots or Roots.in_repo_default(repo_root)
    log_rel = register["header-current-session"]["file"]

    # 1. Precondition: tracking files AND the archive must be clean — rollback would clobber
    #    otherwise, and `git add <archive>` would sweep a hand edit into the commit (AB-D12) —
    #    and inside the store (rollback could not reach them otherwise).
    touched = _touched_files(register, payload, amend=amend)
    refusal = _precondition(git, [*_absolute(repo_root, touched), roots.archive])
    if refusal:
        return RunReport(
            session_number=peek_session_number(repo_root, log_rel),
            committed=False, rolled_back=False,
            reason=refusal,
            verify_ok=False, edits=[],
        )

    log_text = fileio.read_text(repo_root / log_rel)
    if amend:
        session_number = current_session_number(log_text)
    else:
        session_number = peek_session_number(repo_root, log_rel)

    # 2. Stage (locate) -> apply in memory -> verify each file's combined edit set (F4).
    try:
        modified_by_file, region_edits = stage_and_apply(
            repo_root, register, payload, clock=clock, amend=amend
        )
    except LocatorError as exc:
        return _fail(run_dir, session_number,
                     f"[{getattr(exc,'kind','payload')}] locate failed: {exc}",
                     verify_ok=False, edits=[])
    except StaleBaseError as exc:
        return _fail(run_dir, session_number, f"[{exc.kind}] stale base: {exc}",
                     verify_ok=False, edits=[])
    except VerifyError as exc:
        return _fail(run_dir, session_number,
                     f"[{getattr(exc,'kind','internal')}] verify failed: {exc}",
                     verify_ok=False, edits=[])

    # 3. Write, rotate, commit — a restore to HEAD is the rollback net (AB-D12).
    archived_before = _listing(roots.archive)
    staged = False
    try:
        _write_all(repo_root, modified_by_file)
        _run_rotation(rotate, repo_root, roots)
        commit_paths = _commit_paths(repo_root, roots, touched)
        git.add(commit_paths)
        staged = True
        git.commit(_commit_message(session_number, payload, amend=amend))
    except Exception as exc:
        # The archive is among commit_paths only while it holds a file (`_holds_a_file`), and only once
        # STAGED is it known to git: naming a folder git does not know aborts the whole restore.
        undo = commit_paths if staged else _absolute(repo_root, touched)
        undo_failure = _roll_back(git, undo, roots.archive, archived_before)
        if undo_failure:
            return _fail(run_dir, session_number,
                         f"apply/commit failed: {exc}; ROLLBACK FAILED: {undo_failure} — the "
                         f"tracking files may still hold this handoff's edits",
                         verify_ok=True, rolled_back=False, edits=region_edits)
        return _fail(run_dir, session_number, f"apply/commit failed: {exc}",
                     verify_ok=True, rolled_back=True, edits=region_edits)

    report = RunReport(session_number, True, False, "", True, region_edits)
    write_report(run_dir, report)
    return report


# ---- staging ----------------------------------------------------------------

def stage_and_apply(
    repo_root, register, payload, *, clock, amend: bool = False
) -> Tuple[Dict[str, str], List[RegionEdit]]:
    """Locate -> apply -> verify, purely in memory. Raises LocatorError / VerifyError.

    The deterministic, side-effect-free half of the transaction.
    Called directly by handoff.py for the --payload (stage) path.
    `verify` is referenced as a module global (not threaded through) so test
    monkeypatching still intercepts.
    """
    grouped = _collect_edits(repo_root, register, payload, clock=clock, amend=amend)

    modified_by_file: Dict[str, str] = {}
    region_edits: List[RegionEdit] = []
    for rel, items in grouped.items():
        original = fileio.read_text(repo_root / rel)
        modified = _apply_all(original, items)
        verify(original, modified, [(region, content) for _, region, content in items])
        modified_by_file[rel] = modified
        region_edits.extend(
            RegionEdit(role, region.mode, region.interior, content)
            for role, region, content in items
        )
    return modified_by_file, region_edits


def _normalize_block(content: str) -> str:
    """Guarantee a single trailing newline on a payload block.

    Block roles (log-entry / replace blocks / tasks-append) are whole-line
    inserts. The payload's LAST `## role:` section has no trailing blank line, so
    payload.py yields content without a closing newline — which would glue the
    splice onto the following line or ref marker. Header fields (nomodel) and
    checkoffs don't pass through here, so their inline content is unaffected.
    """
    return content if content.endswith("\n") else content + "\n"


def _enrich(region: Region, role: str, role_def: dict, target: str = "") -> Region:
    """Attach diagnostic metadata so downstream errors can name the source."""
    return _replace(region, role=role, file=role_def.get("file", ""), target=target)


def _target_of(role_def: dict) -> str:
    """Return the locator's key/label for use as a diagnostic target string."""
    loc = role_def.get("locator", {})
    return loc.get("key") or loc.get("label") or ""


def _collect_edits(repo_root, register, payload, *, clock, amend: bool = False) -> Dict[str, List[Tuple[str, Region, str]]]:
    cache: Dict[str, str] = {}

    def text_of(rel: str) -> str:
        if rel not in cache:
            cache[rel] = fileio.read_text(repo_root / rel)
        return cache[rel]

    grouped: Dict[str, List[Tuple[str, Region, str]]] = {}

    def add(rel: str, role: str, region: Region, content: str) -> None:
        grouped.setdefault(rel, []).append((role, region, content))

    for role, content in payload.blocks.items():
        role_def = register[role]
        rel = role_def["file"]
        region = _enrich(locate(role_def, text_of(rel)), role, role_def, _target_of(role_def))
        _require_fresh_base(role, rel, region, payload.bases.get(role))
        add(rel, role, region, _normalize_block(content))

    if payload.checkoffs:
        role_def = register["tasks-checkoff"]
        rel = role_def["file"]
        for task_id in payload.checkoffs:
            region = _enrich(locate(role_def, text_of(rel), task_id=task_id), "tasks-checkoff", role_def, task_id)
            add(rel, "tasks-checkoff", region, "")

    if not amend:
        # Compute header values once — session_number is the single source of truth
        # shared between the rendered log-entry heading and the header field bump.
        log_rel = register["header-current-session"]["file"]
        date_str = clock().strftime("%Y-%m-%d")
        header_values = compute_header_values(
            text_of(log_rel),
            session_title=payload.session_title,
            current_layer=payload.current_layer,
            date=date_str,
        )
        _add_header_edits_from_values(register, header_values, text_of, add)

        # Render log-entry: render-then-apply (pure renderer upstream of prepend applier)
        if payload.log_entry is not None:
            role_def = register["log-entry"]
            rel = role_def["file"]
            rendered = render_log_entry(
                payload.log_entry,
                date=date_str,
                session_number=header_values["session_number"],
                session_title=payload.session_title,
            )
            region = _enrich(locate(role_def, text_of(rel)), "log-entry", role_def)
            add(rel, "log-entry", region, _normalize_block(rendered))

    return grouped


def _require_fresh_base(role: str, rel: str, region: Region, base: Optional[str]) -> None:
    """The stale-base check (ARC-D12). ``base`` is what the payload's role header carries — the hash
    of the region as its author fetched it; ``None`` when it carries none (register schema 1 does
    not demand one; schema 2 does, at validation). Runs at stage AND at promote, since both
    recompute from the files as they are."""
    if base is None:
        return
    now = region_base(region)
    if now != base:
        raise StaleBaseError(
            f"role '{role}' in {rel} changed since this block was written against it — another "
            f"session wrote that region (payload base {base}, now {now}). Nothing was written. "
            f"Fetch it again (`st-resume --region {role}`), merge your text with what is there, "
            f"put the new base on the role header, and stage again.")


def _add_header_edits_from_values(register, values, text_of, add) -> None:
    """Wire header-field edits from pre-computed header values dict."""
    keyed = {"header-current-session": "current_session", "header-current-layer": "current_layer"}
    for role in HEADER_ROLES:
        role_def = register[role]
        region = _enrich(locate(role_def, text_of(role_def["file"])), role, role_def, _target_of(role_def))
        add(role_def["file"], role, region, values[keyed[role]])


def _apply_all(text: str, items: List[Tuple[str, Region, str]]) -> str:
    for _, region, content in sorted(items, key=lambda it: it[1].start, reverse=True):
        if region.mode == "nomodel":
            text = apply_field(text, region, content)
        else:
            text = apply_edit(text, region, content)
    return text


# ---- side effects -----------------------------------------------------------

def _write_all(repo_root, modified_by_file: Dict[str, str]) -> None:
    for rel, text in modified_by_file.items():
        fileio.write_text(repo_root / rel, text)


def _run_rotation(rotate, repo_root, roots: Roots) -> None:
    result = rotate(repo_root, roots=roots)
    if getattr(result, "returncode", 0) != 0:
        raise RuntimeError(f"rotation failed: {getattr(result, 'stderr', '')}")


# ---- helpers ----------------------------------------------------------------

def _touched_files(register, payload, *, amend: bool = False) -> List[str]:
    files = {register[role]["file"] for role in payload.blocks}
    if payload.checkoffs:
        files.add(register["tasks-checkoff"]["file"])
    if not amend:
        for role in HEADER_ROLES:
            files.add(register[role]["file"])
    return sorted(files)


def _absolute(repo_root: Path, rels) -> List[Path]:
    """Register-relative paths as the absolute paths the git adapter takes (step 0.6)."""
    return [repo_root / rel for rel in rels]


def _precondition(git, paths: List[Path]) -> str:
    """Why the transaction may not start, or "" when it may."""
    try:
        if git.is_clean(paths):
            return ""
    except StoreError as exc:
        return f"precondition: {exc}"
    return "precondition: tracking files have uncommitted changes"


def _listing(folder: Path) -> set:
    return set(folder.iterdir()) if folder.is_dir() else set()


def _roll_back(git, paths: List[Path], archive: Path, archived_before: set) -> str:
    """Return the store to HEAD: "" when done, else why it could not be (AB-D12).

    ``restore_head`` resets index and work tree, removing a staged file HEAD lacks. A rotation that
    fails part-way can also leave an UNTRACKED archive file, out of git's reach — and since the
    precondition proved the archive clean, every entry in it that was not there before this
    transaction is the transaction's own, so it is removed.
    """
    try:
        git.restore_head(paths)
        for path in _listing(archive) - archived_before:
            path.unlink()
    except Exception as exc:
        return str(exc) or type(exc).__name__
    return ""


def _commit_paths(repo_root: Path, roots: Roots, touched: List[str]) -> List[Path]:
    paths = _absolute(repo_root, touched)
    if _holds_a_file(roots.archive):
        paths.append(roots.archive)   # follows the TRACKING root; the adapter roots it at the store
    return paths


def _holds_a_file(folder: Path) -> bool:
    """Whether ``folder`` holds a file, at any depth — the one case in which it is named to git (cloud
    review U1). Rotation makes the archive folder before it knows whether anything rotates, and an EMPTY
    folder is a path git does not know: ``git add`` dies on it where the path carries letter-case magic
    (the handoff failed there), and a restore to HEAD aborts whole where it does not. Asked of the DISK,
    not of git: a folder whose only file git ignores still answers yes, and that handoff fails as it did."""
    return any(each.is_file() for each in folder.rglob("*"))


def _commit_message(session_number: int, payload: HandoffPayload, *, amend: bool = False) -> str:
    if amend:
        return f"chore(session-handoff): session {session_number} — amend"
    return f"chore(session-handoff): session {session_number} — {payload.session_title}"


def _fail(run_dir, session_number, reason, *, verify_ok, edits, rolled_back=True) -> RunReport:
    report = RunReport(session_number, False, rolled_back, reason, verify_ok, edits)
    write_report(run_dir, report)
    return report
