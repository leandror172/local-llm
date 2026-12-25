"""``st-arc`` — start, adopt, bind, close and list tracking arcs (session-arcs step 1.8; AB-D2, ARC-D8,
ARC-D11).

One command with subcommands (AB-D2). Register schema 2 only: under schema 1 every subcommand
refuses. ``--repo-root`` names the repository; without it, the top of the work tree the command runs
in — never the folder it happens to run from.

Output: the writing subcommands (``start``, ``adopt``, ``bind``, ``close``) print ONE JSON object on
stdout, as ``st-handoff`` does; ``list`` prints a table, or JSON with ``--json``. Every refusal is JSON.
``close`` also prints what it printed as JSON readably on STDERR — the arc's regions, each with its
base, and the moved tasks — so a terminal shows the rows to promote while stdout stays one JSON
object. A conflicted copy that does not stop the command is one of the JSON's ``warnings`` (``close``
prints it on stderr too). Exit codes and statuses:

====  ==========================  =================================================================
exit  status                      meaning
====  ==========================  =================================================================
0     ``committed``               the command made its one commit
0     ``unchanged``               ``bind``: the arc is already bound here; no commit
0     ``ok``                      ``list --json``
1     ``key_error``               the key or name is refused (``keys.check_new_arc``)
1     ``branch_error``            the branch, or the branch point, will not do
1     ``arc_error``               the arc's own state forbids it (bound elsewhere, closed, unmerged…)
1     ``checkout_error``          uncommitted changes or a sync tool's conflicted copy (``conflicts``) in the
                                  way, or the worktree folder will not do
1     ``failed``                  a git step failed after the command began; everything was undone
1     ``rollback_failed``         …and something could not be undone — ``reason`` says what is left
1     ``internal_tool_bug``       a defect in this package: report it
2     ``error``                   register, roots, usage: the repository's setup, not this command
====  ==========================  =================================================================

A refusal raised AFTER the command began changing things (the branch point's register, say) keeps its
own status and adds ``"rolled_back": true``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

from sessiontracking.arcs import lifecycle
from sessiontracking.arcs.gitops import GitStepError
from sessiontracking.arcs.keys import NewArcRefusal, refs_hold_arcs
from sessiontracking.arcs.lifecycle import ArcCommandRefusal, Outcome, Unwound
from sessiontracking.arcs.listing import HEADS, arc_rows, as_json, as_table
from sessiontracking.arcs.scaffold import ScaffoldRefusal
from sessiontracking.console import use_utf8_output
from sessiontracking.register import RegistryError
from sessiontracking.roots import (
    NotInAWorkTree, RootError, check_tracked, git_work_tree_top, resolve_roots, work_tree_top,
)


class NotARepository(Exception):
    """``st-arc`` ran outside any git work tree, with no ``--repo-root``."""


def _parse_args(argv) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="st-arc", description="Start, adopt, bind, close and list tracking arcs.")
    parser.add_argument("--repo-root", default=None, help="default: the top of the current work tree")
    # Taken after the subcommand too (`st-arc list --repo-root X`); SUPPRESS keeps one given before it.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo-root", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True)
    add = lambda name, **kw: commands.add_parser(name, parents=[common], **kw)  # noqa: E731

    start = add("start", help="a new arc on a new branch")
    start.add_argument("name")
    start.add_argument("--key", required=True)
    start.add_argument("--from", dest="from_ref", default=None, metavar="REF",
                       help="where the branch starts; default: the remote's default branch (origin/HEAD)")
    start.add_argument("--branch", default=None, help="the new branch; default: the arc's name")
    start.add_argument("--worktree", nargs="?", const=lifecycle.SIBLING, default=None, metavar="PATH",
                       help="check the branch out in a new worktree; default PATH: ../<repo-folder>-<name>")
    start.add_argument("--title", default=None)

    adopt = add("adopt", help="make the current branch a new arc")
    adopt.add_argument("name")
    adopt.add_argument("--key", required=True)
    adopt.add_argument("--title", default=None)

    bind = add("bind", help="move an existing arc to the current branch")
    bind.add_argument("name")

    listing = add("list", help="every arc, and where it was seen")
    listing.add_argument("--json", action="store_true")

    close = add("close", help="close an arc on its bound branch: its open tasks move to the shared task file")
    close.add_argument("name")
    return parser.parse_args(argv)


def _project_root(repo_root: Optional[str]) -> Path:
    """The top of the work tree ``--repo-root`` names, else of the one the command runs in (T-190) — refused
    outside any work tree when no ``--repo-root`` is given."""
    if repo_root:
        return work_tree_top(Path(repo_root))
    try:
        return git_work_tree_top(Path.cwd())
    except NotInAWorkTree:
        raise NotARepository("not inside a git repository — run st-arc in one, or pass --repo-root") from None


# ---- the subcommands --------------------------------------------------------------------------------

def _start(args, project: Path) -> Tuple[dict, int]:
    return _written(lifecycle.start(project, args.name, args.key, from_ref=args.from_ref, branch=args.branch,
                                    worktree=args.worktree, title=args.title))


def _adopt(args, project: Path) -> Tuple[dict, int]:
    return _written(lifecycle.adopt(project, args.name, args.key, title=args.title))


def _bind(args, project: Path) -> Tuple[dict, int]:
    return _written(lifecycle.bind(project, args.name))


def _list(args, project: Path) -> Tuple[object, int]:
    here = lifecycle.open_checkout(project)
    scan = here.scan()          # the arcs: on refs and in the working tree, or the store's folder alone
    local = [ref[len(HEADS):] for ref in here.project.branch_refs() if ref.startswith(HEADS)]
    # `contains` orders an arc's records when refs DISAGREE about it. Under an external root one folder
    # holds one record of each arc, so it is never called there (measured: zero calls) — hence no test.
    rows = arc_rows(scan, local, here.project.contains)
    on_refs = refs_hold_arcs(here.roots)   # what the listing SAYS of where it read: the scan's own answer
    if args.json:
        return as_json(rows, scan.unreadable, on_refs=on_refs), 0
    return as_table(rows, scan.unreadable, on_refs=on_refs), 0


#: What close says after the regions: picking rows to keep is a handoff, not a flag (AB-D22 (3)).
PROMOTE = ("Promoting rows is a normal handoff to the shared roles: fetch a shared region with `st-resume "
           "--region <role>`, add the rows worth keeping, and hand off without --arc. The arc's folder "
           "stays, and its key stays taken.")


def _close(args, project: Path) -> Tuple[dict, int]:
    closed = lifecycle.close(project, args.name)
    sys.stderr.write(_closed_for_a_terminal(closed))
    return _closed_json(closed), 0


def _closed_json(closed: lifecycle.Closed) -> dict:
    file, role = closed.destination or (None, None)
    return {
        "status": "committed", "arc": closed.arc, "key": closed.key, "branch": closed.branch,
        "commit": closed.commit,
        "moved": {"count": len(closed.moved), "ids": list(closed.moved_ids), "file": file, "role": role},
        "regions": [{"role": region.role, "file": region.file, "base": region.base, "interior": region.interior,
                     "empty": region.interior == "" if region.error is None else None, "error": region.error}
                    for region in closed.regions],
        "warnings": list(closed.warnings), "next": PROMOTE,
    }


def _closed_for_a_terminal(closed: lifecycle.Closed) -> str:
    lines = [closed.headline]   # worded where the commit's place is known (``lifecycle._closed_sentence``)
    if closed.destination:
        file, role = closed.destination
        lines.append(f"moved {len(closed.moved)} open tasks to {file} (role {role}): {', '.join(closed.moved_ids)}")
    else:
        lines.append("moved no task: the arc had no open task")
    lines += [f"! {warning}" for warning in closed.warnings]
    for region in closed.regions:
        lines += ["", _region_heading(region)]
        if region.interior:
            lines.append(region.interior.rstrip("\n"))
    return "\n".join(lines + ["", PROMOTE]) + "\n"


def _region_heading(region) -> str:
    where = f"== {region.role} ({region.file})"
    if region.error is not None:
        return f"{where}: not shown — {region.error}"
    return f"{where} base: {region.base}" + (" (empty)" if region.interior == "" else "")


_COMMANDS: Dict[str, Callable] = {"start": _start, "adopt": _adopt, "bind": _bind, "list": _list, "close": _close}


def _written(outcome: Outcome) -> Tuple[dict, int]:
    return {
        "status": outcome.status, "arc": outcome.arc, "key": outcome.key, "branch": outcome.branch,
        "commit": outcome.commit, "worktree": outcome.worktree, "warnings": list(outcome.warnings),
        "next": outcome.next, "reason": outcome.reason,
    }, 0


# ---- refusals -----------------------------------------------------------------------------------------

_SETUP = (RegistryError, RootError, ScaffoldRefusal, NotARepository)


def status_of(exc: BaseException) -> Tuple[str, int]:
    """The JSON status and exit code a refusal or failure is reported under. Never
    ``internal_tool_bug`` for what the user, the checkout or a git hook caused."""
    if isinstance(exc, _SETUP):
        return "error", 2
    if isinstance(exc, NewArcRefusal):
        return "key_error", 1
    if isinstance(exc, ArcCommandRefusal):
        return exc.status, 1
    if isinstance(exc, (GitStepError, OSError)):
        return "failed", 1
    return "internal_tool_bug", 1


def _refused(exc: Exception) -> Tuple[dict, int]:
    if isinstance(exc, Unwound):
        return _unwound(exc)
    status, code = status_of(exc)
    reason = str(exc) if status != "internal_tool_bug" else f"{type(exc).__name__}: {exc} — report this"
    return {"status": status, "reason": reason}, code


def _unwound(exc: Unwound) -> Tuple[dict, int]:
    status, code = status_of(exc.cause)
    reason = str(exc.cause) if status != "internal_tool_bug" else f"{type(exc.cause).__name__}: {exc.cause} — report this"
    if exc.left:
        return {"status": "rollback_failed", "rolled_back": False,
                "reason": f"{reason}; COULD NOT UNDO: {'; '.join(exc.left)}"}, 1
    return {"status": status, "rolled_back": True, "reason": reason}, code


def _run(args) -> Tuple[object, int]:
    """The subcommand's answer. Its first load is the register's (``lifecycle.open_checkout``, before anything is
    changed): a load refused in a project that is not tracked is answered in ``roots.check_tracked``'s sentence
    instead (AB-D37 (5)). The check looks on the disk first; the roots are resolved again — one git process more, the
    setting's — only after a refused load AND when neither in-repo folder holds a register: asked before the load, every
    ``st-arc`` command under an external store would start it (``lifecycle`` resolves its own roots)."""
    project = _project_root(args.repo_root)
    try:
        return _COMMANDS[args.command](args, project)
    except RegistryError:
        check_tracked(project, lambda: resolve_roots(project).source)
        raise


def main(argv=None) -> int:
    use_utf8_output()
    args = _parse_args(argv)
    try:
        output, code = _run(args)
    except Exception as exc:
        output, code = _refused(exc)
    sys.stdout.write(output if isinstance(output, str) else json.dumps(output) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
