"""The harnesses ``st-tracking install`` serves — THE one table of where each reads its rules and skills (step 4.1;
AB-D34 (4), which revises ARC-D14 (2): the table lives in the package, not in the overlay manifests).

- ``claude-code``: rules ``CLAUDE.md`` and ``.claude/CLAUDE.md`` in a repository (both are project files on its page,
  "How CLAUDE.md files load"), and what they import, four hops deep; at home ``CLAUDE.md`` in its configuration
  folder — ``$CLAUDE_CONFIG_DIR`` when that is set ("Override the configuration directory (default: ~/.claude)"),
  else ``~/.claude``. Its skills: ``.claude/skills`` in a repository; at home ``skills`` in the same configuration
  folder — DERIVED from that sentence, not documented word for word (the page names the rules file there, not the
  skills). A ``CLAUDE.local.md`` beside them makes it stop reading ``AGENTS.md`` too (page, "AGENTS.md"): so a
  ``CLAUDE.md`` the install makes where ``AGENTS.md`` is and none of the three is starts with ``@AGENTS.md`` (Q1,
  ruled by the user 2026-12-16). Its program is ``claude``.
- ``codex``: rules ``AGENTS.md`` in a repository; at home ``$CODEX_HOME/AGENTS.md`` when ``CODEX_HOME`` is set, else
  ``~/.codex/AGENTS.md`` — the other is not read (measured, codex-cli 0.162.1); it follows no import. An
  ``AGENTS.override.md`` in the same folder is read INSTEAD, and project docs past 32 KiB are cut (measured, review
  4.1-2 C). Skills ``.agents/skills``, the same below the home folder WHATEVER ``CODEX_HOME`` says (measured); its
  program is ``codex``.

No other module spells any of these names.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Mapping, Optional, Tuple


@dataclass(frozen=True)
class Harness:
    """One harness: its name on the command line, the program that runs it, and where it reads."""
    name: str
    program: str
    #: Its rules files in a repository, in the order it reads them; a new one is made at the first.
    repository_rules: Tuple[str, ...]
    #: The rules file's name in its configuration folder at home.
    home_rules: str
    #: Its configuration folder below the home folder, when ``config_variable`` names none.
    home_folder: str
    #: The variable that names its configuration folder.
    config_variable: str
    #: The skills folder, below a repository and (unless the configuration folder holds them) below the home folder.
    skills_folder: str
    #: Whether its skills at home lie in its configuration folder.
    skills_follow_config: bool = False
    #: Whether it reads what a rules file imports (``@path``), and how deep.
    import_hops: int = 0
    #: Repository files that, beside its rules files, make it stop reading ``imports_when_made`` on its own.
    local_rules: Tuple[str, ...] = ()
    #: The file a rules file it makes imports first, where that file is and none of its own is.
    imports_when_made: Optional[str] = None
    #: The file that, in the folder of its rules file, is read instead of it.
    override: Optional[str] = None
    #: How many bytes of project docs it reads.
    project_doc_bytes: Optional[int] = None
    #: What it does with a skill that is both at home and in the repository (ARC-D14's table, measured for Codex).
    skill_at_both_levels: str = ""


CLAUDE_CODE = Harness("claude-code", program="claude", repository_rules=("CLAUDE.md", ".claude/CLAUDE.md"),
                      home_rules="CLAUDE.md", home_folder=".claude", config_variable="CLAUDE_CONFIG_DIR",
                      skills_folder=".claude/skills", skills_follow_config=True, import_hops=4,
                      local_rules=("CLAUDE.local.md",), imports_when_made="AGENTS.md",
                      skill_at_both_levels="claude-code takes the home one")
CODEX = Harness("codex", program="codex", repository_rules=("AGENTS.md",), home_rules="AGENTS.md", home_folder=".codex",
                config_variable="CODEX_HOME", skills_folder=".agents/skills", override="AGENTS.override.md",
                project_doc_bytes=32 * 1024, skill_at_both_levels="codex lists it twice")
#: Every harness, in the order every answer names them.
HARNESSES: Tuple[Harness, ...] = (CLAUDE_CODE, CODEX)
BY_NAME: Dict[str, Harness] = {harness.name: harness for harness in HARNESSES}


def configured_folders(environ: Mapping[str, str]) -> Dict[str, Path]:
    """Each harness's configuration folder that its variable names, by harness name — a value of white space alone
    names none; ``~`` is expanded."""
    return {harness.name: Path(environ[harness.config_variable].strip()).expanduser().absolute()
            for harness in HARNESSES if environ.get(harness.config_variable, "").strip()}


def config_folder(harness: Harness, home: Path, configured: Mapping[str, Path]) -> Path:
    """``harness``'s configuration folder: the one its variable names, else its folder below ``home``."""
    return configured.get(harness.name, home / harness.home_folder)


def home_rules_file(harness: Harness, home: Path, configured: Mapping[str, Path]) -> Path:
    """The rules file ``harness`` reads at home."""
    return config_folder(harness, home, configured) / harness.home_rules


def repository_rules_files(harness: Harness, project: Path) -> Tuple[Path, ...]:
    """The rules files ``harness`` reads in the repository ``project``, in its order."""
    return tuple(project / name for name in harness.repository_rules)


def files_that_silence_the_import(harness: Harness, project: Path) -> Tuple[Path, ...]:
    """The repository files whose presence makes ``harness`` read none of ``imports_when_made`` on its own."""
    return repository_rules_files(harness, project) + tuple(project / name for name in harness.local_rules)


def import_line(name: str) -> str:
    """The line that imports ``name`` from the folder of the file that holds it."""
    return f"@{name}\n"


def skills_folder(harness: Harness, base: Path) -> Path:
    """The folder of ``harness``'s skills below ``base`` — a repository."""
    return base / harness.skills_folder


def home_skills_folder(harness: Harness, home: Path, configured: Mapping[str, Path]) -> Path:
    """The folder of ``harness``'s skills at home: in its configuration folder when they follow it, else below
    ``home``."""
    if harness.skills_follow_config:
        return config_folder(harness, home, configured) / "skills"
    return home / harness.skills_folder
