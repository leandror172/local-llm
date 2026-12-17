"""Which harnesses an install, a dry run or a check is about — and why (step 4.1; contract 3.5, AB-D34 (3)).

- **named** — ``--harness`` lists them (comma-separated); a name the table lacks is refused;
- **recorded** — none named: the harnesses for which a file they read (``reads.harness_reads``: in the repository,
  or at home for zero-footprint; Claude Code's imports four hops deep, Codex's none) holds our block. A block
  deleted by hand reads as "not installed" (AB-D34 (3): a record file is left to T-83);
- **found** — none recorded: the harnesses whose program is on ``PATH``; one is taken;
- **asked** — several found, stdin and stderr both a terminal: the user is asked (the question on stderr);
- several found and no terminal, or none found: refused (``NoHarnessChosen``, exit 2), the sentence holding the
  commands to choose from, whole.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from typing import Callable, Mapping, Optional, Sequence, Tuple

from sessiontracking.install.harnesses import BY_NAME, HARNESSES, Harness

NAMED, RECORDED, FOUND, ASKED = "named", "recorded", "found", "asked"
#: The answer that takes every harness offered.
ALL = "all"


class UnknownHarness(Exception):
    """``--harness`` names a harness the table lacks."""


class NoHarnessChosen(Exception):
    """No harness is named or recorded, and none can be taken without asking; the sentence lists the commands."""


@dataclass(frozen=True)
class Chosen:
    """The harnesses an answer is about, and why they were taken (one of the four words above)."""
    harnesses: Tuple[Harness, ...]
    why: str


def named_harnesses(raw: Optional[str]) -> Tuple[Harness, ...]:
    """The harnesses ``--harness`` names, in the table's order; ``()`` when it was not given."""
    if raw is None:
        return ()
    names = [name.strip() for name in raw.split(",") if name.strip()]
    unknown = [name for name in names if name not in BY_NAME]
    if unknown or not names:
        raise UnknownHarness(f"--harness names {', '.join(unknown) or 'no harness'}: the harnesses are "
                             f"{', '.join(BY_NAME)} (comma-separated).")
    return tuple(harness for harness in HARNESSES if harness.name in names)


def choose(named: Sequence[Harness], records: Callable[[Harness], bool],
           on_path: Callable[[str], Optional[str]] = shutil.which,
           ask: Optional[Callable[[str], str]] = None, command: str = "st-tracking install") -> Chosen:
    """The harnesses, by the order of the module doc. ``records`` says whether a file a harness reads holds our
    block; ``ask`` puts a question to the user and returns the answer (``None``: no terminal)."""
    if named:
        return Chosen(tuple(named), NAMED)
    recorded = tuple(harness for harness in HARNESSES if records(harness))
    if recorded:
        return Chosen(recorded, RECORDED)
    found = tuple(harness for harness in HARNESSES if on_path(harness.program))
    if len(found) == 1:
        return Chosen(found, FOUND)
    if found and ask is not None:
        return Chosen(_asked(found, ask, command), ASKED)
    raise NoHarnessChosen(_nothing_to_take(found, command))


def _asked(found: Sequence[Harness], ask: Callable[[str], str], command: str) -> Tuple[Harness, ...]:
    """The harnesses the user names when asked; an answer that names none of ``found`` is refused."""
    offered = ", ".join(f"{harness.name} ({harness.program})" for harness in found)
    answer = ask(f"st-tracking install: several harnesses are on PATH and none is recorded in a rules file: "
                 f"{offered}. Install for which? Type their names, separated by commas, or {ALL}: ")
    names = [name.strip() for name in answer.split(",") if name.strip()]
    taken = tuple(found) if names == [ALL] else tuple(harness for harness in found if harness.name in names)
    if not taken or len(taken) != len(names) and names != [ALL]:
        raise NoHarnessChosen(f"the answer {answer.strip()!r} names no harness offered. "
                              f"{_choose_one_of(found, command)}")
    return taken


def _nothing_to_take(found: Sequence[Harness], command: str) -> str:
    """Why no harness was taken, and the commands to choose from."""
    if found:
        return (f"several harnesses are on PATH ({', '.join(h.program for h in found)}) and none is recorded in a "
                f"rules file; no question can be put: stdin and stderr are not both a terminal. "
                f"{_choose_one_of(found, command)}")
    programs = " nor ".join(f"`{harness.program}`" for harness in HARNESSES)
    return (f"no harness is recorded in a rules file, and neither {programs} is on PATH. "
            f"{_choose_one_of(HARNESSES, command)}")


def _choose_one_of(harnesses: Sequence[Harness], command: str) -> str:
    """The sentence of whole commands to choose from: each harness alone, then all of them."""
    names = [harness.name for harness in harnesses]
    options = [*names, ",".join(names)] if len(names) > 1 else names
    commands = [f"`{command} --harness {option}`" for option in options]
    return f"Run one of: {', '.join(commands[:-1])} or {commands[-1]}." if len(commands) > 1 else \
        f"Run: {commands[0]}."


def program_paths(environ: Mapping[str, str]) -> Callable[[str], Optional[str]]:
    """``shutil.which`` over ``environ``'s ``PATH`` — the PATH the command was run with."""
    return lambda program: shutil.which(program, path=environ.get("PATH"))
