"""``st-tracking`` — the external tracking store (session-arcs step 3.1; ARC-D9, ARC-D16, AB-D25).

``st-tracking init --external PATH [--git-data PATH] [--fresh-history] [--repo-root PATH]`` makes or
adopts the store at ``--external`` and points this clone at it (``store/init.py`` says how).
``st-tracking install`` places the session rules and the skills, and a new in-repo repository's ``.tracking/``
(step 4.1): ``install/command.py`` says how, and holds its own table of statuses. ``--repo-root`` names the project; without it, the work tree the command runs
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
import shlex
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Optional, Tuple

from sessiontracking.console import use_utf8_output
from sessiontracking.install.command import CHECK, DRY_RUN, INSTALL, Options, run
from sessiontracking.install.command import status_of as install_status_of
from sessiontracking.install.harnesses import BY_NAME
from sessiontracking.install.placements import LEVELS, PROFILES, USER
from sessiontracking.roots import RootError, interpret_root_value
from sessiontracking.store.init import (
    FRESH_HISTORY, GitStepFailed, InitFailed, InitRefusal, NotARepository, Outcome, init_external,
)


#: What ``st-tracking install --help`` says it places, and where — two lines (N11, check 4.1-4 V21).
INSTALL_DESCRIPTION = ("Places the session rules block in each harness's rules file (in the repository; at home for "
                       "zero-footprint)\nand the two skills (at home; in the repository with --level project); in a "
                       "repository with no register, a new .tracking/.")


class UsageError(Exception):
    """A path option given empty."""


def _parse_args(argv) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="st-tracking", description="The external tracking store.")
    commands = parser.add_subparsers(dest="command", required=True)
    _add_init(commands)
    _add_install(commands)
    return parser.parse_args(argv)


def _add_install(commands) -> None:
    install = commands.add_parser("install", help="place the session rules and the skills (and a new .tracking/)",
                                  description=INSTALL_DESCRIPTION, formatter_class=argparse.RawDescriptionHelpFormatter)
    install.add_argument("--profile", choices=PROFILES, default=None, help="default: what this checkout holds")
    install.add_argument("--harness", default=None, metavar="NAMES",
                         help=f"comma-separated: {', '.join(BY_NAME)} (default: those the rules files record, else the "
                              f"one on PATH; several there: asked, or refused with no terminal)")
    install.add_argument("--level", choices=LEVELS, default=USER, help="where the skills go (default: user)")
    modes = install.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="answer what is in place; write nothing")
    modes.add_argument("--dry-run", action="store_true", help="answer what an install would do; write nothing")
    install.add_argument("--repo-root", default=None, help="default: the top of the current work tree")


def _add_init(commands) -> None:
    init = commands.add_parser("init", help="make or adopt an external tracking store; point this clone at it")
    init.add_argument("--external", required=True, metavar="PATH", help="the tracking folder (absolute; ~ expanded)")
    init.add_argument("--git-data", default=None, metavar="PATH",
                      help="where its git data lives; default <data home>/session-tracking/<repo>.git")
    init.add_argument("--fresh-history", action="store_true",
                      help="the store's git data is gone: start a new history over its files")
    init.add_argument("--repo-root", default=None, help="default: the top of the current work tree")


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


def _install(args) -> Tuple[dict, int]:
    """``st-tracking install``: its answer, or its refusal in ``install.command``'s statuses."""
    options = Options(profile=args.profile, harness=args.harness, level=args.level, mode=_mode(args),
                      repo_root=Path(args.repo_root).absolute() if args.repo_root else None,
                      command=_install_command_line(args, _mode(args)),
                      install_command=_install_command_line(args, INSTALL))
    try:
        return run(options, os.environ, _ask_on_the_terminal if _a_question_can_be_put() else None)
    except Exception as exc:
        status, code = install_status_of(exc)
        reason = str(exc) if status != "internal_tool_bug" else f"{type(exc).__name__}: {exc} — report this"
        return {"status": status, "reason": reason}, code


def _mode(args) -> str:
    return CHECK if args.check else DRY_RUN if args.dry_run else INSTALL


def _install_command_line(args, mode: str) -> str:
    """The command as given, ``--harness`` aside and in ``mode`` — what a sentence offers with each harness."""
    given = [("--profile", args.profile), ("--level", args.level if args.level != USER else None),
             ("--repo-root", args.repo_root)]
    flags = [f"{flag} {shlex.quote(value)}" for flag, value in given if value]
    flag = {CHECK: ["--check"], DRY_RUN: ["--dry-run"]}.get(mode, [])
    return " ".join(["st-tracking install", *flags, *flag])


def _a_question_can_be_put() -> bool:
    """The question goes to stderr and the answer comes from stdin: both must be a terminal, or nobody sees it
    (review 4.1-2, C-L4)."""
    return sys.stdin.isatty() and sys.stderr.isatty()


def _ask_on_the_terminal(question: str) -> str:
    """The question on stderr, the answer one line of stdin."""
    sys.stderr.write(question)
    sys.stderr.flush()
    return sys.stdin.readline()


_COMMANDS = {"init": _init, "install": _install}


def main(argv=None) -> int:
    use_utf8_output()
    args = _parse_args(argv)
    try:
        output, code = _COMMANDS[args.command](args)
    except Exception as exc:
        output, code = _refused(exc)
    sys.stdout.write(json.dumps(output) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
