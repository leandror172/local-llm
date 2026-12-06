"""`st-resume` — render the session-start summary from resume.yaml, or (`--region`) fetch one
region with its base hash."""

import argparse
import datetime
import subprocess
import sys
from pathlib import Path

from sessiontracking.console import use_utf8_output
from sessiontracking.roots import Roots, RootError, check_v1_register_fits, resolve_roots
from sessiontracking.register import RegistryError, load_register

from .config import ResumeConfigError, load_resume_config
from .region import RegionFetchError, fetch_region
from .steps import Context, StepError, render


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
    parser.add_argument("--repo-root")
    parser.add_argument("--registry", help="default: <tracking-root>/handoff/registry.yaml")
    parser.add_argument("--config", help="default: <tracking-root>/resume.yaml")
    parser.add_argument("--date", help="override the {date} substitution (testing)")
    parser.add_argument("--region", metavar="ROLE",
                        help="print ONE register role's region: a `base: <hash>` line, then its content")
    parser.add_argument("--arc", metavar="NAME",
                        help="with --region: the tracking arc (its folder name) an arc-scoped role is read from")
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


def _build_context(args, roots: Roots, registry_path: Path) -> Context:
    date = args.date or datetime.date.today().isoformat()
    register = load_register(registry_path)  # schema 1 only: the render path learns 2 at step 2.1
    check_v1_register_fits(roots, register)
    return Context(roots.project, register, date)


def _render_all(config, ctx: Context) -> str:
    lines = []
    for step in config.steps:
        lines.extend(render(step, ctx))
    return "\n".join(lines)


def _fetch(args) -> str:
    """`--region`: the handoff's register (`--registry`, else the tracking root's) — never
    resume.yaml's `registry:`, or the base handed out here could be one the handoff cannot reproduce."""
    roots = resolve_roots(Path(args.repo_root or _default_repo_root()))
    registry_path = Path(args.registry) if args.registry else roots.registry
    return fetch_region(roots, registry_path, args.region, args.arc).render()


def _render(args) -> str:
    roots, config_path = _resolve_paths(args)
    config = load_resume_config(config_path)
    registry_path = _resolve_registry(args, roots, config)
    return _render_all(config, _build_context(args, roots, registry_path)) + "\n"


def main(argv=None) -> int:
    use_utf8_output()
    args = _parse_args(argv)
    try:
        if args.arc is not None and args.region is None:
            raise RegionFetchError(
                "--arc needs --region: the session summary is not arc-aware yet, and would print "
                "the whole project's as if it were the arc's")
        # write, not print: after its first line a fetch is the region byte for byte.
        sys.stdout.write(_fetch(args) if args.region is not None else _render(args))
    except (RegistryError, ResumeConfigError, StepError, RootError, RegionFetchError) as e:
        print(f"st-resume: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
