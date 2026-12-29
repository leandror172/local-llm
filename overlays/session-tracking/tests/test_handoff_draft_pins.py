"""What `st-handoff --draft`, and the stage of a draft, decide and no other test sees (T-232, ground A; the gaps the
review of step 4.2 found, each measured open on 2026-12-24).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- what a draft holds before anybody types in it — its bullets, its seed, its sections, its warnings — and what the
  stage makes of one edit: a state → verdict family. No sequence, so no story: a builder of the state, the command,
  the answer whole;
- two sessions on one arc, two drafts side by side, a seed after a handoff — stories that vary a SEQUENCE of commands:
  `given_ / when_`, then the verdict;
- what a refusal leaves behind — one verdict, `everything_there_is`, which lists FOLDERS too and, under a store, the
  run folders in the clone's git folder: a list of files alone sees neither.

A draft is read BEFORE anything is typed wherever its seed is asked about: `filled` types over an empty slot, and would
hide an empty seed. Every command runs through the real launchers (`conftest.st_engine`) with HOME inside `tmp_path`.
Every world is built in the test's body; a helper FAILS, it never ERRORS; the vocabulary lives here (the mutation tool
copies one test file plus conftest.py).
"""

import hashlib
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
IN_REPO, ON_AN_ARC, EXTERNAL = "in-repo", "arc", "external"
LAYOUTS = [IN_REPO, ON_AN_ARC, EXTERNAL]
#: The one non-empty region of every world; every other block stays as the starter made it — EMPTY.
STATUS = "the shared status\nsecond line\n"
OPEN_TASKS = "- [ ] T-1 the first\n- [x] T-3 done\n"
#: The roles a draft on an arc holds, in its order: the entry, the ARC's regions, the shared ones, the task block.
ROLES_ON_AN_ARC = ["log-entry", "arc-status", "arc-next", "arc-reading-guide", "current-status", "reading-guide",
                   "quick-pointers", "active-decisions", "user-prefs", "arc-tasks-append"]
#: What harvest says when it finds no handoff to start after.
FALLBACK_NOTE = ("handoff-harvest: no 'chore(session-handoff): session ' commit found; falling back to last 20 "
                 "commits")
#: The draft's warning of an uncommitted path: ``<repository>: <names>`` in the braces.
UNCOMMITTED = ("uncommitted changes in {} — the stage refuses while a file its payload writes holds one: commit them "
               "there (or restore them) before staging")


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
    """A project, `my project` (a space in its path), its tracking root — `.tracking/` in it, or the store `One
    Drive/tracking` beside it — and the arc it hands off for, if any; HOME inside ``tmp_path``."""

    def __init__(self, tmp_path: Path, engine: Path, layout: str):
        self.base, self.home = tmp_path, tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.project = tmp_path / "my project"
        external = layout == EXTERNAL
        self.root = tmp_path / "One Drive" / "tracking" if external else self.project / ".tracking"
        #: The repository the tracking files are committed in.
        self.store = self.root if external else self.project
        #: Where the engine keeps its run folders: under a store, in the CLONE's git folder.
        self.runs = (self.project / ".git" / "session-tracking" if external else self.root / "local") / "handoff-runs"
        self.arc = None if layout == IN_REPO else ALPHA

    def run(self, *argv: str, cwd: Path = None) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd or self.project, env=self.env, capture_output=True,
                              encoding="utf-8")

    def git(self, folder: Path, *args: str) -> str:
        done = self.run("git", *args, cwd=folder)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def answer(self, *argv: str) -> dict:
        """The JSON a command printed, with its exit code as ``rc``."""
        done = self.run(*argv)
        assert done.stdout.startswith("{"), f"no JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
        return {**json.loads(done.stdout), "rc": done.returncode}

    def arc_args(self) -> list:
        return ["--arc", self.arc] if self.arc else []

    def context(self) -> Path:
        return self.root / "context.md"

    def home_of_its_sessions(self) -> Path:
        """The folder that holds `sessions/` — the arc's, or the tracking root outside any."""
        return self.root / "arcs" / ALPHA if self.arc else self.root

    def head(self) -> str:
        """The PROJECT's HEAD, whole."""
        return self.git(self.project, "rev-parse", "HEAD").strip()

    def commit_in_store(self, message: str, *paths: Path) -> None:
        self.git(self.store, "add", "--", *(str(path.relative_to(self.store)) for path in paths))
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


def _the_starter_in_the_project(world: World) -> None:
    _write(world.root / ".gitignore", IGNORE)
    for name in STARTER:
        _write(world.root / name, _text(THE_STARTER / name))
    world.git(world.project, "add", ".tracking")
    world.git(world.project, "commit", "-q", "-m", "tracking files (the starter)")


def _with_interior(text: str, key: str, new: str) -> str:
    start = text.index("\n", text.index(f"<!-- ref:{key} -->")) + 1
    return text[:start] + new + text[text.index(f"<!-- /ref:{key} -->"):]


def _its_status_and_tasks(world: World, status: str, tasks: str) -> None:
    shared_tasks = world.root / "tasks.md"
    _write(world.context(), _with_interior(_text(world.context()), "current-status", status))
    _write(shared_tasks, _with_interior(_text(shared_tasks), "backlog", tasks))
    world.commit_in_store("status and tasks", world.context(), shared_tasks)


def given_a_world(tmp_path: Path, engine: Path, layout: str, status: str = STATUS, tasks: str = OPEN_TASKS) -> World:
    """The project on `main`, published; its tracking root made as the layout makes it — the starter's files — with
    ``status`` and ``tasks`` committed; on an arc, `st-arc start alpha --key ZA` (its blocks all EMPTY). In-repo the
    project then holds three commits: `init`, `tracking files (the starter)`, `status and tasks`."""
    world = World(tmp_path, engine, layout)
    _a_project(world)
    if layout == EXTERNAL:
        made = world.answer("st-tracking", "init", "--external", str(world.root))
        assert (made["rc"], made["status"]) == (0, "created"), made
    else:
        _the_starter_in_the_project(world)
    _its_status_and_tasks(world, status, tasks)
    _published(world)
    if world.arc:
        started = world.answer("st-arc", "start", ALPHA, "--key", ZA)
        assert started["status"] == "committed", started
    return world


def when_drafted(world: World, *flags: str) -> dict:
    """`st-handoff --draft`, which must write one; its answer."""
    drafted = world.answer("st-handoff", "--draft", *world.arc_args(), *flags)
    assert (drafted["rc"], drafted["status"]) == (0, "draft_written"), drafted
    return drafted


def when_staged(world: World, path: Path) -> dict:
    return world.answer("st-handoff", "--payload", str(path), *world.arc_args())


def when_promoted(world: World, staged: dict) -> dict:
    return world.answer("st-handoff", "--id", staged["handle"])


def a_draft(world: World) -> Path:
    """The file of a draft just written, as it was written."""
    return Path(when_drafted(world)["path"])


def filled(text: str, world: World) -> str:
    """The minimum an author types: a title, a summary, a Next off an arc, a what_was_done when none was seeded."""
    text = text.replace("session_title:\n", "session_title: A session\n", 1)
    text = text.replace("### summary\n\n", "### summary\nOne paragraph.\n\n", 1)
    text = text.replace("### what_was_done\n\n", "### what_was_done\n- something\n\n", 1)
    return text if world.arc else text.replace("### next\n\n", "### next\n- go on\n\n", 1)


def a_filled_draft(world: World) -> Path:
    path = a_draft(world)
    _write(path, filled(_text(path), world))
    return path


def edited(path: Path, old: str, new: str) -> None:
    text = _text(path)
    assert old in text, f"{old!r} is not in the payload"
    _write(path, text.replace(old, new, 1))


def typed_in(path: Path, role: str, text: str) -> None:
    """``text`` typed at the start of ``role``'s section of the draft at ``path``."""
    whole = _text(path)
    header = re.search(rf"^## role: {re.escape(role)}( base: [0-9a-f]+)?\n", whole, re.MULTILINE)
    assert header, f"no section of {role} in the draft"
    _write(path, whole[:header.end()] + text + whole[header.end():])


def when_handed_off(world: World, path: Path) -> dict:
    """Staged and promoted, both of which must go through; the promote's answer."""
    staged = when_staged(world, path)
    assert (staged["rc"], staged["status"]) == (0, "stage_ok"), staged
    done = when_promoted(world, staged)
    assert (done["rc"], done["status"]) == (0, "committed"), done
    return done


def a_commit_in_the_project(world: World, subject: str) -> None:
    _write(world.project / "code.txt", f"{subject}\n")
    world.git(world.project, "commit", "-q", "-a", "-m", subject)


def the_slot(text: str, name: str) -> str:
    """What the draft ``text`` holds between the heading of the entry's slot ``name`` and the next heading."""
    found = re.search(rf"^### {name}\n(.*?)(?=^##)", text, re.MULTILINE | re.DOTALL)
    assert found, f"no slot {name} in the draft"
    return found.group(1)


def in_its_repository(world: World, name: str) -> str:
    """``<repository>: <path>`` — the repository that holds the tracking files, and the tracking path ``name`` as git
    names it there: from the repository's top, a folder with its `/`."""
    prefix = "" if world.store == world.root else ".tracking/"
    return f"{world.store}: {prefix}{name}"


def _below(top: Path) -> dict:
    """``top`` and everything under it: a file → its bytes' hash, a folder → "folder" (git's own folder left out);
    nothing where ``top`` is not there."""
    there = [top, *top.rglob("*")] if top.exists() else []
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "folder"
            for path in there if ".git" not in path.relative_to(top).parts}


def everything_there_is(world: World) -> dict:
    """What "nothing was written" compares: every file's bytes AND every folder under the project, the tracking root
    and the run folders — which under a store lie in the clone's git folder — and each repository's status and HEAD."""
    there = {}
    for top in (world.project, world.root, world.runs.parent):
        there.update(_below(top))
    for repo in (world.project, world.store):
        there[f"git of {repo}"] = (world.git(repo, "status", "--porcelain", "--untracked-files=all"),
                                   world.git(repo, "rev-parse", "HEAD"))
    return there


# ---- what a draft holds before anybody types in it ---------------------------------------------------------------------

def test_what_was_done_lists_every_commit_harvest_credits_the_newest_first(tmp_path, st_engine):
    """D2: the bullets are harvest's list — whole, and in its order. Read before anything is typed."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    bullets = the_slot(_text(a_draft(world)), "what_was_done")
    assert bullets == "- status and tasks\n- tracking files (the starter)\n- init\n\n"


def test_the_json_carries_what_harvest_said_beside_its_list(tmp_path, st_engine):
    """D2: with no handoff to start after, the JSON's seed names no boundary and holds harvest's note, whole."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    assert when_drafted(world)["seed"] == {"boundary": None, "count": 3, "notes": [FALLBACK_NOTE]}


def test_on_an_arc_the_arcs_own_regions_come_before_the_shared_ones(tmp_path, st_engine):
    """D3: the order of the draft's sections — the entry, the ARC's regions, the shared ones, the task block."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    assert list(when_drafted(world)["sections"]) == ROLES_ON_AN_ARC


def test_the_json_counts_the_drafts_bytes_not_its_characters(tmp_path, st_engine):
    """D3: `bytes` is the size of the file — with a letter outside ASCII in it, more than its characters."""
    world = given_a_world(tmp_path, st_engine, IN_REPO, status="a café\n")
    drafted = when_drafted(world)
    assert drafted["bytes"] == Path(drafted["path"]).stat().st_size


def test_the_next_task_id_is_one_past_the_highest_not_the_first_free(tmp_path, st_engine):
    """D3: a book that holds T-1 and T-9 offers T-10 — T-2 may be the id of a task long gone from the file."""
    world = given_a_world(tmp_path, st_engine, IN_REPO, tasks="- [ ] T-1 the first\n- [ ] T-9 much later\n")
    assert when_drafted(world)["next_task_ids"] == {"T": "T-10"}


def test_each_section_spans_from_its_role_line_to_the_line_before_the_next(tmp_path, st_engine):
    """D3: `sections` is what an editor opens the file by — lines counted from 1, the last section ending the file."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    drafted = when_drafted(world)
    lines, spans = _text(Path(drafted["path"])).splitlines(), drafted["sections"]
    firsts = [first for first, _ in spans.values()]
    assert [role for role, (first, _) in spans.items() if not lines[first - 1].startswith(f"## role: {role}")] == []
    assert [last + 1 for _, last in spans.values()] == [*firsts[1:], len(lines) + 1], spans


def test_after_a_handoff_the_seed_starts_at_its_commit(tmp_path, st_engine):
    """D2: outside any arc the JSON's boundary is the last handoff's own commit, whole, and harvest has no note."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    when_handed_off(world, a_filled_draft(world))
    the_handoffs_commit = world.head()
    a_commit_in_the_project(world, "more work")

    drafted = when_drafted(world)
    assert drafted["seed"] == {"boundary": the_handoffs_commit, "count": 1, "notes": []}
    assert the_slot(_text(Path(drafted["path"])), "what_was_done") == "- more work\n\n"


def test_an_amends_draft_names_no_seed(tmp_path, st_engine):
    """X-V3: an amend writes no entry, so its draft credits no commit — `seed` is null, though one came since."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    when_handed_off(world, a_filled_draft(world))
    a_commit_in_the_project(world, "more work")
    assert when_drafted(world, "--amend")["seed"] is None


def test_a_branch_with_no_commit_still_gets_its_draft_with_gits_own_words(tmp_path, st_engine):
    """X-V4: git lists nothing on an unborn branch — the draft is written, its seed empty, git's reason in the notes."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    world.git(world.project, "checkout", "-q", "--orphan", "empty")
    gits_words = world.run("git", "log").stderr.strip()
    assert "'empty'" in gits_words, gits_words
    assert when_drafted(world)["seed"] == {"boundary": None, "count": 0, "notes": [FALLBACK_NOTE, gits_words]}


# ---- what a draft warns of ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_draft_of_a_clean_world_and_its_stage_warn_of_nothing(tmp_path, st_engine, layout):
    """D6: a warning that is always there is read by nobody."""
    world = given_a_world(tmp_path, st_engine, layout)
    drafted = when_drafted(world)
    path = Path(drafted["path"])
    _write(path, filled(_text(path), world))
    staged = when_staged(world, path)
    assert staged["status"] == "stage_ok", staged
    assert {"the draft": drafted["warnings"], "the stage": staged["warnings"]} == {"the draft": [], "the stage": []}


def a_stray_session_file(world: World) -> None:
    _write(world.home_of_its_sessions() / "sessions" / "stray.md", "stray\n")


def the_arcs_record_edited_by_hand(world: World) -> None:
    record = world.home_of_its_sessions() / "arc.yaml"
    _write(record, _text(record) + "# a comment\n")


#: One uncommitted path, no other: (layout, what makes it, the path as git names it below the tracking root).
UNCOMMITTED_ALONE = [
    pytest.param(IN_REPO, a_stray_session_file, "sessions/", id="a-session-in-repo"),
    pytest.param(ON_AN_ARC, a_stray_session_file, "arcs/alpha/sessions/", id="a-session-arc"),
    pytest.param(EXTERNAL, a_stray_session_file, "arcs/alpha/sessions/", id="a-session-external"),
    pytest.param(ON_AN_ARC, the_arcs_record_edited_by_hand, "arcs/alpha/arc.yaml", id="the-record-arc"),
    pytest.param(EXTERNAL, the_arcs_record_edited_by_hand, "arcs/alpha/arc.yaml", id="the-record-external"),
]


@pytest.mark.parametrize("layout, made_dirty, name", UNCOMMITTED_ALONE)
def test_a_draft_warns_of_an_uncommitted_session_or_record_though_no_region_lives_there(tmp_path, st_engine, layout,
                                                                                         made_dirty, name):
    """D7 M21, K8: every handoff writes in `sessions/`, an arc's writes its `arc.yaml` too: each ALONE is warned of."""
    world = given_a_world(tmp_path, st_engine, layout)
    made_dirty(world)
    assert when_drafted(world)["warnings"] == [UNCOMMITTED.format(in_its_repository(world, name))]


def test_each_region_whose_file_is_gone_is_left_out_by_its_role_and_its_file(tmp_path, st_engine):
    """X-V6: an arc whose `context.md` is not there still gets a draft: one warning per role it leaves out."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    world.git(world.project, "rm", "-q", ".tracking/arcs/alpha/context.md")
    world.git(world.project, "commit", "-q", "-m", "the arc's regions gone")
    assert when_drafted(world)["warnings"] == [
        f"role '{role}' is left out of the draft: its file arcs/alpha/context.md is not there"
        for role in ("arc-status", "arc-next", "arc-reading-guide")]


def a_link_out_of_the_repository(world: World, name: str) -> None:
    """The tracking path ``name`` — a file, moved; or `sessions`, a folder that was not there — made a symbolic link
    to a place beside the project."""
    outside = world.base / "elsewhere" / name
    outside.parent.mkdir()
    if (world.root / name).exists():
        (world.root / name).rename(outside)
    else:
        outside.mkdir()
    (world.root / name).symlink_to(outside)


#: A tracking path that leads out of the repository: (its name, the stage's status, the stage's reason).
LEADING_OUT = [
    pytest.param("sessions", "failed", "precondition: {}", id="written-by-every-handoff"),
    pytest.param("context.md", "stage_ok", "", id="written-by-no-block-of-this-one"),
]


@pytest.mark.parametrize("name, status, reason", LEADING_OUT)
def test_a_tracking_path_that_leads_out_of_the_repository_is_said_by_the_draft(tmp_path, st_engine, name, status,
                                                                                reason):
    """K8: git cannot be asked of such a path. The draft is written and says so; the stage is refused only where its
    payload writes there."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    a_link_out_of_the_repository(world, name)
    cause = f"{world.root / name} is outside the store at {world.project}"
    drafted = when_drafted(world)
    assert drafted["warnings"] == [f"whether the tracking files are committed could not be asked: {cause}"]
    path = Path(drafted["path"])
    _write(path, filled(_text(path), world))
    staged = when_staged(world, path)
    assert (staged["status"], staged["reason"]) == (status, reason.format(cause)), staged


# ---- what the stage makes of one edit -----------------------------------------------------------------------------------

#: One edit of a filled draft that the stage refuses: (old text, new text, the whole reason).
REFUSED_ALONE = [
    pytest.param("## role: tasks-append\n", "## role: tasks-append\n## role: no-such-role\nx\n",
                 "unknown role: no-such-role", id="a-role-nobody-knows"),
    pytest.param("session_title: A session\n", "session_title:\n",
                 "session_title is required because it titles this session's entry", id="the-title-taken-out"),
]


@pytest.mark.parametrize("old, new, reason", REFUSED_ALONE)
def test_an_edited_draft_is_refused_for_its_edit_and_for_nothing_else(tmp_path, st_engine, old, new, reason):
    """D6: the register did not change since the draft and the draft is not as it was written, so neither is said."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = a_filled_draft(world)
    edited(path, old, new)
    refused = when_staged(world, path)
    assert (refused["rc"], refused["status"], refused["reason"]) == (2, "validation_failed", reason), refused


@pytest.mark.parametrize("layout, task_role", [(IN_REPO, "tasks-append"), (ON_AN_ARC, "arc-tasks-append")],
                         ids=[IN_REPO, ON_AN_ARC])
def test_a_task_block_of_spaces_alone_is_left_out(tmp_path, st_engine, layout, task_role):
    """D7 M13: a task block that shows nothing holds nothing — left out, not refused for holding no task line."""
    world = given_a_world(tmp_path, st_engine, layout)
    path = a_filled_draft(world)
    typed_in(path, task_role, "   \n\t\n")
    staged = when_staged(world, path)
    assert (staged["status"], staged.get("regions")) == ("stage_ok", ["log-entry"]), staged


def a_payload_by_hand_that_ends_in(world: World, blank: str) -> Path:
    """A payload no draft wrote: the entry, then LAST the `current-status` region as `st-resume --region` prints it —
    its `base:` on the role's header, its text untouched — and ``blank`` after it."""
    base, region = world.run("st-resume", "--region", "current-status").stdout.split("\n", 1)
    path = world.base / "by-hand.md"
    _write(path, "---\nsession_title: By hand\n---\n## role: log-entry\n### summary\nOne paragraph.\n"
                 f"### what_was_done\n- it\n### next\n- go on\n\n## role: current-status {base}\n{region}{blank}")
    return path


@pytest.mark.parametrize("blank, regions", [("", ["current-status", "log-entry"]), ("\n", ["current-status", "log-entry"]),
                                            ("\n\n", ["log-entry"])], ids=["none", "one", "two"])
def test_an_untouched_last_region_counts_as_left_as_it_was_only_past_two_blank_lines(tmp_path, st_engine, blank,
                                                                                      regions):
    """K8: ended sooner, the block is taken for one the author wrote — and commits the same bytes all the same."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path, before = a_payload_by_hand_that_ends_in(world, blank), world.context().read_bytes()
    done = when_handed_off(world, path)
    assert sorted(done["regions"]) == regions
    assert world.context().read_bytes() == before, done


# ---- two sessions, two drafts ---------------------------------------------------------------------------------------------

def test_the_second_of_two_sessions_on_one_arc_is_told_the_fetch_takes_the_arc(tmp_path, st_engine):
    """D1: two sessions stage a text for one region of the arc; the second to promote is refused for a stale base, and
    the refusal itself — not only the command that stages it again — says the fetch needs the arc."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    mine = a_filled_draft(world)
    theirs = mine.with_name("theirs.md")
    _write(theirs, _text(mine))
    typed_in(theirs, "arc-status", "their status\n")
    typed_in(mine, "arc-status", "my status\n")
    staged_theirs, staged_mine = when_staged(world, theirs), when_staged(world, mine)
    assert (staged_theirs["status"], staged_mine["status"]) == ("stage_ok", "stage_ok"), (staged_theirs, staged_mine)

    assert when_promoted(world, staged_theirs)["status"] == "committed"
    refused = when_promoted(world, staged_mine)
    assert (refused["rc"], refused["status"]) == (1, "payload_error"), refused
    assert "The fetch needs the arc too: add `--arc alpha`." in refused["reason"]


def test_an_arcs_draft_and_one_outside_any_arc_lie_side_by_side(tmp_path, st_engine):
    """D4: each has a name of its own, so the second takes nobody's place — and does not say it did."""
    world = given_a_world(tmp_path, st_engine, ON_AN_ARC)
    when_drafted(world)
    world.git(world.project, "switch", "-q", "main")
    world.arc = None
    outside = when_drafted(world)
    assert outside["warnings"] == []
    assert sorted(path.name for path in (world.root / "local").iterdir()) == ["handoff-draft-alpha.md", "handoff-draft.md"]


# ---- what a refusal leaves behind -------------------------------------------------------------------------------------------

def test_a_stage_refused_over_an_uncommitted_file_leaves_its_whole_reason_and_the_whole_payload(tmp_path, st_engine):
    """K3: whatever the check refuses for — here a hand edit nobody committed — the run folder says so: the status,
    the reason, and the payload as it was staged."""
    world = given_a_world(tmp_path, st_engine, IN_REPO)
    path = a_filled_draft(world)
    edited(path, "second line\n", "second line, edited\n")
    _write(world.context(), _text(world.context()) + "a hand edit\n")
    refused = when_staged(world, path)
    assert (refused["rc"], refused["status"]) == (1, "failed"), refused

    folders = list(world.runs.iterdir())
    assert [folder.name.rpartition("-")[2] for folder in folders] == ["failed"], folders
    assert {file.name: _text(file) for file in folders[0].iterdir()} == {
        "input.md": _text(path),
        "report.md": f"# Stage refused\n\n**Status**: failed\n**Reason**: {refused['reason']}\n"}


def test_a_payload_refused_by_its_own_text_leaves_no_run_folder_in_the_clone_of_a_store(tmp_path, st_engine):
    """K3: such a refusal comes before there is a run — under a store the run folders lie in the CLONE's git folder,
    which a look at the store or the project does not show."""
    world = given_a_world(tmp_path, st_engine, EXTERNAL)
    path = a_draft(world)
    before = everything_there_is(world)
    refused = when_staged(world, path)
    assert (refused["rc"], refused["status"]) == (2, "validation_failed"), refused
    assert everything_there_is(world) == before


@pytest.mark.parametrize("layout", [ON_AN_ARC, EXTERNAL])
def test_a_draft_refused_off_its_arcs_branch_leaves_no_file_and_no_folder(tmp_path, st_engine, layout):
    """K6: refused, a draft has written nothing — not a file under a store, not an empty `local/` anywhere."""
    world = given_a_world(tmp_path, st_engine, layout)
    world.git(world.project, "checkout", "-q", "-b", "elsewhere")
    before = everything_there_is(world)
    refused = world.answer("st-handoff", "--draft", *world.arc_args())
    assert (refused["rc"], refused["status"]) == (1, "branch_error"), refused
    assert everything_there_is(world) == before
