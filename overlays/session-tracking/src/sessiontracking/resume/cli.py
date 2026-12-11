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
"""

import argparse
import datetime
import subprocess
import sys
from pathlib import Path

from sessiontracking.console import use_utf8_output
from sessiontracking import fileio
from sessiontracking.arc import ArcError, parse_arc
from sessiontracking.arcs.keys import refs_hold_arcs
from sessiontracking.roots import Roots, RootError, check_v1_register_fits, register_root, resolve_roots
from sessiontracking.register import (
    RegistryError, arc_metadata_file, arc_sessions_folder, instantiate, load_register, shared_sessions_folder,
)

from .arcref import ArcRefRefusal, arc_on_a_ref
from .arcwhere import where_lines
from .config import ResumeConfigError, load_resume_config
from .region import RegionFetchError, fetch_region
from .steps import Context, StepError, render


#: The register schemas the summary runs.
SUMMARY_SCHEMAS = (1, 2)


class ArcSummaryRefusal(Exception):
    """The summary cannot be made for the arc named; the message says what to change."""


def _default_repo_root() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, encoding="utf-8", check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return str(Path.cwd())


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
    return parser.parse_args(argv)


def _resolve_paths(args) -> tuple[Roots, Path]:
    roots = resolve_roots(Path(args.repo_root or _default_repo_root()))
    return roots, Path(args.config or roots.resume_config)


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


def _build_context(args, roots: Roots, registry_path: Path, arc) -> Context:
    date = args.date or datetime.date.today().isoformat()
    register = load_register(registry_path, schemas=SUMMARY_SCHEMAS)
    check_v1_register_fits(roots, register)
    if register.version == 1:
        if arc is not None:
            instantiate(register, arc)  # refuses: arcs need register schema 2
        return Context(roots.project, register, date)
    root = register_root(roots, register)
    arcs_on_refs = refs_hold_arcs(roots)  # THE one answer, asked ONCE, here where the roots are known
    if arc is None:
        return Context(roots.project, register, date, files_root=root, refs_hold_arcs=arcs_on_refs,
                       sessions=root / shared_sessions_folder(register))
    own = instantiate(register, arc)  # the arc-name rules, before any path is joined
    arc_file = root / arc_metadata_file(register, arc)
    meta, on_ref = _arc_record(roots.project, arc_file, arc, refs_hold_arcs=arcs_on_refs)
    ctx = Context(roots.project, own, date, files_root=root, arc=arc, refs_hold_arcs=arcs_on_refs,
                  sessions=root / arc_sessions_folder(register, arc), arc_on_ref=on_ref)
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


def _render_all(config, ctx: Context) -> str:
    lines = list(ctx.header)
    if ctx.arc_on_ref is not None:
        lines.append(f"(arc {ctx.arc!r} is not in this checkout: read from {ctx.arc_on_ref.ref}, as that ref "
                     f"is — nothing was fetched)")
    for step in config.steps:
        lines.extend(render(step, ctx))
    return "\n".join(lines)


def _fetch(args) -> str:
    """`--region`: the handoff's register (`--registry`, else the tracking root's) — never
    resume.yaml's `registry:`, or the base handed out here could be one the handoff cannot reproduce."""
    roots = resolve_roots(Path(args.repo_root or _default_repo_root()))
    registry_path = Path(args.registry) if args.registry else roots.registry
    return fetch_region(roots, registry_path, args.region, _arc_named(args)).render()


def _render(args) -> str:
    roots, config_path = _resolve_paths(args)
    config = load_resume_config(config_path)
    registry_path = _resolve_registry(args, roots, config)
    return _render_all(config, _build_context(args, roots, registry_path, _arc_named(args))) + "\n"


def main(argv=None) -> int:
    use_utf8_output()
    args = _parse_args(argv)
    try:
        # write, not print: after its first line a fetch is the region byte for byte.
        sys.stdout.write(_fetch(args) if args.region is not None else _render(args))
    except (RegistryError, ResumeConfigError, StepError, RootError, RegionFetchError, ArcSummaryRefusal,
            ArcRefRefusal) as e:
        print(f"st-resume: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
