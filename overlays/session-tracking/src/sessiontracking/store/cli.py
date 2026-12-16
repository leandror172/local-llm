"""``st-tracking`` — the external tracking store (session-arcs step 3.1; ARC-D9, ARC-D16, AB-D25).

``st-tracking init --external PATH [--git-data PATH] [--fresh-history] [--repo-root PATH]`` makes or
adopts the store at ``--external`` and points this clone at it (``store/init.py`` says how). A later
step adds ``install``. ``--repo-root`` names the project; without it, the work tree the command runs
in — its top, never the folder it happens to run from. ``--external`` and ``--git-data`` are read as
a configured root is (AB-D11): absolute, a leading ``~`` expanded, a relative path refused. A new
store's ``.gitignore`` holds ``!*.md`` and ``!*.yaml`` first — a global ignore of the user's cannot
hide the store's files — then ``local/`` and ``*.st-tmp``.

Output: ONE JSON object on stdout, as ``st-arc``'s writing subcommands print. A success carries
``status``, ``root``, ``git_data``, ``pointer`` (``set`` / ``unchanged`` / ``repointed``),
``commits``, ``seeded`` (the starter files the store's first commit was given — empty when none: an
adopted store with a commit, or a fresh history), ``warnings``, ``next`` (chosen by what the store
holds); ``fresh_history`` adds ``files`` (how many the new history's commit holds) and
``replaced_pointer`` (the dead pointer file's line, ``null`` when an earlier run had already replaced
it). Every refusal is ``status`` + ``reason``. Exit codes and statuses:

====  ==========================  =================================================================
exit  status                      meaning
====  ==========================  =================================================================
0     ``created``                 a new store: git data, ``.gitignore`` and the starter, one commit
0     ``adopted``                 an existing store: the pointer (and a missing first commit)
0     ``fresh_history``           a store whose git data was gone, given a new history
1     ``folder_error``            the folder is no store init may make or adopt
1     ``git_data_error``          the git-data path is taken, misplaced, or not the store's
1     ``history_missing``         the store's git data is gone (see ``--fresh-history``)
1     ``pointer_error``           this clone's pointer, or its in-repo tracking, is in the way
1     ``failed``                  a step failed after init began; nothing undone — run it again
1     ``internal_tool_bug``       a defect in this package (a starter file it lacks): report it
2     ``error``                   usage, a relative path, not inside a git work tree
====  ==========================  =================================================================
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Optional, Tuple

from sessiontracking.console import use_utf8_output
from sessiontracking.roots import RootError, interpret_root_value
from sessiontracking.store.init import (
    FRESH_HISTORY, GitStepFailed, InitFailed, InitRefusal, NotARepository, Outcome, init_external,
)


class UsageError(Exception):
    """A path option given empty."""


def _parse_args(argv) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="st-tracking", description="The external tracking store.")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="make or adopt an external tracking store; point this clone at it")
    init.add_argument("--external", required=True, metavar="PATH", help="the tracking folder (absolute; ~ expanded)")
    init.add_argument("--git-data", default=None, metavar="PATH",
                      help="where its git data lives; default <data home>/session-tracking/<repo>.git")
    init.add_argument("--fresh-history", action="store_true",
                      help="the store's git data is gone: start a new history over its files")
    init.add_argument("--repo-root", default=None, help="default: the top of the current work tree")
    return parser.parse_args(argv)


def _absolute(raw: Optional[str], flag: str) -> Optional[Path]:
    """``raw`` read as a configured root is (AB-D11); ``None`` when the option was not given."""
    if raw is None:
        return None
    path = interpret_root_value(raw, Path.cwd(), source=flag)
    if path is None:
        raise UsageError(f"{flag} is empty: name a folder")
    return path


def _init(args) -> Tuple[dict, int]:
    start = Path(args.repo_root).absolute() if args.repo_root else Path.cwd()
    outcome = init_external(start, _absolute(args.external, "--external"),
                            git_data=_absolute(args.git_data, "--git-data"),
                            fresh_history=args.fresh_history, environ=os.environ)
    return _succeeded(outcome), 0


def _succeeded(outcome: Outcome) -> dict:
    result = {key: str(value) if isinstance(value, Path) else value for key, value in asdict(outcome).items()}
    result["warnings"] = list(outcome.warnings)
    if outcome.status != FRESH_HISTORY:
        del result["files"], result["replaced_pointer"]
    return result


_SETUP = (RootError, UsageError, NotARepository)


def status_of(exc: BaseException) -> Tuple[str, int]:
    """The JSON status and exit code a refusal or failure is reported under."""
    if isinstance(exc, _SETUP):
        return "error", 2
    if isinstance(exc, InitRefusal):
        return exc.status, 1
    if isinstance(exc, (InitFailed, GitStepFailed, OSError)):
        return "failed", 1
    return "internal_tool_bug", 1


def _refused(exc: Exception) -> Tuple[dict, int]:
    status, code = status_of(exc)
    reason = str(exc) if status != "internal_tool_bug" else f"{type(exc).__name__}: {exc} — report this"
    return {"status": status, "reason": reason}, code


def main(argv=None) -> int:
    use_utf8_output()
    args = _parse_args(argv)
    try:
        output, code = _init(args)
    except Exception as exc:
        output, code = _refused(exc)
    sys.stdout.write(json.dumps(output) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
