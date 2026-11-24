"""`st-resume` — render the session-start summary from resume.yaml."""

import argparse
import datetime
import subprocess
import sys
from pathlib import Path

from sessiontracking.console import use_utf8_output
from sessiontracking.roots import Roots, RootError, check_v1_register_fits, resolve_roots
from sessiontracking.register import RegistryError, load_register

from .config import ResumeConfigError, load_resume_config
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


def _build_context(args, repo_root: Path, registry_path: Path) -> Context:
    date = args.date or datetime.date.today().isoformat()
    return Context(repo_root, load_register(registry_path), date)


def _render_all(config, ctx: Context) -> str:
    lines = []
    for step in config.steps:
        lines.extend(render(step, ctx))
    return "\n".join(lines)


def main(argv=None) -> int:
    use_utf8_output()
    args = _parse_args(argv)
    try:
        roots, config_path = _resolve_paths(args)
        config = load_resume_config(config_path)
        registry_path = _resolve_registry(args, roots, config)
        ctx = _build_context(args, roots.project, registry_path)
        check_v1_register_fits(roots)
        print(_render_all(config, ctx))
    except (RegistryError, ResumeConfigError, StepError, RootError) as e:
        print(f"st-resume: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
