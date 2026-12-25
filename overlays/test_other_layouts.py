"""What `install-overlay.py session-tracking` does in a repository that is not on the v11 layout (AB-D34 (4), AB-D42).

On the v11 layout — a schema-1 register in `.claude/`, or v11 tracking files and no register — the installer does what
it always did. Everywhere else `--verify` is the session-tracking package's own check, printed as report rows, and
everything that would write is refused, naming the command that serves the checkout.

**Executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- who answers, and what `--verify` says in a world — stories: `given_ / when_ / then_`;
- what a v11 repository is told — its reports, written out whole as the installer printed them before the hand-over;
- "is this checkout on v11?" — a state -> verdict family: builders of a world, ONE verdict (`who_serves`), pinned to
  the package's own refusal; the worlds where this installer cannot tell are stories of their own, outside the pin;
- a check's answer no real world gives (a state this installer does not know) — a structural one-off, imperative.

`T1` to `T14` in the docstrings are the stories as the step's contract numbered them (AB-D42; plan row 4.1).

The question lives in the installer's `main`, so every story runs it AS A PROGRAM, from a copy of this folder whose
`ai-backends.yaml` names no backend. Every world lies under pytest's temporary folder, with a home and a PATH of its own:
nothing reads this repository's tracking files, and PATH holds git alone, so "no harness is found" is a state a test can
name. Worlds are made by the package's own commands and the overlay's own files.

Run from overlays/:  python3 -m pytest test_other_layouts.py -q
"""

import hashlib
import http.server
import json
import os
import re
import shlex
import shutil
import site
import subprocess
import sys
import threading
from pathlib import Path
from typing import NamedTuple

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent))

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants ------------------------------------------------------------------------------------

THIS_FOLDER = Path(__file__).resolve().parent
ST, REF_INDEXING = "session-tracking", "ref-indexing"
TRACKING_COMMAND, ARC_COMMAND = "sessiontracking.store.cli", "sessiontracking.arcs.cli"
CLAUDE_CODE = ("--harness", "claude-code")
#: The variables that would let the machine's own setup answer for a world.
THE_MACHINES_OWN = {"CODEX_HOME", "CLAUDE_CONFIG_DIR", "SESSION_TRACKING_ROOT", "PYTHONPATH", "XDG_DATA_HOME"}

#: Exit codes, by what they say.
NOTHING_GATES, SOMETHING_GATES, REFUSED = 0, 1, 1
#: How the header says that the package answered.
THE_PACKAGE_ANSWERED = "Checker : st-tracking install --check"
#: The words of the one row that speaks of two registers (the package's own sentence).
TWO_REGISTERS = "this checkout holds two registers"
#: What the package says of every register it checks.
ARCS_ELSEWHERE = ("an arc kept only on another branch is not checked: only the arcs whose folders the tracking folder "
                  "holds are")
#: The words of today's BROKEN row over a register of schema 2.
RUNS_SCHEMA_1_ONLY = "runs schema 1 only"
NOT_IMPORTABLE = "the session-tracking package cannot be imported"
V11_ONLY = "this installer writes the v11 layout only, and wrote nothing"
#: Said of a checkout no setting points anywhere: there is no other folder its register could be in.
HOLDS_NO_REGISTER = "it holds no register"
#: What this installer could not read of a checkout, as its rows name it.
ITS_TRACKING_ROOT, ITS_REGISTER = "its tracking root", "its register"
#: What to do about it.
MEND_IT = "Mend it and run again."
#: How a row starts that names a command of the package's.
A_PACKAGE_COMMAND = "`st-tracking "
#: Said whenever the target is not the top of its repository.
LIES_BELOW = "lies below"
CAME_FIRST = "came first on the import path, before this overlay's own src/"
TAKE_IT_OFF = "Take that copy off the import path and run again."
#: How the package's refusal of a LEVEL goes on: the same check at user level, which works.
AT_USER_LEVEL_INSTEAD = "Here that is `"

#: The arc of the stories, and its key.
ALPHA, ZA = "alpha", "ZA"
#: The roles `two_blocks_are_renamed_away` leaves unresolved, each with its file.
THE_TWO_ROLES_RENAMED_AWAY = {"tasks-append": "tasks.md", f"arc-status@{ALPHA}": f"arcs/{ALPHA}/context.md"}
#: The skill the two installers both place, and one only the package places.
HANDOFF_SKILL, RESUME_SKILL = "skills/session-handoff/SKILL.md", "skills/session-resume/SKILL.md"
#: The overlay's v11 tracking files, each with where the overlay keeps it.
V11_FILES = {"session-log.md": "templates/session-log.md.tmpl", "session-context.md": "templates/session-context.md.tmpl",
             "tasks.md": "templates/tasks.md.tmpl"}
V11_REGISTER = {"handoff/registry.yaml": "files/registry.yaml", "resume.yaml": "files/resume.yaml"}

#: A plan-handle that inserts one line at the top of a file: what `--apply-plan` would write if it ran.
A_PLAN = {"schema": "overlay-merge-plan/v1", "overlay": ST, "version": 11, "open_marker": f"<!-- overlay:{ST} v11 -->",
          "close_marker": f"<!-- /overlay:{ST} -->", "section_content": "a staged section",
          "plan": {"insert_after_line": 0, "delete_ranges": []}, "backend_id": "none", "staged_at": "2026-12-23"}

#: What the installer printed of a v11 repository before anything was handed over (`a059f1f`), line for line — the v11
#: answer itself, which must not move. `<project>` is the world's, `<version>` the manifest's: a bump moves nothing here.
V11_IN_PLACE = """
Overlay : session-tracking v<version> (VERIFY)
Target  : <project>

  [SAME]       .claude/tools/rotate-session-log.sh  — up to date
  [SAME]       .claude/tools/handoff-harvest.sh  — up to date
  [SAME]       .claude/tools/resume.sh  — up to date
  [SAME]       ~/.claude/tools/handoff/run-handoff.sh  — up to date
  [SAME]       ~/.claude/skills/session-handoff/SKILL.md  — up to date
  [SAME]       .claude/session-log.md  — up to date (USER-MANAGED)
  [SAME]       .claude/session-context.md  — up to date (USER-MANAGED)
  [SAME]       .claude/tasks.md  — up to date (USER-MANAGED)
  [SAME]       .claude/handoff/registry.yaml  — up to date (USER-MANAGED)
  [SAME]       .claude/resume.yaml  — up to date (USER-MANAGED)
  [SAME]       CLAUDE.md  — v<version> marker present
  [SAME]       .claude/handoff/registry.yaml  — 10/10 register locators resolve

── Summary ──────────────────────────────────────────────────
  SAME   12

"""
V11_WITH_A_BYTE_OFF = """
Overlay : session-tracking v<version> (VERIFY)
Target  : <project>

  [SAME]       .claude/tools/rotate-session-log.sh  — up to date
  [SAME]       .claude/tools/handoff-harvest.sh  — up to date
  [DIFF]       .claude/tools/resume.sh  — differs from overlay source
  [SAME]       ~/.claude/tools/handoff/run-handoff.sh  — up to date
  [SAME]       ~/.claude/skills/session-handoff/SKILL.md  — up to date
  [SAME]       .claude/session-log.md  — up to date (USER-MANAGED)
  [SAME]       .claude/session-context.md  — up to date (USER-MANAGED)
  [SAME]       .claude/tasks.md  — up to date (USER-MANAGED)
  [SAME]       .claude/handoff/registry.yaml  — up to date (USER-MANAGED)
  [SAME]       .claude/resume.yaml  — up to date (USER-MANAGED)
  [SAME]       CLAUDE.md  — v<version> marker present
  [SAME]       .claude/handoff/registry.yaml  — 10/10 register locators resolve

── Summary ──────────────────────────────────────────────────
  DIFF   1
  SAME   11

"""
V11_FILES_ALONE = """
Overlay : session-tracking v<version> (VERIFY)
Target  : <project>

  [MISSING]    .claude/tools/rotate-session-log.sh  — not installed
  [MISSING]    .claude/tools/handoff-harvest.sh  — not installed
  [MISSING]    .claude/tools/resume.sh  — not installed
  [MISSING]    ~/.claude/tools/handoff/run-handoff.sh  — not installed
  [MISSING]    ~/.claude/skills/session-handoff/SKILL.md  — not installed
  [SAME]       .claude/session-log.md  — up to date (USER-MANAGED)
  [SAME]       .claude/session-context.md  — up to date (USER-MANAGED)
  [SAME]       .claude/tasks.md  — up to date (USER-MANAGED)
  [MISSING]    .claude/handoff/registry.yaml  — not installed (USER-MANAGED)
  [MISSING]    .claude/resume.yaml  — not installed (USER-MANAGED)
  [MISSING]    CLAUDE.md  — overlay section marker not present

── Summary ──────────────────────────────────────────────────
  MISSING   8
  SAME      3

"""
V11_INSTALLED_OVER_A_BYTE_OFF = """
Overlay : session-tracking v<version>
Target  : <project>
Mode    : manual

  [SKIP]       .claude/tools/rotate-session-log.sh  — up to date
  [SKIP]       .claude/tools/handoff-harvest.sh  — up to date
  [UPDATE]     .claude/tools/resume.sh  — differs from overlay source
               backup: .claude/tools/resume.sh.bak
  [SKIP]       ~/.claude/tools/handoff/run-handoff.sh  — up to date
  [SKIP]       ~/.claude/skills/session-handoff/SKILL.md  — up to date
  [SKIP]       .claude/session-log.md  — already exists (user-managed, not overwritten)
  [SKIP]       .claude/session-context.md  — already exists (user-managed, not overwritten)
  [SKIP]       .claude/tasks.md  — already exists (user-managed, not overwritten)
  [SKIP]       CLAUDE.md  — already installed v<version>
  [SAME]       .claude/handoff/registry.yaml  — identical to overlay source — no merge needed
  [SAME]       .claude/resume.yaml  — identical to overlay source — no merge needed

── Summary ──────────────────────────────────────────────────
  SAME     2
  SKIP     8
  UPDATE   1

"""


class Row(NamedTuple):
    tag: str
    target: str
    reason: str


class Answer(NamedTuple):
    """What one run of the installer said."""
    exit_code: int
    out: str
    err: str

    @property
    def rows(self) -> list:
        found = (re.match(r"  \[([A-Z-]+)\]\s+(.*?)(?:  — (.*))?$", line) for line in self.out.splitlines())
        return [Row(match[1], match[2], match[3] or "") for match in found if match]

    def tagged(self, *tags: str) -> list:
        return [row for row in self.rows if row.tag in tags]


# ---- the vocabulary: the copies of this folder ----------------------------------------------------------------------

def a_copy_of_the_overlays(to: Path) -> Path:
    """This folder without the package's tests, its caches and its environments; no AI backend is named in it."""
    def left_out(folder, names):
        of_the_package = {"tests", ".venv"} if Path(folder).name == ST else set()
        return [name for name in names if name in of_the_package | {"__pycache__", ".pytest_cache"}]
    shutil.copytree(THIS_FOLDER, to, ignore=left_out)
    _write(to / "ai-backends.yaml", "backends: []\n")
    return to


@pytest.fixture(scope="module")
def overlays(tmp_path_factory) -> Path:
    """The installer under test. Nothing writes into it."""
    return a_copy_of_the_overlays(tmp_path_factory.mktemp("under-test") / "overlays")


@pytest.fixture(scope="module")
def without_the_hand_over(tmp_path_factory) -> Path:
    """The SAME installer with the manifest's `other_layouts` taken out: it shows what the hand-over changes, and never
    what the installer said before it — the reports written out above do."""
    copy = a_copy_of_the_overlays(tmp_path_factory.mktemp("no-hand-over") / "overlays")
    _without_the_key(copy)
    return copy


@pytest.fixture(scope="module")
def without_the_package(tmp_path_factory) -> Path:
    """The same with no `session-tracking/src/`: nothing the installer can import the package from."""
    copy = a_copy_of_the_overlays(tmp_path_factory.mktemp("no-package") / "overlays")
    (copy / ST / "src").rename(copy.parent / "src-moved-out")
    return copy


def _without_the_key(copy: Path) -> None:
    manifest = copy / ST / "manifest.yaml"
    text, taken_out = re.subn(r"(?m)^other_layouts:\n(?:  .*\n)+", "", manifest.read_text(encoding="utf-8"))
    assert taken_out == 1, "the key is not written as this looks for it: the copy would be the installer under test"
    _write(manifest, text)


# ---- the vocabulary: a world ----------------------------------------------------------------------------------------

def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


class World:
    """A repository (a space in its name), its home folder, and a PATH that holds git alone."""

    def __init__(self, base: Path, overlays: Path):
        self.base, self.overlays = base, overlays
        self.home, self.programs, self.project = base / "home", base / "programs", base / "my project"
        self.store = base / "store"
        self.tracking = self.project / ".tracking"
        self.home.mkdir(parents=True)
        self.programs.mkdir()
        (self.programs / "git").symlink_to(shutil.which("git"))
        self.env = self._environment()

    def _environment(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k not in THE_MACHINES_OWN}
        env.update(HOME=str(self.home), LOCALAPPDATA=str(self.home / "AppData"), PATH=str(self.programs),
                   PYTHONUSERBASE=site.getuserbase(), PYTHONDONTWRITEBYTECODE="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@t")
        return env

    def run(self, *argv, **more_env) -> subprocess.CompletedProcess:
        """With no terminal and nothing to read: a program that puts a question fails, and never waits for an answer."""
        return subprocess.run([str(part) for part in argv], cwd=self.base, env={**self.env, **more_env},
                              stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=60)

    def git(self, *args) -> None:
        done = self.run("git", "-C", self.project, *args)
        assert done.returncode == 0, f"git {args}: {done.stderr}"

    def package(self, module: str, *args) -> None:
        """One of the package's own commands, from the copy under test."""
        done = self.run(sys.executable, "-B", "-m", module, *args, "--repo-root", self.project,
                        PYTHONPATH=str(self.overlays / ST / "src"))
        assert done.returncode == 0, f"{module} {args}: {done.stdout} {done.stderr}"

    def commit_everything(self) -> None:
        self.git("add", "--all")
        self.git("commit", "-q", "--allow-empty", "-m", "the world as built")

    def source(self, name: str) -> str:
        """A file of the session-tracking overlay."""
        return (self.overlays / ST / name).read_text(encoding="utf-8")

    def overlay_version(self) -> int:
        """The manifest's: a bump of it moves no test here."""
        return yaml.safe_load(self.source("manifest.yaml"))["version"]

    def starter(self) -> dict:
        folder = self.overlays / ST / "src" / "sessiontracking" / "assets" / "starter"
        return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file()}

    def register(self) -> Path:
        return self.tracking / "handoff" / "registry.yaml"

    def v11_register(self) -> Path:
        return self.project / ".claude" / "handoff" / "registry.yaml"

    def top_as_a_shell_reads_it(self) -> str:
        return shlex.quote(str(self.project))

    def the_install_that_serves_it(self, level: str = "") -> str:
        """The package's command for this repository, as a sentence names it: `--level` where one is asked for."""
        at_level = f" --level {level}" if level else ""
        return f"`st-tracking install{at_level} --repo-root {self.top_as_a_shell_reads_it()}`"

    def listing(self) -> dict:
        """Every entry of the world — the project with its `.git`, the home, a store — and what it holds; git's index
        files aside, which a command that only reads may write anew."""
        return {path.relative_to(self.base).as_posix(): _held_by(path) for path in sorted(self.base.rglob("*"))
                if not (path.name == "index" and (path.parent / "HEAD").exists())}


def _held_by(path: Path):
    if path.is_symlink():
        return f"link to {os.readlink(path)}"
    return None if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()


# ---- the worlds -----------------------------------------------------------------------------------------------------

def given_a_repository_that_holds_nothing_of_ours(base: Path, overlays: Path) -> World:
    """One commit on `main`, published to a bare remote: where `st-arc start` branches from."""
    world = World(base, overlays)
    world.run("git", "init", "-q", "--bare", world.base / "remote.git")
    world.run("git", "init", "-q", "-b", "main", world.project)
    _write(world.project / "README.md", "# A project\n")
    world.commit_everything()
    world.git("remote", "add", "origin", world.base / "remote.git")
    world.git("push", "-q", "origin", "main")
    world.git("remote", "set-head", "origin", "main")
    return world


def given_v11_tracking_files_and_no_register(base: Path, overlays: Path) -> World:
    """And a CLAUDE.md of its own, without the overlay's section."""
    world = given_a_repository_that_holds_nothing_of_ours(base, overlays)
    _the_overlays_files_into(world, V11_FILES)
    _write(world.project / "CLAUDE.md", "# Rules\n\nOwn text.\n")
    world.commit_everything()
    return world


def given_a_v11_repository(base: Path, overlays: Path) -> World:
    """The overlay installed over v11 tracking files, its section already in CLAUDE.md at the manifest's version."""
    world = given_v11_tracking_files_and_no_register(base, overlays)
    _the_section_into_claude_md(world, version=world.overlay_version())
    installed = when_the_installer_runs(world)
    assert installed.exit_code == 0, installed.out + installed.err
    world.commit_everything()
    return world


def given_a_migrated_repository_not_installed_yet(base: Path, overlays: Path) -> World:
    """`.tracking/` with a schema-2 register and one arc; the v11 section and the v11 handoff skill still there."""
    world = given_a_repository_that_holds_nothing_of_ours(base, overlays)
    _the_section_into_claude_md(world, version=11)
    _write(world.home / ".claude" / HANDOFF_SKILL, world.source("files/session-handoff/SKILL.md"))
    _the_starter_into(world, world.tracking)
    _write(world.tracking / ".gitignore", "local/\n*.st-tmp\n")
    world.commit_everything()
    world.git("push", "-q", "origin", "main")
    world.package(ARC_COMMAND, "start", ALPHA, "--key", ZA)
    return world


def given_a_migrated_repository(base: Path, overlays: Path) -> World:
    """The same, after `st-tracking install`."""
    world = given_a_migrated_repository_not_installed_yet(base, overlays)
    when_the_package_installs(world)
    return world


def given_a_migrated_repository_with_two_blocks_renamed_away(base: Path, overlays: Path) -> World:
    world = given_a_migrated_repository(base, overlays)
    two_blocks_are_renamed_away(world)
    return world


def given_both_registers(base: Path, overlays: Path) -> World:
    """In the middle of a migration: installed on `.tracking/`, the v11 tracking files and register still in `.claude/`."""
    world = given_a_migrated_repository(base, overlays)
    _the_overlays_files_into(world, {**V11_FILES, **V11_REGISTER})
    return world


def given_a_clone_that_points_at_a_store(base: Path, overlays: Path) -> World:
    """`st-tracking init --external`, and one arc; nothing installed at home."""
    world = given_a_repository_that_holds_nothing_of_ours(base, overlays)
    world.package(TRACKING_COMMAND, "init", "--external", world.store, "--git-data", world.base / "store-data.git")
    world.package(ARC_COMMAND, "start", ALPHA, "--key", ZA)
    return world


def given_a_store_clone_after_an_install_at_home(base: Path, overlays: Path) -> World:
    world = given_a_clone_that_points_at_a_store(base, overlays)
    when_the_package_installs(world)
    return world


def given_a_schema_2_register_under_claude(base: Path, overlays: Path) -> World:
    world = given_a_repository_that_holds_nothing_of_ours(base, overlays)
    _the_starter_into(world, world.project / ".claude")
    world.commit_everything()
    when_the_package_installs(world)
    return world


# Worlds at the edge of the question: each differs from a world above in the one thing its name says.

def given_one_v11_tracking_file_a_link_to_nowhere(base: Path, overlays: Path) -> World:
    """The least that is v11: the second of the two names, there and unreadable."""
    world = given_a_repository_that_holds_nothing_of_ours(base, overlays)
    (world.project / ".claude").mkdir()
    (world.project / ".claude" / "session-context.md").symlink_to(world.base / "nowhere.md")
    return world


def given_a_v11_layout_in_no_work_tree(base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    (world.project / ".git").rename(world.base / "git-moved-out")
    return world


def given_a_v11_repository_git_gives_no_answer_for(base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    (world.project / ".git" / "HEAD").rename(world.base / "HEAD-moved-out")
    return world


def given_v11_tracking_files_beside_our_rules_at_home(base: Path, overlays: Path) -> World:
    """Another clone's store put the rules block in `~/.claude/CLAUDE.md`."""
    world = given_v11_tracking_files_and_no_register(base, overlays)
    _write(world.home / ".claude" / "CLAUDE.md", f"<!-- overlay:{ST} v12 -->\nrules\n<!-- /overlay:{ST} -->\n")
    return world


def given_a_setting_that_names_claude_over_a_v11_register(base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    world.git("config", "sessiontracking.root", world.project / ".claude")
    return world


def given_a_setting_that_names_claude_over_v11_files_alone(base: Path, overlays: Path) -> World:
    world = given_v11_tracking_files_and_no_register(base, overlays)
    world.git("config", "sessiontracking.root", world.project / ".claude")
    return world


def given_a_setting_that_names_a_claude_kept_outside(base: Path, overlays: Path) -> World:
    """`.claude` a link that leads out of the repository to a v11 layout, and the setting names it: a store."""
    world = given_a_setting_that_names_claude_over_a_v11_register(base, overlays)
    (world.project / ".claude").rename(world.base / "kept-outside")
    (world.project / ".claude").symlink_to(world.base / "kept-outside")
    return world


def given_a_variable_that_names_a_store_over_a_v11_register(base: Path, overlays: Path) -> World:
    """`$SESSION_TRACKING_ROOT` alone names the store; the checkout holds the v11 files and register too."""
    world = given_a_store_clone_after_an_install_at_home(base, overlays)
    _the_overlays_files_into(world, {**V11_FILES, **V11_REGISTER})
    world.git("config", "--unset", "sessiontracking.root")
    world.env["SESSION_TRACKING_ROOT"] = str(world.store)
    return world


def given_a_schema_1_register_under_tracking(base: Path, overlays: Path) -> World:
    world = given_a_repository_that_holds_nothing_of_ours(base, overlays)
    _write(world.register(), world.source("files/registry.yaml"))
    return world


def given_a_v11_repository_whose_variable_names_an_empty_folder(base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    (world.project / "notes").mkdir()
    world.env["SESSION_TRACKING_ROOT"] = str(world.project / "notes")
    return world


def given_a_v11_layout_below_a_migrated_top(base: Path, overlays: Path) -> World:
    """`part/` holds the v11 files and register, as a project kept inside another repository may."""
    world = given_a_migrated_repository(base, overlays)
    for name, kept_at in {**V11_FILES, **V11_REGISTER}.items():
        _write(world.project / "part" / ".claude" / name, world.source(kept_at))
    return world


def given_a_folder_in_no_work_tree(base: Path, overlays: Path) -> World:
    world = World(base, overlays)
    _write(world.project / "README.md", "# A folder\n")
    return world


# Worlds this installer's own question cannot be answered in: a v11 repository but for what the name says.

def given_a_v11_register_that_holds(data: bytes, base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    world.v11_register().write_bytes(data)
    return world


def given_a_v11_register_nobody_may_read(base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    world.v11_register().chmod(0o000)
    return world


def given_a_setting_that_is_a_relative_path(base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    world.git("config", "sessiontracking.root", "tracking")
    return world


def given_a_setting_that_is_not_text(base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    config = world.project / ".git" / "config"
    config.write_bytes(config.read_bytes() + b"[sessiontracking]\n\troot = /srv/caf\xe9\n")
    return world


def given_a_git_that_may_not_be_run(base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    (world.programs / "git").rename(world.base / "git-moved-out")
    _write(world.programs / "git", "#!/bin/sh\n")
    (world.programs / "git").chmod(0o644)
    return world


def given_a_claude_folder_that_links_to_itself(base: Path, overlays: Path) -> World:
    world = given_a_repository_that_holds_nothing_of_ours(base, overlays)
    (world.project / ".claude").symlink_to(world.project / ".claude")
    return world


def given_a_tracking_folder_that_cannot_be_searched(base: Path, overlays: Path) -> World:
    world = given_a_migrated_repository_not_installed_yet(base, overlays)
    world.register().parent.chmod(0o000)
    return world


def given_a_v11_register_folder_that_cannot_be_searched(base: Path, overlays: Path) -> World:
    world = given_a_v11_repository(base, overlays)
    (world.project / ".claude" / "handoff").chmod(0o000)
    return world


def _every_folder_can_be_searched_again(world: World) -> None:
    """So that pytest can take its temporary folder down."""
    for name in (".tracking", ".claude"):
        if os.path.lexists(world.project / name) and not (world.project / name).is_symlink():
            (world.project / name / "handoff").chmod(0o755)


def _the_section_into_claude_md(world: World, version: int) -> None:
    _write(world.project / "CLAUDE.md", f"# Rules\n\nOwn text before.\n\n<!-- overlay:{ST} v{version} -->\n"
           f"{world.source('sections/claude-md-session-rules.md').rstrip()}\n<!-- /overlay:{ST} -->\n\nOwn text after.\n")


def _the_overlays_files_into(world: World, files: dict) -> None:
    for name, kept_at in files.items():
        _write(world.project / ".claude" / name, world.source(kept_at))


def _the_starter_into(world: World, folder: Path) -> None:
    for name, text in world.starter().items():
        _write(folder / name, text)


def two_blocks_are_renamed_away(world: World) -> None:
    """The shared backlog's block and the arc's status block no longer carry the names their roles look for."""
    _rename_in(world.tracking / "tasks.md", "ref:backlog -->", "ref:gone -->")
    _rename_in(world.tracking / "arcs" / ALPHA / "context.md", "arc:status -->", "arc:gone -->")


def _rename_in(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 2, f"{path} holds {text.count(old)} of {old!r}, not an opening and a closing marker"
    _write(path, text.replace(old, new))


def a_harness_program(world: World, name: str) -> None:
    """A program of that name on the world's PATH. Nothing starts it: being there is what is asked."""
    _write(world.programs / name, "#!/bin/sh\nexit 1\n")
    (world.programs / name).chmod(0o755)


def an_older_package_comes_first(world: World) -> Path:
    """Another `sessiontracking` first on the import path, which has a register and no install. Its file."""
    package = world.base / "older" / "sessiontracking"
    _write(package / "__init__.py", "")
    _write(package / "register.py", "LocatorError = load_register = locate = None\n")
    world.env["PYTHONPATH"] = str(package.parent)
    return package / "__init__.py"


def one_byte_of_an_owned_file_changes(world: World) -> None:
    path = world.project / ".claude" / "tools" / "resume.sh"
    path.write_bytes(path.read_bytes() + b"#")


# ---- the verbs ------------------------------------------------------------------------------------------------------

def when_the_installer_runs(world: World, *options, overlay: str = ST, using: Path = None, target: Path = None,
                            **more_env) -> Answer:
    """What it said, the folder it ran from masked: two copies of it are then compared word for word."""
    folder = using or world.overlays
    done = world.run(sys.executable, "-B", folder / "install-overlay.py", overlay, "--target", target or world.project,
                     *options, **more_env)
    return Answer(done.returncode, done.stdout.replace(str(folder), "<overlays>"), done.stderr)


def when_verified(world: World, *options, **how) -> Answer:
    return when_the_installer_runs(world, "--verify", *options, **how)


def when_the_package_installs(world: World, *options) -> None:
    world.package(TRACKING_COMMAND, "install", *CLAUDE_CODE, *options)


def when_the_command_is_run_as_printed(world: World, answer: Answer) -> subprocess.CompletedProcess:
    """The ONE command the only row names, word for word; `st-tracking` is the package under test."""
    line, = re.findall(r"`([^`]+)`", answer.rows[0].reason)
    program, *rest = shlex.split(line)
    if program == "st-tracking":
        return world.run(sys.executable, "-B", "-m", TRACKING_COMMAND, *rest, PYTHONPATH=str(world.overlays / ST / "src"))
    return world.run(program, *rest)


def _a_staged_plan(world: World) -> Path:
    """A plan that would apply: made for the README every world holds, as it is now."""
    readme = world.project / "README.md"
    handle = world.base / "plan.json"
    _write(handle, json.dumps({**A_PLAN, "dest": str(readme), "dest_rel": readme.name,
                               "target_pre_sha256": hashlib.sha256(readme.read_bytes()).hexdigest()}))
    return handle


#: Everything the installer does that writes or previews a write, as the options that ask for it.
WAYS_TO_INSTALL = {
    "an-install": lambda world: (),
    "a-dry-run": lambda world: ("--dry-run",),
    "a-stage": lambda world: ("--stage", "--mode", "ai"),
    "a-staged-plan-applied": lambda world: ("--apply-plan", _a_staged_plan(world)),
}


# ---- the verdicts ---------------------------------------------------------------------------------------------------

def then_the_package_answered(answer: Answer, of: str = "") -> None:
    """The header says so, why, and — when the target is not it — of which folder."""
    assert f"{THE_PACKAGE_ANSWERED}{of} (this checkout is not on the v11 layout)" in answer.out.splitlines(), \
        answer.out + answer.err


def then_what_it_names_installs_it(world: World, refused: Answer) -> None:
    """The command of a refusal, followed as printed: the package installs, and the check that follows is content."""
    then_the_only_row_is(refused, "REFUSED", str(world.project), world.the_install_that_serves_it())
    done = when_the_command_is_run_as_printed(world, refused)
    assert done.returncode == 0, done.stdout + done.stderr
    assert when_verified(world).exit_code == NOTHING_GATES


def then_it_says_what_it_always_said(answer: Answer, world: World, report: str) -> None:
    """The whole of a report above, line for line, and nothing on stderr."""
    expected = report.replace("<project>", str(world.project)).replace("<version>", str(world.overlay_version()))
    assert answer.out.splitlines() == expected.splitlines()
    assert answer.err == ""


def then_the_hand_over_changes_nothing(answer: Answer, without_it: Answer) -> None:
    assert answer == without_it
    assert THE_PACKAGE_ANSWERED not in answer.out and not answer.tagged("REFUSED"), answer.out


def then_nothing_gates(answer: Answer) -> None:
    assert answer.exit_code == NOTHING_GATES, answer.out + answer.err


def then_it_gates_on(answer: Answer, tag: str, target: str, *words: str) -> None:
    """Exit 1, and exactly one row of that tag about the target, holding the words."""
    assert answer.exit_code == SOMETHING_GATES, answer.out + answer.err
    row, = [row for row in answer.tagged(tag) if row.target == target]
    for each in words:
        assert each in row.reason, row


def then_these_roles_alone_do_not_resolve(answer: Answer, world: World, files: dict) -> None:
    """One BROKEN row per role, in order, each naming the file it was looked for in; the register is not said to hold."""
    assert [row.target for row in answer.tagged("BROKEN")] == list(files), answer.out
    for role, file in files.items():
        then_it_gates_on(answer, "BROKEN", role, "does not resolve: ", f"not found in {file}")
    assert str(world.register()) not in [row.target for row in answer.tagged("SAME")]


def then_the_contract_alone_goes_unchecked(answer: Answer) -> None:
    """The register's row gates, and every file is verified as ever."""
    then_it_gates_on(answer, "BROKEN", ".claude/handoff/registry.yaml", "register package not importable")
    assert {row.tag for row in answer.rows} == {"BROKEN", "SAME"} and len(answer.tagged("BROKEN")) == 1, answer.out


def then_the_records_are_the_rows(report: str, answer: Answer) -> None:
    """The JSON report holds every row printed, in order."""
    records = json.loads(report)
    assert answer.rows and [(record["action"], record["target"], record["reason"]) for record in records] == answer.rows


def then_the_second_register_is_spoken_of(answer: Answer) -> None:
    assert [TWO_REGISTERS in row.reason for row in answer.tagged("WARN")] == [True], answer.out


def then_what_comes_next_is(answer: Answer, words: str) -> None:
    """The last row is the package's `next`."""
    assert answer.rows[-1][:2] == ("INFO", "next") and words in answer.rows[-1].reason, answer.out


def then_an_install_would_place(answer: Answer, *paths: str) -> None:
    """Each of them MISSING, and the exit says so."""
    assert answer.exit_code == SOMETHING_GATES, answer.out + answer.err
    assert set(paths) <= {row.target for row in answer.tagged("MISSING")}, answer.out


def then_it_was_refused(answer: Answer, world: World, *found: str, level: str = "") -> None:
    """ONE row, REFUSED: what was found, that this installer writes v11 alone and wrote nothing, and the command that
    serves the checkout — at the level asked for."""
    then_the_only_row_refuses(answer, world, world.the_install_that_serves_it(level), *found)


def then_it_was_refused_naming_no_package_command(answer: Answer, world: World, *found: str) -> None:
    """The same where the package's command would not work: the row names none."""
    then_the_only_row_refuses(answer, world, *found)
    assert A_PACKAGE_COMMAND not in answer.rows[0].reason, answer.rows[0]


def then_the_only_row_refuses(answer: Answer, world: World, *words: str) -> None:
    """The row is of the repository's top. Nobody checked anything, so no header line says who did, and no backend was
    looked for."""
    assert answer.exit_code == REFUSED, answer.out + answer.err
    then_the_only_row_is(answer, "REFUSED", str(world.project), V11_ONLY, *words)
    assert not [line for line in answer.out.splitlines() if line.startswith(("Checker", "Backends"))], answer.out


def then_the_only_row_is(answer: Answer, tag: str, target: str, *words: str) -> None:
    assert [(row.tag, row.target) for row in answer.rows] == [(tag, target)], answer.out + answer.err
    for each in words:
        assert each in answer.rows[0].reason, answer.rows[0]


def then_it_is_refused_with_no_word_of_user_level(answer: Answer, status: str, why: str) -> None:
    """The whole output is asked, not the row: git's words, which the package repeats, may hold a line end."""
    assert answer.exit_code == REFUSED, answer.out + answer.err
    then_the_only_row_is(answer, "REFUSED", status, why)
    assert AT_USER_LEVEL_INSTEAD not in answer.out, answer.out


def then_this_installer_says_what_it_cannot_read(verified: Answer, installed: Answer, world: World, what: str,
                                                 *why: str) -> None:
    """In the same words from `--verify`, on one row that gates, and from an install, refused. The package was not
    asked, and no command of its is named: it would call the user's damaged file a defect of its own."""
    assert verified.exit_code == SOMETHING_GATES, verified.out + verified.err
    then_the_only_row_is(verified, "BROKEN", what, *why, "nothing was verified", MEND_IT)
    assert THE_PACKAGE_ANSWERED not in verified.out and A_PACKAGE_COMMAND not in verified.out
    then_it_was_refused_naming_no_package_command(installed, world, f"{what} {why[0]}", *why, MEND_IT)


def the_placements_as_a_harness_reads_them(world: World) -> tuple:
    """The rules file, the handoff skill, the resume skill — in that order."""
    return (str(world.project / "CLAUDE.md"), str(world.home / ".claude" / HANDOFF_SKILL),
            str(world.home / ".claude" / RESUME_SKILL))


# ==== who answers: the v11 layout ====================================================================================

def test_a_v11_repository_is_verified_as_it_always_was(tmp_path, overlays):
    """T1. In place: exit 0. One byte of a file the overlay owns: today's DIFF, and exit 1."""
    world = given_a_v11_repository(tmp_path, overlays)

    in_place = when_verified(world)
    then_it_says_what_it_always_said(in_place, world, V11_IN_PLACE)
    then_nothing_gates(in_place)

    one_byte_of_an_owned_file_changes(world)

    drifted = when_verified(world)
    then_it_says_what_it_always_said(drifted, world, V11_WITH_A_BYTE_OFF)
    then_it_gates_on(drifted, "DIFF", ".claude/tools/resume.sh")


def test_v11_tracking_files_with_no_register_are_verified_as_they_always_were(tmp_path, overlays):
    """T9. Not migrated and not whole: the overlay's own MISSING rows."""
    world = given_v11_tracking_files_and_no_register(tmp_path, overlays)

    answer = when_verified(world)

    then_it_says_what_it_always_said(answer, world, V11_FILES_ALONE)
    then_it_gates_on(answer, "MISSING", ".claude/handoff/registry.yaml")


def test_a_v11_repository_is_installed_into_as_it_always_was(tmp_path, overlays):
    world = given_a_v11_repository(tmp_path, overlays)
    one_byte_of_an_owned_file_changes(world)

    answer = when_the_installer_runs(world)

    then_it_says_what_it_always_said(answer, world, V11_INSTALLED_OVER_A_BYTE_OFF)
    then_nothing_gates(answer)


@pytest.mark.parametrize("way", WAYS_TO_INSTALL)
def test_the_hand_over_changes_no_way_to_install_into_a_v11_repository(tmp_path, overlays, without_the_hand_over, way):
    """T8's other arm. Two worlds alike, an owned file of each a byte off: what the installer says and what it leaves
    on disk are the same with the hand-over and without it."""
    def one_world(name: str, using: Path) -> tuple:
        world = given_a_v11_repository(tmp_path / name, overlays)
        one_byte_of_an_owned_file_changes(world)
        said = when_the_installer_runs(world, *WAYS_TO_INSTALL[way](world), using=using)
        left = {k: v for k, v in world.listing().items() if "/.git/" not in k and k.startswith(("home", "my project"))}
        return Answer(said.exit_code, said.out.replace(str(world.base), "<world>"), said.err), left

    handed_over, left = one_world("with", overlays)
    without_it, left_without_it = one_world("without", without_the_hand_over)

    then_the_hand_over_changes_nothing(handed_over, without_it)
    assert left == left_without_it


# ==== who answers `--verify`: the package ============================================================================

def test_a_migrated_repository_after_its_install_is_in_place(tmp_path, overlays):
    """T2. The whole answer: the harness and why it was checked, every placement and the register SAME, and what the
    package says of them — not a word of the v11 entries. Nothing is written."""
    world = given_a_migrated_repository(tmp_path, overlays)
    rules, handoff, resume = the_placements_as_a_harness_reads_them(world)
    before = world.listing()

    answer = when_verified(world)

    then_the_package_answered(answer)
    assert answer.exit_code == NOTHING_GATES, answer.out + answer.err
    assert answer.rows == [
        Row("HARNESS", "claude-code", "recorded"),
        Row("SAME", rules, "rules"), Row("SAME", handoff, "skill"), Row("SAME", resume, "skill"),
        Row("SAME", str(world.register()), "12/12 register roles resolve"),
        Row("INFO", str(world.register()), ARCS_ELSEWHERE),
        Row("INFO", "next", "every placement is the same; the register's contract holds.")]
    assert world.listing() == before


def test_a_migrated_repository_before_its_install_is_not(tmp_path, overlays):
    """T3. The v11 section and the v11 skill differ, the resume skill is missing, and the remedy names the repository."""
    world = given_a_migrated_repository_not_installed_yet(tmp_path, overlays)
    rules, handoff, resume = the_placements_as_a_harness_reads_them(world)

    answer = when_verified(world)

    then_the_package_answered(answer)
    assert answer.exit_code == SOMETHING_GATES
    assert [(row.tag, row.target) for row in answer.tagged("DIFF", "MISSING")] == [
        ("DIFF", rules), ("DIFF", handoff), ("MISSING", resume)]
    assert f"`st-tracking install --repo-root {world.top_as_a_shell_reads_it()}` puts them in place." in \
        answer.rows[-1].reason


def test_each_role_that_does_not_resolve_is_named_and_no_other(tmp_path, overlays):
    """T4. One shared block and one arc block renamed away."""
    world = given_a_migrated_repository_with_two_blocks_renamed_away(tmp_path, overlays)

    answer = when_verified(world)

    then_these_roles_alone_do_not_resolve(answer, world, THE_TWO_ROLES_RENAMED_AWAY)


def test_the_same_rows_are_records_in_the_json_report(tmp_path, overlays):
    """T14."""
    world = given_a_migrated_repository_with_two_blocks_renamed_away(tmp_path, overlays)

    answer = when_verified(world, "--report-format", "json")

    then_these_roles_alone_do_not_resolve(answer, world, THE_TWO_ROLES_RENAMED_AWAY)
    then_the_records_are_the_rows(answer.out[answer.out.index("\n[\n"):], answer)


@pytest.mark.parametrize("asked", [("--verify",), ()], ids=["a-check", "a-refused-install"])
def test_a_report_file_holds_the_rows(tmp_path, overlays, asked):
    """`--report FILE`, for the package's answer and for a refusal alike."""
    world = given_a_migrated_repository(tmp_path, overlays)
    file = world.base / "report.json"

    answer = when_the_installer_runs(world, *asked, "--report-format", "json", "--report", file)

    then_the_records_are_the_rows(file.read_text(encoding="utf-8"), answer)


def test_with_two_registers_the_one_that_is_read_is_the_one_verified(tmp_path, overlays):
    """T5. Sound: in place, and the second register is spoken of. The one read broken: exit 1, though the other is
    whole."""
    world = given_both_registers(tmp_path, overlays)

    sound = when_verified(world)
    then_the_package_answered(sound)
    then_nothing_gates(sound)
    then_the_second_register_is_spoken_of(sound)

    two_blocks_are_renamed_away(world)

    broken = when_verified(world)
    then_these_roles_alone_do_not_resolve(broken, world, THE_TWO_ROLES_RENAMED_AWAY)
    then_the_second_register_is_spoken_of(broken)


def test_a_store_clone_is_verified_at_home_once_something_is_installed_there(tmp_path, overlays):
    """T6. Before: no harness is named, recorded or on PATH — the package's refusal, whole, its commands naming the
    repository. After: in place, the register the store's."""
    world = given_a_clone_that_points_at_a_store(tmp_path, overlays)

    before = when_verified(world)
    then_the_package_answered(before)
    assert before.exit_code == REFUSED
    then_the_only_row_is(before, "REFUSED", "no_harness", "no harness is recorded in a rules file",
                         f"`st-tracking install --repo-root {world.top_as_a_shell_reads_it()} --check --harness "
                         f"claude-code`")

    when_the_package_installs(world)

    after = when_verified(world)
    assert after.exit_code == NOTHING_GATES, after.out
    assert after.tagged("SAME")[-1] == Row("SAME", str(world.store / "handoff" / "registry.yaml"),
                                           "12/12 register roles resolve")


def test_a_store_that_cannot_be_used_gates_in_the_packages_words(tmp_path, overlays):
    """The store's git data gone: no role is asked, so the sentence that says why is the row that gates."""
    world = given_a_store_clone_after_an_install_at_home(tmp_path, overlays)
    (world.base / "store-data.git").rename(world.base / "moved-away.git")

    answer = when_verified(world)

    then_it_gates_on(answer, "BROKEN", str(world.store / "handoff" / "registry.yaml"), "git data")


def test_a_store_the_environment_names_is_the_one_verified(tmp_path, overlays):
    """`$SESSION_TRACKING_ROOT` reaches the question and the check alike; the v11 register beside it is not read."""
    world = given_a_variable_that_names_a_store_over_a_v11_register(tmp_path, overlays)

    answer = when_verified(world)

    then_the_package_answered(answer)
    assert answer.exit_code == NOTHING_GATES, answer.out
    assert answer.tagged("SAME")[-1].target == str(world.store / "handoff" / "registry.yaml")


def test_a_schema_2_register_under_claude_is_the_packages(tmp_path, overlays):
    """T7. The folder is v11's, the register is not."""
    world = given_a_schema_2_register_under_claude(tmp_path, overlays)

    answer = when_verified(world)

    then_the_package_answered(answer)
    assert answer.exit_code == NOTHING_GATES, answer.out
    assert RUNS_SCHEMA_1_ONLY not in answer.out


def test_a_repository_that_holds_nothing_of_ours_is_the_packages(tmp_path, overlays):
    """T10. With one harness's program on PATH the package says what an install would place, and that there is no
    register to check; with none it refuses."""
    world = given_a_repository_that_holds_nothing_of_ours(tmp_path, overlays)

    then_the_only_row_is(when_verified(world), "REFUSED", "no_harness")

    a_harness_program(world, "claude")

    answer = when_verified(world)
    assert answer.tagged("HARNESS") == [Row("HARNESS", "claude-code", "found")]
    then_an_install_would_place(answer, *the_placements_as_a_harness_reads_them(world), str(world.register()))
    then_what_comes_next_is(answer, "no register to check")


def test_with_two_harnesses_and_nobody_to_ask_no_question_is_put(tmp_path, overlays):
    """Both programs on PATH and nothing recorded: a user at a terminal is asked by `st-tracking`, and never by this
    installer, which refuses with the commands to choose from."""
    world = given_a_repository_that_holds_nothing_of_ours(tmp_path, overlays)
    a_harness_program(world, "claude")
    a_harness_program(world, "codex")

    answer = when_verified(world)

    then_the_only_row_is(answer, "REFUSED", "no_harness", "several harnesses are on PATH", "--harness claude-code,codex`")
    assert "Install for which?" not in answer.out + answer.err


def test_the_level_given_is_the_level_checked(tmp_path, overlays):
    """Skills placed in the repository are in place at project level and missing at user level; the remedy keeps the
    level."""
    world = given_a_migrated_repository_not_installed_yet(tmp_path, overlays)
    when_the_package_installs(world, "--level", "project")

    then_nothing_gates(when_verified(world, "--install-level", "project"))
    then_an_install_would_place(when_verified(world), str(world.home / ".claude" / RESUME_SKILL))

    (world.project / ".claude" / RESUME_SKILL).rename(world.base / "moved-out.md")

    then_what_comes_next_is(when_verified(world, "--install-level", "project"),
                            f"{world.the_install_that_serves_it('project')} puts them in place.")


def test_a_defect_of_the_package_is_a_refusal_that_names_it(tmp_path, overlays):
    """Structural one-off on a copy whose package lacks a skill: `internal_tool_bug`, the kind of failure named."""
    copy = tmp_path / "overlays"
    shutil.copytree(overlays, copy)
    skill = copy / ST / "src" / "sessiontracking" / "assets" / RESUME_SKILL
    world = given_a_migrated_repository(tmp_path / "world", overlays)
    skill.rename(tmp_path / "moved-out.md")

    answer = when_verified(world, using=copy)

    assert answer.exit_code == REFUSED
    then_the_only_row_is(answer, "REFUSED", "internal_tool_bug", "AssetMissing: ", "report this")


# ==== an install outside the v11 layout is refused ===================================================================

@pytest.mark.parametrize("way", WAYS_TO_INSTALL)
@pytest.mark.parametrize("given", [given_a_migrated_repository, given_a_store_clone_after_an_install_at_home])
def test_nothing_is_installed_outside_the_v11_layout(tmp_path, overlays, given, way):
    """T8. The register found is named, and not one entry of the project, the home or the store changes."""
    world = given(tmp_path, overlays)
    register = world.register() if world.tracking.is_dir() else world.store / "handoff" / "registry.yaml"
    options = WAYS_TO_INSTALL[way](world)
    before = world.listing()

    answer = when_the_installer_runs(world, *options)

    then_it_was_refused(answer, world, str(register))
    assert world.listing() == before


@pytest.mark.parametrize("way", WAYS_TO_INSTALL)
def test_nothing_is_installed_into_a_new_repository(tmp_path, overlays, way):
    """T10's other half: a new repository is the package's (AB-D34 (1))."""
    world = given_a_repository_that_holds_nothing_of_ours(tmp_path, overlays)
    options = WAYS_TO_INSTALL[way](world)
    before = world.listing()

    then_it_was_refused(when_the_installer_runs(world, *options), world, HOLDS_NO_REGISTER)
    assert world.listing() == before


def test_a_target_below_the_top_is_answered_for_the_top_and_told_so(tmp_path, overlays):
    """The engine reads nothing but the top, whatever the target holds: the header of a check and the row of a refusal
    name the top and say where the target lies. Asked of the top itself, neither has anything to say."""
    world = given_a_v11_layout_below_a_migrated_top(tmp_path, overlays)
    part = world.project / "part"

    verified, refused = when_verified(world, target=part), when_the_installer_runs(world, target=part)

    assert verified.exit_code == NOTHING_GATES, verified.out
    then_the_package_answered(verified, of=f" of {world.project}, which the target {LIES_BELOW}")
    then_it_was_refused(refused, world, f"the target {part} {LIES_BELOW} {world.project}", str(world.register()))
    assert LIES_BELOW not in when_verified(world).out + when_the_installer_runs(world).out


def test_a_target_below_a_v11_top_is_told_nothing_new(tmp_path, overlays, without_the_hand_over):
    world = given_a_v11_repository(tmp_path, overlays)
    below = world.project / "docs"
    below.mkdir()

    for options in (("--verify",), ("--dry-run",)):
        then_the_hand_over_changes_nothing(
            when_the_installer_runs(world, *options, target=below),
            without_it=when_the_installer_runs(world, *options, target=below, using=without_the_hand_over))


def test_a_target_below_a_damaged_top_is_told_where_it_lies(tmp_path, overlays):
    world = given_a_v11_register_that_holds(A_DATE_THAT_DOES_NOT_EXIST, tmp_path, overlays)
    below = world.project / "docs"
    below.mkdir()
    where = f"the target {below} {LIES_BELOW} {world.project}"

    then_the_only_row_is(when_verified(world, target=below), "BROKEN", f"{ITS_REGISTER} {world.v11_register()}", where)
    then_it_was_refused_naming_no_package_command(when_the_installer_runs(world, target=below), world, where)


def test_a_root_a_setting_names_is_the_one_a_refusal_speaks_of(tmp_path, overlays):
    """A v11 register is left in `.claude/`: the refusal denies nothing of it, and says which folder is read, which
    setting names it, and whether THAT one holds a register."""
    empty = given_a_v11_repository_whose_variable_names_an_empty_folder(tmp_path / "empty", overlays)
    a_store = given_a_variable_that_names_a_store_over_a_v11_register(tmp_path / "store", overlays)

    by_the_variable = "(named by $SESSION_TRACKING_ROOT)"

    then_it_was_refused(when_the_installer_runs(empty), empty,
                        f"its tracking root, {empty.project / 'notes'} {by_the_variable}, holds no register")
    then_it_was_refused(when_the_installer_runs(a_store), a_store,
                        f"its tracking root, {a_store.store} {by_the_variable}, holds the register "
                        f"{a_store.store / 'handoff' / 'registry.yaml'}")


def test_a_folder_in_no_work_tree_is_told_what_comes_first(tmp_path, overlays):
    """The sentence followed, step by step: the folder made a repository, the same command run again names the command
    that installs it, and that command does."""
    world = given_a_folder_in_no_work_tree(tmp_path, overlays)
    a_harness_program(world, "claude")
    before = world.listing()

    refused = when_the_installer_runs(world)
    then_it_was_refused_naming_no_package_command(refused, world, HOLDS_NO_REGISTER, "It is in no git work tree",
                                                  "session-tracking tracks a git repository")
    assert world.listing() == before

    assert when_the_command_is_run_as_printed(world, refused).returncode == 0
    then_what_it_names_installs_it(world, when_the_installer_runs(world))


def test_a_repository_git_gives_no_answer_for_is_not_called_no_repository(tmp_path, overlays):
    """Its `.git` is there: the package's command is named, and says itself what to mend."""
    world = given_a_migrated_repository(tmp_path, overlays)
    (world.project / ".git" / "HEAD").rename(world.base / "HEAD-moved-out")

    refused = when_the_installer_runs(world)

    then_it_was_refused(refused, world)
    assert "Mend what git says and run again." in when_the_command_is_run_as_printed(world, refused).stdout


def test_a_refusal_at_project_level_names_the_command_of_that_level(tmp_path, overlays):
    """Followed as printed it places the skills in the project, and the home is as it was. At user level the command
    names no level."""
    world = given_a_migrated_repository_not_installed_yet(tmp_path, overlays)
    then_it_was_refused(when_the_installer_runs(world), world)
    at_home = (world.home / ".claude" / HANDOFF_SKILL).read_bytes()

    refused = when_the_installer_runs(world, "--install-level", "project")
    then_it_was_refused(refused, world, level="project")
    a_harness_program(world, "claude")
    assert when_the_command_is_run_as_printed(world, refused).returncode == 0

    assert all((world.project / ".claude" / skill).is_file() for skill in (HANDOFF_SKILL, RESUME_SKILL))
    assert (world.home / ".claude" / HANDOFF_SKILL).read_bytes() == at_home
    assert not (world.home / ".claude" / RESUME_SKILL).exists()


def test_a_store_clone_is_told_that_no_project_level_is_taken_there(tmp_path, overlays):
    """The package writes nothing in the repository of a clone that points at a store: a check and an install at project
    level say so, and each names a command that works. At user level nothing is said of a level."""
    world = given_a_clone_that_points_at_a_store(tmp_path, overlays)
    a_harness_program(world, "claude")
    at_project_level = ("--install-level", "project")
    assert "--install-level" not in when_the_installer_runs(world).out

    refused = when_the_installer_runs(world, *at_project_level)
    then_it_was_refused(refused, world, "--install-level project places the skills in the repository")
    then_what_it_names_installs_it(world, refused)

    verified = when_verified(world, *at_project_level)
    then_the_only_row_is(verified, "REFUSED", "error", "--level project places the skills in the repository",
                         AT_USER_LEVEL_INSTEAD)
    checked = when_the_command_is_run_as_printed(world, verified)
    assert (checked.returncode, json.loads(checked.stdout)["status"]) == (0, "checked")


def test_a_check_refused_for_its_harness_is_not_sent_to_user_level(tmp_path, overlays):
    """The opposite arm: at user level already, and what is refused is that no harness is named."""
    world = given_a_clone_that_points_at_a_store(tmp_path, overlays)

    then_it_is_refused_with_no_word_of_user_level(when_verified(world), "no_harness", "no harness is recorded")


def test_a_check_refused_for_git_is_not_sent_to_user_level(tmp_path, overlays):
    """The opposite arm at project level: git gives no answer for the store clone, and would give none at user level."""
    world = given_a_variable_that_names_a_store_over_a_v11_register(tmp_path, overlays)
    (world.project / ".git" / "HEAD").rename(world.base / "HEAD-moved-out")

    answer = when_verified(world, "--install-level", "project")

    then_it_is_refused_with_no_word_of_user_level(answer, "error", "git gives no answer for ")


def test_a_check_at_project_level_names_no_command_where_there_is_no_repository(tmp_path, overlays):
    """A variable that names a store reaches a folder in no work tree too; no level would work there."""
    world = given_a_folder_in_no_work_tree(tmp_path, overlays)
    world.env["SESSION_TRACKING_ROOT"] = str(world.store)

    verified = when_verified(world, "--install-level", "project")

    then_the_only_row_is(verified, "REFUSED", "error", "is not inside a git work tree")
    assert A_PACKAGE_COMMAND not in verified.out


class _Listening(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.asked.append(self.path)
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture()
def a_backend():
    """An AI backend that is there and remembers being asked."""
    server = http.server.HTTPServer(("127.0.0.1", 0), _Listening)
    server.asked = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def test_a_refused_stage_asks_no_backend(tmp_path, overlays, a_backend):
    """Structural: the refusal comes before the header looks for backends. The control is a v11 repository, where the
    same command does look."""
    copy = tmp_path / "overlays"
    shutil.copytree(overlays, copy)
    _write(copy / "ai-backends.yaml", yaml.safe_dump({"backends": [
        {"id": "listening", "type": "ollama_api", "model": "none",
         "address": f"http://127.0.0.1:{a_backend.server_port}/api/chat"}]}))
    stage = ("--stage", "--mode", "ai")

    migrated = given_a_migrated_repository(tmp_path / "migrated", overlays)
    then_it_was_refused(when_the_installer_runs(migrated, *stage, using=copy), migrated)
    assert a_backend.asked == []

    v11 = given_a_v11_repository(tmp_path / "v11", overlays)
    when_the_installer_runs(v11, *stage, using=copy)
    assert a_backend.asked == ["/api/tags"]


# ==== the package cannot be imported =================================================================================

@pytest.mark.parametrize("given", [given_a_v11_repository, given_a_migrated_repository])
def test_without_the_package_nothing_is_verified_and_nothing_installed(tmp_path, overlays, without_the_package, given):
    """T11. Which layout it is cannot be told: `--verify` exits 1 on one row — a v11 repository too — and an install is
    refused."""
    world = given(tmp_path, overlays)
    before = world.listing()

    verified = when_verified(world, using=without_the_package)
    assert verified.exit_code == SOMETHING_GATES
    then_the_only_row_is(verified, "BROKEN", ST, NOT_IMPORTABLE, "No module named 'sessiontracking'")

    then_it_was_refused(when_the_installer_runs(world, using=without_the_package), world, NOT_IMPORTABLE)
    then_it_was_refused(when_the_installer_runs(world, "--install-level", "project", using=without_the_package), world,
                        NOT_IMPORTABLE, level="project")
    assert world.listing() == before


def test_the_overlays_own_package_short_of_a_part_came_from_nowhere_else(tmp_path, overlays):
    """The opposite arm of an older copy: what lacks the install is this overlay's own `src/`."""
    copy = tmp_path / "overlays"
    shutil.copytree(overlays, copy)
    (copy / ST / "src" / "sessiontracking" / "install").rename(tmp_path / "moved-out")
    world = given_a_v11_repository(tmp_path / "world", overlays)

    answer = when_verified(world, using=copy)

    then_the_only_row_is(answer, "BROKEN", ST, NOT_IMPORTABLE, "sessiontracking.install")
    assert CAME_FIRST not in answer.out


def test_a_package_too_old_to_ask_says_where_it_came_from(tmp_path, overlays):
    """Another copy first on the import path, which has no install. The package's command is not named: it would refuse a
    v11 repository and send the reader back here. With that copy off the path, as the row says, today's code runs."""
    world = given_a_v11_repository(tmp_path, overlays)
    older = an_older_package_comes_first(world)

    verified, refused = when_verified(world), when_the_installer_runs(world)
    assert verified.exit_code == SOMETHING_GATES, verified.err
    then_the_only_row_is(verified, "BROKEN", ST, NOT_IMPORTABLE, "sessiontracking.install", str(older), CAME_FIRST,
                         TAKE_IT_OFF)
    assert A_PACKAGE_COMMAND not in verified.out
    then_it_was_refused_naming_no_package_command(refused, world, NOT_IMPORTABLE, str(older), CAME_FIRST, TAKE_IT_OFF)

    del world.env["PYTHONPATH"]

    assert when_verified(world).exit_code == NOTHING_GATES


def test_a_locator_contract_that_cannot_be_checked_gates(tmp_path, overlays, without_the_package):
    """The same for an overlay that declares a register and hands nothing over: today's rows, and one that gates."""
    copy = tmp_path / "overlays"
    shutil.copytree(without_the_package, copy)
    _without_the_key(copy)
    world = given_a_v11_repository(tmp_path / "world", overlays)

    answer = when_verified(world, using=copy)

    then_the_contract_alone_goes_unchecked(answer)


# ==== an overlay that hands nothing over =============================================================================

@pytest.mark.parametrize("options", [("--verify",), ("--dry-run",)], ids=["a-check", "a-dry-run"])
def test_an_overlay_without_the_key_is_untouched_and_never_imports_the_package(tmp_path, overlays, without_the_hand_over,
                                                                               options):
    """T12. ref-indexing in a migrated repository. The control: session-tracking there does import it."""
    world = given_a_migrated_repository(tmp_path, overlays)
    watched = {"PYTHONPROFILEIMPORTTIME": "1"}   # python names every module it imports, on stderr

    then_the_hand_over_changes_nothing(
        when_the_installer_runs(world, *options, overlay=REF_INDEXING),
        without_it=when_the_installer_runs(world, *options, overlay=REF_INDEXING, using=without_the_hand_over))

    assert "sessiontracking" not in when_the_installer_runs(world, *options, overlay=REF_INDEXING, **watched).err
    assert "sessiontracking" in when_the_installer_runs(world, *options, **watched).err


# ==== which checkouts are on the v11 layout: pinned to the package's own refusal =====================================

THE_OVERLAY_INSTALLER, THE_PACKAGE = "the overlay installer", "the package"

#: Every world above, and those at the edge of the question, with who serves it.
SERVED_BY = {
    given_a_v11_repository: THE_OVERLAY_INSTALLER,
    given_v11_tracking_files_and_no_register: THE_OVERLAY_INSTALLER,
    given_one_v11_tracking_file_a_link_to_nowhere: THE_OVERLAY_INSTALLER,
    given_a_setting_that_names_claude_over_a_v11_register: THE_OVERLAY_INSTALLER,
    given_a_migrated_repository: THE_PACKAGE,
    given_a_migrated_repository_not_installed_yet: THE_PACKAGE,
    given_a_migrated_repository_with_two_blocks_renamed_away: THE_PACKAGE,
    given_both_registers: THE_PACKAGE,
    given_a_clone_that_points_at_a_store: THE_PACKAGE,
    given_a_store_clone_after_an_install_at_home: THE_PACKAGE,
    given_a_schema_2_register_under_claude: THE_PACKAGE,
    given_a_repository_that_holds_nothing_of_ours: THE_PACKAGE,
    given_a_setting_that_names_claude_over_v11_files_alone: THE_PACKAGE,
    given_a_setting_that_names_a_claude_kept_outside: THE_PACKAGE,
    given_a_variable_that_names_a_store_over_a_v11_register: THE_PACKAGE,
    given_a_schema_1_register_under_tracking: THE_PACKAGE,
}

#: What `who_serves` says of a package that raised anything but a word on the layout: a refusal over something else, or a
#: crash of its check. Neither is agreement.
IT_STOPS_EARLIER = "it stops before it looks at the tracking: "

#: Asks the package's check of the folder named, for one harness, and prints who its answer or its refusal says serves it.
WHO_THE_PACKAGE_NAMES = f"""
import os, sys
from pathlib import Path
from sessiontracking.install.command import CHECK, Options, run
from sessiontracking.install.tracking import OVERLAY_INSTALLER, LayoutRefusal
try:
    run(Options(mode=CHECK, harness="claude-code", repo_root=Path(sys.argv[1])), os.environ, None)
    print({THE_PACKAGE!r})
except LayoutRefusal as refusal:
    print({THE_OVERLAY_INSTALLER!r} if OVERLAY_INSTALLER in str(refusal) else {THE_PACKAGE!r})
except Exception as exc:
    print({IT_STOPS_EARLIER!r} + type(exc).__name__)
"""


def who_serves(world: World) -> dict:
    """The family's one verdict: whom the installer takes to serve the world, and whom the package names."""
    answer = when_the_installer_runs(world, "--dry-run")
    assert answer.rows, answer.out + answer.err
    asked = world.run(sys.executable, "-B", "-c", WHO_THE_PACKAGE_NAMES, world.project,
                      PYTHONPATH=str(world.overlays / ST / "src"))
    return {"as the installer has it": THE_PACKAGE if answer.tagged("REFUSED") else THE_OVERLAY_INSTALLER,
            "as the package has it": asked.stdout.strip() or asked.stderr}


@pytest.mark.parametrize("given", SERVED_BY, ids=lambda given: given.__name__[len("given_"):])
def test_the_installer_serves_exactly_the_checkouts_the_package_says_it_does(tmp_path, overlays, given):
    """T13."""
    assert who_serves(given(tmp_path, overlays)) == {"as the installer has it": SERVED_BY[given],
                                                     "as the package has it": SERVED_BY[given]}


@pytest.mark.parametrize("given", SERVED_BY, ids=lambda given: given.__name__[len("given_"):])
def test_a_check_writes_nothing_in_any_of_these_checkouts(tmp_path, overlays, given):
    """In place, differing, or refused: not one entry of the project, the home or a store is made or changed."""
    world = given(tmp_path, overlays)
    before = world.listing()

    when_verified(world)

    assert world.listing() == before


@pytest.mark.parametrize("given, what_it_always_said, the_packages_refusal", [
    pytest.param(given_a_v11_layout_in_no_work_tree, V11_IN_PLACE, "UsageError", id="in-no-work-tree"),
    pytest.param(given_v11_tracking_files_beside_our_rules_at_home, V11_FILES_ALONE, "ProfileRefusal",
                 id="beside-our-rules-at-home"),
    pytest.param(given_a_v11_repository_git_gives_no_answer_for, V11_IN_PLACE, "GitGivesNoAnswer",
                 id="git-gives-no-answer"),
])
def test_a_v11_layout_the_package_stops_before_looking_at_stays_with_this_installer(
        tmp_path, overlays, given, what_it_always_said, the_packages_refusal):
    """Where the two part: the package refuses the run for something else before it asks what the tracking is. The
    tracking is v11, so today's code runs, says what it always said, and writes nothing in a check."""
    world = given(tmp_path, overlays)
    before = world.listing()

    then_it_says_what_it_always_said(when_verified(world), world, what_it_always_said)
    assert world.listing() == before
    assert who_serves(world) == {"as the installer has it": THE_OVERLAY_INSTALLER,
                                 "as the package has it": IT_STOPS_EARLIER + the_packages_refusal}


# ==== this installer's own question cannot be answered: it says so itself ============================================
# Not in the pin above: of these worlds the package says that it cannot tell, or takes the damage for a defect of its own.

#: Where a mode keeps a file's owner out: not on Windows, and not for root.
A_MODE_STOPS_ME = hasattr(os, "geteuid") and os.geteuid() != 0
only_where_a_mode_stops_me = pytest.mark.skipif(not A_MODE_STOPS_ME, reason="a mode stops nobody here")

#: A register damaged by hand, and what reading it raises — one of each kind the loader lets out.
A_DATE_THAT_DOES_NOT_EXIST = b"version: 1\nreviewed: 2026-02-30\nroles: {}\n"
DAMAGED_REGISTERS = {
    "an-impossible-date": (A_DATE_THAT_DOES_NOT_EXIST, "ValueError: day is out of range for month"),
    "not-text": (b"version: 1\n# \xff\nroles: {}\n", "UnicodeDecodeError: "),
    "not-yaml": (b"roles: [\n", "Invalid YAML format in "),
    "a-schema-nobody-knows": (b"version: 3\nroles: {}\n", "register declares schema version 3"),
    "nested-too-deep": (b"roles: " + b"[" * 3000 + b"]" * 3000 + b"\n", "RecursionError: "),
    "a-truth-value-that-is-none": (b"version: 1\nkey: !!bool maybe\nroles: {}\n", "KeyError: 'maybe'"),
    "a-time-that-is-none": (b"version: 1\nkey: !!timestamp soon\nroles: {}\n", "AttributeError: "),
    "a-character-past-the-last": (b'version: 1\nkey: "\\UFFFFFFFF"\nroles: {}\n', "OverflowError: "),
}


@pytest.mark.parametrize("damage", DAMAGED_REGISTERS)
def test_a_register_that_cannot_be_read_is_named_with_the_reason(tmp_path, overlays, damage):
    data, reason = DAMAGED_REGISTERS[damage]
    world = given_a_v11_register_that_holds(data, tmp_path, overlays)
    before = world.listing()

    verified, installed = when_verified(world), when_the_installer_runs(world)

    then_this_installer_says_what_it_cannot_read(verified, installed, world, f"{ITS_REGISTER} {world.v11_register()}",
                                                 "cannot be read", reason)
    assert world.listing() == before


@only_where_a_mode_stops_me
@pytest.mark.parametrize("given", [
    pytest.param(given_a_v11_register_nobody_may_read, id="the-file"),
    pytest.param(given_a_v11_register_folder_that_cannot_be_searched, id="its-folder", marks=pytest.mark.skipif(
        sys.version_info >= (3, 14), reason="Path.is_file answers False"))])
def test_a_register_the_user_may_not_open_is_named_with_the_reason(tmp_path, overlays, given):
    world = given(tmp_path, overlays)

    try:
        verified, installed = when_verified(world), when_the_installer_runs(world)
    finally:
        _every_folder_can_be_searched_again(world)

    then_this_installer_says_what_it_cannot_read(verified, installed, world, f"{ITS_REGISTER} {world.v11_register()}",
                                                 "cannot be read", "Permission denied")


@pytest.mark.parametrize("given, reason", [
    pytest.param(given_a_setting_that_is_not_text, "git config sessiontracking.root: UnicodeDecodeError: ",
                 id="a-setting-that-is-not-text"),
    pytest.param(given_a_setting_that_is_a_relative_path,
                 "(git config sessiontracking.root is 'tracking', a relative path", id="a-relative-setting"),
    pytest.param(given_a_git_that_may_not_be_run, "PermissionError: ", id="git-may-not-be-run"),
    pytest.param(given_a_claude_folder_that_links_to_itself, "RuntimeError: Symlink loop", id="a-link-loop",
                 marks=pytest.mark.skipif(sys.version_info >= (3, 13), reason="Path.resolve no longer raises on a loop")),
    pytest.param(given_a_tracking_folder_that_cannot_be_searched, "holds a register cannot be told (Permission denied)",
                 id="tracking-cannot-be-searched", marks=only_where_a_mode_stops_me),
])
def test_a_tracking_root_that_cannot_be_told_is_said_with_the_reason(tmp_path, overlays, given, reason):
    world = given(tmp_path, overlays)

    try:
        verified, installed = when_verified(world), when_the_installer_runs(world)
    finally:
        _every_folder_can_be_searched_again(world)

    then_this_installer_says_what_it_cannot_read(verified, installed, world, ITS_TRACKING_ROOT, "cannot be told", reason)


@pytest.mark.parametrize("way", WAYS_TO_INSTALL)
def test_nothing_is_installed_until_the_register_is_mended(tmp_path, overlays, way):
    """The sentence followed: the register mended, the same command runs as it always did."""
    world = given_a_v11_repository(tmp_path, overlays)
    options, whole = WAYS_TO_INSTALL[way](world), world.v11_register().read_bytes()
    world.v11_register().write_bytes(A_DATE_THAT_DOES_NOT_EXIST)
    before = world.listing()

    then_it_was_refused_naming_no_package_command(when_the_installer_runs(world, *options), world, ITS_REGISTER, MEND_IT)
    assert world.listing() == before

    world.v11_register().write_bytes(whole)

    assert when_the_installer_runs(world, *options).tagged("REFUSED") == []


def test_a_damaged_register_the_package_reads_is_the_packages_to_speak_of(tmp_path, overlays):
    """The opposite arm: under `.tracking/` this installer asks nothing of the register, and the package answers."""
    world = given_a_migrated_repository(tmp_path, overlays)
    world.register().write_bytes(b"roles: [\n")

    verified = when_verified(world)

    then_the_package_answered(verified)
    then_the_only_row_is(verified, "REFUSED", "layout_error", str(world.register()))
    then_it_was_refused(when_the_installer_runs(world), world, str(world.register()))


# ==== an answer no world gives =======================================================================================

def test_a_state_this_installer_does_not_know_is_printed_under_its_own_name():
    """Structural one-off, on the package's answer as data: a later package's new state is never read as SAME."""
    sys.path.insert(0, str(THIS_FOLDER / ST / "src"))
    from lib import layouts

    rows = layouts.placement_rows([
        {"kind": "skill", "path": "/a", "state": "same", "harnesses": ["codex"]},
        {"kind": "skill", "path": "/b", "state": "half-written", "harnesses": ["codex"]}])

    assert [(row.action, row.target) for row in rows] == [("SAME", "/a"), ("HALF-WRITTEN", "/b")]
