"""`st-tracking install` and what each harness READS (session-arcs steps 4.1, 4.6; the mends after review 4.1-2, part 2:
H1–H11). R2 — after an install no harness it was about reads an OLD block, and an answer that says `same` is true
of what the harness reads.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- R2 over reviewer C's worlds — a state → verdict family: builder nouns (`an_agents_md_alone`, …), ONE verdict
  (`what_the_rules_files_hold_after`): the rules files after an install, whether any holds an OLD block, the check
  after it, and the actions of a second install;
- what is said (H2, H9, H10) — a state → verdict family: a world → the warnings that hold given words (`said_of`),
  each with a control that says nothing;
- the runs that make a double read, and the check that follows — stories that vary a SEQUENCE of commands:
  `given_ / when_ / then_`;
- `CLAUDE_CONFIG_DIR` (H8) and a file written through a link outside the repository (H9) — stories.

Every world has its own home folder and `CODEX_HOME` under `tmp_path`; `CLAUDE_CONFIG_DIR` is never inherited. The
process's own home is WATCHED, never cleaned. Every world is built in the test's body; a helper FAILS, it never
ERRORS. Self-contained on purpose: the mutation tool copies one test file plus conftest.py.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

import sessiontracking

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants ----------------------------------------------------------------------------------

ASSETS = Path(sessiontracking.__file__).resolve().parent / "assets"
RULES_TEXT = (ASSETS / "rules" / "session-rules.md").read_bytes().decode("utf-8")
OPENING, CLOSING = "<!-- overlay:session-tracking v12 -->", "<!-- /overlay:session-tracking -->"
BLOCK = f"{OPENING}\n{RULES_TEXT.rstrip()}\n{CLOSING}"
V11_BLOCK = "<!-- overlay:session-tracking v11 -->\nthe old rules\n<!-- /overlay:session-tracking -->"
BOTH, CLAUDE_ONLY, CODEX_ONLY = "claude-code,codex", "claude-code", "codex"
READ_TWICE = "claude-code reads the session rules 2 times"
#: What the rules read at home and in the repository alike say (N3): today's text twice, or which copy is old and
#: what brings it up to date.
READ_TWICE_COSTS = "Each is this package's text: read twice, which costs the second reading and nothing else."
UP_TO_DATE_AT_HOME = "`st-tracking install --harness claude-code` run outside any repository brings it up to date."
BY_HAND_IN_THE_CLONE = "mend it by hand: the zero-footprint profile writes nothing in the repository."
SKILLS = ("session-handoff", "session-resume")
#: The rules files a test looks at, below the project.
RULES_FILES = ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md", "docs/rules.md", "docs/all.md", "Design Docs/rules.md",
               "notes.txt", "inc/rules.md")

# ---- the process's own home is watched, never cleaned -----------------------------------------------------------

_HOME = Path(os.path.expanduser("~"))
_WATCHED = [_HOME / ".claude" / "CLAUDE.md", _HOME / ".codex", _HOME / ".agents", _HOME / ".claude" / "skills",
            _HOME / ".agents" / "skills",
            *[_HOME / folder / "skills" / name for folder in (".claude", ".agents") for name in SKILLS],
            *[Path(os.environ["CLAUDE_CONFIG_DIR"]) / name for name in ("CLAUDE.md", "skills")
              if os.environ.get("CLAUDE_CONFIG_DIR", "").strip()]]


def _stat_of(path: Path):
    try:
        found = os.lstat(path)
    except OSError:
        return None
    return found.st_size, found.st_mtime_ns


@pytest.fixture(autouse=True)
def _the_process_home_is_untouched():
    before = {str(path): _stat_of(path) for path in _WATCHED}
    yield
    after = {str(path): _stat_of(path) for path in _WATCHED}
    assert after == before, "a run wrote into the process's own home folder — inspect it; nothing was removed"


# ---- the vocabulary: the world ----------------------------------------------------------------------------------

def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


class World:
    """A project `proj` with one commit; its home and its `CODEX_HOME` beside it — all under ``tmp_path``."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.base, self.engine = tmp_path, engine
        self.home, self.codex_home = tmp_path / "home", tmp_path / "codex-home"
        self.home.mkdir()
        self.project = tmp_path / "proj"
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("GIT_") and k not in ("SESSION_TRACKING_ROOT", "CLAUDE_CONFIG_DIR")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(self.home),
                   CODEX_HOME=str(self.codex_home), LOCALAPPDATA=str(self.home / "AppData" / "Local"),
                   PATH=f"{engine}{os.pathsep}{os.environ['PATH']}")
        self.env = env

    def git(self, folder: Path, *args: str) -> str:
        done = subprocess.run(["git", *args], cwd=folder, env=self.env, capture_output=True, encoding="utf-8")
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def answer(self, *argv: str, env: dict = None, cwd: Path = None) -> dict:
        """The JSON a command printed, with its exit code as ``rc``."""
        done = subprocess.run(list(argv), env=env or self.env, cwd=cwd or self.project, capture_output=True,
                              encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60)
        assert done.stdout.startswith("{"), f"no JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
        return {**json.loads(done.stdout), "rc": done.returncode}


def given_a_project(tmp_path: Path, engine: Path) -> World:
    world = World(tmp_path, engine)
    world.project.mkdir()
    world.git(world.project, "init", "-q", "-b", "main")
    _write(world.project / "code.txt", "0\n")
    world.git(world.project, "add", "code.txt")
    world.git(world.project, "commit", "-q", "-m", "init")
    return world


def when_installed(world: World, *flags: str, env: dict = None, cwd: Path = None) -> dict:
    return world.answer("st-tracking", "install", *flags, env=env, cwd=cwd)


# ---- the vocabulary: builders (reviewer C's worlds) -------------------------------------------------------------

def files_holding(held: dict) -> callable:
    """A builder: each file below the project, named as `{"docs/rules.md": …}`, holding what is given."""
    def build(world: World) -> None:
        for name, text in held.items():
            _write(world.project / name, text)
    return build


an_agents_md_alone = files_holding({"AGENTS.md": "theirs\n"})
claude_md_importing_an_agents_md_holding_v11 = files_holding({"CLAUDE.md": "@AGENTS.md\n", "AGENTS.md": f"{V11_BLOCK}\n"})


# ---- the vocabulary: what is there ------------------------------------------------------------------------------

def the_rules_files(world: World) -> dict:
    """Each of ``RULES_FILES`` that is there: its text (bytes when it is not UTF-8)."""
    def held(path: Path):
        data = path.read_bytes()
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data
    return {name: held(world.project / name) for name in RULES_FILES if (world.project / name).is_file()}


def what_the_rules_files_hold_after(world: World, harnesses: str) -> tuple:
    """R2's one verdict over a world: install, check, install again — the status of the install, the rules files after
    it, whether any holds an OLD block, the check's status and exit, and the actions of the second install."""
    installed = when_installed(world, "--harness", harnesses)
    after = the_rules_files(world)
    checked = when_installed(world, "--check", "--harness", harnesses)
    again = when_installed(world, "--harness", harnesses)
    old = any("overlay:session-tracking v11" in text for text in after.values() if isinstance(text, str))
    return (installed.get("status"), after, old, (checked.get("rc"), checked.get("status")),
            sorted({p["action"] for p in again.get("placements", [])}))


def said_of(answer: dict, words: str) -> int:
    """How many warnings of ``answer`` hold ``words``."""
    return sum(words in warning for warning in answer.get("warnings", []))


# ==== R2 over reviewer C's worlds (a state → verdict family) ==========================================================

AFTER = "installed", (0, "checked"), ["unchanged"]
R2_WORLDS = [
    pytest.param(an_agents_md_alone, CLAUDE_ONLY,
                 {"CLAUDE.md": f"@AGENTS.md\n\n{BLOCK}\n", "AGENTS.md": "theirs\n"}, id="C-L1-claude-code-keeps-agents-md-read"),
    pytest.param(an_agents_md_alone, BOTH, {"CLAUDE.md": "@AGENTS.md\n", "AGENTS.md": f"theirs\n\n{BLOCK}\n"},
                 id="C-L1-both-one-block"),
    pytest.param(claude_md_importing_an_agents_md_holding_v11, CLAUDE_ONLY,
                 {"CLAUDE.md": "@AGENTS.md\n", "AGENTS.md": f"{BLOCK}\n"}, id="C-L2-the-imported-v11-block-is-replaced"),
    pytest.param(files_holding({"CLAUDE.md": "USER\n@docs/rules.md\n", "docs/rules.md": f"{V11_BLOCK}\n"}), CLAUDE_ONLY,
                 {"CLAUDE.md": "USER\n@docs/rules.md\n", "docs/rules.md": f"{BLOCK}\n"}, id="F2-an-imported-docs-file"),
    pytest.param(files_holding({"CLAUDE.md": "We keep `` @AGENTS.md `` for Codex.\n"}), BOTH,
                 {"CLAUDE.md": f"We keep `` @AGENTS.md `` for Codex.\n\n{BLOCK}\n", "AGENTS.md": f"{BLOCK}\n"},
                 id="F9a-a-double-backtick-span-imports-nothing"),
    pytest.param(files_holding({"CLAUDE.md": "USER\n@Design\\ Docs/rules.md\n", "Design Docs/rules.md": f"{V11_BLOCK}\n"}),
                 CLAUDE_ONLY, {"CLAUDE.md": "USER\n@Design\\ Docs/rules.md\n", "Design Docs/rules.md": f"{BLOCK}\n"},
                 id="F9b-an-escaped-space"),
    pytest.param(files_holding({"CLAUDE.md": "@docs/all.md\n", "docs/all.md": "@../AGENTS.md\n"}), BOTH,
                 {"CLAUDE.md": "@docs/all.md\n", "docs/all.md": "@../AGENTS.md\n", "AGENTS.md": f"{BLOCK}\n"},
                 id="C-L7-two-hops"),
    pytest.param(files_holding({".claude/CLAUDE.md": "mine\n"}), CLAUDE_ONLY, {".claude/CLAUDE.md": f"mine\n\n{BLOCK}\n"},
                 id="C-L8-dot-claude-alone"),
    pytest.param(files_holding({".claude/CLAUDE.md": f"mine\n{V11_BLOCK}\n"}), CLAUDE_ONLY,
                 {".claude/CLAUDE.md": f"mine\n{BLOCK}\n"}, id="C-L8-dot-claude-holding-v11"),
    pytest.param(files_holding({".claude/CLAUDE.md": "@../AGENTS.md\n"}), BOTH,
                 {".claude/CLAUDE.md": "@../AGENTS.md\n", "AGENTS.md": f"{BLOCK}\n"}, id="F5-dot-claude-imports-agents-md"),
    pytest.param(files_holding({"AGENTS.md": "theirs\n@inc/rules.md\n", "inc/rules.md": f"{V11_BLOCK}\n"}), CLAUDE_ONLY,
                 {"CLAUDE.md": "@AGENTS.md\n", "AGENTS.md": "theirs\n@inc/rules.md\n", "inc/rules.md": f"{BLOCK}\n"},
                 id="V1-what-agents-md-imports-is-placed-in-the-run-that-makes-the-import"),
    pytest.param(files_holding({"CLAUDE.md": "mine\n\n@notes.txt\n", "notes.txt": b"caf\xe9\n"}), BOTH,
                 {"CLAUDE.md": f"mine\n\n@notes.txt\n\n{BLOCK}\n", "AGENTS.md": f"{BLOCK}\n", "notes.txt": b"caf\xe9\n"},
                 id="C-L3-an-imported-file-not-utf8-stops-nothing"),
]


@pytest.mark.parametrize("build, harnesses, expected", R2_WORLDS)
def test_after_an_install_no_harness_reads_an_old_block_and_the_check_and_a_second_run_agree(tmp_path, st_engine,
                                                                                           build, harnesses, expected):
    """R2: the rules files after, no OLD block anywhere, `checked`, and a second install that changes nothing."""
    world = given_a_project(tmp_path, st_engine)
    build(world)

    status, after, old, checked, again = what_the_rules_files_hold_after(world, harnesses)

    assert (status, after, old, checked, again) == (AFTER[0], expected, False, AFTER[1], AFTER[2])


def test_an_old_block_outside_the_repository_counts_for_nothing_is_said_and_never_written(tmp_path, st_engine):
    """The ground (H1): `CLAUDE.md` imports `../shared/rules.md`, a v11 block — it holds nothing for the placements,
    so `CLAUDE.md` gets today's; the outside file is named in `warnings`, with the double read, and left as it was."""
    world = given_a_project(tmp_path, st_engine)
    _write(world.base / "shared" / "rules.md", f"{V11_BLOCK}\n")
    _write(world.project / "CLAUDE.md", "mine\n@../shared/rules.md\n")

    answer = when_installed(world, "--harness", CLAUDE_ONLY)

    assert (answer["status"], said_of(answer, "lies outside the repository and holds a session-tracking rules block, "
                                              "v11"), said_of(answer, READ_TWICE),
            (world.base / "shared" / "rules.md").read_text(encoding="utf-8"), the_rules_files(world)) == (
        "installed", 1, 1, f"{V11_BLOCK}\n", {"CLAUDE.md": f"mine\n@../shared/rules.md\n\n{BLOCK}\n"}), answer


def test_an_old_block_outside_the_repository_reached_through_the_new_claude_mds_import_is_said_and_never_written(
        tmp_path, st_engine):
    """N1 (drift D01 of check 4.1-5): no `CLAUDE.md`; `AGENTS.md` imports `../shared/team.md`, a v11 block. The
    `CLAUDE.md` the install makes imports `AGENTS.md`, so Claude Code reads the outside file through it — which is
    named in `warnings`, is no placement, and is left as it was."""
    world = given_a_project(tmp_path, st_engine)
    team = world.base / "shared" / "team.md"
    _write(team, f"{V11_BLOCK}\n")
    _write(world.project / "AGENTS.md", "theirs\n@../shared/team.md\n")

    answer = when_installed(world, "--harness", CLAUDE_ONLY)

    rules = [p["path"] for p in answer.get("placements", []) if p["kind"] == "rules"]
    assert (answer["status"], said_of(answer, f"{team} lies outside the repository and holds a session-tracking rules "
                                              f"block, v11"), rules, team.read_text(encoding="utf-8")) == (
        "installed", 1, [str(world.project / "CLAUDE.md")], f"{V11_BLOCK}\n"), answer


# ==== the runs that make a double read (stories) ======================================================================


def test_the_codex_run_that_makes_claude_code_read_the_rules_twice_says_so_and_its_check_too(tmp_path, st_engine):
    """C-L6, F6: `claude-code` adds the block to a `CLAUDE.md` that imports `AGENTS.md`; a check for Codex before it
    is installed says nothing (it speaks of the disk); the `codex` run that then gives `AGENTS.md` one says it, and so
    does `--check --harness codex` after it."""
    world = given_a_project(tmp_path, st_engine)
    _write(world.project / "CLAUDE.md", "USER\n@AGENTS.md\n")
    first = when_installed(world, "--harness", CLAUDE_ONLY)

    before = when_installed(world, "--check", "--harness", CODEX_ONLY)
    second = when_installed(world, "--harness", CODEX_ONLY)
    checked = when_installed(world, "--check", "--harness", CODEX_ONLY)

    assert (said_of(first, READ_TWICE), said_of(before, READ_TWICE), said_of(second, READ_TWICE),
            said_of(checked, READ_TWICE)) == (0, 0, 1, 1), (before, second)


def test_claude_code_alone_beside_agents_md_then_codex_says_the_double_read(tmp_path, st_engine):
    """H3's trap (L1c): the new `CLAUDE.md` holds the import and the block; a later `codex` run gives `AGENTS.md` a
    block too — said, in that run."""
    world = given_a_project(tmp_path, st_engine)
    _write(world.project / "AGENTS.md", "theirs\n")
    when_installed(world, "--harness", CLAUDE_ONLY)

    answer = when_installed(world, "--harness", CODEX_ONLY)

    assert said_of(answer, READ_TWICE) == 1, answer


# ==== what is said (H10; a state → verdict family) =====================================================================

def an_agents_override(world: World) -> None:
    _write(world.project / "AGENTS.override.md", "mine\n")


def a_big_agents_md(world: World) -> None:
    """`AGENTS.md` of 40,000 bytes: a block added at its end lies past Codex's 32 KiB."""
    _write(world.project / "AGENTS.md", ("y" * 79 + "\n") * 500)


def the_block_at_home_too(world: World) -> None:
    _write(world.home / ".claude" / "CLAUDE.md", f"{BLOCK}\n")


def an_old_block_at_home(world: World) -> None:
    _write(world.home / ".claude" / "CLAUDE.md", f"{V11_BLOCK}\n")


def an_earlier_text_of_todays_version_at_home(world: World) -> None:
    _write(world.home / ".claude" / "CLAUDE.md", f"{V11_BLOCK.replace('v11', 'v12')}\n")


def an_agents_md_whose_block_will_end_just_past_32_kib(world: World) -> None:
    """`AGENTS.md` of a length that puts the start of the block's closing marker 8 bytes before Codex's 32 KiB,
    and its end past them (K23)."""
    before_the_block = 32 * 1024 - 8 - (len(BLOCK.encode("utf-8")) - len(CLOSING))
    _write(world.project / "AGENTS.md", "y" * (before_the_block - 2) + "\n")


def a_skill_in_the_repository_too(world: World) -> None:
    _write(world.project / ".claude" / "skills" / "session-resume" / "SKILL.md", "mine\n")


def nothing(world: World) -> None:
    """The project as it is."""


SAID = [
    pytest.param(an_agents_override, CODEX_ONLY, "AGENTS.override.md instead of", 1, id="codex-reads-the-override"),
    pytest.param(a_big_agents_md, CODEX_ONLY, "bytes of project docs codex reads", 1, id="past-32-kib"),
    pytest.param(an_agents_md_whose_block_will_end_just_past_32_kib, CODEX_ONLY, "bytes of project docs codex reads", 1,
                 id="K23-a-block-whose-closing-marker-ends-past-32-kib"),
    pytest.param(the_block_at_home_too, CLAUDE_ONLY, "reads the session rules at home and in the repository alike", 1,
                 id="the-rules-at-home-and-in-the-repository"),
    pytest.param(the_block_at_home_too, CLAUDE_ONLY, READ_TWICE_COSTS, 1,
                 id="todays-text-at-home-is-read-twice-and-that-is-all"),
    pytest.param(an_old_block_at_home, CLAUDE_ONLY, f"holds v11, not this package's text: {UP_TO_DATE_AT_HOME}", 1,
                 id="an-old-block-at-home-is-named-with-its-remedy"),
    pytest.param(an_earlier_text_of_todays_version_at_home, CLAUDE_ONLY,
                 f"holds v12, not this package's text: {UP_TO_DATE_AT_HOME}", 1, id="an-earlier-text-of-v12-at-home"),
    pytest.param(an_old_block_at_home, CLAUDE_ONLY, "Keep them in one of the two", 0,
                 id="no-remedy-that-cannot-be-followed"),
    pytest.param(a_skill_in_the_repository_too, CLAUDE_ONLY, ": claude-code takes the home one. Keep it at one level",
                 1, id="a-skill-at-both-levels"),
    pytest.param(nothing, BOTH, "", 0, id="a-control-says-nothing"),
]


@pytest.mark.parametrize("build, harnesses, words, count", SAID)
def test_where_a_harness_will_not_read_what_was_placed_is_said_never_refused(tmp_path, st_engine, build, harnesses,
                                                                              words, count):
    """H10: installed, exit 0; the warnings that hold the words — and none at all in the control. The profile is
    named: a block at home makes a new repository's default a refusal (N7)."""
    world = given_a_project(tmp_path, st_engine)
    build(world)

    answer = when_installed(world, "--profile", "in-repo", "--harness", harnesses)

    assert (answer["rc"], answer["status"], said_of(answer, words) if words else len(answer["warnings"])) == (
        0, "installed", count), answer


def test_the_32_kib_cap_is_said_of_project_docs_only(tmp_path, st_engine):
    """K22: a block at the end of a 40,000-byte HOME `AGENTS.md` is no project doc past Codex's cap — nothing said."""
    world = given_a_project(tmp_path, st_engine)
    _write(world.codex_home / "AGENTS.md", ("y" * 79 + "\n") * 500)
    outside = world.base / "outside"
    outside.mkdir()

    answer = when_installed(world, "--harness", CODEX_ONLY, cwd=outside)

    assert (answer["status"], answer["profile"]["name"], said_of(answer, "bytes of project docs")) == (
        "installed", "zero-footprint", 0), answer


def test_a_check_says_nothing_of_a_file_that_holds_no_block_yet(tmp_path, st_engine):
    """`st-tracking install --check` speaks of the disk as it is, not of what an install would write."""
    world = given_a_project(tmp_path, st_engine)
    _write(world.project / "AGENTS.override.md", "mine\n")

    check = when_installed(world, "--check", "--harness", CODEX_ONLY)
    install = when_installed(world, "--harness", CODEX_ONLY)

    assert (check.get("status"), said_of(check, "instead of"), install.get("status"),
            said_of(install, "instead of")) == ("differs", 0, "installed", 1), install


# ==== what Claude Code reads on its own in a clone on a store (N2, check 4.1-4 V2; a state → verdict family) ============

def an_agents_md_holding_v11_and_no_claude_md(world: World) -> None:
    _write(world.project / "AGENTS.md", f"theirs\n{V11_BLOCK}\n")


def and_a_claude_md_beside_it(world: World) -> None:
    an_agents_md_holding_v11_and_no_claude_md(world)
    _write(world.project / "CLAUDE.md", "mine\n")


def an_agents_md_importing_a_file_holding_v11(world: World) -> None:
    """No `CLAUDE.md`; `AGENTS.md` holds no block and imports `inc/old.md`, which holds a v11 one."""
    _write(world.project / "AGENTS.md", "theirs\n@inc/old.md\n")
    _write(world.project / "inc" / "old.md", f"{V11_BLOCK}\n")


#: The world, the file below the project whose old block is named, and how many warnings name it.
READ_ON_ITS_OWN = [
    pytest.param(an_agents_md_holding_v11_and_no_claude_md, "AGENTS.md", 1,
                 id="claude-code-reads-agents-md-on-its-own"),
    pytest.param(and_a_claude_md_beside_it, "AGENTS.md", 0, id="a-claude-md-silences-it"),
    pytest.param(an_agents_md_importing_a_file_holding_v11, "inc/old.md", 1,
                 id="D02-and-what-agents-md-imports"),
]


@pytest.mark.parametrize("build, named, count", READ_ON_ITS_OWN)
def test_in_a_clone_on_a_store_the_agents_md_claude_code_reads_on_its_own_is_said(tmp_path, st_engine, build, named,
                                                                                   count):
    """Zero-footprint: with no `CLAUDE.md` in the clone Claude Code reads its `AGENTS.md` and what it imports (N2,
    drift D02 of check 4.1-5), and the old block there is named by the install and by the check; a `CLAUDE.md` beside
    it silences it, and nothing names it."""
    world = given_a_project(tmp_path, st_engine)
    build(world)
    pointed = world.answer("st-tracking", "init", "--external", str(world.base / "store"))

    installed = when_installed(world, "--harness", CLAUDE_ONLY)
    checked = when_installed(world, "--check", "--harness", CLAUDE_ONLY)

    held = str(world.project / named)
    assert (pointed["status"], installed["status"], installed["profile"]["name"], said_of(installed, held),
            said_of(checked, held), said_of(installed, f"{held} holds v11, not this package's text: "
                                                       f"{BY_HAND_IN_THE_CLONE}")) == (
        "created", "installed", "zero-footprint", count, count, count), installed


# ==== CLAUDE_CONFIG_DIR, and a link outside the repository (stories) ===================================================

def test_claude_config_dir_holds_claude_codes_home_rules_and_skills(tmp_path, st_engine):
    """H8: outside any repository, `CLAUDE_CONFIG_DIR` set — the rules and both skills there, nothing in `~/.claude`."""
    world = given_a_project(tmp_path, st_engine)
    config = world.base / "claude-config"
    outside = world.base / "outside"
    outside.mkdir()

    answer = when_installed(world, "--harness", CLAUDE_ONLY, env=dict(world.env, CLAUDE_CONFIG_DIR=str(config)),
                            cwd=outside)

    placed = sorted(p["path"] for p in answer.get("placements", []))
    assert (answer["status"], placed, (world.home / ".claude").exists()) == (
        "installed", sorted([str(config / "CLAUDE.md"), *(str(config / "skills" / name / "SKILL.md") for name in SKILLS)]),
        False), answer


def test_a_rules_file_written_through_a_link_outside_the_repository_is_named(tmp_path, st_engine):
    """H9, F8: `CLAUDE.md` a link to another repository's `CLAUDE.md` — written at its target, which the placement
    names as `written_at` and a warning says."""
    world = given_a_project(tmp_path, st_engine)
    other = world.base / "other" / "CLAUDE.md"
    _write(other, "theirs\n")
    (world.project / "CLAUDE.md").symlink_to(other)

    answer = when_installed(world, "--harness", CLAUDE_ONLY)

    rules = [p for p in answer.get("placements", []) if p["kind"] == "rules"]
    assert ([(p["path"], p.get("written_at")) for p in rules], said_of(answer, f"wrote at its target, {other}"),
            other.read_text(encoding="utf-8")) == (
        [(str(world.project / "CLAUDE.md"), str(other))], 1, f"theirs\n\n{BLOCK}\n"), answer
