"""What the two counting steps of a session summary count (session-arcs step 2.3; ARC-D17 item 3).

Until step 2.3 the shipped resume.yaml ended with two bash ``run:`` steps: one piped ``ref-lookup.sh``
into ``grep -c``, the other into ``wc -l``. They are step kinds now — ``open_tasks`` and ``ref_keys``
— and this module holds what each one counts and how its sentence is filled, as PURE functions of
text. ``resume.steps`` reads the files and asks git; nothing here reads a file or runs a process.

**An open task** is the locator's: ``- [ ]`` at the very start of a line
(``register.locator.task_lines`` with ``marks=OPEN`` — the rule a checkoff matches with). One
definition, so the number resume prints is the number of lines a handoff could check off.

**A ref key** is counted where its OPENING marker stands alone on a line: the comment
``<!-- ref:KEY -->`` exactly as the locator writes it (one space inside each end), with only spaces,
tabs or a carriage return around it, ``KEY`` being one or more of ``a-z``, ``0-9`` and ``-`` (the set
``ref-lookup.sh`` and ``check-ref-integrity.py`` take). A marker quoted inside a sentence is not a
block. Measured on llm's tracked markdown (2026-12-08): 217 keys by this rule; "a marker anywhere
in a line" finds 224, the seven others being documentation of the grammar itself (``KEY``,
``{key}``, a regex) and example keys in a plan. A closing marker and an ``arc:`` marker are not ref
keys (ARC-D7: an arc's blocks are outside the repository's ref namespace).

**A step's sentence** is its ``line:`` — a template in which ``{count}`` and, for a step that has
one, ``{key}`` are replaced LITERALLY. It is not a ``str.format`` template: every other brace is
ordinary text, so a sentence can never fail to render. What a template may not do is name a
placeholder its step does not fill, or leave ``{count}`` out — both are refused when the config is
loaded (``check_line``), in the words below.
"""

from __future__ import annotations

import re
from typing import Iterable, Mapping, Set

from sessiontracking.register.locator import OPEN, REF_PREFIX, task_lines  # noqa: F401 - the contract's rules

#: The placeholder every counting step's ``line:`` must use.
COUNT = "count"

#: The opening words of ``check_line``'s two refusals, each said after ``line <the template, repr'd>``.
UNKNOWN_PLACEHOLDER = "names the placeholder"
NO_COUNT = "never uses {count}"


class LineTemplateError(ValueError):
    """A ``line:`` template its step cannot fill; the message says what to change."""


#: The whole of a line that is a ref block's opening marker, once ``_AROUND_A_MARKER`` is stripped.
_REF_KEY_LINE_PATTERN = re.compile(rf"<!-- {REF_PREFIX}:(?P<key>[a-z0-9-]+) -->")
#: What may share a marker's line: spaces, tabs, a carriage return — named, not ``\s``, which is wider.
_AROUND_A_MARKER = " \t\r"
_PLACEHOLDER_PATTERN = re.compile(r"\{([a-z_]+)\}")


def _extract_placeholders(template: str) -> Iterable[str]:
    return (match.group(1) for match in _PLACEHOLDER_PATTERN.finditer(template))


def open_task_count(text: str) -> int:
    """How many OPEN task lines ``text`` holds, by the locator's own rule (``task_lines``, ``OPEN``)
    — never a second definition of a task line.

    ``- [ ]`` at the very start of a line is one. A checked line (``- [x]``, ``- [X]``), an indented
    ``- [ ]`` and a line with any other mark are not. Empty text holds none.
    """
    return sum(1 for _ in task_lines(text, marks=OPEN))


def ref_keys_in(text: str) -> Set[str]:
    """The keys of the ``ref:`` OPENING markers that stand alone on a line of ``text``.

    A marker stands alone when nothing but spaces, tabs or a carriage return is on the line with it.
    Its spelling is the locator's — ``<!-- ref:KEY -->``, the prefix being ``REF_PREFIX`` — and
    ``KEY`` is one or more of ``a-z``, ``0-9``, ``-``.

    Not a key: a closing marker; a marker sharing its line with anything else (a sentence around
    it, a ``>`` quote mark, backticks); a marker under another prefix (``arc:``); a key that is empty
    or holds any other character; a marker spelled with other spacing.

    A key met twice is in the set once. ``text`` may be one line or many.
    """
    keys = set()
    for line in text.split("\n"):  # a line is what a newline ends: `splitlines` cuts at more
        match = _REF_KEY_LINE_PATTERN.fullmatch(line.strip(_AROUND_A_MARKER))
        if match:
            keys.add(match.group("key"))
    return keys


def check_line(template: str, allowed: Iterable[str]) -> None:
    """Refuse a ``line:`` template its step cannot fill; return ``None`` for one it can.

    A placeholder is ``{name}`` with ``name`` one or more of ``a-z`` and ``_``. Any other use of
    braces is ordinary text and is never refused — there is no escaping, so a doubled brace hides
    nothing.

    Two refusals, each a ``LineTemplateError`` whose message starts with the word ``line`` and the
    template as ``repr`` shows it, and only ever one at a time:

    - a placeholder whose name is not in ``allowed``. The message goes on with
      ``UNKNOWN_PLACEHOLDER``, names the FIRST such placeholder as it is written in the template,
      says this step does not fill it, and lists the ones it does fill — sorted, each written as a
      placeholder. This refusal comes first.
    - no ``{count}`` anywhere in the template. The message goes on with ``NO_COUNT`` and says that
      the number this step counts would not be printed.

    The exact sentences are pinned by tests/test_resume_counts.py.
    """
    placeholders = list(_extract_placeholders(template))
    for placeholder in placeholders:
        if placeholder not in allowed:
            raise LineTemplateError(
                f"line {template!r} {UNKNOWN_PLACEHOLDER} {{"
                f"{placeholder}}}, which this step does not fill. It fills: "
                f"{', '.join(f'{{{name}}}' for name in sorted(allowed))}"
            )
    if COUNT not in placeholders:
        raise LineTemplateError(
            f"line {template!r} {NO_COUNT} — the number this step counts would not be printed"
        )


def fill_line(template: str, values: Mapping[str, object]) -> str:
    """``template`` with every placeholder that ``values`` names replaced by that value, as text.

    Replacement is literal and happens once: a value put into the line is never itself filled, so
    the result does not depend on the order of ``values``. A placeholder ``values`` does not name
    stays as written, and so does every other brace.
    """
    def replace_placeholder(match):
        placeholder = match.group(1)
        return str(values.get(placeholder, f"{{{placeholder}}}"))

    return _PLACEHOLDER_PATTERN.sub(replace_placeholder, template)
