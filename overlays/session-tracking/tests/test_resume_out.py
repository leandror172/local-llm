"""`st-resume [ARC] --out`: the summary written to a file in the tracking root's ignored folder, and an answer that says
where each part of it is (session-arcs step 4.2; AB-D37 (2), the proposal's § B).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- the summary in its file — a story that varies a SEQUENCE (the summary, then `--out`, then the summary again):
  `given_ / when_ / then_`, in four layouts — schema 1 in `.claude/`, schema 2 in `.tracking/`, an arc there, an
  external store with an arc;
- the `!` lines and a sync tool's conflicted copy beside the two files `--out` writes — a story, in the two arc layouts;
- a handoff after `--out` — a story, in the three schema-2 layouts;
- `--out` beside `--region`, a refused summary, and the section names of one schema-1 summary — structural one-offs,
  imperative on purpose.

Every command runs through the real launchers (`conftest.st_engine`) with HOME inside `tmp_path`; nothing here imports
the package's code, so on an engine without `--out` each test FAILS, it never ERRORS. Every world is built in the test's
body; a helper FAILS, it never ERRORS; the vocabulary lives here (the mutation tool copies one test file plus
conftest.py). The five real repositories are the proof's (`$P4/reports/4.2-3-out-report.md`), not this file's.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import sessiontracking

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

THE_STARTER = Path(sessiontracking.__file__).resolve().parent / "assets" / "starter"
STARTER = ["handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md"]
IGNORE = "!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
ALPHA, ZA = "alpha", "ZA"
DATE = "2026-12-17"
SCHEMA_1, IN_REPO, ON_AN_ARC, EXTERNAL = "schema-1", "in-repo", "arc", "external"
LAYOUTS = [SCHEMA_1, IN_REPO, ON_AN_ARC, EXTERNAL]
SCHEMA_2_LAYOUTS = [IN_REPO, ON_AN_ARC, EXTERNAL]
ARC_LAYOUTS = [ON_AN_ARC, EXTERNAL]
#: Not ASCII, so that the summary's bytes and characters differ.
STATUS = "the shared status → é\nsecond line\n"
#: A sync tool's conflicted copy of the shared context file.
COPY = "context-LAPTOP.md"

# The sentences, each by its own words.
OUT_WITH_REGION = "st-resume: --out writes the summary to a file and --region prints one region: give one of them\n"
SECTIONS_HEAD = "sections (their first and last line in the file, then the title):"
#: One row of the answer: the section's first and last line in the file, then its title.
ROW = re.compile(r"^(\d+)-(\d+) (.+)$")

SCHEMA_1_REGISTER = """\
version: 1
roles:
  log-entry:
    file: .claude/session-log.md
    locator: {type: structural, pattern: '^---$', occurrence: 1, position: after}
    write_mode: prepend
  current-status:
    file: .claude/session-context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
"""
SCHEMA_1_CONTEXT = "# Context\n\n<!-- ref:current-status -->\nthe status → é\n<!-- /ref:current-status -->\n"
SCHEMA_1_LOG = "# Session Log\n\n---\n\n## 2026-12-01 - Session 1: first\n\n### Next\n\n- go on\n"
#: Steps with a title and without one: an untitled step is named by its kind (and its role) — and so is a titled one
#: that printed no title (`title_on_empty: false` over a clean tree: its fallback alone — ONE line of the step's that
#: holds a line break, so two lines of the file).
SCHEMA_1_RESUME = """\
version: 1
steps:
  - kind: text
    lines: ["== RESUME {date} =="]
  - kind: region
    role: current-status
  - kind: log_next
    title: "-- last session --"
    fallback: "(no next)"
  - kind: git_status
    title: "-- uncommitted --"
    title_on_empty: false
    fallback: "(clean)\\n(nothing to commit)"
"""


# ---- the vocabulary: a project, its tracking root, the commands -----------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               HOME=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"))
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


class World:
    """A project, `my project` (a space in its path), its tracking root — `.claude/` (schema 1) or `.tracking/` in it,
    or the store `One Drive/tracking` beside it — and the arc its summary is for, if any; HOME inside ``tmp_path``."""

    def __init__(self, tmp_path: Path, engine: Path, layout: str):
        self.base, self.layout, self.home = tmp_path, layout, tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.project = tmp_path / "my project"
        external = layout == EXTERNAL
        self.root = (tmp_path / "One Drive" / "tracking" if external
                     else self.project / (".claude" if layout == SCHEMA_1 else ".tracking"))
        self.store = self.root if external else self.project
        self.arc = ALPHA if layout in ARC_LAYOUTS else None

    def run(self, *argv: str, cwd: Path = None) -> subprocess.CompletedProcess:
        """A command from the project (or ``cwd``); its stdout and stderr as BYTES."""
        return subprocess.run(list(argv), cwd=cwd or self.project, env=self.env, capture_output=True)

    def git(self, folder: Path, *args: str) -> str:
        done = self.run("git", *args, cwd=folder)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr!r}"
        return done.stdout.decode("utf-8")

    def answer(self, *argv: str) -> dict:
        """The JSON a command printed, with its exit code as ``rc``."""
        done = self.run(*argv)
        assert done.stdout.startswith(b"{"), f"no JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
        return {**json.loads(done.stdout), "rc": done.returncode}

    def out_file(self, arc: str = None) -> Path:
        """Where `--out` writes the summary: `<root>/local/resume.md`, `resume-<arc>.md` for an arc."""
        return self.root / "local" / ("resume.md" if arc is None else f"resume-{arc}.md")

    def commit_in_store(self, message: str, *paths: Path) -> None:
        self.git(self.store, "add", *(str(path.relative_to(self.store)) for path in paths))
        self.git(self.store, "commit", "-q", "-m", message)


def _a_project(world: World) -> None:
    world.project.mkdir(parents=True)
    world.git(world.project, "init", "-q", "-b", "main")
    _write(world.project / "code.txt", "0\n")
    world.git(world.project, "add", "code.txt")
    world.git(world.project, "commit", "-q", "-m", "init")


def _published(world: World) -> None:
    """`main` pushed to a bare remote beside the project, `origin/HEAD` naming it: `st-arc start`'s branch point."""
    remote = world.base / "remote.git"
    world.git(world.base, "init", "-q", "--bare", str(remote))
    world.git(world.project, "remote", "add", "origin", str(remote))
    world.git(world.project, "push", "-q", "origin", "main")
    world.git(world.project, "remote", "set-head", "origin", "main")


def _the_schema_1_files(world: World) -> None:
    """A v11 project: `.claude/` holding a schema-1 register, its two files, a resume.yaml, and git ignoring
    `.claude/local/` — as the overlay installs it."""
    for name, text in (("handoff/registry.yaml", SCHEMA_1_REGISTER), ("session-context.md", SCHEMA_1_CONTEXT),
                       ("session-log.md", SCHEMA_1_LOG), ("resume.yaml", SCHEMA_1_RESUME)):
        _write(world.root / name, text)
    _write(world.project / ".gitignore", ".claude/local/\n")
    world.git(world.project, "add", ".claude", ".gitignore")
    world.git(world.project, "commit", "-q", "-m", "tracking files (schema 1)")


def _the_starter_in_the_project(world: World) -> None:
    _write(world.root / ".gitignore", IGNORE)
    for name in STARTER:
        _write(world.root / name, _text(THE_STARTER / name))
    world.git(world.project, "add", ".tracking")
    world.git(world.project, "commit", "-q", "-m", "tracking files (the starter)")


def _with_interior(text: str, key: str, new: str) -> str:
    opening, closing = f"<!-- ref:{key} -->", f"<!-- /ref:{key} -->"
    start = text.index("\n", text.index(opening)) + 1
    return text[:start] + new + text[text.index(closing):]


def _its_status(world: World) -> None:
    _write(world.root / "context.md", _with_interior(_text(world.root / "context.md"), "current-status", STATUS))
    world.commit_in_store("status", world.root / "context.md")


def given_a_world(tmp_path: Path, engine: Path, layout: str) -> World:
    """The project on `main`, published; its tracking root as the layout makes it — schema 1's files, or the starter's
    with a status committed; on an arc, `st-arc start alpha --key ZA`."""
    world = World(tmp_path, engine, layout)
    _a_project(world)
    if layout == SCHEMA_1:
        _the_schema_1_files(world)
    elif layout == EXTERNAL:
        made = world.answer("st-tracking", "init", "--external", str(world.root))
        assert (made["rc"], made["status"]) == (0, "created"), made
    else:
        _the_starter_in_the_project(world)
    if layout != SCHEMA_1:
        _its_status(world)
    _published(world)
    if world.arc:
        started = world.answer("st-arc", "start", ALPHA, "--key", ZA)
        assert started["status"] == "committed", started
    return world


def given_a_conflicted_copy(world: World) -> None:
    """A sync tool's copy of the shared context file beside it, untracked."""
    _write(world.root / COPY, _text(world.root / "context.md"))


def when_resumed(world: World, *flags: str, arc: str = None) -> subprocess.CompletedProcess:
    """`st-resume [ARC] --date <DATE> <flags>` — the arc ``arc``, else the world's own."""
    named = arc or world.arc
    return world.run("st-resume", *([named] if named else []), "--date", DATE, *flags)


def the_rows(answer: bytes) -> list:
    """The answer's section rows, ``(first, last, title)`` each, in order."""
    lines = answer.decode("utf-8").split("\n")
    rows = [ROW.match(line) for line in lines[lines.index(SECTIONS_HEAD) + 1:]]
    return [(int(row.group(1)), int(row.group(2)), row.group(3)) for row in rows if row is not None]


def the_bang_lines(text: bytes) -> list:
    """The lines of ``text`` that start with `!`, in order."""
    return [line for line in text.decode("utf-8").split("\n") if line.startswith("!")]


def a_draft_filled(world: World) -> Path:
    """`st-handoff --draft`, which must write; the file it names, with the minimum an author types."""
    drafted = world.answer("st-handoff", "--draft", *(["--arc", world.arc] if world.arc else []))
    assert (drafted["rc"], drafted["status"]) == (0, "draft_written"), drafted
    path = Path(drafted["path"])
    text = _text(path).replace("session_title:\n", "session_title: A session\n", 1)
    text = text.replace("### summary\n\n", "### summary\nOne paragraph.\n\n", 1)
    text = text.replace("### what_was_done\n\n", "### what_was_done\n- something\n\n", 1)
    _write(path, text if world.arc else text.replace("### next\n\n", "### next\n- go on\n\n", 1))
    return path


def when_handed_off(world: World, path: Path) -> dict:
    """Staged and promoted; the stage must answer `stage_ok`. The promote's answer."""
    staged = world.answer("st-handoff", "--payload", str(path), *(["--arc", world.arc] if world.arc else []))
    assert (staged["rc"], staged["status"]) == (0, "stage_ok"), staged
    return world.answer("st-handoff", "--id", staged["handle"])


# ---- the verdicts ---------------------------------------------------------------------------------------------------

def then_the_file_holds_what_it_prints(world: World, printed: subprocess.CompletedProcess,
                                       answered: subprocess.CompletedProcess) -> None:
    """
    Both commands exit 0 with nothing on stderr; the answer's first line names the file `--out` writes, and the file
    holds the very bytes the summary printed without `--out`.
    """
    assert printed.returncode == 0, f"Expected printed to return 0, got {printed.returncode}"
    assert answered.returncode == 0, f"Expected answered to return 0, got {answered.returncode}"
    assert not printed.stderr, f"Expected no stderr for printed, got {printed.stderr!r}"
    assert not answered.stderr, f"Expected no stderr for answered, got {answered.stderr!r}"
    first_line = answered.stdout.decode("utf-8").split("\n")[0]
    expected_path = world.out_file(world.arc)
    assert first_line == str(expected_path), f"Expected first line to be {expected_path}, got {first_line}"
    assert expected_path.is_file(), f"--out wrote no file at {expected_path}"
    assert expected_path.read_bytes() == printed.stdout, "File content does not match printed stdout"


def then_the_answer_says_its_size(printed: subprocess.CompletedProcess, answered: subprocess.CompletedProcess) -> None:
    """
    The answer's second line is the summary's size: its bytes, its characters once decoded as UTF-8, and its lines
    (the LF it holds).
    """
    answer_lines = answered.stdout.decode("utf-8").split("\n")
    assert len(answer_lines) >= 2, f"Answer does not have at least two lines: {answer_lines}"
    summary, lf = printed.stdout, b"\n"
    expected_line = f"{len(summary)} bytes, {len(summary.decode('utf-8'))} characters, {summary.count(lf)} lines"
    assert answer_lines[1] == expected_line, f"Expected second line: '{expected_line}', but got: '{answer_lines[1]}'"


def then_every_section_lands_on_its_title(printed: subprocess.CompletedProcess,
                                          answered: subprocess.CompletedProcess) -> None:
    """Each section row of the answer covers the summary's lines in order, with no gap and no overlap, from the first
    line to the last; a title that is no step's kind in parentheses is the text of its section's first line.
    """
    rows = the_rows(answered.stdout)
    summary_lines = printed.stdout.decode("utf-8").split("\n")
    total_lines = len(summary_lines) - 1  # the "" after the final LF is no line
    assert rows, "There should be at least one section row."
    previous_last = 0
    for first, last, title in rows:
        assert first == previous_last + 1, f"Row starts at {first} but the previous ended at {previous_last}."
        assert first <= last, f"First line ({first}) should be less than or equal to last line ({last})."
        if not title.startswith("("):
            assert summary_lines[first - 1] == title, f"Title {title!r} is not line {first}: {summary_lines[first - 1]!r}"
        previous_last = last
    assert previous_last == total_lines, f"The last row ends at {previous_last}, the summary has {total_lines} lines."


def then_every_bang_line_is_repeated(printed: subprocess.CompletedProcess, answered: subprocess.CompletedProcess) -> None:
    """
    The lines of the answer that start with "!" equal, in order, the lines of the summary that start with "!".
    """
    printed_bang_lines = the_bang_lines(printed.stdout)
    answered_bang_lines = the_bang_lines(answered.stdout)
    assert printed_bang_lines == answered_bang_lines, (
        f"Expected bang lines in answer to match those in summary. "
        f"Summary: {printed_bang_lines}, Answer: {answered_bang_lines}"
    )


def then_its_bang_lines_name_the_copy_alone(answered: subprocess.CompletedProcess) -> None:
    """
    The answer's "!" lines are not empty; at least one names the conflicted copy; none names a file `--out` wrote.
    """
    bang_lines = the_bang_lines(answered.stdout)
    assert bang_lines, "The answer repeats no '!' line."
    assert any(COPY in line for line in bang_lines), (
        f"At least one '!' line must name the copy '{COPY}'. Found lines: {bang_lines}"
    )
    assert not any("resume.md" in line or f"resume-{ALPHA}.md" in line for line in bang_lines), (
        f"No '!' line should name 'resume.md' or 'resume-{ALPHA}.md'. Found lines: {bang_lines}"
    )


def then_the_summary_is_as_it_was(before: subprocess.CompletedProcess, after: subprocess.CompletedProcess) -> None:
    """
    The summary printed after `--out` is the one printed before it: same returncode, stdout and stderr — a file
    `--out` wrote that git did not ignore would show in the summary's own uncommitted-changes step.
    """
    assert before.returncode == after.returncode, (
        f"Expected the same return code before and after --out. Before: {before.returncode}, After: {after.returncode}"
    )
    assert before.stdout == after.stdout, (
        f"Expected the same stdout before and after --out. "
        f"Before: {before.stdout.decode()}, After: {after.stdout.decode()}"
    )
    assert before.stderr == after.stderr, (
        f"Expected the same stderr before and after --out. "
        f"Before: {before.stderr.decode()}, After: {after.stderr.decode()}"
    )


def then_git_ignores_it(world: World, path: Path) -> None:
    """`git check-ignore -q <path>` exits 0 in the repository the tracking files commit in, and that repository's
    status names nothing under `local/`.
    """
    ignored = world.run("git", "check-ignore", "-q", str(path), cwd=world.store)
    assert ignored.returncode == 0, f"git does not ignore {path}: {ignored.returncode} {ignored.stderr!r}"
    status_output = world.git(world.store, "status", "--porcelain", "--untracked-files=all")
    assert not any("local/" in line for line in status_output.splitlines()), f"git lists local/: {status_output}"


def then_committed_without_the_file(world: World, promoted: dict, path: Path) -> None:
    """The promote committed; the store's last commit names nothing under `local/`; and the file `--out` wrote is
    still there.
    """
    assert (promoted["rc"], promoted["status"]) == (0, "committed"), f"Promotion failed: {promoted}"
    commit_output = world.git(world.store, "show", "--name-only", "--format=", "HEAD")
    assert not any("local/" in line for line in commit_output.splitlines()), f"local/ in the commit: {commit_output}"
    assert path.is_file(), f"File does not exist after promotion: {path}"


# ---- the summary in its file: a story, in every layout ---------------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_out_writes_what_the_summary_prints_and_says_where_each_part_is(tmp_path, st_engine, layout):
    """
    `--out` writes the summary's very bytes where the tracking root's git ignores them, says its size and where each
    section and every `!` line is — and the summary printed after it is the one printed before.
    """
    world = given_a_world(tmp_path, st_engine, layout)

    before = when_resumed(world)
    answered = when_resumed(world, "--out")
    after = when_resumed(world)

    then_the_file_holds_what_it_prints(world, before, answered)
    then_the_answer_says_its_size(before, answered)
    then_every_section_lands_on_its_title(before, answered)
    then_every_bang_line_is_repeated(before, answered)
    then_the_summary_is_as_it_was(before, after)
    then_git_ignores_it(world, world.out_file(world.arc))


# ---- the `!` lines, and the conflicted copy beside the two files: a story, in the arc layouts -------------------------

@pytest.mark.parametrize("layout", ARC_LAYOUTS)
def test_the_files_out_writes_are_no_conflicted_copies_and_its_bang_lines_are_repeated(tmp_path, st_engine, layout):
    """
    With `resume.md` and `resume-alpha.md` side by side and a planted conflicted copy, the summary's `!` lines name
    the copy alone, and `--out` repeats every one of them.
    """
    world = given_a_world(tmp_path, st_engine, layout)
    world.run("st-resume", "--date", DATE, "--out")
    when_resumed(world, "--out")
    assert world.out_file().is_file() and world.out_file(ALPHA).is_file(), "the two files do not lie side by side"
    given_a_conflicted_copy(world)

    printed = when_resumed(world)
    answered = when_resumed(world, "--out")

    then_every_bang_line_is_repeated(printed, answered)
    then_its_bang_lines_name_the_copy_alone(answered)


# ---- a handoff after `--out`: a story, in the schema-2 layouts ---------------------------------------------------------

@pytest.mark.parametrize("layout", SCHEMA_2_LAYOUTS)
def test_a_handoff_after_out_commits_without_its_file(tmp_path, st_engine, layout):
    """
    The file `--out` wrote is no uncommitted change for a handoff: a draft filled and handed off commits, and the
    commit holds nothing of `local/`.
    """
    world = given_a_world(tmp_path, st_engine, layout)
    when_resumed(world, "--out")

    path = a_draft_filled(world)
    promoted = when_handed_off(world, path)

    then_committed_without_the_file(world, promoted, world.out_file(world.arc))


# ---- the structural one-offs ----------------------------------------------------------------------------------------

def test_out_with_region_is_refused_in_one_sentence_and_nothing_is_written(tmp_path, st_engine):
    """Test that using --out and --region together is refused with a specific message."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    done = when_resumed(world, "--out", "--region", "current-status")
    assert (done.returncode, done.stdout, done.stderr.decode("utf-8")) == (2, b"", OUT_WITH_REGION)
    assert not (world.root / "local").exists()


def test_a_summary_that_is_refused_is_refused_alike_with_out_and_writes_nothing(tmp_path, st_engine):
    """Test that a summary for a non-existent arc is refused with the same message for --out and --no-out."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    plain = world.run("st-resume", "nosuch", "--date", DATE)
    out = world.run("st-resume", "nosuch", "--date", DATE, "--out")
    assert plain.returncode == 2
    assert (out.returncode, out.stdout, out.stderr) == (plain.returncode, plain.stdout, plain.stderr)
    assert not world.out_file("nosuch").exists()
    assert not world.out_file().exists()


def test_out_never_makes_the_tracking_root_and_says_it_could_not_write(tmp_path, st_engine):
    """
    An external store's folder moved away, the summary asked with --config and --registry naming the moved files:
    the summary is made, `--out` has no tracking root to write into — it says so, and makes none.
    """
    world = given_a_world(tmp_path, st_engine, EXTERNAL)
    moved = world.base / "moved"
    world.root.rename(moved)
    _write(moved / "text-only.yaml", 'version: 1\nsteps:\n  - kind: text\n    lines: ["== RESUME {date} =="]\n')

    done = world.run("st-resume", "--date", DATE, "--config", str(moved / "text-only.yaml"),
                     "--registry", str(moved / "handoff" / "registry.yaml"), "--out")

    assert done.returncode == 2
    assert done.stdout == b""
    assert done.stderr.decode("utf-8") == (f"st-resume: the summary could not be written to "
                                           f"{world.root / 'local' / 'resume.md'}: No such file or directory\n")
    assert not world.root.exists()


def test_a_schema_1_summary_names_each_section_by_its_title_or_by_its_kind(tmp_path, st_engine):
    """Test that a schema-1 summary correctly names each section by its title or kind."""
    world = given_a_world(tmp_path, st_engine, SCHEMA_1)
    answered = when_resumed(world, "--out")
    assert answered.returncode == 0
    assert the_rows(answered.stdout) == [(1, 1, "(text)"), (2, 2, "(region current-status)"),
                                         (3, 7, "-- last session --"), (8, 9, "(git_status)")]


def test_out_repeats_the_engines_own_bang_lines_never_a_regions_line_that_starts_with_one(tmp_path, st_engine):
    """C11 (4.2-5, mend 13): a status line the author wrote that starts with `!` (an image) is printed in the summary
    and NOT repeated by `--out`; the engine's own `!` line — a conflicted copy's — is."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    image, context = "![diagram](d.png)", world.root / "context.md"
    _write(context, _with_interior(_text(context), "current-status", f"{image}\n{STATUS}"))
    world.commit_in_store("an image in the status", context)
    given_a_conflicted_copy(world)

    printed, answered = when_resumed(world), when_resumed(world, "--out")
    assert image in the_bang_lines(printed.stdout), printed.stdout
    repeated = the_bang_lines(answered.stdout)
    assert repeated and image not in repeated and all(COPY in line for line in repeated), repeated
