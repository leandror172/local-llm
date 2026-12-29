# payload.py
#
# F7 payload schema + parser + validator for the session-handoff pipeline.
# Pure stdlib. Format: YAML-ish frontmatter (the FIRST TWO `---` lines fence it)
# followed by `## role: <name>` markdown sections. The body may itself contain
# `---` separators and `## ...` headings — only the first two `---` and lines
# matching exactly `## role: <name>` are treated as structural.
#
# P2 — log-entry is now structured sub-slots (context, what_was_done, decisions,
# next, gotchas). Claude emits only values; the pipeline renders all scaffold.
# The old free-block form (where Claude wrote the heading + sections) is rejected.
#
# Step 1.5 (ARC-D12, AB-D18) — a role header may carry the BASE the region was fetched with:
# `## role: <name> base: <hash>`, the hash `st-resume --region <name>` printed. The handoff refuses
# when the region no longer hashes to it. Anything else after the name is refused, not read as
# content.
#
# Step 1.6 (AB-D19 (3), AB-D20) — register schema 2 takes a payload of its own, parsed and validated
# on a path BESIDE schema 1's (`parse(text, schema=2)`; `validate` follows the register): a required
# `summary` slot, no `current_layer`, an optional `phase:`, and a `next` slot that an arc's entry may
# not carry and a no-arc entry must. Schema 1's path does not move — it runs in five repos.
#
# Step 1.7 (AB-D21 (6)) — `--amend` under schema 2 is a regions-only handoff: append blocks and
# `checkoffs:`, and nothing else; each thing it may not carry is refused in its own words.

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from sessiontracking.entry import EntrySlots
from sessiontracking.handoff.mechanics import LogEntry
from sessiontracking.register.locator import BASE_HEX_DIGITS


class PayloadError(Exception):
    """Raised on structurally un-parseable input."""
    def __init__(self, message, *, kind="payload"):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class HandoffPayload:
    session_title: str
    current_layer: str
    blocks: Dict[str, str]          # role_name -> authored content (non-log-entry roles)
    log_entry: Optional[LogEntry]   # structured log-entry slots (None if not in payload)
    checkoffs: List[str]            # task ids to flip done
    raw: str                        # the payload text, verbatim (== input.md)
    bases: Dict[str, str] = field(default_factory=dict)   # role_name -> the base its header carries
    schema: int = 1                 # the register schema this payload was parsed for
    entry: Optional[EntrySlots] = None   # schema 2: the entry's slots (log_entry stays None)
    phase: Optional[str] = None     # schema 2: the arc's new phase, for its arc.yaml


def parse(text: str, *, schema: int = 1) -> HandoffPayload:
    """The payload as register schema ``schema`` takes it — the caller has loaded the register and
    knows. Schema 1 is the default and v11's parser, unchanged."""
    if schema == 2:
        return _parse_v2(text)
    if schema != 1:
        raise ValueError(f"no payload format for register schema {schema}")
    frontmatter, body = _split_frontmatter(text)
    fields = _parse_frontmatter(frontmatter)
    all_blocks, bases = _parse_sections(body)

    # Extract and parse log-entry separately (structured slots, not a free block).
    log_entry: Optional[LogEntry] = None
    other_blocks: Dict[str, str] = {}
    for role, content in all_blocks.items():
        if role == "log-entry":
            log_entry = _parse_log_entry_slots(content)
        else:
            other_blocks[role] = content

    return HandoffPayload(
        session_title=fields["session_title"],
        current_layer=fields["current_layer"],
        blocks=other_blocks,
        log_entry=log_entry,
        checkoffs=fields["checkoffs"],
        raw=text,
        bases=bases,
    )


def validate(payload: HandoffPayload, register: Dict[str, Dict[str, str]], *, amend: bool = False,
             arc: Optional[str] = None) -> List[str]:
    """Why this payload may not be handed off, or ``[]``. ``register`` is the loaded ``Register``;
    its schema picks the rules, and must be the schema the payload was parsed for. ``arc`` is the
    arc's folder name, ``None`` for a handoff outside any arc — schema 2 only."""
    if payload.schema != register.version:
        raise ValueError(f"the payload was parsed for register schema {payload.schema}, but the "
                         f"register is schema {register.version} — TOOL BUG")
    if payload.schema == 2:
        return _validate_v2(payload, register, amend=amend, arc=arc)
    errors: List[str] = []
    if amend:
        errors.extend(_amend_role_errors(payload, register))
        # log-entry not allowed in amend mode — would prepend a duplicate session heading
        if payload.log_entry is not None:
            errors.append(
                "amend mode is additive-only; log-entry (mode=prepend) belongs to "
                "the next session's normal run, not an amend"
            )
        # scalars not required in amend mode — header is not written
    else:
        errors.extend(_role_errors(payload, register))
        errors.extend(_scalar_errors(payload))
        # log-entry slot validation (required slots already checked at parse time
        # via LogEntry.__post_init__; this is a belt-and-suspenders check here)
    errors.extend(_checkoff_errors(payload))
    errors.extend(_base_errors(payload, register))
    return errors


# ---- register schema 2 (session-arcs step 1.6) ------------------------------------------------

#: Every frontmatter key a schema-2 payload may carry. Anything else is refused: schema 1 skips a
#: key it does not know, and a value nothing reads is a value silently dropped.
_V2_FRONTMATTER = ("session_title", "phase", "checkoffs")
_V2_MOVED = {
    "current_layer": "register schema 2 has no Current Layer header — an arc's phase goes in "
                     "`phase:`, which updates its arc.yaml",
    "arc": "the arc is named once, by `st-handoff --arc <name>`, never in the payload",
}
_V2_SLOTS = ("summary", "context", "what_was_done", "decisions", "next", "gotchas")


def _parse_v2(text: str) -> HandoffPayload:
    frontmatter, body = _split_frontmatter(text)
    fields = _parse_frontmatter_v2(frontmatter)
    blocks, bases = _parse_sections(body)
    entry = None
    if "log-entry" in blocks:
        entry = _entry_slots(blocks.pop("log-entry"))
    return HandoffPayload(
        session_title=fields.get("session_title", ""),
        current_layer="",
        blocks=blocks,
        log_entry=None,
        checkoffs=_parse_checkoffs(fields.get("checkoffs", "")),
        raw=text,
        bases=bases,
        schema=2,
        entry=entry,
        phase=fields.get("phase") or None,
    )


def _parse_frontmatter_v2(text: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        key = key.strip()
        if not sep:
            raise PayloadError(f"frontmatter line {line.strip()!r} is not `key: value`")
        if key in _V2_MOVED:
            raise PayloadError(f"frontmatter key '{key}': {_V2_MOVED[key]}")
        if key not in _V2_FRONTMATTER:
            raise PayloadError(
                f"unknown frontmatter key '{key}'. Register schema 2 reads: "
                f"{', '.join(_V2_FRONTMATTER)}")
        fields[key] = value.strip()
    return fields


def _entry_slots(content: str) -> EntrySlots:
    slots = _split_slots(content, _V2_SLOTS)
    return EntrySlots(
        summary="\n".join(_trim_blank_lines(slots["summary"])).strip(),
        context="\n".join(_trim_blank_lines(slots["context"])).strip(),
        what_was_done=_bullets(slots["what_was_done"]),
        decisions=_bullets(slots["decisions"]),
        next=_bullets(slots["next"]),
        gotchas=_bullets(slots["gotchas"]),
    )


# The three helpers below repeat what schema 1's `_parse_log_entry_slots` does inline. Duplicated,
# not shared: that function is v11's parser, live in five repos, and it goes when schema 1 does.

_TITLE_CASE_HEADERS = ("### Summary", "### Context", "### What Was Done", "### Decisions Made",
                       "### Next", "### Gotchas")


def _split_slots(content: str, allowed: Tuple[str, ...]) -> Dict[str, List[str]]:
    """The lines under each `### <slot>` header of a log-entry body. Refuses a slot not in
    ``allowed``, and both old forms: a heading the author wrote, and Title-Case section headers —
    `### What Was Done` has spaces, so it would otherwise be read as the previous slot's content."""
    lines = content.splitlines()
    wanted = " / ".join(f"### {name}" for name in allowed)
    if any(_OLD_FORM_HEADING.match(line.strip()) for line in lines):
        raise PayloadError(
            "log-entry contains a '## <date> - Session N:' heading — the pipeline renders the "
            f"heading itself. Give only the slots ({wanted}).")
    title_case = [line.strip() for line in lines if line.strip() in _TITLE_CASE_HEADERS]
    if title_case:
        raise PayloadError(
            f"log-entry uses Title-Case section headers ({', '.join(title_case)}) — the pipeline "
            f"renders all section headings. Use the slot keys: {wanted}.")
    slots: Dict[str, List[str]] = {name: [] for name in allowed}
    current: Optional[str] = None
    for line in lines:
        slot = _slot_header(line)
        if slot is None:
            if current is not None:
                slots[current].append(line)
        elif slot not in allowed:
            raise PayloadError(f"unknown log-entry slot: '{slot}'. Valid slots: {', '.join(allowed)}.")
        else:
            current = slot
    return slots


def _trim_blank_lines(lines: List[str]) -> List[str]:
    """``lines`` without the blank ones at either end."""
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return lines[start:end]


def _bullets(lines: List[str]) -> List[str]:
    """The `- ` items of a slot; a line that is not one continues the item above it."""
    items: List[str] = []
    for line in _trim_blank_lines(lines):
        text = line.strip()
        if text.startswith("- "):
            items.append(text[2:])
        elif text and items:
            items[-1] += " " + text
        elif text:
            items.append(text)
    return items


def _validate_v2(payload: HandoffPayload, register, *, amend: bool, arc: Optional[str]) -> List[str]:
    if amend:
        return _amend_errors_v2(payload, register, arc)
    errors = _role_errors(payload, register)
    errors.extend(_arc_role_errors(payload, register, arc))
    if not payload.session_title.strip():
        errors.append("session_title is required because it titles this session's entry")
    errors.extend(_entry_errors(payload.entry, arc))
    if payload.phase is not None and arc is None:
        errors.append("phase: updates an arc's arc.yaml, and this handoff names no arc — pass "
                      "`--arc <name>` to st-handoff, or drop the line")
    if "log-entry" in payload.bases:
        errors.append("role 'log-entry' carries a base, but the entry is a new file — there is no "
                      "region for a base to vouch for; remove it from the role header")
    errors.extend(_checkoff_errors(payload))
    errors.extend(_base_errors(payload, register, arc=arc))
    return errors


def _arc_role_errors(payload: HandoffPayload, register, arc: Optional[str]) -> List[str]:
    """A block for an arc-scoped role, in a handoff that names no arc."""
    if arc is not None:
        return []
    return list(f"role '{role}' is arc-scoped — one file per tracking arc — and this handoff names no "
                f"arc: pass `--arc <name>` to st-handoff, or drop the block"
                for role in payload.blocks if register.get(role, {}).get("scope") == "arc")


# ---- an amend under register schema 2 (step 1.7; AB-D21 (6)) -----------------------------------
#
# An amend is a regions-only handoff: it files tasks (append blocks) and checks tasks off
# (`checkoffs:`), and its commit is titled by the newest entry's handle. So it carries no entry, no
# title and no phase — each refused in its own words, never ignored: a value nothing reads is a
# value silently dropped. A BLANK `session_title:` or `phase:` is no value — the parser reads a
# blank line as an absent one (`phase` already so for a handoff) — so it is not refused.

def _amend_errors_v2(payload: HandoffPayload, register, arc: Optional[str]) -> List[str]:
    errors = _amend_block_errors(payload, register)
    errors.extend(_arc_role_errors(payload, register, arc))
    if payload.entry is not None:
        errors.append(
            "an amend writes no session entry — it adds to the newest entry's handoff, and its "
            "commit is titled by that entry's handle. Drop the `## role: log-entry` section, or "
            "hand off without --amend to write a new entry")
    if payload.session_title.strip():
        errors.append(
            "session_title: an amend has no title of its own — its commit is titled by the newest "
            "entry's handle (`session P3#3 — amend`). Drop the line")
    if payload.phase is not None:
        errors.append(
            "phase: an amend does not write arc.yaml — the arc's phase moves with its next handoff, "
            "and so does its harvest boundary. Drop the line")
    if not payload.checkoffs and not any(content.strip() for content in payload.blocks.values()):
        errors.append(
            "this amend would change nothing — it files no task, appends nothing and checks nothing "
            "off. Give an append block or `checkoffs: [...]`; with nothing to add there is nothing "
            "to amend")
    errors.extend(_checkoff_errors(payload))
    errors.extend(_base_errors(payload, register, arc=arc))
    return errors


def _amend_block_errors(payload: HandoffPayload, register) -> List[str]:
    """An amend's blocks are append blocks: a checkoff goes in `checkoffs:`, a region rewrite is the
    next handoff's."""
    errors = []
    for role in payload.blocks:
        mode = register.get(role, {}).get("write_mode")
        if role not in register:
            errors.append(f"unknown role: {role}")
        elif mode == "replace":
            errors.append(
                f"role '{role}' (mode=replace) replaces a region, and an amend only adds to what a "
                f"handoff wrote — tasks filed (an append block) and tasks checked off "
                f"(`checkoffs:`). A rewrite is the next handoff's: drop the block, or hand off "
                f"without --amend")
        elif mode == "checkoff":
            errors.append(
                f"role '{role}' (mode=checkoff) is worked through `checkoffs:`, not a block — list "
                f"the ids in the frontmatter: `checkoffs: [ZZ-1, T-4]`")
        elif mode != "append":
            errors.append(f"role '{role}' (mode={mode}) is not written by an amend — an amend "
                          f"takes append blocks and `checkoffs:` only")
    return errors


def _entry_errors(entry: Optional[EntrySlots], arc: Optional[str]) -> List[str]:
    if entry is None:
        return ["a `## role: log-entry` section is required: under register schema 2 every handoff "
                "writes a session entry"]
    errors = []
    if not entry.summary:
        errors.append("log-entry requires a non-empty 'summary' slot — one paragraph; the "
                      "recent-sessions view is built from it")
    if not entry.what_was_done:
        errors.append("log-entry requires a non-empty 'what_was_done' slot")
    if arc is not None and entry.next:
        errors.append(
            f"log-entry has a 'next' slot, but arc '{arc}' keeps its Next in its context file "
            f"(one place, not two) — move it to the arc's Next region and drop the slot")
    if arc is None and not entry.next:
        errors.append("log-entry requires a non-empty 'next' slot: outside an arc the entry is "
                      "the only place a Next lives")
    return errors


# ---- frontmatter ------------------------------------------------------------

def _split_frontmatter(text: str) -> Tuple[str, str]:
    """Split into (frontmatter, body) using the first two `---` lines as fences.

    The opening fence must be at the top (no non-empty line before it); the
    second `---` closes the frontmatter. Any later `---` belongs to the body.
    """
    lines = text.splitlines()
    fences = [i for i, line in enumerate(lines) if line.strip() == "---"]
    if len(fences) < 2 or any(line.strip() for line in lines[:fences[0]]):
        raise PayloadError("missing or malformed frontmatter (need opening + closing '---')")
    open_i, close_i = fences[0], fences[1]
    frontmatter = "\n".join(lines[open_i + 1:close_i])
    body = "\n".join(lines[close_i + 1:])
    return frontmatter, body


def _parse_frontmatter(text: str) -> Dict[str, object]:
    """Parse frontmatter `key: value` lines into the recognized fields."""
    raw_fields: Dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        if not sep:
            continue
        raw_fields[key.strip()] = value.strip()
    return {
        "session_title": raw_fields.get("session_title", ""),
        "current_layer": raw_fields.get("current_layer", ""),
        "checkoffs": _parse_checkoffs(raw_fields.get("checkoffs", "")),
    }


def _parse_checkoffs(value: str) -> List[str]:
    """Parse a `[T-05, T-06]` bracketed list into ['T-05', 'T-06']; empty -> []. Anything else is refused:
    read as "none", it would commit a handoff whose tick is dropped without a word (T-283)."""
    content = value.strip()
    if not content:
        return []
    if not content.startswith("[") or not content.endswith("]"):
        raise PayloadError(f"checkoffs {content!r} is not a list in brackets — write `checkoffs: [T-1, T-2]`, "
                           f"with nothing after the bracket, or `checkoffs: []` for none")
    items = content[1:-1].split(",")
    return [item.strip() for item in items if item.strip()]


# ---- sections ---------------------------------------------------------------

def _parse_sections(body: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Split the body into ({role: content}, {role: base}) at `## role: <name>[ base: <hash>]`
    headers.

    Content (including its blank lines, `---` separators and `## ...` headings)
    is preserved verbatim between one role header and the next.
    """
    collected: Dict[str, List[str]] = {}
    bases: Dict[str, str] = {}
    current = None
    for line in body.splitlines():
        header = _role_header(line)
        if header is not None:
            role, base = header
            if role in collected:
                raise PayloadError(f"duplicate role section: {role}")
            current = role
            collected[role] = []
            if base is not None:
                bases[role] = base
        elif current is not None:
            collected[current].append(line)
    return {role: "\n".join(lines) for role, lines in collected.items()}, bases


_ROLE_HEADER = re.compile(r"^## role: (\S+)(?: base: (\S+))?\s*$")
_ROLE_HEADER_START = re.compile(r"^## role: \S")


def _role_header(line: str) -> Optional[Tuple[str, Optional[str]]]:
    """``(role, base or None)`` if the line is `## role: <name>` or `## role: <name> base: <hash>`;
    ``None`` for any other line. A line that STARTS as a role header and is neither is refused: read
    as content, it would join the previous block and take its own block — and its base — with it."""
    match = _ROLE_HEADER.match(line)
    if match:
        return match.group(1), match.group(2)
    if _ROLE_HEADER_START.match(line):
        raise PayloadError(
            f"malformed role header: {line.strip()!r} — write `## role: <name>`, or "
            f"`## role: <name> base: <hash>` with the hash `st-resume --region <name>` printed")
    return None


# ---- log-entry slot parser --------------------------------------------------

# The snake_case slot keys used in the payload authoring format.
_LOG_ENTRY_SLOTS = ("context", "what_was_done", "decisions", "next", "gotchas")

# Old-form detection: a `## <date> - Session N:` line inside log-entry.
_OLD_FORM_HEADING = re.compile(r"^## \d{4}-\d{2}-\d{2} [—\-] Session \d+:")


def _parse_log_entry_slots(content: str) -> LogEntry:
    """Parse the structured sub-slots from a log-entry block body.

    Expects `### <slot_key>` headers (snake_case) followed by their content.
    Valid slot keys: context, what_was_done, decisions, next, gotchas.

    Old-form detection: if a `## <date> - Session N:` heading is present,
    raises PayloadError with a clear migration message.

    Required slots: what_was_done, next (ValueError from LogEntry.__post_init__
    is re-raised as PayloadError with a specific message).
    """
    lines = content.splitlines()

    # Detect old-form: Claude-written heading inside log-entry
    for line in lines:
        if _OLD_FORM_HEADING.match(line.strip()):
            raise PayloadError(
                "log-entry contains a '## <date> - Session N:' heading — "
                "the pipeline now renders the heading automatically. "
                "Replace the log-entry body with structured slots "
                "(### context / ### what_was_done / ### decisions / ### next / ### gotchas)."
            )

    # Also detect old-form by Title-Case section headers
    _title_case_headers = {"### Context", "### What Was Done", "### Decisions Made", "### Next", "### Gotchas"}
    found_title_case = [line.strip() for line in lines if line.strip() in _title_case_headers]
    if found_title_case:
        raise PayloadError(
            f"log-entry uses old-form Title-Case section headers "
            f"({', '.join(found_title_case)}). "
            "Replace with snake_case slot keys: "
            "### context / ### what_was_done / ### decisions / ### next / ### gotchas. "
            "The pipeline now renders all section headings; supply only values."
        )

    # Parse ### <slot_key> sub-sections
    slots: Dict[str, List[str]] = {k: [] for k in _LOG_ENTRY_SLOTS}
    current_slot: Optional[str] = None

    for line in lines:
        slot = _slot_header(line)
        if slot is not None:
            if slot not in _LOG_ENTRY_SLOTS:
                raise PayloadError(
                    f"unknown log-entry slot: '{slot}'. "
                    f"Valid slots: {', '.join(_LOG_ENTRY_SLOTS)}."
                )
            current_slot = slot
        elif current_slot is not None:
            slots[current_slot].append(line)

    # Strip leading/trailing blank lines from each slot's content
    def _strip_lines(lines_list: List[str]) -> List[str]:
        # Remove leading/trailing empty lines
        while lines_list and not lines_list[0].strip():
            lines_list.pop(0)
        while lines_list and not lines_list[-1].strip():
            lines_list.pop()
        return lines_list

    context_lines = _strip_lines(slots["context"])
    context_text = "\n".join(context_lines).strip()

    def _parse_bullets(lines_list: List[str]) -> List[str]:
        """Extract bullet items from lines; strip '- ' prefix."""
        result = []
        for line in _strip_lines(list(lines_list)):
            stripped = line.strip()
            if stripped.startswith("- "):
                result.append(stripped[2:])
            elif stripped:
                if result:
                    result[-1] += " " + stripped
                else:
                    result.append(stripped)
        return result

    what_was_done = _parse_bullets(slots["what_was_done"])
    decisions = _parse_bullets(slots["decisions"])
    next_items = _parse_bullets(slots["next"])
    gotchas = _parse_bullets(slots["gotchas"])

    try:
        return LogEntry(
            context=context_text,
            what_was_done=what_was_done,
            decisions=decisions,
            next=next_items,
            gotchas=gotchas,
        )
    except ValueError as exc:
        raise PayloadError(str(exc)) from exc


def _slot_header(line: str) -> Optional[str]:
    """Return the slot key if the line is `### <slot_key>`, else None."""
    match = re.match(r"^### (\S+)\s*$", line)
    return match.group(1) if match else None


# ---- validation -------------------------------------------------------------

# Amend mode is additive-only: only append and checkoff are permitted.
# prepend (log-entry) is excluded — it would add a second "## Session N" heading for an
# already-committed session, creating duplicate-heading pollution.
_AMEND_ALLOWED_MODES = {"append", "checkoff"}


def _amend_role_errors(payload: HandoffPayload, register: Dict[str, Dict[str, str]]) -> List[str]:
    """In amend mode, only append/checkoff write_modes are allowed."""
    errors = []
    for role in payload.blocks:
        if role not in register:
            errors.append(f"unknown role: {role}")
        elif register[role].get("write_mode") == "nomodel":
            errors.append(f"role '{role}' is nomodel — header fields come from scalars, not blocks")
        elif register[role].get("write_mode") not in _AMEND_ALLOWED_MODES:
            mode = register[role].get("write_mode", "unknown")
            errors.append(
                f"amend mode is additive-only; role '{role}' (mode={mode}) belongs to the next session's normal run"
            )
    return errors


def _role_errors(payload: HandoffPayload, register: Dict[str, Dict[str, str]]) -> List[str]:
    errors = []
    for role in payload.blocks:
        if role not in register:
            errors.append(f"unknown role: {role}")
        elif register[role].get("write_mode") == "nomodel":
            errors.append(f"role '{role}' is nomodel — header fields come from scalars, not blocks")
    return errors


def _scalar_errors(payload: HandoffPayload) -> List[str]:
    errors = []
    if not payload.session_title.strip():
        errors.append(
            "session_title is required because this run bumps the Current Session header"
        )
    if not payload.current_layer.strip():
        errors.append(
            "current_layer is required because this run bumps the Current Layer header"
        )
    return errors


_BASE = re.compile(r"[0-9a-f]{%d}" % BASE_HEX_DIGITS)


def _base_errors(payload: HandoffPayload, register, *, arc: Optional[str] = None) -> List[str]:
    """A base belongs on a block that REPLACES a region, and looks like one; under register schema 2
    every such block must carry one (AB-D18). ``register`` is the loaded ``Register`` — its
    ``.version`` is read, never guessed. ``arc``: the arc the handoff names (schema 2), which the fetch
    of an arc role's region needs (T-227 (d))."""
    errors = []
    for role, base in payload.bases.items():
        mode = register.get(role, {}).get("write_mode")
        if role not in register:
            continue  # "unknown role" is already reported — for a block; log-entry is always known
        if mode != "replace":
            errors.append(
                f"role '{role}' (mode={mode}) carries a base, but a base vouches for a region the "
                f"block replaces — remove it from the role header")
        elif not _BASE.fullmatch(base):
            errors.append(
                f"role '{role}': base {base!r} is not a {BASE_HEX_DIGITS}-digit lowercase hex hash — "
                f"copy it from the `base:` line `{_fetch_command(register, role, arc)}` prints")
    if register.version == 2:
        for role in payload.blocks:
            if register.get(role, {}).get("write_mode") == "replace" and role not in payload.bases:
                errors.append(
                    f"role '{role}' replaces a region, so its header must carry the base it was "
                    f"written against: run `{_fetch_command(register, role, arc)}` and write "
                    f"`## role: {role} base: <hash>`")
    return errors


def _fetch_command(register, role: str, arc: Optional[str]) -> str:
    """The fetch of ``role``'s region as it runs: with ``--arc <arc>`` for an arc role (T-227 (d))."""
    arc_role = arc is not None and register.get(role, {}).get("scope") == "arc"
    return f"st-resume --region {role}" + (f" --arc {arc}" if arc_role else "")


def _checkoff_errors(payload: HandoffPayload) -> List[str]:
    return [
        f"malformed checkoff id: {cid}"
        for cid in payload.checkoffs
        if not re.match(r"^[A-Za-z\d][A-Za-z\d.\-]*$", cid)
    ]
