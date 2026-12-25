"""`log_next` under an arc shows the ARC's Next (the Phase 2 Exit's finding 1; ruled by the user,
2026-12-09).

An arc keeps its Next in a REGION of its context file — the handoff refuses a `next` slot in an arc's
entry (AB-D19; `handoff/payload.py`, `_entry_errors`) — so under register schema 2 the step reads it
there. The contract:

1. an arc named, and a `role:` on the step: the newest entry's heading line, then `### Next`, then the
   interior of the region that role names — read where a `region` step reads an arc role: the working
   tree, or the arc's ref when the arc is read from one;
2. a `role:` the register lacks, or one that is not `scope: arc`, is a config error, arc named or not,
   in words that say what to name instead — a schema-1 `role: log-entry` carried over unchanged must
   fail loudly, not silently drop the Next;
3. no `role:`: with no arc named, as before; under an arc, the heading line and ONE line saying the
   arc's Next is not shown and what to add;
4. no arc named: the newest no-arc entry's heading and its own `### Next` — the role checked, not read;
5. edges: an empty Next region (as `st-arc start` scaffolds it) → the heading line alone; no entry yet
   but a Next → the `### Next` lines alone; neither → the step's fallback; an entry that cannot be read
   is said in the heading's place.

Schema 1 does not move (the control that stays green on the previous engine). Through the real
launchers (`conftest.st_engine`), PATH and cwd pinned, on a scratch repository per test; the fixture
arc key starts with `Z`. Self-contained on purpose — the mutation tool copies one test file plus
conftest.py.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTRY = """\
version: 2
roles:
  current-status:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  arc-next:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: next}
    write_mode: replace
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
"""
#: The same register with no arc-scoped role at all.
REGISTRY_WITHOUT_ARC_ROLES = REGISTRY[:REGISTRY.index("  arc-next:")]
TRACK = ".claude"
SHARED_CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"

ALPHA, KEY = "alpha", "ZA"
ARC_CONTEXT = f"{TRACK}/arcs/{ALPHA}/context.md"
ARC_SESSIONS = f"{TRACK}/arcs/{ALPHA}/sessions"
LAST, NO_ENTRY = "-- last session --", "(no entry yet)"
ARC_NEXT = ["- ZA: finish the slice", "- ZA: then measure it"]
OUTSIDE_NEXT = ["- outside: the next thing"]
NEXT = "### Next"

# What the step is told to read: the arc-scoped role that holds an arc's Next, a role the register
# lacks (the schema-1 default, carried over), a shared role, or nothing.
THE_ARCS_NEXT, A_SCHEMA_1_ROLE, A_SHARED_ROLE, NO_ROLE = "arc-next", "log-entry", "current-status", None

# The step's own words.
NOT_DEFINED = "resume step log_next names register role 'log-entry', which this repo's register does not define."
NOT_AN_ARCS = "resume step log_next names register role 'current-status', which is `scope: shared`, not an arc's."
WHERE_IT_IS = "Under register schema 2 an arc keeps its Next in its context file, not in a session entry:"
WHAT_TO_NAME = ("name the `scope: arc` role that holds an arc's Next — this register's arc-scoped roles: "
                "arc-next, arc-status.")
WHAT_TO_ADD = ("name the `scope: arc` role that holds an arc's Next — this register has no arc-scoped role: "
               "add one to .claude/handoff/registry.yaml.")
NO_ROLE_LINE = ("(arc 'alpha' keeps its Next in its context file, and this log_next step names no role to read "
                "it from: add `role:` naming the arc-scoped role that holds it — this register's arc-scoped "
                "roles: arc-next, arc-status)")


def _env(engine: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def resume_yaml(role) -> str:
    """The step list: the shared status, then `log_next` naming ``role`` (none when ``None``)."""
    names = f"    role: {role}\n" if role else ""
    return ("version: 1\nsteps:\n"
            '  - kind: region\n    role: current-status\n    title: "-- shared --"\n'
            f'  - kind: log_next\n{names}    title: "{LAST}"\n    fallback: "{NO_ENTRY}"\n')


def _payload(title: str, *, next_items=(), blocks: str = "") -> str:
    """A handoff payload. Every entry carries a Gotchas section AFTER its Next: a Next that ran on to
    the end of the entry would show it."""
    next_slot = "### next\n" + "".join(f"{item}\n" for item in next_items) + "\n" if next_items else ""
    return (f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\n{title}.\n\n"
            f"### what_was_done\n- worked\n\n{next_slot}### gotchas\n- a gotcha after the Next\n\n{blocks}")


class Story:
    """One scratch repository on `main`, with a schema-2 register whose arc roles include `arc-next`."""

    def __init__(self, repo: Path, engine: Path, registry: str = REGISTRY):
        self.repo, self.env = repo, _env(engine)
        repo.mkdir(parents=True)
        _write(repo / TRACK / "handoff" / "registry.yaml", registry)
        _write(repo / TRACK / "resume.yaml", resume_yaml(THE_ARCS_NEXT))
        _write(repo / TRACK / "context.md", SHARED_CONTEXT)
        _write(repo / ".gitignore", f"{TRACK}/local/\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", TRACK, ".gitignore")
        self.git("commit", "-q", "-m", "tracking")

    # -- the commands --
    def run(self, *command: str) -> subprocess.CompletedProcess:
        return subprocess.run(list(command), cwd=self.repo, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str) -> subprocess.CompletedProcess:
        done = self.run("git", *args)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}{done.stdout}"
        return done

    def start_the_arc(self) -> None:
        """`st-arc start` from `main`: the checkout moves to the arc's new branch."""
        done = self.run("st-arc", "start", ALPHA, "--key", KEY, "--from", "main")
        assert done.returncode == 0 and json.loads(done.stdout)["status"] == "committed", done.stdout + done.stderr

    def hand_off(self, title: str, *, arc: str = None, arc_next=None, next_items=()) -> None:
        """A handoff — of ``arc``, writing its Next region when ``arc_next`` is given — or, with no arc, a
        session outside any arc with its own ``next_items``."""
        blocks = ""
        if arc_next is not None:
            base = self.run("st-resume", "--region", THE_ARCS_NEXT, "--arc", arc).stdout.splitlines()[0][len("base: "):]
            blocks = f"## role: {THE_ARCS_NEXT} base: {base}\n" + "".join(f"{line}\n" for line in arc_next)
        payload = self.repo / TRACK / "local" / "pending.md"
        _write(payload, _payload(title, next_items=next_items, blocks=blocks))
        staged = json.loads(self.run("st-handoff", "--payload", str(payload), *(["--arc", arc] if arc else [])).stdout)
        assert staged["status"] == "stage_ok", staged
        done = json.loads(self.run("st-handoff", "--id", staged["handle"]).stdout)
        assert done["status"] == "committed", done

    def the_step_names(self, role) -> None:
        _write(self.repo / TRACK / "resume.yaml", resume_yaml(role))

    def write_the_arcs_next_by_hand(self, text: str) -> None:
        context = self.repo / ARC_CONTEXT
        old = context.read_bytes().decode("utf-8")
        start, end = old.index("<!-- arc:next -->\n") + len("<!-- arc:next -->\n"), old.index("<!-- /arc:next -->")
        _write(context, old[:start] + text + old[end:])

    def put_an_entry(self, name: str, text: str) -> None:
        _write(self.repo / ARC_SESSIONS / name, text)

    # -- what st-resume says --
    def summary(self, *argv: str) -> list:
        done = self.run("st-resume", *argv)
        assert (done.returncode, done.stderr) == (0, ""), done.stderr
        return done.stdout.splitlines()

    def last_session(self, *argv: str) -> list:
        """What the summary prints under the `log_next` step's title — the last step, so to the end."""
        lines = self.summary(*argv)
        return lines[lines.index(LAST) + 1:]

    def refusal(self, *argv: str) -> str:
        done = self.run("st-resume", *argv)
        assert (done.returncode, done.stdout) == (2, ""), done.stdout + done.stderr
        return done.stderr


@pytest.fixture
def story(tmp_path, st_engine) -> Story:
    return Story(tmp_path / "proj", st_engine)


def is_the_heading_of(line: str, handle: str, title: str) -> bool:
    """``## <date> - <handle>: <title>`` — the date is the day the entry was written."""
    return re.fullmatch(rf"## \d{{4}}-\d\d-\d\d - {re.escape(handle)}: {re.escape(title)}", line) is not None


# ---- 1. an arc named, the step naming the arc's Next role -------------------------------------------

def test_an_arcs_last_session_is_its_newest_entrys_heading_then_the_arcs_next(story):
    story.start_the_arc()
    story.hand_off("First", arc=ALPHA, arc_next=["- ZA: an older Next"])
    story.hand_off("Second", arc=ALPHA, arc_next=ARC_NEXT)

    shown = story.last_session(ALPHA)

    assert is_the_heading_of(shown[0], "ZA#2", "Second"), shown
    assert shown[1:] == [NEXT, *ARC_NEXT]


def test_an_arc_read_from_its_branch_has_its_next_read_from_there_too(story):
    story.start_the_arc()
    story.hand_off("First", arc=ALPHA, arc_next=ARC_NEXT)
    story.git("checkout", "-q", "main")

    lines = story.summary(ALPHA)
    shown = lines[lines.index(LAST) + 1:]

    assert not (story.repo / TRACK / "arcs").exists()  # the control: main does not hold the arc
    assert any("read from refs/heads/alpha" in line for line in lines)
    assert is_the_heading_of(shown[0], "ZA#1", "First") and shown[1:] == [NEXT, *ARC_NEXT]


def test_the_working_tree_is_read_when_it_holds_the_arc(story):
    """A Next written by hand and not committed yet: the region step's reader reads the working tree."""
    story.start_the_arc()
    story.hand_off("First", arc=ALPHA, arc_next=["- ZA: as committed"])
    story.write_the_arcs_next_by_hand("- ZA: as written since\n")

    assert story.last_session(ALPHA)[1:] == [NEXT, "- ZA: as written since"]


# ---- 2. a role that is not an arc's Next role is a config error -------------------------------------

@pytest.mark.parametrize("arc", [ALPHA, None], ids=["arc-named", "no-arc"])
def test_a_role_the_register_lacks_is_refused_saying_what_to_name(story, arc):
    story.start_the_arc()
    story.the_step_names(A_SCHEMA_1_ROLE)

    said = story.refusal(*([arc] if arc else []))

    assert said.startswith("st-resume: ") and NOT_DEFINED in said and WHERE_IT_IS in said and WHAT_TO_NAME in said, said


@pytest.mark.parametrize("arc", [ALPHA, None], ids=["arc-named", "no-arc"])
def test_a_role_that_is_not_arc_scoped_is_refused_saying_what_to_name(story, arc):
    story.start_the_arc()
    story.the_step_names(A_SHARED_ROLE)

    said = story.refusal(*([arc] if arc else []))

    assert NOT_AN_ARCS in said and WHERE_IT_IS in said and WHAT_TO_NAME in said, said


def test_a_register_with_no_arc_scoped_role_is_told_to_add_one(tmp_path, st_engine):
    story = Story(tmp_path / "proj", st_engine, registry=REGISTRY_WITHOUT_ARC_ROLES)
    story.the_step_names(A_SCHEMA_1_ROLE)

    said = story.refusal()

    assert NOT_DEFINED in said and WHAT_TO_ADD in said, said


# ---- 3. no role on the step ------------------------------------------------------------------------

def test_with_no_role_an_arcs_last_session_says_its_next_is_not_shown_and_what_to_add(story):
    story.start_the_arc()
    story.hand_off("First", arc=ALPHA, arc_next=ARC_NEXT)
    story.the_step_names(NO_ROLE)

    shown = story.last_session(ALPHA)

    assert is_the_heading_of(shown[0], "ZA#1", "First") and shown[1:] == [NO_ROLE_LINE], shown


def test_with_no_role_and_no_entry_yet_an_arc_still_says_its_next_is_not_shown(story):
    story.start_the_arc()
    story.the_step_names(NO_ROLE)

    assert story.last_session(ALPHA) == [NO_ROLE_LINE]


def test_with_no_role_and_no_arc_the_no_arc_entrys_own_next_is_shown(story):
    story.hand_off("Outside", next_items=OUTSIDE_NEXT)
    story.the_step_names(NO_ROLE)

    shown = story.last_session()

    assert is_the_heading_of(shown[0], "s1", "Outside") and shown[1:] == [NEXT, "", *OUTSIDE_NEXT], shown


# ---- 4. no arc named --------------------------------------------------------------------------------

def test_with_no_arc_named_the_arcs_next_role_is_checked_not_read(story):
    """The same output as with no role: the newest no-arc entry and its own Next."""
    story.hand_off("Outside", next_items=OUTSIDE_NEXT)

    shown = story.last_session()

    assert is_the_heading_of(shown[0], "s1", "Outside") and shown[1:] == [NEXT, "", *OUTSIDE_NEXT], shown


# ---- 5. the edges -----------------------------------------------------------------------------------

def test_an_empty_next_region_as_start_scaffolds_it_shows_the_heading_alone(story):
    story.start_the_arc()
    story.hand_off("First", arc=ALPHA)  # writes no Next: the region stays as `st-arc start` made it

    shown = story.last_session(ALPHA)

    assert len(shown) == 1 and is_the_heading_of(shown[0], "ZA#1", "First"), shown


def test_a_next_region_of_blank_lines_only_is_an_empty_one(story):
    story.start_the_arc()
    story.hand_off("First", arc=ALPHA)
    story.write_the_arcs_next_by_hand("   \n\n")

    shown = story.last_session(ALPHA)

    assert len(shown) == 1 and is_the_heading_of(shown[0], "ZA#1", "First"), shown


def test_no_entry_yet_but_a_next_shows_the_next_lines_alone(story):
    story.start_the_arc()
    story.write_the_arcs_next_by_hand("- ZA: before the first handoff\n")

    assert story.last_session(ALPHA) == [NEXT, "- ZA: before the first handoff"]


def test_no_entry_and_no_next_prints_the_steps_fallback(story):
    story.start_the_arc()

    assert story.last_session(ALPHA) == [NO_ENTRY]


def test_an_entry_that_cannot_be_read_is_said_in_the_headings_place_and_the_next_still_follows(story):
    story.start_the_arc()
    story.hand_off("First", arc=ALPHA, arc_next=ARC_NEXT)
    story.put_an_entry("002-broken.md", "no frontmatter here\n")

    shown = story.last_session(ALPHA)

    assert shown[0].startswith(f"(the newest entry, {story.repo / ARC_SESSIONS / '002-broken.md'}, cannot be read: ")
    assert shown[1:] == [NEXT, *ARC_NEXT]


# ---- schema 1 does not move -------------------------------------------------------------------------

V1_REGISTRY = """\
version: 1
roles:
  log-entry:
    file: .claude/session-log.md
    locator: {type: structural, pattern: '^---$', occurrence: 1, position: after}
    write_mode: prepend
  current-status:
    file: .claude/context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
"""
V1_LOG = """\
# Session Log

**Current Session:** 3

---

## 2026-01-03 - Session 3: Third

### Context

- worked

### Next

- the next thing
- and the one after it

---
"""


def test_a_schema_1_register_still_reads_the_session_logs_next_through_its_role(tmp_path, st_engine):
    """The control: the step's `role:` names the log, as schema 1 always has."""
    repo = tmp_path / "v1"
    _write(repo / TRACK / "handoff" / "registry.yaml", V1_REGISTRY)
    _write(repo / TRACK / "resume.yaml", resume_yaml(A_SCHEMA_1_ROLE))
    _write(repo / TRACK / "context.md", SHARED_CONTEXT)
    _write(repo / TRACK / "session-log.md", V1_LOG)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, env=_env(st_engine), check=True)

    done = subprocess.run(["st-resume"], cwd=repo, env=_env(st_engine), capture_output=True, encoding="utf-8")

    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.splitlines() == ["-- shared --", "shared status", LAST, "## 2026-01-03 - Session 3: Third",
                                        NEXT, "", "- the next thing", "- and the one after it"]


# ---- the section's text, from its two parts (a pure function) -------------------------------------

HEADING = "## 2026-12-09 - ZA#3: Third"


def assembled(heading, region_lines) -> str:
    # Imported here, not at the top: the previous engine has no such function, and the launcher tests
    # above must still collect against it.
    from sessiontracking.resume.steps import arc_next_section
    return arc_next_section(heading, region_lines)


@pytest.mark.parametrize("heading, region_lines, text", [
    (HEADING, ["- one", "- two"], f"{HEADING}\n{NEXT}\n- one\n- two"),
    (HEADING, [], HEADING),
    (HEADING, ["", "   ", "\t"], HEADING),
    (None, ["- one"], f"{NEXT}\n- one"),
    (None, [], ""),
    (None, ["  ", ""], ""),
    (HEADING, ["- one", "", "- two", "", "  "], f"{HEADING}\n{NEXT}\n- one\n\n- two"),
    (HEADING, ["", "- one"], f"{HEADING}\n{NEXT}\n\n- one"),
    ("(the newest entry, x.md, cannot be read: no)", ["- one"], f"(the newest entry, x.md, cannot be read: no)\n{NEXT}\n- one"),
], ids=["heading-and-next", "empty-region", "blank-region", "next-alone", "neither", "neither-blank",
        "trailing-blanks-shed-inner-kept", "leading-blank-kept", "unreadable-entry-said"])
def test_the_section_is_the_heading_then_the_next_when_the_region_has_content(heading, region_lines, text):
    assert assembled(heading, region_lines) == text


def test_the_regions_lines_are_not_changed_in_place():
    region_lines = ["- one", ""]

    assembled(HEADING, region_lines)

    assert region_lines == ["- one", ""]
