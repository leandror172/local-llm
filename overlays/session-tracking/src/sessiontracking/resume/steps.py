"""Render one step of a resume.yaml into output lines.

Every step is (produce raw text) → (present it). `present()` holds all the shared
presentation rules — filters, head, fallback, title suppression, trailing blank — so a
new step kind only has to say how it produces text.

Note the distinction between *empty* and *absent*, which the options encode separately:
a step that yields no lines still prints its title and fallback (it ran, and found
nothing), unless `omit_if_empty` says the whole section should disappear.
"""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple, Union

from sessiontracking import fileio
from sessiontracking.entry import EntryError, number_of, parse_entry
from sessiontracking.gitenv import git_environment
from sessiontracking.roots import relative_parts
from sessiontracking.register import LocatorError, locate
from sessiontracking.register.locator import REF_PREFIX

from .config import Step
from .counts import COUNT, fill_line, open_task_count, ref_keys_in
from .engine_warning import EngineWarning

#: What a step's producer gives: a text — or a generated view's own lines, a ``!`` line it made marked among them.
Produced = Union[str, List[str]]


class StepError(Exception):
    """Raised when a step cannot produce its content."""


def _lines_of(raw: Produced) -> List[str]:
    """``raw`` as the lines it prints as. A view's lines are joined and split as any text is, and a line the engine
    marked (``EngineWarning``) is marked again where its first line prints — so ``--out`` can repeat it."""
    if isinstance(raw, str):
        return raw.rstrip("\n").splitlines()
    marked = _where_the_warnings_print(raw)
    return [EngineWarning(line) if at in marked else line for at, line in enumerate(_lines_of("\n".join(raw)))]


def _where_the_warnings_print(lines: Sequence[str]) -> Set[int]:
    """Among the lines the joined ``lines`` print as, the place of each ``EngineWarning``'s first (from 0): a line
    above it that holds a line break prints as several."""
    return {len("".join(f"{above}\n" for above in lines[:at]).splitlines())
            for at, line in enumerate(lines) if isinstance(line, EngineWarning)}


def _content_lines(step: Step, raw: Produced) -> List[str]:
    """The step's lines after filtering and truncation.

    rstrip first: `"\\n".splitlines()` is `[""]` — one blank line, a NON-empty list — so a
    whitespace-only producer would defeat `omit_if_empty` and leave a ghost section.
    Interior blank lines are preserved; only trailing ones are shed.
    """
    kept = [
        line for line in _lines_of(raw)
        if not any(re.search(pattern, line) for pattern in step.filters)
    ]
    return kept if step.head is None else kept[: step.head]


def _title_lines(step: Step, has_content: bool) -> List[str]:
    """The heading, if this step shows one in this state."""
    if not step.title:
        return []
    return [step.title] if has_content or step.title_on_empty else []


def _body_lines(step: Step, content: List[str]) -> List[str]:
    """The content, or the fallback. `fallback: ""` is a value, not an absence."""
    if content:
        return content
    return [step.fallback] if step.fallback is not None else []


def _with_trailing_blank(step: Step, lines: List[str]) -> List[str]:
    return lines + [""] if step.trailing_blank else lines


def present(step: Step, raw: Produced) -> List[str]:
    """Apply the shared presentation rules to a step's raw text.

    Returns [] only when the step is omitted (`omit_if_empty` and nothing to show);
    an omitted step gets no trailing blank either.
    """
    content = _content_lines(step, raw)
    if not content and step.omit_if_empty:
        return []
    rendered = _title_lines(step, bool(content)) + _body_lines(step, content)
    return _with_trailing_blank(step, rendered)


# ── producers: each returns the step's raw text, a view its lines ───────────────────────────────


def _produce_text(step: Step, ctx: "Context") -> str:
    return "\n".join(line.format(date=ctx.date) for line in step.lines)


def _produce_region(step: Step, ctx: "Context") -> str:
    """Resolve a register role (preferred) or a raw ref key.

    A role goes through the SAME `locate()` the handoff writes with, so read and write
    can never disagree about where the region begins.
    """
    if not step.role:
        return ctx.ref_lookup(step.ref_key)
    return _role_interior(ctx, step.role, _require_role(ctx, step.role))


def _role_interior(ctx: "Context", name: str, role: Dict[str, Any]) -> str:
    """The interior of the region ``role`` (named ``name``) locates — THE one reader of a role's region,
    for a `region` step and for `log_next`'s arc Next alike: an arc's role from the arc's ref when the
    arc is read from one, everything else from the working tree. "" when the block is absent; a missing
    file is a wrong path in the register."""
    _refuse_a_checklist(ctx, name, role)
    target = ctx.files_root / role["file"]
    if ctx.arc_on_ref is not None and role.get("scope") == "arc":
        text = ctx.arc_on_ref.read(target)
        if text is None:
            raise StepError(f"role {name!r} points at a file {ctx.arc_on_ref.ref} does not hold: "
                            f"{ctx.arc_on_ref.name(target).partition(':')[2]}")
        return _interior_of(role, text)
    if not target.exists():
        raise StepError(f"role {name!r} points at missing file: {target}")
    return _region_interior(role, target)


def _refuse_a_checklist(ctx: "Context", name: str, role: Dict[str, Any]) -> None:
    """A checklist is the task lines of a whole file: it has no region to print (T-284)."""
    if role["locator"]["type"] == "checklist":
        register, resume_config = config_files_named(ctx)
        raise StepError(f"resume step names role {name!r}, whose locator in {register} is a checklist: it marks task "
                        f"lines and holds no text to print. In {resume_config}, count them with `kind: open_tasks` and its "
                        f"`line:`, or name a role with a ref_block locator.")


def _require_role(ctx: "Context", name: str) -> Dict[str, Any]:
    """A step naming a role this repo's register lacks is a CONFIG error — say so loudly,
    with the fix. (An absent *block* inside a present file is not; see _region_interior.)"""
    role = ctx.register.get(name)
    if role is None:
        register, resume_config = config_files_named(ctx)
        scope = "    scope: shared\n" if getattr(ctx.register, "version", 1) == 2 else ""
        raise StepError(
            f"resume step names register role {name!r}, which this repo's register does "
            f"not define. Either add it to {register}:\n"
            f"  {name}:\n"
            f"{scope}"
            f"    file: <path-to-the-file-holding-the-block>\n"
            f"    locator: {{type: ref_block, key: {name}}}\n"
            f"    write_mode: nomodel\n"
            f"    used_by: [read]\n"
            f"...or drop the step from {resume_config} if this repo has no such block."
        )
    return role


#: What the config messages name when the ``Context`` was built without the files it loaded (three older test
#: helpers build one so): the default root's, as every message did before T-171.
UNNAMED_REGISTER, UNNAMED_RESUME_CONFIG = ".claude/handoff/registry.yaml", ".claude/resume.yaml"


@dataclass(frozen=True)
class LoadedFiles:
    """The register a summary LOADED and the resume.yaml it READ — as ``cli`` resolved them, ``--registry``,
    ``--config`` and resume.yaml's ``registry:`` included — which the config messages name (T-161)."""
    registry: Path
    resume_config: Path


def config_files_named(ctx: "Context") -> Tuple[str, str]:
    """``(the register, the resume.yaml)`` as a config message names them: the files ``ctx.loaded_from`` holds, each
    relative to the project when it lies inside it (``as_the_project_names``), else absolute — or, for a context
    built without them, the default root's (``UNNAMED_REGISTER``, ``UNNAMED_RESUME_CONFIG``)."""
    if ctx.loaded_from is None:
        return UNNAMED_REGISTER, UNNAMED_RESUME_CONFIG
    loaded, project = ctx.loaded_from, ctx.repo_root
    return as_the_project_names(loaded.registry, project), as_the_project_names(loaded.resume_config, project)


def as_the_project_names(path: Path, project: Path) -> str:
    """``path`` relative to ``project``, its parts joined by ``/`` on every system, when it lies inside it by
    identity (``roots.relative_parts``); else ``path`` made absolute."""
    parts = relative_parts(path, project)
    return str(Path(path).absolute()) if parts is None else "/".join(parts)


def _region_interior(role: Dict[str, Any], target: Path) -> str:
    """The block's interior, or "" when the block is absent.

    An absent block is not an error: the old bash `ref-lookup.sh … || true` printed the
    step's fallback, and a repo may simply not have written that block yet. A missing
    *file* is different — that is a wrong path in the register.
    """
    return _interior_of(role, fileio.read_text(target))


def _interior_of(role: Dict[str, Any], text: str) -> str:
    try:
        return locate(role, text).interior
    except LocatorError:
        return ""


def _produce_log_next(step: Step, ctx: "Context") -> str:
    """The `### Next` block of the NEWEST session-log entry.

    A fixed kind, not a `run: awk …`, because the overlay owns session-log.md's
    structure and has already changed it once (latest-only + slugged archive).

    Under register schema 2 there is no session log: see ``_next_from_the_entries``.
    """
    if ctx.sessions is not None:
        return _next_from_the_entries(step, ctx)
    role = ctx.register.get(step.role or "log-entry")
    if role is None:
        raise StepError("log_next needs a register role naming the session log file")
    log = ctx.repo_root / role["file"]
    if not log.exists():
        return ""
    return _extract_next_section(fileio.read_text(log))


def _newest_entry_lines(text: str) -> List[str]:
    """From the newest `## <date>` entry heading to end of file."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("## 20"):
            return lines[i:]
    return []


def _next_block_lines(entry: List[str]) -> List[str]:
    """The entry's `### Next` heading and body, up to the next horizontal rule."""
    for i, line in enumerate(entry):
        if line.startswith("### Next"):
            break
    else:
        return []
    body = []
    for line in entry[i + 1:]:
        if line.startswith("---"):
            break
        body.append(line)
    return [entry[i]] + body


def _extract_next_section(text: str) -> str:
    """The newest entry's heading, then its `### Next` block.

    The heading is included — it tells you *which* session's Next you are reading.
    Lines between the heading and `### Next` are skipped.
    """
    entry = _newest_entry_lines(text)
    if not entry:
        return ""
    return "\n".join([entry[0]] + _next_block_lines(entry))


def _next_from_the_entries(step: Step, ctx: "Context") -> str:
    """`log_next` under register schema 2, where sessions are ENTRIES (step 2.1) and an arc keeps its
    Next in a region of its context file, never in its entry (AB-D19; ruled by the user 2026-12-09).

    The step's ``role:``, when it has one, must be a ``scope: arc`` role — checked first, arc named or
    not, so a schema-1 ``role: log-entry`` carried over fails loudly instead of dropping the Next.
    With no arc named: the newest no-arc entry's heading and its own ``### Next``; the role is not read.
    For an arc: the newest entry's heading, then that role's region as the arc's Next — or, with no
    ``role:``, one line saying the arc's Next is not shown and what to add."""
    next_role = _require_an_arc_next_role(ctx, step.role) if step.role else None
    newest = _newest_entry(ctx.sessions, ctx.arc_on_ref)
    if ctx.arc is None:
        return "" if newest is None else "\n".join([newest.heading, *newest.own_next])
    heading = None if newest is None else newest.heading
    if next_role is None:
        return "\n".join([*([heading] if heading is not None else []), _next_not_shown(ctx)])
    return arc_next_section(heading, _role_interior(ctx, step.role, next_role).splitlines())


def arc_next_section(heading: Optional[str], next_lines: Sequence[str]) -> str:
    """The text a `log_next` step shows for an arc: ``heading`` — the newest entry's heading line, or
    the line saying it cannot be read; ``None`` when the arc has no entry yet — then a ``### Next``
    line and ``next_lines``, the lines of the arc's Next region, as written but with trailing blank
    lines shed. A region with no line holding anything but whitespace has NO content: then there is no
    ``### Next`` line at all, and with no heading either the text is "" (the step's fallback). Lines
    are joined with ``\\n``, with no newline at the end; ``next_lines`` is not modified."""
    trimmed_lines = list(next_lines)
    while trimmed_lines and not trimmed_lines[-1].strip():
        trimmed_lines.pop()

    output_lines = []
    if heading is not None:
        output_lines.append(heading)
    if trimmed_lines:
        output_lines.append("### Next")
        output_lines.extend(trimmed_lines)

    return "\n".join(output_lines)


@dataclass(frozen=True)
class _NewestEntry:
    """The newest entry of a sessions folder, as `log_next` shows it."""

    #: Its heading line — or, when it cannot be read, the line saying so.
    heading: str
    #: Its own ``### Next`` section's lines; () when it has none or cannot be read.
    own_next: Tuple[str, ...]


def _newest_entry(sessions: Path, on_ref=None) -> Optional[_NewestEntry]:
    """The newest entry in ``sessions``; ``None`` when the folder holds no entry. Newest is by NUMBER:
    ``10-…`` is after ``9-…``. An entry that cannot be read is SAID, in its heading's place — resume
    displays, and one broken file must not take the summary down; an older entry is never shown as if
    it were the newest.

    With ``on_ref`` (``arcref.ArcOnRef``) the folder is the one that ref holds, not the working tree's."""
    names = on_ref.files_in(sessions) if on_ref is not None else _files_in(sessions)
    entries = [(number_of(name), name) for name in names if name.endswith(".md") and number_of(name)]
    if not entries:
        return None
    newest = sessions / max(entries)[1]
    shown = on_ref.name(newest) if on_ref is not None else str(newest)
    try:
        text = on_ref.read(newest) if on_ref is not None else fileio.read_text(newest)
        entry = parse_entry(text, source=shown)
    except (EntryError, UnicodeDecodeError) as exc:
        return _NewestEntry(f"(the newest entry, {shown}, cannot be read: {exc.__cause__ or exc})", ())
    heading = f"## {entry.written.date().isoformat()} - {entry.handle}: {entry.title}"
    return _NewestEntry(heading, tuple(_next_section(entry.body)))


#: Where an arc's Next is, said wherever a step cannot show it (AB-D19).
_AN_ARCS_NEXT_IS = "Under register schema 2 an arc keeps its Next in its context file, not in a session entry:"


def _require_an_arc_next_role(ctx: "Context", name: str) -> Dict[str, Any]:
    """The ``scope: arc`` role a `log_next` step names. Any other is a CONFIG error, said with the fix
    — as a `region` step naming an unknown role is (``_require_role``)."""
    role = ctx.register.get(name)
    if role is not None and role.get("scope") == "arc":
        return role
    what = ("which this repo's register does not define" if role is None
            else f"which is `scope: {role.get('scope')}`, not an arc's")
    raise StepError(
        f"resume step log_next names register role {name!r}, {what}. {_AN_ARCS_NEXT_IS} name the "
        f"`scope: arc` role that holds an arc's Next — {_arc_scoped_roles(ctx)}."
    )


def _next_not_shown(ctx: "Context") -> str:
    """The line a `log_next` step with no ``role:`` prints for an arc, in its Next's place."""
    return (f"(arc {ctx.arc!r} keeps its Next in its context file, and this log_next step names no role to "
            f"read it from: add `role:` naming the arc-scoped role that holds it — "
            f"{_arc_scoped_roles(ctx)})")


def _arc_scoped_roles(ctx: "Context") -> str:
    """The register's ``scope: arc`` roles, said for someone choosing one — or, with none, where to add one: the
    register that was loaded (``config_files_named``)."""
    names = sorted(name for name, role in ctx.register.items() if role.get("scope") == "arc")
    if not names:
        return f"this register has no arc-scoped role: add one to {config_files_named(ctx)[0]}"
    return f"this register's arc-scoped roles: {', '.join(names)}"


def _files_in(folder: Path) -> List[str]:
    return [path.name for path in folder.iterdir() if path.is_file()] if folder.is_dir() else []


def _next_section(body: str) -> List[str]:
    """An entry body's ``### Next`` heading and what is under it, up to the next section; trailing
    blank lines shed. [] when the entry has no such section."""
    lines = body.splitlines()
    if "### Next" not in lines:
        return []
    start = lines.index("### Next")
    section = [lines[start]]
    for line in lines[start + 1:]:
        if line.startswith("### "):
            break
        section.append(line)
    while section and not section[-1].strip():
        section.pop()
    return section


def _produce_git_log(step: Step, ctx: "Context") -> str:
    # Plain `git`, deliberately: `rtk git log` silently drops merge commits.
    return ctx.run_git("log", "--oneline", f"-{step.count or 5}")


def _produce_git_status(step: Step, ctx: "Context") -> str:
    return ctx.run_git("status", "-s")


def _produce_arcs(step: Step, ctx: "Context") -> Produced:
    """The open-arc list (step 2.2): every open arc on every ref, with its branch's state. Nothing
    under register schema 1, which has no arcs."""
    if getattr(ctx.register, "version", 1) != 2:
        return ""
    from .arcviews import open_arc_lines  # here, not at load: a schema-1 summary reads no arc module
    return open_arc_lines(ctx.repo_root, ctx.files_root / ctx.register.layout.arcs, ctx.memo,
                          refs_hold_arcs=ctx.refs_hold_arcs)


def _produce_recent_sessions(step: Step, ctx: "Context") -> Produced:
    """The newest ``count`` session entries across arcs (step 2.2), newest first. Nothing under
    register schema 1, whose sessions are one log."""
    if getattr(ctx.register, "version", 1) != 2:
        return ""
    from .arcviews import DEFAULT_RECENT, recent_session_lines
    return recent_session_lines(ctx.repo_root, ctx.files_root, ctx.loaded_register, step.count or DEFAULT_RECENT,
                                ctx.memo, refs_hold_arcs=ctx.refs_hold_arcs)


def _produce_open_tasks(step: Step, ctx: "Context") -> str:
    """The step's sentence, with the number of open task lines its role covers (step 2.3): the
    role's block for an append role, its whole file for a checkoff role. "" — so the fallback —
    when there is nothing to count IN: the block is absent, or the named arc has no task file.
    A block with nothing open is counted, and prints 0."""
    role = _require_role(ctx, step.role)
    named = _what_the_role_names(step, role)  # the two refusals, before any file is read
    covered = _task_text_covered_by(step.role, role, ctx)
    if covered is None:
        return ""
    return fill_line(step.line, {COUNT: open_task_count(covered), **named})


def _what_the_role_names(step: Step, role: Dict[str, Any]) -> Dict[str, str]:
    """What the role gives the sentence beside the count: its block key, when it has one."""
    located_as = role["locator"]["type"]
    if located_as == "ref_block":
        return {"key": role["locator"]["key"]}
    if located_as != "checklist":
        raise StepError(
            f"an open_tasks step counts the task lines of a block (`ref_block`) or of a whole file "
            f"(`checklist`); role {step.role!r} is located as a {located_as!r}. Name an append role or a "
            f"checkoff role."
        )
    if "{key}" in step.line:
        raise StepError(
            f"`{{key}}` is the key of a ref block; role {step.role!r} is located as a checklist and has none. "
            f"Name the file in the step's `line:` instead, or name the append role."
        )
    return {}


def _task_text_covered_by(name: str, role: Dict[str, Any], ctx: "Context") -> Optional[str]:
    """The text whose task lines the role covers; ``None`` when there is no such text."""
    text = _task_file_text(name, role, ctx)
    if text is None or role["locator"]["type"] == "checklist":
        return text
    try:
        return locate(role, text).interior
    except LocatorError:
        return None


def _task_file_text(name: str, role: Dict[str, Any], ctx: "Context") -> Optional[str]:
    """The role's file, read where a region step reads it — the arc's from its ref when the arc is
    not in the working tree. ``None`` when the NAMED ARC has no task file: it may have none (AB-D21
    (5)). A missing SHARED file is a wrong path in the register, as it is for a region."""
    target = ctx.files_root / role["file"]
    of_the_arc = role.get("scope") == "arc"
    if of_the_arc and ctx.arc_on_ref is not None:
        return ctx.arc_on_ref.read(target)
    if target.exists():
        return fileio.read_text(target)
    if of_the_arc:
        return None
    raise StepError(f"role {name!r} points at missing file: {target}")


def _produce_ref_keys(step: Step, ctx: "Context") -> str:
    """The step's sentence, with the number of ref blocks in the project's tracked markdown (step
    2.3). "" — so the fallback — where git cannot be asked."""
    keys = _tracked_ref_keys(ctx.repo_root)
    return "" if keys is None else fill_line(step.line, {COUNT: len(keys)})


def _tracked_ref_keys(repo_root: Path) -> Optional[Set[str]]:
    """The ref keys of the `.md` files git tracks, as the working tree has them; ``None`` with no
    repository, or no git. ONE ``git grep`` narrows to the lines holding a marker's opening; which
    of those lines is a block is ``ref_keys_in``'s to say — the grammar is in one place."""
    from sessiontracking.handoff.gitio import SubprocessGit  # the layering exception `arcref` describes (T-155)
    try:
        hits = SubprocessGit(repo_root).grep_tracked(f"<!-- {REF_PREFIX}:")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    keys: Set[str] = set()
    for path, _number, line in hits:
        if path.endswith(".md"):
            keys |= ref_keys_in(line)
    return keys


def _produce_run(step: Step, ctx: "Context") -> str:
    """The escape hatch. Executable config, at Makefile trust level."""
    return ctx.run_shell(step.command)


PRODUCERS: Dict[str, Callable[[Step, "Context"], Produced]] = {
    "text": _produce_text,
    "region": _produce_region,
    "log_next": _produce_log_next,
    "git_log": _produce_git_log,
    "git_status": _produce_git_status,
    "run": _produce_run,
    "arcs": _produce_arcs,
    "recent_sessions": _produce_recent_sessions,
    "open_tasks": _produce_open_tasks,
    "ref_keys": _produce_ref_keys,
}


class Context:
    """Everything a producer needs: repo root, the register, the date, a shell (``run:``), and git with none.

    Under register schema 2 (step 2.1) also: ``files_root`` — the TRACKING root, which a role's
    ``file:`` hangs off (schema 1: the project root, the default); ``arc`` — the arc the summary is
    for, or ``None``; ``sessions`` — the folder whose newest entry ``log_next`` reads (the arc's, or
    the one for sessions outside any arc). ``register`` is then that arc's own (``instantiate``).
    ``arc_on_ref`` (slice B; ``arcref.ArcOnRef``): set when the arc's folder is not in the working
    tree — its ``scope: arc`` regions and its entries are then read from that ref.
    ``refs_hold_arcs`` (step 3.4): whether a ref of the project can hold an arc — the answer
    ``arcs.keys.refs_hold_arcs`` gave for this summary's roots, asked ONCE where they are known
    (``cli._build_context``) and carried here for the two generated views. False under an external
    tracking root. The default is the in-repo answer, as ``files_root``'s is the in-repo root: a context
    built with neither is in-repo.
    ``loaded_from`` (T-171; ``LoadedFiles``): the register and the resume.yaml ``cli`` loaded, which the config
    messages name (``config_files_named``); ``None`` — a context built without them — names the default root's.
    """

    def __init__(self, repo_root: Path, register: Dict[str, Any], date: str, *,
                 files_root: Optional[Path] = None, arc: Optional[str] = None, sessions: Optional[Path] = None,
                 arc_on_ref=None, refs_hold_arcs: bool = True, loaded_from: Optional[LoadedFiles] = None):
        self.loaded_from = loaded_from
        self.repo_root = repo_root
        self.register = register
        self.date = date
        self.files_root = files_root or repo_root
        self.arc = arc
        self.sessions = sessions
        self.arc_on_ref = arc_on_ref
        self.refs_hold_arcs = refs_hold_arcs
        #: The register AS LOADED (step 2.2): what every arc's folders are found from. ``register``
        #: is one arc's own when an arc is named.
        self.loaded_register = register
        #: What one summary asks of git once and several steps read (step 2.2: the arcs on every ref).
        self.memo: Dict[str, Any] = {}
        #: Lines printed before the first step (slice C): which arc, and where this checkout stands.
        self.header: List[str] = []

    def run_shell(self, command: str) -> str:
        proc = subprocess.run(
            command, shell=True, cwd=self.repo_root,
            # UTF-8, not the platform default (ARC-D17); `replace` because a `run:` step is arbitrary
            # and resume only DISPLAYS it — one odd byte must not take the summary down.
            capture_output=True, encoding="utf-8", errors="replace", env=git_environment(),
        )
        return proc.stdout if proc.returncode == 0 else ""

    def run_git(self, *args: str) -> str:
        """``git <args>`` in the project, as an argument list with no shell — a path holding a space stays one
        argument (T-183). Its stdout; "" when git fails or cannot be started, so the step's fallback speaks."""
        try:
            proc = subprocess.run(["git", *args], cwd=self.repo_root, capture_output=True, encoding="utf-8",
                                  errors="replace", env=git_environment())
        except OSError:
            return ""
        return proc.stdout if proc.returncode == 0 else ""

    def ref_lookup(self, key: str) -> str:
        script = self.repo_root / ".claude" / "tools" / "ref-lookup.sh"
        if not script.exists():
            raise StepError(
                f"`ref_key: {key}` needs the ref-indexing overlay's ref-lookup.sh at "
                f"{script}. Prefer `role:` — it resolves through the register."
            )
        return self.run_shell(f"{script} {key}")


def _is_the_arc_list_in_an_arcs_summary(step: Step, ctx: Context) -> bool:
    """The open-arc list belongs to the summary that names no arc: an arc's summary is its own."""
    return step.kind == "arcs" and ctx.arc is not None


def _is_for_an_arc_not_named(step: Step, ctx: Context) -> bool:
    if step.kind not in ("region", "open_tasks") or not step.role or ctx.arc is not None:
        return False
    return (ctx.register.get(step.role) or {}).get("scope") == "arc"


def render(step: Step, ctx: Context) -> List[str]:
    """Produce a step's text, then present it. A step for an arc's role, when no arc is named, is
    skipped whole — no title, no fallback: there is no arc whose block could be missing."""
    if _is_for_an_arc_not_named(step, ctx) or _is_the_arc_list_in_an_arcs_summary(step, ctx):
        return []
    raw = PRODUCERS[step.kind](step, ctx)
    return present(step, raw)
