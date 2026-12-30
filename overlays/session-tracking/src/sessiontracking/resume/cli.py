"""`st-resume [ARC]` — render the session-start summary from resume.yaml, for one arc when one is
named; or (`--region`) fetch one region with its base hash.

**An arc's summary (session-arcs step 2.1).** The step list is resume.yaml's, unchanged; what a step
reads follows the register's schema. Under schema 2 a role's file hangs off the TRACKING root, a
`scope: arc` role reads the named arc's file (and is skipped when no arc is named), and `log_next`
reads the newest session ENTRY — the arc's, or the one outside any arc. An arc whose folder is in
this checkout is read from the working tree (slice A); one that is not, from the ref that names
itself as its branch (slice B, ``arcref``) — said in the summary, or refused when no single ref does.
The summary opens with the arc and where this checkout stands to it (slice C, ``arcwhere``).

**Under an EXTERNAL tracking root (step 3.4)** no ref of the project holds an arc: whether one can is
ONE answer, ``arcs.keys.refs_hold_arcs(roots)``, asked once in ``_build_context`` — where the roots are
known — and carried to every reader: the arc's ref lookup (``arcref.arc_on_a_ref``) and, on the
``Context``, the two generated views (``arcviews``). The arcs and their entries are then read from the
store's folder alone; an arc that is not in it is refused, and no ref is read. A ``gitio.StoreError`` is
NOT among the refusals ``main`` words: it means a store path reached the project's adapter — a defect to
see, never an outcome.

**Whether the store can be used (step 3.2; the user's rulings of 2026-12-11).** Under an external root the
store is asked ONCE per command, before anything loads (``store.usable.store_finding`` — the chain the
writers refuse with). With no finding nothing changes. With one: when resume.yaml or the register fails to
LOAD, the finding's sentence is the refusal; a schema-1 register keeps its own refusal; a root inside
ANOTHER work tree (T-185) is refused; any other finding prints the summary, whole, under ONE ``!`` line
(``WARNING_LEAD_IN`` plus the sentence, folded onto that one line). ``--region`` refuses any finding, in the
handoff's order — a base handed out from that store is one no handoff could use — and says why a READER is
refused (T-175): ``REGION_LEAD_IN``, then the store's sentence, whether the register loaded or not
(``_as_a_fetch_says_it``); the summary's own refusals keep the plain sentence. A chain that cannot be asked —
it raises where the previous engine's loads answered — is read as NO finding (``_store_finding_for_a_reader``).

**A sync tool's conflicted copies (step 3.3; AB-D28).** Under schema 2, and with no store finding, the summary
opens with one ``!`` line for the copies a handoff from here would refuse — ``WARNING_LEAD_IN``, then the
handoff's own sentence — and one for the others. Where git cannot say what it tracks (no repository) it prints
without those lines. ``--region`` refuses a copy of the fetched role's own file
(``region.fetch_region``).

**Two registers (T-171; AB-D33 (1)).** Where the lookup took ``.tracking/`` and ``.claude/`` holds a register too,
the summary's FIRST line says so (``_unread_register_lines``), before the store's and the copies' lines; ``--region``
does not (the user's ruling). The config messages name the register loaded and the resume.yaml read
(``steps.LoadedFiles``, carried on the ``Context`` from ``_render``; T-161).

**``--out`` (step 4.2; AB-D37 (2)).** The summary is a ``Summary`` of ``Section``s — the ``!`` lines, the arc's header,
then one per step of resume.yaml, as ``_render_all`` composes them; printed, they are what the command always printed.
``--out`` writes those very bytes to ``<root>/local/resume.md`` (``resume-<arc>.md`` for an arc) through ``fileio`` —
UTF-8 and LF on every platform — and prints the file's path, its size, each section's first and last line and its
title, then every ``!`` line the ENGINE made, whole — the unread register's, the store's and the copies', the arc's
header's, the generated views' (``EngineWarning``) — and never an author's line that starts with ``!``. ``--out`` beside
``--region`` is refused before anything is read.

**A project that is not tracked (AB-D37 (5)).** Before anything loads — the summary, ``--region`` and ``--out`` alike —
``roots.check_tracked`` refuses a project with no register where the lookup looks and no setting, in its one sentence;
``--registry`` naming the register to read is not that.
"""

import argparse
import datetime
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import List, Optional, Tuple

from sessiontracking.console import on_one_line, use_utf8_output
from sessiontracking import fileio
from sessiontracking.arc import ArcError, parse_arc
from sessiontracking.arcs.keys import arc_name_as_its_folder_spells, refs_hold_arcs
from sessiontracking.conflicts import (
    ConflictedCopy, CopiesUnknown, conflicted_copies, owners_a_handoff_uses, partition, refusal_sentence,
    warnings_of,
)
from sessiontracking.roots import (
    Roots, RootError, check_tracked, check_v1_register_fits, register_root, resolve_roots, unread_register_warnings,
    work_tree_top,
)
from sessiontracking.register import (
    RegistryError, arc_metadata_file, arc_sessions_folder, instantiate, load_register, shared_sessions_folder,
)
from sessiontracking.store.usable import StoreFinding, StoreUnusable, store_finding

from .arcref import ArcRefRefusal, arc_on_a_ref
from .arcwhere import where_lines
from .config import ResumeConfigError, load_resume_config
from .engine_warning import EngineWarning
from .region import FETCH_SCHEMAS, RegionFetchError, fetch_region
from .steps import Context, LoadedFiles, StepError, render


#: The register schemas the summary runs.
SUMMARY_SCHEMAS = (1, 2)
#: What a reader says before the sentence of whatever would stop a handoff — defined here alone; both lead-ins
#: below are built from it (T-175).
A_HANDOFF_WOULD_BE_REFUSED = "a handoff would be refused here — "
#: How a summary's first line says a handoff from here is refused: this, then the sentence of the store that
#: cannot be used (step 3.2) or of the conflicted copies (step 3.3).
WARNING_LEAD_IN = "! " + A_HANDOFF_WOULD_BE_REFUSED
#: How ``--region`` opens its refusal of a store a handoff would refuse: what was not done, then why.
REGION_LEAD_IN = "the region is not printed: " + A_HANDOFF_WOULD_BE_REFUSED


class ArcSummaryRefusal(Exception):
    """The summary cannot be made for the arc named; the message says what to change."""


def _project(args) -> Path:
    """The project (T-190): the top of the work tree ``--repo-root`` names, else of the one the command runs in
    (``roots.work_tree_top``) — the summary's and the fetch's one answer."""
    return work_tree_top(Path(args.repo_root) if args.repo_root else Path.cwd())


def _parse_args(argv):
    parser = argparse.ArgumentParser(prog="st-resume", description="Session-start summary")
    parser.add_argument("arc_name", nargs="?", metavar="ARC",
                        help="the tracking arc (its folder name) the summary is for; none: the project's")
    parser.add_argument("--repo-root")
    parser.add_argument("--registry", help="default: <tracking-root>/handoff/registry.yaml")
    parser.add_argument("--config", help="default: <tracking-root>/resume.yaml")
    parser.add_argument("--date", help="override the {date} substitution (testing)")
    parser.add_argument("--region", metavar="ROLE",
                        help="print ONE register role's region: a `base: <hash>` line, then its content")
    parser.add_argument("--arc", metavar="NAME",
                        help="the same as ARC; with --region, the arc an arc-scoped role is read from")
    parser.add_argument("--out", action="store_true",
                        help="write the summary to <tracking-root>/local/resume.md (resume-<arc>.md for an arc) and "
                             "print where each section of it is")
    return parser.parse_args(argv)


def _resolve_paths(args) -> tuple[Roots, Path]:
    roots = _tracked_roots(args)
    return roots, Path(args.config or roots.resume_config)


def _tracked_roots(args) -> Roots:
    """The project's roots (``resolve_roots``) — refused, before anything loads, when the project is not tracked
    (``roots.check_tracked``; AB-D37 (5)), unless ``--registry`` names the register to read. The setting it hands the
    check is the one these roots were resolved by: no process more."""
    roots = resolve_roots(_project(args))
    if not args.registry:
        check_tracked(roots.project, lambda: roots.source)
    return roots


def _resolve_registry(args, roots: Roots, config) -> Path:
    """Precedence: --registry > resume.yaml's `registry:` (relative to the PROJECT root — llm's
    points into the overlay source) > the default location under the tracking root."""
    if args.registry:
        return Path(args.registry)
    if config.registry:
        return roots.project / config.registry
    return roots.registry


def _arc_named(args):
    """The arc the command line names — positionally or with ``--arc`` — or ``None``."""
    if args.arc_name is not None and args.arc is not None and args.arc_name != args.arc:
        raise ArcSummaryRefusal(
            f"the command names two arcs: {args.arc_name!r} and --arc {args.arc!r}. Name one.")
    return args.arc_name if args.arc_name is not None else args.arc


def _build_context(args, roots: Roots, loaded: LoadedFiles, arc, *, finding: Optional[StoreFinding]) -> Context:
    """The summary's context; ``loaded`` — the register to load and the resume.yaml read — is carried on it for the
    config messages to name (T-161)."""
    date = args.date or datetime.date.today().isoformat()
    register = _fitting_register(roots, loaded.registry, schemas=SUMMARY_SCHEMAS, finding=finding)
    _refuse_another_work_trees_root(finding)
    if register.version == 1:
        if arc is not None:
            instantiate(register, arc)  # refuses: arcs need register schema 2
        return Context(roots.project, register, date, loaded_from=loaded)
    root = register_root(roots, register)
    arcs_on_refs = refs_hold_arcs(roots)  # THE one answer, asked ONCE, here where the roots are known
    if arc is None:
        return Context(roots.project, register, date, files_root=root, refs_hold_arcs=arcs_on_refs,
                       sessions=root / shared_sessions_folder(register), loaded_from=loaded)
    return _arc_context(roots, register, arc_name_as_its_folder_spells(roots, register, arc), date, root=root,
                        arcs_on_refs=arcs_on_refs, loaded=loaded)


def _arc_context(roots: Roots, register, arc: str, date: str, *, root: Path, arcs_on_refs: bool,
                 loaded: LoadedFiles) -> Context:
    """The summary's context for ``arc`` — named as its folder spells it (``keys.arc_name_as_its_folder_spells``;
    T-194, AB-D31 (4)), so its header and every line say the folder's name, in whatever letter case it was typed.
    ``root`` is the tracking root the register's files hang off; ``arcs_on_refs`` the summary's one answer."""
    own = instantiate(register, arc)  # the arc-name rules, before any path is joined
    arc_file = root / arc_metadata_file(register, arc)
    meta, on_ref = _arc_record(roots.project, arc_file, arc, refs_hold_arcs=arcs_on_refs)
    ctx = Context(roots.project, own, date, files_root=root, arc=arc, refs_hold_arcs=arcs_on_refs,
                  sessions=root / arc_sessions_folder(register, arc), arc_on_ref=on_ref, loaded_from=loaded)
    ctx.header = where_lines(roots.project, arc, meta)
    ctx.loaded_register = register
    return ctx


def _arc_record(project: Path, arc_file: Path, arc: str, *, refs_hold_arcs: bool):
    """``(the arc's record, the ref it was read from)`` — the ref is ``None`` when the tracking root's
    folder holds the arc. One the folder lacks is looked for on a ref only where a ref can hold an arc
    (``arcref.arc_on_a_ref``): under an external root it is refused there, and no ref is read."""
    on_ref = None
    if arc_file.is_file():
        meta = _record(fileio.read_text, arc_file, str(arc_file), arc)
    else:
        on_ref = arc_on_a_ref(project, arc_file, arc, refs_hold_arcs=refs_hold_arcs)
        meta = _record(on_ref.read, arc_file, on_ref.name(arc_file), arc)
    return meta, on_ref


def _record(read, arc_file: Path, shown: str, arc: str):
    """The arc's record, read with ``read`` (the working tree's reader, or a ref's)."""
    try:
        return parse_arc(read(arc_file), source=shown)
    except (ArcError, UnicodeDecodeError) as exc:
        raise ArcSummaryRefusal(f"arc {arc!r}: its record cannot be read — {exc}") from exc


@dataclass(frozen=True)
class Section:
    """One part of the summary, as ``_render_all`` composes it: what ``--out``'s answer calls it, and its lines as
    printed (none when the part is empty) — a ``!`` line the engine made among them is an ``EngineWarning``."""
    title: str
    lines: Tuple[str, ...]


@dataclass(frozen=True)
class Summary:
    """One command's summary: its sections in order, and the roots and the arc (as its folder spells it, or ``None``)
    it was made for — what ``--out`` needs to know where to write it."""
    roots: Roots
    arc: Optional[str]
    sections: Tuple[Section, ...]

    @property
    def text(self) -> str:
        """What ``st-resume`` prints: every section's lines joined with LF, and one LF after the last."""
        return "\n".join(line for section in self.sections for line in section.lines) + "\n"


#: What ``--out``'s answer calls the two parts of the summary that are no step of resume.yaml.
WARNING_SECTION, HEADER_SECTION = "(the ! lines)", "(the arc, and where this checkout stands)"


def _render_all(config, ctx: Context, *, warning: list) -> Tuple[Section, ...]:
    """The summary's sections — ``warning`` (``_unread_register_lines``, ``_warning_lines``, ``_copy_lines``) FIRST,
    then the arc's header, then one per step of resume.yaml (``render``)."""
    lines = list(ctx.header)
    if ctx.arc_on_ref is not None:
        lines.append(f"(arc {ctx.arc!r} is not in this checkout: read from {ctx.arc_on_ref.ref}, as that ref "
                     f"is — nothing was fetched)")
    steps = tuple(_step_section(step, render(step, ctx)) for step in config.steps)
    return (Section(WARNING_SECTION, tuple(warning)), Section(HEADER_SECTION, tuple(lines)), *steps)


def _step_section(step, lines: List[str]) -> Section:
    """A step's section, titled by the heading it printed — else by its kind, and its role when it names one."""
    if step.title and lines[:1] == [step.title]:
        return Section(step.title, tuple(lines))
    return Section(f"({step.kind} {step.role})" if step.role else f"({step.kind})", tuple(lines))


# ---- whether the store can be used (step 3.2): ONE finding per command, read here ----------------------

def _refuse_with(finding: Optional[StoreFinding]) -> None:
    """Refuse — ``StoreUnusable``, in the finding's sentence — when there is a finding."""
    if finding is not None:
        raise StoreUnusable(finding.reason)


def _load_resume_config(config_path: Path, *, finding: Optional[StoreFinding]):
    """resume.yaml. When it cannot be loaded and the store has a finding, THAT is the refusal — a stale
    pointer says so, not "File not found: …/resume.yaml" (as ``st-handoff`` and ``st-arc`` with their
    register). Any failed load, not only a missing file: the user's ruling of 2026-12-11 (AB-D27 (a))."""
    try:
        return load_resume_config(config_path)
    except ResumeConfigError:
        _refuse_with(finding)
        raise


def _load_register(registry_path: Path, *, schemas: tuple, finding: Optional[StoreFinding]):
    """The register — a load that fails under a finding is refused in its sentence (``_load_resume_config``)."""
    try:
        return load_register(registry_path, schemas=schemas, whole_roles=True)
    except RegistryError:
        _refuse_with(finding)
        raise


def _fitting_register(roots: Roots, registry_path: Path, *, schemas: tuple, finding: Optional[StoreFinding]):
    """The register (``_load_register``), fitted to the root: a schema-1 register keeps its own refusal of
    any root but the default, whatever the store is (``check_v1_register_fits``)."""
    register = _load_register(registry_path, schemas=schemas, finding=finding)
    check_v1_register_fits(roots, register)
    return register


def _refuse_another_work_trees_root(finding: Optional[StoreFinding]) -> None:
    """T-185: a root inside ANOTHER work tree is that checkout's in-repo root — its files are that
    checkout's, so the summary is refused, not printed over them."""
    if finding is not None and finding.in_another_work_tree:
        raise StoreUnusable(finding.reason)


def _warning_lines(finding: Optional[StoreFinding]) -> list:
    """The ``!`` line a summary prints over a store a handoff would refuse — ONE line, the reason folded onto it
    (``console.on_one_line``); none without a finding."""
    return [] if finding is None else [EngineWarning(WARNING_LEAD_IN + on_one_line(finding.reason))]


def _copy_lines(ctx: Context, finding: Optional[StoreFinding]) -> list:
    """The ``!`` lines of the conflicted copies (step 3.3): one for those a handoff from here — for the arc the
    summary names, or none — would be refused for, one for the others. Under a finding a handoff is refused
    already: nothing is asked. (Under schema 1 there is no copy: ``conflicts`` says so.)"""
    if finding is not None:
        return []
    copies = _copies_for_a_reader(ctx)
    owners = owners_a_handoff_uses(ctx.arc, copies, ctx.files_root, ctx.loaded_register)
    refusing, others = partition(copies, owners=owners)
    said = [WARNING_LEAD_IN + refusal_sentence(refusing)] if refusing else []
    return [EngineWarning(on_one_line(line))
            for line in [*said, *(f"! {warning}" for warning in warnings_of(others))]]


def _copies_for_a_reader(ctx: Context) -> List[ConflictedCopy]:
    """The conflicted copies, as a command that only READS takes them: none where git cannot say whether one is
    tracked — the tracking root in no repository, above all. The summary then prints as before."""
    try:
        return conflicted_copies(ctx.files_root, ctx.loaded_register)
    except CopiesUnknown:
        return []


def _store_finding_for_a_reader(roots: Roots) -> Optional[StoreFinding]:
    """The store's finding (``store_finding``) as a command that only READS takes it: ``None`` when the chain
    itself cannot be asked — it raises ``OSError`` (a root that can be searched but not listed), ``RuntimeError``
    (a symlink loop, from ``Path.resolve``) or ``UnicodeDecodeError`` (a branch name that is not UTF-8). The
    reader then goes on as before step 3.2, with no finding: its loads say what is wrong, or the summary prints —
    asking first makes no ending worse (contract 7.1). Nothing else is caught: a ``gitio.StoreError`` stays
    visible. The writers ask the same chain and crash there, on both engines: their answer is T-191's."""
    try:
        return store_finding(roots)
    except (OSError, RuntimeError, UnicodeDecodeError):
        return None


def _refuse_a_fetch_under(finding: Optional[StoreFinding], *, roots: Roots, registry_path: Path) -> None:
    """``--region`` under a finding, in the handoff's order: the register loads (a failed load is refused in
    the finding's sentence), a schema-1 register keeps its own refusal, then ANY finding refuses. Nothing is
    fetched, not even the ``base:`` line. Both refusals the finding makes are worded for a fetch
    (``_as_a_fetch_says_it``)."""
    if finding is not None:
        said = _as_a_fetch_says_it(finding)
        _fitting_register(roots, registry_path, schemas=FETCH_SCHEMAS, finding=said)
        raise StoreUnusable(said.reason)


def _as_a_fetch_says_it(finding: StoreFinding) -> StoreFinding:
    """``finding`` with its sentence as ``--region`` refuses with it: ``REGION_LEAD_IN`` — the region is not
    printed, a handoff would be refused here — then the store's own sentence. The store's sentence alone speaks of
    commits, and tells a command that only reads nothing about why IT stopped."""
    return replace(finding, reason=REGION_LEAD_IN + finding.reason)


def _fetch(args) -> str:
    """`--region`: the handoff's register (`--registry`, else the tracking root's) — never
    resume.yaml's `registry:`, or the base handed out here could be one the handoff cannot reproduce.
    The command line is read before the store refuses anything (as before step 3.2: two arcs named say so)."""
    roots = _tracked_roots(args)
    registry_path = Path(args.registry) if args.registry else roots.registry
    arc = _arc_named(args)
    _refuse_a_fetch_under(_store_finding_for_a_reader(roots), roots=roots, registry_path=registry_path)
    return fetch_region(roots, registry_path, args.region, arc).render()


def _render(args) -> Summary:
    roots, config_path = _resolve_paths(args)
    finding = _store_finding_for_a_reader(roots)  # ONCE per command, before anything loads (step 3.2)
    config = _load_resume_config(config_path, finding=finding)
    registry_path = _resolve_registry(args, roots, config)
    loaded = LoadedFiles(registry_path, config_path)
    ctx = _build_context(args, roots, loaded, _arc_named(args), finding=finding)
    unread = _unread_register_lines(roots, ctx.loaded_register)
    warning = [*unread, *_warning_lines(finding), *_copy_lines(ctx, finding)]
    return Summary(roots, ctx.arc, _render_all(config, ctx, warning=warning))


# ---- `--out` (step 4.2; AB-D37 (2)): the summary in a file, and where each part of it is --------------------

#: ``--out`` beside ``--region``: refused before anything is read.
OUT_WITH_REGION = "--out writes the summary to a file and --region prints one region: give one of them"


class OutRefusal(Exception):
    """``--out`` cannot do what the command line asks; the message says why."""


def _out_file(summary: Summary) -> Path:
    """Where ``--out`` writes ``summary``: ``<root>/local/resume.md``, ``resume-<arc>.md`` for an arc."""
    return summary.roots.local / ("resume.md" if summary.arc is None else f"resume-{summary.arc}.md")


def _written_out(summary: Summary) -> str:
    """``--out``: ``summary`` written to its file — the very text the command prints without ``--out``, UTF-8 with LF
    line ends on every platform (``fileio``), ``local/`` made when missing (never the tracking root itself) — and the
    answer (``_out_answer``). A file that cannot be written is refused (``OutRefusal``), naming it."""
    path = _out_file(summary)
    try:
        path.parent.mkdir(exist_ok=True)
        fileio.write_text(path, summary.text)
    except OSError as error:
        raise OutRefusal(f"the summary could not be written to {path}: {error.strerror or error}") from error
    return _out_answer(path, summary)


def _out_answer(path: Path, summary: Summary) -> str:
    """The file's path; its size in bytes and characters and its line count; each section's lines in the file and
    its title; then the ``!`` lines the engine made, in the summary's order, repeated whole (``EngineWarning``;
    C11: a region's line that starts with ``!`` is the author's text)."""
    text = summary.text
    size = f"{len(text.encode(fileio.ENCODING))} bytes, {len(text)} characters, {text.count(chr(10))} lines"
    marked = [line for section in summary.sections for line in section.lines if isinstance(line, EngineWarning)]
    rows = ["sections (their first and last line in the file, then the title):", *_section_rows(summary.sections)]
    return "\n".join([str(path), size, *rows, *marked]) + "\n"


def _section_rows(sections: Tuple[Section, ...]) -> List[str]:
    """``first-last title`` for each section that holds a line, numbered as the file's lines are (from 1)."""
    rows, first = [], 1
    for section in sections:
        count = sum(1 + line.count("\n") for line in section.lines)
        if count:
            rows.append(f"{first}-{first + count - 1} {section.title}")
        first += count
    return rows


def _answer(args) -> str:
    """What the command prints: one region (``--region``), the summary, or where ``--out`` wrote it."""
    if args.out and args.region is not None:
        raise OutRefusal(OUT_WITH_REGION)
    if args.region is not None:
        return _fetch(args)
    summary = _render(args)
    return _written_out(summary) if args.out else summary.text


def _unread_register_lines(roots: Roots, register) -> list:
    """The ``!`` line of a register this checkout holds and does not read (``roots.unread_register_warnings``;
    AB-D33 (1)) — the summary's first; none when there is no such register."""
    return [EngineWarning(f"! {warning}") for warning in unread_register_warnings(roots, register)]


def main(argv=None) -> int:
    use_utf8_output()
    args = _parse_args(argv)
    try:
        # write, not print: after its first line a fetch is the region byte for byte.
        sys.stdout.write(_answer(args))
    except (RegistryError, ResumeConfigError, StepError, RootError, RegionFetchError, ArcSummaryRefusal,
            ArcRefRefusal, OutRefusal) as e:
        print(f"st-resume: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
